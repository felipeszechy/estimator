"""Compile rules: resolve names, check units, build the static dependency graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter

import pint

from .ast import Agg, BinOp, Call, Neg, Not, Num, Path_, RuleDef, Str, parse_rules
from .schema import FieldSpec, Schema
from .units import compatible, factor, format_unit, parse_unit, registry


class RuleError(ValueError):
    def __init__(self, rule: RuleDef | None, message: str):
        where = f"{rule.entity}.{rule.field}" if rule else ""
        loc = f" ({rule.source}:{rule.line})" if rule and rule.source else ""
        super().__init__(f"{where}{loc}: {message}" if where else message)
        self.rule = rule


# Typed, resolved nodes ------------------------------------------------------

@dataclass
class C:
    """Compiled node: kind, unit, children and payload."""
    kind: str                 # const | field | gather | single | agg | op | neg | not | fn | scale
    unit: pint.Unit
    payload: object = None
    children: list = field(default_factory=list)


def _dimless():
    return registry().dimensionless


@dataclass
class CompiledRule:
    rule: RuleDef
    root: C
    reads: set[tuple[str, str]]


FUNCTIONS = {"min", "max", "if", "abs", "sin", "cos", "round_up", "round_down", "round", "is_error", "if_error",
             "annuity_payment", "running_sum", "running_max", "remaining_max", "previous"}
# Window functions read earlier rows of the same entity that share a reference, in row order
# (generated rows such as EquipmentPeriod are in period order): running_sum(x, equipment).
WINDOW_FUNCTIONS = {"running_sum", "running_max", "remaining_max", "previous"}


class Compiler:
    def __init__(self, schema: Schema):
        self.schema = schema
        self.rules: dict[tuple[str, str], CompiledRule] = {}
        self.order: list[tuple[str, str]] = []
        self._defs: dict[tuple[str, str], RuleDef] = {}
        self._current: RuleDef | None = None

    # Public ---------------------------------------------------------------
    def add_text(self, text: str, source: str = "") -> None:
        defs = parse_rules(text, source)
        for d in defs:
            ent = self.schema.entities.get(d.entity)
            if ent is None:
                raise RuleError(d, f"Unknown entity '{d.entity}'")
            if d.field in ent.fields and ent.fields[d.field].kind != "calc":
                raise RuleError(d, f"'{d.field}' is an input and cannot have a rule")
            if (d.entity, d.field) in self._defs:
                raise RuleError(d, "Rule defined twice")
            ent.fields[d.field] = FieldSpec(d.field, d.unit, "calc", label=d.label)
            self._defs[(d.entity, d.field)] = d

    def compile(self) -> None:
        for key, d in self._defs.items():
            self._current = d
            reads: set = set()
            node = self._expr(d.expr, d.entity, reads)
            target_u = parse_unit(d.unit)
            if not compatible(node.unit, target_u):
                raise RuleError(d, f"Result is in '{format_unit(node.unit)}' but the rule is declared in '{format_unit(target_u)}'")
            f = factor(node.unit, target_u)
            if abs(f - 1.0) > 1e-12:
                node = C("scale", target_u, f, [node])
            self.rules[key] = CompiledRule(d, node, reads)
        ts = TopologicalSorter()
        for key, cr in self.rules.items():
            ts.add(key, *[r for r in cr.reads if r in self.rules])
        try:
            self.order = list(ts.static_order())
        except CycleError as exc:
            cycle = " -> ".join(f"{e}.{f}" for e, f in exc.args[1])
            raise RuleError(None, f"Circular reference: {cycle}") from exc
        self.order = [k for k in self.order if k in self.rules]

    # Internals ------------------------------------------------------------
    def _err(self, msg: str):
        raise RuleError(self._current, msg)

    def _field(self, entity: str, name: str) -> FieldSpec:
        ent = self.schema.entities[entity]
        if name not in ent.fields:
            self._err(f"'{entity}' has no field '{name}'")
        return ent.fields[name]

    def _expr(self, n, entity: str, reads: set) -> C:
        if isinstance(n, Str):
            self._err(f"Text \"{n.value}\" can only be compared with a text field using == or !=")
        if isinstance(n, Num):
            return C("const", parse_unit(n.unit), n.value)
        if isinstance(n, Path_):
            return self._path(n.parts, entity, reads)
        if isinstance(n, Agg):
            return self._agg(n, entity, reads)
        if isinstance(n, Neg):
            c = self._expr(n.operand, entity, reads)
            return C("neg", c.unit, None, [c])
        if isinstance(n, Not):
            c = self._plain(self._expr(n.operand, entity, reads), "condition")
            return C("not", _dimless(), None, [c])
        if isinstance(n, BinOp):
            return self._binop(n, entity, reads)
        if isinstance(n, Call):
            return self._call(n, entity, reads)
        self._err(f"Unsupported expression {n!r}")

    def _path(self, parts, entity, reads, text: bool = False) -> C:
        first = parts[0]
        ent = self.schema.entities[entity]
        if first in ent.fields:
            spec = ent.fields[first]
            if len(parts) == 1:
                if text:
                    if spec.kind not in ("text", "ref"):
                        self._err(f"'{first}' is not a text field, so it cannot be compared with text")
                    reads.add((entity, first))
                    return C("text", _dimless(), (entity, first))
                if spec.kind in ("ref", "text"):
                    self._err(f"'{first}' is a {spec.kind} field and has no number")
                reads.add((entity, first))
                return C("field", spec.u, (entity, first))
            if spec.kind != "ref":
                self._err(f"'{first}' is not a reference, so '{'.'.join(parts)}' cannot be followed")
            reads.add((entity, first))
            inner = self._path(parts[1:], spec.target, reads, text)
            return C("gather", inner.unit, (entity, first, spec.target), [inner])
        if first in self.schema.entities:
            target = self.schema.entities[first]
            if not target.singleton:
                self._err(f"'{first}' has many rows; use an aggregate such as sum({first}.field by ref)")
            if len(parts) < 2:
                self._err(f"'{first}' needs a field")
            inner = self._path(parts[1:], first, reads, text)
            return C("single", inner.unit, first, [inner])
        self._err(f"'{entity}' has no field '{first}'")

    def _agg(self, n: Agg, entity, reads) -> C:
        child = n.path.parts[0]
        if child not in self.schema.entities:
            self._err(f"Unknown entity '{child}'")
        by = self._field(child, n.by)
        if by.kind != "ref" or by.target != entity:
            self._err(f"'{child}.{n.by}' must be a reference to {entity}")
        reads.add((child, n.by))
        inner = self._path(n.path.parts[1:], child, reads) if len(n.path.parts) > 1 else C("const", _dimless(), 1.0)
        unit = _dimless() if n.fn == "count" else inner.unit
        return C("agg", unit, (n.fn, child, n.by), [inner])

    def _align(self, a: C, b: C, what: str) -> tuple[C, C]:
        if not compatible(a.unit, b.unit):
            self._err(f"Cannot {what} '{format_unit(a.unit)}' and '{format_unit(b.unit)}'")
        f = factor(b.unit, a.unit)
        if abs(f - 1.0) > 1e-12:
            b = C("scale", a.unit, f, [b])
        return a, b

    def _plain(self, c: C, what: str) -> C:
        """A plain number: dimensionless, with scaled units such as % converted (80 % -> 0.8)."""
        if not compatible(c.unit, _dimless()):
            self._err(f"The {what} must be a plain number, not '{format_unit(c.unit)}'")
        f = factor(c.unit, _dimless())
        if abs(f - 1.0) > 1e-12:
            c = C("scale", _dimless(), f, [c])
        elif c.unit != _dimless():
            c = C("scale", _dimless(), 1.0, [c])
        return c

    def _text_compare(self, n: BinOp, entity, reads) -> C:
        lit, other = (n.left, n.right) if isinstance(n.left, Str) else (n.right, n.left)
        if n.op not in ("==", "!="):
            self._err("Text can only be compared with == or !=")
        if isinstance(other, Str) or not isinstance(other, Path_):
            self._err("Compare a text field with a text value, for example pay_type == \"Salary\"")
        c = self._path(other.parts, entity, reads, text=True)
        return C("text_compare", _dimless(), (n.op, lit.value.casefold()), [c])

    def _binop(self, n: BinOp, entity, reads) -> C:
        if isinstance(n.left, Str) or isinstance(n.right, Str):
            return self._text_compare(n, entity, reads)
        a = self._expr(n.left, entity, reads)
        b = self._expr(n.right, entity, reads)
        op = n.op
        if op in ("+", "-"):
            a, b = self._align(a, b, "add" if op == "+" else "subtract")
            return C("op", a.unit, op, [a, b])
        if op in ("<", ">", "<=", ">=", "==", "!="):
            a, b = self._align(a, b, "compare")
            return C("op", _dimless(), op, [a, b])
        if op in ("and", "or"):
            return C("op", _dimless(), op, [self._plain(a, "condition"), self._plain(b, "condition")])
        if op == "*":
            return C("op", (a.unit * b.unit), op, [a, b])
        if op == "/":
            return C("op", (a.unit / b.unit), op, [a, b])
        if op == "^":
            b = self._plain(b, "exponent")
            if b.kind == "const" or (b.kind == "scale" and b.children[0].kind == "const"):
                if b.kind == "scale":
                    b = C("const", _dimless(), b.children[0].payload * b.payload)
                return C("op", a.unit ** b.payload, op, [a, b])
            a = self._plain(a, "base of a variable exponent")
            return C("op", _dimless(), op, [a, b])
        self._err(f"Unknown operator {op}")

    def _call(self, n: Call, entity, reads) -> C:
        name = n.name
        if name not in FUNCTIONS:
            self._err(f"Unknown function '{name}'")
        if name in WINDOW_FUNCTIONS:
            if len(n.args) != 2 or not isinstance(n.args[1], Path_) or len(n.args[1].parts) != 1:
                self._err(f"{name} needs a value and the reference that groups the rows, for example {name}(hours, equipment)")
            group = n.args[1].parts[0]
            if self._field(entity, group).kind != "ref":
                self._err(f"'{group}' must be a reference field of {entity}")
            reads.add((entity, group))
            value = self._expr(n.args[0], entity, reads)
            return C("window", value.unit, (name, group), [value])
        args = [self._expr(a, entity, reads) for a in n.args]
        if name in ("min", "max"):
            if len(args) < 2:
                self._err(f"{name} needs at least two values")
            first, rest = args[0], []
            for x in args[1:]:
                _, x = self._align(first, x, f"take the {name} of")
                rest.append(x)
            return C("fn", first.unit, name, [first, *rest])
        if name == "if":
            if len(args) != 3:
                self._err("if needs a condition, a value if true and a value if false")
            a, b = self._align(args[1], args[2], "choose between")
            return C("fn", a.unit, name, [self._plain(args[0], "condition"), a, b])
        if name == "if_error":
            if len(args) != 2:
                self._err("if_error needs a value and a fallback")
            a, b = self._align(args[0], args[1], "choose between")
            return C("fn", a.unit, name, [a, b])
        if name == "annuity_payment":
            if len(args) != 4:
                self._err("annuity_payment needs rate per period, number of periods, present value and future value")
            rate = self._plain(args[0], "rate of annuity_payment")
            periods = self._plain(args[1], "number of periods of annuity_payment")
            pv, fv = self._align(args[2], args[3], "combine")
            return C("fn", pv.unit, name, [rate, periods, pv, fv])
        if name == "is_error":
            return C("fn", _dimless(), name, args[:1])
        if name in ("sin", "cos"):
            if len(args) != 1:
                self._err(f"{name} needs one angle, for example {name}(hole_angle)")
            return C("fn", _dimless(), name, [self._plain(args[0], f"angle of {name} (in degrees or radians)")])
        if name in ("round_up", "round_down", "round"):
            if len(args) not in (1, 2):
                self._err(f"{name} needs a value and optional decimals")
            if len(args) == 2:
                args[1] = self._plain(args[1], "number of decimals")
            return C("fn", args[0].unit, name, args)
        return C("fn", args[0].unit, name, args[:1])

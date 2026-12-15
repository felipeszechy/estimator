"""Rule syntax tree and parser."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from lark import Lark, Token, Transformer

_GRAMMAR = (Path(__file__).with_name("grammar.lark")).read_text(encoding="utf-8")
_PARSER = Lark(_GRAMMAR, parser="lalr", propagate_positions=True)


@dataclass(frozen=True)
class Num:
    value: float
    unit: str


@dataclass(frozen=True)
class Str:
    """A text literal, only allowed in a comparison with a text field: pay_type == "Salary"."""
    value: str


@dataclass(frozen=True)
class Path_:
    parts: tuple[str, ...]


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple


@dataclass(frozen=True)
class Agg:
    fn: str
    path: Path_  # Entity.field
    by: str      # reference field on the child entity that points at the rule's entity


@dataclass(frozen=True)
class BinOp:
    op: str
    left: object
    right: object


@dataclass(frozen=True)
class Neg:
    operand: object


@dataclass(frozen=True)
class Not:
    operand: object


@dataclass
class RuleDef:
    entity: str
    field: str
    unit: str
    label: str
    expr: object
    text: str
    source: str = ""
    line: int = 0
    deps: set = field(default_factory=set)


class _Build(Transformer):
    def number(self, items):
        unit = items[1] if len(items) > 1 else ""
        return Num(float(items[0]), unit)

    def string(self, items):
        return Str(str(items[0])[1:-1])

    def unit_spec(self, items):
        return str(items[0]).strip() if items else ""

    def label(self, items):
        return str(items[0])[1:-1]

    def path(self, items):
        return Path_(tuple(str(t) for t in items))

    def call(self, items):
        name, *args = items
        return Call(str(name), tuple(a for a in args if a is not None))

    def aggregate(self, items):
        fn, path, by = items
        return Agg(str(fn), path, str(by))

    def _chain(self, items):
        out = items[0]
        for i in range(1, len(items), 2):
            out = BinOp(str(items[i]), out, items[i + 1])
        return out

    sum_expr = _chain
    product = _chain

    def comparison(self, items):
        return BinOp(str(items[1]), items[0], items[2])

    def or_expr(self, items):
        out = items[0]
        for x in items[1:]:
            out = BinOp("or", out, x)
        return out

    def and_expr(self, items):
        out = items[0]
        for x in items[1:]:
            out = BinOp("and", out, x)
        return out

    def power(self, items):
        return BinOp("^", items[0], items[1])

    def neg(self, items):
        return Neg(items[0])

    def not_(self, items):
        return Not(items[0])

    def target(self, items):
        return (str(items[0]), str(items[1]))


def parse_rules(text: str, source: str = "") -> list[RuleDef]:
    tree = _PARSER.parse(text)
    lines = text.splitlines()
    out = []
    build = _Build()
    for st in tree.children:
        meta = st.meta
        node = build.transform(st)
        parts = node.children
        (entity, fld), unit = parts[0], parts[1]
        label = parts[2] if len(parts) == 4 else ""
        expr = parts[-1]
        snippet = " ".join(ln.strip() for ln in lines[meta.line - 1: meta.end_line])
        out.append(RuleDef(entity, fld, unit, label, expr, snippet, source, meta.line))
    return out


def walk(node):
    yield node
    if isinstance(node, BinOp):
        yield from walk(node.left)
        yield from walk(node.right)
    elif isinstance(node, (Neg, Not)):
        yield from walk(node.operand)
    elif isinstance(node, Call):
        for a in node.args:
            yield from walk(a)


__all__ = ["Agg", "BinOp", "Call", "Neg", "Not", "Num", "Path_", "RuleDef", "Token", "parse_rules", "walk"]

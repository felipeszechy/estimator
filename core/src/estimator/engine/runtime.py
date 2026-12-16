"""Vectorised evaluation of compiled rules, with error propagation, overrides and trace."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise

import numpy as np

from .compiler import C, CompiledRule, Compiler
from .schema import Schema
from .units import format_unit


@dataclass(frozen=True)
class ErrorInfo:
    message: str
    entity: str
    field: str


@dataclass
class Override:
    value: float
    reason: str
    author: str
    set_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))


class OverrideError(ValueError):
    pass


@dataclass
class Table:
    keys: list[str]
    index: dict[str, int]
    numbers: dict[str, np.ndarray] = field(default_factory=dict)
    errors: dict[str, np.ndarray] = field(default_factory=dict)
    refs: dict[str, np.ndarray] = field(default_factory=dict)      # row index into target, -1 if missing
    ref_keys: dict[str, list[str]] = field(default_factory=dict)
    texts: dict[str, list[str]] = field(default_factory=dict)
    calculated: dict[str, np.ndarray] = field(default_factory=dict)  # value before override

    @property
    def n(self) -> int:
        return len(self.keys)


class Model:
    """A project's data plus compiled rules.

    The model is never stale: every change marks what depends on it, and every read
    (value, column, trace) recalculates first if anything is pending, the same way a
    spreadsheet in automatic mode does. calculate() can still be called explicitly.
    """

    def __init__(self, schema: Schema, compiler: Compiler):
        self.schema = schema
        self.compiler = compiler
        self.tables: dict[str, Table] = {}
        self.error_table: list[ErrorInfo] = []
        self._error_ids: dict[ErrorInfo, int] = {}
        self.overrides: dict[tuple[str, str], dict[str, Override]] = {}
        self.audit: list[dict] = []
        self._dependents = self._build_dependents()
        self._dirty: set[tuple[str, str]] | None = None  # None means everything

    # Data loading ---------------------------------------------------------
    def load(self, entity: str, rows: list[dict]) -> None:
        spec = self.schema[entity]
        if spec.singleton and len(rows) != 1:
            raise ValueError(f"{entity} must have exactly one row")
        keys = [str(r.get("key", entity if spec.singleton else "")) for r in rows]
        if len(set(keys)) != len(keys) or any(k == "" for k in keys):
            raise ValueError(f"{entity} rows need unique, non-empty keys")
        t = Table(keys, {k: i for i, k in enumerate(keys)})
        for name, f in spec.fields.items():
            if f.kind == "input":
                vals = np.array([_num(r.get(name), f.default) for r in rows], dtype=float).copy()
                t.numbers[name] = vals
                t.errors[name] = np.where(np.isnan(vals), self._eid(f"Missing value for {entity}.{name}", entity, name), 0).astype(np.int32)
            elif f.kind == "ref":
                t.ref_keys[name] = [str(r.get(name, "") or "") for r in rows]
            elif f.kind == "text":
                t.texts[name] = [str(r.get(name, "") or "") for r in rows]
        self.tables[entity] = t
        self._dirty = None

    # Rows of a table nothing points to (a schedule line), added and taken out without rebuilding the model ---
    def _leaf(self, entity: str) -> None:
        if any(f.kind == "ref" and f.target == entity for s in self.schema.entities.values() for f in s.fields.values()):
            raise ValueError(f"Rows of {entity} are pointed to by other tables: reload the model instead")

    def _mark_table(self, entity: str) -> None:
        if self._dirty is None:
            return
        for name in self.schema[entity].fields:
            self._dirty.add((entity, name))

    def append_rows(self, entity: str, rows: list[dict], at: int | None = None, check: bool = True) -> None:
        """Add rows at the end of a table (or before row number at); everything that reads the table is
        recalculated on the next read. check=False is for a table others point to: the caller marks the
        references to it so they are found again."""
        if not rows:
            return
        if check:
            self._leaf(entity)
        t = self.tables[entity]
        spec = self.schema[entity]
        keys = [str(r["key"]) for r in rows]
        if any(k in t.index for k in keys) or len(set(keys)) != len(keys):
            raise ValueError(f"{entity} rows need unique keys")
        at = t.n if at is None else max(0, min(int(at), t.n))
        n = len(rows)

        def put(a, b):
            if isinstance(a, list):
                return a[:at] + list(b) + a[at:]
            return np.concatenate([a[:at], np.asarray(b, dtype=a.dtype), a[at:]])

        t.keys = put(t.keys, keys)
        t.index = {k: i for i, k in enumerate(t.keys)} if at < t.n - n else {**t.index, **{k: at + j for j, k in enumerate(keys)}}
        for name, f in spec.fields.items():
            if f.kind == "input":
                vals = np.array([_num(r.get(name), f.default) for r in rows], dtype=float)
                err = np.where(np.isnan(vals), self._eid(f"Missing value for {entity}.{name}", entity, name), 0).astype(np.int32)
                t.numbers[name] = put(t.numbers[name], vals)
                t.errors[name] = put(t.errors[name], err)
            elif f.kind == "ref":
                t.ref_keys[name] = put(t.ref_keys[name], [str(r.get(name, "") or "") for r in rows])
                t.refs.pop(name, None)
            elif f.kind == "text":
                t.texts[name] = put(t.texts[name], [str(r.get(name, "") or "") for r in rows])
            elif name in t.numbers:
                t.numbers[name] = put(t.numbers[name], np.full(n, np.nan))
                t.errors[name] = put(t.errors[name], np.zeros(n, dtype=np.int32))
        for name in list(t.calculated):
            if len(t.calculated[name]) != t.n:
                t.calculated[name] = put(t.calculated[name], np.zeros(n, dtype=t.calculated[name].dtype))
        self._mark_table(entity)

    def drop_rows(self, entity: str, keys: list[str], check: bool = True) -> None:
        """Take rows out of a table nothing points to (check=False: the caller has made sure no row still
        points to these and marks the references to the table so they are found again)."""
        if not keys:
            return
        if check:
            self._leaf(entity)
        t = self.tables[entity]
        keep = np.ones(t.n, dtype=bool)
        keep[[t.index[k] for k in keys if k in t.index]] = False
        t.keys = [k for k, ok in zip(t.keys, keep, strict=True) if ok]
        t.index = {k: i for i, k in enumerate(t.keys)}
        for d in (t.numbers, t.errors, t.calculated, t.refs):
            for name in list(d):
                d[name] = d[name][keep]
        for d in (t.ref_keys, t.texts):
            for name in list(d):
                d[name] = [x for x, ok in zip(d[name], keep, strict=True) if ok]
        for (ent, _f), ovs in self.overrides.items():
            if ent == entity:
                for k in keys:
                    ovs.pop(k, None)
        self._mark_table(entity)

    def set_input(self, entity: str, key: str, name: str, value, author: str = "", reason: str = "") -> None:
        spec = self.schema[entity].fields[name]
        t = self.tables[entity]
        i = t.index[key]
        if spec.kind == "input":
            old = t.numbers[name][i]
            t.numbers[name][i] = _num(value, spec.default)
            t.errors[name][i] = 0 if not np.isnan(t.numbers[name][i]) else self._eid(f"Missing value for {entity}.{name}", entity, name)
        elif spec.kind == "ref":
            old = t.ref_keys[name][i]
            t.ref_keys[name][i] = str(value or "")
        elif spec.kind == "text":
            old = t.texts[name][i]
            t.texts[name][i] = str(value or "")
        else:
            raise OverrideError(f"{entity}.{name} is calculated; use set_override")
        self._log("input", entity, name, key, old, value, author, reason)
        self._mark((entity, name))

    def set_inputs(self, entity: str, name: str, keys: list[str], values: list) -> None:
        """Many cells of one numeric input at once (a schedule import); the store keeps their audit."""
        spec = self.schema[entity].fields[name]
        if spec.kind != "input":
            for k, v in zip(keys, values, strict=True):
                self.set_input(entity, k, name, v)
            return
        t = self.tables[entity]
        rows = [t.index[k] for k in keys if k in t.index]
        vals = np.array([_num(v, spec.default) for k, v in zip(keys, values, strict=True) if k in t.index], dtype=float)
        if not rows:
            return
        idx = np.asarray(rows, dtype=np.int64)
        t.numbers[name][idx] = vals
        t.errors[name][idx] = np.where(np.isnan(vals), self._eid(f"Missing value for {entity}.{name}", entity, name), 0)
        self._mark((entity, name))

    def set_override(self, entity: str, key: str, name: str, value: float, reason: str, author: str) -> None:
        if self.schema[entity].fields[name].kind != "calc":
            raise OverrideError(f"{entity}.{name} is an input; change the input instead")
        if not reason or not reason.strip():
            raise OverrideError("An override needs a reason")
        self.overrides.setdefault((entity, name), {})[key] = Override(float(value), reason.strip(), author)
        self._log("override", entity, name, key, None, value, author, reason)
        self._mark((entity, name))

    def remove_override(self, entity: str, key: str, name: str, author: str, reason: str = "") -> None:
        self.overrides.get((entity, name), {}).pop(key, None)
        self._log("remove_override", entity, name, key, None, None, author, reason)
        self._mark((entity, name))

    # Calculation ----------------------------------------------------------
    def calculate(self) -> int:
        """Recalculate what changed. Returns the number of rules evaluated."""
        for entity, t in self.tables.items():
            spec = self.schema[entity]
            for name, f in spec.fields.items():
                if f.kind == "ref" and (self._dirty is None or (entity, name) in self._dirty or name not in t.refs):
                    target = self.tables[f.target]
                    t.refs[name] = np.array([target.index.get(k, -1) for k in t.ref_keys[name]], dtype=np.int64)
        missing = [f"{e}" for e in self.schema.entities if e not in self.tables]
        if missing:
            raise ValueError(f"Load these entities before calculating: {', '.join(missing)}")
        if self._dirty is None or self._dirty:
            # Counts the states the model has been in: what is worked out from it can be kept until it moves.
            self.stamp = getattr(self, "stamp", 0) + 1
        if self._dirty is None:
            todo = self.compiler.order
        else:
            affected = self._closure(self._dirty)
            todo = [k for k in self.compiler.order if k in affected]
        for key in todo:
            self._run(self.compiler.rules[key])
        self._dirty = set()
        return len(todo)

    @property
    def is_current(self) -> bool:
        """True when every calculated value reflects every input and override."""
        return self._dirty is not None and not self._dirty

    def _ensure_current(self) -> None:
        if not self.is_current:
            self.calculate()

    def value(self, entity: str, name: str, key: str | None = None):
        self._ensure_current()
        t = self.tables[entity]
        i = t.index[key if key is not None else t.keys[0]]
        e = int(t.errors[name][i])
        if e:
            return CellError(self.error_table[e - 1])
        return float(t.numbers[name][i])

    def column(self, entity: str, name: str) -> tuple[np.ndarray, np.ndarray]:
        """Read-only views of a column's values and error ids."""
        self._ensure_current()
        t = self.tables[entity]
        v, e = t.numbers[name].view(), t.errors[name].view()
        v.flags.writeable = False
        e.flags.writeable = False
        return v, e

    def error(self, eid: int) -> ErrorInfo:
        return self.error_table[eid - 1]

    def verify_against_full_recalculation(self) -> list[str]:
        """Recalculate everything from scratch in a copy and list any value that differs.

        Used by tests and by the Check before Issue: an empty list proves no value is stale.
        """
        return self.verify_later()()

    def verify_later(self):
        """Take what the full recalculation needs now (inputs, and the values to compare) and return a function
        that does the work later, on another thread if wanted: the model can go on changing meanwhile."""
        self._ensure_current()
        fresh = Model(self.schema, self.compiler)
        for entity, t in self.tables.items():
            ft = Table(list(t.keys), dict(t.index))
            for name, f in self.schema[entity].fields.items():
                if f.kind == "input":
                    ft.numbers[name] = t.numbers[name].copy()
                    ft.errors[name] = np.where(np.isnan(ft.numbers[name]),
                                               fresh._eid(f"Missing value for {entity}.{name}", entity, name), 0).astype(np.int32)
                elif f.kind == "ref":
                    ft.ref_keys[name] = list(t.ref_keys[name])
                elif f.kind == "text":
                    ft.texts[name] = list(t.texts[name])
            fresh.tables[entity] = ft
        fresh.overrides = {k: dict(v) for k, v in self.overrides.items()}
        expected = {(e, n): (self.tables[e].numbers[n].copy(), self.tables[e].errors[n].copy())
                    for (e, n) in self.compiler.order}

        def run() -> list[str]:
            fresh.calculate()
            diffs = []
            for (entity, name), (a, ea) in expected.items():
                b, eb = fresh.tables[entity].numbers[name], fresh.tables[entity].errors[name]
                same = np.isclose(a, b, rtol=1e-12, atol=1e-9, equal_nan=True) & ((ea != 0) == (eb != 0))
                for i in np.nonzero(~same)[0]:
                    diffs.append(f"{entity}.{name}[{fresh.tables[entity].keys[i]}]: {a[i]} vs {b[i]}")
            return diffs
        return run

    # Trace ----------------------------------------------------------------
    def trace(self, entity: str, name: str, key: str | None = None, depth: int = 3) -> dict:
        self._ensure_current()
        t = self.tables[entity]
        key = key if key is not None else t.keys[0]
        spec = self.schema[entity].fields[name]
        i = t.index[key]
        if spec.kind in ("text", "ref"):
            texts = t.texts if spec.kind == "text" else t.ref_keys
            return {"entity": entity, "field": name, "key": key, "label": spec.label or name, "unit": "",
                    "value": None, "text": texts[name][i], "error": None, "kind": spec.kind, "inputs": []}
        v = self.value(entity, name, key)
        node = {
            "entity": entity, "field": name, "key": key, "label": spec.label or name,
            "unit": spec.unit, "value": None if isinstance(v, CellError) else v,
            "error": v.info.message if isinstance(v, CellError) else None,
            "kind": spec.kind, "inputs": [],
        }
        ov = self.overrides.get((entity, name), {}).get(key)
        if ov:
            node["override"] = {"value": ov.value, "reason": ov.reason, "author": ov.author, "set_at": ov.set_at,
                                "calculated": float(t.calculated[name][i])}
        cr = self.compiler.rules.get((entity, name))
        if cr:
            node["rule"] = cr.rule.text
            if depth > 0:
                seen = set()
                for ent, fld, k in self._reads_for(cr.root, entity, i):
                    mark = (ent, fld, tuple(k) if isinstance(k, list) else k)
                    if mark in seen:
                        continue
                    seen.add(mark)
                    if isinstance(k, list):
                        node["inputs"].append({"entity": ent, "field": fld, "keys": k, "count": len(k)})
                    elif k is None:
                        node["inputs"].append({"entity": ent, "field": fld, "key": None, "error": "Reference not found"})
                    else:
                        node["inputs"].append(self.trace(ent, fld, k, depth - 1))
        return node

    def contributions(self, entity: str, name: str, key: str) -> list[dict]:
        """What each row adds to the aggregates of a calculated value: for every sum, maximum, average or count over
        rows in its rule, the rows it reads and what each one gives (the expression inside the aggregate, row by
        row), so a total over many cells can be taken apart and checked."""
        self._ensure_current()
        cr = self.compiler.rules.get((entity, name))
        if not cr:
            return []
        i = self.tables[entity].index[key]
        out: list[dict] = []

        def walk(c: C, ent: str, row: int) -> None:
            if c.kind == "agg":
                fn, child_ent, by = c.payload
                ct = self.tables[child_ent]
                rows = np.nonzero(ct.refs[by] == row)[0]
                if c.children:
                    v, e = self._eval(c.children[0], child_ent)
                    v = np.broadcast_to(np.asarray(v, dtype=float), (ct.n,))
                    e = np.broadcast_to(np.asarray(e), (ct.n,))
                else:
                    v, e = np.ones(ct.n), np.zeros(ct.n, dtype=np.int32)
                fields = sorted({f"{a}.{b}" for a, b in _fields_in(c.children[0])}) if c.children else []
                out.append({"function": fn, "entity": child_ent, "by": by, "fields": fields,
                            "keys": [ct.keys[r] for r in rows],
                            "values": [None if e[r] else float(v[r]) for r in rows]})
                return
            if c.kind == "gather":
                src, ref, target = c.payload
                j = int(self.tables[src].refs[ref][row])
                if j >= 0:
                    for ch in c.children:
                        walk(ch, target, j)
                return
            if c.kind == "single":
                for ch in c.children:
                    walk(ch, c.payload, 0)
                return
            for ch in c.children:
                walk(ch, ent, row)

        walk(cr.root, entity, i)
        return out

    def formula_terms(self, entity: str, name: str, key: str) -> list[dict]:
        """Each reference in the rule text with what it points at for this row: its value, or the rows it adds up.

        Positions are character offsets in the rule text, so the interface can show the value on hover
        and go to the cell on click.
        """
        cr = self.compiler.rules.get((entity, name))
        if not cr:
            return []
        self._ensure_current()
        text = cr.rule.text
        masked = re.sub(r'\[[^\]]*\]|"[^"]*"', lambda m: " " * len(m.group(0)), text)
        aggs = {m.start(2): (m.group(1), m.group(3))
                for m in re.finditer(r"\b(sum|average|minimum|maximum|count)\s*\(\s*([A-Za-z_][\w.]*)\s+by\s+(\w+)", masked)}
        head = masked.find("=")
        out = []
        for m in re.finditer(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", masked):
            parts = m.group(0).split(".")
            if m.start() < head:
                if m.group(0) == f"{entity}.{name}":
                    out.append(self._term(m, entity, name, key))
                continue
            try:
                if m.start() in aggs:
                    child, by = parts[0], aggs[m.start()][1]
                    ct = self.tables[child]
                    i = self.tables[entity].index[key]
                    rows = np.nonzero(ct.refs[by] == i)[0]
                    fld = parts[1] if len(parts) > 1 else None
                    out.append({"start": m.start(), "end": m.end(), "entity": child, "field": fld,
                                "keys": [ct.keys[r] for r in rows[:200]], "count": len(rows),
                                "label": (self.schema[child].fields[fld].label or fld) if fld else child,
                                "aggregate": aggs[m.start()][0]})
                    continue
                ent, k = entity, key
                if parts[0] not in self.schema[ent].fields and parts[0] in self.schema.entities \
                        and self.schema[parts[0]].singleton:
                    ent, k, parts = parts[0], parts[0], parts[1:]
                for j, part in enumerate(parts):
                    spec = self.schema[ent].fields.get(part)
                    if spec is None:
                        break
                    if spec.kind == "ref" and j < len(parts) - 1:
                        k = self.tables[ent].ref_keys[part][self.tables[ent].index[k]]
                        ent = spec.target
                        if k not in self.tables[ent].index:
                            out.append({"start": m.start(), "end": m.end(), "entity": ent, "field": parts[-1],
                                        "key": None, "error": "Reference not found"})
                            break
                        continue
                    if j == len(parts) - 1:
                        out.append(self._term(m, ent, part, k))
            except (KeyError, IndexError):
                continue
        return out

    def _term(self, m, entity: str, field: str, key: str) -> dict:
        spec = self.schema[entity].fields[field]
        t = self.tables[entity]
        if spec.kind in ("text", "ref"):
            col = t.texts.get(field) if spec.kind == "text" else t.ref_keys.get(field)
            v = col[t.index[key]] if col is not None else None
        else:
            v = self.value(entity, field, key)
        err = v.info.message if isinstance(v, CellError) else None
        return {"start": m.start(), "end": m.end(), "entity": entity, "field": field, "key": key,
                "label": spec.label or field, "unit": spec.unit, "kind": spec.kind,
                "value": None if err else (v if isinstance(v, str) else float(v)), "error": err}

    def used_by(self, entity: str, name: str) -> list[str]:
        """Rules that read this field directly."""
        return sorted(f"{e}.{f}" for (e, f) in self._dependents.get((entity, name), ()))

    def affected_by(self, entity: str, name: str) -> list[str]:
        """Every rule that changes, directly or indirectly, when this field changes."""
        return sorted(f"{e}.{f}" for (e, f) in self._closure({(entity, name)}) if (e, f) != (entity, name))

    # Internals ------------------------------------------------------------
    def _reads_for(self, c: C, entity: str, i: int):
        if c.kind in ("field", "text"):
            ent, fld = c.payload
            yield ent, fld, self.tables[ent].keys[i]
        elif c.kind == "gather":
            ent, ref, target = c.payload
            j = int(self.tables[ent].refs[ref][i])
            if j < 0:
                yield target, "", None
                return
            for child in c.children:
                yield from self._reads_for(child, target, j)
        elif c.kind == "single":
            for child in c.children:
                yield from self._reads_for(child, c.payload, 0)
        elif c.kind == "agg":
            _fn, child_ent, by = c.payload
            ct = self.tables[child_ent]
            rows = np.nonzero(ct.refs[by] == i)[0]
            fields = sorted({p[1] for p in _fields_in(c.children[0])}) or ["(rows)"]
            for f in fields:
                yield child_ent, f, [ct.keys[r] for r in rows]
        else:
            for child in c.children:
                yield from self._reads_for(child, entity, i)

    def _run(self, cr: CompiledRule) -> None:
        r = cr.rule
        self._rule = cr
        v, e = self._eval(cr.root, r.entity)
        t = self.tables[r.entity]
        v = np.asarray(v, dtype=float).copy()
        e = np.asarray(e, dtype=np.int32).copy()
        t.calculated[r.field] = v.copy()
        for k, ov in self.overrides.get((r.entity, r.field), {}).items():
            if k in t.index:
                v[t.index[k]] = ov.value
                e[t.index[k]] = 0
        t.numbers[r.field] = v
        t.errors[r.field] = e

    def _eval(self, c: C, entity: str):
        n = self.tables[entity].n
        k = c.kind
        if k == "const":
            return np.full(n, c.payload, dtype=float), np.zeros(n, dtype=np.int32)
        if k == "field":
            ent, fld = c.payload
            t = self.tables[ent]
            return t.numbers[fld], t.errors[fld]
        if k == "text":
            ent, fld = c.payload
            t = self.tables[ent]
            col = t.texts[fld] if fld in t.texts else t.ref_keys[fld]  # a reference compares by its key
            return np.array([(x or "").casefold() for x in col], dtype=object), np.zeros(t.n, dtype=np.int32)
        if k == "text_compare":
            op, lit = c.payload
            v, e = self._eval(c.children[0], entity)
            same = np.array([x == lit for x in v], dtype=float) if len(v) else np.zeros(0)
            return (same if op == "==" else 1.0 - same), e
        if k == "scale":
            v, e = self._eval(c.children[0], entity)
            return v * c.payload, e
        if k == "neg":
            v, e = self._eval(c.children[0], entity)
            return -v, e
        if k == "not":
            v, e = self._eval(c.children[0], entity)
            return (v == 0).astype(float), e
        if k == "gather":
            ent, ref, target = c.payload
            idx = self.tables[ent].refs[ref]
            v, e = self._eval(c.children[0], target)
            missing = idx < 0
            safe = np.where(missing, 0, idx)
            out_v = v[safe] if len(v) else np.zeros(len(idx), dtype=v.dtype)
            out_e = e[safe] if len(e) else np.zeros(len(idx), dtype=np.int32)
            if missing.any():
                eid = self._eid(f"{entity}.{ref} points to a {target} that does not exist", entity, ref)
                out_e = np.where(missing, eid, out_e)
                out_v = np.where(missing, "" if out_v.dtype == object else np.nan, out_v)
            return out_v, out_e
        if k == "single":
            v, e = self._eval(c.children[0], c.payload)
            return np.full(n, v[0]), np.full(n, e[0], dtype=np.int32)
        if k == "agg":
            fn, child, by = c.payload
            idx = self.tables[child].refs[by]
            v, e = self._eval(c.children[0], child)
            ok = idx >= 0
            idx, v, e = idx[ok], v[ok], e[ok]
            cnt = np.bincount(idx, minlength=n).astype(float)
            err = np.zeros(n, dtype=np.int32)
            bad = e != 0
            if bad.any():
                err[idx[bad][::-1]] = e[bad][::-1]  # first error wins
            vv = np.where(bad, 0.0, v)
            if fn == "sum":
                out = np.bincount(idx, weights=vv, minlength=n)
            elif fn == "count":
                out = cnt
            elif fn == "average":
                s = np.bincount(idx, weights=vv, minlength=n)
                out = np.divide(s, cnt, out=np.full(n, np.nan), where=cnt > 0)
                err = np.where((cnt == 0) & (err == 0), self._eid(f"No {child} rows for the average", entity, self._rule.rule.field), err)
            else:
                out = np.full(n, np.inf if fn == "minimum" else -np.inf)
                (np.minimum if fn == "minimum" else np.maximum).at(out, idx, vv)
                err = np.where((cnt == 0) & (err == 0), self._eid(f"No {child} rows for the {fn}", entity, self._rule.rule.field), err)
            return out, err.astype(np.int32)
        if k == "op":
            a, ea = self._eval(c.children[0], entity)
            b, eb = self._eval(c.children[1], entity)
            e = np.where(ea != 0, ea, eb)
            op = c.payload
            with np.errstate(divide="ignore", invalid="ignore"):
                if op == "+": v = a + b
                elif op == "-": v = a - b
                elif op == "*": v = a * b
                elif op == "/":
                    zero = (b == 0) & (e == 0)
                    v = np.where(b == 0, np.nan, a / np.where(b == 0, 1, b))
                    if zero.any():
                        e = np.where(zero, self._eid(f"Division by zero in {self._rule.rule.entity}.{self._rule.rule.field}", entity, self._rule.rule.field), e)
                elif op == "^": v = np.power(a, b)
                elif op == "<": v = (a < b).astype(float)
                elif op == ">": v = (a > b).astype(float)
                elif op == "<=": v = (a <= b).astype(float)
                elif op == ">=": v = (a >= b).astype(float)
                elif op == "==": v = np.isclose(a, b).astype(float)
                elif op == "!=": v = (~np.isclose(a, b)).astype(float)
                elif op == "and": v = ((a != 0) & (b != 0)).astype(float)
                elif op == "or": v = ((a != 0) | (b != 0)).astype(float)
                else: raise ValueError(op)
            return v, e.astype(np.int32)
        if k == "window":
            fn, group = c.payload
            v, e = self._eval(c.children[0], entity)
            groups = self.tables[entity].refs[group]
            out_v = np.zeros(n)
            out_e = np.zeros(n, dtype=np.int32)
            order = np.argsort(groups, kind="stable")  # rows of a group keep their order
            if fn == "remaining_max":  # the largest value from this row to the last row of its group
                order = order[::-1]
            # Each group in one go with numpy (the rows of a group are a run in this order), not row by row.
            gs = groups[order]
            vs = np.asarray(v, dtype=float)[order]
            es = np.asarray(e, dtype=np.int32)[order]
            m = len(order)
            if m:
                start = np.r_[True, gs[1:] != gs[:-1]]
                pos = np.arange(m)
                bounds = np.r_[np.nonzero(start)[0], m]
                if fn == "previous":
                    res_v = np.where(start, 0.0, np.r_[0.0, vs[:-1]])
                    res_e = np.where(start, 0, np.r_[0, es[:-1]])
                else:
                    res_v = np.empty(m)
                    seen = np.empty(m, dtype=np.int64)
                    epos = np.where(es != 0, pos, m)
                    for a0, a1 in pairwise(bounds):
                        if fn == "running_sum":
                            res_v[a0:a1] = np.cumsum(vs[a0:a1])
                        else:
                            res_v[a0:a1] = np.fmax.accumulate(np.r_[-np.inf, vs[a0:a1]])[1:]
                        # The first error met in the group so far is carried on.
                        seen[a0:a1] = np.minimum.accumulate(epos[a0:a1])
                    res_e = np.where(seen < m, es[np.minimum(seen, m - 1)], 0)
                out_v[order] = res_v
                out_e[order] = res_e
            return out_v, out_e
        if k == "fn":
            name = c.payload
            args = [self._eval(x, entity) for x in c.children]
            if name in ("min", "max"):
                vs = np.vstack([a[0] for a in args])
                es = np.vstack([a[1] for a in args])
                v = vs.min(axis=0) if name == "min" else vs.max(axis=0)
                e = es[np.argmax(es != 0, axis=0), np.arange(n)] if n else np.zeros(0, dtype=np.int32)
                return v, e
            if name == "if":
                (cv, ce), (av, ae), (bv, be) = args
                take = cv != 0
                return np.where(take, av, bv), np.where(ce != 0, ce, np.where(take, ae, be)).astype(np.int32)
            if name == "if_error":
                (av, ae), (bv, be) = args
                return np.where(ae != 0, bv, av), np.where(ae != 0, be, 0).astype(np.int32)
            if name == "is_error":
                av, ae = args[0]
                return (ae != 0).astype(float), np.zeros(n, dtype=np.int32)
            if name in ("round_up", "round_down", "round"):
                av, ae = args[0]
                d = args[1][0] if len(args) > 1 else np.zeros(n)
                m = np.power(10.0, d)
                f = {"round_up": np.ceil, "round_down": np.floor, "round": np.round}[name]
                return f(av * m - (1e-9 if name == "round_up" else 0)) / m, ae
            if name == "annuity_payment":
                (rv, re_), (nv, ne), (pv, pe), (fv, fe) = args
                e = np.where(re_ != 0, re_, np.where(ne != 0, ne, np.where(pe != 0, pe, fe)))
                with np.errstate(divide="ignore", invalid="ignore"):
                    g = np.power(1 + rv, nv)
                    pay = np.where(rv == 0, (pv - fv) / nv, (pv - fv / g) * rv / (1 - 1 / g))
                bad = (nv <= 0) & (e == 0)
                if bad.any():
                    e = np.where(bad, self._eid("annuity_payment needs a positive number of periods", entity, self._rule.rule.field), e)
                return pay, e.astype(np.int32)
            if name == "abs":
                av, ae = args[0]
                return np.abs(av), ae
            if name in ("sin", "cos"):
                av, ae = args[0]
                return (np.sin if name == "sin" else np.cos)(av), ae
        raise ValueError(f"Unknown node {k}")

    def _eid(self, message: str, entity: str, field: str) -> int:
        info = ErrorInfo(message, entity, field)
        if info not in self._error_ids:
            self.error_table.append(info)
            self._error_ids[info] = len(self.error_table)
        return self._error_ids[info]

    def _build_dependents(self):
        dep: dict[tuple[str, str], set] = {}
        for key, cr in self.compiler.rules.items():
            for r in cr.reads:
                dep.setdefault(r, set()).add(key)
        return dep

    def _closure(self, start: set) -> set:
        out, stack = set(), list(start)
        while stack:
            x = stack.pop()
            if x in self.compiler.rules and x not in out:
                out.add(x)
            for d in self._dependents.get(x, ()):
                if d not in out:
                    out.add(d)
                    stack.append(d)
        return out

    def _mark(self, key) -> None:
        if self._dirty is not None:
            self._dirty.add(key)
        # _dirty None already means a full recalculation is pending

    def _log(self, action, entity, name, key, old, new, author, reason) -> None:
        self.audit.append({"at": datetime.now(UTC).isoformat(timespec="seconds"), "action": action,
                           "entity": entity, "field": name, "key": key, "old": old, "new": new,
                           "author": author, "reason": reason})


@dataclass(frozen=True)
class CellError:
    info: ErrorInfo

    def __repr__(self) -> str:
        return f"#ERROR({self.info.message})"


def _fields_in(c: C):
    if c.kind in ("field", "text"):
        yield c.payload
    for ch in c.children:
        if c.kind not in ("gather", "single", "agg"):
            yield from _fields_in(ch)


def _num(x, default: float | None = None) -> float:
    if x is None or x == "":
        return float("nan") if default is None else float(default)
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


__all__ = ["CellError", "ErrorInfo", "Model", "Override", "OverrideError", "format_unit"]

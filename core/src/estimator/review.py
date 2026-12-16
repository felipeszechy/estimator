"""Reviewing an estimate: why the total moved between two versions (a waterfall of the changes, and the cost
by level before and after), and what each override does to the total.

Both are long on a very large model (a model is built and recalculated many times), so the server runs them
on their own thread with progress; nothing here touches the project itself."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .domain.project import CROSS
from .engine import Model
from .engine.runtime import CellError

OUTPUTS = ("total_cost", "sell_value")


class Cancelled(Exception):
    pass


def _totals(m: Model) -> dict[str, float | None]:
    out = {}
    for f in OUTPUTS:
        v = m.value("Totals", f)
        out[f] = None if isinstance(v, CellError) else float(v)
    return out


def _label(m: Model, entity: str, field: str | None = None) -> str:
    from .server import humanise, humanise_entity
    if field is None:
        return humanise_entity(entity)
    spec = m.schema[entity].fields.get(field)
    return f"{humanise_entity(entity)}: {(spec.label if spec and spec.label else humanise(field))}"


def _by_key(rows: list[dict], entity: str) -> dict[str, dict]:
    return {str(r.get("key", entity)): r for r in rows}


def _groups(m: Model, a: dict, b: dict) -> list[dict]:
    """The changes from document a to b, in groups a reviewer recognises: one per input column changed, one per
    table whose rows were added or taken out, one for the overrides. Groups are applied in this order."""
    da, db = a.get("data", {}), b.get("data", {})
    order = list(m.schema.entities)
    structural, values = [], []
    for ent in sorted(set(da) | set(db), key=lambda e: order.index(e) if e in order else 999):
        ra, rb = _by_key(da.get(ent, []), ent), _by_key(db.get(ent, []), ent)
        gone, new = ra.keys() - rb.keys(), rb.keys() - ra.keys()
        if gone or new:
            words = [f"{len(new)} added" if new else "", f"{len(gone)} taken out" if gone else ""]
            structural.append({"label": f"{_label(m, ent) if ent in m.schema.entities else ent} rows "
                                        f"({', '.join(w for w in words if w)})",
                               "kind": "rows", "entity": ent, "count": len(gone) + len(new)})
        by_field: dict[str, list] = {}
        for k in ra.keys() & rb.keys():
            if ra[k] == rb[k]:
                continue
            for f in (set(ra[k]) | set(rb[k])) - {"key"}:
                if ra[k].get(f) != rb[k].get(f):
                    by_field.setdefault(f, []).append((k, rb[k].get(f)))
        for f in sorted(by_field):
            spec = m.schema[ent].fields.get(f) if ent in m.schema.entities else None
            values.append({"label": _label(m, ent, f) if spec else f"{ent}: {f}", "entity": ent, "field": f,
                           "kind": "numbers" if spec is not None and spec.kind == "input" and ent not in CROSS else "words",
                           "changes": by_field[f], "count": len(by_field[f])})
    oa = {(o["entity"], o["field"], o["key"]): o for o in a.get("overrides", [])}
    ob = {(o["entity"], o["field"], o["key"]): o for o in b.get("overrides", [])}
    n = sum(1 for k in oa.keys() | ob.keys() if k not in oa or k not in ob or oa[k]["value"] != ob[k]["value"])
    out = structural + values
    if n:
        out.append({"label": f"Overrides ({n} changed)", "kind": "overrides", "count": n})
    return out


def _document(a: dict, b: dict, done: list[dict]) -> dict:
    """Document a with the groups done so far taken from b."""
    rows_done = {g["entity"] for g in done if g["kind"] == "rows"}
    fields_done: dict[str, set[str]] = {}
    for g in done:
        if g["kind"] in ("numbers", "words"):
            fields_done.setdefault(g["entity"], set()).add(g["field"])
    doc = {"meta": b.get("meta", {}), "sor": b.get("sor", []), "data": {},
           "overrides": b.get("overrides", []) if any(g["kind"] == "overrides" for g in done) else a.get("overrides", [])}
    da, db = a.get("data", {}), b.get("data", {})
    for ent in set(da) | set(db):
        ra, rb = _by_key(da.get(ent, []), ent), _by_key(db.get(ent, []), ent)
        keys = list(rb) if ent in rows_done else list(ra)
        out = []
        for k in keys:
            r2 = dict(ra.get(k) or rb[k])
            if k in rb:
                for f in fields_done.get(ent, ()):
                    if rb[k].get(f) is None:
                        r2.pop(f, None)
                    else:
                        r2[f] = rb[k][f]
            out.append(r2)
        doc["data"][ent] = out
    return doc


def _direct_cost_by_block(m: Model) -> np.ndarray:
    bq = m.tables["BlockQuantity"]
    out = np.zeros(m.tables["Block"].n)
    b = np.asarray(bq.refs["block"])
    ok = b >= 0
    for f in ("load_and_haul_cost", "drill_and_blast_cost"):
        if f in m.schema["BlockQuantity"].fields:
            v, e = m.column("BlockQuantity", f)
            v = np.where((np.asarray(e) != 0) | ~np.isfinite(v), 0.0, v)
            np.add.at(out, b[ok], v[ok])
    return out


def cost_by_level(m: Model) -> dict[str, dict[str, float]]:
    """Direct cost (load and haul, drill and blast) of the scheduled items, by each level and attribute used."""
    from .mineplan import ATTRIBUTES, block_attribute
    m._ensure_current()
    cost = _direct_cost_by_block(m)
    out = {}
    for name in ATTRIBUTES:
        vals = block_attribute(m, name)
        if not any(vals):
            continue
        acc: dict[str, float] = {}
        for v, c in zip(vals, cost, strict=True):
            acc[v] = acc.get(v, 0.0) + float(c)
        out[name] = acc
    return out


def waterfall(doc_a: dict, doc_b: dict, progress: Callable[[int, int], bool] | None = None) -> dict:
    """Walk from version a to version b one group of changes at a time and record how each moves the total
    cost and sell value. The order is fixed (rows, then input columns in table order, then overrides); an
    interaction between groups lands on the later one."""
    from .store import model_from_document
    m = model_from_document(doc_a)
    groups = _groups(m, doc_a, doc_b)
    total = len(groups) + 2

    def tick(i: int) -> None:
        if progress and not progress(i, total):
            raise Cancelled()
    tick(1)
    start = _totals(m)
    levels_a = cost_by_level(m)
    steps = []
    done: list[dict] = []
    prev = start
    for i, g in enumerate(groups):
        done.append(g)
        if g["kind"] == "numbers" and all(k in m.tables[g["entity"]].index for k, _ in g["changes"]):
            for k, v in g["changes"]:
                m.set_input(g["entity"], k, g["field"], v)
            m.calculate()
        else:
            m = model_from_document(_document(doc_a, doc_b, done))
        now = _totals(m)
        steps.append({"label": g["label"], "kind": g["kind"], "count": g["count"],
                      **{f"{f}_change": None if now[f] is None or prev[f] is None else now[f] - prev[f] for f in OUTPUTS}})
        prev = now
        tick(i + 2)
    # The last step must land on b exactly: whatever is left (the order of rows, rounding) is shown as such.
    final_model = model_from_document(doc_b)
    final = _totals(final_model)
    rest = {f: None if final[f] is None or prev[f] is None else final[f] - prev[f] for f in OUTPUTS}
    if any(v is not None and abs(v) > 0.5 for v in rest.values()):
        steps.append({"label": "Row order and rounding", "kind": "rest", "count": 0,
                      **{f"{f}_change": rest[f] for f in OUTPUTS}})
    levels_b = cost_by_level(final_model)
    tick(total)
    levels = []
    for name in sorted(set(levels_a) | set(levels_b)):
        xa, xb = levels_a.get(name, {}), levels_b.get(name, {})
        rows = [{"value": v, "before": xa.get(v, 0.0), "after": xb.get(v, 0.0)} for v in sorted(set(xa) | set(xb))]
        levels.append({"name": name, "rows": rows})
    return {"start": start, "end": final, "steps": steps, "levels": levels}


def override_impact(m: Model, overrides: list[dict], progress: Callable[[int, int], bool] | None = None,
                    start=None) -> dict:
    """For each override typed by the user: the value the model would calculate, the value typed, and how
    much the total cost and sell value move because of it (with every other override kept)."""
    from .sensitivity import _copy
    from .store import home_line
    r = start or _copy(m)   # start: a copy taken beforehand, so the work can run while the project changes
    c = r.m
    base = _totals(c)
    out = []
    n = len(overrides)
    for i, o in enumerate(overrides):
        ent, f, k = o["entity"], o["field"], o["key"]
        lines = [(ent, k)]
        hl = home_line(c, ent, k, f)
        if hl:
            lines.append(hl)
        saved = []
        for e2, k2 in lines:
            ov = c.overrides.get((e2, f), {}).pop(k2, None)
            if ov is not None:
                saved.append((e2, k2, ov))
                c._mark((e2, f))
        c.calculate()
        t = c.tables[ent]
        idx = t.index.get(k)
        calc = None
        if idx is not None:
            v, e = c.column(ent, f)
            calc = None if e[idx] else float(v[idx])
        without = _totals(c)
        for e2, k2, ov in saved:
            c.overrides.setdefault((e2, f), {})[k2] = ov
            c._mark((e2, f))
        out.append({"entity": ent, "field": f, "key": k, "label": _label(c, ent, f), "typed": o["value"],
                    "calculated": calc, "reason": o.get("reason", ""), "author": o.get("author", ""),
                    "set_at": o.get("set_at", ""),
                    **{f"{x}_impact": None if base[x] is None or without[x] is None else base[x] - without[x]
                       for x in OUTPUTS}})
        if progress and not progress(i + 1, n):
            raise Cancelled()
    c.calculate()
    out.sort(key=lambda x: -abs(x["total_cost_impact"] or 0))
    return {"base": base, "overrides": out}


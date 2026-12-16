"""Mine Plan: the blocks (physical) and the mining schedule (time) in one view.

Rows are blocks with their physical attributes and block results; columns are periods with one
measure of the schedule (volume, hours, cost...). Results that follow time rather than blocks
(equipment on site, manning, indirects, support equipment) are given by period alongside, so the
two sides of the estimate can be read and filtered together. Everything is read from the current
model, so the view can never disagree with the estimate.
"""

from __future__ import annotations

import math

import numpy as np

from .engine import Model

# Block attributes that can filter and group the blocks, and where each one is read. The first eight are the
# levels of a schedule item, from the widest to the finest; a client uses only some of them, and a level no item
# fills is left out of the lists, so a model only shows the levels it has.
LEVELS = ("project", "mine", "pit", "stage", "bench", "block_name", "material_class", "weathering")
ATTRIBUTES: dict[str, tuple[str, str]] = {
    "project": ("Project", "Block.project"), "mine": ("Site", "Block.mine"), "pit": ("Pit", "Block.pit"),
    "stage": ("Stage", "Block.stage"), "bench": ("Bench", "Block.bench"), "block_name": ("Block", "Block.block_name"),
    "material_class": ("Material", "MaterialType.material_class"), "weathering": ("Weathering", "MaterialType.weathering"),
    "material": ("Material Type", "Block.material"), "destination": ("Destination", "Block.destination"),
    "fleet": ("Fleet", "Block.fleet"), "blast_pattern": ("Blast Pattern", "Block.blast_pattern"),
    "presplit_design": ("Pre-split Design", "Block.presplit_design"),
}
# Period results that do not depend on blocks: shown by period beside the block schedule.
TIME_BASED = ("equipment_units", "headcount", "equipment_fixed_cost", "equipment_mobilisation_cost",
              "manning_cost", "support_equipment_cost", "misc_cost", "indirect_cost", "establishment_cost",
              "fixed_cost", "total_cost")
# Fleet results by period, shown fleet by fleet under the schedule.
FLEET_TIME = ("volume", "loader_hours", "truck_hours", "average_loaders", "average_trucks", "load_and_haul_cost")


def _num(x: float) -> float | None:
    return None if math.isnan(x) or math.isinf(x) else float(x)


def _text(m: Model, entity: str, name: str) -> list[str]:
    t = m.tables[entity]
    if name in t.texts:
        return list(t.texts[name])
    if name in t.ref_keys:
        return list(t.ref_keys[name])
    return [""] * t.n


def block_attribute(m: Model, name: str) -> list[str]:
    """One attribute of every block (a level such as pit or bench, or its material's class), by block row."""
    label_where = ATTRIBUTES.get(name)
    if not label_where:
        raise ValueError(f"No attribute '{name}'")
    entity, fld = label_where[1].split(".")
    vals = _text(m, entity, fld)
    if entity == "Block":
        return vals
    mat = m.tables["Block"].refs.get("material")
    if mat is None:
        m._ensure_current()
        mat = m.tables["Block"].refs["material"]
    return [vals[j] if j >= 0 else "" for j in np.asarray(mat)]


def rows_where(m: Model, entity: str, where: dict[str, list[str]]) -> np.ndarray:
    """Rows of Block or BlockQuantity whose block has, for every attribute named, one of the values given."""
    blocks = m.tables["Block"]
    keep = np.ones(blocks.n, dtype=bool)
    for name, values in where.items():
        if values:
            allowed = set(values)
            keep &= np.fromiter((v in allowed for v in block_attribute(m, name)), dtype=bool, count=blocks.n)
    if entity == "Block":
        return keep
    if entity == "BlockQuantity":
        b = np.asarray(m.tables["BlockQuantity"].refs["block"])
        return np.where(b >= 0, keep[np.clip(b, 0, None)], False)
    raise ValueError(f"Only Block and Block Quantity drivers can be limited to some items, not {entity}")


def _field(m: Model, entity: str, name: str) -> dict:
    f = m.schema[entity].fields[name]
    return {"field": name, "label": f.label or name.replace("_", " ").capitalize(), "unit": f.unit,
            "input": f.kind == "input" and not f.derived}


def _numeric(m: Model, entity: str) -> list[str]:
    return [f.name for f in m.schema[entity].fields.values() if f.kind in ("input", "calc") and not f.derived]


def build_mine_plan(m: Model, measure: str = "volume", block_fields: tuple[str, ...] = (),
                    time_fields: tuple[str, ...] = ()) -> dict:
    m._ensure_current()
    blocks, bq, periods = m.tables["Block"], m.tables["BlockQuantity"], m.tables["Period"]
    numbers = m.column("Period", "number")[0]
    order = np.argsort(numbers, kind="stable")
    col_of = {int(p): c for c, p in enumerate(order)}
    measures = _numeric(m, "BlockQuantity")
    if measure not in measures:
        measure = "volume"

    # Attributes of each block, following the material reference where needed.
    mat = blocks.refs["material"]
    attrs: dict[str, list[str]] = {}
    for name, (_, where) in ATTRIBUTES.items():
        entity, fld = where.split(".")
        vals = _text(m, entity, fld)
        attrs[name] = vals if entity == "Block" else [vals[i] if i >= 0 else "" for i in mat]

    values, errors = m.column("BlockQuantity", measure)
    grid = np.full((blocks.n, periods.n), np.nan)
    bad = np.zeros((blocks.n, periods.n), dtype=bool)
    qkey: list[list[list[str]]] = [[[] for _ in range(periods.n)] for _ in range(blocks.n)]
    bi, pi = bq.refs["block"], bq.refs["period"]
    for r in range(bq.n):
        if bi[r] < 0 or pi[r] < 0:
            continue
        c = col_of[int(pi[r])]
        prev = grid[bi[r], c]
        grid[bi[r], c] = values[r] if np.isnan(prev) else prev + values[r]
        bad[bi[r], c] |= bool(errors[r])
        qkey[bi[r]][c].append(bq.keys[r])

    wanted = [f for f in block_fields if f in m.schema["Block"].fields] or \
        ["volume", "truck_cycle_time", "loaded_haul_distance", "load_and_haul_rate", "drill_and_blast_rate"]
    bcols = {}
    for f in wanted:
        spec = m.schema["Block"].fields[f]
        if spec.kind in ("input", "calc"):
            v, e = m.column("Block", f)
            bcols[f] = [None if e[i] else _num(v[i]) for i in range(blocks.n)]

    # The block results of every fleet (a block can be loaded by any fleet; the home fleet gives the block's own).
    bf = m.tables["BlockFleet"]
    fleets = m.tables["Fleet"]
    bf_fields = m.schema["BlockFleet"].fields
    per_fleet: dict[str, list[dict[str, float | None]]] = {}
    fb, ff = bf.refs["block"], bf.refs["fleet"]
    for f in bcols:
        if f in bf_fields and bf_fields[f].kind == "calc":
            v, e = m.column("BlockFleet", f)
            out: list[dict[str, float | None]] = [{} for _ in range(blocks.n)]
            for r in range(bf.n):
                if fb[r] >= 0 and ff[r] >= 0:
                    out[fb[r]][fleets.keys[ff[r]]] = None if e[r] else _num(v[r])
            per_fleet[f] = out
    # The fleets each block is scheduled with: its own, or another one typed on a schedule row.
    fleet_texts = _text(m, "BlockQuantity", "fleet") if "fleet" in m.schema["BlockQuantity"].fields else [""] * bq.n
    sched_fleets: list[set[str]] = [set() for _ in range(blocks.n)]
    for r in range(bq.n):
        if bi[r] >= 0:
            sched_fleets[bi[r]].add(fleet_texts[r] or attrs["fleet"][bi[r]])

    rows = [{
        "key": blocks.keys[i],
        "fleets": sorted(x for x in sched_fleets[i] if x),
        "fleet_fields": {f: per_fleet[f][i] for f in per_fleet},
        "attrs": {a: attrs[a][i] for a in ATTRIBUTES},
        "fields": {f: bcols[f][i] for f in bcols},
        "values": [None if bad[i, c] else _num(grid[i, c]) for c in range(periods.n)],
        "errors": [int(c) for c in np.nonzero(bad[i])[0]],
        "quantity_keys": qkey[i],
    } for i in range(blocks.n)]

    time_based = []
    period_fields = m.schema["Period"].fields
    for f in [x for x in time_fields if x in period_fields] or TIME_BASED:
        if f in period_fields and period_fields[f].kind in ("input", "calc"):
            v, e = m.column("Period", f)
            time_based.append({**_field(m, "Period", f), "values": [None if e[p] else _num(v[p]) for p in order]})

    fp = m.tables["FleetPeriod"]
    fp_fields = m.schema["FleetPeriod"].fields
    fpf, fpp = fp.refs["fleet"], fp.refs["period"]
    fleet_time = []
    for k in range(fleets.n):
        items = []
        for f in FLEET_TIME:
            if f not in fp_fields:
                continue
            v, e = m.column("FleetPeriod", f)
            vals: list[float | None] = [None] * periods.n
            keys: list[str | None] = [None] * periods.n
            for r in np.nonzero(fpf == k)[0]:
                if fpp[r] >= 0:
                    c = col_of[int(fpp[r])]
                    vals[c] = None if e[r] else _num(v[r])
                    keys[c] = fp.keys[r]
            items.append({**_field(m, "FleetPeriod", f), "values": vals, "keys": keys})
        fleet_time.append({"fleet": fleets.keys[k], "name": fleets.texts["name"][k] if "name" in fleets.texts else fleets.keys[k],
                           "rows": items})

    return {
        "measure": _field(m, "BlockQuantity", measure),
        "measures": [_field(m, "BlockQuantity", f) for f in measures if f not in ("share",)],
        "block_fields": [_field(m, "Block", f) for f in wanted if f in bcols],
        "available_block_fields": [_field(m, "Block", f) for f in _numeric(m, "Block")],
        "attributes": [{"name": a, "label": lab, "level": a in LEVELS, "used": any(attrs[a])}
                       for a, (lab, _) in ATTRIBUTES.items()],
        "periods": [{"key": periods.keys[p], "label": periods.texts["label"][p], "phase": periods.texts["phase"][p],
                     "number": _num(numbers[p])} for p in order],
        "rows": rows,
        "time_based": time_based,
        "fleets": [{"key": fleets.keys[k], "name": fleet_time[k]["name"]} for k in range(fleets.n)],
        "fleet_time": fleet_time,
        "available_time_fields": [_field(m, "Period", f) for f, x in period_fields.items()
                                  if x.kind == "calc" and f not in ("is_last",)],
    }


# The Model View on very large models (tens of thousands of items, a hundred periods): the same content as
# build_mine_plan, but as columns of numbers in binary, so neither side builds or parses millions of JSON values.
# Layout: b"MV01", uint32 length of a JSON header, the header, then each buffer 8-byte aligned; the header's
# "buffers" gives each one's offset, type and length.
def _from_items(m: Model, f: str) -> str:
    """The schedule field a period total adds up, when it is a plain sum of the schedule by period (then the
    total can be worked out again for the items shown); '' otherwise."""
    import re
    r = m.compiler.rules.get(("Period", f))
    if not r:
        return ""
    got = re.fullmatch(r"\s*sum\(\s*BlockQuantity\.(\w+)\s+by\s+period\s*\)\s*", r.rule.text.split("=", 1)[-1])
    return got.group(1) if got else ""


def build_mine_plan_binary(m: Model, measure: str = "volume", block_fields: tuple[str, ...] = (),
                           time_fields: tuple[str, ...] = (), fleets: bool = False, have: str = "",
                           item_time: bool = False) -> bytes:
    """The Model View's data as typed columns. The part that changes only with the rows (keys, attributes,
    where each schedule row sits) carries a tag: a client that already has it (have) is sent the rest only."""
    import hashlib
    import json
    import struct

    m._ensure_current()
    blocks, bq, periods, fl = m.tables["Block"], m.tables["BlockQuantity"], m.tables["Period"], m.tables["Fleet"]
    numbers = m.column("Period", "number")[0]
    order = np.argsort(numbers, kind="stable")
    col_of = np.empty(periods.n, dtype=np.int32)
    col_of[order] = np.arange(periods.n, dtype=np.int32)
    measures = _numeric(m, "BlockQuantity")
    if measure not in measures:
        measure = "volume"
    bufs: dict[str, np.ndarray] = {}

    # A block loaded in some periods by another fleet than its own gets a row of its own for that fleet
    # (key "block|fleet"), under that fleet: its schedule cells, and its calculations as that fleet loads it.
    bi, pi = np.asarray(bq.refs["block"]), np.asarray(bq.refs["period"])
    ok = (bi >= 0) & (pi >= 0)
    row_of = bi.astype(np.int32).copy()
    split: list[tuple[int, str]] = []
    if "fleet" in m.schema["BlockQuantity"].fields:
        own = np.asarray(_text(m, "Block", "fleet"), dtype=object)
        ft = np.asarray(_text(m, "BlockQuantity", "fleet"), dtype=object)
        other = ok & (ft != "") & (ft != own[np.clip(bi, 0, None)])
        at: dict[tuple[int, str], int] = {}
        for r in np.nonzero(other)[0]:
            pair = (int(bi[r]), str(ft[r]))
            if pair not in at:
                at[pair] = blocks.n + len(split)
                split.append(pair)
            row_of[r] = at[pair]
    sb = np.array([b for b, _ in split], dtype=np.int64)
    n_rows = blocks.n + len(split)

    # Attributes, each as a dictionary of its values and a code per item.
    mat = np.asarray(blocks.refs["material"])
    attributes = []
    for name, (label, where) in ATTRIBUTES.items():
        entity, fld = where.split(".")
        vals = _text(m, entity, fld)
        extra = {f for _, f in split} if name == "fleet" else set()
        uniq = sorted(set(vals) | {""} | extra)
        idx = {v: i for i, v in enumerate(uniq)}
        codes = np.fromiter((idx[v] for v in vals), dtype=np.int32, count=len(vals))
        if entity != "Block":
            blank = idx[""]
            codes = np.where(mat >= 0, codes[np.clip(mat, 0, None)] if len(codes) else blank, blank).astype(np.int32)
        if split:
            more = np.array([idx[f] for _, f in split], dtype=np.int32) if name == "fleet" else codes[sb]
            codes = np.concatenate([codes, more]).astype(np.int32)
        bufs[f"attr:{name}"] = codes
        attributes.append({"name": name, "label": label, "level": name in LEVELS,
                           "used": bool(np.any(codes != idx[""])), "values": uniq})

    # The schedule, one entry per schedule row: item, period column, value, error.
    values, errors = m.column("BlockQuantity", measure)
    rows_idx = np.nonzero(ok)[0].astype(np.int32)
    bufs["s:row"] = row_of[ok].astype(np.int32)
    bufs["s:col"] = col_of[pi[ok]].astype(np.int32)
    v = np.asarray(values, dtype=np.float64)[ok]
    bufs["s:val"] = np.where(np.isfinite(v), v, 0.0)
    bufs["s:err"] = (np.asarray(errors)[ok] != 0).astype(np.uint8)
    bufs["s:bq"] = rows_idx

    # Every row now carries one fleet; kept for clients that read it.
    multi: dict[str, list[str]] = {}
    bf_at = [m.tables["BlockFleet"].index.get(f"{blocks.keys[b]}|{f}", -1) for b, f in split]

    # Item physicals and calculations, and each fleet's calculation side by side.
    wanted = [f for f in block_fields if f in m.schema["Block"].fields] or \
        ["volume", "truck_cycle_time", "loaded_haul_distance", "load_and_haul_rate", "drill_and_blast_rate"]
    shown = []
    bf = m.tables["BlockFleet"]
    bf_fields = m.schema["BlockFleet"].fields
    fb, ff = np.asarray(bf.refs["block"]), np.asarray(bf.refs["fleet"])
    good = (fb >= 0) & (ff >= 0)
    per_fleet = []
    for f in wanted:
        spec = m.schema["Block"].fields[f]
        if spec.kind not in ("input", "calc"):
            continue
        v, e = m.column("Block", f)
        v = np.asarray(v, dtype=np.float64)
        col = np.where((np.asarray(e) != 0) | ~np.isfinite(v), np.nan, v)
        by_fleet = f in bf_fields and bf_fields[f].kind == "calc"
        if by_fleet and (split or fleets):
            fv, fe = m.column("BlockFleet", f)
            fv = np.where((np.asarray(fe) != 0) | ~np.isfinite(fv), np.nan, np.asarray(fv, dtype=np.float64))
        if split:
            # A block's row for another fleet shows the block as that fleet loads it.
            more = np.array([fv[i] if i >= 0 else np.nan for i in bf_at]) if by_fleet else col[sb]
            col = np.concatenate([col, more])
        bufs[f"f:{f}"] = col
        shown.append(f)
        if fleets and by_fleet:
            for k in range(fl.n):
                c = np.full(blocks.n, np.nan)
                sel = good & (ff == k)
                c[fb[sel]] = fv[sel]
                bufs[f"ff:{f}:{k}"] = np.concatenate([c, c[sb]]) if split else c
            per_fleet.append(f)

    time_based = []
    period_fields = m.schema["Period"].fields
    for f in [x for x in time_fields if x in period_fields] or TIME_BASED:
        if f in period_fields and period_fields[f].kind in ("input", "calc"):
            v, e = m.column("Period", f)
            src = _from_items(m, f)
            time_based.append({**_field(m, "Period", f), "values": [None if e[p] else _num(v[p]) for p in order],
                               "from_items": src})
            # The schedule rows' own figures, in the order of the schedule entries above, so the client can add
            # up the items it shows when filters narrow them.
            if item_time and src and f"t:{src}" not in bufs:
                tv, te = m.column("BlockQuantity", src)
                tv = np.asarray(tv, dtype=np.float64)[rows_idx]
                bufs[f"t:{src}"] = np.where((np.asarray(te)[rows_idx] != 0) | ~np.isfinite(tv), 0.0, tv)
    fp = m.tables["FleetPeriod"]
    fp_fields = m.schema["FleetPeriod"].fields
    fpf, fpp = np.asarray(fp.refs["fleet"]), np.asarray(fp.refs["period"])
    fleet_time = []
    cols = {f: m.column("FleetPeriod", f) for f in FLEET_TIME if f in fp_fields}
    for k in range(fl.n):
        items = []
        rs = [r for r in np.nonzero(fpf == k)[0] if fpp[r] >= 0]
        for f, (v, e) in cols.items():
            vals: list[float | None] = [None] * periods.n
            keys: list[str | None] = [None] * periods.n
            for r in rs:
                c = int(col_of[fpp[r]])
                vals[c] = None if e[r] else _num(v[r])
                keys[c] = fp.keys[r]
            items.append({**_field(m, "FleetPeriod", f), "values": vals, "keys": keys})
        fleet_time.append({"fleet": fl.keys[k], "name": fl.texts["name"][k] if "name" in fl.texts else fl.keys[k],
                           "rows": items})

    header = {
        "n": n_rows, "keys": list(blocks.keys) + [f"{blocks.keys[b]}|{f}" for b, f in split],
        "split": [[b, f] for b, f in split],
        "measure": _field(m, "BlockQuantity", measure),
        "measures": [_field(m, "BlockQuantity", f) for f in measures if f not in ("share",)],
        "block_fields": [_field(m, "Block", f) for f in shown],
        "fleet_fields": per_fleet,
        "fleet_capable": [f for f in shown if f in bf_fields and bf_fields[f].kind == "calc"],
        "available_block_fields": [_field(m, "Block", f) for f in _numeric(m, "Block")],
        "attributes": attributes,
        "periods": [{"key": periods.keys[p], "label": periods.texts["label"][p], "phase": periods.texts["phase"][p],
                     "number": _num(numbers[p])} for p in order],
        "multi_fleet": multi,
        "time_based": time_based,
        "fleets": [{"key": fl.keys[k], "name": fleet_time[k]["name"]} for k in range(fl.n)],
        "fleet_time": fleet_time,
        "available_time_fields": [_field(m, "Period", f) for f, x in period_fields.items()
                                  if x.kind == "calc" and f not in ("is_last",)],
    }
    static_bufs = [k for k in bufs if k.startswith("attr:") or k in ("s:row", "s:col", "s:bq")]
    h = hashlib.sha1()
    for k in static_bufs:
        h.update(k.encode())
        h.update(np.ascontiguousarray(bufs[k]).tobytes())
    h.update(json.dumps([header["keys"], [a["values"] for a in attributes], header["periods"], header["split"]],
                        separators=(",", ":"), default=str).encode())
    header["static"] = h.hexdigest()[:16]
    if have and have == header["static"]:
        header["same"] = True
        for k in ("keys", "periods", "multi_fleet", "split"):
            header.pop(k)
        header["attributes"] = [{**a, "values": None} for a in attributes]
        for k in static_bufs:
            bufs.pop(k)
    layout, off, parts = {}, 0, []
    for name, arr in bufs.items():
        arr = np.ascontiguousarray(arr)
        b = arr.tobytes()
        layout[name] = {"offset": off, "type": arr.dtype.name, "length": int(arr.size)}
        pad = (-len(b)) % 8
        parts.append(b + b"\0" * pad)
        off += len(b) + pad
    header["buffers"] = layout
    hj = json.dumps(header, separators=(",", ":"), allow_nan=False, default=str).encode("utf-8")
    hj += b" " * ((-(8 + len(hj))) % 8)
    return b"MV01" + struct.pack("<I", len(hj)) + hj + b"".join(parts)

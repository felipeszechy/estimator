"""Import of haulage simulation results (travel times and distances by block).

Haul simulation tools export one row per source parcel with columns such as
Source.Mine, Source.Stage, Source.Bench, SourceParcel, Mining_volume,
HaulageResult.Times.LoadedTravel, HaulageResult.Times.UnloadedTravel and
HaulageResult.Distances.LoadedTravel. The header may be split over the first rows.

Each simulation row is matched to blocks by key, or by pit, stage, bench and material
class; where several simulation rows fall on one block their results are averaged,
weighted by volume. Nothing is guessed silently: unmatched rows and blocks without a
result are listed before anything changes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

COLUMNS: dict[str, tuple[str, ...]] = {
    "block": ("block", "blockkey", "key", "datafield"),
    "pit": ("sourcemine", "mine", "pit", "sourcepit"),
    "stage": ("sourcestage", "stage", "pushback"),
    "bench": ("sourcebench", "bench", "benchrl", "rl"),
    "material": ("sourceparcel", "parcel", "material", "materialclass"),
    "volume": ("miningvolume", "volume", "bcm"),
    "loaded_time": ("haulageresulttimesloadedtravel", "loadedtraveltime", "loadedtravel"),
    "unloaded_time": ("haulageresulttimesunloadedtravel", "unloadedtraveltime", "unloadedtravel", "emptytravel"),
    "loaded_distance": ("haulageresultdistancesloadedtravel", "loadedhauldistance", "loadeddistance"),
    "unloaded_distance": ("haulageresultdistancesunloadedtravel", "unloadedhauldistance", "unloadeddistance"),
}
RESULTS = {"loaded_time": "loaded_travel_time", "unloaded_time": "unloaded_travel_time",
           "loaded_distance": "loaded_haul_distance", "unloaded_distance": "unloaded_haul_distance"}


def _norm(v) -> str:
    return re.sub(r"[^a-z0-9]", "", str(v or "").lower())


def _same(a, b) -> bool:
    """Loose equality for names typed differently: 'Stg1' and 'Stage 1', '450' and '450.0'."""
    na, nb = _norm(a), _norm(b)
    if na == nb:
        return True
    xa, xb = _number(a), _number(b)
    if xa is not None and xb is not None:
        return xa == xb
    da, db = re.findall(r"\d+", str(a or "")), re.findall(r"\d+", str(b or ""))
    if da and db and [int(x) for x in da] == [int(x) for x in db]:
        letters_a, letters_b = re.sub(r"[^a-z]", "", na), re.sub(r"[^a-z]", "", nb)
        return not letters_a or not letters_b or letters_a[:2] == letters_b[:2]
    return False


def _number(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", "")) if isinstance(v, str) else float(v)
    except ValueError:
        return None


@dataclass
class SimRow:
    line: int
    attrs: dict[str, str]
    volume: float
    results: dict[str, float]


@dataclass
class HaulagePlan:
    rows: list[SimRow]
    columns: dict[str, str]
    distance_unit: str
    updates: dict[str, dict[str, float]] = field(default_factory=dict)
    unmatched: list[str] = field(default_factory=list)
    blocks_without: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def parse(table: list[list], distance_unit: str = "auto") -> HaulagePlan:
    if not table:
        raise ValueError("The file is empty")
    width = max(len(r) for r in table)
    cols: dict[str, int] = {}
    names: dict[str, str] = {}
    last_header = -1
    for ri, r in enumerate(table[:8]):
        for ci in range(width):
            v = r[ci] if ci < len(r) else None
            n = _norm(v)
            for key, aliases in COLUMNS.items():
                if key not in cols and n in aliases:
                    cols[key], names[key] = ci, str(v)
                    last_header = max(last_header, ri)
    if not any(k in cols for k in ("loaded_time", "unloaded_time", "loaded_distance")):
        raise ValueError("No travel time or distance columns found (for example HaulageResult.Times.LoadedTravel)")
    if "block" not in cols and not any(k in cols for k in ("bench", "stage", "pit")):
        raise ValueError("No column to match blocks by: a Block key, or Mine, Stage and Bench")
    rows = []
    for ri, r in enumerate(table[last_header + 1:], start=last_header + 2):
        def cell(k: str, r: list = r):
            return r[cols[k]] if k in cols and cols[k] < len(r) else None

        results = {k: x for k in RESULTS if (x := _number(cell(k))) is not None}
        if not results:
            continue
        attrs = {k: str(cell(k) or "").strip() for k in ("block", "pit", "stage", "bench", "material") if k in cols}
        if not any(attrs.values()):
            continue
        rows.append(SimRow(ri, attrs, _number(cell("volume")) or 0.0, results))
    plan = HaulagePlan(rows, names, distance_unit)
    dists = sorted(x.results[k] for x in rows for k in ("loaded_distance", "unloaded_distance") if k in x.results)
    if distance_unit == "auto":
        plan.distance_unit = "m" if dists and dists[len(dists) // 2] > 50 else "km"
        if dists:
            plan.warnings.append(f"Distances read as {'metres' if plan.distance_unit == 'm' else 'kilometres'} "
                                 f"(typical value {dists[len(dists) // 2]:,.1f})")
    return plan


def match(plan: HaulagePlan, blocks: list[dict], material_class: dict[str, str]) -> HaulagePlan:
    """Work out the new travel times and distances for each block, without changing anything."""
    by_key = {_norm(b["key"]): b for b in blocks}
    sums: dict[str, dict[str, list[float]]] = {}
    for s in plan.rows:
        if s.attrs.get("block") and _norm(s.attrs["block"]) in by_key:
            hits = [by_key[_norm(s.attrs["block"])]]
        else:
            hits = [b for b in blocks
                    if all(_same(s.attrs[k], b.get(k, "")) for k in ("pit", "stage", "bench") if s.attrs.get(k))
                    and (not s.attrs.get("material")
                         or _same(s.attrs["material"], material_class.get(str(b.get("material", "")), "")))]
        if not hits:
            plan.unmatched.append(f"Row {s.line}: " + ", ".join(f"{k} {v}" for k, v in s.attrs.items() if v))
            continue
        w = s.volume if s.volume > 0 else 1.0
        for b in hits:
            acc = sums.setdefault(b["key"], {})
            for k, v in s.results.items():
                if k.endswith("distance") and plan.distance_unit == "m":
                    v = v / 1000.0
                a = acc.setdefault(k, [0.0, 0.0])
                a[0] += v * w
                a[1] += w
    for key, acc in sums.items():
        plan.updates[key] = {RESULTS[k]: round(a[0] / a[1], 4) for k, a in acc.items() if a[1] > 0}
    plan.blocks_without = [b["key"] for b in blocks if b["key"] not in plan.updates]
    return plan


def apply(blocks: list[dict], plan: HaulagePlan) -> tuple[list[dict], list[dict]]:
    """New block rows and the list of changes (block, field, old, new)."""
    out, changes = [], []
    for b in blocks:
        new = dict(b)
        for f, v in plan.updates.get(b["key"], {}).items():
            if new.get(f) != v:
                changes.append({"block": b["key"], "field": f, "old": new.get(f), "new": v})
                new[f] = v
        out.append(new)
    return out, changes

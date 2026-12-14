"""Rate Builder: turns cost facts into the client's Schedule of Rates.

Each client item names the cost facts it recovers and the quantity it is paid on, by
attributes (source, scope, material class, destination, fleet), never by cell position.
Every cost fact must be recovered by exactly one item; the checks enforce it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .engine import Model

COST_SOURCES = ("load_and_haul", "drill_and_blast", "labour", "indirect", "establishment")
# Earlier files called the labour source "staff".
SOURCE_ALIASES = {"staff": "labour"}
QUANTITY_SOURCES = ("volume", "wet_mass", "blasted_volume", "operating_months", "lump_sum")
FILTERS = ("scope", "material_class", "destination", "fleet", "pit", "department")


@dataclass
class Facts:
    """Cost facts at their natural grain, with attributes, read from a current model."""
    source: str
    cost: np.ndarray
    attrs: dict[str, list[str]]
    measures: dict[str, np.ndarray] = field(default_factory=dict)


def _texts(m: Model, entity: str, name: str, idx: np.ndarray | None = None) -> list[str]:
    vals = m.tables[entity].texts.get(name) or m.tables[entity].ref_keys.get(name) or [""] * m.tables[entity].n
    return list(vals) if idx is None else [vals[i] for i in idx]


def collect_facts(m: Model) -> dict[str, Facts]:
    m._ensure_current()
    t = m.tables
    bq = t["BlockQuantity"]
    bidx = bq.refs["block"]
    blk = t["Block"]
    mat_idx = blk.refs["material"][bidx]
    block_attrs = {
        "material_class": [t["MaterialType"].texts["material_class"][i] for i in mat_idx],
        "destination": _texts(m, "Block", "destination", bidx),
        "fleet": _texts(m, "Block", "fleet", bidx),
        "pit": _texts(m, "Block", "pit", bidx),
        "scope": [""] * bq.n, "department": [""] * bq.n,
    }
    measures = {k: m.column("BlockQuantity", k)[0] for k in ("volume", "wet_mass", "blasted_volume")}
    facts = {
        "load_and_haul": Facts("load_and_haul", m.column("BlockQuantity", "load_and_haul_cost")[0], block_attrs, measures),
        "drill_and_blast": Facts("drill_and_blast", m.column("BlockQuantity", "drill_and_blast_cost")[0], block_attrs, measures),
    }
    lp = t["LabourPeriod"]
    pos = lp.refs["position"]
    facts["labour"] = Facts("labour", m.column("LabourPeriod", "cost")[0],
                            {"scope": _texts(m, "Labour", "scope", pos),
                             "department": _texts(m, "Labour", "department", pos)})
    ip = t["IndirectPeriod"]
    item = ip.refs["item"]
    facts["indirect"] = Facts("indirect", m.column("IndirectPeriod", "cost")[0],
                              {"scope": _texts(m, "IndirectItem", "scope", item),
                               "department": _texts(m, "IndirectItem", "department", item)})
    ep = t["EstablishmentPeriod"]
    item = ep.refs["item"]
    facts["establishment"] = Facts("establishment", m.column("EstablishmentPeriod", "cost")[0],
                                   {"scope": _texts(m, "EstablishmentItem", "scope", item)})
    return facts


def _mask(f: Facts, spec: dict) -> np.ndarray:
    mask = np.ones(len(f.cost), dtype=bool)
    for k in FILTERS:
        if spec.get(k):
            vals = f.attrs.get(k)
            if vals is None:
                return np.zeros(len(f.cost), dtype=bool)
            wanted = {w.strip() for w in str(spec[k]).split(",")}  # "F1, F2" means either
            mask &= np.array([v in wanted for v in vals], dtype=bool)
    return mask


@dataclass
class RateLine:
    code: str
    description: str
    unit: str
    quantity: float
    cost: float
    cost_rate: float
    sell_rate: float
    amount: float
    error: str = ""


def build_rates(m: Model, items: list[dict]) -> tuple[list[RateLine], dict]:
    """Rates for every client item, and how many times each cost fact was recovered."""
    facts = collect_facts(m)
    sell_factor = float(m.value("MarkupSet", "sell_factor"))
    used = {k: np.zeros(len(f.cost), dtype=int) for k, f in facts.items()}
    operating_months = float(sum(mo for mo, ph in zip(m.tables["Period"].numbers["months"],
                                                      m.tables["Period"].texts["phase"], strict=False) if ph == "Operations"))
    lines = []
    for it in items:
        cost = 0.0
        err = ""
        for spec in it.get("cost", []):
            src = SOURCE_ALIASES.get(spec.get("source"), spec.get("source"))
            if src not in facts:
                err = f"Unknown cost source '{src}'"
                continue
            mask = _mask(facts[src], spec)
            cost += float(facts[src].cost[mask].sum())
            used[src] += mask
        q = it.get("quantity", {})
        qs = q.get("source")
        if qs == "lump_sum":
            qty = 1.0
        elif qs == "operating_months":
            qty = operating_months
        elif qs in ("volume", "wet_mass", "blasted_volume"):
            mask = _mask(facts["load_and_haul"], q)
            qty = float(facts["load_and_haul"].measures[qs][mask].sum())
        else:
            qty, err = 0.0, err or f"Unknown quantity source '{qs}'"
        cost_rate = cost / qty if qty else float("nan")
        if not qty and not err:
            err = "Quantity is zero"
        sell_rate = cost_rate * sell_factor
        lines.append(RateLine(it["code"], it.get("description", ""), it.get("unit", ""), qty, cost, cost_rate,
                              sell_rate, sell_rate * qty if qty else 0.0, err))
    coverage = {}
    for k, f in facts.items():
        counts = used[k]
        coverage[k] = {"total": float(f.cost.sum()), "unrecovered": float(f.cost[counts == 0].sum()),
                       "recovered_twice": float(f.cost[counts > 1].sum())}
    return lines, coverage

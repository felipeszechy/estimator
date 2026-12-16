"""Rate Builder: turns cost facts into the client's Schedule of Rates.

Each client item names the cost facts it recovers and the quantity it is paid on, by
attributes (source, scope, material class, destination, fleet), never by cell position.
Every cost fact must be recovered by exactly one item; the checks enforce it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .engine import Model

COST_SOURCES = ("load_and_haul", "drill_and_blast", "labour", "indirect", "establishment", "equipment_fixed",
                "equipment_mobilisation", "equipment_demobilisation", "support_equipment", "miscellaneous")
# Earlier files called the labour source "staff".
SOURCE_ALIASES = {"staff": "labour"}
# Which margin each cost source carries, as Period.sell_value splits them.
COST_KIND = {"load_and_haul": "variable", "drill_and_blast": "variable", "miscellaneous": "variable",
             "labour": "fixed", "indirect": "fixed", "support_equipment": "fixed", "equipment_fixed": "fixed",
             "establishment": "establishment", "equipment_mobilisation": "establishment",
             "equipment_demobilisation": "establishment"}
QUANTITY_SOURCES = ("volume", "wet_mass", "dry_mass", "rom_ore_volume", "rom_ore_mass", "blasted_volume", "drill_metres", "drill_holes", "explosive_mass",
                    "loader_hours", "truck_hours", "haul_volume", "operating_months", "lump_sum", "misc_quantity",
                    "position_months", "labour_hours", "equipment_hours", "units_mobilised", "units_demobilised",
                    "equipment_months")
FILTERS = ("scope", "material_class", "weathering", "destination", "fleet", "project", "mine", "pit", "stage", "bench", "block_name", "blast_pattern",
           "block", "department", "group", "activity", "position", "equipment", "item", "period")
# Numeric filters: a range of bench RL, inclusive at both ends.
RANGES = {"rl_min": ("bench", 1), "rl_max": ("bench", -1)}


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


def _keys(m: Model, entity: str, idx: np.ndarray) -> list[str]:
    keys = m.tables[entity].keys
    return [keys[i] if i >= 0 else "" for i in idx]


def _col(m: Model, entity: str, name: str) -> np.ndarray:
    v, err = m.column(entity, name)
    return np.where(np.asarray(err, dtype=bool), 0.0, np.asarray(v, dtype=float))


def collect_facts(m: Model) -> dict[str, Facts]:
    m._ensure_current()
    t = m.tables
    bq = t["BlockQuantity"]
    bidx = bq.refs["block"]
    blk = t["Block"]
    mat_idx = blk.refs["material"][bidx]
    block_attrs = {
        "material_class": [t["MaterialType"].texts["material_class"][i] for i in mat_idx],
        "weathering": [t["MaterialType"].texts["weathering"][i] for i in mat_idx],
        "destination": _texts(m, "Block", "destination", bidx),
        "fleet": _texts(m, "Block", "fleet", bidx),
        "project": _texts(m, "Block", "project", bidx),
        "mine": _texts(m, "Block", "mine", bidx),
        "pit": _texts(m, "Block", "pit", bidx),
        "stage": _texts(m, "Block", "stage", bidx),
        "block_name": _texts(m, "Block", "block_name", bidx),
        "bench": _texts(m, "Block", "bench", bidx),
        "blast_pattern": _texts(m, "Block", "blast_pattern", bidx),
        "block": _keys(m, "Block", bidx),
        "period": _keys(m, "Period", bq.refs["period"]),
        "scope": [""] * bq.n, "department": [""] * bq.n,
    }
    measures = {k: _col(m, "BlockQuantity", k) for k in
                ("volume", "wet_mass", "dry_mass", "rom_ore_volume", "rom_ore_mass", "blasted_volume", "drill_metres", "drill_holes", "explosive_mass",
                 "loader_hours", "truck_hours", "haul_volume")}
    facts = {
        "load_and_haul": Facts("load_and_haul", m.column("BlockQuantity", "load_and_haul_cost")[0], block_attrs, measures),
        "drill_and_blast": Facts("drill_and_blast", m.column("BlockQuantity", "drill_and_blast_cost")[0], block_attrs, measures),
    }
    lp = t["LabourPeriod"]
    pos = lp.refs["position"]
    lp_months = _col(m, "Period", "months")[lp.refs["period"]] if lp.n else np.zeros(0)
    facts["labour"] = Facts("labour", m.column("LabourPeriod", "cost")[0],
                            {"scope": _texts(m, "Labour", "scope", pos),
                             "department": _texts(m, "Labour", "department", pos),
                             "position": _keys(m, "Labour", pos), "period": _keys(m, "Period", lp.refs["period"])},
                            {"position_months": _col(m, "LabourPeriod", "headcount") * lp_months,
                             "labour_hours": _col(m, "LabourPeriod", "hours")})
    ip = t["IndirectPeriod"]
    item = ip.refs["item"]
    facts["indirect"] = Facts("indirect", m.column("IndirectPeriod", "cost")[0],
                              {"scope": _texts(m, "IndirectItem", "scope", item),
                               "department": _texts(m, "IndirectItem", "department", item),
                               "item": _keys(m, "IndirectItem", item), "period": _keys(m, "Period", ip.refs["period"])})
    ep = t["EstablishmentPeriod"]
    item = ep.refs["item"]
    facts["establishment"] = Facts("establishment", m.column("EstablishmentPeriod", "cost")[0],
                                   {"scope": _texts(m, "EstablishmentItem", "scope", item),
                                    "group": _texts(m, "EstablishmentItem", "group", item),
                                    "item": _keys(m, "EstablishmentItem", item),
                                    "period": _keys(m, "Period", ep.refs["period"])})
    eqp = t["EquipmentPeriod"]
    eq = eqp.refs["equipment"]
    eq_months = _col(m, "Period", "months")[eqp.refs["period"]] if eqp.n else np.zeros(0)
    eq_attrs = {"department": _texts(m, "EquipmentModel", "department", eq),
                "group": _texts(m, "EquipmentModel", "group", eq),
                "equipment": _keys(m, "EquipmentModel", eq), "period": _keys(m, "Period", eqp.refs["period"])}
    eq_measures = {"equipment_hours": _col(m, "EquipmentPeriod", "operating_hours"),
                   "units_mobilised": _col(m, "EquipmentPeriod", "mobilisations"),
                   "units_demobilised": _col(m, "EquipmentPeriod", "demobilisations"),
                   "equipment_months": _col(m, "EquipmentPeriod", "units_on_site") * eq_months}
    for source, column in (("equipment_fixed", "fixed_cost"), ("equipment_mobilisation", "mobilisation_only_cost"),
                           ("equipment_demobilisation", "demobilisation_cost")):
        facts[source] = Facts(source, m.column("EquipmentPeriod", column)[0], eq_attrs, eq_measures)
    sp = t["SupportEquipmentPeriod"]
    item = sp.refs["item"]
    facts["support_equipment"] = Facts("support_equipment", m.column("SupportEquipmentPeriod", "cost")[0],
                                       {"scope": _texts(m, "SupportEquipment", "scope", item),
                                        "department": _texts(m, "SupportEquipment", "department", item),
                                        "item": _keys(m, "SupportEquipment", item),
                                        "period": _keys(m, "Period", sp.refs["period"])})
    mp = t["MiscActivityPeriod"]
    act = mp.refs["activity"]
    facts["miscellaneous"] = Facts("miscellaneous", m.column("MiscActivityPeriod", "cost")[0],
                                   {"scope": _texts(m, "MiscActivity", "scope", act),
                                    "department": _texts(m, "MiscActivity", "department", act),
                                    "activity": [m.tables["MiscActivity"].keys[i] for i in act],
                                    "period": _keys(m, "Period", mp.refs["period"])},
                                   {"quantity": m.column("MiscActivityPeriod", "quantity")[0]})
    return facts


def _rl(v: str) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _mask(f: Facts, spec: dict) -> np.ndarray:
    mask = np.ones(len(f.cost), dtype=bool)
    for k in FILTERS:
        if spec.get(k):
            vals = f.attrs.get(k)
            if vals is None:
                return np.zeros(len(f.cost), dtype=bool)
            wanted = {w.strip() for w in str(spec[k]).split(",")}  # "F1, F2" means either
            mask &= np.array([v in wanted for v in vals], dtype=bool)
    for k, (attr, sign) in RANGES.items():
        if spec.get(k) not in (None, ""):
            vals = f.attrs.get(attr)
            limit = _rl(spec[k])
            if vals is None or limit is None:
                return np.zeros(len(f.cost), dtype=bool)
            rl = [_rl(v) for v in vals]
            mask &= np.array([r is not None and (r >= limit if sign > 0 else r <= limit) for r in rl], dtype=bool)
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
    schedule: str = ""
    metrics: dict = field(default_factory=dict)
    by_period: dict = field(default_factory=dict)
    rise_and_fall: dict = field(default_factory=dict)


# Rise and fall: what each cost source is made of, so each line gets the weights of the indices it
# moves with. Read from the cost by element and area, so it follows the estimate.
RF_INDICES = ("labour", "fuel", "parts", "explosives", "materials", "other", "constant")
_RF_OF_ELEMENT = {"ownership_cost": "constant", "minimum_hours_cost": "constant", "majors_cost": "parts",
                  "maintenance_cost": "parts", "get_cost": "parts", "tyre_cost": "parts", "fuel_cost": "fuel",
                  "operator_cost": "labour", "maintainer_cost": "labour", "explosive": "explosives",
                  "accessories": "materials", "charging_labour": "labour", "presplit": "explosives",
                  "drill_string": "parts", "misc_other": "materials", "manning": "labour", "indirect": "other",
                  "non_recurrent": "constant"}
_AREAS_OF_SOURCE = {"load_and_haul": ("loading", "hauling", "ancillary"), "drill_and_blast": ("drilling", "blasting"),
                    "support_equipment": ("support",), "miscellaneous": ("misc",)}
_FIXED_RF = {"labour": {"labour": 1.0}, "indirect": {"other": 1.0}, "establishment": {"constant": 1.0},
             "equipment_fixed": {"constant": 1.0}, "equipment_mobilisation": {"constant": 1.0},
             "equipment_demobilisation": {"constant": 1.0}}


def _rf_composition(m: Model) -> dict[str, dict[str, float]]:
    from .results import elements  # results imports this module

    e = elements(m)
    out = {k: dict(v) for k, v in _FIXED_RF.items()}
    if not e:
        return out
    for src, areas in _AREAS_OF_SOURCE.items():
        mix = dict.fromkeys(RF_INDICES, 0.0)
        for r in e["rows"]:
            idx = _RF_OF_ELEMENT.get(r["element"])
            if idx:
                mix[idx] += sum(r["cells"].get(a, 0.0) for a in areas)
        total = sum(mix.values())
        out[src] = {k: v / total for k, v in mix.items() if v} if total else {"other": 1.0}
    return out


def _quantity(facts: dict[str, Facts], q: dict, operating_months: float) -> tuple[np.ndarray | float, str, str]:
    """The quantity of an item, as an array over the facts of its source (or a number), its source and any error."""
    qs = q.get("source")
    if qs == "lump_sum":
        return 1.0, "", ""
    if qs == "operating_months":
        return operating_months, "", ""
    src = QUANTITY_FACTS.get(qs)
    if not src:
        return 0.0, "", f"Unknown quantity source '{qs}'"
    f = facts[src]
    measure = "quantity" if qs == "misc_quantity" else qs
    return f.measures[measure] * _mask(f, q), src, ""


def build_rates(m: Model, items: list[dict], detail: bool = False) -> tuple[list[RateLine], dict]:
    """Rates for every client item, and how many times each cost fact was recovered. With detail, each
    line also carries its sell by period, its rise and fall weights and, for block quantities, haul
    distance and dig rate."""
    facts = collect_facts(m)
    factor = {k: float(m.value("MarkupSet", f"{k}_sell_factor")) for k in ("variable", "fixed", "establishment")}
    used = {k: np.zeros(len(f.cost), dtype=int) for k, f in facts.items()}
    pt = m.tables["Period"]
    months = _col(m, "Period", "months")
    operating_months = float(sum(mo for mo, ph in zip(months, pt.texts["phase"], strict=False) if ph == "Operations"))
    rf = _rf_composition(m) if detail else {}
    lines = []
    for it in items:
        cost = sell = 0.0
        err = ""
        by_period: dict[str, float] = {}
        weights = dict.fromkeys(RF_INDICES, 0.0)
        for spec in it.get("cost", []):
            src = SOURCE_ALIASES.get(spec.get("source"), spec.get("source"))
            if src not in facts:
                err = f"Unknown cost source '{src}'"
                continue
            mask = _mask(facts[src], spec)
            c = np.where(mask, np.asarray(facts[src].cost, dtype=float), 0.0)
            part = float(c.sum())
            k = factor[COST_KIND.get(src, "fixed")]
            cost += part
            sell += part * k
            used[src] += mask
            if detail:
                for per, v in zip(facts[src].attrs.get("period", []), c, strict=False):
                    if v:
                        by_period[per] = by_period.get(per, 0.0) + float(v) * k
                for idx, w in rf.get(src, {"other": 1.0}).items():
                    weights[idx] += part * w
        qv, qsrc, qerr = _quantity(facts, it.get("quantity", {}), operating_months)
        qty = float(np.sum(qv))
        err = err or qerr
        cost_rate = cost / qty if qty else float("nan")
        if not qty and not err:
            err = "Quantity is zero"
        sell_rate = sell / qty if qty else float("nan")
        metrics = {}
        if detail and qsrc in ("load_and_haul", "drill_and_blast") and isinstance(qv, np.ndarray):
            sel = qv != 0
            ms = facts[qsrc].measures
            vol = float(ms["volume"][sel].sum())
            if vol:
                metrics = {"volume": vol, "wet_mass": float(ms["wet_mass"][sel].sum()),
                           "haul_distance": float(ms["haul_volume"][sel].sum()) / vol,
                           "dig_rate": vol / float(ms["loader_hours"][sel].sum()) if ms["loader_hours"][sel].sum() else None,
                           "truck_hours": float(ms["truck_hours"][sel].sum())}
        rf_line = {k: v / cost for k, v in weights.items() if v and cost} if detail else {}
        lines.append(RateLine(it["code"], it.get("description", ""), it.get("unit", ""), qty, cost, cost_rate,
                              sell_rate, sell_rate * qty if qty else 0.0, err, it.get("schedule", ""), metrics,
                              by_period, rf_line))
    coverage = {}
    for k, f in facts.items():
        counts = used[k]
        coverage[k] = {"total": float(f.cost.sum()), "unrecovered": float(f.cost[counts == 0].sum()),
                       "recovered_twice": float(f.cost[counts > 1].sum())}
    return lines, coverage


SPLIT_BY = ("project", "mine", "pit", "stage", "bench", "block_name", "material_class", "weathering", "destination", "fleet", "blast_pattern")


def expand_item(m: Model, item: dict, by: list[str]) -> list[dict]:
    """One item per combination of the chosen block attributes that has scheduled quantity, as client
    forms list load and haul by pit, stage, bench, material and destination. Costs that do not follow
    the blocks cannot be split and are left on the first line."""
    facts = collect_facts(m)
    by = [b for b in SPLIT_BY if b in by]  # the widest level first, whatever order they were picked in
    q = item.get("quantity", {})
    src = QUANTITY_FACTS.get(q.get("source"))
    if not by or src not in ("load_and_haul", "drill_and_blast"):
        return [item]
    f = facts[src]
    mask = _mask(f, q) & (f.measures["volume"] != 0)
    combos = sorted({tuple(f.attrs[b][i] for b in by) for i in np.nonzero(mask)[0]},
                    key=lambda c: tuple((_rl(x) is None, -(_rl(x) or 0), x) for x in c))
    out = []
    for n, combo in enumerate(combos, start=1):
        extra = {b: v for b, v in zip(by, combo, strict=True) if v}
        costs = []
        for c in item.get("cost", []):
            csrc = SOURCE_ALIASES.get(c.get("source"), c.get("source"))
            if csrc in ("load_and_haul", "drill_and_blast"):
                costs.append({**c, **extra})
            elif n == 1:
                costs.append(c)
        desc = " · ".join(v for v in combo if v)
        out.append({**item, "code": f"{item['code']}.{n}", "description": f"{item.get('description', '')}, {desc}".strip(", "),
                    "cost": costs, "quantity": {**q, **extra}})
    return out or [item]


SOURCE_LABELS = {
    "load_and_haul": "Load and haul", "drill_and_blast": "Drill and blast", "labour": "Labour (fixed manning)",
    "indirect": "Indirects", "establishment": "Mobilisation and establishment",
    "equipment_fixed": "Equipment fixed cost", "equipment_mobilisation": "Equipment mobilisation",
    "equipment_demobilisation": "Equipment demobilisation", "support_equipment": "Support equipment",
    "miscellaneous": "Miscellaneous work",
}
QUANTITY_LABELS = {
    "volume": "Volume", "wet_mass": "Wet mass", "dry_mass": "Dry mass", "rom_ore_volume": "Run of mine ore volume",
    "rom_ore_mass": "Run of mine ore wet mass", "blasted_volume": "Blasted volume", "drill_metres": "Drill metres",
    "drill_holes": "Drill holes", "explosive_mass": "Explosive mass", "loader_hours": "Dig (loader) hours",
    "truck_hours": "Truck hours", "haul_volume": "Volume times haul distance (bcm km)",
    "operating_months": "Operating months", "lump_sum": "Lump sum", "misc_quantity": "Miscellaneous work quantity",
    "position_months": "Months of the positions (headcount x months)", "labour_hours": "Labour hours",
    "equipment_hours": "Equipment operating hours", "units_mobilised": "Units mobilised (each)",
    "units_demobilised": "Units demobilised (each)", "equipment_months": "Equipment months on site",
}
FILTER_LABELS = {
    "scope": "Scope", "material_class": "Material Class", "destination": "Destination", "fleet": "Fleet",
    "project": "Project", "mine": "Site", "block_name": "Block", "pit": "Pit", "department": "Department", "group": "Group", "activity": "Activity",
    "weathering": "Weathering", "stage": "Stage", "bench": "Bench RL", "blast_pattern": "Blast Pattern",
    "block": "Block", "position": "Position", "equipment": "Equipment", "item": "Item", "period": "Period",
    "rl_min": "RL from", "rl_max": "RL to",
}
# Which cost facts give each quantity its rows, and so its filters.
QUANTITY_FACTS = {"volume": "load_and_haul", "wet_mass": "load_and_haul", "dry_mass": "load_and_haul",
                  "rom_ore_volume": "load_and_haul", "rom_ore_mass": "load_and_haul", "blasted_volume": "load_and_haul",
                  "drill_metres": "load_and_haul", "drill_holes": "load_and_haul", "explosive_mass": "load_and_haul",
                  "loader_hours": "load_and_haul", "truck_hours": "load_and_haul", "haul_volume": "load_and_haul",
                  "misc_quantity": "miscellaneous", "position_months": "labour", "labour_hours": "labour",
                  "equipment_hours": "equipment_fixed", "units_mobilised": "equipment_fixed",
                  "units_demobilised": "equipment_fixed", "equipment_months": "equipment_fixed"}


SHARED_LIST = 300


def _filter_values(f: Facts) -> dict[str, list[str]]:
    out = {}
    for k in FILTERS:
        vals = sorted({v for v in f.attrs.get(k, []) if v})
        if vals:
            out[k] = vals
    return out


def mapping_options(m: Model) -> dict:
    """What a Schedule of Rates item can name: every cost and quantity source, with the filters
    each one carries and the values present in the current model."""
    facts = collect_facts(m)
    out = {
        "cost": [{"source": s, "label": SOURCE_LABELS[s], "total": float(facts[s].cost.sum()),
                  "filters": _filter_values(facts[s])} for s in COST_SOURCES],
        "quantity": [{"source": q, "label": QUANTITY_LABELS[q],
                      "filters": _filter_values(facts[QUANTITY_FACTS[q]]) if q in QUANTITY_FACTS else {}}
                     for q in QUANTITY_SOURCES],
        "filter_labels": FILTER_LABELS,
        "values": {},
    }
    # A long list (every block, every period of a large model) is sent once and named "*" by each source,
    # instead of being repeated for each of thirty sources.
    for opt in out["cost"] + out["quantity"]:
        for k, vals in opt["filters"].items():
            if len(vals) > SHARED_LIST:
                shared = out["values"].setdefault(k, set())
                shared.update(vals)
                opt["filters"][k] = "*"
    out["values"] = {k: sorted(v) for k, v in out["values"].items()}
    return out


def preview_item(m: Model, item: dict, others: list[dict]) -> dict:
    """The rate one draft item would give, and the cost it would leave unrecovered or recover twice,
    with every other item as it is."""
    lines, coverage = build_rates(m, [*others, item])
    return {"line": lines[-1].__dict__, "coverage": coverage}

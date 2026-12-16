"""Key results of a project, in one plain dictionary.

Used by versions (stored with every snapshot), by comparison and by the interface.
Every value is read through the model, so it is always current.
"""

from __future__ import annotations

import math

from .engine import Model
from .engine.runtime import CellError
from .pricing import build_rates

TOTAL_FIELDS = [
    ("volume", "Scheduled Volume", "bcm"),
    ("wet_mass", "Scheduled Wet Mass", "wmt"),
    ("load_and_haul_cost", "Load and Haul Cost", "AUD"),
    ("drill_and_blast_cost", "Drill and Blast Cost", "AUD"),
    ("manning_cost", "Manning Cost", "AUD"),
    ("indirect_cost", "Indirect Cost", "AUD"),
    ("establishment_cost", "Mobilisation and Establishment Cost", "AUD"),
    ("equipment_mobilisation_cost", "Equipment Mobilisation and Demobilisation Cost", "AUD"),
    ("equipment_fixed_cost", "Equipment Fixed Cost", "AUD"),
    ("support_equipment_cost", "Support Equipment Cost", "AUD"),
    ("misc_cost", "Miscellaneous Work Cost", "AUD"),
    ("total_cost", "Total Cost", "AUD"),
    ("markup_value", "Markup", "AUD"),
    ("sell_value", "Sell Value", "AUD"),
    ("cost_per_bcm", "Cost per Bank Cubic Metre", "AUD/bcm"),
    ("sell_per_bcm", "Sell Price per Bank Cubic Metre", "AUD/bcm"),
    ("fuel_litres", "Diesel", "L"),
    ("peak_headcount", "Peak Headcount", ""),
    ("peak_equipment_units", "Peak Equipment on Site", ""),
    ("capital_expenditure", "Capital Expenditure", "AUD"),
    ("variable_sell", "Sell Value, Variable", "AUD"),
    ("fixed_sell", "Sell Value, Fixed", "AUD"),
    ("establishment_sell", "Sell Value, Establishment and Mobilisation", "AUD"),
    ("ore_volume", "Ore Volume", "bcm"),
    ("waste_volume", "Waste Volume", "bcm"),
    ("ore_mass", "Ore Wet Mass", "wmt"),
    ("waste_mass", "Waste Wet Mass", "wmt"),
    ("strip_ratio", "Strip Ratio", ""),
    ("oxide_volume", "Oxide Volume", "bcm"),
    ("transitional_volume", "Transitional Volume", "bcm"),
    ("fresh_volume", "Fresh Volume", "bcm"),
    ("diesel_per_bcm", "Diesel per bcm", "L/bcm"),
    ("diesel_per_wmt", "Diesel per wmt", "L/wmt"),
    ("average_headcount", "Average Headcount", ""),
    ("average_equipment_units", "Average Equipment on Site", ""),
    ("cost_per_wmt", "Cost per Wet Tonne", "AUD/wmt"),
    ("sell_per_wmt", "Sell Price per Wet Tonne", "AUD/wmt"),
    ("drill_holes", "Drill Holes", ""),
    ("explosive_mass", "Explosive Mass", "kg"),
    ("operating_months", "Operating Months", "month"),
    ("dry_mass", "Scheduled Dry Mass", "dmt"),
    ("rom_ore_volume", "Run of Mine Ore Volume", "bcm"),
    ("rom_ore_mass", "Run of Mine Ore Wet Mass", "wmt"),
    ("rom_strip_ratio", "Strip Ratio, Run of Mine", ""),
    ("water", "Water", "kL"),
    ("water_per_bcm", "Water per bcm", "L/bcm"),
    ("diesel_mass", "Diesel Mass", "t"),
    ("discounted_sell", "Present Value of Sell (WACC)", "AUD"),
    ("net_present_value", "Net Present Value of the Margin (WACC)", "AUD"),
    ("establishment_financing", "Financing of Establishment (for information)", "AUD"),
]
PERIOD_FIELDS = [("volume", "Volume", "bcm"), ("total_cost", "Total Cost", "AUD")]

# Equipment cost by element and by the work the machines do. Hour-driven elements follow each model's
# hours in the period; production wear follows production hours, support wear the other hours; fixed
# ownership and minimum hours follow all hours, or sit under Standby when the model did not work.
ELEMENTS = [
    ("ownership_cost", "Ownership"), ("minimum_hours_cost", "Minimum Hours"), ("majors_cost", "Major Repairs"),
    ("maintenance_cost", "Maintenance (minors, attachments, oil)"), ("get_cost", "GET and Tray"),
    ("tyre_cost", "Tyres and Tracks"), ("fuel_cost", "Fuel"), ("operator_cost", "Operator Labour"),
    ("maintainer_cost", "Maintenance Labour"),
]
AREAS = [("loading", "Loading"), ("hauling", "Hauling"), ("drilling", "Drilling"), ("blasting", "Blasting"),
         ("ancillary", "Ancillary"), ("support", "Support"), ("misc", "Miscellaneous"), ("standby", "Standby"),
         ("project", "Project")]


def _v(x) -> float | None:
    if isinstance(x, CellError):
        return None
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x)


def summary(m: Model, sor_items: list[dict]) -> dict:
    t_fields = m.schema["Totals"].fields
    totals = {f: _v(m.value("Totals", f)) for f, _, _ in TOTAL_FIELDS if f in t_fields}
    p = m.tables["Period"]
    pf = m.schema["Period"].fields
    periods = {}
    for name, _, _ in PERIOD_FIELDS:
        if name not in pf:
            continue
        v, e = m.column("Period", name)
        periods[name] = {k: (None if e[i] else float(v[i])) for i, k in enumerate(p.keys)}
    lines, coverage = build_rates(m, sor_items)
    rates = {ln.code: {"description": ln.description, "unit": ln.unit, "quantity": ln.quantity,
                       "cost_rate": ln.cost_rate, "sell_rate": ln.sell_rate, "amount": ln.amount,
                       "error": ln.error} for ln in lines}
    return {"totals": totals, "periods": periods, "rates": rates, "coverage": coverage, "elements": elements(m)}


def elements(m: Model) -> dict | None:
    """Element x area matrix of the whole cost, in AUD, closing on sell, with wet mass and volume to scale it."""
    if "element_cost" not in m.schema["EquipmentPeriod"].fields:
        return None
    import numpy as np

    def col(e, f):
        v, err = m.column(e, f)
        return np.where(np.asarray(err, dtype=bool), 0.0, np.asarray(v, dtype=float))

    n = m.tables["EquipmentPeriod"].n
    hours = {a: col("EquipmentPeriod", f"{a}_hours") for a in ("loading", "hauling", "drilling", "ancillary", "support", "misc")}
    total_h = sum(hours.values())
    prod_h = hours["loading"] + hours["hauling"] + hours["drilling"]
    other_h = total_h - prod_h
    eq = m.tables["EquipmentPeriod"].refs["equipment"]
    rate = {k: col("EquipmentModel", f"support_{k}_rate") for k in ("get", "tyre")}
    with np.errstate(divide="ignore", invalid="ignore"):
        share_all = {a: np.where(total_h > 0, h / total_h, 0.0) for a, h in hours.items()}
        share_prod = {a: np.where(prod_h > 0, hours[a] / prod_h, 0.0) for a in ("loading", "hauling", "drilling")}
        share_other = {a: np.where(other_h > 0, hours[a] / other_h, 0.0) for a in ("ancillary", "support", "misc")}
    idle = total_h <= 0
    rows = []
    for f, label in ELEMENTS:
        v = col("EquipmentPeriod", f)
        cells = dict.fromkeys((a for a, _ in AREAS), 0.0)
        if f in ("get_cost", "tyre_cost"):
            k = f.split("_")[0]
            other = other_h * np.where(eq >= 0, rate[k][np.maximum(eq, 0)], 0.0) if n else np.zeros(0)
            prod = v - other
            for a, sh in share_prod.items():
                cells[a] += float((prod * sh).sum())
            for a, sh in share_other.items():
                cells[a] += float((other * sh).sum())
        else:
            if f == "fuel_cost":  # a block's own truck fuel burn belongs to hauling only
                extra = col("EquipmentPeriod", "hauling_fuel_cost_difference")
                cells["hauling"] += float(extra.sum())
                v = v - extra
            for a, sh in share_all.items():
                cells[a] += float((v * sh).sum())
            cells["standby"] += float(v[idle].sum())
        rows.append({"element": f, "label": label, "cells": cells, "total": float(col("EquipmentPeriod", f).sum()), "kind": "equipment"})

    # Everything else the estimate costs, so the matrix closes on cost and on sell per wet tonne, as the
    # spreadsheet Summary does. The diesel inside bulk explosive moves from explosive to fuel.
    def tot(f):
        return _v(m.value("Totals", f)) or 0.0

    def blocks(f):
        return float(col("Block", f).sum())

    def add(key, label, area, value, kind="direct"):
        cells = dict.fromkeys((a for a, _ in AREAS), 0.0)
        cells[area] = value
        rows.append({"element": key, "label": label, "cells": cells, "total": value, "kind": kind})

    fuel_blast = blocks("explosive_fuel_cost")
    fuel = next(r for r in rows if r["element"] == "fuel_cost")
    fuel["cells"]["blasting"] += fuel_blast
    fuel["total"] += fuel_blast
    add("explosive", "Explosives (less their diesel)", "blasting", blocks("explosive_cost") - fuel_blast)
    add("accessories", "Accessories, Stemming and Consumables", "blasting", blocks("accessories_cost") + blocks("stemming_cost"))
    add("charging_labour", "Charging Labour", "blasting", blocks("charging_labour_cost"))
    add("presplit", "Pre-split Explosive, Accessories and String", "blasting",
        blocks("presplit_cost") - blocks("presplit_machine_cost"))
    add("drill_string", "Drill String and Drilling Labour", "drilling", blocks("drill_cost") - blocks("drill_machine_cost"))
    add("misc_other", "Miscellaneous Materials and Other", "misc", float(col("MiscActivityPeriod", "other_cost").sum()))
    add("manning", "Indirect Labour (manning)", "project", tot("manning_cost"), "project")
    add("indirect", "Indirect Items", "project", tot("indirect_cost"), "project")
    add("non_recurrent", "Mobilisation, Demobilisation and Establishment", "project",
        tot("establishment_cost") + tot("equipment_mobilisation_cost"), "project")
    cost = sum(r["total"] for r in rows)
    markup = (_v(m.value("MarkupSet", "cost_markup")) or 1.0) - 1.0
    offsite = cost * markup
    profit = tot("sell_value") - cost - offsite
    used = [a for a, _ in AREAS if any(abs(r["cells"][a]) > 0.005 for r in rows)]
    summary_rows = [{"element": "total_cost", "label": "Total Cost", "total": cost, "kind": "subtotal"},
                    {"element": "offsite", "label": "Offsite (overhead, insurance, contingency)", "total": offsite, "kind": "markup"},
                    {"element": "profit", "label": "Profit", "total": profit, "kind": "markup"},
                    {"element": "sell", "label": "Sell Value", "total": tot("sell_value"), "kind": "total"}]
    for r in summary_rows:
        r["cells"] = {}
    rows += summary_rows
    return {"areas": [{"id": a, "label": lab} for a, lab in AREAS if a in used], "rows": rows,
            "wet_mass": _v(m.value("Totals", "wet_mass")), "volume": _v(m.value("Totals", "volume")),
            "depreciation": _v(m.value("Totals", "equipment_depreciation"))}


def total_labels() -> dict[str, tuple[str, str]]:
    return {f: (label, unit) for f, label, unit in TOTAL_FIELDS}

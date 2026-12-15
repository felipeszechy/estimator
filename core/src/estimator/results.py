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
]
PERIOD_FIELDS = [("volume", "Volume", "bcm"), ("total_cost", "Total Cost", "AUD")]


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
    return {"totals": totals, "periods": periods, "rates": rates, "coverage": coverage}


def total_labels() -> dict[str, tuple[str, str]]:
    return {f: (label, unit) for f, label, unit in TOTAL_FIELDS}

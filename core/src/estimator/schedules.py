"""Schedules by period: equipment, manning, diesel, support equipment and miscellaneous work.

Each schedule is a view of one "something by period" entity as a matrix: one row per item,
one column per period. The values are read from the current model, so a schedule can never
disagree with the estimate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .domain.project import CROSS
from .engine import Model


@dataclass(frozen=True)
class Measure:
    field: str
    total: str = "sum"  # "sum" adds the periods; "peak" takes the largest


@dataclass(frozen=True)
class ScheduleSpec:
    title: str
    entity: str
    label_field: str
    group_field: str
    measures: tuple[Measure, ...]


SCHEDULES: dict[str, ScheduleSpec] = {
    "equipment": ScheduleSpec("Equipment Schedule", "EquipmentPeriod", "description", "group", (
        Measure("units_on_site", "peak"), Measure("units_required", "peak"), Measure("operating_hours"),
        Measure("production_hours"), Measure("ancillary_hours"), Measure("support_hours"), Measure("misc_hours"),
        Measure("mobilisations"), Measure("demobilisations"), Measure("mobilisation_cost"), Measure("fixed_cost"),
        Measure("capital_expenditure"))),
    "manning": ScheduleSpec("Manning Schedule", "LabourPeriod", "title", "department", (
        Measure("headcount", "peak"), Measure("fixed_headcount", "peak"), Measure("equipment_headcount", "peak"),
        Measure("hours"), Measure("mandays"), Measure("round_trips"), Measure("cost"))),
    "diesel": ScheduleSpec("Diesel Schedule", "EquipmentPeriod", "description", "group", (
        Measure("fuel_litres"), Measure("operating_hours"))),
    "support": ScheduleSpec("Support Equipment", "SupportEquipmentPeriod", "description", "department", (
        Measure("units", "peak"), Measure("hours"), Measure("cost"))),
    "misc": ScheduleSpec("Miscellaneous Work", "MiscActivityPeriod", "description", "scope", (
        Measure("quantity"), Measure("equipment_cost"), Measure("other_cost"), Measure("cost"))),
}


def _finite(x: float) -> float | None:
    return None if math.isnan(x) or math.isinf(x) else float(x)


def build_schedule(m: Model, name: str, measure: str | None = None, include_empty: bool = False) -> dict:
    spec = SCHEDULES.get(name)
    if spec is None:
        raise KeyError(f"There is no schedule '{name}'")
    meas = next((x for x in spec.measures if x.field == measure), spec.measures[0])
    m._ensure_current()
    lref, lent, rref, _ = CROSS[spec.entity]
    t = m.tables[spec.entity]
    items, periods = m.tables[lent], m.tables["Period"]
    order = np.argsort(m.column("Period", "number")[0], kind="stable")
    col_of = {int(p): c for c, p in enumerate(order)}
    values, errors = m.column(spec.entity, meas.field)
    grid = np.full((items.n, periods.n), np.nan)
    bad = np.zeros((items.n, periods.n), dtype=bool)
    li, pi = t.refs[lref], t.refs[rref]
    for r in range(t.n):
        if li[r] < 0 or pi[r] < 0:
            continue
        c = col_of[int(pi[r])]
        grid[li[r], c] = values[r]
        bad[li[r], c] = bool(errors[r])
    fspec = m.schema[spec.entity].fields[meas.field]
    labels = items.texts.get(spec.label_field) or [""] * items.n
    groups = items.texts.get(spec.group_field) or [""] * items.n
    rows = []
    for i in range(items.n):
        vals = grid[i]
        clean = np.where(bad[i] | np.isnan(vals), 0.0, vals)
        if not include_empty and not np.any(np.abs(clean) > 1e-9) and not bad[i].any():
            continue
        total = float(clean.max()) if meas.total == "peak" else float(clean.sum())
        rows.append({"key": items.keys[i], "label": labels[i] or items.keys[i], "group": groups[i],
                     "values": [None if bad[i, c] else _finite(vals[c]) for c in range(periods.n)],
                     "errors": [int(c) for c in np.nonzero(bad[i])[0]], "total": total})
    rows.sort(key=lambda r: (r["group"], r["label"]))
    by_period = np.where(bad | np.isnan(grid), 0.0, grid)
    column_totals = by_period.sum(axis=0)
    return {
        "name": name, "title": spec.title, "entity": spec.entity, "item_entity": lent, "field": meas.field,
        "label": fspec.label or meas.field, "unit": fspec.unit, "total": meas.total,
        "measures": [{"field": x.field, "label": m.schema[spec.entity].fields[x.field].label or x.field,
                      "unit": m.schema[spec.entity].fields[x.field].unit} for x in spec.measures],
        "periods": [{"key": periods.keys[p], "label": periods.texts["label"][p], "phase": periods.texts["phase"][p],
                     "number": _finite(m.column("Period", "number")[0][p])} for p in order],
        "rows": rows,
        "column_totals": [float(x) for x in column_totals],
        "grand_total": float(column_totals.max()) if meas.total == "peak" else float(column_totals.sum()),
    }


def schedule_names() -> list[dict]:
    return [{"name": k, "title": v.title} for k, v in SCHEDULES.items()]


SHEETS = (("equipment", "units_on_site"), ("equipment", "operating_hours"), ("manning", "headcount"),
          ("manning", "hours"), ("diesel", "fuel_litres"), ("support", "cost"), ("misc", "quantity"))


def dayworks_rows(m: Model) -> list[dict]:
    m._ensure_current()
    t = m.tables["DayworksItem"]
    rate, er = m.column("DayworksItem", "dayworks_rate")
    standby, es = m.column("DayworksItem", "standby_rate")
    return [{"key": t.keys[i], "description": t.texts["description"][i],
             "labour": t.ref_keys["labour"][i], "equipment": t.ref_keys["equipment"][i],
             "dayworks_rate": None if er[i] else _finite(rate[i]),
             "standby_rate": None if es[i] else _finite(standby[i])} for i in range(t.n)]


def schedules_workbook(m: Model, project_name: str, currency: str = "AUD") -> bytes:
    """Every schedule as a sheet of its own, periods across, ready to paste into a tender."""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    used: set[str] = set()
    for name, field in SHEETS:
        s = build_schedule(m, name, field)
        base = s['title'].replace(' Schedule', '')
        # Excel keeps 31 characters of a sheet name: say the table once when the label repeats it.
        title = (s['label'] if s['label'].lower().startswith(base.lower()) else f"{base} - {s['label']}")[:31]
        while title in used:
            title = title[:29] + "_2"
        used.add(title)
        ws = wb.create_sheet(title)
        ws.append([f"{project_name}: {s['title']}, {s['label']}" + (f" ({s['unit']})" if s["unit"] else "")])
        ws["A1"].font = Font(bold=True, size=12)
        header = ["Key", "Description", "Group"] + [p["label"] for p in s["periods"]] + \
                 ["Peak" if s["total"] == "peak" else "Total"]
        ws.append(header)
        for c in ws[2]:
            c.font, c.fill = head, fill
        for r in s["rows"]:
            ws.append([r["key"], r["label"], r["group"]] + r["values"] + [r["total"]])
        ws.append(["", "Total", ""] + s["column_totals"] + [s["grand_total"]])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 14, 34
        for col in range(4, len(header) + 1):
            ws.column_dimensions[get_column_letter(col)].width = 11
            for row in ws.iter_rows(min_row=3, min_col=col, max_col=col):
                row[0].number_format = "#,##0.0"
        ws.freeze_panes = "D3"
    ws = wb.create_sheet("Dayworks Rates")
    ws.append(["Key", "Description", "Labour Position", "Equipment", f"Dayworks Rate ({currency}/h)", f"Standby Rate ({currency}/h)"])
    for c in ws[1]:
        c.font, c.fill = head, fill
    for r in dayworks_rows(m):
        ws.append([r["key"], r["description"], r["labour"], r["equipment"], r["dayworks_rate"], r["standby_rate"]])
    for col, w in zip("ABCDEF", (14, 34, 16, 14, 20, 20), strict=True):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

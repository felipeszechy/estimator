"""The output package: one workbook with everything a tender submission or a review needs, from the
working copy as it is now (summary, Schedule of Rates, results by period, cost by level, fleets, overrides,
checks, and every schedule)."""

from __future__ import annotations

import io
import math

import numpy as np

from .checks import can_issue, run_checks
from .engine.runtime import CellError
from .results import TOTAL_FIELDS

# Period results in the package, in the order an estimator reads them.
PERIOD_ROWS = ("volume", "wet_mass", "loader_hours", "truck_hours", "drill_metres", "drill_holes", "explosive_mass",
               "equipment_units", "headcount", "fuel_litres", "load_and_haul_cost", "drill_and_blast_cost",
               "misc_cost", "variable_cost", "manning_cost", "indirect_cost", "equipment_fixed_cost",
               "support_equipment_cost", "fixed_cost", "establishment_cost", "total_cost", "sell_value")
FLEET_ROWS = ("volume", "loader_hours", "truck_hours", "average_loaders", "average_trucks", "load_and_haul_cost")


def _f(x) -> float | None:
    if x is None or isinstance(x, CellError):
        return None
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else x


def package_workbook(p, export_rates) -> bytes:
    """export_rates(p) gives the Schedule of Rates workbook; the rest is added to it."""
    from openpyxl import load_workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from .mineplan import ATTRIBUTES
    from .review import cost_by_level
    from .schedules import schedules_workbook
    from .server import humanise

    m = p.model
    m._ensure_current()
    meta = p.meta
    cur = meta.get("currency", "AUD")
    wb = load_workbook(io.BytesIO(export_rates(p)))
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    bold = Font(bold=True)

    def header(ws, row: list) -> None:
        ws.append(row)
        for c in ws[ws.max_row]:
            c.font, c.fill = head, fill

    def widths(ws, ws_widths: list[int]) -> None:
        for i, w in enumerate(ws_widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

    # The overview first.
    ws = wb.create_sheet("Overview", 0)
    ws.append([meta.get("name", p.path.stem)])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Client: {meta.get('client', '')}"])
    ws.append([f"File: {p.path.name} · prepared by {p.author}"])
    checks = run_checks(m, p.sor(), verify=False)
    ws.append([("Every blocking check passes" if can_issue(checks) else "Blocking checks fail: not ready to issue")])
    ws.append([])
    header(ws, ["Measure", "Value", "Unit"])
    t_fields = m.schema["Totals"].fields
    for f, label, unit in TOTAL_FIELDS:
        if f in t_fields:
            ws.append([label, _f(m.value("Totals", f)), unit.replace("AUD", cur)])
            ws.cell(ws.max_row, 2).number_format = "#,##0.00"
    widths(ws, [44, 20, 10])

    # Results by period.
    pt = m.tables["Period"]
    order = np.argsort(m.column("Period", "number")[0], kind="stable")
    labels = [pt.texts["label"][i] for i in order]
    ws = wb.create_sheet("By Period")
    header(ws, ["Result", "Unit", *labels, "Total"])
    pf = m.schema["Period"].fields
    for f in PERIOD_ROWS:
        if f not in pf:
            continue
        v, e = m.column("Period", f)
        vals = [None if e[i] else _f(v[i]) for i in order]
        peak = f in ("equipment_units", "headcount")
        ws.append([pf[f].label or humanise(f), (pf[f].unit or "").replace("AUD", cur), *vals,
                   max((x or 0) for x in vals) if peak else sum(x or 0 for x in vals)])
    for row in ws.iter_rows(min_row=2, min_col=3):
        for c in row:
            c.number_format = "#,##0"
    widths(ws, [34, 9] + [12] * (len(labels) + 1))
    ws.freeze_panes = "C2"

    # Fleets by period.
    fp = m.tables["FleetPeriod"]
    if fp.n:
        ws = wb.create_sheet("Fleets by Period")
        header(ws, ["Fleet", "Result", *labels, "Total"])
        col_of = {k: n for n, k in enumerate(pt.keys[i] for i in order)}
        fpf = m.schema["FleetPeriod"].fields
        for fleet in m.tables["Fleet"].keys:
            rows = [i for i in range(fp.n) if fp.ref_keys["fleet"][i] == fleet]
            for f in FLEET_ROWS:
                if f not in fpf:
                    continue
                v, e = m.column("FleetPeriod", f)
                vals: list[float | None] = [None] * len(labels)
                for i in rows:
                    c = col_of.get(fp.ref_keys["period"][i])
                    if c is not None:
                        vals[c] = None if e[i] else _f(v[i])
                ws.append([fleet, fpf[f].label or humanise(f), *vals,
                           max((x or 0) for x in vals) if f.startswith("average_") else sum(x or 0 for x in vals)])
        for row in ws.iter_rows(min_row=2, min_col=3):
            for c in row:
                c.number_format = "#,##0.0"
        widths(ws, [10, 28] + [12] * (len(labels) + 1))
        ws.freeze_panes = "C2"

    # Direct cost by level.
    ws = wb.create_sheet("Cost by Level")
    ws.append([f"Direct cost (load and haul, drill and blast) of the scheduled items, {cur}"])
    ws["A1"].font = bold
    for name, acc in cost_by_level(m).items():
        if len([k for k in acc if k]) < 1:
            continue
        ws.append([])
        header(ws, [ATTRIBUTES[name][0], f"Cost ({cur})", "Share"])
        tot = sum(acc.values()) or 1
        for k, v in sorted(acc.items(), key=lambda x: -x[1]):
            ws.append([k or "(blank)", v, v / tot])
            ws.cell(ws.max_row, 2).number_format = "#,##0"
            ws.cell(ws.max_row, 3).number_format = "0.0%"
    widths(ws, [30, 18, 10])

    # Overrides and checks.
    ws = wb.create_sheet("Overrides")
    header(ws, ["Table", "Key", "Field", "Value typed", "Calculated", "Reason", "By", "When"])
    for o in p.overrides():
        t = m.tables.get(o["entity"])
        calc = None
        if t is not None and o["key"] in t.index and o["field"] in t.calculated:
            calc = _f(t.calculated[o["field"]][t.index[o["key"]]])
        ws.append([o["entity"], o["key"], o["field"], o["value"], calc, o["reason"], o["author"], o["set_at"]])
    widths(ws, [18, 22, 24, 14, 14, 50, 14, 22])
    ws = wb.create_sheet("Checks")
    header(ws, ["Code", "Check", "Severity", "Result", "Detail"])
    for c in checks:
        ws.append([c.code, c.title, c.severity, "Pass" if c.passed else ("Fail" if c.severity == "Blocking" else "Review"),
                   c.detail])
    widths(ws, [7, 60, 12, 9, 90])

    # Every schedule, as the Schedules page exports them.
    sw = load_workbook(io.BytesIO(schedules_workbook(m, meta.get("name", "Estimate"), cur)))
    for src in sw.worksheets:
        name = src.title[:31]
        while name in wb.sheetnames:
            name = name[:29] + "_2"
        dst = wb.create_sheet(name)
        for row in src.iter_rows(values_only=True):
            dst.append(list(row))
        for r in range(1, min(dst.max_row, 3) + 1):
            if dst.cell(r, 1).value == "Key":
                for c in dst[r]:
                    c.font, c.fill = head, fill
        dst.column_dimensions["A"].width, dst.column_dimensions["B"].width = 14, 34
        dst.freeze_panes = src.freeze_panes
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

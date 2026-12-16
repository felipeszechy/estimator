"""Import of a client's mine schedule as it is sent: one row per schedule item, the periods across.

The periods are found in a header row: dates, or labels such as "Jan 2026", "Jan-26", "Q1 2028" or "P5".
The items are matched to blocks by the column whose values are block keys. Quantities may be in bank cubic
metres or in wet or dry tonnes; tonnes are turned into volume with each block's density (its own, or its material's).
Items or periods that cannot be matched are reported, never guessed.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import date, datetime

from .engine import Model

UNITS = {"bcm": "Bank cubic metres", "wmt": "Wet tonnes", "dmt": "Dry tonnes"}
_FORMATS = ("%b %Y", "%B %Y", "%b-%y", "%b-%Y", "%b %y", "%Y-%m", "%m/%Y", "%Y-%m-%d", "%d/%m/%Y", "%Y%m")


def sheets(content: bytes, filename: str) -> list[str]:
    if not filename.lower().endswith((".xlsx", ".xlsm")):
        return []
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(content), read_only=True).sheetnames


def read_table(content: bytes, filename: str, sheet: str | None = None) -> list[list]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    text = content.decode("utf-8-sig")
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t") if text.strip() else csv.excel
    return [list(r) for r in csv.reader(io.StringIO(text), dialect)]


def _norm(x) -> str:
    return "".join(ch for ch in str(x).lower() if ch.isalnum())


def _period_finder(periods: list[dict]):
    """Match a header cell to a project period: by date, by label or by key."""
    by_text = {}
    for p in periods:
        by_text[_norm(p.get("label", ""))] = p["key"]
        by_text[_norm(p["key"])] = p["key"]
    starts = sorted((date.fromisoformat(str(p["start_date"])[:10]), p["key"]) for p in periods if p.get("start_date"))
    ends = {k: (starts[i + 1][0] if i + 1 < len(starts) else None) for i, (_, k) in enumerate(starts)}

    def by_date(d: date) -> str | None:
        for s, k in starts:
            if s <= d and (ends[k] is None or d < ends[k]):
                return k
        return None

    def find(h) -> str | None:
        if h is None or h == "":
            return None
        if isinstance(h, datetime):
            return by_date(h.date())
        if isinstance(h, date):
            return by_date(h)
        if isinstance(h, (int, float)):
            return None  # a bare number is as likely a year or a total as a period
        t = str(h).strip()
        if _norm(t) in by_text:
            return by_text[_norm(t)]
        for f in _FORMATS:
            try:
                return by_date(datetime.strptime(t, f).date())
            except ValueError:
                continue
        return None

    return find


def _number(x) -> float | None:
    if x is None or x == "":
        return None
    if isinstance(x, (int, float)):
        return None if isinstance(x, float) and math.isnan(x) else float(x)
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def read_schedule(m: Model, data: dict[str, list[dict]], table: list[list], unit: str = "bcm") -> dict:
    """Read a wide client schedule into volume by block and period, with what could not be matched."""
    if unit not in UNITS:
        raise ValueError(f"Unit must be one of {', '.join(UNITS)}")
    periods = data.get("Period", [])
    find = _period_finder(periods)
    header_at, cols = None, {}
    for i, row in enumerate(table[:30]):
        found = {j: find(h) for j, h in enumerate(row)}
        found = {j: k for j, k in found.items() if k}
        if len(found) >= 2:
            header_at, cols = i, found
            break
    if header_at is None:
        raise ValueError("No header row with the project's periods was found: name the periods as dates, "
                         "'Jan 2026' or 'P5', as in the calendar")
    header = table[header_at]
    body = [r for r in table[header_at + 1:] if any(c not in (None, "") for c in r)]
    blocks = {_norm(r["key"]): r for r in data.get("Block", [])}
    # The item column is the one whose values match the most block keys.
    best, best_hits = None, 0
    for j in range(len(header)):
        if j in cols:
            continue
        hits = sum(1 for r in body if j < len(r) and _norm(r[j]) in blocks)
        if hits > best_hits:
            best, best_hits = j, hits
    if best is None:
        raise ValueError("No column of the file holds the block keys of this project: add the blocks first, "
                         "or put their keys in a column of the schedule")
    # Each block's own density and moisture when it has them, otherwise its material's.
    density_field = {"wmt": "in_situ_density_wet", "dmt": "dry_density_used"}.get(unit)
    density: dict[str, float] = {}
    if density_field:
        for b in blocks.values():
            d = m.value("Block", density_field, b["key"]) if b["key"] in m.tables["Block"].index else None
            density[b["key"]] = d if isinstance(d, float) and d > 0 else float("nan")
    cells: dict[tuple[str, str], float] = {}
    unmatched, quantity_in, no_density = [], 0.0, set()
    for r in body:
        name = r[best] if best < len(r) else None
        b = blocks.get(_norm(name))
        row_total = sum(v for j in cols if j < len(r) and (v := _number(r[j])) is not None)
        if b is None:
            if row_total and str(name or "").strip().lower() not in ("total", "totals", "grand total", "sum"):
                unmatched.append(str(name))
            continue
        for j, period in cols.items():
            v = _number(r[j]) if j < len(r) else None
            if v is None:
                continue
            quantity_in += v
            if density_field:
                d = density[b["key"]]
                if not d or math.isnan(d):
                    no_density.add(b["key"])
                    continue
                v = v / d
            cells[(b["key"], period)] = cells.get((b["key"], period), 0.0) + v
    used = set(cols)
    skipped_cols = [str(h) for j, h in enumerate(header) if j not in used and j != best and h not in (None, "")]
    labels = {p["key"]: p.get("label", p["key"]) for p in periods}
    return {
        "cells": [{"block": b, "period": p, "volume": round(v, 3)} for (b, p), v in cells.items()],
        "header_row": header_at + 1,
        "item_column": str(header[best] or f"column {best + 1}"),
        "periods": [{"column": str(header[j]), "period": k, "label": labels.get(k, k)} for j, k in cols.items()],
        "other_columns": skipped_cols,
        "items": len({b for b, _ in cells}),
        "unmatched_items": unmatched,
        "no_density": sorted(no_density),
        "unit": unit,
        "quantity_in": quantity_in,
        "volume": sum(cells.values()),
    }


def schedule_changes(cells: list[dict], existing: list[dict], mode: str) -> list[tuple[str, str, float]]:
    """The changes that make the schedule match the file: in 'replace' mode every block and period not in the
    file is taken out; in 'merge' mode only what the file holds is set."""
    changes = [(c["block"], c["period"], c["volume"]) for c in cells]
    if mode == "replace":
        given = {(c["block"], c["period"]) for c in cells}
        seen = set()
        for r in existing:
            k = (r.get("block"), r.get("period"))
            if k not in given and k not in seen:
                seen.add(k)
                changes.append((k[0], k[1], 0.0))
    return changes

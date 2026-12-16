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
import re
from datetime import date, datetime, timedelta

import numpy as np

from .engine import Model

UNITS = {"bcm": "Bank cubic metres", "wmt": "Wet tonnes", "dmt": "Dry tonnes"}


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
    """A cell compared without case, spaces or punctuation; a whole number read as a float (9370.0) as written."""
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return "".join(ch for ch in str(x).lower() if ch.isalnum())


_MONTH_FORMATS = ("%b %Y", "%B %Y", "%b-%y", "%b-%Y", "%b %y", "%B %y", "%Y-%m", "%m/%Y", "%Y%m", "%b%y", "%b%Y")
_DAY_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%y", "%d %B %Y")


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def _year(y: str) -> int:
    n = int(y)
    return n + 2000 if n < 100 else n


def _header_span(h) -> tuple[date, date | None] | None:
    """The days a header cell stands for: (first day, day after the last), the end None when only the first
    day is known (a date: the column runs to the next column's date)."""
    if isinstance(h, datetime):
        return h.date(), None
    if isinstance(h, date):
        return h, None
    if h is None or isinstance(h, int | float):
        return None  # a bare number is as likely a year or a total as a period
    t = str(h).strip()
    for f in _DAY_FORMATS:
        try:
            return datetime.strptime(t, f).date(), None
        except ValueError:
            continue
    for f in _MONTH_FORMATS:
        try:
            d = datetime.strptime(t, f).date().replace(day=1)
            return d, _add_months(d, 1)
        except ValueError:
            continue
    low = t.lower().replace("’", "'")
    # Quarters: Q1 2027, 2027 Q1, Q1-27, Q1 FY27 is not taken (a fiscal year starts when the client says).
    if "fy" not in low:
        q = re.fullmatch(r"q([1-4])\s*[-/ ']?\s*(\d{2,4})", low) or re.fullmatch(r"(\d{4})\s*[-/ ]?\s*q([1-4])", low)
        if q:
            a, b = q.groups()
            qn, y = (int(a), _year(b)) if len(a) == 1 else (int(b), _year(a))
            d = date(y, 3 * (qn - 1) + 1, 1)
            return d, _add_months(d, 3)
    # ISO weeks: 2027-W05, W05 2027, Wk 5 2027, Week 5 2027.
    w = re.fullmatch(r"(\d{4})\s*-?\s*w(?:k|eek)?\s*(\d{1,2})", low) or \
        re.fullmatch(r"w(?:k|eek)?\s*(\d{1,2})\s*[-/ ,]?\s*(\d{4})", low)
    if w:
        a, b = w.groups()
        y, wk = (int(a), int(b)) if len(a) == 4 else (int(b), int(a))
        try:
            d = date.fromisocalendar(y, wk, 1)
        except ValueError:
            return None
        return d, d + timedelta(days=7)
    y = re.fullmatch(r"(?:cy|year)\s*(\d{4})", low)
    if y:
        return date(int(y.group(1)), 1, 1), date(int(y.group(1)) + 1, 1, 1)
    return None


def _calendar(periods: list[dict]) -> list[tuple[date, date, str]]:
    """The project periods as (first day, day after the last, key), in order."""
    out = []
    for p in periods:
        if not p.get("start_date"):
            continue
        s = date.fromisoformat(str(p["start_date"])[:10])
        days = p.get("days")
        out.append([s, s + timedelta(days=int(days)) if days else None, p["key"]])
    out.sort()
    for i, x in enumerate(out):
        if x[1] is None:
            x[1] = out[i + 1][0] if i + 1 < len(out) else _add_months(x[0], 1)
    return [tuple(x) for x in out]


def _columns(header: list, periods: list[dict]) -> dict[int, list[tuple[str, float]]]:
    """Each column of the header that holds periods, with the project periods it falls in and the share of
    its quantity each one takes (by days): a weekly or quarterly schedule fills a monthly calendar, and the
    other way round. A column named as a period of the calendar (its label or key) is that period."""
    by_text = {}
    for p in periods:
        by_text[_norm(p.get("label", ""))] = p["key"]
        by_text[_norm(p["key"])] = p["key"]
    cal = _calendar(periods)
    spans: dict[int, list] = {}
    out: dict[int, list[tuple[str, float]]] = {}
    for j, h in enumerate(header):
        if h is None or h == "":
            continue
        if not isinstance(h, date | datetime | int | float) and _norm(h) in by_text:
            out[j] = [(by_text[_norm(h)], 1.0)]
            continue
        sp = _header_span(h)
        if sp:
            spans[j] = list(sp)
    # A date stands for the days up to the next date of the header (or as long as the one before it).
    starts = sorted((sp[0], j) for j, sp in spans.items() if sp[1] is None)
    for n, (d, j) in enumerate(starts):
        if n + 1 < len(starts):
            spans[j][1] = starts[n + 1][0]
        elif n > 0:
            spans[j][1] = d + (d - starts[n - 1][0])
        else:
            match = [c for c in cal if c[0] <= d < c[1]]
            spans[j][1] = match[0][1] if match else d + timedelta(days=1)
    for j, (a, b) in spans.items():
        days = (b - a).days
        if days <= 0:
            continue
        parts = []
        for s, e, k in cal:
            over = (min(b, e) - max(a, s)).days
            if over > 0:
                parts.append((k, over / days))
        if parts:
            out[j] = parts
    return out


def _number(x) -> float | None:
    if x is None or x == "":
        return None
    if isinstance(x, int | float):
        return None if isinstance(x, float) and math.isnan(x) else float(x)
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


# Column names that say what a column of item physicals holds.
_DENSITY = ("density", "sg", "insitudensity", "drydensity", "insitudrydensity", "bulkdensity")
_WET_DENSITY = ("wetdensity", "insituwetdensity")
_MOISTURE = ("moisture", "moisture%", "moisturecontent", "h2o", "water", "mc")


def _level_columns(m: Model, header: list, body: list, skip: set[int]) -> dict[int, str]:
    """Columns that name items by their levels (pit, stage, bench, material...): each one matched to the
    attribute whose values hold most of the column's values."""
    from .mineplan import ATTRIBUTES, block_attribute
    values = {a: {_norm(v) for v in block_attribute(m, a) if v} for a in ATTRIBUTES}
    values = {a: v for a, v in values.items() if v}
    found: dict[int, tuple[str, float]] = {}
    for j in range(len(header)):
        if j in skip:
            continue
        col = {_norm(r[j]) for r in body if j < len(r) and r[j] not in (None, "")}
        if not col:
            continue
        best = max(((len(col & v) / len(col), a) for a, v in values.items()), default=(0, ""))
        name = _norm(header[j] or "")
        hinted = [a for a, (label, _w) in ATTRIBUTES.items() if _norm(label) == name or _norm(a) == name]
        if hinted and hinted[0] in values and len(col & values[hinted[0]]) / len(col) >= 0.5:
            best = (len(col & values[hinted[0]]) / len(col) + 1, hinted[0])
        if best[0] >= 0.6:
            found[j] = (best[1], best[0])
    # One column per attribute, the one that fits best.
    out: dict[int, str] = {}
    for j, (a, _sc) in sorted(found.items(), key=lambda x: -x[1][1]):
        if a not in out.values():
            out[j] = a
    return out


def read_schedule(m: Model, data: dict[str, list[dict]], table: list[list], unit: str = "bcm") -> dict:
    """Read a wide client schedule into volume by block and period, with what could not be matched.

    Items are matched to blocks by a column of block keys, or else by their levels (pit, stage, bench,
    material, weathering...): an item that stands for several blocks (a schedule by bench, blocks by block)
    is shared among them by their block model volume, else by what they hold in the schedule now, else
    equally. Periods are matched by label or by date, and a column longer or shorter than the calendar's
    periods is shared among them by days. Tonnes are turned into volume with the density (and moisture) of
    the row when the file gives them, else of the block (its own, or its material's)."""
    if unit not in UNITS:
        raise ValueError(f"Unit must be one of {', '.join(UNITS)}")
    periods = data.get("Period", [])
    header_at, cols = None, {}
    for i, row in enumerate(table[:30]):
        found = _columns(row, periods)
        if len(found) >= 2:
            header_at, cols = i, found
            break
    if header_at is None:
        raise ValueError("No header row with the project's periods was found: name the periods as dates, "
                         "'Jan 2026', 'Q1 2027', '2027-W05' or 'P5', as in the calendar")
    header = table[header_at]
    body = [r for r in table[header_at + 1:] if any(c not in (None, "") for c in r)]
    blocks_t = m.tables["Block"]
    bkeys = {_norm(k): k for k in blocks_t.keys}
    # Item physicals in the file.
    hn = {j: _norm(h or "") for j, h in enumerate(header)}
    dcol = next((j for j, n in hn.items() if n in _DENSITY and j not in cols), None)
    wcol = next((j for j, n in hn.items() if n in _WET_DENSITY and j not in cols), None)
    mcol = next((j for j, n in hn.items() if n in _MOISTURE and j not in cols), None)
    physical_cols = {j for j in (dcol, wcol, mcol) if j is not None}
    # The item column is the one whose values match the most block keys.
    best, best_hits = None, 0
    for j in range(len(header)):
        if j in cols or j in physical_cols:
            continue
        hits = sum(1 for r in body if j < len(r) and _norm(r[j]) in bkeys)
        if hits > best_hits:
            best, best_hits = j, hits
    levels: dict[int, str] = {}
    by_levels: dict[tuple, list[int]] = {}
    if best is None or best_hits < 0.5 * len(body):
        levels = _level_columns(m, header, body, set(cols) | physical_cols)
        if levels and (best is None or len(levels) > 1):
            from .mineplan import block_attribute
            attr = {a: [_norm(v) for v in block_attribute(m, a)] for a in levels.values()}
            for i in range(blocks_t.n):
                by_levels.setdefault(tuple(attr[a][i] for a in levels.values()), []).append(i)
            best = None
        else:
            levels = {}
    if best is None and not levels:
        raise ValueError("No column of the file holds the block keys of this project, nor its levels (pit, stage, "
                         "bench, material...): add the blocks first, or put their keys in a column of the schedule")
    # Weights to share an item among the blocks it stands for.
    src = m.column("Block", "source_volume")[0] if "source_volume" in m.schema["Block"].fields else None
    held = np.zeros(blocks_t.n)
    bq = m.tables["BlockQuantity"]
    if bq.n:
        vol = np.nan_to_num(m.column("BlockQuantity", "volume")[0])
        bb = np.asarray(bq.refs["block"]) if "block" in bq.refs else np.array(
            [blocks_t.index.get(k, -1) for k in bq.ref_keys["block"]])
        ok = bb >= 0
        np.add.at(held, bb[ok], vol[ok])

    def share(rows: list[int]) -> list[tuple[int, float]]:
        if len(rows) == 1:
            return [(rows[0], 1.0)]
        for w in (src[rows] if src is not None else None, held[rows]):
            if w is not None and np.all(w > 0):
                return [(r, float(x / w.sum())) for r, x in zip(rows, w, strict=True)]
        return [(r, 1 / len(rows)) for r in rows]

    # Each block's own density and moisture when it has them, otherwise its material's.
    density_field = {"wmt": "in_situ_density_wet", "dmt": "dry_density_used"}.get(unit)
    dens = np.asarray(m.column("Block", density_field)[0]) if density_field else None
    derr = np.asarray(m.column("Block", density_field)[1]) if density_field else None
    cells: dict[tuple[str, str], float] = {}
    unmatched, quantity_in, no_density, outside = [], 0.0, set(), 0.0
    split_rows, file_density = 0, 0
    for r in body:
        if levels:
            idx = by_levels.get(tuple(_norm(r[j]) if j < len(r) else "" for j in levels))
            name = " / ".join(str(r[j]) for j in levels if j < len(r))
        else:
            name = r[best] if best < len(r) else None
            k = bkeys.get(_norm(name))
            idx = [blocks_t.index[k]] if k is not None else None
        row_total = sum(v for j in cols if j < len(r) and (v := _number(r[j])) is not None)
        if not idx:
            if row_total and str(name or "").strip().lower() not in ("total", "totals", "grand total", "sum"):
                unmatched.append(str(name))
            continue
        parts = share(idx)
        if len(parts) > 1:
            split_rows += 1
        # Density of the row, when the file gives it: wet tonnes need the wet density.
        row_d = None
        if density_field:
            d = _number(r[dcol]) if dcol is not None and dcol < len(r) else None
            wd = _number(r[wcol]) if wcol is not None and wcol < len(r) else None
            mo = _number(r[mcol]) if mcol is not None and mcol < len(r) else None
            if mo is not None and mo > 1:
                mo = mo / 100
            if unit == "wmt":
                row_d = wd if wd else (d * (1 + mo) if d and mo is not None else None)
            else:
                row_d = d if d else (wd / (1 + mo) if wd and mo is not None else None)
            if row_d:
                file_density += 1
        for j, where in cols.items():
            v = _number(r[j]) if j < len(r) else None
            if v is None:
                continue
            quantity_in += v
            vol_total = v
            if density_field:
                if row_d:
                    vol_total = v / row_d
                    pieces = [(i, w * vol_total) for i, w in parts]
                else:
                    pieces = []
                    for i, w in parts:
                        d = dens[i]
                        if derr[i] or not d > 0:
                            no_density.add(blocks_t.keys[i])
                            continue
                        pieces.append((i, w * v / d))
            else:
                pieces = [(i, w * vol_total) for i, w in parts]
            covered = sum(f for _, f in where)
            outside += (1 - covered) * sum(x for _, x in pieces)
            for i, x in pieces:
                for period, f in where:
                    key = (blocks_t.keys[i], period)
                    cells[key] = cells.get(key, 0.0) + x * f
    used = set(cols)
    skipped_cols = [str(h) for j, h in enumerate(header)
                    if j not in used and j != best and j not in levels and j not in physical_cols and h not in (None, "")]
    labels = {p["key"]: p.get("label", p["key"]) for p in periods}
    from .mineplan import ATTRIBUTES
    return {
        "cells": [{"block": b, "period": p, "volume": round(v, 3)} for (b, p), v in cells.items()],
        "header_row": header_at + 1,
        "item_column": (str(header[best] or f"column {best + 1}") if not levels else
                        ", ".join(f"{header[j] or f'column {j + 1}'} ({ATTRIBUTES[a][0]})" for j, a in levels.items())),
        "matched_by": "levels" if levels else "block key",
        "split_rows": split_rows,
        "periods": [{"column": str(header[j]), "period": ", ".join(k for k, _ in where),
                     "label": ", ".join(labels.get(k, k) for k, _ in where),
                     "shared": len(where) > 1 or abs(where[0][1] - 1) > 1e-9} for j, where in cols.items()],
        "other_columns": skipped_cols,
        "physical_columns": [str(header[j]) for j in sorted(physical_cols)],
        "rows_with_file_density": file_density,
        "items": len({b for b, _ in cells}),
        "unmatched_items": unmatched,
        "no_density": sorted(no_density),
        "outside_calendar": outside,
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

"""Import and export of table rows (Excel or CSV).

The first row holds column names: the field name (loaded_travel_time) or its label
(Loaded Travel Time). Unknown columns are reported, never guessed.
"""

from __future__ import annotations

import csv
import io

from .engine import Model


def _norm(s: str) -> str:
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def read_rows(content: bytes, filename: str) -> list[list]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    text = content.decode("utf-8-sig")
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t") if text.strip() else csv.excel
    return [list(r) for r in csv.reader(io.StringIO(text), dialect)]


def map_rows(m: Model, entity: str, table: list[list]) -> tuple[list[dict], list[str]]:
    """Turn a table into rows for an entity. Returns rows and warnings."""
    spec = m.schema[entity]
    if not table:
        raise ValueError("The file is empty")
    lookup = {"key": "key"}
    for f in spec.fields.values():
        if f.kind == "calc":
            continue
        lookup[_norm(f.name)] = f.name
        if f.label:
            lookup[_norm(f.label)] = f.name
    header = [str(h or "").strip() for h in table[0]]
    cols, warnings = [], []
    for h in header:
        name = lookup.get(_norm(h))
        if name is None and h:
            warnings.append(f"Column '{h}' is not an input of {entity} and was ignored")
        cols.append(name)
    if "key" not in cols:
        raise ValueError("The first row must include a 'Key' column")
    rows, seen = [], set()
    for n, r in enumerate(table[1:], start=2):
        if not any(v not in (None, "") for v in r):
            continue
        row = {}
        for name, v in zip(cols, r, strict=False):
            if name is None:
                continue
            kind = "key" if name == "key" else spec.fields[name].kind
            if kind == "input":
                if v in (None, ""):
                    continue
                try:
                    row[name] = float(str(v).replace(",", "")) if isinstance(v, str) else float(v)
                except ValueError:
                    raise ValueError(f"Row {n}, column '{name}': '{v}' is not a number") from None
            else:
                row[name] = "" if v is None else str(v).strip()
        if not row.get("key"):
            raise ValueError(f"Row {n} has no key")
        if row["key"] in seen:
            raise ValueError(f"Key '{row['key']}' appears twice")
        seen.add(row["key"])
        rows.append(row)
    return rows, warnings


def export_table(m: Model, entity: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    spec = m.schema[entity]
    t = m.tables[entity]
    fields = [f for f in spec.fields.values() if f.name != "totals"]
    wb = Workbook()
    ws = wb.active
    ws.title = entity[:31]
    ws.append(["Key", *[f.label or f.name for f in fields]])
    calc_fill = PatternFill("solid", fgColor="EEF3FF")
    for c in ws[1]:
        c.font = Font(bold=True)
    for i, k in enumerate(t.keys):
        row = [k]
        for f in fields:
            if f.kind in ("input", "calc"):
                v, e = m.column(entity, f.name)
                row.append(None if e[i] else float(v[i]))
            elif f.kind == "ref":
                row.append(t.ref_keys[f.name][i])
            else:
                row.append(t.texts[f.name][i])
        ws.append(row)
    for j, f in enumerate(fields, start=2):
        if f.kind == "calc":
            for cell in next(iter(ws.iter_cols(min_col=j, max_col=j, min_row=1))):
                cell.fill = calc_fill
    ws.freeze_panes = "B2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

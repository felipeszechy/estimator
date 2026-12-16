"""What each field is, how it works and what it is for: shown when hovering a column heading.

The text lives in docs/domain/field_help.csv (entity, field, help), so it can be reviewed and edited
without touching code. An entity of '*' gives the help for a field name in every table that has it,
unless that table has its own line. A field with no line gets a description built from its kind.
"""

from __future__ import annotations

import csv
import sys
from functools import lru_cache
from pathlib import Path

from .catalogue import DOMAIN_DIR


def _domain_file(name: str) -> Path:
    bundle = getattr(sys, "_MEIPASS", None)  # the Windows executable carries the help inside
    return Path(bundle) / "domain" / name if bundle else DOMAIN_DIR / name


def _help_path() -> Path:
    return _domain_file("field_help.csv")


@lru_cache(maxsize=1)
def _sheet_names() -> dict[tuple[str, str], str]:
    path = _domain_file("domain_catalogue_fields.csv")
    if not path.exists():
        return {}
    out: dict[tuple[str, str], str] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            src = (r.get("legacy_source") or "").strip()
            if src and src.lower() not in ("new", "") and not src.lower().startswith("updated"):
                out[(r["entity_id"].replace("_", "").lower(), r["field_id"])] = src
    return out


def sheet_name(entity: str, field: str) -> str | None:
    """Where the field lives in the legacy spreadsheet (sheet, table or named range), when known."""
    return _sheet_names().get((entity.lower(), field))


@lru_cache(maxsize=1)
def _table() -> dict[tuple[str, str], str]:
    path = _help_path()
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as fh:
        return {(r["entity"], r["field"]): r["help"].strip() for r in csv.DictReader(fh)}


def field_help(entity: str, field: str) -> str | None:
    t = _table()
    return t.get((entity, field)) or t.get(("*", field))


def describe(entity: str, spec) -> str:
    """Help for a field, falling back to what its kind says when no line is written for it."""
    text = field_help(entity, spec.name)
    if text:
        return text
    if spec.kind == "ref":
        return f"Reference to a row of {spec.target}."
    if spec.kind == "calc":
        return "Calculated by the rule shown below."
    if spec.choices:
        return f"One of: {', '.join(spec.choices)}."
    return "Input."


def used_by(compiler) -> dict[tuple[str, str], list[tuple[str, str]]]:
    """For every field, the calculated fields that read it."""
    out: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for target, cr in compiler.rules.items():
        for src in cr.reads:
            out.setdefault(tuple(src), []).append(target)
    return out

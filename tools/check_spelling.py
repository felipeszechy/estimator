"""Fail if user-facing text uses American spellings listed in spelling_en_GB.csv.

Checks the domain catalogue, rule files and all files under ui/src.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPELLING = ROOT / "docs" / "domain" / "spelling_en_GB.csv"


def banned_words() -> dict[str, str]:
    out = {}
    with open(SPELLING, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            us = re.sub(r"\s*\(.*\)", "", row["not_en_US"]).strip().lower()
            gb = re.sub(r"\s*\(.*\)", "", row["use_en_GB"]).strip()
            if us and us != gb.lower():
                out[us] = gb
    # 'meter' is allowed for instruments (hour meter); 'program' for software
    out.pop("meter", None)
    out.pop("program", None)
    out.pop("license", None)
    return out


def texts():
    with open(ROOT / "docs/domain/domain_catalogue_fields.csv", newline="", encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            yield f"domain_catalogue_fields.csv:{i}", row["display_name"] + " " + row["description"]
    with open(ROOT / "docs/domain/domain_catalogue_entities.csv", newline="", encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            yield f"domain_catalogue_entities.csv:{i}", row["display_name"] + " " + row["description"]
    for p in sorted((ROOT / "rules").glob("*.rules")):
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
            yield f"{p.relative_to(ROOT)}:{i}", line
    ui = ROOT / "ui" / "src"
    if ui.exists():
        for p in ui.rglob("*"):
            if p.suffix in {".ts", ".tsx", ".json", ".md"}:
                for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
                    yield f"{p.relative_to(ROOT)}:{i}", line


def main() -> int:
    banned = banned_words()
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, banned)) + r")\w*\b", re.IGNORECASE)
    problems = []
    for where, text in texts():
        for m in pattern.finditer(text):
            problems.append(f"{where}: '{m.group(0)}' should use '{banned[m.group(1).lower()]}'")
    for p in problems:
        print(p)
    print(f"{len(problems)} spelling problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

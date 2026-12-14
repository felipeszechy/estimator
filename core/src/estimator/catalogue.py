"""Load the domain catalogue from docs/domain."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

DOMAIN_DIR = Path(__file__).resolve().parents[3] / "docs" / "domain"


@dataclass(frozen=True)
class Field:
    module: str
    entity_id: str
    field_id: str
    display_name: str
    type: str
    unit: str
    description: str
    legacy_source: str


def load_fields(domain_dir: Path = DOMAIN_DIR) -> list[Field]:
    with open(domain_dir / "domain_catalogue_fields.csv", newline="", encoding="utf-8") as f:
        return [Field(**row) for row in csv.DictReader(f)]


def load_entities(domain_dir: Path = DOMAIN_DIR) -> list[dict[str, str]]:
    with open(domain_dir / "domain_catalogue_entities.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

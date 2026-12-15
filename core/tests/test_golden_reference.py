"""Golden test against a reference workbook's stored values.

The reference data is extracted with tools/extract_reference.py into a folder outside the
repository, named by ESTIMATOR_REFERENCE_DIR. Without it, these tests are skipped.
"""

import json
import os
from pathlib import Path

import pytest

from estimator.domain import legacy_reference

REF = os.environ.get("ESTIMATOR_REFERENCE_DIR")
FILE = Path(REF) / "reference_load_and_haul_fleet2.json" if REF else None
pytestmark = pytest.mark.skipif(not (FILE and FILE.exists()), reason="no reference data (ESTIMATOR_REFERENCE_DIR)")

CHECKS = {
    "truck_volume": "TruckVol", "passes": "NumPasses", "load_time": "LoadTime", "truck_cycle": "TruckCycle",
    "truck_number": "TruckNum", "truck_number_limited": "TruckInf", "loader_productivity": "LoaderProductivity",
    "production_hours": "ProductionH", "loader_hours": "LoaderH", "truck_hours": "TruckH",
}


@pytest.fixture(scope="module")
def data():
    return json.loads(FILE.read_text())


def test_emulation_reproduces_every_stored_value(data):
    m = legacy_reference.build_model()
    blocks = legacy_reference.load_reference(m, data)
    assert len(blocks) > 0
    mismatches = []
    for b in blocks:
        key = f"row{b['row']}"
        for fld, col in CHECKS.items():
            got, want = m.value("LegacyBlock", fld, key), b[col]
            if want is None:
                continue
            if not (abs(got - want) <= 1e-9 * max(1.0, abs(want))):
                mismatches.append(f"{key} {fld}: engine {got} vs stored {want}")
    assert mismatches == []


def test_emulation_total_truck_hours_match(data):
    m = legacy_reference.build_model()
    blocks = legacy_reference.load_reference(m, data)
    total = sum(m.value("LegacyBlock", "truck_hours", f"row{b['row']}") for b in blocks)
    assert total == pytest.approx(sum(b["TruckH"] for b in blocks), rel=1e-12)


def test_estimator_rules_equal_the_emulation_with_every_correction(data):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import golden_report

    corrected = golden_report.legacy_totals(data, tuple(golden_report.FIXES))
    estimator = golden_report.estimator_totals(data)
    assert estimator["loader_hours"] == pytest.approx(corrected["loader_hours"], rel=1e-12)
    assert estimator["truck_hours"] == pytest.approx(corrected["truck_hours"], rel=1e-12)

"""Units on site kept while a later period needs them, a cap on units, and a block's own truck fuel burn."""

import numpy as np
import pytest

from estimator.domain.project import build_model, load_project
from estimator.sample import sample_project


def _m(doc):
    return load_project(build_model(), doc["data"])


def _col(m, ent, f):
    return np.asarray(m.column(ent, f)[0], dtype=float)


def _series(m, f, model):
    t = m.tables["EquipmentPeriod"]
    idx = [i for i, k in enumerate(t.keys) if k.split("|")[0] == model]
    return _col(m, "EquipmentPeriod", f)[idx]


def _busiest_truck(m):
    return "RT136"


def test_units_stay_while_a_later_period_needs_them():
    doc = sample_project()
    m = _m(doc)
    truck = _busiest_truck(m)
    row = next(r for r in doc["data"]["EquipmentModel"] if r["key"] == truck)
    row["demobilisation"] = "When No Longer Needed"
    m = _m(doc)
    need = _series(m, "units_needed", truck)
    site = _series(m, "units_on_site", truck)
    expected = np.minimum(np.maximum.accumulate(need), np.maximum.accumulate(need[::-1])[::-1])
    assert site == pytest.approx(expected)
    assert site[-1] == need[-1]  # nothing kept after the last need


def test_the_most_units_on_site_caps_the_units_needed():
    doc = sample_project()
    m = _m(doc)
    truck = _busiest_truck(m)
    peak = _series(m, "units_needed", truck).max()
    assert peak >= 2
    row = next(r for r in doc["data"]["EquipmentModel"] if r["key"] == truck)
    row["maximum_units"] = peak - 1
    m = _m(doc)
    assert _series(m, "units_needed", truck).max() == peak - 1


def test_a_block_fuel_burn_changes_hauling_fuel_only():
    doc = sample_project()
    base = _m(doc)
    blk = doc["data"]["Block"][0]
    truck = next(f for f in doc["data"]["Fleet"] if f["key"] == blk["fleet"])["truck"]
    burn = base.value("EquipmentModel", "fuel_burn", truck)
    blk["truck_fuel_burn"] = burn - 10
    m = _m(doc)
    hours = base.value("Block", "truck_hours", blk["key"])
    t = lambda mm, f: mm.value("Totals", f, mm.tables["Totals"].keys[0])  # noqa: E731
    assert t(base, "fuel_litres") - t(m, "fuel_litres") == pytest.approx(10 * hours, rel=1e-6)
    price = base.value("OperatingParameters", "diesel_price", base.tables["OperatingParameters"].keys[0])
    assert t(base, "total_cost") - t(m, "total_cost") == pytest.approx(10 * hours * price, rel=1e-6)

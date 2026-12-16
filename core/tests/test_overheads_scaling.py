"""Indirects that follow the work, and establishment with quantity, sunk cost and a spread over periods."""

import math

import numpy as np
import pytest

from estimator.checks import run_checks
from estimator.domain.project import build_model, load_project
from estimator.sample import sample_project


def _m(doc):
    return load_project(build_model(), doc["data"])


def _col(m, ent, f):
    return np.asarray(m.column(ent, f)[0], dtype=float)


def _item_cost(m, ent, key):
    return float(_col(m, ent, "cost")[m.tables[ent].keys.index(key)])


def _period_sum(m, f, lo, hi):
    num = _col(m, "Period", "number")
    return float(_col(m, "Period", f)[(num >= lo) & (num <= hi)].sum())


@pytest.mark.parametrize("basis,field,scale", [
    ("Per bcm", "volume", 1.0), ("Per wmt", "wet_mass", 1.0), ("Per Equipment Hour", "equipment_hours", 1.0),
    ("Per Labour Hour", "labour_hours", 1.0), ("Per Dig Shift", "dig_shifts", 1.0)])
def test_indirect_follows_the_work(basis, field, scale):
    doc = sample_project()
    doc["data"]["IndirectItem"].append({"key": "I-X", "description": "Scaling item", "basis": basis, "unit_rate": 2.5,
                                        "quantity": 2, "start_period": 1, "end_period": 6})
    m = _m(doc)
    want = 2.5 * 2 * _period_sum(m, field, 1, 6) * scale
    assert want > 0
    assert math.isclose(_item_cost(m, "IndirectItem", "I-X"), want, rel_tol=1e-9)


def test_indirect_per_year_and_blank_quantity():
    doc = sample_project()
    doc["data"]["IndirectItem"].append({"key": "I-Y", "description": "Licence", "basis": "Per Year", "unit_rate": 12_000,
                                        "start_period": 1, "end_period": 12})
    m = _m(doc)
    assert math.isclose(_item_cost(m, "IndirectItem", "I-Y"), 1_000 * _period_sum(m, "months", 1, 12), rel_tol=1e-9)


def test_establishment_quantity_sunk_and_spread():
    doc = sample_project()
    doc["data"]["EstablishmentItem"].append({"key": "E-X", "description": "Workshop modules", "quantity": 4, "unit_cost": 50_000,
                                             "sunk_cost": 20_000, "sunk_share": 10, "period_number": 1, "end_period": 4})
    m = _m(doc)
    charged = 200_000 * 0.9 - 20_000
    keys = m.tables["EstablishmentPeriod"].keys
    cost = _col(m, "EstablishmentPeriod", "cost")
    mine = {k.split("|")[1]: cost[i] for i, k in enumerate(keys) if k.startswith("E-X|")}
    assert math.isclose(sum(mine.values()), charged, rel_tol=1e-9)
    assert sum(1 for v in mine.values() if v > 0) == 4
    # Lump sums in one period still work, and nothing errors.
    assert not [c for c in run_checks(m, doc["sor"]) if c.code == "K02" and not c.passed]

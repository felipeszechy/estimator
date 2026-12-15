"""The model must never show a stale value: every change updates everything that depends on it."""

import random

import pytest

from estimator.domain.project import build_model
from tests.fixtures import load_sample


def test_reading_after_a_change_never_needs_an_explicit_calculate():
    m = load_sample()
    before = m.value("Fleet", "cost", "F1")
    m.set_input("BlockQuantity", "q1", "volume", 200_000, author="test")
    assert not m.is_current
    after = m.value("Fleet", "cost", "F1")  # no calculate() call
    assert after > before and m.is_current


def test_changes_reach_every_level():
    m = load_sample()
    cost = m.value("Fleet", "cost", "F1")
    # a parameter two references away from the fleet total
    m.set_input("OperatingParameters", "OperatingParameters", "diesel_price", 2.0, author="test")
    assert m.value("Fleet", "cost", "F1") > cost
    # a reference change: move a block to another material
    m.set_input("Block", "B2", "material", "OXW", author="test")
    assert m.value("Block", "truck_limit", "B2") != pytest.approx(m.value("Block", "truck_limit", "B1"))
    assert m.value("Block", "wet_mass", "B2") == pytest.approx(50_000 * 1.9 * 1.12)
    assert m.value("Totals", "total_cost") == pytest.approx(sum(m.value("Period", "total_cost", p) for p in ("P-1", "P1", "P2", "P3")))
    assert m.verify_against_full_recalculation() == []


def test_affected_by_lists_the_whole_chain():
    m = build_model()
    chain = m.affected_by("EquipmentModel", "bucket_capacity")
    assert {"Block.passes", "Fleet.cost", "Period.total_cost", "Totals.sell_value"} <= set(chain)


def test_columns_cannot_be_edited_behind_the_engine():
    m = load_sample()
    v, _ = m.column("Block", "truck_hours")
    with pytest.raises(ValueError):
        v[0] = 1.0


@pytest.mark.parametrize("seed", range(5))
def test_incremental_equals_full_recalculation_after_random_edits(seed):
    rng = random.Random(seed)
    m = load_sample()
    edits = [
        ("BlockQuantity", "q1", "volume", lambda: rng.uniform(1e4, 3e5)),
        ("MarkupSet", "MarkupSet", "margin", lambda: rng.uniform(3, 12)),
        ("BlastPattern", "BP", "burden", lambda: rng.uniform(4, 7)),
        ("Block", "B2", "loaded_travel_time", lambda: rng.uniform(2, 15)),
        ("MaterialType", "FRW", "swell_factor", lambda: rng.uniform(20, 45)),
        ("EquipmentModel", "RT136", "payload", lambda: rng.uniform(90, 200)),
        ("EquipmentModel", "EX250", "cycle_time", lambda: rng.uniform(25, 40)),
        ("Fleet", "F1", "max_trucks", lambda: rng.randint(3, 9)),
        ("OperatingParameters", "OperatingParameters", "interest_rate", lambda: rng.uniform(4, 12)),
        ("Block", "B2", "material", lambda: rng.choice(["FRW", "OXW"])),
    ]
    for _ in range(25):
        entity, key, name, gen = rng.choice(edits)
        m.set_input(entity, key, name, gen(), author="test")
        if rng.random() < 0.3:
            m.set_override("Block", "B1", "truck_productivity", rng.uniform(100, 300), reason="test", author="test")
        if rng.random() < 0.5:
            m.value("Fleet", "cost", "F1")
    assert m.verify_against_full_recalculation() == []

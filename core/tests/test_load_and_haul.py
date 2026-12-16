import math

import pytest

from tests.fixtures import load_sample


@pytest.fixture()
def model():
    return load_sample()


LIMIT = min(78 / 1.3, 136 / 2.52, 70)          # heaped, payload and bank limits, all in bcm
BUCKET_BANK = 22 * 0.9 / 1.3


def test_material_densities(model):
    assert model.value("MaterialType", "in_situ_density_wet", "FRW") == pytest.approx(2.52)
    assert model.value("MaterialType", "loose_density", "FRW") == pytest.approx(2.52 / 1.3)


def test_truck_loading(model):
    assert model.value("Block", "truck_limit", "B1") == pytest.approx(LIMIT)
    assert model.value("Block", "passes", "B1") == math.ceil(LIMIT / BUCKET_BANK) == 4
    assert model.value("Block", "truck_load", "B1") == pytest.approx(LIMIT)
    assert model.value("Block", "load_time", "B1") == pytest.approx(2.0)
    assert model.value("Block", "truck_cycle_time", "B1") == pytest.approx(16.7)


def test_trucks_and_fleet_production(model):
    loader = LIMIT / 2.7 * 60 * 0.80
    truck = LIMIT / 16.7 * 60 * 0.85
    assert model.value("Block", "loader_productivity", "B1") == pytest.approx(loader)
    assert model.value("Block", "trucks_required", "B1") == pytest.approx(loader / truck)
    assert model.value("Block", "trucks_assigned", "B1") == 6
    assert model.value("Block", "fleet_productivity", "B1") == pytest.approx(min(loader, truck * 6))
    assert model.value("Block", "truck_hours", "B1") == pytest.approx(100_000 / min(loader, truck * 6) * 6)


def test_operating_rate_includes_labour(model):
    op = model.value("Labour", "hourly_cost", "OP")
    fit = model.value("Labour", "hourly_cost", "FIT")
    assert op > 50
    assert model.value("EquipmentModel", "labour_rate", "RT136") == pytest.approx(op + 0.25 * fit)


def test_trucks_stay_within_fleet_limits(model):
    model.set_input("Fleet", "F1", "max_trucks", 4, author="test")
    assert model.value("Block", "trucks_assigned", "B1") == 4
    truck = LIMIT / 16.7 * 60 * 0.85
    assert model.value("Block", "fleet_productivity", "B1") == pytest.approx(truck * 4)


def test_fleet_totals_match_blocks(model):
    hours = model.value("Block", "truck_hours", "B1") + model.value("Block", "truck_hours", "B2")
    assert model.value("Fleet", "truck_hours", "F1") == pytest.approx(hours)
    cost = model.value("Block", "load_and_haul_cost", "B1") + model.value("Block", "load_and_haul_cost", "B2")
    assert model.value("Fleet", "cost", "F1") == pytest.approx(cost)
    assert model.value("Fleet", "cost_per_bcm", "F1") == pytest.approx(cost / 150_000)


def test_client_supplied_diesel_removes_fuel_cost(model):
    assert model.value("EquipmentModel", "fuel_rate", "RT136") == pytest.approx(80 * 1.30)
    model.set_input("OperatingParameters", "OperatingParameters", "diesel_supplied_by_contractor", 0,
                    author="estimator", reason="Client supplies diesel")
    assert model.value("EquipmentModel", "fuel_rate", "RT136") == 0


def test_trace_of_block_cost_reaches_equipment(model):
    t = model.trace("Block", "truck_cost", "B1", depth=3)

    def walk(node):
        for i in node["inputs"]:
            yield (i["entity"], i["field"])
            yield from walk(i)
    names = set(walk(t))
    assert ("BlockFleet", "truck_cost") in names  # the block reads its own fleet's line
    assert ("EquipmentModel", "base_operating_rate") in names

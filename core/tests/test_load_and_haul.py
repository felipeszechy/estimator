import pytest

from estimator.domain.load_and_haul import build_model


@pytest.fixture()
def model():
    m = build_model()
    m.load("OperatingParameters", [{"utilisation": 80, "interest_rate": 8, "diesel_price": 1.30,
                                    "diesel_supplied_by_contractor": 1}])
    m.load("MaterialType", [{"key": "FRW", "weathering": "Fresh", "in_situ_density_dry": 2.4,
                             "moisture_content": 5, "swell_factor": 30, "fill_factor": 90}])
    m.load("EquipmentModel", [
        {"key": "EX250", "group": "Excavator", "capital_cost": 5_000_000, "residual_value": 1_000_000,
         "depreciation_months": 60, "hours_per_month": 400, "maintenance_rate": 150, "tyre_rate": 0,
         "fuel_burn": 120, "bucket_capacity": 22, "cycle_time": 30},
        {"key": "RT136", "group": "Truck", "capital_cost": 3_000_000, "residual_value": 500_000,
         "depreciation_months": 60, "hours_per_month": 450, "maintenance_rate": 90, "tyre_rate": 25,
         "fuel_burn": 80, "payload": 136, "heaped_capacity": 78, "spot_time": 0.7, "dump_time": 1.0},
    ])
    m.load("Fleet", [{"key": "F1", "loader": "EX250", "truck": "RT136", "truck_count": 5}])
    m.load("Block", [
        {"key": "B1", "material": "FRW", "fleet": "F1", "volume": 100_000,
         "loaded_travel_time": 8, "unloaded_travel_time": 5},
        {"key": "B2", "material": "FRW", "fleet": "F1", "volume": 50_000,
         "loaded_travel_time": 4, "unloaded_travel_time": 3},
    ])
    m.calculate()
    return m


def test_material_densities(model):
    assert model.value("MaterialType", "in_situ_density_wet", "FRW") == pytest.approx(2.52)
    assert model.value("MaterialType", "loose_density", "FRW") == pytest.approx(2.52 / 1.3)


def test_truck_loading(model):
    # mass limit 136 / (19.8 x 1.938) = 3.54 passes, volume limit 78 / 19.8 = 3.94: 4 passes
    assert model.value("Block", "passes", "B1") == 4
    assert model.value("Block", "truck_load", "B1") == pytest.approx(4 * 19.8 / 1.3)
    assert model.value("Block", "load_time", "B1") == pytest.approx(2.0)
    assert model.value("Block", "truck_cycle_time", "B1") == pytest.approx(16.7)


def test_fleet_production_uses_lower_of_loader_and_trucks(model):
    load = 4 * 19.8 / 1.3
    loader = load / 2.7 * 60 * 0.8
    trucks = load / 16.7 * 60 * 0.8 * 5
    assert model.value("Block", "loader_productivity", "B1") == pytest.approx(loader)
    assert model.value("Block", "fleet_productivity", "B1") == pytest.approx(min(loader, trucks))
    assert model.value("Block", "loader_hours", "B1") == pytest.approx(100_000 / min(loader, trucks))


def test_fleet_totals_close_to_blocks(model):
    hours = model.value("Block", "truck_hours", "B1") + model.value("Block", "truck_hours", "B2")
    assert model.value("Fleet", "truck_hours", "F1") == pytest.approx(hours)
    cost = model.value("Block", "load_and_haul_cost", "B1") + model.value("Block", "load_and_haul_cost", "B2")
    assert model.value("Fleet", "cost", "F1") == pytest.approx(cost)
    assert model.value("Fleet", "cost_per_bcm", "F1") == pytest.approx(cost / 150_000)


def test_client_supplied_diesel_removes_fuel_cost(model):
    before = model.value("EquipmentModel", "fuel_rate", "RT136")
    assert before == pytest.approx(80 * 1.30)
    model.set_input("OperatingParameters", "OperatingParameters", "diesel_supplied_by_contractor", 0,
                    author="estimator", reason="Client supplies diesel")
    model.calculate()
    assert model.value("EquipmentModel", "fuel_rate", "RT136") == 0


def test_trace_of_block_cost_reaches_equipment(model):
    t = model.trace("Block", "truck_cost", "B1", depth=2)
    names = {(i["entity"], i["field"]) for i in t["inputs"]}
    assert ("EquipmentModel", "operating_rate") in names

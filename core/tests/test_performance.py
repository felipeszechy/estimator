"""Scale check: a large synthetic project must calculate quickly."""

import time

from estimator.domain.load_and_haul import build_model


def test_twenty_thousand_blocks_calculate_in_under_two_seconds():
    m = build_model()
    m.load("OperatingParameters", [{"interest_rate": 8, "diesel_price": 1.3,
                                    "diesel_supplied_by_contractor": 1}])
    m.load("MaterialType", [{"key": f"M{i}", "in_situ_density_dry": 2.0 + i / 10, "moisture_content": 5,
                             "swell_factor": 30, "fill_factor": 90} for i in range(6)])
    eq = []
    for i in range(10):
        eq.append({"key": f"L{i}", "capital_cost": 5e6, "residual_value": 1e6, "depreciation_months": 60,
                   "hours_per_month": 400, "maintenance_rate": 150, "tyre_rate": 0, "fuel_burn": 120,
                   "bucket_capacity": 15 + i, "cycle_time": 30, "efficiency": 80})
        eq.append({"key": f"T{i}", "capital_cost": 3e6, "residual_value": 5e5, "depreciation_months": 60,
                   "hours_per_month": 450, "maintenance_rate": 90, "tyre_rate": 25, "fuel_burn": 80,
                   "payload": 90 + 10 * i, "heaped_capacity": 60 + 5 * i, "max_bank_volume": 80,
                   "spot_time": 0.7, "dump_time": 1.0, "efficiency": 85})
    m.load("EquipmentModel", eq)
    m.load("Fleet", [{"key": f"F{i}", "loader": f"L{i}", "truck": f"T{i}", "min_trucks": 2, "max_trucks": 4 + i % 4, "round_trucks": 1}
                     for i in range(10)])
    m.load("Block", [{"key": f"B{i}", "material": f"M{i % 6}", "fleet": f"F{i % 10}", "volume": 10_000 + i,
                      "loaded_travel_time": 5 + i % 9, "unloaded_travel_time": 3 + i % 7} for i in range(20_000)])
    start = time.perf_counter()
    m.calculate()
    full = time.perf_counter() - start
    assert full < 2.0, f"full calculation took {full:.2f} s"
    m.set_input("Block", "B5", "volume", 12_345, author="test")
    start = time.perf_counter()
    m.calculate()
    assert time.perf_counter() - start < full + 0.5
    assert m.verify_against_full_recalculation() == []

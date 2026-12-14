"""Synthetic sample project used by tests. Not real project data."""


def load_sample(m):
    m.load("OperatingParameters", [{"interest_rate": 8, "diesel_price": 1.30, "diesel_supplied_by_contractor": 1}])
    m.load("MaterialType", [
        {"key": "FRW", "weathering": "Fresh", "in_situ_density_dry": 2.4, "moisture_content": 5,
         "swell_factor": 30, "fill_factor": 90},
        {"key": "OXW", "weathering": "Oxide", "in_situ_density_dry": 1.9, "moisture_content": 12,
         "swell_factor": 25, "fill_factor": 95},
    ])
    m.load("EquipmentModel", [
        {"key": "EX250", "group": "Excavator", "capital_cost": 5_000_000, "residual_value": 1_000_000,
         "depreciation_months": 60, "hours_per_month": 400, "maintenance_rate": 150, "tyre_rate": 0,
         "fuel_burn": 120, "bucket_capacity": 22, "cycle_time": 30, "efficiency": 80},
        {"key": "RT136", "group": "Truck", "capital_cost": 3_000_000, "residual_value": 500_000,
         "depreciation_months": 60, "hours_per_month": 450, "maintenance_rate": 90, "tyre_rate": 25,
         "fuel_burn": 80, "payload": 136, "heaped_capacity": 78, "max_bank_volume": 70,
         "spot_time": 0.7, "dump_time": 1.0, "efficiency": 85},
    ])
    m.load("Fleet", [{"key": "F1", "loader": "EX250", "truck": "RT136", "min_trucks": 2, "max_trucks": 6,
                      "round_trucks": 1}])
    m.load("Block", [
        {"key": "B1", "material": "FRW", "fleet": "F1", "volume": 100_000,
         "loaded_travel_time": 8, "unloaded_travel_time": 5},
        {"key": "B2", "material": "FRW", "fleet": "F1", "volume": 50_000,
         "loaded_travel_time": 4, "unloaded_travel_time": 3},
    ])
    m.calculate()
    return m

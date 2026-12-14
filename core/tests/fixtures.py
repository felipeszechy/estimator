"""Small synthetic project used by tests. Not real project data."""

from estimator.domain.project import build_model, load_project

ROLE = {"annual_salary": 120_000, "on_costs": 25, "paid_hours": 2_000, "roster_factor": 1.5,
        "travel_and_accommodation": 2_000}


def sample_data():
    return {
        "OperatingParameters": [{"interest_rate": 8, "diesel_price": 1.30, "diesel_supplied_by_contractor": 1,
                                 "dayworks_factor": 1.0, "shifts_per_day": 2, "hours_per_shift": 10}],
        "MarkupSet": [{"overhead": 5, "insurance": 1, "contingency": 2, "margin": 8}],
        "Period": [{"key": f"P{n}", "number": n, "days": 30, "months": 30 * 12 / 365.25, "label": f"P{n}",
                    "phase": "Operations" if n > 0 else "Pre-project"} for n in (-1, 1, 2, 3)],
        "Role": [{"key": "OP", "title": "Operator", **ROLE}, {"key": "FIT", "title": "Fitter", **ROLE},
                 {"key": "NIL", "title": "No Labour", "annual_salary": 0, "on_costs": 0, "paid_hours": 2_000,
                  "roster_factor": 0, "travel_and_accommodation": 0}],
        "MaterialType": [
            {"key": "FRW", "material_class": "Waste", "weathering": "Fresh", "in_situ_density_dry": 2.4,
             "moisture_content": 5, "swell_factor": 30, "fill_factor": 90},
            {"key": "OXW", "material_class": "Waste", "weathering": "Oxide", "in_situ_density_dry": 1.9,
             "moisture_content": 12, "swell_factor": 25, "fill_factor": 95},
        ],
        "EquipmentModel": [
            {"key": "EX250", "group": "Excavator", "operator_role": "NIL", "maintainer_role": "NIL",
             "operator_factor": 0, "maintenance_labour_factor": 0, "capital_cost": 5_000_000,
             "residual_value": 1_000_000, "depreciation_months": 60, "hours_per_month": 400,
             "maintenance_rate": 150, "tyre_rate": 0, "fuel_burn": 120, "bucket_capacity": 22, "cycle_time": 30,
             "efficiency": 80},
            {"key": "RT136", "group": "Truck", "operator_role": "OP", "maintainer_role": "FIT",
             "operator_factor": 1, "maintenance_labour_factor": 0.25, "capital_cost": 3_000_000,
             "residual_value": 500_000, "depreciation_months": 60, "hours_per_month": 450,
             "maintenance_rate": 90, "tyre_rate": 25, "fuel_burn": 80, "payload": 136, "heaped_capacity": 78,
             "max_bank_volume": 70, "spot_time": 0.7, "dump_time": 1.0, "efficiency": 85},
            {"key": "DR", "group": "Drill", "operator_role": "OP", "maintainer_role": "FIT", "operator_factor": 1,
             "maintenance_labour_factor": 0.3, "capital_cost": 1_500_000, "residual_value": 200_000,
             "depreciation_months": 60, "hours_per_month": 380, "maintenance_rate": 70, "tyre_rate": 0,
             "fuel_burn": 40, "efficiency": 80},
        ],
        "Fleet": [{"key": "F1", "loader": "EX250", "truck": "RT136", "min_trucks": 2, "max_trucks": 6,
                   "round_trucks": 1}],
        "BlastPattern": [{"key": "BP", "drill": "DR", "hole_diameter": 165, "burden": 5, "spacing": 6,
                          "bench_height": 10, "subdrill": 1, "stemming": 3.5, "explosive_density": 1.2,
                          "explosive_price": 1.1, "accessories_per_hole": 40, "penetration_rate": 30,
                          "drill_string_cost": 4}],
        "Block": [
            {"key": "B1", "material": "FRW", "fleet": "F1", "blast_pattern": "BP", "blast_share": 100,
             "loaded_travel_time": 8, "unloaded_travel_time": 5},
            {"key": "B2", "material": "FRW", "fleet": "F1", "blast_pattern": "BP", "blast_share": 50,
             "loaded_travel_time": 4, "unloaded_travel_time": 3},
        ],
        "BlockQuantity": [
            {"key": "q1", "block": "B1", "period": "P1", "volume": 60_000},
            {"key": "q2", "block": "B1", "period": "P2", "volume": 40_000},
            {"key": "q3", "block": "B2", "period": "P2", "volume": 50_000},
        ],
        "StaffPosition": [{"key": "S1", "role": "OP", "count": 2, "start_period": 1, "end_period": 3}],
        "IndirectItem": [{"key": "I1", "monthly_cost": 10_000, "start_period": -1, "end_period": 3}],
        "EstablishmentItem": [{"key": "E1", "cost": 500_000, "period_number": -1}],
    }


def load_sample(m=None, data=None):
    return load_project(m or build_model(), data or sample_data())

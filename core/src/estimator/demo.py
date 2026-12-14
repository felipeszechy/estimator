"""A complete demonstration project with history: three pits, three fleets, versions,
overrides and an audit trail. Every figure is invented.

    python -m estimator.demo "C:/Tenders/Granite Ridge Demo.estimator"
"""

from __future__ import annotations

import sys
from pathlib import Path

from .sample import labour_row, sample_project
from .store import Project


def demo_document() -> dict:
    doc = sample_project()
    d = doc["data"]
    doc["meta"].update(name="Granite Ridge Expansion Tender", client="Demonstration Mining Ltd",
                       note="Demonstration project: every figure is invented.")
    d["EquipmentModel"] += [
        dict(key="EX190", description="Excavator 190 t", group="Excavator", department="Production",
             operator_role="EXO", maintainer_role="FIT", operator_factor=1.0, maintenance_labour_factor=0.32,
             capital_cost=3_600_000, residual_value=700_000, depreciation_months=72, hours_per_month=420,
             maintenance_rate=128, tyre_rate=0, fuel_burn=95, efficiency=83, bucket_capacity=11, cycle_time=28),
        dict(key="RT100", description="Rigid Truck 100 t", group="Truck", department="Production",
             operator_role="TRO", maintainer_role="FIT", operator_factor=1.0, maintenance_labour_factor=0.23,
             capital_cost=2_250_000, residual_value=380_000, depreciation_months=72, hours_per_month=440,
             maintenance_rate=75, tyre_rate=25, fuel_burn=61, efficiency=86, payload=100, heaped_capacity=64,
             max_bank_volume=45, spot_time=0.7, dump_time=0.9),
    ]
    d["Fleet"].append({"key": "F3", "name": "Fleet 3 (East Pit)", "loader": "EX190", "truck": "RT100",
                       "min_trucks": 2, "max_trucks": 7, "round_trucks": 1})
    periods = [p for p in d["Period"] if p["phase"] == "Operations"]
    for i, rl in enumerate(range(470, 410, -10)):
        weathering = "OX" if i < 2 else ("TR" if i < 4 else "FR")
        for cls, share in (("W", 0.75), ("O", 0.25)):
            key = f"E1-{rl}-{weathering}{cls}"
            haul = 4.2 + 0.4 * i + (1.2 if cls == "O" else 0)
            d["Block"].append({"key": key, "pit": "East", "stage": "Stage 1", "bench": str(rl),
                               "destination": "ROM Pad" if cls == "O" else "East Waste Dump",
                               "material": f"{weathering}{cls}", "fleet": "F3", "blast_pattern": f"BP-{weathering}",
                               "blast_share": 20 if weathering == "OX" else 100,
                               "loaded_travel_time": round(haul * 1.25, 2), "unloaded_travel_time": round(haul, 2)})
            total = 120_000 * share * (1 + 0.05 * i)
            start = 8 + 2 * i
            for j in range(3):
                p = periods[min(start + j, len(periods) - 1)]
                d["BlockQuantity"].append({"key": f"{key}|{p['key']}|{j}", "block": key, "period": p["key"],
                                           "volume": round(total / 3, 1)})
    last = periods[-1]["number"]
    d["Labour"] += [
        labour_row("HSE", "Health and Safety Advisor", "Management", "Salary", 155_000, headcount=1, start=-1,
                   end=last, scope="Management", allowance=60.75),
        labour_row("SURV", "Surveyor", "Technical Services", "Salary", 150_000, headcount=2, start=1, end=last,
                   scope="Technical Services", allowance=60.75),
        labour_row("GRO", "Grader Operator", "Production", "Wages", 52, hire=(78.4, 11.1), allowance=60.75),
    ]
    d["IndirectItem"].append(dict(key="I-TRAIN", description="Training and Inductions", department="Management",
                                  scope="Fixed Monthly", monthly_cost=18_000, start_period=-1, end_period=last))
    doc["sor"].append({"code": "C1.3", "description": "Load and haul, East Pit, all material", "unit": "bcm",
                       "cost": [{"source": "load_and_haul", "fleet": "F3"}],
                       "quantity": {"source": "volume", "fleet": "F3"}})
    for item in doc["sor"]:
        if item["code"] in ("C1.1", "C1.2"):
            for c in item["cost"]:
                c["fleet"] = "F1,F2"
            item["quantity"]["fleet"] = "F1,F2"
    return doc


def create_demo(path: str | Path, author: str = "Demonstration") -> Path:
    path = Path(path)
    p = Project.create(path, demo_document(), author=author)
    try:
        p.save_version("Tender submission", "First priced submission")
        p.set_version_status(1, "In Review", "Commercial review")
        p.set_version_status(1, "Issued", "Submitted to Demonstration Mining Ltd")

        p.set_value("OperatingParameters", "OperatingParameters", "diesel_price", 1.41, "Fuel supplier quote, March")
        p.set_value("MarkupSet", "MarkupSet", "margin", 9.0, "Commercial review: margin raised")
        blocks = p.data()["Block"]
        p.set_value("Block", blocks[4]["key"], "loaded_travel_time", 9.5, "Revised haul road design")
        p.set_override("Block", blocks[0]["key"], "trucks_assigned", 5, "Client limits trucks on the ramp to five")
        p.set_value("EquipmentModel", "RT136", "maintenance_rate", 101.5, "Dealer maintenance contract")
        p.set_override("EquipmentModel", "EX250", "ownership_rate", 760, "Machine already owned: client-agreed rate")
        p.save_version("Clarification round 1", "Fuel, margin and haul road changes")
        p.set_version_status(2, "In Review", "Sent for approval")

        p.set_value("IndirectItem", "I-CAMP", "monthly_cost", 192_000, "Camp contract indexation")
    finally:
        p.close()
    return path


if __name__ == "__main__":
    out = create_demo(sys.argv[1] if len(sys.argv) > 1 else "Granite Ridge Demo.estimator")
    print(f"Created {out}")

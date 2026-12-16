"""A complete demonstration project with history: three pits, three fleets, versions,
overrides and an audit trail. Every figure is invented.

    python -m estimator.demo "C:/Tenders/Granite Ridge Demo.estimator"
"""

from __future__ import annotations

import sys
from pathlib import Path

from .sample import equipment_row, labour_row, sample_project
from .store import Project


def demo_document() -> dict:
    doc = sample_project()
    d = doc["data"]
    doc["meta"].update(name="Granite Ridge Expansion Tender", client="Demonstration Mining Ltd",
                       note="Demonstration project: every figure is invented.")
    d["EquipmentModel"] += [
        equipment_row("EX190", "Excavator 190 t", "Excavator", "Production", "EXO", 0.32, 3_600_000, 700_000,
                      minors=45, majors=58, oil=16, wear=(7, 11, 17), fuel_burn=95, efficiency=83,
                      mob=(65_000, 55_000), bucket_capacity=11, cycle_time=28),
        equipment_row("RT100", "Rigid Truck 100 t", "Truck", "Production", "TRO", 0.23, 2_250_000, 380_000,
                      minors=27, majors=35, oil=10, wear=(18, 25, 32), fuel_burn=61, efficiency=86, hours=440,
                      mob=(28_000, 24_000), payload=100, heaped_capacity=64, max_bank_volume=45,
                      spot_time=0.7, dump_time=0.9, flat_loaded_speed=32, flat_unloaded_speed=45, ramp_loaded_speed=11, ramp_unloaded_speed=24),
    ]
    d["FleetAncillary"].append({"key": "F3-DZ", "fleet": "F3", "equipment": "DZ65", "units_per_loader": 0.5})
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
    # Drill and blast catalogues, at the same density, price and rates as the patterns, so they read the same.
    d["Explosive"] = [
        {"key": "ANFO", "description": "ANFO, dry holes", "explosive_class": "ANFO", "density": 0.85, "price": 0.95,
         "diesel_per_tonne": 66, "supplier": "Explosives supplier"},
        {"key": "HANFO-115", "description": "Heavy ANFO 30/70", "explosive_class": "HANFO", "density": 1.15, "price": 1.05,
         "diesel_per_tonne": 47, "supplier": "Explosives supplier"},
        {"key": "HANFO-120", "description": "Heavy ANFO 50/50", "explosive_class": "HANFO", "density": 1.20, "price": 1.05,
         "diesel_per_tonne": 34, "supplier": "Explosives supplier"},
        {"key": "EMUL-125", "description": "Gassed emulsion, wet holes", "explosive_class": "Emulsion", "density": 1.25,
         "price": 1.05, "diesel_per_tonne": 20, "supplier": "Explosives supplier"},
        {"key": "PKG-PS", "description": "Packaged pre-split product", "explosive_class": "Packaged", "density": 1.15,
         "price": 4.20, "supplier": "Explosives supplier"},
    ]
    d["BlastAccessory"] = [
        {"key": "BST-400", "description": "Cast booster 400 g", "kind": "Booster", "price": 9.80},
        {"key": "DHD-500", "description": "Downhole delay 500 ms", "kind": "Downhole Delay", "price": 11.20},
        {"key": "TLD-42", "description": "Surface delay 42 ms", "kind": "Surface Delay", "price": 6.40},
        {"key": "LIL", "description": "Lead-in line, per shot", "kind": "Lead-in Line", "price": 85.0},
    ]
    d["PenetrationRate"] = [
        {"key": f"DR165-GR-{w[:2].upper()}", "description": f"165 mm rotary in granite, {w.lower()}", "drill": "DR165",
         "rock": "Granite", "bit_size": 165, "weathering": w, "higher_rate": hi, "lower_rate": lo, "modifier": 1}
        for w, hi, lo in (("Oxide", 48, 36), ("Transitional", 38, 28), ("Fresh", 28, 20))]
    for bp, ex, pr in (("BP-OX", "HANFO-115", "DR165-GR-OX"), ("BP-TR", "HANFO-120", "DR165-GR-TR"), ("BP-FR", "EMUL-125", "DR165-GR-FR")):
        next(r for r in d["BlastPattern"] if r["key"] == bp).update(explosive=ex, explosive_supply="Contractor", penetration=pr)
    d["StemmingMaterial"] = [{"key": "AGG-20", "description": "Crushed aggregate 20 mm", "density": 1.6, "price": 32,
                              "supplier": "Local quarry"}]
    last = periods[-1]["number"]
    d["Labour"] += [
        labour_row("HSE", "Health and Safety Advisor", "Management", "Salary", 155_000, headcount=1, start=-1,
                   end=last, scope="Management", allowance=60.75),
        labour_row("SURV", "Surveyor", "Technical Services", "Salary", 150_000, headcount=2, start=1, end=last,
                   scope="Technical Services", allowance=60.75),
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
    # Client schedules, in the client's order, so the Rate Builder shows a subtotal for each.
    names = {"A": "Schedule A, Mobilisation", "B": "Schedule B, Drill and Blast", "C": "Schedule C, Load and Haul",
             "D": "Schedule D, Fixed Monthly", "E": "Schedule E, Civil Works"}
    for item in doc["sor"]:
        item["schedule"] = names.get(item["code"][0], "")
    doc["sor"].sort(key=lambda it: it["code"])
    # Project identity, water, the discount rate and the ore blocks' dilution and recovery.
    d["OperatingParameters"][0].update(commodity="Gold", wacc=10, establishment_interest=7.5, personnel_water=180,
                                       drill_water=12)
    for e in d["EquipmentModel"]:
        e["undercarriage"] = "Tracks" if e["group"] in ("Excavator", "Dozer", "Drill") else "Tyres"
        if e["key"] == "WC50":
            e["water_per_hour"] = 25_000
    for b in d["Block"]:
        b["mine"] = "Granite Ridge"
        if b["material"].endswith("O"):
            b.update(dilution=8, recovery=95)
    d["EquipmentUnit"] = [
        {"key": "EX250-01", "model": "EX250", "serial": "DEMO-4410", "year": "2019", "hour_meter": 21_450, "owner": "Company"},
        {"key": "EX250-02", "model": "EX250", "serial": "DEMO-4417", "year": "2021", "hour_meter": 12_300, "owner": "Company"},
        {"key": "RT136-01", "model": "RT136", "serial": "DEMO-7720", "year": "2018", "hour_meter": 33_900, "owner": "Company"},
        {"key": "RT136-02", "model": "RT136", "serial": "DEMO-7731", "year": "2020", "hour_meter": 24_100, "owner": "Company"},
        {"key": "WC50-01", "model": "WC50", "serial": "DEMO-1105", "year": "2017", "hour_meter": 29_800, "owner": "Hire"},
    ]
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
        p.set_value("EquipmentModel", "RT136", "minors_rate", 39.5, "Dealer maintenance contract")
        p.set_override("EquipmentModel", "EX250", "ownership_rate", 140, "Machine already owned and part written down: client-agreed rate")
        p.save_version("Clarification round 1", "Fuel, margin and haul road changes")
        p.set_version_status(2, "In Review", "Sent for approval")

        p.set_value("IndirectItem", "I-CAMP", "unit_rate", 110, "Camp contract indexation")
    finally:
        p.close()
    return path


if __name__ == "__main__":
    out = create_demo(sys.argv[1] if len(sys.argv) > 1 else "Granite Ridge Demo.estimator")
    print(f"Created {out}")

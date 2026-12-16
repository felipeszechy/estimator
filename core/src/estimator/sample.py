"""A synthetic sample project, Granite Ridge. Every figure is invented for demonstration."""

from __future__ import annotations

import random
from datetime import date

from .calendar import Segment, build_periods

CALENDAR = {"start": "2025-10-01", "first_number": -3,
            "segments": [{"granularity": "month", "periods": 3, "phase": "Pre-project"},
                         {"granularity": "month", "periods": 24, "phase": "Operations"},
                         {"granularity": "quarter", "periods": 4, "phase": "Operations"}]}


def period_rows(calendar: dict) -> list[dict]:
    segs = [Segment(s["granularity"], int(s["periods"]), s.get("phase", "Operations")) for s in calendar["segments"]]
    ps = build_periods(date.fromisoformat(calendar["start"]), segs, int(calendar.get("first_number", 1)))
    return [{"key": p.key, "number": p.number, "days": p.days, "months": round(p.months, 6), "label": p.label,
             "granularity": p.granularity, "phase": p.phase, "start_date": p.start.isoformat()} for p in ps]


def labour_row(key: str, title: str, department: str, pay_type: str, base_pay: float, *,
               roster: tuple[int, int] = (14, 7), headcount: float | None = None, start: int | None = None,
               end: int | None = None, scope: str = "", allowance: float = 0.0,
               hire: tuple[float, float] = (0.0, 0.0)) -> dict:
    """A Labour row with the usual site defaults: FIFO, camp, 12-hour shifts, and 20 (staff) or 25 (wages) days of annual leave plus 1 long service and 5 sick days."""
    salaried = pay_type == "Salary"
    row = {"key": key, "title": title, "department": department, "pay_type": pay_type,
           "fifo": "Yes", "camp": "Yes", "scope": scope or department,
           "roster_on": roster[0], "roster_off": roster[1], "shift_hours": 12,
           "annual_leave": 20 if salaried else 25, "long_service_leave": 1, "sick_leave": 5,
           "base_pay": base_pay, "pay_basis": "Yearly" if salaried else "Hourly",
           "bonus": 5 if salaried else 0, "superannuation": 10.5, "training": 0.7,
           "workers_compensation": 2.62, "payroll_tax": 6.0,
           "hourly_allowance": 0, "daily_allowance": 0, "monthly_allowance": allowance, "travel_per_trip": 0,
           "hire_hourly_rate": hire[0], "hire_share": hire[1]}
    if headcount is not None:
        row.update(headcount=headcount, start_period=start, end_period=end)
    return row


def equipment_row(key: str, description: str, group: str, department: str, operator: str,
                  maintenance_labour: float, capital: float, residual: float, *, minors: float, majors: float,
                  oil: float, wear: tuple[float, float, float], fuel_burn: float, efficiency: float,
                  hours: float = 420, depreciation: float = 72, mob: tuple[float, float] = (0.0, 0.0),
                  operator_factor: float | None = None, ownership: str = "Variable", demobilise: str = "End of Project",
                  **extra) -> dict:
    """An equipment model with its maintenance split into minors, majors and oil, and wear by weathering."""
    return {"key": key, "description": description, "maker": "Generic", "condition": "New", "group": group,
            "department": department, "operator_role": operator, "maintainer_role": "FIT",
            **({} if operator_factor is None else {"operator_factor": operator_factor}),
            "maintenance_labour_factor": maintenance_labour,
            "capital_cost": capital, "residual_value": residual, "depreciation_months": depreciation,
            "ownership_basis": ownership, "hours_per_month": hours, "minimum_hours_per_month": 0,
            "mobilisation_cost": mob[0], "demobilisation_cost": mob[1], "demobilisation": demobilise,
            "minors_rate": minors, "majors_rate": majors, "attachment_rate": 0, "oil_and_lubricants_rate": oil,
            "wear_oxide": wear[0], "wear_transitional": wear[1], "wear_fresh": wear[2],
            "indirect_weathering": "Transitional", "fuel_burn": fuel_burn, "efficiency": efficiency, **extra}


ACCESSORIES = {"detonators_per_hole": 1, "detonator_price": 14.5, "boosters_per_hole": 1, "booster_price": 9.8,
               "surface_delays_per_hole": 1, "surface_delay_price": 7.6, "accessories_per_hole": 4,
               "stemming_cost": 1.1}


def component(key: str, item: str, cost: float, life: tuple[float, float, float]) -> dict:
    """A drill string component with its life in oxide, transitional and fresh rock."""
    return {"key": key, "drill_string": key.split("-")[0], "item": item, "unit_cost": cost,
            "life_oxide": life[0], "life_transitional": life[1], "life_fresh": life[2]}


def sample_project() -> dict:
    rng = random.Random(7)
    periods = period_rows(CALENDAR)
    op_periods = [p for p in periods if p["phase"] == "Operations"]
    first_op, last_op = op_periods[0]["number"], op_periods[-1]["number"]
    # One Labour table: salaried staff with fixed manning, and hourly wages driven by equipment hours.
    labour = [
        labour_row("PM", "Project Manager", "Management", "Salary", 260_000, roster=(8, 6), headcount=1,
                   start=-2, end=last_op, scope="Management"),
        labour_row("SUP", "Mining Supervisor", "Production", "Salary", 190_000, headcount=2, start=-1, end=last_op,
                   scope="Management", allowance=60.75),
        labour_row("ENG", "Mining Engineer", "Technical Services", "Salary", 170_000, headcount=2, start=-1,
                   end=last_op, scope="Technical Services", allowance=60.75),
        labour_row("SHF", "Shotfirer", "Drilling and Blasting", "Wages", 60, roster=(8, 6), headcount=2,
                   start=first_op, end=last_op, scope="Drilling and Blasting", hire=(94.0, 11.1)),
        labour_row("ADM", "Site Administrator", "Management", "Salary", 95_000, roster=(4, 3), headcount=2,
                   start=-1, end=last_op, scope="Management", allowance=60.75),
        labour_row("EXO", "Excavator Operator", "Production", "Wages", 65, hire=(98.0, 11.1), allowance=60.75),
        labour_row("TRO", "Dump Truck Operator", "Production", "Wages", 46, hire=(69.4, 11.1), allowance=60.75),
        labour_row("DRO", "Driller", "Drilling and Blasting", "Wages", 60, hire=(90.5, 11.1), allowance=60.75),
        labour_row("FIT", "Fitter", "Maintenance", "Wages", 67, hire=(100.7, 11.1)),
        labour_row("DZO", "Dozer Operator", "Production", "Wages", 58, hire=(86.0, 11.1), allowance=60.75),
        labour_row("GRO", "Grader Operator", "Production", "Wages", 52, hire=(78.4, 11.1), allowance=60.75),
        labour_row("NIL", "No Labour", "None", "Wages", 0, roster=(0, 0)),
    ]
    for row in labour:
        if row["pay_type"] == "Wages" and row["key"] != "NIL":
            row["round_headcount"] = "Yes"
    eq = [
        equipment_row("EX250", "Excavator 250 t", "Excavator", "Production", "EXO", 0.35, 4_900_000, 900_000,
                      minors=58, majors=72, oil=21, wear=(9, 14, 22), fuel_burn=118, efficiency=83,
                      mob=(85_000, 70_000), bucket_capacity=15, cycle_time=29, mechanical_availability=85),
        equipment_row("EX120", "Excavator 120 t", "Excavator", "Production", "EXO", 0.30, 2_300_000, 450_000,
                      minors=33, majors=40, oil=12, wear=(5, 8, 12), fuel_burn=70, efficiency=83,
                      mob=(45_000, 38_000), bucket_capacity=7, cycle_time=26),
        equipment_row("RT136", "Rigid Truck 136 t", "Truck", "Production", "TRO", 0.25, 3_100_000, 500_000,
                      minors=34, majors=45, oil=12, wear=(24, 31, 40), fuel_burn=78, efficiency=86,
                      hours=440, mob=(32_000, 28_000), mechanical_availability=90, payload=136, heaped_capacity=78, max_bank_volume=60,
                      spot_time=0.7, dump_time=1.0, flat_loaded_speed=32, flat_unloaded_speed=45, ramp_loaded_speed=11, ramp_unloaded_speed=24),
        equipment_row("RT90", "Rigid Truck 90 t", "Truck", "Production", "TRO", 0.22, 1_950_000, 320_000,
                      minors=24, majors=32, oil=9, wear=(16, 22, 29), fuel_burn=55, efficiency=86,
                      hours=440, mob=(26_000, 22_000), payload=91, heaped_capacity=60, max_bank_volume=41,
                      spot_time=0.7, dump_time=0.9, flat_loaded_speed=32, flat_unloaded_speed=45, ramp_loaded_speed=11, ramp_unloaded_speed=24),
        equipment_row("DR165", "Blasthole Drill 165 mm", "Drill", "Drilling and Blasting", "DRO", 0.33,
                      1_600_000, 250_000, minors=28, majors=33, oil=9, wear=(0, 0, 0), fuel_burn=42,
                      efficiency=80, hours=380, depreciation=60, mob=(30_000, 26_000),
                      mechanical_availability=82),
        equipment_row("DZ65", "Track Dozer 65 t", "Dozer", "Production", "DZO", 0.30, 1_750_000, 300_000,
                      minors=30, majors=38, oil=10, wear=(10, 15, 21), fuel_burn=62, efficiency=80,
                      mob=(30_000, 26_000)),
        equipment_row("GR16", "Motor Grader 16 ft", "Grader", "Production", "GRO", 0.20, 1_050_000, 200_000,
                      minors=17, majors=20, oil=6, wear=(6, 7, 8), fuel_burn=30, efficiency=80,
                      mob=(18_000, 15_000)),
        equipment_row("WC50", "Water Cart 50 kL", "Water Cart", "Production", "TRO", 0.20, 1_400_000, 250_000,
                      minors=20, majors=24, oil=7, wear=(9, 9, 9), fuel_burn=45, efficiency=85,
                      mob=(22_000, 18_000)),
        equipment_row("ST", "Service Truck", "Service", "Maintenance", "FIT", 0.0, 420_000, 80_000,
                      minors=8, majors=6, oil=2, wear=(3, 3, 3), fuel_burn=14, efficiency=100, hours=300,
                      mob=(6_000, 5_000)),
        equipment_row("LV", "Light Vehicle", "Light Vehicle", "Management", "NIL", 0.0, 85_000, 20_000,
                      minors=3, majors=2, oil=0.5, wear=(1, 1, 1), fuel_burn=4, efficiency=100, hours=250,
                      depreciation=36, mob=(1_500, 1_500), operator_factor=0.0, ownership="Fixed",
                      demobilise="When Not Required"),
        equipment_row("LP", "Lighting Plant", "Lighting", "Production", "NIL", 0.05, 45_000, 8_000,
                      minors=2, majors=1.5, oil=0.5, wear=(0, 0, 0), fuel_burn=3, efficiency=100, hours=330,
                      depreciation=48, mob=(800, 800), operator_factor=0.0),
    ]
    materials = []
    for code, cls, w, dry, moist, swell, fill in [
        ("OXW", "Waste", "Oxide", 1.95, 9, 25, 95), ("OXO", "Ore", "Oxide", 2.10, 8, 27, 93),
        ("TRW", "Waste", "Transitional", 2.35, 6, 30, 90), ("TRO", "Ore", "Transitional", 2.45, 5, 31, 89),
        ("FRW", "Waste", "Fresh", 2.65, 3, 35, 86), ("FRO", "Ore", "Fresh", 2.75, 3, 36, 85)]:
        materials.append({"key": code, "material_class": cls, "weathering": w, "in_situ_density_dry": dry,
                          "moisture_content": moist, "swell_factor": swell, "fill_factor": fill})
    patterns = [
        dict(key="BP-OX", weathering="Oxide", description="Oxide 165 mm, 6.0 x 6.9", drill="DR165", hole_diameter=165, burden=6.0,
             spacing=6.9, bench_height=10, subdrill=0.8, stemming=3.6, explosive_density=1.15,
             explosive_price=1.05, drill_string="DS165", **ACCESSORIES, penetration_rate=42, drill_string_cost=2.6),
        dict(key="BP-TR", weathering="Transitional", description="Transitional 165 mm, 5.0 x 5.8", drill="DR165", hole_diameter=165,
             burden=5.0, spacing=5.8, bench_height=10, subdrill=1.0, stemming=3.4, explosive_density=1.20,
             explosive_price=1.05, drill_string="DS165", **ACCESSORIES, penetration_rate=33, drill_string_cost=3.4),
        dict(key="BP-FR", weathering="Fresh", description="Fresh 165 mm, 4.4 x 5.1", drill="DR165", hole_diameter=165, burden=4.4,
             spacing=5.1, bench_height=10, subdrill=1.1, stemming=3.2, explosive_density=1.25,
             explosive_price=1.05, drill_string="DS165", **ACCESSORIES, penetration_rate=24, drill_string_cost=4.8,
             redrill=3),
    ]
    drill_strings = [{"key": "DS165", "description": "165 mm rotary string"}]
    components = [
        component("DS165-BIT", "Tricone Bit 165 mm", 3_900, (3_600, 2_400, 1_700)),
        component("DS165-ROD", "Drill Rod", 6_800, (40_000, 30_000, 24_000)),
        component("DS165-SUB", "Bit Sub", 1_150, (12_000, 9_000, 7_000)),
        component("DS165-STB", "Stabiliser", 2_700, (16_000, 12_000, 9_500)),
    ]
    presplit = [dict(key="PS-102", description="Pre-split 102 mm at 1.2 m", drill="DR165", drill_string="DS165",
                     weathering="Fresh", hole_angle=75, hole_diameter=102, spacing=1.2, bench_height=10, subdrill=0.5, stemming=1.0, redrill=5,
                     charge_per_metre=0.9, explosive_price=4.20, accessories_per_hole=14, penetration_rate=30,
                     drill_string_cost=3.0)]
    fleets = [{"key": "F1", "name": "Fleet 1", "loader": "EX250", "truck": "RT136", "min_trucks": 3,
               "max_trucks": 8, "round_trucks": 1},
              {"key": "F2", "name": "Fleet 2", "loader": "EX120", "truck": "RT90", "min_trucks": 2,
               "max_trucks": 5, "round_trucks": 1}]
    blocks, quantities = [], []
    n_op = len(op_periods)
    for pit, stages in (("North", 3), ("South", 2)):
        for stage in range(1, stages + 1):
            for bench_i, rl in enumerate(range(480, 380, -10)):
                weathering = "OX" if bench_i < 3 else ("TR" if bench_i < 5 else "FR")
                for cls, share in (("W", 0.8), ("O", 0.2)):
                    mat = f"{weathering}{cls}"
                    key = f"{pit[0]}{stage}-{rl}-{mat}"
                    fleet = "F2" if cls == "O" else "F1"
                    haul = 3.0 + 0.35 * bench_i + rng.uniform(0, 1.5) + (1.5 if cls == "O" else 0)
                    blocks.append({"key": key, "pit": pit, "stage": f"Stage {stage}", "bench": str(rl),
                                   "destination": "ROM Pad" if cls == "O" else f"{pit} Waste Dump",
                                   "material": mat, "fleet": fleet, "blast_pattern": f"BP-{weathering}",
                                   "blast_share": 20 if weathering == "OX" else 100,
                                   "loaded_travel_time": round(haul * 1.25, 2), "unloaded_travel_time": round(haul, 2),
                                   "loaded_haul_distance": round(haul * 0.42, 2),
                                   "unloaded_haul_distance": round(haul * 0.42, 2)})
                    if weathering == "FR" and cls == "W" and stage == stages:
                        blocks[-1].update(presplit_design="PS-102", presplit_area=1_800)
                    total = (180_000 if pit == "North" else 140_000) * share * (1 + 0.04 * bench_i)
                    start = min(n_op - 4, (stage - 1) * 6 + bench_i * 2 + (0 if pit == "North" else 3))
                    span = 4
                    for j in range(span):
                        p = op_periods[min(start + j, n_op - 1)]
                        scale = p["months"]
                        quantities.append({"key": f"{key}|{p['key']}|{j}", "block": key, "period": p["key"],
                                           "volume": round(total / span * min(scale, 1.0), 1)})
    indirects = [
        # Camp follows the people who stay in it; light vehicles are support equipment, not an indirect.
        dict(key="I-CAMP", description="Camp and Messing", department="Management", scope="Fixed Monthly",
             basis="Per Camp Manday", unit_rate=105, start_period=first_op, end_period=last_op),
        dict(key="I-IT", description="Office, IT and Communications", department="Management",
             scope="Fixed Monthly", monthly_cost=24_000, start_period=-2, end_period=last_op),
    ]
    establishment = [
        dict(key="E-MOB", description="Mobilisation of Personnel and Facilities", kind="Mobilisation",
             scope="Mobilisation", cost=1_900_000, period_number=-1),
        dict(key="E-EST", description="Site Establishment and Fit-out", kind="Establishment",
             scope="Mobilisation", cost=1_850_000, period_number=-2),
        dict(key="E-DEM", description="Demobilisation", kind="Demobilisation", scope="Demobilisation",
             cost=1_600_000, period_number=last_op),
    ]
    ancillaries = [
        {"key": "F1-DZ", "fleet": "F1", "equipment": "DZ65", "units_per_loader": 1.0},
        {"key": "F1-GR", "fleet": "F1", "equipment": "GR16", "units_per_loader": 0.5},
        {"key": "F1-WC", "fleet": "F1", "equipment": "WC50", "units_per_loader": 0.5},
        {"key": "F2-DZ", "fleet": "F2", "equipment": "DZ65", "units_per_loader": 0.5},
        {"key": "F2-WC", "fleet": "F2", "equipment": "WC50", "units_per_loader": 0.25},
    ]
    support = [
        dict(key="S-LV", description="Light Vehicles", equipment="LV", department="Management",
             scope="Fixed Monthly", units=8, start_period=-1, end_period=last_op),
        dict(key="S-ST", description="Service Truck", equipment="ST", department="Maintenance",
             scope="Fixed Monthly", units=2, start_period=first_op, end_period=last_op),
        dict(key="S-LP", description="Lighting Plants", equipment="LP", department="Production",
             scope="Fixed Monthly", units=6, start_period=first_op, end_period=last_op),
    ]
    misc = [
        dict(key="M-CLR", description="Clearing and Grubbing", unit="ha", department="Production",
             scope="Clearing", productivity=0.21, other_cost_per_unit=350),
        dict(key="M-TOP", description="Topsoil Stripping and Stockpiling", unit="bcm", department="Production",
             scope="Topsoil", productivity=440, other_cost_per_unit=0),
        dict(key="M-RD", description="Haul Road Construction", unit="m", department="Production",
             scope="Roads", productivity=24, other_cost_per_unit=42),
    ]
    misc_equipment = [
        {"key": "M-CLR-DZ", "activity": "M-CLR", "equipment": "DZ65", "units": 1},
        {"key": "M-TOP-DZ", "activity": "M-TOP", "equipment": "DZ65", "units": 1},
        {"key": "M-TOP-GR", "activity": "M-TOP", "equipment": "GR16", "units": 0.25},
        {"key": "M-RD-DZ", "activity": "M-RD", "equipment": "DZ65", "units": 1},
        {"key": "M-RD-GR", "activity": "M-RD", "equipment": "GR16", "units": 1},
        {"key": "M-RD-WC", "activity": "M-RD", "equipment": "WC50", "units": 0.75},
    ]
    misc_quantities = []
    pre = [p for p in periods if p["phase"] == "Pre-project"]
    for p in pre[-2:]:
        misc_quantities += [{"key": f"M-CLR|{p['key']}", "activity": "M-CLR", "period": p["key"], "quantity": 18},
                            {"key": f"M-TOP|{p['key']}", "activity": "M-TOP", "period": p["key"], "quantity": 27_000},
                            {"key": f"M-RD|{p['key']}", "activity": "M-RD", "period": p["key"], "quantity": 2_400}]
    for p in op_periods[6:12]:
        misc_quantities.append({"key": f"M-RD|{p['key']}", "activity": "M-RD", "period": p["key"], "quantity": 450})
    dayworks = [{"key": f"DW-{e['key']}", "description": e["description"], "equipment": e["key"]} for e in eq] + \
               [{"key": f"DW-{r['key']}", "description": r["title"], "labour": r["key"]}
                for r in labour if r["key"] != "NIL"]
    responsibility = [
        dict(key="R1", section="Site Establishment", description="Camp and messing", contractor="S/I",
             principal="", comments="Contractor supplies and operates"),
        dict(key="R2", section="Site Establishment", description="Power to the workshop", contractor="I",
             principal="S", comments="Principal supplies power at the site boundary"),
        dict(key="R3", section="Operations", description="Diesel", contractor="S", principal="",
             comments="Contractor supplies fuel"),
        dict(key="R4", section="Operations", description="Survey control", contractor="", principal="S/I",
             comments=""),
        dict(key="R5", section="Operations", description="Grade control drilling", contractor="X", principal="S/I",
             comments="Excluded from this tender"),
    ]
    notes = [dict(key="N1", date="2025-09-12", author="Estimator", topic="Basis",
                  text="Synthetic sample project. Every quantity and rate is invented for demonstration."),
             dict(key="N2", date="2025-09-15", author="Estimator", topic="Fleet",
                  text="Ancillary equipment works in proportion to loader hours.")]
    shift_losses = [
        dict(key="SL-START", description="Start of shift and pre-start", minutes=20, basis="Per Shift"),
        dict(key="SL-MEAL", description="Meal break", minutes=30, basis="Per Shift"),
        dict(key="SL-FUEL", description="Refuelling", minutes=10, basis="Per Shift"),
        dict(key="SL-BLAST", description="Blasting", minutes=60, basis="Per Week"),
        dict(key="SL-WEATHER", description="Weather", minutes=120, basis="Per Week"),
    ]
    return {
        "meta": {"name": "Granite Ridge Tender", "client": "Sample Client", "currency": "AUD",
                 "calendar": CALENDAR, "note": "Synthetic sample data for demonstration only."},
        "data": {
            "OperatingParameters": [{"interest_rate": 7.5, "diesel_price": 1.32, "diesel_supplied_by_contractor": 1,
                                     "dayworks_factor": 1.0, "shifts_per_day": 2, "hours_per_shift": 10.5,
                                     "base_availability": 88}],
            "MarkupSet": [{"overhead": 4.0, "insurance": 1.2, "contingency": 2.5, "margin": 8.0,
                           "margin_basis": "On Cost"}],
            "Period": periods, "Labour": labour, "MaterialType": materials, "EquipmentModel": eq,
            "Fleet": fleets, "BlastPattern": patterns, "Block": blocks, "BlockQuantity": quantities,
            "IndirectItem": indirects, "EstablishmentItem": establishment,
            "ShiftLoss": shift_losses, "FleetAncillary": ancillaries, "SupportEquipment": support,
            "DrillString": drill_strings, "DrillStringComponent": components, "PreSplitDesign": presplit,
            "MiscActivity": misc, "MiscActivityEquipment": misc_equipment, "MiscQuantity": misc_quantities,
            "DayworksItem": dayworks, "ResponsibilityItem": responsibility, "Note": notes,
        },
        "sor": sample_sor(),
    }


def sample_sor() -> list[dict]:
    """Client Schedule of Rates template, mapped to cost facts by attributes."""
    return [
        {"code": "A1.1", "description": "Mobilisation of plant and personnel", "unit": "LS",
         "cost": [{"source": "establishment", "scope": "Mobilisation"}, {"source": "equipment_mobilisation"}],
         "quantity": {"source": "lump_sum"}},
        {"code": "A1.2", "description": "Demobilisation", "unit": "LS",
         "cost": [{"source": "establishment", "scope": "Demobilisation"}, {"source": "equipment_demobilisation"}],
         "quantity": {"source": "lump_sum"}},
        {"code": "B1.1", "description": "Drill and blast, all material", "unit": "bcm",
         "cost": [{"source": "drill_and_blast"}, {"source": "labour", "scope": "Drilling and Blasting"}],
         "quantity": {"source": "blasted_volume"}},
        {"code": "C1.1", "description": "Load and haul waste to dump", "unit": "bcm",
         "cost": [{"source": "load_and_haul", "material_class": "Waste"}],
         "quantity": {"source": "volume", "material_class": "Waste"}},
        {"code": "C1.2", "description": "Load and haul ore to ROM pad", "unit": "wmt",
         "cost": [{"source": "load_and_haul", "material_class": "Ore"}],
         "quantity": {"source": "wet_mass", "material_class": "Ore"}},
        {"code": "D1.1", "description": "Fixed monthly site management and overheads", "unit": "month",
         "cost": [{"source": "labour", "scope": "Management"}, {"source": "labour", "scope": "Technical Services"},
                  {"source": "labour", "scope": "Production, Maintenance, None"},
                  {"source": "indirect"}, {"source": "support_equipment"}, {"source": "equipment_fixed"}],
         "quantity": {"source": "operating_months"}},
        {"code": "E1.1", "description": "Clearing and grubbing", "unit": "ha",
         "cost": [{"source": "miscellaneous", "scope": "Clearing"}],
         "quantity": {"source": "misc_quantity", "scope": "Clearing"}},
        {"code": "E1.2", "description": "Strip and stockpile topsoil", "unit": "bcm",
         "cost": [{"source": "miscellaneous", "scope": "Topsoil"}],
         "quantity": {"source": "misc_quantity", "scope": "Topsoil"}},
        {"code": "E1.3", "description": "Construct haul roads", "unit": "m",
         "cost": [{"source": "miscellaneous", "scope": "Roads"}],
         "quantity": {"source": "misc_quantity", "scope": "Roads"}},
    ]

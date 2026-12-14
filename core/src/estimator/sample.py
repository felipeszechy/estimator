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
           "fifo": "Yes", "camp": "Yes", "scope": scope,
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
        labour_row("NIL", "No Labour", "None", "Wages", 0, roster=(0, 0)),
    ]
    eq = [
        dict(key="EX250", description="Excavator 250 t", group="Excavator", department="Production",
             operator_role="EXO", maintainer_role="FIT", operator_factor=1.0, maintenance_labour_factor=0.35,
             capital_cost=4_900_000, residual_value=900_000, depreciation_months=72, hours_per_month=420,
             maintenance_rate=165, tyre_rate=0, fuel_burn=118, efficiency=83, bucket_capacity=15, cycle_time=29),
        dict(key="EX120", description="Excavator 120 t", group="Excavator", department="Production",
             operator_role="EXO", maintainer_role="FIT", operator_factor=1.0, maintenance_labour_factor=0.30,
             capital_cost=2_300_000, residual_value=450_000, depreciation_months=72, hours_per_month=420,
             maintenance_rate=92, tyre_rate=0, fuel_burn=70, efficiency=83, bucket_capacity=7, cycle_time=26),
        dict(key="RT136", description="Rigid Truck 136 t", group="Truck", department="Production",
             operator_role="TRO", maintainer_role="FIT", operator_factor=1.0, maintenance_labour_factor=0.25,
             capital_cost=3_100_000, residual_value=500_000, depreciation_months=72, hours_per_month=440,
             maintenance_rate=96, tyre_rate=31, fuel_burn=78, efficiency=86, payload=136, heaped_capacity=78,
             max_bank_volume=60, spot_time=0.7, dump_time=1.0),
        dict(key="RT90", description="Rigid Truck 90 t", group="Truck", department="Production",
             operator_role="TRO", maintainer_role="FIT", operator_factor=1.0, maintenance_labour_factor=0.22,
             capital_cost=1_950_000, residual_value=320_000, depreciation_months=72, hours_per_month=440,
             maintenance_rate=68, tyre_rate=22, fuel_burn=55, efficiency=86, payload=91, heaped_capacity=60,
             max_bank_volume=41, spot_time=0.7, dump_time=0.9),
        dict(key="DR165", description="Blasthole Drill 165 mm", group="Drill", department="Drilling and Blasting",
             operator_role="DRO", maintainer_role="FIT", operator_factor=1.0, maintenance_labour_factor=0.33,
             capital_cost=1_600_000, residual_value=250_000, depreciation_months=60, hours_per_month=380,
             maintenance_rate=74, tyre_rate=0, fuel_burn=42, efficiency=80),
    ]
    materials = []
    for code, cls, w, dry, moist, swell, fill in [
        ("OXW", "Waste", "Oxide", 1.95, 9, 25, 95), ("OXO", "Ore", "Oxide", 2.10, 8, 27, 93),
        ("TRW", "Waste", "Transitional", 2.35, 6, 30, 90), ("TRO", "Ore", "Transitional", 2.45, 5, 31, 89),
        ("FRW", "Waste", "Fresh", 2.65, 3, 35, 86), ("FRO", "Ore", "Fresh", 2.75, 3, 36, 85)]:
        materials.append({"key": code, "material_class": cls, "weathering": w, "in_situ_density_dry": dry,
                          "moisture_content": moist, "swell_factor": swell, "fill_factor": fill})
    patterns = [
        dict(key="BP-OX", description="Oxide 165 mm, 6.0 x 6.9", drill="DR165", hole_diameter=165, burden=6.0,
             spacing=6.9, bench_height=10, subdrill=0.8, stemming=3.6, explosive_density=1.15,
             explosive_price=1.05, accessories_per_hole=38, penetration_rate=42, drill_string_cost=2.6),
        dict(key="BP-TR", description="Transitional 165 mm, 5.0 x 5.8", drill="DR165", hole_diameter=165,
             burden=5.0, spacing=5.8, bench_height=10, subdrill=1.0, stemming=3.4, explosive_density=1.20,
             explosive_price=1.05, accessories_per_hole=38, penetration_rate=33, drill_string_cost=3.4),
        dict(key="BP-FR", description="Fresh 165 mm, 4.4 x 5.1", drill="DR165", hole_diameter=165, burden=4.4,
             spacing=5.1, bench_height=10, subdrill=1.1, stemming=3.2, explosive_density=1.25,
             explosive_price=1.05, accessories_per_hole=38, penetration_rate=24, drill_string_cost=4.8),
    ]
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
                                   "loaded_travel_time": round(haul * 1.25, 2), "unloaded_travel_time": round(haul, 2)})
                    total = (180_000 if pit == "North" else 140_000) * share * (1 + 0.04 * bench_i)
                    start = min(n_op - 4, (stage - 1) * 6 + bench_i * 2 + (0 if pit == "North" else 3))
                    span = 4
                    for j in range(span):
                        p = op_periods[min(start + j, n_op - 1)]
                        scale = p["months"]
                        quantities.append({"key": f"{key}|{p['key']}|{j}", "block": key, "period": p["key"],
                                           "volume": round(total / span * min(scale, 1.0), 1)})
    indirects = [
        dict(key="I-CAMP", description="Camp and Messing", department="Management", scope="Fixed Monthly",
             monthly_cost=185_000, start_period=first_op, end_period=last_op),
        dict(key="I-LV", description="Light Vehicles", department="Management", scope="Fixed Monthly",
             monthly_cost=42_000, start_period=-1, end_period=last_op),
        dict(key="I-IT", description="Office, IT and Communications", department="Management",
             scope="Fixed Monthly", monthly_cost=24_000, start_period=-2, end_period=last_op),
        dict(key="I-SUP", description="Support Equipment (dozers, grader, water cart)", department="Production",
             scope="Fixed Monthly", monthly_cost=310_000, start_period=first_op, end_period=last_op),
    ]
    establishment = [
        dict(key="E-MOB", description="Mobilisation of Plant and Personnel", kind="Mobilisation",
             scope="Mobilisation", cost=3_400_000, period_number=-1),
        dict(key="E-EST", description="Site Establishment and Fit-out", kind="Establishment",
             scope="Mobilisation", cost=1_850_000, period_number=-2),
        dict(key="E-DEM", description="Demobilisation", kind="Demobilisation", scope="Demobilisation",
             cost=1_600_000, period_number=last_op),
    ]
    return {
        "meta": {"name": "Granite Ridge Tender", "client": "Sample Client", "currency": "AUD",
                 "calendar": CALENDAR, "note": "Synthetic sample data for demonstration only."},
        "data": {
            "OperatingParameters": [{"interest_rate": 7.5, "diesel_price": 1.32, "diesel_supplied_by_contractor": 1,
                                     "dayworks_factor": 1.0, "shifts_per_day": 2, "hours_per_shift": 10.5}],
            "MarkupSet": [{"overhead": 4.0, "insurance": 1.2, "contingency": 2.5, "margin": 8.0}],
            "Period": periods, "Labour": labour, "MaterialType": materials, "EquipmentModel": eq,
            "Fleet": fleets, "BlastPattern": patterns, "Block": blocks, "BlockQuantity": quantities,
            "IndirectItem": indirects, "EstablishmentItem": establishment,
        },
        "sor": sample_sor(),
    }


def sample_sor() -> list[dict]:
    """Client Schedule of Rates template, mapped to cost facts by attributes."""
    return [
        {"code": "A1.1", "description": "Mobilisation of plant and personnel", "unit": "LS",
         "cost": [{"source": "establishment", "scope": "Mobilisation"}], "quantity": {"source": "lump_sum"}},
        {"code": "A1.2", "description": "Demobilisation", "unit": "LS",
         "cost": [{"source": "establishment", "scope": "Demobilisation"}], "quantity": {"source": "lump_sum"}},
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
                  {"source": "indirect"}],
         "quantity": {"source": "operating_months"}},
    ]

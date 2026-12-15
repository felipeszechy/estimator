"""Compare the reference workbook, its emulation, each correction and the Estimator rules.

    python -I tools/golden_report.py REFERENCE_DIR OUTPUT.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core" / "src"))

from estimator.domain import legacy_reference, project
from estimator.sample import labour_row

FIXES = {"fix_c9": "C9 whole passes, load and load time consistent",
         "fix_c10": "C10 trucks from both efficiencies, loader efficiency only on the loader",
         "fix_c3": "C3 truck limit in bank volume, not bcm against tonnes"}


def legacy_totals(data, fixes=()):
    m = legacy_reference.build_model()
    blocks = legacy_reference.load_reference(m, data, fixes)
    keys = [f"row{b['row']}" for b in blocks]
    return {f: sum(m.value("LegacyBlock", f, k) for k in keys) for f in ("production_hours", "loader_hours", "truck_hours")}


def estimator_totals(data):
    """Run the full Estimator project model on the reference blocks (load and haul only)."""
    p = data["params"]
    blocks = [b for b in data["blocks"] if (b.get("LoaderBcm") or 0) > 0]
    nil = {"operator_role": "NIL", "maintainer_role": "NIL", "operator_factor": 0, "maintenance_labour_factor": 0,
           "capital_cost": 1, "residual_value": 0, "depreciation_months": 60, "hours_per_month": 400,
           "minors_rate": 0, "fuel_burn": 0}
    d = {
        "OperatingParameters": [{"interest_rate": 8, "diesel_price": 0, "diesel_supplied_by_contractor": 0,
                                 "dayworks_factor": 1, "shifts_per_day": 2, "hours_per_shift": 10}],
        "MarkupSet": [{"overhead": 0, "insurance": 0, "contingency": 0, "margin": 0}],
        "Period": [{"key": "P1", "number": 1, "days": 30, "months": 1, "label": "All"}],
        "Labour": [labour_row("NIL", "No Labour", "None", "Wages", 0, roster=(0, 0))],
        "MaterialType": [{"key": f"row{b['row']}", "in_situ_density_dry": b["sg_wet"], "moisture_content": 0,
                          "swell_factor": (b["swell"] - 1) * 100, "fill_factor": b["fill"] * 100} for b in blocks],
        "EquipmentModel": [
            {"key": "loader", **nil, "bucket_capacity": p["bucket"], "cycle_time": p["swing"], "efficiency": 100},
            {"key": "truck", **nil, "payload": p["payload"], "heaped_capacity": p["max_lcm"],
             "max_bank_volume": p["max_bcm"], "spot_time": p["spot"], "dump_time": p["dump"], "efficiency": 100},
            {"key": "drill", **nil, "efficiency": 100},
        ],
        "Fleet": [{"key": "F2", "loader": "loader", "truck": "truck", "min_trucks": p["min_trucks"],
                   "max_trucks": p["max_trucks"], "round_trucks": 1 if p["inflection"] else 0,
                   "truck_rounding_threshold": p["inflection"] or 0}],
        "BlastPattern": [{"key": "none", "drill": "drill", "hole_diameter": 165, "burden": 5, "spacing": 5,
                          "bench_height": 10, "subdrill": 1, "stemming": 3, "explosive_density": 1.2,
                          "explosive_price": 0, "accessories_per_hole": 0, "penetration_rate": 30,
                          "drill_string_cost": 0}],
        "Block": [{"key": f"row{b['row']}", "material": f"row{b['row']}", "fleet": "F2", "blast_pattern": "none",
                   "blast_share": 0, "loaded_travel_time": b["ltt"], "unloaded_travel_time": b["utt"],
                   "loader_efficiency_override": b["loader_eff"] / 60 * 100,
                   "truck_efficiency_override": b["truck_eff"] / 60 * 100,
                   # A block's own dump (or spot) time is the extra over the fleet's, as other cycle time.
                   "other_cycle_time": ((b.get("dump") or p["dump"]) - p["dump"])
                   + ((b.get("spot") or p["spot"]) - p["spot"])} for b in blocks],
        "BlockQuantity": [{"key": f"q{b['row']}", "block": f"row{b['row']}", "period": "P1",
                           "volume": b["LoaderBcm"]} for b in blocks],
    }
    m = project.load_project(project.build_model(), d)
    return {"production_hours": m.value("Fleet", "loader_hours", "F2"),
            "loader_hours": m.value("Fleet", "loader_hours", "F2"),
            "truck_hours": m.value("Fleet", "truck_hours", "F2")}


def main() -> int:
    ref_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    data = json.loads((ref_dir / "reference_load_and_haul_fleet2.json").read_text())
    blocks = [b for b in data["blocks"] if (b.get("LoaderBcm") or 0) > 0]
    stored = {"production_hours": sum(b["ProductionH"] for b in blocks),
              "loader_hours": sum(b["LoaderH"] for b in blocks), "truck_hours": sum(b["TruckH"] for b in blocks)}
    rows = [("Stored spreadsheet values", stored), ("Emulation of the spreadsheet", legacy_totals(data))]
    base = rows[1][1]
    for f, label in FIXES.items():
        rows.append((f"Emulation with {label} only", legacy_totals(data, (f,))))
    rows.append(("Emulation with all three corrections", legacy_totals(data, tuple(FIXES))))
    rows.append(("Estimator rules", estimator_totals(data)))
    lines = [f"# Golden Test: Load and Haul, Fleet {data['fleet']}", "",
             f"Source: {data['source']} · {len(blocks)} blocks · {sum(b['LoaderBcm'] for b in blocks):,.0f} bcm", "",
             "| Case | Loader Hours | Truck Hours | Truck Hours vs Spreadsheet |", "|---|---|---|---|"]
    for name, t in rows:
        d = (t["truck_hours"] / stored["truck_hours"] - 1) * 100
        lines.append(f"| {name} | {t['loader_hours']:,.1f} | {t['truck_hours']:,.1f} | {d:+.2f}% |")
    lines += ["", f"Emulation equals the stored values to {abs(base['truck_hours'] - stored['truck_hours']):.2e} h in total."]
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Extract a reference workbook's stored values for the golden tests.

Reads only the values Excel saved (no formulas are run) and writes a JSON file
OUTSIDE the repository. Real project data never enters the repository.

    python -I tools/extract_reference.py WORKBOOK.xlsb OUTPUT_DIR [--fleet 2]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LABEL_ROW = 12          # row holding the field names (TruckVol2, ProductionH2, ...)
PARAM_LABEL_ROW = 2     # row holding the fleet parameter names (Bucket Size, Payload, ...)
PARAM_ROW = 3
FIRST_BLOCK_ROW = 13

BLOCK_INPUTS = {"cSwellFactor": "swell", "cFillFactor": "fill", "cSGWet": "sg_wet",
                "LoaderEfficiency": "loader_eff", "TruckEfficiency": "truck_eff",
                "LoaderWaste": "loader_waste", "Item": "item", "Material": "material", "Dest": "destination"}
FLEET_PARAMS = {"Bucket Size": "bucket", "Swing Time": "swing", "Truck Payload": "payload",
                "Max BCM": "max_bcm", "Max LCM": "max_lcm", "Truck Infl": "inflection",
                "Min Trucks": "min_trucks", "Max Trucks": "max_trucks", "Spot Time": "spot",
                "Dump Time": "dump", "Loader": "loader_model", "Truck": "truck_model"}
# Result columns by position inside the fleet block (the reference model mislabels one of them,
# 'TruckNum1' inside fleet 2, so position is checked against the labels that are right).
FLEET_RESULTS = {"TruckVol": 3, "TruckPayload": 4, "TruckCycle": 5, "NumPasses": 6, "LoadTime": 7,
                 "LoadsHour": 8, "TruckNum": 9, "TruckInf": 10, "LoaderBcm": 11, "ProductionH": 12,
                 "LoaderH": 13, "TruckH": 14}


def read_sheet(path: Path, name: str) -> dict[tuple[int, int], object]:
    from pyxlsb import open_workbook
    cells = {}
    with open_workbook(str(path)) as wb, wb.get_sheet(name) as sh:
        for row in sh.rows(sparse=True):
            for c in row:
                if c.v is not None:
                    cells[(c.r + 1, c.c + 1)] = c.v
    return cells


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workbook", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--fleet", type=int, default=2)
    a = ap.parse_args()
    repo = Path(__file__).resolve().parents[1]
    if repo in a.out_dir.resolve().parents or a.out_dir.resolve() == repo:
        print("Refusing to write reference data inside the repository.", file=sys.stderr)
        return 2
    cells = read_sheet(a.workbook, "Input")
    labels = {cells[(r, c)]: c for (r, c) in cells if r == LABEL_ROW and isinstance(cells[(r, c)], str)}
    n = a.fleet
    start, end = labels[f"DROverride{n}"], labels[f"TruckH{n}"]
    for res, off in FLEET_RESULTS.items():
        lab = cells.get((LABEL_ROW, start + off), "")
        if res != "TruckNum" and lab != f"{res}{n}":
            raise SystemExit(f"Unexpected layout: column {start + off} is '{lab}', expected '{res}{n}'")
    params = {}
    for (r, c), v in cells.items():
        if r == PARAM_LABEL_ROW and start <= c <= end and v in FLEET_PARAMS:
            params[FLEET_PARAMS[v]] = cells.get((PARAM_ROW, c))
    # truck haul times: the truck's index selects LTT<i>/UTT<i>; the reference model uses 1 for its first truck
    ltt, utt = labels["LTT1"], labels["UTT1"]
    blocks = []
    r = FIRST_BLOCK_ROW
    while (r, labels["Item"]) in cells:
        b = {"row": r}
        for lab, key in BLOCK_INPUTS.items():
            b[key] = cells.get((r, labels[lab]))
        b["ltt"], b["utt"] = cells.get((r, ltt)), cells.get((r, utt))
        b["volume"] = cells.get((r, labels["Volume"]))
        for res, off in FLEET_RESULTS.items():
            b[res] = cells.get((r, start + off))
        # A block's own spot and dump time, where the reference model has the column (blank = fleet value).
        for lab, key in ((f"SpotTime{n}", "spot"), (f"DumpTime{n}", "dump")):
            b[key] = cells.get((r, labels[lab])) if lab in labels else None
        b["LoaderProductivity"] = cells.get((r, labels[f"BCMProd{n}"]))
        blocks.append(b)
        r += 1
    a.out_dir.mkdir(parents=True, exist_ok=True)
    out = a.out_dir / f"reference_load_and_haul_fleet{n}.json"
    out.write_text(json.dumps({"source": a.workbook.name, "fleet": n, "params": params, "blocks": blocks}, indent=1))
    print(f"{len(blocks)} blocks, {len(params)} fleet parameters -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

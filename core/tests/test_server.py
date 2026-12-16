import pytest
from fastapi.testclient import TestClient

from estimator.server import create_app

TOKEN = "test-token"


@pytest.fixture
def client(tmp_path):
    app = create_app(token=TOKEN, author="tester")
    c = TestClient(app)
    c.headers.update({"x-estimator-token": TOKEN})
    r = c.post("/api/project/new", json={"path": str(tmp_path / "sample"), "sample": True})
    assert r.status_code == 200, r.text
    yield c
    c.post("/api/project/close")


def test_token_and_host_are_required(tmp_path):
    c = TestClient(create_app(token=TOKEN))
    assert c.get("/api/session").status_code == 401
    assert c.get("/api/session", headers={"x-estimator-token": TOKEN, "host": "evil.example"}).status_code == 403


def test_session_schema_and_tables(client):
    s = client.get("/api/session").json()
    assert s["project"]["name"] == "Granite Ridge Tender"
    schema = client.get("/api/schema").json()
    block = next(e for e in schema if e["name"] == "Block")
    passes = next(f for f in block["fields"] if f["name"] == "passes")
    assert passes["kind"] == "calc" and passes["rule"] and passes["label"] == "Passes per Truck"
    t = client.get("/api/table/Block?limit=10").json()
    assert len(t["keys"]) == 10 and t["total_rows"] == 100 and t["current"]
    assert len(t["columns"]["passes"]["values"]) == 10


def test_change_returns_current_totals(client):
    before = client.get("/api/summary").json()["totals"]["total_cost"]
    r = client.post("/api/cell", json={"entity": "OperatingParameters", "key": "OperatingParameters",
                                       "field": "diesel_price", "value": 2.0, "reason": "Test"}).json()
    assert r["current"] and r["totals"]["total_cost"] > before and "elapsed_ms" in r
    assert client.get("/api/summary").json()["totals"]["total_cost"] == r["totals"]["total_cost"]
    assert client.get("/api/audit?limit=1").json()["entries"][0]["field"] == "diesel_price"


def test_errors_are_explained(client):
    r = client.post("/api/cell", json={"entity": "Totals", "key": "Totals", "field": "total_cost", "value": 1})
    assert r.status_code == 400 and "override" in r.json()["detail"]
    r = client.post("/api/override", json={"entity": "Block", "key": "B001", "field": "passes", "value": 4})
    assert r.status_code == 400 and "reason" in r.json()["detail"]


def test_generated_rows_cannot_be_retyped(client):
    schema = client.get("/api/schema").json()
    fp = next(e for e in schema if e["name"] == "FleetPeriod")
    assert all(f["derived"] for f in fp["fields"] if f["kind"] == "ref")
    key = client.get("/api/table/FleetPeriod?limit=1").json()["keys"][0]
    r = client.post("/api/cell", json={"entity": "FleetPeriod", "key": key, "field": "period", "value": "P2"})
    assert r.status_code == 400 and "filled in from other rows" in r.json()["detail"]


def test_paste_and_clear_many_cells(client):
    keys = client.get("/api/table/Block?limit=3").json()["keys"]
    paste = [{"entity": "Block", "key": k, "field": "loaded_travel_time", "value": "7.5"} for k in keys]
    r = client.post("/api/cells", json={"changes": paste, "reason": "Paste"}).json()
    assert r["changed"] == 3 and r["current"]
    # One refused value refuses the whole paste.
    bad = paste[:2] + [{"entity": "Labour", "key": "PM", "field": "pay_type", "value": "Daily"}]
    r = client.post("/api/cells", json={"changes": bad})
    assert r.status_code == 400 and "Nothing was changed" in r.json()["detail"] and "Salary" in r.json()["detail"]
    r = client.post("/api/cells", json={"changes": [{**c, "value": ""} for c in paste], "reason": "Clear"}).json()
    assert r["changed"] == 3


def test_trace_checks_rates_periods_fleets(client):
    key = client.get("/api/table/Block?limit=1").json()["keys"][0]
    tr = client.get(f"/api/trace?entity=Block&field=load_and_haul_cost&key={key}").json()
    assert tr["rule"] and tr["inputs"] and tr["affects"] > 0
    ch = client.get("/api/checks").json()
    assert ch["can_issue"] and len(ch["checks"]) == 23
    rates = client.get("/api/rates").json()
    assert len(rates["lines"]) == 9
    per = client.get("/api/periods").json()
    assert len(per["keys"]) == 31 and "total_cost" in per["series"]
    fl = client.get("/api/fleets").json()
    assert len(fl["fleets"]) == 2 and fl["fleets"][0]["block_keys"]


def test_versions_compare_and_export(client):
    assert client.post("/api/versions", json={"label": "Base"}).status_code == 200
    client.post("/api/cell", json={"entity": "MarkupSet", "key": "MarkupSet", "field": "margin", "value": 10,
                                   "reason": "Review"})
    c = client.get("/api/compare?a=1&b=working").json()
    assert c["input_changes"] == 1
    assert client.post("/api/versions/1/status", json={"status": "Issued"}).json()["status"] == "Issued"
    x = client.get("/api/export/rates.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_sensitivity_endpoints(client):
    t = client.post("/api/sensitivity/tornado", json={}).json()
    assert t["bars"] and t["base"] > 0
    mc = client.post("/api/sensitivity/monte-carlo", json={"runs": 100}).json()
    assert mc["outputs"]["Totals.sell_value"]["p90"] > mc["outputs"]["Totals.sell_value"]["p10"]
    assert client.get("/api/sensitivity/drivers").json()["outputs"]


def test_calendar_change_rebuilds_periods_and_flags_orphans(client):
    preview = client.post("/api/calendar", json={"start": "2025-10-01", "first_number": -3, "preview": True,
                                                 "segments": [{"granularity": "month", "periods": 3, "phase": "Pre-project"},
                                                              {"granularity": "quarter", "periods": 4}]}).json()
    assert [p["number"] for p in preview["periods"]][:4] == [-3, -2, -1, 1]
    r = client.post("/api/calendar", json={"start": "2025-10-01", "first_number": -3, "reason": "Quarterly",
                                           "reallocate": False,
                                           "segments": [{"granularity": "month", "periods": 3, "phase": "Pre-project"},
                                                        {"granularity": "quarter", "periods": 4}]}).json()
    assert r["current"] and len(r["periods"]) == 7
    k04 = next(c for c in client.get("/api/checks").json()["checks"] if c["code"] == "K04")
    assert not k04["passed"]  # quantities scheduled in periods 5 to 28 no longer exist


def test_calendar_change_reallocates_quantities(client):
    before = client.get("/api/summary").json()["totals"]["volume"]
    misc_before = sum(client.get("/api/table/MiscQuantity").json()["columns"]["quantity"]["values"])
    r = client.post("/api/calendar", json={"start": "2025-10-01", "first_number": -3, "reason": "Quarterly",
                                           "segments": [{"granularity": "month", "periods": 3, "phase": "Pre-project"},
                                                        {"granularity": "quarter", "periods": 12}]}).json()
    assert abs(r["totals"]["volume"] - before) < 1
    # Miscellaneous quantities move with the calendar too, so none is left on a period that changed meaning.
    misc = client.get("/api/table/MiscQuantity").json()
    assert sum(misc["columns"]["quantity"]["values"]) == pytest.approx(misc_before)
    assert all(p in {x["key"] for x in r["periods"]} for p in misc["columns"]["period"]["values"])
    checks = {c["code"]: c for c in client.get("/api/checks").json()["checks"]}
    assert checks["K03"]["passed"] and checks["K04"]["passed"]


def test_import_and_export_rows(client):
    import base64
    csv_text = "Key,Description,Department,Scope,Monthly Cost,Start Period,End Period,Bogus\n" \
               "I-SEC,Security,Management,Fixed Monthly,12000,1,24,x\n"
    body = {"filename": "indirects.csv", "content_base64": base64.b64encode(csv_text.encode()).decode(),
            "mode": "merge", "preview": True}
    pv = client.post("/api/import/IndirectItem", json=body).json()
    assert pv["added"] == 1 and pv["removed"] == 0 and pv["warnings"]
    before = client.get("/api/summary").json()["totals"]["indirect_cost"]
    r = client.post("/api/import/IndirectItem", json={**body, "preview": False}).json()
    assert r["totals"]["indirect_cost"] > before
    x = client.get("/api/export/table/Block.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    bad = client.post("/api/import/IndirectItem", json={**body, "content_base64": base64.b64encode(
        b"Key,Monthly Cost\nA,abc\n").decode()})
    assert bad.status_code == 400 and "not a number" in bad.json()["detail"]
    # References and choices are checked as when typing: nothing is imported if one points nowhere.
    bad_ref = client.post("/api/import/Block", json={**body, "preview": True, "content_base64": base64.b64encode(
        b"Key,Material,Fleet\nZZ-1,NOPE,F1\n").decode()})
    assert bad_ref.status_code == 400 and "has no row 'NOPE'" in bad_ref.json()["detail"]


def test_sor_mapping_options_and_preview(client):
    opts = client.get("/api/sor/options").json()
    sources = {o["source"]: o for o in opts["cost"]}
    assert "miscellaneous" in sources and "load_and_haul" in sources
    assert "material_class" in sources["load_and_haul"]["filters"]
    assert "group" in sources["equipment_fixed"]["filters"]
    items = client.get("/api/rates").json()["items"]
    # Editing the first item to nothing but its own first cost leaves the rest of its costs unrecovered.
    first = dict(items[0], cost=items[0]["cost"][:1])
    p = client.post("/api/sor/preview", json={"item": first, "index": 0}).json()
    assert p["line"]["code"] == first["code"]
    full = client.post("/api/sor/preview", json={"item": items[0], "index": 0}).json()
    assert all(abs(c["recovered_twice"]) < 1 and abs(c["unrecovered"]) < 1 for c in full["coverage"].values())
    # A new item that repeats an existing cost is shown as recovered twice.
    dup = client.post("/api/sor/preview", json={"item": items[0], "index": len(items)}).json()
    assert any(c["recovered_twice"] > 1 for c in dup["coverage"].values())


def test_mine_plan_joins_blocks_and_schedule(client):
    plan = client.get("/api/mine-plan?measure=volume").json()
    assert plan["measure"]["field"] == "volume" and plan["measure"]["input"]
    names = {a["name"] for a in plan["attributes"]}
    assert {"pit", "bench", "material_class", "fleet"} <= names
    # The item levels come in order, the widest first, and say which ones the estimate uses.
    levels = [a for a in plan["attributes"] if a["level"]]
    assert [a["name"] for a in levels] == ["project", "mine", "pit", "stage", "bench", "block_name", "material_class", "weathering"]
    used = {a["name"] for a in levels if a["used"]}
    assert {"pit", "bench"} <= used and "block_name" not in used
    # The block schedule adds up to the period volumes and every block's volume.
    periods = client.get("/api/periods").json()
    total = sum(v or 0 for r in plan["rows"] for v in r["values"])
    assert abs(total - sum(v or 0 for v in periods["series"]["volume"])) < 1e-3 * max(1, total)
    for r in plan["rows"][:5]:
        assert abs(sum(v or 0 for v in r["values"]) - (r["fields"]["volume"] or 0)) < 1e-6 * max(1, r["fields"]["volume"] or 0)
    tb = {t["field"] for t in plan["time_based"]}
    assert {"manning_cost", "equipment_fixed_cost", "indirect_cost"} <= tb
    hours = client.get("/api/mine-plan?measure=truck_hours&fields=truck_cycle_time").json()
    assert not hours["measure"]["input"] and [f["field"] for f in hours["block_fields"]] == ["truck_cycle_time"]


def test_reference_fields_offer_keys_with_their_names(client):
    schema = {e["name"]: e for e in client.get("/api/schema").json()}
    f = next(x for x in schema["EquipmentModel"]["fields"] if x["name"] == "operator_role")
    assert f["options"] and len(f["option_labels"]) == len(f["options"])
    assert f["option_label_field"] == "title" and all(f["option_labels"])
    # A reference to a row that does not exist is refused, so nothing is silently dropped.
    r = client.post("/api/cell", json={"entity": "EquipmentModel", "key": "EX250", "field": "operator_role", "value": "NOPE"})
    assert r.status_code >= 400


def test_category_fields_offer_the_values_in_use(client):
    schema = {e["name"]: e for e in client.get("/api/schema").json()}
    dept = next(x for x in schema["Labour"]["fields"] if x["name"] == "department")
    assert dept["suggestions"] and "Production" in dept["suggestions"]
    mat = next(x for x in schema["Block"]["fields"] if x["name"] == "material")
    assert all(mat["option_labels"])  # no name column: described from its other fields


def test_undo_and_redo(client):
    before = client.get("/api/summary").json()
    assert before["history"] == {"undo": None, "redo": None}
    client.post("/api/cell", json={"entity": "OperatingParameters", "key": "OperatingParameters",
                                   "field": "diesel_price", "value": 3.0, "reason": "Test"})
    keys = client.get("/api/table/Block?limit=2").json()["keys"]
    client.post("/api/cells", json={"changes": [{"entity": "Block", "key": k, "field": "loaded_travel_time",
                                                 "value": 20} for k in keys], "reason": "Paste"})
    assert client.post("/api/override", json={"entity": "Block", "key": keys[0], "field": "passes", "value": 4,
                                              "reason": "Test"}).status_code == 200
    assert client.post("/api/row", json={"entity": "Labour", "row": {"key": "TMP"}}).status_code == 200
    r = client.post("/api/row/delete", json={"entity": "Labour", "key": "TMP", "field": "", "reason": "Test"})
    assert r.status_code == 200, r.text
    changed = client.get("/api/summary").json()["totals"]["total_cost"]
    assert changed != before["totals"]["total_cost"]
    for i in range(5):
        r = client.post("/api/undo")
        assert r.status_code == 200, (i, r.text)
    after = r.json()
    assert after["totals"]["total_cost"] == pytest.approx(before["totals"]["total_cost"])
    assert after["history"]["undo"] is None and after["history"]["redo"]
    assert client.post("/api/undo").status_code == 400
    for _ in range(5):
        assert client.post("/api/redo").status_code == 200
    assert client.get("/api/summary").json()["totals"]["total_cost"] == pytest.approx(changed)
    labour = client.get("/api/table/Labour?limit=100").json()["keys"]
    assert "TMP" not in labour
    # A new change after an undo clears what could be redone.
    client.post("/api/undo")
    client.post("/api/cell", json={"entity": "OperatingParameters", "key": "OperatingParameters",
                                   "field": "diesel_price", "value": 2.5})
    assert client.get("/api/summary").json()["history"]["redo"] is None


def test_mine_plan_time_rows_can_be_chosen(client):
    plan = client.get("/api/mine-plan?time=drill_metres,explosive_mass,bogus").json()
    assert [t["field"] for t in plan["time_based"]] == ["drill_metres", "explosive_mass"]
    assert any(f["field"] == "fuel_litres" for f in plan["available_time_fields"])
    assert len(client.get("/api/mine-plan").json()["time_based"]) > 5


def test_a_new_empty_project_has_no_errors(tmp_path):
    # A project just created has nothing in it yet: its totals are zero, not errors that fail a blocking check.
    c = TestClient(create_app(token=TOKEN, author="tester"))
    c.headers.update({"x-estimator-token": TOKEN})
    assert c.post("/api/project/new", json={"path": str(tmp_path / "blank"), "name": "Blank"}).status_code == 200
    checks = {k["code"]: k for k in c.get("/api/checks").json()["checks"]}
    assert checks["K02"]["passed"], checks["K02"]["detail"]
    c.post("/api/project/close")


def test_schedule_cells_are_set_in_one_step(client):
    rows = client.get("/api/table/BlockQuantity?limit=5000").json()
    first = rows["keys"][0]
    blk, per = rows["columns"]["block"]["values"][0], rows["columns"]["period"]["values"][0]
    before = client.get("/api/summary").json()["totals"]["volume"]
    r = client.post("/api/schedule", json={"reason": "paste", "changes": [
        {"block": blk, "period": per, "volume": 0},                  # takes it out
        {"block": blk, "period": "P20", "volume": 1000},             # schedules it in a new period
    ]})
    assert r.status_code == 200, r.text
    assert r.json()["schedule"] == {"added": 1, "changed": 0, "removed": 1}
    keys = client.get("/api/table/BlockQuantity?limit=5000").json()["keys"]
    assert first not in keys and f"{blk}|P20" in keys
    assert client.post("/api/undo").status_code == 200
    assert client.get("/api/summary").json()["totals"]["volume"] == before
    bad = client.post("/api/schedule", json={"reason": "x", "changes": [{"block": "nope", "period": per, "volume": 1}]})
    assert bad.status_code == 400 and "Nothing was changed" in bad.text


def test_client_schedule_with_periods_across_is_imported(client):
    import base64
    import io
    from datetime import datetime

    from openpyxl import Workbook

    # The client's layout: an item per row, the periods across as dates, quantities in wet tonnes, a total.
    bq = client.get("/api/table/BlockQuantity?limit=5000").json()
    cols = bq["columns"]
    periods = client.get("/api/table/Period?limit=100").json()
    starts = dict(zip(periods["keys"], periods["columns"]["start_date"]["values"], strict=True))
    wet = dict(zip(bq["keys"], cols["wet_mass"]["values"], strict=True))
    by = {}
    for i, k in enumerate(bq["keys"]):
        by.setdefault(cols["block"]["values"][i], {})[cols["period"]["values"][i]] = wet[k]
    order = list(starts)
    wb = Workbook()
    ws = wb.active
    ws.append(["Mine schedule revision C"])
    ws.append(["Item", "Material", *[datetime.fromisoformat(starts[p]) for p in order], "Total"])
    for b, q in by.items():
        ws.append([b, "x", *[q.get(p) for p in order], sum(q.values())])
    ws.append(["Total", "", *[None for _ in order], 0])
    buf = io.BytesIO()
    wb.save(buf)
    body = {"filename": "rev C.xlsx", "content_base64": base64.b64encode(buf.getvalue()).decode(), "unit": "wmt", "mode": "replace"}
    before = client.get("/api/summary").json()["totals"]["volume"]
    pv = client.post("/api/schedule/import", json=body).json()
    assert pv["header_row"] == 2 and pv["item_column"] == "Item" and len(pv["periods"]) == len(order)
    assert pv["unmatched_items"] == [] and pv["other_columns"] == ["Material", "Total"]
    assert abs(pv["volume"] - before) < 1
    r = client.post("/api/schedule/import", json={**body, "preview": False})
    assert r.status_code == 200, r.text
    assert abs(client.get("/api/summary").json()["totals"]["volume"] - before) < 1


def test_mine_plan_shows_every_fleet(client):
    plan = client.get("/api/mine-plan?measure=volume&fields=load_and_haul_rate,truck_cycle_time").json()
    fleets = [f["key"] for f in plan["fleets"]]
    assert len(fleets) >= 1
    r = plan["rows"][0]
    # Each fleet's result for the block, the home fleet's being the block's own.
    assert set(r["fleet_fields"]["load_and_haul_rate"]) == set(fleets)
    assert abs(r["fleet_fields"]["load_and_haul_rate"][r["attrs"]["fleet"]] - r["fields"]["load_and_haul_rate"]) < 1e-9
    assert r["fleets"] == [r["attrs"]["fleet"]]
    # The fleets' volumes by period add up to the schedule.
    vol = [x for ft in plan["fleet_time"] for x in ft["rows"] if x["field"] == "volume"]
    total = sum(v or 0 for x in vol for v in x["values"])
    assert abs(total - sum(v or 0 for row in plan["rows"] for v in row["values"])) < 1e-3 * max(1, total)


def test_contributions_take_a_total_apart(client):
    keys = client.get("/api/table/FleetPeriod?limit=200").json()["keys"]
    for k in keys:
        tr = client.get(f"/api/trace?entity=FleetPeriod&field=volume&key={k}").json()
        if tr["value"]:
            break
    c = client.get(f"/api/contributions?entity=FleetPeriod&field=volume&key={k}").json()
    agg = c["aggregates"][0]
    assert agg["entity"] == "BlockQuantity" and agg["function"] == "sum"
    assert abs(agg["total"] - tr["value"]) < 1e-6 * max(1, tr["value"])
    assert abs(sum(r["value"] for r in agg["rows"]) - agg["total"]) < 1e-6 * max(1, agg["total"])
    names = {b["name"] for b in agg["breakdowns"]}
    assert "block" in names or agg["count"] == 1
    for b in agg["breakdowns"]:
        assert abs(sum(g["value"] for g in b["groups"]) - agg["total"]) < 1e-6 * max(1, agg["total"])


def _mv(body: bytes):
    """Read the Model View's binary data: a JSON header and typed columns."""
    import json
    import struct

    import numpy as np
    assert body[:4] == b"MV01"
    (hl,) = struct.unpack("<I", body[4:8])
    head = json.loads(body[8:8 + hl])
    base = 8 + hl + (-(8 + hl)) % 8
    types = {"int32": np.int32, "float64": np.float64, "uint8": np.uint8}
    cols = {k: np.frombuffer(body, types[b["type"]], b["length"], base + b["offset"]) for k, b in head["buffers"].items()}
    return head, cols


def test_model_view_binary_matches_the_json_plan(client):
    fields = "volume,load_and_haul_rate,truck_cycle_time"
    plan = client.get(f"/api/mine-plan?measure=volume&fields={fields}").json()
    r = client.get(f"/api/mv-data?measure=volume&fields={fields}&fleets=1")
    assert r.headers["content-type"] == "application/octet-stream"
    head, cols = _mv(r.content)
    assert head["n"] == len(plan["rows"]) and head["keys"] == [x["key"] for x in plan["rows"]]
    # The schedule: the same total by item and period as the JSON plan.
    i = 3
    got = [0.0] * len(head["periods"])
    for row, col, v in zip(cols["s:row"], cols["s:col"], cols["s:val"], strict=True):
        if row == i:
            got[col] += v
    want = [v or 0 for v in plan["rows"][i]["values"]]
    assert all(abs(a - b) < 1e-6 * max(1, abs(b)) for a, b in zip(got, want, strict=True))
    # Physicals and each fleet's calculation.
    assert abs(cols["f:load_and_haul_rate"][i] - plan["rows"][i]["fields"]["load_and_haul_rate"]) < 1e-9
    fleets = [f["key"] for f in head["fleets"]]
    assert "load_and_haul_rate" in head["fleet_fields"] and "load_and_haul_rate" in head["fleet_capable"]
    for k, f in enumerate(fleets):
        assert abs(cols[f"ff:load_and_haul_rate:{k}"][i] - plan["rows"][i]["fleet_fields"]["load_and_haul_rate"][f]) < 1e-9
    # A schedule cell's row is named when asked for, for the auditor.
    bq = int(cols["s:bq"][0])
    keys = client.get(f"/api/row-keys?entity=BlockQuantity&index={bq}").json()
    assert keys[0] in client.get("/api/table/BlockQuantity?limit=100000").json()["keys"]

    # Period totals that are sums of the schedule can be added up again for any set of items.
    r = client.get("/api/mv-data?measure=volume&time=volume,truck_hours,load_and_haul_cost,fixed_cost&item_time=1")
    head, cols = _mv(r.content)
    by = {t["field"]: t for t in head["time_based"]}
    assert by["truck_hours"]["from_items"] == "truck_hours" and by["fixed_cost"]["from_items"] == ""
    for f in ("volume", "truck_hours", "load_and_haul_cost"):
        tot = [0.0] * len(head["periods"])
        for col, v in zip(cols["s:col"], cols[f"t:{f}"], strict=True):
            tot[col] += v
        assert all(abs(a - (b or 0)) < 1e-6 * max(1, abs(b or 0)) for a, b in zip(tot, by[f]["values"], strict=True)), f


def test_table_keys_and_pages_cover_every_row(client):
    k = client.get("/api/table-keys/BlockQuantity").json()
    assert k["total_rows"] == len(k["keys"]) > 0
    # Pages read one after the other give back every row in the same order.
    keys = []
    while len(keys) < k["total_rows"]:
        keys += client.get(f"/api/table/BlockQuantity?offset={len(keys)}&limit=7").json()["keys"]
    assert keys == k["keys"]


def test_monte_carlo_runs_in_the_background_and_stops(client):
    import time as _t
    body = {"output_entity": "Totals", "output_field": "sell_value", "runs": 40, "seed": 3}
    job = client.post("/api/sensitivity/monte-carlo/start", json=body).json()["id"]
    for _ in range(600):
        st = client.get(f"/api/sensitivity/jobs/{job}").json()
        if st["state"] != "running":
            break
        _t.sleep(0.05)
    assert st["state"] == "done" and st["done"] == 40
    # The same answer as the simulation run in one go.
    direct = client.post("/api/sensitivity/monte-carlo", json=body).json()
    assert st["result"]["outputs"]["Totals.sell_value"]["p50"] == direct["outputs"]["Totals.sell_value"]["p50"]
    # A long one can be stopped.
    job = client.post("/api/sensitivity/monte-carlo/start", json={**body, "runs": 20000}).json()["id"]
    client.post(f"/api/sensitivity/jobs/{job}/stop")
    for _ in range(600):
        st = client.get(f"/api/sensitivity/jobs/{job}").json()
        if st["state"] != "running":
            break
        _t.sleep(0.05)
    assert st["state"] == "stopped"


def test_review_jobs_waterfall_and_override_impact(client):
    import time as _t

    def wait(job):
        for _ in range(600):
            st = client.get(f"/api/review/jobs/{job}").json()
            if st["state"] != "running":
                return st
            _t.sleep(0.05)
        return st
    first = client.post("/api/versions", json={"label": "Base"}).json()["number"]
    r = client.post("/api/cell", json={"entity": "OperatingParameters", "key": "OperatingParameters",
                                       "field": "diesel_price", "value": 1.95, "reason": "quote"})
    assert r.status_code == 200, r.text
    st = wait(client.post(f"/api/review/waterfall/start?a={first}&b=working").json()["id"])
    assert st["state"] == "done", st["error"]
    w = st["result"]
    walked = w["start"]["total_cost"] + sum(s["total_cost_change"] or 0 for s in w["steps"])
    assert abs(walked - w["end"]["total_cost"]) < 1
    blk = client.get("/api/table/Block?limit=1").json()["keys"][0]
    r = client.post("/api/override", json={"entity": "Block", "key": blk, "field": "trucks_assigned", "value": 9,
                                           "reason": "client limit"})
    assert r.status_code == 200, r.text
    st = wait(client.post("/api/review/overrides/start").json()["id"])
    assert st["state"] == "done", st["error"]
    assert st["result"]["overrides"] and all("calculated" in o for o in st["result"]["overrides"])


def test_client_schedule_by_levels_in_tonnes_with_weeks_and_quarters():
    from estimator.clientschedule import read_schedule
    from estimator.sample import sample_project
    from estimator.store import model_from_document
    doc = sample_project()
    m = model_from_document(doc)
    b = m.tables["Block"]
    i = 0
    pit, bench, mat = b.texts["pit"][i], b.texts["bench"][i], b.ref_keys["material"][i]
    same = [k for j, k in enumerate(b.keys) if (b.texts["pit"][j], b.texts["bench"][j], b.ref_keys["material"][j]) == (pit, bench, mat)]
    table = [
        ["Schedule by bench"],
        ["Pit", "Bench", "Material Type", "SG", "2026-W02", "2026-W05", "Q2 2026", "Total"],
        [pit, float(bench), mat, 2.5, 2500, 5000, 9100, 16600],
        ["Nowhere", 1, "X", 2.5, 100, None, None, 100],
    ]
    r = read_schedule(m, doc["data"], table, "dmt")
    assert r["matched_by"] == "levels" and "Pit" in r["item_column"] and r["physical_columns"] == ["SG"]
    assert r["unmatched_items"] == ["Nowhere / 1 / X"]
    assert r["rows_with_file_density"] == 1
    assert abs(r["volume"] - 16600 / 2.5) < 1e-6
    labels = {p["label"]: p for p in r["periods"]}
    # 2026-W05 runs from 26 January to 1 February: shared between January and February by days.
    assert labels["Jan 2026, Feb 2026"]["shared"]
    by = {}
    for c in r["cells"]:
        by[c["period"]] = by.get(c["period"], 0) + c["volume"]
    keys = {p["label"]: p["key"] for p in doc["data"]["Period"]}
    assert abs(by[keys["Jan 2026"]] - (2500 + 5000 * 6 / 7) / 2.5) < 1e-3
    assert abs(by[keys["Apr 2026"]] - 9100 * 30 / 91 / 2.5) < 1e-3
    # Several blocks on that bench and material share the row.
    assert {c["block"] for c in r["cells"]} == set(same)


def test_output_package_holds_every_part(client):
    import io

    from openpyxl import load_workbook
    r = client.get("/api/export/package.xlsx")
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    names = wb.sheetnames
    assert names[0] == "Overview" and "Schedule of Rates" in names
    for s in ("By Period", "Fleets by Period", "Cost by Level", "Overrides", "Checks"):
        assert s in names, s
    assert len(names) > 10
    rows = list(wb["By Period"].iter_rows(values_only=True))
    total = next(r for r in rows if r[0] == "Total Cost")
    summary = client.get("/api/summary").json()["totals"]["total_cost"]
    assert abs(total[-1] - summary) < 1e-6 * summary


def test_a_block_loaded_by_another_fleet_gets_its_own_row(client):
    bq = client.get("/api/table/BlockQuantity?limit=100000").json()
    fleets = client.get("/api/table/Fleet?limit=100").json()["keys"]
    k0 = bq["keys"][0]
    blk = bq["columns"]["block"]["values"][0]
    per = bq["columns"]["period"]["values"][0]
    home = client.get("/api/table/Block?limit=100000").json()
    own = home["columns"]["fleet"]["values"][home["keys"].index(blk)]
    other = next(f for f in fleets if f != own)
    r = client.post("/api/cells", json={"changes": [{"entity": "BlockQuantity", "key": k0, "field": "fleet", "value": other}], "reason": "t"})
    assert r.status_code == 200, r.text
    head, cols = _mv(client.get("/api/mv-data?measure=volume&fields=volume,load_and_haul_rate").content)
    key = f"{blk}|{other}"
    assert key in head["keys"] and [head["keys"].index(blk), other] in [[b, f] for b, f in head["split"]]
    i = head["keys"].index(key)
    # Under the other fleet, with its schedule cell, and calculated as that fleet loads the block.
    fa = next(a for a in head["attributes"] if a["name"] == "fleet")
    assert fa["values"][cols["attr:fleet"][i]] == other
    assert i in list(cols["s:row"])
    bf = client.get("/api/table/BlockFleet?limit=100000").json()
    want = bf["columns"]["load_and_haul_rate"]["values"][bf["keys"].index(key)]
    assert abs(cols["f:load_and_haul_rate"][i] - want) < 1e-9
    # Typing on that row changes that fleet's schedule row only; the block's own row is apart.
    client.post("/api/schedule", json={"changes": [{"block": blk, "period": per, "volume": 1234, "fleet": other}]}).raise_for_status()
    client.post("/api/schedule", json={"changes": [{"block": blk, "period": per, "volume": 99}]}).raise_for_status()
    t = client.get("/api/table/BlockQuantity?limit=100000").json()
    mine = [(t["columns"]["fleet"]["values"][j] or "", t["columns"]["volume"]["values"][j]) for j, k in enumerate(t["keys"])
            if t["columns"]["block"]["values"][j] == blk and t["columns"]["period"]["values"][j] == per]
    assert sorted(mine, key=str) == sorted([(other, 1234), ("", 99)], key=str)


def test_comparing_a_version_with_the_working_copy_reads_only_rows_that_differ(client):
    client.post("/api/versions", json={"label": "base", "note": ""}).raise_for_status()
    n = client.get("/api/versions").json()["versions"][-1]["number"]
    same = client.get(f"/api/compare?a={n}&b=working").json()
    assert same["input_changes"] == 0
    bq = client.get("/api/table/BlockQuantity?limit=5").json()
    k = bq["keys"][0]
    v = bq["columns"]["volume"]["values"][0]
    client.post("/api/cells", json={"changes": [{"entity": "BlockQuantity", "key": k, "field": "volume", "value": v * 2}]}).raise_for_status()
    got = client.get(f"/api/compare?a={n}&b=working").json()
    assert [(c["entity"], c["key"], c.get("field"), c["change"]) for c in got["inputs"]] == [("BlockQuantity", k, "volume", "Changed")]
    assert got["inputs"][0]["before"] == v and got["inputs"][0]["after"] == v * 2

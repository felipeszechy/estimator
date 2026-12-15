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
    assert ch["can_issue"] and len(ch["checks"]) == 19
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


def test_model_view_schedule_adds_up_the_blocks(client):
    every = client.post("/api/model-view/schedule", json={}).json()
    vol = next(x for x in every["measures"] if x["field"] == "volume")
    assert vol["total"] == pytest.approx(client.get("/api/summary").json()["totals"]["volume"], rel=1e-9)
    plan = client.get("/api/mine-plan").json()
    some = [r["key"] for r in plan["rows"][:3]]
    part = client.post("/api/model-view/schedule", json={"blocks": some}).json()
    pvol = next(x for x in part["measures"] if x["field"] == "volume")
    expected = [sum((r["values"][c] or 0) for r in plan["rows"][:3]) for c in range(len(plan["periods"]))]
    assert part["blocks"] == 3 and [v or 0 for v in pvol["values"]] == pytest.approx(expected)
    assert {m["field"] for m in part["measures"]} >= {"volume", "truck_hours", "load_and_haul_cost"}

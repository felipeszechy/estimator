"""One Labour table for staff and wages: the pay build-up, fixed manning and old-file upgrade."""

import json
import sqlite3

import pytest

from estimator.engine import Compiler, Schema
from estimator.engine.compiler import RuleError
from estimator.sample import labour_row
from estimator.store import Project
from tests.fixtures import load_sample, sample_data


def _model(*rows):
    d = sample_data()
    d["Labour"] = [*rows, labour_row("OP", "Operator", "P", "Wages", 50), labour_row("FIT", "Fitter", "M", "Wages", 60),
                   labour_row("NIL", "No Labour", "None", "Wages", 0, roster=(0, 0))]
    return load_sample(data=d)


def test_salaried_build_up():
    m = _model(labour_row("PM", "Project Manager", "Management", "Salary", 240_000, roster=(8, 6)))
    v = lambda f: m.value("Labour", f, "PM")  # noqa: E731
    base = 240_000 / 12
    leave = (365 * 5 / 7) / (365 * 5 / 7 - 26) - 1
    gross = (1 + 0.05 + 0.105 + 0.007 + leave) * base
    internal = (1 + 0.0262 + 0.06) * gross
    shifts = 365 * 8 / 14 / 12
    assert v("base_monthly_pay") == pytest.approx(base)
    assert v("leave_loading") == pytest.approx(leave)
    assert v("internal_monthly_cost") == pytest.approx(internal)
    assert v("hourly_cost") == pytest.approx(internal / (shifts * 12))
    assert v("monthly_cost") == pytest.approx(internal)
    assert v("roster_factor") == pytest.approx(8 / 14 * 12 / 24)


def test_wages_build_up_with_labour_hire_and_allowance():
    m = _model(labour_row("EXO", "Excavator Operator", "Production", "Wages", 60, allowance=50, hire=(95, 20)))
    v = lambda f: m.value("Labour", f, "EXO")  # noqa: E731
    wf = 14 / 21
    base = 60 * 12 * 365 * wf / 12
    leave = (365 * wf) / (365 * wf - 31) - 1
    internal = (1 + 0.0262 + 0.06) * (1 + 0.105 + 0.007 + leave) * base + 50
    hourly_internal = internal / (365 * wf / 12 * 12)
    assert v("internal_hourly_cost") == pytest.approx(hourly_internal)
    assert v("hourly_cost") == pytest.approx(hourly_internal * 0.8 + 95 * 0.2)
    assert m.value("EquipmentModel", "labour_rate", "RT136") > 0


def test_fixed_manning_counts_only_positions_with_headcount():
    m = _model(labour_row("SUP", "Supervisor", "Production", "Salary", 180_000, headcount=2, start=1, end=2))
    cost = m.value("Labour", "monthly_cost", "SUP")
    months = m.value("Period", "months", "P1")
    assert m.value("LabourPeriod", "headcount", "SUP|P1") == 2
    assert m.value("LabourPeriod", "headcount", "SUP|P3") == 0
    assert m.value("LabourPeriod", "fixed_headcount", "OP|P1") == 0  # operators come from equipment hours
    assert m.value("LabourPeriod", "equipment_headcount", "OP|P1") > 0
    assert m.value("LabourPeriod", "cost", "SUP|P1") == pytest.approx(2 * cost * months)
    assert m.verify_against_full_recalculation() == []


def test_changing_pay_type_recalculates_everything(tmp_path):
    p = Project.create(tmp_path / "t.estimator", {"data": sample_data(), "sor": []}, author="t")
    before = p.model.value("Labour", "leave_loading", "OP")
    p.set_value("Labour", "OP", "pay_type", "Salary")
    assert p.model.value("Labour", "leave_loading", "OP") != pytest.approx(before)
    assert p.model.verify_against_full_recalculation() == []
    p.close()


def test_text_comparison_needs_a_text_field():
    s = Schema()
    s.entity("A").text("kind").input("x", "")
    ok = Compiler(s)
    ok.add_text('A.y [] = if(kind == "Big", x, 0)')
    ok.compile()
    for bad in ('A.y [] = x == "Big"', 'A.y [] = kind < "Big"', 'A.y [] = "Big"'):
        c = Compiler(s)
        with pytest.raises(RuleError):
            c.add_text(bad)
            c.compile()


def test_format_one_file_is_upgraded(tmp_path):
    path = tmp_path / "old.estimator"
    sor = [{"code": "X", "description": "x", "unit": "month", "cost": [{"source": "staff"}],
            "quantity": {"source": "operating_months"}}]
    Project.create(path, {"data": sample_data(), "sor": sor}, author="t").close()
    db = sqlite3.connect(path)
    db.execute("DELETE FROM row WHERE entity='Labour'")
    old_role = {"key": "OP", "title": "Operator", "department": "P", "annual_salary": 120_000, "on_costs": 25,
                "paid_hours": 2000, "roster_factor": 1.5, "travel_and_accommodation": 2000}
    db.execute("INSERT INTO row VALUES ('Role', 'OP', 0, ?)", (json.dumps(old_role),))
    for i, k in enumerate(("FIT", "NIL")):
        db.execute("INSERT INTO row VALUES ('Role', ?, ?, ?)", (k, i + 1, json.dumps({**old_role, "key": k})))
    db.execute("INSERT INTO row VALUES ('StaffPosition', 'S1', 0, ?)",
               (json.dumps({"key": "S1", "role": "OP", "count": 2, "start_period": 1, "end_period": 3}),))
    db.execute("UPDATE meta SET value='1' WHERE name='schema_version'")
    db.commit()
    db.close()
    with Project.open(path, author="t") as p:
        labour = {r["key"]: r for r in p.data()["Labour"]}
        assert set(labour) == {"OP", "FIT", "NIL", "S1"}
        assert labour["S1"]["headcount"] == 2 and labour["S1"]["base_pay"] == 120_000
        assert p.sor()[0]["cost"][0]["source"] == "labour"
        assert p.model.value("Totals", "manning_cost") > 0
        assert any(a["action"] == "migrate" for a in p.audit())


def test_formula_terms_point_at_their_cells():
    m = load_sample()
    text = m.compiler.rules[("BlockFleet", "truck_limit")].rule.text
    terms = {text[t["start"]:t["end"]]: t for t in m.formula_terms("BlockFleet", "truck_limit", "B1|F1")}
    payload = terms["fleet.truck.payload"]
    assert (payload["entity"], payload["key"], payload["value"]) == ("EquipmentModel", "RT136", 136.0)
    assert terms["block.material.swell_factor"]["key"] == "FRW"
    text = m.compiler.rules[("Block", "volume")].rule.text
    agg = {text[t["start"]:t["end"]]: t for t in m.formula_terms("Block", "volume", "B1")}
    assert agg["BlockQuantity.volume"]["count"] >= 1

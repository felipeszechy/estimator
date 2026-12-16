"""Equipment cost by element adds up to the equipment part of the activity costs."""

import math

import numpy as np
import pytest

from estimator.demo import demo_document
from estimator.domain.project import build_model, load_project
from estimator.sample import sample_project


def _col(m, ent, f):
    return np.asarray(m.column(ent, f)[0], dtype=float)


def _drill_machine_cost(m):
    """Drill metres times the machine cost per metre (base rate plus wear, every drill), patterns and pre-split."""
    b = m.tables["Block"].refs
    p_rate = _col(m, "BlastPattern", "machine_cost_per_metre")
    s_rate = _col(m, "PreSplitDesign", "machine_cost_per_metre")
    dm, sm = _col(m, "Block", "drill_metres"), _col(m, "Block", "presplit_drill_metres")
    total = 0.0
    for i in range(m.tables["Block"].n):
        p, s = b["blast_pattern"][i], b["presplit_design"][i]
        if dm[i] and p >= 0:
            total += dm[i] * p_rate[p]
        if sm[i] and s >= 0:
            total += sm[i] * s_rate[s]
    return total


def _two_drills():
    doc = sample_project()
    d = doc["data"]
    second = dict(next(e for e in d["EquipmentModel"] if e["key"] == "DR165"), key="DR140", description="Second drill")
    d["EquipmentModel"].append(second)
    d["PatternDrill"] = [{"key": "PD1", "pattern": "BP-FR", "drill": "DR140", "share": 40, "penetration_rate": 18}]
    return doc


@pytest.mark.parametrize("doc", [sample_project, demo_document, _two_drills], ids=["sample", "demo", "two drills"])
def test_elements_reconcile_with_activity_costs(doc):
    m = load_project(build_model(), doc()["data"])
    t = lambda f: float(_col(m, "Totals", f)[0])  # noqa: E731
    activity = (t("load_and_haul_cost") + t("equipment_fixed_cost") + t("support_equipment_cost")
                + float(_col(m, "MiscActivityPeriod", "equipment_cost").sum()) + _drill_machine_cost(m))
    assert math.isclose(t("equipment_element_cost"), activity, rel_tol=1e-9)
    parts = ["ownership", "minimum_hours", "majors", "maintenance", "get", "tyre", "fuel", "operator", "maintainer"]
    assert math.isclose(sum(t(f"equipment_{p}_cost") for p in parts), t("equipment_element_cost"), rel_tol=1e-9)
    assert t("equipment_fuel_cost") > 0 and t("equipment_ownership_cost") > 0


def test_tyres_split_from_wear():
    doc = sample_project()
    m0 = load_project(build_model(), doc["data"])
    e = doc["data"]["EquipmentModel"][0]
    e["tyre_oxide"] = e["tyre_transitional"] = e["tyre_fresh"] = 10.0
    m1 = load_project(build_model(), doc["data"])
    tyre0 = float(_col(m0, "Totals", "equipment_tyre_cost")[0])
    tyre1 = float(_col(m1, "Totals", "equipment_tyre_cost")[0])
    assert tyre1 > tyre0
    assert float(_col(m1, "Totals", "equipment_get_cost")[0]) == pytest.approx(float(_col(m0, "Totals", "equipment_get_cost")[0]))


def test_summary_matrix_closes_on_cost_and_sell():
    from estimator.results import elements
    doc = demo_document()
    doc["data"]["MarkupSet"][0].update(variable_margin=11, fixed_margin=6)
    m = load_project(build_model(), doc["data"])
    e = elements(m)
    rows = {r["element"]: r for r in e["rows"]}
    body = [r for r in e["rows"] if r["kind"] in ("equipment", "direct", "project")]
    t = lambda f: float(_col(m, "Totals", f)[0])  # noqa: E731
    assert math.isclose(sum(r["total"] for r in body), t("total_cost"), rel_tol=1e-9)
    assert math.isclose(sum(sum(r["cells"].values()) for r in body), t("total_cost"), rel_tol=1e-9)
    assert math.isclose(rows["total_cost"]["total"] + rows["offsite"]["total"] + rows["profit"]["total"], t("sell_value"), rel_tol=1e-12)
    assert rows["fuel_cost"]["cells"]["blasting"] > 0  # diesel in the explosive shown as fuel

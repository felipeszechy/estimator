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
    """Drill hours times the drill's hourly rate (base plus wear), for patterns and pre-split."""
    b = m.tables["Block"].refs
    base = _col(m, "EquipmentModel", "base_operating_rate")
    p_drill, s_drill = m.tables["BlastPattern"].refs["drill"], m.tables["PreSplitDesign"].refs["drill"]
    p_wear, s_wear = _col(m, "BlastPattern", "drill_wear_rate"), _col(m, "PreSplitDesign", "drill_wear_rate")
    h, hs = _col(m, "Block", "drill_hours"), _col(m, "Block", "presplit_drill_hours")
    total = 0.0
    for i in range(m.tables["Block"].n):
        p, s = b["blast_pattern"][i], b["presplit_design"][i]
        if h[i] and p >= 0:
            total += h[i] * (base[p_drill[p]] + p_wear[p])
        if hs[i] and s >= 0:
            total += hs[i] * (base[s_drill[s]] + s_wear[s])
    return total


@pytest.mark.parametrize("doc", [sample_project, demo_document], ids=["sample", "demo"])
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

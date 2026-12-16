"""Drill and blast by component: catalogues, losses, client-supplied explosive, penetration table, more drills."""

import math

import numpy as np
import pytest

from estimator.domain.project import build_model, load_project
from estimator.sample import sample_project


def _m(doc):
    return load_project(build_model(), doc["data"])


def _v(m, ent, f, key):
    t = m.tables[ent]
    return float(np.asarray(m.column(ent, f)[0], dtype=float)[t.keys.index(key)])


def _pattern(doc, key="BP-FR"):
    return next(p for p in doc["data"]["BlastPattern"] if p["key"] == key)


def test_components_add_up_to_the_pattern_rate():
    m = _m(sample_project())
    parts = ["drill_cost_rate", "explosive_cost_rate", "accessories_cost_rate", "stemming_cost_rate", "charging_labour_rate"]
    for key in m.tables["BlastPattern"].keys:
        assert math.isclose(sum(_v(m, "BlastPattern", f, key) for f in parts), _v(m, "BlastPattern", "cost_rate", key), rel_tol=1e-9)
    t = lambda f: float(np.asarray(m.column("Totals", f)[0])[0])  # noqa: E731
    assert t("drill_holes") > 0


def test_catalogue_explosive_loss_and_client_supply():
    doc = sample_project()
    base = _v(_m(doc), "BlastPattern", "explosive_cost_rate", "BP-FR")
    doc["data"]["Explosive"] = [{"key": "HANFO", "description": "Heavy ANFO", "explosive_class": "HANFO", "density": 1.25,
                                 "price": 1.05, "diesel_per_tonne": 60}]
    p = _pattern(doc)
    p.update(explosive="HANFO", explosive_density=None, explosive_price=None)
    m = _m(doc)
    assert math.isclose(_v(m, "BlastPattern", "explosive_cost_rate", "BP-FR"), base, rel_tol=1e-9)
    per_hole = _v(m, "BlastPattern", "explosive_used_per_hole", "BP-FR")
    assert math.isclose(_v(m, "BlastPattern", "explosive_diesel_per_hole", "BP-FR"), per_hole * 60 / 1000, rel_tol=1e-9)
    p["explosive_loss"] = 5
    m = _m(doc)
    assert math.isclose(_v(m, "BlastPattern", "explosive_cost_rate", "BP-FR"), base * 1.05, rel_tol=1e-9)
    p["explosive_supply"] = "Client"
    m = _m(doc)
    assert _v(m, "BlastPattern", "explosive_cost_rate", "BP-FR") == 0
    assert _v(m, "BlastPattern", "explosive_used_per_hole", "BP-FR") > 0  # still loaded and reported


def test_catalogue_accessories_and_labour():
    doc = sample_project()
    before = _v(_m(doc), "BlastPattern", "accessories_cost_per_hole", "BP-OX")
    doc["data"]["BlastAccessory"] = [{"key": "B400", "description": "Booster 400 g", "kind": "Booster", "price": 9.5}]
    doc["data"]["PatternAccessory"] = [{"key": "PA1", "pattern": "BP-OX", "accessory": "B400", "per_hole": 2}]
    _pattern(doc, "BP-OX").update(charging_labour_per_hole=12)
    m = _m(doc)
    assert math.isclose(_v(m, "BlastPattern", "accessories_cost_per_hole", "BP-OX"), before + 19, rel_tol=1e-9)
    vph = _v(m, "BlastPattern", "volume_per_hole", "BP-OX")
    assert math.isclose(_v(m, "BlastPattern", "charging_labour_rate", "BP-OX"), 12 / vph, rel_tol=1e-9)


def test_penetration_table():
    doc = sample_project()
    doc["data"]["PenetrationRate"] = [{"key": "PR1", "description": "165 mm granite", "drill": "DR165", "rock": "Granite",
                                      "bit_size": 165, "rate_oxide": 50, "rate_transitional": 36, "rate_fresh": 25, "modifier": -10}]
    _pattern(doc).update(penetration="PR1", penetration_rate=None)
    m = _m(doc)
    assert math.isclose(_v(m, "BlastPattern", "penetration_rate_used", "BP-FR"), 25 * 0.9, rel_tol=1e-9)


def test_second_drill_takes_its_share_of_hours():
    doc = sample_project()
    d = doc["data"]
    d["EquipmentModel"].append(dict(next(e for e in d["EquipmentModel"] if e["key"] == "DR165"), key="DR140"))
    m0 = _m(doc)
    d["PatternDrill"] = [{"key": "PD1", "pattern": "BP-FR", "drill": "DR140", "share": 40, "penetration_rate": 18}]
    m1 = _m(doc)
    assert _v(m1, "BlastPattern", "main_drill_share", "BP-FR") == pytest.approx(60)
    hpm = 0.6 / 24 + 0.4 / 18
    assert _v(m1, "BlastPattern", "drill_hours_per_metre", "BP-FR") == pytest.approx(hpm)
    eq = lambda m, k: float(np.asarray(m.column("EquipmentModel", "operating_hours")[0])[m.tables["EquipmentModel"].keys.index(k)])  # noqa: E731
    assert eq(m0, "DR140") == 0 and eq(m1, "DR140") > 0
    assert eq(m1, "DR165") < eq(m0, "DR165")

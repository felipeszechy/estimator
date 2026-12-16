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
    doc["data"]["PenetrationRate"] = [{"key": "PR1", "description": "165 mm granite, fresh", "drill": "DR165", "rock": "Granite",
                                      "bit_size": 165, "weathering": "Fresh", "higher_rate": 30, "lower_rate": 20, "modifier": 0.9}]
    _pattern(doc).update(penetration="PR1", penetration_rate=None)
    m = _m(doc)
    assert math.isclose(_v(m, "BlastPattern", "penetration_rate_used", "BP-FR"), (20 + 10 * 0.5) * 0.9, rel_tol=1e-9)
    doc["data"]["OperatingParameters"][0]["penetration_slide"] = 80
    m = _m(doc)
    assert math.isclose(_v(m, "BlastPattern", "penetration_rate_used", "BP-FR"), (20 + 10 * 0.8) * 0.9, rel_tol=1e-9)


def test_default_losses_stemming_by_the_tonne_and_consumables():
    doc = sample_project()
    p = _pattern(doc)
    base = _m(doc)
    doc["data"]["OperatingParameters"][0].update(explosive_loss=3, stemming_loss=25, blast_consumables_per_hole=1)
    m = _m(doc)
    assert math.isclose(_v(m, "BlastPattern", "explosive_cost_rate", "BP-FR"), _v(base, "BlastPattern", "explosive_cost_rate", "BP-FR") * 1.03, rel_tol=1e-9)
    assert math.isclose(_v(m, "BlastPattern", "accessories_cost_per_hole", "BP-FR"), _v(base, "BlastPattern", "accessories_cost_per_hole", "BP-FR") + 1, rel_tol=1e-9)
    p["explosive_loss"] = 0  # typed on the pattern wins over the default
    assert _v(_m(doc), "BlastPattern", "explosive_cost_rate", "BP-FR") == pytest.approx(_v(base, "BlastPattern", "explosive_cost_rate", "BP-FR"))
    doc["data"]["StemmingMaterial"] = [{"key": "AGG", "description": "Crushed aggregate", "density": 1.6, "price": 30}]
    p["stemming_material"] = "AGG"
    m = _m(doc)
    vol = p["stemming"] * 1.25 * (p["hole_diameter"] / 1000) ** 2 * math.pi / 4
    assert math.isclose(_v(m, "BlastPattern", "stemming_cost_per_hole", "BP-FR"), vol * 1.6 * 30, rel_tol=1e-9)


def test_redrill_adds_machine_time_only():
    m = _m(sample_project())
    p = "BP-FR"  # 3% redrill
    want = _v(m, "BlastPattern", "machine_cost_per_metre", p) + _v(m, "BlastPattern", "string_cost_per_metre", p) / 1.03
    assert math.isclose(_v(m, "BlastPattern", "drill_cost_per_metre", p), want, rel_tol=1e-9)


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


def test_a_free_dig_block_needs_no_blast_pattern():
    doc = sample_project()
    blk = doc["data"]["Block"][0]
    blk["blast_share"] = 0
    blk.pop("blast_pattern", None)
    m = _m(doc)
    i = m.tables["Block"].keys.index(blk["key"])
    for f in ["drill_metres", "drill_holes", "explosive_mass", "drill_cost", "explosive_cost", "drill_machine_cost"]:
        assert not m.tables["Block"].errors[f][i], f
        assert _v(m, "Block", f, blk["key"]) == 0
    assert np.isfinite(float(np.asarray(m.column("Totals", "total_cost")[0])[0]))
    assert _v(m, "Block", "loader_hours", blk["key"]) > 0


def test_a_period_with_no_days_has_no_fleet_operating():
    doc = sample_project()
    last = doc["data"]["Period"][-1]
    doc["data"]["Period"].append({**last, "key": "PX", "number": last["number"] + 1, "days": 0, "months": 0,
                                  "label": "Demobilisation", "phase": "Demobilisation"})
    m = _m(doc)
    i = m.tables["Period"].keys.index("PX")
    for f in ["average_loaders", "average_trucks", "dig_shifts"]:
        assert not m.tables["Period"].errors[f][i], f
        assert _v(m, "Period", f, "PX") == 0
    assert np.isfinite(float(np.asarray(m.column("Totals", "total_cost")[0])[0]))

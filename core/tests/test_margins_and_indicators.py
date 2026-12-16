"""Margins by kind of cost, dayworks markups, and the summary indicators."""

import math

import numpy as np

from estimator.demo import demo_document
from estimator.domain.project import build_model, load_project
from estimator.pricing import build_rates
from estimator.sample import sample_project


def _m(doc):
    return load_project(build_model(), doc["data"])


def _t(m, f):
    return float(np.asarray(m.column("Totals", f)[0])[0])


def test_blank_margins_keep_the_single_sell_factor():
    m = _m(sample_project())
    assert math.isclose(_t(m, "sell_value"), _t(m, "total_cost") * float(m.value("MarkupSet", "sell_factor")), rel_tol=1e-12)


def test_margins_by_kind_of_cost_and_rates_follow():
    doc = demo_document()
    doc["data"]["MarkupSet"][0].update(variable_margin=12, fixed_margin=4, establishment_margin=0)
    m = _m(doc)
    parts = _t(m, "variable_sell") + _t(m, "fixed_sell") + _t(m, "establishment_sell")
    assert math.isclose(_t(m, "sell_value"), parts, rel_tol=1e-12)
    ms = doc["data"]["MarkupSet"][0]
    cm = (1 + ms["overhead"] / 100) * (1 + ms["insurance"] / 100) * (1 + ms["contingency"] / 100)
    assert math.isclose(_t(m, "variable_sell"), _t(m, "variable_cost") * cm * 1.12, rel_tol=1e-9)
    lines, coverage = build_rates(m, doc["sor"])
    if all(c["unrecovered"] == 0 and c["recovered_twice"] == 0 for c in coverage.values()):
        assert math.isclose(sum(ln.amount for ln in lines), _t(m, "sell_value"), rel_tol=1e-9)


def test_dayworks_markups():
    doc = sample_project()
    doc["data"]["MarkupSet"][0].update(labour_markup=25, plant_hire_markup=15)
    m = _m(doc)
    lab = np.asarray(m.column("Labour", "hourly_sell_rate")[0], dtype=float)
    cost = np.asarray(m.column("Labour", "dayworks_hourly_cost")[0], dtype=float)
    assert np.allclose(lab, cost * 1.25)


def test_indicators():
    m = _m(demo_document())
    assert math.isclose(_t(m, "ore_volume") + _t(m, "waste_volume"), _t(m, "volume"), rel_tol=1e-12)
    w = _t(m, "oxide_volume") + _t(m, "transitional_volume") + _t(m, "fresh_volume")
    assert math.isclose(w, _t(m, "volume"), rel_tol=1e-9)
    assert math.isclose(_t(m, "strip_ratio"), _t(m, "waste_volume") / _t(m, "ore_volume"), rel_tol=1e-12)
    assert 0 < _t(m, "average_headcount") <= _t(m, "peak_headcount")
    assert 0 < _t(m, "average_equipment_units") <= _t(m, "peak_equipment_units")

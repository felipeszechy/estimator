"""Client-format Rate Builder: filters by stage, bench and RL range, quantities in metres, holes, hours,
each and position months, lines split by combination, subtotals, cash flow and rise and fall."""

import math

import numpy as np

from estimator.demo import demo_document
from estimator.domain.project import build_model, load_project
from estimator.pricing import RF_INDICES, build_rates, expand_item


def _m(doc):
    return load_project(build_model(), doc["data"])


def test_expand_by_pit_bench_and_material_keeps_the_total():
    doc = demo_document()
    m = _m(doc)
    item = {"code": "C1", "description": "Load and haul", "unit": "bcm", "cost": [{"source": "load_and_haul"}],
            "quantity": {"source": "volume"}}
    whole, _ = build_rates(m, [item])
    lines = expand_item(m, item, ["pit", "bench", "material_class"])
    assert len(lines) > 10
    split, cov = build_rates(m, lines, detail=True)
    assert math.isclose(sum(ln.amount for ln in split), whole[0].amount, rel_tol=1e-9)
    assert cov["load_and_haul"]["recovered_twice"] == 0 and abs(cov["load_and_haul"]["unrecovered"]) < 1e-6
    assert all(ln.metrics.get("dig_rate") for ln in split)  # some demo blocks give times, not distances


def test_expand_by_site_and_block_levels():
    doc = demo_document()
    for b in doc["data"]["Block"]:
        b["block_name"] = b["key"].split("-")[0]
    m = _m(doc)
    item = {"code": "C1", "description": "Load and haul", "unit": "bcm", "cost": [{"source": "load_and_haul"}],
            "quantity": {"source": "volume"}}
    whole, _ = build_rates(m, [item])
    lines = expand_item(m, item, ["mine", "block_name"])
    assert len(lines) == len({b["block_name"] for b in doc["data"]["Block"]})
    split, _ = build_rates(m, lines)
    assert math.isclose(sum(ln.amount for ln in split), whole[0].amount, rel_tol=1e-9)
    assert all("Granite Ridge" in ln["description"] for ln in lines)


def test_rl_range_and_stage_filters():
    m = _m(demo_document())
    base = {"code": "A", "cost": [{"source": "load_and_haul"}], "quantity": {"source": "volume"}}
    top = {**base, "code": "T", "cost": [{"source": "load_and_haul", "rl_min": "450"}], "quantity": {"source": "volume", "rl_min": "450"}}
    low = {**base, "code": "L", "cost": [{"source": "load_and_haul", "rl_max": "449"}], "quantity": {"source": "volume", "rl_max": "449"}}
    lines, _ = build_rates(m, [top, low])
    whole, _ = build_rates(m, [base])
    assert lines[0].quantity > 0 and lines[1].quantity > 0
    assert math.isclose(lines[0].quantity + lines[1].quantity, whole[0].quantity, rel_tol=1e-9)
    st, _ = build_rates(m, [{**base, "quantity": {"source": "volume", "stage": "Stage 1"}}])
    assert 0 < st[0].quantity < whole[0].quantity


def test_new_quantity_units():
    m = _m(demo_document())
    t = lambda f: float(np.asarray(m.column("Totals", f)[0])[0])  # noqa: E731
    items = [{"code": c, "cost": [{"source": "drill_and_blast"}], "quantity": {"source": q}}
             for c, q in (("M", "drill_metres"), ("H", "drill_holes"), ("K", "explosive_mass"))]
    items += [{"code": "E", "cost": [{"source": "equipment_mobilisation"}], "quantity": {"source": "units_mobilised"}},
              {"code": "P", "cost": [{"source": "labour", "position": "HSE"}], "quantity": {"source": "position_months", "position": "HSE"}}]
    lines, _ = build_rates(m, items)
    q = {ln.code: ln.quantity for ln in lines}
    assert math.isclose(q["M"], t("drill_metres"), rel_tol=1e-9)
    assert math.isclose(q["H"], t("drill_holes"), rel_tol=1e-9)
    assert math.isclose(q["K"], t("explosive_mass"), rel_tol=1e-9)
    assert q["E"] >= 1 and q["P"] > 0 and not any(ln.error for ln in lines)


def test_cash_flow_and_rise_and_fall():
    doc = demo_document()
    m = _m(doc)
    lines, _ = build_rates(m, doc["sor"], detail=True)
    for ln in lines:
        assert math.isclose(sum(ln.by_period.values()), ln.amount, rel_tol=1e-9, abs_tol=1e-6)
        if ln.cost:
            assert math.isclose(sum(ln.rise_and_fall.values()), 1.0, rel_tol=1e-9)
            assert set(ln.rise_and_fall) <= set(RF_INDICES)

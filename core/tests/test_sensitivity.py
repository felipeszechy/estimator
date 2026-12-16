import pytest

from estimator.sensitivity import Driver, default_drivers, monte_carlo, spider, tornado
from tests.fixtures import load_sample


def test_tornado_does_not_touch_the_project_and_is_ordered():
    m = load_sample()
    base = m.value("Totals", "sell_value")
    t = tornado(m, default_drivers(m))
    assert m.value("Totals", "sell_value") == base and t["base"] == pytest.approx(base)
    swings = [b["swing"] for b in t["bars"]]
    assert swings == sorted(swings, reverse=True) and swings[0] > 0
    diesel = next(b for b in t["bars"] if b["field"] == "diesel_price")
    assert diesel["low"] < base < diesel["high"]


def test_tornado_matches_a_real_change():
    m = load_sample()
    t = tornado(m, [Driver("OperatingParameters", "diesel_price", low=-10, high=10)])
    price = m.value("OperatingParameters", "diesel_price")
    m.set_input("OperatingParameters", "OperatingParameters", "diesel_price", price * 1.1)
    assert m.value("Totals", "sell_value") == pytest.approx(t["bars"][0]["high"])


def test_spider_passes_through_base():
    m = load_sample()
    s = spider(m, default_drivers(m)[:3])
    for line in s["lines"]:
        zero = next(p for p in line["points"] if p["change"] == 0)
        assert zero["value"] == pytest.approx(s["base"])


def test_monte_carlo_is_repeatable_and_ordered():
    m = load_sample()
    d = default_drivers(m)
    a = monte_carlo(m, d, runs=200, seed=3)
    b = monte_carlo(m, d, runs=200, seed=3)
    r = a["outputs"]["Totals.sell_value"]
    assert r == b["outputs"]["Totals.sell_value"]
    assert r["p10"] < r["p50"] < r["p90"] and r["failed_runs"] == 0
    assert abs(r["drivers"][0]["rank_correlation"]) > 0.2


def test_bad_driver_is_refused():
    m = load_sample()
    with pytest.raises(ValueError):
        tornado(m, [Driver("Totals", "total_cost")])


def test_a_driver_can_move_only_the_items_of_one_level():
    from estimator.mineplan import block_attribute
    from estimator.sample import sample_project
    from estimator.sensitivity import Driver, tornado
    from estimator.store import model_from_document
    m = model_from_document(sample_project())
    pits = sorted({p for p in block_attribute(m, "pit") if p})
    assert len(pits) >= 2
    every = tornado(m, [Driver("Block", "loaded_travel_time", "Haul")])["bars"][0]
    one = tornado(m, [Driver("Block", "loaded_travel_time", "Haul", where={"pit": [pits[0]]})])["bars"][0]
    assert 0 < abs(one["swing"]) < abs(every["swing"])
    assert pits[0] in one["driver"]
    rest = tornado(m, [Driver("Block", "loaded_travel_time", "Haul", where={"pit": pits[1:]})])["bars"][0]
    assert abs(one["swing"] + rest["swing"] - every["swing"]) < 0.05 * abs(every["swing"])


def test_monte_carlo_shared_among_worker_processes_gives_the_same_answer(tmp_path):
    from estimator.demo import demo_document
    from estimator.sensitivity import default_drivers, monte_carlo, prepare
    from estimator.store import Project
    p = Project.create(tmp_path / "mc.estimator", demo_document())
    m = p.model
    dr = default_drivers(m)
    one = monte_carlo(m, dr, runs=40, seed=7, start=prepare(m))
    many = monte_carlo(m, dr, runs=40, seed=7, start=prepare(m), source=str(p.path), workers=2)
    assert one["processes"] == 1 and many["processes"] == 2
    for k in one["outputs"]:
        assert one["outputs"][k]["p50"] == many["outputs"][k]["p50"]
        assert one["outputs"][k]["mean"] == many["outputs"][k]["mean"]
    p.close()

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

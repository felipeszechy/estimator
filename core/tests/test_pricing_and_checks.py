import pytest

from estimator.checks import BLOCKING, can_issue, run_checks
from estimator.pricing import build_rates
from tests.fixtures import load_sample

SOR = [
    {"code": "A1", "description": "Establishment", "unit": "LS", "cost": [{"source": "establishment"}],
     "quantity": {"source": "lump_sum"}},
    {"code": "B1", "description": "Drill and blast", "unit": "bcm", "cost": [{"source": "drill_and_blast"}],
     "quantity": {"source": "blasted_volume"}},
    {"code": "C1", "description": "Load and haul", "unit": "bcm", "cost": [{"source": "load_and_haul"}],
     "quantity": {"source": "volume"}},
    {"code": "D1", "description": "Fixed monthly", "unit": "month",
     "cost": [{"source": "labour"}, {"source": "indirect"}], "quantity": {"source": "operating_months"}},
]


def test_rates_recover_exactly_cost_plus_markup():
    m = load_sample()
    lines, cov = build_rates(m, SOR)
    assert sum(x.amount for x in lines) == pytest.approx(m.value("Totals", "sell_value"))
    assert all(v["unrecovered"] == 0 and v["recovered_twice"] == 0 for v in cov.values())
    c1 = next(x for x in lines if x.code == "C1")
    assert c1.quantity == pytest.approx(150_000)
    assert c1.cost_rate == pytest.approx(m.value("Fleet", "cost_per_bcm", "F1"))


def test_checks_pass_on_a_complete_project():
    m = load_sample()
    res = run_checks(m, SOR)
    failing = [r for r in res if r.severity == BLOCKING and not r.passed]
    assert failing == [] and can_issue(res)


def test_unrecovered_cost_blocks_issue():
    m = load_sample()
    res = run_checks(m, SOR[:3])
    k05 = next(r for r in res if r.code == "K05")
    assert not k05.passed and "labour" in k05.detail and not can_issue(res)


def test_double_recovery_blocks_issue():
    m = load_sample()
    res = run_checks(m, SOR + [{"code": "X", "unit": "LS", "cost": [{"source": "establishment"}],
                                "quantity": {"source": "lump_sum"}}])
    assert not next(r for r in res if r.code == "K06").passed


def test_calculation_error_blocks_issue():
    m = load_sample()
    m.set_input("Block", "B2", "blast_pattern", "NOPE", author="test")
    res = run_checks(m, SOR)
    k02 = next(r for r in res if r.code == "K02")
    assert not k02.passed and any("does not exist" in x for x in k02.links)


def test_physical_checks_name_the_blocks_to_look_at(tmp_path):
    from estimator.checks import run_checks
    from estimator.sample import sample_project
    from estimator.store import Project
    p = Project.create(tmp_path / "c.estimator", sample_project(), author="tester")
    m = p.model
    k = next(b for b in m.tables["Block"].keys if p.model.value("Block", "volume", b) > 0)
    by = {c.code: c for c in run_checks(m, p.sor(), verify=False)}
    assert by["K03"].passed and "nothing to compare" in by["K03"].detail
    assert by["K21"].passed
    vol = float(m.value("Block", "volume", k))
    p.set_value("Block", k, "source_volume", vol * 1.2, "block model")
    p.set_value("Block", k, "dry_density", 0.6, "typo")
    by = {c.code: c for c in run_checks(p.model, p.sor(), verify=False)}
    assert not by["K03"].passed and by["K03"].blocks == [k] and "not scheduled" in by["K03"].detail
    assert not by["K21"].passed and by["K21"].blocks == [k] and by["K21"].area == "overview"
    p.set_value("Block", k, "source_volume", vol, "block model")
    by = {c.code: c for c in run_checks(p.model, p.sor(), verify=False)}
    assert by["K03"].passed
    p.close()

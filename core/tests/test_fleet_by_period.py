"""Each block in every fleet, and a different fleet for a block in a given period."""

import math

import numpy as np

from estimator.domain.project import build_model, load_project
from estimator.sample import sample_project


def _m(doc):
    return load_project(build_model(), doc["data"])


def _v(m, ent, f, key):
    return float(np.asarray(m.column(ent, f)[0], dtype=float)[m.tables[ent].keys.index(key)])


def test_every_block_in_every_fleet_and_its_own_line_agrees():
    doc = sample_project()
    m = _m(doc)
    blocks, fleets = m.tables["Block"].keys, m.tables["Fleet"].keys
    assert m.tables["BlockFleet"].n == len(blocks) * len(fleets)
    for b in doc["data"]["Block"][:10]:
        home = f"{b['key']}|{b['fleet']}"
        for f in ("truck_cycle_time", "trucks_assigned", "fleet_productivity", "load_and_haul_cost"):
            assert _v(m, "Block", f, b["key"]) == _v(m, "BlockFleet", f, home)
        other = next(k for k in fleets if k != b["fleet"])
        assert _v(m, "BlockFleet", "load_and_haul_rate", f"{b['key']}|{other}") > 0


def test_a_quantity_worked_by_another_fleet():
    doc = sample_project()
    m0 = _m(doc)
    q = next(r for r in doc["data"]["BlockQuantity"] if r["volume"])
    blk = next(b for b in doc["data"]["Block"] if b["key"] == q["block"])
    other = next(f["key"] for f in doc["data"]["Fleet"] if f["key"] != blk["fleet"])
    q["fleet"] = other
    m1 = _m(doc)
    t = lambda m, f: float(np.asarray(m.column("Totals", f)[0])[0])  # noqa: E731
    assert math.isclose(t(m1, "volume"), t(m0, "volume"), rel_tol=1e-12)
    cost = _v(m1, "BlockQuantity", "load_and_haul_cost", q["key"])
    assert math.isclose(cost, q["volume"] * _v(m1, "BlockFleet", "load_and_haul_rate", f"{blk['key']}|{other}"), rel_tol=1e-9)
    fp = f"{other}|{q['period']}"
    assert math.isclose(_v(m1, "FleetPeriod", "volume", fp) - _v(m0, "FleetPeriod", "volume", fp), q["volume"], rel_tol=1e-9)
    home = f"{blk['fleet']}|{q['period']}"
    assert math.isclose(_v(m0, "FleetPeriod", "volume", home) - _v(m1, "FleetPeriod", "volume", home), q["volume"], rel_tol=1e-9)
    assert math.isclose(t(m1, "equipment_element_cost") - t(m0, "equipment_element_cost"),
                        t(m1, "load_and_haul_cost") - t(m0, "load_and_haul_cost"), rel_tol=1e-6, abs_tol=1e-3)


def test_fleet_change_through_the_project(tmp_path):
    from estimator.store import Project
    doc = sample_project()
    path = tmp_path / "f.estimator"
    Project.create(path, doc, author="t").close()
    with Project.open(path, author="t") as p:
        q = next(r for r in p.data()["BlockQuantity"] if r["volume"])
        blk = next(b for b in p.data()["Block"] if b["key"] == q["block"])
        other = next(f["key"] for f in p.data()["Fleet"] if f["key"] != blk["fleet"])
        before = p.model.value("Fleet", "volume", other)
        p.set_value("BlockQuantity", q["key"], "fleet", other, "Second fleet this month")
        assert math.isclose(p.model.value("Fleet", "volume", other) - before, q["volume"], rel_tol=1e-9)
        assert p.model.verify_against_full_recalculation() == []


def test_an_override_on_a_block_flows_to_hours_and_cost(tmp_path):
    from estimator.store import Project
    doc = sample_project()
    path = tmp_path / "o.estimator"
    Project.create(path, doc, author="t").close()
    with Project.open(path, author="t") as p:
        q = next(r for r in p.data()["BlockQuantity"] if r["volume"])
        b = q["block"]
        home = f"{b}|{next(x for x in p.data()['Block'] if x['key'] == b)['fleet']}"
        n = p.model.value("Block", "trucks_assigned", b)
        cost0 = p.model.value("BlockQuantity", "load_and_haul_cost", q["key"])
        hrs0 = p.model.value("BlockQuantity", "truck_hours", q["key"])
        p.set_override("Block", b, "trucks_assigned", n + 2, "More trucks on this block")
        assert p.model.value("BlockFleet", "trucks_assigned", home) == n + 2
        assert p.model.value("BlockQuantity", "load_and_haul_cost", q["key"]) > cost0
        assert p.model.value("BlockQuantity", "truck_hours", q["key"]) > hrs0
        assert p.model.verify_against_full_recalculation() == []
    with Project.open(path, author="t") as p:  # reopened from the file
        assert p.model.value("BlockFleet", "trucks_assigned", home) == n + 2
        p.remove_override("Block", b, "trucks_assigned")
        assert p.model.value("BlockQuantity", "load_and_haul_cost", q["key"]) == cost0
        assert p.model.verify_against_full_recalculation() == []

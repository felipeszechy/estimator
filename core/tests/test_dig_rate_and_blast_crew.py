"""A typed dig rate that replaces the passes, and the blast crew sized by the holes charged. Synthetic data."""

import numpy as np
import pytest

from estimator.domain.project import build_model, load_project
from estimator.sample import sample_project
from tests.fixtures import load_sample


def test_a_typed_dig_rate_replaces_the_passes():
    m = load_sample()
    wet = m.value("Block", "in_situ_density_wet", "B1")
    m.set_input("Block", "B1", "dig_rate_override", 1600.0, author="test")
    limit = m.value("Block", "truck_limit", "B1")
    assert m.value("Block", "truck_load", "B1") == pytest.approx(limit)
    # the loader digs exactly the typed rate, in bank volume, efficiency already inside it
    assert m.value("Block", "loader_productivity", "B1") == pytest.approx(1600.0 / wet)
    passes_load = m.value("BlockFleet", "passes", "B1|F1")
    assert passes_load > 0  # still calculated, just not used


def test_a_fleet_dig_rate_applies_unless_the_block_overrides_it():
    m = load_sample()
    m.set_input("Fleet", "F1", "dig_rate", 1100.0, author="test")
    wet = m.value("Block", "in_situ_density_wet", "B1")
    assert m.value("Block", "loader_productivity", "B1") == pytest.approx(1100.0 / wet)
    m.set_input("Block", "B1", "dig_rate_override", 1500.0, author="test")
    assert m.value("Block", "loader_productivity", "B1") == pytest.approx(1500.0 / wet)


def _labour(m, f, pos):
    t = m.tables["LabourPeriod"]
    idx = [i for i, k in enumerate(t.keys) if k.split("|")[0] == pos]
    return np.asarray(m.column("LabourPeriod", f)[0], dtype=float)[idx]


def test_blast_crew_from_the_holes_charged_less_the_shotfirers():
    doc = sample_project()
    lab = doc["data"]["Labour"]
    base = next(r for r in lab if r["key"] == "DRO")
    lab.append(dict(base, key="SHOT", title="Shotfirer", headcount=0, blasting_role="Shotfirer", blasting_headcount=2))
    lab.append(dict(base, key="CREW", title="Blast Crew", headcount=0, blasting_role="Production Charging",
                    holes_per_person_day=25))
    m = load_project(build_model(), doc["data"])
    per = m.tables["Period"]
    holes = np.asarray(m.column("Period", "drill_holes")[0], dtype=float)
    days = np.asarray(m.column("Period", "days")[0], dtype=float)
    wf = m.value("Labour", "workday_factor", "CREW")
    shot = _labour(m, "blasting_headcount", "SHOT")
    crew = _labour(m, "blasting_headcount_exact", "CREW")
    order = [per.index[k.split("|")[1]] for k in m.tables["LabourPeriod"].keys if k.startswith("CREW|")]
    h, d = holes[order], days[order]
    assert shot == pytest.approx(np.where(h > 0, 2.0, 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        expected = np.where(d > 0, np.maximum(h / d / 25 - shot * wf, 0) / wf, 0)
    assert crew == pytest.approx(np.nan_to_num(expected))
    assert crew.max() > 0
    # costed by headcount and the monthly cost, and in the headcount
    months = np.asarray(m.column("Period", "months")[0], dtype=float)[order]
    assert _labour(m, "blasting_cost", "CREW") == pytest.approx(
        _labour(m, "blasting_headcount", "CREW") * m.value("Labour", "monthly_cost", "CREW") * months)
    assert _labour(m, "headcount", "CREW") == pytest.approx(_labour(m, "blasting_headcount", "CREW"))

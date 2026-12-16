"""Travel time from the haul distances and truck speeds, equivalent flat haul and haul increment rates."""

import math

from estimator.domain.project import build_model, load_project
from estimator.sample import sample_project


def _model(doc):
    return load_project(build_model(), doc["data"])


def test_blank_travel_times_come_from_the_speeds():
    doc = sample_project()
    b = doc["data"]["Block"][0]
    b.update(loaded_travel_time=None, unloaded_travel_time=None, loaded_haul_distance=3.0, unloaded_haul_distance=None, ramp_distance=1.0)
    m = _model(doc)
    i = m.tables["Block"].keys.index(b["key"])
    truck = next(r for r in doc["data"]["EquipmentModel"] if r["key"] == next(f for f in doc["data"]["Fleet"] if f["key"] == b["fleet"])["truck"])
    want_l = (2.0 / truck["flat_loaded_speed"] + 1.0 / truck["ramp_loaded_speed"]) * 60
    want_u = (2.0 / truck["flat_unloaded_speed"] + 1.0 / truck["ramp_unloaded_speed"]) * 60
    assert math.isclose(m.column("Block", "loaded_travel_time_used")[0][i], want_l, rel_tol=1e-9)
    assert math.isclose(m.column("Block", "unloaded_travel_time_used")[0][i], want_u, rel_tol=1e-9)
    efh = (want_l * truck["flat_loaded_speed"] + want_u * truck["flat_unloaded_speed"]) / 2 / 60
    assert math.isclose(m.column("Block", "equivalent_flat_haul")[0][i], efh, rel_tol=1e-9)
    assert efh > 3.0  # ramps make the equivalent flat haul longer than the road


def test_typed_travel_times_win():
    doc = sample_project()
    b = doc["data"]["Block"][0]
    m = _model(doc)
    i = m.tables["Block"].keys.index(b["key"])
    assert m.column("Block", "loaded_travel_time_used")[0][i] == b["loaded_travel_time"]


def test_haul_increment_rates():
    doc = sample_project()
    m = _model(doc)
    keys = m.tables["EquipmentModel"].keys
    i = keys.index("RT136")
    t = next(r for r in doc["data"]["EquipmentModel"] if r["key"] == "RT136")
    rate = m.column("EquipmentModel", "dayworks_rate")[0][i]
    flat = (t["flat_loaded_speed"] + t["flat_unloaded_speed"]) / 2
    ramp = (t["ramp_loaded_speed"] + t["ramp_unloaded_speed"]) / 2
    h = 2 * 0.1 / flat * rate / t["max_bank_volume"]
    v = 2 * (0.1005 / ramp - 0.1 / flat) * rate / t["max_bank_volume"]
    assert math.isclose(m.column("EquipmentModel", "horizontal_overhaul_rate")[0][i], h, rel_tol=1e-9)
    assert math.isclose(m.column("EquipmentModel", "vertical_overhaul_rate")[0][i], v, rel_tol=1e-9)
    assert v > h > 0

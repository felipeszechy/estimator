"""Water, block density and moisture, dilution and recovery, the discount rate and the equipment register."""

import math

from estimator.checks import run_checks
from estimator.demo import demo_document
from estimator.domain.project import build_model, load_project


def _m(doc):
    return load_project(build_model(), doc["data"])


def _t(m, f):
    return m.value("Totals", f, m.tables["Totals"].keys[0])


def test_water_adds_personnel_drilling_and_water_carts():
    doc = demo_document()
    m = _m(doc)
    op = doc["data"]["OperatingParameters"][0]
    p = m.tables["Period"].keys[12]
    people = m.value("Period", "headcount", p) * m.value("Period", "days", p) * op["personnel_water"] / 1000
    assert math.isclose(m.value("Period", "personnel_water", p), people, rel_tol=1e-9)
    metres = m.value("Period", "drill_metres", p) + m.value("Period", "presplit_drill_metres", p)
    assert math.isclose(m.value("Period", "drill_water", p), metres * op["drill_water"] / 1000, rel_tol=1e-9)
    cart = m.value("EquipmentPeriod", "operating_hours", f"WC50|{p}") * 25
    assert math.isclose(m.value("Period", "water_cart_water", p), cart, rel_tol=1e-9)
    assert math.isclose(_t(m, "water_per_bcm"), _t(m, "water") * 1000 / _t(m, "volume"), rel_tol=1e-9)


def test_a_block_density_and_moisture_change_its_tonnes_and_truck_load():
    doc = demo_document()
    m0 = _m(doc)
    b = doc["data"]["Block"][0]
    b.update(dry_density=3.0, moisture=10)
    m1 = _m(doc)
    k = b["key"]
    assert math.isclose(m1.value("Block", "in_situ_density_wet", k), 3.3, rel_tol=1e-12)
    assert math.isclose(m1.value("Block", "wet_mass", k), m1.value("Block", "volume", k) * 3.3, rel_tol=1e-9)
    assert math.isclose(m1.value("Block", "dry_mass", k), m1.value("Block", "volume", k) * 3.0, rel_tol=1e-9)
    assert m1.value("Block", "wet_mass", k) != m0.value("Block", "wet_mass", k)
    other = doc["data"]["Block"][1]["key"]  # other blocks keep the material's density
    assert m1.value("Block", "wet_mass", other) == m0.value("Block", "wet_mass", other)


def test_dilution_and_recovery_move_ore_without_changing_the_volume():
    doc = demo_document()
    m = _m(doc)
    assert math.isclose(_t(m, "rom_ore_volume") + _t(m, "rom_waste_volume"), _t(m, "volume"), rel_tol=1e-12)
    ore = [b for b in doc["data"]["Block"] if b.get("recovery")]
    assert ore
    k = ore[0]["key"]
    assert math.isclose(m.value("Block", "rom_ore_volume", k), m.value("Block", "volume", k) * (0.95 + 0.08), rel_tol=1e-9)
    waste = next(b["key"] for b in doc["data"]["Block"] if b["material"].endswith("W"))
    assert m.value("Block", "rom_ore_volume", waste) == 0
    for b in doc["data"]["Block"]:
        b.pop("dilution", None), b.pop("recovery", None)
    plain = _m(doc)
    assert math.isclose(_t(plain, "rom_ore_volume"), _t(plain, "ore_volume"), rel_tol=1e-12)
    assert math.isclose(_t(plain, "total_cost"), _t(m, "total_cost"), rel_tol=1e-12)


def test_present_value_at_the_wacc():
    doc = demo_document()
    m = _m(doc)
    per = m.tables["Period"].keys
    pv = 0.0
    elapsed = 0.0
    for p in per:
        months = m.value("Period", "months", p)
        elapsed += months
        pv += m.value("Period", "sell_value", p) / 1.10 ** ((elapsed - months / 2) / 12)
    assert math.isclose(_t(m, "discounted_sell"), pv, rel_tol=1e-9)
    assert _t(m, "net_present_value") < _t(m, "sell_value") - _t(m, "total_cost")
    doc["data"]["OperatingParameters"][0].pop("wacc")
    flat = _m(doc)
    assert math.isclose(_t(flat, "net_present_value"), _t(flat, "sell_value") - _t(flat, "total_cost"), rel_tol=1e-9)


def test_equipment_register_against_the_peak():
    doc = demo_document()
    m = _m(doc)
    assert m.value("EquipmentModel", "registered_units", "RT136") == 2
    assert m.value("EquipmentModel", "registered_units", "DR165") == 0
    k20 = next(c for c in run_checks(m, doc.get("sor", [])) if c.code == "K20")
    assert not k20.passed and "EquipmentModel.registered_units[RT136]" in k20.links
    assert "EquipmentModel.registered_units[DR165]" not in k20.links

import math

import pytest

from estimator.engine import CellError, Compiler, OverrideError, RuleError, Schema, UnitError
from estimator.engine.units import factor, parse_unit


def small_schema():
    s = Schema()
    s.entity("P", singleton=True).input("rate", "AUD/h")
    s.entity("Parent").input("cap", "bcm")
    s.entity("Child").ref("parent", "Parent").input("volume", "bcm").input("mass", "wmt").input("hours", "h")
    return s


def compile_text(text, s=None):
    s = s or small_schema()
    c = Compiler(s)
    c.add_text(text)
    c.compile()
    return s, c


def test_units_are_separate_dimensions():
    with pytest.raises(UnitError):
        factor(parse_unit("bcm"), parse_unit("lcm"))
    with pytest.raises(UnitError):
        factor(parse_unit("wmt"), parse_unit("dmt"))
    assert factor(parse_unit("min"), parse_unit("h")) == pytest.approx(1 / 60)


def test_mixing_bcm_and_tonnes_is_refused_at_compile_time():
    # The reference spreadsheet compared MIN(MaxBCM, Payload); the engine refuses it.
    with pytest.raises(RuleError, match="Cannot take the min of 'bcm' and 'wmt'"):
        compile_text("Child.x [bcm] = min(volume, mass)")


def test_declared_unit_must_match():
    with pytest.raises(RuleError, match="declared in 'h'"):
        compile_text("Child.x [h] = volume")


def test_compatible_units_are_converted():
    s, c = compile_text("Child.x [min] = hours + 30 [min]")
    from estimator.engine import Model
    m = Model(s, c)
    m.load("P", [{"rate": 1}])
    m.load("Parent", [{"key": "A", "cap": 1}])
    m.load("Child", [{"key": "c1", "parent": "A", "volume": 1, "mass": 1, "hours": 2}])
    m.calculate()
    assert m.value("Child", "x", "c1") == pytest.approx(150)


def test_circular_reference_is_reported():
    with pytest.raises(RuleError, match="Circular reference"):
        compile_text("Child.a [h] = b\nChild.b [h] = a")


def test_unknown_names_are_reported():
    with pytest.raises(RuleError, match="has no field 'nope'"):
        compile_text("Child.x [h] = parent.nope")


def _model(text):
    from estimator.engine import Model
    s, c = compile_text(text)
    m = Model(s, c)
    m.load("P", [{"rate": 100}])
    m.load("Parent", [{"key": "A", "cap": 10}, {"key": "B", "cap": 0}])
    m.load("Child", [
        {"key": "c1", "parent": "A", "volume": 4, "mass": 1, "hours": 2},
        {"key": "c2", "parent": "A", "volume": 6, "mass": 1, "hours": 3},
        {"key": "c3", "parent": "B", "volume": 5, "mass": 1, "hours": 1},
        {"key": "c4", "parent": "Z", "volume": 5, "mass": 1, "hours": 1},
    ])
    m.calculate()
    return m


def test_errors_propagate_with_their_origin():
    m = _model("Child.share [] = volume / parent.cap\nChild.double [] = share * 2")
    assert m.value("Child", "double", "c1") == pytest.approx(0.8)
    v = m.value("Child", "double", "c3")
    assert isinstance(v, CellError) and "Division by zero" in v.info.message
    v = m.value("Child", "double", "c4")
    assert isinstance(v, CellError) and "does not exist" in v.info.message


def test_aggregation_by_reference():
    m = _model("Parent.total [bcm] = sum(Child.volume by parent)\nParent.n [] = count(Child by parent)")
    assert m.value("Parent", "total", "A") == 10
    assert m.value("Parent", "total", "B") == 5
    assert m.value("Parent", "n", "A") == 2


def test_override_keeps_calculated_value_and_needs_reason():
    m = _model("Child.cost [AUD] = hours * P.rate\nChild.cost2 [AUD] = cost * 2")
    with pytest.raises(OverrideError):
        m.set_override("Child", "c1", "cost", 999, reason="", author="estimator")
    m.set_override("Child", "c1", "cost", 150, reason="Client quote", author="estimator")
    m.calculate()
    assert m.value("Child", "cost", "c1") == 150
    assert m.value("Child", "cost2", "c1") == 300
    t = m.trace("Child", "cost", "c1")
    assert t["override"]["calculated"] == 200 and t["override"]["reason"] == "Client quote"
    assert m.audit[-1]["action"] == "override"


def test_incremental_recalculation_runs_only_dependents():
    m = _model("Child.a [AUD] = hours * P.rate\nChild.b [bcm] = volume * 2\nParent.t [AUD] = sum(Child.a by parent)")
    m.set_input("Child", "c1", "hours", 10, author="estimator")
    assert m.calculate() == 2  # a and t, not b
    assert m.value("Parent", "t", "A") == 1300


def test_trace_follows_references():
    m = _model("Child.share [] = volume / parent.cap")
    t = m.trace("Child", "share", "c2")
    assert t["rule"].endswith("volume / parent.cap")
    keys = {(i["entity"], i["field"], i.get("key")) for i in t["inputs"]}
    assert ("Child", "volume", "c2") in keys and ("Parent", "cap", "A") in keys
    assert m.used_by("Child", "volume") == ["Child.share"]


def test_annuity_payment_recovers_residual():
    # C1: the residual reduces the recovery (Excel -PMT(r, n, pv, -fv)), it is not added as debt.
    from estimator.engine import Model
    s = Schema()
    s.entity("E").input("pv", "AUD").input("fv", "AUD")
    c = Compiler(s)
    c.add_text("E.pay [AUD] = annuity_payment(0.08 / 12, 60, pv, fv)")
    c.compile()
    m = Model(s, c)
    m.load("E", [{"key": "x", "pv": 5_000_000, "fv": 1_000_000}])
    m.calculate()
    r, n = 0.08 / 12, 60
    g = (1 + r) ** n
    assert m.value("E", "pay", "x") == pytest.approx((5_000_000 * g - 1_000_000) * r / (g - 1))
    assert m.value("E", "pay", "x") == pytest.approx(87_773, rel=1e-4)
    assert not math.isnan(m.value("E", "pay", "x"))


def test_percentages_are_plain_numbers_inside_functions():
    from estimator.engine import Model
    s = Schema()
    s.entity("E").input("rate", "%").input("pv", "AUD").input("flag", "%")
    c = Compiler(s)
    c.add_text("E.pay [AUD] = annuity_payment(rate / 12, 60, pv, 0 [AUD])\n"
               "E.pick [AUD] = if(flag, pv, 0 [AUD])\nE.grow [] = (1 + rate) ^ 2")
    c.compile()
    m = Model(s, c)
    m.load("E", [{"key": "x", "rate": 6, "pv": 1_000_000, "flag": 0}])
    r = 0.06 / 12
    assert m.value("E", "pay", "x") == pytest.approx(1_000_000 * r / (1 - (1 + r) ** -60))
    assert m.value("E", "pick", "x") == 0
    assert m.value("E", "grow", "x") == pytest.approx(1.06 ** 2)


def test_trace_through_aggregates_does_not_fail():
    from tests.fixtures import load_sample
    m = load_sample()
    for e, f in [("Totals", "total_cost"), ("Period", "total_cost"), ("Fleet", "cost")]:
        node = m.trace(e, f, depth=3)
        assert node["inputs"]


def test_remaining_max_looks_ahead_within_each_group():
    from estimator.engine import Model
    s, c = compile_text("Child.ahead [bcm] = remaining_max(volume, parent)\nChild.behind [bcm] = running_max(volume, parent)")
    m = Model(s, c)
    m.load("P", [{"rate": 1}])
    m.load("Parent", [{"key": "A", "cap": 1}, {"key": "B", "cap": 1}])
    vols = [("a1", "A", 1), ("a2", "A", 3), ("a3", "A", 0), ("a4", "A", 2), ("a5", "A", 0), ("b1", "B", 5), ("b2", "B", 1)]
    m.load("Child", [{"key": k, "parent": p, "volume": v, "mass": 0, "hours": 0} for k, p, v in vols])
    assert [m.value("Child", "ahead", k) for k, _, _ in vols] == [3, 3, 2, 2, 0, 5, 1]
    assert [m.value("Child", "behind", k) for k, _, _ in vols] == [1, 3, 3, 3, 3, 5, 5]

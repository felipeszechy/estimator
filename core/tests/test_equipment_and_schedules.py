"""Equipment schedule, utilisation, ancillaries, drill string, pre-split, miscellaneous work,
dayworks and the format 3 upgrade. All data is synthetic."""

import copy
from itertools import pairwise

import pytest

from estimator.domain.project import build_model, load_project
from estimator.migrations import upgrade_data
from estimator.pricing import build_rates
from estimator.sample import sample_project
from estimator.store import Project, ProjectError


@pytest.fixture(scope="module")
def doc():
    return sample_project()


@pytest.fixture(scope="module")
def m(doc):
    return load_project(build_model(), doc["data"])


def periods(m):
    t = m.tables["Period"]
    return sorted(t.keys, key=lambda k: m.value("Period", "number", k))


def test_utilisation_from_availability_and_shift_losses(m, doc):
    p = doc["data"]["OperatingParameters"][0]
    weekly = p["hours_per_shift"] * p["shifts_per_day"] * 7 * 60
    lost = sum(r["minutes"] * (1 if r["basis"] == "Per Week" else p["shifts_per_day"] * 7)
               for r in doc["data"]["ShiftLoss"])
    expected = (weekly * p["base_availability"] / 100 - lost) / weekly
    assert m.value("OperatingParameters", "utilisation") == pytest.approx(expected * 100)


def test_units_on_site_never_fall_until_the_end_and_all_leave_at_the_end(m):
    keys = periods(m)
    units = [m.value("EquipmentPeriod", "units_on_site", f"EX250|{k}") for k in keys]
    assert all(b >= a for a, b in pairwise(units))
    mob = sum(m.value("EquipmentPeriod", "mobilisations", f"EX250|{k}") for k in keys)
    demob = sum(m.value("EquipmentPeriod", "demobilisations", f"EX250|{k}") for k in keys)
    assert mob == demob == max(units)
    assert m.value("EquipmentModel", "peak_units", "EX250") == max(units)


def test_units_needed_cover_the_operating_hours(m):
    for k in periods(m):
        hours = m.value("EquipmentPeriod", "operating_hours", f"RT136|{k}")
        cap = m.value("EquipmentModel", "monthly_hours", "RT136") * m.value("Period", "months", k)
        assert m.value("EquipmentPeriod", "units_needed", f"RT136|{k}") * cap >= hours - 1e-6


def test_equipment_hours_add_up_from_every_kind_of_work(m):
    loader = m.value("Fleet", "loader_hours", "F1")
    total = sum(m.value("EquipmentPeriod", "production_hours", f"EX250|{k}") for k in periods(m))
    assert total == pytest.approx(loader)
    dozer_ancillary = sum(m.value("EquipmentPeriod", "ancillary_hours", f"DZ65|{k}") for k in periods(m))
    assert dozer_ancillary == pytest.approx(1.0 * loader + 0.5 * m.value("Fleet", "loader_hours", "F2"))
    assert sum(m.value("EquipmentPeriod", "misc_hours", f"DZ65|{k}") for k in periods(m)) > 0


def test_ancillary_cost_is_charged_on_loader_hours(m):
    rate = m.value("Fleet", "ancillary_rate", "F1")
    expected = sum(u * m.value("EquipmentModel", "operating_rate", e)
                   for e, u in (("DZ65", 1.0), ("GR16", 0.5), ("WC50", 0.5)))
    assert rate == pytest.approx(expected)


def test_operators_follow_equipment_hours(m):
    keys = periods(m)
    hours = sum(m.value("EquipmentPeriod", "operator_hours", f"{e}|{k}")
                for e in ("RT136", "RT90", "WC50") for k in keys)
    assert sum(m.value("LabourPeriod", "equipment_hours", f"TRO|{k}") for k in keys) == pytest.approx(hours)
    k = keys[10]
    exact = m.value("LabourPeriod", "equipment_headcount_exact", f"TRO|{k}")
    assert m.value("LabourPeriod", "equipment_headcount", f"TRO|{k}") == pytest.approx(-(-exact // 1))


def test_wear_depends_on_weathering(m):
    rows = m.tables["Block"].keys
    ox = next(k for k in rows if k.endswith("OXW"))
    fr = next(k for k in rows if k.endswith("FRW"))
    assert m.value("Block", "truck_wear_rate", ox) == 24
    assert m.value("Block", "truck_wear_rate", fr) == 40


def test_drill_string_cost_and_redrill(m, doc):
    comps = doc["data"]["DrillStringComponent"]
    for w in ("oxide", "transitional", "fresh"):
        assert m.value("DrillString", f"cost_{w}", "DS165") == pytest.approx(
            sum(c["unit_cost"] / c[f"life_{w}"] for c in comps))
    assert m.value("BlastPattern", "string_cost_per_metre", "BP-OX") == pytest.approx(m.value("DrillString", "cost_oxide", "DS165"))
    assert m.value("BlastPattern", "string_cost_per_metre", "BP-FR") == pytest.approx(m.value("DrillString", "cost_fresh", "DS165"))
    no = m.value("BlastPattern", "drill_yield", "BP-TR")
    fr = m.value("BlastPattern", "drill_yield", "BP-FR")
    assert fr == pytest.approx(4.4 * 5.1 * 10 / ((10 + 1.1) * 1.03))
    assert no > fr


def test_presplit_only_where_a_wall_area_is_given(m):
    rows = m.tables["Block"].keys
    with_ps = [k for k in rows if m.tables["Block"].ref_keys["presplit_design"][m.tables["Block"].index[k]]]
    without = next(k for k in rows if k not in with_ps)
    assert with_ps
    assert m.value("Block", "presplit_cost", with_ps[0]) == pytest.approx(
        1_800 * m.value("PreSplitDesign", "cost_per_square_metre", "PS-102"))
    assert m.value("Block", "presplit_cost", without) == 0
    # inclined holes are longer: 10.5 m of wall at 75 degrees
    import math
    assert m.value("PreSplitDesign", "hole_length", "PS-102") == pytest.approx(10.5 / math.sin(math.radians(75)))


def test_presplit_charging_labour_per_hole_adds_to_the_wall_cost(doc):
    base = load_project(build_model(), doc["data"])
    d = copy.deepcopy(doc["data"])
    ps = next(r for r in d["PreSplitDesign"] if r["key"] == "PS-102")
    ps["charging_labour_per_hole"] = 30.0
    m2 = load_project(build_model(), d)
    holes = m2.value("PreSplitDesign", "holes_per_square_metre", "PS-102")
    assert m2.value("PreSplitDesign", "cost_per_square_metre", "PS-102") == pytest.approx(
        base.value("PreSplitDesign", "cost_per_square_metre", "PS-102") + 30.0 * holes)


def test_miscellaneous_work_is_priced_and_recovered(m, doc):
    clearing = m.value("MiscActivity", "cost", "M-CLR")
    rate = m.value("EquipmentModel", "operating_rate", "DZ65")
    assert clearing == pytest.approx(36 / 0.21 * 1 * rate + 36 * 350)
    lines, coverage = build_rates(m, doc["sor"])
    e11 = next(x for x in lines if x.code == "E1.1")
    assert e11.quantity == pytest.approx(36)
    assert e11.cost == pytest.approx(clearing)
    for source, c in coverage.items():
        assert c["unrecovered"] == pytest.approx(0, abs=1e-6), source
        assert c["recovered_twice"] == 0, source


def test_period_costs_add_up_to_the_project_total(m):
    total = sum(m.value("Period", "total_cost", k) for k in periods(m))
    assert total == pytest.approx(m.value("Totals", "total_cost"))
    fuel = [m.value("Period", "cumulative_fuel_litres", k) for k in periods(m)]
    assert fuel[-1] == pytest.approx(m.value("Totals", "fuel_litres"))


def test_dayworks_rates(m):
    sell = m.value("MarkupSet", "sell_factor")
    assert m.value("DayworksItem", "dayworks_rate", "DW-EX250") == pytest.approx(
        m.value("EquipmentModel", "full_rate", "EX250") * sell)
    assert m.value("DayworksItem", "standby_rate", "DW-EX250") < m.value("DayworksItem", "dayworks_rate", "DW-EX250")
    assert m.value("DayworksItem", "dayworks_rate", "DW-FIT") == pytest.approx(m.value("Labour", "hourly_sell_rate", "FIT"))


def test_whole_model_is_current(m):
    assert m.verify_against_full_recalculation() == []


def test_format_2_equipment_is_upgraded_without_changing_cost(doc):
    data = copy.deepcopy(doc["data"])
    for r in data["EquipmentModel"]:
        r["maintenance_rate"] = r.pop("minors_rate") + r.pop("majors_rate") + r.pop("oil_and_lubricants_rate")
        r["tyre_rate"] = r.pop("wear_transitional")
        r.pop("wear_oxide")
        r.pop("wear_fresh")
    up = upgrade_data(data)
    ex = next(r for r in up["EquipmentModel"] if r["key"] == "EX250")
    assert ex["minors_rate"] == 58 + 72 + 21 and ex["majors_rate"] == 0
    assert ex["wear_oxide"] == ex["wear_fresh"] == 14
    assert "maintenance_rate" not in ex and "tyre_rate" not in ex
    assert upgrade_data(up) is up


def test_reference_edits_recalculate_and_are_checked(tmp_path, doc):
    p = Project.create(tmp_path / "t.estimator", copy.deepcopy(doc), author="t")
    try:
        before = p.model.value("Fleet", "loader_hours", "F2")
        block = next(b["key"] for b in p.data()["Block"] if b["fleet"] == "F1")
        p.set_value("Block", block, "fleet", "F2", "Move block to fleet 2")
        assert p.model.value("Fleet", "loader_hours", "F2") > before
        assert p.model.verify_against_full_recalculation() == []
        with pytest.raises(ProjectError):
            p.set_value("Block", block, "fleet", "F9")
        with pytest.raises(ProjectError):
            p.set_value("BlockQuantity", p.data()["BlockQuantity"][0]["key"], "fleet_period", "x")
    finally:
        p.close()


def test_schedules_read_the_model(m):
    from estimator.schedules import SCHEDULES, build_schedule, schedules_workbook
    eq = build_schedule(m, "equipment", "units_on_site")
    ex = next(r for r in eq["rows"] if r["key"] == "EX250")
    assert ex["total"] == m.value("EquipmentModel", "peak_units", "EX250")
    assert eq["grand_total"] == pytest.approx(m.value("Totals", "peak_equipment_units"))
    fuel = build_schedule(m, "diesel")
    assert fuel["grand_total"] == pytest.approx(m.value("Totals", "fuel_litres"))
    man = build_schedule(m, "manning", "cost")
    assert man["grand_total"] == pytest.approx(m.value("Totals", "manning_cost"))
    assert [p["number"] for p in eq["periods"]] == sorted(p["number"] for p in eq["periods"])
    for name in SCHEDULES:
        assert build_schedule(m, name)["rows"]
    assert schedules_workbook(m, "Test")[:2] == b"PK"


def test_haulage_simulation_import(m, doc):
    from estimator import haulage
    blocks = doc["data"]["Block"]
    classes = {r["key"]: r["material_class"] for r in doc["data"]["MaterialType"]}
    b = blocks[0]  # North, Stage 1, bench 480, waste
    table = [
        [None, None, None, None, "DataField", "Mining_volume", "HaulageResult.Times.LoadedTravel",
         "HaulageResult.Times.UnloadedTravel", "HaulageResult.Distances.LoadedTravel"],
        ["SourceParcel", "Source.Mine", "Source.Stage", "Source.Bench"],
        ["WASTE", "North", "Stg1", 480.0, "x", 1000, 6.0, 4.0, 2000],
        ["WASTE", "North", "Stg1", 480.0, "x", 3000, 10.0, 8.0, 4000],
        ["WASTE", "Nowhere", "Stg9", 100.0, "x", 10, 1, 1, 100],
    ]
    plan = haulage.match(haulage.parse(table), blocks, classes)
    assert plan.distance_unit == "m"
    assert plan.unmatched and "Nowhere" in plan.unmatched[0]
    hits = list(plan.updates)
    assert b["key"] in hits and all(k.startswith("N1-480-") and k.endswith("W") for k in hits)
    up = plan.updates[b["key"]]
    assert up["loaded_travel_time"] == pytest.approx(9.0)
    assert up["unloaded_travel_time"] == pytest.approx(7.0)
    assert up["loaded_haul_distance"] == pytest.approx(3.5)
    rows, changes = haulage.apply(blocks, plan)
    assert len(rows) == len(blocks) and changes
    with pytest.raises(ValueError):
        haulage.parse([["Pit", "Volume"], ["North", 1]])


def test_margin_on_cost_or_on_sell(doc):
    data = copy.deepcopy(doc["data"])
    m1 = load_project(build_model(), data)
    mk = data["MarkupSet"][0]
    base = (1 + mk["overhead"] / 100) * (1 + mk["insurance"] / 100) * (1 + mk["contingency"] / 100)
    assert m1.value("MarkupSet", "sell_factor") == pytest.approx(base * (1 + mk["margin"] / 100))
    data["MarkupSet"][0]["margin_basis"] = "On Sell"
    m2 = load_project(build_model(), data)
    assert m2.value("MarkupSet", "sell_factor") == pytest.approx(base / (1 - mk["margin"] / 100))


def test_ownership_uses_the_effective_monthly_interest_rate(m, doc):
    eq = next(r for r in doc["data"]["EquipmentModel"] if r["key"] == "EX250")
    rate = (1 + doc["data"]["OperatingParameters"][0]["interest_rate"] / 100) ** (1 / 12) - 1
    n, cap, res = eq["depreciation_months"], eq["capital_cost"], eq["residual_value"]
    g = (1 + rate) ** n
    payment = (cap - res / g) * rate / (1 - 1 / g)
    assert m.value("EquipmentModel", "ownership_rate", "EX250") == pytest.approx(payment / eq["hours_per_month"])


def test_format_3_keeps_its_margin_and_drill_string_costs():
    data = {"MarkupSet": [{"margin": 8}],
            "DrillStringComponent": [{"key": "A", "drill_string": "S", "unit_cost": 100, "life": 50}]}
    up = upgrade_data(data, 3)
    assert up["MarkupSet"][0]["margin_basis"] == "On Sell"
    assert up["DrillStringComponent"][0]["life_fresh"] == 50 and "life" not in up["DrillStringComponent"][0]
    assert upgrade_data({"MarkupSet": [{"margin": 8}]}, 4) == {"MarkupSet": [{"margin": 8}]}


def test_format_3_miscellaneous_teams_keep_their_hours():
    data = {"MiscActivity": [{"key": "A"}],
            "MiscActivityEquipment": [{"key": "A1", "activity": "A", "productivity": 4.0},
                                      {"key": "A2", "activity": "A", "productivity": 0.5}]}
    up = upgrade_data(data, 3)
    assert up["MiscActivity"][0]["productivity"] == 1.0
    assert [r["units"] for r in up["MiscActivityEquipment"]] == [0.25, 2.0]


def test_truck_rounding_threshold(doc):
    d = copy.deepcopy(doc["data"])
    for f in d["Fleet"]:
        f["round_trucks"], f["truck_rounding_threshold"], f["max_trucks"], f["min_trucks"] = 1, 0.3, 50, 0
    m = load_project(build_model(), d)
    keys = m.tables["Block"].keys
    req = [m.value("Block", "trucks_required", k) for k in keys]
    got = [m.value("Block", "trucks_assigned", k) for k in keys]
    for r, g in zip(req, got, strict=True):
        frac = r - int(r)
        assert g == (int(r) + 1 if frac > 0.3 else int(r))
    # Without a threshold every fraction adds a truck.
    for f in d["Fleet"]:
        f["truck_rounding_threshold"] = 0
    m = load_project(build_model(), d)
    import math
    assert all(m.value("Block", "trucks_assigned", k) == math.ceil(m.value("Block", "trucks_required", k)) for k in keys)


def test_logic_review_fixes(doc):
    d = copy.deepcopy(doc["data"])
    # Support units are on site whatever hours each works.
    d["SupportEquipment"][0]["hours_per_month"] = 50
    m = load_project(build_model(), d)
    s = d["SupportEquipment"][0]
    eq = s["equipment"]
    active = [k for k in m.tables["SupportEquipmentPeriod"].keys if k.startswith(s["key"] + "|")
              and m.value("SupportEquipmentPeriod", "units", k) > 0]
    period = active[0].split("|")[1]
    assert m.value("EquipmentPeriod", "units_on_site", f"{eq}|{period}") >= s["units"]
    # Capital is spent once per machine, however often it is mobilised.
    keys = sorted([k for k in m.tables["EquipmentPeriod"].keys if k.startswith(eq + "|")],
                  key=lambda k: m.value("Period", "number", k.split("|")[1]))
    capex = sum(m.value("EquipmentPeriod", "capital_expenditure", k) for k in keys)
    peak = max(m.value("EquipmentPeriod", "units_on_site", k) for k in keys)
    assert capex == pytest.approx(peak * m.value("EquipmentModel", "capital_cost", eq))
    # Residential people do not travel.
    lab = d["Labour"][0]
    lab["fifo"] = "No"
    m = load_project(build_model(), d)
    assert m.value("Labour", "trips_per_month", lab["key"]) == 0


def test_availability_by_equipment_model(doc):
    d = copy.deepcopy(doc["data"])
    for r in d["EquipmentModel"]:
        if r["key"] == "EX250":
            r["mechanical_availability"] = 80
            r.pop("operator_factor", None)
            r.pop("hours_per_month", None)
        if r["key"] == "EX120":
            r.pop("mechanical_availability", None)
    m = load_project(build_model(), d)
    base = m.value("OperatingParameters", "utilisation")
    own = m.value("EquipmentModel", "utilisation", "EX250")
    assert m.value("EquipmentModel", "utilisation", "EX120") == pytest.approx(base)
    assert own < base
    assert m.value("EquipmentModel", "operator_labour_factor", "EX250") == pytest.approx(100 / own)
    assert m.value("EquipmentModel", "monthly_hours", "EX250") == pytest.approx(
        m.value("OperatingParameters", "scheduled_month_hours") * own / 100)

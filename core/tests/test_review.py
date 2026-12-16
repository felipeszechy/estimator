from estimator.review import override_impact, waterfall
from estimator.sample import sample_project
from estimator.store import Project


def test_waterfall_walks_from_one_version_to_the_next(tmp_path):
    p = Project.create(tmp_path / "w.estimator", sample_project(), author="tester")
    a = p.document()
    blk = p.model.tables["Block"].keys[0]
    p.set_value("OperatingParameters", "OperatingParameters", "diesel_price", 1.9, "fuel")
    p.set_value("Block", blk, "loaded_travel_time", 9.0, "haul")
    p.set_value("Block", blk, "fleet", next(f for f in p.model.tables["Fleet"].keys
                                            if f != p.model.tables["Block"].ref_keys["fleet"][0]), "fleet")
    src = dict(p.data()["Block"][1])
    p.add_row("Block", {**src, "key": "NEW"}, "t")
    p.add_row("BlockQuantity", {"key": "NEW|1", "block": "NEW", "period": p.data()["Period"][3]["key"], "volume": 5000}, "t")
    b = p.document()
    w = waterfall(a, b)
    labels = [s["label"] for s in w["steps"]]
    assert any("Diesel" in x for x in labels) and any("Loaded Travel Time" in x for x in labels)
    assert any("rows" in x for x in labels)
    walked = w["start"]["total_cost"] + sum(s["total_cost_change"] for s in w["steps"])
    assert abs(walked - w["end"]["total_cost"]) < 1e-6 * w["end"]["total_cost"]
    assert abs(w["end"]["total_cost"] - p.model.value("Totals", "total_cost")) < 1
    pit = next(x for x in w["levels"] if x["name"] == "pit")
    assert sum(r["after"] for r in pit["rows"]) > 0
    p.close()


def test_override_impact_shows_typed_against_calculated(tmp_path):
    p = Project.create(tmp_path / "o.estimator", sample_project(), author="tester")
    blk = p.model.tables["Block"].keys[0]
    calc = float(p.model.value("Block", "trucks_assigned", blk))
    p.set_override("Block", blk, "trucks_assigned", calc + 3, "client limit")
    before = float(p.model.value("Totals", "total_cost"))
    r = override_impact(p.model, p.overrides())
    o = next(x for x in r["overrides"] if x["key"] == blk and x["field"] == "trucks_assigned")
    assert o["typed"] == calc + 3 and abs(o["calculated"] - calc) < 1e-9
    assert o["total_cost_impact"] != 0
    assert abs(float(p.model.value("Totals", "total_cost")) - before) < 1e-6   # the project is untouched
    p.close()

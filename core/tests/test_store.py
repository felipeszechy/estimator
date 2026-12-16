import sqlite3

import pytest

from estimator.compare import compare
from estimator.sample import sample_project
from estimator.store import LockedError, Project, ProjectError, content_hash


@pytest.fixture
def project(tmp_path):
    p = Project.create(tmp_path / "granite.estimator", sample_project(), author="tester")
    yield p
    p.close()


def test_create_and_reopen_gives_same_results(project, tmp_path):
    total = project.model.value("Totals", "total_cost")
    path = project.path
    project.close()
    with Project.open(path, author="tester") as again:
        assert again.model.value("Totals", "total_cost") == pytest.approx(total)
        assert again.meta["name"] == "Granite Ridge Tender"


def test_change_is_saved_audited_and_current(project):
    before = project.model.value("Totals", "total_cost")
    project.set_value("OperatingParameters", "OperatingParameters", "diesel_price", 1.80, "Supplier quote")
    after = project.model.value("Totals", "total_cost")
    assert after > before
    assert project.model.is_current
    last = project.audit(limit=1)[0]
    assert last["action"] == "input" and last["field"] == "diesel_price" and last["reason"] == "Supplier quote"
    project.close()
    with Project.open(project.path, author="tester") as again:
        assert again.model.value("Totals", "total_cost") == pytest.approx(after)


def test_structural_change_rebuilds_and_stays_current(project):
    before = project.model.value("Totals", "manning_cost")
    pos = next(r for r in project.data()["Labour"] if r.get("headcount"))
    project.set_value("Labour", pos["key"], "end_period", pos["start_period"], "Shorter stay")
    assert project.model.value("Totals", "manning_cost") < before
    assert project.model.verify_against_full_recalculation() == []


def test_add_and_delete_rows(project):
    n = project.model.tables["IndirectItem"].n
    project.add_row("IndirectItem", {"key": "I-NEW", "description": "Security", "department": "Management",
                                     "scope": "Fixed Monthly", "monthly_cost": 10_000, "start_period": 1,
                                     "end_period": 2}, "New scope")
    assert project.model.tables["IndirectItem"].n == n + 1
    with pytest.raises(ProjectError):
        project.delete_row("IndirectItem", "I-NEW", "")
    project.delete_row("IndirectItem", "I-NEW", "Removed from scope")
    assert project.model.tables["IndirectItem"].n == n


def test_cannot_delete_a_row_in_use(project):
    fleet = project.data()["Fleet"][0]["key"]
    with pytest.raises(ProjectError, match="still used"):
        project.delete_row("Fleet", fleet, "Try")


def test_delete_several_rows_in_one_step(project):
    keys = [r["key"] for r in project.data()["IndirectItem"]][:2]
    order = [r["key"] for r in project.data()["IndirectItem"]]
    before = project.model.value("Totals", "indirect_cost")
    assert project.delete_rows("IndirectItem", keys, "Out of scope") == 2
    assert project.model.tables["IndirectItem"].n == len(order) - 2
    assert project.undo_state()["undo"] == "Delete 2 rows of IndirectItem"
    project.undo()  # one Ctrl+Z puts every row back, in its place
    assert [r["key"] for r in project.data()["IndirectItem"]] == order
    assert project.model.value("Totals", "indirect_cost") == pytest.approx(before)


def test_delete_several_rows_refuses_all_if_one_is_in_use(project):
    fleets = [r["key"] for r in project.data()["Fleet"]]
    with pytest.raises(ProjectError, match="Nothing was deleted"):
        project.delete_rows("Fleet", fleets, "Try")
    assert project.model.tables["Fleet"].n == len(fleets)


def test_pasted_numbers_recalculate_like_a_full_rebuild(project):
    blocks = [r["key"] for r in project.data()["Block"]][:4]
    before = project.model.value("Totals", "total_cost")
    n = project.set_values([("Block", k, "loaded_travel_time", "9,5") for k in blocks], "Paste")
    assert n == 4 and project.model.value("Totals", "total_cost") > before
    assert project.model.verify_against_full_recalculation() == []
    project.undo()
    assert project.model.value("Totals", "total_cost") == pytest.approx(before)


def test_undo_of_a_new_setting_is_audited(project):
    project.set_meta("reviewer", "J. Smith", "Reviewer named")
    project.undo()
    assert "reviewer" not in project.meta
    last = project.audit(limit=1)[0]
    assert last["action"] == "project_setting" and last["field"] == "reviewer" and last["reason"].startswith("Undo")


def test_calculated_fields_need_an_override(project):
    with pytest.raises(ProjectError, match="override"):
        project.set_value("Totals", "Totals", "total_cost", 1)
    block = project.data()["Block"][0]["key"]
    project.set_override("Block", block, "trucks_assigned", 3, "Client fleet cap")
    project.close()
    with Project.open(project.path, author="tester") as again:
        assert again.model.value("Block", "trucks_assigned", block) == 3
        assert again.overrides()[0]["reason"] == "Client fleet cap"


def test_audit_trail_cannot_be_changed(project):
    with pytest.raises(sqlite3.DatabaseError, match="audit trail"):
        project.db.execute("DELETE FROM audit")
    with pytest.raises(sqlite3.DatabaseError, match="audit trail"):
        project.db.execute("UPDATE audit SET author = 'someone else'")


def test_versions_issue_and_freeze(project):
    v1 = project.save_version("Tender draft")
    assert v1["status"] == "Draft" and len(v1["content_hash"]) == 64
    project.set_version_status(1, "In Review")
    v = project.set_version_status(1, "Issued", "Submitted")
    assert v["status"] == "Issued" and v["issued_by"] == "tester"
    with pytest.raises(ProjectError):
        project.set_version_status(1, "Draft")
    with pytest.raises(sqlite3.DatabaseError):
        project.db.execute("UPDATE version SET label = 'x' WHERE number = 1")
    with pytest.raises(sqlite3.DatabaseError):
        project.db.execute("DELETE FROM version")
    assert content_hash(project.version_document(1)) == v1["content_hash"]


def test_a_version_with_blocking_failures_cannot_be_issued(project):
    block = project.data()["Block"][0]["key"]
    project.set_value("Block", block, "fleet", "", "Test: block without a fleet")
    project.save_version("Broken")
    with pytest.raises(ProjectError, match="Cannot issue"):
        project.set_version_status(1, "Issued")


def test_compare_versions(project):
    project.save_version("Base")
    project.set_value("MarkupSet", "MarkupSet", "margin", 10.0, "Commercial review")
    project.save_version("Higher margin")
    c = compare(project.version_document(1), project.version_results(1),
                project.version_document(2), project.version_results(2))
    assert c["input_changes"] == 1 and c["inputs"][0]["field"] == "margin"
    sell = next(r for r in c["totals"] if r["field"] == "sell_value")
    cost = next(r for r in c["totals"] if r["field"] == "total_cost")
    assert sell["difference"] > 0 and cost["difference"] == pytest.approx(0)
    assert all(r["sell_rate"]["difference"] > 0 for r in c["rates"])


def test_restore_version_keeps_current_work(project):
    project.save_version("Base")
    base = project.model.value("Totals", "sell_value")
    project.set_value("MarkupSet", "MarkupSet", "margin", 12.0, "Try")
    project.restore_version(1, "Go back")
    assert project.model.value("Totals", "sell_value") == pytest.approx(base)
    assert [v["label"] for v in project.versions()] == ["Base", "Before restoring version 1"]


def test_lock_blocks_a_second_user(project):
    with pytest.raises(LockedError):
        Project.open(project.path, author="someone else")
    with Project.open(project.path, author="someone else", read_only=True) as ro:
        assert ro.model.value("Totals", "total_cost") > 0
        with pytest.raises(ProjectError, match="read-only"):
            ro.set_value("MarkupSet", "MarkupSet", "margin", 1)


def test_lock_blocks_a_second_window_of_the_same_user(project):
    """Another Estimator process on this computer, for the same user, must not write alongside the first."""
    import json
    import subprocess
    import sys
    lock = project.path.with_name(project.path.name + ".lock")
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        holder = json.loads(lock.read_text(encoding="utf-8"))
        lock.write_text(json.dumps({**holder, "pid": other.pid}), encoding="utf-8")
        with pytest.raises(LockedError):
            Project.open(project.path, author=holder["user"])
        # Closing the project here leaves the other process's lock in place.
        project.close()
        assert json.loads(lock.read_text(encoding="utf-8"))["pid"] == other.pid
    finally:
        other.kill()
        other.wait()


def test_newer_file_format_is_refused(project):
    project.db.execute("UPDATE meta SET value = '99' WHERE name = 'schema_version'")
    project.close()
    with pytest.raises(ProjectError, match="newer Estimator"):
        Project.open(project.path, author="tester")


def test_stale_lock_from_a_closed_process_is_taken_over(project, tmp_path):
    import json
    import socket
    lock = project.path.with_name(project.path.name + ".lock")
    lock.write_text(json.dumps({"user": "someone else", "host": socket.gethostname(), "pid": 2 ** 22 + 12345,
                                "at": "2099-01-01T00:00:00+00:00"}))
    with Project.open(project.path, author="tester2") as again:
        assert again.model.is_current


def test_demonstration_project(tmp_path):
    from estimator.checks import can_issue, run_checks
    from estimator.demo import create_demo
    path = create_demo(tmp_path / "demo.estimator")
    with Project.open(path, read_only=True) as p:
        assert [v["status"] for v in p.versions()] == ["Issued", "In Review"]
        assert p.model.tables["Fleet"].n == 3 and len(p.overrides()) == 2
        assert can_issue(run_checks(p.model, p.sor()))


def test_numbers_in_either_convention():
    from estimator.store import parse_number
    assert parse_number("7,25") == 7.25
    assert parse_number("7.25") == 7.25
    assert parse_number("1.234,5") == 1234.5
    assert parse_number("1,234.5") == 1234.5
    assert parse_number("1,234,567") == 1234567
    assert parse_number(" 12 ") == 12
    with pytest.raises(ValueError):
        parse_number("abc")


def _same_as_reloaded(p):
    """The model patched in place gives what a model rebuilt from the file gives."""
    import numpy as np
    patched = p.model
    patched.calculate()
    p._reload()
    fresh = p.model
    fresh.calculate()
    for ent in ("BlockQuantity", "Block", "BlockFleet", "Period", "FleetPeriod", "Totals"):
        a, b = patched.tables[ent], fresh.tables[ent]
        assert a.keys == b.keys, ent
        order = [a.index[k] for k in b.keys]
        for f, spec in patched.schema[ent].fields.items():
            if spec.kind in ("input", "calc"):
                assert np.allclose(a.numbers[f][order], b.numbers[f], equal_nan=True, rtol=1e-9), f"{ent}.{f}"
            elif spec.kind == "ref":
                assert [a.ref_keys[f][i] for i in order] == b.ref_keys[f], f"{ent}.{f}"


def test_schedule_changes_patch_the_model_in_place(project):
    m = project.model
    bq = m.tables["BlockQuantity"]
    b0, p0 = bq.ref_keys["block"][0], bq.ref_keys["period"][0]
    blocks = m.tables["Block"].keys
    periods = m.tables["Period"].keys
    # A block and period with nothing scheduled yet.
    have = set(zip(bq.ref_keys["block"], bq.ref_keys["period"], strict=True))
    nb, np_ = next((b, q) for b in blocks for q in periods if (b, q) not in have)
    before = project.model.value("Totals", "sell_value")
    r = project.set_schedule([(b0, p0, 1234.5), (nb, np_, 777.0)], "test")
    assert r == {"added": 1, "changed": 1, "removed": 0}
    _same_as_reloaded(project)
    project.set_schedule([(nb, np_, 0)], "take it out")
    _same_as_reloaded(project)
    # Undo puts the row back, undo again puts both cells as they were.
    project.undo()
    _same_as_reloaded(project)
    project.undo()
    _same_as_reloaded(project)
    assert abs(project.model.value("Totals", "sell_value") - before) < 1e-6 * abs(before)
    project.redo()
    _same_as_reloaded(project)


def test_text_and_reference_changes_patch_the_model_in_place(project):
    m = project.model
    blocks = m.tables["Block"]
    fleets = m.tables["Fleet"].keys
    patterns = m.tables["BlastPattern"].keys
    key = blocks.keys[0]
    i = blocks.index[key]
    other = next(f for f in fleets if f != blocks.ref_keys["fleet"][i])
    # An override on a load and haul figure of the block follows it to the new fleet.
    home = next((f for (e, f), r in m.compiler.rules.items()
                 if e == "Block" and r.rule.text.split("=", 1)[-1].strip() == f"home.{f}"), None)
    if home:
        project.set_override("Block", key, home, 12.5, "test")
    project.set_value("Block", key, "fleet", other)
    _same_as_reloaded(project)
    if len(patterns) > 1:
        cur = blocks.ref_keys["blast_pattern"][blocks.index[key]]
        project.set_value("Block", key, "blast_pattern", next(p for p in patterns if p != cur))
        _same_as_reloaded(project)
    project.undo()
    _same_as_reloaded(project)
    project.undo()
    _same_as_reloaded(project)


def test_rows_added_and_deleted_patch_the_model_in_place(project):
    data = project.data()
    src = dict(data["Block"][0])
    # A new block, and its lines of Block by Fleet, at the end.
    project.add_row("Block", {**src, "key": "NEW-1"}, "test")
    _same_as_reloaded(project)
    project.add_row("Block", {**src, "key": "NEW-2"}, "test")
    project.add_row("BlockQuantity", {"key": "NEW-1|q", "block": "NEW-1", "period": data["Period"][0]["key"],
                                      "volume": 1000}, "test")
    _same_as_reloaded(project)
    project.delete_row("BlockQuantity", "NEW-1|q", "test")
    project.delete_row("Block", "NEW-1", "test")
    _same_as_reloaded(project)
    # Undo puts the block back where it was, not at the end.
    project.undo()
    _same_as_reloaded(project)
    assert project.model.tables["Block"].keys[-2:] == ["NEW-1", "NEW-2"]
    project.delete_rows("Block", ["NEW-1", "NEW-2"], "test")
    _same_as_reloaded(project)
    project.undo()
    _same_as_reloaded(project)
    project.redo()
    _same_as_reloaded(project)


def test_file_safety_copies_lock_and_revert(tmp_path, monkeypatch):
    from estimator import safety
    from estimator.sample import sample_project
    from estimator.store import Project
    monkeypatch.setenv("ESTIMATOR_BACKUPS", str(tmp_path / "copies"))
    folder = tmp_path / "Dropbox" / "Jobs"
    folder.mkdir(parents=True)
    path = folder / "Job.estimator"
    p = Project.create(path, sample_project(), author="tester")
    p.backups.wait()
    assert len(safety.list_backups(path)) == 1          # a copy when it opens
    info = p.file_safety()
    assert info["sync"] == "Dropbox" and info["conflicts"] == []
    (folder / "Job (Felipe's conflicted copy 2026-12-16).estimator").write_bytes(b"")
    (folder / "Job v2.estimator").write_bytes(b"")
    assert p.file_safety()["conflicts"] == ["Job (Felipe's conflicted copy 2026-12-16).estimator"]
    # Revert one audit line: the value comes back, and a later change blocks reverting the earlier one.
    blk = p.model.tables["Block"].keys[0]
    before = p._row("Block", blk).get("loaded_haul_distance")
    p.set_value("Block", blk, "loaded_haul_distance", 2.5, "t")
    first = p.audit(limit=1)[0]["id"]
    p.revert(first)
    assert p._row("Block", blk).get("loaded_haul_distance") == before
    p.set_value("Block", blk, "loaded_haul_distance", 2.6, "t")
    p.set_value("Block", blk, "loaded_haul_distance", 2.7, "t")
    import pytest

    from estimator.store import ProjectError
    with pytest.raises(ProjectError):
        p.revert(p.audit(limit=2)[1]["id"])
    # Another computer takes the project over: this window turns read-only instead of writing over it.
    import json
    lock = path.with_name(path.name + ".lock")
    lock.write_text(json.dumps({"user": "someone", "host": "OTHER-PC", "pid": 1, "at": "2099-01-01T00:00:00+00:00"}))
    p._lock_seen = 0
    with pytest.raises(ProjectError, match="read-only"):
        p.set_value("Block", blk, "loaded_haul_distance", 2.8, "t")
    assert p.read_only
    lock.unlink()
    p.close()
    safety.take_backup(path)
    assert len(safety.list_backups(path)) >= 2


def test_a_block_blasted_with_several_designs_is_split_by_share(tmp_path):
    from estimator.demo import demo_document
    p = Project.create(tmp_path / "s.estimator", demo_document())
    m = p.model
    blk = m.tables["Block"]
    i = next(j for j in range(blk.n) if m.column("Block", "blasted_volume")[0][j] > 0)
    key = blk.keys[i]
    pats = m.tables["BlastPattern"].keys
    a = blk.ref_keys["blast_pattern"][i]
    b = next(x for x in pats if x != a)
    vol = float(m.column("Block", "volume")[0][i])
    holes_a = float(m.column("Block", "drill_holes")[0][i])
    total0 = float(m.column("Totals", "total_cost")[0][0])
    made = p.split_by_design(key, [(a, 70), (b, 30)])
    m = p.model
    blk = m.tables["Block"]
    j = blk.index[made[0]]
    assert blk.ref_keys["blast_pattern"][j] == b and blk.ref_keys["blast_pattern"][blk.index[key]] == a
    v = m.column("Block", "volume")[0]
    assert abs(v[blk.index[key]] - 0.7 * vol) < 1e-6 * vol and abs(v[j] - 0.3 * vol) < 1e-6 * vol
    assert abs(m.column("Block", "drill_holes")[0][blk.index[key]] - 0.7 * holes_a) < 1e-6 * max(1, holes_a)
    # The model in memory is the one the file gives, and one undo puts everything back.
    _same_as_reloaded(p)
    p.undo()
    assert made[0] not in p.model.tables["Block"].index
    assert abs(float(p.model.column("Totals", "total_cost")[0][0]) - total0) < 1e-6 * total0
    _same_as_reloaded(p)
    p.close()

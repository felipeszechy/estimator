"""Upgrade project data saved by earlier versions of Estimator.

Each format change is one step, applied in order, so a file from any earlier version opens:

  1 -> 2  Labour was two tables: Role (the pay build-up) and StaffPosition (fixed manning that
          pointed at a role). Format 2 has one Labour table, as in the estimating spreadsheets.
  2 -> 3  Equipment maintenance was one rate and tyres another. Format 3 splits maintenance into
          minor repairs, major repairs, attachments and oil, and charges wear parts and tyres by
          weathering. The old maintenance rate becomes the minor repairs rate and the old tyre rate
          applies to every weathering, so the cost of every block is unchanged.
"""

from __future__ import annotations

import copy

RENAMED_ENTITIES = {"StaffPeriod": "LabourPeriod"}
RENAMED_FIELDS = {("Totals", "staff_cost"): "manning_cost", ("Period", "staff_cost"): "manning_cost"}


def _labour_from_role(r: dict) -> dict:
    return {
        "key": r.get("key"), "title": r.get("title", ""), "department": r.get("department", ""),
        "pay_type": "Salary", "fifo": "Yes", "camp": "Yes", "scope": "",
        "roster_on": 14, "roster_off": 7, "shift_hours": 12,
        "annual_leave": 0, "long_service_leave": 0, "sick_leave": 0,
        "base_pay": r.get("annual_salary", 0), "pay_basis": "Yearly",
        "bonus": 0, "superannuation": r.get("on_costs", 0), "training": 0,
        "workers_compensation": 0, "payroll_tax": 0,
        "hourly_allowance": 0, "daily_allowance": 0,
        "monthly_allowance": r.get("travel_and_accommodation", 0), "travel_per_trip": 0,
        "hire_hourly_rate": 0, "hire_share": 0,
    }


def _needs_labour_step(data: dict) -> bool:
    return "Role" in data or "StaffPosition" in data


def _needs_equipment_step(data: dict) -> bool:
    return any("maintenance_rate" in r or "tyre_rate" in r for r in data.get("EquipmentModel", []))


def _equipment_step(out: dict) -> None:
    for r in out.get("EquipmentModel", []):
        if "maintenance_rate" not in r and "tyre_rate" not in r:
            continue
        maintenance, tyres = r.pop("maintenance_rate", None), r.pop("tyre_rate", None)
        r.setdefault("minors_rate", maintenance)
        for f in ("majors_rate", "attachment_rate", "oil_and_lubricants_rate"):
            r.setdefault(f, 0)
        for f in ("wear_oxide", "wear_transitional", "wear_fresh"):
            r.setdefault(f, tyres if tyres is not None else 0)
        r.setdefault("ownership_basis", "Variable")
        r.setdefault("demobilisation", "End of Project")
        r.setdefault("indirect_weathering", "Fresh")


def upgrade_data(data: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Return the data in the current format. Data already current is returned unchanged."""
    if not _needs_labour_step(data) and not _needs_equipment_step(data):
        return data
    out = copy.deepcopy(data)
    if _needs_labour_step(out):
        _labour_step(out)
    if _needs_equipment_step(out):
        _equipment_step(out)
    return out


def _labour_step(out: dict) -> None:
    roles = {r["key"]: r for r in out.pop("Role", [])}
    labour = [_labour_from_role(r) for r in roles.values()]
    taken = set(roles)
    for sp in out.pop("StaffPosition", []):
        base = _labour_from_role(roles.get(sp.get("role"), {}))
        key = sp["key"] if sp["key"] not in taken else f"{sp['key']}-POS"
        taken.add(key)
        base.update(key=key, title=sp.get("description") or base["title"], scope=sp.get("scope", ""),
                    headcount=sp.get("count"), start_period=sp.get("start_period"), end_period=sp.get("end_period"))
        labour.append(base)
    out["Labour"] = labour
    for old, new in RENAMED_ENTITIES.items():
        if old in out:
            out[new] = out.pop(old)


def upgrade_overrides(overrides: list[dict], fields: dict[str, set[str]]) -> list[dict]:
    """Keep overrides whose entity and field still exist (after renames); drop the rest."""
    kept = []
    for o in overrides:
        ent = "Labour" if o["entity"] == "Role" else RENAMED_ENTITIES.get(o["entity"], o["entity"])
        fld = RENAMED_FIELDS.get((ent, o["field"]), o["field"])
        if fld in fields.get(ent, set()):
            kept.append({**o, "entity": ent, "field": fld})
    return kept


def upgrade_document(doc: dict, fields: dict[str, set[str]]) -> dict:
    data = upgrade_data(doc.get("data", {}))
    if data is doc.get("data"):
        return doc
    out = dict(doc)
    out["data"] = data
    out["overrides"] = upgrade_overrides(doc.get("overrides", []), fields)
    for item in out.get("sor", []):
        for c in item.get("cost", []):
            if c.get("source") == "staff":
                c["source"] = "labour"
    return out

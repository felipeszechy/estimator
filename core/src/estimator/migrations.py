"""Upgrade project data saved by earlier versions of Estimator.

Each format change is one step, applied in order, so a file from any earlier version opens:

  1 -> 2  Labour was two tables: Role (the pay build-up) and StaffPosition (fixed manning that
          pointed at a role). Format 2 has one Labour table, as in the estimating spreadsheets.
  2 -> 3  Equipment maintenance was one rate and tyres another. Format 3 splits maintenance into
          minor repairs, major repairs, attachments and oil, and charges wear parts and tyres by
          weathering. The old maintenance rate becomes the minor repairs rate and the old tyre rate
          applies to every weathering, so the cost of every block is unchanged.
  3 -> 4  The margin can be added to cost (as the estimating spreadsheets do) or taken as a share
          of the sell price; earlier files used the share of sell price and keep it. Drill string
          components last a number of metres that depends on the rock: the single life becomes
          the life in every weathering, so drill string costs are unchanged.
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


def _needs_format_4_step(data: dict, version: int | None) -> bool:
    if any("life" in r for r in data.get("DrillStringComponent", [])) or \
            any("productivity" in r for r in data.get("MiscActivityEquipment", [])):
        return True
    return version is not None and version < 4 and \
        any("margin_basis" not in r for r in data.get("MarkupSet", []))


def _format_4_step(out: dict) -> None:
    # Miscellaneous work: each machine had its own productivity; now a team works at the activity's
    # rate. A rate of one with 1/productivity machines gives every machine the same hours as before.
    teams = [r for r in out.get("MiscActivityEquipment", []) if "productivity" in r]
    for r in teams:
        p = r.pop("productivity")
        r.setdefault("units", (1.0 / p) if p else 0.0)
    for a in out.get("MiscActivity", []):
        if teams:
            a.setdefault("productivity", 1.0)
    for r in out.get("MarkupSet", []):
        r.setdefault("margin_basis", "On Sell")
    for r in out.get("DrillStringComponent", []):
        if "life" in r:
            life = r.pop("life")
            for f in ("life_oxide", "life_transitional", "life_fresh"):
                r.setdefault(f, life)


def upgrade_data(data: dict[str, list[dict]], version: int | None = None) -> dict[str, list[dict]]:
    """Return the data in the current format. Data already current is returned unchanged.

    version is the format the data was saved in, when known; without it each step looks for
    the old fields it replaces.
    """
    steps = [(_needs_labour_step(data), _labour_step), (_needs_equipment_step(data), _equipment_step),
             (_needs_format_4_step(data, version), _format_4_step)]
    if not any(needed for needed, _ in steps):
        return data
    out = copy.deepcopy(data)
    for needed, step in steps:
        if needed:
            step(out)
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


def upgrade_document(doc: dict, fields: dict[str, set[str]], version: int | None = None) -> dict:
    if version is None:
        v = (doc.get("meta") or {}).get("schema_version")
        version = int(v) if isinstance(v, (int, float, str)) and str(v).isdigit() else None
    data = upgrade_data(doc.get("data", {}), version)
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

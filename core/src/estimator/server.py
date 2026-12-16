"""Local API for the interface. Listens on 127.0.0.1 only and needs the session token.

Every response that carries values is read from the model after recalculation, so the
interface can never show a stale number: each change returns the new totals and checks.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import io
import json
import math
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, clientschedule
from .checks import can_issue, run_checks, verify_in_background
from .compare import compare, compare_rows_as_text
from .domain.project import CROSS, rule_count
from .engine.runtime import CellError, OverrideError
from .fieldhelp import describe, sheet_name, used_by
from .filedialog import application_folder
from .filedialog import available as dialog_available
from .filedialog import choose as choose_file
from .mineplan import build_mine_plan, build_mine_plan_binary
from .pricing import RF_INDICES, SPLIT_BY, build_rates, expand_item, mapping_options, preview_item
from .results import summary
from .review import Cancelled as ReviewCancelled
from .review import override_impact, waterfall
from .safety import backup_folder, list_backups, take_backup
from .sample import sample_project
from .schedules import build_schedule, dayworks_rows, schedule_names, schedules_workbook
from .sensitivity import Cancelled, Driver, default_drivers, monte_carlo, prepare, spider, tornado
from .store import LockedError, Project, ProjectError, canonical, parse_number

ACRONYMS = {"sor": "SoR", "bcm": "bcm", "lcm": "lcm", "wmt": "wmt", "id": "ID", "it": "IT", "rom": "ROM"}


def humanise(name: str) -> str:
    return " ".join(ACRONYMS.get(w, w.capitalize()) for w in name.split("_"))


def _f(x) -> float | None:
    if x is None or isinstance(x, CellError):
        return None
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else x


class State:
    def __init__(self, token: str, author: str, ui_dir: Path | None):
        self.token = token
        self.author = author
        self.ui_dir = ui_dir
        self.project: Project | None = None
        self.last_seen = time.monotonic()

    def require(self) -> Project:
        if self.project is None:
            raise HTTPException(409, "No project is open")
        return self.project


class CellIn(BaseModel):
    entity: str
    key: str
    field: str
    value: Any = None
    reason: str = ""


class CellChange(BaseModel):
    entity: str
    key: str
    field: str
    value: Any = None


class CellsIn(BaseModel):
    changes: list[CellChange]
    reason: str = ""


class RowIn(BaseModel):
    entity: str
    row: dict
    reason: str = ""


class ScheduleCell(BaseModel):
    block: str
    period: str
    volume: float = 0
    fleet: str = ""


class ClientScheduleIn(BaseModel):
    filename: str
    content_base64: str
    unit: str = "bcm"
    mode: str = "replace"
    sheet: str | None = None
    preview: bool = True
    reason: str = ""


class ScheduleIn(BaseModel):
    changes: list[ScheduleCell]
    reason: str = ""


class DesignShare(BaseModel):
    pattern: str
    share: float


class SplitByDesignIn(BaseModel):
    block: str
    parts: list[DesignShare]
    reason: str = ""


class RowsDeleteIn(BaseModel):
    entity: str
    keys: list[str]
    reason: str = ""


class BrowseIn(BaseModel):
    kind: str
    start: str = ""
    suggested: str = ""


class OpenIn(BaseModel):
    path: str
    read_only: bool = False


class NewIn(BaseModel):
    path: str
    sample: bool = True
    name: str = ""


class VersionIn(BaseModel):
    label: str
    note: str = ""


class StatusIn(BaseModel):
    status: str
    reason: str = ""


class ReasonIn(BaseModel):
    reason: str = ""


class DriverIn(BaseModel):
    entity: str
    field: str
    label: str = ""
    key: str | None = None
    low: float = -10
    high: float = 10
    most_likely: float = 0
    where: dict[str, list[str]] | None = None


class SensitivityIn(BaseModel):
    output_entity: str = "Totals"
    output_field: str = "sell_value"
    drivers: list[DriverIn] | None = None
    runs: int = 500
    seed: int = 1
    low: float = -10
    high: float = 10


class SorPreviewIn(BaseModel):
    item: dict
    index: int = -1


class SorExpandIn(BaseModel):
    item: dict
    by: list[str]


class SorIn(BaseModel):
    items: list[dict]
    reason: str = ""


class SegmentIn(BaseModel):
    granularity: str
    periods: int
    phase: str = "Operations"


class CalendarIn(BaseModel):
    start: str
    first_number: int = 1
    segments: list[SegmentIn]
    reason: str = ""
    preview: bool = False
    reallocate: bool = True


class ImportIn(BaseModel):
    filename: str
    content_base64: str
    mode: str = "replace"   # replace every row, or merge (update and add)
    reason: str = ""
    preview: bool = False


class HaulageIn(BaseModel):
    filename: str
    content_base64: str
    distance_unit: str = "auto"   # auto, m or km
    reason: str = ""
    preview: bool = True


class MetaIn(BaseModel):
    name: str
    value: Any
    reason: str = ""


def _ref_options(m, f) -> list[str] | None:
    """Keys a reference may point to, offered while typing; long tables are left to the user."""
    if f.kind != "ref" or f.derived or m.schema[f.target].singleton:
        return None
    keys = m.tables[f.target].keys
    return list(keys) if len(keys) <= 20_000 else None


def _label_field(m, f) -> str | None:
    if f.kind != "ref" or f.derived or m.schema[f.target].singleton:
        return None
    t = m.tables[f.target]
    return next((n for n in ("title", "description", "label", "name") if n in t.texts), None)


# Text fields that name a category used for filters, grouping and the Schedule of Rates: a typing error
# would silently move a cost, so the values in use are offered and a new one must be confirmed.
CATEGORY_FIELDS = ("mine", "pit", "mat_code", "commodity", "owner", "capacity_class", "stage", "bench", "destination", "department", "scope", "group", "material_class",
                   "maker", "kind", "item", "unit", "section", "topic")


def _suggestions(m, f) -> list[str] | None:
    if f.kind != "text" or f.choices or f.name not in CATEGORY_FIELDS:
        return None
    vals = set()
    for name, spec in m.schema.entities.items():
        if f.name in spec.fields and f.name in m.tables[name].texts:
            vals.update(v for v in m.tables[name].texts[f.name] if v)
    return sorted(vals)


def _describe_rows(t, n: int) -> list[str]:
    """A short description of each row of a table with no name column, from its text and references."""
    parts = [list(v) for k, v in t.texts.items()] + [list(v) for k, v in t.ref_keys.items()
                                                      if k not in ("totals", "parameters")]
    return [" · ".join(p[i] for p in parts if p[i])[:80] for i in range(n)]


def _ref_option_labels(m, f) -> list[str] | None:
    """What each offered key is, so the picker shows 'EXO  Excavator Operator', not the key alone."""
    opts = _ref_options(m, f)
    if opts is None:
        return None
    t = m.tables[f.target]
    for name in ("title", "description", "label", "name"):
        if name in t.texts:
            return list(t.texts[name])
    return _describe_rows(t, len(opts))


def create_app(token: str | None = None, author: str = "Estimator User", ui_dir: Path | None = None,
               project_path: str | None = None) -> FastAPI:
    state = State(token or secrets.token_urlsafe(24), author, ui_dir)
    app = FastAPI(title="Estimator", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.estimator = state
    if project_path:
        state.project = Project.open(project_path, author=author)

    one_at_a_time = asyncio.Lock()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"detail": "Estimator only answers on this computer"}, status_code=403)
        if not request.url.path.startswith("/api/") or request.url.path == "/api/heartbeat":
            return await call_next(request)
        # One request at a time: a change and a read can never interleave
        async with one_at_a_time:
            return await call_next(request)

    def auth(request: Request) -> State:
        if not secrets.compare_digest(request.headers.get("x-estimator-token", ""), state.token):
            raise HTTPException(401, "Session token missing or wrong")
        return state

    @app.exception_handler(ProjectError)
    async def _project_error(_req, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409 if isinstance(exc, LockedError) else 400)

    @app.exception_handler(OverrideError)
    async def _override_error(_req, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(KeyError)
    async def _key_error(_req, exc):
        return JSONResponse({"detail": f"Not found: {exc.args[0] if exc.args else ''}"}, status_code=404)

    @app.exception_handler(ValueError)
    async def _value_error(_req, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.post("/api/heartbeat")
    def heartbeat(s: State = Depends(auth)):
        s.last_seen = time.monotonic()
        if s.project is not None:
            s.project.renew_lock()
        return {"ok": True}

    # Session and files -------------------------------------------------------------------
    @app.get("/api/session")
    def session(s: State = Depends(auth)):
        p = s.project
        return {"app_version": __version__, "author": s.author, "rules": rule_count(),
                "project": None if p is None else _project_info(p)}

    @app.post("/api/browse")
    def browse(body: BrowseIn, s: State = Depends(auth)):
        if body.kind not in ("open", "save"):
            raise HTTPException(400, "Unknown dialog.")
        if not dialog_available():
            raise HTTPException(400, "The file dialog is only available on Windows. Type the path instead.")
        start = str(Path(body.start).parent) if body.start and Path(body.start).is_absolute() else None
        return {"path": choose_file(body.kind, start, body.suggested)}

    @app.get("/api/folder")
    def folder(s: State = Depends(auth)):
        return {"folder": str(application_folder()), "dialog": dialog_available()}

    @app.post("/api/project/open")
    def open_project(body: OpenIn, s: State = Depends(auth)):
        _close(s)
        s.project = Project.open(resolve_path(body.path), author=s.author, read_only=body.read_only)
        return _project_info(s.project)

    @app.get("/api/file-safety")
    def file_safety(s: State = Depends(auth)):
        p = s.require()
        return {**p.file_safety(), "copies": list_backups(p.path)[:40]}

    @app.post("/api/file-safety/backup")
    def backup_now(s: State = Depends(auth)):
        p = s.require()
        got = take_backup(p.path)
        if not got:
            raise HTTPException(400, "The copy could not be made")
        return {**p.file_safety(), "copies": list_backups(p.path)[:40]}

    @app.post("/api/file-safety/open-copy")
    def open_copy(body: OpenIn, s: State = Depends(auth)):
        """Open one of the automatic copies: it is copied next to the project under a new name (the project
        itself is left as it is) and that copy is opened."""
        p = s.require()
        src = Path(body.path)
        if src.resolve().parent != backup_folder(p.path).resolve() or not src.exists():
            raise HTTPException(400, "That is not one of this project's copies")
        stamp = src.stem
        dest = p.path.with_name(f"{p.path.stem} (copy of {stamp}).estimator")
        n = 1
        while dest.exists():
            n += 1
            dest = p.path.with_name(f"{p.path.stem} (copy of {stamp}, {n}).estimator")
        shutil.copyfile(src, dest)
        _close(s)
        s.project = Project.open(dest, author=s.author)
        return _project_info(s.project)

    @app.post("/api/audit/{audit_id}/revert")
    def revert(audit_id: int, s: State = Depends(auth)):
        p = s.require()
        done = p.revert(audit_id)
        return {"done": done, "summary": _summary(p)}

    @app.post("/api/project/new")
    def new_project(body: NewIn, s: State = Depends(auth)):
        _close(s)
        path = resolve_path(body.path if body.path.strip().endswith(".estimator") else body.path.strip() + ".estimator")
        doc = sample_project() if body.sample else _empty_document(body.name or path.stem)
        if body.name:
            doc["meta"]["name"] = body.name
        s.project = Project.create(path, doc, author=s.author)
        return _project_info(s.project)

    @app.post("/api/project/close")
    def close_project(s: State = Depends(auth)):
        _close(s)
        return {"closed": True}

    @app.post("/api/project/meta")
    def set_meta(body: MetaIn, s: State = Depends(auth)):
        p = s.require()
        p.set_meta(body.name, body.value, body.reason)
        return _project_info(p)

    @app.post("/api/calendar")
    def set_calendar(body: CalendarIn, s: State = Depends(auth)):
        """Preview or apply a calendar. Scheduled quantities are shared onto the new periods by days,
        unless reallocate is off; period numbers typed elsewhere (start and end periods) are kept."""
        from .sample import period_rows
        cal = {"start": body.start, "first_number": body.first_number,
               "segments": [seg.model_dump() for seg in body.segments]}
        if body.first_number > 1:
            raise ProjectError("The first period number must be 1, or below 1 for pre-project periods")
        rows = period_rows(cal)
        if body.preview:
            return {"periods": rows}
        p = s.require()
        with p.undo_group("Calendar"):
            if body.reallocate:
                from .calendar import reallocate
                data = p.data()
                moved = reallocate(data.get("BlockQuantity", []), data.get("Period", []), rows)
                p.replace_entity("BlockQuantity", moved, "Quantities shared onto the new calendar by days")
                if data.get("MiscQuantity"):
                    misc = reallocate(data["MiscQuantity"], data.get("Period", []), rows, "activity", "quantity")
                    p.replace_entity("MiscQuantity", misc, "Quantities shared onto the new calendar by days")
            p.replace_entity("Period", rows, body.reason or "Calendar changed")
            p.set_meta("calendar", cal, body.reason or "Calendar changed")
        t0 = time.perf_counter()
        return {**_after_change(p, t0), "periods": rows}

    # Model structure -----------------------------------------------------------------------
    @app.get("/api/schema")
    def schema(request: Request, s: State = Depends(auth)):
        """The tables and fields. It changes only with the rows and the words typed, so the page keeps its copy
        and is told when it is still good (304) instead of being sent it again after every edit."""
        body = json.dumps(_schema(s.require()), separators=(",", ":")).encode()
        tag = '"' + hashlib.sha1(body).hexdigest() + '"'
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers={"ETag": tag})
        return Response(body, media_type="application/json", headers={"ETag": tag, "Cache-Control": "no-cache"})

    def _schema(p):
        m = p.model
        out = []
        readers = used_by(m.compiler)

        def label_of(ent: str, fld: str) -> str:
            f = m.schema[ent].fields[fld]
            return f"{humanise_entity(ent)} {f.label or humanise(fld)}" if ent != name else (f.label or humanise(fld))

        for name, spec in m.schema.entities.items():
            fields = []
            for f in spec.fields.values():
                cr = m.compiler.rules.get((name, f.name))
                fields.append({"name": f.name, "label": f.label or humanise(f.name), "unit": f.unit, "kind": f.kind,
                               "target": f.target or None, "choices": list(f.choices) or None,
                               # Generated rows ("by Period") are built from their item and period: never typed.
                               "derived": bool(f.derived) or (f.kind == "ref" and (m.schema[f.target].singleton
                                                                                    or name in CROSS)),
                               "options": _ref_options(m, f),
                               "option_labels": _ref_option_labels(m, f),
                               "option_label_field": _label_field(m, f),
                               "suggestions": _suggestions(m, f),
                               "help": describe(name, f),
                               "sheet": sheet_name(name, f.name),
                               "used_by": sorted({label_of(e, x) for e, x in readers.get((name, f.name), [])})[:12],
                               "rule": cr.rule.text if cr else None,
                               "source": cr.rule.source if cr else None})
            out.append({"name": name, "label": humanise_entity(name), "singleton": spec.singleton,
                        "generated": name in CROSS, "rows": m.tables[name].n, "fields": fields})
        return out

    @app.get("/api/schedules")
    def schedules(s: State = Depends(auth)):
        s.require()
        return schedule_names()

    @app.get("/api/schedule/{name}")
    def schedule(name: str, measure: str | None = None, all_rows: bool = False, s: State = Depends(auth)):
        p = s.require()
        try:
            return build_schedule(p.model, name, measure, include_empty=all_rows)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/mine-plan")
    def mine_plan(measure: str = "volume", fields: str = "", time: str = "", s: State = Depends(auth)):
        p = s.require()
        return build_mine_plan(p.model, measure, tuple(f for f in fields.split(",") if f),
                               tuple(f for f in time.split(",") if f))

    @app.get("/api/mv-data")
    def mv_data(measure: str = "volume", fields: str = "", time: str = "", fleets: int = 0, have: str = "",
                item_time: int = 0, s: State = Depends(auth)):
        p = s.require()
        body = build_mine_plan_binary(p.model, measure, tuple(f for f in fields.split(",") if f),
                                      tuple(f for f in time.split(",") if f), bool(fleets), have, bool(item_time))
        return Response(body, media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    @app.get("/api/row-keys")
    def row_keys(entity: str, index: str, s: State = Depends(auth)):
        """Keys of rows by their position, for a view that carries positions rather than keys."""
        t = s.require().model.tables.get(entity)
        if t is None:
            raise HTTPException(404, f"No table {entity}")
        return [t.keys[i] if 0 <= i < t.n else None for i in (int(x) for x in index.split(",") if x.strip())][:5000]

    @app.get("/api/dayworks")
    def dayworks(s: State = Depends(auth)):
        return dayworks_rows(s.require().model)

    @app.get("/api/export/schedules.xlsx")
    def export_schedules(s: State = Depends(auth)):
        p = s.require()
        name = p.meta.get("name", "Estimate")
        data = schedules_workbook(p.model, name, p.meta.get("currency", "AUD"))
        fname = f"{name} - Schedules.xlsx".replace("/", "-")
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    @app.get("/api/table/{entity}")
    def table(entity: str, offset: int = 0, limit: int = 2000, s: State = Depends(auth)):
        p = s.require()
        m = p.model
        if entity not in m.schema.entities:
            raise HTTPException(404, f"There is no table {entity}")
        m.calculate()
        t = m.tables[entity]
        spec = m.schema[entity]
        sl = slice(max(0, offset), max(0, offset) + max(1, min(limit, 20_000)))
        keys = t.keys[sl]
        shown = set(keys)
        cols = {}
        for f in spec.fields.values():
            if f.kind in ("input", "calc"):
                v, e = m.column(entity, f.name)
                vals = [None if (e[i] or math.isnan(v[i])) else float(v[i]) for i in range(sl.start, sl.start + len(keys))]
                errs = {str(j): m.error(int(e[i])).message for j, i in enumerate(range(sl.start, sl.start + len(keys)))
                        if e[i]}
                ovs = m.overrides.get((entity, f.name), {})
                cols[f.name] = {"values": vals, "errors": errs,
                                "overrides": {k: {"reason": o.reason, "author": o.author, "set_at": o.set_at}
                                              for k, o in ovs.items() if k in shown}}
            elif f.kind == "ref":
                cols[f.name] = {"values": t.ref_keys[f.name][sl],
                                "errors": {str(j): f"No {f.target} '{t.ref_keys[f.name][i]}'"
                                           for j, i in enumerate(range(sl.start, sl.start + len(keys)))
                                           if t.refs[f.name][i] < 0 and t.ref_keys[f.name][i]}}
            else:
                cols[f.name] = {"values": t.texts[f.name][sl], "errors": {}}
        return {"entity": entity, "total_rows": t.n, "offset": sl.start, "keys": keys, "columns": cols,
                "current": m.is_current}

    @app.get("/api/table-keys/{entity}")
    def table_keys(entity: str, s: State = Depends(auth)):
        """Every key of a table, for a view that reads its values a page at a time."""
        m = s.require().model
        if entity not in m.schema.entities:
            raise HTTPException(404, f"There is no table {entity}")
        m.calculate()
        t = m.tables[entity]
        return {"entity": entity, "total_rows": t.n, "keys": list(t.keys), "current": m.is_current}

    @app.get("/api/trace")
    def trace(entity: str, field: str, key: str | None = None, depth: int = 2, s: State = Depends(auth)):
        p = s.require()
        node = p.model.trace(entity, field, key, depth=min(max(depth, 0), 4))
        terms = p.model.formula_terms(entity, field, node["key"])
        return {**_clean(node), "terms": _clean(terms), "used_by": p.model.used_by(entity, field),
                "affects": len(p.model.affected_by(entity, field))}

    @app.get("/api/contributions")
    def contributions(entity: str, field: str, key: str, s: State = Depends(auth)):
        """The rows behind each aggregate of a calculated value, with what each gives and its share, and the same
        broken down by period, fleet, block, pit, bench... so a total over a matrix of cells can be checked."""
        p = s.require()
        m = p.model
        out = []
        for agg in m.contributions(entity, field, key):
            ce = agg["entity"]
            ct = m.tables[ce]
            spec = m.schema[ce]
            vals = agg["values"]
            total = float(sum(v for v in vals if v is not None))
            idx = [ct.index[k] for k in agg["keys"]]
            # Ways to break the rows down: each reference of the row, and the item levels of its block.
            dims: list[tuple[str, str, list[str]]] = []
            for rname, f in spec.fields.items():
                if f.kind != "ref" or f.derived:
                    continue
                target = m.tables.get(f.target)
                keys = [ct.ref_keys[rname][i] for i in idx]
                names = [keys[n] for n in range(len(keys))]
                if target is not None:
                    for tf in ("label", "name", "description"):
                        if tf in target.texts:
                            col = target.texts[tf]
                            names = [f"{k} · {col[target.index[k]]}" if k in target.index and col[target.index[k]] and col[target.index[k]] != k else k
                                     for k in keys]
                            break
                dims.append((rname, f.label or rname, names))
                if f.target == "Block" and target is not None:
                    for lv, lab in (("mine", "Site"), ("pit", "Pit"), ("stage", "Stage"), ("bench", "Bench"), ("block_name", "Block"),
                                    ("material", "Material Type"), ("fleet", "Fleet")):
                        col = target.texts.get(lv) or target.ref_keys.get(lv)
                        if col is None:
                            continue
                        lvals = [col[target.index[k]] if k in target.index else "" for k in keys]
                        if any(lvals):
                            dims.append((f"{rname}.{lv}", lab, lvals))
            breakdowns = []
            for dname, dlabel, labels in dims:
                acc: dict[str, list[float]] = {}
                for lab, v in zip(labels, vals, strict=True):
                    a = acc.setdefault(lab or "(blank)", [0.0, 0])
                    a[0] += v or 0.0
                    a[1] += 1
                if len(acc) < 2 and len(vals) > 1:
                    continue
                breakdowns.append({"name": dname, "label": dlabel,
                                   "groups": sorted(({"label": k, "value": a[0], "count": a[1]} for k, a in acc.items()),
                                                    key=lambda g: -abs(g["value"]))})
            order = sorted(range(len(vals)), key=lambda n: -abs(vals[n] or 0))
            out.append({"function": agg["function"], "entity": ce, "by": agg["by"], "fields": agg["fields"],
                        "count": len(vals), "total": total,
                        "rows": [{"key": agg["keys"][n], "value": vals[n]} for n in order[:300]],
                        "breakdowns": breakdowns})
        return _clean({"entity": entity, "field": field, "key": key, "aggregates": out})

    # Changes ---------------------------------------------------------------------------------
    @app.post("/api/cell")
    def set_cell(body: CellIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        p.set_value(body.entity, body.key, body.field, body.value, body.reason)
        return _after_change(p, t0)

    @app.post("/api/cells")
    def set_cells(body: CellsIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        n = p.set_values([(c.entity, c.key, c.field, c.value) for c in body.changes], body.reason)
        return {**_after_change(p, t0), "changed": n}

    @app.post("/api/schedule")
    def set_schedule(body: ScheduleIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        done = p.set_schedule([(c.block, c.period, c.volume, c.fleet) for c in body.changes], body.reason)
        return {**_after_change(p, t0), "schedule": done}

    @app.post("/api/blocks/split-by-design")
    def split_by_design(body: SplitByDesignIn, s: State = Depends(auth)):
        """Blast a block with several designs: the block keeps the first, each other design gets a block of its own."""
        p = s.require()
        t0 = time.perf_counter()
        try:
            made = p.split_by_design(body.block, [(x.pattern, x.share) for x in body.parts], body.reason)
        except ProjectError as e:
            raise HTTPException(400, str(e)) from e
        return {**_after_change(p, t0), "blocks": made}

    @app.post("/api/schedule/import")
    def import_client_schedule(body: ClientScheduleIn, s: State = Depends(auth)):
        """A client schedule with the periods across: preview what it matches, then apply it in one step."""
        p = s.require()
        content = base64.b64decode(body.content_base64)
        try:
            table = clientschedule.read_table(content, body.filename, body.sheet)
            m = p.model
            pt = m.tables["Period"]
            days = m.column("Period", "days")[0]
            periods = [{"key": k, "label": pt.texts["label"][i], "start_date": pt.texts["start_date"][i],
                        "days": None if not days[i] > 0 else int(days[i])} for i, k in enumerate(pt.keys)]
            read = clientschedule.read_schedule(m, {"Period": periods}, table, body.unit)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        bq = p.model.tables["BlockQuantity"]
        existing = [{"block": b, "period": q} for b, q in zip(bq.ref_keys["block"], bq.ref_keys["period"], strict=True)]
        changes = clientschedule.schedule_changes(read["cells"], existing, body.mode)
        current = float(np.nansum(p.model.column("BlockQuantity", "volume")[0]))
        info = {k: v for k, v in read.items() if k != "cells"} | {
            "sheets": clientschedule.sheets(content, body.filename), "cells": len(read["cells"]),
            "changes": len(changes), "current_volume": current}
        if body.preview:
            return info
        t0 = time.perf_counter()
        done = p.set_schedule(changes, body.reason or f"Client schedule {body.filename}")
        return {**_after_change(p, t0), "schedule": done, "import": info}

    @app.post("/api/undo")
    def undo(s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        label = p.undo()
        return {"label": label, **_after_change(p, t0)}

    @app.post("/api/redo")
    def redo(s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        label = p.redo()
        return {"label": label, **_after_change(p, t0)}

    @app.post("/api/override")
    def set_override(body: CellIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        try:
            value = parse_number(body.value)
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "An override needs a number") from exc
        p.set_override(body.entity, body.key, body.field, value, body.reason)
        return _after_change(p, t0)

    @app.post("/api/override/remove")
    def remove_override(body: CellIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        p.remove_override(body.entity, body.key, body.field, body.reason)
        return _after_change(p, t0)

    @app.post("/api/row")
    def add_row(body: RowIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        p.add_row(body.entity, body.row, body.reason)
        return _after_change(p, t0)

    @app.post("/api/row/delete")
    def delete_row(body: CellIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        p.delete_row(body.entity, body.key, body.reason)
        return _after_change(p, t0)

    @app.post("/api/rows/delete")
    def delete_rows(body: RowsDeleteIn, s: State = Depends(auth)):
        p = s.require()
        t0 = time.perf_counter()
        n = p.delete_rows(body.entity, body.keys, body.reason)
        return {**_after_change(p, t0), "deleted": n}

    # Results -----------------------------------------------------------------------------------
    @app.get("/api/summary")
    def get_summary(s: State = Depends(auth)):
        p = s.require()
        return _summary(p)

    @app.get("/api/checks")
    def checks(verify: str = "true", s: State = Depends(auth)):
        """verify: true runs the full recalculation of K01 now, false reuses its last result, background
        starts it on another thread and answers at once; poll answers with what it has, starting nothing (the Checks
        page asks so until the run is done)."""
        p = s.require()
        how: bool | str = "background" if verify in ("background", "poll") else verify.lower() not in ("false", "0")
        m = p.model
        if verify == "poll" and getattr(m, "_verifying", False):
            return {"pending": True}
        start = verify == "background" and not getattr(m, "_verifying", False)
        if start:
            m._verifying = True  # reported as being checked; the run itself starts after this answer is ready
        try:
            res = _quick_checks(p) if how is False else run_checks(m, p.sor(), verify=how)
        finally:
            if start:
                m._verifying = False
                verify_in_background(m)
        return {"can_issue": can_issue(res), "checks": [r.__dict__ for r in res],
                "pending": any(r.pending for r in res)}

    @app.get("/api/rates")
    def rates(s: State = Depends(auth)):
        p = s.require()
        lines, cov = build_rates(p.model, p.sor(), detail=True)
        pt = p.model.tables["Period"]
        return _clean({"lines": [ln.__dict__ for ln in lines], "coverage": cov, "items": p.sor(),
                       "periods": {"keys": pt.keys, "labels": pt.texts["label"]}, "indices": list(RF_INDICES),
                       "split_by": list(SPLIT_BY)})

    @app.post("/api/sor/expand")
    def sor_expand(body: SorExpandIn, s: State = Depends(auth)):
        """The lines one item would become, split by the chosen block attributes (not saved)."""
        return {"items": expand_item(s.require().model, body.item, body.by)}

    @app.get("/api/sor/options")
    def sor_options(s: State = Depends(auth)):
        return mapping_options(s.require().model)

    @app.post("/api/sor/preview")
    def sor_preview(body: SorPreviewIn, s: State = Depends(auth)):
        p = s.require()
        others = [it for i, it in enumerate(p.sor()) if i != body.index]
        return preview_item(p.model, body.item, others)

    @app.put("/api/sor")
    def put_sor(body: SorIn, s: State = Depends(auth)):
        p = s.require()
        p.set_sor(body.items, body.reason)
        return rates(s)

    @app.get("/api/periods")
    def periods(s: State = Depends(auth)):
        p = s.require()
        m = p.model
        t = m.tables["Period"]
        fields = [f for f, spec in m.schema["Period"].fields.items() if spec.kind == "calc"]
        out = {"keys": t.keys, "labels": t.texts["label"], "phases": t.texts["phase"],
               "granularity": t.texts["granularity"], "numbers": [_f(x) for x in m.column("Period", "number")[0]],
               "series": {}}
        for f in fields:
            v, e = m.column("Period", f)
            out["series"][f] = [None if e[i] else _f(v[i]) for i in range(t.n)]
        return out

    @app.get("/api/fleets/compare")
    def fleets_compare(blocks: bool = True, s: State = Depends(auth)):
        """Each block in every fleet (cost per bcm, productivity, trucks, cycle) and each fleet by period."""
        p = s.require()
        m = p.model
        m.calculate()
        bf, blk, fp = m.tables["BlockFleet"], m.tables["Block"], m.tables["FleetPeriod"]
        fleets = m.tables["Fleet"].keys
        fields = ("load_and_haul_rate", "fleet_productivity", "trucks_assigned", "truck_cycle_time")
        cols = {f: m.column("BlockFleet", f) for f in fields} if blocks else {}
        pos = {k: i for i, k in enumerate(bf.keys)} if blocks else {}
        rows = []
        for i, b in enumerate(blk.keys if blocks else []):
            row = {"key": b, "fleet": blk.ref_keys["fleet"][i], "pit": blk.texts["pit"][i], "bench": blk.texts["bench"][i],
                   "material": blk.ref_keys["material"][i], "volume": _f(m.column("Block", "volume")[0][i]), "by": {}}
            for f in fleets:
                j = pos.get(f"{b}|{f}")
                if j is not None:
                    row["by"][f] = {k: (None if cols[k][1][j] else _f(cols[k][0][j])) for k in fields}
            rows.append(row)
        pt = m.tables["Period"]
        ppos = {k: i for i, k in enumerate(fp.keys)}
        by_period = {}
        for f in fleets:
            by_period[f] = {}
            for name in ("volume", "average_loaders", "average_trucks"):
                v, e = m.column("FleetPeriod", name)
                by_period[f][name] = [None if (ppos.get(f"{f}|{k}") is None or e[ppos[f"{f}|{k}"]])
                                      else _f(v[ppos[f"{f}|{k}"]]) for k in pt.keys]
        return {"fleets": fleets, "blocks": rows, "periods": {"keys": pt.keys, "labels": pt.texts["label"]},
                "by_period": by_period}

    @app.get("/api/fleets/trucks")
    def fleet_trucks(fleet: str, s: State = Depends(auth)):
        """The trucks each block of a fleet needs and is given, for the fleet's chart."""
        m = s.require().model
        ft, bt = m.tables["Fleet"], m.tables["Block"]
        if fleet not in ft.index:
            raise HTTPException(404, f"No fleet '{fleet}'")
        idx = np.nonzero(np.asarray(bt.refs["fleet"]) == ft.index[fleet])[0]
        req, _ = m.column("Block", "trucks_required")
        asg, _ = m.column("Block", "trucks_assigned")
        return {"block_keys": [bt.keys[j] for j in idx], "trucks_required": [_f(req[j]) for j in idx],
                "trucks_assigned": [_f(asg[j]) for j in idx]}

    @app.get("/api/fleets")
    def fleets(blocks: bool = True, s: State = Depends(auth)):
        p = s.require()
        m = p.model
        ft, bt, et = m.tables["Fleet"], m.tables["Block"], m.tables["EquipmentModel"]
        out = []
        for i, k in enumerate(ft.keys):
            row = {"key": k, "name": ft.texts["name"][i],
                   "loader": ft.ref_keys["loader"][i], "truck": ft.ref_keys["truck"][i]}
            for f, spec in m.schema["Fleet"].fields.items():
                if spec.kind in ("input", "calc"):
                    row[f] = _f(m.value("Fleet", f, k))
            if blocks:
                idx = np.nonzero(bt.refs["fleet"] == i)[0]
                row["block_keys"] = [bt.keys[j] for j in idx]
                req, _ = m.column("Block", "trucks_required")
                asg, _ = m.column("Block", "trucks_assigned")
                row["trucks_required"] = [_f(req[j]) for j in idx]
                row["trucks_assigned"] = [_f(asg[j]) for j in idx]
            out.append(row)
        equipment = [{"key": k, "description": et.texts.get("description", [""] * et.n)[i],
                      "group": et.texts.get("group", [""] * et.n)[i],
                      **{f: _f(m.value("EquipmentModel", f, k)) for f, spec in m.schema["EquipmentModel"].fields.items()
                         if spec.kind in ("input", "calc")}} for i, k in enumerate(et.keys)]
        return {"fleets": out, "equipment": equipment}

    # Versions ----------------------------------------------------------------------------------
    @app.get("/api/versions")
    def versions(s: State = Depends(auth)):
        p = s.require()
        return {"versions": p.versions()}

    @app.post("/api/versions")
    def save_version(body: VersionIn, s: State = Depends(auth)):
        p = s.require()
        return p.save_version(body.label, body.note)

    @app.post("/api/versions/{number}/status")
    def version_status(number: int, body: StatusIn, s: State = Depends(auth)):
        p = s.require()
        return p.set_version_status(number, body.status, body.reason)

    @app.get("/api/versions/{number}/checks")
    def version_checks(number: int, s: State = Depends(auth)):
        return {"checks": s.require().version_checks(number)}

    @app.post("/api/versions/{number}/restore")
    def restore(number: int, body: ReasonIn, s: State = Depends(auth)):
        p = s.require()
        p.restore_version(number, body.reason)
        return _project_info(p)

    version_docs: dict[tuple[str, int, str], dict] = {}

    @app.get("/api/compare")
    def compare_versions(a: str, b: str = "working", s: State = Depends(auth)):
        p = s.require()

        def side(x: str):
            if x == "working":
                return p.document(), summary(p.model, p.sor())
            # A saved version never changes: its document is read once and kept for the next comparison.
            h = p.db.execute("SELECT content_hash FROM version WHERE number=?", (int(x),)).fetchone()
            ck = (str(p.path), int(x), h[0] if h else "")
            if ck not in version_docs:
                if len(version_docs) >= 2:
                    version_docs.pop(next(iter(version_docs)))
                version_docs[ck] = p.version_document(int(x))
            return version_docs[ck], p.version_results(int(x))

        if b == "working" and a != "working":
            # The working copy as stored, row by row, against the version's rows: only rows that differ are read.
            h = p.db.execute("SELECT content_hash FROM version WHERE number=?", (int(a),)).fetchone()
            ck = (str(p.path), int(a), h[0] if h else "", "text")
            if ck not in version_docs:
                if len(version_docs) >= 2:
                    version_docs.pop(next(iter(version_docs)))
                doc = p.version_document(int(a))
                version_docs[ck] = ({(e, str(r.get("key", e))): canonical(r) for e, rows in doc.get("data", {}).items()
                                     for r in rows}, {"sor": doc.get("sor", []), "overrides": doc.get("overrides", [])})
            text_a, rest_a = version_docs[ck]
            text_b = {(e, k): d for e, k, d in p.db.execute("SELECT entity, key, data FROM row")}
            return compare_rows_as_text(text_a, text_b, rest_a, {"sor": p.sor(), "overrides": p.overrides()},
                                        p.version_results(int(a)), summary(p.model, p.sor()))
        da, ra = side(a)
        db, rb = side(b)
        return compare(da, ra, db, rb)

    # Review jobs: a waterfall between two versions, and the effect of each override. Both build and
    # recalculate models many times, so they run on their own thread with progress, like Monte Carlo.
    review_jobs: dict[str, dict] = {}

    def _review_job(total: int, fn) -> dict:
        import threading
        for j in [x for x, v in review_jobs.items() if v["state"] != "running"]:
            review_jobs.pop(j)
        job = {"id": secrets.token_hex(6), "state": "running", "done": 0, "total": total, "stop": False,
               "result": None, "error": None, "started": time.time()}
        review_jobs[job["id"]] = job

        def tick(done: int, of: int) -> bool:
            job["done"], job["total"] = done, of
            return not job["stop"]

        def work():
            try:
                job["result"] = _clean(fn(tick))
                job["state"] = "done"
            except ReviewCancelled:
                job["state"] = "stopped"
            except Exception as exc:
                job["state"] = "failed"
                job["error"] = str(exc)
        threading.Thread(target=work, daemon=True).start()
        return {"id": job["id"]}

    @app.post("/api/review/waterfall/start")
    def start_waterfall(a: str, b: str = "working", s: State = Depends(auth)):
        p = s.require()

        def doc(x: str) -> dict:
            if x == "working":
                return p.document()
            return copy.deepcopy(p.version_document(int(x)))
        da, db = doc(a), doc(b)
        return _review_job(1, lambda tick: waterfall(da, db, tick))

    @app.post("/api/review/overrides/start")
    def start_override_impact(s: State = Depends(auth)):
        p = s.require()
        ovs = p.overrides()
        first = prepare(p.model)
        return _review_job(len(ovs), lambda tick: override_impact(p.model, ovs, tick, start=first))

    @app.get("/api/review/jobs/{job_id}")
    def review_job(job_id: str, s: State = Depends(auth)):
        job = review_jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "No such job")
        took = time.time() - job["started"]
        left = took / job["done"] * (job["total"] - job["done"]) if job["done"] else None
        return {k: job[k] for k in ("id", "state", "done", "total", "result", "error")} | {"seconds_left": left}

    @app.post("/api/review/jobs/{job_id}/stop")
    def stop_review_job(job_id: str, s: State = Depends(auth)):
        job = review_jobs.get(job_id)
        if job:
            job["stop"] = True
        return {"ok": True}

    @app.get("/api/audit")
    def audit(limit: int = 500, entity: str | None = None, key: str | None = None, s: State = Depends(auth)):
        return {"entries": s.require().audit(limit=min(max(limit, 1), 10_000), entity=entity, key=key)}

    # Sensitivity -------------------------------------------------------------------------------
    def _drivers(p: Project, body: SensitivityIn) -> list[Driver]:
        if body.drivers:
            return [Driver(**d.model_dump()) for d in body.drivers]
        return default_drivers(p.model, body.low, body.high)

    @app.get("/api/sensitivity/drivers")
    def drivers(s: State = Depends(auth)):
        p = s.require()
        return {"drivers": [d.__dict__ for d in default_drivers(p.model)],
                "inputs": [{"entity": e, "field": f, "label": f"{humanise_entity(e)}: {humanise(f)}"}
                           for e, spec in p.model.schema.entities.items() if e not in CROSS
                           for f, x in spec.fields.items() if x.kind == "input"],
                "outputs": [{"entity": "Totals", "field": f, "label": x.label or humanise(f)}
                            for f, x in p.model.schema["Totals"].fields.items() if x.kind == "calc"]}

    @app.get("/api/levels")
    def levels(s: State = Depends(auth)):
        """The attributes items can be narrowed by (levels first), each with the values the model uses."""
        from .mineplan import ATTRIBUTES, LEVELS, block_attribute
        m = s.require().model
        out = []
        for name, (label, _w) in ATTRIBUTES.items():
            vals = sorted({v for v in block_attribute(m, name) if v})
            if vals:
                out.append({"name": name, "label": label, "level": name in LEVELS, "values": vals})
        return {"attributes": out}

    @app.post("/api/sensitivity/tornado")
    def run_tornado(body: SensitivityIn, s: State = Depends(auth)):
        p = s.require()
        return _clean(tornado(p.model, _drivers(p, body), (body.output_entity, body.output_field)))

    @app.post("/api/sensitivity/spider")
    def run_spider(body: SensitivityIn, s: State = Depends(auth)):
        p = s.require()
        return _clean(spider(p.model, _drivers(p, body), (body.output_entity, body.output_field)))

    @app.post("/api/sensitivity/monte-carlo")
    def run_mc(body: SensitivityIn, s: State = Depends(auth)):
        p = s.require()
        outputs = [("Totals", "total_cost"), (body.output_entity, body.output_field)]
        outputs = list(dict.fromkeys(outputs))
        return _clean(monte_carlo(p.model, _drivers(p, body), outputs, runs=body.runs, seed=body.seed))

    # A simulation runs in the background on its own copy of the model, so the project stays usable,
    # and reports how far it has gone; it can be stopped.
    jobs: dict[str, dict] = {}

    @app.post("/api/sensitivity/monte-carlo/start")
    def start_mc(body: SensitivityIn, s: State = Depends(auth)):
        import threading

        p = s.require()
        outputs = list(dict.fromkeys([("Totals", "total_cost"), (body.output_entity, body.output_field)]))
        drivers = _drivers(p, body)
        if not 10 <= body.runs <= 20_000:
            raise HTTPException(400, "Runs must be between 10 and 20,000")
        for j in [x for x, v in jobs.items() if v["state"] != "running"]:
            jobs.pop(j)
        for v in jobs.values():
            v["stop"] = True
        job = {"id": secrets.token_hex(6), "state": "running", "done": 0, "runs": body.runs, "stop": False,
               "result": None, "error": None, "started": time.time()}
        jobs[job["id"]] = job
        copy_ = prepare(p.model)
        model = p.model

        def work():
            def tick(done: int) -> bool:
                job["done"] = done
                return not job["stop"]
            try:
                job["result"] = _clean(monte_carlo(model, drivers, outputs, runs=body.runs, seed=body.seed,
                                                   progress=tick, start=copy_, source=str(p.path)))
                job["state"] = "done"
            except Cancelled:
                job["state"] = "stopped"
            except Exception as exc:
                job["state"] = "failed"
                job["error"] = str(exc)

        threading.Thread(target=work, daemon=True).start()
        return {"id": job["id"]}

    @app.get("/api/sensitivity/jobs/{job_id}")
    def job_status(job_id: str, s: State = Depends(auth)):
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "No such simulation")
        took = time.time() - job["started"]
        # No estimate while the workers start: the first runs are done here, at a pace the rest will not have.
        left = took / job["done"] * (job["runs"] - job["done"]) if job["done"] >= max(5, job["runs"] * 0.05) else None
        return {k: job[k] for k in ("id", "state", "done", "runs", "result", "error")} | {"seconds_left": left}

    @app.post("/api/sensitivity/jobs/{job_id}/stop")
    def job_stop(job_id: str, s: State = Depends(auth)):
        job = jobs.get(job_id)
        if job is not None:
            job["stop"] = True
        return {"ok": True}

    @app.post("/api/import/{entity}")
    def import_rows(entity: str, body: ImportIn, s: State = Depends(auth)):
        import base64

        from .imports import map_rows, read_rows
        p = s.require()
        if entity not in p.model.schema.entities or entity in CROSS or p.model.schema[entity].singleton:
            raise HTTPException(400, f"Rows of {entity} cannot be imported")
        table = read_rows(base64.b64decode(body.content_base64), body.filename)
        rows, warnings = map_rows(p.model, entity, table)
        existing = {r["key"]: r for r in p.data().get(entity, [])}
        added = [r["key"] for r in rows if r["key"] not in existing]
        updated = [r["key"] for r in rows if r["key"] in existing]
        incoming = {r["key"] for r in rows}
        removed = [k for k in existing if k not in incoming] if body.mode == "replace" else []
        summary_ = {"rows": len(rows), "added": len(added), "updated": len(updated), "removed": len(removed),
                    "warnings": warnings}
        if body.preview:
            return summary_
        if body.mode == "merge":
            merged = dict(existing)
            for r in rows:
                merged[r["key"]] = {**existing.get(r["key"], {}), **r}
            rows = list(merged.values())
        p.replace_entity(entity, rows, body.reason or f"Imported from {body.filename}")
        t0 = time.perf_counter()
        return {**_after_change(p, t0), "import": summary_}

    @app.post("/api/import-haulage")
    def import_haulage(body: HaulageIn, s: State = Depends(auth)):
        import base64

        from . import haulage
        from .imports import read_rows
        p = s.require()
        try:
            plan = haulage.parse(read_rows(base64.b64decode(body.content_base64), body.filename), body.distance_unit)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        data = p.data()
        classes = {r["key"]: r.get("material_class", "") for r in data.get("MaterialType", [])}
        plan = haulage.match(plan, data.get("Block", []), classes)
        rows, changes = haulage.apply(data.get("Block", []), plan)
        result = {"simulation_rows": len(plan.rows), "columns": plan.columns, "distance_unit": plan.distance_unit,
                  "blocks_matched": len(plan.updates), "blocks_without": plan.blocks_without[:50],
                  "blocks_without_count": len(plan.blocks_without), "unmatched": plan.unmatched[:50],
                  "unmatched_count": len(plan.unmatched), "changes": changes[:200], "change_count": len(changes),
                  "warnings": plan.warnings}
        if body.preview or not changes:
            return result
        p.replace_entity("Block", rows, body.reason or f"Haulage simulation imported from {body.filename}")
        t0 = time.perf_counter()
        return {**_after_change(p, t0), "haulage": result}

    @app.get("/api/export/table/{entity}.xlsx")
    def export_entity(entity: str, s: State = Depends(auth)):
        from .imports import export_table
        p = s.require()
        if entity not in p.model.schema.entities:
            raise HTTPException(404, f"There is no table {entity}")
        return Response(export_table(p.model, entity),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{entity}.xlsx"'})

    # Export ------------------------------------------------------------------------------------
    @app.get("/api/export/rates.xlsx")
    def export_rates(s: State = Depends(auth)):
        p = s.require()
        data = export_workbook(p)
        name = f"{p.meta.get('name', 'Estimate')} - Schedule of Rates.xlsx".replace("/", "-")
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/export/package.xlsx")
    def export_package(s: State = Depends(auth)):
        """Everything in one workbook: summary, Schedule of Rates, results by period, fleets, cost by level,
        overrides, checks and every schedule."""
        from .output import package_workbook
        p = s.require()
        data = package_workbook(p, export_workbook)
        name = f"{p.meta.get('name', 'Estimate')} - Output Package.xlsx".replace("/", "-")
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    # Interface ---------------------------------------------------------------------------------
    if ui_dir and (ui_dir / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=ui_dir / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def index(path: str):
            f = (ui_dir / path).resolve()
            if path and f.is_file() and ui_dir.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(ui_dir / "index.html", headers={"Cache-Control": "no-store"})

    return app


def projects_folder() -> Path:
    """Where a bare file name goes: the folder of Estimator.exe (Documents/Estimator from source)."""
    return application_folder()


def resolve_path(path: str) -> Path:
    """A bare file name goes to the application folder; a full path is used as given."""
    p = Path(path.strip().strip('"')).expanduser()
    if not p.is_absolute():
        folder = projects_folder()
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / p
    return p


ENTITY_LABELS = {
    "PreSplitDesign": "Pre-split Design", "PreSplitPeriod": "Pre-split by Period",
    "MiscActivity": "Miscellaneous Activity", "MiscActivityEquipment": "Miscellaneous Activity Equipment",
    "MiscQuantity": "Miscellaneous Quantity", "MiscActivityPeriod": "Miscellaneous Activity by Period",
    "MiscEquipmentPeriod": "Miscellaneous Equipment by Period", "DayworksItem": "Dayworks Item",
    "ResponsibilityItem": "Responsibility Matrix", "Note": "Notes", "ShiftLoss": "Shift Losses",
    "FleetAncillary": "Fleet Ancillary Equipment", "FleetAncillaryPeriod": "Fleet Ancillary by Period",
}


def humanise_entity(name: str) -> str:
    if name in ENTITY_LABELS:
        return ENTITY_LABELS[name]
    if name.endswith("Period") and name != "Period":
        return humanise_entity(name[:-6]) + " by Period"
    out = ""
    for ch in name:
        out += (" " + ch) if ch.isupper() and out else ch
    return out


def _close(s: State) -> None:
    if s.project is not None:
        s.project.close()
        s.project = None


def _project_info(p: Project) -> dict:
    meta = p.meta
    return {"path": str(p.path), "name": meta.get("name", p.path.stem), "client": meta.get("client", ""),
            "currency": meta.get("currency", "AUD"), "calendar": meta.get("calendar"), "note": meta.get("note", ""),
            "read_only": p.read_only, "author": p.author, "versions": len(p.versions()),
            "created_at": meta.get("created_at"), "created_by": meta.get("created_by"),
            "safety": p.file_safety()}


def _quick_checks(p: Project, sor: list[dict] | None = None):
    """The checks without K01's full recalculation, kept while the model, the Schedule of Rates, the day and
    K01's last result stay the same: the summary after each change and the Overview ask for them often."""
    import datetime as _dt
    m = p.model
    m.calculate()
    sor = p.sor() if sor is None else sor
    key = (getattr(m, "stamp", 0), hashlib.sha1(json.dumps(sor, sort_keys=True, default=str).encode()).hexdigest(),
           _dt.date.today().isoformat(), id(getattr(m, "_last_stale", None)))
    got = getattr(m, "_quick_checks", None)
    if got is not None and got[0] == key:
        return got[1]
    res = run_checks(m, sor, verify=False)
    m._quick_checks = (key, res)
    # Never checked yet (just opened): K01's full recalculation runs on its own thread, not in this answer.
    if getattr(m, "_last_stale", None) is None and not getattr(m, "_verifying", False):
        verify_in_background(m)
    return res


def _summary(p: Project) -> dict:
    sor = p.sor()
    res = summary(p.model, sor)
    checks = _quick_checks(p, sor)
    return {**_clean(res), "current": p.model.is_current, "history": p.undo_state(),
            "checks": {"passed": sum(c.passed for c in checks), "failed_blocking":
                       sum((not c.passed) and c.severity == "Blocking" for c in checks),
                       "warnings": sum((not c.passed) and c.severity == "Warning" for c in checks),
                       "can_issue": can_issue(checks)}}


def _after_change(p: Project, t0: float) -> dict:
    out = _summary(p)
    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


def _clean(x):
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_clean(v) for v in x]
    if isinstance(x, float | np.floating):
        return _f(x)
    if isinstance(x, np.integer):
        return int(x)
    return x


def _empty_document(name: str) -> dict:
    from .sample import CALENDAR, period_rows
    cal = {"start": CALENDAR["start"], "first_number": 1,
           "segments": [{"granularity": "month", "periods": 12, "phase": "Operations"}]}
    return {"meta": {"name": name, "client": "", "currency": "AUD", "calendar": cal},
            "data": {"OperatingParameters": [{"interest_rate": 7.5, "diesel_price": 1.3,
                                              "diesel_supplied_by_contractor": 1, "dayworks_factor": 1.0,
                                              "shifts_per_day": 2, "hours_per_shift": 10.5}],
                     "MarkupSet": [{"overhead": 0, "insurance": 0, "contingency": 0, "margin": 0}],
                     "Period": period_rows(cal)},
            "sor": []}


def export_workbook(p: Project) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1F3A5F")

    def sheet(ws, title, header, rows, widths, formats):
        ws.title = title
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill, c.alignment = head, fill, Alignment(vertical="center")
        for r in rows:
            ws.append(r)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for col, fmt in formats.items():
            for cell in ws[col][1:]:
                cell.number_format = fmt
        ws.freeze_panes = "A2"

    lines, _ = build_rates(p.model, p.sor(), detail=True)
    meta = p.meta
    # Items in the client's order, with a subtotal after each schedule, as the client forms show them.
    rows, sched = [], None
    for i, ln in enumerate(lines):
        if ln.schedule != sched:
            sched = ln.schedule
            if sched:
                rows.append([sched])
        mt = ln.metrics or {}
        rows.append([ln.code, ln.description, ln.unit, _f(ln.quantity), _f(ln.cost_rate), _f(ln.sell_rate), _f(ln.amount),
                     _f(mt.get("haul_distance")), _f(mt.get("dig_rate")), ln.error])
        nxt = lines[i + 1].schedule if i + 1 < len(lines) else None
        if sched and nxt != sched:
            rows.append(["", f"Subtotal {sched}", "", None, None, None,
                         sum(_f(x.amount) or 0 for x in lines if x.schedule == sched)])
    rows += [[], ["", "Total", "", None, None, None, sum(_f(ln.amount) or 0 for ln in lines)]]
    sheet(wb.active, "Schedule of Rates",
          ["Item", "Description", "Unit", "Quantity", "Cost Rate", "Sell Rate", "Amount", "Haul Distance (km)",
           "Dig Rate (bcm/h)", "Note"], rows,
          [10, 48, 8, 16, 14, 14, 18, 12, 12, 30],
          {"D": "#,##0.00", "E": "#,##0.00", "F": "#,##0.00", "G": "#,##0", "H": "0.00", "I": "#,##0"})
    pt = p.model.tables["Period"]
    sheet(wb.create_sheet(), "Cash Flow", ["Item", "Description", "Schedule", *pt.texts["label"], "Total"],
          [[ln.code, ln.description, ln.schedule, *[_f(ln.by_period.get(k)) for k in pt.keys], _f(ln.amount)]
           for ln in lines], [10, 40, 14, *[12] * pt.n, 16],
          {get_column_letter(c): "#,##0" for c in range(4, pt.n + 5)})
    sheet(wb.create_sheet(), "Rise and Fall", ["Item", "Description", *[i.title() for i in RF_INDICES]],
          [[ln.code, ln.description, *[_f(ln.rise_and_fall.get(i)) for i in RF_INDICES]] for ln in lines],
          [10, 48, *[12] * len(RF_INDICES)], {get_column_letter(c): "0.0%" for c in range(3, len(RF_INDICES) + 3)})
    res = summary(p.model, p.sor())
    from .results import TOTAL_FIELDS
    sheet(wb.create_sheet(), "Summary", ["Measure", "Value", "Unit"],
          [["Project", meta.get("name", ""), ""], ["Client", meta.get("client", ""), ""]] +
          [[label, res["totals"].get(f), unit] for f, label, unit in TOTAL_FIELDS],
          [40, 20, 10], {"B": "#,##0.00"})
    per = res["periods"]
    t = p.model.tables["Period"]
    sheet(wb.create_sheet(), "Periods", ["Period", "Label", "Phase", "Volume (bcm)", "Total Cost (AUD)"],
          [[k, t.texts["label"][i], t.texts["phase"][i], per.get("volume", {}).get(k),
            per.get("total_cost", {}).get(k)] for i, k in enumerate(t.keys)],
          [10, 16, 14, 18, 20], {"D": "#,##0", "E": "#,##0"})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

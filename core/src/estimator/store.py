"""The project file (.estimator): one SQLite database per project.

What it holds
- the working copy: every input row, the Schedule of Rates and every override;
- versions: frozen snapshots with a status (Draft, In Review, Issued), a content hash
  and the key results at the time, so any two can be compared without recalculating;
- the audit trail: every change, who made it, when and why. It is append-only:
  database triggers refuse any update or deletion, and an issued version cannot change.

Every change goes through Project, which updates the file and the model in one step,
so the model on screen is always the model in the file and every value is current.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import math
import os
import socket
import sqlite3
import time
import zlib
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from . import __version__ as APP_VERSION
from .checks import run_checks
from .domain.project import CROSS, build_model, derive_refs, load_project
from .engine import Model
from .engine.runtime import Override
from .migrations import upgrade_document
from .results import summary
from .safety import Backups, file_safety

SCHEMA_VERSION = 4

STATUSES = ("Draft", "In Review", "Issued")
LOCK_STALE_AFTER = timedelta(minutes=30)  # an open window renews its lock every few minutes
LOCK_RENEW_AFTER = timedelta(minutes=5)

# Changes to these alter which rows exist, so the model is rebuilt from the file.
# Blocks are left out: a number typed on a block never changes which rows exist (its fleet, a reference, does),
# and blocks are edited all the time in the Model View, so those edits stay incremental.
STRUCTURAL_ENTITIES = {"Period"} | {lent for (_, lent, _, _) in CROSS.values()} - {"Block"}
STRUCTURAL_FIELDS = {("Labour", "start_period"), ("Labour", "end_period"),
                     ("IndirectItem", "start_period"), ("IndirectItem", "end_period"),
                     ("EstablishmentItem", "period_number")}

DDL = """
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS row (
    entity TEXT NOT NULL, key TEXT NOT NULL, position INTEGER NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY (entity, key));
CREATE TABLE IF NOT EXISTS sor_item (code TEXT PRIMARY KEY, position INTEGER NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS override (
    entity TEXT NOT NULL, field TEXT NOT NULL, key TEXT NOT NULL, value REAL NOT NULL,
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0), author TEXT NOT NULL, set_at TEXT NOT NULL,
    PRIMARY KEY (entity, field, key));
CREATE TABLE IF NOT EXISTS version (
    number INTEGER PRIMARY KEY, label TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
    author TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', content_hash TEXT NOT NULL,
    issued_at TEXT, issued_by TEXT, snapshot BLOB NOT NULL, results BLOB NOT NULL, checks BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, author TEXT NOT NULL, action TEXT NOT NULL,
    entity TEXT NOT NULL DEFAULT '', field TEXT NOT NULL DEFAULT '', key TEXT NOT NULL DEFAULT '',
    old TEXT, new TEXT, reason TEXT NOT NULL DEFAULT '');
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
    BEGIN SELECT RAISE(ABORT, 'The audit trail cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
    BEGIN SELECT RAISE(ABORT, 'The audit trail cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS version_issued_frozen BEFORE UPDATE ON version WHEN OLD.status = 'Issued'
    BEGIN SELECT RAISE(ABORT, 'An issued version cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS version_no_delete BEFORE DELETE ON version
    BEGIN SELECT RAISE(ABORT, 'Versions cannot be deleted'); END;
"""


class ProjectError(ValueError):
    pass


class LockedError(ProjectError):
    def __init__(self, holder: dict):
        super().__init__(f"Open by {holder.get('user')} on {holder.get('host')} since {holder.get('at')}")
        self.holder = holder


def parse_number(value) -> float:
    """A number typed in either convention: 1234.5, 1,234.5, 1234,5 or 1.234,5."""
    if isinstance(value, int | float):
        return float(value)
    t = str(value).strip().replace(" ", "").replace("\u00a0", "")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif t.count(",") == 1:
        t = t.replace(",", ".")
    elif t.count(",") > 1:
        t = t.replace(",", "")
    return float(t)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "unknown"


def _cell(v) -> str | None:
    """A cell's value as the audit trail keeps it (as canonical() would write it, numbers quickly)."""
    if v is None:
        return None
    if isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v):
        return repr(v)
    return canonical(v)


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def content_hash(document: dict) -> str:
    return hashlib.sha256(canonical(document).encode("utf-8")).hexdigest()


def _pack(obj) -> bytes:
    return zlib.compress(canonical(obj).encode("utf-8"), 6)


def _unpack(b: bytes):
    return json.loads(zlib.decompress(b).decode("utf-8"))


class Project:
    """An open project file. Use Project.create or Project.open."""

    def __init__(self, path: Path, db: sqlite3.Connection, read_only: bool, author: str):
        self.path = path
        self.db = db
        self.read_only = read_only
        self.author = author
        self.model: Model = build_model()
        # Undo and redo for this session, as in Excel: each entry is a list of steps that put back what changed.
        self._undo: list[dict] = []
        self._redo: list[dict] = []
        self._replaying = False
        self._group: list | None = None
        self._replayed: list = []
        self._lock_seen = 0.0
        self._reload()
        # A copy on this computer when the project opens, then every few minutes while it changes.
        self.backups = None if read_only else Backups(path)
        if self.backups:
            self.backups.start()

    # Opening and closing ------------------------------------------------------------
    @classmethod
    def create(cls, path: str | Path, document: dict, author: str | None = None) -> Project:
        path = Path(path)
        if path.exists():
            raise ProjectError(f"{path.name} already exists")
        author = author or _user()
        db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        db.executescript(DDL)
        with _tx(db):
            meta = dict(document.get("meta", {}))
            meta.update(schema_version=SCHEMA_VERSION, created_with=APP_VERSION, created_at=_now(),
                        created_by=author)
            for k, v in meta.items():
                db.execute("INSERT INTO meta VALUES (?, ?)", (k, json.dumps(v)))
            for ent, rows in document.get("data", {}).items():
                for pos, r in enumerate(rows):
                    r = {**r, "key": str(r.get("key", ent))}
                    db.execute("INSERT INTO row VALUES (?, ?, ?, ?)", (ent, r["key"], pos, canonical(r)))
            for pos, item in enumerate(document.get("sor", [])):
                db.execute("INSERT INTO sor_item VALUES (?, ?, ?)", (item["code"], pos, canonical(item)))
            for o in document.get("overrides", []):
                db.execute("INSERT INTO override VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (o["entity"], o["field"], o["key"], o["value"], o["reason"], o["author"], o["set_at"]))
            _audit(db, author, "create", reason=f"Project created: {meta.get('name', path.stem)}")
        db.close()
        return cls.open(path, author=author)

    @classmethod
    def open(cls, path: str | Path, author: str | None = None, read_only: bool = False) -> Project:
        path = Path(path)
        if not path.exists():
            raise ProjectError(f"{path} does not exist")
        author = author or _user()
        if not read_only:
            _take_lock(path, author)
        try:
            db = sqlite3.connect(path if not read_only else f"file:{path}?mode=ro", isolation_level=None,
                                 uri=read_only, check_same_thread=False)
            if not read_only:
                db.executescript(DDL)
            version = json.loads(db.execute("SELECT value FROM meta WHERE name='schema_version'").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise ProjectError(f"{path.name} was saved by a newer Estimator (file format {version}); "
                                   "update Estimator to open it")
            if version < SCHEMA_VERSION and not read_only:
                _migrate(db, version)
            return cls(path, db, read_only, author)
        except Exception:
            if "db" in locals():
                db.close()
            if not read_only:
                _release_lock(path, author)
            raise

    def close(self) -> None:
        if self.backups:
            self.backups.wait()
        if not self.read_only:
            self._compact()
        self.db.close()
        if not self.read_only:
            _release_lock(self.path, self.author)

    def _compact(self) -> None:
        """Give back the space of deleted data when it is more than a quarter of a sizeable file."""
        try:
            pages = self.db.execute("PRAGMA page_count").fetchone()[0]
            free = self.db.execute("PRAGMA freelist_count").fetchone()[0]
            if pages > 2000 and free > pages / 4:
                self.db.execute("VACUUM")
        except sqlite3.Error:
            pass

    def __enter__(self) -> Project:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # Reading --------------------------------------------------------------------------
    @property
    def meta(self) -> dict:
        return {k: json.loads(v) for k, v in self.db.execute("SELECT name, value FROM meta")}

    def data(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for ent, d in self.db.execute("SELECT entity, data FROM row ORDER BY entity, position"):
            out.setdefault(ent, []).append(json.loads(d))
        return out

    def sor(self) -> list[dict]:
        return [json.loads(d) for (d,) in self.db.execute("SELECT data FROM sor_item ORDER BY position")]

    def overrides(self) -> list[dict]:
        cols = ("entity", "field", "key", "value", "reason", "author", "set_at")
        return [dict(zip(cols, r, strict=True)) for r in
                self.db.execute(f"SELECT {', '.join(cols)} FROM override ORDER BY entity, field, key")]

    def document(self) -> dict:
        """The whole working copy as one dictionary: what a version freezes."""
        meta = {k: v for k, v in self.meta.items() if k not in ("created_at", "created_by", "created_with")}
        return {"meta": meta, "data": self.data(), "sor": self.sor(), "overrides": self.overrides()}

    def audit(self, limit: int = 500, entity: str | None = None, key: str | None = None) -> list[dict]:
        q, args = "SELECT id, at, author, action, entity, field, key, old, new, reason FROM audit", []
        cond = []
        if entity:
            cond.append("entity = ?")
            args.append(entity)
        if key:
            cond.append("key = ?")
            args.append(key)
        if cond:
            q += " WHERE " + " AND ".join(cond)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        cols = ("id", "at", "author", "action", "entity", "field", "key", "old", "new", "reason")
        return [dict(zip(cols, r, strict=True)) for r in self.db.execute(q, args)]

    # Changing ---------------------------------------------------------------------------
    def _checked(self, entity: str, key: str, field: str, value):
        """The value an input would take, after the same checks as typing it; raises if it is refused."""
        spec = self.model.schema[entity]
        f = spec.fields.get(field)
        if f is None:
            raise ProjectError(f"{entity} has no field '{field}'")
        if f.kind == "calc":
            raise ProjectError(f"{entity}.{field} is calculated: set an override with a reason instead")
        if f.derived or (entity in CROSS and f.kind == "ref"):
            raise ProjectError(f"{entity}.{field} is filled in from other rows and cannot be typed")
        if isinstance(value, str) and not value.strip():
            value = None
        if f.kind == "ref" and value not in (None, ""):
            value = str(value).strip()
            if not self.db.execute("SELECT 1 FROM row WHERE entity=? AND key=?", (f.target, value)).fetchone():
                raise ProjectError(f"{f.label or field}: {f.target} has no row '{value}'")
        if f.kind == "text" and f.choices and value not in (None, ""):
            match = [c for c in f.choices if c.casefold() == str(value).strip().casefold()]
            if not match:
                raise ProjectError(f"{f.label or field} must be one of: {', '.join(f.choices)}")
            value = match[0]
        if f.kind == "input" and value not in (None, ""):
            try:
                value = parse_number(value)
            except (TypeError, ValueError) as exc:
                raise ProjectError(f"{f.label or field} needs a number, not '{value}'") from exc
        return f, value

    def set_value(self, entity: str, key: str, field: str, value, reason: str = "") -> None:
        """Change one input of one row. The model is updated in the same step."""
        self._writable()
        f, value = self._checked(entity, key, field, value)
        row = self._row(entity, key)
        old = row.get(field)
        row[field] = value
        with _tx(self.db):
            self.db.execute("UPDATE row SET data = ? WHERE entity = ? AND key = ?", (canonical(row), entity, key))
            _audit(self.db, self.author, "input", entity, field, key, old, value, reason)
        self._record(f"{entity} {key} {f.label or field}", [("values", [(entity, key, field, old)])])
        # Text and references can change which rows add up where: they are patched in place where the derived
        # references can follow, else the whole model is rebuilt.
        if entity in STRUCTURAL_ENTITIES or (entity, field) in STRUCTURAL_FIELDS:
            self._reload()
        elif f.kind in ("text", "ref"):
            self._patch_words([(entity, key, field, value)], reason)
        else:
            self.model.set_input(entity, key, field, value, self.author, reason)

    def _patch_words(self, changes: list[tuple[str, str, str, object]], reason: str) -> None:
        """Put changed text and references into the model, and the derived references that read them
        (a block's fleet decides its schedule lines' fleet by period), without rebuilding the model."""
        from .domain.project import DERIVED_REFS
        m = self.model
        touched: dict[str, set[int]] = {}
        for entity, key, field, value in changes:
            moved = []
            if entity == "Block" and field == "fleet":
                # Overrides typed on the block follow it to its new fleet's line of Block by Fleet.
                for (e, f), ovs in m.overrides.items():
                    if e == "Block" and key in ovs:
                        line = home_line(m, e, key, f)
                        if line:
                            m.overrides.get((line[0], f), {}).pop(line[1], None)
                            m._mark((line[0], f))
                        rule = m.compiler.rules.get(("Block", f))
                        if rule and rule.rule.text.split("=", 1)[-1].strip() == f"home.{f}":
                            moved.append((f, ovs[key]))
            m.set_input(entity, key, field, value, self.author, reason)
            if moved:
                # The new home line exists once its row is known: Block by Fleet holds every block x fleet.
                t = m.tables["Block"]
                new_line = f"{key}|{t.ref_keys['fleet'][t.index[key]]}"
                if new_line in m.tables["BlockFleet"].index:
                    for f, ov in moved:
                        m.overrides.setdefault(("BlockFleet", f), {})[new_line] = ov
                        m._mark(("BlockFleet", f))
            if entity in DERIVED_REFS:
                touched.setdefault(entity, set()).add(m.tables[entity].index[key])
            for ent2, refs in DERIVED_REFS.items():
                spec2 = m.schema[ent2]
                t2 = m.tables[ent2]
                for how in refs.values():
                    via = None
                    if how[0] == "via" and spec2.fields[how[1]].target == entity and how[2] == field:
                        via = how[1]
                    elif how[0] == "own_or_via" and spec2.fields[how[2]].target == entity and how[3] == field:
                        via = how[2]
                    if via:
                        col = t2.ref_keys[via]
                        touched.setdefault(ent2, set()).update(i for i, k in enumerate(col) if k == key)

        def lookup(target: str, k: str, fld: str):
            t = m.tables[target]
            i = t.index.get(k)
            if i is None:
                return None
            if fld in t.ref_keys:
                return t.ref_keys[fld][i]
            return t.texts[fld][i] if fld in t.texts else None

        for ent2, rows in touched.items():
            t2 = m.tables[ent2]
            spec2 = m.schema[ent2]
            names = DERIVED_REFS[ent2]
            for i in rows:
                r = {"key": t2.keys[i], **{n: t2.ref_keys[n][i] for n in t2.ref_keys},
                     **{n: t2.texts[n][i] for n in t2.texts}}
                for n in names:
                    r.pop(n, None)
                d = derive_refs(ent2, r, lookup)
                for n in names:
                    if n in t2.ref_keys and t2.ref_keys[n][i] != (d.get(n) or ""):
                        t2.ref_keys[n][i] = d.get(n) or ""
                        m._mark((ent2, n))


    def set_values(self, changes: list[tuple[str, str, str, object]], reason: str = "") -> int:
        """Change many inputs in one step (a paste or a cleared range): every value is checked first and
        nothing changes unless all are accepted. Returns how many values changed."""
        self._writable()
        problems: list[str] = []
        checked: list[tuple[str, str, str, object]] = []
        structural = False
        for entity, key, field, value in changes:
            try:
                _f, v = self._checked(entity, key, field, value)
                self._row(entity, key)
                checked.append((entity, key, field, v))
                if entity in STRUCTURAL_ENTITIES or (entity, field) in STRUCTURAL_FIELDS:
                    structural = True
            except ProjectError as exc:
                problems.append(f"{entity}[{key}].{field}: {exc}")
        if problems:
            more = f" and {len(problems) - 5} more" if len(problems) > 5 else ""
            raise ProjectError("Nothing was changed. " + "; ".join(problems[:5]) + more)
        rows: dict[tuple[str, str], dict] = {}
        olds: list[tuple[str, str, str, object]] = []
        n = 0
        with _tx(self.db):
            for entity, key, field, v in checked:
                row = rows.setdefault((entity, key), self._row(entity, key))
                old = row.get(field)
                if old == v:
                    continue
                row[field] = v
                olds.append((entity, key, field, old))
                n += 1
                _audit(self.db, self.author, "input", entity, field, key, old, v, reason)
            for (entity, key), row in rows.items():
                self.db.execute("UPDATE row SET data = ? WHERE entity = ? AND key = ?", (canonical(row), entity, key))
        if n:
            # Numbers only: recalculate what depends on them, as one typed value does. Text and references
            # can change which rows add up where, so then the whole model is rebuilt.
            if structural:
                self._reload()
            else:
                words = []
                for entity, key, field, _ in olds:
                    v = rows[(entity, key)].get(field)
                    if self.model.schema[entity].fields[field].kind in ("text", "ref"):
                        words.append((entity, key, field, v))
                    else:
                        self.model.set_input(entity, key, field, v, self.author, reason)
                if words:
                    self._patch_words(words, reason)
            self._record(reason or f"{n} cells", [("values", olds)])
        return n

    def add_row(self, entity: str, row: dict, reason: str = "", position: int | None = None) -> None:
        """Add a row at the end of its table, or at position (the undo of a delete puts it back where it was)."""
        self._writable()
        if entity in CROSS or self.model.schema[entity].singleton:
            raise ProjectError(f"Rows of {entity} are not added directly")
        key = str(row.get("key", "")).strip()
        if not key:
            raise ProjectError("A new row needs a key")
        if self.db.execute("SELECT 1 FROM row WHERE entity=? AND key=?", (entity, key)).fetchone():
            raise ProjectError(f"{entity} already has a row '{key}'")
        pos = self.db.execute("SELECT coalesce(max(position), -1) + 1 FROM row WHERE entity=?", (entity,)).fetchone()[0]
        at = None
        if position is not None and position < pos:
            at = self.db.execute("SELECT count(*) FROM row WHERE entity=? AND position < ?",
                                 (entity, position)).fetchone()[0]
            pos = position
        with _tx(self.db):
            if at is not None:
                self.db.execute("UPDATE row SET position = position + 1 WHERE entity=? AND position >= ?", (entity, pos))
            self.db.execute("INSERT INTO row VALUES (?, ?, ?, ?)", (entity, key, pos, canonical({**row, "key": key})))
            _audit(self.db, self.author, "add_row", entity, "", key, None, row, reason)
        if not self._rows_in_place(entity, [{**row, "key": key}], [], at=at):
            self._reload()
        self._record(f"Add {entity} {key}", [("delete_row", entity, key)])

    def delete_row(self, entity: str, key: str, reason: str) -> None:
        self._writable()
        if not reason.strip():
            raise ProjectError("Deleting a row needs a reason")
        row = self._row(entity, key)
        users = self._rows_referring_to(entity, key)
        if users:
            raise ProjectError(f"{entity} '{key}' is still used by {', '.join(users[:5])}"
                               + (f" and {len(users) - 5} more" if len(users) > 5 else ""))
        pos = self.db.execute("SELECT position FROM row WHERE entity=? AND key=?", (entity, key)).fetchone()
        ovs = [o for o in self.overrides() if o["entity"] == entity and o["key"] == key]
        with _tx(self.db):
            self.db.execute("DELETE FROM row WHERE entity=? AND key=?", (entity, key))
            self.db.execute("DELETE FROM override WHERE entity=? AND key=?", (entity, key))
            _audit(self.db, self.author, "delete_row", entity, "", key, row, None, reason)
        if not self._rows_in_place(entity, [], [key]):
            self._reload()
        self._record(f"Delete {entity} {key}", [("add_row", entity, row, pos[0] if pos else None, ovs)])

    def delete_rows(self, entity: str, keys: list[str], reason: str) -> int:
        """Delete several rows in one step: one check, one recalculation and one Ctrl+Z.
        Nothing is deleted unless every row can be."""
        self._writable()
        if not reason.strip():
            raise ProjectError("Deleting a row needs a reason")
        keys = list(dict.fromkeys(keys))
        if len(keys) == 1:
            self.delete_row(entity, keys[0], reason)
            return 1
        gone = set(keys)
        rows, problems = {}, []
        for k in keys:
            rows[k] = self._row(entity, k)
            users = [f"{ent} {rk}" for ent, rk in self._referrers(entity, k) if not (ent == entity and rk in gone)]
            if users:
                problems.append(f"{entity} '{k}' is still used by {', '.join(users[:3])}"
                                + (f" and {len(users) - 3} more" if len(users) > 3 else ""))
        if problems:
            raise ProjectError("Nothing was deleted. " + "; ".join(problems[:5])
                               + (f" and {len(problems) - 5} more" if len(problems) > 5 else ""))
        pos = dict(self._rows_in("key, position", entity, keys))
        all_ovs = [o for o in self.overrides() if o["entity"] == entity and o["key"] in gone]
        with _tx(self.db):
            for k in keys:
                self.db.execute("DELETE FROM row WHERE entity=? AND key=?", (entity, k))
                self.db.execute("DELETE FROM override WHERE entity=? AND key=?", (entity, k))
                _audit(self.db, self.author, "delete_row", entity, "", k, rows[k], None, reason)
        if not self._rows_in_place(entity, [], keys):
            self._reload()
        self._record(f"Delete {len(keys)} rows of {entity}",
                     [("add_row", entity, rows[k], pos.get(k), [o for o in all_ovs if o["key"] == k]) for k in keys])
        return len(keys)

    def set_schedule(self, changes: list[tuple], reason: str) -> dict:
        """Set the scheduled volume of blocks by period, as typed or pasted in the Model View or read from a
        client schedule: a new block and period adds a row, zero takes it out, anything else changes it.
        Every cell is audited; one recalculation and one Ctrl+Z for all of them. Only the rows that change
        are written and the model is patched in place, so a large schedule changes as quickly as a small one.
        A change can name a fleet (block, period, volume, fleet): it then reaches only the rows loaded by that
        fleet, as the Model View's row for a block with another fleet; no fleet means the block's own."""
        self._writable()
        m = self.model
        bq = m.tables["BlockQuantity"]
        own = _texts_of(m, "Block", "fleet")
        row_fleet = _texts_of(m, "BlockQuantity", "fleet")
        bi_of = bq.refs["block"]

        def fleet_of(i: int) -> str:
            f = row_fleet[i]
            b = bi_of[i]
            return "" if not f or (b >= 0 and f == own[b]) else f
        changes = [(c[0], c[1], c[2], c[3] if len(c) > 3 and c[3] else "") for c in changes]
        home = {b: own[m.tables["Block"].index[b]] for b, *_ in changes if b in m.tables["Block"].index}
        changes = [(b, p, v, "" if f == home.get(b) else f) for b, p, v, f in changes]
        blocks, periods = m.tables["Block"].index, m.tables["Period"].index
        problems = [f"no block '{b}'" for b, _, _, _ in changes if b not in blocks][:3] + \
                   [f"no period '{p}'" for _, p, _, _ in changes if p not in periods][:3]
        if problems:
            raise ProjectError("Nothing was changed: " + "; ".join(problems))
        # The rows already there for the blocks and periods changed, found with numpy over the whole schedule.
        m.calculate()
        np_ = len(periods) + 1
        codes = np.asarray(bq.refs["block"], dtype=np.int64) * np_ + np.asarray(bq.refs["period"], dtype=np.int64)
        want = np.array([blocks[b] * np_ + periods[p] for b, p, _, _ in changes], dtype=np.int64)
        where: dict[tuple[str, str, str], list[str]] = {}
        for i in np.nonzero(np.isin(codes, want))[0]:
            where.setdefault((bq.ref_keys["block"][i], bq.ref_keys["period"][i], fleet_of(i)), []).append(bq.keys[i])
        vol = bq.numbers["volume"]
        taken = set(bq.index)
        add: list[dict] = []
        remove: list[str] = []
        values: list[tuple[str, float, float | None]] = []
        for b, p, v, f in changes:
            v = float(v or 0)
            at = [k for k in where.get((b, p, f), []) if k not in remove]
            # Several rows for one block and period become one: the first holds the volume, the rest go.
            remove += at[1:]
            if at:
                old = None if len(at) > 1 or np.isnan(vol[bq.index[at[0]]]) else float(vol[bq.index[at[0]]])
                if v == 0:
                    remove.append(at[0])
                elif old != v:
                    values.append((at[0], v, old))
            elif v != 0:
                hit = [r for r in add if r["block"] == b and r["period"] == p and r.get("fleet", "") == f]
                if hit:
                    hit[0]["volume"] = v
                    continue
                key, n = f"{b}|{p}", 0
                while key in taken:
                    n += 1
                    key = f"{b}|{p}|{n}"
                taken.add(key)
                add.append({"key": key, "block": b, "period": p, "volume": v} | ({"fleet": f} if f else {}))
        if not (add or remove or values):
            return {"added": 0, "changed": 0, "removed": 0}
        self._patch("BlockQuantity", add, remove, [(k, "volume", v, old) for k, v, old in values], reason,
                    "Schedule: {n} {cells}")
        return {"added": len(add), "changed": len(values), "removed": len(remove)}

    def split_by_design(self, block: str, parts: list[tuple[str, float]], reason: str = "") -> list[str]:
        """Blast one block with several designs, as the spreadsheet's design shares (BD1%..BD3%): the block keeps
        the first design and its share; each other design gets a block of its own ("block~design") with the same
        physicals and its share of the schedule, the block model volume and the pre-split wall. Every figure
        that depends on the design (holes, explosive, drill hours by pattern and period) is then exact.
        One step to undo."""
        self._writable()
        m = self.model
        if block not in m.tables["Block"].index:
            raise ProjectError(f"No block '{block}'")
        patterns = m.tables["BlastPattern"].index
        parts = [(str(p).strip(), float(sh)) for p, sh in parts if str(p).strip() and float(sh) > 0]
        bad = [p for p, _ in parts if p not in patterns]
        if bad:
            raise ProjectError(f"No blast pattern '{bad[0]}'")
        if len(parts) < 2 or len({p for p, _ in parts}) != len(parts):
            raise ProjectError("Give at least two different designs, each with its share")
        total = sum(sh for _, sh in parts)
        parts = [(p, sh / total) for p, sh in parts]
        row = self._row("Block", block)
        taken = set(m.tables["Block"].index)
        pos = self.db.execute("SELECT position FROM row WHERE entity='Block' AND key=?", (block,)).fetchone()[0]
        scaled = ("source_volume", "presplit_area")
        bq = m.tables["BlockQuantity"]
        mine = [bq.keys[i] for i in np.nonzero(np.asarray(bq.refs["block"]) == m.tables["Block"].index[block])[0]]
        sched = {k: json.loads(d) for k, d in self._rows_in("key, data", "BlockQuantity", mine)}
        made = []
        with self.undo_group(f"Split {block} by blast design"):
            first, share0 = parts[0]
            changes = [("Block", block, "blast_pattern", first)] + \
                [("Block", block, f, row[f] * share0) for f in scaled if isinstance(row.get(f), (int, float))]
            self.set_values(changes, reason)
            add = []
            for j, (pat, sh) in enumerate(parts[1:], start=1):
                key = f"{block}~{pat}"
                n = 1
                while key in taken:
                    n += 1
                    key = f"{block}~{pat}~{n}"
                taken.add(key)
                new = {**row, "key": key, "blast_pattern": pat}
                for f in scaled:
                    if isinstance(row.get(f), (int, float)):
                        new[f] = row[f] * sh
                self.add_row("Block", new, reason, position=pos + j)
                made.append(key)
                for k, d in sched.items():
                    if isinstance(d.get("volume"), (int, float)):
                        add.append({**d, "key": f"{k}~{pat}" if f"{k}~{pat}" not in bq.index else f"{k}~{key}",
                                    "block": key, "volume": d["volume"] * sh})
            values = [(k, "volume", d["volume"] * share0, d["volume"]) for k, d in sched.items()
                      if isinstance(d.get("volume"), (int, float))]
            self._patch("BlockQuantity", add, [], values, reason, "Schedule: {n} {cells}")
        return made

    def _patch(self, entity: str, add: list[dict], remove: list[str], values: list[tuple], reason: str,
               label: str) -> None:
        """Add, take out and change rows of a table nothing points to, in the file and in the model, without
        rebuilding either. values are (key, field, new, old). One audit line per change, one Ctrl+Z."""
        m = self.model
        gone = []
        if remove:
            got = {k: (pos, json.loads(d)) for k, pos, d in
                   self._rows_in("key, position, data", entity, remove)}
            gone = [got[k][1] for k in remove if k in got]
        rows = {}
        if values:
            rows = {k: json.loads(d) for k, d in self._rows_in("key, data", entity, list({k for k, *_ in values}))}
        pos = self.db.execute("SELECT coalesce(max(position), -1) + 1 FROM row WHERE entity=?", (entity,)).fetchone()[0]
        # Written in bulk: a whole schedule (a hundred thousand cells) is one transaction of a few statements.
        at, who, why = _now(), self.author, reason or ""
        for k, f, v, _old in values:
            if k in rows:
                rows[k][f] = v
        with _tx(self.db):
            self.db.executemany("DELETE FROM row WHERE entity=? AND key=?", [(entity, k) for k in remove])
            self.db.executemany("DELETE FROM override WHERE entity=? AND key=?", [(entity, k) for k in remove])
            self.db.executemany("UPDATE row SET data=? WHERE entity=? AND key=?",
                                [(canonical(rows[k]), entity, k) for k in {k for k, *_ in values if k in rows}])
            self.db.executemany("INSERT INTO row VALUES (?, ?, ?, ?)",
                                [(entity, r["key"], pos + i, canonical(r)) for i, r in enumerate(add)])
            self.db.executemany(
                "INSERT INTO audit (at, author, action, entity, field, key, old, new, reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(at, who, "delete_row", entity, "", r["key"], canonical(r), None, why) for r in gone]
                + [(at, who, "set_value", entity, f, k, _cell(old), _cell(v), why) for k, f, v, old in values if k in rows]
                + [(at, who, "add_row", entity, "", r["key"], None, canonical(r), why) for r in add])
        m.drop_rows(entity, remove)

        def lookup(target: str, key: str, field: str):
            t = m.tables[target]
            i = t.index.get(key)
            if i is None:
                return None
            if field in t.ref_keys:
                return t.ref_keys[field][i]
            return t.texts[field][i] if field in t.texts else None

        m.append_rows(entity, [derive_refs(entity, r, lookup) for r in add])
        by_field: dict[str, tuple[list[str], list]] = {}
        for k, f, v, _old in values:
            got = by_field.setdefault(f, ([], []))
            got[0].append(k)
            got[1].append(v)
        for f, (ks, vs) in by_field.items():
            m.set_inputs(entity, f, ks, vs)
        n = len(add) + len(remove) + len(values)
        self._record(label.format(n=n, cells="cell" if n == 1 else "cells"),
                     [("patch", entity, gone, [r["key"] for r in add], [(k, f, old, v) for k, f, v, old in values], label)])

    def set_override(self, entity: str, key: str, field: str, value: float, reason: str) -> None:
        self._writable()
        before = self._override(entity, key, field)
        line = home_line(self.model, entity, key, field)
        if line:
            self.model.set_override(line[0], line[1], field, value, reason, self.author)
        self.model.set_override(entity, key, field, value, reason, self.author)  # validates
        o = self.model.overrides[(entity, field)][key]
        with _tx(self.db):
            self.db.execute("INSERT OR REPLACE INTO override VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (entity, field, key, o.value, o.reason, o.author, o.set_at))
            _audit(self.db, self.author, "override", entity, field, key, None, value, reason)
        self._record(f"Override {entity} {key} {field}", [("override", entity, key, field, before)])

    def remove_override(self, entity: str, key: str, field: str, reason: str = "") -> None:
        self._writable()
        before = self._override(entity, key, field)
        with _tx(self.db):
            self.db.execute("DELETE FROM override WHERE entity=? AND field=? AND key=?", (entity, field, key))
            _audit(self.db, self.author, "remove_override", entity, field, key, None, None, reason)
        line = home_line(self.model, entity, key, field)
        if line and line[1] in self.model.overrides.get((line[0], field), {}):
            self.model.remove_override(line[0], line[1], field, self.author, reason)
        self.model.remove_override(entity, key, field, self.author, reason)
        if before:
            self._record(f"Remove override {entity} {key} {field}", [("override", entity, key, field, before)])

    def set_sor(self, items: list[dict], reason: str = "") -> None:
        self._writable()
        before = self.sor()
        codes = [i.get("code") for i in items]
        if any(not c for c in codes) or len(set(codes)) != len(codes):
            raise ProjectError("Every Schedule of Rates item needs a unique code")
        with _tx(self.db):
            self.db.execute("DELETE FROM sor_item")
            for pos, item in enumerate(items):
                self.db.execute("INSERT INTO sor_item VALUES (?, ?, ?)", (item["code"], pos, canonical(item)))
            _audit(self.db, self.author, "schedule_of_rates", "ScheduleOfRates", "", "", None,
                   f"{len(items)} items", reason)
        self._record("Schedule of Rates", [("sor", before)])

    def set_meta(self, name: str, value, reason: str = "") -> None:
        self._writable()
        if name in ("schema_version", "created_at", "created_by", "created_with"):
            raise ProjectError(f"'{name}' cannot be changed")
        old = self.meta.get(name)
        with _tx(self.db):
            self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (name, json.dumps(value)))
            _audit(self.db, self.author, "project_setting", "Project", name, "", old, value, reason)
        self._record(f"Project {name}", [("meta", name, old)])

    def replace_entity(self, entity: str, rows: list[dict], reason: str) -> None:
        """Replace every row of an entity at once (used by imports and the calendar)."""
        self._writable()
        before = self.data().get(entity, [])
        with _tx(self.db):
            self.db.execute("DELETE FROM row WHERE entity=?", (entity,))
            for pos, r in enumerate(rows):
                self.db.execute("INSERT INTO row VALUES (?, ?, ?, ?)", (entity, str(r["key"]), pos, canonical(r)))
            _audit(self.db, self.author, "replace_rows", entity, "", "", None, f"{len(rows)} rows", reason)
        self._reload()
        self._record(f"Replace {entity}", [("replace", entity, before)])

    # Versions -------------------------------------------------------------------------
    def save_version(self, label: str, note: str = "") -> dict:
        self._writable()
        if not label.strip():
            raise ProjectError("A version needs a label")
        doc = self.document()
        res = summary(self.model, doc["sor"])
        checks = [c.__dict__ for c in run_checks(self.model, doc["sor"])]
        number = self.db.execute("SELECT coalesce(max(number), 0) + 1 FROM version").fetchone()[0]
        h = content_hash(doc)
        with _tx(self.db):
            self.db.execute("INSERT INTO version (number, label, status, created_at, author, note, content_hash, "
                            "snapshot, results, checks) VALUES (?, ?, 'Draft', ?, ?, ?, ?, ?, ?, ?)",
                            (number, label.strip(), _now(), self.author, note, h, _pack(doc), _pack(res),
                             _pack(checks)))
            _audit(self.db, self.author, "save_version", "Version", "", str(number), None, label, note)
        return self.version(number)

    def set_version_status(self, number: int, status: str, reason: str = "") -> dict:
        self._writable()
        if status not in STATUSES:
            raise ProjectError(f"Status must be one of {', '.join(STATUSES)}")
        v = self.version(number)
        order = {s: i for i, s in enumerate(STATUSES)}
        if order[status] < order[v["status"]] and v["status"] == "Issued":
            raise ProjectError("An issued version cannot change")
        if status == "Issued":
            checks = _unpack(self.db.execute("SELECT checks FROM version WHERE number=?", (number,)).fetchone()[0])
            blocking = [c for c in checks if c["severity"] == "Blocking" and not c["passed"]]
            if blocking:
                raise ProjectError("Cannot issue: " + "; ".join(f"{c['code']} {c['title']}" for c in blocking))
            if content_hash(self.version_document(number)) != v["content_hash"]:
                raise ProjectError("The version's content does not match its hash")
        with _tx(self.db):
            if status == "Issued":
                self.db.execute("UPDATE version SET status=?, issued_at=?, issued_by=? WHERE number=?",
                                (status, _now(), self.author, number))
            else:
                self.db.execute("UPDATE version SET status=? WHERE number=?", (status, number))
            _audit(self.db, self.author, "version_status", "Version", "status", str(number), v["status"], status,
                   reason)
        return self.version(number)

    def versions(self) -> list[dict]:
        cols = ("number", "label", "status", "created_at", "author", "note", "content_hash", "issued_at", "issued_by")
        return [dict(zip(cols, r, strict=True)) for r in
                self.db.execute(f"SELECT {', '.join(cols)} FROM version ORDER BY number")]

    def version(self, number: int) -> dict:
        for v in self.versions():
            if v["number"] == number:
                return v
        raise ProjectError(f"There is no version {number}")

    def version_document(self, number: int) -> dict:
        r = self.db.execute("SELECT snapshot FROM version WHERE number=?", (number,)).fetchone()
        if not r:
            raise ProjectError(f"There is no version {number}")
        return upgrade_document(_unpack(r[0]), _field_names())

    def version_results(self, number: int) -> dict:
        r = self.db.execute("SELECT results FROM version WHERE number=?", (number,)).fetchone()
        if not r:
            raise ProjectError(f"There is no version {number}")
        return _unpack(r[0])

    def version_checks(self, number: int) -> list[dict]:
        r = self.db.execute("SELECT checks FROM version WHERE number=?", (number,)).fetchone()
        return _unpack(r[0]) if r else []

    def restore_version(self, number: int, reason: str) -> None:
        """Make a version the working copy again. The current working copy is kept as a new version first."""
        self._writable()
        if not reason.strip():
            raise ProjectError("Restoring a version needs a reason")
        doc = self.version_document(number)
        self.save_version(f"Before restoring version {number}", reason)
        with _tx(self.db):
            self.db.execute("DELETE FROM row")
            self.db.execute("DELETE FROM sor_item")
            self.db.execute("DELETE FROM override")
            for ent, rows in doc["data"].items():
                for pos, r in enumerate(rows):
                    self.db.execute("INSERT INTO row VALUES (?, ?, ?, ?)", (ent, str(r.get("key", ent)), pos,
                                                                             canonical(r)))
            for pos, item in enumerate(doc["sor"]):
                self.db.execute("INSERT INTO sor_item VALUES (?, ?, ?)", (item["code"], pos, canonical(item)))
            for o in doc["overrides"]:
                self.db.execute("INSERT INTO override VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (o["entity"], o["field"], o["key"], o["value"], o["reason"], o["author"],
                                 o["set_at"]))
            _audit(self.db, self.author, "restore_version", "Version", "", str(number), None, None, reason)
        self._reload()
        # A restored version is undone by restoring the version saved just before it, not step by step.
        self._undo.clear()
        self._redo.clear()

    def model_for_version(self, number: int) -> Model:
        return model_from_document(self.version_document(number))

    # Undo and redo ---------------------------------------------------------------------
    def undo_state(self) -> dict:
        return {"undo": self._undo[-1]["label"] if self._undo else None,
                "redo": self._redo[-1]["label"] if self._redo else None}

    @contextmanager
    def undo_group(self, label: str):
        """Record every change made inside as one step, so one Ctrl+Z undoes all of it."""
        if self._group is not None:
            yield
            return
        self._group = []
        try:
            yield
        finally:
            steps, self._group = self._group, None
            if steps:
                self._push(self._undo, {"label": label, "steps": steps})
                self._redo.clear()

    def undo(self) -> str:
        return self._step(self._undo, self._redo, "Undo")

    def redo(self) -> str:
        return self._step(self._redo, self._undo, "Redo")

    def _record(self, label: str, steps: list) -> None:
        if self._replaying:
            self._replayed += steps
            return
        if self._group is not None:
            self._group += steps
            return
        self._push(self._undo, {"label": label, "steps": steps})
        self._redo.clear()

    @staticmethod
    def _push(stack: list, entry: dict) -> None:
        stack.append(entry)
        del stack[:-200]

    def _step(self, source: list, target: list, word: str) -> str:
        self._writable()
        if not source:
            raise ProjectError(f"Nothing to {word.lower()}")
        entry = source.pop()
        self._replaying, self._replayed = True, []
        reason = f"{word}: {entry['label']}"
        try:
            # Steps are put back last first; each one records the step that reverses it.
            for step in reversed(entry["steps"]):
                self._apply(step, reason)
        except ProjectError:
            source.append(entry)
            raise
        finally:
            self._replaying = False
        self._push(target, {"label": entry["label"], "steps": list(self._replayed)})
        return entry["label"]

    def _apply(self, step: tuple, reason: str) -> None:
        kind = step[0]
        if kind == "values":
            self.set_values(list(step[1]), reason)
        elif kind == "override":
            _, entity, key, field, o = step
            if o is None:
                self.remove_override(entity, key, field, reason)
            else:
                self.set_override(entity, key, field, o["value"], o["reason"])
        elif kind == "delete_row":
            self.delete_row(step[1], step[2], reason)
        elif kind == "add_row":
            _, entity, row, pos, ovs = step
            self.add_row(entity, row, reason, position=pos)
            for o in ovs:
                self.set_override(entity, row["key"], o["field"], o["value"], o["reason"])
        elif kind == "sor":
            self.set_sor(step[1], reason)
        elif kind == "meta":
            _, name, old = step
            if old is None:
                current = self.meta.get(name)
                with _tx(self.db):
                    self.db.execute("DELETE FROM meta WHERE name=?", (name,))
                    # Every change is in the audit trail, the undo of a new setting included.
                    _audit(self.db, self.author, "project_setting", "Project", name, "", current, None, reason)
                self._replayed.append(("meta", name, current))
            else:
                self.set_meta(name, old, reason)
        elif kind == "replace":
            self.replace_entity(step[1], step[2], reason)
        elif kind == "patch":
            _, entity, add, remove, values, label = step
            self._patch(entity, add, remove, values, reason, label)

    def _override(self, entity: str, key: str, field: str) -> dict | None:
        r = self.db.execute("SELECT value, reason FROM override WHERE entity=? AND key=? AND field=?",
                            (entity, key, field)).fetchone()
        return {"value": r[0], "reason": r[1]} if r else None

    # Internals --------------------------------------------------------------------------
    def _writable(self) -> None:
        if self.read_only:
            raise ProjectError("This project is open read-only")
        self._check_lock()
        if self.backups:
            self.backups.touch()

    def _check_lock(self) -> None:
        """Before a change, make sure the lock is still this window's. A computer that slept for a long time
        may find that another computer has taken the project over (through a shared or synced folder):
        then this window turns read-only rather than write over the other's work."""
        now = time.monotonic()
        if now - self._lock_seen < 2:
            return
        self._lock_seen = now
        lp = _lock_path(self.path)
        try:
            holder = json.loads(lp.read_text(encoding="utf-8"))
        except FileNotFoundError:
            holder = None
        except (OSError, ValueError):
            return
        mine = holder is not None and holder.get("user") == self.author and \
            holder.get("host") == socket.gethostname() and holder.get("pid") in (None, os.getpid())
        if holder is None:
            with suppress(LockedError):
                _take_lock(self.path, self.author)
            return
        if not mine:
            self.read_only = True
            raise ProjectError(f"{self.path.name} was opened by {holder.get('user')} on {holder.get('host')} "
                               f"at {holder.get('at')}. This window is now read-only so the two do not write over "
                               "each other; close it and open the project again to see their changes.")

    def renew_lock(self) -> None:
        """Keep the lock fresh while the window is open, so a lock left by a computer that went away
        is known to be stale after LOCK_STALE_AFTER."""
        if self.read_only:
            return
        lp = _lock_path(self.path)
        try:
            holder = json.loads(lp.read_text(encoding="utf-8"))
            at = datetime.fromisoformat(holder["at"])
        except (OSError, ValueError, KeyError, TypeError):
            return
        if holder.get("host") == socket.gethostname() and holder.get("pid") in (None, os.getpid()) \
                and datetime.now(UTC) - at > LOCK_RENEW_AFTER:
            lp.write_text(json.dumps({**holder, "at": _now()}), encoding="utf-8")

    REVERTIBLE = ("input", "set_value", "override", "add_row", "delete_row")

    def revert(self, audit_id: int, reason: str = "") -> str:
        """Put back what one line of the audit trail changed, as a new change (audited, and undone with
        Ctrl+Z like any other). Refused when the cell has changed again since, so a later change is never
        lost without being seen."""
        self._writable()
        r = self.db.execute("SELECT action, entity, field, key, old, new FROM audit WHERE id=?", (audit_id,)).fetchone()
        if not r:
            raise ProjectError(f"No audit line {audit_id}")
        action, entity, field, key, old, new = r
        old = None if old is None else json.loads(old)
        new = None if new is None else json.loads(new)
        why = reason or f"Revert audit line {audit_id}"
        if action not in self.REVERTIBLE:
            raise ProjectError(f"A '{action.replace('_', ' ')}' line cannot be reverted from the audit trail")
        if action in ("input", "set_value"):
            now = self._row(entity, key).get(field)
            if now != new and not (isinstance(now, int | float) and isinstance(new, int | float)
                                   and abs(now - new) < 1e-12):
                raise ProjectError(f"{entity} {key} {field} has changed again since (now {now!r}); "
                                   "revert the later line first")
            self.set_value(entity, key, field, old, why)
            return f"{entity} {key} {field} put back to {old!r}"
        if action == "override":
            o = self._override(entity, key, field)
            if not o or abs(float(o["value"]) - float(new)) > 1e-12:
                raise ProjectError(f"The override on {entity} {key} {field} has changed since")
            self.remove_override(entity, key, field, why)
            return f"Override on {entity} {key} {field} removed"
        if action == "add_row":
            self.delete_row(entity, key, why)
            return f"{entity} {key} deleted"
        # delete_row: the row comes back, as it was.
        if self.db.execute("SELECT 1 FROM row WHERE entity=? AND key=?", (entity, key)).fetchone():
            raise ProjectError(f"{entity} {key} is there again")
        self.add_row(entity, old, why)
        return f"{entity} {key} added back"

    def file_safety(self) -> dict:
        return file_safety(self.path, self.backups)

    def _row(self, entity: str, key: str) -> dict:
        r = self.db.execute("SELECT data FROM row WHERE entity=? AND key=?", (entity, key)).fetchone()
        if not r:
            if self.model.schema[entity].singleton:
                return {"key": entity}
            raise ProjectError(f"{entity} has no row '{key}'")
        return json.loads(r[0])

    def _referrers(self, entity: str, key: str) -> list[tuple[str, str]]:
        """The (entity, key) of every typed row whose reference points to this row."""
        users = []
        for ent, spec in self.model.schema.entities.items():
            if ent in CROSS:
                continue
            for name, f in spec.fields.items():
                if f.kind == "ref" and f.target == entity:
                    users += [(ent, k) for k, rk in zip(self.model.tables[ent].keys,
                                                         self.model.tables[ent].ref_keys[name], strict=True)
                              if rk == key]
        return users

    def _rows_in_place(self, entity: str, add: list[dict], remove: list[str], at: int | None = None) -> bool:
        """Put added rows into the model (before row number at, else at the end) and take removed ones out,
        with the generated rows that go with them (a block's lines of Block by Fleet), without rebuilding the
        model. False when the change regroups the model (a period, a fleet...) and a rebuild is needed."""
        from .domain.project import DERIVED_REFS
        m = self.model
        spec = m.schema[entity]
        if entity in STRUCTURAL_ENTITIES or entity in CROSS or spec.singleton:
            return False
        crosses = [(name, lref, rent) for name, (lref, lent, _rref, rent) in CROSS.items() if lent == entity]
        if any(rent == entity for (_l, _le, _rr, rent) in CROSS.values()):
            return False

        def lookup(target: str, k: str, fld: str):
            t = m.tables[target]
            i = t.index.get(k)
            if i is None:
                return None
            if fld in t.ref_keys:
                return t.ref_keys[fld][i]
            return t.texts[fld][i] if fld in t.texts else None

        if remove:
            gone = set(remove)
            m.drop_rows(entity, remove, check=False)
            for name, lref, _rent in crosses:
                t = m.tables[name]
                m.drop_rows(name, [k for k, a in zip(t.keys, t.ref_keys[lref], strict=True) if a in gone], check=False)
        if add:
            rows = [derive_refs(entity, dict(r), lookup) for r in add]
            m.append_rows(entity, rows, at=at, check=False)
            for name, lref, rent in crosses:
                _l, _le, rref, _re = CROSS[name]
                others = m.tables[rent].keys
                new = [{"key": f"{r['key']}|{b}", lref: r["key"], rref: b} for r in rows for b in others]
                if name in DERIVED_REFS:
                    new = [derive_refs(name, x, lookup) for x in new]
                m.append_rows(name, new, at=None if at is None else at * len(others), check=False)
        touched = {entity} | {name for name, _l, _r in crosses}
        for ent2, s2 in m.schema.entities.items():
            for f, fs in s2.fields.items():
                if fs.kind == "ref" and fs.target in touched:
                    m.tables[ent2].refs.pop(f, None)
                    m._mark((ent2, f))
        return True

    def _rows_in(self, columns: str, entity: str, keys: list[str]) -> list[tuple]:
        """Rows of one table by key, read in chunks: SQLite takes a limited number of values in one query,
        and a schedule import can name a hundred thousand rows."""
        out: list[tuple] = []
        for i in range(0, len(keys), 900):
            part = keys[i:i + 900]
            out += self.db.execute(f"SELECT {columns} FROM row WHERE entity=? AND key IN "
                                   f"({','.join('?' * len(part))})", (entity, *part)).fetchall()
        return out

    def _rows_referring_to(self, entity: str, key: str) -> list[str]:
        return [f"{ent} {k}" for ent, k in self._referrers(entity, key)]

    def _reload(self) -> None:
        """Rebuild the model from the file. Used when rows are added, removed or regrouped."""
        self.model = model_from_document({"data": self.data(), "overrides": self.overrides()})
        # Singletons not yet stored get a row, so set_value can update them
        for ent in ("OperatingParameters", "MarkupSet"):
            if not self.db.execute("SELECT 1 FROM row WHERE entity=?", (ent,)).fetchone() and not self.read_only:
                self.db.execute("INSERT INTO row VALUES (?, ?, 0, ?)", (ent, ent, canonical({"key": ent})))


def _field_names() -> dict[str, set[str]]:
    return {name: set(e.fields) for name, e in build_model().schema.entities.items()}


def home_line(m: Model, entity: str, key: str, field: str) -> tuple[str, str] | None:
    """A block's load and haul figures are its own fleet's line of Block by Fleet: an override typed on the
    block is applied to that line too, so it flows on to hours and cost. None for any other cell."""
    if entity != "Block" or (entity, field) not in m.compiler.rules:
        return None
    if m.compiler.rules[(entity, field)].rule.text.split("=", 1)[-1].strip() != f"home.{field}":
        return None
    t = m.tables["Block"]
    i = t.index.get(key)
    fleet = t.ref_keys["fleet"][i] if i is not None else ""
    line = f"{key}|{fleet}"
    return ("BlockFleet", line) if fleet and line in m.tables["BlockFleet"].index else None


def _texts_of(m: Model, entity: str, name: str) -> list[str]:
    t = m.tables[entity]
    if name in t.texts:
        return t.texts[name]
    if name in t.ref_keys:
        return t.ref_keys[name]
    return [""] * t.n


def model_from_document(doc: dict) -> Model:
    doc = upgrade_document(doc, _field_names())
    m = build_model()
    load_project(m, doc.get("data", {}))
    for o in doc.get("overrides", []):
        ent, f, k = o["entity"], o["field"], o["key"]
        if ent in m.tables and k in m.tables[ent].index:
            ov = Override(float(o["value"]), o["reason"], o["author"], o["set_at"])
            m.overrides.setdefault((ent, f), {})[k] = ov
            m._mark((ent, f))
            line = home_line(m, ent, k, f)
            if line:
                m.overrides.setdefault((line[0], f), {})[line[1]] = ov
                m._mark((line[0], f))
    m.calculate()
    return m


class _tx:
    """BEGIN IMMEDIATE ... COMMIT, or ROLLBACK on error."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, exc_type, exc, tb):
        self.db.execute("COMMIT" if exc_type is None else "ROLLBACK")
        return False


def _audit(db, author, action, entity="", field="", key="", old=None, new=None, reason="") -> None:
    db.execute("INSERT INTO audit (at, author, action, entity, field, key, old, new, reason) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (_now(), author, action, entity, field, key,
                None if old is None else canonical(old), None if new is None else canonical(new), reason or ""))


def _migrate(db: sqlite3.Connection, version: int) -> None:
    """Bring the working copy up to the current format. Saved versions are upgraded when they are read."""
    with _tx(db):
        if version < SCHEMA_VERSION:
            data: dict[str, list[dict]] = {}
            for ent, d in db.execute("SELECT entity, data FROM row ORDER BY entity, position"):
                data.setdefault(ent, []).append(json.loads(d))
            cols = ("entity", "field", "key", "value", "reason", "author", "set_at")
            overrides = [dict(zip(cols, r, strict=True)) for r in db.execute(f"SELECT {', '.join(cols)} FROM override")]
            sor = [json.loads(d) for (d,) in db.execute("SELECT data FROM sor_item ORDER BY position")]
            doc = upgrade_document({"data": data, "overrides": overrides, "sor": sor}, _field_names(), version)
            db.execute("DELETE FROM row")
            db.execute("DELETE FROM override")
            db.execute("DELETE FROM sor_item")
            for ent, rows in doc["data"].items():
                for pos, r in enumerate(rows):
                    db.execute("INSERT INTO row VALUES (?, ?, ?, ?)", (ent, str(r.get("key", ent)), pos, canonical(r)))
            for o in doc["overrides"]:
                db.execute("INSERT INTO override VALUES (?, ?, ?, ?, ?, ?, ?)", tuple(o[c] for c in cols))
            for pos, item in enumerate(doc["sor"]):
                db.execute("INSERT INTO sor_item VALUES (?, ?, ?)", (item["code"], pos, canonical(item)))
            if version < 2:
                _audit(db, "Estimator", "migrate", "Labour", "", "", None, None,
                       "Roles and staff positions merged into one Labour table; review the pay build-up")
            if version < 3:
                _audit(db, "Estimator", "migrate", "EquipmentModel", "", "", None, None,
                       "Maintenance split into minor and major repairs, attachments and oil; tyre rate applied "
                       "to wear parts and tyres for every weathering; review the equipment rates")
            if version < 4:
                _audit(db, "Estimator", "migrate", "MarkupSet", "", "", None, None,
                       "Margin kept as a share of the sell price (Margin Applied: On Sell); drill string "
                       "component life applied to every weathering; ownership now uses the effective monthly interest rate, "
                       "which changes ownership rates slightly")
        db.execute("UPDATE meta SET value=? WHERE name='schema_version'", (json.dumps(SCHEMA_VERSION),))


# File lock: the project folder may be shared, so a lock file says who has it open ----------
def _lock_path(path: Path) -> Path:
    return path.with_name(path.name + ".lock")


def _take_lock(path: Path, author: str) -> None:
    lp = _lock_path(path)
    me = {"user": author, "host": socket.gethostname(), "pid": os.getpid(), "at": _now()}
    if lp.exists():
        try:
            holder = json.loads(lp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            holder = {}
        # Only this very process may take its own lock again: a second Estimator window on the same
        # computer, even for the same user, would otherwise write to the file alongside the first.
        same = holder.get("host") == me["host"] and holder.get("user") == author and holder.get("pid") == me["pid"]
        stale = _is_stale(holder)
        if not (same or stale):
            raise LockedError(holder)
    lp.write_text(json.dumps(me), encoding="utf-8")


def _is_stale(holder: dict) -> bool:
    try:
        at = datetime.fromisoformat(holder["at"])
    except (KeyError, ValueError, TypeError):
        return True
    if datetime.now(UTC) - at > LOCK_STALE_AFTER:
        return True
    if holder.get("host") == socket.gethostname():
        try:
            return not _pid_alive(int(holder["pid"]))
        except (ValueError, KeyError, TypeError):
            return True
    return False


def _pid_alive(pid: int) -> bool:
    """Whether a process is running. On Windows os.kill(pid, 0) would send Ctrl+C, so ask the system."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _release_lock(path: Path, author: str) -> None:
    lp = _lock_path(path)
    try:
        holder = json.loads(lp.read_text(encoding="utf-8"))
        if (holder.get("user") == author and holder.get("host") == socket.gethostname()
                and holder.get("pid") in (None, os.getpid())):
            lp.unlink()
    except (OSError, ValueError):
        pass

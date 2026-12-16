"""Sensitivity: tornado, spider and Monte Carlo (Latin hypercube) on any input driver.

A driver scales one input column (all rows, or the rows of one key) by a factor.
Every run works on its own copy of the model, so the project is never touched, and every
result is read after a full dependency recalculation of what the driver affects.
"""

from __future__ import annotations

import copy
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from .engine import Model
from .engine.runtime import CellError

DEFAULT_DRIVERS = [
    ("OperatingParameters", "diesel_price", "Diesel Price"),
    ("Labour", "base_pay", "Labour Base Pay"),
    ("EquipmentModel", "capital_cost", "Equipment Capital Cost"),
    ("EquipmentModel", "minors_rate", "Equipment Minor Repair Rates"),
    ("EquipmentModel", "fuel_burn", "Fuel Burn"),
    ("EquipmentModel", "efficiency", "Equipment Efficiency"),
    ("EquipmentModel", "cycle_time", "Loader Cycle Time"),
    ("Block", "loaded_travel_time", "Loaded Travel Time"),
    ("Block", "unloaded_travel_time", "Unloaded Travel Time"),
    ("BlastPattern", "explosive_price", "Explosive Price"),
    ("BlastPattern", "penetration_rate", "Drill Penetration Rate"),
    ("IndirectItem", "monthly_cost", "Indirect Costs"),
    ("BlockQuantity", "volume", "Scheduled Volume"),
]


@dataclass
class Driver:
    entity: str
    field: str
    label: str = ""
    key: str | None = None             # one row only, or every row when None
    low: float = -10.0                 # percent change at the low end
    high: float = 10.0                 # percent change at the high end
    most_likely: float = 0.0           # percent change most likely (Monte Carlo)
    # Only the items with these attributes (levels such as pit, stage, bench, material), for Block and
    # Block Quantity drivers: {"pit": ["North"]} moves the haul times of the North pit only.
    where: dict[str, list[str]] | None = None

    @property
    def name(self) -> str:
        scope = "; ".join(f"{k} {', '.join(v)}" for k, v in (self.where or {}).items() if v)
        return (self.label or f"{self.entity}.{self.field}" + (f" [{self.key}]" if self.key else "")) + \
            (f" ({scope})" if scope else "")


@dataclass
class _Run:
    m: Model
    base: dict[tuple[str, str], np.ndarray] = field(default_factory=dict)


def default_drivers(m: Model, low: float = -10, high: float = 10) -> list[Driver]:
    out = []
    for e, f, label in DEFAULT_DRIVERS:
        if e in m.schema.entities and f in m.schema[e].fields and m.tables[e].n:
            out.append(Driver(e, f, label, None, low, high))
    return out


def _copy(m: Model) -> _Run:
    m.calculate()
    c = copy.copy(m)
    c.tables = {k: copy.copy(t) for k, t in m.tables.items()}
    for t in c.tables.values():
        t.numbers = {k: v.copy() for k, v in t.numbers.items()}
        t.errors = {k: v.copy() for k, v in t.errors.items()}
        t.calculated = {k: v.copy() for k, v in t.calculated.items()}
    c.error_table = list(m.error_table)
    c._error_ids = dict(m._error_ids)
    c.audit = []
    c._dirty = set()
    return _Run(c)


def _scope(m: Model, d: Driver) -> np.ndarray:
    from .mineplan import rows_where
    cache = m.__dict__.setdefault("_scope_cache", {})
    key = (d.entity, tuple(sorted((k, tuple(v)) for k, v in (d.where or {}).items())))
    if key not in cache:
        cache[key] = rows_where(m, d.entity, d.where or {})
    return cache[key]


def _apply(r: _Run, drivers: list[Driver], factors: list[float]) -> None:
    # Two drivers on the same input (haul times of two pits) apply one after the other.
    done: set[tuple[str, str]] = set()
    for d, fac in zip(drivers, factors, strict=True):
        k = (d.entity, d.field)
        t = r.m.tables[d.entity]
        if k not in r.base:
            r.base[k] = t.numbers[d.field].copy()
        col = r.base[k].copy() if (d.entity, d.field) not in done else t.numbers[d.field].copy()
        if d.key is not None:
            col[t.index[d.key]] *= fac
        elif d.where and any(d.where.values()):
            rows = _scope(r.m, d)
            col[rows] *= fac
        else:
            col *= fac
        t.numbers[d.field][:] = col
        done.add((d.entity, d.field))
        r.m._mark(k)


def _read(m: Model, output: tuple[str, str]) -> float:
    v = m.value(*output)
    return float("nan") if isinstance(v, CellError) else float(v)


def _check(m: Model, drivers: list[Driver], output: tuple[str, str]) -> None:
    for d in drivers:
        spec = m.schema[d.entity].fields.get(d.field)
        if spec is None or spec.kind != "input":
            raise ValueError(f"{d.entity}.{d.field} is not an input")
        if d.key is not None and d.key not in m.tables[d.entity].index:
            raise ValueError(f"{d.entity} has no row '{d.key}'")
        if d.where and any(d.where.values()):
            if d.entity not in ("Block", "BlockQuantity"):
                raise ValueError(f"Only Block and Block Quantity drivers can be limited to some items, not {d.entity}")
            if not _scope(m, d).any():
                raise ValueError(f"No item matches {d.name}")
    if output[1] not in m.schema[output[0]].fields:
        raise ValueError(f"{output[0]} has no field '{output[1]}'")


def tornado(m: Model, drivers: list[Driver], output: tuple[str, str] = ("Totals", "sell_value")) -> dict:
    _check(m, drivers, output)
    r = _copy(m)
    base = _read(r.m, output)
    bars = []
    for d in drivers:
        vals = {}
        for side, pct in (("low", d.low), ("high", d.high)):
            _apply(r, [d], [1 + pct / 100])
            vals[side] = _read(r.m, output)
        _apply(r, [d], [1.0])
        bars.append({"driver": d.name, "entity": d.entity, "field": d.field, "key": d.key,
                     "low_change": d.low, "high_change": d.high,
                     "low": vals["low"], "high": vals["high"],
                     "swing": abs(vals["high"] - vals["low"])})
    bars.sort(key=lambda b: -(b["swing"] if not math.isnan(b["swing"]) else -1))
    return {"output": f"{output[0]}.{output[1]}", "base": base, "bars": bars}


def spider(m: Model, drivers: list[Driver], output: tuple[str, str] = ("Totals", "sell_value"),
           steps: tuple[float, ...] = (-20, -10, -5, 0, 5, 10, 20)) -> dict:
    _check(m, drivers, output)
    r = _copy(m)
    base = _read(r.m, output)
    lines = []
    for d in drivers:
        pts = []
        for s in steps:
            _apply(r, [d], [1 + s / 100])
            v = _read(r.m, output)
            pts.append({"change": s, "value": v, "output_change": (v / base - 1) * 100 if base else None})
        _apply(r, [d], [1.0])
        lines.append({"driver": d.name, "points": pts})
    return {"output": f"{output[0]}.{output[1]}", "base": base, "steps": list(steps), "lines": lines}


def _triangular_ppf(u: np.ndarray, a: float, c: float, b: float) -> np.ndarray:
    if b <= a:
        return np.full_like(u, a)
    fc = (c - a) / (b - a)
    return np.where(u < fc, a + np.sqrt(u * (b - a) * (c - a)), b - np.sqrt((1 - u) * (b - a) * (b - c)))


class Cancelled(Exception):
    """The person stopped the simulation."""


def monte_carlo(m: Model, drivers: list[Driver], outputs: list[tuple[str, str]] | None = None,
                runs: int = 500, seed: int = 1, progress: Callable[[int], bool] | None = None,
                start: _Run | None = None, source: str | None = None, workers: int | None = None) -> dict:
    """Latin hypercube sampling with triangular distributions (low, most likely, high).

    progress(done) is told as runs finish and stops the simulation by answering False. start is a copy
    of the model made beforehand (see prepare), so the runs can go on while the project is used.
    source is the project file: on a large model the runs are shared among worker processes that each
    read the model from it (the file always holds what the project shows), several times as fast as one."""
    outputs = outputs or [("Totals", "total_cost"), ("Totals", "sell_value")]
    for o in outputs:
        _check(m, drivers, o)
    if not 10 <= runs <= 20_000:
        raise ValueError("Runs must be between 10 and 20,000")
    n = runs
    samples = _samples(drivers, n, seed)
    r = start or _copy(m)
    base = {f"{e}.{f}": _read(r.m, (e, f)) for e, f in outputs}
    values = np.full((n, len(outputs)), np.nan)
    have = np.zeros(n, dtype=bool)

    def one(i: int) -> None:
        _apply(r, drivers, list(samples[i]))
        for j, o in enumerate(outputs):
            values[i, j] = _read(r.m, o)
        have[i] = True

    # A first run or two here, to see how long a run takes; the rest go to the workers when that pays.
    t0 = time.perf_counter()
    done = 0
    for i in range(min(2, n)):
        one(i)
        done += 1
        if progress is not None and not progress(done):
            raise Cancelled()
    per_run = (time.perf_counter() - t0) / max(done, 1)
    w = _workers(workers, per_run * (n - done), m)
    used = 1
    if source and w > 1 and n - done >= 4 * w:
        try:
            done = _parallel(source, drivers, outputs, samples, values, have, done, w, progress)
            used = w
        except Cancelled:
            raise
        except Exception:  # no workers on this computer: carry on here
            pass
    for i in range(n):
        if have[i]:
            continue
        one(i)
        done += 1
        if progress is not None and not progress(done):
            raise Cancelled()
    out = {}
    for j, (e, f) in enumerate(outputs):
        v = values[:, j]
        ok = v[~np.isnan(v)]
        corr = []
        for jj, d in enumerate(drivers):
            x = samples[:, jj]
            c = float(np.corrcoef(_rank(x), _rank(v))[0, 1]) if ok.size == n and np.std(x) > 0 and np.std(v) > 0 else 0.0
            corr.append({"driver": d.name, "rank_correlation": c})
        corr.sort(key=lambda c: -abs(c["rank_correlation"]))
        hist, edges = np.histogram(ok, bins=30) if ok.size else (np.array([]), np.array([]))
        out[f"{e}.{f}"] = {
            "base": base[f"{e}.{f}"], "mean": float(ok.mean()) if ok.size else None,
            "p10": float(np.percentile(ok, 10)) if ok.size else None,
            "p50": float(np.percentile(ok, 50)) if ok.size else None,
            "p90": float(np.percentile(ok, 90)) if ok.size else None,
            "minimum": float(ok.min()) if ok.size else None, "maximum": float(ok.max()) if ok.size else None,
            "failed_runs": int(n - ok.size),
            "histogram": {"counts": hist.tolist(), "edges": edges.tolist()},
            "exceedance": _exceedance(ok),
            "drivers": corr,
        }
    return {"runs": n, "seed": seed, "method": "Latin hypercube, triangular distributions", "outputs": out,
            "processes": used,
            "assumptions": [{"driver": d.name, "low": d.low, "most_likely": d.most_likely, "high": d.high}
                            for d in drivers]}


def _samples(drivers: list[Driver], n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    k = len(drivers)
    u = (rng.permuted(np.tile(np.arange(n), (k, 1)), axis=1).T + rng.random((n, k))) / n
    return np.column_stack([
        1 + _triangular_ppf(u[:, j], d.low, min(max(d.most_likely, d.low), d.high), d.high) / 100
        for j, d in enumerate(drivers)]) if k else np.ones((n, 0))


def _memory_mb() -> tuple[float, float]:
    """Memory free on this computer and memory this process uses, in MB (0 when not known)."""
    import os
    import sys
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
            return ms.ullAvailPhys / 2**20, pmc.WorkingSetSize / 2**20
        free = 0.0
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    free = float(line.split()[1]) / 1024
        with open(f"/proc/{os.getpid()}/status") as fh:
            rss = next((float(x.split()[1]) / 1024 for x in fh if x.startswith("VmRSS:")), 0.0)
        return free, rss
    except Exception:
        return 0.0, 0.0


def _workers(asked: int | None, seconds_left: float, m: Model) -> int:
    """How many worker processes: none for a quick simulation; otherwise one per spare core, as many as
    the free memory holds (each holds a model of its own) and at most 8."""
    import os
    if asked is not None:
        return asked
    if seconds_left < 8:
        return 1
    cores = max(1, (os.cpu_count() or 2) - 1)
    free, rss = _memory_mb()
    rows = sum(t.n for t in m.tables.values())
    each = max(rss * 0.9, rows * 0.004, 150.0)  # MB a worker takes: about what this process holds
    by_memory = int((free - 1024) // each) if free else 2
    return max(1, min(cores, by_memory, 8))


_worker_run: _Run | None = None


def _worker_start(path: str) -> None:
    global _worker_run
    from .store import Project
    p = Project.open(path, read_only=True)
    p.model.calculate()
    _worker_run = _Run(p.model)


def _worker_runs(drivers: list[Driver], outputs: list[tuple[str, str]], rows: list[int],
                 factors: np.ndarray) -> tuple[list[int], np.ndarray]:
    r = _worker_run
    assert r is not None
    out = np.full((len(rows), len(outputs)), np.nan)
    for a in range(len(rows)):
        _apply(r, drivers, list(factors[a]))
        for j, o in enumerate(outputs):
            out[a, j] = _read(r.m, o)
    return rows, out


def _parallel(source: str, drivers: list[Driver], outputs: list[tuple[str, str]], samples: np.ndarray,
              values: np.ndarray, have: np.ndarray, done: int, workers: int,
              progress: Callable[[int], bool] | None) -> int:
    """The runs not done yet, shared among worker processes in small batches, so progress keeps moving
    and a stop is quick."""
    import multiprocessing as mp
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

    todo = [i for i in range(len(samples)) if not have[i]]
    size = max(2, min(25, len(todo) // (workers * 6) or 2))
    batches = [todo[i:i + size] for i in range(0, len(todo), size)]
    pool = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"),
                               initializer=_worker_start, initargs=(source,))
    try:
        pending = {pool.submit(_worker_runs, drivers, outputs, b, samples[b]) for b in batches}
        while pending:
            got, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
            for fut in got:
                rows, out = fut.result()
                values[rows] = out
                have[rows] = True
                done += len(rows)
            if progress is not None and not progress(done):
                for fut in pending:
                    fut.cancel()
                raise Cancelled()
        return done
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def prepare(m: Model) -> _Run:
    """A copy of the model for a simulation to work on, apart from the project."""
    return _copy(m)


def _exceedance(v: np.ndarray, points: int = 60) -> list[dict]:
    """Probability that the result exceeds each value, from the sorted runs."""
    if not v.size:
        return []
    s = np.sort(v)
    idx = np.unique(np.linspace(0, s.size - 1, min(points, s.size)).round().astype(int))
    return [{"value": float(s[i]), "probability": float(1 - (i + 0.5) / s.size)} for i in idx]


def _rank(x: np.ndarray) -> np.ndarray:
    return np.argsort(np.argsort(x)).astype(float)

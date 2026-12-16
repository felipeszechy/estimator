"""Checks before issue. Each check has a severity; a blocking failure stops an issue."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np

from .engine import Model
from .engine.runtime import CellError
from .pricing import build_rates

BLOCKING, WARNING, INFORMATION = "Blocking", "Warning", "Information"


@dataclass
class CheckResult:
    code: str
    title: str
    severity: str
    passed: bool
    detail: str = ""
    links: list | None = None
    blocks: list | None = None   # the blocks concerned, to open in the Model View
    area: str = ""               # the Model View area that shows the figures checked
    pending: bool = False        # still being worked out in the background


def _num(m: Model, entity: str, field: str) -> tuple[float, str]:
    """A singleton value as a number, or NaN with the error message when the cell is in error."""
    v = m.value(entity, field)
    if isinstance(v, CellError):
        return float("nan"), v.info.message
    return float(v), ""


def run_checks(m: Model, sor_items: list[dict], now: datetime | None = None, verify: bool | str = True) -> list[CheckResult]:
    """Every check. verify=False skips the full recalculation of K01 (a second or more on a very large model) and
    reports its last result instead (or "being checked" before the first run, which the server starts on a thread): the status bar after each change uses that, the Checks page and issuing a
    version always verify."""
    now = now or datetime.now(UTC)
    out: list[CheckResult] = []

    title = "Every value is current (incremental equals full recalculation)"
    if verify is True:
        stale = m.verify_against_full_recalculation()
        m._last_stale = stale
        out.append(CheckResult("K01", title, BLOCKING, not stale, f"{len(stale)} values differ" if stale else "",
                               stale[:20]))
    else:
        # "background": the full recalculation runs on its own thread (see verify_in_background); until it
        # reports, K01 shows the last result it had, marked as being checked again.
        stale = getattr(m, "_last_stale", None)
        pending = getattr(m, "_verifying", False)
        detail = ("being checked" if stale is None else
                  (f"{len(stale)} values differ" if stale else "")) + ("; checking again" if pending and stale is not None else "")
        out.append(CheckResult("K01", title, BLOCKING, not stale, detail.strip("; "), (stale or [])[:20],
                               pending=pending))

    errors = []
    for (e, f) in m.compiler.order:
        bad = np.nonzero(m.tables[e].errors[f])[0]
        for i in bad[:3]:
            errors.append(f"{e}.{f}[{m.tables[e].keys[i]}]: {m.error(int(m.tables[e].errors[f][i])).message}")
        if len(errors) > 50:
            break
    out.append(CheckResult("K02", "No calculation errors", BLOCKING, not errors,
                           f"{len(errors)} cells with errors (first shown)" if errors else "", errors[:20]))

    out.append(_k03(m))
    unassigned = [k for k, r in zip(m.tables["BlockQuantity"].keys, m.tables["BlockQuantity"].refs["period"], strict=False) if r < 0]
    out.append(CheckResult("K04", "Every scheduled quantity falls in a project period", BLOCKING, not unassigned,
                           f"{len(unassigned)} quantities outside the calendar" if unassigned else "", unassigned[:20]))

    lines, cov = build_rates(m, sor_items)
    unrec = {k: v["unrecovered"] for k, v in cov.items() if abs(v["unrecovered"]) > 0.5}
    out.append(CheckResult("K05", "Every cost is recovered by a Schedule of Rates item", BLOCKING, not unrec,
                           "; ".join(f"{k.replace('_', ' ')}: AUD {v:,.0f} not recovered" for k, v in unrec.items())))
    twice = {k: v["recovered_twice"] for k, v in cov.items() if abs(v["recovered_twice"]) > 0.5}
    out.append(CheckResult("K06", "No cost is recovered twice", BLOCKING, not twice,
                           "; ".join(f"{k.replace('_', ' ')}: AUD {v:,.0f} counted twice" for k, v in twice.items())))
    revenue = sum(line.amount for line in lines if not line.error)
    sell, es = _num(m, "Totals", "sell_value")
    out.append(CheckResult("K07", "Schedule of Rates revenue equals cost plus markup", BLOCKING,
                           not es and abs(revenue - sell) <= max(1.0, 1e-6 * sell),
                           f"cannot compare: {es}" if es else
                           f"revenue AUD {revenue:,.0f}, cost plus markup AUD {sell:,.0f}, difference AUD {abs(round(revenue - sell)):,.0f}"))
    bad_lines = [f"{line.code}: {line.error}" for line in lines if line.error]
    out.append(CheckResult("K08", "Every Schedule of Rates item has a rate", BLOCKING, not bad_lines,
                           "; ".join(bad_lines)))

    pre = [k for k, p in zip(m.tables["BlockQuantity"].keys, m.tables["BlockQuantity"].refs["period"], strict=False)
           if p >= 0 and m.tables["Period"].texts["phase"][p] == "Pre-project"]
    out.append(CheckResult("K09", "No production scheduled in pre-project periods", WARNING, not pre,
                           f"{len(pre)} quantities in pre-project periods" if pre else "", pre[:20]))

    _, e = m.column("Block", "trucks_assigned")
    mx = m.column("Fleet", "max_trucks")[0][m.tables["Block"].refs["fleet"]]
    req = m.column("Block", "trucks_required")[0]
    limited = [m.tables["Block"].keys[i] for i in np.nonzero((req > mx) & (e == 0))[0]]
    out.append(CheckResult("K10", "No block is limited by its fleet's maximum trucks", WARNING, not limited,
                           f"{len(limited)} blocks need more trucks than the fleet allows" if limited else "",
                           limited[:20], limited, "haul"))

    n_over = sum(len(v) for v in m.overrides.values())
    old = [f"{e}.{f}[{k}]" for (e, f), d in m.overrides.items() for k, o in d.items()
           if datetime.fromisoformat(o.set_at) < now - timedelta(days=30)]
    out.append(CheckResult("K11", "Overrides reviewed in the last 30 days", WARNING, not old,
                           f"{len(old)} overrides older than 30 days" if old else "", old[:20]))
    out.append(CheckResult("K12", "Overrides in this version", INFORMATION, True,
                           f"{n_over} overrides, each with a reason"))

    util, eu = _num(m, "OperatingParameters", "utilisation")
    eqm = m.tables["EquipmentModel"]
    mu, emu = m.column("EquipmentModel", "utilisation")
    bad_u = [eqm.keys[i] for i in range(eqm.n) if emu[i] or not 40 <= mu[i] <= 100]
    k13_detail = (f"cannot calculate: {eu}" if eu else f"project utilisation {util:.1f}%")
    if bad_u:
        k13_detail += f"; {len(bad_u)} equipment models outside 40% to 100%"
    out.append(CheckResult("K13", "Utilisation is between 40% and 100%", WARNING,
                           not eu and 40 <= util <= 100 and not bad_u, k13_detail,
                           [f"EquipmentModel.mechanical_availability[{k}]" for k in bad_u[:20]]))

    lab = m.tables["Labour"]
    hours, _ = m.column("Labour", "total_hours")
    cost, ecost = m.column("Labour", "hourly_cost")
    unpaid = [lab.keys[i] for i in range(lab.n) if hours[i] > 0 and (ecost[i] or not cost[i] > 0)]
    out.append(CheckResult("K14", "Every position that works equipment hours has an hourly cost", WARNING,
                           not unpaid, f"{len(unpaid)} positions without an hourly cost" if unpaid else "",
                           [f"Labour.hourly_cost[{k}]" for k in unpaid[:20]]))

    ep = m.tables["EquipmentPeriod"]
    short, _ = m.column("EquipmentPeriod", "minimum_hours_cost")
    below = [ep.keys[i] for i in np.nonzero(short > 0.5)[0]]
    out.append(CheckResult("K15", "Equipment works at least its minimum paid hours", WARNING, not below,
                           f"AUD {short.sum():,.0f} paid for idle hours in {len(below)} machine-periods" if below else "",
                           [f"EquipmentPeriod.minimum_hours_cost[{k}]" for k in below[:20]]))

    ri = m.tables["ResponsibilityItem"]
    blank = [ri.keys[i] for i in range(ri.n)
             if not (ri.texts["contractor"][i] or "").strip() and not (ri.texts["principal"][i] or "").strip()]
    out.append(CheckResult("K16", "Every responsibility item names who supplies it", WARNING, not blank,
                           f"{len(blank)} items without a contractor or principal entry" if blank else "",
                           [f"ResponsibilityItem.contractor[{k}]" for k in blank[:20]]))

    # A cost tied to period numbers that the calendar does not have is silently left out: after a
    # calendar change an establishment cost or a whole indirect item can fall outside it.
    numbers = {int(x) for x in m.column("Period", "number")[0]}
    lo, hi = (min(numbers), max(numbers)) if numbers else (0, 0)
    outside = []
    est = m.tables["EstablishmentItem"]
    pn, epn = m.column("EstablishmentItem", "period_number")
    outside += [f"EstablishmentItem.period_number[{est.keys[i]}]" for i in range(est.n)
                if not epn[i] and int(pn[i]) not in numbers]
    for ent in ("IndirectItem", "SupportEquipment", "Labour"):
        t = m.tables[ent]
        if t.n == 0:
            continue
        s_, es = m.column(ent, "start_period")
        e_, ee = m.column(ent, "end_period")
        for i in range(t.n):
            if es[i] or ee[i]:
                continue
            if s_[i] > hi or e_[i] < lo or s_[i] > e_[i]:
                outside.append(f"{ent}.start_period[{t.keys[i]}]")
    out.append(CheckResult("K17", "Every timed cost falls within the calendar", BLOCKING, not outside,
                           f"{len(outside)} items fall outside periods {lo} to {hi}, so their cost is left out"
                           if outside else "", outside[:20]))

    # Operators are paid for every scheduled hour, not only the hours the machine works: an operator
    # factor below 1 / utilisation leaves part of the crew cost and headcount out.
    of, eof = m.column("EquipmentModel", "operator_labour_factor")
    low = [eqm.keys[i] for i in range(eqm.n) if not emu[i] and mu[i] > 0 and not eof[i]
           and eqm.ref_keys["operator_role"][i]
           and m.value("EquipmentModel", "operator_rate", eqm.keys[i]) > 0 and of[i] < 100 / mu[i] - 1e-6]
    out.append(CheckResult("K18", "Operators are paid for scheduled hours, not only operating hours", WARNING,
                           not low, f"{len(low)} models have an operator factor below 1 / their utilisation"
                           if low else "", [f"EquipmentModel.operator_factor[{k}]" for k in low[:20]]))

    # The same kind of equipment both as support equipment and as an indirect cost is counted twice.
    names = {}
    for i, k in enumerate(m.tables["SupportEquipment"].keys):
        eq = m.tables["SupportEquipment"].ref_keys["equipment"][i]
        if eq in eqm.keys:
            j = eqm.keys.index(eq)
            for w in (eqm.texts["description"][j], eqm.texts["group"][j]):
                if w and len(w) > 3:
                    names[w.lower()] = k
    ind = m.tables["IndirectItem"]
    twice = [f"IndirectItem.description[{ind.keys[i]}]" for i in range(ind.n)
             if any(w in (ind.texts["description"][i] or "").lower() for w in names)]
    out.append(CheckResult("K19", "No equipment is both support equipment and an indirect cost", WARNING,
                           not twice, f"{len(twice)} indirect items name equipment already in Support Equipment"
                           if twice else "", twice[:20]))

    # The equipment register is optional: only models with registered units are compared with the peak.
    reg, _ = m.column("EquipmentModel", "registered_units")
    peak, _ = m.column("EquipmentModel", "peak_units")
    em = m.tables["EquipmentModel"]
    short_reg = [em.keys[i] for i in range(em.n) if reg[i] > 0 and reg[i] + 1e-9 < np.ceil(peak[i] - 1e-9)]
    out.append(CheckResult("K20", "The equipment register holds the peak units of each registered model", INFORMATION,
                           not short_reg, f"{len(short_reg)} models need more units than the register holds; "
                           "the rest are to be bought or hired" if short_reg else "",
                           [f"EquipmentModel.registered_units[{k}]" for k in short_reg[:20]]))
    out += _physical_checks(m)
    return out


def _k03(m: Model) -> CheckResult:
    """The schedule against the block model: every block with a block model volume is scheduled in full,
    and no more. A block scheduled only in part may be intended (mined after the horizon), so a warning."""
    blocks = m.tables["Block"]
    src, _ = m.column("Block", "source_volume")
    vol, ev = m.column("Block", "volume")
    given = np.nonzero(src > 0)[0]
    title = "Scheduled volume of each block equals its block model volume"
    if given.size == 0:
        return CheckResult("K03", title, WARNING, True,
                           "no block model volumes typed (Block, Block Model Volume): nothing to compare")
    diff = vol[given] - src[given]
    bad = given[(np.abs(diff) > 0.005 * src[given]) | (ev[given] != 0)]
    over = float(np.clip(diff, 0, None).sum())
    under = float(np.clip(-diff, 0, None).sum())
    keys = [blocks.keys[i] for i in bad]
    return CheckResult("K03", title, WARNING, not keys,
                       (f"{len(keys)} of {given.size} blocks differ by more than 0.5%: {under:,.0f} bcm not scheduled, "
                        f"{over:,.0f} bcm scheduled beyond the block model" if keys else
                        f"{given.size} blocks match their block model volume"),
                       [f"Block.source_volume[{k}]" for k in keys[:20]], keys, "overview")


def _bench_number(s: str) -> float:
    try:
        return float(str(s).strip().replace(",", "."))
    except ValueError:
        return float("nan")


def _physical_checks(m: Model) -> list[CheckResult]:
    """Physical figures that are possible but unlikely, each a common typing or import slip."""
    out: list[CheckResult] = []
    blocks = m.tables["Block"]
    vol, _ = m.column("Block", "volume")
    live = vol > 0

    dens, ed = m.column("Block", "dry_density_used")
    odd = np.nonzero(live & (ed == 0) & ((dens < 1.2) | (dens > 4.5)))[0]
    keys = [blocks.keys[i] for i in odd]
    out.append(CheckResult("K21", "In-situ dry density is between 1.2 and 4.5 t/bcm", WARNING, not keys,
                           f"{len(keys)} scheduled blocks outside the range (from {dens[odd].min():.2f} to "
                           f"{dens[odd].max():.2f})" if keys else "",
                           [f"Block.dry_density_used[{k}]" for k in keys[:20]], keys, "overview"))

    # Haul times jump between neighbouring benches of the same pit, stage and destination: a slip in
    # a haul profile (minutes typed as seconds, the wrong dump) shows as a step that the benches either
    # side do not have.
    t, _ = m.column("Block", "loaded_travel_time")
    groups: dict[tuple, dict[float, list[int]]] = {}
    tx = blocks.texts
    for i in np.nonzero(live)[0]:
        b = _bench_number(tx["bench"][i])
        if np.isnan(b):
            continue
        g = (tx["pit"][i], tx["stage"][i], tx["destination"][i])
        groups.setdefault(g, {}).setdefault(b, []).append(int(i))
    jumps: list[int] = []
    for benches in groups.values():
        rls = sorted(benches)
        if len(rls) < 3:
            continue
        mean = {b: float(np.mean(t[benches[b]])) for b in rls}
        for j, b in enumerate(rls):
            # Expected from the benches either side; at the top and bottom, carried on from the next two
            # (haul times grow bench by bench, so the end bench is a step further than its neighbour).
            if 0 < j < len(rls) - 1:
                ref = (mean[rls[j - 1]] + mean[rls[j + 1]]) / 2
            elif j == 0:
                ref = 2 * mean[rls[1]] - mean[rls[2]]
            else:
                ref = 2 * mean[rls[j - 1]] - mean[rls[j - 2]]
            for i in benches[b]:
                if ref > 0 and abs(t[i] - ref) > max(2.0, 0.5 * ref):
                    jumps.append(i)
    keys = [blocks.keys[i] for i in jumps]
    out.append(CheckResult("K22", "Haul times change smoothly from bench to bench", WARNING, not keys,
                           f"{len(keys)} blocks whose loaded travel time differs by more than half (and 2 min) "
                           "from the benches above and below, same pit, stage and destination" if keys else "",
                           [f"Block.loaded_travel_time[{k}]" for k in keys[:20]], keys, "haul"))

    # Productivity far from the rest of its fleet: a wrong dig rate, efficiency or material.
    prod, ep = m.column("Block", "loader_productivity")
    fl = blocks.refs["fleet"]
    far: list[int] = []
    ok = live & (ep == 0) & (prod > 0) & (fl >= 0)
    for f in np.unique(fl[ok]):
        rows = np.nonzero(ok & (fl == f))[0]
        if rows.size < 5:
            continue
        mean = float(np.average(prod[rows], weights=vol[rows]))
        bad = rows[(prod[rows] < 0.6 * mean) | (prod[rows] > 1.6 * mean)]
        far += [int(i) for i in bad]
    keys = [blocks.keys[i] for i in far]
    out.append(CheckResult("K23", "Loader productivity is close to its fleet's average", WARNING, not keys,
                           f"{len(keys)} blocks below 60% or above 160% of their fleet's volume-weighted "
                           "average" if keys else "",
                           [f"Block.loader_productivity[{k}]" for k in keys[:20]], keys, "haul"))
    return out


def verify_in_background(m: Model) -> bool:
    """Start the full recalculation behind K01 on another thread, unless one is running. The result is
    kept on the model (_last_stale); a change made meanwhile is checked by the next run. Returns whether
    a run is going."""
    import threading
    if getattr(m, "_verifying", False):
        return True
    run = m.verify_later()
    m._verifying = True

    def work():
        try:
            m._last_stale = run()
        finally:
            m._verifying = False
    threading.Thread(target=work, daemon=True).start()
    return True


def can_issue(results: list[CheckResult]) -> bool:
    return all(r.passed for r in results if r.severity == BLOCKING)

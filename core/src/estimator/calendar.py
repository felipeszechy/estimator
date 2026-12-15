"""Project calendar: periods generated from calendar segments.

A segment is a run of periods with one granularity (week, month, quarter or year).
Segments follow each other; pre-project periods are numbered below one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

GRANULARITIES = ("week", "month", "quarter", "year")
_MONTHS = {"month": 1, "quarter": 3, "year": 12}
_MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass(frozen=True)
class Segment:
    granularity: str
    periods: int
    phase: str = "Operations"


@dataclass(frozen=True)
class Period:
    number: int
    label: str
    start: date
    end: date            # inclusive
    granularity: str
    phase: str

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def months(self) -> float:
        return self.days * 12 / 365.25

    @property
    def key(self) -> str:
        return f"P{self.number}"


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def _label(start: date, granularity: str) -> str:
    if granularity == "week":
        iso = start.isocalendar()
        return f"Wk {iso.week} {iso.year}"
    if granularity == "month":
        return f"{_MONTH_NAMES[start.month - 1]} {start.year}"
    if granularity == "quarter":
        return f"Q{(start.month - 1) // 3 + 1} {start.year}"
    return f"{start.year}"


def build_periods(start: date, segments: list[Segment], first_number: int = 1) -> list[Period]:
    """Generate periods. Weeks start on the given date. Months, quarters and years end on
    month boundaries: when one starts part-way through a month (after weekly periods, for
    example), its first period is a part period that ends with that month, quarter or year
    counted from the first of the month. Pre-project periods take first_number below one."""
    if not segments:
        raise ValueError("A calendar needs at least one segment")
    out: list[Period] = []
    current, number = start, first_number
    for seg in segments:
        if seg.granularity not in GRANULARITIES:
            raise ValueError(f"Unknown granularity '{seg.granularity}'")
        if seg.periods < 1:
            raise ValueError("A segment needs at least one period")
        for _ in range(seg.periods):
            label = _label(current, seg.granularity)
            if seg.granularity == "week":
                nxt = current + timedelta(days=7)
            else:
                nxt = _add_months(current.replace(day=1), _MONTHS[seg.granularity])
                if current.day != 1:
                    label += " (part)"
            out.append(Period(number, label, current, nxt - timedelta(days=1), seg.granularity, seg.phase))
            current = nxt
            number += 1
            if number == 0:
                number = 1  # there is no period zero
    return out


def period_for(periods: list[Period], d: date) -> Period | None:
    for p in periods:
        if p.start <= d <= p.end:
            return p
    return None


def reallocate(quantities: list[dict], old_periods: list[dict], new_periods: list[dict],
               item: str = "block", measure: str = "volume") -> list[dict]:
    """Move scheduled quantities onto a new calendar, sharing each by the days it overlaps.

    Works for any "something by period" input table: block volumes (item "block", measure "volume")
    and miscellaneous quantities (item "activity", measure "quantity").
    Quantities in periods the new calendar does not cover keep their old period key, so the
    checks report them instead of letting volume disappear. The total is unchanged.
    """
    def span(p: dict) -> tuple[date, date]:
        s = date.fromisoformat(p["start_date"])
        return s, s + timedelta(days=int(p["days"]) - 1)

    old = {p["key"]: span(p) for p in old_periods}
    new = [(p["key"], *span(p)) for p in new_periods]
    out: dict[tuple[str, str], float] = {}
    for q in quantities:
        vol = float(q.get(measure) or 0)
        it = q[item]
        if q["period"] not in old:
            out[(it, q["period"])] = out.get((it, q["period"]), 0) + vol
            continue
        s, e = old[q["period"]]
        total_days = (e - s).days + 1
        placed = 0.0
        for key, ns, ne in new:
            overlap = (min(e, ne) - max(s, ns)).days + 1
            if overlap > 0:
                share = vol * overlap / total_days
                out[(it, key)] = out.get((it, key), 0) + share
                placed += share
        if vol - placed > 1e-9:
            out[(it, q["period"])] = out.get((it, q["period"]), 0) + vol - placed
    return [{"key": f"{b}|{p}", item: b, "period": p, measure: round(v, 6)} for (b, p), v in out.items()]

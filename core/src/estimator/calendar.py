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
    """Generate periods. Months, quarters and years start on the first of a month;
    weeks start on the given date. Pre-project periods take first_number below one."""
    if not segments:
        raise ValueError("A calendar needs at least one segment")
    out: list[Period] = []
    current, number = start, first_number
    for seg in segments:
        if seg.granularity not in GRANULARITIES:
            raise ValueError(f"Unknown granularity '{seg.granularity}'")
        if seg.periods < 1:
            raise ValueError("A segment needs at least one period")
        if seg.granularity != "week" and current.day != 1:
            raise ValueError(f"A {seg.granularity} segment must start on the first day of a month")
        for _ in range(seg.periods):
            if seg.granularity == "week":
                nxt = current + timedelta(days=7)
            else:
                nxt = _add_months(current, _MONTHS[seg.granularity])
            out.append(Period(number, _label(current, seg.granularity), current, nxt - timedelta(days=1),
                              seg.granularity, seg.phase))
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

from datetime import date

import pytest

from estimator.calendar import Segment, build_periods, period_for


def test_mixed_calendar_with_pre_project_periods():
    ps = build_periods(date(2025, 10, 1), [Segment("month", 3, "Pre-project"), Segment("month", 12),
                                           Segment("quarter", 4), Segment("year", 2)], first_number=-3)
    assert [p.number for p in ps[:5]] == [-3, -2, -1, 1, 2]
    assert ps[0].label == "Oct 2025" and ps[0].phase == "Pre-project"
    assert ps[3].label == "Jan 2026"
    q = ps[15]
    assert q.label == "Q1 2027" and q.granularity == "quarter" and q.days == 90
    assert ps[-1].label == "2029" and ps[-1].days == 365
    assert len(ps) == 21


def test_weekly_calendar():
    ps = build_periods(date(2026, 3, 2), [Segment("week", 10)])
    assert ps[0].days == 7 and ps[0].label.startswith("Wk 10")
    assert period_for(ps, date(2026, 3, 10)).number == 2


def test_weeks_then_months_gives_a_part_month():
    ps = build_periods(date(2026, 3, 2), [Segment("week", 2), Segment("month", 2)])
    assert ps[2].label == "Mar 2026 (part)" and ps[2].start == date(2026, 3, 16) and ps[2].days == 16
    assert ps[3].label == "Apr 2026" and ps[3].days == 30


def test_bad_segments_are_refused():
    with pytest.raises(ValueError):
        build_periods(date(2026, 3, 1), [Segment("fortnight", 2)])
    with pytest.raises(ValueError):
        build_periods(date(2026, 3, 1), [])

"""Tests for turning decisions into calendar blocks (no API calls)."""

from datetime import date, datetime, timedelta, timezone

import pytest

from planner.decision import schedule_from_free_hours
from planner.planner import make_plan
from planner.scheduling import (
    MIN_BREAK, days_left_state, free_hours_by_day, free_intervals, place_day,
)
from planner.synthetic import busy_from_pattern

TZ = timezone(timedelta(hours=-8))
DAY = date(2026, 12, 7)  # a Monday
MORNING = datetime(2026, 12, 7, 8, 0, tzinfo=TZ)


def at(hour, minute=0, day=DAY):
    return datetime(day.year, day.month, day.day, tzinfo=TZ) + timedelta(hours=hour, minutes=minute)


def hours(blocks):
    return [(e - s).total_seconds() / 3600 for s, e in blocks]


def test_days_left_state_boundaries():
    assert [days_left_state(d) for d in [1, 2, 3, 6, 7, 30]] == ["Few", "Few", "Some", "Some", "Many", "Many"]
    with pytest.raises(ValueError):
        days_left_state(0)


def test_free_intervals_subtracts_busy():
    free = free_intervals(at(9), at(24), [(at(10), at(12)), (at(11), at(13)), (at(20), at(25))])
    assert free == [(at(9), at(10)), (at(13), at(20))]


def test_intense_on_empty_day_uses_2_2_1_before_9pm():
    blocks, short = place_day(DAY, TZ, [], "Intense", MORNING)
    assert sorted(hours(blocks)) == [1, 2, 2]
    assert short == 0
    assert all(e <= at(21) for _, e in blocks)
    for (_, e1), (s2, _) in zip(blocks, blocks[1:]):
        assert s2 - e1 >= MIN_BREAK


def test_evening_used_only_when_needed():
    busy = [(at(9), at(17))]
    blocks, short = place_day(DAY, TZ, busy, "Intense", MORNING)
    assert short == 0 and sum(hours(blocks)) == 5
    assert max(e for _, e in blocks) > at(21)

    blocks, _ = place_day(DAY, TZ, [(at(9), at(14))], "Intense", MORNING)
    assert max(e for _, e in blocks) <= at(21)


def test_two_three_split_when_2_2_1_does_not_fit():
    # 9am-1pm and 6:30pm-midnight busy leaves 1pm-6:30pm (5.5h): only 2+3 with one break fits.
    busy = [(at(9), at(13)), (at(18, 30), at(24))]
    blocks, short = place_day(DAY, TZ, busy, "Intense", MORNING)
    assert short == 0 and sorted(hours(blocks)) == [2, 3]


def test_partial_day_reports_shortfall():
    blocks, short = place_day(DAY, TZ, [(at(9), at(19))], "Intense", MORNING)
    assert sum(hours(blocks)) + short == pytest.approx(5)
    assert short > 0


def test_blocks_never_overlap_busy_or_past():
    busy = busy_from_pattern("typical", DAY, 1, TZ)
    now = at(12, 7)
    blocks, _ = place_day(DAY, TZ, busy, "Moderate", now)
    assert blocks and all(s >= now for s, _ in blocks)
    for s, e in blocks:
        assert all(e <= b0 or s >= b1 for b0, b1 in busy)


def test_rest_schedules_nothing():
    assert place_day(DAY, TZ, [], "Rest", MORNING) == ([], 0.0)


@pytest.mark.parametrize("pattern,expected", [("light", "Free"), ("typical", "Normal"), ("heavy", "Busy")])
def test_example_students_map_to_schedules(pattern, expected):
    busy = busy_from_pattern(pattern, DAY, 28, TZ)
    hrs = free_hours_by_day(DAY, 28, TZ, busy)
    assert schedule_from_free_hours(sum(hrs) / len(hrs)) == expected


def test_plan_covers_at_most_7_days_and_stops_before_exam():
    busy = busy_from_pattern("typical", DAY, 31, TZ)
    far = make_plan(busy, DAY + timedelta(days=20), "Low", "Med", now=MORNING)
    near = make_plan(busy, DAY + timedelta(days=3), "Low", "Med", now=MORNING)
    assert len(far.days) == 7
    assert [d["day"] for d in near.days] == [DAY, DAY + timedelta(days=1), DAY + timedelta(days=2)]


def test_heavy_calendar_gives_lighter_plan_than_light_calendar():
    exam = DAY + timedelta(days=10)
    light = make_plan(busy_from_pattern("light", DAY, 31, TZ), exam, "Low", "Med", now=MORNING)
    heavy = make_plan(busy_from_pattern("heavy", DAY, 31, TZ), exam, "Low", "Med", now=MORNING)
    assert light.total_hours > heavy.total_hours


def test_action_that_does_not_fit_most_days_is_skipped():
    # Heavy calendar: Mon-Thu have only 4 free hours, so Intense cannot be the routine.
    busy = busy_from_pattern("heavy", DAY, 31, TZ)
    plan = make_plan(busy, DAY + timedelta(days=10), "Low", "Med", now=MORNING)
    assert plan.action != "Intense"
    assert "Intense" in plan.skipped
    assert 2 * sum(d["shortfall"] == 0 for d in plan.days) >= len(plan.days)

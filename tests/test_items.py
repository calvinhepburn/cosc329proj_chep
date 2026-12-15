"""Tests for assignments, multi-item planning and per-item re-planning (no API calls)."""

from datetime import date, datetime, timedelta, timezone

import pytest

from planner.items import Item, load_items, make_id, record_report, save_items
from planner.planner import plan_assignment, plan_items
from planner.scheduling import splits_for_hours, spread_hours
from planner.synthetic import busy_from_pattern

TZ = timezone(timedelta(hours=-8))
DAY = date(2026, 12, 7)  # a Monday
MORNING = datetime(2026, 12, 7, 8, 0, tzinfo=TZ)


def overlaps(a, b):
    return any(s1 < e2 and s2 < e1 for s1, e1 in a for s2, e2 in b)


def exam(name, days, **kw):
    item = Item(make_id(name, set()), "exam", name, DAY + timedelta(days=days),
                difficulty=kw.get("difficulty", "Med"), action=kw.get("action"))
    record_report(item, kw.get("understanding", "Med"), DAY)
    return item


def assignment(name, days, hours):
    return Item(make_id(name, set()), "assignment", name, DAY + timedelta(days=days), hours=hours)


@pytest.mark.parametrize("hours,expected", [
    (1, [[1]]), (2, [[2], [1, 1]]), (2.5, [[2.5], [1.5, 1]]), (5, [[2, 2, 1], [3, 2]]), (3.5, [[2, 1.5]]),
])
def test_splits_for_hours(hours, expected):
    assert splits_for_hours(hours) == expected


def test_spread_is_even_on_an_empty_calendar():
    days, unplaced = spread_hours(DAY, 4, TZ, [], 8, MORNING)
    assert unplaced == 0
    assert [sum((e - s).total_seconds() / 3600 for s, e in d["blocks"]) for d in days] == [2, 2, 2, 2]


def test_spread_carries_shortfall_forward():
    # First day fully busy: its share moves to the remaining days.
    full_day = [(datetime(2026, 12, 7, 0, tzinfo=TZ), datetime(2026, 12, 8, 0, tzinfo=TZ))]
    days, unplaced = spread_hours(DAY, 3, TZ, full_day, 6, MORNING)
    hours = [sum((e - s).total_seconds() / 3600 for s, e in d["blocks"]) for d in days]
    assert hours == [0, 3, 3] and unplaced == 0


def test_assignment_keeps_buffer_day_and_writes_at_most_7_days():
    plan = plan_assignment([], DAY + timedelta(days=5), 8, MORNING)
    assert [d["day"] for d in plan.days] == [DAY + timedelta(days=i) for i in range(4)]
    long = plan_assignment([], DAY + timedelta(days=20), 19, MORNING)
    assert len(long.days) == 7 and long.unplaced == 0


def test_assignment_due_tomorrow_uses_today():
    plan = plan_assignment([], DAY + timedelta(days=1), 3, MORNING)
    assert [d["day"] for d in plan.days] == [DAY] and plan.total_hours == 3


def test_unplaceable_hours_are_reported():
    busy = busy_from_pattern("heavy", DAY, 10, TZ)
    plan = plan_assignment(busy, DAY + timedelta(days=3), 40, MORNING)
    assert plan.unplaced > 0


def test_items_planned_earliest_deadline_first_without_overlap():
    items = [exam("Final", 10), assignment("Lab", 4, 6), exam("Midterm", 3)]
    busy = busy_from_pattern("typical", DAY, 31, TZ)
    plans = plan_items(items, busy, MORNING)
    assert [p.name for p in plans] == ["Midterm", "Lab", "Final"]
    for i, a in enumerate(plans):
        assert not overlaps(a.blocks, busy)
        for b in plans[i + 1:]:
            assert not overlaps(a.blocks, b.blocks)


def test_replanning_one_item_leaves_others_untouched():
    items = [exam("Final", 10), assignment("Lab", 4, 6), exam("Midterm", 3)]
    busy = busy_from_pattern("typical", DAY, 31, TZ)
    first = {p.item_id: p for p in plan_items(items, busy, MORNING)}

    # Student asks for less time on the final: re-plan only that item around the others.
    final = items[0]
    final.action = "Light"
    others = [b for pid, p in first.items() if pid != final.id for b in p.blocks]
    (replanned,) = plan_items([final], busy + others, MORNING)

    assert replanned.action == "Light" and replanned.overridden
    assert replanned.total_hours < first[final.id].total_hours
    assert not overlaps(replanned.blocks, others)


def test_completed_hours_reduce_assignment_work():
    item = assignment("Essay", 6, 10)
    (fresh,) = plan_items([item], [], MORNING)
    (later,) = plan_items([item], [], MORNING, done_hours={item.id: 6})
    assert fresh.hours_needed == 10 and later.hours_needed == 4
    assert later.total_hours == 4


def test_past_items_are_skipped():
    items = [exam("Old", 0), assignment("Late", -1, 3), exam("Next", 5)]
    assert [p.name for p in plan_items(items, [], MORNING)] == ["Next"]


def test_items_round_trip_and_unique_ids(tmp_path):
    path = tmp_path / "items.json"
    a = exam("COSC 329 Final!", 10, action="Moderate")
    b = Item(make_id("COSC 329 Final!", {a.id}), "assignment", "dup", DAY, hours=2.5)
    save_items([a, b], path)
    loaded = load_items(path)
    assert loaded == [a, b]
    assert a.id == "cosc-329-final" and b.id == "cosc-329-final-2"

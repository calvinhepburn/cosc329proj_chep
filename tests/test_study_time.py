"""Tests for study time since the last report and day-by-day planning."""

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

from planner.belief import expected_level, initial_belief, roll_forward
from planner.items import Item, current_belief, hours_since_report, record_report, remember_plans
from planner.network import ROUTINE_HOURS, by_hours, daily_transition, DEFAULT_PARAMS
from planner.planner import make_plan
from planner.session import Session
from planner.synthetic import busy_from_pattern

TZ = timezone(timedelta(hours=-8))
DAY = date(2026, 12, 7)
MORNING = datetime(2026, 12, 7, 8, 0, tzinfo=TZ)


# Hours-based learning

@pytest.mark.parametrize("action", list(ROUTINE_HOURS))
def test_hours_match_routines_at_anchor_points(action):
    assert np.allclose(daily_transition(action, "Med", "Some", "Normal"),
                       daily_transition(ROUTINE_HOURS[action], "Med", "Some", "Normal"))


def test_more_hours_more_learning_up_to_five():
    gains = [by_hours(h, DEFAULT_PARAMS["mastery"]["gain"]) for h in [0, 0.5, 1, 2, 3, 4, 5, 8]]
    assert gains == sorted(gains)
    assert gains[-1] == gains[-2]  # no extra benefit past 5h


def test_study_record_drives_roll_forward():
    b = initial_belief("Low")
    exam = DAY + timedelta(days=20)
    days = [DAY + timedelta(days=i) for i in range(4)]
    none = roll_forward(b, DAY, days[-1], exam, "Intense", "Med", "Normal", hours_by_day={})
    some = roll_forward(b, DAY, days[-1], exam, "Intense", "Med", "Normal", hours_by_day={d: 2.5 for d in days})
    lots = roll_forward(b, DAY, days[-1], exam, "Rest", "Med", "Normal", hours_by_day={d: 5 for d in days})
    assert expected_level(none) < expected_level(some) < expected_level(lots)


def exam_item():
    item = Item("final", "exam", "Final", DAY + timedelta(days=15), difficulty="Med")
    record_report(item, "Low", DAY)
    item.last_action, item.last_schedule = "Intense", "Normal"
    return item


def test_calendar_record_overrides_planned_routine():
    item = exam_item()
    later = DAY + timedelta(days=3)
    skipped = current_belief(item, later, studied={})  # planned Intense, but nothing studied
    studied = current_belief(item, later, studied={DAY + timedelta(days=i): 5 for i in range(3)})
    assert expected_level(studied) > expected_level(skipped)
    assert expected_level(skipped) <= expected_level(item.belief) + 1e-9


def test_report_after_study_starts_from_boosted_belief():
    item = exam_item()
    record = {DAY + timedelta(days=i): 5 for i in range(3)}
    boosted = current_belief(item, DAY + timedelta(days=3), studied=record)
    record_report(item, "Med", DAY + timedelta(days=3), studied=record)
    assert item.base == pytest.approx(boosted)


def test_hours_since_report():
    item = exam_item()
    record = {DAY - timedelta(days=1): 9, DAY: 2, DAY + timedelta(days=1): 3}
    assert hours_since_report(item, DAY + timedelta(days=1), record) == 5


def test_offline_falls_back_to_last_planned_hours():
    item = exam_item()
    item.planned_hours = {(DAY + timedelta(days=i)).isoformat(): 0.0 for i in range(3)}
    assert current_belief(item, DAY + timedelta(days=3)) == pytest.approx(
        current_belief(item, DAY + timedelta(days=3), studied={}))


# Day-by-day planning

def test_routine_tapers_as_predicted_mastery_rises():
    busy = busy_from_pattern("typical", DAY, 31, TZ)
    plan = make_plan(busy, DAY + timedelta(days=10), initial_belief("Med"), "Med", now=MORNING)
    hours = [ROUTINE_HOURS[d["action"]] for d in plan.days]
    assert hours == sorted(hours, reverse=True) and len(set(hours)) > 1
    levels = [expected_level(d["belief"]) for d in plan.days]
    assert levels == sorted(levels)


def test_each_day_uses_a_routine_that_fits():
    busy = busy_from_pattern("heavy", DAY, 31, TZ)
    plan = make_plan(busy, DAY + timedelta(days=10), initial_belief("Low"), "Med", now=MORNING)
    assert all(d["shortfall"] == 0 for d in plan.days)
    assert "Intense" in plan.skipped


def test_forced_routine_applies_every_day():
    plan = make_plan([], DAY + timedelta(days=10), "Low", "Med", now=MORNING, action="Light")
    assert {d["action"] for d in plan.days} == {"Light"} and plan.overridden


def test_session_colours_blocks_by_their_day_and_records_draft_hours():
    item = exam_item()
    item.due = DAY + timedelta(days=10)
    s = Session.offline([item], "typical", MORNING)
    s.replan()
    actions = {s.block_routine(item, b) for b in s.draft["final"]}
    assert actions == {d["action"] for d in s.plans["final"].days if d["blocks"]}
    old = s.draft["final"][0]
    routine = s.block_routine(item, old)
    new = (old[0] + timedelta(minutes=30), old[1] + timedelta(minutes=30))
    s.move_block("final", old, new)
    assert s.block_routine(item, new) == routine


def planned_session():
    item = exam_item()
    item.due = DAY + timedelta(days=10)
    s = Session.offline([item], "typical", MORNING)
    s.replan()
    return s, item


def test_belief_path_starts_today_and_follows_the_plan():
    s, item = planned_session()
    path = s.belief_path("final")
    assert path[0]["belief"] == pytest.approx(current_belief(item, DAY))
    assert len(path) == len(s.plans["final"].days) + 1 and path[-1]["end"]
    for row, day in zip(path, s.plans["final"].days):
        assert row["belief"] == pytest.approx(day["belief"])
    levels = [expected_level(r["belief"]) for r in path]
    assert levels == sorted(levels)


def test_belief_path_reflects_manual_edits():
    s, item = planned_session()
    before = expected_level(s.belief_path("final")[-1]["belief"])
    for block in list(s.draft["final"])[:4]:
        s.delete_block("final", block)
    after = expected_level(s.belief_path("final")[-1]["belief"])
    assert after < before

"""Tests for the editable draft used by the GUI (offline, plus a fake Google service)."""

from datetime import date, datetime, timedelta, timezone

import pytest

from planner.items import Item, make_id, record_report
from planner.session import Session

TZ = timezone(timedelta(hours=-8))
DAY = date(2026, 12, 7)
MORNING = datetime(2026, 12, 7, 8, 0, tzinfo=TZ)


def items():
    final = Item("final", "exam", "Final", DAY + timedelta(days=10), difficulty="Med")
    record_report(final, "Low", DAY)
    lab = Item("lab", "assignment", "Lab", DAY + timedelta(days=4), hours=6)
    return [final, lab]


def session():
    s = Session.offline(items(), "typical", MORNING)
    s.replan()
    return s


def test_replan_fills_draft_for_every_item():
    s = session()
    assert s.hours_planned("lab") == 6
    assert s.hours_planned("final") > 0
    assert not s.conflicts()


def test_replanning_one_item_keeps_the_others():
    s = session()
    lab_before = list(s.draft["lab"])
    s.item("final").action = "Light"
    s.replan(["final"])
    assert s.draft["lab"] == lab_before
    assert s.plans["final"].action == "Light"
    assert not s.conflicts()


def test_manual_edits_are_overwritten_by_replan():
    s = session()
    old = s.draft["final"][0]
    new = (old[0] + timedelta(hours=1), old[1] + timedelta(hours=1))
    s.move_block("final", old, new)
    assert new in s.draft["final"]
    s.replan(["final"])
    assert new not in s.draft["final"]


def test_moving_onto_busy_time_is_flagged():
    s = session()
    old = s.draft["lab"][0]
    class_start = datetime(2026, 12, 7, 10, 0, tzinfo=TZ)  # typical calendar has class 9-2
    s.move_block("lab", old, (class_start, class_start + (old[1] - old[0])))
    assert ("lab", (class_start, class_start + (old[1] - old[0]))) in s.conflicts()


def test_changes_diff_against_synced():
    s = session()
    s.synced = {iid: {b: f"id{n}" for n, b in enumerate(blocks)} for iid, blocks in s.draft.items()}
    assert s.changes() == ([], [])
    victim = s.draft["lab"][0]
    s.delete_block("lab", victim)
    to_delete, to_add = s.changes()
    assert [(iid, b) for iid, b, _ in to_delete] == [("lab", victim)] and to_add == []


class FakeEvents:
    def __init__(self):
        self.inserted, self.deleted = [], []

    def insert(self, calendarId, body):
        self.inserted.append(body)
        return self

    def delete(self, calendarId, eventId):
        self.deleted.append(eventId)
        return self

    def execute(self):
        return {"id": f"ev{len(self.inserted)}"}


class FakeService:
    def __init__(self):
        self._events = FakeEvents()

    def events(self):
        return self._events


def test_sync_writes_only_changes_and_tags_blocks():
    s = session()
    s.online, s.service, s.calendar_id = True, FakeService(), "cal"
    deleted, added = s.sync()
    total = sum(len(b) for b in s.draft.values())
    assert (deleted, added) == (0, total)
    body = s.service._events.inserted[0]
    assert body["extendedProperties"]["private"]["item"] in {"final", "lab"}
    assert s.changes() == ([], [])

    # Move one block: the next sync deletes one event and inserts one.
    old = s.draft["lab"][0]
    s.move_block("lab", old, (old[0] + timedelta(minutes=30), old[1] + timedelta(minutes=30)))
    assert s.sync() == (1, 1)
    # The exam's routine was remembered for belief tracking.
    assert s.item("final").last_action == s.plans["final"].action


def test_offline_session_refuses_to_sync():
    with pytest.raises(RuntimeError):
        session().sync()

"""Exams and assignments the student is planning for, stored in data/items.json."""

import json
import re
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from planner.belief import UNIFORM, roll_forward, update

ITEMS_FILE = Path(__file__).resolve().parent.parent / "data" / "items.json"
DATE_FIELDS = ("due", "belief_date")


@dataclass
class Item:
    id: str
    kind: str               # "exam" or "assignment"
    name: str
    due: date               # exam date or assignment due date
    difficulty: str = None  # exam only
    action: str = None      # exam only: forced routine; None means use the recommendation
    hours: float = None     # assignment only: total estimated hours
    # Exam belief tracking. belief is P(current mastery) at the start of belief_date after
    # that day's self-report. base is the same day's belief before the report, so a second
    # report on the same day replaces the first instead of counting twice.
    belief: dict = None
    base: dict = None
    belief_date: date = None
    report: str = None
    last_action: str = None    # first-day routine of the plan most recently written
    last_schedule: str = None
    # Hours planned per day ({"YYYY-MM-DD": hours}) in the last written plan. Used as the
    # study record when no calendar is available (offline); online, passed calendar blocks are used.
    planned_hours: dict = None

    def to_json(self):
        d = asdict(self)
        for key in DATE_FIELDS:
            if d[key] is not None:
                d[key] = d[key].isoformat()
        return {k: v for k, v in d.items() if v is not None}

    @classmethod
    def from_json(cls, d):
        d = dict(d)
        for key in DATE_FIELDS:
            if key in d:
                d[key] = date.fromisoformat(d[key])
        return cls(**d)


def make_id(name, existing):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "item"
    item_id, n = base, 2
    while item_id in existing:
        item_id, n = f"{base}-{n}", n + 1
    return item_id


def load_items(path=ITEMS_FILE):
    if not path.exists():
        return []
    return [Item.from_json(d) for d in json.loads(path.read_text())]


def save_items(items, path=ITEMS_FILE):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps([i.to_json() for i in items], indent=2))


def _study_record(item, studied):
    """Hours studied per day for this exam: the calendar record if given, else the last plan."""
    if studied is not None:
        return studied
    if item.planned_hours:
        return {date.fromisoformat(d): h for d, h in item.planned_hours.items()}
    return None


def current_belief(item, today, params=None, studied=None):
    """The exam's belief about current mastery on a given day, rolled forward from the last report.

    studied ({date: hours}) is the study actually done for this exam, normally the study
    blocks in the calendar that have already passed. Each day since the last report
    applies that many hours of learning (no study means slight forgetting). Without a
    record, the last written plan is assumed to have been followed.
    """
    if item.belief_date >= today:
        return item.belief
    return roll_forward(
        item.belief, item.belief_date, today, item.due, item.last_action or "Rest",
        item.difficulty, item.last_schedule or "Normal", params,
        hours_by_day=_study_record(item, studied),
    )


def hours_since_report(item, today, studied=None):
    """Study hours recorded for this exam from the day of the last report up to today."""
    record = _study_record(item, studied) or {}
    return sum(h for d, h in record.items() if item.belief_date <= d <= today)


def record_report(item, level, today, params=None, studied=None):
    """Apply a self-report to an exam's belief: predict up to today, then update."""
    if item.belief_date is None:
        item.base = dict(UNIFORM)
    elif item.belief_date < today:
        item.base = current_belief(item, today, params, studied)
    item.belief_date, item.report = today, level
    item.belief = update(item.base, level, params)


def advance_belief(item, today, params=None, studied=None):
    """Move the stored belief to today without a report, e.g. before the plan changes."""
    if item.belief_date < today:
        item.belief = item.base = current_belief(item, today, params, studied)
        item.belief_date, item.report = today, None


def remember_plans(items, plans, today, params=None, studied=None):
    """After plans are written, fix each exam's belief at today and store what was planned,
    so the belief can be rolled forward until the next self-report.

    studied: {item_id: {date: hours}} from the calendar, if available.
    """
    by_id = {i.id: i for i in items}
    for p in plans:
        if p.kind == "exam" and p.item_id in by_id:
            item = by_id[p.item_id]
            advance_belief(item, today, params, (studied or {}).get(item.id))
            item.last_action, item.last_schedule = p.action, p.schedule
            item.planned_hours = {
                d["day"].isoformat(): sum((e - s).total_seconds() for s, e in d["blocks"]) / 3600
                for d in p.days
            }

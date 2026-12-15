"""An editable draft of planner blocks, synced to Google Calendar on request.

The GUI works on a Session: it re-plans items into the draft, lets the student move,
resize or delete blocks, and only touches Google when sync() is called. Re-planning an
item regenerates all of its future draft blocks, so manual edits to that item are lost.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from planner.calendar_client import (
    busy_calendar_ids, busy_intervals, get_or_create_calendar, hours_done, insert_event,
    planner_events, studied_by_day, ACTION_COLORS, ASSIGNMENT_COLOR,
)
from planner.belief import predict
from planner.items import current_belief, remember_plans
from planner.planner import MEASURE_DAYS, PLAN_DAYS, plan_items
from planner.scheduling import days_left_state
from planner.synthetic import busy_from_pattern

HISTORY_DAYS = 180


def _hours(blocks):
    return sum((e - s).total_seconds() for s, e in blocks) / 3600


@dataclass
class Session:
    items: list
    now: datetime
    external: list                                 # busy time from other calendars (or synthetic)
    fixed: list = field(default_factory=list)      # planner-calendar events the draft never edits
    draft: dict = field(default_factory=dict)      # item_id -> [(start, end)] future blocks
    synced: dict = field(default_factory=dict)     # item_id -> {(start, end): google event id}
    done_hours: dict = field(default_factory=dict)  # assignment hours already completed
    plans: dict = field(default_factory=dict)      # item_id -> Plan from the latest re-plan
    studied: dict = None                           # exam item_id -> {date: hours} from passed blocks
    block_action: dict = field(default_factory=dict)  # (item_id, block) -> that day's routine
    online: bool = False
    service: object = None
    calendar_id: str = None

    @classmethod
    def offline(cls, items, pattern, now):
        """A session against a synthetic weekly calendar (no Google access)."""
        busy = busy_from_pattern(pattern, now.date(), MEASURE_DAYS + 1, now.tzinfo)
        return cls(items=items, now=now, external=busy)

    @classmethod
    def from_google(cls, service, items, now):
        """A session whose draft starts as the planner blocks currently in Google Calendar."""
        cal_id = get_or_create_calendar(service)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = midnight + timedelta(days=MEASURE_DAYS + 1)
        sources = busy_calendar_ids(service, exclude=[cal_id])
        external = busy_intervals(service, midnight, end, sources)
        events = planner_events(service, cal_id, now - timedelta(days=HISTORY_DAYS), end)

        ids = {i.id for i in items}
        session = cls(items=items, now=now, external=external, online=True,
                      service=service, calendar_id=cal_id)
        for e in events:
            if e["item"] in ids and e["start"] >= now:
                block = (e["start"], e["end"])
                session.draft.setdefault(e["item"], []).append(block)
                session.synced.setdefault(e["item"], {})[block] = e["id"]
            elif e["item"] is not None and e["item"] not in ids and e["start"] >= now:
                # Future blocks of an item that no longer exists: delete them on the next sync.
                session.synced.setdefault(e["item"], {})[(e["start"], e["end"])] = e["id"]
            else:
                session.fixed.append((e["start"], e["end"]))
        session.done_hours = {i.id: hours_done(events, i.id, now) for i in items if i.kind == "assignment"}
        session.studied = {i.id: studied_by_day(events, i.id, now) for i in items if i.kind == "exam"}
        colour_to_action = {c: a for a, c in ACTION_COLORS.items()}
        for e in events:
            if e["item"] in session.draft and e.get("color") in colour_to_action:
                session.block_action[(e["item"], (e["start"], e["end"]))] = colour_to_action[e["color"]]
        for blocks in session.draft.values():
            blocks.sort()
        return session

    def item(self, item_id):
        return next(i for i in self.items if i.id == item_id)

    def busy_for(self, target_ids):
        """Everything a re-plan of target_ids must work around."""
        others = [b for iid, blocks in self.draft.items() if iid not in target_ids for b in blocks]
        return self.external + self.fixed + others

    def replan(self, ids=None, utility=None):
        """Regenerate draft blocks for the given items (all if None). Returns the plans."""
        targets = [i for i in self.items if ids is None or i.id in ids]
        target_ids = {t.id for t in targets}
        plans = plan_items(targets, self.busy_for(target_ids), self.now,
                           done_hours=self.done_hours, utility=utility, studied=self.studied)
        for t in targets:
            self.draft[t.id] = []
            self.plans.pop(t.id, None)
        self.block_action = {k: v for k, v in self.block_action.items() if k[0] not in target_ids}
        for p in plans:
            self.draft[p.item_id] = sorted(p.blocks)
            self.plans[p.item_id] = p
            if p.kind == "exam":
                for d in p.days:
                    for b in d["blocks"]:
                        self.block_action[(p.item_id, b)] = d["action"]
        return plans

    def belief_path(self, item_id):
        """Belief about an exam's mastery at the start of each planned day.

        The first row is today's belief. Later rows are predicted from the study hours
        currently in the draft (so manual edits count), ending with the belief after the
        last planned day. Each row: day, hours, routine, belief, and end (True on the last row).
        """
        item = self.item(item_id)
        today = self.now.date()
        studied = self.studied_for(item_id)
        belief = current_belief(item, today, studied=studied)
        plan = self.plans.get(item_id)
        schedule = (plan.schedule if plan else item.last_schedule) or "Normal"
        rows = []
        n_days = max(0, min(PLAN_DAYS, (item.due - today).days))
        for i in range(n_days):
            day = today + timedelta(days=i)
            blocks = sorted(b for b in self.draft.get(item_id, []) if b[0].date() == day)
            hours = _hours(blocks) + ((studied or {}).get(day, 0.0) if day == today else 0.0)
            routine = self.block_routine(item, blocks[0]) if blocks else "Rest"
            rows.append({"day": day, "hours": hours, "routine": routine, "belief": belief, "end": False})
            belief = predict(belief, hours, item.difficulty, days_left_state((item.due - day).days), schedule)
        rows.append({"day": today + timedelta(days=n_days), "hours": 0.0, "routine": "", "belief": belief, "end": True})
        return rows

    def studied_for(self, item_id):
        """Study record for an exam: passed calendar blocks online, None offline."""
        return None if self.studied is None else self.studied.get(item_id, {})

    def move_block(self, item_id, old, new):
        blocks = self.draft[item_id]
        blocks[blocks.index(old)] = new
        blocks.sort()
        if (item_id, old) in self.block_action:
            self.block_action[(item_id, new)] = self.block_action.pop((item_id, old))

    def delete_block(self, item_id, block):
        self.draft[item_id].remove(block)
        self.block_action.pop((item_id, block), None)

    def remove_item(self, item_id):
        self.items = [i for i in self.items if i.id != item_id]
        self.draft.pop(item_id, None)
        self.plans.pop(item_id, None)

    def conflicts(self):
        """Draft blocks that overlap busy time or another draft block, as (item_id, block)."""
        out = []
        all_blocks = [(iid, b) for iid, blocks in self.draft.items() for b in blocks]
        busy = self.external + self.fixed
        for n, (iid, (s, e)) in enumerate(all_blocks):
            clash = any(s < b1 and b0 < e for b0, b1 in busy) or any(
                s < e2 and s2 < e for m, (_, (s2, e2)) in enumerate(all_blocks) if m != n)
            if clash:
                out.append((iid, (s, e)))
        return out

    def changes(self):
        """Blocks to delete from and add to Google to make it match the draft."""
        to_delete, to_add = [], []
        for iid in set(self.draft) | set(self.synced):
            current = self.synced.get(iid, {})
            wanted = set(self.draft.get(iid, []))
            to_delete += [(iid, b, eid) for b, eid in current.items() if b not in wanted]
            to_add += [(iid, b) for b in sorted(wanted) if b not in current]
        return to_delete, to_add

    def hours_planned(self, item_id):
        return _hours(self.draft.get(item_id, []))

    def sync(self):
        """Write the draft to Google: delete removed blocks, insert new ones. Returns counts."""
        if not self.online:
            raise RuntimeError("Offline session: nothing to sync to.")
        to_delete, to_add = self.changes()
        for iid, block, eid in to_delete:
            self.service.events().delete(calendarId=self.calendar_id, eventId=eid).execute()
            del self.synced[iid][block]

        by_day = {}
        for iid, (s, e) in to_add:
            by_day.setdefault((iid, s.date()), []).append((s, e))
        ids = {i.id for i in self.items}
        for (iid, day), _ in sorted(by_day.items()):
            if iid not in ids:
                continue
            item = self.item(iid)
            day_blocks = sorted(b for b in self.draft[iid] if b[0].date() == day)
            for s, e in sorted(by_day[(iid, day)]):
                n = day_blocks.index((s, e)) + 1
                ev = insert_event(
                    self.service, self.calendar_id, self._title(item, n, len(day_blocks)), s, e,
                    description="Planned with the COSC329 study planner.",
                    color_id=self._color(item, (s, e)), item_id=iid,
                )
                self.synced.setdefault(iid, {})[(s, e)] = ev["id"]
        remember_plans(self.items, list(self.plans.values()), self.now.date(), studied=self.studied)
        # The draft, including manual edits, is what was actually scheduled.
        for item in self.items:
            if item.kind == "exam" and item.id in self.draft:
                hours = {}
                for s, e in self.draft[item.id]:
                    key = s.date().isoformat()
                    hours[key] = hours.get(key, 0.0) + (e - s).total_seconds() / 3600
                item.planned_hours = hours
        return len(to_delete), len(to_add)

    def routine(self, item):
        """Today's routine for an exam."""
        plan = self.plans.get(item.id)
        return plan.action if plan else (item.action or item.last_action)

    def block_routine(self, item, block):
        """The routine of the day a block belongs to."""
        return self.block_action.get((item.id, block)) or self.routine(item)

    def _title(self, item, n, total):
        prefix = "Study" if item.kind == "exam" else "Work"
        return f"{prefix}: {item.name} ({n}/{total})"

    def _color(self, item, block):
        return ACTION_COLORS.get(self.block_routine(item, block)) if item.kind == "exam" else ASSIGNMENT_COLOR

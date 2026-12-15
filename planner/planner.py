"""End-to-end planning: calendar availability -> network evidence -> decision -> blocks.

Exams go through the Bayesian network and expected utility. Assignments have a fixed
hour estimate and are spread evenly up to the day before they are due. When several
items are planned together, the earliest deadline claims time first and later items
work around it.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from planner.belief import predict
from planner.decision import expected_utilities, schedule_from_free_hours
from planner.inference import Inference
from planner.items import current_belief
from planner.network import LEVELS
from planner.scheduling import day_record, days_left_state, free_hours_by_day, place_day, spread_hours

MEASURE_DAYS = 30  # how far ahead availability is measured
PLAN_DAYS = 7      # how far ahead blocks are written


@dataclass
class Plan:
    kind: str                      # "exam" or "assignment"
    days_left: int
    days: list = field(default_factory=list)
    item_id: str = None
    name: str = ""
    # exam fields
    action: str = None   # first day's routine; each day's routine is in days[i]['action']
    eus: dict = None     # first day's expected utilities
    days_state: str = None
    avg_free_hours: float = None
    schedule: str = None
    skipped: list = field(default_factory=list)  # better-EU actions that did not fit the calendar
    overridden: bool = False                     # action forced by the student
    belief: dict = None  # P(current mastery) used for the decision
    # assignment fields
    hours_needed: float = None
    unplaced: float = 0.0  # hours that will not fit before the buffer day at current availability

    @property
    def blocks(self):
        return [b for d in self.days for b in d["blocks"]]

    @property
    def total_hours(self):
        return sum((e - s).total_seconds() for s, e in self.blocks) / 3600

    @property
    def shortfall(self):
        return sum(d["shortfall"] for d in self.days)

    @property
    def evening_hours(self):
        return sum(d["evening_hours"] for d in self.days)


def make_plan(busy, exam_date, prior, difficulty, now=None, inf=None, action=None, utility=None, **evidence):
    """Plan study for one exam, one day at a time.

    Each day's routine is chosen by expected utility from the belief predicted after the
    planned study of the days before it, with one fewer day left. If the best routine's
    blocks do not fit that day, the next best that fits is used (Rest always fits).

    prior: a mastery level, or a belief {level: p} from self-reports.
    busy: (start, end) aware datetimes covering at least the next MEASURE_DAYS.
    action: force this routine every day instead of the recommendation.
    utility: utility weights (default DEFAULT_UTILITY).
    evidence: optional extra evidence passed to the network.
    """
    now = now or datetime.now().astimezone()
    inf = inf or Inference()
    tz, today = now.tzinfo, now.date()
    days_left = (exam_date - today).days
    days_state = days_left_state(days_left)

    # Availability is averaged over the days the routine would actually run.
    hours = free_hours_by_day(today, min(days_left, MEASURE_DAYS), tz, busy, now)
    avg_free = sum(hours) / len(hours)
    schedule = schedule_from_free_hours(avg_free)

    belief = dict(prior) if isinstance(prior, dict) else {lvl: float(lvl == prior) for lvl in LEVELS}
    plan = Plan("exam", days_left, days_state=days_state, avg_free_hours=avg_free, schedule=schedule,
                overridden=bool(action))
    for i in range(min(days_left, PLAN_DAYS)):
        day = today + timedelta(days=i)
        state = days_left_state(days_left - i)
        eus = expected_utilities(inf, belief, difficulty, state, schedule=schedule, utility=utility, **evidence)
        candidates = [action] if action else sorted(eus, key=eus.get, reverse=True)
        skipped = []
        for candidate in candidates:
            blocks, short = place_day(day, tz, busy, candidate, now)
            if short == 0 or action:
                break
            skipped.append(candidate)
        record = day_record(day, tz, blocks, short)
        record.update(action=candidate, eus=eus, belief=belief, skipped=skipped)
        plan.days.append(record)
        for a in skipped:
            if a not in plan.skipped:
                plan.skipped.append(a)
        # Look ahead: tomorrow's decision starts from the belief after today's planned study.
        studied = sum((e - s).total_seconds() for s, e in blocks) / 3600
        belief = predict(belief, studied, difficulty, state, schedule)

    first = plan.days[0]
    plan.action, plan.eus = first["action"], first["eus"]
    return plan


def plan_assignment(busy, due, hours_needed, now=None):
    """Spread the remaining hours evenly from today to the day before the due date."""
    now = now or datetime.now().astimezone()
    tz, today = now.tzinfo, now.date()
    days_left = (due - today).days
    work_days = max(1, days_left - 1)  # keep the last day free when there is room
    days, unplaced = spread_hours(today, work_days, tz, busy, hours_needed, now)
    return Plan("assignment", days_left, days=days[:PLAN_DAYS], hours_needed=hours_needed, unplaced=unplaced)


def plan_items(items, busy, now=None, inf=None, done_hours=None, utility=None, studied=None):
    """Plan several items earliest deadline first. Each item's blocks become busy for the next.

    done_hours: {item_id: hours already completed} for assignments.
    studied: {item_id: {date: hours}} study done for exams (passed calendar blocks), if known.
    Items whose date has passed are skipped.
    """
    now = now or datetime.now().astimezone()
    inf = inf or Inference()
    done_hours = done_hours or {}
    busy = list(busy)
    plans = []
    for item in sorted(items, key=lambda i: (i.due, i.name)):
        if (item.due - now.date()).days < (1 if item.kind == "exam" else 0):
            continue
        if item.kind == "exam":
            belief = current_belief(item, now.date(), studied=(studied or {}).get(item.id))
            plan = make_plan(busy, item.due, belief, item.difficulty, now, inf, item.action, utility)
            plan.belief = belief
        else:
            remaining = max(0.0, item.hours - done_hours.get(item.id, 0.0))
            plan = plan_assignment(busy, item.due, remaining, now)
        plan.item_id, plan.name = item.id, item.name
        busy.extend(plan.blocks)
        plans.append(plan)
    return plans


def describe(plan):
    if plan.kind == "assignment":
        lines = [
            f"{plan.name or 'Assignment'}: due in {plan.days_left} days, {plan.hours_needed:.1f}h of work remaining",
        ]
        if plan.unplaced > 0:
            lines.append(f"  warning: {plan.unplaced:.1f}h will not fit before the buffer day")
    else:
        lines = [
            f"{plan.name or 'Exam'}: exam in {plan.days_left} days ({plan.days_state}); "
            f"average free time {plan.avg_free_hours:.1f}h/day ({plan.schedule} schedule)",
        ]
        if plan.belief:
            lines.append("  Belief about current mastery: " + ", ".join(f"{k} {v:.2f}" for k, v in plan.belief.items()))
        lines += [
            "  Expected utility today: " + ", ".join(f"{a} {v:.1f}" for a, v in plan.eus.items()),
            "  Routine: " + ("set by student" if plan.overridden else "chosen day by day from the predicted belief"),
        ]
    for d in plan.days:
        blocks = ", ".join(f"{s:%H:%M}-{e:%H:%M}" for s, e in d["blocks"]) or "none"
        note = f"  (short {d['shortfall']:.1f}h)" if d["shortfall"] > 0 else ""
        if plan.kind == "exam":
            b = d["belief"]
            extra = f"  [mastery L/M/H {b['Low']:.2f}/{b['Med']:.2f}/{b['High']:.2f}"
            extra += f"; did not fit: {', '.join(d['skipped'])}]" if d["skipped"] else "]"
            lines.append(f"    {d['day']:%a %b %d} {d['action']:<8}: {blocks}{note}{extra}")
        else:
            lines.append(f"    {d['day']:%a %b %d}: {blocks}{note}")
    lines.append(
        f"  Next {len(plan.days)} days: {plan.total_hours:.1f}h planned, "
        f"{plan.evening_hours:.1f}h in the evening, {plan.shortfall:.1f}h short"
    )
    return "\n".join(lines)

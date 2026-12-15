"""Manage exams and assignments and write their blocks to Google Calendar.

Examples:
    python scripts/planner_cli.py add-exam "COSC329 final" --date 2026-12-14 --understanding Low --difficulty Hard
    python scripts/planner_cli.py add-assignment "Lab 5" --due 2026-12-08 --hours 6
    python scripts/planner_cli.py list
    python scripts/planner_cli.py plan --dry-run              plan everything
    python scripts/planner_cli.py report cosc329-final --level Med   daily self-report, re-plans that exam
    python scripts/planner_cli.py update cosc329-final --action Moderate
    python scripts/planner_cli.py plan cosc329-final          re-plan only that exam
    python scripts/planner_cli.py remove lab-5
"""

import argparse
import sys
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
warnings.filterwarnings("ignore", category=FutureWarning)

from planner.calendar_client import (
    busy_calendar_ids, busy_intervals, delete_future_blocks, get_or_create_calendar,
    get_service, hours_done, planner_events, studied_by_day, write_plan,
)
from planner.items import (
    Item, current_belief, hours_since_report, load_items, make_id, record_report, remember_plans, save_items,
)
from planner.planner import MEASURE_DAYS, describe, plan_items

LEVELS = ["Low", "Med", "High"]
ACTIONS = ["Intense", "Moderate", "Light", "Rest"]
HISTORY_DAYS = 180  # how far back to look for completed assignment blocks


def fmt_belief(b):
    return ", ".join(f"{k} {b[k]:.2f}" for k in LEVELS)


def find(items, item_id):
    for i in items:
        if i.id == item_id:
            return i
    sys.exit(f"No item with id '{item_id}'. Use 'list' to see ids.")


def cmd_add_exam(args, items):
    item = Item(make_id(args.name, {i.id for i in items}), "exam", args.name, args.date,
                difficulty=args.difficulty)
    record_report(item, args.understanding, date.today())
    items.append(item)
    save_items(items)
    print(f"Added exam '{item.id}'. Belief about current mastery: {fmt_belief(item.belief)}")
    print(f"Run 'plan {item.id}' to schedule it.")


def cmd_add_assignment(args, items):
    item = Item(make_id(args.name, {i.id for i in items}), "assignment", args.name, args.due, hours=args.hours)
    items.append(item)
    save_items(items)
    print(f"Added assignment '{item.id}'. Run 'plan {item.id}' to schedule it.")


def cmd_list(args, items):
    if not items:
        print("No items. Add one with add-exam or add-assignment.")
    for i in sorted(items, key=lambda i: i.due):
        if i.kind == "exam":
            routine = i.action or "recommended"
            belief = "/".join(f"{current_belief(i, date.today())[k]:.2f}" for k in LEVELS)
            report = f"last report {i.report} on {i.belief_date}" if i.report else "no report today"
            extra = f"{i.difficulty}, routine {routine}, mastery L/M/H {belief}, {report}"
        else:
            extra = f"{i.hours:g}h estimated"
        print(f"{i.id:24s} {i.kind:10s} {i.due}  {i.name}  ({extra})")


def cmd_update(args, items):
    item = find(items, args.id)
    if item.kind == "exam":
        if args.hours is not None:
            sys.exit("Exams use routines, not hours. Use --action instead.")
        if args.action:
            item.action = None if args.action == "auto" else args.action
        if args.difficulty:
            item.difficulty = args.difficulty
    else:
        if args.action or args.difficulty:
            sys.exit("Assignments only take --hours and --due.")
        if args.hours is not None:
            item.hours = args.hours
    if args.due:
        item.due = args.due
    save_items(items)
    print(f"Updated '{item.id}'. Run 'plan {item.id}' to apply it to the calendar.")


def connect(now):
    service = get_service()
    cal_id = get_or_create_calendar(service)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    events = planner_events(service, cal_id, now - timedelta(days=HISTORY_DAYS),
                            midnight + timedelta(days=MEASURE_DAYS + 1))
    return service, cal_id, midnight, events


def cmd_plan(args, items):
    targets = [find(items, i) for i in args.ids] if args.ids else items
    if not targets:
        sys.exit("Nothing to plan.")
    target_ids = {t.id for t in targets}

    now = datetime.now().astimezone()
    service, cal_id, midnight, events = connect(now)
    sources = busy_calendar_ids(service, exclude=[cal_id])
    busy = busy_intervals(service, midnight, midnight + timedelta(days=MEASURE_DAYS + 1), sources)
    # Other items' blocks (and anything else in the planner calendar) stay fixed.
    busy += [(e["start"], e["end"]) for e in events if e["item"] not in target_ids or e["start"] < now]
    done = {t.id: hours_done(events, t.id, now) for t in targets if t.kind == "assignment"}
    studied = {t.id: studied_by_day(events, t.id, now) for t in targets if t.kind == "exam"}

    plans = plan_items(targets, busy, now, done_hours=done, studied=studied)
    for p in plans:
        print(describe(p), "\n")

    if args.dry_run:
        print("Dry run: nothing written.")
        return
    removed = delete_future_blocks(service, cal_id, events, target_ids, now)
    created = sum(write_plan(service, cal_id, p) for p in plans)

    remember_plans(items, plans, now.date(), studied=studied)
    save_items(items)
    print(f"Removed {removed} old block(s), created {created}.")


def cmd_report(args, items):
    item = find(items, args.id)
    if item.kind != "exam":
        sys.exit("Self-reports apply to exams only.")
    # Passed study blocks in the calendar count as study done since the last report.
    now = datetime.now().astimezone()
    _, _, _, events = connect(now)
    studied = studied_by_day(events, item.id, now)
    before = current_belief(item, date.today(), studied=studied)
    hours = hours_since_report(item, date.today(), studied)
    record_report(item, args.level, date.today(), studied=studied)
    save_items(items)
    print(f"Study logged in the calendar since the last report: {hours:.1f}h")
    print("Belief about current mastery")
    print(f"  before report: {fmt_belief(before)}")
    print(f"  after report:  {fmt_belief(item.belief)}\n")
    args.ids = [item.id]
    cmd_plan(args, items)


def cmd_remove(args, items):
    item = find(items, args.id)
    now = datetime.now().astimezone()
    service, cal_id, _, events = connect(now)
    removed = delete_future_blocks(service, cal_id, events, [item.id], now)
    save_items([i for i in items if i.id != item.id])
    print(f"Removed '{item.id}' and {removed} future block(s).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add-exam")
    p.add_argument("name")
    p.add_argument("--date", required=True, type=date.fromisoformat)
    p.add_argument("--understanding", required=True, choices=LEVELS, help="student's own rating")
    p.add_argument("--difficulty", required=True, choices=["Easy", "Med", "Hard"])

    p = sub.add_parser("add-assignment")
    p.add_argument("name")
    p.add_argument("--due", required=True, type=date.fromisoformat)
    p.add_argument("--hours", required=True, type=float)

    sub.add_parser("list")

    p = sub.add_parser("update")
    p.add_argument("id")
    p.add_argument("--action", choices=ACTIONS + ["auto"], help="force an exam routine, or 'auto'")
    p.add_argument("--hours", type=float, help="new total estimate for an assignment")
    p.add_argument("--due", type=date.fromisoformat)
    p.add_argument("--difficulty", choices=["Easy", "Med", "Hard"])

    p = sub.add_parser("plan")
    p.add_argument("ids", nargs="*", help="items to re-plan (default: all)")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("report", help="record today's self-rated understanding and re-plan that exam")
    p.add_argument("id")
    p.add_argument("--level", required=True, choices=LEVELS)
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("remove")
    p.add_argument("id")

    args = ap.parse_args()
    handlers = {
        "add-exam": cmd_add_exam, "add-assignment": cmd_add_assignment, "list": cmd_list,
        "update": cmd_update, "plan": cmd_plan, "report": cmd_report, "remove": cmd_remove,
    }
    handlers[args.cmd](args, load_items())


if __name__ == "__main__":
    main()

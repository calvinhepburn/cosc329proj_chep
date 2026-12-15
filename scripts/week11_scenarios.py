"""Offline scenario simulation: student profile x difficulty x exam distance x calendar load.

Plans are made against synthetic calendars, so no Google access is needed.
Saves results/scenarios.csv and prints summary tables and one example week.
"""

import sys
import warnings
from datetime import datetime, timedelta, timezone
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore", category=FutureWarning)

import pandas as pd

from planner.inference import Inference
from planner.network import STATES
from planner.planner import MEASURE_DAYS, describe, make_plan
from planner.synthetic import WEEKLY_PATTERNS, busy_from_pattern

PROFILES = {"struggling": "Low", "average": "Med", "advanced": "High"}
EXAM_IN = [2, 5, 10]  # one example per DaysLeft state
# Fixed start (Monday 8am) so results are reproducible.
NOW = datetime(2026, 12, 7, 8, 0, tzinfo=timezone(timedelta(hours=-8)))


def run():
    inf = Inference()
    calendars = {
        name: busy_from_pattern(name, NOW.date(), MEASURE_DAYS + 1, NOW.tzinfo) for name in WEEKLY_PATTERNS
    }
    rows, plans = [], {}
    for (profile, prior), diff, exam_in, cal in product(
        PROFILES.items(), STATES["Difficulty"], EXAM_IN, calendars
    ):
        plan = make_plan(calendars[cal], NOW.date() + timedelta(days=exam_in), prior, diff, now=NOW, inf=inf)
        plans[(profile, diff, exam_in, cal)] = plan
        rows.append({
            "profile": profile, "difficulty": diff, "exam_in_days": exam_in, "calendar": cal,
            "avg_free_hours": round(plan.avg_free_hours, 2), "schedule": plan.schedule,
            "action": plan.action, "skipped": " ".join(plan.skipped), "planned_hours": round(plan.total_hours, 2),
            "evening_hours": round(plan.evening_hours, 2), "shortfall_hours": round(plan.shortfall, 2),
            "plan_days": len(plan.days),
        })
    return pd.DataFrame(rows), plans


def main():
    df, plans = run()
    out = ROOT / "results" / "scenarios.csv"
    out.parent.mkdir(exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} scenarios to {out}\n")

    print("Average free hours per day until the exam, by calendar:")
    free = df.pivot_table(index="calendar", columns="exam_in_days", values="avg_free_hours", aggfunc="first")
    print(free.round(1).to_string(), "\n")

    index = pd.MultiIndex.from_product([list(PROFILES), STATES["Difficulty"]])
    for cal in WEEKLY_PATTERNS:
        sub = df[df.calendar == cal]
        grid = sub.pivot_table(index=["profile", "difficulty"], columns="exam_in_days", values="action", aggfunc="first")
        print(f"Chosen action, {cal} calendar (columns: days until exam):")
        print(grid.reindex(index).to_string(), "\n")

    print("Planned study hours over the planning window, by profile and calendar:")
    print(df.pivot_table(index="profile", columns="calendar", values="planned_hours", aggfunc="mean")
          .reindex(list(PROFILES)).round(1).to_string(), "\n")

    print("Scenarios needing evening hours or falling short:")
    flagged = df[(df.evening_hours > 0) | (df.shortfall_hours > 0)]
    cols = ["profile", "difficulty", "exam_in_days", "calendar", "action", "skipped", "evening_hours", "shortfall_hours"]
    print(flagged[cols].to_string(index=False) if len(flagged) else "  none", "\n")

    print("Example: struggling student, Hard concept, exam in 10 days, typical calendar")
    print(describe(plans[("struggling", "Hard", 10, "typical")]))


if __name__ == "__main__":
    main()

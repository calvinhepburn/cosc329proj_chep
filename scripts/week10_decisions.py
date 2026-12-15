"""Expected utility of every action across all scenarios; saves results/decisions.csv."""

import sys
import warnings
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore", category=FutureWarning)

import pandas as pd

from planner.decision import ACTIONS, best_action
from planner.inference import Inference
from planner.network import STATES

PROFILES = {"struggling": "Low", "average": "Med", "advanced": "High"}
# Representative free hours per day for each Schedule state
FREE_HOURS = {"Free": 12, "Normal": 8, "Busy": 4}


def main():
    inf = Inference()
    rows = []
    for (profile, prior), diff, days, (sched, hours) in product(
        PROFILES.items(), STATES["Difficulty"], STATES["DaysLeft"], FREE_HOURS.items()
    ):
        best, eus = best_action(inf, prior, diff, days, free_hours=hours)
        ranked = sorted(eus.values(), reverse=True)
        rows.append({
            "profile": profile, "difficulty": diff, "days_left": days,
            "schedule": sched, "free_hours": hours,
            **{f"EU_{a}": round(eus[a], 2) if a in eus else None for a in ACTIONS},
            "best": best, "margin": round(ranked[0] - ranked[1], 2),
        })
    df = pd.DataFrame(rows)
    out = ROOT / "results" / "decisions.csv"
    out.parent.mkdir(exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Saved {out}\n")

    index = pd.MultiIndex.from_product([list(PROFILES), STATES["Difficulty"]])
    for sched, hours in FREE_HOURS.items():
        sub = df[df.schedule == sched]
        grid = sub.pivot_table(index=["profile", "difficulty"], columns="days_left", values="best", aggfunc="first")
        print(f"Chosen action, {sched} schedule ({hours}h free per day):")
        print(grid.reindex(index)[STATES["DaysLeft"]].to_string(), "\n")

    print("Closest calls (smallest EU margin between best and runner-up):")
    cols = ["profile", "difficulty", "days_left", "schedule", "best", "margin"]
    print(df.nsmallest(5, "margin")[cols].to_string(index=False))


if __name__ == "__main__":
    main()

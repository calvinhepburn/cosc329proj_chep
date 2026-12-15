"""Compare a fixed plan with daily re-planning on simulated students.

Saves results/rolling.csv (one row per simulated run) and results/rolling_example.csv
(one student's day-by-day log), and prints summary tables.
"""

import sys
import warnings
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore", category=FutureWarning)

import numpy as np
import pandas as pd

from planner.inference import Inference
from planner.network import LEVELS
from planner.simulate import POLICIES, SPEEDS, simulate_student

RUNS = 150
EXAM_DAYS = 14
STARTS = {"struggling": "Low", "average": "Med", "advanced": "High"}
DIFFICULTIES = ["Med", "Hard"]


def main():
    inf = Inference()
    rows = []
    cells = list(product(STARTS.items(), DIFFICULTIES, SPEEDS.items()))
    for c, ((profile, start), diff, (speed_name, speed)) in enumerate(cells):
        for run in range(RUNS):
            for policy in POLICIES:
                # Same seed for every policy, so each policy faces the same students.
                rng = np.random.default_rng([c, run])
                r = simulate_student(policy, start, diff, EXAM_DAYS, speed, inf, rng)
                rows.append({"profile": profile, "difficulty": diff, "speed": speed_name,
                             "policy": policy, "run": run, **r})
    df = pd.DataFrame(rows)
    df["grade_level"] = df.grade.map(LEVELS.index)
    df["high_grade"] = df.grade == "High"
    out = ROOT / "results" / "rolling.csv"
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} runs to {out}\n")

    metrics = {"utility": "mean", "grade_level": "mean", "high_grade": "mean", "hours": "mean"}
    print("Overall, by policy:")
    print(df.groupby("policy").agg(metrics).reindex(POLICIES).round(2).to_string(), "\n")

    print("Mean utility by learning speed:")
    print(df.pivot_table(index="speed", columns="policy", values="utility")
          .reindex(list(SPEEDS))[POLICIES].round(1).to_string(), "\n")

    print("Mean utility by starting level:")
    print(df.pivot_table(index="profile", columns="policy", values="utility")
          .reindex(list(STARTS))[POLICIES].round(1).to_string(), "\n")

    print("Mean study hours by learning speed:")
    print(df.pivot_table(index="speed", columns="policy", values="hours")
          .reindex(list(SPEEDS))[POLICIES].round(1).to_string(), "\n")

    print("Belief on the true final mastery (reports policy):",
          round(df[df.policy == "reports"].belief_on_truth.mean(), 2),
          " vs no_reports:", round(df[df.policy == "no_reports"].belief_on_truth.mean(), 2), "\n")

    # Paired difference: same students, reports vs fixed.
    piv = df.pivot_table(index=["profile", "difficulty", "speed", "run"], columns="policy", values="utility")
    diff = piv["reports"] - piv["fixed"]
    se = diff.std() / np.sqrt(len(diff))
    print(f"Re-planning with reports vs fixed plan: {diff.mean():+.2f} utility per student "
          f"(95% CI {diff.mean() - 1.96 * se:+.2f} to {diff.mean() + 1.96 * se:+.2f})\n")

    _, log = simulate_student("reports", "Low", "Hard", 10, SPEEDS["fast"], inf,
                              np.random.default_rng(3), record=True)
    pd.DataFrame(log).to_csv(ROOT / "results" / "rolling_example.csv", index=False)
    print("Example: struggling student, Hard concept, fast learner, exam in 10 days")
    print(pd.DataFrame(log).to_string(index=False))


if __name__ == "__main__":
    main()

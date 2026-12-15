"""Run the Week 9 inference test cases and save the full grid to results/grade_queries.csv."""

import sys
import warnings
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore", category=FutureWarning)

import pandas as pd

from planner.inference import Inference, expected_level
from planner.network import STATES

PROFILES = {"struggling": "Low", "average": "Med", "advanced": "High"}


def grade_grid(inf):
    rows = []
    for (profile, prior), diff, days, action in product(
        PROFILES.items(), STATES["Difficulty"], STATES["DaysLeft"], STATES["Action"]
    ):
        ev = dict(PriorMastery=prior, Difficulty=diff, DaysLeft=days, Action=action, Schedule="Normal")
        g, s = inf.grade(**ev), inf.stress(**ev)
        rows.append({
            "profile": profile, "difficulty": diff, "days_left": days, "action": action,
            "P_grade_low": g["Low"], "P_grade_med": g["Med"], "P_grade_high": g["High"],
            "E_grade": expected_level(g), "P_stress_high": s["High"],
        })
    return pd.DataFrame(rows)


def fmt(dist):
    return "  ".join(f"{k}={v:.2f}" for k, v in dist.items())


def main():
    inf = Inference()
    df = grade_grid(inf)
    out = ROOT / "results" / "grade_queries.csv"
    out.parent.mkdir(exist_ok=True)
    df.round(4).to_csv(out, index=False)
    print(f"Saved {len(df)} cases to {out}\n")

    print("Expected grade (0=Low, 2=High), Med difficulty, Normal schedule:")
    sub = df[df.difficulty == "Med"].pivot_table(
        index=["profile", "days_left"], columns="action", values="E_grade"
    )[STATES["Action"]]
    sub = sub.reindex(pd.MultiIndex.from_product([list(PROFILES), STATES["DaysLeft"]]))
    print(sub.round(2).to_string(), "\n")

    print("Diagnostic: P(PriorMastery | SelfReport), uniform prior")
    for r in STATES["SelfReport"]:
        print(f"  report={r:<5} {fmt(inf.query('PriorMastery', SelfReport=r))}")
    ev = dict(Difficulty="Hard", DaysLeft="Some", Action="Moderate", Schedule="Normal")
    print("Predictive with self-report: P(ExamGrade | SelfReport, Hard, Some days, Moderate)")
    for r in STATES["SelfReport"]:
        print(f"  report={r:<5} {fmt(inf.grade(**ev, SelfReport=r))}")

    print("\nExplaining away: P(Mastery | ExamGrade=Low [, Stress=High])")
    print(f"  grade Low              {fmt(inf.mastery(ExamGrade='Low'))}")
    print(f"  grade Low, stress High {fmt(inf.mastery(ExamGrade='Low', Stress='High'))}")


if __name__ == "__main__":
    main()

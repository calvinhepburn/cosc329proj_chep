"""Sensitivity of decisions to the utility weights.

Varies the stress cost (a multiple of the baseline 0/5/15) and the value of a Med grade
(baseline 50), and records how the decisions across 81 contexts (27 scenarios x 3
schedules) change. Saves results/sensitivity_grid.csv and results/sensitivity_stress.csv.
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

from planner.decision import ACTION_HOURS, ACTIONS, DEFAULT_UTILITY, best_action
from planner.inference import Inference
from planner.network import LEVELS, STATES

PROFILES = {"struggling": "Low", "average": "Med", "advanced": "High"}
FREE_HOURS = {"Free": 12, "Normal": 8, "Busy": 4}
CONTEXTS = list(product(PROFILES.items(), STATES["Difficulty"], STATES["DaysLeft"], FREE_HOURS.items()))
BASE_STRESS = DEFAULT_UTILITY["stress_cost"]


def make_utility(stress_scale=1.0, med_value=50):
    return {
        "grade_value": {"Low": 0, "Med": med_value, "High": 100},
        "stress_cost": {k: v * stress_scale for k, v in BASE_STRESS.items()},
    }


def decisions(inf, utility):
    return [
        best_action(inf, prior, diff, days, free_hours=hours, utility=utility)[0]
        for (_, prior), diff, days, (_, hours) in CONTEXTS
    ]


def summarize(choices, baseline):
    counts = {a: choices.count(a) for a in ACTIONS}
    return {
        "changed_pct": round(100 * np.mean([c != b for c, b in zip(choices, baseline)]), 1),
        "mean_hours": round(np.mean([ACTION_HOURS[c] for c in choices]), 2),
        **{f"n_{a}": counts[a] for a in ACTIONS},
    }


def main():
    inf = Inference()
    baseline = decisions(inf, make_utility())

    grid = []
    for scale, med in product([0, 0.5, 1, 1.5, 2, 3, 4], [30, 40, 50, 60, 70]):
        grid.append({"stress_scale": scale, "med_value": med, **summarize(decisions(inf, make_utility(scale, med)), baseline)})
    grid = pd.DataFrame(grid)
    grid.to_csv(ROOT / "results" / "sensitivity_grid.csv", index=False)

    print("Percent of the 81 decisions that differ from baseline (stress x1, Med = 50):")
    print(grid.pivot(index="stress_scale", columns="med_value", values="changed_pct").to_string(), "\n")
    print("Mean daily study hours of the chosen routines:")
    print(grid.pivot(index="stress_scale", columns="med_value", values="mean_hours").to_string(), "\n")

    # Fine sweep over the stress scale alone: action mix and the scale at which each context first changes.
    scales = np.round(np.arange(0, 4.01, 0.25), 2)
    sweep, per_context = [], []
    for s in scales:
        choices = decisions(inf, make_utility(s))
        sweep.append({"stress_scale": s, **summarize(choices, baseline)})
        per_context.append(choices)
    sweep = pd.DataFrame(sweep)
    sweep.to_csv(ROOT / "results" / "sensitivity_stress.csv", index=False)
    print("Action mix as the stress cost scales (Med = 50):")
    print(sweep.set_index("stress_scale")[[f"n_{a}" for a in ACTIONS] + ["mean_hours", "changed_pct"]].to_string(), "\n")

    # How far the weight can move before each baseline decision flips.
    base_idx = list(scales).index(1.0)
    flips = []
    for i, ((profile, _), diff, days, (sched, _)) in enumerate(CONTEXTS):
        col = [per_context[j][i] for j in range(len(scales))]
        down = next((scales[j] for j in range(base_idx - 1, -1, -1) if col[j] != col[base_idx]), None)
        up = next((scales[j] for j in range(base_idx + 1, len(scales)) if col[j] != col[base_idx]), None)
        flips.append({"profile": profile, "difficulty": diff, "days_left": days, "schedule": sched,
                      "baseline": col[base_idx], "flips_below": down, "flips_above": up})
    flips = pd.DataFrame(flips)
    robust = flips[flips.flips_below.isna() & (flips.flips_above.isna() | (flips.flips_above > 2))]
    print(f"Decisions unchanged for every stress scale from 0 to 2: {len(robust)} of {len(flips)}")
    fragile = flips[(flips.flips_below == 0.75) | (flips.flips_above == 1.25)]
    print(f"Decisions that flip within +/-25% of the baseline stress cost: {len(fragile)}")
    if len(fragile):
        print(fragile.to_string(index=False))


if __name__ == "__main__":
    main()

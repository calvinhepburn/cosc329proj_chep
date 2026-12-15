"""Simulated students for evaluating daily re-planning.

Each simulated student has a true current mastery that changes day by day, and a hidden
learning speed the planner does not know. The planner only sees the student's noisy
self-reports. Policies:
    fixed       decide once on day 1 from the first self-report, keep that routine
    no_reports  re-decide daily, rolling the belief forward without new evidence
    reports     re-decide daily after each self-report (the planner's actual behaviour)
    oracle      re-decide daily knowing the true mastery (upper bound)
"""

from copy import deepcopy
from functools import lru_cache

import numpy as np

from planner.belief import initial_belief, predict, update
from planner.decision import ACTION_HOURS, DEFAULT_UTILITY, best_action
from planner.network import DEFAULT_PARAMS, LEVELS, daily_transition, score_to_levels, stress_score
from planner.scheduling import days_left_state

POLICIES = ["fixed", "no_reports", "reports", "oracle"]
SPEEDS = {"slow": 0.5, "average": 1.0, "fast": 1.5}


@lru_cache(maxsize=None)
def _true_transition(action, difficulty, days_state, schedule, speed):
    params = deepcopy(DEFAULT_PARAMS)
    params["mastery"]["gain"] = {
        a: g * speed if g > 0 else g for a, g in params["mastery"]["gain"].items()
    }
    return np.array(daily_transition(action, difficulty, days_state, schedule, params))


def _draw(rng, probs):
    return LEVELS[rng.choice(3, p=np.asarray(probs) / np.sum(probs))]


def simulate_student(policy, start, difficulty, exam_days, speed, inf, rng,
                     schedule="Normal", utility=None, record=False):
    """Run one student to exam day. Returns a result dict (and a day-by-day log if record)."""
    u = utility or DEFAULT_UTILITY
    true = start
    report = _draw(rng, DEFAULT_PARAMS["self_report"][true])
    belief = initial_belief(report)
    fixed_action, hours, log = None, 0.0, []

    for d in range(exam_days):
        state = days_left_state(exam_days - d)
        if policy == "oracle":
            action = best_action(inf, true, difficulty, state, schedule=schedule)[0]
        elif policy == "fixed":
            fixed_action = fixed_action or best_action(inf, belief, difficulty, state, schedule=schedule)[0]
            action = fixed_action
        else:
            action = best_action(inf, belief, difficulty, state, schedule=schedule)[0]
        if record:
            log.append({"day": d + 1, "days_left": exam_days - d, "true": true, "report": report,
                        **{f"b_{k}": round(v, 2) for k, v in belief.items()}, "action": action})
        hours += ACTION_HOURS[action]

        # The world moves on with the student's real learning speed...
        true = _draw(rng, _true_transition(action, difficulty, state, schedule, speed)[LEVELS.index(true)])
        # ...while the planner predicts with the average learner and corrects with a report.
        belief = predict(belief, action, difficulty, state, schedule)
        if policy in ("reports", "fixed", "oracle"):
            report = _draw(rng, DEFAULT_PARAMS["self_report"][true])
        if policy == "reports":
            belief = update(belief, report)

    sp = DEFAULT_PARAMS["stress"]
    stress = _draw(rng, score_to_levels(stress_score(action, "Few", true, schedule, sp), sp["sigma"]))
    grade = _draw(rng, DEFAULT_PARAMS["exam"][(true, stress)])
    result = {
        "final_mastery": true, "grade": grade, "stress": stress, "hours": hours,
        "utility": u["grade_value"][grade] - u["stress_cost"][stress],
        "belief_on_truth": belief[true],
    }
    return (result, log) if record else result

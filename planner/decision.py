"""Choose a daily study routine by maximum expected utility.

EU(action) = sum over grade g and stress s of P(g, s | context, action) * U(g, s)

Actions that need more daily hours than the calendar has free are excluded.
"""

import numpy as np

from planner.inference import Inference
from planner.network import LEVELS, ROUTINE_HOURS, STATES

ACTIONS = STATES["Action"]

# Daily hours per routine, used for the feasibility check and calendar blocks.
ACTION_HOURS = ROUTINE_HOURS

# U(g, s) = grade_value[g] - stress_cost[s]. Rationale in docs/utility.md.
DEFAULT_UTILITY = {
    "grade_value": {"Low": 0, "Med": 50, "High": 100},
    "stress_cost": {"Low": 0, "Med": 5, "High": 15},
}


def schedule_from_free_hours(free_hours):
    """Map average free hours per day (9am-midnight window) to a Schedule state."""
    if free_hours >= 10:
        return "Free"
    if free_hours >= 6:
        return "Normal"
    return "Busy"


def feasible_actions(free_hours=None):
    if free_hours is None:
        return list(ACTIONS)
    return [a for a in ACTIONS if ACTION_HOURS[a] <= free_hours]


def utility_table(utility=None):
    """3x3 array indexed [grade, stress]."""
    u = utility or DEFAULT_UTILITY
    g = np.array([u["grade_value"][lvl] for lvl in LEVELS], dtype=float)
    s = np.array([u["stress_cost"][lvl] for lvl in LEVELS], dtype=float)
    return g[:, None] - s[None, :]


def expected_utilities(inf, prior, difficulty, days, schedule="Normal", free_hours=None,
                       utility=None, **extra_evidence):
    """Expected utility of every feasible action for one student context.

    If free_hours is given it also sets the Schedule state.
    """
    if free_hours is not None:
        schedule = schedule_from_free_hours(free_hours)
    # prior is either a level (known mastery) or a belief {level: p} from self-reports.
    if isinstance(prior, dict):
        if not extra_evidence:
            # PriorMastery is a root, so EU under a belief is the belief-weighted mix of
            # the EU at each known level. Exact, and avoids rebuilding the network.
            per_level = {
                lvl: expected_utilities(inf, lvl, difficulty, days, schedule, free_hours, utility)
                for lvl in LEVELS
            }
            return {a: sum(prior[lvl] * per_level[lvl][a] for lvl in LEVELS) for a in per_level[LEVELS[0]]}
        inf, mastery_evidence = inf.with_belief(prior), {}
    else:
        mastery_evidence = {"PriorMastery": prior}
    table = utility_table(utility)
    result = {}
    for action in feasible_actions(free_hours):
        p = inf.joint(
            ["ExamGrade", "Stress"],
            Difficulty=difficulty, DaysLeft=days, Action=action, Schedule=schedule,
            **mastery_evidence, **extra_evidence,
        )
        result[action] = float((p * table).sum())
    return result


def best_action(inf, prior, difficulty, days, **kwargs):
    """Return (best action, expected utilities of feasible actions).

    Keyword arguments are passed to expected_utilities.
    """
    eus = expected_utilities(inf, prior, difficulty, days, **kwargs)
    return max(eus, key=eus.get), eus


if __name__ == "__main__":
    inf = Inference()
    for hours in [12, 8, 4]:
        action, eus = best_action(inf, "Low", "Med", "Some", free_hours=hours)
        print(hours, action, {a: round(v, 1) for a, v in eus.items()})

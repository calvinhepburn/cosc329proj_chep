"""Tracking a student's current mastery between days (Bayesian filtering).

Each day: predict (apply one day of the routine to the belief), then update
(condition on the student's self-reported understanding).
"""

from datetime import timedelta

from planner.inference import Inference
from planner.network import DEFAULT_PARAMS, LEVELS, build_model, daily_transition
from planner.scheduling import days_left_state

UNIFORM = {lvl: 1 / 3 for lvl in LEVELS}


def predict(belief, action, difficulty, days_state, schedule, params=None):
    """Belief after one more day of the given routine."""
    t = daily_transition(action, difficulty, days_state, schedule, params)
    return {
        lvl: sum(belief[prev] * t[i][j] for i, prev in enumerate(LEVELS))
        for j, lvl in enumerate(LEVELS)
    }


def update(belief, report, params=None):
    """Posterior over current mastery given a self-report (Bayes rule on the SelfReport CPT).

    Equivalent to querying P(PriorMastery | SelfReport) on a network whose prior is the
    belief (see update_by_network and its test); computed directly because it runs often.
    """
    lik = (params or DEFAULT_PARAMS)["self_report"]
    col = LEVELS.index(report)
    joint = {lvl: belief[lvl] * lik[lvl][col] for lvl in LEVELS}
    z = sum(joint.values())
    return {lvl: v / z for lvl, v in joint.items()}


def update_by_network(belief, report, params=None):
    """The same update by Variable Elimination on the full network."""
    inf = Inference(build_model(params or DEFAULT_PARAMS, prior_belief=belief))
    return inf.query("PriorMastery", SelfReport=report)


def initial_belief(report, params=None):
    """Belief from the student's first self-rating, starting from a uniform prior."""
    return update(UNIFORM, report, params)


def roll_forward(belief, from_day, to_day, exam_date, action, difficulty, schedule, params=None,
                 hours_by_day=None):
    """Apply predict once per day from from_day up to (not including) to_day.

    hours_by_day ({date: hours}) gives the study actually done each day; days missing
    from it count as no study. Without it, every day is assumed to follow action.
    """
    day = from_day
    while day < to_day and day < exam_date:
        studied = action if hours_by_day is None else hours_by_day.get(day, 0.0)
        belief = predict(belief, studied, difficulty, days_left_state((exam_date - day).days), schedule, params)
        day += timedelta(days=1)
    return belief


def expected_level(belief):
    return sum(LEVELS.index(lvl) * p for lvl, p in belief.items())

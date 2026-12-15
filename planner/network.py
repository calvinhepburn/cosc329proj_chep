"""Bayesian network for the study planner.

Action is a daily study routine assumed to continue until the exam. It is
re-chosen each day (receding horizon), so Mastery means mastery by exam day.
PriorMastery is the student's current mastery. SelfReport is the student's own
rating of it, a noisy reading used to update the belief each day.
"""

from copy import deepcopy
from itertools import product
from math import erf, sqrt

from pgmpy.factors.discrete import TabularCPD
from pgmpy.models import DiscreteBayesianNetwork

LEVELS = ["Low", "Med", "High"]

STATES = {
    "PriorMastery": LEVELS,
    "Difficulty": ["Easy", "Med", "Hard"],
    "DaysLeft": ["Few", "Some", "Many"],  # 1-2, 3-6, 7+ days
    "Action": ["Intense", "Moderate", "Light", "Rest"],  # 5h, 2-3h, 1h, 0h per day
    "Schedule": ["Free", "Normal", "Busy"],  # free hours per day (9am-midnight): 10+, 6-10, under 6
    "Fatigue": ["Rested", "Tired"],
    "Stress": LEVELS,
    "Mastery": LEVELS,
    "SelfReport": LEVELS,
    "ExamGrade": LEVELS,
}

# Parent order matters: the last parent varies fastest in CPT columns.
PARENTS = {
    "PriorMastery": [],
    "Difficulty": [],
    "DaysLeft": [],
    "Action": [],
    "Schedule": [],
    "Fatigue": ["Action", "DaysLeft", "Schedule"],
    "Stress": ["Action", "DaysLeft", "PriorMastery", "Schedule"],
    "Mastery": ["PriorMastery", "Difficulty", "Action", "Fatigue", "DaysLeft"],
    "SelfReport": ["PriorMastery"],
    "ExamGrade": ["Mastery", "Stress"],
}

EDGES = [(p, child) for child, ps in PARENTS.items() for p in ps]

# Daily study hours of each routine.
ROUTINE_HOURS = {"Intense": 5.0, "Moderate": 2.5, "Light": 1.0, "Rest": 0.0}

# Tunable parameters. Rationale for each value is in docs/cpt_rationale.md.
DEFAULT_PARAMS = {
    "mastery": {
        "gain": {"Intense": 0.65, "Moderate": 0.40, "Light": 0.20, "Rest": -0.05},
        "diff_mult": {"Easy": 1.0, "Med": 0.7, "Hard": 0.5},
        "fatigue_mult": {"Rested": 1.0, "Tired": 0.6},
        # Catch-up effect: fundamentals are learned faster than the last few points near the ceiling.
        "prior_mult": {"Low": 1.3, "Med": 1.0, "High": 0.8},
        "horizon": {"Few": 1.5, "Some": 2.0, "Many": 3.0},
        "sigma": 0.40,
        # One day of the routine, used to roll the belief forward between self-reports.
        "daily_step": 1.0,
        "daily_sigma": 0.25,
    },
    "stress": {
        "base": {"Few": 0.9, "Some": 0.5, "Many": 0.2},
        "load": {"Intense": 0.8, "Moderate": 0.4, "Light": 0.15, "Rest": 0.0},
        "proximity": {"Few": 1.6, "Some": 1.0, "Many": 0.6},
        "confidence": {"Low": 0.0, "Med": 0.25, "High": 0.5},
        # Busy schedules add stress on their own and make study load weigh more.
        "busy": {"Free": -0.1, "Normal": 0.0, "Busy": 0.3},
        "crowding": {"Free": 0.8, "Normal": 1.0, "Busy": 1.4},
        "sigma": 0.45,
    },
    # P(Tired | Action, DaysLeft) for a Normal schedule
    "fatigue": {
        "Intense": {"Few": 0.45, "Some": 0.60, "Many": 0.70},
        "Moderate": {"Few": 0.20, "Some": 0.25, "Many": 0.30},
        "Light": {"Few": 0.08, "Some": 0.10, "Many": 0.10},
        "Rest": {"Few": 0.05, "Some": 0.05, "Many": 0.05},
    },
    # Odds of being tired are multiplied by this for each schedule.
    "fatigue_schedule_odds": {"Free": 0.6, "Normal": 1.0, "Busy": 2.0},
    # P(SelfReport | PriorMastery): usually right, otherwise off by a level in either direction.
    "self_report": {
        "Low": [0.75, 0.20, 0.05],
        "Med": [0.15, 0.70, 0.15],
        "High": [0.05, 0.20, 0.75],
    },
    # P(ExamGrade | Mastery, Stress). Mastery dominates; high stress costs some performance.
    "exam": {
        ("Low", "Low"): [0.65, 0.30, 0.05],
        ("Low", "Med"): [0.70, 0.26, 0.04],
        ("Low", "High"): [0.80, 0.18, 0.02],
        ("Med", "Low"): [0.15, 0.60, 0.25],
        ("Med", "Med"): [0.18, 0.62, 0.20],
        ("Med", "High"): [0.32, 0.55, 0.13],
        ("High", "Low"): [0.03, 0.22, 0.75],
        ("High", "Med"): [0.04, 0.28, 0.68],
        ("High", "High"): [0.12, 0.38, 0.50],
    },
}


def _normal_cdf(x, mu, sigma):
    return 0.5 * (1 + erf((x - mu) / (sigma * sqrt(2))))


def score_to_levels(score, sigma):
    """Turn a latent score on the 0..2 scale into P(Low, Med, High).

    Cut points sit halfway between levels (0.5 and 1.5).
    """
    p_low = _normal_cdf(0.5, score, sigma)
    p_med = _normal_cdf(1.5, score, sigma) - p_low
    return [p_low, p_med, 1 - p_low - p_med]


def by_hours(hours, values):
    """Interpolate a per-routine value ({action: value}) at a number of daily study hours.

    The routines anchor the curve at 0h (Rest), 1h, 2.5h and 5h. Beyond 5h the value
    stays at the Intense level (no extra benefit is assumed).
    """
    anchors = sorted((ROUTINE_HOURS[a], values[a]) for a in ROUTINE_HOURS)
    hours = min(max(hours, 0.0), anchors[-1][0])
    for (h0, v0), (h1, v1) in zip(anchors, anchors[1:]):
        if hours <= h1:
            return v0 + (v1 - v0) * (hours - h0) / (h1 - h0)
    return anchors[-1][1]


def _routine_value(action, values):
    """values[action] for a routine name, or the interpolated value for a number of hours."""
    return values[action] if isinstance(action, str) else by_hours(action, values)


def mastery_score(prior, difficulty, action, fatigue, horizon, p):
    """Latent mastery after studying for a horizon (in relative time units).

    action is a routine name or a number of daily study hours.
    """
    gain = _routine_value(action, p["gain"])
    # Difficulty and fatigue scale learning only; forgetting (negative gain) is unaffected.
    if gain > 0:
        gain *= p["diff_mult"][difficulty] * p["fatigue_mult"][fatigue] * p["prior_mult"][prior]
    return LEVELS.index(prior) + gain * horizon


def p_tired(action, days, schedule, p):
    base = _routine_value(action, {a: p["fatigue"][a][days] for a in ROUTINE_HOURS})
    odds = base / (1 - base) * p["fatigue_schedule_odds"][schedule]
    return odds / (1 + odds)


def stress_score(action, days, prior, schedule, p):
    load = p["load"][action] * p["proximity"][days] * p["crowding"][schedule]
    return p["base"][days] + p["busy"][schedule] + load - p["confidence"][prior]


def _parent_combos(node):
    return list(product(*(STATES[par] for par in PARENTS[node])))


def _cpd(node, columns):
    """Build a TabularCPD from a list of columns (one distribution per parent combo)."""
    values = [list(row) for row in zip(*columns)]
    parents = PARENTS[node]
    return TabularCPD(
        variable=node,
        variable_card=len(STATES[node]),
        values=values,
        evidence=parents or None,
        evidence_card=[len(STATES[par]) for par in parents] or None,
        state_names={v: STATES[v] for v in [node, *parents]},
    )


def _uniform(node):
    n = len(STATES[node])
    return _cpd(node, [[1 / n] * n])


def build_cpds(params=None, prior_belief=None):
    p = params or DEFAULT_PARAMS
    cpds = [_uniform(n) for n in ("Difficulty", "DaysLeft", "Action", "Schedule")]
    belief = prior_belief or {lvl: 1 / 3 for lvl in LEVELS}
    cpds.append(_cpd("PriorMastery", [[belief[lvl] for lvl in LEVELS]]))

    cols = []
    for action, days, schedule in _parent_combos("Fatigue"):
        tired = p_tired(action, days, schedule, p)
        cols.append([1 - tired, tired])
    cpds.append(_cpd("Fatigue", cols))

    sp = p["stress"]
    cols = [
        score_to_levels(stress_score(a, d, pr, sc, sp), sp["sigma"])
        for a, d, pr, sc in _parent_combos("Stress")
    ]
    cpds.append(_cpd("Stress", cols))

    mp = p["mastery"]
    cols = [
        score_to_levels(mastery_score(pr, df, a, f, mp["horizon"][d], mp), mp["sigma"])
        for pr, df, a, f, d in _parent_combos("Mastery")
    ]
    cpds.append(_cpd("Mastery", cols))

    cpds.append(_cpd("SelfReport", [p["self_report"][m] for (m,) in _parent_combos("SelfReport")]))
    cpds.append(_cpd("ExamGrade", [p["exam"][combo] for combo in _parent_combos("ExamGrade")]))
    return cpds


def build_model(params=None, prior_belief=None):
    """Build the network. prior_belief ({level: p}) replaces the uniform PriorMastery prior."""
    model = DiscreteBayesianNetwork(EDGES)
    model.add_cpds(*build_cpds(params, prior_belief))
    return model


def daily_transition(action, difficulty, days, schedule, params=None):
    """T[i][j] = P(mastery tomorrow is level j | mastery today is level i) after one day of study.

    action is a routine name or the number of hours actually studied that day.

    Uses the same latent-score model as Mastery with a one-day step, averaged over fatigue.
    A day's change is one-directional: study can only keep or raise the level, and no
    study can only keep or lower it. Probability that the noise would move the other way
    stays on the current level, so resting never looks like learning.
    """
    p = params or DEFAULT_PARAMS
    mp = p["mastery"]
    tired = p_tired(action, days, schedule, p)
    learning = _routine_value(action, mp["gain"]) > 0
    rows = []
    for i, prior in enumerate(LEVELS):
        rested_row = score_to_levels(mastery_score(prior, difficulty, action, "Rested", mp["daily_step"], mp), mp["daily_sigma"])
        tired_row = score_to_levels(mastery_score(prior, difficulty, action, "Tired", mp["daily_step"], mp), mp["daily_sigma"])
        row = [(1 - tired) * r + tired * t for r, t in zip(rested_row, tired_row)]
        wrong_way = range(0, i) if learning else range(i + 1, len(LEVELS))
        for j in wrong_way:
            row[i] += row[j]
            row[j] = 0.0
        rows.append(row)
    return rows


def default_params():
    """A copy of the default parameters that is safe to modify (sensitivity analysis)."""
    return deepcopy(DEFAULT_PARAMS)

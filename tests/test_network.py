"""Structural and behavioural checks on the network and its queries."""

import warnings

import pytest

warnings.filterwarnings("ignore", category=FutureWarning)

from planner.inference import Inference, expected_level
from planner.network import STATES, build_model

ACTIONS = STATES["Action"]


@pytest.fixture(scope="module")
def inf():
    return Inference()


def ctx(prior="Med", diff="Med", days="Some", action="Moderate", schedule="Normal", **extra):
    return dict(PriorMastery=prior, Difficulty=diff, DaysLeft=days, Action=action, Schedule=schedule, **extra)


# Structure

def test_model_is_valid():
    assert build_model().check_model()


def test_fatigue_independent_of_prior_until_mastery_observed():
    m = build_model()
    assert not m.is_dconnected("Fatigue", "PriorMastery")
    assert m.is_dconnected("Fatigue", "PriorMastery", observed=["Mastery"])


def test_self_report_independent_of_grade_given_current_mastery():
    m = build_model()
    assert not m.is_dconnected("SelfReport", "ExamGrade", observed=["PriorMastery"])


def test_prior_belief_replaces_uniform_prior():
    belief = {"Low": 0.7, "Med": 0.2, "High": 0.1}
    inf = Inference(build_model(prior_belief=belief))
    assert inf.query("PriorMastery") == pytest.approx(belief)


# Query outputs

def test_distributions_sum_to_one(inf):
    for var in ["ExamGrade", "Mastery", "Stress", "Fatigue"]:
        assert sum(inf.query(var, **ctx()).values()) == pytest.approx(1.0)


def test_invalid_evidence_rejected(inf):
    with pytest.raises(ValueError):
        inf.grade(**ctx(days="Tomorrow"))


# Predictive reasoning

@pytest.mark.parametrize("action", ACTIONS)
def test_higher_prior_gives_better_grade(inf, action):
    scores = [expected_level(inf.grade(**ctx(prior=p, action=action))) for p in STATES["PriorMastery"]]
    assert scores == sorted(scores)


@pytest.mark.parametrize("action", ACTIONS)
def test_harder_concept_gives_worse_mastery(inf, action):
    scores = [expected_level(inf.mastery(**ctx(diff=d, action=action))) for d in STATES["Difficulty"]]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("days", ["Some", "Many"])
def test_more_study_more_mastery_when_time_allows(inf, days):
    scores = [expected_level(inf.mastery(**ctx(prior="Low", days=days, action=a))) for a in ACTIONS]
    assert scores == sorted(scores, reverse=True)


def test_rest_hurts_grade_when_time_allows(inf):
    rest = expected_level(inf.grade(**ctx(days="Many", action="Rest")))
    moderate = expected_level(inf.grade(**ctx(days="Many", action="Moderate")))
    assert moderate > rest + 0.1


def test_intense_stress_spikes_near_exam(inf):
    p_high = [inf.stress(**ctx(action="Intense", days=d))["High"] for d in ["Many", "Some", "Few"]]
    assert p_high == sorted(p_high)
    assert p_high[-1] > 0.6


def test_study_load_adds_stress(inf):
    p_high = [inf.stress(**ctx(days="Few", action=a))["High"] for a in ACTIONS]
    assert p_high == sorted(p_high, reverse=True)


def test_intense_beats_moderate_on_mastery_with_time(inf):
    # Guards the tuning that keeps the decision non-trivial.
    intense = expected_level(inf.mastery(**ctx(prior="Low", diff="Hard", days="Many", action="Intense")))
    moderate = expected_level(inf.mastery(**ctx(prior="Low", diff="Hard", days="Many", action="Moderate")))
    assert intense > moderate


@pytest.mark.parametrize("action", ["Intense", "Moderate"])
def test_busy_schedule_raises_fatigue_and_stress(inf, action):
    tired = [inf.query("Fatigue", **ctx(action=action, schedule=s))["Tired"] for s in ["Free", "Normal", "Busy"]]
    stress = [inf.stress(**ctx(action=action, schedule=s))["High"] for s in ["Free", "Normal", "Busy"]]
    assert tired == sorted(tired)
    assert stress == sorted(stress)


def test_normal_schedule_keeps_handwritten_fatigue():
    from planner.network import DEFAULT_PARAMS
    inf = Inference()
    p = inf.query("Fatigue", Action="Intense", DaysLeft="Many", Schedule="Normal")["Tired"]
    assert p == pytest.approx(DEFAULT_PARAMS["fatigue"]["Intense"]["Many"])


def test_struggling_students_learn_fastest_per_hour(inf):
    gains = []
    for prior in ["Low", "Med", "High"]:
        study = expected_level(inf.mastery(**ctx(prior=prior, action="Moderate")))
        rest = expected_level(inf.mastery(**ctx(prior=prior, action="Rest")))
        gains.append(study - rest)
    assert gains == sorted(gains, reverse=True)


# Diagnostic reasoning

def test_self_report_updates_current_mastery(inf):
    assert inf.query("PriorMastery", SelfReport="High")["High"] > 1 / 3
    assert inf.query("PriorMastery", SelfReport="Low")["High"] < 1 / 3


def test_self_report_shifts_predicted_grade(inf):
    ev = dict(Difficulty="Med", DaysLeft="Some", Action="Moderate", Schedule="Normal")
    high = expected_level(inf.grade(**ev, SelfReport="High"))
    low = expected_level(inf.grade(**ev, SelfReport="Low"))
    assert high > low


def test_explaining_away_between_mastery_and_stress(inf):
    # A low grade suggests low mastery; learning stress was high partly explains it away.
    low_grade = inf.mastery(ExamGrade="Low")["Low"]
    low_grade_high_stress = inf.mastery(ExamGrade="Low", Stress="High")["Low"]
    assert low_grade_high_stress < low_grade

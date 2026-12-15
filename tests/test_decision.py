"""Checks that expected-utility decisions match intuition."""

from itertools import product

import numpy as np
import pytest

from planner.decision import (
    ACTION_HOURS, ACTIONS, DEFAULT_UTILITY, best_action, expected_utilities,
    schedule_from_free_hours, utility_table,
)
from planner.inference import Inference
from planner.network import STATES

DIFFS = STATES["Difficulty"]


@pytest.fixture(scope="module")
def inf():
    return Inference()


def test_utility_table_shape_and_corners():
    t = utility_table()
    assert t.shape == (3, 3)
    assert t[2, 0] == 100  # High grade, Low stress is best
    assert t[0, 2] == -15  # Low grade, High stress is worst


def test_joint_eu_matches_marginals_for_additive_utility(inf):
    # With an additive utility, EU from the joint equals E[grade value] - E[stress cost].
    ev = dict(PriorMastery="Med", Difficulty="Med", DaysLeft="Some", Action="Moderate", Schedule="Normal")
    g, s = inf.grade(**ev), inf.stress(**ev)
    u = DEFAULT_UTILITY
    by_marginals = sum(u["grade_value"][k] * p for k, p in g.items()) - sum(
        u["stress_cost"][k] * p for k, p in s.items()
    )
    assert expected_utilities(inf, "Med", "Med", "Some")["Moderate"] == pytest.approx(by_marginals)


@pytest.mark.parametrize("diff", DIFFS)
def test_struggling_student_with_time_studies_intensely(inf, diff):
    assert best_action(inf, "Low", diff, "Many")[0] == "Intense"


@pytest.mark.parametrize("diff,days", product(DIFFS, STATES["DaysLeft"]))
def test_advanced_student_never_crams(inf, diff, days):
    assert best_action(inf, "High", diff, days)[0] != "Intense"


@pytest.mark.parametrize("prior", ["Low", "Med"])
def test_more_time_means_no_lighter_routine(inf, prior):
    # Hours of the chosen routine should not drop as the horizon grows (Med difficulty).
    hours = {"Intense": 5, "Moderate": 2.5, "Light": 1, "Rest": 0}
    chosen = [hours[best_action(inf, prior, "Med", d)[0]] for d in ["Few", "Some", "Many"]]
    assert chosen == sorted(chosen)


def test_ignoring_stress_never_picks_rest(inf):
    no_stress = {"grade_value": DEFAULT_UTILITY["grade_value"], "stress_cost": {"Low": 0, "Med": 0, "High": 0}}
    for prior, diff, days in product(["Low", "Med", "High"], DIFFS, STATES["DaysLeft"]):
        assert best_action(inf, prior, diff, days, utility=no_stress)[0] != "Rest"


def test_extreme_stress_cost_favours_rest_near_exam(inf):
    harsh = {"grade_value": DEFAULT_UTILITY["grade_value"], "stress_cost": {"Low": 0, "Med": 100, "High": 300}}
    assert best_action(inf, "Med", "Med", "Few", utility=harsh)[0] == "Rest"


def test_all_actions_used_somewhere(inf):
    chosen = {
        best_action(inf, p, d, t, free_hours=h)[0]
        for p, d, t, h in product(["Low", "Med", "High"], DIFFS, STATES["DaysLeft"], [12, 8, 4])
    }
    assert chosen == set(ACTIONS)


def test_schedule_from_free_hours():
    assert [schedule_from_free_hours(h) for h in [14, 10, 8, 6, 5.9, 0]] == [
        "Free", "Free", "Normal", "Normal", "Busy", "Busy"]


def test_infeasible_actions_excluded(inf):
    _, eus = best_action(inf, "Low", "Med", "Many", free_hours=3)
    assert "Intense" not in eus and "Moderate" in eus
    _, eus = best_action(inf, "Low", "Med", "Many", free_hours=0.5)
    assert set(eus) == {"Rest"}


@pytest.mark.parametrize("prior", ["Low", "Med", "High"])
def test_busier_calendar_never_means_more_study(inf, prior):
    hours = [ACTION_HOURS[best_action(inf, prior, "Med", "Some", free_hours=h)[0]] for h in [12, 8, 4]]
    assert hours == sorted(hours, reverse=True)


def test_struggling_students_study_at_least_as_much(inf):
    for diff, days in product(DIFFS, STATES["DaysLeft"]):
        low = ACTION_HOURS[best_action(inf, "Low", diff, days)[0]]
        high = ACTION_HOURS[best_action(inf, "High", diff, days)[0]]
        assert low >= high


def test_confident_self_report_reduces_study_need(inf):
    # A belief built from a High self-report should not lead to a heavier routine than a Low one.
    from planner.belief import initial_belief
    for days in STATES["DaysLeft"]:
        high = ACTION_HOURS[best_action(inf, initial_belief("High"), "Med", days)[0]]
        low = ACTION_HOURS[best_action(inf, initial_belief("Low"), "Med", days)[0]]
        assert high <= low


def test_belief_mixture_matches_network_with_belief_prior(inf):
    # The fast weighted-mix shortcut must equal inference on a network whose prior is the belief.
    belief = {"Low": 0.5, "Med": 0.3, "High": 0.2}
    fast = expected_utilities(inf, belief, "Hard", "Some", schedule="Busy")
    slow_inf = inf.with_belief(belief)
    table = __import__("planner.decision", fromlist=["utility_table"]).utility_table()
    for action, value in fast.items():
        p = slow_inf.joint(["ExamGrade", "Stress"], Difficulty="Hard", DaysLeft="Some", Action=action, Schedule="Busy")
        assert value == pytest.approx(float((p * table).sum()))


def test_certain_belief_matches_known_level(inf):
    for lvl in ["Low", "Med", "High"]:
        belief = {k: 1.0 if k == lvl else 0.0 for k in ["Low", "Med", "High"]}
        assert expected_utilities(inf, belief, "Med", "Some") == pytest.approx(
            expected_utilities(inf, lvl, "Med", "Some"))


def test_eu_values_are_finite(inf):
    eus = expected_utilities(inf, "Low", "Hard", "Few")
    assert all(np.isfinite(v) for v in eus.values())

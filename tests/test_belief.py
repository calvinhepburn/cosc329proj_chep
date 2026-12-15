"""Tests for daily belief tracking from self-reports."""

from datetime import date, timedelta

import pytest

from planner.belief import (
    UNIFORM, expected_level, initial_belief, predict, roll_forward, update, update_by_network,
)
from planner.items import Item, current_belief, load_items, record_report, save_items
from planner.network import DEFAULT_PARAMS, LEVELS, daily_transition

DAY = date(2026, 12, 7)


@pytest.mark.parametrize("action", ["Intense", "Moderate", "Light", "Rest"])
def test_transition_rows_are_distributions(action):
    for row in daily_transition(action, "Med", "Some", "Normal"):
        assert sum(row) == pytest.approx(1.0)


def test_study_raises_belief_and_rest_holds_it():
    b = initial_belief("Low")
    assert expected_level(predict(b, "Intense", "Med", "Some", "Normal")) > expected_level(b)
    assert expected_level(predict(b, "Intense", "Med", "Some", "Normal")) > expected_level(
        predict(b, "Light", "Med", "Some", "Normal"))
    assert expected_level(predict(b, "Rest", "Med", "Some", "Normal")) == pytest.approx(expected_level(b), abs=0.05)


def test_update_matches_bayes_rule():
    prior = {"Low": 0.5, "Med": 0.3, "High": 0.2}
    lik = {lvl: DEFAULT_PARAMS["self_report"][lvl][LEVELS.index("Med")] for lvl in LEVELS}
    z = sum(prior[l] * lik[l] for l in LEVELS)
    assert update(prior, "Med") == pytest.approx({l: prior[l] * lik[l] / z for l in LEVELS})


@pytest.mark.parametrize("report", LEVELS)
def test_direct_update_matches_network_inference(report):
    prior = {"Low": 0.2, "Med": 0.5, "High": 0.3}
    assert update(prior, report) == pytest.approx(update_by_network(prior, report))


def test_self_report_is_unbiased_from_uniform():
    low, high = initial_belief("Low"), initial_belief("High")
    assert low["Low"] == pytest.approx(high["High"])
    assert initial_belief("Med")["Low"] == pytest.approx(initial_belief("Med")["High"])


def test_roll_forward_stops_at_exam():
    b = initial_belief("Low")
    exam = DAY + timedelta(days=3)
    assert roll_forward(b, DAY, DAY + timedelta(days=10), exam, "Intense", "Med", "Normal") == pytest.approx(
        roll_forward(b, DAY, exam, exam, "Intense", "Med", "Normal"))


def make_exam():
    item = Item("final", "exam", "Final", DAY + timedelta(days=10), difficulty="Med")
    record_report(item, "Low", DAY)
    return item


def test_second_report_same_day_replaces_first():
    item = make_exam()
    record_report(item, "High", DAY)
    assert item.belief == pytest.approx(update(UNIFORM, "High"))


def test_report_next_day_predicts_then_updates():
    item = make_exam()
    item.last_action, item.last_schedule = "Intense", "Normal"
    predicted = current_belief(item, DAY + timedelta(days=1))
    record_report(item, "Med", DAY + timedelta(days=1))
    assert item.base == pytest.approx(predicted)
    assert item.belief == pytest.approx(update(predicted, "Med"))
    assert expected_level(item.belief) > expected_level(initial_belief("Low"))


def test_belief_survives_save_and_load(tmp_path):
    item = make_exam()
    save_items([item], tmp_path / "items.json")
    (loaded,) = load_items(tmp_path / "items.json")
    assert loaded == item

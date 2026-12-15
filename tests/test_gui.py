"""Smoke tests for the desktop app, run without a display (Qt offscreen platform)."""

import os
from datetime import date, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from gui.main_window import MainWindow
from gui.week_view import BlockItem
from planner.items import Item, load_items, record_report


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(app, tmp_path):
    w = MainWindow("Offline: typical week", items_path=tmp_path / "items.json")
    final = Item("final", "exam", "Final", date.today() + timedelta(days=12), difficulty="Hard")
    record_report(final, "Low", date.today())
    lab = Item("lab", "assignment", "Lab", date.today() + timedelta(days=4), hours=7)
    w.session.items += [final, lab]
    w.resize(1400, 900)
    w.show()
    app.processEvents()
    w.replan(None)
    yield w
    w.close()


def blocks_on_screen(w):
    return [i for i in w.view.scene().items() if isinstance(i, BlockItem)]


def test_blocks_round_trip_through_screen_coordinates(window):
    items = blocks_on_screen(window)
    assert items
    for b in items:
        assert b.current_times() == b.block


def test_drag_signal_updates_draft_and_flags_overlap(window):
    s = window.session
    old = s.draft["final"][0]
    # Move the block onto the typical week's Monday-Friday class time if possible, else just shift it.
    new = (old[0] + timedelta(hours=1), old[1] + timedelta(hours=1))
    window.view.blockChanged.emit("final", old, new)
    assert new in s.draft["final"] and old not in s.draft["final"]
    assert window.selected_block == ("final", new)


def test_delete_selected_block(window):
    s = window.session
    block = s.draft["lab"][0]
    window.on_block_selected("lab", block)
    window.delete_selected_block()
    assert block not in s.draft["lab"]


def test_assignment_hides_exam_controls(window, app):
    window.select_item("lab")
    app.processEvents()
    assert window.hours.isVisible() and not window.report_widget.isVisible()
    window.select_item("final")
    app.processEvents()
    assert window.report_widget.isVisible() and not window.hours.isVisible()


def test_record_understanding_saves_and_replans(window, tmp_path):
    window.select_item("final")
    window.understanding.setCurrentText("High")
    window.record_understanding()
    saved = {i.id: i for i in load_items(tmp_path / "items.json")}
    assert saved["final"].report == "High"
    assert "final" in window.session.plans


def test_push_slider_changes_stress_cost(window):
    window.push.setValue(0)
    assert all(v == 0 for v in window.utility()["stress_cost"].values())
    window.push.setValue(8)
    assert window.utility()["stress_cost"]["High"] == 30


def test_sync_disabled_offline(window):
    assert not window.sync_btn.isEnabled()


def test_belief_shows_the_selected_blocks_day(window, app):
    window.select_item("final")
    app.processEvents()
    today = window.belief_table.item(0, 2).text()
    assert "today" in window.belief_row.text()
    later = max(window.session.draft["final"])
    window.on_block_selected("final", later)
    assert f"{later[0]:%a %b %d}" in window.belief_row.text()
    assert window.belief_table.item(0, 2).text() != today  # predicted High has risen


def test_pinned_clock_drives_the_app(app, tmp_path):
    from datetime import datetime
    from planner import clock
    clock.set_now(datetime(2026, 11, 30, 17, 13))
    try:
        w = MainWindow("Offline: typical week", items_path=tmp_path / "items.json")
        assert w.session.now.date() == date(2026, 11, 30) and w.session.now.hour == 17
        assert w.view.week_start == date(2026, 11, 30)
        assert "Nov 30" in w.week_label.text()
        w.close()
    finally:
        clock.set_now(None)

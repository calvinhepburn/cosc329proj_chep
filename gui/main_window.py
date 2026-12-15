"""Main window: week calendar on the left, items and their controls on the right.

All edits go into a draft (planner.session.Session). Google Calendar is only changed
when the student presses Sync.
"""

from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDateEdit, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QSlider, QSplitter, QTableWidget, QTableWidgetItem, QToolBar, QVBoxLayout, QWidget,
    QApplication,
)

from gui.dialogs import AssignmentDialog, ExamDialog
from gui.week_view import COLORS, WeekView
from planner import clock
from planner.decision import DEFAULT_UTILITY
from planner.items import (
    Item, current_belief, hours_since_report, load_items, make_id, record_report, save_items,
)
from planner.network import LEVELS
from planner.planner import describe
from planner.session import Session

ACTIONS = ["Intense", "Moderate", "Light", "Rest"]
SOURCES = ["Google Calendar", "Offline: light week", "Offline: typical week", "Offline: heavy week"]


def now():
    return clock.now()


class MainWindow(QMainWindow):
    def __init__(self, source="Google Calendar", items_path=None):
        super().__init__()
        self.setWindowTitle("Study Planner")
        self.resize(1450, 900)
        self.items_path = items_path
        self.session = None
        self.week_offset = 0
        self.selected_block = None

        self._build_toolbar(source)
        self._build_body()
        self.load_session(source)

    # Layout

    def _build_toolbar(self, source):
        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addWidget(QLabel(" Calendar: "))
        self.source = QComboBox()
        self.source.addItems(SOURCES)
        self.source.setCurrentText(source)
        self.source.currentTextChanged.connect(self.on_source_changed)
        tb.addWidget(self.source)
        reload_btn = QPushButton("Reload")
        reload_btn.setToolTip("Re-read the calendar. Unsynced draft changes are discarded.")
        reload_btn.clicked.connect(lambda: self.on_source_changed(self.source.currentText()))
        tb.addWidget(reload_btn)
        tb.addSeparator()

        tb.addWidget(QLabel(" How hard to push: "))
        self.push = QSlider(Qt.Horizontal)
        self.push.setRange(0, 16)   # stress weight x0 .. x4 in steps of 0.25
        self.push.setValue(4)
        self.push.setFixedWidth(140)
        self.push.setToolTip("Scales the stress cost in the utility. Left = more intense plans. "
                             "Applies the next time an exam is re-planned.")
        self.push_label = QLabel()
        self.push.valueChanged.connect(self._update_push_label)
        self._update_push_label()
        tb.addWidget(self.push)
        tb.addWidget(self.push_label)
        tb.addSeparator()

        replan_all = QPushButton("Re-plan everything")
        replan_all.clicked.connect(lambda: self.replan(None))
        tb.addWidget(replan_all)
        self.sync_btn = QPushButton("Sync to Google")
        self.sync_btn.clicked.connect(self.sync)
        tb.addWidget(self.sync_btn)

        delete = QAction("Delete block", self)
        delete.setShortcut(QKeySequence.Delete)
        delete.triggered.connect(self.delete_selected_block)
        self.addAction(delete)

    def _build_body(self):
        splitter = QSplitter()
        self.setCentralWidget(splitter)

        left = QWidget()
        lv = QVBoxLayout(left)
        nav = QHBoxLayout()
        for text, step in (("< Previous week", -1), ("This week", 0), ("Next week >", 1)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, s=step: self.change_week(s))
            nav.addWidget(b)
        nav.addStretch()
        self.week_label = QLabel()
        nav.addWidget(self.week_label)
        lv.addLayout(nav)
        self.view = WeekView()
        self.view.blockChanged.connect(self.on_block_changed)
        self.view.blockSelected.connect(self.on_block_selected)
        lv.addWidget(self.view)
        hint = QLabel("Drag a block to move it, drag its bottom edge to resize, press Delete to remove it. "
                      "Grey is busy time; the tinted bands are before 9am and after 9pm. "
                      "Re-planning an item replaces its manual edits.")
        hint.setWordWrap(True)
        lv.addWidget(hint)
        splitter.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        box = QGroupBox("Exams and assignments")
        bv = QVBoxLayout(box)
        self.item_list = QListWidget()
        self.item_list.currentItemChanged.connect(lambda *_: self.show_item())
        bv.addWidget(self.item_list)
        add_row = QHBoxLayout()
        add_exam = QPushButton("+ Exam")
        add_exam.clicked.connect(self.add_exam)
        add_asg = QPushButton("+ Assignment")
        add_asg.clicked.connect(self.add_assignment)
        add_row.addWidget(add_exam)
        add_row.addWidget(add_asg)
        bv.addLayout(add_row)
        rv.addWidget(box)

        self.detail = QGroupBox("Details")
        self.detail_form = QFormLayout(self.detail)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.detail_form.addRow(self.summary)

        self.belief_table = self._table(LEVELS)
        self.belief_table.setToolTip("Belief at the start of the selected block's day (today if none is "
                                     "selected). Later days are predicted from the study planned in the draft.")
        self.belief_row = QLabel("Mastery belief")
        self.detail_form.addRow(self.belief_row, self.belief_table)
        self.eu_table = self._table(ACTIONS)
        self.eu_row = QLabel("Expected utility\ntoday")
        self.detail_form.addRow(self.eu_row, self.eu_table)

        self.understanding = QComboBox()
        self.understanding.addItems(LEVELS)
        report_btn = QPushButton("Record and re-plan")
        report_btn.clicked.connect(self.record_understanding)
        self.report_widget = QWidget()
        row = QHBoxLayout(self.report_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.understanding)
        row.addWidget(report_btn)
        self.report_row = QLabel("Understanding today")
        self.detail_form.addRow(self.report_row, self.report_widget)

        self.routine = QComboBox()
        self.routine.addItems(["auto"] + ACTIONS)
        self.routine.setToolTip("'auto' uses the planner's recommendation.")
        self.routine.activated.connect(self.set_routine)
        self.routine_row = QLabel("Routine")
        self.detail_form.addRow(self.routine_row, self.routine)

        self.hours = QDoubleSpinBox()
        self.hours.setRange(0.5, 100)
        self.hours.setSingleStep(0.5)
        self.hours.setSuffix(" h")
        self.hours.editingFinished.connect(self.set_assignment_fields)
        self.hours_row = QLabel("Estimated hours")
        self.detail_form.addRow(self.hours_row, self.hours)
        self.due = QDateEdit()
        self.due.setCalendarPopup(True)
        self.due.editingFinished.connect(self.set_assignment_fields)
        self.due_row = QLabel("Due date")
        self.detail_form.addRow(self.due_row, self.due)

        buttons = QHBoxLayout()
        replan = QPushButton("Re-plan this item")
        replan.clicked.connect(lambda: self.replan([self.current_id()]) if self.current_id() else None)
        remove = QPushButton("Remove item")
        remove.clicked.connect(self.remove_item)
        buttons.addWidget(replan)
        buttons.addWidget(remove)
        self.detail_form.addRow(buttons)

        self.block_label = QLabel("No block selected")
        self.block_label.setWordWrap(True)
        del_block = QPushButton("Delete selected block")
        del_block.clicked.connect(self.delete_selected_block)
        self.detail_form.addRow(self.block_label)
        self.detail_form.addRow(del_block)
        rv.addWidget(self.detail)

        self.plan_text = QPlainTextEdit()
        self.plan_text.setReadOnly(True)
        self.plan_text.setPlaceholderText("Re-plan an item to see the planner's reasoning here.")
        rv.addWidget(self.plan_text)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([1020, 430])

    def _table(self, columns):
        t = QTableWidget(1, len(columns))
        t.setHorizontalHeaderLabels(columns)
        t.verticalHeader().hide()
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.NoSelection)
        t.setFixedHeight(56)
        return t

    def _update_push_label(self):
        self.push_label.setText(f" stress x{self.push.value() / 4:.2f} ")

    # Session

    def utility(self):
        scale = self.push.value() / 4
        return {**DEFAULT_UTILITY, "stress_cost": {k: v * scale for k, v in DEFAULT_UTILITY["stress_cost"].items()}}

    def load_session(self, source):
        items = load_items(self.items_path) if self.items_path else load_items()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if source == "Google Calendar":
                try:
                    from planner.calendar_client import get_service
                    self.session = Session.from_google(get_service(), items, now())
                except Exception as exc:  # expired token, no network, missing credentials
                    QApplication.restoreOverrideCursor()
                    QMessageBox.warning(self, "Google Calendar unavailable",
                                        f"Could not reach Google Calendar:\n{exc}\n\nUsing the offline typical week.")
                    QApplication.setOverrideCursor(Qt.WaitCursor)
                    self.source.blockSignals(True)
                    self.source.setCurrentText("Offline: typical week")
                    self.source.blockSignals(False)
                    source = "Offline: typical week"
            if source != "Google Calendar":
                self.session = Session.offline(items, source.split(": ")[1].split()[0], now())
        finally:
            QApplication.restoreOverrideCursor()
        self.selected_block = None
        self.refresh()

    def on_source_changed(self, source):
        if self.has_unsynced() and QMessageBox.question(
                self, "Discard changes?", "Reloading discards unsynced draft changes. Continue?") != QMessageBox.Yes:
            return
        self.load_session(source)

    def save(self):
        if self.items_path:
            save_items(self.session.items, self.items_path)
        else:
            save_items(self.session.items)

    def has_unsynced(self):
        if not self.session or not self.session.online:
            return False
        d, a = self.session.changes()
        return bool(d or a)

    # Refreshing the display

    def refresh(self, keep_item=True):
        s = self.session
        current = self.current_id() if keep_item else None
        self.item_list.blockSignals(True)
        self.item_list.clear()
        for item in sorted(s.items, key=lambda i: i.due):
            label = f"{item.name}  ({'exam' if item.kind == 'exam' else 'assignment'}, {item.due:%b %d})"
            entry = QListWidgetItem(label)
            entry.setData(Qt.UserRole, item.id)
            self.item_list.addItem(entry)
            if item.id == current:
                self.item_list.setCurrentItem(entry)
        if self.item_list.currentItem() is None and self.item_list.count():
            self.item_list.setCurrentRow(0)
        self.item_list.blockSignals(False)

        self.redraw_calendar()
        self.show_item()

        d, a = s.changes()
        self.sync_btn.setText(f"Sync to Google ({len(d)} remove, {len(a)} add)" if s.online else "Sync (offline)")
        self.sync_btn.setEnabled(s.online and bool(d or a))
        mode = "Connected to Google Calendar" if s.online else "Offline: synthetic week, sync disabled"
        conflicts = len(s.conflicts())
        self.statusBar().showMessage(mode + (f"  |  {conflicts} block(s) overlap something" if conflicts else ""))

    def redraw_calendar(self):
        s = self.session
        week_start = s.now.date() + timedelta(days=7 * self.week_offset)
        self.week_label.setText(f"{week_start:%b %d} to {week_start + timedelta(days=6):%b %d}")
        conflicts = set(s.conflicts())
        blocks = []
        for iid, item_blocks in s.draft.items():
            item = next((i for i in s.items if i.id == iid), None)
            if item is None:
                continue
            title = f"{'Study' if item.kind == 'exam' else 'Work'}: {item.name}"
            for b in item_blocks:
                if item.kind == "assignment":
                    color = COLORS["assignment"]
                else:
                    color = COLORS.get(s.block_routine(item, b), "#616161")
                blocks.append((iid, b, title, color, (iid, b) in conflicts))
        self.view.show_week(week_start, s.external + s.fixed, blocks)

    def current_id(self):
        entry = self.item_list.currentItem()
        return entry.data(Qt.UserRole) if entry else None

    def show_item(self):
        iid = self.current_id()
        self.detail.setEnabled(iid is not None)
        if iid is None:
            self.summary.setText("Add an exam or assignment to get started.")
            self.plan_text.clear()
            return
        s = self.session
        item = s.item(iid)
        exam = item.kind == "exam"
        for w in (self.belief_row, self.belief_table, self.eu_row, self.eu_table, self.report_row,
                  self.report_widget, self.routine_row, self.routine):
            w.setVisible(exam)
        for w in (self.hours_row, self.hours, self.due_row, self.due):
            w.setVisible(not exam)

        plan = s.plans.get(iid)
        days = (item.due - s.now.date()).days
        planned = s.hours_planned(iid)
        if exam:
            studied = s.studied_for(iid)
            if plan and not plan.overridden:
                routine = "day by day: " + ", ".join(d["action"] for d in plan.days)
            else:
                routine = (s.routine(item) or "not planned yet") + (" every day (set by you)" if item.action else "")
            since = hours_since_report(item, clock.today(), studied)
            source = "from your calendar" if studied is not None else "assumed from the last plan"
            self.summary.setText(f"<b>{item.name}</b>: exam in {days} days, {item.difficulty} difficulty.<br>"
                                 f"Routine: {routine}.<br>"
                                 f"Studied since your last report ({item.belief_date:%b %d}): {since:.1f}h, {source}. "
                                 f"{planned:.1f}h planned in the draft.")
            self.fill_belief_table(iid)
            self.eu_table.clearContents()
            if plan:
                for c, a in enumerate(ACTIONS):
                    cell = QTableWidgetItem(f"{plan.eus[a]:.1f}" + (" *" if a == plan.action else ""))
                    self.eu_table.setItem(0, c, cell)
            self.understanding.setCurrentText(item.report or "Med")
            self.routine.setCurrentText(item.action or "auto")
        else:
            done = s.done_hours.get(iid, 0)
            self.summary.setText(f"<b>{item.name}</b>: due in {days} days, {item.hours:g}h estimated, "
                                 f"{done:.1f}h done.<br>{planned:.1f}h planned in the draft.")
            self.hours.setValue(item.hours)
            t = clock.today()
            self.due.setMinimumDate(QDate(t.year, t.month, t.day))
            self.due.setDate(QDate(item.due.year, item.due.month, item.due.day))
        self.plan_text.setPlainText(describe(plan) if plan else "")
        self._update_block_label()

    def _update_block_label(self):
        sel = self.selected_block
        if sel and sel[0] in self.session.draft and sel[1] in self.session.draft[sel[0]]:
            a, b = sel[1]
            self.block_label.setText(f"Selected: {self.session.item(sel[0]).name}, {a:%a %b %d %H:%M}-{b:%H:%M}")
        else:
            self.selected_block = None
            self.block_label.setText("No block selected (click one on the calendar)")

    # Actions

    def change_week(self, step):
        self.week_offset = 0 if step == 0 else self.week_offset + step
        self.redraw_calendar()

    def replan(self, ids):
        self.session.replan(ids, self.utility())
        self.statusBar().showMessage("Re-planned " + ("everything" if ids is None else s_join(self.session, ids)))
        self.refresh()

    def on_block_changed(self, iid, old, new):
        self.session.move_block(iid, old, new)
        self.selected_block = (iid, new)
        self.refresh()

    def fill_belief_table(self, iid):
        """Belief at the start of the selected block's day, or today's if no block of this exam is selected."""
        rows = [r for r in self.session.belief_path(iid) if not r["end"]]
        if not rows:
            return
        row = rows[0]
        sel = self.selected_block
        if sel and sel[0] == iid:
            row = next((r for r in rows if r["day"] == sel[1][0].date()), row)
        day = "today" if row is rows[0] else f"{row['day']:%a %b %d}"
        self.belief_row.setText(f"Mastery belief\n({day})")
        for c, lvl in enumerate(LEVELS):
            self.belief_table.setItem(0, c, QTableWidgetItem(f"{row['belief'][lvl]:.0%}"))

    def highlight_belief_day(self):
        iid = self.current_id()
        if iid and self.session.item(iid).kind == "exam":
            self.fill_belief_table(iid)

    def on_block_selected(self, iid, block):
        self.selected_block = (iid, block)
        for row in range(self.item_list.count()):
            if self.item_list.item(row).data(Qt.UserRole) == iid:
                self.item_list.setCurrentRow(row)
        self._update_block_label()
        if self.session.item(iid).kind == "exam":
            self.highlight_belief_day()

    def delete_selected_block(self):
        if self.selected_block and self.selected_block[1] in self.session.draft.get(self.selected_block[0], []):
            self.session.delete_block(*self.selected_block)
            self.selected_block = None
            self.refresh()

    def add_exam(self):
        dlg = ExamDialog(self)
        if dlg.exec():
            name, exam_date, understanding, difficulty = dlg.values()
            s = self.session
            item = Item(make_id(name, {i.id for i in s.items}), "exam", name, exam_date, difficulty=difficulty)
            record_report(item, understanding, clock.today())
            s.items.append(item)
            self.save()
            s.replan([item.id], self.utility())
            self.refresh(keep_item=False)
            self.select_item(item.id)

    def add_assignment(self):
        dlg = AssignmentDialog(self)
        if dlg.exec():
            name, due, hours = dlg.values()
            s = self.session
            item = Item(make_id(name, {i.id for i in s.items}), "assignment", name, due, hours=hours)
            s.items.append(item)
            self.save()
            s.replan([item.id], self.utility())
            self.refresh(keep_item=False)
            self.select_item(item.id)

    def select_item(self, iid):
        for row in range(self.item_list.count()):
            if self.item_list.item(row).data(Qt.UserRole) == iid:
                self.item_list.setCurrentRow(row)

    def record_understanding(self):
        iid = self.current_id()
        item = self.session.item(iid)
        record_report(item, self.understanding.currentText(), clock.today(), studied=self.session.studied_for(iid))
        self.save()
        self.replan([iid])

    def set_routine(self):
        item = self.session.item(self.current_id())
        choice = self.routine.currentText()
        item.action = None if choice == "auto" else choice
        self.save()
        self.statusBar().showMessage("Routine saved. Press 'Re-plan this item' to apply it.")

    def set_assignment_fields(self):
        iid = self.current_id()
        if iid is None or self.session.item(iid).kind != "assignment":
            return
        item = self.session.item(iid)
        new_hours, new_due = self.hours.value(), self.due.date().toPython()
        if (new_hours, new_due) != (item.hours, item.due):
            item.hours, item.due = new_hours, new_due
            self.save()
            self.statusBar().showMessage("Saved. Press 'Re-plan this item' to apply it.")

    def remove_item(self):
        iid = self.current_id()
        if iid is None:
            return
        name = self.session.item(iid).name
        if QMessageBox.question(self, "Remove item", f"Remove {name}? Its blocks leave Google on the next sync.") \
                == QMessageBox.Yes:
            self.session.remove_item(iid)
            self.save()
            self.refresh(keep_item=False)

    def sync(self):
        d, a = self.session.changes()
        text = f"Remove {len(d)} and add {len(a)} block(s) in your Study Planner calendar?"
        if QMessageBox.question(self, "Sync to Google Calendar", text) != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            removed, added = self.session.sync()
            self.save()
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Sync failed", str(exc))
            return
        QApplication.restoreOverrideCursor()
        self.refresh()
        self.statusBar().showMessage(f"Google Calendar updated: removed {removed}, added {added} block(s).")

    def closeEvent(self, event):
        if self.has_unsynced() and QMessageBox.question(
                self, "Unsynced changes", "You have draft changes that are not in Google Calendar. Quit anyway?") \
                != QMessageBox.Yes:
            event.ignore()
            return
        event.accept()


def s_join(session, ids):
    return ", ".join(session.item(i).name for i in ids if any(x.id == i for x in session.items))

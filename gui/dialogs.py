"""Dialogs for adding exams and assignments."""

from datetime import date, timedelta

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLineEdit,
)

from planner import clock
from planner.network import LEVELS


def _date_edit(default, minimum):
    w = QDateEdit(QDate(default.year, default.month, default.day))
    w.setCalendarPopup(True)
    w.setMinimumDate(QDate(minimum.year, minimum.month, minimum.day))
    return w


class _Form(QDialog):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.form = QFormLayout(self)
        self.name = QLineEdit()
        self.form.addRow("Name", self.name)

    def finish(self):
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)

    def _accept(self):
        if self.name.text().strip():
            self.accept()
        else:
            self.name.setFocus()


class ExamDialog(_Form):
    def __init__(self, parent=None):
        super().__init__("Add exam", parent)
        today = clock.today()
        self.date = _date_edit(today + timedelta(days=10), today + timedelta(days=1))
        self.understanding = QComboBox()
        self.understanding.addItems(LEVELS)
        self.understanding.setCurrentText("Med")
        self.difficulty = QComboBox()
        self.difficulty.addItems(["Easy", "Med", "Hard"])
        self.difficulty.setCurrentText("Med")
        self.form.addRow("Exam date", self.date)
        self.form.addRow("Your understanding now", self.understanding)
        self.form.addRow("Difficulty", self.difficulty)
        self.finish()

    def values(self):
        return (self.name.text().strip(), self.date.date().toPython(),
                self.understanding.currentText(), self.difficulty.currentText())


class AssignmentDialog(_Form):
    def __init__(self, parent=None):
        super().__init__("Add assignment", parent)
        today = clock.today()
        self.due = _date_edit(today + timedelta(days=5), today)
        self.hours = QDoubleSpinBox()
        self.hours.setRange(0.5, 100)
        self.hours.setSingleStep(0.5)
        self.hours.setValue(6)
        self.hours.setSuffix(" h")
        self.form.addRow("Due date", self.due)
        self.form.addRow("Estimated hours", self.hours)
        self.finish()

    def values(self):
        return self.name.text().strip(), self.due.date().toPython(), self.hours.value()

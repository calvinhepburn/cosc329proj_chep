"""A 7-day calendar view with draggable, resizable study blocks (Qt graphics scene)."""

from datetime import datetime, time, timedelta

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView

from planner import clock

START_HOUR, END_HOUR = 8, 24
PREFERRED_START, PREFERRED_END = 9, 21
GUTTER = 48       # width of the time labels on the left
HEADER = 34       # height of the day labels on top
MIN_DAY_WIDTH, MIN_PX_PER_HOUR = 90, 30  # the view scales up from these to fill the window
SNAP_MIN = 15
EDGE_PX = 7       # grab zone at the bottom of a block for resizing

COLORS = {"Intense": "#d50000", "Moderate": "#f4511e", "Light": "#33b679", "Rest": "#9e9e9e",
          "assignment": "#3f51b5"}


class BlockItem(QGraphicsRectItem):
    """One planner block. Drag the body to move it, drag the bottom edge to resize it."""

    def __init__(self, view, item_id, block, title, color, conflict):
        self.view, self.item_id, self.block = view, item_id, block
        self.title, self.color, self.conflict = title, QColor(color), conflict
        start, end = block
        day = (start.date() - view.week_start).days
        x = GUTTER + day * view.day_width + 3
        y0 = view.y_for(start)
        y1 = view.y_for(end) if end.date() == start.date() else view.y_for(time(23, 59)) + view.px_per_hour / 60
        super().__init__(QRectF(0, 0, view.day_width - 6, max(y1 - y0, 6)))
        self.setPos(x, y0)
        self.setZValue(2)
        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.mode, self.press_pos, self.press_rect = None, None, None

    def paint(self, painter, option, widget=None):
        r = self.rect()
        fill = QColor(self.color)
        if self.isSelected():
            fill = fill.darker(125)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#000000"), 2.5, Qt.DashLine) if self.conflict else QPen(fill.darker(140), 1)
        painter.setPen(pen)
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(r, 4, 4)
        painter.setPen(QColor("white"))
        f = QFont()
        f.setPointSize(8)
        painter.setFont(f)
        start, end = self.current_times()
        label = f"{self.title}\n{start:%H:%M}-{end:%H:%M}" + ("\noverlaps" if self.conflict else "")
        painter.drawText(r.adjusted(4, 2, -4, -2), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, label)

    def current_times(self):
        """Start and end implied by the item's current position and height, snapped."""
        v = self.view
        day = round((self.pos().x() - GUTTER - 3) / v.day_width)
        day = min(max(day, 0), 6)
        d = v.week_start + timedelta(days=day)
        start_min = self._snap((self.pos().y() - HEADER) / v.px_per_hour * 60) + START_HOUR * 60
        length = max(self._snap(self.rect().height() / v.px_per_hour * 60), SNAP_MIN)
        start_min = min(max(start_min, START_HOUR * 60), END_HOUR * 60 - length)
        tz = self.block[0].tzinfo
        start = datetime.combine(d, time(0), tzinfo=tz) + timedelta(minutes=start_min)
        return start, start + timedelta(minutes=length)

    @staticmethod
    def _snap(minutes):
        return int(round(minutes / SNAP_MIN)) * SNAP_MIN

    def hoverMoveEvent(self, event):
        near_edge = event.pos().y() > self.rect().height() - EDGE_PX
        self.setCursor(Qt.SizeVerCursor if near_edge else Qt.OpenHandCursor)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.scene().clearSelection()
        self.setSelected(True)
        self.view.blockSelected.emit(self.item_id, self.block)
        self.mode = "resize" if event.pos().y() > self.rect().height() - EDGE_PX else "move"
        self.press_pos, self.press_rect, self.press_item_pos = event.scenePos(), QRectF(self.rect()), self.pos()
        self.setZValue(3)
        if self.mode == "move":
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.mode is None:
            return
        delta = event.scenePos() - self.press_pos
        if self.mode == "move":
            self.setPos(self.press_item_pos + delta)
        else:
            h = max(self.press_rect.height() + delta.y(), self.view.px_per_hour * SNAP_MIN / 60)
            self.setRect(QRectF(0, 0, self.press_rect.width(), h))
        self.update()

    def mouseReleaseEvent(self, event):
        if self.mode is None:
            return
        moved = (event.scenePos() - self.press_pos).manhattanLength() > 3
        self.mode = None
        self.setZValue(2)
        new = self.current_times()
        if moved and new != self.block:
            self.view.blockChanged.emit(self.item_id, self.block, new)
        else:
            self.setPos(self.press_item_pos)
            self.setRect(self.press_rect)


class WeekView(QGraphicsView):
    """Seven days from week_start. Call show_week() with busy intervals and draft blocks."""

    blockChanged = Signal(str, object, object)   # item_id, old block, new block
    blockSelected = Signal(str, object)          # item_id, block

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.week_start = clock.today()
        self.day_width, self.px_per_hour = MIN_DAY_WIDTH, MIN_PX_PER_HOUR
        self._last = None

    def y_for(self, t):
        return HEADER + (t.hour + t.minute / 60 - START_HOUR) * self.px_per_hour

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._last:
            self.show_week(*self._last)

    def show_week(self, week_start, busy, blocks):
        """busy: [(start, end)]; blocks: [(item_id, (start, end), title, color, conflict)]."""
        self._last = (week_start, busy, blocks)
        self.week_start = week_start
        vp = self.viewport().size()
        self.day_width = max(MIN_DAY_WIDTH, (vp.width() - GUTTER - 2) / 7)
        self.px_per_hour = max(MIN_PX_PER_HOUR, (vp.height() - HEADER - 2) / (END_HOUR - START_HOUR))
        DAY_WIDTH, PX_PER_HOUR = self.day_width, self.px_per_hour
        scene = self.scene()
        scene.clear()
        height = HEADER + (END_HOUR - START_HOUR) * PX_PER_HOUR
        width = GUTTER + 7 * DAY_WIDTH
        scene.setSceneRect(0, 0, width + 1, height + 1)

        # Shading: preferred hours white, early morning and evening tinted.
        for d in range(7):
            x = GUTTER + d * DAY_WIDTH
            scene.addRect(x, HEADER, DAY_WIDTH, height - HEADER, QPen(Qt.NoPen), QBrush(QColor("#f3f0e8")))
            y0 = HEADER + (PREFERRED_START - START_HOUR) * PX_PER_HOUR
            scene.addRect(x, y0, DAY_WIDTH, (PREFERRED_END - PREFERRED_START) * PX_PER_HOUR,
                          QPen(Qt.NoPen), QBrush(QColor("#ffffff")))

        grid = QPen(QColor("#dddddd"))
        for h in range(START_HOUR, END_HOUR + 1):
            y = HEADER + (h - START_HOUR) * PX_PER_HOUR
            scene.addLine(GUTTER, y, width, y, grid)
            if h < END_HOUR:
                t = scene.addSimpleText(f"{h:02d}:00")
                t.setPos(6, y - 7)
        today = clock.today()
        for d in range(8):
            x = GUTTER + d * DAY_WIDTH
            scene.addLine(x, 0, x, height, grid)
            if d < 7:
                day = week_start + timedelta(days=d)
                t = scene.addSimpleText(f"{day:%a %b %d}")
                f = QFont()
                f.setBold(day == today)
                t.setFont(f)
                t.setPos(x + 8, 9)

        # Busy time from other calendars, clipped to the visible hours.
        for s, e in busy:
            for d in range(7):
                day = week_start + timedelta(days=d)
                lo = datetime.combine(day, time(START_HOUR), tzinfo=s.tzinfo)
                hi = datetime.combine(day, time(0), tzinfo=s.tzinfo) + timedelta(hours=END_HOUR)
                a, b = max(s, lo), min(e, hi)
                if a < b:
                    y0 = self.y_for(a)
                    y1 = self.y_for(b) if b.date() == day else height
                    scene.addRect(GUTTER + d * DAY_WIDTH + 1, y0, DAY_WIDTH - 2, y1 - y0,
                                  QPen(Qt.NoPen), QBrush(QColor("#bdbdbd")))

        now = clock.now()
        if week_start <= now.date() < week_start + timedelta(days=7) and START_HOUR <= now.hour < END_HOUR:
            x = GUTTER + (now.date() - week_start).days * DAY_WIDTH
            y = self.y_for(now)
            scene.addLine(x, y, x + DAY_WIDTH, y, QPen(QColor("#e53935"), 2))

        for item_id, block, title, color, conflict in blocks:
            if week_start <= block[0].date() < week_start + timedelta(days=7):
                scene.addItem(BlockItem(self, item_id, block, title, color, conflict))

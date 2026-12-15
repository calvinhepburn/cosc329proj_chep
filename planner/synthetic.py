"""Synthetic weekly calendars for offline scenarios and tests."""

from datetime import datetime, time, timedelta

# Busy hours per weekday (0 = Monday) as (start_hour, end_hour).
WEEKLY_PATTERNS = {
    # Classes 10am-1pm on weekdays.
    "light": {d: [(10, 13)] for d in range(5)},
    # Classes 9am-2pm on weekdays, job Tue/Thu 5-9pm, Saturday shift 10am-4pm.
    "typical": {
        0: [(9, 14)], 1: [(9, 14), (17, 21)], 2: [(9, 14)], 3: [(9, 14), (17, 21)],
        4: [(9, 14)], 5: [(10, 16)],
    },
    # Classes 9am-3pm on weekdays, job Mon-Thu 5-10pm, weekend shifts 10am-6pm.
    "heavy": {
        0: [(9, 15), (17, 22)], 1: [(9, 15), (17, 22)], 2: [(9, 15), (17, 22)],
        3: [(9, 15), (17, 22)], 4: [(9, 15)], 5: [(10, 18)], 6: [(10, 18)],
    },
}


def busy_from_pattern(name, start_day, n_days, tz):
    """Expand a weekly pattern into busy intervals for n_days from start_day."""
    pattern = WEEKLY_PATTERNS[name]
    busy = []
    for i in range(n_days):
        day = start_day + timedelta(days=i)
        midnight = datetime.combine(day, time(0), tzinfo=tz)
        for h0, h1 in pattern.get(day.weekday(), []):
            busy.append((midnight + timedelta(hours=h0), midnight + timedelta(hours=h1)))
    return busy

"""The app's notion of the current time, which can be pinned for demos.

    clock.set_now(datetime(2026, 11, 30, 17, 13))   # every now()/today() returns this
"""

from datetime import datetime

_fixed = None


def set_now(moment):
    """Pin the clock to a moment (naive datetimes are taken as local time). None unpins it."""
    global _fixed
    _fixed = moment.astimezone() if moment is not None else None


def now():
    return (_fixed or datetime.now().astimezone()).replace(second=0, microsecond=0)


def today():
    return now().date()


def is_fixed():
    return _fixed is not None

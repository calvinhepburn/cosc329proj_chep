"""Turn a chosen action into concrete study blocks around existing calendar events.

Everything here is pure (no API calls), so it can be tested and simulated offline.
Times are timezone-aware datetimes; busy intervals are (start, end) pairs.
"""

from datetime import datetime, time, timedelta

WINDOW_START = 9      # study allowed from 9am
PREFERRED_END = 21    # 9pm; later is used only when needed
WINDOW_END = 24       # midnight
MIN_BREAK = timedelta(minutes=30)
SLOT = timedelta(minutes=15)  # start times are rounded up to this grid


def splits_for_hours(hours):
    """Ways to split a day's hours into blocks, in order of preference.

    Blocks are mostly 2h, with a 3h block as the alternative, e.g.
    5h -> 2+2+1 or 3+2, 2.5h -> 2.5 or 1.5+1, 1h -> 1. Hours are rounded to the half hour.
    """
    h = round(hours * 2) / 2
    if h <= 0:
        return []
    if h <= 2:
        return [[h]] if h < 2 else [[2], [1, 1]]
    if h <= 3:
        return [[h], [h - 1, 1]]
    n = int(-(-h // 2))  # number of blocks of at most 2h
    primary = [2] * (n - 1) + [h - 2 * (n - 1)]
    if primary[-1] < 1:  # fold a half-hour remainder into the previous block
        primary = primary[:-2] + [primary[-2] + primary[-1]]
    alt = [3] + splits_for_hours(h - 3)[0]
    return [primary, alt] if min(alt) >= 1 else [primary]


# Daily hours per action map onto the same block format.
BLOCK_SPLITS = {
    "Intense": splits_for_hours(5),
    "Moderate": splits_for_hours(2.5),
    "Light": splits_for_hours(1),
    "Rest": [],
}


def days_left_state(days):
    """Map whole days until the exam to the DaysLeft state."""
    if days < 1:
        raise ValueError("Exam must be at least one day away")
    if days <= 2:
        return "Few"
    if days <= 6:
        return "Some"
    return "Many"


def round_up(dt, step=SLOT):
    base = dt.replace(minute=0, second=0, microsecond=0)
    steps = -(-(dt - base) // step)  # ceiling division
    return base + steps * step


def day_bounds(day, tz, end_hour):
    start = datetime.combine(day, time(0), tzinfo=tz)
    return start + timedelta(hours=WINDOW_START), start + timedelta(hours=end_hour)


def free_intervals(window_start, window_end, busy):
    """Gaps in [window_start, window_end] not covered by any busy interval."""
    free, cur = [], window_start
    for b0, b1 in sorted(busy):
        if b1 <= cur or b0 >= window_end:
            continue
        if b0 > cur:
            free.append((cur, b0))
        cur = max(cur, b1)
        if cur >= window_end:
            return free
    if cur < window_end:
        free.append((cur, window_end))
    return free


def day_free(day, tz, busy, now=None, end_hour=WINDOW_END):
    """Free intervals in the study window for one day, ignoring time already past."""
    ws, we = day_bounds(day, tz, end_hour)
    if now is not None:
        ws = max(ws, round_up(now))
    if ws >= we:
        return []
    return free_intervals(ws, we, busy)


def free_hours_by_day(start_day, n_days, tz, busy, now=None):
    """Free study hours (9am-midnight) for each of n_days starting at start_day."""
    hours = []
    for i in range(n_days):
        gaps = day_free(start_day + timedelta(days=i), tz, busy, now)
        hours.append(sum((e - s).total_seconds() for s, e in gaps) / 3600)
    return hours


def _orderings(split):
    """Distinct orderings of a split. Repeated block sizes are not permuted among themselves."""
    if len(split) <= 1:
        yield tuple(split)
        return
    for v in dict.fromkeys(split):
        rest = list(split)
        rest.remove(v)
        for tail in _orderings(rest):
            yield (v, *tail)


def _fit_sequence(block_hours, free):
    """Place blocks in the given order, earliest first, with breaks between them."""
    placed, earliest = [], None
    for h in block_hours:
        dur = timedelta(hours=h)
        for s, e in free:
            start = round_up(max(s, earliest)) if earliest else s
            if start + dur <= e:
                placed.append((start, start + dur))
                earliest = start + dur + MIN_BREAK
                break
        else:
            return None
    return placed


def place_day(day, tz, busy, work, now=None):
    """Blocks for one day and the hours that could not be fitted.

    work is an action name or a list of splits (see splits_for_hours).
    Tries every split and ordering inside 9am-9pm first, then allows the evening.
    If nothing fits completely, places whatever blocks fit.
    """
    splits = BLOCK_SPLITS[work] if isinstance(work, str) else work
    if not splits:
        return [], 0.0
    target = sum(splits[0])

    for end_hour in (PREFERRED_END, WINDOW_END):
        free = day_free(day, tz, busy, now, end_hour)
        for split in splits:
            for order in _orderings(split):
                placed = _fit_sequence(order, free)
                if placed:
                    return placed, 0.0

    # Partial fallback: add blocks one at a time, largest first, anywhere in the window.
    free = day_free(day, tz, busy, now, WINDOW_END)
    placed = []
    for h in sorted(splits[-1], reverse=True):
        trial = _fit_sequence([h], _remaining(free, placed))
        if trial:
            placed.extend(trial)
    placed.sort()
    done = sum((e - s).total_seconds() for s, e in placed) / 3600
    return placed, target - done


def _remaining(free, placed):
    """Free intervals minus already placed blocks (padded by the break)."""
    padded = [(s - MIN_BREAK, e + MIN_BREAK) for s, e in placed]
    out = []
    for s, e in free:
        out.extend(free_intervals(s, e, padded))
    return out


def evening_hours(day, tz, blocks):
    cutoff = day_bounds(day, tz, PREFERRED_END)[1]
    return sum((e - max(s, cutoff)).total_seconds() / 3600 for s, e in blocks if e > cutoff)


def day_record(day, tz, blocks, shortfall):
    return {"day": day, "blocks": blocks, "shortfall": shortfall, "evening_hours": evening_hours(day, tz, blocks)}


def plan_blocks(start_day, n_days, tz, busy, action, now=None):
    """Plan n_days of blocks for a fixed daily action. Returns one dict per day."""
    days = []
    for i in range(n_days):
        day = start_day + timedelta(days=i)
        blocks, short = place_day(day, tz, busy, action, now)
        days.append(day_record(day, tz, blocks, short))
    return days


def spread_hours(start_day, n_days, tz, busy, total_hours, now=None):
    """Spread total_hours evenly over n_days, carrying any shortfall forward.

    Each day's target is the hours still unplaced divided by the days left.
    Returns (days, hours that could not be placed).
    """
    days, remaining = [], total_hours
    for i in range(n_days):
        day = start_day + timedelta(days=i)
        target = remaining / (n_days - i)
        target = -(-target * 2 // 1) / 2  # round up to the half hour
        blocks, short = place_day(day, tz, busy, splits_for_hours(min(target, remaining)), now)
        placed = sum((e - s).total_seconds() for s, e in blocks) / 3600
        remaining = max(0.0, remaining - placed)
        days.append(day_record(day, tz, blocks, short))
    return days, remaining

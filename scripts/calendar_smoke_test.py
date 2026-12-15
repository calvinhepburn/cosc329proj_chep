"""Check Calendar API access: authorize, read free/busy, and insert one test event tomorrow."""

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from planner.calendar_client import freebusy, get_or_create_calendar, get_service, insert_event


def main():
    service = get_service()
    cal_id = get_or_create_calendar(service)
    print(f"Using calendar: {cal_id}")

    now = datetime.now().astimezone()
    day_start = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    busy = freebusy(service, day_start, day_start + timedelta(days=1), ["primary", cal_id])
    for cid, intervals in busy.items():
        print(f"{cid}: {len(intervals)} busy interval(s) tomorrow")

    start = day_start.replace(hour=10)
    event = insert_event(
        service, cal_id, "Study planner test", start, start + timedelta(hours=1),
        description="Smoke test from COSC329 study planner.",
    )
    print(f"Created event: {event.get('htmlLink')}")


if __name__ == "__main__":
    main()

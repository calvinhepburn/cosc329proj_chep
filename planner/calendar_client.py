"""Google Calendar access: OAuth, a dedicated planner calendar, free/busy and event writing."""

from datetime import datetime
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/calendar"]
ROOT = Path(__file__).resolve().parent.parent
CREDENTIALS_FILE = ROOT / "credentials.json"
TOKEN_FILE = ROOT / "token.json"
CALENDAR_NAME = "Study Planner"

# Events the planner creates carry this private property, so re-planning only removes its own.
PLANNER_TAG = {"source": "cosc329-planner"}
ACTION_COLORS = {"Intense": "11", "Moderate": "6", "Light": "2"}  # tomato, tangerine, sage
ASSIGNMENT_COLOR = "9"  # blueberry


def get_service():
    """Return an authorized Calendar API client, running the browser flow if needed."""
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            # Testing-mode refresh tokens expire after about 7 days.
            creds = None

    if not creds or not creds.valid:
        if not CREDENTIALS_FILE.exists():
            raise FileNotFoundError(
                f"Missing {CREDENTIALS_FILE.name}. Download the OAuth Desktop client "
                "from Google Cloud Console into the project root."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        creds = flow.run_local_server(port=0)

    TOKEN_FILE.write_text(creds.to_json())
    return build("calendar", "v3", credentials=creds)


def _calendar_list(service):
    items, page_token = [], None
    while True:
        resp = service.calendarList().list(pageToken=page_token).execute()
        items.extend(resp.get("items", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            return items


def get_or_create_calendar(service, name=CALENDAR_NAME):
    """Find the planner calendar by name, creating it in the user's time zone if absent."""
    for cal in _calendar_list(service):
        if cal.get("summary") == name:
            return cal["id"]
    tz = service.settings().get(setting="timezone").execute()["value"]
    cal = service.calendars().insert(body={"summary": name, "timeZone": tz}).execute()
    return cal["id"]


def busy_calendar_ids(service, exclude=()):
    """Calendars shown in the user's Google Calendar view, minus excluded ids."""
    return [
        c["id"] for c in _calendar_list(service)
        if c.get("selected") and c["id"] not in exclude
    ]


def freebusy(service, start, end, calendar_ids=("primary",)):
    """Busy intervals per calendar between two timezone-aware datetimes (raw API format)."""
    body = {
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "items": [{"id": cid} for cid in calendar_ids],
    }
    resp = service.freebusy().query(body=body).execute()
    return {cid: info.get("busy", []) for cid, info in resp["calendars"].items()}


def busy_intervals(service, start, end, calendar_ids):
    """All busy intervals across calendars as (start, end) datetimes in local time."""
    tz = start.tzinfo
    out = []
    for intervals in freebusy(service, start, end, calendar_ids).values():
        for b in intervals:
            out.append((
                datetime.fromisoformat(b["start"]).astimezone(tz),
                datetime.fromisoformat(b["end"]).astimezone(tz),
            ))
    return sorted(out)


def insert_event(service, calendar_id, summary, start, end, description="",
                 color_id=None, item_id=None):
    """Create an event from timezone-aware datetimes and return the API response.

    Passing item_id tags the event as a planner block for that item.
    """
    body = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
    }
    if color_id:
        body["colorId"] = color_id
    if item_id:
        body["extendedProperties"] = {"private": {**PLANNER_TAG, "item": item_id}}
    return service.events().insert(calendarId=calendar_id, body=body).execute()


def planner_events(service, calendar_id, start, end):
    """All events in the planner calendar between start and end.

    Returns dicts with id, item (None for untagged events), start and end.
    """
    tz = start.tzinfo
    out, page_token = [], None
    while True:
        resp = service.events().list(
            calendarId=calendar_id, timeMin=start.isoformat(), timeMax=end.isoformat(),
            singleEvents=True, pageToken=page_token,
        ).execute()
        for ev in resp.get("items", []):
            if "dateTime" not in ev.get("start", {}):
                continue  # all-day events are ignored
            props = ev.get("extendedProperties", {}).get("private", {})
            out.append({
                "id": ev["id"],
                "item": props.get("item") if props.get("source") == PLANNER_TAG["source"] else None,
                "color": ev.get("colorId"),
                "start": datetime.fromisoformat(ev["start"]["dateTime"]).astimezone(tz),
                "end": datetime.fromisoformat(ev["end"]["dateTime"]).astimezone(tz),
            })
        page_token = resp.get("nextPageToken")
        if not page_token:
            return out


def hours_done(events, item_id, now):
    """Hours of an item's blocks that have started (in-progress blocks count as done)."""
    return sum(
        (e["end"] - e["start"]).total_seconds() / 3600
        for e in events if e["item"] == item_id and e["start"] < now
    )


def studied_by_day(events, item_id, now):
    """{date: hours} of an item's blocks that have started, treated as study done."""
    out = {}
    for e in events:
        if e["item"] == item_id and e["start"] < now:
            day = e["start"].date()
            out[day] = out.get(day, 0.0) + (e["end"] - e["start"]).total_seconds() / 3600
    return out


def delete_future_blocks(service, calendar_id, events, item_ids, now):
    """Delete blocks for the given items that have not started yet. Returns the count."""
    ids = set(item_ids)
    doomed = [e for e in events if e["item"] in ids and e["start"] >= now]
    for e in doomed:
        service.events().delete(calendarId=calendar_id, eventId=e["id"]).execute()
    return len(doomed)


def write_plan(service, calendar_id, plan):
    """Insert the blocks of one plan. Returns the number of events created."""
    prefix = "Study" if plan.kind == "exam" else "Work"
    created = 0
    for d in plan.days:
        if plan.kind == "exam":
            color = ACTION_COLORS.get(d["action"])
            note = f"{d['action']} day, exam in {plan.days_left} days."
        else:
            color = ASSIGNMENT_COLOR
            note = f"Assignment due in {plan.days_left} days, {plan.hours_needed:.1f}h remaining."
        n = len(d["blocks"])
        for i, (s, e) in enumerate(d["blocks"], 1):
            insert_event(
                service, calendar_id, f"{prefix}: {plan.name} ({i}/{n})", s, e,
                description=f"{note} Planned by the COSC329 study planner.",
                color_id=color, item_id=plan.item_id,
            )
            created += 1
    return created

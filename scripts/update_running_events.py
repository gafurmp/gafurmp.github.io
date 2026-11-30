#!/usr/bin/env python3
"""Refresh the static running-event list from public iCalendar feeds."""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "running-events.json"
AIMS_FEED_URL = "https://aims-worldrunning.org/events.ics"
GRR_FEED_URL = "https://germanroadraces.de/events/?ical=1"
LOOKAHEAD_MONTHS = 18
USER_AGENT = "GafurmpRunningEvents/1.0 (+https://github.com/gafurmp/gafurmp.github.io)"

EUROPEAN_COUNTRIES = (
    "Albania",
    "Andorra",
    "Armenia",
    "Austria",
    "Azerbaijan",
    "Belarus",
    "Belgium",
    "Bosnia and Herzegovina",
    "Bulgaria",
    "Croatia",
    "Cyprus",
    "Czech Republic",
    "Czechia",
    "Denmark",
    "Estonia",
    "Finland",
    "France",
    "Georgia",
    "Germany",
    "Greece",
    "Hungary",
    "Iceland",
    "Ireland",
    "Italy",
    "Kosovo",
    "Latvia",
    "Liechtenstein",
    "Lithuania",
    "Luxembourg",
    "Malta",
    "Moldova",
    "Monaco",
    "Montenegro",
    "Netherlands",
    "North Macedonia",
    "Norway",
    "Poland",
    "Portugal",
    "Romania",
    "Russia",
    "San Marino",
    "Serbia",
    "Slovakia",
    "Slovenia",
    "Spain",
    "Sweden",
    "Switzerland",
    "Turkey",
    "Ukraine",
    "United Kingdom",
    "Vatican",
)

MARATHON_TERMS = (
    "marathon",
    "maratona",
    "maratón",
    "halbmarathon",
    "half marathon",
    "demi-marathon",
    "21.1k",
    "21,1 km",
    "21 km",
)

GERMAN_RUNNING_TERMS = (
    "lauf",
    "run",
    "marathon",
    "maratona",
    "maratón",
    "halbmarathon",
    "half marathon",
    "10 km",
    "10k",
    "5 km",
    "5k",
    "crosslauf",
    "trail",
    "ultra",
)


def unfold_icalendar(text: str) -> list[str]:
    """Join RFC 5545 folded lines."""
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def unescape_icalendar(value: str) -> str:
    return (
        value.replace(r"\n", "\n")
        .replace(r"\N", "\n")
        .replace(r"\,", ",")
        .replace(r"\;", ";")
        .replace(r"\\", "\\")
    )


def parse_icalendar(text: str) -> list[dict[str, list[str]]]:
    events: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] | None = None

    for line in unfold_icalendar(text):
        if line == "BEGIN:VEVENT":
            current = {}
            continue
        if line == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
            continue
        if current is None or ":" not in line:
            continue

        property_name, value = line.split(":", 1)
        key = property_name.split(";", 1)[0].upper()
        current.setdefault(key, []).append(unescape_icalendar(value))

    return events


def event_value(event: dict[str, list[str]], key: str) -> str:
    values = event.get(key.upper(), [])
    return values[0].strip() if values else ""


def event_date(event: dict[str, list[str]]) -> dt.date | None:
    value = event_value(event, "DTSTART")
    match = re.match(r"(\d{4})(\d{2})(\d{2})", value)
    if not match:
        return None
    try:
        return dt.date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def normalize_url(value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    if value.startswith("//"):
        value = f"https:{value}"
    elif re.match(r"^[a-z][a-z0-9+.-]*:", value, re.IGNORECASE):
        if not re.match(r"https?://", value, re.IGNORECASE):
            return None
    else:
        value = f"https://{value.lstrip('/')}"

    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value


def within_window(event: dict[str, list[str]], start: dt.date, end: dt.date) -> dt.date | None:
    date = event_date(event)
    if date is None or not start <= date <= end:
        return None
    if event_value(event, "STATUS").upper() == "CANCELLED":
        return None
    return date


def is_european_location(location: str) -> bool:
    normalized = location.casefold()
    return any(
        re.search(rf"(?<!\w){re.escape(country.casefold())}(?!\w)", normalized)
        for country in EUROPEAN_COUNTRIES
    )


def is_marathon_or_half(name: str) -> bool:
    normalized = name.casefold()
    return any(term in normalized for term in MARATHON_TERMS)


def is_german_running_event(event: dict[str, list[str]]) -> bool:
    categories = " ".join(event.get("CATEGORIES", [])).casefold()
    if "laufveranstaltung" in categories:
        return True
    name = event_value(event, "SUMMARY").casefold()
    return any(term in name for term in GERMAN_RUNNING_TERMS)


def month_start(date: dt.date, months_ahead: int) -> dt.date:
    absolute_month = date.year * 12 + date.month - 1 + months_ahead
    year, month_index = divmod(absolute_month, 12)
    return dt.date(year, month_index + 1, 1)


def fetch_icalendar(url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/calendar, text/plain;q=0.9, */*;q=0.8",
        },
    )
    try:
        response_context = urllib.request.urlopen(request, timeout=30)
    except urllib.error.URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        try:
            import certifi
        except ImportError:
            raise error
        response_context = urllib.request.urlopen(
            request,
            context=ssl.create_default_context(cafile=certifi.where()),
            timeout=30,
        )

    with response_context as response:
        content = response.read().decode("utf-8-sig")
    if "BEGIN:VCALENDAR" not in content:
        raise ValueError(f"Expected an iCalendar feed from {url}")
    return content


def fetch_grr_events(start: dt.date) -> list[dict[str, list[str]]]:
    month_dates = [month_start(start, offset) for offset in range(LOOKAHEAD_MONTHS)]
    urls = [
        f"{GRR_FEED_URL}&{urllib.parse.urlencode({'tribe-bar-date': date.isoformat()})}"
        for date in month_dates
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        calendars = list(executor.map(fetch_icalendar, urls))
    return [event for calendar in calendars for event in parse_icalendar(calendar)]


def event_record(
    event: dict[str, list[str]],
    event_date_value: dt.date,
    source: str,
) -> dict[str, str] | None:
    name = event_value(event, "SUMMARY")
    registration_url = normalize_url(event_value(event, "URL"))
    if not name or not registration_url:
        return None

    location = event_value(event, "LOCATION")
    if not location and source == "German Road Races":
        location = "Germany"

    return {
        "name": name,
        "date": event_date_value.isoformat(),
        "location": location,
        "registration_url": registration_url,
        "source": source,
    }


def collect_events(today: dt.date) -> list[dict[str, str]]:
    end = month_start(today, LOOKAHEAD_MONTHS) - dt.timedelta(days=1)
    aims_events = parse_icalendar(fetch_icalendar(AIMS_FEED_URL))
    grr_events = fetch_grr_events(today)
    records: dict[tuple[str, str], dict[str, str]] = {}

    for event in aims_events:
        date = within_window(event, today, end)
        location = event_value(event, "LOCATION")
        name = event_value(event, "SUMMARY")
        if date is None or not is_european_location(location) or not is_marathon_or_half(name):
            continue
        record = event_record(event, date, "AIMS")
        if record:
            records[(record["date"], re.sub(r"[^a-z0-9]+", "", name.casefold()))] = record

    for event in grr_events:
        date = within_window(event, today, end)
        if date is None or not is_german_running_event(event):
            continue
        record = event_record(event, date, "German Road Races")
        if record:
            records[(record["date"], re.sub(r"[^a-z0-9]+", "", record["name"].casefold()))] = record

    return sorted(records.values(), key=lambda event: (event["date"], event["name"].casefold()))


def write_events(events: list[dict[str, str]], generated_at: dt.date) -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "generated_at": generated_at.isoformat(),
        "sources": [
            {"name": "AIMS", "url": "https://aims-worldrunning.org/calendar.html"},
            {"name": "German Road Races", "url": "https://germanroadraces.de/veranstaltungsliste/"},
        ],
        "events": events,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    today = dt.date.today()
    try:
        events = collect_events(today)
        write_events(events, today)
    except (OSError, UnicodeError, ValueError, urllib.error.URLError) as error:
        print(f"Unable to refresh running events; existing JSON was not changed: {error}", file=sys.stderr)
        return 1

    print(f"Wrote {len(events)} upcoming running events to {OUTPUT.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

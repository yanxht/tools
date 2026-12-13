from __future__ import annotations

import re
from datetime import datetime, timedelta

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_ISO_RANGE = re.compile(r"(\d{4}-\d{2}-\d{2})\s*(?:to|through|until|–|-)\s*(\d{4}-\d{2}-\d{2})")
_ISO_DAY = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_LAST_N_DAYS = re.compile(r"(?:last|past)\s+(\d{1,2})\s+days?")
_WEEKDAY = re.compile(r"(?:last|this)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)")


def _day(dt: datetime) -> datetime:
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def parse_range(text: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Turn a compact natural-language window into [start, end).

    This is intentionally small and predictable. Coding agents can pass explicit
    ISO dates when the phrasing is more complex.
    """
    now = now or datetime.now()
    today = _day(now)
    t = text.strip().lower()

    m = _ISO_RANGE.search(t)
    if m:
        start = datetime.strptime(m.group(1), "%Y-%m-%d")
        end = datetime.strptime(m.group(2), "%Y-%m-%d") + timedelta(days=1)
        return start, end

    if "yesterday" in t or "last night" in t:
        start = today - timedelta(days=1)
        end = today
        if "last night" in t:
            start = start.replace(hour=17)
            end = today.replace(hour=6)
        return start, end

    if "today" in t or "tonight" in t:
        return today, today + timedelta(days=1)

    m = _LAST_N_DAYS.search(t)
    if m:
        n = max(1, min(366, int(m.group(1))))
        return today - timedelta(days=n - 1), today + timedelta(days=1)

    if "last week" in t:
        this_monday = today - timedelta(days=today.weekday())
        return this_monday - timedelta(days=7), this_monday

    if "this week" in t:
        this_monday = today - timedelta(days=today.weekday())
        return this_monday, this_monday + timedelta(days=7)

    if "weekend" in t:
        saturday = today - timedelta(days=(today.weekday() - 5) % 7)
        return saturday, saturday + timedelta(days=2)

    m = _WEEKDAY.search(t)
    if m:
        target = _WEEKDAYS[m.group(1)]
        back = (today.weekday() - target) % 7
        start = today - timedelta(days=back)
        return start, start + timedelta(days=1)

    m = _ISO_DAY.search(t)
    if m:
        start = datetime.strptime(m.group(1), "%Y-%m-%d")
        return start, start + timedelta(days=1)

    raise ValueError(
        "Could not parse a date window. Use an ISO date (2026-12-12), a range "
        "(2026-12-12 to 2026-12-13), or words like yesterday / last saturday / last 3 days."
    )

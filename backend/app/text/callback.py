"""Read a callback time from plain words ("tomorrow morning", "friday afternoon"). Code only."""
from __future__ import annotations

import re
from datetime import date, timedelta

WINDOWS = {
    "morning": "9am-12pm",
    "afternoon": "1pm-5pm",
    "evening": "5pm-7pm",
}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WINDOW_RE = re.compile(r"\b(morning|afternoon|evening|am|pm|noon)\b", re.IGNORECASE)
_DAY_RE = re.compile(r"\b(today|tomorrow|" + "|".join(DAYS) + r")\b", re.IGNORECASE)


def parse_callback(text: str, today: date) -> dict | None:
    """{"day": date, "window": "morning", "label": "Thursday 3 December, 9am-12pm"} or None."""
    day_m = _DAY_RE.search(text)
    win_m = _WINDOW_RE.search(text)
    if not day_m and not win_m:
        return None
    word = (day_m.group(1).lower() if day_m else "tomorrow")
    if word == "today":
        day = today
    elif word == "tomorrow":
        day = today + timedelta(days=1)
    else:
        ahead = (DAYS.index(word) - today.weekday()) % 7 or 7
        day = today + timedelta(days=ahead)
    if day.weekday() >= 5:                       # weekends: next Monday
        day = day + timedelta(days=7 - day.weekday())
    raw = win_m.group(1).lower() if win_m else "morning"
    window = {"am": "morning", "noon": "afternoon", "pm": "afternoon"}.get(raw, raw)
    label = f"{day.strftime('%A')} {day.day} {day.strftime('%B')}, {WINDOWS[window]}"
    return {"day": day.isoformat(), "window": window, "label": label}

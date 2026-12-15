"""Small date/time helpers. Everything is naive local time (the Mac's timezone)."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def iso(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M") if dt else None


def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s)


def hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def at(d: date, hhmm: str) -> datetime:
    return datetime.combine(d, hm(hhmm))


def fmt_time(dt: datetime | None) -> str:
    if not dt:
        return ""
    s = dt.strftime("%-I:%M%p").lower()
    return s.replace(":00", "")


def fmt_day(d: date, today: date | None = None) -> str:
    today = today or date.today()
    if d == today:
        return "Today"
    if d == today + timedelta(days=1):
        return "Tomorrow"
    return d.strftime("%a %b %-d")


def day_matches(d: date, spec: str | None) -> bool:
    """spec like 'sat,sun', 'weekend', 'weekday', '' (any)."""
    if not spec:
        return True
    spec = spec.lower()
    wd = WEEKDAYS[d.weekday()]
    if "any" in spec:
        return True
    if "weekend" in spec and d.weekday() >= 5:
        return True
    if "weekday" in spec and d.weekday() < 5:
        return True
    return any(wd == tok.strip()[:3] for tok in re.split(r"[,\s/]+", spec) if tok.strip())


TIME_OF_DAY = {"morning": ("07:00", "12:00"), "afternoon": ("12:00", "17:00"), "evening": ("17:00", "22:30")}


def overlaps(a_start, a_end, b_start, b_end) -> bool:
    return a_start < b_end and b_start < a_end


def free_slots(busy: list[tuple[datetime, datetime]], start: datetime, end: datetime,
               min_minutes: int = 15) -> list[tuple[datetime, datetime]]:
    """Gaps between busy intervals inside [start, end]."""
    out, cur = [], start
    for b0, b1 in sorted(busy):
        if b1 <= cur:
            continue
        if b0 >= end:
            break
        if b0 > cur and (b0 - cur) >= timedelta(minutes=min_minutes):
            out.append((cur, min(b0, end)))
        cur = max(cur, b1)
    if end - cur >= timedelta(minutes=min_minutes):
        out.append((cur, end))
    return out


# ---------- loose parsing used by the rules engine and to sanitize LLM output ----------

def parse_time_str(s: str | None) -> str | None:
    """'9', '9am', '9:30 pm', 'noon', '21:00' -> 'HH:MM'."""
    if not s:
        return None
    s = s.strip().lower().replace(".", "")
    if s in ("noon", "midday"):
        return "12:00"
    if s == "midnight":
        return "00:00"
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a|p)?", s)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap and ap.startswith("p") and h < 12:
        h += 12
    if ap and ap.startswith("a") and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    return f"{h:02d}:{mi:02d}"


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date_str(s: str | None, today: date | None = None) -> date | None:
    today = today or date.today()
    if not s:
        return None
    s = s.strip().lower()
    if s in ("today", "tonight"):
        return today
    if s == "tomorrow":
        return today + timedelta(days=1)
    try:
        return date.fromisoformat(s)
    except ValueError:
        pass
    m = re.fullmatch(r"(?:next\s+|this\s+|on\s+)?(mon|tue|wed|thu|fri|sat|sun)\w*", s)
    if m:
        target = WEEKDAYS.index(m.group(1))
        delta = (target - today.weekday()) % 7
        if s.startswith("next") and delta == 0:
            delta = 7
        return today + timedelta(days=delta or (0 if not s.startswith("next") else 7))
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", s)
    if m:
        mo, d, y = int(m.group(1)), int(m.group(2)), m.group(3)
        y = int(y) + (2000 if y and len(y) == 2 else 0) if y else today.year
        out = date(y, mo, d)
        return out if m.group(3) or out >= today else date(y + 1, mo, d)
    m = re.fullmatch(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?", s)
    if m and m.group(1) in MONTHS:
        out = date(today.year, MONTHS[m.group(1)], int(m.group(2)))
        return out if out >= today else date(today.year + 1, out.month, out.day)
    return None

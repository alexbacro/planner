"""Day planning: fixed events first, then tasks, workout, dinner and fun into free slots. No overlaps.

Everything the planner generates is returned as *actions* that go into a proposal you approve.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from . import activities, db, fitness, food
from .timeutil import at, free_slots, iso, now, overlaps, parse_dt

ACTIVE = "('confirmed','proposed','done')"


def _round_up(dt: datetime, minutes=15) -> datetime:
    extra = (-dt.minute) % minutes
    return dt + timedelta(minutes=extra)


def day_bounds(conn, day: date) -> tuple[datetime, datetime]:
    s = db.settings(conn)
    wake = db.row(conn, "SELECT wake_target FROM sleep_log WHERE substr(wake_target,1,10)=? ORDER BY id DESC LIMIT 1",
                  (day.isoformat(),))
    start = parse_dt(wake["wake_target"]) + timedelta(minutes=45) if wake else at(day, "08:30")
    if day == date.today():
        start = max(start, _round_up(now() + timedelta(minutes=10)))
    return start, at(day, s["day_end"])


def events_on(conn, day: date, include_proposed=True) -> list[dict]:
    statuses = ACTIVE if include_proposed else "('confirmed','done')"
    return db.rows(conn, f"""SELECT * FROM events WHERE start IS NOT NULL AND substr(start,1,10)=? AND status IN {statuses}
                             ORDER BY start""", (day.isoformat(),))


def busy_on(conn, day: date, exclude: set[int] = frozenset(), extra=()) -> list[tuple[datetime, datetime]]:
    """Busy intervals; events away from home get travel time padded on both sides."""
    s = db.settings(conn)
    travel = timedelta(minutes=int(s["commute_downtown_min"]))
    b = []
    for e in events_on(conn, day):
        if e["id"] in exclude or not e["end"]:
            continue
        st, en = parse_dt(e["start"]), parse_dt(e["end"])
        if e["area"] and not food.near(s["home_area"], e["area"]) and e["kind"] not in ("meal", "activity"):
            st, en = st - travel, en + travel
        b.append((st, en))
    return sorted(b + list(extra))


def area_around(conn, day: date, t: datetime, window_h=2.0) -> str | None:
    best, gap = None, timedelta(hours=window_h)
    for e in events_on(conn, day):
        if not e["area"]:
            continue
        s, en = parse_dt(e["start"]), parse_dt(e["end"])
        d = timedelta(0) if s <= t <= en else min(abs(s - t), abs(en - t))
        if d <= gap:
            best, gap = e["area"], d
    return best


def find_slot(conn, duration_min: int, first_day: date, last_day: date | None = None,
              window: tuple[str, str] | None = None, exclude: set[int] = frozenset(), extra=(),
              prefer: datetime | None = None):
    """First free slot of `duration_min` from first_day..last_day (default +7d). Optional daily window, preferred time."""
    last_day = last_day or first_day + timedelta(days=7)
    d = first_day
    while d <= last_day:
        lo, hi = day_bounds(conn, d)
        if window:
            lo, hi = max(lo, at(d, window[0])), min(hi, at(d, window[1]))
        if hi > lo:
            extra_d = [x for x in extra if x[0].date() == d]
            slots = [sl for sl in free_slots(busy_on(conn, d, exclude, extra_d), lo, hi)
                     if sl[1] - sl[0] >= timedelta(minutes=duration_min)]
            if slots:
                if prefer and prefer.date() == d:
                    # slot containing/closest to preferred start
                    def dist(sl):
                        st = min(max(prefer, sl[0]), sl[1] - timedelta(minutes=duration_min))
                        return abs(st - prefer), st
                    _, st = min(dist(sl) for sl in slots)
                    return st, st + timedelta(minutes=duration_min)
                st = slots[0][0]
                return st, st + timedelta(minutes=duration_min)
        d += timedelta(days=1)
    return None


def resolve_conflicts(conn, start: datetime, end: datetime, exclude_id: int | None = None):
    """For a new/moved fixed block, move overlapping *flexible* items; report overlapping *hard* items."""
    moves, warnings, placed = [], [], [(start, end)]
    for e in events_on(conn, start.date()):
        if e["id"] == exclude_id or not e["end"] or e["status"] == "done":
            continue
        s, en = parse_dt(e["start"]), parse_dt(e["end"])
        if not overlaps(start, end, s, en):
            continue
        if e["hard"]:
            warnings.append(f"Overlaps {e['title']} ({s:%-I:%M}–{en:%-I:%M})")
            continue
        dur = int((en - s).total_seconds() // 60)
        slot = find_slot(conn, dur, start.date(), exclude={e["id"]}, extra=placed, prefer=end)
        if slot:
            placed.append(slot)
            moves.append({"type": "move_event", "event_id": e["id"], "title": e["title"],
                          "date": slot[0].date().isoformat(), "start_time": slot[0].strftime("%H:%M"),
                          "end_time": slot[1].strftime("%H:%M")})
        else:
            moves.append({"type": "unschedule_event", "event_id": e["id"], "title": e["title"]})
    return moves, warnings


def _ev(title, kind, slot, **kw) -> dict:
    return {"type": "add_event", "title": title, "kind": kind, "date": slot[0].date().isoformat(),
            "start_time": slot[0].strftime("%H:%M"), "end_time": slot[1].strftime("%H:%M"), "hard": False,
            "source": "planner", **kw}


def plan_day(conn, day: date) -> list[dict]:
    s = db.settings(conn)
    existing = events_on(conn, day)
    kinds = {e["kind"] for e in existing}
    if any(w in (e["title"] or "").lower() for e in existing for w in ("dinner", "supper")):
        kinds.add("meal")
    placed: list[tuple[datetime, datetime]] = []
    actions: list[dict] = []

    def take(duration, window=None, prefer=None):
        slot = find_slot(conn, duration, day, day, window=window, extra=placed, prefer=prefer)
        if slot:
            placed.append(slot)
        return slot

    # 1) Unscheduled tasks: earliest deadline first, then priority.
    tasks = db.rows(conn, """SELECT * FROM events WHERE start IS NULL AND status='confirmed'
                             ORDER BY COALESCE(deadline,'9999'), priority, id""")
    for t in tasks:
        if t["deadline"] and t["deadline"][:10] < day.isoformat():
            continue  # overdue tasks are shown separately
        due_soon = not t["deadline"] or (date.fromisoformat(t["deadline"][:10]) - day).days <= 3
        if not due_soon and len(actions) >= 3:
            continue
        slot = take(int(t["duration_min"] or 60))
        if slot:
            actions.append({"type": "move_event", "event_id": t["id"], "title": t["title"],
                            "date": day.isoformat(), "start_time": slot[0].strftime("%H:%M"),
                            "end_time": slot[1].strftime("%H:%M"), "source": "planner"})

    # 2) Workout (priority over fun, under fixed events/tasks).
    fit = fitness.status(conn, day)
    if fit["due_today"] and "workout" not in kinds:
        slot = take(fit["duration_min"], prefer=at(day, s["workout_time"]))
        if slot:
            actions.append(_ev(f"{fit['next_label']} day", "workout", slot, location=s.get("gym") or None,
                               notes=fit["next_split"]))

    # 3) Dinner: cook at home or a restaurant near where you'll be.
    if "meal" not in kinds:
        dw = s["dinner_window"]
        away = area_around(conn, day, at(day, dw[0]))
        cook, why = food.should_cook(conn, day, away)
        if cook:
            rec = food.recommend_recipes(conn, day, workout_day=fit["due_today"], n=1)
            if rec:
                slot = take(int(rec[0]["time_min"] or 45) + 20, window=tuple(dw))
                if slot:
                    actions.append(_ev(f"Cook: {rec[0]['name']}", "meal", slot, ref_type="recipe",
                                       ref_id=rec[0]["id"], area=s["home_area"], notes=why))
        else:
            r = food.recommend_restaurants(conn, day, away, n=1)
            if r:
                slot = take(75, window=tuple(dw))
                if slot:
                    actions.append(_ev(f"Dinner: {r[0]['name']}", "meal", slot, ref_type="place", ref_id=r[0]["id"],
                                       area=r[0]["area"], location=r[0]["address"], notes=why))

    # 4) Fun: fill the biggest free blocks (1 on weekdays, 2 on weekends).
    if "activity" not in kinds:
        want = 2 if day.weekday() >= 5 else 1
        lo, hi = day_bounds(conn, day)
        used: set[int] = set()
        for _ in range(want):
            slots = sorted(free_slots(busy_on(conn, day, extra=placed), lo, hi), key=lambda sl: sl[0] - sl[1])
            pick = None
            for sl in slots[:4]:
                for c in activities.candidates(conn, day, sl, area_around(conn, day, sl[0])):
                    if c["interest"]["id"] not in used:
                        pick = c
                        break
                if pick:
                    break
            if not pick:
                break
            used.add(pick["interest"]["id"])
            placed.append((pick["start"], pick["end"]))
            p = pick["place"]
            actions.append(_ev(activities.describe(pick), "activity", (pick["start"], pick["end"]),
                               ref_type="interest", ref_id=pick["interest"]["id"],
                               area=p["area"] if p else None, location=p["address"] if p else None))
    return actions


def free_time_summary(conn, day: date) -> list[dict]:
    lo, hi = day_bounds(conn, day)
    return [{"start": iso(a), "end": iso(b), "minutes": int((b - a).total_seconds() // 60)}
            for a, b in free_slots(busy_on(conn, day), lo, hi, 30)]

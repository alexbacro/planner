"""FastAPI app: JSON API + static single-page UI.  Run: ./scripts/start.sh  (http://127.0.0.1:8765)"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import actions as A
from . import activities, db, discover, fitness, food, geo, nlp, rank, recipes, sample, scheduler, seed, sleep, stats, taste
from .timeutil import fmt_time, iso, now, parse_dt

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Planner")


@app.on_event("startup")
def _startup():
    conn = db.connect()
    db.init(conn)
    seed.run(conn)
    seed.enrich(conn)
    discover.seed_curated(conn)
    conn.commit()
    conn.close()
    if "pytest" not in sys.modules and not os.environ.get("PLANNER_NO_FETCH"):
        discover.start_background()
        geo.fill_missing_async()


@app.middleware("http")
async def lan_token(request: Request, call_next):
    """Localhost is trusted. Anything else (iPhone on the LAN/Tailscale) must send the api_token."""
    host = request.client.host if request.client else ""
    server = (request.scope.get("server") or ("",))[0]
    local = host in ("127.0.0.1", "::1", "localhost", "testclient") or host == server  # same Mac via its LAN name
    if request.url.path.startswith(("/api/", "/uploads/")) and not local:
        conn = db.connect()
        token = db.get_setting(conn, "api_token")
        conn.close()
        sent = request.headers.get("x-token") or request.query_params.get("token")
        if not token or sent != token:
            return JSONResponse({"error": "token required"}, status_code=401)
    resp = await call_next(request)
    # The page and its JS modules must never come from a stale browser cache after an update
    # (ETag still makes unchanged files a cheap 304).
    if not request.url.path.startswith(("/api/", "/uploads/")):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def C():
    return db.connect()


def _event_view(e: dict) -> dict:
    s, en = parse_dt(e["start"]), parse_dt(e["end"])
    return {**e, "time": f"{fmt_time(s)}–{fmt_time(en)}" if s and en else "", "area_label": food.area_label(e.get("area"))}


# ---------------------------------------------------------------- dashboard

@app.get("/api/today")
def today(d: str | None = None, autoplan: int = 0):
    conn = C()
    try:
        day = date.fromisoformat(d) if d else date.today()
        if autoplan and day >= date.today():
            _maybe_autoplan(conn, day)
        s = db.settings(conn)
        evs = [_event_view(e) for e in scheduler.events_on(conn, day)]
        tasks = db.rows(conn, "SELECT * FROM events WHERE start IS NULL AND status='confirmed' ORDER BY COALESCE(deadline,'9999'), priority")
        fit = fitness.status(conn, day)
        away = scheduler.area_around(conn, day, datetime.combine(day, datetime.min.time()).replace(hour=19))
        cook, cook_why = food.should_cook(conn, day, away)
        tonight = sleep.compute_wake(conn, max(now(), datetime.combine(day, datetime.min.time()).replace(
            hour=int(s["target_bedtime"][:2]), minute=int(s["target_bedtime"][3:]))) if day == date.today() else None)
        fun = []
        free = scheduler.free_time_summary(conn, day)
        for sl in sorted(free, key=lambda x: -x["minutes"])[:3]:
            for c in activities.candidates(conn, day, (parse_dt(sl["start"]), parse_dt(sl["end"])))[:2]:
                fun.append({"name": activities.describe(c), "time": f"{fmt_time(c['start'])}–{fmt_time(c['end'])}",
                            "interest_id": c["interest"]["id"], "why": c["why"],
                            "folder": c["interest"].get("folder")})
        wild = discover.wildcard(conn, day, [(parse_dt(x["start"]), parse_dt(x["end"])) for x in free])
        tomorrow = sleep.bedtime_for(conn, day + timedelta(days=1))
        return {
            "date": day.isoformat(), "label": day.strftime("%A, %B %-d"),
            "schedule": evs, "tasks": tasks,
            "free": scheduler.free_time_summary(conn, day),
            "sleep": {"last": sleep.last_sleep(conn), "tonight": tonight, "tomorrow": tomorrow,
                      "bedtime": _bedtime(s, tonight, tomorrow), "hours_goal": s["sleep_hours"]},
            "fitness": {k: v for k, v in fit.items() if k != "recent"},
            "plans": {k: fitness.plan_for(s, k) for k in s["workout_split"]},
            "food": {**food.totals(conn, day), "cook": cook, "cook_why": cook_why,
                     "area": food.area_label(away or s["home_area"]),
                     "recipes": food.recommend_recipes(conn, day, fit["due_today"]),
                     "restaurants": food.recommend_restaurants(conn, day, away)},
            "fun": fun[:4],
            "wildcard": _wild_view(wild),
            "pending": [A.get_proposal(conn, p["id"]) for p in
                        db.rows(conn, "SELECT id FROM proposals WHERE status='pending' ORDER BY id DESC LIMIT 20")],
        }
    finally:
        conn.close()


def _bedtime(s: dict, tonight: dict | None, tomorrow: dict | None) -> dict | None:
    """Tonight tile: when to be in bed to get the full sleep goal (earlier if tomorrow has a fixed morning event)."""
    if not tonight:
        return None
    goal = float(s["sleep_hours"])
    if tomorrow and parse_dt(tomorrow["bed"]) < parse_dt(tonight["sleep_start"]):
        late = parse_dt(tomorrow["bed"]) < now()
        return {"bed": "now" if late else tomorrow["bed_label"], "wake": tomorrow["wake_label"], "hours": goal,
                "why": tomorrow["event"], "late": late}
    st = parse_dt(tonight["sleep_start"])
    return {"bed": "now" if st <= now() + timedelta(minutes=1) and st.strftime("%H:%M") != s["target_bedtime"]
            else fmt_time(st), "wake": tonight["wake_label"], "hours": tonight["hours"],
            "why": tonight["reason"] if tonight["short"] else f"{goal:g}h", "late": tonight["short"]}


def _wild_view(r: dict | None) -> dict | None:
    if not r:
        return None
    timed = r.get("start") and len(r["start"]) > 10
    return {"id": r["id"], "title": r["title"], "venue": r.get("venue"), "url": r.get("url"), "area": r.get("area"),
            "time": f"{fmt_time(parse_dt(r['start']))}–{fmt_time(parse_dt(r['end']))}" if timed and r.get("end") else
            (fmt_time(parse_dt(r["start"])) if timed else (f"until {date.fromisoformat(r['until']):%b %-d}" if r.get("until") else "")),
            "source": r["source"]}


def _supersede_plans(conn, day: date):
    conn.execute("""UPDATE proposals SET status='discarded' WHERE status='pending' AND engine='planner'
                    AND (text LIKE ? OR text LIKE ?)""", (f"auto:{day.isoformat()}%", f"plan:{day.isoformat()}%"))


def _maybe_autoplan(conn, day: date):
    tag = f"auto:{day.isoformat()}"
    if db.row(conn, "SELECT 1 FROM proposals WHERE text=?", (tag,)):
        return
    acts = scheduler.plan_day(conn, day)
    if acts:
        A.create_proposal(conn, tag, f"Suggested plan for {day:%A}", acts, "planner", expand_conflicts=False)


@app.post("/api/plan")
def plan(d: str | None = None):
    conn = C()
    try:
        day = date.fromisoformat(d) if d else date.today()
        _supersede_plans(conn, day)
        acts = scheduler.plan_day(conn, day)
        if not acts:
            conn.commit()
            return {"proposal": None, "reply": "Nothing to add — the day is planned."}
        return {"proposal": A.create_proposal(conn, f"plan:{day.isoformat()}:{iso(now())}",
                                              f"Suggested plan for {day:%A}", acts, "planner", expand_conflicts=False)}
    finally:
        conn.close()


@app.get("/api/week")
def week(start: str | None = None):
    conn = C()
    try:
        d0 = date.fromisoformat(start) if start else date.today()
        s = db.settings(conn)
        st = fitness.status(conn, max(d0, date.today()))
        interval = int(s["workout_interval_days"])
        due, q = max(date.fromisoformat(st["due"]), date.today()), st["queue"]
        if st["done_today"]:
            due = max(due, date.today() + timedelta(days=1))
        days = []
        for i in range(7):
            d = d0 + timedelta(days=i)
            evs = [_event_view(e) for e in scheduler.events_on(conn, d)]
            proj = None
            if d >= due and (d - due).days % interval == 0:
                sp = q[((d - due).days // interval) % len(q)]
                if not any(e["kind"] == "workout" for e in evs):
                    proj = {"split": sp, "label": fitness.label(sp), "minutes": fitness.duration_for(s, sp),
                            "time": s["workout_time"]}
            days.append({"date": d.isoformat(), "label": d.strftime("%a %-d"), "dow": d.strftime("%a"), "dom": d.day,
                         "today": d == date.today(), "events": evs, "projected_workout": proj})
        tasks = db.rows(conn, """SELECT id, title, duration_min, deadline FROM events WHERE start IS NULL AND status='confirmed'
                                 ORDER BY COALESCE(deadline,'9999'), priority""")
        return {"days": days, "start": d0.isoformat(), "day_end": s["day_end"], "tasks": tasks}
    finally:
        conn.close()


# ---------------------------------------------------------------- natural language + proposals

@app.post("/api/chat")
def chat(payload: dict = Body(...)):
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "empty")
    conn = C()
    try:
        out, engine = nlp.parse(conn, text)
        if not out["actions"]:
            return {"proposal": None, "reply": out.get("reply", ""), "engine": engine}
        return {"proposal": A.create_proposal(conn, text, out.get("reply", ""), out["actions"], engine), "engine": engine}
    finally:
        conn.close()


@app.post("/api/proposals/{pid}/approve")
def approve(pid: int, payload: dict = Body(default={})):
    conn = C()
    try:
        out = A.approve(conn, pid, payload.get("keep"))
        geo.fill_missing_async()  # new places get their exact branch in the background
        return out
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


@app.post("/api/proposals/{pid}/discard")
def discard(pid: int):
    conn = C()
    try:
        A.discard(conn, pid)
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/actions")
def direct_actions(payload: dict = Body(...)):
    """One-click actions from the UI (rate, done, skip...). Applied immediately — the click *is* the approval."""
    conn = C()
    try:
        res = [A.apply(conn, a) for a in payload.get("actions", [])]
        conn.commit()
        return {"results": res}
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


@app.patch("/api/events/{eid}")
def event_edit(eid: int, payload: dict = Body(...)):
    """Edit from the event drawer. The Save click is the approval; moving it settles flexible conflicts like any move."""
    conn = C()
    try:
        e = db.row(conn, "SELECT * FROM events WHERE id=?", (eid,))
        if not e:
            raise HTTPException(404)
        sets = {}
        if "title" in payload:
            if not (payload["title"] or "").strip():
                raise HTTPException(400, "title can't be empty")
            sets["title"] = payload["title"].strip()
        for k in ("location", "notes"):
            if k in payload:
                sets[k] = (payload[k] or "").strip() or None
        if "hard" in payload:
            sets["hard"] = 1 if payload["hard"] else 0
        if sets:
            conn.execute(f"UPDATE events SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), eid))
        note = ""
        if any(payload.get(k) for k in ("date", "start_time", "end_time")):
            s0, e0 = parse_dt(e["start"]), parse_dt(e["end"])
            a = {"type": "move_event", "event_id": eid, "title": sets.get("title", e["title"]),
                 "date": payload.get("date") or (s0.date().isoformat() if s0 else None),
                 "start_time": payload.get("start_time") or (f"{s0:%H:%M}" if s0 else None),
                 "end_time": payload.get("end_time") or (f"{e0:%H:%M}" if e0 and not payload.get("start_time") else None)}
            if not a["end_time"]:
                a["duration_min"] = e["duration_min"] or 60
            try:
                A.apply(conn, a)
            except ValueError as err:
                raise HTTPException(400, str(err))
            note = A._settle(conn, a).lstrip("; ")
        conn.commit()
        return {"ok": True, "note": note}
    finally:
        conn.close()


@app.post("/api/events/{eid}/status")
def event_status(eid: int, payload: dict = Body(...)):
    st = payload.get("status")
    if st not in ("done", "skipped", "confirmed"):
        raise HTTPException(400, "bad status")
    conn = C()
    try:
        e = db.row(conn, "SELECT * FROM events WHERE id=?", (eid,))
        if not e:
            raise HTTPException(404)
        conn.execute("UPDATE events SET status=? WHERE id=?", (st, eid))
        day = parse_dt(e["start"]).date() if e["start"] else date.today()
        if e["kind"] == "workout" and st in ("done", "skipped"):
            fitness.log(conn, e["notes"] or e["title"], day, st)
        if e["kind"] == "workout" and st == "confirmed":  # undo: the session logged that day goes too
            w = db.row(conn, "SELECT id FROM workouts WHERE date=? AND sample=0 ORDER BY id DESC LIMIT 1", (day.isoformat(),))
            if w:
                fitness.unlog(conn, w["id"])
        if e["kind"] == "meal" and st == "done" and e["ref_type"] == "recipe":
            A.log_food(conn, {"title": e["title"].removeprefix("Cook: "), "meal": "dinner", "date": day.isoformat()})
        if e["kind"] == "meal" and st == "done" and e["ref_type"] == "place":
            conn.execute("INSERT INTO history(kind, ref_id, name, date) VALUES ('restaurant',?,?,?)",
                         (e["ref_id"], e["title"].removeprefix("Dinner: "), day.isoformat()))
        if e["kind"] == "activity" and st == "done" and e["ref_type"] == "interest":
            conn.execute("INSERT INTO history(kind, ref_id, name, date) VALUES ('activity',?,?,?)",
                         (e["ref_id"], e["title"], day.isoformat()))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


# ---------------------------------------------------------------- sleep / alarm (iPhone Shortcut + bedside device)

@app.post("/api/sleep/start")
def sleep_start(payload: dict = Body(default={})):
    conn = C()
    try:
        at = parse_dt(payload["at"]) if payload.get("at") else None
        return sleep.start_sleep(conn, at)
    finally:
        conn.close()


@app.get("/api/sleep/preview")
def sleep_preview(at: str | None = None):
    conn = C()
    try:
        when = parse_dt(at) if at and "T" in at else None
        if at and not when:
            h, m = map(int, at.split(":"))
            when = now().replace(hour=h, minute=m)
            if when < now() - timedelta(hours=6):
                when += timedelta(days=1)
        return sleep.compute_wake(conn, when)
    finally:
        conn.close()


@app.get("/api/alarm/next")
def alarm_next():
    """For a bedside device to poll: the active wake target (or null)."""
    conn = C()
    try:
        last = sleep.last_sleep(conn)
        if last and parse_dt(last["wake_target"]) > now():
            return {"wake": last["wake_target"], "label": fmt_time(parse_dt(last["wake_target"])), "reason": last["reason"]}
        return {"wake": None}
    finally:
        conn.close()


@app.post("/api/sleep/woke")
def woke(payload: dict = Body(default={})):
    conn = C()
    try:
        last = db.row(conn, "SELECT * FROM sleep_log WHERE sample=0 ORDER BY id DESC LIMIT 1")
        if last and parse_dt(last["sleep_start"]) > now() - timedelta(hours=18):
            conn.execute("UPDATE sleep_log SET woke_at=COALESCE(woke_at, ?), rating=COALESCE(?, rating) WHERE id=?",
                         (iso(now()), payload.get("rating"), last["id"]))
            conn.commit()
        return {"ok": True}
    finally:
        conn.close()


# ---------------------------------------------------------------- data tables (Likes / Food / Settings tabs)

TABLES = {
    "interests": "SELECT * FROM interests WHERE active=1 ORDER BY category, name",
    "places": "SELECT p.*, (SELECT ROUND(AVG(rating),1) FROM history h WHERE h.kind IN ('restaurant') AND h.ref_id=p.id) rating, (SELECT COUNT(*) FROM history h WHERE h.kind='restaurant' AND h.ref_id=p.id) visits FROM places p WHERE active=1 ORDER BY type, area, name",
    "recipes": "SELECT r.*, (SELECT ROUND(AVG(rating),1) FROM history h WHERE h.kind='recipe' AND h.ref_id=r.id) rating, (SELECT COUNT(*) FROM history h WHERE h.kind='recipe' AND h.ref_id=r.id) made, (SELECT MAX(date) FROM history h WHERE h.kind='recipe' AND h.ref_id=r.id) last FROM recipes r WHERE active=1 ORDER BY staple DESC, name",
    "foods": "SELECT * FROM foods ORDER BY name",
    "history": "SELECT * FROM history ORDER BY date DESC, id DESC LIMIT 100",
    "workouts": "SELECT * FROM workouts ORDER BY date DESC, id DESC LIMIT 60",
    "alarms": "SELECT * FROM alarms WHERE date >= date('now','localtime') ORDER BY date, time",
    "sleep_log": "SELECT * FROM sleep_log ORDER BY id DESC LIMIT 30",
    "food_log": "SELECT * FROM food_log ORDER BY date DESC, id DESC LIMIT 100",
}
SOFT = {"interests", "places", "recipes"}


@app.get("/api/data/{table}")
def data(table: str):
    if table not in TABLES:
        raise HTTPException(404)
    conn = C()
    try:
        return db.rows(conn, TABLES[table])
    finally:
        conn.close()


@app.delete("/api/data/{table}/{rid}")
def delete_row(table: str, rid: int):
    if table not in TABLES:
        raise HTTPException(404)
    conn = C()
    try:
        if table in SOFT:
            conn.execute(f"UPDATE {table} SET active=0 WHERE id=?", (rid,))
        elif table == "workouts":
            fitness.unlog(conn, rid)  # also reopens that day's planned block
        else:
            conn.execute(f"DELETE FROM {table} WHERE id=?", (rid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/recipes/{rid}/staple")
def toggle_staple(rid: int):
    conn = C()
    try:
        conn.execute("UPDATE recipes SET staple = 1 - staple WHERE id=?", (rid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/settings")
def get_settings():
    conn = C()
    try:
        s = db.settings(conn)
        s["_engines"] = {"local": nlp.local_available(conn), "selected": s.get("llm_engine")}
        return s
    finally:
        conn.close()


@app.post("/api/settings")
def post_settings(payload: dict = Body(...)):
    conn = C()
    try:
        for k, v in payload.items():
            if k in A.EDITABLE_SETTINGS or k in ("workout_split", "dinner_window", "lunch_window", "workout_plan", "workout_extra_min"):
                db.set_setting(conn, k, v if isinstance(v, (list, dict)) else A.EDITABLE_SETTINGS.get(k, str)(v))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/calendar.ics")
def calendar_ics():
    """Subscribe from iPhone/Mac Calendar: webcal://<mac>.local:8765/api/calendar.ics?token=..."""
    from fastapi.responses import Response
    conn = C()
    try:
        evs = db.rows(conn, """SELECT * FROM events WHERE start IS NOT NULL AND status IN ('confirmed','done')
                               AND start >= date('now','localtime','-14 days') ORDER BY start""")
        fmt = lambda s: s.replace("-", "").replace(":", "") + "00"  # noqa: E731  2026-12-15T09:00 -> 20261215T090000
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//planner//EN", "X-WR-CALNAME:Planner",
                 "X-PUBLISHED-TTL:PT15M"]
        for e in evs:
            title = (e["title"] or "").replace(",", "\\,").replace(";", "\\;")
            lines += ["BEGIN:VEVENT", f"UID:planner-{e['id']}@local", f"DTSTAMP:{fmt(iso(now()))}",
                      f"DTSTART:{fmt(e['start'])}", f"DTEND:{fmt(e['end'] or e['start'])}", f"SUMMARY:{title}"]
            if e["location"] or e["area"]:
                lines.append(f"LOCATION:{(e['location'] or food.area_label(e['area'])).replace(',', '\\,')}")
            lines.append("END:VEVENT")
        lines.append("END:VCALENDAR")
        return Response("\r\n".join(lines) + "\r\n", media_type="text/calendar")
    finally:
        conn.close()


# ---------------------------------------------------------------- stats (Sleep / Fitness charts)

@app.get("/api/sleep/stats")
def sleep_stats(days: int = 28):
    conn = C()
    try:
        return stats.sleep_stats(conn, days=min(max(days, 7), 120))
    finally:
        conn.close()


@app.get("/api/fitness/stats")
def fitness_stats():
    conn = C()
    try:
        s = db.settings(conn)
        out = stats.fitness_stats(conn)
        st = fitness.status(conn)
        out["status"] = {k: v for k, v in st.items() if k != "recent"}
        out["plans"] = {k: fitness.plan_for(s, k) for k in s["workout_split"]}
        out["durations"] = {k: fitness.duration_for(s, k) for k in s["workout_split"]}
        recent = db.rows(conn, "SELECT * FROM workouts ORDER BY date DESC, id DESC LIMIT 12")
        for w in recent:
            w["exercises"], w["logged"] = fitness.detail_of(s, w) if w["status"] == "done" else ([], False)
            w.pop("detail", None)
        out["recent"] = recent
        out["library"] = fitness.library(conn)
        out["protein"] = {**{k: v for k, v in food.totals(conn, date.today()).items() if k != "log"}}
        return out
    finally:
        conn.close()


# ---------------------------------------------------------------- food

@app.post("/api/quit")
def quit_server(request: Request):
    """The Quit button: stop the server (this Mac only). Opening Planner.app starts it again."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(403, "quit only from this Mac")
    import signal
    import threading
    if "pytest" not in sys.modules:
        threading.Timer(0.3, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    return {"ok": True}


@app.get("/api/taste")
def taste_profile():
    conn = C()
    try:
        return taste.profile(conn)
    finally:
        conn.close()


RECIPE_SQL = """SELECT r.*, (SELECT ROUND(AVG(rating),1) FROM history h WHERE h.kind='recipe' AND h.ref_id=r.id) rating,
  (SELECT COUNT(*) FROM history h WHERE h.kind='recipe' AND h.ref_id=r.id) made,
  (SELECT MAX(date) FROM history h WHERE h.kind='recipe' AND h.ref_id=r.id) last,
  (SELECT COUNT(*) FROM history h WHERE h.kind='recipe' AND h.ref_id=r.id AND h.sample=1) sample_made FROM recipes r WHERE active=1"""
MAIN_ORDER = ["chicken", "beef", "turkey & pork", "fish", "eggs", "vegetarian", "other"]


@app.get("/api/food")
def food_page(d: str | None = None):
    conn = C()
    try:
        day = date.fromisoformat(d) if d else date.today()
        tot = food.totals(conn, day)
        meals = {}
        for r in tot["log"]:
            meals.setdefault(r["meal"] or "snack", []).append(r)
        order = ["breakfast", "lunch", "dinner", "snack"]
        recs = db.rows(conn, RECIPE_SQL + " ORDER BY staple DESC, name")
        groups = {}
        for r in recs:
            groups.setdefault((r["main"] or "other").lower(), []).append(r)
        foods = db.rows(conn, "SELECT * FROM foods ORDER BY name")
        fgroups = {}
        for f in foods:
            fgroups.setdefault(f["category"] or "other", []).append(f)
        tags = sorted({t.strip() for r in recs for t in (r["tags"] or "").split(",") if t.strip()})
        fit = fitness.status(conn, day)
        return {
            "date": day.isoformat(), "totals": {k: v for k, v in tot.items() if k != "log"},
            "meals": [{"meal": m, "items": meals[m]} for m in sorted(meals, key=lambda m: order.index(m) if m in order else 9)],
            "recipe_groups": [{"main": g, "items": groups[g]} for g in
                              sorted(groups, key=lambda g: MAIN_ORDER.index(g) if g in MAIN_ORDER else 8)],
            "tags": tags,
            "suggested": [r["id"] for r in food.recommend_recipes(conn, day, fit["due_today"])],
            "foods": [{"category": c, "items": fgroups[c]} for c in sorted(fgroups)],
            "tastes": db.rows(conn, "SELECT * FROM interests WHERE active=1 AND category IN ('cuisine','food','dislike') ORDER BY category, name"),
        }
    finally:
        conn.close()


@app.get("/api/recipes/{rid}")
def recipe_detail(rid: int):
    conn = C()
    try:
        r = db.row(conn, RECIPE_SQL + " AND r.id=?", (rid,))
        if not r:
            raise HTTPException(404)
        r["history"] = db.rows(conn, "SELECT * FROM history WHERE kind='recipe' AND ref_id=? ORDER BY date DESC LIMIT 20", (rid,))
        return r
    finally:
        conn.close()


RECIPE_FIELDS = {"name", "staple", "calories", "protein_g", "time_min", "tags", "ingredients", "steps", "notes", "main",
                 "servings", "photo", "photo_credit"}


@app.post("/api/recipes")
def recipe_create(payload: dict = Body(...)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "name required")
    conn = C()
    try:
        conn.execute("INSERT INTO recipes(name, staple, main, tags) VALUES (?,?,?,?)",
                     (name, 1 if payload.get("staple") else 0, payload.get("main"), payload.get("tags")))
        rid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.commit()
        return {"id": rid}
    finally:
        conn.close()


@app.patch("/api/recipes/{rid}")
def recipe_patch(rid: int, payload: dict = Body(...)):
    vals = {k: v for k, v in payload.items() if k in RECIPE_FIELDS}
    if not vals:
        raise HTTPException(400, "nothing to update")
    if vals.get("photo") and not str(vals["photo"]).startswith(("/uploads/", "https://")):
        raise HTTPException(400, "bad photo url")
    conn = C()
    try:
        conn.execute(f"UPDATE recipes SET {', '.join(f'{k}=?' for k in vals)} WHERE id=?", (*vals.values(), rid))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/recipes/{rid}/photo")
def recipe_photo(rid: int, payload: dict = Body(...)):
    conn = C()
    try:
        url = recipes.save_photo(conn, rid, payload.get("data", ""))
        conn.commit()
        return {"photo": url}
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


@app.post("/api/recipes/{rid}/find_photo")
def recipe_find_photo(rid: int):
    conn = C()
    try:
        return {"candidate": recipes.find_photo(conn, rid)}
    finally:
        conn.close()


@app.post("/api/recipes/{rid}/draft")
def recipe_draft(rid: int):
    """AI-drafted ingredients/steps. Returned for review only — saving is a separate PATCH (you approve it)."""
    conn = C()
    try:
        return recipes.draft(conn, rid)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(503, str(e))
    finally:
        conn.close()


@app.post("/api/recipes/{rid}/made")
def recipe_made(rid: int, payload: dict = Body(default={})):
    conn = C()
    try:
        r = db.row(conn, "SELECT * FROM recipes WHERE id=?", (rid,))
        if not r:
            raise HTTPException(404)
        d = payload.get("date") or date.today().isoformat()
        rating = payload.get("rating")
        ex = db.row(conn, "SELECT id FROM history WHERE kind='recipe' AND ref_id=? AND date=?", (rid, d))
        if ex:
            conn.execute("UPDATE history SET rating=COALESCE(?, rating), notes=COALESCE(?, notes), sample=0 WHERE id=?",
                         (rating, payload.get("notes"), ex["id"]))
        else:
            conn.execute("INSERT INTO history(kind, ref_id, name, date, rating, notes) VALUES ('recipe',?,?,?,?,?)",
                         (rid, r["name"], d, rating, payload.get("notes")))
        sv = float(payload.get("servings", 1 if payload.get("log") else 0) or 0)  # how much you ate -> food log
        if sv > 0:
            conn.execute("INSERT INTO food_log(date, meal, name, recipe_id, servings, calories, protein_g) VALUES (?,?,?,?,?,?,?)",
                         (d, payload.get("meal") or "dinner", r["name"], rid, sv,
                          round((r["calories"] or 0) * sv) if r["calories"] is not None else None,
                          round((r["protein_g"] or 0) * sv) if r["protein_g"] is not None else None))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/recipes/{rid}/rate")
def recipe_rate(rid: int, payload: dict = Body(...)):
    """Rate the most recent time you made it (or today, if you never logged making it)."""
    conn = C()
    try:
        r = db.row(conn, "SELECT * FROM recipes WHERE id=?", (rid,))
        if not r:
            raise HTTPException(404)
        h = db.row(conn, "SELECT id FROM history WHERE kind='recipe' AND ref_id=? ORDER BY date DESC, id DESC LIMIT 1", (rid,))
        if h:
            conn.execute("UPDATE history SET rating=?, sample=0 WHERE id=?", (int(payload["rating"]), h["id"]))
        else:
            conn.execute("INSERT INTO history(kind, ref_id, name, date, rating) VALUES ('recipe',?,?,?,?)",
                         (rid, r["name"], date.today().isoformat(), int(payload["rating"])))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


# ---------------------------------------------------------------- places + Beli ranking

PLACE_SQL = """SELECT p.*, (SELECT COUNT(*) FROM history h WHERE h.kind='restaurant' AND h.ref_id=p.id) visits,
  (SELECT MAX(date) FROM history h WHERE h.kind='restaurant' AND h.ref_id=p.id) last,
  (SELECT COUNT(*) FROM history h WHERE h.kind='restaurant' AND h.ref_id=p.id AND h.date >= date('now','localtime','-90 days')) visits_90d,
  (SELECT COUNT(*) FROM history h WHERE h.kind='restaurant' AND h.ref_id=p.id AND h.sample=1) sample_visits
  FROM places p WHERE active=1"""


def _area_rank(a: str, home: str) -> tuple:
    order = [home] + sorted(food.NEARBY.get(home, set())) + ["downtown"] + sorted(food.NEARBY["downtown"])
    return (order.index(a) if a in order else len(order), a)


@app.get("/api/places")
def places_page():
    conn = C()
    try:
        home = db.get_setting(conn, "home_area")
        sc = rank.scores(conn)
        areas, other = {}, {}
        for p in db.rows(conn, PLACE_SQL + " ORDER BY name"):
            p["score"] = sc.get(p["id"])
            p["area_label"] = food.area_label(p["area"])
            if p["type"] == "restaurant":
                areas.setdefault(p["area"], []).append(p)
            else:
                other.setdefault(p["type"], []).append(p)
        for v in areas.values():
            v.sort(key=lambda p: (p["score"] is None, -(p["score"] or 0), p["name"]))
        cuisines = sorted({c.strip() for v in areas.values() for p in v for c in
                           [p["cuisine"] or "", *(p["tags"] or "").split(",")] if c.strip()})
        return {"areas": [{"area": a, "label": food.area_label(a), "places": areas[a]}
                          for a in sorted(areas, key=lambda a: _area_rank(a, home))],
                "other": [{"type": t, "places": other[t]} for t in sorted(other)],
                "cuisines": cuisines, "tiers": rank.TIERS}
    finally:
        conn.close()


@app.get("/api/places/{pid}")
def place_detail(pid: int):
    conn = C()
    try:
        p = db.row(conn, PLACE_SQL.replace("WHERE active=1", "WHERE id=?"), (pid,))
        if not p:
            raise HTTPException(404)
        p["score"] = rank.scores(conn).get(pid)
        p["area_label"] = food.area_label(p["area"])
        p["history"] = db.rows(conn, "SELECT * FROM history WHERE kind IN ('restaurant','activity') AND (ref_id=? AND kind='restaurant' OR place=?) ORDER BY date DESC LIMIT 20",
                               (pid, p["name"]))
        p["areas"] = [{"key": k, "label": v} for k, v in food.AREA_LABELS.items()]
        tags = {}
        for r in db.rows(conn, "SELECT cuisine, tags FROM places WHERE active=1 AND type='restaurant'"):
            for t in [r["cuisine"] or "", *(r["tags"] or "").split(",")]:
                t = t.strip().lower()
                if t:
                    tags[t] = tags.get(t, 0) + 1
        p["all_tags"] = sorted(tags, key=lambda t: (-tags[t], t))
        p["cuisines"] = sorted({(r["cuisine"] or "").strip().lower() for r in db.rows(conn, "SELECT cuisine FROM places WHERE active=1 AND type='restaurant'") if r["cuisine"]})
        if p["tier"]:
            lst = rank.ordered(conn, p["tier"])
            p["tier_rank"] = next((i + 1 for i, x in enumerate(lst) if x["id"] == pid), None)
            p["tier_size"] = len(lst)
        return p
    finally:
        conn.close()


PLACE_FIELDS = {"name", "type", "area", "cuisine", "price", "address", "tags", "notes", "menu_url", "website", "lat", "lon"}


@app.get("/api/places/{pid}/locate")
def place_locate(pid: int):
    """Search OpenStreetMap for this place; auto-saves the branch in its area when there's a clear one."""
    conn = C()
    try:
        out = geo.locate(conn, pid)
        conn.commit()
        return out
    except OSError as e:
        raise HTTPException(502, f"Location search unavailable ({e.__class__.__name__}). Type the address instead.")
    finally:
        conn.close()


@app.post("/api/places/{pid}/locate")
def place_set_location(pid: int, payload: dict = Body(...)):
    if not payload.get("address") or payload.get("lat") is None:
        raise HTTPException(400, "address + lat/lon required")
    conn = C()
    try:
        geo.save(conn, pid, {"address": str(payload["address"])[:120], "lat": float(payload["lat"]), "lon": float(payload["lon"]),
                             "area": payload.get("area")}, set_area=bool(payload.get("set_area")))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.patch("/api/places/{pid}")
def place_patch(pid: int, payload: dict = Body(...)):
    vals = {k: v for k, v in payload.items() if k in PLACE_FIELDS}
    if not vals:
        raise HTTPException(400, "nothing to update")
    conn = C()
    try:
        conn.execute(f"UPDATE places SET {', '.join(f'{k}=?' for k in vals)} WHERE id=?", (*vals.values(), pid))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/places")
def place_create(payload: dict = Body(...)):
    if not (payload.get("name") or "").strip():
        raise HTTPException(400, "name required")
    conn = C()
    try:
        conn.execute("INSERT INTO places(name, type, area, cuisine, address, tags) VALUES (?,?,?,?,?,?)",
                     (payload["name"].strip(), payload.get("type") or "restaurant",
                      payload.get("area") or db.get_setting(conn, "home_area"), payload.get("cuisine"),
                      payload.get("address"), payload.get("tags")))
        pid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.commit()
        geo.fill_missing_async()
        return {"id": pid}
    finally:
        conn.close()


@app.post("/api/places/{pid}/visit")
def place_visit(pid: int, payload: dict = Body(default={})):
    conn = C()
    try:
        p = db.row(conn, "SELECT * FROM places WHERE id=?", (pid,))
        if not p:
            raise HTTPException(404)
        d = payload.get("date") or date.today().isoformat()
        date.fromisoformat(d)  # 400s below on junk
        conn.execute("""INSERT INTO history(kind, ref_id, name, date, rating, notes, place, area)
                        VALUES ('restaurant',?,?,?,?,?,?,?)""",
                     (pid, p["name"], d,
                      rank.TIER_RATING.get(p["tier"]) if p["tier"] else None, payload.get("notes"), p["name"], p["area"]))
        conn.execute("UPDATE places SET been=1 WHERE id=?", (pid,))
        conn.commit()
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


@app.delete("/api/places/{pid}/visits/{hid}")
def place_visit_delete(pid: int, hid: int):
    """Remove one logged visit (restaurant history row of this place only). "Been" stays set."""
    conn = C()
    try:
        p = db.row(conn, "SELECT name FROM places WHERE id=?", (pid,)) or {"name": None}
        n = conn.execute("DELETE FROM history WHERE id=? AND kind='restaurant' AND (ref_id=? OR place=?)",
                         (hid, pid, p["name"])).rowcount
        conn.commit()
        if not n:
            raise HTTPException(404)
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/places/{pid}/been")
def place_been(pid: int, payload: dict = Body(default={})):
    """Letterboxd-style "I've been" with no dated visit. {been: false} undoes it (logged visits stay)."""
    conn = C()
    try:
        conn.execute("UPDATE places SET been=? WHERE id=?", (0 if payload.get("been") is False else 1, pid))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/rank/list")
def rank_list(tier: str, exclude: int | None = None):
    if tier not in rank.TIERS:
        raise HTTPException(400, "bad tier")
    conn = C()
    try:
        sc = rank.scores(conn)
        return [{**p, "score": sc.get(p["id"]), "area_label": food.area_label(p["area"])}
                for p in rank.ordered(conn, tier, exclude, own_only=True)]
    finally:
        conn.close()


@app.post("/api/rank")
def rank_place(payload: dict = Body(...)):
    """Body: {place_id, tier, index (0 = best in tier), visit?: bool}. The click is the approval."""
    conn = C()
    try:
        pid = int(payload["place_id"])
        idx = payload.get("index")
        if idx is not None and payload.get("own", True):  # the UI compares against your own rankings only
            idx = rank.own_to_full_index(conn, pid, payload["tier"], idx)
        score = rank.place(conn, pid, payload["tier"], idx)
        conn.execute("UPDATE places SET sample_rank=0, been=1 WHERE id=?", (pid,))
        if payload.get("visit"):
            p = db.row(conn, "SELECT * FROM places WHERE id=?", (pid,))
            conn.execute("""INSERT INTO history(kind, ref_id, name, date, rating, notes, place, area)
                            VALUES ('restaurant',?,?,?,?,?,?,?)""",
                         (pid, p["name"], payload.get("date") or date.today().isoformat(), rank.TIER_RATING[payload["tier"]],
                          payload.get("notes"), p["name"], p["area"]))
        else:  # keep history ratings consistent with the tier
            conn.execute("UPDATE history SET rating=? WHERE kind='restaurant' AND ref_id=?",
                         (rank.TIER_RATING[payload["tier"]], pid))
        conn.commit()
        return {"score": score}
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


# ---------------------------------------------------------------- activities + Around Chicago

@app.get("/api/activities")
def activities_page():
    conn = C()
    try:
        ov = activities.overview(conn)
        ov["places"] = db.rows(conn, "SELECT id, name, type, area, address, paused_until, pause_note FROM places WHERE active=1 AND type != 'restaurant' ORDER BY name")
        return ov
    finally:
        conn.close()


@app.get("/api/activities/{iid}")
def activity_detail(iid: int):
    conn = C()
    try:
        i = db.row(conn, "SELECT * FROM interests WHERE id=?", (iid,))
        if not i:
            raise HTTPException(404)
        i["learned"] = activities.learned(conn, iid)
        i["history"] = db.rows(conn, """SELECT h.*, p.address, p.id AS place_id FROM history h LEFT JOIN places p ON p.name=h.place
                                       WHERE h.kind='activity' AND h.ref_id=? ORDER BY h.date DESC, h.start DESC""", (iid,))
        tag = i["place_tag"] or "~"
        i["place_options"] = db.rows(conn, """SELECT id, name, area, address FROM places WHERE active=1 AND type != 'restaurant'
                                             AND (tags LIKE ? OR name IN (SELECT place FROM history WHERE kind='activity' AND ref_id=?))
                                             ORDER BY name""", (f"%{tag}%", iid))
        i["folders"] = activities.overview(conn)["all_folders"]
        return i
    finally:
        conn.close()


INTEREST_FIELDS = {"name", "folder", "details", "preferred_days", "preferred_time", "duration_min", "per_week",
                   "place_tag", "weight", "category"}


@app.patch("/api/interests/{iid}")
def interest_patch(iid: int, payload: dict = Body(...)):
    vals = {k: (v if v != "" else None) for k, v in payload.items() if k in INTEREST_FIELDS}
    if not vals:
        raise HTTPException(400, "nothing to update")
    conn = C()
    try:
        conn.execute(f"UPDATE interests SET {', '.join(f'{k}=?' for k in vals)}, sample=0 WHERE id=?", (*vals.values(), iid))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/activities/{iid}/log")
def activity_log(iid: int, payload: dict = Body(default={})):
    conn = C()
    try:
        i = db.row(conn, "SELECT * FROM interests WHERE id=?", (iid,))
        if not i:
            raise HTTPException(404)
        d = payload.get("date") or date.today().isoformat()
        start = f"{d}T{payload['start']}" if payload.get("start") else None
        place = payload.get("place")
        area = (db.row(conn, "SELECT area FROM places WHERE name=?", (place,)) or {}).get("area") if place else None
        conn.execute("""INSERT INTO history(kind, ref_id, name, date, start, duration_min, place, area, notes)
                        VALUES ('activity',?,?,?,?,?,?,?,?)""",
                     (iid, i["name"], d, start, payload.get("duration_min"), place, area, payload.get("notes")))
        conn.execute("UPDATE interests SET sample=0 WHERE id=?", (iid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/discover")
def discover_list():
    conn = C()
    try:
        return discover.listing(conn)
    finally:
        conn.close()


@app.post("/api/discover/refresh")
def discover_refresh():
    conn = C()
    try:
        return discover.refresh(conn)
    finally:
        conn.close()


@app.post("/api/discover/{did}/hide")
def discover_hide(did: int):
    conn = C()
    try:
        conn.execute("UPDATE discover SET hidden=1 WHERE id=?", (did,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/discover/{did}/plan")
def discover_plan(did: int):
    conn = C()
    try:
        r = db.row(conn, "SELECT * FROM discover WHERE id=?", (did,))
        if not r:
            raise HTTPException(404)
        return {"proposal": A.create_proposal(conn, f"discover:{did}", f"Plan: {r['title']}", [discover.plan_action(r)], "planner")}
    finally:
        conn.close()


# ---------------------------------------------------------------- sample data

@app.get("/api/sample")
def sample_status():
    conn = C()
    try:
        return sample.status(conn)
    finally:
        conn.close()


@app.post("/api/sample/{op}")
def sample_op(op: str):
    if op not in ("load", "clear"):
        raise HTTPException(404)
    conn = C()
    try:
        return sample.load(conn) if op == "load" else sample.clear(conn)
    finally:
        conn.close()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
recipes.UPLOADS.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=recipes.UPLOADS), name="uploads")

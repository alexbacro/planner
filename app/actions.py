"""Actions = the only way data changes from natural language or the auto-planner.

Flow: text -> nlp.parse -> list[action] -> expand (conflict moves) -> proposal (pending) -> you approve -> apply.
Each action is a flat dict with a "type" and optional fields (see ACTION_FIELDS).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from . import db, fitness, food, scheduler
from .timeutil import at, fmt_day, fmt_time, iso, parse_date_str, parse_dt, parse_time_str

ACTION_TYPES = [
    "add_event",        # fixed or flexible block at a time
    "add_task",         # unscheduled task with duration/deadline; the planner slots it in
    "move_event", "delete_event", "complete_event", "unschedule_event",
    "add_alarm",        # hard wake-up alarm
    "add_interest",     # activity / cuisine / food you like, or category=dislike
    "add_place",        # restaurant, climbing gym, park...
    "add_recipe", "add_food",
    "log_food", "log_workout", "rate", "set_setting",
    "add_exercise",     # new exercise for the library (and a split's plan if split is given)
    "pause", "resume",  # "Doc Films is closed for winter break" -> hide it from suggestions until deadline / resume
    "been",             # "I've been to Medici": mark a restaurant/place as tried, no dated visit
]

ACTION_FIELDS = ["type", "title", "kind", "date", "start_time", "end_time", "duration_min", "hard", "priority",
                 "deadline", "area", "location", "target", "event_id", "category", "details", "preferred_days",
                 "preferred_time", "per_week", "place_tag", "rating", "calories", "protein_g", "servings", "meal",
                 "split", "feel", "key", "value", "tags", "staple", "rate_kind", "notes", "sets", "exercises"]

EDITABLE_SETTINGS = {"sleep_hours": float, "fall_asleep_min": int, "prep_min": int, "target_bedtime": str,
                     "latest_wake": str, "day_end": str, "home_area": str, "workout_interval_days": int,
                     "workout_duration_min": int, "workout_time": str, "gym": str, "body_weight_lb": float,
                     "protein_g_per_lb": float, "calorie_target": int, "cook_days_per_week": int,
                     "new_recipe_every_days": int, "staple_repeat_gap_days": int, "commute_downtown_min": int,
                     "alarm_device": str, "lametric_ip": str, "lametric_api_key": str, "lametric_widget_id": str,
                     "alarm_webhook_url": str, "llm_engine": str, "local_llm_model": str}


# ---------------- helpers ----------------

def _clean_area(a):
    if not a:
        return None
    a = str(a).strip().lower().replace(" ", "_").replace("-", "_")
    return {"the_loop": "loop", "hydepark": "hyde_park", "hp": "hyde_park"}.get(a, a)


def _when(a: dict, default_minutes=60):
    d = parse_date_str(a.get("date")) if a.get("date") else None
    st = parse_time_str(a.get("start_time"))
    if not (d and st):
        return None, None
    start = at(d, st)
    et = parse_time_str(a.get("end_time"))
    if et:
        end = at(d, et)
        if end <= start:
            end += timedelta(days=1)
    else:
        end = start + timedelta(minutes=int(a.get("duration_min") or default_minutes))
    return start, end


def find_event(conn, a: dict) -> dict | None:
    if a.get("event_id"):
        return db.row(conn, "SELECT * FROM events WHERE id=?", (int(a["event_id"]),))
    t = (a.get("target") or a.get("title") or "").strip()
    if not t:
        return None
    if t.isdigit():  # models sometimes put the id from EXISTING ITEMS in target ("7")
        hit = db.row(conn, "SELECT * FROM events WHERE id=?", (int(t),))
        if hit:
            return hit
    return db.row(conn, """SELECT * FROM events WHERE title LIKE ? AND status IN ('confirmed','proposed')
                           ORDER BY (start IS NULL), ABS(julianday(COALESCE(start, datetime('now','localtime'))) - julianday('now','localtime'))
                           LIMIT 1""", (f"%{t}%",))


def _find_named(conn, table, name):
    if not name:
        return None
    return (db.row(conn, f"SELECT * FROM {table} WHERE lower(name)=lower(?)", (name,))
            or db.row(conn, f"SELECT * FROM {table} WHERE name LIKE ? ORDER BY length(name) LIMIT 1", (f"%{name}%",)))


# ---------------- expand: add conflict-resolution moves ----------------

def expand(conn, actions: list[dict]) -> tuple[list[dict], list[str]]:
    out, warnings = [], []
    for a in actions:
        a = {k: v for k, v in a.items() if v not in (None, "", [])}
        if a.get("type") not in ACTION_TYPES:
            continue
        if a["type"] == "set_setting" and a.get("key") not in EDITABLE_SETTINGS:
            warnings.append(f"no setting called '{a.get('key')}'")
            continue
        out.append(a)
        if a["type"] in ("add_event", "move_event") and a.get("source") != "planner":
            start, end = _when(a)
            if start:
                ev = find_event(conn, a) if a["type"] == "move_event" else None
                moves, warns = scheduler.resolve_conflicts(conn, start, end, exclude_id=ev["id"] if ev else None)
                out.extend(moves)
                warnings.extend(warns)
    return out, warnings


# ---------------- describe (for the approval UI) ----------------

def describe(conn, a: dict) -> str:
    t = a.get("type")
    start, end = _when(a)
    when = f"{fmt_day(start.date())} {fmt_time(start)}–{fmt_time(end)}" if start else ""
    if t == "add_event":
        return f"Add  {a.get('title')}  ·  {when}" + ("  · fixed" if a.get("hard") else "")
    if t == "add_task":
        dl = parse_date_str(a.get("deadline")) if a.get("deadline") else None
        return f"Task  {a.get('title')}  ·  {a.get('duration_min') or 60}m" + (f"  · by {fmt_day(dl)}" if dl else "")
    if t in ("move_event", "delete_event", "complete_event", "unschedule_event"):
        ev = find_event(conn, a)
        name = ev["title"] if ev else (a.get("target") or a.get("title") or "?")
        verb = {"move_event": "Move", "delete_event": "Remove", "complete_event": "Done",
                "unschedule_event": "Unschedule (no room)"}[t]
        return f"{verb}  {name}" + (f"  →  {when}" if t == "move_event" and when else "")
    if t == "add_alarm":
        d = parse_date_str(a.get("date")) or date.today()
        return f"Alarm  {fmt_day(d)} {fmt_time(at(d, parse_time_str(a.get('start_time')) or '07:00'))}  ·  {a.get('title') or 'hard'}"
    if t == "add_interest":
        cat = a.get("category") or "activity"
        extra = " · ".join(x for x in [a.get("preferred_days"), a.get("preferred_time"), a.get("details")] if x)
        return f"{'Dislike' if cat == 'dislike' else 'Like'}  {a.get('title')}  ({cat})" + (f"  · {extra}" if extra else "")
    if t == "add_place":
        return f"Place  {a.get('title')}  · {food.area_label(_clean_area(a.get('area')))}  · {a.get('kind') or 'restaurant'}"
    if t == "add_recipe":
        return f"Recipe  {a.get('title')}" + ("  · staple" if a.get("staple") else "") + (f"  · {a.get('protein_g')}g protein" if a.get("protein_g") else "")
    if t == "add_food":
        return f"Food DB  {a.get('title')}  · {a.get('calories')} cal" + (f" · {a.get('protein_g')}g P" if a.get("protein_g") else "")
    if t == "log_food":
        return f"Log  {a.get('title')}" + (f"  · {a.get('calories')} cal" if a.get("calories") else "") + (f" · {a.get('protein_g')}g P" if a.get("protein_g") else "")
    if t == "log_workout":
        ex = fitness.parse_exercises(a.get("exercises"))
        return (f"Workout  {fitness.label(fitness.normalize_split(a.get('split')) or 'next')}  · {a.get('notes') or 'done'}"
                + (f"  · felt {a['feel']}/5" if a.get("feel") else "")
                + ("  · " + ", ".join(f"{x['sets']}× {x['name']}" if x["sets"] else x["name"] for x in ex) if ex else ""))
    if t == "add_exercise":
        sp = fitness.normalize_split(a.get("split"))
        return (f"Exercise  {a.get('title')}" + (f"  → {fitness.label(sp)} plan" if sp else "  → library")
                + (f"  · {a['sets']} sets" if a.get("sets") else "") + (f"  · {a['notes']}" if a.get("notes") else ""))
    if t == "rate":
        return f"Rate  {a.get('target') or a.get('title')}  ★{a.get('rating')}"
    if t == "set_setting":
        return f"Setting  {a.get('key')} = {a.get('value')}"
    if t == "been":
        return f"Been  {a.get('target') or a.get('title')}"
    if t in ("pause", "resume"):
        hits = paused_targets(conn, a)
        name = hits[0][1]["name"] if hits else (a.get("target") or a.get("title") or "?")
        if t == "resume":
            return f"Reopen  {name}"
        until = _until(a)
        return (f"Pause  {name}  · " + (f"until {fmt_day(date.fromisoformat(until))}" if until != db.FOREVER else "until you reopen it")
                + (f"  · {a.get('notes') or a.get('details')}" if (a.get("notes") or a.get("details")) else ""))
    return json.dumps(a)


# ---------------- apply ----------------

def apply(conn, a: dict) -> str:
    t = a["type"]
    if t == "add_event":
        start, end = _when(a)
        if not start:
            raise ValueError(f"'{a.get('title')}' needs a date and time")
        conn.execute("""INSERT INTO events(title, kind, start, end, duration_min, hard, priority, area, location, status,
                        source, ref_type, ref_id, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (a.get("title") or "Untitled", a.get("kind") or "event", iso(start), iso(end),
                      int((end - start).total_seconds() // 60), 1 if a.get("hard") else 0, int(a.get("priority") or 2),
                      _clean_area(a.get("area")), a.get("location"), "confirmed", a.get("source") or "user",
                      a.get("ref_type"), a.get("ref_id"), a.get("notes")))
        return "added"
    if t == "add_task":
        dl = parse_date_str(a.get("deadline")) if a.get("deadline") else None
        total = int(a.get("duration_min") or 60)
        n = 1 if total <= 150 else -(-total // 120)          # long tasks -> sessions of <= 2h
        for k in range(n):
            title = a.get("title") if n == 1 else f"{a.get('title')} ({k + 1}/{n})"
            conn.execute("""INSERT INTO events(title, kind, duration_min, hard, priority, deadline, area, notes)
                            VALUES (?,?,?,?,?,?,?,?)""",
                         (title, "task", round(total / n), 0, int(a.get("priority") or 2),
                          dl.isoformat() if dl else None, _clean_area(a.get("area")), a.get("notes")))
        return "task added" if n == 1 else f"split into {n} sessions"
    if t in ("move_event", "delete_event", "complete_event", "unschedule_event"):
        ev = find_event(conn, a)
        if not ev:
            raise ValueError(f"couldn't find '{a.get('target') or a.get('title')}'")
        if t == "move_event":
            start, end = _when(a, ev["duration_min"] or 60)
            if not start:
                raise ValueError("move needs date + time")
            conn.execute("UPDATE events SET start=?, end=?, duration_min=? WHERE id=?",
                         (iso(start), iso(end), int((end - start).total_seconds() // 60), ev["id"]))
        elif t == "delete_event":
            conn.execute("UPDATE events SET status='skipped' WHERE id=?", (ev["id"],))
        elif t == "complete_event":
            conn.execute("UPDATE events SET status='done' WHERE id=?", (ev["id"],))
            if ev["kind"] == "workout":
                fitness.log(conn, ev["notes"] or ev["title"], parse_dt(ev["start"]).date() if ev["start"] else None)
        else:
            conn.execute("UPDATE events SET start=NULL, end=NULL WHERE id=?", (ev["id"],))
        return "ok"
    if t == "add_alarm":
        d = parse_date_str(a.get("date")) or date.today()
        tm = parse_time_str(a.get("start_time"))
        if not tm:
            raise ValueError("alarm needs a time")
        if at(d, tm) < datetime.now() and not a.get("date"):
            d += timedelta(days=1)
        conn.execute("INSERT INTO alarms(date, time, label, hard) VALUES (?,?,?,1)", (d.isoformat(), tm, a.get("title")))
        return "alarm set"
    if t == "add_interest":
        cat = a.get("category") or "activity"
        existing = db.row(conn, "SELECT * FROM interests WHERE lower(name)=lower(?) AND category=?", (a.get("title"), cat))
        vals = (a.get("details"), a.get("preferred_days"), a.get("preferred_time"), a.get("duration_min"),
                a.get("per_week"), a.get("place_tag"))
        if existing:
            conn.execute("""UPDATE interests SET details=COALESCE(?,details), preferred_days=COALESCE(?,preferred_days),
                            preferred_time=COALESCE(?,preferred_time), duration_min=COALESCE(?,duration_min),
                            per_week=COALESCE(?,per_week), place_tag=COALESCE(?,place_tag), active=1, sample=0 WHERE id=?""",
                         (*vals, existing["id"]))
            return "updated"
        name = a.get("title")
        tag = a.get("place_tag") or (_guess_tag(conn, name) if cat == "activity" else None)
        from .activities import auto_folder
        conn.execute("""INSERT INTO interests(name, category, details, preferred_days, preferred_time, duration_min, per_week,
                        place_tag, folder) VALUES (?,?,?,?,?,?,?,?,?)""",
                     (name, cat, a.get("details"), a.get("preferred_days"), a.get("preferred_time"),
                      int(a.get("duration_min") or 120), float(a.get("per_week") or 1), tag,
                      auto_folder(name, tag) if cat == "activity" else None))
        return "saved"
    if t == "add_place":
        dup = db.row(conn, "SELECT id FROM places WHERE active=1 AND lower(name)=lower(?) AND type=?",
                     (a.get("title"), a.get("kind") or "restaurant"))
        if dup:  # said it twice: fill in what's new instead of making a second copy
            conn.execute("""UPDATE places SET area=COALESCE(?,area), cuisine=COALESCE(cuisine,?), address=COALESCE(?,address),
                            tags=COALESCE(tags,?), notes=COALESCE(notes,?) WHERE id=?""",
                         (_clean_area(a.get("area")), a.get("category"), a.get("location"), a.get("tags"), a.get("notes"), dup["id"]))
            return "updated"
        conn.execute("INSERT INTO places(name, type, area, cuisine, price, address, tags, notes) VALUES (?,?,?,?,?,?,?,?)",
                     (a.get("title"), a.get("kind") or "restaurant", _clean_area(a.get("area")) or "hyde_park",
                      a.get("category"), None, a.get("location"), a.get("tags"), a.get("notes")))
        return "saved"
    if t == "add_recipe":
        r = _find_named(conn, "recipes", a.get("title"))
        if r:
            conn.execute("UPDATE recipes SET staple=COALESCE(?,staple), protein_g=COALESCE(?,protein_g), calories=COALESCE(?,calories) WHERE id=?",
                         (1 if a.get("staple") else None, a.get("protein_g"), a.get("calories"), r["id"]))
            return "updated"
        conn.execute("INSERT INTO recipes(name, staple, calories, protein_g, time_min, tags, notes) VALUES (?,?,?,?,?,?,?)",
                     (a.get("title"), 1 if a.get("staple") else 0, a.get("calories"), a.get("protein_g"),
                      a.get("duration_min") or 30, a.get("tags"), a.get("notes")))
        return "saved"
    if t == "add_food":
        conn.execute("INSERT INTO foods(name, brand, serving, calories, protein_g, frozen, approx) VALUES (?,?,?,?,?,?,0)",
                     (a.get("title"), a.get("details") or "Trader Joe's", a.get("notes"), a.get("calories"),
                      a.get("protein_g"), 1 if "frozen" in (a.get("tags") or "") else 0))
        return "saved"
    if t == "log_food":
        return log_food(conn, a)
    if t == "log_workout":
        d = parse_date_str(a.get("date")) or date.today()
        st = "skipped" if (a.get("notes") or "").lower().startswith("skip") else "done"
        known = db.settings(conn)["workout_split"]
        split = a.get("split") if a.get("split") in known else fitness.normalize_split(a.get("split"))
        detail = a.get("detail")              # from the Fitness page: the exact list you checked off
        if detail is None and a.get("exercises"):  # from the ask bar: the plan plus what you mentioned
            sp = split or fitness.status(conn, d)["next_split"]
            detail, split = fitness.merge_detail(fitness.plan_for(db.settings(conn), sp), fitness.parse_exercises(a["exercises"])), sp
        notes = a.get("notes") if st == "done" else (a.get("notes") or "skipped")
        res = fitness.log(conn, split, d, st, a.get("feel"), notes, detail)
        for x in (detail or []):
            if isinstance(x, dict) and x.get("keep") and fitness.clean_ex(x):
                fitness.add_to_plan(conn, res["split"], fitness.clean_ex(x))
        return "logged"
    if t == "add_exercise":
        ex = fitness.clean_ex({"name": a.get("title"), "sets": a.get("sets"), "note": a.get("notes"), "muscle": a.get("category")})
        if not ex:
            raise ValueError("exercise needs a name")
        sp = fitness.normalize_split(a.get("split")) or (a.get("split") if a.get("split") in db.settings(conn)["workout_split"] else None)
        fitness.remember_exercises(conn, sp, [ex], use=False)
        if sp:
            fitness.add_to_plan(conn, sp, ex)
        return "added"
    if t == "rate":
        return rate(conn, a)
    if t == "set_setting":
        k = a.get("key")
        if k not in EDITABLE_SETTINGS:
            raise ValueError(f"unknown setting {k}")
        db.set_setting(conn, k, EDITABLE_SETTINGS[k](a.get("value")))
        return "updated"
    if t == "been":
        name = a.get("target") or a.get("title")
        p = _find_named(conn, "places", name)
        if not p:
            conn.execute("INSERT INTO places(name, type, area, been) VALUES (?,?,?,1)",
                         (name, a.get("kind") or "restaurant", _clean_area(a.get("area")) or db.get_setting(conn, "home_area")))
            return "added as been"
        conn.execute("UPDATE places SET been=1 WHERE id=?", (p["id"],))
        return "marked been"
    if t in ("pause", "resume"):
        hits = paused_targets(conn, a)
        if not hits:
            raise ValueError(f"couldn't find '{a.get('target') or a.get('title')}'")
        until, note = (_until(a), a.get("notes") or a.get("details")) if t == "pause" else (None, None)
        cleared = 0
        for table, r in hits:
            conn.execute(f"UPDATE {table} SET paused_until=?, pause_note=? WHERE id=?", (until, note, r["id"]))
            if t == "pause":  # blocks the planner already put on the calendar while it's closed
                ref = "interest" if table == "interests" else "place"
                cleared += conn.execute(f"""UPDATE events SET status='skipped' WHERE ref_type=? AND ref_id=? AND source='planner'
                    AND hard=0 AND status IN ('confirmed','proposed') AND start >= datetime('now','localtime')
                    AND substr(start,1,10) < ?""", (ref, r["id"], until)).rowcount
        if cleared:
            return f"paused, removed {cleared} planned block" + ("s" if cleared > 1 else "")
        return ("paused" if t == "pause" else "reopened") + (f" ({len(hits)} items)" if len(hits) > 1 else "")
    raise ValueError(f"unknown action {t}")


def _until(a: dict) -> str:
    """Reopening date (ISO) for a pause; db.FOREVER when none was given."""
    d = parse_date_str(a.get("deadline") or a.get("date")) if (a.get("deadline") or a.get("date")) else None
    return d.isoformat() if d else db.FOREVER


def paused_targets(conn, a: dict) -> list[tuple[str, dict]]:
    """Every activity and place with this name (Doc Films is both): exact match first, else the closest LIKE match."""
    name = (a.get("target") or a.get("title") or "").strip()
    if not name:
        return []
    out = []
    for table, extra in (("interests", "AND category='activity'"), ("places", "")):
        exact = db.rows(conn, f"SELECT * FROM {table} WHERE active=1 {extra} AND lower(name)=lower(?)", (name,))
        out += [(table, r) for r in exact]
    if not out:
        for table, extra in (("interests", "AND category='activity'"), ("places", "")):
            r = db.row(conn, f"SELECT * FROM {table} WHERE active=1 {extra} AND name LIKE ? ORDER BY length(name) LIMIT 1",
                       (f"%{name}%",))
            if r:
                out.append((table, r))
    return out


def _guess_tag(conn, name: str | None) -> str | None:
    if not name:
        return None
    n = name.lower()
    for tag in ("climbing", "bouldering", "running", "museum", "park", "jazz", "comedy", "movies", "bowling", "pool",
                "swim", "bike", "chess", "concert", "arcade", "beach", "coffee", "bar"):
        if tag in n or (tag == "climbing" and "climb" in n) or (tag == "bike" and "cycl" in n):
            return "climbing" if tag == "bouldering" else tag
    return None


def log_food(conn, a: dict) -> str:
    d = parse_date_str(a.get("date")) or date.today()
    servings = float(a.get("servings") or 1)
    name = a.get("title") or "food"
    cal, prot, fid, rid = a.get("calories"), a.get("protein_g"), None, None
    f = _find_named(conn, "foods", name)
    r = None if f else _find_named(conn, "recipes", name)
    if f:
        fid, name = f["id"], f["name"]
        cal = cal if cal is not None else (f["calories"] or 0) * servings
        prot = prot if prot is not None else (f["protein_g"] or 0) * servings
    elif r:
        rid, name = r["id"], r["name"]
        cal = cal if cal is not None else (r["calories"] or 0) * servings
        prot = prot if prot is not None else (r["protein_g"] or 0) * servings
        conn.execute("INSERT INTO history(kind, ref_id, name, date) VALUES ('recipe',?,?,?)", (rid, name, d.isoformat()))
    conn.execute("INSERT INTO food_log(date, meal, name, food_id, recipe_id, servings, calories, protein_g) VALUES (?,?,?,?,?,?,?,?)",
                 (d.isoformat(), a.get("meal"), name, fid, rid, servings,
                  int(round(float(cal))) if cal is not None else None, int(round(float(prot))) if prot is not None else None))
    return "logged"


def rate(conn, a: dict) -> str:
    """Rate a restaurant / recipe / activity. Creates a history row (counts as having done it)."""
    name = a.get("target") or a.get("title")
    kind = a.get("rate_kind")
    d = parse_date_str(a.get("date")) or date.today()
    hit = None
    order = [kind] if kind else ["restaurant", "recipe", "activity"]
    for k in order:
        table = {"restaurant": "places", "recipe": "recipes", "activity": "interests"}.get(k)
        if table and (hit := _find_named(conn, table, name)):
            kind = k
            break
    if not hit:
        kind = kind or "restaurant"
        if kind == "restaurant":
            conn.execute("INSERT INTO places(name, type, area) VALUES (?, 'restaurant', ?)",
                         (name, _clean_area(a.get("area")) or db.get_setting(conn, "home_area")))
            hit = db.row(conn, "SELECT * FROM places WHERE id=last_insert_rowid()")
        elif kind == "recipe":
            conn.execute("INSERT INTO recipes(name) VALUES (?)", (name,))
            hit = db.row(conn, "SELECT * FROM recipes WHERE id=last_insert_rowid()")
        else:
            conn.execute("INSERT INTO interests(name, category) VALUES (?, 'activity')", (name,))
            hit = db.row(conn, "SELECT * FROM interests WHERE id=last_insert_rowid()")
    # Update today's history row if one exists (e.g. logged meal), else add.
    ex = db.row(conn, "SELECT id FROM history WHERE kind=? AND ref_id=? AND date=? AND rating IS NULL", (kind, hit["id"], d.isoformat()))
    if ex:
        conn.execute("UPDATE history SET rating=?, notes=? WHERE id=?", (int(a.get("rating") or 3), a.get("notes"), ex["id"]))
    else:
        conn.execute("INSERT INTO history(kind, ref_id, name, date, rating, notes) VALUES (?,?,?,?,?,?)",
                     (kind, hit["id"], hit["name"], d.isoformat(), int(a.get("rating") or 3), a.get("notes")))
    if kind == "restaurant":  # keep the Beli tier in sync; land mid-tier until you compare it
        from . import rank
        tier = rank.tier_for_rating(a.get("rating"))
        if hit.get("tier") != tier:
            rank.place(conn, hit["id"], tier, len(rank.ordered(conn, tier, hit["id"])) // 2)
        conn.execute("UPDATE places SET sample_rank=0, been=1 WHERE id=?", (hit["id"],))
    return f"rated {kind}"


# ---------------- proposals ----------------

def create_proposal(conn, text: str, reply: str, actions: list[dict], engine: str, expand_conflicts=True) -> dict:
    warnings = []
    if expand_conflicts:
        actions, warnings = expand(conn, actions)
    items = [{**a, "summary": describe(conn, a)} for a in actions]
    if warnings:
        reply = (reply + "  ⚠ " + "; ".join(warnings)).strip()
    cur = conn.execute("INSERT INTO proposals(text, reply, actions, engine) VALUES (?,?,?,?)",
                       (text, reply, json.dumps(items), engine))
    conn.commit()
    return get_proposal(conn, cur.lastrowid)


def get_proposal(conn, pid: int) -> dict | None:
    p = db.row(conn, "SELECT * FROM proposals WHERE id=?", (pid,))
    if p:
        p["actions"] = json.loads(p["actions"])
    return p


def approve(conn, pid: int, keep: list[int] | None = None) -> dict:
    """Apply a proposal. `keep` = indexes of actions to apply (default all)."""
    p = get_proposal(conn, pid)
    if not p or p["status"] != "pending":
        raise ValueError("proposal not pending")
    results = []
    for i, a in enumerate(p["actions"]):
        if keep is not None and i not in keep:
            results.append({"i": i, "skipped": True})
            continue
        try:
            res = apply(conn, a)
            # Conflicts may have appeared since the proposal was made: move flexible items out of the way now.
            if a["type"] in ("add_event", "move_event") and a.get("source") != "planner":
                res += _settle(conn, a)
            results.append({"i": i, "ok": True, "result": res})
        except Exception as e:  # noqa: BLE001 — report per-action errors to the UI
            results.append({"i": i, "ok": False, "error": str(e)})
    conn.execute("UPDATE proposals SET status='applied' WHERE id=?", (pid,))
    conn.commit()
    return {"id": pid, "results": results}


def _settle(conn, a: dict) -> str:
    start, end = _when(a)
    if not start:
        return ""
    ev = db.row(conn, "SELECT id FROM events WHERE start=? AND title=? ORDER BY id DESC LIMIT 1", (iso(start), a.get("title")))
    if a["type"] == "move_event":
        ev = find_event(conn, a)
    moves, warns = scheduler.resolve_conflicts(conn, start, end, exclude_id=ev["id"] if ev else None)
    notes = []
    for m in moves:
        apply(conn, m)
        notes.append(f"moved {m['title']}" if m["type"] == "move_event" else f"unscheduled {m['title']}")
    notes += warns
    return ("; " + "; ".join(notes)) if notes else ""


def discard(conn, pid: int) -> None:
    conn.execute("UPDATE proposals SET status='discarded' WHERE id=? AND status='pending'", (pid,))
    conn.commit()

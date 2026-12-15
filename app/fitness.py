"""Workout rotation (chest -> back -> legs -> shoulders/arms), every N days, adapting to feedback.

The rotation is a queue: the split you trained least recently is next (ties keep the plan order), so doing
back instead of chest just moves back to the end and chest stays up next. Each logged session keeps what you
actually did (`workouts.detail`); new exercises go into the `exercises` library for autofill and the LLM.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import db

LABELS = {"chest": "Chest", "back": "Back", "legs": "Legs", "shoulders_arms": "Sharms"}


def label(split: str) -> str:
    return LABELS.get(split, split.replace("_", " ").title())


def normalize_split(text: str | None) -> str | None:
    if not text:
        return None
    t = text.lower()
    if "sharm" in t or "shoulder" in t or "arm" in t or "bi" in t.split() or "tri" in t.split():
        return "shoulders_arms"
    for k in ("chest", "back", "legs"):
        if k in t or (k == "legs" and "leg" in t):
            return k
    return None


def queue(conn, split: list[str]) -> list[str]:
    """Splits ordered by when you last did them (never/oldest first; ties keep plan order)."""
    last = {r["split"]: r["d"] for r in db.rows(conn, "SELECT split, MAX(date) d FROM workouts WHERE status='done' GROUP BY split")}
    return sorted(split, key=lambda sp: (last.get(sp) or "", split.index(sp)))


def status(conn, today: date | None = None) -> dict:
    today = today or date.today()
    s = db.settings(conn)
    split = s["workout_split"]
    interval = int(s["workout_interval_days"])
    last = db.row(conn, "SELECT * FROM workouts WHERE status='done' ORDER BY date DESC, id DESC LIMIT 1")
    q = queue(conn, split)
    nxt = q[0]
    due = date.fromisoformat(last["date"]) + timedelta(days=interval) if last else today
    done_today = db.row(conn, "SELECT * FROM workouts WHERE date=? AND status='done' ORDER BY id DESC", (today.isoformat(),))
    recent = db.rows(conn, "SELECT * FROM workouts WHERE date >= ? ORDER BY date DESC",
                     ((today - timedelta(days=28)).isoformat(),))
    return {
        "next_split": nxt, "next_label": label(nxt), "due": due.isoformat(), "queue": q,
        "plan": plan_for(s, nxt), "duration_min": duration_for(s, nxt),
        "due_today": due <= today and not done_today, "done_today": bool(done_today),
        "done_today_split": done_today["split"] if done_today else None,
        "interval_days": interval, "recent": recent,
        "per_week": round(7 / interval, 1), "suggestion": adapt_suggestion(conn, interval, recent),
    }


def plan_for(s: dict, split: str) -> list[dict]:
    return [{"sets": x[0], "name": x[1], "note": x[2]} for x in (s.get("workout_plan") or {}).get(split, [])]


def duration_for(s: dict, split: str) -> int:
    return int(s["workout_duration_min"]) + int((s.get("workout_extra_min") or {}).get(split, 0))


def adapt_suggestion(conn, interval: int, recent: list[dict]) -> dict | None:
    """Look at the last few sessions' 'feel' (1-5) and skips; suggest a frequency change (you approve it)."""
    rated = [w["feel"] for w in recent if w.get("feel")][:3]
    skips = sum(1 for w in recent[:4] if w["status"] == "skipped")
    if len(rated) >= 3 and sum(rated) / len(rated) <= 2.2:
        return {"text": f"Last 3 sessions felt rough. Move to every {interval + 1} days?",
                "action": {"type": "set_setting", "key": "workout_interval_days", "value": str(interval + 1)}}
    if skips >= 2:
        return {"text": f"Skipped {skips} of the last 4. Try every {interval + 1} days so it sticks?",
                "action": {"type": "set_setting", "key": "workout_interval_days", "value": str(interval + 1)}}
    if len(rated) >= 3 and min(rated) >= 4 and interval > 1:
        return {"text": f"Feeling strong. Try every {interval - 1} day{'s' if interval - 1 > 1 else ''}?",
                "action": {"type": "set_setting", "key": "workout_interval_days", "value": str(interval - 1)}}
    return None


# ---------------------------------------------------------------- exercises

def clean_ex(x: dict) -> dict | None:
    name = re.sub(r"\s+", " ", str(x.get("name") or "")).strip()
    if not name:
        return None
    try:
        sets = max(0, min(20, int(x.get("sets") or 0)))
    except (TypeError, ValueError):
        sets = 0
    out = {"name": name[:60], "sets": sets, "note": str(x.get("note") or "").strip()[:120]}
    if x.get("muscle"):
        out["muscle"] = str(x["muscle"])[:20]
    return out


def parse_exercises(text: str | None) -> list[dict]:
    """'3x cable fly (slow); 2 sets of dips - bodyweight' -> [{name, sets, note}] (used by the ask bar)."""
    out = []
    for part in re.split(r"[;\n]+|,\s*(?=\d)", text or ""):
        part = part.strip(" ,.")
        if not part:
            continue
        sets, note = 0, ""
        m = re.match(r"^(\d{1,2})\s*(?:x|×|sets?(?:\s+of)?)\s+(.+)$", part, re.I)
        if m:
            sets, part = int(m.group(1)), m.group(2)
        else:
            m = re.match(r"^(.+?)\s*(?:x|×)\s*(\d{1,2})(?:\s+sets?)?$", part, re.I) or re.match(r"^(.+?)\s+(\d{1,2})\s+sets?$", part, re.I)
            if m:
                part, sets = m.group(1), int(m.group(2))
        m = re.match(r"^(.+?)\s*(?:\((.+)\)|\s[-–:]\s(.+))$", part)
        if m:
            part, note = m.group(1), (m.group(2) or m.group(3) or "")
        ex = clean_ex({"name": part[:1].upper() + part[1:], "sets": sets, "note": note})
        if ex:
            out.append(ex)
    return out


def merge_detail(plan: list[dict], extra: list[dict]) -> list[dict]:
    """The plan, with same-name exercises overridden and new ones appended."""
    out = [dict(x) for x in plan]
    for x in extra:
        hit = next((o for o in out if o["name"].lower() == x["name"].lower()), None)
        if hit:
            hit["sets"] = x["sets"] or hit["sets"]
            hit["note"] = x["note"] or hit["note"]
        else:
            out.append(dict(x))
    return out


def remember_exercises(conn, split: str | None, items: list[dict], use: bool = True) -> None:
    for x in items:
        conn.execute("""INSERT INTO exercises(name, split, muscle, note, sets, uses) VALUES (?,?,?,?,?,?)
                        ON CONFLICT(name) DO UPDATE SET uses = uses + excluded.uses,
                          note = COALESCE(NULLIF(exercises.note,''), excluded.note),
                          muscle = COALESCE(excluded.muscle, exercises.muscle),
                          split = COALESCE(exercises.split, excluded.split)""",
                     (x["name"], split, x.get("muscle"), x.get("note") or "", x.get("sets") or None, 1 if use else 0))


def library(conn) -> list[dict]:
    return db.rows(conn, "SELECT name, split, muscle, note, sets, uses FROM exercises ORDER BY uses DESC, name")


def seed_library(conn) -> None:
    """Everything in the plan is in the library (fills only; never overwrites)."""
    s = db.settings(conn)
    for sp in s["workout_split"]:
        remember_exercises(conn, sp, [c for c in (clean_ex(x) for x in plan_for(s, sp)) if c], use=False)


def add_to_plan(conn, split: str, ex: dict) -> None:
    s = db.settings(conn)
    plan = s.get("workout_plan") or {}
    rows = plan.get(split, [])
    for r in rows:
        if r[1].lower() == ex["name"].lower():
            r[0], r[2] = ex["sets"] or r[0], ex["note"] or r[2]
            break
    else:
        rows.append([ex["sets"] or 3, ex["name"], ex["note"] or ""])
    plan[split] = rows
    db.set_setting(conn, "workout_plan", plan)


def detail_of(s: dict, w: dict) -> tuple[list[dict], bool]:
    """(exercises, logged?) — what was logged, or the plan for that split if nothing was."""
    if w.get("detail"):
        try:
            return json.loads(w["detail"]), True
        except ValueError:
            pass
    return plan_for(s, w["split"]), False


# ---------------------------------------------------------------- logging

def log(conn, split: str | None, day: date | None = None, status_: str = "done", feel=None, notes=None,
        detail: list[dict] | None = None) -> dict:
    day = day or date.today()
    known = db.settings(conn)["workout_split"]
    split = (split if split in known else None) or normalize_split(split) or status(conn, day)["next_split"]
    clean = [c for c in (clean_ex(x) for x in (detail or [])) if c] if status_ == "done" else []
    conn.execute("INSERT INTO workouts(date, split, status, feel, notes, detail) VALUES (?,?,?,?,?,?)",
                 (day.isoformat(), split, status_, feel, notes, json.dumps(clean) if clean else None))
    if clean:
        remember_exercises(conn, split, clean)
    # The planned block that day follows what you actually did (title + status).
    for e in db.rows(conn, "SELECT id, notes FROM events WHERE kind='workout' AND substr(start,1,10)=? AND status IN ('confirmed','proposed')",
                     (day.isoformat(),)):
        if status_ == "done" and normalize_split(e["notes"]) != split:
            conn.execute("UPDATE events SET status=?, title=?, notes=? WHERE id=?", (status_, f"{label(split)} day", split, e["id"]))
        else:
            conn.execute("UPDATE events SET status=? WHERE id=?", (status_, e["id"]))
    return {"split": split, "status": status_}


def unlog(conn, workout_id: int) -> None:
    """Delete a logged session; if that day has no sessions left, its planned block is open again."""
    w = db.row(conn, "SELECT * FROM workouts WHERE id=?", (workout_id,))
    if not w:
        return
    conn.execute("DELETE FROM workouts WHERE id=?", (workout_id,))
    if not db.row(conn, "SELECT id FROM workouts WHERE date=?", (w["date"],)):
        nxt = queue(conn, db.settings(conn)["workout_split"])[0]
        for e in db.rows(conn, "SELECT id, title FROM events WHERE kind='workout' AND substr(start,1,10)=? AND status IN ('done','skipped')",
                         (w["date"],)):
            # "Back day" blocks go back to showing whatever is next; custom titles stay as they are.
            generic = re.fullmatch(r"\w+ day", e["title"] or "") and normalize_split(e["title"])
            conn.execute("UPDATE events SET status='confirmed', title=?, notes=? WHERE id=?",
                         (f"{label(nxt)} day" if generic else e["title"], nxt if generic else None, e["id"]))


def repair_done_blocks(conn) -> int:
    """Workout blocks marked done with no session logged that day (left by an older delete bug) are reopened."""
    return conn.execute("""UPDATE events SET status='confirmed' WHERE kind='workout' AND status='done'
                           AND substr(start,1,10) NOT IN (SELECT date FROM workouts)""").rowcount

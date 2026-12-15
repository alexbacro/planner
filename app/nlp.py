"""Natural language -> actions.

Engines, tried in order for llm_engine="auto":
  1. local  — your oMLX server (OpenAI-compatible, http://127.0.0.1:8000/v1), Qwen 3.6 35B-A3B by default
  2. claude — Anthropic API, if credentials are configured (ANTHROPIC_API_KEY or `ant auth login`)
  3. rules  — regex fallback that handles the common phrasings offline
The output is always a *proposal*; nothing is applied until you approve it in the UI.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from . import actions as A
from . import db, fitness
from .timeutil import WEEKDAYS, iso, now, parse_date_str, parse_time_str

# ---------------------------------------------------------------- schema + prompt

_nullable = lambda t: {"type": [t, "null"]}  # noqa: E731
ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": A.ACTION_TYPES},
        "title": _nullable("string"), "kind": _nullable("string"), "date": _nullable("string"),
        "start_time": _nullable("string"), "end_time": _nullable("string"), "duration_min": _nullable("integer"),
        "hard": _nullable("boolean"), "priority": _nullable("integer"), "deadline": _nullable("string"),
        "area": _nullable("string"), "location": _nullable("string"), "target": _nullable("string"),
        "event_id": _nullable("integer"), "category": _nullable("string"), "details": _nullable("string"),
        "preferred_days": _nullable("string"), "preferred_time": _nullable("string"), "per_week": _nullable("number"),
        "place_tag": _nullable("string"), "rating": _nullable("integer"), "calories": _nullable("integer"),
        "protein_g": _nullable("integer"), "servings": _nullable("number"), "meal": _nullable("string"),
        "split": _nullable("string"), "feel": _nullable("integer"), "key": _nullable("string"),
        "value": _nullable("string"), "tags": _nullable("string"), "staple": _nullable("boolean"),
        "rate_kind": _nullable("string"), "notes": _nullable("string"),
        "sets": _nullable("integer"), "exercises": _nullable("string"),
    },
    "required": A.ACTION_FIELDS,
    "additionalProperties": False,
}
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}, "actions": {"type": "array", "items": ACTION_SCHEMA}},
    "required": ["reply", "actions"],
    "additionalProperties": False,
}

SYSTEM = """You turn a student's casual notes into structured planner actions. They live in Hyde Park, Chicago (home_area "hyde_park"); other areas: downtown, loop, west_loop, south_loop, chinatown, pilsen, wicker_park, logan_square, lincoln_park, river_north, fulton_market, bronzeville, kenwood.

Return JSON {"reply": short friendly confirmation (max 1 sentence), "actions": [...]}. Every action object has ALL fields; use null for anything not stated. Dates are YYYY-MM-DD (resolve "tomorrow", "friday" etc. from TODAY), times HH:MM 24h.

Action types:
- add_event: something at a specific time. hard=true for fixed commitments (class, interview, flight, appointment, work shift); hard=false for things that could move. kind: event|workout|meal|activity. Include area when a place is mentioned. If no end time or duration is given, pick a sensible duration_min.
- add_task: something to get done without a stated clock time — errands, homework, groceries, chores — even if a day is mentioned (then deadline = that day). Never invent a start_time ("finish essay, ~3h, due thursday"): title, duration_min, deadline, priority 1-3.
- move_event / delete_event / complete_event: refer to an existing item via event_id (the number from EXISTING ITEMS) or target = its title text. move_event needs the new date + start_time.
- add_alarm: an explicit hard wake-up ("wake me at 6:30 friday"): date, start_time, title=reason.
- add_interest: things they like. category: activity|cuisine|food|dislike. For activities capture preferred_days (e.g. "sat,sun", "weekend", "tue,thu"), preferred_time (morning|afternoon|evening), duration_min, per_week, place_tag (one word that would tag matching places, e.g. "climbing"), details (put where they usually go here, e.g. "First Ascent, Loop", plus any other preferences).
- add_place: a specific restaurant/gym/spot: title, kind (restaurant|climbing|park|bar|cafe|...), area, category=cuisine, location=address, tags.
- add_recipe: a meal they cook. staple=true if it's a go-to. protein_g / calories per serving if known or estimable.
- add_food: a packaged food for the calorie database (title, calories, protein_g per serving, notes=serving size, tags "frozen" if frozen).
- log_food: something eaten. Estimate calories and protein_g if they don't say (rough is fine). meal: breakfast|lunch|dinner|snack.
- log_workout: split one of chest|back|legs|shoulders_arms ("sharms" = shoulders_arms); feel 1-5 if they say how it felt; notes "skipped" if they skipped. If they mention specific exercises or set counts, put them in exercises as "3x Cable fly (note); 2x Dips" using KNOWN EXERCISES names when they match. The rest of that split's plan is assumed done.
- add_exercise: a new exercise to remember or add to a split's plan ("add cable flys to chest day, 3 sets, slow negatives"): title, split (null if just remembering it), sets, notes, category = main muscle if obvious (Chest|Back|Shoulders|Biceps|Triceps|Quads|Hamstrings|Calves).
- rate: rating 1-5 for a restaurant/recipe/activity they did (target = its name, rate_kind restaurant|recipe|activity).
- pause: an activity or place is temporarily closed/unavailable ("Doc Films is closed for winter break", "the pool is closed until Jan 10"): title = its name as in KNOWN INTERESTS / KNOWN PLACES, notes = the reason in a few words, deadline = the reopening date ONLY if they say one (otherwise null). It hides it from suggestions; it is not a setting.
- been: they've been to / tried a restaurant or place before, with no specific visit to log ("I've been to Medici", "been to Jets Pizza before"): title. Use rate instead if they give a rating, log_food if they ate there today.
- resume: it's open again ("Doc Films is back"): title.
- set_setting: ONLY these keys, never invent one: [sleep_hours, prep_min, workout_interval_days, workout_time, workout_duration_min, gym, body_weight_lb, calorie_target, cook_days_per_week, new_recipe_every_days, home_area, day_end, target_bedtime]; value as a string.

"title" is the short plain name of the thing ("bouldering", "mushrooms", "Thai", "Chicken rice bowl") and is never null for add_*, log_food, rate.
One message can produce several actions. If nothing actionable, return an empty actions list and a short reply. Don't invent events they didn't mention."""


def context(conn) -> str:
    n = now()
    up = db.rows(conn, """SELECT id, title, kind, start, end, hard FROM events WHERE status IN ('confirmed','proposed')
                          AND (start IS NULL OR (start >= ? AND start < ?)) ORDER BY start LIMIT 40""",
                 (iso(n - timedelta(hours=6)), iso(n + timedelta(days=10))))
    interests = [r["name"] for r in db.rows(conn, "SELECT name FROM interests WHERE active=1")]
    recipes = [r["name"] for r in db.rows(conn, "SELECT name FROM recipes WHERE active=1 LIMIT 40")]
    lines = [f"TODAY: {n:%A %Y-%m-%d}, now {n:%H:%M}.",
             "Next 7 days: " + ", ".join(f"{(n.date() + timedelta(days=i)):%a=%Y-%m-%d}" for i in range(1, 8)),
             "EXISTING ITEMS (id | title | start-end | fixed):"]
    lines += [f"{e['id']} | {e['title']} | {e['start'] or 'unscheduled'}-{(e['end'] or '')[11:]} | {'yes' if e['hard'] else 'no'}"
              for e in up] or ["(none)"]
    lines.append("KNOWN INTERESTS: " + (", ".join(interests) or "(none)"))
    places = [r["name"] for r in db.rows(conn, "SELECT name FROM places WHERE active=1 ORDER BY type != 'restaurant' DESC, name LIMIT 80")]
    lines.append("KNOWN PLACES: " + (", ".join(places) or "(none)"))
    paused = db.rows(conn, "SELECT name, paused_until FROM interests WHERE paused_until > date('now','localtime') UNION "
                           "SELECT name, paused_until FROM places WHERE paused_until > date('now','localtime')")
    if paused:
        lines.append("PAUSED NOW: " + ", ".join(f"{r['name']} (until {'reopened' if r['paused_until'] == db.FOREVER else r['paused_until']})" for r in paused))
    lines.append("KNOWN RECIPES: " + (", ".join(recipes) or "(none)"))
    exs = db.rows(conn, "SELECT name, split FROM exercises ORDER BY uses DESC, name LIMIT 60")
    lines.append("KNOWN EXERCISES: " + (", ".join(f"{e['name']} ({e['split'] or 'any'})" for e in exs) or "(none)"))
    return "\n".join(lines)


# ---------------------------------------------------------------- engines

def _omlx_key() -> str:
    if os.environ.get("OMLX_API_KEY"):
        return os.environ["OMLX_API_KEY"]
    try:  # the oMLX app stores its server key here; we only read it locally to talk to localhost
        return json.loads((Path.home() / ".omlx" / "settings.json").read_text())["auth"]["api_key"] or ""
    except Exception:  # noqa: BLE001
        return ""


def _extract_json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def local_available(conn, timeout=1.5) -> bool:
    url = db.get_setting(conn, "local_llm_url").rstrip("/") + "/models"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {_omlx_key()}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def parse_local(conn, text: str) -> dict:
    s = db.settings(conn)
    url = s["local_llm_url"].rstrip("/") + "/chat/completions"
    body = {
        "model": s["local_llm_model"],
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": context(conn) + "\n\nMESSAGE:\n" + text}],
        "temperature": 0.2, "top_p": 0.9, "max_tokens": 2000, "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_schema", "json_schema": {"name": "planner", "schema": OUTPUT_SCHEMA, "strict": True}},
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {_omlx_key()}"}

    def post(b):
        req = urllib.request.Request(url, data=json.dumps(b).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)

    try:
        resp = post(body)
    except urllib.error.HTTPError as e:
        if e.code in (400, 422):  # server doesn't support json_schema response_format -> plain JSON instruction
            body.pop("response_format")
            body["messages"][0]["content"] += "\n\nRespond with ONLY the JSON object."
            resp = post(body)
        else:
            raise
    return _extract_json(resp["choices"][0]["message"]["content"] or "")


def parse_claude(conn, text: str) -> dict:
    import anthropic  # optional dependency path

    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=db.get_setting(conn, "claude_model"),
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # if the model declines, the API retries on a fallback model in the same call
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": context(conn) + "\n\nMESSAGE:\n" + text}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("declined")
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


def parse(conn, text: str) -> tuple[dict, str]:
    """Returns ({reply, actions}, engine_used)."""
    engine = db.get_setting(conn, "llm_engine") or "auto"
    order = {"auto": ["local", "claude", "rules"], "local": ["local", "rules"],
             "claude": ["claude", "rules"], "rules": ["rules"]}.get(engine, ["rules"])
    errors = []
    for e in order:
        try:
            if e == "local":
                if not local_available(conn):
                    errors.append("local: oMLX not running")
                    continue
                out = parse_local(conn, text)
            elif e == "claude":
                if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                        or (Path.home() / ".config" / "anthropic").exists()):
                    errors.append("claude: no credentials")
                    continue
                out = parse_claude(conn, text)
            else:
                out = parse_rules(conn, text)
            out["actions"] = sanitize(out.get("actions") or [])
            if e == "rules" and errors:
                out["reply"] = out.get("reply", "")
            return out, e
        except Exception as ex:  # noqa: BLE001 — fall through to the next engine
            errors.append(f"{e}: {ex}")
    return {"reply": "Couldn't parse that. " + "; ".join(errors), "actions": []}, "none"


def sanitize(actions: list[dict]) -> list[dict]:
    """Normalize LLM output: drop nulls, coerce dates/times we can understand."""
    out = []
    for a in actions:
        a = {k: v for k, v in a.items() if v is not None and v != ""}
        if a.get("type") not in A.ACTION_TYPES:
            continue
        if not a.get("title") or str(a["title"]).lower() == "none":
            a["title"] = a.get("target") or a.get("place_tag") or a.get("details")
        if a["type"] == "add_interest" and a.get("title"):
            a["title"] = re.sub(r"^(?:dislikes?|hates?|likes?|loves?|no)\s+", "", str(a["title"]), flags=re.I).strip()
            if a.get("details") and a["details"].lower() == a["title"].lower():
                a.pop("details")
        for k in ("date", "deadline"):
            if k in a:
                d = parse_date_str(str(a[k]))
                if d:
                    a[k] = d.isoformat()
                else:
                    a.pop(k)
        for k in ("start_time", "end_time"):
            if k in a:
                t = parse_time_str(str(a[k]))
                if t:
                    a[k] = t
                else:
                    a.pop(k)
        if a["type"] == "add_event" and not a.get("start_time"):
            # No clock time -> it's a task; the planner will find a slot before the day ends.
            a = {"type": "add_task", "title": a.get("title"), "duration_min": a.get("duration_min") or 60,
                 "deadline": a.get("date"), "priority": a.get("priority"), "area": a.get("area"), "notes": a.get("notes")}
            a = {k: v for k, v in a.items() if v is not None}
        out.append(a)
    return out


# ---------------------------------------------------------------- rules fallback

TIME = r"(\d{1,2}(?::\d{2})?\s*(?:am|pm|a|p)?|noon|midnight)"
DAY = r"(today|tonight|tomorrow|(?:next |this )?(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*|\d{1,2}/\d{1,2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2})"
CUISINES = {"thai", "sushi", "japanese", "ramen", "pizza", "mexican", "tacos", "indian", "chinese", "korean", "bbq",
            "mediterranean", "italian", "burgers", "vietnamese", "pho", "ethiopian", "greek", "dumplings", "middle eastern"}


def _day(s, default=None):
    return (parse_date_str(s) if s else default) or default


def parse_rules(conn, text: str) -> dict:
    acts: list[dict] = []
    for raw in re.split(r"[.;\n]+|\band then\b", text):
        t = raw.strip().lower()
        if not t:
            continue
        today = date.today()
        m = re.search(r"(?:wake me(?: up)?|alarm|set an alarm)(?: for| at)? " + TIME + r"(?:.*?" + DAY + r")?", t)
        if m:
            acts.append({"type": "add_alarm", "start_time": parse_time_str(m.group(1)),
                         "date": (_day(m.group(2)) or today).isoformat() if m.group(2) else None, "title": raw.strip()})
            continue
        lead = r"^(?:(?:please|fyi|heads up|update|note)[,:]?\s+)*(?:(?:that|a|an)\s+)?"
        m = re.search(lead + r"(.+?)\s+(?:is|are|will be)\s+(?:currently\s+|now\s+)?(?:closed|shut|on break|not (?:open|running|showing))"
                      r"(?:\s+(?:for|over|during)\s+(.+?))?(?:\s+(?:until|till|through)\s+(.+))?$", raw.strip(), re.I)
        if m:
            until = parse_date_str(m.group(3).strip()) if m.group(3) else None
            acts.append({"type": "pause", "title": m.group(1).strip(), "notes": f"closed for {m.group(2).strip()}" if m.group(2) else "closed",
                         "deadline": until.isoformat() if until else None})
            continue
        m = re.search(r"^i(?:'ve| have)? (?:already |definitely )?been to (.+?)(?:\s+before)?$", raw.strip(), re.I)
        if m:
            acts.append({"type": "been", "title": m.group(1).strip()})
            continue
        m = re.search(lead + r"(.+?)\s+(?:is|are)\s+(?:back\s+open|open again|reopened|back)\b", raw.strip(), re.I)
        if m:
            acts.append({"type": "resume", "title": m.group(1).strip()})
            continue
        m = re.search(r"(?:i (?:really )?(?:like|love|enjoy)|i'm into|add interest)\s+(.+)", t)
        if m and not re.search(r"\b(ate|had)\b", t):
            name = m.group(1).strip()
            pd = re.search(r"on (weekends?|weekdays?|(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*(?:(?:,| and | or )\s*(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*)*)", name)
            pt = re.search(r"\b(morning|afternoon|evening)s?\b", name)
            core = re.split(r"\s+(?:on|in the|at|around|usually)\b", name)[0].strip()
            cat = "cuisine" if core in CUISINES or core.rstrip(" food") in CUISINES else "activity"
            acts.append({"type": "add_interest", "title": core, "category": cat,
                         "preferred_days": pd.group(1).replace(" and ", ",").replace(" or ", ",") if pd else None,
                         "preferred_time": pt.group(1) if pt else None})
            continue
        m = re.search(r"i (?:don't|do not|hate|dislike)(?: like)?\s+(.+)", t)
        if m:
            acts.append({"type": "add_interest", "title": m.group(1).strip(), "category": "dislike"})
            continue
        m = re.search(r"(?:workout|work out|lift|gym) every (\d) days", t)
        if m:
            acts.append({"type": "set_setting", "key": "workout_interval_days", "value": m.group(1)})
            continue
        m = re.search(r"\badd\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(chest|back|legs?|shoulders?|arms|sharms)(?:\s+day)?(?:\s*[,:-]\s*(.+))?$", t)
        if m:
            ex = (fitness.parse_exercises(m.group(1)) or [{"name": m.group(1), "sets": 0, "note": ""}])[0]
            sets = re.search(r"(\d{1,2})\s*sets?", m.group(3) or "")
            acts.append({"type": "add_exercise", "title": ex["name"][:1].upper() + ex["name"][1:], "split": m.group(2),
                         "sets": ex["sets"] or (int(sets.group(1)) if sets else None),
                         "notes": re.sub(r"\d{1,2}\s*sets?,?\s*", "", m.group(3) or "").strip() or ex["note"] or None})
            continue
        m = re.search(r"\b(?:did|finished|hit|skipped)\b.*?\b(chest|back|legs?|shoulders?|arms|sharms)\b(?:\s+day)?(.*)$", t)
        if m:
            feel = re.search(r"(\d)\s*/\s*5", t)
            extra = re.search(r"\b(?:with|plus|added|also)\s+(.+?)(?:,?\s*felt.*)?$", m.group(2) or "")
            acts.append({"type": "log_workout", "split": m.group(1), "feel": int(feel.group(1)) if feel else None,
                         "notes": "skipped" if "skipped" in t else None,
                         "exercises": extra.group(1).replace(" and ", "; ") if extra else None})
            continue
        m = re.search(r"\b(?:ate|had)\s+(?:a |an |the |some )?(.+?)(?:\s+(?:for|at)\s+(breakfast|lunch|dinner|snack))?(?:\s*[,(]?\s*(\d{2,4})\s*(?:cal|kcal|calories))?(?:.*?(\d{1,3})\s*g(?:rams)?\s*(?:of\s*)?protein)?\)?$", t)
        if m:
            acts.append({"type": "log_food", "title": m.group(1).strip(" ,"), "meal": m.group(2),
                         "calories": int(m.group(3)) if m.group(3) else None,
                         "protein_g": int(m.group(4)) if m.group(4) else None})
            continue
        m = re.search(r"(?:rate\s+(.+?)\s+(\d)|(.+?)\s+was\s+(?:a\s+)?(\d)(?:\s*/\s*5|\s+stars?)?)$", t)
        if m:
            acts.append({"type": "rate", "target": (m.group(1) or m.group(3)).strip(), "rating": int(m.group(2) or m.group(4))})
            continue
        m = re.search(r"^(.+?)\s+(?:on\s+)?" + DAY + r"\s+(?:(?:at|from|@)\s+)?" + TIME + r"(?:\s*(?:-|to|until)\s*" + TIME + r")?(?:\s+(?:for\s+)?(\d+(?:\.\d+)?)\s*(h|hr|hrs|hours?|m|min|mins|minutes))?", t) \
            or re.search(r"^(.+?)\s+(?:at|from|@)\s+" + TIME + r"(?:\s*(?:-|to|until)\s*" + TIME + r")?\s+(?:on\s+)?" + DAY, t)
        if m:
            g = m.groups()
            if parse_time_str(g[1]) is None:  # first pattern: title, day, t1, t2, dur, unit
                title, d, t1, t2 = g[0], g[1], g[2], g[3]
                dur, unit = (g[4], g[5]) if len(g) > 4 else (None, None)
            else:  # second pattern: title, t1, t2, day
                title, t1, t2, d, dur, unit = g[0], g[1], g[2], g[3], None, None
            minutes = None
            if dur:
                minutes = int(float(dur) * (60 if unit.startswith("h") else 1))
            hard = bool(re.search(r"interview|class|lecture|exam|flight|appointment|doctor|dentist|shift|meeting|call", title))
            acts.append({"type": "add_event", "title": raw.strip().split(" " + (d or "~"))[0].strip().capitalize()
                         if d and d in raw.lower() else title.strip().capitalize(),
                         "date": _day(d, today).isoformat(), "start_time": parse_time_str(t1),
                         "end_time": parse_time_str(t2) if t2 else None, "duration_min": minutes, "hard": hard,
                         "area": "downtown" if re.search(r"downtown|loop", t) else None})
            continue
        m = re.search(r"^(?:need to |have to |todo:? )(.+?)(?:\s*,?\s*(?:~|about )?(\d+(?:\.\d+)?)\s*(h|hr|hrs|hours?|m|min|mins))?(?:\s*,?\s*(?:by|due)\s+" + DAY + r")?$", t)
        if m:
            minutes = int(float(m.group(2)) * (60 if m.group(3).startswith("h") else 1)) if m.group(2) else 60
            acts.append({"type": "add_task", "title": m.group(1).strip().capitalize(), "duration_min": minutes,
                         "deadline": _day(m.group(4)).isoformat() if m.group(4) else None})
            continue
        # "need ~4h on my essay before thursday" / "finish essay, ~3h, due thursday"
        UNIT = r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hours?|m|min|mins)"
        m = re.search(r"^(?:i )?need (?:~|about )?" + UNIT + r" (?:on|for) (?:my |the )?(.+?)(?:\s+(?:before|by|due)\s+" + DAY + r")?$", t)
        if m:
            minutes = int(float(m.group(1)) * (60 if m.group(2).startswith("h") else 1))
            acts.append({"type": "add_task", "title": m.group(3).strip().capitalize(), "duration_min": minutes,
                         "deadline": _day(m.group(4)).isoformat() if m.group(4) else None})
            continue
        m = re.search(r"^(.+?),\s*(?:~|about )?" + UNIT + r",?\s*(?:due|by|before)\s+" + DAY + r"$", t)
        if m:
            minutes = int(float(m.group(2)) * (60 if m.group(3).startswith("h") else 1))
            acts.append({"type": "add_task", "title": m.group(1).strip().capitalize(), "duration_min": minutes,
                         "deadline": _day(m.group(4)).isoformat()})
    reply = f"{len(acts)} change{'s' if len(acts) != 1 else ''} to review." if acts else \
        "I couldn't parse that offline. Start oMLX for full natural language."
    return {"reply": reply, "actions": acts}


def complete_json(conn, system: str, user: str, schema: dict, max_tokens: int = 1500) -> tuple[dict, str]:
    """One structured call for helpers (recipe drafts etc.): local oMLX first, then Claude if credentials exist."""
    s = db.settings(conn)
    errors = []
    if s.get("llm_engine") != "claude" and local_available(conn):
        body = {"model": s["local_llm_model"], "messages": [{"role": "system", "content": system},
                                                           {"role": "user", "content": user}],
                "temperature": 0.3, "max_tokens": max_tokens, "stream": False,
                "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {"name": "out", "schema": schema, "strict": True}}}
        req = urllib.request.Request(s["local_llm_url"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {_omlx_key()}"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return _extract_json(json.load(r)["choices"][0]["message"]["content"] or ""), "local"
        except Exception as e:  # noqa: BLE001
            errors.append(f"local: {e}")
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or \
            (Path.home() / ".config" / "anthropic").exists():
        import anthropic
        resp = anthropic.Anthropic().beta.messages.create(
            model=s["claude_model"], max_tokens=max_tokens * 2, betas=["server-side-fallback-2026-07-01"],
            fallbacks="default", output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            system=system, messages=[{"role": "user", "content": user}])
        if resp.stop_reason != "refusal":
            return json.loads(next(b.text for b in resp.content if b.type == "text")), "claude"
        errors.append("claude: declined")
    raise RuntimeError("; ".join(errors) or "no language model available (start oMLX)")

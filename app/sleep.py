"""Sleep: wake = sleep start + fall-asleep buffer + 8h, pulled earlier by hard calendar deadlines and hard alarms."""
from __future__ import annotations

import base64
import json
import ssl
import urllib.request
from datetime import datetime, timedelta

from . import db
from .timeutil import at, fmt_time, iso, now, parse_dt


def _first_hard_event_after(conn, start: datetime, before: datetime):
    return db.row(conn, """SELECT * FROM events WHERE hard=1 AND status IN ('confirmed','proposed') AND start > ? AND start < ?
                           ORDER BY start LIMIT 1""", (iso(start), iso(before)))


def compute_wake(conn, sleep_start: datetime | None = None) -> dict:
    s = db.settings(conn)
    sleep_start = sleep_start or now()
    asleep = sleep_start + timedelta(minutes=s["fall_asleep_min"])
    natural = asleep + timedelta(hours=float(s["sleep_hours"]))
    wake, reason = natural, f"{s['sleep_hours']:g}h sleep"

    # Hard calendar deadline: wake early enough to prep (+ commute if the event isn't near home).
    ev = _first_hard_event_after(conn, sleep_start, natural + timedelta(hours=4))
    if ev:
        prep = s["prep_min"] + (s["commute_downtown_min"] if ev.get("area") and ev["area"] != s["home_area"] else 0)
        need = parse_dt(ev["start"]) - timedelta(minutes=prep)
        if need < wake:
            wake, reason = need, f"{ev['title']} at {fmt_time(parse_dt(ev['start']))}"

    # Explicit hard alarms in the next 16h always win if earlier.
    for a in db.rows(conn, "SELECT * FROM alarms WHERE hard=1"):
        t = at(datetime.fromisoformat(a["date"]).date(), a["time"])
        if sleep_start < t < sleep_start + timedelta(hours=16) and t < wake:
            wake, reason = t, a["label"] or "hard alarm"

    # Optional cap so weekends don't drift (off when latest_wake is empty).
    if s.get("latest_wake"):
        cap = at(wake.date(), s["latest_wake"])
        if wake > cap > sleep_start:
            wake, reason = cap, "latest wake cap"

    hours = max(0.0, (wake - asleep).total_seconds() / 3600)
    return {"sleep_start": iso(sleep_start), "wake": iso(wake), "wake_label": fmt_time(wake), "reason": reason,
            "hours": round(hours, 1), "short": hours < float(s["sleep_hours"]) - 0.25}


def bedtime_for(conn, day) -> dict | None:
    """Latest bedtime the night before `day` that still gets full sleep before its first hard event."""
    s = db.settings(conn)
    start = at(day, "00:00")
    ev = db.row(conn, """SELECT * FROM events WHERE hard=1 AND status IN ('confirmed','proposed') AND start >= ? AND start < ?
                         ORDER BY start LIMIT 1""", (iso(start), iso(at(day, "13:00"))))
    if not ev:
        return None
    prep = s["prep_min"] + (s["commute_downtown_min"] if ev.get("area") and ev["area"] != s["home_area"] else 0)
    wake = parse_dt(ev["start"]) - timedelta(minutes=prep)
    bed = wake - timedelta(hours=float(s["sleep_hours"]), minutes=s["fall_asleep_min"])
    return {"event": ev["title"], "wake": iso(wake), "bed": iso(bed), "bed_label": fmt_time(bed), "wake_label": fmt_time(wake)}


def start_sleep(conn, sleep_start: datetime | None = None) -> dict:
    plan = compute_wake(conn, sleep_start)
    conn.execute("INSERT INTO sleep_log(sleep_start, wake_target, reason) VALUES (?,?,?)",
                 (plan["sleep_start"], plan["wake"], plan["reason"]))
    conn.commit()
    plan["device"] = push_to_device(conn, plan)
    return plan


def last_sleep(conn):
    return db.row(conn, "SELECT * FROM sleep_log ORDER BY id DESC LIMIT 1")


# ---------------- bedside device adapters ----------------
# Configure with settings: alarm_device = "lametric" | "webhook" | "" (none)
#   lametric: lametric_ip, lametric_api_key, lametric_widget_id (GET /api/v2/device/apps/com.lametric.clock)
#   webhook:  alarm_webhook_url (receives JSON {"wake": "...", "reason": "..."})

def push_to_device(conn, plan: dict) -> dict:
    s = db.settings(conn)
    dev = s.get("alarm_device") or ""
    try:
        if dev == "lametric":
            return _lametric_set_alarm(s, parse_dt(plan["wake"]))
        if dev == "webhook" and s.get("alarm_webhook_url"):
            req = urllib.request.Request(s["alarm_webhook_url"], data=json.dumps(plan).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                return {"device": "webhook", "ok": 200 <= r.status < 300}
    except Exception as e:  # device offline etc. — never block the sleep flow
        return {"device": dev, "ok": False, "error": str(e)}
    return {"device": dev or "none", "ok": dev == ""}


def _lametric_set_alarm(s: dict, wake: datetime) -> dict:
    # LaMetric TIME local API (self-signed cert on :4443). Basic auth user "dev" + device API key.
    ip, key, widget = s.get("lametric_ip"), s.get("lametric_api_key"), s.get("lametric_widget_id")
    if not (ip and key and widget):
        return {"device": "lametric", "ok": False, "error": "set lametric_ip, lametric_api_key, lametric_widget_id"}
    url = f"https://{ip}:4343/api/v2/device/apps/com.lametric.clock/widgets/{widget}/actions"
    body = {"id": "clock.alarm", "params": {"enabled": True, "time": wake.strftime("%H:%M:00"), "wake_with_radio": True}}
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # device uses a self-signed cert on the LAN
    auth = base64.b64encode(f"dev:{key}".encode()).decode()
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Basic {auth}"})
    with urllib.request.urlopen(req, timeout=5, context=ctx) as r:
        return {"device": "lametric", "ok": 200 <= r.status < 300}

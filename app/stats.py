"""Numbers behind the Sleep and Fitness charts.

Sleep
- duration  = wake (actual if logged, else target) − (bed + fall-asleep buffer)
- debt      = RISE-style weighted shortfall over the last 14 nights (last night ≈15%, the rest decay); approximate —
              RISE doesn't publish its weights. Floors at 0. Bands: <5h low, 5–10h noticeable, >10h high.
- consistency = WHOOP-style: % of the 24h clock where you were in the same state (asleep/awake) as the night
              before, averaged over the last 4 night pairs.
Fitness
- weekly sets per muscle come from your plan (no per-set logging yet): done session × plan sets × muscle weight
  (primary 1, secondary 0.5). 10–20 sets/week is the commonly cited growth range.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from . import db, fitness, sleep
from .timeutil import at, fmt_time, iso, now, parse_dt


# ------------------------------------------------------------------ sleep

def _night_of(start: datetime) -> date:
    return (start - timedelta(hours=12)).date()


def _clock_x(t: datetime) -> float:
    """Hours since noon (0..24), so a night never wraps at midnight."""
    return ((t.hour - 12) % 24) + t.minute / 60


def _weights(n: int = 14, r: float = 0.85) -> list[float]:
    rest = [r ** (i - 2) for i in range(2, n + 1)]
    tot = sum(rest)
    return [0.15] + [0.85 * x / tot for x in rest]


def _debt(durs: dict[date, float], end_night: date, need: float) -> float | None:
    """Weighted shortfall over the 14 nights ending `end_night` (missing nights skipped, weights renormalised)."""
    w = _weights()
    acc = wsum = 0.0
    for i in range(14):
        d = durs.get(end_night - timedelta(days=i))
        if d is not None:
            acc += w[i] * (need - d)
            wsum += w[i]
    if wsum < 0.3:  # need ~5 of 14 nights
        return None
    return round(max(0.0, 14 * acc / wsum), 1)


def _match_pct(a: tuple[float, float], b: tuple[float, float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    mismatch = (a[1] - a[0]) + (b[1] - b[0]) - 2 * inter
    return 100 * (24 - mismatch) / 24


def sleep_stats(conn, today: date | None = None, days: int = 28) -> dict:
    today = today or date.today()
    s = db.settings(conn)
    need = float(s["sleep_hours"])
    buf = int(s["fall_asleep_min"])
    since = iso(at(today - timedelta(days=days + 1), "12:00"))
    rows = db.rows(conn, "SELECT * FROM sleep_log WHERE sleep_start >= ? ORDER BY sleep_start", (since,))
    nights: dict[date, dict] = {}
    for r in rows:
        st = parse_dt(r["sleep_start"])
        wk = parse_dt(r["woke_at"]) or parse_dt(r["wake_target"])
        if not st or not wk or wk <= st or (r["woke_at"] is None and wk > now()):
            continue
        n = _night_of(st)
        dur = max(0.0, (wk - st).total_seconds() / 3600 - buf / 60)
        nights[n] = {"night": n.isoformat(), "label": n.strftime("%a %-d"),
                     "start": r["sleep_start"], "wake": iso(wk), "target_wake": r["wake_target"],
                     "est": r["woke_at"] is None, "hours": round(dur, 2), "rating": r["rating"], "reason": r["reason"],
                     "x0": round(_clock_x(st), 3), "x1": round(_clock_x(st) + (wk - st).total_seconds() / 3600, 3),
                     "sample": bool(r.get("sample"))}
    ordered = [nights[k] for k in sorted(nights)]
    durs = {date.fromisoformat(n["night"]): n["hours"] for n in ordered}
    last_night = today - timedelta(days=1)

    debt_series = []
    for i in range(13, -1, -1):
        d = last_night - timedelta(days=i)
        v = _debt(durs, d, need)
        if v is not None:
            debt_series.append({"night": d.isoformat(), "label": d.strftime("%a %-d"), "debt": v})

    pairs = []
    for a, b in zip(ordered, ordered[1:]):
        if (date.fromisoformat(b["night"]) - date.fromisoformat(a["night"])).days == 1:
            pairs.append(_match_pct((a["x0"], a["x1"]), (b["x0"], b["x1"])))
    consistency = round(sum(pairs[-4:]) / len(pairs[-4:])) if len(pairs) >= 2 else None

    last7 = [n for n in ordered if date.fromisoformat(n["night"]) > last_night - timedelta(days=7)]
    xs = [n["x0"] for n in last7]
    mean_x = sum(xs) / len(xs) if xs else None
    sd_min = round(math.sqrt(sum((x - mean_x) ** 2 for x in xs) / len(xs)) * 60) if len(xs) >= 3 else None
    clock = lambda x: fmt_time(datetime(2000, 1, 1, 12) + timedelta(hours=x)) if x is not None else None  # noqa: E731
    for n in ordered:  # rolling 7-night mean
        win = [m["hours"] for m in ordered if 0 <= (date.fromisoformat(n["night"]) - date.fromisoformat(m["night"])).days < 7]
        n["avg7"] = round(sum(win) / len(win), 2)

    tb = s["target_bedtime"]
    target_x = _clock_x(at(today, tb))
    tonight = sleep.compute_wake(conn, max(now(), at(today, tb)))
    st = parse_dt(tonight["sleep_start"])
    asleep = st + timedelta(minutes=buf)
    wake = parse_dt(tonight["wake"])
    cycles = []
    t = asleep
    while t + timedelta(minutes=90) <= wake + timedelta(minutes=10):
        t += timedelta(minutes=90)
        cycles.append({"end": iso(t), "label": fmt_time(t)})
    return {
        "need": need, "buffer_min": buf, "nights": ordered, "debt": debt_series[-1]["debt"] if debt_series else None,
        "debt_series": debt_series, "consistency": consistency, "bedtime_sd_min": sd_min,
        "avg7": round(sum(n["hours"] for n in last7) / len(last7), 1) if last7 else None,
        "avg_bed": clock(mean_x), "avg_wake": clock(sum(n["x1"] for n in last7) / len(last7)) if last7 else None,
        "target_bedtime": tb, "target_x": round(target_x, 3),
        "best_rated_hours": _best_rated(ordered),
        "sample": any(n["sample"] for n in ordered),
        "tonight": {**tonight, "asleep": iso(asleep), "cycles": cycles,
                    "x0": round(_clock_x(st), 3), "x1": round(_clock_x(st) + (wake - st).total_seconds() / 3600, 3)},
    }


def _best_rated(nights: list[dict]) -> float | None:
    """Duration bin (30 min) where your morning ratings peak — a personal sleep need hint."""
    bins: dict[float, list[int]] = {}
    for n in nights:
        if n["rating"]:
            bins.setdefault(round(n["hours"] * 2) / 2, []).append(n["rating"])
    good = [(sum(v) / len(v), k) for k, v in bins.items() if len(v) >= 2]
    return max(good)[1] if good else None


# ------------------------------------------------------------------ fitness

# keyword -> {muscle: weight}. First match wins; edit freely as your plan changes.
MUSCLES = ["Chest", "Back", "Shoulders", "Biceps", "Triceps", "Quads", "Hamstrings", "Calves"]
EXERCISE_MUSCLES = [
    ("bench", {"Chest": 1, "Triceps": .5, "Shoulders": .5}), ("incline", {"Chest": 1, "Shoulders": .5, "Triceps": .5}),
    ("pec", {"Chest": 1}), ("fly", {"Chest": 1}), ("dip", {"Chest": .5, "Triceps": 1}),
    ("lateral", {"Shoulders": 1}), ("rear delt", {"Shoulders": 1, "Back": .5}),
    ("shoulder press", {"Shoulders": 1, "Triceps": .5}), ("overhead", {"Shoulders": 1, "Triceps": .5}),
    ("pulldown", {"Back": 1, "Biceps": .5}), ("pull-up", {"Back": 1, "Biceps": .5}), ("row", {"Back": 1, "Biceps": .5}),
    ("hammer", {"Biceps": 1}), ("curl", {"Biceps": 1}), ("bicep", {"Biceps": 1}), ("tricep", {"Triceps": 1}),
    ("pushdown", {"Triceps": 1}), ("squat", {"Quads": 1, "Hamstrings": .5}), ("press", {"Quads": 1}),
    ("extension", {"Quads": 1}), ("hamstring", {"Hamstrings": 1}), ("rdl", {"Hamstrings": 1}),
    ("calf", {"Calves": 1}),
]


def muscles_for(name: str, lib: dict[str, str] | None = None) -> dict[str, float]:
    """Muscle weights for an exercise: the muscle you picked in the library wins, else keyword match."""
    n = name.lower()
    if "stretch" in n:
        return {}
    picked = (lib or {}).get(n)
    if picked in MUSCLES:
        return {picked: 1}
    for k, m in EXERCISE_MUSCLES:
        if k in n:
            return m
    return {}


def fitness_stats(conn, today: date | None = None, weeks: int = 12) -> dict:
    today = today or date.today()
    s = db.settings(conn)
    monday = today - timedelta(days=today.weekday())
    start = monday - timedelta(weeks=weeks - 1)
    cal_start = monday - timedelta(weeks=25)
    ws = db.rows(conn, "SELECT date, split, status, feel, sample, detail FROM workouts WHERE date >= ? ORDER BY date, id",
                 (cal_start.isoformat(),))
    lib = {r["name"].lower(): r["muscle"] for r in db.rows(conn, "SELECT name, muscle FROM exercises WHERE muscle IS NOT NULL")}

    def sets_by_muscle(exercises):
        out = {}
        for ex in exercises:
            for m, w in muscles_for(ex["name"], lib).items():
                out[m] = out.get(m, 0) + (ex.get("sets") or 0) * w
        return out
    per_split = {sp: sets_by_muscle(fitness.plan_for(s, sp)) for sp in s["workout_split"]}
    for w in ws:  # what you actually logged beats the plan
        raw = w.pop("detail")
        w["muscle_sets"] = sets_by_muscle(fitness.detail_of(s, {**w, "detail": raw})[0]) if raw else per_split.get(w["split"], {})
    wk = []
    for i in range(weeks):
        w0 = start + timedelta(weeks=i)
        w1 = w0 + timedelta(days=7)
        inwk = [w for w in ws if w0.isoformat() <= w["date"] < w1.isoformat()]
        done = [w for w in inwk if w["status"] == "done"]
        sets = {m: 0.0 for m in MUSCLES}
        for w in done:
            for m, v in w["muscle_sets"].items():
                sets[m] = sets.get(m, 0) + v
        feels = [w["feel"] for w in done if w["feel"]]
        wk.append({"week": w0.isoformat(), "label": w0.strftime("%b %-d"), "current": w0 == monday,
                   "done": len(done), "skipped": sum(1 for w in inwk if w["status"] == "skipped"),
                   "by_split": {sp: sum(1 for w in done if w["split"] == sp) for sp in s["workout_split"]},
                   "sets": {m: round(v, 1) for m, v in sets.items()},
                   "feel": round(sum(feels) / len(feels), 1) if feels else None})
    target = 7 / int(s["workout_interval_days"])
    streak = 0
    for w in reversed(wk):
        if w["done"] >= math.floor(target):
            streak += 1
        elif not w["current"]:
            break
    last30 = [w for w in ws if w["status"] == "done" and w["date"] > (today - timedelta(days=30)).isoformat()]
    full = [w for w in wk if not w["current"]][-4:]
    avg_sets = {m: round(sum(w["sets"][m] for w in full) / len(full), 1) if full else 0 for m in MUSCLES}
    return {
        "calendar": ws, "calendar_start": cal_start.isoformat(), "weeks": wk, "muscles": MUSCLES,
        "splits": s["workout_split"], "labels": {sp: fitness.label(sp) for sp in s["workout_split"]},
        "target_per_week": round(target, 1), "streak_weeks": streak, "sessions_30d": len(last30),
        "avg_sets_4w": avg_sets, "per_split_sets": per_split,
        "feel_30d": round(sum(w["feel"] for w in last30 if w["feel"]) / max(1, sum(1 for w in last30 if w["feel"])), 1)
        if last30 else None,
        "sample": any(w["sample"] for w in ws),
    }

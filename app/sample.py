"""Sample history so the charts and the planner have something to show. Every row is flagged (sample=1) and
removable in one click (Settings → Clear sample data). Anything you edit or log yourself is never touched."""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta

from . import db, rank
from .activities import auto_folder
from .timeutil import iso

# days_ago (night of), bedtime, hard wake (or None = 8h), snooze minutes, rating, reason
NIGHTS = [
    (14, "23:40", None, 10, 4, None), (13, "00:20", "08:00", 5, 3, "Class at 9:30"),
    (12, "23:55", None, 5, 4, None), (11, "00:50", "08:00", 15, 3, "Section at 9:30"),
    (10, "01:30", None, 20, 4, None), (9, "01:10", None, 30, 5, None), (8, "23:30", None, 0, 4, None),
    (7, "01:45", "07:45", 0, 2, "Final exam at 9:30"), (6, "23:15", None, 5, 5, None),
    (5, "02:20", "08:15", 0, 2, "Final exam at 10:30"), (4, "23:50", None, 10, 4, None),
    (3, "00:40", None, 25, 4, None), (2, "01:20", None, 15, 5, None), (1, "23:35", None, 5, 4, None),
]

# name, details, duration, per_week, place_tag, history recipe: (weekday choices, start choices, dur range, places, weeks back, count)
INTERESTS = [
    ("bouldering", "usually First Ascent Block 37", 120, 1, "climbing",
     ((5, 6), ("13:30", "14:00", "14:30", "15:00"), (105, 150),
      ["First Ascent Block 37"] * 4 + ["Movement Lincoln Park"], 10, 9)),
    ("running at the Point", "Promontory Point loop, ~5k", 45, 2, "running",
     ((1, 3, 1, 3, 5), ("07:15", "07:30", "07:45"), (40, 55),
      ["The Point (Promontory Point)"] * 3 + ["Lakefront Trail"], 7, 11)),
    ("jazz", "late set at the Jazz Showcase", 120, 0.5, "jazz",
     ((4,), ("21:00",), (120, 120), ["Jazz Showcase"], 10, 4)),
    ("museums", "Art Institute, Smart, MSI", 150, 0.3, "museum",
     ((5, 6), ("12:30", "13:00"), (120, 180),
      ["Art Institute of Chicago", "Smart Museum of Art", "Museum of Science and Industry"], 11, 3)),
    ("Doc Films", "student cinema at Ida Noyes", 150, 0.7, "movies",
     ((2, 4, 6), ("19:00", "21:30"), (120, 150), ["Doc Films"], 9, 6)),
]

# restaurant visits: name, tier, visits (days ago list), notes
RESTAURANTS = [
    ("Cedars Mediterranean Kitchen", "liked", [4, 25, 52], "Chicken shawarma plate, extra garlic sauce"),
    ("Medici on 57th", "liked", [11, 40], "Garbage pizza; get the shake"),
    ("The Nile", "liked", [18], "Cheap, huge falafel plate"),
    ("Au Cheval", "liked", [33], "Single cheeseburger is plenty. Long wait"),
    ("Snail Thai Cuisine", "liked", [21, 60], "Pad see ew"),
    ("Lou Malnati's", "fine", [45], "Good, not worth the trip"),
    ("Valois Restaurant", "fine", [7, 30, 58], "Breakfast after the Point"),
    ("Pizza Capri", "fine", [27], None),
    ("Sterling Food Hall", "disliked", [38], "Most stalls closed"),
]

# recipe history: name, days ago list, rating
RECIPES = [("Chicken shawarma rice bowl", [3, 10, 17, 26], 5), ("Salmon, rice & broccoli", [6, 20], 4),
           ("Turkey chili", [13], 4), ("Egg fried rice with chicken", [9, 31], 3)]


def _at(d: date, hhmm: str) -> datetime:
    return datetime.combine(d, datetime.min.time()).replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]))


def status(conn) -> dict:
    q = lambda t: conn.execute(f"SELECT COUNT(*) FROM {t} WHERE sample=1").fetchone()[0]  # noqa: E731
    out = {"sleep": q("sleep_log"), "workouts": q("workouts"), "history": q("history"), "interests": q("interests"),
           "ranked": conn.execute("SELECT COUNT(*) FROM places WHERE sample_rank=1").fetchone()[0]}
    out["loaded"] = any(out.values())
    return out


def clear(conn) -> dict:
    conn.execute("DELETE FROM sleep_log WHERE sample=1")
    conn.execute("DELETE FROM workouts WHERE sample=1")
    conn.execute("DELETE FROM history WHERE sample=1")
    conn.execute("""DELETE FROM interests WHERE sample=1 AND id NOT IN
                    (SELECT ref_id FROM history WHERE kind='activity' AND ref_id IS NOT NULL)""")
    conn.execute("UPDATE places SET tier=NULL, rank_pos=NULL, sample_rank=0 WHERE sample_rank=1")
    conn.commit()
    return status(conn)


def load(conn, today: date | None = None) -> dict:
    today = today or date.today()
    clear(conn)
    rnd = random.Random(7)
    s = db.settings(conn)

    # --- sleep: 14 nights ending last night
    for ago, bed, hard_wake, snooze, rating, reason in NIGHTS:
        night = today - timedelta(days=ago)
        start = _at(night + timedelta(days=1) if int(bed[:2]) < 12 else night, bed)
        natural = start + timedelta(minutes=int(s["fall_asleep_min"]), hours=float(s["sleep_hours"]))
        wake = _at(night + timedelta(days=1), hard_wake) if hard_wake else natural
        conn.execute("""INSERT INTO sleep_log(sleep_start, wake_target, reason, woke_at, rating, sample)
                        VALUES (?,?,?,?,?,1)""",
                     (iso(start), iso(wake), reason or f"{float(s['sleep_hours']):g}h sleep",
                      iso(wake + timedelta(minutes=snooze)), rating))

    # --- workouts: ~6 weeks, every other day with a few slips; ends on the split before today's due one
    split = s["workout_split"]
    gaps = [2, 2, 3, 2, 2, 2, 3, 2, 2, 2, 2, 3, 2, 2, 2, 2, 3, 2, 2]
    dates, d = [], today - timedelta(days=int(s["workout_interval_days"]))
    for g in [0] + gaps:
        d -= timedelta(days=g)
        dates.append(d)
    dates.reverse()
    if db.row(conn, "SELECT 1 FROM workouts WHERE sample=0"):
        dates = []  # you've logged real workouts; don't interleave fake ones
    first = -len(dates) % len(split)  # so the last sample session is the split right before chest
    for i, wd in enumerate(dates):
        sp = split[(first + i) % len(split)]
        if i in (5, 13):  # skipped the day before, did it the next day
            conn.execute("INSERT INTO workouts(date, split, status, sample) VALUES (?,?,'skipped',1)",
                         ((wd - timedelta(days=1)).isoformat(), sp))
        feel = rnd.choice([3, 4, 4, 5]) if (today - wd).days > 8 or (today - wd).days < 3 else rnd.choice([2, 3])
        if i >= len(dates) - 2:
            feel = 4
        conn.execute("INSERT INTO workouts(date, split, status, feel, sample) VALUES (?,?,'done',?,1)",
                     (wd.isoformat(), sp, feel))

    # --- activities with history (times + places, so the planner learns habits)
    for name, details, dur, per_week, tag, (wds, starts, (d0, d1), places, weeks, n) in INTERESTS:
        mine = conn.execute("SELECT id FROM interests WHERE active=1 AND lower(name)=lower(?)", (name,)).fetchone()
        if mine:  # you already have this activity: only add sample history to it, never a duplicate
            iid = mine[0]
        else:
            conn.execute("""INSERT INTO interests(name, category, details, duration_min, per_week, place_tag, folder, sample)
                            VALUES (?, 'activity', ?,?,?,?,?,1)""", (name, details, dur, per_week, tag, auto_folder(name, tag)))
            iid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        days = sorted({today - timedelta(days=k) for k in range(2, weeks * 7)
                       if (today - timedelta(days=k)).weekday() in wds}, reverse=True)
        picks = sorted(rnd.sample(days, min(n, len(days))), reverse=True)
        for hd in picks:
            st = rnd.choice(starts)
            p = rnd.choice(places)
            area = (db.row(conn, "SELECT area FROM places WHERE name=?", (p,)) or {}).get("area")
            conn.execute("""INSERT INTO history(kind, ref_id, name, date, start, duration_min, place, area, sample)
                            VALUES ('activity',?,?,?,?,?,?,?,1)""",
                         (iid, name, hd.isoformat(), iso(_at(hd, st)), int(rnd.randrange(d0, d1 + 1, 15)), p, area))

    # --- restaurants: visits + Beli tiers (in list order = best first within each tier)
    for name, tier, visits, notes in RESTAURANTS:
        p = db.row(conn, "SELECT * FROM places WHERE name=? AND active=1", (name,))
        if not p:
            continue
        for k, ago in enumerate(visits):
            conn.execute("""INSERT INTO history(kind, ref_id, name, date, rating, notes, place, area, sample)
                            VALUES ('restaurant',?,?,?,?,?,?,?,1)""",
                         (p["id"], name, (today - timedelta(days=ago)).isoformat(), rank.TIER_RATING[tier],
                          notes if k == 0 else None, name, p["area"]))
        if not p["tier"]:
            rank.place(conn, p["id"], tier, None)
            conn.execute("UPDATE places SET sample_rank=1 WHERE id=?", (p["id"],))

    # --- recipes made
    for name, agos, rating in RECIPES:
        r = db.row(conn, "SELECT id FROM recipes WHERE name=?", (name,))
        if r:
            for ago in agos:
                conn.execute("INSERT INTO history(kind, ref_id, name, date, rating, sample) VALUES ('recipe',?,?,?,?,1)",
                             (r["id"], name, (today - timedelta(days=ago)).isoformat(), rating))
    conn.commit()
    return status(conn)

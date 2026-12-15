"""SQLite storage. One file (data/planner.db), naive local datetimes as ISO strings (America/Chicago)."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("PLANNER_DB", ROOT / "data" / "planner.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- Anything on the calendar. hard=1: fixed time (interview, class). hard=0: planner may move it.
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'task',      -- event|task|workout|meal|activity
  start TEXT,                              -- ISO local datetime; NULL = unscheduled task
  end TEXT,
  duration_min INTEGER,
  hard INTEGER NOT NULL DEFAULT 0,
  priority INTEGER NOT NULL DEFAULT 2,     -- 1 high .. 3 low
  deadline TEXT,                           -- for flexible tasks
  area TEXT,                               -- hyde_park|downtown|...
  location TEXT,
  status TEXT NOT NULL DEFAULT 'confirmed',-- proposed|confirmed|done|skipped
  source TEXT NOT NULL DEFAULT 'user',     -- user|planner
  ref_type TEXT, ref_id INTEGER,           -- link to place/recipe/interest
  notes TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS events_start ON events(start);

-- Explicit alarms ("wake me at 6:30 on Friday"). Hard alarms always win.
CREATE TABLE IF NOT EXISTS alarms (
  id INTEGER PRIMARY KEY, date TEXT NOT NULL, time TEXT NOT NULL, label TEXT, hard INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sleep_log (
  id INTEGER PRIMARY KEY, sleep_start TEXT NOT NULL, wake_target TEXT NOT NULL, reason TEXT, woke_at TEXT, rating INTEGER
);

-- Things you like: activities, cuisines, foods. Told in natural language.
CREATE TABLE IF NOT EXISTS interests (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'activity', -- activity|cuisine|food|dislike
  details TEXT,
  preferred_days TEXT,      -- e.g. "sat,sun" or "weekend"
  preferred_time TEXT,      -- morning|afternoon|evening
  duration_min INTEGER DEFAULT 120,
  per_week REAL DEFAULT 1,  -- desired frequency
  place_tag TEXT,           -- matches places.tags (e.g. "climbing")
  weight REAL DEFAULT 1.0,
  active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS places (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL, area TEXT NOT NULL,
  cuisine TEXT, price INTEGER, address TEXT, tags TEXT, notes TEXT, active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS recipes (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, staple INTEGER DEFAULT 0, calories INTEGER, protein_g INTEGER,
  time_min INTEGER, tags TEXT, ingredients TEXT, notes TEXT, active INTEGER DEFAULT 1
);

-- Calorie database (Trader Joe's frozen etc.). Per serving.
CREATE TABLE IF NOT EXISTS foods (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, brand TEXT, serving TEXT, calories INTEGER, protein_g INTEGER,
  frozen INTEGER DEFAULT 0, approx INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS food_log (
  id INTEGER PRIMARY KEY, date TEXT NOT NULL, meal TEXT, name TEXT NOT NULL, food_id INTEGER, recipe_id INTEGER,
  servings REAL DEFAULT 1, calories INTEGER, protein_g INTEGER
);

-- History + ratings for anything recommended (restaurant, recipe, activity).
CREATE TABLE IF NOT EXISTS history (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref_id INTEGER, name TEXT, date TEXT NOT NULL, rating INTEGER, notes TEXT
);

CREATE TABLE IF NOT EXISTS workouts (
  id INTEGER PRIMARY KEY, date TEXT NOT NULL, split TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'done',
  feel INTEGER, notes TEXT
);

-- Exercise library: everything in your plan plus anything you add while logging (autofill + LLM context).
CREATE TABLE IF NOT EXISTS exercises (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, split TEXT, muscle TEXT, note TEXT,
  sets INTEGER, uses INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now','localtime'))
);

-- Things to do around Chicago (feeds + curated evergreen list), refreshed daily.
CREATE TABLE IF NOT EXISTS discover (
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, ext_id TEXT, title TEXT NOT NULL, url TEXT, start TEXT, end TEXT,
  venue TEXT, address TEXT, area TEXT, category TEXT, description TEXT, months TEXT,
  hidden INTEGER DEFAULT 0, fetched_at TEXT, UNIQUE(source, ext_id)
);

-- Natural-language requests become proposals; nothing changes until you approve.
CREATE TABLE IF NOT EXISTS proposals (
  id INTEGER PRIMARY KEY, text TEXT, reply TEXT, actions TEXT NOT NULL, engine TEXT,
  status TEXT NOT NULL DEFAULT 'pending', created_at TEXT DEFAULT (datetime('now','localtime'))
);
"""

DEFAULT_SETTINGS = {
    "sleep_hours": 8.0,
    "fall_asleep_min": 15,
    "prep_min": 60,                 # wake this long before the first hard event
    "commute_downtown_min": 35,     # extra prep if first event is downtown
    "target_bedtime": "23:30",
    "latest_wake": "",              # optional cap ("09:30") so weekends don't drift; off = pure 8h
    "day_end": "23:00",             # planner won't schedule past this
    "home_area": "hyde_park",
    "workout_interval_days": 2,
    "workout_split": ["chest", "back", "legs", "shoulders_arms"],
    "workout_duration_min": 75,
    "workout_extra_min": {"legs": 20},   # legs day includes 20+ min hamstring stretch
    # [sets, exercise, note]
    "workout_plan": {
        "chest": [[3, "Flat bench", ""], [3, "Incline smith", ""], [2, "Pec deck", ""],
                  [2, "Lateral raise", "side delt · cable/dumbbell"]],
        "back": [[3, "Lat pulldown", ""], [3, "Upper back row", "flare arms"],
                 [2, "Lat-biased row", "elbows tucked, bicep up"], [2, "Rear delt", ""]],
        "legs": [[3, "Squat / press", ""], [3, "Leg extension", ""], [2, "Hamstring", ""], [2, "Calf", ""],
                 [0, "Stretch hamstrings", "20+ min"]],
        "shoulders_arms": [[3, "Shoulder press", "front delt"], [3, "Bicep", ""], [3, "Lateral raise", "side delt"],
                           [2, "Tricep", ""], [2, "Hammer curl", ""]],
    },
    "workout_time": "17:00",
    "gym": "",
    "body_weight_lb": 150,
    "protein_g_per_lb": 1.0,
    "calorie_target": 2400,
    "cook_days_per_week": 4,
    "new_recipe_every_days": 10,
    "staple_repeat_gap_days": 4,
    "lunch_window": ["12:00", "13:30"],
    "dinner_window": ["18:00", "20:00"],
    "llm_engine": "auto",           # auto|local|claude|rules
    "local_llm_url": "http://127.0.0.1:8000/v1",
    "local_llm_model": "Qwen3.6-35B-A3B-oQ4e-mtp",
    "claude_model": "claude-opus-5-5",
    "api_token": "",                # required for non-localhost requests (iPhone Shortcut)
}


# Additive migrations: (table, column, declaration). Applied on every start; existing data is untouched.
MIGRATIONS = [
    ("recipes", "main", "TEXT"), ("recipes", "steps", "TEXT"), ("recipes", "photo", "TEXT"),
    ("recipes", "photo_credit", "TEXT"), ("recipes", "servings", "INTEGER"),
    ("places", "menu_url", "TEXT"), ("places", "website", "TEXT"), ("places", "tier", "TEXT"),
    ("places", "rank_pos", "REAL"), ("places", "sample_rank", "INTEGER DEFAULT 0"),
    ("interests", "folder", "TEXT"), ("interests", "sample", "INTEGER DEFAULT 0"),
    ("history", "start", "TEXT"), ("history", "duration_min", "INTEGER"), ("history", "place", "TEXT"),
    ("history", "area", "TEXT"), ("history", "sample", "INTEGER DEFAULT 0"),
    ("sleep_log", "sample", "INTEGER DEFAULT 0"), ("workouts", "sample", "INTEGER DEFAULT 0"),
    ("foods", "category", "TEXT"),
    ("workouts", "detail", "TEXT"),          # JSON [{name, sets, note}] of what was actually done
    ("places", "lat", "REAL"), ("places", "lon", "REAL"),
    # "closed for winter break": hidden from suggestions until this date (reopens that day); FOREVER = until resumed
    ("interests", "paused_until", "TEXT"), ("interests", "pause_note", "TEXT"),
    ("places", "paused_until", "TEXT"), ("places", "pause_note", "TEXT"),
    ("places", "been", "INTEGER DEFAULT 0"),  # Letterboxd-style "I've been" without a dated visit
]
FOREVER = "9999-12-31"


def open_sql(day) -> str:
    """SQL condition: not paused on `day` (a date). Use in WHERE clauses on interests/places."""
    return f"(paused_until IS NULL OR paused_until <= '{day.isoformat()}')"


def migrate(conn) -> None:
    for table, col, decl in MIGRATIONS:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init(conn: sqlite3.Connection | None = None) -> None:
    own = conn is None
    conn = conn or connect()
    conn.executescript(SCHEMA)
    migrate(conn)
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, json.dumps(v)))
    if not get_setting(conn, "api_token"):
        import secrets
        set_setting(conn, "api_token", secrets.token_urlsafe(16))
    conn.commit()
    if own:
        conn.close()


def get_setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if row is None:
        return DEFAULT_SETTINGS.get(key, default)
    return json.loads(row["value"])


def set_setting(conn, key, value) -> None:
    conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, json.dumps(value)))


def settings(conn) -> dict:
    out = dict(DEFAULT_SETTINGS)
    for r in conn.execute("SELECT key, value FROM settings"):
        out[r["key"]] = json.loads(r["value"])
    return out


def rows(conn, sql, params=()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, params)]


def row(conn, sql, params=()) -> dict | None:
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None

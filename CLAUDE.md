# CLAUDE.md

This project has two parts:
1. **Room decor and alarm clock gift list:** `docs/ROOM_DECOR.md` (local only, git-ignored). The room photos are in `room layout/` as HEIC files (git-ignored); convert them with `sips -s format jpeg` to view.
2. **Planner app:** a local web app covering sleep, calendar, food and fitness. It's single-user and runs on the owner's Mac.

## Commands
```sh
./scripts/start.sh                     # server on :8765 (HOST/PORT env to override)
.venv/bin/pytest -q                    # unit tests (tests/test_core.py); keep them passing
PLANNER_DB=/tmp/x.db ./scripts/start.sh  # throwaway DB for experiments; never test against data/planner.db
./scripts/make_app.sh                  # builds ~/Applications/Planner.app: starts the server (nohup, logs to data/server.log) if needed, opens localhost
./scripts/install.sh / uninstall.sh    # LaunchAgent + sleepwatcher open-on-wake (the owner runs these, not you)
```
Python 3.12 in `.venv`, created with `/opt/homebrew/bin/python3.12`. System python3 is 3.9, so don't use it. Dependencies: FastAPI, uvicorn, anthropic (optional). The frontend is vanilla JS with no build step.

## Architecture (`app/`)
| file | role |
|---|---|
| `db.py` | SQLite schema, `DEFAULT_SETTINGS`, settings helpers. Times are **naive local ISO strings** (`YYYY-MM-DDTHH:MM`). |
| `timeutil.py` | parsing ("tomorrow", "9:30pm"), free-slot math |
| `sleep.py` | wake-time rule (8h, fixed-event deadline, hard alarms), LaMetric/webhook push |
| `scheduler.py` | `plan_day`, `find_slot`, `resolve_conflicts`, travel padding for non-home events |
| `fitness.py` | rotation as a **queue** (least recently trained split is next, so out-of-order sessions just move to the back), `log`/`unlog` (keep the day's workout block in sync: retitle on out-of-order, reopen on delete), exercise library (`exercises` table) and per-session `workouts.detail` JSON `[{name, sets, note, muscle?}]`, `parse_exercises` for the ask bar, frequency-adaptation suggestions |
| `geo.py` | exact branch lookup via OpenStreetMap Nominatim (no key, ≤1 req/s, generic User-Agent, sends only the place name): ranks results by distance to the place's area (`AREA_CENTER`), auto-saves when one is within 3.5 km, otherwise the drawer lets the owner pick. Background fill after approvals/new places/startup |
| `taste.py` | taste map: two axes (light→rich, mild→bold) like a whisky flavour map; hand-set `CUISINE_XY`, weighted by Beli scores, visits, recipe ratings/repeats and stated likes; monthly trail + shrinking uncertainty ring |
| `food.py` | cook vs. out, recipe and restaurant scoring, protein targets, area proximity (`NEARBY`) |
| `activities.py` | folders (`auto_folder`), `learned()` habits from history (time/days/length/place), suggestions for free slots, `overview()` |
| `rank.py` | Beli-style restaurant ranking: tiers liked 6.7–10 / fine 3.4–6.6 / disliked 0–3.3, linear by `rank_pos` within a tier |
| `stats.py` | Sleep chart math (duration, RISE-style debt, WHOOP-style consistency, cycles) and fitness (weekly sets per muscle from what was logged, the plan otherwise; a muscle picked in the exercise library overrides keyword matching) |
| `recipes.py` | photo upload (base64 → `sips` → `data/uploads`), TheMealDB "similar dish" photo lookup, AI recipe drafts (review before save) |
| `discover.py` | Around Chicago: UChicago LiveWhale JSON, CPL (Socrata), Art Institute API, Choose Chicago (crawl-delay 20s) + `CURATED` seasonal list; daily background refresh |
| `sample.py` | flagged sample history (`sample=1`, `places.sample_rank=1`): load/clear never touches user rows |
| `actions.py` | **the only write path** for natural language and the planner: action dicts → proposals → approve → `apply` |
| `nlp.py` | text → actions. Engines: `local` (oMLX), `claude`, `rules` (regex). The JSON schema lives here. |
| `server.py` | FastAPI routes. Localhost is trusted; anything else needs the `X-Token` header or `?token=` matching `settings.api_token`. |
| `seed.py` | starter places, Trader Joe's foods (approximate numbers) and suggested recipes. `run()` once (`seeded` flag). `enrich()` runs at every start and only fills blanks: recipe details, food categories, activity folders, `PLACE_FIXES` / `NEW_PLACES` (verified Dec 2026). |
| `static/` | `index.html`, `style.css`, `js/` ES modules (no build): `core.js` (api, drawer, tooltip, nav), `ask.js` (the **ask bar** — the owner's "tell me what's going on" box — dictation with an AnalyserNode level ring, proposals), `charts.js` (SVG charts drawn at real pixel width), `pages/*.js` (one per tab). Tabs: Today, Week, Sleep, Fitness, Food, Activities (`#likes` is an alias), Settings. Deep links: `#food?recipe=ID`, `#food?place=ID`, `#activities?interest=ID`. |

### Design rules
- **Approve before anything changes.** Natural language and auto-planning only create `proposals`; `actions.approve` applies them. One-click UI actions such as rating, done, skip and quick log go through `/api/actions` directly, because the click is the approval.
- Adding a capability usually means: a new type in `ACTION_TYPES`, plus fields in `ACTION_FIELDS` and the nlp schema, plus a branch in `actions.describe` and in `actions.apply`, plus a line in the nlp `SYSTEM` prompt, plus a rules-parser pattern if it's common.
- Temporary closures ("Doc Films is closed for winter break") are `pause` / `resume` actions: `paused_until` (the reopening day, `db.FOREVER` = until reopened) + `pause_note` on interests and places. Suggestion queries filter with `db.open_sql(day)`. `set_setting` with an unknown key is dropped in `expand` with a warning.
- Calendar blocks open `static/js/event.js` (drawer: done/remove/restore, edit via `PATCH /api/events/ID`, which settles conflicts like a move). Restaurants: `places.been` = Letterboxd-style "been" without a dated visit (`POST /api/places/ID/been`, `been` action); visits take a date; ranking compares only against your own rankings (`rank.own_to_full_index`), samples never.
- Fixed (`hard=1`) events never move automatically. Flexible ones get moved by `resolve_conflicts`, both when a proposal is created and again at approval.
- Priority when filling a day: fixed events, then tasks (by deadline), then workout, then dinner, then fun.
- UI: minimal, tabular, little text. The owner explicitly asked for "minimal yet informative, no overbearing text".
- Color = kind, everywhere (CSS `--k-*`, validated palette): workout blue, activity orange, meal aqua, task yellow, sleep violet; fixed events are neutral ink. Text never wears the series color. Charts follow the dataviz rules: thin rounded marks, a dashed labeled reference line, hover tooltips (`data-tip`), no dual axes, and a "sample data" badge in-figure while sample rows exist.
- The command band (nav + ask bar + proposals) is sticky and visually separate from the content. Sizes are in rem, and the root font scales with viewport width (the owner uses a 1440p monitor).
- Sample data is tagged everywhere with the striped `.sample` pill (rows, tiles, drawers) plus one banner line under the band (`#sample-banner`). Anything the owner edits or claims gets `sample=0` and survives Clear; Reload never duplicates an activity they already have.
- Workout events, fitness logs and Today must agree: logging marks the day's block done (retitled if a different split was done), deleting a session reopens it (`fitness.unlog`, also via `DELETE /api/data/workouts/ID`), Today's ↺ undoes both, and `seed.enrich` repairs stale done blocks with no session.
- Network calls (discover feeds, geocoding) are off under pytest and with `PLANNER_NO_FETCH=1`. CSS has a global `[hidden]{display:none!important}`; keep it, since components set `display` on forms that toggle `hidden`.
- Schema changes are additive: add to `db.MIGRATIONS` (ALTER TABLE ADD COLUMN), never drop. Back up `data/planner.db` before running anything against it.

## Local LLM (oMLX)
- oMLX.app serves an OpenAI-compatible API at `http://127.0.0.1:8000/v1`. Model ids have **no org prefix**: `Qwen3.6-35B-A3B-oQ4e-mtp` (the default: fast MoE, thinking off) and `Qwen3.8-27B-MTPLX-Optimized-Speed` (slower, more careful).
- The API key is read from `$OMLX_API_KEY` or `~/.omlx/settings.json` (`auth.api_key`). Never print or log it.
- Requests use `response_format: json_schema`. If the server returns 400/422, the code retries asking for plain JSON.
- Don't keep both models loaded; on 48 GB they don't fit together. The first request after launch takes about 60s to load the model, then 8–15s per request.
- Claude engine: `anthropic` SDK, `claude-opus-5-5`, effort low, structured output, server-side `fallbacks: "default"`. It's only used if credentials exist.

## Known gaps / next steps
- **Alarm clock hardware isn't bought yet.** The LaMetric adapter (`sleep._lametric_set_alarm`) is written against the documented local API but **untested on a real device**. It's also unverified whether "wake with radio" plays the selected custom birdsong stream.
- The Shortcut flow (`docs/IPHONE_SHORTCUT.md`) needs the Mac awake at bedtime. A Raspberry Pi could host the server and clock instead.
- No Google or Apple Calendar import yet. There's only an `.ics` export feed (`/api/calendar.ics`). Importing class schedules would be the next big win.
- "Intelligence" is heuristic scoring with history, ratings and recency. Activities now learn usual time of day, days, duration and place from history (`activities.learned`). Recurring events (classes every Tue/Thu) aren't modeled yet.
- Sample data is loaded in the owner's DB (Dec 14 2026). The owner can clear it in Settings. Backups: before v2 `data/planner.db.bak-2026-12-14`, before v3 (workout detail, exercises, place lat/lon) `data/planner.db.bak-2026-12-14-v3`. Before the pause columns: `data/planner.db.bak-2026-12-15-pause`. Before `places.been`: `data/planner.db.bak-2026-12-15-been`.
- A place named in an interest's `details` ("prefers First Ascent Block 37") beats one learned from history.
- Dictation needs a secure origin: the owner opened the app at `http://<mac>.local:8765`, where browsers hide speech/mic. Use `http://localhost:8765` on the Mac; the mic button explains this and links there.
- Taste-map coordinates (`taste.CUISINE_XY`) are judgment calls, labeled as such in the UI.
- Recipe photos: 4 of the 6 seed recipes have TheMealDB "similar dish" photos, hotlinked and credited. The owner can upload their own (HEIC works, converted with `sips`).
- Beli tier bands are an assumption (thirds of 0–10). Beli doesn't publish its formula.
- Sleep debt weights are an approximation of RISE (last night 15%, decaying r=0.85 over 14 nights), labeled "approximate" in the UI.
- The workout split lives in settings: `workout_plan` (split → `[sets, exercise, note]`, editable in Settings) and `workout_extra_min` (legs +20 for the hamstring stretch). The owner calls shoulders/arms "Sharms". Sessions now log sets per exercise (no weight/reps yet); sets per muscle come from logged detail, falling back to the plan (`stats.EXERCISE_MUSCLES`). At every-other-day frequency each muscle gets about 6–10 sets a week, which is below the 10–20 band. Worth raising with the owner.
- Body weight, protein per lb and the calorie target live in Settings (the owner's real values are in their DB, not in code or docs). The calorie target hasn't been confirmed against their goal.
- Restaurant seed data should be verified (closures). Trader Joe's nutrition numbers are approximate.
- Git repo (GitHub). `data/`, `room layout/` and the personal gift list are git-ignored: never commit the DB, logs, uploads or room photos. Commit only when the owner asks. Screenshots in `docs/screenshots/` come from a throwaway sample-only DB (`scripts/screenshots.py`), never the real one.

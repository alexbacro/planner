# Planner

A local-first daily planner for **sleep, schedule, food and fitness**, built for one person and running on their Mac. You tell it what's going on in plain English ("interview friday 9am downtown", "did chest, felt 2/5", "Doc Films is closed for winter break") and it proposes changes. **Nothing changes until you approve it.**

![Today](docs/screenshots/today.png)

<sub>All screenshots use the built-in sample data (every sample item is tagged SAMPLE). They're regenerated from a throwaway database with `scripts/screenshots.py`.</sub>

## Why it exists
Most planners make you fill in forms. This one is built around a single box at the top, the **ask bar**: type or dictate what happened or what's coming, and a local language model turns it into a short list of proposed changes you tick and approve. The planner then fits the rest of the day around your fixed commitments: when to wake up, when to work out, what to cook or where to eat, and something fun for the free time.

**Design rules it sticks to**
- **Approve before anything changes.** Natural language and auto-planning only ever create proposals. One-click actions (✓ done, rate, log) count as approval.
- **Local and private.** One SQLite file on your Mac. The language model runs locally (oMLX serving Qwen), with an offline phrase parser as the fallback. Your data stays on the machine unless you opt into the Claude engine (see [Privacy](#privacy)).
- **Fixed events never move.** Flexible ones are shuffled around them, with travel time padded for anything away from home.
- **Minimal, tabular, little text.** Color always means kind: workout blue, activity orange, meal aqua, task yellow, sleep violet. Charts follow a small dataviz rulebook: thin marks, a labeled reference line, hover tooltips, no dual axes.

## Tour

### Ask bar → proposals
![Ask bar](docs/screenshots/ask-bar.png)

| You type | It proposes |
|---|---|
| `interview friday 9am downtown` | A fixed event. Tonight's alarm moves earlier to allow for getting ready and travel. |
| `need ~4h on thesis before thursday` | A task split into 2 × 2h sessions that the planner fits into free time |
| `wake me at 6:30 friday` | A hard alarm that overrides the 8-hour rule |
| `I like bouldering, weekend afternoons, ~2h, First Ascent in the Loop` | An interest, suggested on free weekend afternoons at that gym |
| `I love thai, I hate mushrooms` | A cuisine boost and a filter |
| `had TJ's butter chicken for lunch` | A food log entry with calories and protein (from the database, or estimated) |
| `did back, added 3x face pulls (rope)` | Back logged with your plan plus the extra exercise |
| `add cable flys to chest day, 3 sets, slow negatives` | A new exercise in the Chest plan and the autofill list |
| `Doc Films is closed for winter break` | Pauses that activity and place, so suggestions skip it until it reopens |
| `I've been to Medici on 57th` | Marks a restaurant as tried, Letterboxd-style, without a dated visit |

The mic button records with a live level ring and waveform. Browsers only allow the mic on `localhost` or https, so open `http://localhost:8765` on the Mac.

### Week, with editable events
![Week](docs/screenshots/week.png)
Click any block to mark it done, remove it, or edit it in place (title, date, time, fixed, place, notes). Moving an event pushes flexible plans out of the way and warns about overlaps with fixed ones.

![Event drawer](docs/screenshots/event-drawer.png)

### Sleep
![Sleep](docs/screenshots/sleep.png)
Wake time = bedtime + 15 min + 8 h, pulled earlier by a fixed morning event (time to get ready, plus travel if it's downtown). Hard alarms always win. Charts: sleep windows (WHOOP-style), hours vs. goal with a 7-night average, sleep debt (RISE-style, labeled approximate), consistency, and tonight's 90-minute cycles. An iPhone Shortcut ([docs/IPHONE_SHORTCUT.md](docs/IPHONE_SHORTCUT.md)) starts sleep mode, and the planner can set a LaMetric clock's alarm.

### Fitness
![Fitness](docs/screenshots/fitness.png)
A Chest → Back → Legs → Shoulders/Arms rotation kept as a **queue**: the least recently trained split is always next, so a session done out of order just moves to the back. Log sets per exercise, add new exercises with notes (they autofill later and the language model learns their names), and see weekly sets per muscle against the 10–20 growth band. Logging marks the day's workout block done, and deleting a session reopens it.

### Food
![Restaurants](docs/screenshots/restaurant-drawer.png)
Cook vs. eat out from a cook-nights-per-week goal and where you'll be at dinner. Recipes favor staples, avoid repeats, and lean high-protein on workout days. Restaurants are ranked **Beli-style**: pick liked / fine / didn't like, then answer a few "which was better?" questions to land on a 0–10 score. Comparisons are only against places you ranked yourself, never sample data. New places find their exact branch via OpenStreetMap. There's a **Been** toggle, visits with dates, and a quick log for packaged foods with portions ("8 potstickers").

![Taste map](docs/screenshots/taste-map.png)
The **taste map** places your eating on light↔rich and mild↔bold axes, like a whisky flavour map, weighted by your ranks, visits and recipes. A dashed trail shows how it moves month to month.

### Activities
![Activities](docs/screenshots/activities.png)
Activities are sorted into folders automatically. The planner learns your usual days, time of day, length and place from what you log, and anything you state explicitly wins. **Around Chicago** refreshes daily from UChicago Events, Chicago Public Library, the Art Institute and Choose Chicago, plus a curated seasonal list. **Plan** turns any item into a proposal.

<details><summary>Light mode</summary>

![Today, light](docs/screenshots/today-light.png)
</details>

## How it's built
- **Backend:** Python 3.12, FastAPI, SQLite. Times are naive local ISO strings. Schema changes are additive migrations only.
- **Frontend:** vanilla JS ES modules and hand-drawn SVG charts. No build step, no framework.
- **Language:** text → JSON actions under a strict schema, from one of three engines: local oMLX (default: Qwen 3.6 35B-A3B MoE, structured output), Claude (optional, if credentials exist), or a regex parser that works offline. Every action goes through one write path (`app/actions.py`): parse → proposal → approve → apply.
- **Planning:** heuristic scoring over history, ratings, recency and learned habits. Fixed events first, then tasks by deadline, then workout, dinner and fun.

| Module | Role |
|---|---|
| `app/actions.py` | The only write path for natural language and the planner |
| `app/nlp.py` | Text → actions: schema, prompt, engines, offline rules |
| `app/scheduler.py` | `plan_day`, free slots, conflict resolution, travel padding |
| `app/sleep.py` | Wake-time rule, hard alarms, LaMetric / webhook push |
| `app/fitness.py` | Rotation queue, logging, exercise library |
| `app/food.py`, `rank.py`, `taste.py`, `geo.py` | Meals, Beli-style ranking, taste map, branch lookup |
| `app/activities.py`, `discover.py` | Learned habits, suggestions, Chicago event feeds |
| `app/stats.py` | Sleep and fitness chart math |
| `app/static/` | `index.html`, `style.css`, `js/` (one module per page) |

[CLAUDE.md](CLAUDE.md) has the detailed architecture notes and conventions.

## Running it
macOS with Homebrew Python 3.12:
```sh
./scripts/start.sh              # http://localhost:8765 (creates .venv on first run)
./scripts/make_app.sh           # or build ~/Applications/Planner.app: double-click to start + open, ⏻ in the app to quit
./scripts/install.sh            # optional: start at login and open on first wake each morning (Homebrew sleepwatcher)
.venv/bin/pytest -q             # tests
PLANNER_DB=/tmp/demo.db ./scripts/start.sh   # throwaway database
```
For full natural language, run oMLX (a local OpenAI-compatible server on Apple Silicon) with a Qwen model. Without it, the offline parser handles the common phrasings. The starter restaurants, gyms and recipes are Hyde Park / Chicago specific and meant to be edited. Settings → Load sample data fills the charts with clearly tagged made-up history.

## Privacy
- Your data lives in `data/planner.db` and never leaves your Mac. `data/` is git-ignored, so the database, logs and uploaded photos are never committed.
- Network calls are limited to public sources: event feeds, OpenStreetMap branch lookup (it sends only the place name, with a generic User-Agent), and TheMealDB dish photos. All are off under tests and with `PLANNER_NO_FETCH=1`.
- If you switch the language engine to Claude, what you type in the ask bar (plus upcoming event titles and known names for context) is sent to Anthropic's API. The default local engine sends nothing.
- Anything on your Wi-Fi other than localhost needs the API token from Settings.
- Screenshots in this repo come from a throwaway database with sample data only.

## Status
A working personal tool, built in two days in December 2026 and in daily use. See the [development log](docs/DEVLOG.md) for how it got here. Known gaps:
- The LaMetric clock adapter is written against the documented local API but untested on hardware.
- There's no calendar import yet (only an `.ics` export feed).
- Recurring events (classes every Tue/Thu) aren't modeled.
- Nutrition numbers for packaged foods are approximate.

Built with [Claude Code](https://claude.com/claude-code) as a pair programmer.

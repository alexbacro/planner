# Development log

How the planner went from a one-paragraph request to a daily-use tool in about two days, built in conversation with [Claude Code](https://claude.com/claude-code). Each round follows the same loop: I use the app, write down what feels wrong (often with screenshots), and the next round fixes it. Times are Chicago time.

The git history starts at the end of this log. Earlier rounds weren't under version control, so this file is the record of how it got here.

---

## Day 1: Monday, Dec 14, 2026

### ~3 am: Kickoff and the overnight build (v1)
The original request had two parts: plan my room decor (with a smart alarm clock as the top priority), and build a daily routine app covering **sleep, fitness, calendar and food**. Two hard requirements: a widget that starts sleep mode and sets an alarm ~8 hours later, and "hard" alarms for fixed commitments. The build ran unattended overnight, with the Mac kept awake by `caffeinate`.

What existed by morning:
- **Stack:** FastAPI + SQLite + vanilla JS modules, no build step. It runs on `localhost:8765` and opens itself on the first wake each morning (LaunchAgent + sleepwatcher).
- **One write path.** Every change from natural language or the auto-planner becomes a *proposal* (`actions.py`) that I approve. This rule never changed.
- **Natural language:** the local Qwen model through oMLX (OpenAI-compatible API, JSON-schema output), a regex fallback for offline use, and Claude as an optional engine.
- **Sleep:** wake = bedtime + 15 min + 8 h, pulled earlier by a fixed morning event (prep time + travel). Hard alarms always win. An iPhone Shortcut calls `POST /api/sleep/start`, and an adapter can push the alarm to a LaMetric TIME clock (written against its documented local API, not yet tested on hardware). There's also an `.ics` export feed.
- **Scheduler:** `plan_day` fills free time in priority order (fixed events → tasks by deadline → workout → dinner → fun). Flexible events move out of the way of fixed ones, with travel padding for anything away from Hyde Park.
- **Seed data:** Hyde Park / Chicago restaurants, Trader Joe's frozen foods (approximate nutrition), starter recipes.

### ~1 pm: First look
I gave my body stats and my actual workout split (Chest / Back / Legs / "Sharms"). The split moved into an editable `workout_plan` setting, with leg day +20 min for a hamstring stretch, and protein set to 1 g per lb of body weight. I also asked how to start the app and about the Firefox speech-recognition prompt.

### ~1:35 pm: Round 2 of notes (v2)
A long running list of notes, page by page, became v2:
- **Dictation** felt clunky. It got a Discord-inspired live level ring and waveform (Web Audio `AnalyserNode`), and the unexplained back arrow went away. The mic also explains when the page origin is insecure (`.local` over http), because browsers hide speech there, and links to `localhost`.
- **Today:** tiles link to their pages (Woke → Sleep, Workout → Fitness, Protein → Food). "Tonight" now means the time to be in bed to get the full sleep goal.
- **Week:** sized in rem with a root font that scales with viewport width, so it reads well on a 1440p monitor. The meaningless icons next to each date were removed. Color now marks kind (workout blue, activity orange, meal aqua, task yellow).
- **Command band:** the ask bar is visually separate from the content but stays as a sticky throughline across pages.
- **Sleep:** sample history, plus charts modeled on how sleep apps visualize data. Sleep windows (WHOOP-style), hours vs. goal, sleep debt (RISE-style, labeled approximate), consistency, tonight's 90-minute cycles.
- **Fitness:** sample workouts, a consistency calendar, weekly sets per muscle, sessions per week, how sessions felt.
- **Food:** recipes grouped by main protein with a detail drawer (tags, ingredients, steps, rating, notes, photo upload or a "similar dish" photo). Restaurants grouped by area with a map, menu link, rating and visit frequency, and **Beli-style ranking**: pick liked / fine / didn't like, then head-to-head comparisons.
- **Activities:** automatic folders that you can override, habits learned from history (time of day, days, length, place), locations, and **Around Chicago**, a daily check of UChicago Events, Chicago Public Library, the Art Institute and Choose Chicago (respecting its 20 s crawl delay) that deliberately ignores my tastes.
- **Settings:** hover any preference for a short explanation.
- All charts follow a small dataviz rulebook: thin rounded marks, a dashed labeled reference line, hover tooltips, no dual axes, validated colors, and a "sample data" badge in the figure while sample rows exist.

### ~3 pm: Round 3 of notes (v3)
- **Bug:** I logged a Chest session, deleted it, and Today still showed Chest day crossed out. Workout logs, calendar blocks and Today now stay in sync: logging marks the block done, deleting reopens it (`fitness.unlog`), Today's ↺ undoes both, and a startup repair fixes stale done blocks.
- **Logging redesign:** split tabs preview without logging, and there's a dedicated Log button. The rotation became a **queue** (least recently trained split is next), so out-of-order sessions just work. Sets per exercise, plus a ＋ to add an exercise with notes. Those go into an exercise library that autofills and that the language model learns, and the ask bar can log specific exercises too.
- **Recent sessions** expand to show what was done.
- **Food:** clarified "log it" vs. "Made it today" (servings picker). Clearer sample labels, especially on restaurants. A tag menu with add-new, a clickable price, address autofill. Grab & go portions ("8 potstickers").
- **Exact branches:** "Small Cheval" should mean the Hyde Park one. Added OpenStreetMap Nominatim lookup ranked by distance to the restaurant's area; it auto-saves within 3.5 km and otherwise lets me pick.
- **Taste map:** I asked how people visualize taste. The answer was a whisky-style flavour map with two axes (light↔rich, mild↔bold), weighted by my rankings, visits, recipe ratings and stated likes, with a monthly trail and a shrinking uncertainty ring.
- Activities: sample items labeled, and a stated preference (bouldering at First Ascent Block 37) beats one learned from history.

### ~3:30 pm: Make it an app
- `scripts/make_app.sh` builds `~/Applications/Planner.app`, which starts the server if needed and opens the page.
- Hovering the `$`–`$$$$` price signs shows a rough price range.
- A **⏻ Quit** button stops the server (localhost only).

38 tests at the end of day 1.

---

## Day 2: Tuesday, Dec 15, 2026

### Morning
Worked on the decor half of the project: a taste profile from the room photos and a plan for hanging three framed posters. That part is personal and not in this repository.

### ~1:50 pm: Live bug fixing from real use
I used the app for real and reported bugs as they came up:

1. **"Internal server error" after an ask-bar message.** The message itself was fine. The Today page crashed right after it, formatting the star rating of a restaurant that had a visit but no rating (`★None`). Fixed, with a regression test.
2. **"Doc Films is closed for winter break"** had nowhere to go, so the model invented a setting called `doc_films_status`. Added **pause / resume** actions: `paused_until` (the reopening day, or until reopened) and a note on activities and places. Suggestions and restaurant picks skip anything paused, the UI shows a ⏸ tag with a reopen button, and `set_setting` now drops made-up keys with a warning.
3. **The restart didn't take.** The running server predated the Quit button, so ⏻ got a 404 and the old code kept serving. A one-time manual restart fixed it.
4. **"Remove 7".** Removing Doc Films from today produced a proposal called "Remove 7" that then failed with "couldn't find '7'". The model had put the event's id in the title field. Bare numbers now resolve as ids, and pausing something also clears blocks the planner had already scheduled for it.
5. **Events should be editable in place.** Clicking a calendar block used to jump to another tab. It now opens a drawer: done / remove / restore, plus title, date, time, fixed, place and notes. Saving goes through `PATCH /api/events/ID`, which settles conflicts the same way a move does.
6. **Restaurants:**
   - Log a visit now takes a date.
   - New Letterboxd-style **Been** marker (been there, no dated visit).
   - Ranking compares only against restaurants I've ranked myself, never the samples, and no longer logs a visit unless asked.
   - "I've been to X" works in the ask bar.
7. **Browser cache.** The new drawer didn't show up because the browser kept the old JS modules. Pages and static files are now served with `Cache-Control: no-cache` (ETags keep that cheap).
8. **Been as a toggle, visits removable.** Been is now one button, like Letterboxd's Watch → Watched. Each visit gets a hover-only ✕. Found and fixed along the way: adding a place twice created a duplicate, so it now updates the existing one.

Each fix was checked with a pytest regression test, a run against a copy of the real database, and a headless-browser click-through with screenshots (light and dark).

### ~2:45 pm: Preparing it for GitHub
- **Privacy audit.** The real database, logs, uploads and room photos stay git-ignored. Removed my Mac's hostname from the docs and my body stats from the docs and defaults.
- `scripts/screenshots.py` regenerates every screenshot from a throwaway database holding only starter and sample data.
- Screenshots exposed one more gap: the offline parser didn't understand "need ~4h on my essay before thursday". Fixed, with a test.
- Wrote the README and this log.

**45 tests** at the first commit.

---

## What I'd do next
- Calendar import (class schedules) and recurring events.
- Test the LaMetric adapter on a real clock once it arrives.
- Weight and reps in workout logs, and a conversation about whether every-other-day training gives each muscle enough weekly volume.
- Move the server to a Raspberry Pi so the bedtime Shortcut works when the Mac is asleep.

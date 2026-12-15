# Development log

How this went from a 3 a.m. idea to something I actually use, in about two days. I built it with [Claude Code](https://claude.com/claude-code) doing most of the typing. My job was the ideas, the opinions, and finding the bugs by using it. The loop every round was the same: use the app, write down everything that annoys me (usually with screenshots), and hand over the list. Times are Chicago time.

The git history only starts at the end of this log, because I didn't think to use version control until I wanted to show it to people. So this file is the record of everything before that.

---

## Day 1: Monday, Dec 14, 2026

### ~3 am: Kickoff
I couldn't sleep, so naturally I decided to build an app to fix my sleep. I'd been sitting on the idea for a while: one planner covering **sleep, fitness, my calendar and food**, where I just tell it what's going on and it figures out the rest. The two things I cared about most: a widget I tap at bedtime that sets an alarm about 8 hours out, and "hard" alarms for things I can't be late to.

I wrote the request, set the Mac to stay awake with `caffeinate`, and finally went to bed. The planner was built overnight. I got about as much sleep as you'd expect from someone starting a sleep app at 3 a.m.

What was waiting for me in the morning:
- **Stack:** FastAPI + SQLite + vanilla JS modules, no build step. It runs on `localhost:8765` and opens itself the first time I wake the Mac each morning (LaunchAgent + sleepwatcher).
- **One rule above all:** nothing changes without my approval. Every change from natural language or the auto-planner becomes a *proposal* (`actions.py`) that I approve. That rule survived every round after this.
- **Natural language:** a local Qwen model through oMLX (OpenAI-compatible API, JSON-schema output), a regex fallback for when it's not running, and Claude as an optional engine.
- **Sleep:** wake = bedtime + 15 min + 8 h, pulled earlier by a fixed morning event (time to get ready, plus travel). Hard alarms always win. An iPhone Shortcut calls `POST /api/sleep/start`, and an adapter can set the alarm on a LaMetric TIME clock. That adapter is written against the documented API and untested, because I don't own the clock. There's also an `.ics` export feed.
- **Scheduler:** `plan_day` fills free time in priority order: fixed events, then tasks by deadline, workout, dinner, fun. Flexible things move out of the way of fixed ones, with travel time padded for anything outside Hyde Park.
- **Starter data:** Hyde Park and Chicago restaurants, Trader Joe's frozen foods (nutrition approximate), and some recipes.

### ~1 pm: First look
I gave it my real workout split: Chest / Back / Legs / "Sharms", which is shoulders and arms, and yes, that's what I call it. The split became an editable plan with 20 extra minutes on leg day for a hamstring stretch, and protein set to 1 g per lb of body weight. Then I asked how to start the app, which is a humbling question to ask about software you own.

### ~1:35 pm: Round 2 of notes (v2)
I spent the afternoon clicking around and keeping a running list of complaints, page by page. It became v2:
- **Dictation** felt clunky. I asked for something like Discord's speaking indicator and got a live level ring plus a waveform (Web Audio `AnalyserNode`). A mysterious back arrow that did nothing went away. The mic also explains why it won't work on an insecure origin (`.local` over http, where browsers hide speech) and links to `localhost` instead.
- **Today:** tiles link to their pages (Woke → Sleep, Workout → Fitness, Protein → Food). "Tonight" now shows when I need to be in bed to get my full sleep. Before, it said something I couldn't decode.
- **Week:** it looked tiny on my 1440p monitor, so everything is now sized in rem with a root font that scales with the window. Some icons next to each date that did nothing when clicked are gone. Color now means kind: workout blue, activity orange, meal aqua, task yellow.
- **Command band:** the ask bar is visually separate from the page content but stays pinned at the top of every page.
- **Sleep:** sample history, and charts based on how sleep apps actually show data. Sleep windows (WHOOP-style), hours vs. goal, sleep debt (RISE-style, labeled approximate because RISE doesn't publish its formula), consistency, and tonight's 90-minute cycles.
- **Fitness:** sample workouts, a consistency calendar, weekly sets per muscle, sessions per week, and how sessions felt.
- **Food:** recipes grouped by main protein, each opening a drawer with tags, ingredients, steps, my rating, notes, and a photo (upload my own, or a "similar dish" stand-in). Restaurants grouped by area with a map, menu link, rating and how often I go. Plus **Beli-style ranking**: say whether you liked it, then answer head-to-head "which was better?" questions.
- **Activities:** automatic folders I can override, habits learned from history (time of day, days, length, place), locations, and **Around Chicago**, a daily pull of UChicago Events, Chicago Public Library, the Art Institute and Choose Chicago. It deliberately ignores my tastes, because otherwise I'd never do anything new.
- **Settings:** hover over any preference for a short explanation of what it does.
- All charts follow a small dataviz rulebook: thin rounded marks, a dashed labeled reference line, hover tooltips, no dual axes, colors checked for colorblind safety, and a "sample data" badge on any chart that includes fake rows.

### ~3 pm: Round 3 of notes (v3)
- **First real bug.** I logged a Chest session, deleted it, and Today kept showing Chest day crossed out, as if I'd done it. Flattering, but wrong. Workout logs, calendar blocks and Today now stay in sync: logging marks the block done, deleting reopens it, Today's ↺ undoes both, and a repair at startup fixes stale ones.
- **Logging redesign.** Clicking a split now previews it without logging, and there's a dedicated Log button. The rotation became a **queue**, so the split I've neglected longest is always next and doing workouts out of order just works. I can set sets per exercise and add new exercises with notes using ＋. Those go into a library that autofills and that the language model learns, so "did back, added face pulls" works from the ask bar.
- **Recent sessions** expand to show what I actually did.
- **Food:** "log it" vs. "Made it today" is clearer (Made it today asks how many servings). Sample restaurants are labeled much more obviously. Editing got a tag menu, a clickable price and address autofill. Grab & go asks for an amount ("8 potstickers") instead of assuming one serving of everything.
- **Exact branches.** "Small Cheval" should mean the one down the street, not one across town. Places now get looked up on OpenStreetMap and ranked by distance to their area. It saves automatically when one is close enough, and otherwise lets me pick.
- **Taste map.** I asked whether anyone has visualized taste. The answer was a whisky flavour map: two axes (light↔rich, mild↔bold), weighted by my rankings, visits, recipe ratings and stated likes, with a monthly trail and an uncertainty ring that shrinks as I eat more. Placing every cuisine on those axes is a judgment call, and the app says so.
- **Activities:** sample items are labeled, and a preference I state (bouldering at First Ascent Block 37) beats whatever it learned from history.

### ~3:30 pm: Make it an app
Typing terminal commands every morning got old fast.
- `scripts/make_app.sh` builds `~/Applications/Planner.app`, which starts the server if it isn't running and opens the page.
- Hovering the `$`–`$$$$` signs shows a rough price range.
- A **⏻ Quit** button stops the server. I asked for it right after learning that closing the tab doesn't actually stop anything.

38 tests at the end of day 1.

---

## Day 2: Tuesday, Dec 15, 2026

### ~1:50 pm: Live bug fixing
The first day of using it for real, which went about as well as first days usually go:

1. **"Internal server error"** after telling the ask bar that Doc Films was closed. My message was fine. The Today page crashed right after it while formatting the star rating of a restaurant I'd visited but not rated (`★None`). Fixed, with a regression test.
2. **"Doc Films is closed for winter break"** had nowhere to go, so the model made up a setting called `doc_films_status`. Creative, but useless. I added **pause / resume**: an activity or place can be marked closed until a date, or until I reopen it. Suggestions skip it, it gets a ⏸ tag with a reopen button, and the model can't invent settings anymore.
3. **The fix didn't show up.** The server running on my Mac predated the Quit button, so clicking ⏻ just got a 404 and the old code kept running. It had to be restarted by hand once.
4. **"Remove 7".** I asked it to remove Doc Films from today and got a proposal titled "Remove 7". Approving it returned "couldn't find '7'". The model had put the event's ID where its name was supposed to go. Bare numbers now count as IDs, and pausing something also clears anything the planner had already scheduled for it.
5. **Editing events in place.** Clicking a calendar block used to jump to a different tab, which felt clunky. It now opens a side drawer with done / remove / restore, plus title, date, time, fixed, place and notes. Moving an event shifts flexible plans out of the way, same as any other move.
6. **Restaurants:**
   - Logging a visit only allowed today. It now takes a date.
   - Ranking a new restaurant against made-up sample restaurants was weird. Comparisons now only include places I've ranked myself.
   - I wanted to say I've been somewhere without logging a specific visit, the way Letterboxd lets you mark a film as watched without writing a review. That's now **Been**. "I've been to X" works from the ask bar too.
7. **The drawer still wasn't there.** My browser had cached the old JavaScript. Pages are now served with `Cache-Control: no-cache`, so updates actually show up.
8. **Been as a real toggle.** My first version was a checkbox with a separate undo button. Now it's one button: click for Been, click again to undo, like Letterboxd's Watch → Watched. Visits got a small ✕ that only appears on hover. Along the way I found I'd added Jets Pizza twice, so adding a place that already exists now updates it instead.

Every fix got a regression test, a run against a copy of my real database, and a headless-browser click-through with screenshots in light and dark mode.

### ~2:45 pm: Getting it ready for GitHub
- **Privacy check.** My actual database, logs and uploaded photos stay out of the repo. My Mac's hostname (it contains my name) and my body stats were scrubbed from the docs and defaults.
- `scripts/screenshots.py` regenerates every screenshot from a throwaway database with only starter and sample data, so none of my real nights out (or nights in) are on display.
- Taking the screenshots exposed one more gap: the offline parser didn't understand "need ~4h on my essay before thursday", which happens to be an example in the README. Fixed, with a test.
- Wrote the README and this log.

**45 tests** at the first commit.

---

## What's next
- Calendar import (class schedules) and recurring events. Typing in my classes one by one is not the dream.
- Test the LaMetric adapter on a real clock, once I have one.
- Weight and reps in workout logs. Also an honest look at whether every-other-day training gives each muscle enough weekly volume. The chart already says no; I'm in denial.
- Move the server to a Raspberry Pi so the bedtime Shortcut works when the Mac is asleep. Unlike me, the Mac does sleep.

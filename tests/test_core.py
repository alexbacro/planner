"""Core logic tests. Run: .venv/bin/pytest -q"""
from datetime import date, datetime, timedelta

import pytest

from app import actions as A
from app import db, fitness, food, nlp, scheduler, seed, sleep
from app.timeutil import free_slots, parse_date_str, parse_time_str

FUTURE = date.today() + timedelta(days=30)   # avoid "today" clamping in day_bounds
NEXT = FUTURE + timedelta(days=1)


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    c = db.connect()
    db.init(c)
    seed.run(c)
    db.set_setting(c, "llm_engine", "rules")
    yield c
    c.close()


def add(conn, **a):
    A.apply(conn, {"type": "add_event", **a})
    conn.commit()


def test_time_parsing():
    assert parse_time_str("9") == "09:00"
    assert parse_time_str("9:30pm") == "21:30"
    assert parse_time_str("12am") == "00:00"
    assert parse_time_str("noon") == "12:00"
    assert parse_date_str("tomorrow", date(2026, 12, 14)) == date(2026, 12, 15)
    assert parse_date_str("friday", date(2026, 12, 14)) == date(2026, 12, 18)
    assert parse_date_str("dec 3", date(2026, 12, 14)) == date(2027, 12, 3)


def test_free_slots():
    d = datetime(2026, 1, 1)
    busy = [(d.replace(hour=10), d.replace(hour=11)), (d.replace(hour=10, minute=30), d.replace(hour=12))]
    slots = free_slots(busy, d.replace(hour=9), d.replace(hour=14))
    assert slots == [(d.replace(hour=9), d.replace(hour=10)), (d.replace(hour=12), d.replace(hour=14))]


def test_sleep_default_8h(conn):
    p = sleep.compute_wake(conn, datetime.combine(FUTURE, datetime.min.time()).replace(hour=23))
    assert p["wake"].endswith("07:15") and p["hours"] == 8.0


def test_sleep_hard_deadline_with_commute(conn):
    add(conn, title="Interview", date=NEXT.isoformat(), start_time="09:00", end_time="10:00", hard=True, area="downtown")
    p = sleep.compute_wake(conn, datetime.combine(FUTURE, datetime.min.time()).replace(hour=23, minute=30))
    assert p["wake"] == f"{NEXT.isoformat()}T07:25"     # 60 prep + 35 commute
    assert p["short"] and "Interview" in p["reason"]
    b = sleep.bedtime_for(conn, NEXT)
    assert b["bed"] == f"{FUTURE.isoformat()}T23:10"


def test_sleep_hard_alarm_wins(conn):
    A.apply(conn, {"type": "add_alarm", "date": NEXT.isoformat(), "start_time": "06:00", "title": "flight"})
    p = sleep.compute_wake(conn, datetime.combine(FUTURE, datetime.min.time()).replace(hour=22))
    assert p["wake"].endswith("06:00") and p["reason"] == "flight"


def test_flexible_event_moves_on_conflict(conn):
    add(conn, title="Study", date=FUTURE.isoformat(), start_time="10:00", end_time="12:00", hard=False)
    acts, warns = A.expand(conn, [{"type": "add_event", "title": "Interview", "date": FUTURE.isoformat(),
                                   "start_time": "10:30", "end_time": "11:30", "hard": True}])
    moves = [a for a in acts if a["type"] == "move_event"]
    assert len(moves) == 1 and not warns
    assert moves[0]["start_time"] >= "11:30"


def test_hard_conflict_warns(conn):
    add(conn, title="Class", date=FUTURE.isoformat(), start_time="10:00", end_time="11:00", hard=True)
    _, warns = A.expand(conn, [{"type": "add_event", "title": "Call", "date": FUTURE.isoformat(),
                                "start_time": "10:30", "end_time": "11:00"}])
    assert warns and "Class" in warns[0]


def test_plan_day_no_overlaps(conn):
    add(conn, title="Class", date=FUTURE.isoformat(), start_time="13:00", end_time="15:00", hard=True)
    A.apply(conn, {"type": "add_task", "title": "Essay", "duration_min": 120, "deadline": NEXT.isoformat()})
    A.apply(conn, {"type": "add_interest", "title": "climbing", "preferred_days": "", "preferred_time": "evening",
                   "duration_min": 120})
    conn.commit()
    acts = scheduler.plan_day(conn, FUTURE)
    kinds = {a.get("kind") or a["type"] for a in acts}
    assert "move_event" in kinds and "workout" in kinds and "meal" in kinds
    blocks = [(13 * 60, 15 * 60)]
    for a in acts:
        s = int(a["start_time"][:2]) * 60 + int(a["start_time"][3:])
        e = int(a["end_time"][:2]) * 60 + int(a["end_time"][3:])
        for b in blocks:
            assert e <= b[0] or s >= b[1], f"overlap: {a}"
        blocks.append((s, e))


def test_travel_buffer(conn):
    add(conn, title="Interview", date=FUTURE.isoformat(), start_time="09:00", end_time="10:00", hard=True, area="loop")
    slot = scheduler.find_slot(conn, 60, FUTURE, FUTURE)
    assert slot[0].hour >= 10 and slot[0].minute >= 35 or slot[0].hour >= 11


def test_fitness_rotation_and_adapt(conn):
    st = fitness.status(conn, FUTURE)
    assert st["next_split"] == "chest" and st["due_today"]
    fitness.log(conn, "chest", FUTURE, feel=2)
    st = fitness.status(conn, FUTURE)
    assert st["next_split"] == "back" and not st["due_today"] and st["due"] == (FUTURE + timedelta(days=2)).isoformat()
    fitness.log(conn, "back", FUTURE + timedelta(days=2), feel=2)
    fitness.log(conn, "legs", FUTURE + timedelta(days=4), feel=1)
    sug = fitness.status(conn, FUTURE + timedelta(days=5))["suggestion"]
    assert sug and sug["action"]["value"] == "3"


def test_skip_does_not_advance_rotation(conn):
    fitness.log(conn, "chest", FUTURE)
    fitness.log(conn, "back", NEXT, status_="skipped")
    assert fitness.status(conn, NEXT)["next_split"] == "back"


def test_recipes_prefer_staples_and_avoid_repeats(conn):
    A.apply(conn, {"type": "add_recipe", "title": "Go-to bowl", "staple": True, "protein_g": 50})
    conn.commit()
    top = food.recommend_recipes(conn, FUTURE, n=1)[0]
    assert top["name"] == "Go-to bowl"
    A.apply(conn, {"type": "rate", "target": "Go-to bowl", "rate_kind": "recipe", "rating": 5, "date": FUTURE.isoformat()})
    conn.commit()
    top = food.recommend_recipes(conn, NEXT, n=1)[0]
    assert top["name"] != "Go-to bowl"   # made yesterday -> repeat gap


def test_restaurants_by_area(conn):
    hp = food.recommend_restaurants(conn, FUTURE, "hyde_park", n=10)
    dt = food.recommend_restaurants(conn, FUTURE, "downtown", n=10)
    assert all(food.near("hyde_park", r["area"]) for r in hp)
    assert all(food.near("downtown", r["area"]) for r in dt)
    assert {r["name"] for r in hp}.isdisjoint({r["name"] for r in dt})


def test_eat_out_when_away(conn):
    cook, why = food.should_cook(conn, FUTURE, "downtown")
    assert not cook and "Downtown" in why


def test_log_food_uses_database(conn):
    A.apply(conn, {"type": "log_food", "title": "orange chicken", "servings": 2, "date": FUTURE.isoformat()})
    t = food.totals(conn, FUTURE)
    assert t["calories"] == 640 and t["protein_g"] == 34


def test_rules_parser(conn):
    out = nlp.parse_rules(conn, "interview friday at 9am downtown. wake me at 6:30 friday. I like bouldering on weekends")
    types = [a["type"] for a in out["actions"]]
    assert types == ["add_event", "add_alarm", "add_interest"]
    assert out["actions"][0]["hard"] and out["actions"][0]["area"] == "downtown"


def test_proposal_roundtrip(conn):
    p = A.create_proposal(conn, "x", "ok", [{"type": "add_task", "title": "Laundry", "duration_min": 30},
                                            {"type": "add_task", "title": "Groceries", "duration_min": 45}], "rules")
    A.approve(conn, p["id"], keep=[1])
    titles = [r["title"] for r in db.rows(conn, "SELECT title FROM events")]
    assert titles == ["Groceries"]


def test_long_task_is_split(conn):
    r = A.apply(conn, {"type": "add_task", "title": "Thesis", "duration_min": 240})
    assert r == "split into 2 sessions"
    assert [x["duration_min"] for x in db.rows(conn, "SELECT duration_min FROM events")] == [120, 120]


def test_conflict_rechecked_at_approval(conn):
    p = A.create_proposal(conn, "x", "", [{"type": "add_event", "title": "Class", "date": FUTURE.isoformat(),
                                           "start_time": "10:00", "end_time": "11:00", "hard": True}], "rules")
    add(conn, title="Study", date=FUTURE.isoformat(), start_time="10:00", end_time="12:00")  # appears after proposal
    res = A.approve(conn, p["id"])
    assert "moved Study" in res["results"][0]["result"]
    study = db.row(conn, "SELECT * FROM events WHERE title='Study'")
    assert study["start"] >= f"{FUTURE.isoformat()}T11:00"


def test_named_place_preferred(conn):
    A.apply(conn, {"type": "add_interest", "title": "bouldering", "details": "First Ascent, Loop",
                   "place_tag": "climbing", "preferred_days": "", "duration_min": 120})
    from app import activities
    lo, hi = scheduler.day_bounds(conn, FUTURE)
    c = activities.candidates(conn, FUTURE, (lo, hi))[0]
    assert c["place"]["name"] == "First Ascent Block 37"


def test_late_night_still_gets_8h(conn):
    p = sleep.compute_wake(conn, datetime.combine(NEXT, datetime.min.time()).replace(hour=3, minute=30))
    assert p["wake"].endswith("11:45") and p["hours"] == 8.0


def test_untimed_event_becomes_task():
    out = nlp.sanitize([{"type": "add_event", "title": "groceries", "date": FUTURE.isoformat(), "duration_min": 45}])
    assert out == [{"type": "add_task", "title": "groceries", "duration_min": 45, "deadline": FUTURE.isoformat()}]


def test_workout_plan_and_legs_stretch_time(conn):
    st = fitness.status(conn, FUTURE)
    assert st["plan"][0] == {"sets": 3, "name": "Flat bench", "note": ""}
    s = db.settings(conn)
    assert fitness.duration_for(s, "legs") == fitness.duration_for(s, "chest") + 20
    assert fitness.normalize_split("did sharms") == "shoulders_arms"
    assert food.protein_target(s) == s["body_weight_lb"] * s["protein_g_per_lb"]


# ---------------------------------------------------------------- v2: ranking, sample data, stats, activities, discover

from app import activities, discover, rank, recipes, sample, stats  # noqa: E402


def _place(conn, name):
    return db.row(conn, "SELECT * FROM places WHERE name=?", (name,))


def test_enrich_fixes_places_and_is_idempotent(conn):
    seed.enrich(conn)
    seed.enrich(conn)
    assert _place(conn, "Ja' Grill")["active"] == 0                     # closed Nov 2026
    assert _place(conn, "Sterling Food Hall")["website"]                 # Revival renamed
    assert _place(conn, "Roti Modern Mediterranean")["address"] == "1526 E 53rd St"
    assert db.row(conn, "SELECT COUNT(*) n FROM places WHERE name='The Nile'")["n"] == 1
    r = db.row(conn, "SELECT * FROM recipes WHERE name='Turkey chili'")
    assert r["main"] == "turkey & pork" and "batch" in r["tags"] and r["steps"]


def test_beli_ranking_bands_and_insertion(conn):
    ids = [_place(conn, n)["id"] for n in ("Medici on 57th", "Valois Restaurant", "Snail Thai Cuisine")]
    rank.place(conn, ids[0], "liked")
    rank.place(conn, ids[1], "liked")            # appended below
    rank.place(conn, ids[2], "liked", index=0)   # best
    order = [p["id"] for p in rank.ordered(conn, "liked")]
    assert order == [ids[2], ids[0], ids[1]]
    sc = rank.scores(conn)
    assert sc[ids[2]] == 10.0 and sc[ids[1]] == 6.7 and sc[ids[2]] > sc[ids[0]] > sc[ids[1]]
    rank.place(conn, ids[1], "disliked")
    assert rank.scores(conn)[ids[1]] < 3.4
    # rating through the NL/one-click path keeps the tier in sync
    A.apply(conn, {"type": "rate", "rate_kind": "restaurant", "target": "Kikuya", "rating": 3})
    assert _place(conn, "Kikuya")["tier"] == "fine"


def test_sample_load_and_clear_keeps_user_data(conn):
    A.apply(conn, {"type": "add_interest", "title": "chess", "category": "activity"})
    st = sample.load(conn, FUTURE)
    assert st["sleep"] == 14 and st["workouts"] > 15 and st["interests"] == 5
    assert fitness.status(conn, FUTURE)["next_split"] == "chest"          # sample ends right before chest
    i = db.row(conn, "SELECT id FROM interests WHERE name='bouldering'")
    conn.execute("UPDATE interests SET sample=0 WHERE id=?", (i["id"],))  # user edited it -> kept
    sample.clear(conn)
    assert sample.status(conn)["loaded"] is False
    assert db.row(conn, "SELECT 1 FROM interests WHERE name='chess'")
    assert db.row(conn, "SELECT 1 FROM interests WHERE name='bouldering'")
    assert not db.row(conn, "SELECT 1 FROM interests WHERE name='jazz'")


def test_learned_patterns_feed_suggestions(conn):
    sample.load(conn, FUTURE)
    i = db.row(conn, "SELECT id FROM interests WHERE name='bouldering'")
    lr = activities.learned(conn, i["id"], FUTURE)
    assert lr["time"] == "afternoon" and lr["days"] == "weekend" and lr["place"] == "First Ascent Block 37"
    sat = FUTURE + timedelta(days=(5 - FUTURE.weekday()) % 7 or 7)
    cands = activities.candidates(conn, sat, (scheduler.day_bounds(conn, sat)[0], scheduler.day_bounds(conn, sat)[1]))
    top = next(c for c in cands if c["interest"]["name"] == "bouldering")
    assert 12 <= top["start"].hour < 17 and top["place"]["name"] == "First Ascent Block 37"
    assert activities.auto_folder("bouldering") == "Climbing" and activities.auto_folder("jazz night") == "Shows & nights out"


def test_sleep_and_fitness_stats(conn):
    sample.load(conn, date.today())
    s = stats.sleep_stats(conn)
    assert len(s["nights"]) == 14 and s["debt"] is not None and 0 <= s["consistency"] <= 100
    assert s["tonight"]["cycles"] and all(n["x1"] > n["x0"] for n in s["nights"])
    f = stats.fitness_stats(conn)
    assert len(f["weeks"]) == 12 and f["sessions_30d"] > 0
    assert stats.muscles_for("Stretch hamstrings") == {} and stats.muscles_for("Lat pulldown")["Back"] == 1
    assert f["per_split_sets"]["chest"]["Chest"] == 8


def test_debt_weights_and_match():
    w = stats._weights()
    assert abs(sum(w) - 1) < 1e-9 and w[0] == 0.15
    assert stats._match_pct((11, 19), (11, 19)) == 100
    assert round(stats._match_pct((11, 19), (12, 20))) == round(100 * 22 / 24)


def test_discover_curated_and_plan_action(conn):
    discover.seed_curated(conn)
    L = discover.listing(conn)
    assert L["seasonal"] or L["coming_up"]
    a = discover.plan_action({"title": "Tituba", "start": f"{FUTURE}T19:30", "end": f"{FUTURE}T22:00",
                              "venue": "Rockefeller Chapel", "address": None, "area": "hyde_park", "url": "x"})
    assert a["type"] == "add_event" and a["start_time"] == "19:30" and a["hard"] == 1


def test_photo_match_scoring():
    mine = recipes._words("Egg fried rice with chicken")
    assert recipes._score(mine, recipes._words("Chicken Fried Rice")) >= 3
    assert recipes._score(recipes._words("Greek yogurt chicken wrap"), recipes._words("Hot cumin lamb wrap")) == 0
    assert recipes._score(recipes._words("Salmon, rice & broccoli"), recipes._words("Salmon noodle soup")) == 0


def test_server_routes_smoke(conn, monkeypatch):
    from fastapi.testclient import TestClient
    from app import server
    sample.load(conn, date.today())
    with TestClient(server.app) as c:
        for path in ("/api/today", "/api/week", "/api/sleep/stats", "/api/fitness/stats", "/api/food", "/api/places",
                     "/api/activities", "/api/discover", "/api/sample"):
            assert c.get(path).status_code == 200, path
        pid = _place(conn, "The Nile")["id"]
        # only sample rankings in the tier: your first one lands mid-tier (samples aren't compared against)
        assert c.post("/api/rank", json={"place_id": pid, "tier": "liked", "index": 0}).json()["score"] < 10.0
        assert c.post("/api/rank", json={"place_id": pid, "tier": "liked", "index": 0, "own": False}).json()["score"] == 10.0
        rid = db.row(conn, "SELECT id FROM recipes LIMIT 1")["id"]
        assert c.patch(f"/api/recipes/{rid}", json={"notes": "more garlic"}).status_code == 200
        assert c.patch(f"/api/recipes/{rid}", json={"photo": "javascript:alert(1)"}).status_code == 400


# ---------------------------------------------------------------- v3: workout logging, locations, tastes

from app import geo, taste  # noqa: E402


def _chest_block(conn, d):
    conn.execute("INSERT INTO events(title, kind, start, end, notes) VALUES ('Chest day','workout',?,?,'chest')",
                 (f"{d}T17:00", f"{d}T18:15"))
    return db.row(conn, "SELECT * FROM events ORDER BY id DESC")


def test_out_of_order_rotation_and_delete_reopens_block(conn):
    for i, sp in enumerate(["chest", "back", "legs", "shoulders_arms"]):
        fitness.log(conn, sp, FUTURE - timedelta(days=8 - 2 * i))
    ev = _chest_block(conn, FUTURE)
    A.apply(conn, {"type": "log_workout", "split": "back", "date": FUTURE.isoformat()})
    st = fitness.status(conn, NEXT)
    assert st["next_split"] == "chest" and st["queue"][-1] == "back"   # chest stays next; back goes to the end
    e = db.row(conn, "SELECT * FROM events WHERE id=?", (ev["id"],))
    assert e["status"] == "done" and e["title"] == "Back day"
    wid = db.row(conn, "SELECT id FROM workouts ORDER BY id DESC")["id"]
    fitness.unlog(conn, wid)                                            # deleting it on the Fitness page…
    e = db.row(conn, "SELECT * FROM events WHERE id=?", (ev["id"],))
    assert e["status"] == "confirmed" and e["title"] == "Chest day"     # …reopens the block on Today


def test_log_detail_new_exercise_keep_in_plan(conn):
    detail = [{"name": "Flat bench", "sets": 4}, {"name": "cable fly", "sets": 3, "note": "slow", "keep": True, "muscle": "Chest"}]
    A.apply(conn, {"type": "log_workout", "split": "chest", "detail": detail, "date": FUTURE.isoformat()})
    w = db.row(conn, "SELECT * FROM workouts ORDER BY id DESC")
    assert fitness.detail_of(db.settings(conn), w) == ([{"name": "Flat bench", "sets": 4, "note": ""},
                                                       {"name": "cable fly", "sets": 3, "note": "slow", "muscle": "Chest"}], True)
    assert fitness.plan_for(db.settings(conn), "chest")[-1] == {"sets": 3, "name": "cable fly", "note": "slow"}
    lib = {x["name"].lower(): x for x in fitness.library(conn)}
    assert lib["cable fly"]["muscle"] == "Chest" and lib["cable fly"]["uses"] == 1
    assert "Flat bench" in nlp.context(conn)                             # the LLM sees known exercises


def test_ask_bar_exercises_and_add_exercise(conn):
    assert fitness.parse_exercises("3x cable fly (slow); 2 sets of dips - bodyweight; hammer curl x3") == [
        {"name": "Cable fly", "sets": 3, "note": "slow"}, {"name": "Dips", "sets": 2, "note": "bodyweight"},
        {"name": "Hammer curl", "sets": 3, "note": ""}]
    acts = nlp.parse_rules(conn, "add face pulls to back day, 3 sets, rope")["actions"]
    assert acts == [{"type": "add_exercise", "title": "Face pulls", "split": "back", "sets": 3, "notes": "rope"}]
    A.apply(conn, acts[0])
    assert fitness.plan_for(db.settings(conn), "back")[-1] == {"sets": 3, "name": "Face pulls", "note": "rope"}
    acts = nlp.parse_rules(conn, "did chest, felt 4/5, added 2x dips")["actions"]
    assert acts[0]["exercises"] == "2x dips" and acts[0]["feel"] == 4
    A.apply(conn, {**acts[0], "date": FUTURE.isoformat()})
    names = [x["name"] for x in fitness.detail_of(db.settings(conn), db.row(conn, "SELECT * FROM workouts ORDER BY id DESC"))[0]]
    assert names[0] == "Flat bench" and names[-1] == "Dips"              # plan + what you mentioned


def test_geo_picks_branch_in_area():
    cands = [{"address": "1959 N Halsted St", "km": 14.5}, {"address": "1307 E 53rd St", "km": 0.6}]
    cands.sort(key=lambda c: c["km"])
    assert geo.best(cands, "hyde_park")["address"] == "1307 E 53rd St"
    assert geo.best([{"address": "far", "km": 9.0}], "hyde_park") is None   # ambiguous -> you pick
    assert geo.short_address({"house_number": "1307", "road": "East 53rd Street"}) == "1307 E 53rd St"
    assert not geo.enabled()                                                # never hits the network in tests


def test_taste_profile_and_recipe_servings(conn):
    assert taste.position("thai")[1] == "thai"
    assert taste.position("", "Chicken shawarma rice bowl")[1] == "middle eastern"
    (x, y), _ = taste.position("thai", "spicy")
    assert y > taste.CUISINE_XY["thai"][1]
    sample.load(conn, date.today())
    p = taste.profile(conn)
    assert p["you"] and p["points"] and p["sample"] and p["leaning"]
    assert 0 < p["you"]["x"] < 1 and p["trail"][-1]["x"] == p["you"]["x"]
    # sample reload never duplicates an activity you already have
    conn.execute("UPDATE interests SET sample=0 WHERE name='bouldering'")
    sample.load(conn, date.today())
    assert conn.execute("SELECT COUNT(*) FROM interests WHERE name='bouldering' AND active=1").fetchone()[0] == 1


def test_server_v3_routes(conn):
    from fastapi.testclient import TestClient
    from app import server
    conn.commit()  # the server opens its own connections
    with TestClient(server.app) as c:
        f = c.get("/api/fitness/stats").json()
        assert f["library"] and f["status"]["queue"]
        assert c.get("/api/taste").status_code == 200
        rid = db.row(conn, "SELECT id, protein_g FROM recipes WHERE protein_g IS NOT NULL LIMIT 1")
        c.post(f"/api/recipes/{rid['id']}/made", json={"servings": 1.5})
        log = db.row(conn, "SELECT * FROM food_log WHERE recipe_id=?", (rid["id"],))
        assert log["servings"] == 1.5 and log["protein_g"] == round(rid["protein_g"] * 1.5)
        c.post(f"/api/recipes/{rid['id']}/made", json={"servings": 0, "date": "2026-01-01"})
        assert not db.row(conn, "SELECT id FROM food_log WHERE date='2026-01-01'")
        pid = db.row(conn, "SELECT id FROM places WHERE type='restaurant' LIMIT 1")["id"]
        assert c.post(f"/api/places/{pid}/locate", json={"address": "1307 E 53rd St", "lat": 41.79, "lon": -87.59}).status_code == 200
        d = c.get(f"/api/places/{pid}").json()
        assert d["address"] == "1307 E 53rd St" and d["all_tags"] and d["areas"]
        wid = c.post("/api/actions", json={"actions": [{"type": "log_workout", "split": "legs"}]}) and \
            db.row(conn, "SELECT id FROM workouts ORDER BY id DESC")["id"]
        assert c.delete(f"/api/data/workouts/{wid}").status_code == 200
        assert not db.row(conn, "SELECT id FROM workouts WHERE id=?", (wid,))


def test_unrated_visit_does_not_break_restaurant_picks(conn):
    # A visit logged without a rating (no Beli rank yet) used to crash /api/today with "★None".
    A.apply(conn, {"type": "add_place", "title": "Jets Pizza", "kind": "restaurant", "area": "hyde_park"})
    pid = db.row(conn, "SELECT id FROM places WHERE name='Jets Pizza'")["id"]
    conn.execute("INSERT INTO history(kind, ref_id, name, date) VALUES ('restaurant', ?, 'Jets Pizza', ?)",
                 (pid, (date.today() - timedelta(days=10)).isoformat()))
    conn.commit()
    picks = food.recommend_restaurants(conn, date.today(), "hyde_park", n=100)
    jets = next(p for p in picks if p["name"] == "Jets Pizza")
    assert "None" not in jets["why"]


def test_pause_and_resume_activity_and_place(conn):
    A.apply(conn, {"type": "add_interest", "title": "Doc Films", "category": "activity", "place_tag": "movies",
                   "preferred_time": "evening", "duration_min": 120})
    A.apply(conn, {"type": "add_place", "title": "Doc Films", "kind": "cinema", "area": "hyde_park", "tags": "movies"})
    conn.commit()
    acts = nlp.parse_rules(conn, "please update that Doc Films is currently closed for winter break")["actions"]
    assert acts == [{"type": "pause", "title": "Doc Films", "notes": "closed for winter break", "deadline": None}]
    p = A.create_proposal(conn, "x", "", acts, "rules")
    assert "until you reopen it" in p["actions"][0]["summary"]
    A.approve(conn, p["id"])
    assert db.row(conn, "SELECT paused_until FROM interests WHERE name='Doc Films'")["paused_until"] == db.FOREVER
    assert db.row(conn, "SELECT paused_until FROM places WHERE name='Doc Films'")["paused_until"] == db.FOREVER
    from app import activities
    day = FUTURE
    slot = (datetime.combine(day, datetime.min.time()).replace(hour=17), datetime.combine(day, datetime.min.time()).replace(hour=23))
    assert not any(c["interest"]["name"] == "Doc Films" for c in activities.candidates(conn, day, slot))
    # a reopening date: hidden before it, back on that day
    A.apply(conn, {"type": "pause", "title": "doc films", "deadline": (day + timedelta(days=1)).isoformat(), "notes": "break"})
    assert not any(c["interest"]["name"] == "Doc Films" for c in activities.candidates(conn, day, slot))
    nxt = day + timedelta(days=1)
    slot2 = tuple(t + timedelta(days=1) for t in slot)
    assert any(c["interest"]["name"] == "Doc Films" for c in activities.candidates(conn, nxt, slot2))
    assert nlp.parse_rules(conn, "Doc Films is back open")["actions"] == [{"type": "resume", "title": "Doc Films"}]
    A.apply(conn, {"type": "resume", "title": "Doc Films"})
    assert db.row(conn, "SELECT paused_until FROM places WHERE name='Doc Films'")["paused_until"] is None
    until = nlp.parse_rules(conn, "the pool is closed until jan 10")["actions"][0]
    assert until["title"] == "the pool" and until["deadline"].endswith("-01-10")


def test_unknown_setting_is_dropped_with_warning(conn):
    p = A.create_proposal(conn, "x", "ok", [{"type": "set_setting", "key": "doc_films_status", "value": "closed"}], "rules")
    assert p["actions"] == [] and "doc_films_status" in p["reply"]


def test_event_edit_been_and_visit_date(conn):
    from fastapi.testclient import TestClient
    from app import rank, sample, server
    sample.load(conn, date.today())
    add(conn, title="Doc films", kind="activity", date=FUTURE.isoformat(), start_time="19:00", end_time="21:00")
    add(conn, title="Dinner", kind="meal", date=FUTURE.isoformat(), start_time="20:00", end_time="21:00")
    eid = db.row(conn, "SELECT id FROM events WHERE title='Doc films'")["id"]
    # "remove 7": a bare id in target finds the event
    assert A.find_event(conn, {"type": "delete_event", "target": str(eid)})["id"] == eid
    A.apply(conn, {"type": "add_place", "title": "Jets Pizza", "kind": "restaurant", "area": "hyde_park"})
    conn.commit()
    jets = db.row(conn, "SELECT id FROM places WHERE name='Jets Pizza'")["id"]
    with TestClient(server.app) as c:
        r = c.patch(f"/api/events/{eid}", json={"title": "Doc Films", "start_time": "19:30", "hard": True, "notes": "bring id"})
        assert r.status_code == 200
        e = db.row(conn, "SELECT * FROM events WHERE id=?", (eid,))
        assert (e["title"], e["start"][11:], e["end"][11:], e["hard"], e["notes"]) == ("Doc Films", "19:30", "21:30", 1, "bring id")
        assert "Dinner" in r.json()["note"]          # the flexible overlap got moved out of the way
        assert c.patch(f"/api/events/{eid}", json={"title": " "}).status_code == 400
        # been without a visit; visit on a past date
        assert c.post(f"/api/places/{jets}/been").status_code == 200
        assert db.row(conn, "SELECT been FROM places WHERE id=?", (jets,))["been"] == 1
        assert not any(p["name"] == "Jets Pizza" and "new to you" in p["why"]
                       for p in food.recommend_restaurants(conn, date.today(), "hyde_park", n=200))
        d = (date.today() - timedelta(days=3)).isoformat()
        assert c.post(f"/api/places/{jets}/visit", json={"date": d}).status_code == 200
        assert db.row(conn, "SELECT date FROM history WHERE kind='restaurant' AND ref_id=?", (jets,))["date"] == d
        assert c.post(f"/api/places/{jets}/visit", json={"date": "nope"}).status_code == 400
        # rank list shows only your own rankings
        assert all(not x["sample_rank"] for x in c.get("/api/rank/list?tier=liked").json())
        c.post("/api/rank", json={"place_id": jets, "tier": "liked", "index": 0})
        own = rank.ordered(conn, "liked", own_only=True)
        assert [x["name"] for x in own] == ["Jets Pizza"]
    acts = nlp.parse_rules(conn, "I've been to Medici on 57th")["actions"]
    assert acts == [{"type": "been", "title": "Medici on 57th"}]


def test_remove_visit_only_this_places(conn):
    from fastapi.testclient import TestClient
    from app import server
    A.apply(conn, {"type": "add_place", "title": "Jets Pizza", "kind": "restaurant", "area": "hyde_park"})
    conn.commit()
    pid = db.row(conn, "SELECT id FROM places WHERE name='Jets Pizza'")["id"]
    with TestClient(server.app) as c:
        c.post(f"/api/places/{pid}/visit", json={})
        hid = db.row(conn, "SELECT id FROM history WHERE kind='restaurant' AND ref_id=?", (pid,))["id"]
        assert c.delete(f"/api/places/{pid + 999}/visits/{hid}").status_code == 404   # wrong place: untouched
        assert c.delete(f"/api/places/{pid}/visits/{hid}").status_code == 200
        assert not db.row(conn, "SELECT 1 FROM history WHERE id=?", (hid,))
        assert db.row(conn, "SELECT been FROM places WHERE id=?", (pid,))["been"] == 1   # still been
        c.post(f"/api/places/{pid}/been", json={"been": False})
        assert db.row(conn, "SELECT been FROM places WHERE id=?", (pid,))["been"] == 0


def test_add_place_twice_updates(conn):
    A.apply(conn, {"type": "add_place", "title": "Jets Pizza", "kind": "restaurant", "area": "hyde_park"})
    assert A.apply(conn, {"type": "add_place", "title": "jets pizza", "kind": "restaurant", "location": "55th St"}) == "updated"
    rows = db.rows(conn, "SELECT address FROM places WHERE lower(name)='jets pizza' AND active=1")
    assert rows == [{"address": "55th St"}]


def test_rules_duration_first_tasks(conn):
    for text, title, mins in (("need ~4h on my essay before thursday", "Essay", 240),
                              ("finish essay, ~3h, due thursday", "Finish essay", 180)):
        acts = nlp.parse_rules(conn, text)["actions"]
        assert [(a["type"], a["title"], a["duration_min"]) for a in acts] == [("add_task", title, mins)]
        assert acts[0]["deadline"]

"""Food: cook vs eat out, recipe picks (staples + occasional new), restaurant picks by area, protein/calories."""
from __future__ import annotations

from datetime import date, timedelta

from . import db


def protein_target(s: dict) -> int:
    return round(float(s["body_weight_lb"]) * float(s["protein_g_per_lb"]))


def totals(conn, day: date) -> dict:
    r = db.row(conn, "SELECT COALESCE(SUM(calories),0) cal, COALESCE(SUM(protein_g),0) p FROM food_log WHERE date=?",
               (day.isoformat(),))
    s = db.settings(conn)
    return {"calories": r["cal"], "protein_g": r["p"], "calorie_target": s["calorie_target"],
            "protein_target": protein_target(s),
            "log": db.rows(conn, "SELECT * FROM food_log WHERE date=? ORDER BY id", (day.isoformat(),))}


def _ratings(conn, kind: str) -> dict[int, dict]:
    out = {}
    for r in db.rows(conn, """SELECT ref_id, AVG(rating) avg, COUNT(*) n, MAX(date) last FROM history
                              WHERE kind=? AND ref_id IS NOT NULL GROUP BY ref_id""", (kind,)):
        out[r["ref_id"]] = r
    return out


def _days_since(d: str | None, today: date) -> int | None:
    return (today - date.fromisoformat(d[:10])).days if d else None


def interest_weights(conn) -> tuple[dict[str, float], set[str]]:
    likes, dislikes = {}, set()
    for i in db.rows(conn, "SELECT * FROM interests WHERE active=1 AND category IN ('cuisine','food','dislike')"):
        if i["category"] == "dislike":
            dislikes.add(i["name"].lower())
        else:
            likes[i["name"].lower()] = float(i["weight"] or 1)
    return likes, dislikes


def should_cook(conn, today: date, away_area: str | None) -> tuple[bool, str]:
    s = db.settings(conn)
    if away_area and away_area != s["home_area"]:
        return False, f"you're in {area_label(away_area)} around dinner"
    week = db.row(conn, "SELECT COUNT(*) n FROM history WHERE kind='recipe' AND date > ?",
                  ((today - timedelta(days=7)).isoformat(),))["n"]
    out = db.row(conn, "SELECT COUNT(*) n FROM history WHERE kind='restaurant' AND date > ?",
                 ((today - timedelta(days=7)).isoformat(),))["n"]
    target = int(s["cook_days_per_week"])
    if week >= target:
        return False, f"cooked {week}/{target} this week"
    if out >= 7 - target:
        return True, f"ate out {out}× this week"
    return True, f"{week}/{target} cook nights this week"


def recommend_recipes(conn, today: date, workout_day: bool = False, n: int = 3) -> list[dict]:
    s = db.settings(conn)
    rated = _ratings(conn, "recipe")
    gap = int(s["staple_repeat_gap_days"])
    last_new = db.row(conn, """SELECT MAX(h.date) d FROM history h WHERE h.kind='recipe' AND
                               (SELECT COUNT(*) FROM history h2 WHERE h2.kind='recipe' AND h2.ref_id=h.ref_id AND h2.date<=h.date)=1""")["d"]
    new_due = (_days_since(last_new, today) or 999) >= int(s["new_recipe_every_days"])
    likes, dislikes = interest_weights(conn)
    out = []
    for r in db.rows(conn, "SELECT * FROM recipes WHERE active=1"):
        h = rated.get(r["id"])
        tags = (r["tags"] or "").lower()
        if any(d in tags or d in r["name"].lower() for d in dislikes):
            continue
        score, why = (h["avg"] if h and h["avg"] else 3.5), []
        since = _days_since(h["last"], today) if h else None
        if r["staple"]:
            score += 0.6
            why.append("staple")
        if since is not None and since < gap:
            score -= 4.0
        elif since is not None and r["staple"] and since >= gap * 2:
            score += 0.4
            why.append(f"not since {since}d")
        if not h:
            if new_due:
                score += 0.8
                if not r["staple"]:
                    why.append("something new")
            else:
                score -= 0.7
        if workout_day and (r["protein_g"] or 0) >= 35:
            score += 0.6
            why.append("high protein")
        score += 0.3 * sum(w for k, w in likes.items() if k in tags or k in r["name"].lower())
        if h and h["avg"]:
            why.append(f"★{h['avg']:.1f}")
        out.append({**r, "score": round(score, 2), "why": ", ".join(why)})
    return sorted(out, key=lambda x: -x["score"])[:n]


AREA_LABELS = {"hyde_park": "Hyde Park", "downtown": "Downtown", "loop": "Loop", "west_loop": "West Loop",
               "south_loop": "South Loop", "chinatown": "Chinatown", "pilsen": "Pilsen", "wicker_park": "Wicker Park",
               "logan_square": "Logan Square", "lincoln_park": "Lincoln Park", "bronzeville": "Bronzeville",
               "kenwood": "Kenwood", "river_north": "River North", "fulton_market": "Fulton Market"}
NEARBY = {"downtown": {"loop", "west_loop", "south_loop", "river_north", "fulton_market", "chinatown"},
          "hyde_park": {"kenwood", "bronzeville"}}


def area_label(a: str | None) -> str:
    return AREA_LABELS.get(a or "", (a or "").replace("_", " ").title())


def near(a: str, b: str) -> bool:
    if a == b:
        return True
    return b in NEARBY.get(a, set()) or a in NEARBY.get(b, set())


def recommend_restaurants(conn, today: date, area: str | None = None, n: int = 3) -> list[dict]:
    s = db.settings(conn)
    area = area or s["home_area"]
    from .rank import scores
    rated = _ratings(conn, "restaurant")
    beli = scores(conn)
    likes, dislikes = interest_weights(conn)
    out = []
    for p in db.rows(conn, f"SELECT * FROM places WHERE active=1 AND type='restaurant' AND {db.open_sql(today)}"):
        if not near(area, p["area"]):
            continue
        blob = f"{p['cuisine'] or ''} {p['tags'] or ''} {p['name']}".lower()
        if any(d in blob for d in dislikes):
            continue
        h = rated.get(p["id"])
        b = beli.get(p["id"])
        score, why = (b / 2 if b is not None else h["avg"] if h and h["avg"] else 3.4), []
        if not h:
            if not p.get("been"):
                score += 0.3
                why.append("new to you")
        else:
            since = _days_since(h["last"], today)
            if since is not None and since < 7:
                score -= 1.5
            if b is None:
                why.append(f"★{h['avg']:.1f}" if h["avg"] is not None else "visited, not rated")
        if p["area"] == area:
            score += 0.2
        match = [k for k in likes if k in blob]
        if match:
            score += 0.5 * sum(likes[k] for k in match)
            why.append(match[0])
        out.append({**p, "score": round(score, 2), "why": ", ".join(why), "area_label": area_label(p["area"]), "beli": b})
    return sorted(out, key=lambda x: -x["score"])[:n]


def high_protein_quick(conn, n: int = 3) -> list[dict]:
    return db.rows(conn, """SELECT * FROM foods WHERE protein_g IS NOT NULL AND calories > 0
                            ORDER BY (1.0*protein_g/calories) DESC LIMIT ?""", (n,))

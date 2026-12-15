"""Taste map: where your eating lands on two axes, built from your restaurant ranks and recipe history.

Modeled on two-axis flavour maps (e.g. the Single Malt Whisky Flavour Map: light↔rich, delicate↔smoky).
Here x = light → rich, y = mild → bold/spicy. Each cuisine has a rough, hand-set position (CUISINE_XY);
your point is the weighted average of what you rate well and eat often, and its ring shrinks as the
evidence grows (tastes "becoming defined"). Positions are judgment calls, not measurements.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

from . import db, rank

# (richness 0 light .. 1 rich, boldness 0 mild .. 1 bold/spicy)
CUISINE_XY = {
    "american": (.75, .3), "burgers": (.85, .3), "bbq": (.9, .5), "southern": (.85, .4), "soul food": (.85, .45),
    "cajun": (.75, .7), "creole": (.75, .65), "pizza": (.75, .25), "italian": (.65, .25), "french": (.85, .2),
    "steak": (.9, .3), "deli": (.55, .25), "sandwiches": (.55, .25), "breakfast": (.65, .15), "brunch": (.65, .15),
    "diner": (.75, .2), "fried chicken": (.8, .45), "hot chicken": (.8, .9), "chicken": (.6, .4),
    "mexican": (.6, .65), "tacos": (.55, .65), "latin": (.55, .5), "cuban": (.6, .4), "peruvian": (.45, .55),
    "caribbean": (.55, .75), "jamaican": (.6, .8), "thai": (.45, .85), "indian": (.7, .8), "sichuan": (.6, .95),
    "chinese": (.55, .55), "dim sum": (.5, .3), "dumplings": (.5, .3), "noodles": (.55, .45), "korean": (.55, .75),
    "japanese": (.3, .25), "sushi": (.2, .2), "ramen": (.7, .45), "vietnamese": (.3, .45), "pho": (.3, .45),
    "filipino": (.65, .45), "ethiopian": (.55, .75), "eritrean": (.55, .75), "african": (.6, .7),
    "nigerian": (.6, .8), "middle eastern": (.5, .45), "mediterranean": (.35, .35), "greek": (.4, .3),
    "lebanese": (.4, .4), "turkish": (.5, .4), "halal": (.6, .5), "seafood": (.4, .3), "poke": (.2, .25),
    "salad": (.1, .15), "healthy": (.15, .2), "vegan": (.2, .3), "vegetarian": (.25, .3), "cafe": (.35, .15),
    "bakery": (.6, .1), "dessert": (.8, .05),
}
ALIASES = {"szechuan": "sichuan", "burger": "burgers", "taco": "tacos", "bbq/smokehouse": "bbq", "barbecue": "bbq",
           "steakhouse": "steak", "shawarma": "middle eastern", "falafel": "middle eastern", "gyro": "greek",
           "burrito": "mexican", "quesadilla": "mexican", "curry": "indian", "tikka": "indian", "masala": "indian",
           "fried rice": "chinese", "stir fry": "chinese", "lo mein": "chinese", "teriyaki": "japanese",
           "bibimbap": "korean", "bulgogi": "korean", "jerk": "jamaican", "po-boy": "cajun", "gumbo": "creole",
           "pasta": "italian", "lasagna": "italian", "omelet": "breakfast", "pancake": "breakfast", "chili": "southern",
           "wrap": "deli", "bowl": None}
MODS = {"spicy": (0, .2), "hot": (0, .15), "light": (-.15, 0), "healthy": (-.15, 0), "fried": (.15, 0),
        "comfort": (.12, 0), "creamy": (.12, -.05), "grilled": (-.05, .05)}


def _clip(v: float) -> float:
    return max(0.02, min(0.98, v))


def position(*texts: str) -> tuple[tuple[float, float], str] | None:
    """Best cuisine match in the given texts (cuisine first), nudged by modifiers like 'spicy'."""
    hit = None
    for t in texts:
        t = (t or "").lower()
        for key in sorted({**CUISINE_XY, **ALIASES}, key=len, reverse=True):
            if re.search(rf"\b{re.escape(key)}s?\b", t):
                k = ALIASES.get(key, key)
                if k:
                    hit = k
                    break
        if hit:
            break
    if not hit:
        return None
    x, y = CUISINE_XY[hit]
    blob = " ".join(texts).lower()
    for m, (dx, dy) in MODS.items():
        if re.search(rf"\b{m}\b", blob):
            x, y = x + dx, y + dy
    return (_clip(x), _clip(y)), hit


def _events(conn) -> list[dict]:
    """Every rated/eaten thing with a position and a weight (-1..1). Positive = pull toward it."""
    sc = rank.scores(conn)
    out = []
    places = {p["id"]: p for p in db.rows(conn, "SELECT id, name, cuisine, tags, tier, sample_rank FROM places WHERE active=1 AND type='restaurant'")}
    visits = db.rows(conn, "SELECT ref_id, date, sample FROM history WHERE kind='restaurant'")
    by_place: dict[int, list[dict]] = {}
    for v in visits:
        by_place.setdefault(v["ref_id"], []).append(v)
    for pid, p in places.items():
        pos = position(p["cuisine"] or "", p["tags"] or "", p["name"])
        s = sc.get(pid)
        if not pos or s is None:
            continue
        w = (s - 5) / 5
        vs = by_place.get(pid) or [{"date": None, "sample": p["sample_rank"]}]
        for v in vs:  # each visit counts; ranked-but-never-logged counts once
            out.append({"kind": "restaurant", "name": p["name"], "cuisine": pos[1], "xy": pos[0], "w": w,
                        "date": v["date"], "sample": bool(v["sample"] or p["sample_rank"])})
    recs = {r["id"]: r for r in db.rows(conn, "SELECT id, name, tags, main FROM recipes WHERE active=1")}
    for h in db.rows(conn, "SELECT ref_id, date, rating, sample FROM history WHERE kind='recipe'"):
        r = recs.get(h["ref_id"])
        pos = r and position(r["tags"] or "", r["name"])
        if not pos:
            continue
        w = (h["rating"] - 3) / 2 if h["rating"] else 0.5   # cooked it again = you like it
        out.append({"kind": "recipe", "name": r["name"], "cuisine": pos[1], "xy": pos[0], "w": w,
                    "date": h["date"], "sample": bool(h["sample"])})
    for i in db.rows(conn, "SELECT name, category, details FROM interests WHERE active=1 AND category IN ('cuisine','food','dislike')"):
        pos = position(i["name"], i["details"] or "")
        if pos:
            out.append({"kind": "said", "name": i["name"], "cuisine": pos[1], "xy": pos[0],
                        "w": -1.0 if i["category"] == "dislike" else 1.0, "date": None, "sample": False})
    return out


def _centroid(evs: list[dict]) -> dict | None:
    pos = [e for e in evs if e["w"] > 0]
    tw = sum(e["w"] for e in pos)
    if tw <= 0:
        return None
    x = sum(e["xy"][0] * e["w"] for e in pos) / tw
    y = sum(e["xy"][1] * e["w"] for e in pos) / tw
    return {"x": round(x, 3), "y": round(y, 3), "weight": round(tw, 2),
            "r": round(0.32 / math.sqrt(1 + tw), 3)}   # uncertainty ring: shrinks as evidence piles up


def leaning(c: dict | None) -> str:
    if not c:
        return "Not enough to go on yet"
    dx, dy = c["x"] - .5, c["y"] - .5
    if abs(dx) < .07 and abs(dy) < .07:
        return "Right in the middle — you eat a bit of everything"
    parts = []
    if abs(dx) >= .07:
        parts.append("rich" if dx > 0 else "light")
    if abs(dy) >= .07:
        parts.append("bold & spicy" if dy > 0 else "mild")
    return "Leaning " + " and ".join(parts)


def profile(conn, today: date | None = None, months: int = 6) -> dict:
    today = today or date.today()
    evs = _events(conn)
    cuis: dict[str, dict] = {}
    for e in evs:
        c = cuis.setdefault(e["cuisine"], {"cuisine": e["cuisine"], "xy": CUISINE_XY[e["cuisine"]], "n": 0, "w": 0.0,
                                           "names": set(), "sample": True, "said": None})
        c["n"] += 1
        c["w"] += e["w"]
        c["names"].add(e["name"])
        c["sample"] = c["sample"] and e["sample"]
        if e["kind"] == "said":
            c["said"] = "avoid" if e["w"] < 0 else "like"
    points = [{**c, "names": sorted(c["names"])[:6], "affinity": round(c["w"] / c["n"], 2)} for c in cuis.values()]
    points.sort(key=lambda c: -c["affinity"])
    now_c = _centroid(evs)
    # Trail: where you stood at the end of each of the last N months (dated history only, cumulative).
    ends, d = [today], today
    for _ in range(months - 1):
        d = d.replace(day=1) - timedelta(days=1)   # last day of the previous month
        ends.insert(0, d)
    trail = []
    for d in ends:
        upto = [e for e in evs if e["date"] is None or e["date"] <= d.isoformat()]
        c = _centroid(upto)
        if c and (not trail or (trail[-1]["x"], trail[-1]["y"]) != (c["x"], c["y"])):
            trail.append({**c, "label": d.strftime("%b")})
    return {"you": now_c, "leaning": leaning(now_c), "points": points, "trail": trail,
            "n_events": len(evs), "sample": any(e["sample"] for e in evs),
            "axes": {"x": ["Light", "Rich"], "y": ["Mild", "Bold & spicy"]}}

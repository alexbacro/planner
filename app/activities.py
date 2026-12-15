"""Fun activities: folders, patterns learned from your history, and suggestions for free slots."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta

from . import db
from .food import area_label, near
from .timeutil import TIME_OF_DAY, WEEKDAYS, at, day_matches

# keyword -> folder. First match wins; everything else lands in "Other" (rename/move freely in the UI).
FOLDERS = [
    ("Climbing", ("climb", "boulder")),
    ("Outdoors", ("run", "jog", "bike", "cycl", "swim", "park", "beach", "lake", "hike", "walk", "skate", "trail")),
    ("Culture", ("museum", "art", "gallery", "architecture", "library", "exhibit")),
    ("Shows & nights out", ("jazz", "concert", "music", "comedy", "theater", "theatre", "movie", "film", "cinema",
                            "bar", "club", "karaoke", "show")),
    ("Games & chill", ("coffee", "cafe", "study", "chess", "board game", "video game", "read", "arcade", "bowling",
                       "pool", "billiards")),
    ("Sports", ("basketball", "soccer", "tennis", "volleyball", "frisbee", "pickleball", "gym", "lift")),
]


def auto_folder(name: str | None, tag: str | None = None) -> str:
    n = f"{name or ''} {tag or ''}".lower()
    for folder, keys in FOLDERS:
        if any(k in n for k in keys):
            return folder
    return "Other"


def _bucket(hhmm: str) -> str:
    h = int(hhmm[:2])
    return "morning" if h < 12 else "afternoon" if h < 17 else "evening"


def learned(conn, interest_id: int, today: date | None = None) -> dict:
    """What your history says about an activity: usual time of day, days, length, place, frequency."""
    today = today or date.today()
    hist = db.rows(conn, """SELECT * FROM history WHERE kind='activity' AND ref_id=? ORDER BY date DESC""", (interest_id,))
    out = {"count": len(hist), "last": hist[0]["date"] if hist else None, "time": None, "days": None,
           "duration_min": None, "place": None, "count_60d": 0, "summary": ""}
    if not hist:
        return out
    out["count_60d"] = sum(1 for h in hist if h["date"] >= (today - timedelta(days=60)).isoformat())
    timed = [h for h in hist if h.get("start")]
    if timed:
        b = Counter(_bucket(h["start"][11:16]) for h in timed)
        top, n = b.most_common(1)[0]
        if n / len(timed) >= 0.5:
            out["time"] = top
        durs = [h["duration_min"] for h in timed if h.get("duration_min")]
        if durs:
            out["duration_min"] = int(round(sum(durs) / len(durs) / 15) * 15)
    wd = Counter(date.fromisoformat(h["date"]).weekday() for h in hist)
    if len(hist) >= 3:
        days = [d for d, c in wd.items() if c / len(hist) >= 0.2]
        if set(days) == {5, 6}:
            out["days"] = "weekend"
        elif days:
            out["days"] = ",".join(WEEKDAYS[d] for d in sorted(days))
    places = Counter(h["place"] for h in hist if h.get("place"))
    if places:
        out["place"] = places.most_common(1)[0][0]
    bits = []
    if out["days"] or out["time"]:
        d = {"weekend": "Weekend"}.get(out["days"], (out["days"] or "").replace(",", "/").title())
        bits.append(" ".join(x for x in [d, (out["time"] + "s") if out["time"] else ""] if x))
    if out["duration_min"]:
        h, m = divmod(out["duration_min"], 60)
        bits.append("~" + (f"{h}h" if h else "") + (f"{m:02d}m" if h and m else f"{m}m" if m else ""))
    if out["place"]:
        bits.append(out["place"])
    bits.append(f"{out['count_60d']}× in 60d")
    out["summary"] = " · ".join(b for b in bits if b)
    return out


def _last_done(conn, interest_id: int):
    return db.row(conn, "SELECT MAX(date) d, AVG(rating) avg FROM history WHERE kind='activity' AND ref_id=?", (interest_id,))


def _pick_place(conn, i: dict, learned_place: str | None, area: str, day: date | None = None):
    if not i["place_tag"] and not learned_place:
        return None
    places = db.rows(conn, f"SELECT * FROM places WHERE active=1 AND {db.open_sql(day or date.today())} AND (tags LIKE ? OR name=?)",
                     (f"%{i['place_tag'] or '~'}%", learned_place or "~"))
    said = f"{i['details'] or ''} {i['name']}".lower()

    def said_it(p):  # a place you named yourself ("prefer First Ascent Block 37") beats one learned from history
        nm = p["name"].lower().split(" (")[0]
        return nm in said or (len(nm.split()) > 2 and " ".join(nm.split()[:3]) in said)

    places.sort(key=lambda p: (not said_it(p), p["name"].lower() != (learned_place or "").lower(),
                               p["area"].replace("_", " ") not in said, not near(area, p["area"]), p["area"] != area))
    return places[0] if places else None


def candidates(conn, day: date, slot: tuple[datetime, datetime], area: str | None = None) -> list[dict]:
    """Interests that fit inside a free slot on `day`, scored. Explicit preferences win; learned habits fill gaps."""
    s = db.settings(conn)
    area = area or s["home_area"]
    out = []
    for i in db.rows(conn, f"SELECT * FROM interests WHERE active=1 AND category='activity' AND {db.open_sql(day)}"):
        lr = learned(conn, i["id"], day)
        tod = i["preferred_time"] or lr["time"]
        dur = int(lr["duration_min"] or i["duration_min"] or 120)
        # Days you *said* are hard rules; days learned from history only lower the score.
        if (slot[1] - slot[0]) < timedelta(minutes=dur) or not day_matches(day, i["preferred_days"]):
            continue
        off_day = bool(lr["days"]) and not i["preferred_days"] and not day_matches(day, lr["days"])
        start = slot[0]
        if tod in TIME_OF_DAY:
            w0, w1 = (at(day, t) for t in TIME_OF_DAY[tod])
            start = max(slot[0], w0)
            if start + timedelta(minutes=dur) > min(slot[1], w1 + timedelta(minutes=60)):
                continue
        h = _last_done(conn, i["id"])
        per_week = float(i["per_week"] or 1)
        since = (day - date.fromisoformat(h["d"])).days if h and h["d"] else None
        if since is not None and since < 1:
            continue
        due_ratio = 1.5 if since is None else min(2.0, since / (7 / per_week))
        score = float(i["weight"] or 1) * due_ratio + (((h["avg"] or 3) - 3) * 0.3 if h and h["avg"] else 0)
        if off_day:
            score *= 0.5
        place = _pick_place(conn, i, lr["place"], area, day)
        why = []
        if lr["time"] and not i["preferred_time"]:
            why.append(f"you usually go {lr['time']}s")
        if off_day:
            why.append("usually " + ("weekends" if lr["days"] == "weekend" else lr["days"].replace(",", "/")))
        if since is None or since > 7 / per_week:
            why.append("haven't in a while")
        out.append({"interest": i, "start": start, "end": start + timedelta(minutes=dur), "score": round(score, 2),
                    "place": place, "why": ", ".join(why)})
    return sorted(out, key=lambda c: -c["score"])


def describe(c: dict) -> str:
    p = c.get("place")
    return c["interest"]["name"].capitalize() + (f" · {p['name']} ({area_label(p['area'])})" if p else "")


def overview(conn) -> dict:
    """Folders -> activities with learned patterns + recent history (with locations)."""
    folders: dict[str, list] = {}
    for i in db.rows(conn, "SELECT * FROM interests WHERE active=1 AND category='activity' ORDER BY name"):
        lr = learned(conn, i["id"])
        recent = db.rows(conn, """SELECT h.*, p.address, p.area AS place_area FROM history h
                                  LEFT JOIN places p ON p.name = h.place
                                  WHERE h.kind='activity' AND h.ref_id=? ORDER BY h.date DESC LIMIT 8""", (i["id"],))
        n_sample = conn.execute("SELECT COUNT(*) FROM history WHERE kind='activity' AND ref_id=? AND sample=1", (i["id"],)).fetchone()[0]
        folders.setdefault(i["folder"] or auto_folder(i["name"], i["place_tag"]), []).append(
            {**i, "learned": lr, "recent": recent, "sample_history": n_sample})
    order = [f for f, _ in FOLDERS] + ["Other"]
    rank = lambda f: (order.index(f) if f in order else len(order), f)  # noqa: E731
    return {"folders": [{"name": f, "items": folders[f]} for f in sorted(folders, key=rank)],
            "all_folders": sorted(set(folders) | set(order), key=rank)}

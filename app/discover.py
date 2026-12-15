"""Around Chicago: things to do that don't have to match your tastes.

Daily refresh from free public feeds (no keys, no login), plus a hand-checked seasonal/evergreen list:
  uchicago  events.uchicago.edu LiveWhale JSON (arts, theater, concerts, community)
  cpl       Chicago Public Library events on the city data portal (Blackstone + Harold Washington, adults)
  artic     Art Institute public API (performances, talks, screenings; tours dropped)
  choose    Choose Chicago events API (citywide; robots crawl-delay 20s respected)
"""
from __future__ import annotations

import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from . import db
from .timeutil import iso, now

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; personal planner)"}
HP_ZIPS = ("60637", "60615", "60653")

# (slug, title, venue, area, category, start, end, months) — dates checked Dec 2026; months = year-round favourites
CURATED = [
    ("christkindlmarket", "Christkindlmarket", "Daley Plaza", "loop", "seasonal", "2026-11-21", "2026-12-24", None),
    ("zoolights", "ZooLights", "Lincoln Park Zoo", "lincoln_park", "seasonal", "2026-11-20", "2027-01-03", None),
    ("lightscape", "Lightscape", "Chicago Botanic Garden, Glencoe", "suburbs", "seasonal", "2026-11-13", "2027-01-01", None),
    ("wonderfest", "Winter WonderFest", "Navy Pier", "river_north", "seasonal", "2026-11-27", "2027-01-03", None),
    ("winterland", "Winterland at Gallagher Way", "Wrigleyville", "lakeview", "seasonal", "2026-11-20", "2026-12-31", None),
    ("midway-rink", "Midway Plaisance Ice Rink", "Midway Plaisance", "hyde_park", "outdoors", "2026-11-27", "2027-02-15", None),
    ("ribbon", "Maggie Daley Skating Ribbon", "Maggie Daley Park", "loop", "outdoors", "2026-11-27", "2027-03-07", None),
    ("mccormick-rink", "McCormick Tribune Ice Rink", "Millennium Park", "loop", "outdoors", "2026-11-20", "2027-01-31", None),
    ("conservatory", "Garfield Park Conservatory (free, timed entry)", "Garfield Park", "west_side", "outdoors", None, None, "1-12"),
    ("music-box-singalong", "Music Box Christmas Sing-A-Long", "Music Box Theatre", "lakeview", "shows", "2026-12-05", "2026-12-24", None),
    ("restaurant-week", "Chicago Restaurant Week", "Citywide", None, "food", "2027-01-22", "2027-02-07", None),
    ("theatre-week", "Chicago Theatre Week ($30-or-less tickets)", "Citywide", None, "shows", "2027-02-04", "2027-02-14", None),
    ("auto-show", "Chicago Auto Show", "McCormick Place", "south_loop", "seasonal", "2027-02-13", "2027-02-21", None),
    ("river-dyeing", "Chicago River dyeing + St. Patrick's parade", "Riverwalk / Loop", "loop", "seasonal", "2027-03-13", "2027-03-13", None),
    ("architecture-cruise", "Architecture river cruise", "Riverwalk", "loop", "outdoors", None, None, "4-11"),
    ("57th-art-fair", "57th Street Art Fair", "57th & Kimbark", "hyde_park", "seasonal", "2027-06-05", "2027-06-06", None),
    ("blues-fest", "Chicago Blues Festival", "Millennium Park", "loop", "music", None, None, "6"),
    ("lolla", "Lollapalooza", "Grant Park", "loop", "music", "2027-07-29", "2027-08-01", None),
    ("air-water", "Air & Water Show", "North Avenue Beach", "lincoln_park", "seasonal", None, None, "8"),
    ("hp-jazz-fest", "Hyde Park Jazz Festival", "Hyde Park", "hyde_park", "music", None, None, "9"),
    ("marathon", "Chicago Marathon (go cheer)", "Grant Park", "loop", "seasonal", "2027-10-10", "2027-10-10", None),
    ("open-house", "Open House Chicago", "Citywide", None, "culture", None, None, "10"),
    ("the-point", "Sunset at Promontory Point", "Promontory Point", "hyde_park", "outdoors", None, None, "5-10"),
    ("griffin-msi", "Griffin MSI — Christmas Around the World", "Griffin Museum of Science and Industry", "hyde_park",
     "culture", None, None, "12"),
    ("robie-house", "Robie House tour", "Frederick C. Robie House", "hyde_park", "culture", None, None, "1-12"),
    ("isac", "ISAC Museum (free)", "Institute for the Study of Ancient Cultures", "hyde_park", "culture", None, None, "1-12"),
    ("green-mill", "Late jazz at the Green Mill", "Green Mill, Uptown", "uptown", "music", None, None, "1-12"),
    ("second-city", "Second City mainstage", "Second City, Old Town", "old_town", "shows", None, None, "1-12"),
    ("the-606", "Walk or bike The 606", "Wicker Park / Bucktown", "wicker_park", "outdoors", None, None, "4-10"),
    ("lakefront-trail", "Bike the Lakefront Trail downtown", "Lakefront Trail", "loop", "outdoors", None, None, "5-10"),
]

SKIP = re.compile(r"kids|children|family|peppa|homeschool|toddler|storytime|story time|announces|teen", re.I)
UC_TYPES = {"Arts", "Theater", "Concerts", "Performances", "Community Events", "Dance", "Film", "Exhibitions", "Featured"}
UC_DROP_GROUPS = ("registrar", "physician", "pediatrics", "medicine", "research administration", "it services",
                  "intranet", "academic technologies", "cancer", "bsd", "neuro", "graham")
CPL_TYPES = ("music", "film", "art", "book club", "writing", "poetry", "games")


def _get(url: str, timeout: int = 20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip() or None


def _local(s: str | None) -> str | None:
    """ISO with or without offset -> naive local 'YYYY-MM-DDTHH:MM' (feeds are already America/Chicago)."""
    return s[:16].replace(" ", "T") if s else None


def fetch_uchicago(d0: date, d1: date) -> list[dict]:
    u = (f"https://events.uchicago.edu/live/json/v2/events/start_date/{d0}/end_date/{d1}"
         "/response_fields/location,summary,event_types,group_title")
    out = []
    for e in _get(u).get("data", []):
        types = set(e.get("event_types") or [])
        grp = _clean(e.get("group_title")) or ""
        if not types & UC_TYPES or "Suppress from Main Campus Calendar" in types or e.get("is_canceled") or \
                any(g in grp.lower() for g in UC_DROP_GROUPS):
            continue
        allday = bool(e.get("is_all_day"))
        out.append({"source": "uchicago", "ext_id": str(e["id"]), "title": _clean(e["title"]), "url": e.get("url"),
                    "start": (e.get("date_iso") or "")[:10] if allday else _local(e.get("date_iso")),
                    "end": None if allday else _local(e.get("date2_iso")),
                    "venue": _clean(e.get("location_title") or e.get("location")) or grp, "address": None,
                    "area": "hyde_park", "category": "exhibit" if "Exhibitions" in types or "Ongoing" in types
                    else "theater" if "Theater" in types else "music" if "Concerts" in types else "arts",
                    "description": (_clean(e.get("summary")) or grp or "")[:300]})
    return out


def fetch_cpl(d0: date, d1: date) -> list[dict]:
    where = (f"start between '{d0}' and '{d1}' AND cancelled = false AND "
             "location_name in ('Blackstone','Harold Washington Library Center')")
    rows = _get("https://data.cityofchicago.org/resource/vsdy-d8k7.json?" +
                urllib.parse.urlencode({"$where": where, "$limit": "300"}))
    out = []
    for e in rows:
        types = (e.get("event_types") or "").lower()
        aud = (e.get("event_audiences") or "").lower()
        if "adult" not in aud or not any(t in types for t in CPL_TYPES):
            continue
        hp = e.get("location_zip") in HP_ZIPS or e.get("location_name") == "Blackstone"
        out.append({"source": "cpl", "ext_id": e.get("event_id"), "title": _clean(e.get("title")),
                    "url": (e.get("event_page") or {}).get("url"), "start": _local(e.get("start")), "end": _local(e.get("end")),
                    "venue": f"{e.get('location_name')} Library" if e.get("location_name") == "Blackstone" else e.get("location_name"),
                    "address": e.get("location_address"), "area": "hyde_park" if hp else "loop",
                    "category": "music" if "music" in types else "film" if "film" in types else "library",
                    "description": (_clean(e.get("description")) or "")[:300]})
    return out


def fetch_artic(d0: date, d1: date) -> list[dict]:
    u = ("https://api.artic.edu/api/v1/event-occurrences/search?"
         f"query[range][start_at][gte]={d0}&query[range][start_at][lte]={d1}&sort=start_at&limit=60"
         "&fields=id,title,start_at,end_at,location,event_id")
    out = []
    for e in _get(u).get("data", []):
        t = e.get("title") or ""
        if re.search(r"tour|studio|family|members|story", t, re.I):
            continue
        out.append({"source": "artic", "ext_id": str(e.get("id") or f"{e['event_id']}-{e['start_at']}"), "title": _clean(t),
                    "url": f"https://www.artic.edu/events/{e['event_id']}", "start": _local(e.get("start_at")),
                    "end": _local(e.get("end_at")), "venue": "Art Institute" + (f" · {e['location']}" if e.get("location") else ""),
                    "address": "111 S Michigan Ave", "area": "loop", "category": "arts", "description": None})
    return out


def fetch_choose(d0: date, d1: date, pages: int = 2) -> list[dict]:
    out, seen = [], set()
    for page in range(1, pages + 1):
        if page > 1:
            time.sleep(20)  # robots.txt crawl-delay
        try:
            data = _get(f"https://www.choosechicago.com/wp-json/tribe/events/v1/events?start_date={d0}&end_date={d1}"
                        f"&per_page=50&page={page}")
        except Exception:  # noqa: BLE001
            break
        for e in data.get("events", []):
            title = _clean(e.get("title"))
            if not title or title.lower() in seen or SKIP.search(title):
                continue
            seen.add(title.lower())
            v = e.get("venue") or {}
            v = v if isinstance(v, dict) else {}
            addr = ", ".join(x for x in [v.get("address"), v.get("city")] if x) or None
            hp = v.get("zip") in HP_ZIPS
            cats = [_clean(c.get("name", "")) or "" for c in e.get("categories") or [] if isinstance(c, dict)]
            cat = (cats[0] if cats else "citywide").lower()
            if SKIP.search(_clean(v.get("venue")) or ""):
                continue
            out.append({"source": "choose", "ext_id": str(e.get("id")), "title": title, "url": e.get("url"),
                        "start": None if e.get("all_day") else _local(e.get("start_date")),
                        "end": None if e.get("all_day") else _local(e.get("end_date")),
                        "venue": _clean(v.get("venue")), "address": addr, "area": "hyde_park" if hp else None,
                        "category": "exhibit" if re.search(r"museum|exhibit|galler|tours", cat) else cat.split(",")[0],
                        "description": (_clean(e.get("description")) or "")[:300]})
            if e.get("all_day"):
                out[-1]["start"] = (e.get("start_date") or "")[:10]
        if page >= int(data.get("total_pages") or 1):
            break
    return out


SOURCES = {"uchicago": fetch_uchicago, "cpl": fetch_cpl, "artic": fetch_artic, "choose": fetch_choose}


def _upsert(conn, items: list[dict], fetched: str) -> int:
    n = 0
    for it in items:
        if not it.get("title") or not it.get("ext_id"):
            continue
        conn.execute("""INSERT INTO discover(source, ext_id, title, url, start, end, venue, address, area, category, description,
                        months, fetched_at) VALUES (:source,:ext_id,:title,:url,:start,:end,:venue,:address,:area,:category,
                        :description,:months,:fetched)
                        ON CONFLICT(source, ext_id) DO UPDATE SET title=excluded.title, url=excluded.url, start=excluded.start,
                        end=excluded.end, venue=excluded.venue, address=excluded.address, area=excluded.area,
                        category=excluded.category, description=excluded.description, months=excluded.months,
                        fetched_at=excluded.fetched_at""",
                     {"months": None, "url": None, "end": None, "address": None, "description": None, **it, "fetched": fetched})
        n += 1
    return n


def seed_curated(conn) -> None:
    items = [{"source": "curated", "ext_id": slug, "title": t, "venue": v, "area": a, "category": c, "start": s, "end": e,
              "months": m} for slug, t, v, a, c, s, e, m in CURATED]
    _upsert(conn, items, iso(now()))


def refresh(conn, days: int = 10) -> dict:
    d0, d1 = date.today(), date.today() + timedelta(days=days)
    stamp = iso(now())
    seed_curated(conn)
    res = {}
    for name, fn in SOURCES.items():
        try:
            res[name] = _upsert(conn, fn(d0, d1), stamp)
        except Exception as e:  # noqa: BLE001 — one dead feed never blocks the rest
            res[name] = f"error: {e}"[:120]
    conn.execute("DELETE FROM discover WHERE source != 'curated' AND COALESCE(end, start) < ?",
                 ((date.today() - timedelta(days=2)).isoformat(),))
    db.set_setting(conn, "discover_refreshed", stamp)
    db.set_setting(conn, "discover_status", res)
    conn.commit()
    return res


def _month_ok(spec: str | None, m: int) -> bool:
    if not spec:
        return False
    for part in spec.split(","):
        a, _, b = part.partition("-")
        if int(a) <= m <= int(b or a):
            return True
    return False


def listing(conn, days: int = 7) -> dict:
    today = date.today()
    end = (today + timedelta(days=days)).isoformat()
    rows = db.rows(conn, "SELECT * FROM discover WHERE hidden=0 AND source != 'curated' AND start IS NOT NULL "
                         "AND substr(start,1,10) BETWEEN ? AND ? ORDER BY start", (today.isoformat(), end))
    def is_timed(r):
        if len(r["start"]) <= 10 or r["category"] == "exhibit":
            return False
        return not r["end"] or datetime.fromisoformat(r["end"]) - datetime.fromisoformat(r["start"]) <= timedelta(hours=5)
    seen, timed = set(), []
    for r in rows:  # same event often appears in two feeds
        k = (re.sub(r"\W", "", r["title"].lower())[:30], r["start"][:10])
        if is_timed(r) and k not in seen:
            seen.add(k)
            timed.append(r)
    ongoing = [r for r in rows if not is_timed(r)]
    seasonal, later = [], []
    for r in db.rows(conn, "SELECT * FROM discover WHERE hidden=0 AND source='curated'"):
        if r["start"] and r["end"]:
            if r["start"] <= today.isoformat() <= r["end"]:
                seasonal.append({**r, "until": r["end"]})
            elif today.isoformat() < r["start"] <= (today + timedelta(days=75)).isoformat():
                later.append(r)
        elif _month_ok(r["months"], today.month):
            seasonal.append(r)
    seasonal.sort(key=lambda r: (r["area"] != "hyde_park", r.get("until") or "9999"))
    later.sort(key=lambda r: r["start"])
    return {"events": timed[:80], "ongoing": _dedupe(ongoing)[:20], "seasonal": seasonal, "coming_up": later[:6],
            "refreshed": db.get_setting(conn, "discover_refreshed"), "status": db.get_setting(conn, "discover_status")}


def _dedupe(rows):
    seen, out = set(), []
    for r in rows:
        k = r["title"].lower()
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def wildcard(conn, day: date, slots: list[tuple[datetime, datetime]]) -> dict | None:
    """One thing outside your usual: a timed event that fits a free slot that day, else a seasonal pick."""
    for r in db.rows(conn, "SELECT * FROM discover WHERE hidden=0 AND source != 'curated' AND length(start) > 10 "
                           "AND substr(start,1,10)=? AND category != 'exhibit' ORDER BY area='hyde_park' DESC, start",
                     (day.isoformat(),)):
        s = datetime.fromisoformat(r["start"])
        e = datetime.fromisoformat(r["end"]) if r["end"] else s + timedelta(hours=2)
        if e - s > timedelta(hours=5):
            e = s + timedelta(hours=2)
        if any(a <= s and e <= b for a, b in slots):
            return {**r, "start": s.isoformat(timespec="minutes"), "end": e.isoformat(timespec="minutes")}
    seas = listing(conn)["seasonal"]
    return seas[day.toordinal() % len(seas)] if seas else None


def plan_action(r: dict) -> dict:
    """add_event action for a discover item (goes through a proposal, so nothing changes until you approve)."""
    s = datetime.fromisoformat(r["start"]) if r.get("start") and len(r["start"]) > 10 else None
    e = datetime.fromisoformat(r["end"]) if s and r.get("end") else (s + timedelta(hours=2) if s else None)
    if s and e and e - s > timedelta(hours=5):
        e = s + timedelta(hours=2)
    a = {"type": "add_event" if s else "add_task", "title": r["title"], "kind": "activity",
         "location": ", ".join(x for x in [r.get("venue"), r.get("address")] if x) or None, "area": r.get("area"),
         "duration_min": 120, "notes": r.get("url")}
    if s:
        a.update(date=s.date().isoformat(), start_time=s.strftime("%H:%M"), end_time=e.strftime("%H:%M"), hard=1)
    return a


# ---------------- background refresh (daily) ----------------

_started = False


def start_background():
    global _started
    if _started:
        return
    _started = True

    def loop():
        while True:
            try:
                conn = db.connect()
                last = db.get_setting(conn, "discover_refreshed")
                if not last or datetime.fromisoformat(last) < now() - timedelta(hours=20):
                    refresh(conn)
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(3 * 3600)

    threading.Thread(target=loop, daemon=True, name="discover").start()

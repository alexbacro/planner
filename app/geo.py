"""Find a place's exact spot with OpenStreetMap's Nominatim (free, no key, max 1 request/second).

Chains are the point: "Small Cheval" in Hyde Park should resolve to the 53rd St branch, not the Wilmette one.
We search inside a Chicago box and rank results by distance to the place's area. Only the place name and
"Chicago" are sent; nothing about you.
"""
from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
import urllib.parse
import urllib.request

from . import db

URL = "https://nominatim.openstreetmap.org/search"
UA = "planner-local/1.0 (personal planner app)"
CHICAGO_BOX = "-87.95,42.10,-87.50,41.62"   # lon1,lat1,lon2,lat2 (includes Evanston/Wilmette for chains)
AREA_CENTER = {
    "hyde_park": (41.7943, -87.5907), "kenwood": (41.8096, -87.5970), "bronzeville": (41.8230, -87.6170),
    "south_loop": (41.8580, -87.6270), "loop": (41.8830, -87.6290), "downtown": (41.8840, -87.6280),
    "west_loop": (41.8830, -87.6500), "fulton_market": (41.8867, -87.6520), "river_north": (41.8925, -87.6340),
    "chinatown": (41.8510, -87.6330), "pilsen": (41.8560, -87.6600), "wicker_park": (41.9088, -87.6796),
    "logan_square": (41.9230, -87.7090), "lincoln_park": (41.9214, -87.6513),
}
NEIGHBORHOOD_AREA = {
    "hyde park": "hyde_park", "kenwood": "kenwood", "bronzeville": "bronzeville", "douglas": "bronzeville",
    "grand boulevard": "bronzeville", "south loop": "south_loop", "printer's row": "south_loop",
    "near south side": "south_loop", "loop": "loop", "west loop": "west_loop", "near west side": "west_loop",
    "fulton market": "fulton_market", "river north": "river_north", "near north side": "river_north",
    "chinatown": "chinatown", "armour square": "chinatown", "pilsen": "pilsen", "lower west side": "pilsen",
    "wicker park": "wicker_park", "west town": "wicker_park", "logan square": "logan_square",
    "palmer square": "logan_square", "lincoln park": "lincoln_park", "ranch triangle": "lincoln_park",
}
RADIUS_KM = 3.5     # how far from an area's center a branch can be and still count as "in" it
ABBR = {"North": "N", "South": "S", "East": "E", "West": "W", "Street": "St", "Avenue": "Ave", "Boulevard": "Blvd",
        "Road": "Rd", "Drive": "Dr", "Place": "Pl", "Court": "Ct", "Parkway": "Pkwy", "Lane": "Ln"}

_lock = threading.Lock()
_last = [0.0]
_tried: set[int] = set()


def enabled() -> bool:
    return not (os.environ.get("PLANNER_NO_FETCH") or "pytest" in sys.modules)


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    dy = (a[0] - b[0]) * 111.0
    dx = (a[1] - b[1]) * 111.0 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def short_address(addr: dict) -> str:
    road = " ".join(ABBR.get(w, w) for w in (addr.get("road") or "").split())
    return " ".join(x for x in [addr.get("house_number"), road] if x).strip()


def _get(params: dict) -> list[dict]:
    with _lock:  # Nominatim policy: at most 1 request per second
        wait = 1.1 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)


def search(name: str, area: str | None = None, limit: int = 10) -> list[dict]:
    """Candidates for a place name, nearest to `area` first: [{address, neighborhood, area, lat, lon, km}]."""
    raw = _get({"q": name, "format": "jsonv2", "addressdetails": 1, "limit": limit,
                "viewbox": CHICAGO_BOX, "bounded": 1})
    center = AREA_CENTER.get(area or "")
    out, seen = [], set()
    for r in raw:
        a = r.get("address") or {}
        hood = a.get("neighbourhood") or a.get("suburb") or a.get("quarter") or a.get("city_district") or ""
        lat, lon = float(r["lat"]), float(r["lon"])
        addr = short_address(a)
        key = (addr, round(lat, 4))
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": r.get("name") or name, "address": addr or (r.get("display_name") or "").split(",")[0],
                    "neighborhood": hood, "city": a.get("city") or a.get("town") or a.get("village") or "",
                    "area": NEIGHBORHOOD_AREA.get(hood.lower()), "lat": lat, "lon": lon,
                    "km": round(km((lat, lon), center), 1) if center else None})
    if center:
        out.sort(key=lambda c: c["km"])
    return out


def best(cands: list[dict], area: str | None) -> dict | None:
    """The branch in your area (or the only result). None when it's ambiguous — you pick in the UI."""
    if not cands:
        return None
    if area in AREA_CENTER:
        c = cands[0]
        return c if c["km"] is not None and c["km"] <= RADIUS_KM else None
    return cands[0] if len(cands) == 1 else None


def save(conn, pid: int, c: dict, set_area: bool = False) -> None:
    conn.execute("UPDATE places SET address=?, lat=?, lon=? WHERE id=?", (c["address"], c["lat"], c["lon"], pid))
    if set_area and c.get("area"):
        conn.execute("UPDATE places SET area=? WHERE id=?", (c["area"], pid))


def locate(conn, pid: int) -> dict:
    """Search for a place and auto-save the branch in its area if there's a clear one."""
    p = db.row(conn, "SELECT id, name, area, address, lat FROM places WHERE id=?", (pid,))
    if not p:
        return {"candidates": [], "picked": None}
    cands = search(p["name"], p["area"])
    pick = best(cands, p["area"])
    if pick and not p["address"]:
        save(conn, pid, pick)
    return {"candidates": cands, "picked": pick}


def fill_missing_async() -> None:
    """Background: give every place without an address its branch in its area (each place tried once per run)."""
    if not enabled():
        return

    def run():
        conn = db.connect()
        try:
            for p in db.rows(conn, "SELECT id FROM places WHERE active=1 AND (address IS NULL OR address='') AND lat IS NULL"):
                if p["id"] in _tried:
                    continue
                _tried.add(p["id"])
                try:
                    locate(conn, p["id"])
                    conn.commit()
                except Exception:  # noqa: BLE001 — offline or rate-limited; try again next start
                    pass
        finally:
            conn.close()

    threading.Thread(target=run, daemon=True, name="geo-fill").start()

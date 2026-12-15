"""Recipe extras: photos (upload or find a similar dish), AI drafts of ingredients/steps."""
from __future__ import annotations

import base64
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request

from . import db, nlp

UPLOADS = db.DB_PATH.parent / "uploads"  # next to the database (throwaway DBs keep their own photos)
MEALDB = "https://www.themealdb.com/api/json/v1/1/"


def save_photo(conn, rid: int, data_url: str) -> str:
    """data:image/...;base64,... -> data/uploads/recipe-<id>-<ts>.jpg (HEIC/PNG converted, max 1400px)."""
    m = re.match(r"data:image/([\w.+-]+);base64,(.*)", data_url or "", re.S)
    if not m:
        raise ValueError("expected an image")
    raw = base64.b64decode(m.group(2))
    if len(raw) > 25 * 1024 * 1024:
        raise ValueError("image too large (25 MB max)")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    ext = {"jpeg": "jpg", "jpg": "jpg", "png": "png", "heic": "heic", "heif": "heic", "webp": "webp"}.get(m.group(1).lower(), "img")
    src = UPLOADS / f"tmp-{rid}-{int(time.time())}.{ext}"
    src.write_bytes(raw)
    out = UPLOADS / f"recipe-{rid}-{int(time.time())}.jpg"
    try:
        subprocess.run(["sips", "-s", "format", "jpeg", "-Z", "1400", str(src), "--out", str(out)],
                       check=True, capture_output=True, timeout=30)
    except Exception:  # noqa: BLE001 — not macOS / sips failed: keep the original bytes if they're a browser format
        if ext not in ("jpg", "png", "webp"):
            raise ValueError("couldn't convert that image")
        out = out.with_suffix("." + ext)
        src.rename(out)
    finally:
        src.unlink(missing_ok=True)
    old = db.row(conn, "SELECT photo FROM recipes WHERE id=?", (rid,))
    if old and old["photo"] and old["photo"].startswith("/uploads/"):
        (UPLOADS / old["photo"].removeprefix("/uploads/")).unlink(missing_ok=True)
    url = f"/uploads/{out.name}"
    conn.execute("UPDATE recipes SET photo=?, photo_credit='yours' WHERE id=?", (url, rid))
    return url


def _mealdb(path: str) -> list[dict]:
    req = urllib.request.Request(MEALDB + path, headers={"User-Agent": "planner/1.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.load(r).get("meals") or []


STOP = {"with", "and", "the", "a", "&", "of", "my", "easy", "quick"}
ALIAS = {"chili": "chilli", "chilli": "chilli"}
DISH = {"chilli", "curry", "fried", "stir", "wrap", "shawarma", "teriyaki", "tacos", "taco", "burrito", "bowl", "kebab",
        "soup", "salad", "pie", "pasta", "noodle", "noodles", "burger", "sandwich", "linguine", "risotto", "stew", "cake"}
PROTEIN = {"chicken", "beef", "pork", "turkey", "salmon", "fish", "shrimp", "prawn", "prawns", "tofu", "egg", "eggs", "lamb"}


def _words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]+", text.lower()):
        w = ALIAS.get(w, w)
        if w not in STOP:
            out.add(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


def _score(mine: set[str], theirs: set[str]) -> float:
    """Word overlap; dish words count double, the protein 1.5. A different dish type or protein disqualifies."""
    if (theirs & DISH) - mine or (theirs & PROTEIN) - mine:
        return 0
    return sum(2 if w in DISH else 1.5 if w in PROTEIN else 1 for w in mine & theirs)


def find_photo(conn, rid: int) -> dict | None:
    """Look up a similar dish on TheMealDB (free) and return the closest-named one, or None if nothing is close."""
    r = db.row(conn, "SELECT * FROM recipes WHERE id=?", (rid,))
    if not r:
        return None
    mine = _words(r["name"])
    ordered = [w for w in re.findall(r"[a-z]+", r["name"].lower()) if w not in STOP]
    queries = [r["name"].lower()] + [" ".join(ordered[i:i + 2]) for i in range(len(ordered) - 1)] + \
              [ALIAS.get(w, w) for w in ordered if ALIAS.get(w, w) in DISH | PROTEIN]
    best, seen = (0, None), set()
    for q in queries[:7]:
        if q in seen:
            continue
        seen.add(q)
        try:
            meals = _mealdb("search.php?s=" + urllib.parse.quote(q))
        except Exception:  # noqa: BLE001 — slow/offline API: try the next query
            continue
        for m in meals:
            sc = _score(mine, _words(m["strMeal"]))
            if sc > best[0]:
                best = (sc, m)
        if best[0] >= 3:
            break
    if best[0] < 2:
        return None
    m = best[1]
    return {"url": m["strMealThumb"], "credit": f"Similar dish: {m['strMeal']} (TheMealDB)"}


DRAFT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["ingredients", "steps", "tags", "main", "time_min", "servings", "calories", "protein_g"],
    "properties": {
        "ingredients": {"type": "array", "items": {"type": "string"}},
        "steps": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
        "main": {"type": "string"},
        "time_min": {"type": "integer"}, "servings": {"type": "integer"},
        "calories": {"type": "integer"}, "protein_g": {"type": "integer"},
    },
}
DRAFT_SYSTEM = """You write short, practical recipes for a college student who lifts (high protein, low effort) and
shops at Trader Joe's. Ingredients: one per line with amounts. Steps: 3-7 short imperative lines. Tags from:
quick, batch, freezes well, no-cook, sheet pan, one pan, high protein, frozen, tj, lunch, breakfast, leftovers.
main = the main protein as one word or two (chicken, beef, fish, turkey & pork, eggs, vegetarian).
calories and protein_g are per serving, approximate."""


def draft(conn, rid: int) -> dict:
    r = db.row(conn, "SELECT * FROM recipes WHERE id=?", (rid,))
    if not r:
        raise ValueError("no such recipe")
    hint = "\n".join(f"{k}: {r[k]}" for k in ("notes", "ingredients", "tags") if r.get(k))
    out, engine = nlp.complete_json(conn, DRAFT_SYSTEM, f"Recipe: {r['name']}\n{hint}", DRAFT_SCHEMA)
    return {"ingredients": "\n".join(out["ingredients"]), "steps": "\n".join(out["steps"]),
            "tags": ",".join(t.strip().lower() for t in out["tags"]), "main": out["main"].lower(),
            "time_min": out["time_min"], "servings": out["servings"], "calories": out["calories"],
            "protein_g": out["protein_g"], "engine": engine}


def autofill_photos(conn) -> int:
    """One-off: give recipes without a photo a 'similar dish' picture (credited). Never replaces yours."""
    n = 0
    for r in db.rows(conn, "SELECT id FROM recipes WHERE active=1 AND (photo IS NULL OR photo='')"):
        c = find_photo(conn, r["id"])
        if c:
            conn.execute("UPDATE recipes SET photo=?, photo_credit=? WHERE id=?", (c["url"], c["credit"], r["id"]))
            n += 1
    conn.commit()
    return n

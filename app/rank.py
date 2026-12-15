"""Beli-style restaurant ranking: pick a tier (liked / fine / disliked), then place it by head-to-head comparisons.

Each tier owns a score band; within a tier the score is spread linearly by rank (best = top of band).
Bands are the common reading of Beli (thirds of 0–10) — Beli doesn't publish its exact formula.
"""
from __future__ import annotations

from . import db

TIERS = {"liked": (6.7, 10.0), "fine": (3.4, 6.6), "disliked": (0.0, 3.3)}
TIER_RATING = {"liked": 5, "fine": 3, "disliked": 1}   # history.rating equivalent (1–5)


def tier_for_rating(r) -> str:
    r = int(r or 3)
    return "liked" if r >= 4 else "fine" if r == 3 else "disliked"


def ordered(conn, tier: str, exclude: int | None = None, own_only: bool = False) -> list[dict]:
    """Places in a tier, best first. own_only drops sample rankings (what you compare against)."""
    return db.rows(conn, f"""SELECT id, name, area, cuisine, rank_pos, sample_rank FROM places WHERE active=1 AND tier=? AND id IS NOT ?
                            {"AND COALESCE(sample_rank,0)=0" if own_only else ""} ORDER BY rank_pos DESC, id""", (tier, exclude))


def own_to_full_index(conn, place_id: int, tier: str, own_index: int) -> int:
    """Comparisons only use your own rankings; map that position into the full tier (samples included).
    Above your own #own_index; after your last one; mid-tier if you haven't ranked anything here yet."""
    others = ordered(conn, tier, exclude=place_id)
    own = [i for i, o in enumerate(others) if not o["sample_rank"]]
    if not own:
        return len(others) // 2
    k = max(0, min(int(own_index), len(own)))
    return own[k] if k < len(own) else own[-1] + 1


def scores(conn) -> dict[int, float]:
    out = {}
    for tier, (lo, hi) in TIERS.items():
        ps = ordered(conn, tier)
        n = len(ps)
        for i, p in enumerate(ps):
            out[p["id"]] = round(hi - (hi - lo) * 0.25 if n == 1 else hi - (hi - lo) * i / (n - 1), 1)
    return out


def place(conn, place_id: int, tier: str, index: int | None = None) -> float:
    """Insert `place_id` into `tier` at `index` (0 = best). index=None appends to the bottom. Returns new score."""
    if tier not in TIERS:
        raise ValueError("tier must be liked, fine or disliked")
    others = ordered(conn, tier, exclude=place_id)
    pos = [o["rank_pos"] if o["rank_pos"] is not None else -i for i, o in enumerate(others)]
    idx = len(others) if index is None else max(0, min(int(index), len(others)))
    if not others:
        rp = 0.0
    elif idx == 0:
        rp = pos[0] + 1
    elif idx == len(others):
        rp = pos[-1] - 1
    else:
        rp = (pos[idx - 1] + pos[idx]) / 2
    conn.execute("UPDATE places SET tier=?, rank_pos=? WHERE id=?", (tier, rp, place_id))
    return scores(conn).get(place_id)

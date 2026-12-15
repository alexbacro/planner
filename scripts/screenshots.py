"""Regenerate docs/screenshots/*.png from a throwaway database holding only starter + sample data.

Never touches data/planner.db. Needs Playwright (not a project dependency):
    python3.12 -m venv /tmp/pw && /tmp/pw/bin/pip install playwright && /tmp/pw/bin/playwright install chromium
    /tmp/pw/bin/python scripts/screenshots.py            # or: --chromium /path/to/chrome-headless-shell
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / ".venv" / "bin" / "python"
OUT = ROOT / "docs" / "screenshots"
PORT = 8799
BASE = f"http://127.0.0.1:{PORT}/"

PREP = """
from datetime import date
from app import db, seed, sample
c = db.connect(); db.init(c); seed.run(c); seed.enrich(c)
sample.load(c, date.today())
db.set_setting(c, "llm_engine", "rules")   # deterministic ask-bar parsing, no local model needed
c.commit()
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chromium", help="path to a Chromium/headless-shell binary (default: Playwright's)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="planner-shots-"))
    env = {**os.environ, "PLANNER_DB": str(tmp / "demo.db"), "PLANNER_NO_FETCH": "1"}
    subprocess.run([str(PY), "-c", PREP], cwd=ROOT, env=env, check=True)
    server = subprocess.Popen([str(PY), "-m", "uvicorn", "app.server:app", "--host", "127.0.0.1", "--port", str(PORT)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(BASE + "api/sample", timeout=1)
                break
            except OSError:
                time.sleep(0.25)
        shoot(args.chromium)
    finally:
        server.terminate()
        server.wait(5)


def shoot(exe: str | None) -> None:
    errors: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch(**({"executable_path": exe} if exe else {}))

        def page(scheme="dark"):
            pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme=scheme)
            pg.on("pageerror", lambda e: errors.append(str(e)))
            return pg

        def snap(pg, name, full=False, wait=700):
            pg.wait_for_timeout(wait)
            pg.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
            print("saved", name)

        pg = page()
        # Today: the morning's auto-plan arrives as a proposal; approve it so the day has blocks
        pg.goto(BASE + "#today"); pg.wait_for_selector("[data-a=approve]")
        snap(pg, "today-proposal")
        pg.click("[data-a=approve]"); pg.wait_for_timeout(900)
        pg.goto("about:blank"); pg.goto(BASE + "#today"); pg.wait_for_selector("tr[data-evid]")
        snap(pg, "today")
        # Ask bar: plain English -> proposal (nothing changes until approved)
        pg.fill("#ask-input", "interview friday 9am downtown; need ~4h on my essay before thursday")
        pg.press("#ask-input", "Enter"); pg.wait_for_selector("[data-a=approve]")
        snap(pg, "ask-bar")
        pg.click("[data-a=approve]"); pg.wait_for_timeout(900)
        # Week grid + event drawer
        pg.goto("about:blank"); pg.goto(BASE + "#week"); pg.wait_for_selector(".wk .ev")
        snap(pg, "week")
        pg.locator(".ev[data-evid]").first.click(); pg.wait_for_selector("#ev-form")
        snap(pg, "event-drawer", wait=900)
        for tab, name, full in (("sleep", "sleep", True), ("fitness", "fitness", True)):
            pg.goto("about:blank"); pg.goto(BASE + f"#{tab}"); pg.wait_for_selector("svg")
            snap(pg, name, full=full, wait=1200)
        # Food: restaurants, a place drawer with the Beli-style ranking, the taste map
        pg.goto("about:blank"); pg.goto(BASE + "#food"); pg.wait_for_selector("[data-sub=restaurants]")
        pg.click("[data-sub=restaurants]"); pg.wait_for_selector("[data-place]")
        snap(pg, "food-restaurants")
        pg.locator("[data-place]").nth(0).click(); pg.wait_for_selector("#p-rank")
        pg.click("#p-rank"); pg.wait_for_selector("[data-tier]")
        snap(pg, "restaurant-drawer", wait=900)
        pg.goto("about:blank"); pg.goto(BASE + "#food"); pg.wait_for_selector("[data-sub=tastes]")
        pg.click("[data-sub=tastes]"); pg.wait_for_selector("svg")
        snap(pg, "taste-map", wait=1200)
        # Activities: learned habits + Around Chicago (seasonal list; live feeds are off here)
        pg.goto("about:blank"); pg.goto(BASE + "#activities"); pg.wait_for_selector("#disc-seg")
        pg.click("#disc-seg button[data-v=season]")
        snap(pg, "activities")
        # Light mode hero
        lt = page("light")
        lt.goto(BASE + "#today"); lt.wait_for_selector("tr[data-evid]")
        snap(lt, "today-light")
        b.close()
    if errors:
        sys.exit("page errors: " + "; ".join(errors))


if __name__ == "__main__":
    main()

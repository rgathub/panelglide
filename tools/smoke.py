"""Drive a running PanelGlide: smoke.py URL PASSWORD_FILE TITLE...   Processes the named comics, then pauses."""
import io
import sys
import time
from pathlib import Path

import httpx
from PIL import Image

url, password, titles = sys.argv[1], Path(sys.argv[2]).read_text().strip(), sys.argv[3:]
c = httpx.Client(base_url=url + "/api/", timeout=60)


def wait(what, check, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if value := check():
            return value
        time.sleep(0.5)
    sys.exit(f"gave up waiting for {what}: {c.get('status').json()}")


assert c.get("status").status_code == 401, "status must need a login"
assert c.post("login", json={"name": "admin", "password": "wrong"}).status_code == 401
c.post("login", json={"name": "admin", "password": password}).raise_for_status()
c.post("scan").raise_for_status()
time.sleep(1)       # it starts by itself
s = wait("the scan", lambda: (s := c.get("status").json()) and not any(one["scanning"] for one in s["libraries"]) and s, 600)
print("scan:", {one["name"]: one["error"] or one["counts"] for one in s["libraries"]})
comics = c.get("comics").json()
print("right-to-left:", sum(x["direction"] == "rtl" for x in comics), "with series:", sum(bool(x["series"]) for x in comics))
picked = [next(x for x in comics if t.lower() in x["title"].lower()) for t in titles]
for x in reversed(picked):  # the last one opened goes first
    c.post(f"comics/{x['id']}/process").raise_for_status()
libraries = {x["library"] for x in picked}
for key in libraries:
    c.put(f"libraries/{key}/finding", json={"running": True}).raise_for_status()
for x in picked:
    def finished(x=x):
        now = next(y for y in c.get("comics").json() if y["id"] == x["id"])
        return now if now["state"] in ("done", "failed") else None
    now, s = wait(x["title"], finished, 900), c.get("status").json()
    book = c.get(f"comics/{x['id']}").json()
    assert now["state"] == "done" and not any(p["reason"] == "unreadable page" for p in book["pages"]), now
    split = sum(p.get("mode") == "panels" for p in book["pages"])
    started = time.perf_counter()
    r = c.get(f"comics/{x['id']}/pages/{len(book['pages']) // 2}?width=1200")
    fresh = time.perf_counter() - started
    size = Image.open(io.BytesIO(r.content)).size
    print(f"{now['state']} {now['error']} {x['title']} [{x['direction']}]: {len(book['pages'])} pages, {split} split, "
          f"{now['unsure_pages']} unsure; page {size} in {fresh:.2f} s; {s['pages_per_minute']} pages/min on {s['worker']}")
for key in libraries:
    c.put(f"libraries/{key}/finding", json={"running": False}).raise_for_status()
wait("the pause", lambda: not c.get("status").json()["current"], 60)
print("paused:", {one["name"]: one["counts"] for one in c.get("status").json()["libraries"]})

"""What several test files use: small comics, signing in, and asking the server."""
import hashlib
import io
import json
import os
import struct
import threading
import zipfile
import zlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from panelglide import accounts, worker
from panelglide.columns import Block
from panelglide.detect import Detection
from panelglide.fetch import FetchError
from panelglide.finders import FILES, PAIR
from panelglide.order import Box
from panelglide.web import Scanner, create_app

NEW = "a longer one"
REAL_COST = dict(accounts.COST)       # before conftest.py makes it a low one


def give(client, kid, *comics, tagged=True):
    assert client.put(f"/api/tags/{kid.tag}/comics", json={"comics": comics, "tagged": tagged}).status_code == 204


def titles(c, library=None):
    return [x["title"] for x in c.get("/api/comics", params={"library": library} if library else {}).json()]


OPF = """<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Good, Vol. 1</dc:title><dc:creator>An Author</dc:creator><dc:subject>Manga</dc:subject>
<meta name="calibre:series" content="Good"/><meta name="calibre:series_index" content="1"/></metadata></package>"""


def make_comic(path, pages=2, colour=0, bad=None):
    """The same comic is the same file, whenever it is made: a name alone would note the time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for i in range(pages):
            out = io.BytesIO()
            Image.new("RGB", (900, 1200), (colour, i, 0)).save(out, "PNG")
            z.writestr(zipfile.ZipInfo(f"{i}.png"), b"broken" if i == bad else out.getvalue())


class Detector:
    device = "cpu"
    name = "pair-1"

    def __init__(self, hook=lambda: None):
        self.hook = hook

    def detect(self, rgb):
        self.hook()
        return Detection([Box(0, 0, .5, 1), Box(.5, 0, .5, 1)], .9, "panels")


class Looker:
    """Stands in for the layout model: two columns on every page, or what `says` gives for a page with this much green, which is its number."""
    device = "cpu"

    def __init__(self, says=lambda number: None, hook=lambda: None):
        self.says, self.hook = says, hook

    def detect(self, rgb):
        self.hook()
        return self.says(int(rgb[0, 0, 1])) or ([Block("text", .9, .1, .1, .48, .9), Block("text", .9, .52, .1, .9, .9)], 0.0)


def model_files(store):
    """Of the two models that people download, so that they can be chosen. No test loads them."""
    (store.data / "models").mkdir(exist_ok=True)
    for name in FILES[PAIR]:
        (store.data / "models" / name).touch()
        os.utime(store.data / "models" / name, (0, 0))      # not just copied


def mount(store, folder="comics"):
    """Make the library from before version 9 the one in this folder of the mount, as tests have it. Its comics are done by `Detector`."""
    model_files(store)
    store.set("finder", "pair")
    with store.db() as db:
        db.execute("UPDATE libraries SET folder=?, removed=0 WHERE id='main'", (folder,))
    return store


def rows(store):
    with store.db() as db:
        return {r["title"]: dict(r) for r in db.execute("SELECT * FROM comics")}


def work(store, library, detector=None):
    store.set_finding(True)
    comic = store.claim()
    worker.process(store, library.parent, comic, detector or Detector())
    return store.comic(comic["id"])


def sign_in(client, password="secret", name="admin"):
    return client.post("/api/login", json={"name": name, "password": password}).status_code


def stored_rar(path, files):
    """A minimal uncompressed RAR4 archive."""
    def block(kind, flags, body, data=b""):
        head = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
        return struct.pack("<H", zlib.crc32(head) & 0xFFFF) + head + data

    out = b"Rar!\x1a\x07\x00" + block(0x73, 0, bytes(6))
    for name, data in files.items():
        raw = name.encode("ascii")
        out += block(0x74, 0x8000, struct.pack("<IIBIIBBHI", len(data), len(data), 3, zlib.crc32(data), 0x5A000000,
                                               20, 0x30, len(raw), 0o100644) + raw, data)
    path.write_bytes(out + block(0x7B, 0x4000, b""))


def by_title(client):
    return {c["title"]: c for c in client.get("/api/comics").json()}


def with_info(path, xml, name="ComicInfo.xml", pages=2):
    make_comic(path, pages)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr(name, xml)


def details(c, key):
    return c.get(f"/api/comics/{key}/details").json()


def put_details(c, key, status=204, **changes):
    answer = c.put(f"/api/comics/{key}/details", json=changes)
    assert answer.status_code == status, answer.text
    return answer


ONE, TWO = "1" * 32, "2" * 32
WHOLE = {"chapter": 1, "panel": 2, "start": 40, "end": 50, "text": "some words", "color": "yellow", "note": ""}


def put_highlight(c, book, key=ONE, **more):
    return c.put(f"/api/comics/{book}/highlights/{key}", json={**WHOLE, **more}).status_code


def art(im, x0, y0, x1, y1):
    rng = np.random.default_rng(2)
    noise = rng.integers(0, 255, ((y1 - y0) // 8 + 1, (x1 - x0) // 8 + 1), dtype=np.uint8)
    noise = cv2.resize(noise, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST)
    im[y0:y1, x0:x1] = noise[..., None]


def page(*rects):
    im = np.full((1500, 1000, 3), 255, np.uint8)
    for r in rects:
        art(im, *r)
    return im


def article(key, title, *, born=1948, died=None, index=1, also=(), image=None, more="", text="An author is a writer."):
    years = [f"Category:{born} births"] if born else []
    years += [f"Category:{died} deaths"] if died else []
    return {"pageid": key, "title": title, "index": index, "description": "Writer of comics", "extract": text,
            "fullurl": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}", "redirects": [{"title": t} for t in also],
            "categories": [{"title": c} for c in years], **({"pageimage": image} if image else {}), "wikitext": more}


def on_commons(name, by='<a href="//x">Pat Lens</a>'):
    return {"title": "File:" + name.replace("_", " "), "imageinfo": [{
        "thumburl": "https://thumb.wikimedia.org/t/500px-a.jpg?utm_source=x", "descriptionurl": "https://commons.wikimedia.org/wiki/File:" + name,
        "extmetadata": {"Artist": {"value": by}, "LicenseShortName": {"value": "CC BY-SA 3.0"},
                        "LicenseUrl": {"value": "http://creativecommons.org/licenses/by-sa/3.0"}}}]}


class Web:
    """Stands in for fetch.get: Wikipedia with these articles, Wikimedia Commons and Open Library."""

    def __init__(self, articles=(), commons=(), library=(), busy=0):
        self.articles, self.commons, self.library, self.busy, self.asked = list(articles), list(commons), dict(library), busy, []

    def __call__(self, url, **_):
        self.asked.append(url)
        if self.busy:
            self.busy -= 1
            raise FetchError("en.wikipedia.org answered 429", 429)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if parts.hostname == "en.wikipedia.org":
            pages = self.articles
            if "pageids" in q:
                pages = [a for a in pages if str(a["pageid"]) in q["pageids"].split("|")]
            if "revisions" in q["prop"]:
                pages = [{"pageid": a["pageid"], "revisions": [{"slots": {"main": {"content": a["wikitext"]}}}]} for a in pages]
            answer = {"query": {"pages": pages}} if pages else {"batchcomplete": True}
        elif parts.hostname == "commons.wikimedia.org":
            known = {c["title"]: c for c in self.commons}
            answer = {"query": {"pages": [known.get(t.replace("_", " "), {"title": t, "missing": True}) for t in q["titles"].split("|")]}}
        else:
            answer = self.library.get(parts.path, {"docs": []})
        return json.dumps(answer).encode(), "application/json"


@lru_cache
def comic(colour=77, pages=2):      # kept, because a ZIP file notes the time it was made. Not a colour of the library
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for i in range(pages):
            page = io.BytesIO()
            Image.new("RGB", (900, 1200), (colour, i, 99)).save(page, "PNG")
            z.writestr(f"{i}.png", page.getvalue())
    return out.getvalue()


def sums(root):
    return {p.as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


def made(store, folders):
    scanner = Scanner(store, folders)
    scanner.start = scanner.run
    app = create_app(store, folders, "secret", scanner=scanner)
    scanner.run()
    return TestClient(app)


def person(client, **profile):
    key = client.post("/api/users", json={"name": "Ann", "password": NEW, "upload": True, "tag_access": "all", **profile}).json()["id"]
    c = TestClient(client.app)
    assert sign_in(c, NEW, "Ann") == 200
    c.id = key
    return c


def begin(c, name, size, library="uploads"):
    return c.post("/api/uploads", json={"library": library, "name": name, "size": size})


def send(c, name, data, step=1000, library="uploads"):
    key = begin(c, name, len(data), library).json()["id"]
    for at in range(0, len(data), step):
        r = c.put(f"/api/uploads/{key}", params={"at": at}, content=data[at:at + step])
        assert r.json() == {"received": min(len(data), at + step)}
    return c.post(f"/api/uploads/{key}/finish")


def colour(c, key, **params):
    r = c.get(f"/api/comics/{key}/cover", params=params)
    return Image.open(io.BytesIO(r.content)).convert("RGB").getpixel((5, 5))


def read_only(monkeypatch, *roots):
    real = os.access
    monkeypatch.setattr(os, "access", lambda p, mode: Path(p) not in roots and real(p, mode))


SYNSETS = {
    "1-n": ("a small rodent", ["a mouse in the kitchen"], ["mouse"]), "2-n": ("a device that moves a pointer", [], ["mouse", "computer mouse"]),
    "3-v": ("move fast on foot", [{"text": "Don't run", "source": "Someone"}], ["run", "sprint"]), "4-n": ("a score in baseball", [], ["run"]),
    "5-a": ("large", ["a big house"], ["big", "large"]), "6-s": ("of Poland", [], ["Polish"]), "7-v": ("make shiny", [], ["polish", "shine"]),
    "8-n": ("a low voice", [], ["bass"]), "9-n": ("a fish", [], ["bass"]), "10-v": ("come to an end", [], ["stop"]), "11-n": ("a large fruit", [], ["jackfruit", "jack"]),
}
WORDS = {
    "mouse": {"n": (["mice"], ["1-n", "2-n"])}, "run": {"v": (["ran", "running"], ["3-v"]), "n": ([], ["4-n"])}, "big": {"a": (["bigger"], ["5-a"])},
    "Polish": {"a": ([], ["6-s"])}, "polish": {"v": ([], ["7-v"])}, "bass": {"n-1": ([], ["8-n"]), "n-2": ([], ["9-n"])}, "stop": {"v": ([], ["10-v"])},
}


def release(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("src/yaml/frames.json", json.dumps({"vii": "Somebody ----s"}))
        z.writestr("src/yaml/noun.animal.json", json.dumps({
            key: {"definition": [text], "members": members, "partOfSpeech": key[-1], **({"example": examples} if examples else {})} for key, (text, examples, members) in SYNSETS.items()}))
        for letter in {w[0].lower() for w in WORDS}:
            z.writestr(f"src/yaml/entries-{letter}.json", json.dumps({
                word: {pos: {"sense": [{"id": f"{word}{s}", "synset": s} for s in senses], **({"form": forms} if forms else {})} for pos, (forms, senses) in entries.items()}
                for word, entries in WORDS.items() if word[0].lower() == letter}))
    return path


def held(turns, most):
    """All turns taken, until the returned function is called."""
    go, there, threads = threading.Event(), threading.Barrier(most + 1), []

    def hold():
        with turns.turn():
            there.wait(10)
            go.wait(20)
    for _ in range(most):
        threads.append(threading.Thread(target=hold))
        threads[-1].start()
    there.wait(10)

    def end():
        go.set()
        for t in threads:
            t.join(10)
    return end

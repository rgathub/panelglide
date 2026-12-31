"""Panels that go from one PanelGlide to another."""
import io
import json
import sqlite3
import zipfile
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from helpers import NEW, OPF, Detector, make_comic, mount, sign_in, stored_rar
from PIL import Image

from panelglide import exchange, worker
from panelglide.archive import checksums, list_pages, read_page
from panelglide.scan import scan
from panelglide.store import Store
from panelglide.web import create_app

OPF = OPF.replace("Manga", "Comics")        # read from left to right
TOP, BOTTOM = {"x": 0, "y": 0, "w": 1, "h": .5}, {"x": 0, "y": .5, "w": 1, "h": .5}
LEFT, RIGHT = {"x": 0, "y": 0, "w": .5, "h": 1}, {"x": .5, "y": 0, "w": .5, "h": 1}


class NoDetector(Detector):
    def detect(self, rgb):
        raise AssertionError("nothing was left to find")


class Place:
    """One PanelGlide."""

    def __init__(self, folder):
        self.mount, self.comics = folder, folder / "comics"
        self.comics.mkdir(parents=True)
        self.store = mount(Store(folder / "data"))
        self.client = TestClient(create_app(self.store, folder, "secret"))
        assert sign_in(self.client) == 200

    def scan(self, *found, detector=None):
        """Look through the library, and find the panels of these comics, or of all."""
        scan(self.store, self.mount)
        self.store.set_finding(True)
        while found != (None,) and (comic := self.store.claim()):
            worker.process(self.store, self.mount, comic, detector or Detector())
        return self

    def one(self):
        with self.store.db() as db:
            key, = db.execute("SELECT id FROM comics WHERE missing=0").fetchone()
        return self.store.comic(key)

    def pages(self):
        return self.store.pages(self.one()["id"])

    def fix(self, page, *panels):
        self.store.correct(self.one()["id"], page, {"mode": "panels" if panels else "full", "panels": list(panels)})

    def file(self):
        answer = self.client.get(f"/api/comics/{self.one()['id']}/panels/file")
        assert answer.status_code == 200, answer.text
        return answer.content

    def look(self, data, status=200, **asked):
        answer = self.client.post("/api/panels/files", content=data, params=asked)
        assert answer.status_code == status, answer.text
        return answer.json()

    def take(self, data, confirmed=(), **asked):
        found = self.look(data, **asked)
        answer = self.client.post(f"/api/panels/files/{found['id']}", json={"confirmed": list(confirmed), **asked})
        assert answer.status_code == 200, answer.text
        return found["entries"], answer.json()["comics"]


@pytest.fixture
def here(tmp_path):
    place = Place(tmp_path / "here")
    make_comic(place.comics / "An Author" / "Good" / "good.cbz", 4)
    (place.comics / "An Author" / "Good" / "metadata.opf").write_text(OPF, "utf-8")
    place.scan()
    place.fix(1, TOP, BOTTOM)
    return place


@pytest.fixture
def there(tmp_path):
    return Place(tmp_path / "there")


def repacked(source, target, prefix="", more=(), without=(), pack=zipfile.ZIP_DEFLATED):
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", pack) as z:
        for name, data in more:
            z.writestr(name, data)
        for name in list_pages(source):
            if name not in without:
                z.writestr(prefix + name, read_page(source, name))


def picture(size=(900, 1200), colour=200):
    out = io.BytesIO()
    Image.new("RGB", size, (colour, 1, 2)).save(out, "PNG")
    return out.getvalue()


def good(place):
    return place.comics / "An Author" / "Good" / "good.cbz"


def test_the_same_pages_have_the_same_checksums_however_they_are_packed(here, tmp_path):
    source = good(here)
    sums = [s for _, s in checksums(source)]
    assert len(set(sums)) == 4 and None not in sums
    repacked(source, tmp_path / "a.cbz", "folder/")
    stored_rar(tmp_path / "a.cbr", {n: read_page(source, n) for n in list_pages(source)})
    for other in ("a.cbz", "a.cbr"):
        assert [s for _, s in checksums(tmp_path / other)] == sums, other


def test_a_file_says_what_it_is_for_and_nothing_private(here):
    data = here.file()
    one = json.loads(data)
    assert one["format"] == "panelglide-panels" and one["version"] == 1
    assert one["comic"] == {"title": "Good, Vol. 1", "authors": ["An Author"], "series": "Good", "number": 1, "language": None}
    assert one["hashes"]["file"] == here.one()["fingerprint"] and len(one["hashes"]["pages"]) == 64
    assert one["pages"][1]["corrected"] is True and one["pages"][1]["panels"] == [TOP, BOTTOM] and "corrected" not in one["pages"][0]
    assert b"good.cbz" not in data and b"0.png" not in data and b"admin" not in data


@pytest.mark.parametrize("kind", ["renamed", "repacked", "rar"])
def test_the_same_comic_needs_no_finding(here, there, kind):
    source = good(here)
    if kind == "renamed":
        (there.comics / "x.cbz").write_bytes(source.read_bytes())
    elif kind == "repacked":
        repacked(source, there.comics / "other name.cbz", "deep/")
    else:
        stored_rar(there.comics / "x.cbr", {n: read_page(source, n) for n in list_pages(source)})
    there.scan(None)
    entries, changed = there.take(here.file())
    assert changed == 1 and entries[0]["state"] == "ready"
    assert {k: entries[0]["comics"][0][k] for k in ("pages", "of", "changes", "corrected", "kept")} == {"pages": 4, "of": 4, "changes": 4, "corrected": 1, "kept": 0}
    comic = there.one()
    assert comic["state"] == "done" and comic["page_count"] == 4 and comic["finder"] == "pair-1"
    assert [p["panels"] for p in there.pages()] == [p["panels"] for p in here.pages()] and there.pages()[1]["corrected"]
    there.scan(detector=NoDetector())
    assert there.look(here.file())["entries"][0]["state"] == "same"


def test_nothing_is_saved_by_looking(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    found = there.look(here.file())
    assert there.one()["state"] == "queued" and there.pages() is None and not there.store.corrections_of(there.one()["id"])
    assert there.client.delete(f"/api/panels/files/{found['id']}").status_code == 204
    assert there.client.post(f"/api/panels/files/{found['id']}", json={}).status_code == 404


def test_only_what_is_missing_is_found(here, there):
    repacked(good(here), there.comics / "x.cbz", more=[("00 credits.png", picture())])
    there.scan(None)
    seen = []
    entries, changed = there.take(here.file())
    assert changed == 1 and entries[0]["state"] == "ready" and entries[0]["comics"][0]["pages"] == 4 and entries[0]["comics"][0]["of"] == 5
    assert there.one()["state"] == "queued"
    there.scan(detector=Detector(lambda: seen.append(1)))
    assert len(seen) == 1 and there.one()["state"] == "done"
    assert [p["panels"] for p in there.pages()][1:] == [p["panels"] for p in here.pages()]
    there.store.retry(there.one()["id"])        # finding them again looks at all of them
    there.scan(detector=Detector(lambda: seen.append(1)))
    assert len(seen) == 6


def test_pages_that_wait_follow_the_direction(here, there):
    repacked(good(here), there.comics / "x.cbz", more=[("00 credits.png", picture())])
    there.scan(None)
    there.take(here.file())
    there.store.set_direction(there.one()["id"], "rtl")
    there.scan()
    assert there.pages()[1]["panels"] == [RIGHT, LEFT]


def test_a_correction_made_here_stays(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan()
    there.fix(1, LEFT, RIGHT)
    here.fix(2, TOP, BOTTOM)
    entries, changed = there.take(here.file())
    assert changed == 1 and entries[0]["comics"][0]["kept"] == 1 and entries[0]["comics"][0]["corrected"] == 1
    assert there.pages()[1]["panels"] == [LEFT, RIGHT] and there.pages()[2]["panels"] == [TOP, BOTTOM]
    there.store.correct(there.one()["id"], 2, None)     # beneath it is what was found here
    assert there.pages()[2]["panels"] == [LEFT, RIGHT]


def test_one_page_that_is_the_same_is_no_match(here, there):
    source = good(here)
    repacked(source, there.comics / "x.cbz", more=[(f"9{i}.png", picture(colour=i)) for i in range(5)], without=list_pages(source)[1:])
    there.scan(None)
    entries, changed = there.take(here.file())
    assert not changed and entries[0]["state"] == "missing" and entries[0]["comics"] == []


def another_scan(place, size=(450, 600), pages=4):
    folder = place.comics / "An Author" / "Good"
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "scan.cbz", "w") as z:
        for i in range(pages):
            z.writestr(f"{i}.png", picture(size, 100 + i))
    (folder / "metadata.opf").write_text(OPF, "utf-8")
    place.scan(None)


def test_another_scan_is_only_taken_when_confirmed(here, there):
    another_scan(there)
    entries, changed = there.take(here.file())
    assert not changed and entries[0]["state"] == "unsure" and there.pages() is None
    _, changed = there.take(here.file(), [{"entry": 0, "comic": there.one()["id"]}])
    assert changed == 1 and there.one()["state"] == "done"
    page = there.pages()[1]
    assert page["panels"] == [TOP, BOTTOM] and (page["width"], page["height"]) == (450, 600)


@pytest.mark.parametrize("other", [{"size": (600, 450)}, {"pages": 5}])
def test_another_shape_or_number_of_pages_is_not_suggested(here, there, other):
    another_scan(there, **other)
    assert there.look(here.file())["entries"][0]["state"] == "missing"


def test_for_a_chosen_comic_its_name_does_not_matter(here, there):
    another_scan(there)
    data = json.loads(here.file())
    data["comic"]["title"] = "Something else"
    data = json.dumps(data)
    assert there.look(data)["entries"][0]["state"] == "missing"
    key = there.one()["id"]
    entries, changed = there.take(data, [{"entry": 0, "comic": key}], comic=key)
    assert entries[0]["state"] == "unsure" and changed == 1


def test_a_library(here, there):
    make_comic(here.comics / "two.cbz", 3, colour=7)
    make_comic(here.comics / "not done.cbz", 2, colour=8)
    here.scan(None)
    comic = here.store.claim()
    while comic["path"] != "two.cbz":
        here.store.release(comic["id"])
        here.store.bump(next(r["id"] for r in here.store.library({"id": "admin", "admin": 1}) if r["path"] == "two.cbz"))
        comic = here.store.claim()
    worker.process(here.store, here.mount, comic, Detector())
    library = next(one["id"] for one in here.store.libraries())
    answer = here.client.get(f"/api/libraries/{library}/panels/file")
    assert answer.status_code == 200 and "panels.zip" in answer.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(answer.content)) as z:
        assert z.testzip() is None and sorted(z.namelist()) == ["Good, Vol. 1.json", "two.json"]
    (there.comics / "b.cbz").write_bytes((here.comics / "two.cbz").read_bytes())
    there.scan(None)
    entries, changed = there.take(answer.content)
    assert changed == 1 and sorted(e["state"] for e in entries) == ["missing", "ready"]


def test_panels_are_sorted_for_the_direction_here(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    here.store.set_direction(here.one()["id"], "ltr")
    there.store.set_direction(there.one()["id"], "rtl")
    there.take(here.file())
    assert there.pages()[0]["panels"] == [RIGHT, LEFT] and there.one()["direction"] == "rtl"


def turned(place, data, *ids, confirmed=()):
    found = place.look(data)
    answer = place.client.post(f"/api/panels/files/{found['id']}", json={"directions": list(ids), "confirmed": list(confirmed)})
    assert answer.status_code == 200, answer.text
    return answer.json()["comics"]


def test_the_direction_can_be_taken_over(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    here.store.set_direction(here.one()["id"], "rtl")
    here.fix(0, RIGHT, LEFT)
    theirs, one = here.pages(), there.one()["id"]
    comic, = there.look(here.file())["entries"][0]["comics"]
    assert (comic["direction"], comic["chosen"]) == ("rtl", False)
    assert turned(there, here.file(), one) == 1
    assert there.one()["direction"] == "rtl" and [p["panels"] for p in there.pages()] == [p["panels"] for p in theirs]
    comic, = there.look(here.file())["entries"][0]["comics"]
    assert (comic["direction"], comic["chosen"], comic["changes"]) == (None, False, 0)


def test_the_direction_alone_can_be_taken_over(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    there.take(here.file())
    here.store.set_direction(here.one()["id"], "rtl")
    entry, = there.look(here.file())["entries"]
    assert entry["state"] == "same" and entry["comics"][0]["direction"] == "rtl"
    assert turned(there, here.file()) == 0 and there.one()["direction"] == "ltr"
    assert turned(there, here.file(), there.one()["id"]) == 1 and there.one()["direction"] == "rtl"
    assert there.look(here.file())["entries"][0]["state"] == "same"


def test_corrections_from_an_import_follow_the_direction_later(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    here.store.set_direction(here.one()["id"], "rtl")
    here.fix(0, RIGHT, LEFT)
    here.fix(2, RIGHT, LEFT)
    there.take(here.file())
    assert there.pages()[0]["panels"] == [LEFT, RIGHT]
    there.fix(2, LEFT)        # this one is a correction of one's own
    assert turned(there, here.file(), there.one()["id"]) == 1
    assert there.pages()[0]["panels"] == [RIGHT, LEFT] and there.pages()[2]["panels"] == [LEFT]


def test_corrections_follow_a_direction_that_is_changed_by_hand(here):
    one = here.one()["id"]
    before = here.one()["direction"]
    usual, other = ([RIGHT, LEFT], [LEFT, RIGHT]) if before == "rtl" else ([LEFT, RIGHT], [RIGHT, LEFT])
    here.fix(0, *usual)
    here.fix(2, *other)         # an order of one's own
    here.store.set_direction(one, "ltr" if before == "rtl" else "rtl")
    assert here.pages()[0]["panels"] == other and here.pages()[2]["panels"] == other
    assert here.pages()[1]["panels"] == [TOP, BOTTOM]
    here.store.set_direction(one, before)
    assert here.pages()[0]["panels"] == usual


def test_the_preview_knows_corrections_of_an_earlier_import(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    here.store.set_direction(here.one()["id"], "rtl")
    here.fix(0, RIGHT, LEFT)
    there.take(here.file())
    comic, = there.look(here.file())["entries"][0]["comics"]
    assert (comic["changes"], comic["kept"], comic["direction"]) == (0, 0, "rtl")
    there.fix(0, TOP)
    comic, = there.look(here.file())["entries"][0]["comics"]
    assert (comic["changes"], comic["kept"]) == (0, 1)


def test_an_order_chosen_there_is_taken_over_with_the_direction(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    here.store.set_direction(here.one()["id"], "rtl")
    here.fix(0, LEFT, RIGHT)        # not the usual order
    there.take(here.file())
    assert turned(there, here.file(), there.one()["id"]) == 1
    assert there.pages()[0]["panels"] == [LEFT, RIGHT] and there.pages()[1]["panels"] == here.pages()[1]["panels"]


@pytest.mark.parametrize("manga", [False, True])
def test_a_direction_chosen_here_is_told(here, there, manga):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    if manga:       # its own files say so
        with zipfile.ZipFile(there.comics / "x.cbz", "a") as z:
            z.writestr("ComicInfo.xml", "<ComicInfo><Manga>YesAndRightToLeft</Manga></ComicInfo>")
    there.scan(None)
    there.store.set_direction(there.one()["id"], "rtl")
    comic, = there.look(here.file())["entries"][0]["comics"]
    assert (comic["direction"], comic["chosen"]) == ("ltr", not manga)


def test_a_direction_is_not_taken_from_a_comic_that_was_not_confirmed(here, there):
    another_scan(there)
    there.scan(None)
    here.store.set_direction(here.one()["id"], "rtl")
    one = there.one()["id"]
    assert turned(there, here.file(), one) == 0 and there.one()["direction"] == "ltr"
    assert turned(there, here.file(), one, confirmed=[{"entry": 0, "comic": one}]) == 1 and there.one()["direction"] == "rtl"


def test_unsure_pages_follow_the_sureness_of_the_library_here(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    key = here.one()["id"]
    result = here.store.read_panels(key)
    result["pages"][0].update(mode="full", reason="unsure", panels=[], maybe=[LEFT, RIGHT], sure=.8)
    here.store.write_json(here.store.panels / f"{key}.json", result)
    there.take(here.file())
    library = there.one()["library"]
    assert there.pages()[0]["mode"] == "full" and there.one()["unsure_pages"] == 1
    there.store.set_sureness(library, "pair", 75)
    assert there.pages()[0]["panels"] == [LEFT, RIGHT]


def changed(data, **page):
    one = json.loads(data)
    one["pages"][0].update(page)
    return json.dumps(one)


def test_bad_files_are_refused(here, monkeypatch):
    data, one = here.file(), json.loads(here.file())
    before = here.pages()
    for bad in (b"", b"no", b"PK\x03\x04 no zip", b"[]", b'{"format": "panelglide-panels"}', b"[" * 100_000, json.dumps({**one, "format": "other"}), json.dumps({**one, "pages": []}),
                changed(data, panels=[{**LEFT, "x": .9}]), changed(data, panels=[{**LEFT, "w": 0}]), changed(data, mode="full"), changed(data, panels=[]),
                changed(data, width=-1), changed(data, checksum="../../x"), data.replace(b'"width":900', b'"width":NaN', 1)):
        here.look(bad, 422)
    assert "newer" in here.look(json.dumps({**one, "version": 2, "pages": "changed"}), 422)["detail"]
    assert here.look(json.dumps({**one, "later": 1}))["entries"][0]["state"] == "same"       # what is added to the format does no harm
    monkeypatch.setattr(exchange, "MAX_UPLOAD", 100)
    here.look(data, 413)
    assert here.pages() == before and len(list((here.store.data / "imports").iterdir())) == 1


def zipped(**files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(f"{name}.json", data)
    return out.getvalue()


def test_one_bad_file_in_a_zip_does_not_stop_the_others(here, monkeypatch):
    entries = here.look(zipped(bad="no", good=here.file()))["entries"]
    assert [(e["title"], e["state"]) for e in entries] == [("bad", "broken"), ("Good, Vol. 1", "same")]
    monkeypatch.setattr(exchange, "MAX_FILE", 10_000)
    assert here.look(zipped(bomb=b" " * 50_000_000))["entries"][0]["state"] == "broken"
    monkeypatch.setattr(exchange, "MAX_ALL", 15_000)
    here.look(zipped(a=b" " * 20_000, b=b" " * 20_000), 413)


def test_files_that_were_sent_do_not_stay(here, monkeypatch):
    here.look(here.file())
    monkeypatch.setattr(exchange, "KEPT", -10)
    here.look(here.file())
    assert len(list((here.store.data / "imports").iterdir())) == 1
    for key in ("..", "x" * 32, "%2e%2e%2fpanelglide.db"):
        assert here.client.post(f"/api/panels/files/{key}", json={}).status_code in (404, 405)


def test_only_for_admins(here):
    assert here.client.post("/api/users", json={"name": "Kid", "password": NEW, "tags": []}).status_code < 300
    kid, key = TestClient(here.client.app), here.one()["id"]
    assert sign_in(kid, NEW, "Kid") == 200
    assert kid.get(f"/api/comics/{key}/panels/file").status_code == 403
    assert kid.get(f"/api/libraries/{here.one()['library']}/panels/file").status_code == 403
    assert kid.post("/api/panels/files", content=here.file()).status_code == 403


def test_the_api(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    for place in (here, there):
        place.api = TestClient(place.client.app)
        place.api.headers["Authorization"] = f"Bearer {place.store.add_key('admin', 'Agent', None, admin=True)['key']}"
    data = here.api.get(f"/api/v1/comics/{here.one()['id']}/panels/export")
    assert data.status_code == 200 and data.content == here.file()
    assert here.api.get(f"/api/v1/libraries/{here.one()['library']}/panels/export").content[:2] == b"PK"
    assert there.api.get(f"/api/v1/comics/{there.one()['id']}/panels/export").status_code == 409
    found = there.api.post("/api/v1/panels/imports", content=data.content)
    assert found.status_code == 201 and found.json()["entries"][0]["state"] == "ready"
    assert there.api.post(f"/api/v1/panels/imports/{found.json()['id']}", json={}).json() == {"comics": 1}
    assert there.api.delete(f"/api/v1/panels/imports/{found.json()['id']}").status_code == 404
    with there.store.db() as db:
        assert tuple(db.execute("SELECT action, about, count FROM activity ORDER BY id DESC").fetchone()) == ("panels-import", there.one()["title"], 1)


def test_a_file_can_be_larger_than_other_requests(here):
    data = json.loads(here.file())
    big = zipped(good=json.dumps(data)) + b""
    out = io.BytesIO(big)
    with zipfile.ZipFile(out, "a", zipfile.ZIP_STORED) as z:
        z.writestr("filler.bin", b"\0" * 40 * 1024 ** 2)
    assert here.look(out.getvalue())["entries"][0]["state"] == "same"


def test_the_worker_finishes_while_an_import_goes_on(here, there, monkeypatch):
    repacked(good(here), there.comics / "x.cbz", more=[("00 credits.png", picture())])
    there.scan(None)
    plan, late = exchange.Exchange.plan, [1]

    def slow(self, comic, *more, **asked):
        made = plan(self, comic, *more, **asked)
        if late and not asked.get("look"):
            late.pop()
            there.scan()
        return made
    monkeypatch.setattr(exchange.Exchange, "plan", slow)
    _, changed = there.take(here.file())
    assert changed == 1 and not late and there.one()["state"] == "done"
    assert there.pages()[2]["panels"] == [TOP, BOTTOM] and not list(there.store.given.glob("*"))


def test_an_import_while_the_worker_is_at_it(here, there):
    """What the worker found is not written over the import, and the import waits for it."""
    repacked(good(here), there.comics / "x.cbz", more=[("00 credits.png", picture())])
    there.scan(None)
    there.store.set_finding(True)
    comic, count = there.store.claim(), []

    def hook():
        count.append(1)
        if len(count) == 5:
            there.take(here.file())
    worker.process(there.store, there.mount, comic, Detector(hook))
    assert there.one()["state"] == "queued" and list(there.store.given.glob("*"))
    there.scan()
    assert there.pages()[2]["panels"] == [TOP, BOTTOM] and not list(there.store.given.glob("*"))


def test_where_nothing_is_looked_for_the_other_pages_are_whole(here, there):
    repacked(good(here), there.comics / "x.cbz", more=[("00 credits.png", picture())])
    there.scan(None)
    there.store.set_finding(False)
    _, changed = there.take(here.file())
    assert changed == 1 and there.one()["state"] == "done" and there.one()["unsure_pages"] == 1
    pages = there.pages()
    assert pages[0]["mode"] == "full" and (pages[0]["width"], pages[0]["height"]) == (900, 1200) and pages[2]["panels"] == [TOP, BOTTOM]


def test_of_two_files_for_a_comic_the_corrected_one_is_used(here, there):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    plain = json.loads(here.file())
    plain["pages"][1].pop("corrected")
    entries, changed = there.take(zipped(a=json.dumps(plain), b=here.file()))
    assert [e["state"] for e in entries] == ["double", "ready"] and changed == 1 and there.pages()[1]["corrected"]


@pytest.mark.parametrize("done", [True, False])
def test_a_wrong_size_in_a_file_does_not_replace_a_correction(here, there, done):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan()
    there.fix(1, LEFT, RIGHT)
    if not done:
        there.store.retry(there.one()["id"])
        there.store.panels.joinpath(f"{there.one()['id']}.json").unlink()
    data = json.loads(here.file())
    data["pages"][1].update(width=90, height=120)
    there.take(json.dumps(data))
    assert there.store.corrections_of(there.one()["id"])["1.png"]["panels"] == [LEFT, RIGHT]
    data["pages"][1].update(width=120, height=90)
    there.take(json.dumps(data))
    assert there.store.corrections_of(there.one()["id"])["1.png"]["panels"] == [LEFT, RIGHT]


def test_two_ticked_files_for_one_comic_count_once(here, there):
    another_scan(there)
    key, data = there.one()["id"], here.file()
    _, changed = there.take(zipped(a=data, b=data), [{"entry": 0, "comic": key}, {"entry": 1, "comic": key}])
    assert changed == 1


def test_damaged_files_count_for_the_limit(here, monkeypatch):
    whole = bytearray(zipped(a=b" " * 20_000, b=b" " * 20_000))
    monkeypatch.setattr(exchange, "MAX_ALL", 25_000)
    whole[60] ^= 255
    here.look(bytes(whole), 413)
    monkeypatch.setattr(exchange, "MAX_BOXES", 1)
    here.look(here.file(), 422)


def other_panels(here):
    """A file in which a page that nobody corrected has panels that are never found here."""
    data = json.loads(here.file())
    data["pages"][0].update(mode="panels", panels=[LEFT, RIGHT])
    return json.dumps(data)


def waiting_again(here, there):
    """A comic with panels that is in line to be found again, and gets an import for some of its pages."""
    repacked(good(here), there.comics / "x.cbz", more=[("00 credits.png", picture())])
    there.scan()
    there.store.set_finding(False)
    there.store.ask(there.one()["id"])
    _, changed = there.take(other_panels(here))
    assert changed == 1 and there.one()["state"] == "queued" and list(there.store.given.glob("*"))


def test_an_import_counts_when_finding_again_is_called_off(here, there):
    waiting_again(here, there)
    there.store.set_finding(False)
    assert there.one()["state"] == "done" and there.pages()[1]["panels"] == [LEFT, RIGHT] and not list(there.store.given.glob("*"))


def test_an_import_counts_when_finding_again_fails(here, there):
    waiting_again(here, there)
    there.store.fail(there.store.claim()["id"], "broken")
    assert there.one()["state"] == "done" and there.one()["error"] == "broken"
    assert there.pages()[1]["panels"] == [LEFT, RIGHT] and not list(there.store.given.glob("*"))


def test_try_again_uses_the_import(here, there):
    repacked(good(here), there.comics / "x.cbz", more=[("00 credits.png", picture())])
    there.scan(None)
    there.store.set_finding(True)
    there.take(other_panels(here))
    there.store.fail(there.store.claim()["id"], "broken")
    assert there.one()["state"] == "failed"
    there.store.retry(there.one()["id"])
    there.scan()
    assert there.one()["state"] == "done" and there.pages()[1]["panels"] == [LEFT, RIGHT]


def test_the_worker_and_an_import_never_write_at_once(here, there, monkeypatch):
    (there.comics / "x.cbz").write_bytes(good(here).read_bytes())
    there.scan(None)
    there.store.set_finding(True)
    write, held = there.store.write_json, []

    def checked(path, value):
        if path.parent == there.store.panels:
            with closing(sqlite3.connect(there.store.file, timeout=0)) as db, pytest.raises(sqlite3.OperationalError):
                db.execute("BEGIN IMMEDIATE")
            held.append(path)
        write(path, value)
    monkeypatch.setattr(there.store, "write_json", checked)
    worker.process(there.store, there.mount, there.store.claim(), Detector())
    there.take(here.file())
    there.store.set_direction(there.one()["id"], "rtl")
    assert len(held) == 3


def test_a_comic_whose_pages_take_too_long_is_left_out(here, there, monkeypatch):
    another_scan(there)
    one, found = there.one()["id"], there.look(here.file())

    def never(self, comic, names, read=True):
        raise exchange.Damaged("damaged")
    with monkeypatch.context() as m:
        m.setattr(exchange.Exchange, "fits", lambda *_: True)
        m.setattr(exchange.Exchange, "shapes", never)
        answer = there.client.post(f"/api/panels/files/{found['id']}", json={"confirmed": [{"entry": 0, "comic": one}]})
    assert answer.status_code == 200 and answer.json() == {"comics": 0} and there.pages() is None
    assert there.take(here.file(), [{"entry": 0, "comic": one}])[1] == 1 and there.pages()

"""Uploading comics and covers in a real browser."""
import io
import os
import re
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from test_reader import BESIDE, browser, page, row, server, sign_in, sync_api, wait_until  # noqa: F401 (fixtures)

from panelglide.access import rule

pytestmark = pytest.mark.browser
expect = sync_api.expect


def comic(colour, pages=2, size=0):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for i in range(pages):
            picture = io.BytesIO()
            Image.new("RGB", (300, 450), (colour, i, 50)).save(picture, "PNG")
            z.writestr(f"{i}.png", picture.getvalue())
        if size:
            z.writestr("padding.txt", b"\0" * size)
    return out.getvalue()


def file(name, data):
    return {"name": name, "mimeType": "application/octet-stream", "buffer": data}


def add(page, *files):
    page.get_by_label("Files", exact=True).set_input_files(list(files))


def send(page):
    page.get_by_role("main").get_by_role("button", name="Upload", exact=True).click()


def choose(page, *files):
    add(page, *files)
    send(page)


def to_uploads(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_label("Library", exact=True).select_option("Uploads")
    page.goto(server.url + "/#/upload")
    expect(page.get_by_role("heading", name="Upload to Uploads")).to_be_visible()


def slow(page, ms=1500):
    page.evaluate("""(ms) => { const real = window.fetch; window.fetch = async (url, o) => {
        if (o?.method === "PUT" && url.includes("/uploads/")) await new Promise((r) => setTimeout(r, ms));
        return real(url, o); }; }""", ms)


def names(server):
    return sorted(p.relative_to(server.uploads).as_posix() for p in server.uploads.rglob("*") if p.is_file() and ".panelglide" not in p.as_posix())


def test_upload_several_then_edit_and_delete(page, server):
    to_uploads(page, server)
    expect(page.get_by_text("Finding panels is off")).to_have_count(0)       # it runs in this test
    there = next((server.library / "Author/Plain").glob("*.cbz")).read_bytes()
    choose(page, file("Saga v01.cbz", comic(10, size=9_000_000)), file("notes.pdf", b"x"), file("Saga v02.cbz", comic(20)),
           file("broken.cbz", b"not a comic"), file("again.cbz", there))
    expect(page.get_by_role("heading", name="2 added, 1 failed")).to_be_visible(timeout=15_000)
    expect(page.get_by_text("Not used: 1 file")).to_be_visible()
    expect(page.get_by_text("notes.pdf")).to_be_visible()
    expect(page.get_by_text("This file does not open as a comic")).to_be_visible()
    expect(page.get_by_text("You already have this comic")).to_be_visible()
    assert page.get_by_role("link", name="again").get_attribute("href").endswith(row(server, "Plain")["id"])
    assert names(server) == ["Saga/Saga v01/Saga v01.cbz", "Saga/Saga v02/Saga v02.cbz"]
    page.problems.clear()       # the browser notes every refused file
    page.get_by_role("button", name="Edit details").click()
    expect(page.get_by_text("2 comics").first).to_be_visible()
    page.get_by_role("link", name="Cancel").click()
    to_uploads(page, server)
    choose(page, file("Third.cbz", comic(30)))
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    page.get_by_role("link", name="Show in the library").click()
    expect(page.get_by_role("heading", name="3 comics")).to_be_visible()
    page.get_by_role("link", name="Third").click(position=BESIDE)
    page.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("deletes the file of Third")).to_be_visible()
    page.get_by_role("button", name="Keep it").click()
    page.get_by_role("button", name="Delete").click()
    page.get_by_role("button", name="Delete the file").click()
    expect(page.get_by_role("heading", name="2 comics")).to_be_visible()
    assert names(server) == ["Saga/Saga v01/Saga v01.cbz", "Saga/Saga v02/Saga v02.cbz"]
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    expect(page.get_by_role("button", name="Delete")).to_have_count(0)


def test_leaving_stops_the_uploads(page, server):
    to_uploads(page, server)
    slow(page)
    choose(page, file("One.cbz", comic(1)), file("Two.cbz", comic(2)))
    expect(page.get_by_text("Keep this page open")).to_be_visible()
    page.get_by_role("link", name="Series", exact=True).click()
    ask = page.get_by_role("alertdialog", name="Stop the uploads?")
    ask.get_by_role("button", name="Stay here").click()
    expect(page.get_by_role("heading", name="Upload to Uploads")).to_be_visible()
    page.get_by_role("link", name="Series", exact=True).click()
    ask.get_by_role("button", name="Leave").click()
    expect(page.get_by_role("heading", name="series")).to_be_visible()
    wait_until(lambda: not (server.uploads / ".panelglide-incoming").exists())
    page.wait_for_timeout(1800)
    assert names(server) == []
    page.problems.clear()       # a piece that was still on its way is refused


def test_goes_on_after_the_connection_is_lost(page, server):
    to_uploads(page, server)
    expect(page.get_by_role("button", name="Choose files")).to_be_visible()
    lost = []

    def first_fails(route):
        lost.append(1)
        route.abort() if len(lost) == 2 else route.continue_()
    page.route(re.compile(r"/api/uploads/[0-9a-f]+\?at="), first_fails)
    data = comic(5, size=9_000_000)
    choose(page, file("Long.cbz", data))
    expect(page.get_by_role("heading", name="1 added")).to_be_visible(timeout=15_000)
    assert len(lost) == 4 and (server.uploads / "Long/Long.cbz").read_bytes() == data
    page.problems.clear()


def test_who_sees_the_button(page, server):
    page.goto(server.url + "/#/settings/users/new")
    page.get_by_label("Name", exact=True).fill("Ann")
    page.get_by_label("Password", exact=True).fill("a longer one")
    page.get_by_label("May upload comics").check()
    page.get_by_role("button", name="Add user").click()
    expect(page.get_by_role("heading", name="Ann")).to_be_visible()
    expect(page.get_by_label("May upload comics")).to_be_checked()
    page.goto(server.url + "/#/settings/account")
    page.get_by_role("button", name="Sign out").click()
    sign_in(page, "a longer one", "Ann")
    to_uploads(page, server)
    expect(page.get_by_text("until the admin has tagged or rated it")).to_be_visible()
    choose(page, file("Hers.cbz", comic(8)))
    expect(page.get_by_text("Added. You will see it once")).to_be_visible()
    with server.store.db() as db:
        allowed, values = rule({"id": "admin"})
        assert db.execute(f"SELECT count(*) FROM comics c WHERE title='Hers' AND {allowed}", values).fetchone()[0] == 1


def test_own_cover_picture(page, server, tmp_path):
    key = row(server, "West 1")["id"]
    red = tmp_path / "red.png"
    Image.new("RGB", (400, 600), (250, 0, 0)).save(red)
    cover = page.locator(".item .cover img").first

    def top_left():
        expect(cover).to_be_visible()
        page.wait_for_function("(e) => e.complete && e.naturalWidth", arg=cover.element_handle())
        box = cover.bounding_box()
        if not box:
            return None, None       # another picture is just taking its place
        shot = page.screenshot(clip={"x": box["x"] + 30, "y": box["y"] + 60, "width": 2, "height": 2})
        return Image.open(io.BytesIO(shot)).convert("RGB").getpixel((0, 0))
    page.goto(f"{server.url}/#/comic/{key}")
    before = top_left()
    page.get_by_role("link", name="Edit details").click()
    page.get_by_role("tab", name="Cover").click()
    page.get_by_label("Cover picture").set_input_files(str(red))
    preview = page.get_by_alt_text("The new cover")
    expect(preview).to_be_visible()
    assert preview.evaluate("(e) => e.decode().then(() => e.naturalWidth)") == 400
    page.keyboard.press("Escape")
    page.get_by_role("alertdialog").get_by_role("button", name="Keep editing").click()
    page.get_by_role("button", name="Save and close").click()
    expect(page.get_by_role("dialog", name="Edit details")).to_have_count(0)
    wait_until(lambda: (c := top_left())[0] is not None and c[0] > 240 and c[1] < 15)
    page.get_by_role("link", name="Edit details").click()
    page.get_by_role("tab", name="Cover").click()
    expect(page.get_by_text("Your own picture.")).to_be_visible()
    page.get_by_role("button", name="Use the found cover").click()
    page.get_by_role("button", name="Save and close").click()
    expect(page.get_by_role("dialog", name="Edit details")).to_have_count(0)
    wait_until(lambda: top_left() == before)
    assert not list(server.store.covers.iterdir())


def test_phone(page, server):
    page.set_viewport_size({"width": 375, "height": 812})
    to_uploads(page, server)
    choose(page, file("A very long name of a comic without end " * 4 + ".cbz", comic(3)), file("x.pdf", b"x"))
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 375
    page.problems.clear()


def test_phone_can_answer_the_question(page, server):
    page.set_viewport_size({"width": 375, "height": 700})
    to_uploads(page, server)
    expect(page.get_by_role("button", name="Choose files")).to_be_visible()
    slow(page)
    choose(page, *[file(f"{i}.cbz", comic(60 + i)) for i in range(8)])
    expect(page.get_by_text("Keep this page open")).to_be_visible()
    page.get_by_role("link", name="Series", exact=True).click()
    ask = page.get_by_role("alertdialog", name="Stop the uploads?")
    expect(ask).to_be_visible()
    for name in ("Stay here", "Leave"):
        assert ask.get_by_role("button", name=name).evaluate("""(e) => { const b = e.getBoundingClientRect();
            return e.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2)); }"""), name
    ask.get_by_role("button", name="Leave").click()
    page.problems.clear()


def test_into_the_library_chosen_at_the_top(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_role("link", name="Upload").click()
    expect(page.get_by_role("heading", name="Upload to Comics")).to_be_visible()
    switch = page.get_by_label("Library", exact=True)
    switch.select_option("Uploads")
    expect(page.get_by_role("heading", name="Upload to Uploads")).to_be_visible()
    switch.select_option("Comics")
    expect(page.get_by_role("heading", name="Upload to Comics")).to_be_visible()
    slow(page, 800)
    data = comic(40)
    try:
        choose(page, file("Into comics.cbz", data))
        expect(switch).to_be_disabled()
        expect(page.get_by_role("heading", name="1 added")).to_be_visible()
        expect(switch).to_be_enabled()
        assert (server.library / "Into comics/Into comics.cbz").read_bytes() == data and names(server) == []
        page.get_by_role("link", name="Show in the library").click()
        page.get_by_role("link", name="Into comics").click(position=BESIDE)
        page.get_by_role("button", name="Delete").click()
        expect(page.get_by_text("from the folder of Comics")).to_be_visible()
        page.get_by_role("button", name="Delete the file").click()
        expect(page.get_by_role("link", name="Plain")).to_be_visible()
        assert not (server.library / "Into comics/Into comics.cbz").exists()
    finally:
        for left in (server.library / "Into comics/Into comics.cbz", server.library / ".panelglide"):
            left.unlink(missing_ok=True)


def test_a_library_that_is_only_read(page, server, monkeypatch):
    real = os.access
    monkeypatch.setattr(os, "access", lambda p, mode: Path(p) != server.library and real(p, mode))
    page.goto(server.url + "/#/library")
    page.get_by_role("link", name="Upload").click()
    expect(page.get_by_text("may only read the folder of this library")).to_be_visible()
    expect(page.get_by_text("You can upload to Uploads. Choose it at the top.")).to_be_visible()
    expect(page.get_by_role("button", name="Choose files")).to_have_count(0)
    page.get_by_label("Library", exact=True).select_option("Uploads")
    expect(page.get_by_role("button", name="Choose files")).to_be_visible()
    page.goto(server.url + "/#/settings/libraries")
    expect(page.get_by_text("takes uploads")).to_have_count(1)


OPF = b"""<?xml version='1.0' encoding='utf-8'?><package xmlns="http://www.idpf.org/2007/opf" version="2.0"><metadata
xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Lost Girls, Book 1</dc:title><dc:creator>Alan Moore</dc:creator>
<meta name="calibre:series" content="Lost Girls"/><meta name="calibre:series_index" content="1.0"/></metadata></package>"""


def picture(colour=(250, 0, 0)):
    out = io.BytesIO()
    Image.new("RGB", (300, 450), colour).save(out, "PNG")
    return out.getvalue()


def test_a_comic_with_its_cover_and_details(page, server):
    to_uploads(page, server)
    add(page, file("Lost Girls, Book 1 - Alan Moore.cbz", comic(70)), file("cover.jpg", picture()), file("metadata.opf", OPF), file("notes.txt", b"x"))
    expect(page.get_by_role("heading", name="1 comic")).to_be_visible()
    card = page.get_by_role("group", name="Lost Girls, Book 1 - Alan Moore.cbz")
    for label, value in (("Title", "Lost Girls, Book 1"), ("Author", "Alan Moore"), ("Series", "Lost Girls"), ("Number", "1")):
        expect(card.get_by_label(label, exact=True)).to_have_value(value)
    expect(card.get_by_text("with metadata.opf")).to_be_visible()
    shown = card.get_by_alt_text("Cover of Lost Girls, Book 1 - Alan Moore.cbz")
    expect(shown).to_be_visible()
    assert shown.evaluate("(e) => e.decode().then(() => e.naturalWidth)") == 300
    expect(page.get_by_text("notes.txt")).to_be_visible()
    assert names(server) == []      # nothing is sent yet
    card.get_by_label("Title", exact=True).fill(" ")
    send(page)
    expect(card.get_by_text("The title cannot be empty")).to_be_visible()
    card.get_by_label("Title", exact=True).fill("Book One")
    expect(card.get_by_text("Goes to Alan Moore/Lost Girls/Book One/")).to_be_visible()
    send(page)
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    assert names(server) == [f"Alan Moore/Lost Girls/Book One/{n}" for n in ("Lost Girls, Book 1 - Alan Moore.cbz", "cover.jpg", "metadata.opf")]
    page.get_by_role("link", name="Book One").click()
    expect(page.get_by_role("heading", name="Book One")).to_be_visible()
    expect(page.get_by_role("link", name="Alan Moore").first).to_be_visible()


def test_the_cover_can_be_chosen_after_the_comic(page, server):
    to_uploads(page, server)
    add(page, file("One.cbz", comic(71)))
    card = page.get_by_role("group", name="One.cbz")
    card.get_by_label("Series", exact=True).fill("Typed")
    add(page, file("front.png", picture()), file("metadata.opf", OPF))
    expect(card.get_by_label("Title", exact=True)).to_have_value("Lost Girls, Book 1")
    expect(card.get_by_label("Series", exact=True)).to_have_value("Typed")
    add(page, file("extra.txt", b"x"))
    expect(page.get_by_text("Not used: 1 file")).to_be_visible()
    send(page)
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    assert names(server) == [f"Alan Moore/Typed/Lost Girls, Book 1/{n}" for n in ("One.cbz", "cover.jpg", "metadata.opf")]
    page.get_by_role("button", name="Upload more").click()
    expect(page.get_by_role("group")).to_have_count(0)


def test_a_folder_with_several_comics(page, server, tmp_path):
    root = tmp_path / "Calibre"
    for i, title in enumerate(("First", "Second")):
        folder = root / "Ann Author" / f"{title} ({i + 7})"
        folder.mkdir(parents=True)
        (folder / f"{title} - Ann Author.cbz").write_bytes(comic(80 + i))
        (folder / "cover.jpg").write_bytes(picture())
    (root / "metadata.db").write_bytes(b"x")
    to_uploads(page, server)
    page.get_by_label("Folder", exact=True).set_input_files(str(root))
    expect(page.get_by_role("heading", name="2 comics")).to_be_visible()
    expect(page.get_by_text("Calibre/metadata.db")).to_be_visible()
    page.get_by_role("button", name="Remove Second - Ann Author.cbz").click()
    send(page)
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    assert names(server) == ["Ann Author/First/First - Ann Author.cbz", "Ann Author/First/cover.jpg"]


def test_dropping_files_and_a_cover_that_is_refused(page, server):
    to_uploads(page, server)
    expect(page.get_by_role("button", name="Choose files")).to_be_visible()
    page.evaluate("""(bytes) => { const d = new DataTransfer();
        d.items.add(new File([new Uint8Array(bytes)], "Dropped.cbz")); d.items.add(new File(["x"], "cover.jpg"));
        document.querySelector(".drop").dispatchEvent(new DragEvent("drop", { dataTransfer: d, bubbles: true, cancelable: true })); }""", list(comic(72)))
    expect(page.get_by_role("group", name="Dropped.cbz")).to_be_visible()
    send(page)
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    expect(page.get_by_text("cover.jpg was not used: This is not a JPEG")).to_be_visible()
    assert names(server) == ["Dropped/Dropped.cbz"]
    page.problems.clear()


def test_leaving_before_the_upload_asks(page, server):
    to_uploads(page, server)
    add(page, file("One.cbz", comic(73)))
    expect(page.get_by_label("Library", exact=True)).to_be_disabled()
    page.get_by_role("link", name="Series", exact=True).click()
    page.get_by_role("alertdialog", name="Leave without uploading?").get_by_role("button", name="Stay here").click()
    page.get_by_role("button", name="Reset").click()
    page.get_by_role("link", name="Series", exact=True).click()
    expect(page.get_by_role("heading", name="series")).to_be_visible()
    assert names(server) == []


def test_looking_up(page, server):
    def answer(route):
        url = route.request.url
        if "providers" in url:
            return route.fulfill(json=[{"id": "metron", "name": "Metron", "ready": True, "needs": [], "on": True}])
        if "Nothing" in url:
            return route.fulfill(json=[])
        found = {"provider": "metron", "id": "5", "title": "TPB" if "Keep" in url or url.endswith("/6") else "Found", "series": "Saga", "series_index": 3, "authors": [], "roles": [],
                 "publisher": "", "year": None, "genres": [], "description": "", "cover": None, "full": "results" in url}
        if "Keep" in url:
            found["id"] = "6"
        route.fulfill(json={**found, "authors": ["A", "B"]} if "results" in url else [found])
    page.route("**/api/match/**", answer)
    to_uploads(page, server)
    page.get_by_label("Look up details of new comics").check()
    add(page, file("Any.cbz", comic(74)), file("Nothing.cbz", comic(75)), file("Keep.cbz", comic(77)))
    kept = page.get_by_role("group", name="Keep.cbz")
    expect(kept.get_by_label("Author", exact=True)).to_have_value("A, B")
    expect(kept.get_by_label("Title", exact=True)).to_have_value("Keep")      # "TPB" is no title
    card, other = page.get_by_role("group", name="Any.cbz"), page.get_by_role("group", name="Nothing.cbz")
    expect(card.get_by_label("Title", exact=True)).to_have_value("Found")
    expect(card.get_by_label("Author", exact=True)).to_have_value("A, B")
    expect(other.get_by_text("Metron found nothing")).to_be_visible()
    send(page)
    expect(page.get_by_role("heading", name="3 added")).to_be_visible()
    assert names(server) == ["A, B/Saga/Found/Any.cbz", "A, B/Saga/Keep/Keep.cbz", "Nothing/Nothing.cbz"]


def test_choosing_a_cover_on_the_card(page, server):
    to_uploads(page, server)
    add(page, file("One.cbz", comic(76)))
    card = page.get_by_role("group", name="One.cbz")
    expect(card.get_by_text("The first page will be the cover")).to_be_visible()
    chosen, cover = card.get_by_label("Cover picture of One.cbz"), card.get_by_alt_text("Cover of One.cbz")
    chosen.set_input_files([file("notes.txt", b"x")])
    expect(card.get_by_text("must be a JPEG, PNG or WebP")).to_be_visible()
    chosen.set_input_files([{"name": "front.png", "mimeType": "image/png", "buffer": picture()}])
    expect(cover).to_be_visible()
    card.get_by_role("button", name="No cover").click()
    expect(cover).to_have_count(0)
    chosen.set_input_files([{"name": "front.png", "mimeType": "image/png", "buffer": picture()}])
    send(page)
    expect(card.get_by_text("Added to One/")).to_be_visible()
    assert names(server) == ["One/One.cbz", "One/cover.jpg"]
    key = row(server, "One")["id"]
    data = page.request.get(f"{server.url}/api/comics/{key}/cover").body()
    red, green, _ = Image.open(io.BytesIO(data)).convert("RGB").getpixel((50, 50))
    assert red > 240 and green < 15


def test_one_uploaded_comic_opens_in_the_edit_window(page, server):
    to_uploads(page, server)
    choose(page, file("Alone.cbz", comic(80)))
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    page.get_by_role("button", name="Edit details").click()
    expect(page.get_by_role("dialog", name="Edit details")).to_be_visible()
    expect(page.get_by_role("tab", name="Cover")).to_be_visible()
    expect(page.get_by_role("tab", name="Details")).to_be_focused()       # it listens for keys now
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog", name="Edit details")).to_have_count(0)
    expect(page.get_by_role("link", name="Alone")).to_be_visible()


def test_a_comic_that_is_only_a_number_is_not_looked_up_without_its_series(page, server):
    """"v01" alone finds some other book, whose details would go into the card."""
    asked = []

    def answer(route):
        url = route.request.url
        if "providers" in url:
            return route.fulfill(json=[{"id": "metron", "name": "Metron", "ready": True, "needs": [], "on": True}])
        asked.append(url)
        route.fulfill(json=[{"provider": "metron", "id": "5", "title": "Found", "series": "Saga", "series_index": 1, "authors": ["A"], "roles": [],
                             "publisher": "", "year": None, "genres": [], "description": "", "cover": None, "full": True}])
    page.route("**/api/match/**", answer)
    to_uploads(page, server)
    page.get_by_label("Look up details of new comics").check()
    add(page, file("v01.cbz", comic(78)))
    card = page.get_by_role("group", name="v01.cbz")
    expect(card.get_by_text("Type the series first")).to_be_visible()
    expect(card.get_by_label("Title", exact=True)).to_have_value("v01")
    assert asked == []
    card.get_by_label("Series", exact=True).fill("Saga")
    card.get_by_role("button", name="Look up").click()
    expect(card.get_by_label("Author", exact=True)).to_have_value("A")
    expect(card.get_by_text("Type the series first")).to_have_count(0)
    assert "q=Saga+v01&series=Saga" in asked[0]

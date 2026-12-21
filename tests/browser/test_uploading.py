"""Uploading comics and covers in a real browser."""
import io
import os
import re
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from test_reader import browser, page, row, server, sign_in, sync_api, wait_until  # noqa: F401 (fixtures)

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


def choose(page, *files):
    page.get_by_label("Files", exact=True).set_input_files(list(files))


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
    return sorted(p.name for p in server.uploads.iterdir() if not p.name.startswith("."))


def test_upload_several_then_edit_and_delete(page, server):
    to_uploads(page, server)
    expect(page.get_by_text("Finding panels is paused")).to_have_count(0)       # it runs in this test
    there = next((server.library / "Author/Plain").glob("*.cbz")).read_bytes()
    choose(page, file("Saga v01.cbz", comic(10, size=9_000_000)), file("notes.pdf", b"x"), file("Saga v02.cbz", comic(20)),
           file("broken.cbz", b"not a comic"), file("again.cbz", there))
    expect(page.get_by_role("heading", name="2 added, 2 failed")).to_be_visible(timeout=15_000)
    expect(page.get_by_text("Only CBZ and CBR files can be uploaded")).to_be_visible()
    expect(page.get_by_text("This file does not open as a comic")).to_be_visible()
    expect(page.get_by_text("You already have this comic")).to_be_visible()
    assert page.get_by_role("link", name="again.cbz").get_attribute("href").endswith(row(server, "Plain")["id"])
    assert names(server) == ["Saga v01.cbz", "Saga v02.cbz"]
    page.problems.clear()       # the browser notes every refused file
    page.get_by_role("button", name="Edit details").click()
    expect(page.get_by_text("2 comics").first).to_be_visible()
    page.get_by_role("link", name="Cancel").click()
    to_uploads(page, server)
    choose(page, file("Third.cbz", comic(30)))
    expect(page.get_by_role("heading", name="1 added")).to_be_visible()
    page.get_by_role("link", name="Show in the library").click()
    expect(page.get_by_role("heading", name="3 comics")).to_be_visible()
    page.get_by_role("link", name="Third").click()
    page.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("deletes the file of Third")).to_be_visible()
    page.get_by_role("button", name="Keep it").click()
    page.get_by_role("button", name="Delete").click()
    page.get_by_role("button", name="Delete the file").click()
    expect(page.get_by_role("heading", name="2 comics")).to_be_visible()
    assert names(server) == ["Saga v01.cbz", "Saga v02.cbz"]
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
    assert len(lost) == 4 and (server.uploads / "Long.cbz").read_bytes() == data
    page.problems.clear()


def test_who_sees_the_button(page, server):
    page.goto(server.url + "/#/settings/users/new")
    page.get_by_label("Name", exact=True).fill("Ann")
    page.get_by_label("Password", exact=True).fill("a longer one")
    page.get_by_label("May upload comics").check()
    page.get_by_role("button", name="Add user").click()
    expect(page.get_by_role("heading", name="Ann")).to_be_visible()
    expect(page.get_by_label("May upload comics")).to_be_checked()
    page.goto(server.url + "/#/settings")
    page.get_by_role("button", name="Sign out").click()
    sign_in(page, "a longer one", "Ann")
    to_uploads(page, server)
    expect(page.get_by_text("until the admin has tagged it")).to_be_visible()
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
    expect(page.get_by_role("heading", name="1 added, 1 failed")).to_be_visible()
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
        assert (server.library / "Into comics.cbz").read_bytes() == data and names(server) == []
        page.get_by_role("link", name="Show in the library").click()
        page.get_by_role("link", name="Into comics").click()
        page.get_by_role("button", name="Delete").click()
        expect(page.get_by_text("from the folder of Comics")).to_be_visible()
        page.get_by_role("button", name="Delete the file").click()
        expect(page.get_by_role("link", name="Plain")).to_be_visible()
        assert not (server.library / "Into comics.cbz").exists()
    finally:
        for left in (server.library / "Into comics.cbz", server.library / ".panelglide"):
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

"""Settings, Check-up: copies, files that are gone or broken, and missing details."""
import json

import pytest
from screen import add_comic, button, expect, once_free, row, soon

from panelglide.scan import scan

pytestmark = pytest.mark.browser


@pytest.fixture
def mine(server):
    """The same title three times, one whose file is gone, and one EPUB that is none."""
    for n, folder in enumerate(("One", "Two", "Three", "Lost")):
        add_comic(server.uploads, folder, pages=n + 1, series=folder)
        opf = server.uploads / "Author" / folder / "metadata.opf"
        if folder != "Lost":
            opf.write_text(opf.read_text("utf-8").replace(f"<dc:title>{folder}<", "<dc:title>Dune<").replace(f'content="{folder}"', 'content=""'), "utf-8")
    (server.uploads / "broken.epub").write_bytes(b"no book")
    scan(server.store, server.folders.mount, "uploads")
    once_free((server.uploads / "Author/Lost/Lost.cbz").unlink)
    scan(server.store, server.folders.mount, "uploads")
    return server


@pytest.mark.parametrize("width", [1440, 375])
def test_copies(page, mine, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(mine.url + "/#/settings/checkup")
    page.get_by_label("Look in").select_option("uploads")       # those of the other library can be the same files
    twice = page.get_by_role("group", name="More than once")
    expect(twice).to_contain_text("Dune")
    expect(twice).to_contain_text("3 copies")
    button(twice, "Compare the copies of Dune").click()
    copies = twice.get_by_role("list", name="Copies of Dune").get_by_role("listitem")
    expect(copies).to_have_count(3)
    expect(copies.filter(has_text="Three.cbz")).to_contain_text("KB")
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= width)
    ticks = twice.get_by_role("checkbox")
    expect(button(twice, "Move to the trash")).to_be_disabled()
    ticks.nth(0).check()
    ticks.nth(1).check()
    expect(ticks.nth(2)).to_be_disabled()        # one has to stay
    ticks.nth(1).uncheck()
    button(twice, "Move 1 to the trash").click()
    expect(copies).to_have_count(2)              # still open, for the next step
    button(page.get_by_role("status").filter(has_text="Dune is in the trash"), "Undo").click()
    expect(copies).to_have_count(3)
    button(twice, "Keep all").click()
    expect(twice).to_have_count(0)


def test_files(page, mine):
    page.goto(mine.url + "/#/settings/checkup")
    gone = page.get_by_role("group", name="File is gone")
    expect(gone).to_contain_text("Author/Lost/Lost.cbz")
    button(gone, "Clear Lost").click()
    expect(gone).to_have_count(0)
    bad = page.get_by_role("group", name="Cannot be read")
    button(bad, "Move broken.epub to the trash").click()
    expect(bad).to_have_count(0)
    assert not (mine.uploads / "broken.epub").exists()


def test_missing_details(page, mine):
    page.goto(mine.url + "/#/settings/checkup")
    lacks = page.get_by_role("group", name="Missing details")
    lacks.get_by_role("link", name="3 without a year").click()
    expect(page.get_by_label("Library", exact=True)).to_have_value("uploads")
    expect(page.get_by_role("list", name="Filters")).to_contain_text("No year")
    expect(page.get_by_role("heading", name="3 of 4 comics")).to_be_visible()        # not the one whose file is gone


def test_one_library_and_nothing_to_do(page, server):
    page.goto(server.url + "/#/settings/checkup")
    page.get_by_label("Look in").select_option("uploads")
    expect(page.get_by_text("Nothing needs a look")).to_be_visible()


def test_pages_and_columns(page, server):
    plain, east = row(server, "Plain"), row(server, "East 1")
    with server.store.db() as db:
        db.execute("INSERT OR REPLACE INTO damaged SELECT fingerprint, 0, ? FROM comics WHERE id=?", (json.dumps([[n, f"scans/a{n}.jpg"] for n in range(2, 14)]), plain["id"]))
        db.execute("UPDATE comics SET magazine=1 WHERE id=?", (east["id"],))
        db.execute("INSERT OR REPLACE INTO columns (fingerprint, state, error) SELECT fingerprint, 'failed', 'its pages take too long to be read' FROM comics WHERE id=?", (east["id"],))
    page.goto(server.url + "/#/settings/checkup")
    bad = page.get_by_role("group", name="Pages that could not be read")
    expect(bad).to_contain_text("Page 2: a2.jpg")
    expect(bad).not_to_contain_text("a13.jpg")
    button(bad, "Show 2 more pages").click()
    expect(bad).to_contain_text("Page 13: a13.jpg")
    without = page.get_by_role("group", name="Magazines without columns")
    expect(without.get_by_role("link", name="East 1")).to_be_visible()
    button(without, "Try East 1 again").click()
    expect(page.get_by_role("alert")).to_be_visible()       # without the model it says why
    page.problems[:] = [p for p in page.problems if "409" not in p]
    bad.get_by_role("link", name="Plain").click()
    expect(page.get_by_role("heading", name="Plain", level=1)).to_be_visible()

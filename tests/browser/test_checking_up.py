"""Settings, Check-up: copies, files that are gone or broken, and missing details."""
import pytest

from test_covers import button
from test_deleting import add_comic, browser, page, row, server  # noqa: F401
from test_reader import expect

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
    (server.uploads / "Author/Lost/Lost.cbz").unlink()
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
    assert page.evaluate("document.documentElement.scrollWidth") <= width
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

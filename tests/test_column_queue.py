"""Which magazines the worker finds columns in, and what it found."""
import pytest
from helpers import by_title, make_comic, rows, sign_in

from panelglide.finders import OWN
from panelglide.scan import scan
from panelglide.store import Store

PIECE = {"x": .1, "y": .1, "w": .4, "h": .8, "text": True}
PANELS = [{"x": 0, "y": 0, "w": 1, "h": .5}, {"x": 0, "y": .5, "w": 1, "h": .5}]
PAGES = [{"name": "0.png", "width": 900, "height": 1200, "mode": "columns", "reason": "", "pieces": [PIECE]},
         {"name": "1.png", "width": 900, "height": 1200, "mode": "panels", "reason": "", "sure": .7, "panels": PANELS},
         {"name": "2.png", "width": 900, "height": 1200, "mode": "full", "reason": "many"}]


@pytest.fixture
def magazines(client, store, library):
    """A, B and C in the library, and what `store.comic` gives of each."""
    sign_in(client)
    for n, name in enumerate("ABC"):
        make_comic(library / "M" / f"{name}.cbz", pages=3, colour=50 + n)
    scan(store, library.parent)
    keys = {name: rows(store)[name]["id"] for name in "ABC"}
    store.say_magazine(keys.values(), True)
    return keys


def finish(store, comic, pages=PAGES):
    store.finish_columns(comic, {"schema": 1, "finder": "layout-1", "pages": pages})


def claimed(store):
    """All that are claimed, by title, each finished."""
    found = []
    while comic := store.claim_magazine():
        found.append(comic["title"])
        finish(store, comic)
    return found


def state(store, key):
    return (store.columns_state(store.comic(key)) or {}).get("state")


def test_nothing_is_done_while_all_switches_are_off(store, magazines):
    assert not store.guiding() and store.claim_magazine() is None and state(store, magazines["A"]) is None
    store.bump_columns(magazines["A"])
    assert not store.guiding() and store.claim_magazine() is None and state(store, magazines["A"]) is None


def test_they_go_by_name_and_the_opened_first(store, magazines):
    store.set_guided(True, "main")
    assert store.guiding() and state(store, magazines["A"]) == "waiting"
    store.bump_columns(magazines["C"])
    assert claimed(store) == ["C", "A", "B"]
    assert state(store, magazines["A"]) == "done" and store.claim_magazine() is None


def test_one_is_done_when_it_is_asked_for(store, magazines):
    store.ask_columns(magazines["B"])
    assert store.guiding() and state(store, magazines["B"]) == "waiting"
    assert claimed(store) == ["B"] and not store.guiding()


def test_a_comic_is_never_done(client, store, magazines):
    key = by_title(client)["Good, Vol. 1"]["id"]
    store.set_guided(True, "main")
    store.ask_columns(key)
    store.bump_columns(key)
    assert claimed(store) == ["A", "B", "C"] and store.columns_state(store.comic(key)) is None


def test_it_says_how_far_it_is(store, magazines):
    store.set_guided(True, "main")
    comic = store.claim_magazine()
    store.columns_page_done(comic, 2, 3)
    assert store.columns_state(comic) == {"state": "processing", "done": 2, "count": 3, "error": ""}
    store.release_columns(comic)
    assert state(store, comic["id"]) == "waiting" and store.claim_magazine()["id"] == comic["id"]


def test_panels_from_before_are_not_touched(client, store, library, magazines):
    before, saved = dict(store.comic(magazines["A"])), store.data / "panels" / f"{magazines['A']}.json"
    store.write_json(saved, {"schema": 1, "pages": []})
    store.set_guided(True, "main")
    claimed(store)
    after = dict(store.comic(magazines["A"]))
    assert after == before and '"pages": []' in saved.read_text("utf-8").replace('":[', '": [')


def test_the_pages_to_show(store, magazines):
    store.ask_columns(magazines["A"])
    assert store.guided_pages(store.comic(magazines["A"])) is None
    claimed(store)
    pages = store.guided_pages(store.comic(magazines["A"]))
    assert [(p["flow"], p["boxes"]) for p in pages] == [("columns", [PIECE]), ("panels", PANELS), ("", [])]
    assert all(p["mode"] == "full" and p["panels"] == [] and p["width"] == 900 for p in pages)


def test_the_slider_counts_at_once_for_comic_pages(store, magazines):
    store.ask_columns(magazines["A"])
    claimed(store)
    flow = lambda: store.guided_pages(store.comic(magazines["A"]))[1]["flow"]
    store.set_sureness("main", OWN, 71)
    assert flow() == ""
    store.set_sureness("main", OWN, 70)
    assert flow() == "panels"


def test_what_the_api_reads_has_no_panels(store, magazines):
    store.ask_columns(magazines["A"])
    claimed(store)
    assert store.ready_pages(magazines["A"]) is None


def test_two_copies_are_done_once_for_both(store, library, magazines):
    make_comic(library.parent / "other" / "A copy.cbz", pages=3, colour=50)
    with store.db() as db:
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('other', 'Other', 'other')")
    scan(store, library.parent, "other")
    copy = rows(store)["A copy"]
    assert copy["magazine"] and copy["library"] == "other"
    store.set_guided(True, "other")
    assert claimed(store) == ["A copy"] and store.guided_pages(store.comic(magazines["A"]))
    store.set_guided(True, "main")
    assert claimed(store) == ["B", "C"]


def test_it_keeps_them_when_it_is_renamed_and_waits_when_it_is_replaced(store, library, magazines):
    store.ask_columns(magazines["A"])
    claimed(store)
    (library / "M" / "A.cbz").rename(library / "M" / "Another.cbz")
    scan(store, library.parent)
    assert store.guided_pages(store.comic(magazines["A"]))
    make_comic(library / "M" / "Another.cbz", pages=4, colour=90)
    scan(store, library.parent)
    assert store.guided_pages(store.comic(magazines["A"])) is None
    store.set_guided(True, "main")
    assert state(store, magazines["A"]) == "waiting"


def test_one_that_becomes_a_comic_is_let_go_and_has_them_again_later(store, magazines):
    store.set_guided(True, "main")
    claimed(store)
    store.ask_columns(magazines["A"])
    comic = store.claim_magazine()
    assert store.guides(comic)
    store.say_magazine([magazines["A"]], False)
    assert not store.guides(comic)
    store.release_columns(comic)
    assert store.claim_magazine() is None and store.guided_pages(store.comic(magazines["A"])) is None
    store.say_magazine([magazines["A"]], True)
    assert store.guided_pages(store.comic(magazines["A"]))


def test_switching_off_lets_go_and_drops_what_was_asked_for(store, magazines):
    store.set_guided(True, "main")
    comic = store.claim_magazine()
    store.ask_columns(magazines["B"])
    store.set_guided(False, "main")
    assert not store.guides(comic)
    store.release_columns(comic)
    assert not store.guiding() and store.claim_magazine() is None


def test_one_that_was_to_be_done_again_is_done_when_that_is_dropped(store, magazines):
    store.ask_columns(magazines["A"])
    claimed(store)
    store.ask_columns(magazines["A"])
    assert state(store, magazines["A"]) == "waiting" and store.guided_pages(store.comic(magazines["A"]))
    store.set_guided(False)
    assert state(store, magazines["A"]) == "done"


def test_a_failed_one_is_tried_again_only_when_asked(store, magazines):
    store.set_guided(True, "main")
    comic = store.claim_magazine()
    store.fail_columns(comic, "no pages found")
    assert store.columns_state(comic)["error"] == "no pages found" and state(store, comic["id"]) == "failed"
    store.bump_columns(comic["id"])
    assert claimed(store) == ["B", "C"]
    store.ask_columns(comic["id"])
    assert claimed(store) == ["A"] and store.columns_state(comic)["error"] == ""


def test_after_a_restart_it_goes_on_but_not_forever(store, magazines):
    store.ask_columns(magazines["A"])
    for _ in range(3):
        assert store.claim_magazine()
        store.recover()
    assert state(store, magazines["A"]) == "failed" and store.claim_magazine() is None


def test_those_of_a_library_that_is_away_wait(store, magazines):
    store.set_guided(True, "main")
    assert store.claim_magazine(["main"]) is None


def test_the_switches_are_off_after_an_upgrade(tmp_path):
    with Store(tmp_path).db() as db:
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("DROP TABLE columns")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=43")
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('a', 'A', 'a')")
    assert not store.guiding()

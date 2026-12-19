import pytest
from datetime import date

from panelglide.shelves import entries, following, home, series_key, series_name


@pytest.mark.parametrize("raw, name", [
    ("蟲師 / Mushishi", "Mushishi"), ("ノラガミ [Noragami]", "Noragami"),
    ("Elfquest  Stargazer's Hunt", "Elfquest: Stargazer's Hunt"),
    ("Preacher (Single Issues)", "Preacher (Single Issues)"), ("蟲師", "蟲師"), ("  ", ""), ("Fate/Zero", "Fate/Zero"),
])
def test_series_name(raw, name):
    assert series_name(raw) == name


def test_names_differing_in_case_share_a_key():
    assert series_key("Elfquest  Stargazer's Hunt") == series_key("ElfQuest  Stargazer's Hunt ")
    assert series_key("") == ""


# --- Home ---

def row(id, series="", number=None, title=None, state=None, updated=1, added=0, missing=0, **more):
    """state: None for unread, 'reading' or 'finished'."""
    return {"id": id, "series": series, "series_index": number, "title": title or id, "added": added, "missing": missing,
            "page": 3 if state else None, "panel": 0, "updated": updated if state else None,
            "started": updated if state else None, "finished": updated if state == "finished" else None,
            "cover": 0, "cover_page": None, "own_cover": "", "fingerprint": id, "library": "main", "genres": [], "tags": [], "authors": [], "direction": "ltr", "state": "done", "error": "",
            "page_count": 9, "pages_done": 9, "unsure_pages": 0, "publisher": "", "year": None, **more}


def shelves(*rows, today=date(2026, 12, 19)):
    return {name: [c["id"] for c in comics] for name, comics in home(entries(rows), today)}


def test_order_and_empty_shelves_are_left_out():
    found = shelves(row("a1", "A", 1, state="finished"), row("a2", "A", 2), row("b", state="reading"))
    assert list(found) == ["Continue reading", "Continue series", "Recently added", "Discover", "Read again"]
    assert list(shelves(row("a"))) == ["Recently added", "Discover"] and shelves() == {}


def test_continue_reading_is_last_read_first():
    assert shelves(row("a", state="reading", updated=1), row("b", state="reading", updated=2),
                   row("c", state="finished", updated=3))["Continue reading"] == ["b", "a"]


def test_continue_series_offers_the_first_unfinished_after_the_last_finished():
    volumes = [row(f"v{n}", "S", n, state="finished" if n in (1, 3) else None) for n in (5, 4, 3, 2, 1)]
    assert shelves(*volumes)["Continue series"] == ["v4"]


def test_continue_series_skips_a_series_in_progress_or_complete():
    found = shelves(row("a1", "A", 1, state="finished"), row("a2", "A", 2, state="reading"), row("a3", "A", 3),
                    row("b1", "B", 1, state="finished"), row("c1", "C", 1), row("c2", "C", 2))
    assert "Continue series" not in found


def test_continue_series_is_last_finished_first():
    found = shelves(row("a1", "A", 1, state="finished", updated=1), row("a2", "A", 2),
                    row("b1", "B", 1, state="finished", updated=2), row("b2", "B", 2))
    assert found["Continue series"] == ["b2", "a2"]


def test_discover_is_the_same_all_day_and_changes_the_next():
    comics = [row(f"c{n}") for n in range(60)]
    first = shelves(*comics)["Discover"]
    assert first == shelves(*reversed(comics))["Discover"] != shelves(*comics, today=date(2026, 12, 20))["Discover"]


def test_twenty_at_most_and_no_missing_files():
    comics = [row(f"c{n}", added=n) for n in range(30)] + [row("gone", added=99, missing=1)]
    found = shelves(*comics)
    assert found["Recently added"] == [f"c{n}" for n in range(29, 9, -1)]
    assert len(found["Discover"]) == 20 and "gone" not in found["Discover"]
    assert "Continue reading" not in shelves(row("gone", state="reading", missing=1), row("a"))


def test_repeated_numbers_go_by_title_and_are_hidden():
    found = entries([row("c", "Dilbert", 1, "Dilbert 1990"), row("a", "Dilbert", 1, "Dilbert 1989"),
                     row("b", "Dilbert", 1, "Dilbert 900"), row("d", "Dilbert", 2, "Dilbert x")])
    by = {e["id"]: e for e in found}
    assert [by[i]["position"] for i in "bacd"] == [0, 1, 2, 3]
    assert [by[i]["series_index"] for i in "bacd"] == [None, None, None, 2]
    assert following(found, "a") == "c" and following(found, "d") is None


def test_next_volume_skips_missing_files():
    found = entries([row("a", "S", 1), row("b", "S", 2, missing=1), row("c", "S", 3), row("x")])
    assert following(found, "a") == "c" and following(found, "x") is None


def test_most_common_spelling_is_shown():
    found = entries([row("a", "Elfquest", 1), row("b", "ElfQuest", 2), row("c", "ElfQuest", 3)])
    assert {e["series"] for e in found} == {"ElfQuest"}

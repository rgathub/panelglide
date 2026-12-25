from datetime import date, datetime

import pytest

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
            "page_count": 9, "pages_done": 9, "unsure_pages": 0, "publisher": "", "year": None, "size": 1, "kind": "comic", "description": "", **more}


def shelves(*rows, today=date(2026, 12, 19)):
    return {name: [c["id"] for c in comics] for name, comics in home(entries(rows), today)}


def later(n=20):
    """Fills Recently added, and is not on Discover."""
    return [row(f"later{i}", state="finished", added=1000 + i) for i in range(n)]


def test_order_and_empty_shelves_are_left_out():
    found = shelves(row("a1", "A", 1, state="finished"), row("a2", "A", 2), row("b", state="reading"), row("c"), *later())
    assert list(found) == ["Continue reading", "Continue series", "Recently added", "Discover", "Read again"]
    assert list(shelves(row("a"))) == ["Recently added"] and shelves() == {}


def test_discover_is_left_out_when_all_of_it_is_on_recently_added():
    assert "Discover" not in shelves(*(row(f"c{n}") for n in range(20)))
    assert "Discover" in shelves(*(row(f"c{n}") for n in range(21)))
    assert shelves(row("old"), *later())["Discover"] == ["old"]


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


def test_discover_has_single_comics_and_first_volumes_of_series_not_begun():
    found = shelves(row("a1", "A", 1), row("a2", "A", 2), row("b1", "B", 1, state="reading"), row("b2", "B", 2),
                    row("c1", "C", 1, state="finished"), row("c2", "C", 2), row("d1", "D", 1, missing=1), row("d2", "D", 2),
                    row("e1", "E", 1, state="finished", missing=1), row("e2", "E", 2), row("one"), row("read", state="finished"), *later())
    assert sorted(found["Discover"]) == ["a1", "d2", "one"]


NOW = datetime(2026, 12, 19).timestamp()
def ago(days):
    return NOW - days * 86400


def test_new_in_series_has_what_came_after_the_series_was_begun():
    found = shelves(row("a1", "A", 1, state="finished", updated=ago(50), added=ago(60)), row("a2", "A", 2, added=ago(3)), row("a3", "A", 3, added=ago(2)),
                    row("b1", "B", 1, state="reading", updated=ago(9), added=ago(20)), row("b2", "B", 2, added=ago(1)),
                    row("c1", "C", 1, state="finished", updated=ago(5), added=ago(10)), row("c2", "C", 2, added=ago(10)),      # one import
                    row("d1", "D", 1, state="finished", updated=ago(90), added=ago(99)), row("d2", "D", 2, added=ago(40)),     # long ago
                    row("e1", "E", 1, added=ago(9)), row("e2", "E", 2, added=ago(1)))        # not begun
    assert found["New in series"] == ["b2", "a2"]
    assert found["Continue series"] == ["c2", "d2"]      # a2 is not on both
    assert list(found)[:4] == ["Continue reading", "Continue series", "New in series", "Recently added"]


def test_reading_a_volume_again_does_not_make_a_series_begin_later():
    found = shelves(row("a1", "A", 1, state="reading", updated=ago(0), added=ago(60), first_finished=ago(40)), row("a2", "A", 2, added=ago(1)))
    assert found["New in series"] == ["a2"]


def test_new_volumes_beyond_a_full_shelf_are_on_continue_series():
    found = shelves(*(v for n in range(25) for v in (
        row(f"{n}a", f"S{n}", 1, state="finished", updated=ago(40), added=ago(60)), row(f"{n}b", f"S{n}", 2, added=ago(1)))))
    assert (len(found["New in series"]), len(found["Continue series"])) == (20, 5)
    assert not set(found["New in series"]) & set(found["Continue series"])


# --- Hiding ---

def test_a_hidden_comic_leaves_continue_reading_until_it_is_read_again():
    def on(updated, hidden_at, state="reading"):
        return shelves(row("a", state=state, updated=updated, hidden_at=hidden_at)).get("Continue reading")
    assert on(5, None) == ["a"] and on(5, 5) is None and on(5, 9) is None and on(10, 9) == ["a"]
    assert [entries([row("a", state=s, updated=5, hidden_at=9)])[0]["hidden"] for s in ("reading", "finished", None)] == [True, False, False]


def test_a_hidden_series_leaves_home_until_any_of_it_is_read_again():
    def found(last, since):
        more = {"series_hidden_at": since}
        return shelves(row("a1", "A", 1, state="finished", updated=ago(50), **more), row("a2", "A", 2, state="finished", updated=ago(last), **more),
                       row("a3", "A", 3, added=ago(1), **more), row("a4", "A", 4, state=None, **more))
    assert "New in series" in found(20, None)
    hidden = found(20, ago(10))
    assert "New in series" not in hidden and "Continue series" not in hidden and "a3" in hidden["Recently added"]
    assert "New in series" in found(5, ago(10))
    one = shelves(row("a1", "A", 1, state="reading", updated=5, series_hidden_at=9), row("a2", "A", 2, series_hidden_at=9))
    assert one["Continue reading"] == ["a1"]        # it was begun, and is hidden on its own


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

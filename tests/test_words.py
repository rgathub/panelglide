"""The dictionary for books, made from a small release in the form of the real one."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import pytest
from test_app import client, library, sign_in, store  # noqa: F401 (fixtures)

from panelglide import words

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import dictionary  # noqa: E402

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


@pytest.fixture
def made(tmp_path, monkeypatch):
    dictionary.make(release(tmp_path / "w.zip"), tmp_path / "words.db")
    monkeypatch.setattr(words, "DATABASE", tmp_path / "words.db")


def names(text):
    return [(e["word"], e["kind"]) for e in words.look(text)]


def test_a_word_has_its_meanings_in_order_with_an_example_and_others_like_it(made):
    assert words.look("mouse") == [{"word": "mouse", "kind": "noun", "meanings": [
        {"text": "a small rodent", "example": "a mouse in the kitchen", "same": []}, {"text": "a device that moves a pointer", "example": "", "same": ["computer mouse"]}]}]
    assert words.look("run")[1]["meanings"] == [{"text": "move fast on foot", "example": "Don't run", "same": ["sprint"]}]


@pytest.mark.parametrize("form,word", [("mice", "mouse"), ("ran", "run"), ("stopped", "stop"), ("stopping", "stop"), ("stops", "stop"), ("biggest", "big"), ("polishes", "polish")])
def test_forms_lead_to_the_word(made, form, word):
    assert word in [w for w, _ in names(form)]


@pytest.mark.parametrize("text", ["Mouse", "MOUSE", "mouse\u2019s", "mouse's", "\u201cmouse,\u201d", "mou\u00adse"])
def test_capitals_marks_and_whose_it_is_do_not_matter(made, text):
    assert names(text) == [("mouse", "noun")]


def test_as_it_is_written_comes_first(made):
    assert names("Polish") == [("Polish", "adjective"), ("polish", "verb")]
    assert names("polish") == [("polish", "verb"), ("Polish", "adjective")]


def test_two_words_with_the_same_letters_are_two(made):
    assert [e["meanings"][0]["text"] for e in words.look("bass")] == ["a low voice", "a fish"]


@pytest.mark.parametrize("text", ["the", "xyzzy", "s", "ing", "", "'", "%", "mouse' OR 1=1"])
def test_what_it_does_not_have(made, text):
    assert words.look(text) == []


def test_over_http(client, made):
    assert client.get("/api/words?word=mice").status_code == 401
    sign_in(client)
    assert client.get("/api/words?word=mice").json()["found"][0]["word"] == "mouse"
    assert client.get("/api/words?word=xyzzy").json() == {"found": []}
    assert client.get("/api/words?word=" + "x" * 61).status_code == 422


def test_without_a_dictionary(client, tmp_path, monkeypatch):
    monkeypatch.setattr(words, "DATABASE", tmp_path / "none.db")
    sign_in(client)
    assert client.get("/api/words?word=mouse").json() == {"found": None}
    assert not (tmp_path / "none.db").exists()


def test_another_file_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="not the release"):
        dictionary.main(release(tmp_path / "w.zip"), tmp_path / "words.db")
    assert not (tmp_path / "words.db").exists()


def test_the_image_takes_the_same_release():
    text = (Path(__file__).parents[1] / "Dockerfile").read_text("utf-8")
    assert dictionary.URL in text and f"sha256:{dictionary.SHA256}" in text
    assert len(dictionary.SHA256) == len(hashlib.sha256().hexdigest())

"""Languages of the app that the admin adds."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import sign_in

from panelglide.tongues import Tongues


def added(c):
    return c.get("/api/me").json()["languages"]


DUTCH = {"Home": "Thuis", "{{count}} titles_other": "{{count}} titels"}


def test_an_added_language_is_for_everyone(client, kid):
    assert client.put("/api/tongues/nl", json=DUTCH).status_code == 204
    assert list(added(kid)) == ["nl"]
    assert kid.get("/api/tongues/nl").json() == DUTCH
    before = added(kid)["nl"]
    client.put("/api/tongues/nl", json={"Home": "Begin"})
    assert added(kid)["nl"] != before       # so that every device gets it again
    assert kid.get("/api/tongues/nl").json() == {"Home": "Begin"}
    assert client.delete("/api/tongues/nl").status_code == 204
    assert added(kid) == {} and kid.get("/api/tongues/nl").status_code == 404
    assert client.delete("/api/tongues/nl").status_code == 404


def test_languages_are_kept_as_files_in_the_data_folder(client, store):
    sign_in(client)
    client.put("/api/tongues/pt-br", json={"Home": "Início"})
    assert [f.name for f in (store.data / "languages").iterdir()] == ["pt-BR.json"]
    assert list(added(client)) == ["pt-BR"]


@pytest.mark.parametrize("code", ["x", "..", "nl.json", "nl_NL", "con", "en", "nl-..", "a" * 40, "%2e%2e%5cx"])
def test_only_codes_of_languages_become_files(client, code):
    sign_in(client)
    assert client.put(f"/api/tongues/{code}", json=DUTCH).status_code in (404, 405, 422)
    assert added(client) == {}


@pytest.mark.parametrize("texts", [[], {}, {"Home": 1}, {"Home": {"a": "b"}}, {"Home": "x" * 5001}, {"x" * 1001: "y"}, {str(n): "x" for n in range(5001)}])
def test_a_language_has_only_texts(client, texts):
    sign_in(client)
    assert client.put("/api/tongues/nl", json=texts).status_code == 422
    assert added(client) == {}


def test_a_file_that_was_broken_by_hand_is_left_out(client, store):
    sign_in(client)
    client.put("/api/tongues/nl", json=DUTCH)
    (store.data / "languages" / "nl.json").write_text("{oh")
    (store.data / "languages" / "notes.txt").write_text("x")
    assert list(added(client)) == ["nl"]
    assert client.get("/api/tongues/nl").status_code == 409


def test_the_language_goes_with_the_account(client):
    sign_in(client)
    assert client.put("/api/me/settings", json={"language": "hi"}).json() == {"language": "hi"}
    assert client.put("/api/me/settings", json={"language": ""}).json() == {"language": ""}
    for bad in ("../x", None, "x" * 40):
        assert client.put("/api/me/settings", json={"language": bad}).status_code == 422


def test_two_at_once_do_not_get_into_each_others_way(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    tongues = Tongues(tmp_path)
    files = [json.dumps({"Home": str(n) * 3000}).encode() for n in range(8)]
    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(lambda data: tongues.save("nl", data), files * 6))
    assert tongues.read("nl") in [json.loads(data) for data in files]
    assert [f.name for f in tongues.folder.iterdir()] == ["nl.json"]


def test_a_language_is_saved_while_others_read_it(tmp_path):
    """Windows refuses to replace a file that is being read."""
    tongues, texts = Tongues(tmp_path), json.dumps({"Home": "Thuis"}).encode()
    tongues.save("nl", texts)
    done = threading.Event()

    def reads():
        while not done.is_set():
            assert tongues.read("nl") and tongues.all()
        return True
    with ThreadPoolExecutor(4) as pool:
        readers = [pool.submit(reads) for _ in range(4)]
        try:
            assert all(tongues.save("nl", texts) for _ in range(300))
        finally:
            done.set()
        assert all(reader.result() for reader in readers)

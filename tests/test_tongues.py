"""Languages of the app that the admin adds."""
import pytest
from test_access import kid  # noqa: F401
from test_app import client, library, make_comic, sign_in, store  # noqa: F401 (fixtures)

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

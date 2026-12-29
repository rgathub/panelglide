"""Lets the tests run in parts at once, see tools/test.py, and has what most of them need."""
import gc
import typing

import pytest
from epubs import book, comic, protection
from fastapi._compat import v2 as fields
from fastapi.testclient import TestClient
from helpers import NEW, OPF, REAL_COST, made, make_comic, mount, sign_in, sums

from panelglide import accounts
from panelglide.libraries import Folders
from panelglide.scan import scan
from panelglide.store import Store
from panelglide.web import Scanner, create_app

pytest.register_assert_rewrite("helpers")

# Nearly every test signs in and makes an app of its own. Two things in that took most of the time, and are the same each time:
# passwords are slow to compare on purpose, `slow_passwords` brings that back,
accounts.COST["n"] = 2 ** 4
# and FastAPI works out how to read each value of each address. That is kept for the next app
_adapter, _kept = fields.TypeAdapter, {}


def _told_apart(kind):
    """What makes one type of value differ from another. Functions are in it with their address, and what is kept keeps them there."""
    if hasattr(kind, "__metadata__"):
        return _told_apart(kind.__origin__), *((type(one), repr(one), id(getattr(one, "default_factory", None))) for one in kind.__metadata__)
    if parts := typing.get_args(kind):
        return typing.get_origin(kind), *((type(one), _told_apart(one)) for one in parts)
    return kind if isinstance(kind, type) else repr(kind)


def _keep(kind, **more):
    key = _told_apart(kind), repr(more)
    if key not in _kept:
        _kept[key] = _adapter(kind, **more), kind
    return _kept[key][0]


fields.TypeAdapter = _keep


def part(text):
    this, of = (int(n) for n in text.split("/"))
    if not 1 <= this <= of:
        raise ValueError(text)
    return this, of


def pytest_addoption(parser):
    parser.addoption("--part", type=part, metavar="N/M", help="run only every Mth test, from the Nth on, such as 1/4")


@pytest.hookimpl(trylast=True)      # after -m and -k
def pytest_collection_modifyitems(config, items):
    if chosen := config.getoption("part"):
        this, of = chosen
        config.hook.pytest_deselected(items=[t for i, t in enumerate(items) if i % of != this - 1])
        items[:] = items[this - 1::of]


def pytest_collection_finish():
    """What is loaded by now stays. Else Python looks through all of it again and again while each test makes its app, for a sixth of the time."""
    gc.collect()
    gc.freeze()


@pytest.fixture
def slow_passwords(monkeypatch):
    """As they are outside the tests."""
    monkeypatch.setattr(accounts, "COST", REAL_COST)


@pytest.fixture
def kid(client):
    """Sees only comics with the tag, which is on none yet."""
    sign_in(client)
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    key = client.post("/api/users", json={"name": "Kid", "password": NEW, "tags": [tag]}).json()["id"]
    c = TestClient(client.app)
    assert sign_in(c, NEW, "Kid") == 200
    c.id, c.tag = key, tag
    return c


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "comics"
    make_comic(root / "A" / "Good (1)" / "good.cbz")
    (root / "A" / "Good (1)" / "metadata.opf").write_text(OPF, "utf-8")
    make_comic(root / "B" / "Other Vol. 3 (2)" / "other - B.cbz", colour=9)
    return root


@pytest.fixture
def store(tmp_path):
    return mount(Store(tmp_path / "data"))


@pytest.fixture
def client(store, library):
    scan(store, library.parent)
    with TestClient(create_app(store, library.parent, "secret")) as c:
        yield c


@pytest.fixture
def books_client(store, tmp_path):
    root = tmp_path / "comics"
    root.mkdir()
    make_comic(root / "one.cbz")
    comic(root / "comic.epub", metadata="<dc:title>Epub comic</dc:title>")
    book(root / "novel.epub", metadata="<dc:title>Novel</dc:title>")
    book(root / "locked.epub", 5, extra=protection("http://www.w3.org/2001/04/xmlenc#aes128-cbc"))
    scanner = Scanner(store, tmp_path)
    scanner.start = scanner.run
    scanner.run()
    c = TestClient(create_app(store, tmp_path, "secret", scanner=scanner))
    sign_in(c)
    return c


@pytest.fixture
def checkup_client(store, library):
    folders = Folders(library.parent)
    with TestClient(create_app(store, folders, "secret", scanner=Scanner(store, folders)), headers={"origin": "http://testserver"}) as c:
        sign_in(c)
        yield c


@pytest.fixture
def folders(store, library, tmp_path):
    """The mount has the folder of the comics and one for uploads, each a library."""
    (tmp_path / "uploads").mkdir()
    with store.db() as db:
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('uploads', 'Uploads', 'uploads')")
    return Folders(tmp_path)


@pytest.fixture
def uploads_client(store, folders, library):
    before = sums(library)
    c = made(store, folders)
    sign_in(c)
    yield c
    assert sums(library) == before, "the comics folder changed"

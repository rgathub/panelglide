"""The HTTP API, and the files of the web app."""
import hashlib
import hmac
import re
import secrets
import threading
import time
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .archive import ArchiveError
from .pages import PageCache, page_names
from .scan import scan
from .shelves import entries, following, home, series_key
from .stats import stats

COOKIE = "panelglide"
SESSION_SECONDS = 90 * 24 * 3600
ATTEMPTS, WINDOW = 5, 60
STATIC = Path(__file__).with_name("static")
ASSET = re.compile(r"[\w-][\w.-]*")
PUBLIC = ("id", "title", "authors", "series", "series_index", "direction", "state", "missing", "error",
          "page_count", "pages_done", "unsure_pages")


class Login(BaseModel):
    password: str = Field(max_length=1000)


class Running(BaseModel):
    running: bool


class Direction(BaseModel):
    direction: Literal["ltr", "rtl"]


class Place(BaseModel):
    page: int = Field(ge=0, le=100_000)
    panel: int = Field(0, ge=0, le=10_000)
    age: float = Field(0, ge=0, le=1e9)     # seconds since the reader was there


class Finished(BaseModel):
    finished: bool


class Reading(BaseModel):
    seconds: float = Field(ge=0, le=600)
    pages: int = Field(ge=0, le=1000)


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class NewCollection(BaseModel):
    name: Name


class Collection(BaseModel):
    name: Name | None = None
    comics: list[str] | None = Field(None, max_length=100_000)


class Panel(BaseModel):
    """Fractions of the page."""
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    w: float = Field(ge=.01, le=1, allow_inf_nan=False)
    h: float = Field(ge=.01, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def inside(self):
        if max(self.x + self.w, self.y + self.h) > 1.0001:
            raise ValueError("the panel goes off the page")
        return self


class Panels(BaseModel):
    mode: Literal["panels", "full"]
    panels: list[Panel] = Field([], max_length=100)

    @model_validator(mode="after")
    def fits(self):
        if (self.mode == "panels") != bool(self.panels):
            raise ValueError("a page in panels needs at least one, and a whole page none")
        return self


class SeriesDirection(Direction):
    key: str = Field(max_length=1000)


class Scanner:
    def __init__(self, store, library):
        self.store, self.library, self.lock = store, library, threading.Lock()

    def run(self):
        """False if a scan is already going."""
        if not self.lock.acquire(blocking=False):
            return False
        try:
            self.store.set("scan", {"active": True})
            try:
                result = {"counts": scan(self.store, self.library), "error": None}
            except Exception as e:
                result = {"counts": None, "error": str(e)}
            self.store.set("scan", {"active": False, "finished": time.time(), **result})
            print("scan:", result["error"] or result["counts"], flush=True)
        finally:
            self.lock.release()
        return True

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def daily(self):
        def loop():
            while True:
                self.run()
                time.sleep(24 * 3600)
        threading.Thread(target=loop, daemon=True).start()


def create_app(store, library, password, cache_bytes=5 * 1024 ** 3, scanner=None, static=STATIC):
    if not password:
        raise ValueError("a password is required")
    library = Path(library)
    cache = PageCache(store.data / "cache", cache_bytes)
    scanner = scanner or Scanner(store, library)
    app = FastAPI(title="PanelGlide", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.library = library
    failures, failures_lock = {}, threading.Lock()

    def session_key(token):
        # Includes the password, so changing it ends every session
        return hmac.new(password.encode(), token.encode(), hashlib.sha256).hexdigest()

    def signed_in(request: Request):
        token = request.cookies.get(COOKIE)
        if token:
            with store.db() as db:
                if db.execute("SELECT 1 FROM sessions WHERE token=? AND expires>?",
                              (session_key(token), time.time())).fetchone():
                    return
        raise HTTPException(401, "Please sign in")

    def wanted(comic_id: str):
        comic = store.comic(comic_id)
        if not comic:
            raise HTTPException(404, "No such comic")
        return comic

    def readable(comic=Depends(wanted)):
        if comic["missing"]:
            raise HTTPException(404, "The comic's file is missing from the library")
        return comic

    private = [Depends(signed_in)]

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_, error):
        # One sentence for the screen. Leaves out the input, which can hold numbers that JSON does not know
        first = error.errors()[0]
        return JSONResponse({"detail": first["msg"].removeprefix("Value error, ")}, 422)

    @app.get("/api/health")
    def health():
        store.get("running")
        return {"ok": True}

    @app.post("/api/login", status_code=204)
    def login(body: Login, request: Request, response: Response):
        who, now = request.client.host if request.client else "", time.time()
        with failures_lock:
            for key in [k for k, times in failures.items() if times[-1] <= now - WINDOW]:
                del failures[key]
            recent = [t for t in failures.get(who, []) if t > now - WINDOW]
            if len(recent) >= ATTEMPTS:
                raise HTTPException(429, "Too many attempts. Wait a minute.")
            if not hmac.compare_digest(body.password.encode(), password.encode()):
                failures[who] = recent + [now]
                raise HTTPException(401, "Wrong password")
            failures.pop(who, None)
        token = secrets.token_urlsafe(32)
        with store.db() as db:
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute("INSERT INTO sessions VALUES (?,?)", (session_key(token), now + SESSION_SECONDS))
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")

    @app.post("/api/logout", status_code=204, dependencies=private)
    def logout(request: Request, response: Response):
        with store.db() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (session_key(request.cookies[COOKIE]),))
        response.delete_cookie(COOKIE)

    @app.get("/api/status", dependencies=private)
    def status():
        with store.db() as db:
            counts = {r[0]: r[1] for r in
                      db.execute("SELECT state, count(*) FROM comics WHERE missing=0 GROUP BY state")}
            missing = db.execute("SELECT count(*) FROM comics WHERE missing=1").fetchone()[0]
            current = db.execute("SELECT * FROM comics WHERE state='processing' LIMIT 1").fetchone()
        return {"running": store.get("running", False), "counts": counts, "missing": missing,
                "current": {k: current[k] for k in PUBLIC} if current else None,
                "pages_per_minute": store.get("speed"), "worker": store.get("worker"), "scan": store.get("scan")}

    @app.post("/api/worker", status_code=204, dependencies=private)
    def worker(body: Running):
        store.set("running", body.running)

    @app.post("/api/scan", status_code=202, dependencies=private)
    def start_scan():
        scanner.start()

    @app.get("/api/comics", dependencies=private)
    def comics():
        return entries(store.library())

    @app.get("/api/home", dependencies=private)
    def home_shelves():
        shelves = home(entries(store.library()), date.today())
        return [{"name": name, "comics": [{**c, "stop": stop(c)} for c in found] if name == "Continue reading" else found}
                for name, found in shelves]

    def stop(entry):
        """The page and panel where reading stopped, to show on Home."""
        page, panel = entry["place"]["page"], entry["place"]["panel"]
        found = {"page": page, "width": None, "height": None, "box": None}
        pages = store.pages(entry["id"]) if entry["state"] == "done" else None
        if pages and page < len(pages):
            saved = pages[page]
            found.update(width=saved["width"], height=saved["height"])
            if saved["mode"] == "panels" and panel < len(saved["panels"]):
                found["box"] = {k: saved["panels"][panel][k] for k in "xywh"}
        return found

    @app.get("/api/comics/{comic_id}", dependencies=private)
    def open_comic(comic=Depends(readable)):
        """Opening a comic that is still waiting moves it to the front of the queue."""
        store.bump(comic["id"])
        found = store.pages(comic["id"]) if comic["state"] == "done" else None
        try:
            pages = found if found is not None else [{"name": n} for n in page_names(library / comic["path"], comic)]
        except (ArchiveError, OSError) as e:
            if comic["state"] != "failed":
                raise HTTPException(422, f"Cannot read this comic: {e}") from e
            pages = []  # its own page still shows why it failed
        everything = entries(store.library())
        entry = next(e for e in everything if e["id"] == comic["id"])
        return {**entry, "description": comic["description"], "version": comic["fingerprint"], "pages": pages, "next": following(everything, comic["id"])}

    @app.get("/api/comics/{comic_id}/pages/{number}", dependencies=private)
    def page(number: int, width: int = 1600, comic=Depends(readable)):
        try:
            data = cache.get(library / comic["path"], comic, number, width)
        except IndexError:
            raise HTTPException(404, "No such page") from None
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this page: {e}") from e
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/comics/{comic_id}/cover", dependencies=private)
    def cover(width: int = 400, comic=Depends(readable)):
        try:
            data = cache.cover(library / comic["path"], comic, width)
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this cover: {e}") from e
        # The address includes the cover's version, so a replaced cover has a new address
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000"})

    @app.put("/api/comics/{comic_id}/place", status_code=204, dependencies=private)
    def place(body: Place, comic=Depends(wanted)):
        store.save_place(comic["id"], body.page, body.panel, body.age)

    @app.put("/api/comics/{comic_id}/finished", status_code=204, dependencies=private)
    def finished(body: Finished, comic=Depends(wanted)):
        store.set_finished(comic["id"], body.finished)

    @app.post("/api/comics/{comic_id}/reading", status_code=204, dependencies=private)
    def reading(body: Reading, comic=Depends(wanted)):
        store.add_reading(comic["id"], body.seconds, body.pages)

    def correctable(number: int, version: str, comic=Depends(wanted)):
        """`version` is of the file as it was opened: the same number can be another page since then."""
        result = store.read_panels(comic["id"]) if comic["state"] == "done" else None
        if not result:
            raise HTTPException(409, "The panels of this comic have not been found yet")
        if version != comic["fingerprint"]:
            raise HTTPException(409, "The file of this comic has changed. Close it and open it again")
        if not 0 <= number < len(result["pages"]):
            raise HTTPException(404, "No such page")
        return comic["id"]

    @app.put("/api/comics/{comic_id}/pages/{number}/panels", status_code=204, dependencies=private)
    def correct(body: Panels, number: int, comic_id=Depends(correctable)):
        store.correct(comic_id, number, body.model_dump())

    @app.delete("/api/comics/{comic_id}/pages/{number}/panels", status_code=204, dependencies=private)
    def reset(number: int, comic_id=Depends(correctable)):
        store.correct(comic_id, number, None)

    def collection(collection_id: str):
        if not store.has_collection(collection_id):
            raise HTTPException(404, "No such collection")
        return collection_id

    def named(name, key=None):
        if not (key := store.name_collection(name, key)):
            raise HTTPException(409, "There is already a collection with that name")
        return key

    @app.get("/api/collections", dependencies=private)
    def collections():
        return store.collections()

    @app.post("/api/collections", dependencies=private)
    def add_collection(body: NewCollection):
        return {"id": named(body.name)}

    @app.put("/api/collections/{collection_id}", status_code=204, dependencies=private)
    def change_collection(body: Collection, key=Depends(collection)):
        if body.name is not None:
            named(body.name, key)
        if body.comics is not None:
            store.order_collection(key, body.comics)

    @app.delete("/api/collections/{collection_id}", status_code=204, dependencies=private)
    def delete_collection(key=Depends(collection)):
        store.delete_collection(key)

    @app.put("/api/collections/{collection_id}/comics/{comic_id}", status_code=204, dependencies=private)
    def collect(key=Depends(collection), comic=Depends(wanted)):
        store.collect(key, comic["id"], True)

    @app.delete("/api/collections/{collection_id}/comics/{comic_id}", status_code=204, dependencies=private)
    def uncollect(key=Depends(collection), comic=Depends(wanted)):
        store.collect(key, comic["id"], False)

    @app.get("/api/stats", dependencies=private)
    def statistics():
        with store.db() as db:
            names = {series_key(r[0]) for r in db.execute("SELECT series FROM comics WHERE missing=0")} - {""}
            return stats(db, len(names), date.today())

    @app.put("/api/series/direction", status_code=204, dependencies=private)
    def series_direction(body: SeriesDirection):
        with store.db() as db:
            rows = db.execute("SELECT id, series FROM comics").fetchall()
        ids = [r["id"] for r in rows if body.key and series_key(r["series"]) == body.key]
        if not ids:
            raise HTTPException(404, "No such series")
        for comic_id in ids:
            store.set_direction(comic_id, body.direction)

    @app.put("/api/comics/{comic_id}/direction", status_code=204, dependencies=private)
    def direction(body: Direction, comic=Depends(wanted)):
        store.set_direction(comic["id"], body.direction)

    @app.post("/api/comics/{comic_id}/process", status_code=204, dependencies=private)
    def process(comic=Depends(readable)):
        store.retry(comic["id"])
        store.bump(comic["id"])

    @app.get("/")
    def index():
        page = static / "index.html"
        if not page.is_file():
            return PlainTextResponse("The web app is not built. Run npm ci and npm run build in the web folder.", 503)
        return FileResponse(page, headers={"Cache-Control": "no-cache"})

    @app.get("/assets/{name}")
    def asset(name: str):
        # Built files have a hash in their name, so a name never gets new contents
        file = static / "assets" / name
        if not ASSET.fullmatch(name) or not file.is_file():
            raise HTTPException(404, "No such file")
        return FileResponse(file, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    return app

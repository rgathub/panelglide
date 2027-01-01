"""The app: its services and routes put together, and the web app's files."""
import gzip
import hashlib
import re
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from . import api, apps, audit, routes
from .accounts import ADMIN
from .answers import received
from .busy import Busy
from .contents import Finder
from .exchange import Exchange
from .guard import Ended, Measured, guard
from .layout import Layout
from .libraries import Folders
from .lookup import Lookup
from .match import Providers
from .pages import PageCache
from .people import People
from .scanner import Scanner
from .tongues import SIZE as TONGUE_SIZE, Tongues
from .trash import Trash
from .updates import Updates
from .uploads import Problem, Uploads

STATIC = Path(__file__).with_name("static")
ASSET = re.compile(r"[\w-][\w.-]*")
PACKED = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".json": "application/json"}      # what gets much smaller


@lru_cache(maxsize=64)
def packed(file):
    """A built file for the browser, compressed. It never changes under its name."""
    return gzip.compress(file.read_bytes())


def create_app(store, library, password=None, cache_bytes=5 * 1024 ** 3, scanner=None, static=STATIC, match=None, updates=None, people=None):
    """`password` is for the admin, and only used if there is none yet."""
    if made := store.first_password(password):      # printed, as the log can be set to leave out all that is not wrong
        print(f"First start: sign in as {ADMIN} with the password {made}, then choose a new one. If it is lost, reset-admin makes another", flush=True)
    updates = updates or Updates()
    people = people or People(store)
    tongues = Tongues(store.data)
    folders = Folders.of(library)
    cache = PageCache(store.data / "cache", cache_bytes, store.largest_page)
    scanner = scanner or Scanner(store, folders)
    uploads = Uploads(store, folders)
    uploads.open()
    trash = Trash(store, folders, scanner, uploads.finishing)
    trash.tidy()
    finder = Finder(store, folders)
    layout = Layout(scanner.finders.folder)
    checks = guard(store, uploads)
    app = FastAPI(title="PanelGlide", docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(audit.watch)])
    app.state.library, app.state.trash, app.state.store, app.state.layout = folders.mount, trash, store, layout

    def may_send_much(request):
        """Whoever is signed in, and an admin key, which can upload."""
        if not (api.owns(request) and (found := store.key_user(apps.sent(request))) and found["key_admin"]):
            checks["signed_in"](request)
    app.add_middleware(Measured, signed_in=may_send_much)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        await audit.done(request, response)
        if response.headers.get("Cache-Control", "").startswith("private, max-age"):
            response.headers.add_vary_header("Cookie")      # what one person loaded is not for who signs in next
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        # One sentence for the screen. Leaves out the input, which can hold numbers that JSON does not know
        first = error.errors()[0]
        field = next((part for part in reversed(first["loc"]) if isinstance(part, str)), None)
        if api.owns(request):
            return api.problem(422, first["msg"].removeprefix("Value error, "), field=field if field != "body" else None)
        row = next((part for a, part in zip(first["loc"], first["loc"][1:]) if a == "rows" and isinstance(part, int)), None)
        return JSONResponse({"detail": first["msg"].removeprefix("Value error, "), "field": field,
                             **({"row": row} if row is not None else {})}, 422)

    @app.exception_handler(Ended)
    async def ended(_, error):
        return JSONResponse({"detail": error.detail, "ended": True}, error.status_code, {"Clear-Site-Data": '"cache"'})

    @app.exception_handler(Problem)
    async def refused(request, problem):
        if api.owns(request):
            return api.problem(problem.status, str(problem))
        return JSONResponse({"detail": str(problem)}, problem.status)

    @app.exception_handler(Busy)
    async def busy(request, error):
        if api.owns(request):
            return api.problem(429, str(error))
        return JSONResponse({"detail": str(error)}, 429)

    built = {}

    @app.get("/api/health")
    def health():
        """`version` changes with each build of the web app, so an open one can tell that it is old."""
        store.get("running")
        page = static / "index.html"
        try:
            stamp = page.stat().st_mtime_ns
            if built.get("stamp") != stamp:
                built.update(stamp=stamp, version=hashlib.sha256(page.read_bytes()).hexdigest()[:16])
        except OSError:
            built.clear()
        return {"ok": True, "version": built.get("version")}

    providers = match or Providers()
    lookup = app.state.lookup = Lookup(store, providers)
    lookup.open()

    @app.get("/api/tongues/{code}", dependencies=[Depends(checks["user"])])
    def added_language(code: str):
        try:
            texts = tongues.read(code)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        if texts is None:
            raise HTTPException(404, "There is no such language")
        return texts

    @app.put("/api/tongues/{code}", status_code=204, dependencies=[Depends(checks["admin"])])
    async def add_language(code: str, request: Request):
        data = await received(request, TONGUE_SIZE, "This language file is too large")
        await run_in_threadpool(checks["still"], request, checks["admin"])
        try:
            saved = await run_in_threadpool(tongues.save, code, data)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if not saved:
            raise HTTPException(422, "This language cannot be added")

    @app.delete("/api/tongues/{code}", status_code=204, dependencies=[Depends(checks["admin"])])
    def delete_language(code: str):
        if not tongues.delete(code):
            raise HTTPException(404, "There is no such language")

    parts = routes.Parts(**checks, store=store, folders=folders, cache=cache, scanner=scanner, layout=layout, uploads=uploads, exchange=Exchange(store, folders), trash=trash, finder=finder,
                                 people=people, tongues=tongues, updates=updates, providers=providers, lookup=lookup)
    routes.add(app, parts)
    apps.add(app, parts)

    @app.get("/")
    def index():
        page = static / "index.html"
        if not page.is_file():
            return PlainTextResponse("The web app is not built. Run npm ci and npm run build in the web folder.", 503)
        return FileResponse(page, headers={"Cache-Control": "no-cache"})

    @app.get("/sw.js")
    def offline_worker():
        """What keeps comics on a device. Always asked for anew, as it names the files of this build."""
        if not (static / "sw.js").is_file():
            raise HTTPException(404, "No such file")
        return FileResponse(static / "sw.js", headers={"Cache-Control": "no-cache"}, media_type="text/javascript")

    @app.get("/assets/{name}")
    def asset(name: str, request: Request):
        # Built files have a hash in their name, so a name never gets new contents
        try:
            file = next(f for f in (static / "assets").iterdir() if f.name == name and ASSET.fullmatch(f.name) and f.is_file())      # so no name leads anywhere else
        except (StopIteration, OSError):
            raise HTTPException(404, "No such file") from None
        headers = {"Cache-Control": "public, max-age=31536000, immutable"}
        if file.suffix in PACKED:
            headers["Vary"] = "Accept-Encoding"
            if "gzip" in request.headers.get("accept-encoding", ""):
                return Response(packed(file), headers={**headers, "Content-Encoding": "gzip"}, media_type=PACKED[file.suffix])
        return FileResponse(file, headers=headers)

    return app

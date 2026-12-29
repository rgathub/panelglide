"""Answers that several routes give, and what they take in."""
import gzip
import json
import re
from urllib.parse import quote

from fastapi import HTTPException, Response
from fastapi.responses import StreamingResponse

from .archive import ArchiveError, why
from .match import Busy, MatchError, NotReady

UNSAFE = r'[\x00-\x1f\x7f"*/:<>?\\|]'      # in the name of a file


def listing(request, value):
    """A long list as an answer. The usual way looks at every value first, which takes longer than all the rest."""
    data, headers = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(), {"Vary": "Accept-Encoding"}
    if len(data) > 10_000 and "gzip" in request.headers.get("Accept-Encoding", ""):
        data, headers = gzip.compress(data, 1), {**headers, "Content-Encoding": "gzip"}
    return Response(data, media_type="application/json", headers=headers)


async def received(request, most, problem):
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > most:
            raise HTTPException(413, problem)
    return bytes(data)


def attached(text, name, kind):
    return Response(text, media_type=f"{kind}; charset=utf-8", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(re.sub(UNSAFE, '-', name), safe='')}",
                                                                        "Cache-Control": "private, no-store"})


def streamed(pieces, name, kind, size=None):
    return StreamingResponse(pieces, media_type=kind, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}", "Cache-Control": "private, no-store",
                                                               **({"Content-Length": str(size)} if size is not None else {})})


def saved(key, what):
    if not key:
        raise HTTPException(409, f"There is already a {what} with that name")
    return key


def matched(call):
    try:
        return call()
    except NotReady as e:
        raise HTTPException(409, str(e)) from e
    except Busy as e:
        raise HTTPException(429, str(e)) from e
    except MatchError as e:
        raise HTTPException(502, str(e)) from e


def stop(store, entry, spot=None):
    """The page and panel where reading stopped, or of this other spot, to show them."""
    spot = spot or entry["place"]
    page, panel = spot["page"], spot["panel"]
    found = {"page": page, "width": None, "height": None, "box": None}
    pages = store.ready_pages(entry["id"])
    if pages and page < len(pages):
        saved = pages[page]
        found.update(width=saved["width"], height=saved["height"])
        if saved["mode"] == "panels" and panel < len(saved["panels"]):
            found["box"] = {k: saved["panels"][panel][k] for k in "xywh"}
    return found


def page_answer(cache, folders, comic, number, width):
    """A page of a comic as a picture."""
    if comic["kind"] == "book":
        raise HTTPException(404, "A book has no such pages")
    try:
        data = cache.get(folders.path(comic), comic, number, width)
    except IndexError:
        raise HTTPException(404, "No such page") from None
    except (ArchiveError, OSError) as e:
        raise HTTPException(422, f"Cannot read this page: {why(e, folders.path(comic))}") from e
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

"""The text of books, and what words mean."""
import contextlib

from fastapi import Depends, HTTPException, Query, Request, Response

from .. import chapters, words
from ..answers import listing
from ..archive import ArchiveError, why
from ..busy import BOOKS
from ..contents import look, whereabouts


def add(app, parts):
    store, folders, user, readable, private, editors = parts.store, parts.folders, parts.user, parts.readable, parts.private, parts.editors

    def text_of_book(comic=Depends(readable)):
        if comic["kind"] != "book":
            raise HTTPException(404, "This is not a book")
        return comic

    @contextlib.contextmanager
    def reading_book(comic):
        try:
            yield
        except IndexError:
            raise HTTPException(404, "There is no such part in this book") from None
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this book: {why(e, folders.path(comic))}") from e

    @app.get("/api/comics/{comic_id}/contents", dependencies=private)
    @BOOKS.work
    def contents(comic=Depends(text_of_book)):
        with reading_book(comic):
            return chapters.contents(folders.path(comic), store.made_contents(comic))

    @app.get("/api/comics/{comic_id}/progress")
    @BOOKS.work
    def progress(comic=Depends(text_of_book), me=Depends(user)):
        """Where this user is in a book, and their bookmarks, as its contents table has it."""
        marks = store.bookmarks(me["id"], comic["id"])
        now = next((r for r in store.library(me, comic["library"], beside=comic) if r["id"] == comic["id"] and r["page"] is not None), None)
        spots = [(m["page"], m["panel"], m["panel"]) for m in marks]
        if now:
            spots.append((now["page"], now["panel"], now["panel"] if now["upto"] is None else now["upto"]))
        with reading_book(comic):
            found = whereabouts(folders.path(comic), store.made_contents(comic), spots)
        at = found["places"].pop() if now else None
        if at and now["share"] is not None:
            at["share"] = now["share"]
        elif at:
            store.learn_share(me["id"], comic["id"], now["page"], now["panel"], at["share"])
        return {"entries": found["entries"], "now": at, "marks": {f"{m['page']}/{m['panel']}": place for m, place in zip(marks, found["places"]) if place}}

    @app.post("/api/comics/{comic_id}/contents", dependencies=editors)
    @BOOKS.work
    def find_contents(comic=Depends(text_of_book)):
        """Looks for the chapters of a book without a good table of its own. The file stays as it is."""
        with reading_book(comic):
            path = folders.path(comic)
            found = look(store, path, comic)
            if found is None:
                raise HTTPException(409, "This book has a contents table of its own")
            return chapters.contents(path, found)

    @app.delete("/api/comics/{comic_id}/contents", status_code=204, dependencies=editors)
    def remove_contents(comic=Depends(text_of_book)):
        """Takes away the table that was made. The book's own comes back."""
        store.keep_contents(comic, [])

    @app.get("/api/comics/{comic_id}/chapters/{number}", dependencies=private)
    @BOOKS.work
    def chapter(request: Request, number: int, comic=Depends(text_of_book)):
        """The cleaned HTML of a chapter."""
        with reading_book(comic):
            return listing(request, {"html": chapters.chapter(folders.path(comic), number, f"/api/comics/{comic['id']}/pictures?v={comic['fingerprint'][:8]}&name=")})

    @app.get("/api/comics/{comic_id}/pictures", dependencies=private)
    @BOOKS.work
    def book_picture(name: str = Query(max_length=1000), comic=Depends(text_of_book)):
        with reading_book(comic):
            data, kind = chapters.picture(folders.path(comic), name)
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=2592000"})

    @app.get("/api/words", dependencies=[Depends(user)])
    def meanings(word: str = Query(max_length=words.LONGEST)):
        """What a word of a book means, in English. `found` is null when this copy has no dictionary."""
        return {"found": words.look(word)}

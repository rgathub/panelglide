"""Authors: a photo, the years of their life and a short text, and looking those up in Wikipedia and Open Library.

A look-up sends the author's name. The titles are compared here, and never leave the server."""
import hashlib
import io
import json
import logging
import re
import shutil
import threading
import time
import unicodedata
import uuid
from collections import Counter, deque
from contextlib import contextmanager
from urllib.parse import quote, urlencode

from PIL import Image

from . import fetch
from .access import limited, rule
from .accounts import ADMIN
from .archive import LARGE
from .match import Busy, MatchError, NotReady, TooMany, _split
from .scan import plain
from .shelves import steady

log = logging.getLogger(__name__)

NAMES = {"wikipedia": "Wikipedia", "openlibrary": "Open Library"}
WIKIPEDIA = "https://en.wikipedia.org/w/api.php?"
COMMONS = "https://commons.wikimedia.org/w/api.php?"
LIBRARY = "https://openlibrary.org"
ANSWER = 5 * 1024 ** 2
TEXT, LONGEST = 1200, 5000      # characters: of a found text, and of one that a person wrote
PHOTO = (500, 700)
SHELF_LIFE, SHELF = 600, 50      # seconds, and people, that a look-up is remembered for choosing one
PAUSE, LONGEST_PAUSE = 60, 3600     # seconds, when a site asks to be called less
TRIES = 3       # of an author, when it is not the site that asks to wait
SLOWLY = 6.5      # seconds between two requests to a site for all authors: Wikipedia allows about ten a minute
CHECK = 200      # names in the list of those to look at
EMPTY = {"text": "", "years": "", "photo": "", "source": "", "link": "", "credit": None, "edited": False}


def _words(text):
    """For comparing: without case, accents or marks."""
    text = "".join(c for c in unicodedata.normalize("NFKD", steady(text or "")) if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text.casefold()))


def _same(name):
    """One form of a name, however its initials are written."""
    return _words(name).replace(" ", "")


def _https(url, start="https://"):
    url = re.sub(r"^(http:)?//", "https://", url) if isinstance(url, str) else ""
    return url if url.startswith(start) else ""


def short(text):
    """The start of an article, up to the end of a sentence."""
    text = re.sub(r"(?<! ) *\([\s;,]*\)", "", text or "").strip()
    text = re.sub(r"\n\s*\n?", "\n\n", text)
    if len(text) <= TEXT:
        return text
    ends = [m.end() for m in re.finditer(r"[.!?][\"'”’)]*(?=\s)", text[:TEXT + 1])]
    return text[:ends[-1]] if ends else text[:TEXT - 1].rsplit(" ", 1)[0] + "…"


def _forms(title):
    """A title, also without its number and without what follows a colon."""
    forms = {title, _split(title)[0], title.split(":")[0], _split(title.split(":")[0])[0]}
    return {words for form in forms if len(words := _words(form)) > 1 and not words.isdigit()}


def named_in(wikitext, titles):
    """The first of these titles that an article names as a work: in italics or as a link. One of several words also in the text."""
    text = re.sub(r"\[\[(?:[^|\[\]]*\|)?([^\[\]]*)\]\]", r"\1", wikitext)      # "[" ends a try, or many without an end would take hours
    works = {_words(re.sub(r"\([^()]*\)$", "", part.strip())) for link in re.findall(r"\[\[([^\[\]]+)\]\]", wikitext) for part in link.split("|")}
    works |= {_words(work) for work in re.findall(r"''+(.+?)''+", text)}
    text = f" {_words(text)} "
    for title in titles:
        for form in _forms(title):
            if form in works or len(form) >= 12 and form.count(" ") > 1 and f" {form} " in text:
                return title
    return None


def _life(born, died):
    return f"{born}–{died}" if born and died else f"born {born}" if born else f"died {died}" if died else ""


def _year(text):
    found = re.search(r"\b(\d{4})\b", text or "")
    return found[1] if found else ""


ASKING = 4      # searches at the same time


def _named_for(me):
    """`rule`, for `comic_authors a` too: titles whose author this user can count on.

    Who sees only some titles, and can give those another author, would else see and change what is about any author by naming them."""
    condition, values = rule(me)
    if limited(me) and me["edit"]:
        condition += (" AND (NOT EXISTS (SELECT 1 FROM corrected o WHERE o.comic_id=c.id AND o.field='authors') OR EXISTS "
                      "(SELECT 1 FROM corrected o, json_each(o.found) n WHERE o.comic_id=c.id AND o.field='authors' AND n.value=a.name))")
    if limited(me) and me["upload"]:       # they say who a title that they send is by
        condition += " AND c.uploaded=0"
    return condition, values


class People:
    def __init__(self, store, get=None, picture=None, wait=1.0, slowly=SLOWLY, pause=PAUSE):
        self.store, self.folder = store, store.data / "authors"
        self._get, self._picture, self._wait, self._slowly, self._pause = get or fetch.get, picture or fetch.picture, wait, slowly, pause
        self._turn, self._last = threading.Lock(), {}
        self._known, self._lock = {}, threading.Lock()      # who was found lately, by provider and id
        self._saving, self._asking = threading.Lock(), threading.BoundedSemaphore(ASKING)      # searches wait for each other, each in a thread that others need
        self._stop, self._thread, self._starting = threading.Event(), None, threading.Lock()
        self._mine = threading.local()      # `stopping` in the thread that looks up all of them
        self._problem = ""

    # What is kept

    def seen(self, me, name):
        """Whether this user may see a title of this author."""
        return self._any(name, *rule(me))

    def sure(self, me, name):
        """Whether what is known about this author is for this user: not if only they themselves can have named them."""
        return self._any(name, *_named_for(me))

    def _any(self, name, condition, values):
        with self.store.db() as db:
            return bool(db.execute(f"SELECT 1 FROM comic_authors a JOIN comics c ON c.id=a.comic_id WHERE a.name=? AND {condition} LIMIT 1",
                                   (name, *values)).fetchone())

    def photos(self, me):
        """The version of each photo, by the name of an author this user sees a title of."""
        condition, values = _named_for(me)
        with self.store.db() as db:
            return dict(map(tuple, db.execute(
                f"""SELECT name, photo FROM authors WHERE photo<>'' AND name IN
                    (SELECT a.name FROM comic_authors a JOIN comics c ON c.id=a.comic_id WHERE {condition})""", values)))

    def one(self, name):
        with self.store.db() as db:
            row = db.execute("SELECT text, years, photo, source, link, credit, edited FROM authors WHERE name=?", (name,)).fetchone()
        return {**dict(row), "credit": json.loads(row["credit"]) if row["credit"] else None, "edited": bool(row["edited"])} if row else dict(EMPTY)

    def _file(self, name, photo):
        return self.folder / f"{hashlib.sha256(name.encode()).hexdigest()[:24]}-{photo}.jpg"

    def photo(self, name):
        """The photo's file, or None."""
        file = self._file(name, self.one(name)["photo"])
        return file if file.is_file() else None

    def _write(self, name, values, state, picture=None):
        """Saves an author. `picture`: JPEG for a new photo. One that a person saved is never replaced by the look-up of all."""
        with self._saving:
            now = self.one(name)
            with self.store.db() as db:
                row = db.execute("SELECT state FROM authors WHERE name=?", (name,)).fetchone()
            if row and row["state"] == "person" and state != "person":
                return
            values = {**now, **values}
            if picture:
                values["photo"] = self._keep(name, picture)
            if not values["photo"]:
                values["credit"] = None
            if not values["text"]:
                values["source"] = values["link"] = ""
            values["edited"] = bool(values["edited"] and values["source"])
            with self.store.db() as db:
                db.execute("INSERT OR REPLACE INTO authors (name, text, years, photo, source, link, credit, edited, state, looked) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (name, values["text"], values["years"], values["photo"], values["source"], values["link"],
                            json.dumps(values["credit"]) if values["credit"] else "", values["edited"], state, time.time()))
            if now["photo"] and now["photo"] != values["photo"]:
                self._file(name, now["photo"]).unlink(missing_ok=True)

    def _keep(self, name, data):
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > LARGE:
                raise Image.DecompressionBombError("this photo is too large")
            im.thumbnail(PHOTO, Image.LANCZOS)
            out = io.BytesIO()
            im.convert("RGB").save(out, "JPEG", quality=88)
        photo = hashlib.sha256(out.getvalue()).hexdigest()[:16]
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / f"{uuid.uuid4().hex}.tmp"
        try:
            temporary.write_bytes(out.getvalue())
            temporary.replace(self._file(name, photo))
        finally:
            temporary.unlink(missing_ok=True)
        return photo

    def copy(self, names, now):
        """What is known about one of these names is also about this one, unless something is known about it."""
        with self._saving:
            for name in names:
                there, one = self.one(now), self.one(name)
                if name == now or there["text"] or there["photo"] or not (one["text"] or one["photo"]):
                    continue
                if one["photo"] and self._file(name, one["photo"]).is_file():
                    shutil.copyfile(self._file(name, one["photo"]), self._file(now, one["photo"]))
                with self.store.db() as db:
                    db.execute("INSERT OR REPLACE INTO authors SELECT ?, text, years, photo, source, link, credit, edited, state, looked FROM authors WHERE name=?", (now, name))

    def set_photo(self, name, data):
        """A person's own photo."""
        self._write(name, {"credit": None}, "person", data)

    def save(self, name, text, years, words, found, photo, again=lambda: None):
        """What a person wrote or chose. `words`: provider and id of who the text is from, if it was looked up now. `found`: the same for the
        photo. `photo`: "keep", "none" or "found". `again` checks, after what was asked for came, that they still may."""
        values, picture = {"text": text, "years": years}, None
        if found and photo == "found" and (who := self._again(*found))["photo"]:
            picture = self._fetched(who["photo"])
            values["credit"] = {k: v for k, v in who["photo"].items() if k != "url"}
        if words:
            who = self._again(*words)
            values |= {"source": NAMES[who["provider"]], "link": who["link"], "edited": text != who["text"]}
        elif text != self.one(name)["text"]:
            values["edited"] = True
        if photo == "none":
            values["photo"] = ""
        again()
        self._write(name, values, "person", picture)

    def _fetched(self, photo):
        try:
            return self._picture(photo["url"])
        except fetch.FetchError as e:
            raise MatchError(f"The photo did not come: {e}") from e

    # Looking up

    @property
    def on(self):
        return bool(self.store.get("match_authors", False))

    def turn(self, on):
        self.store.set("match_authors", on)
        if not on:
            self.stop()

    def _ready(self):
        if not self.on:
            raise NotReady("Looking up authors is turned off. The admin can turn it on in Settings, Match")

    def _json(self, url, name):
        """One request at a time, and slowly when it is for all authors."""
        site, stopping = "library" if url.startswith(LIBRARY) else "wiki", getattr(self._mine, "stopping", None)
        all_of_them = stopping is not None
        while True:
            if all_of_them and stopping.is_set():
                raise MatchError("Stopped")
            self._turn.acquire()
            left = self._last.get(site, float("-inf")) + (self._slowly if all_of_them else self._wait) - time.monotonic()
            if left <= 0:
                break
            self._turn.release()        # someone who waits for an answer goes first
            if all_of_them:
                stopping.wait(left)
            else:
                time.sleep(left)
        try:
            try:
                body, _ = self._get(url, limit=ANSWER)
                answer = json.loads(body)
            except fetch.FetchError as e:
                raise TooMany(name) if e.status in (429, 503) else MatchError(f"{name} did not answer: {e}") from e
            except ValueError as e:
                raise MatchError(f"{name} sent an answer that cannot be read") from e
        finally:
            self._last[site] = time.monotonic()
            self._turn.release()
        if not isinstance(answer, dict):
            raise MatchError(f"{name} sent an answer that cannot be read")
        return answer

    def _pages(self, address, name, **what):
        answer = self._json(address + urlencode({"action": "query", "format": "json", "formatversion": 2, **what}), name)
        if "error" in answer:
            raise TooMany(name) if (answer["error"] or {}).get("code") in ("ratelimited", "maxlag") else MatchError(f"{name} refused the search")
        return (answer.get("query") or {}).get("pages") or []

    def _wikipedia(self, titles, name=None, key=None):
        """The people whose article has this name, or the one with this id. Each `exact` if the article, or a name leading to it, is the same."""
        which = {"pageids": key} if key else {"generator": "search", "gsrsearch": f'intitle:"{name}"', "gsrlimit": 8}
        pages = self._pages(WIKIPEDIA, "Wikipedia", **which, prop="extracts|pageimages|description|info|categories|redirects", exintro=1, explaintext=1,
                            exlimit=20, piprop="name", pilicense="free", inprop="url", clshow="!hidden", cllimit="max", rdlimit="max", redirects=1)
        people = []
        for page in sorted(pages, key=lambda p: p.get("index", 0)):
            years = {kind: year for c in page.get("categories") or [] if (m := re.fullmatch(r"Category:(\d{4}) (births|deaths)", c["title"])) for year, kind in [m.groups()]}
            if not years and not any(c["title"] == "Category:Living people" for c in page.get("categories") or []):
                continue        # a book, a list or a place
            names = [re.sub(r"\s*\([^()]*\)$", "", t[:500]) for t in (page["title"], *(r["title"] for r in page.get("redirects") or []))]
            people.append({"provider": "wikipedia", "id": str(page["pageid"]), "name": page["title"], "description": page.get("description") or "",
                           "years": _life(years.get("births"), years.get("deaths")), "text": short(page.get("extract")),
                           "link": _https(page.get("fullurl"), "https://en.wikipedia.org/"), "photo": page.get("pageimage"), "names": None,
                           "exact": bool(key) or _same(name) in map(_same, names)})
        if exact := [p for p in people if p["exact"]]:
            for page in self._pages(WIKIPEDIA, "Wikipedia", pageids="|".join(p["id"] for p in exact), prop="revisions", rvprop="content", rvslots="main"):
                text = (((page.get("revisions") or [{}])[0].get("slots") or {}).get("main") or {}).get("content") or ""
                for p in exact:
                    if p["id"] == str(page.get("pageid")):
                        p["names"] = named_in(text, titles)
        self._photos(people)
        return people

    def _photos(self, people):
        """Puts a photo's address and credit in place of its name. Only photos of Wikimedia Commons, which anyone may use."""
        files = {p["photo"].replace("_", " ") for p in people if p["photo"]}
        found = {}
        for page in self._pages(COMMONS, "Wikimedia Commons", titles="|".join(f"File:{f}" for f in sorted(files)), prop="imageinfo", iiprop="url|extmetadata",
                                iiurlwidth=PHOTO[0], iiextmetadatafilter="Artist|LicenseShortName|LicenseUrl") if files else ():
            info = (page.get("imageinfo") or [{}])[0]
            more = {k: _plain((v or {}).get("value")) for k, v in (info.get("extmetadata") or {}).items()}
            url, link = _https(info.get("thumburl")), _https(info.get("descriptionurl"), "https://commons.wikimedia.org/")
            if re.match(r"https://(upload|thumb)\.wikimedia\.org/", url) and link and more.get("LicenseShortName"):
                found[page["title"].split(":", 1)[-1]] = {"url": url, "by": more.get("Artist", ""), "license": more["LicenseShortName"],
                                                          "license_link": _https(more.get("LicenseUrl")), "link": link}
        for p in people:
            p["photo"] = found.get(p["photo"].replace("_", " ")) if p["photo"] else None

    def _library(self, titles, name=None, key=None):
        """The same from Open Library, whose photos have no license, so there are none."""
        keys = [key] if key else [d["key"].split("/")[-1] for d in self._json(f"{LIBRARY}/search/authors.json?{urlencode({'q': name, 'limit': 10})}", "Open Library").get("docs") or []
                                  if _same(d.get("name")) == _same(name)][:3]
        people = []
        for one in filter(re.compile(r"OL\d+A").fullmatch, keys):
            who = self._json(f"{LIBRARY}/authors/{quote(one)}.json", "Open Library")
            bio = who.get("bio") or ""
            bio = bio.get("value") or "" if isinstance(bio, dict) else bio
            bio = re.sub(r"(?m)^[ \t]*\[\d+\]:.*$|\(\[[^\[\]]*\]\[\d+\]\)|^[ \t]*-{3,}[ \t]*$", "", bio.replace("\r", ""))
            if not bio.strip():
                continue
            works = self._json(f"{LIBRARY}/authors/{quote(one)}/works.json?limit=200", "Open Library").get("entries") or []
            written = {form for w in works for form in _forms(w.get("title") or "")}
            people.append({"provider": "openlibrary", "id": one, "name": who.get("name") or name or "", "description": "",
                           "years": _life(_year(who.get("birth_date")), _year(who.get("death_date"))), "text": short(bio),
                           "link": f"{LIBRARY}/authors/{one}", "photo": None, "names": next((t for t in titles if _forms(t) & written), None), "exact": True})
        return people

    def _titles(self, name, me):
        condition, values = rule(me)
        with self.store.db() as db:
            rows = db.execute(f"SELECT c.series, c.title FROM comic_authors a JOIN comics c ON c.id=a.comic_id WHERE a.name=? AND {condition} ORDER BY c.title",
                              (name, *values)).fetchall()
        same = _same(name)
        return [t for t in dict.fromkeys([r["series"] for r in rows] + [r["title"] for r in rows]) if t and _same(t) != same]

    def _look(self, name, titles):
        asked = re.sub(r'["\\|]+', " ", name).strip()
        people = self._wikipedia(titles, asked) if asked else []
        if asked and not any(p["exact"] for p in people):
            people = self._library(titles, asked) + people
        return people

    @contextmanager
    def _search(self):
        if not self._asking.acquire(blocking=False):
            raise Busy("Too many searches at once. Try again in a moment")
        try:
            yield
        finally:
            self._asking.release()

    def search(self, me, name, asked=""):
        """The people it could be, the likeliest first."""
        self._ready()
        with self._search():
            found = self._look(asked or name, self._titles(name, me))
        people = sorted(found, key=lambda p: (p["names"] is None, not p["exact"]))
        with self._lock:
            now = time.monotonic()
            self._known = dict([(k, v) for k, v in self._known.items() if v[0] > now][-SHELF:])
            self._known.update({(p["provider"], p["id"]): (now + SHELF_LIFE, p) for p in people})
        return [{k: v for k, v in p.items() if k != "exact"} for p in people]

    def _again(self, provider, key):
        """Who was found before. Looked up again if that was a while ago."""
        with self._lock:
            hit = self._known.get((provider, key))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        self._ready()
        with self._search():
            found = self._wikipedia([], key=key) if provider == "wikipedia" else self._library([], key=key)
        if not found:
            raise MatchError(f"{NAMES[provider]} does not have this person any more")
        return found[0]

    # All of them

    def _left(self):
        """The authors to look up, those with the most titles first: the new ones, or those not found when there are none."""
        condition, values = rule({"id": ADMIN})
        with self.store.db() as db:
            rows = db.execute(f"""SELECT a.name, coalesce(p.state, '') AS state FROM comic_authors a JOIN comics c ON c.id=a.comic_id
                                  LEFT JOIN authors p ON p.name=a.name WHERE {condition} GROUP BY a.name ORDER BY count(*) DESC, a.name""", values).fetchall()
        return rows

    def status(self):
        running = self._running()       # before counting: it can end meanwhile, and the page asks again only while it runs
        rows = self._left()
        count = {state: sum(r["state"] == state for r in rows) for state in ("", "found", "check", "none", "person")}
        return {"on": self.on, "running": running, "of": len(rows), "looked": len(rows) - count[""], "found": count["found"],
                "none": count["none"], "own": count["person"], "unsure": count["check"], "check": [r["name"] for r in rows if r["state"] == "check"][:CHECK],
                "problem": self._problem}

    def _running(self):
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def start(self):
        """Looks up all authors that were not yet, slowly. What is done stays done, also after a restart."""
        self._ready()
        with self._starting:
            if self._running():
                return
            self._stop, self._problem = threading.Event(), ""
            self._thread = threading.Thread(target=self._all, args=(self._stop,), daemon=True)      # one that was stopped may still wait for its last answer
            self._thread.start()

    def stop(self):
        self._stop.set()

    def _all(self, stopping):
        self._mine.stopping = stopping
        rows = self._left()
        names = deque([r["name"] for r in rows if not r["state"]] or [r["name"] for r in rows if r["state"] in ("check", "none")])
        pause, failed = self._pause, Counter()
        while names and not stopping.is_set():
            name = names.popleft()
            try:
                self._sure(name)
                self._problem, pause = "", self._pause
            except MatchError as e:
                if stopping.is_set():
                    return
                self._problem = str(e)
                if isinstance(e, TooMany):
                    names.appendleft(name)
                else:       # not reachable, or only this name fails: the others go first, and after some tries a person looks at it
                    failed[name] += 1
                    if failed[name] < TRIES:
                        names.append(name)
                    else:
                        self._write(name, {}, "check")
                stopping.wait(pause)
                pause = min(2 * pause, LONGEST_PAUSE)
            except Exception as e:      # one answer nobody thought of must not end it
                self._problem = f"{name} could not be looked up: {type(e).__name__}"
                log.exception("an author could not be looked up")
                self._write(name, {}, "check")

    def _sure(self, name):
        """Saves the one it must be: the only person with this exact name, whose article names one of the titles."""
        exact = [p for p in self._look(name, self._titles(name, {"id": ADMIN})) if p["exact"]]
        if len(exact) != 1 or not exact[0]["names"]:
            return self._write(name, {}, "check" if exact else "none")
        who, picture, credit = exact[0], None, None
        if who["photo"]:
            try:
                picture = self._fetched(who["photo"])
                credit = {k: v for k, v in who["photo"].items() if k != "url"}
            except MatchError:
                pass        # the words are worth having alone
        self._write(name, {"text": who["text"], "years": who["years"], "source": NAMES[who["provider"]], "link": who["link"], "credit": credit, "edited": False},
                    "found", picture)


def _plain(html):
    return " ".join(plain(str(html or "")).split())[:200]

"""Details of a comic from online databases: Google Books, Comic Vine and Metron.

Their keys come from the environment and stay in this process: never in the database, a log, or an answer."""
import base64
import json
import re
import threading
import time
from urllib.parse import quote, urlencode

from . import fetch
from .codes import isbn, language
from .details import CREATORS
from .scan import MOST_LETTERS, MOST_NAMES, plain

ROLES = {"writer": "Writer", "script": "Writer", "story": "Writer", "plot": "Writer", "penciller": "Penciller",
         "penciler": "Penciller", "artist": "Penciller", "inker": "Inker", "inks": "Inker", "colorist": "Colorist",
         "colors": "Colorist", "letterer": "Letterer", "letters": "Letterer", "cover": "CoverArtist",
         "cover artist": "CoverArtist", "editor": "Editor"}
NAMES = {"google": "Google Books", "comicvine": "Comic Vine", "metron": "Metron"}
HOSTS = {"www.googleapis.com": "Google Books", "comicvine.gamespot.com": "Comic Vine", "metron.cloud": "Metron"}
CACHE_SECONDS = 600
CACHE_MOST = 100      # answers
ASKING = 4      # searches at the same time, of people who wait for them


class MatchError(Exception):
    """Says what went wrong, fit to show."""


class Busy(MatchError):
    """Others are being answered already."""


class TooMany(MatchError):
    """The provider allows no more searches for a while."""

    def __init__(self, name):
        super().__init__(f"{name} allows no more searches for now. Try again later")


class NotReady(MatchError):
    """The provider is off, or needs its keys."""


def _year(date):
    found = re.match(r"(\d{4})", date or "")
    return int(found[1]) if found and int(found[1]) >= 1000 else None


def _number(text):
    try:
        number = float(str(text).strip())
        return number if 0 <= number <= 100_000 else None
    except ValueError:
        return None


def _fold(name):
    """For comparing names: without case, spaces at the ends, or marks between the words."""
    return " ".join(re.findall(r"\w+", (name or "").casefold()))


def _split(query):
    """What a search is for and the number at its end: "Saga, Vol. 3" is Saga and 3."""
    ends = re.fullmatch(r"(.*?\w)\W+(?:(?:volume|vol|v|no|issue)\W*)?(\d{1,6})", query, re.I)
    return (ends[1], ends[2]) if ends else (query, "")


def _https(url):
    return "https://" + url[len("http://"):] if isinstance(url, str) and url.startswith("http://") else url or None


def _roles(credits):
    """[name, role] pairs from (name, role words) pairs, in the order of CREATORS, unknown roles left out."""
    pairs = []
    for name, words in credits:
        for word in words:
            role = ROLES.get(word.strip().lower())
            if role and name and [name, role] not in pairs:
                pairs.append([name, role])
    return sorted(pairs, key=lambda p: CREATORS.index(p[1]))


def _named(credits):
    return list(dict.fromkeys(name for c in credits or [] if (name := " ".join(str(c.get("name") or "").split()))))


def _said(value):
    """A text or a number of theirs, as long as Edit details takes it, and without halves of letters, which nothing can store."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return " ".join(str(value)[:MOST_LETTERS].encode("utf-8", "replace").decode().split())


def _all_said(values):
    return list(filter(None, map(_said, list(values)[:MOST_NAMES])))


def _result(provider, key, *, title="", series="", number=None, year=None, publisher="", description="", authors=(),
            roles=(), genres=(), cover=None, full=True, characters=(), teams=(), arcs=(), spoken="", number13=""):
    return {"provider": provider, "id": str(key), "title": _said(title), "series": _said(series), "series_index": number,
            "year": year, "publisher": _said(publisher), "description": plain(description if isinstance(description, str) else "").encode("utf-8", "replace").decode(), "authors": _all_said(authors),
            "roles": [[said, role] for name, role in list(roles)[:MOST_NAMES] if (said := _said(name))], "genres": _all_said(genres), "characters": _all_said(characters), "teams": _all_said(teams),
            "arcs": _all_said(arcs), "language": language(spoken), "isbn": isbn(number13), "cover": _https(cover), "full": full}


class Providers:
    def __init__(self, google_key=None, comicvine_key=None, metron_user=None, metron_password=None, get=None, wait=1.0):
        self._keys = {"google": google_key, "comicvine": comicvine_key, "metron": (metron_user, metron_password)}
        self._get, self._wait = get, wait
        self._cache, self._lock = {}, threading.Lock()
        self._turn, self._last = threading.Lock(), 0.0      # Metron's
        self._asking = threading.BoundedSemaphore(ASKING)

    def needs(self, provider):
        if provider == "google" and not self._keys["google"]:       # without one, Google allows no searches a day
            return ["PANELGLIDE_GOOGLE_KEY"]
        if provider == "comicvine" and not self._keys["comicvine"]:
            return ["PANELGLIDE_COMICVINE_KEY"]
        if provider == "metron" and not all(self._keys["metron"]):
            return ["PANELGLIDE_METRON_USER", "PANELGLIDE_METRON_PASSWORD"]
        return []

    def list(self, store):
        return [{"id": p, "name": name, "ready": not self.needs(p), "needs": self.needs(p), "on": bool(store.get(f"match_{p}", False))}
                for p, name in NAMES.items()]

    def _usable(self, store, provider):
        if provider not in NAMES:
            raise NotReady("There is no such provider")
        if needs := self.needs(provider):
            raise NotReady(f"{NAMES[provider]} needs {' and '.join(needs)} in the container's settings")
        if not store.get(f"match_{provider}", False):
            raise NotReady(f"{NAMES[provider]} is turned off. The admin can turn it on in Settings")

    def _json(self, url, headers=None):
        """The answer at `url`, from the cache for a while. Metron asks to be called slowly."""
        with self._lock:
            hit = self._cache.get(url)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        if url.startswith("https://metron.cloud/"):
            with self._turn:       # of its own, so that the others do not wait
                time.sleep(max(0.0, self._last + self._wait - time.monotonic()))
                self._last = time.monotonic()
        try:
            data, _ = (self._get or fetch.get)(url, headers=headers or {}, limit=5 * 1024 ** 2)
            answer = json.loads(data)
        except fetch.FetchError as e:
            name = next(name for host, name in HOSTS.items() if url.startswith(f"https://{host}/"))
            if e.status in (420, 429):
                raise TooMany(name) from e
            if e.status in (400, 401, 403):
                raise MatchError(f"{name} did not accept the key or password. Check it in the container's settings") from e
            raise MatchError(f"The search did not work: {e}") from e
        except ValueError as e:
            raise MatchError("The answer could not be read") from e
        if isinstance(answer, dict) and answer.get("status_code", 1) != 1:      # Comic Vine's way to refuse
            return answer
        now = time.monotonic()
        with self._lock:
            self._cache.pop(url, None)       # so that the order stays that of the ends
            self._cache[url] = (now + CACHE_SECONDS, answer)
            kept = [(u, hit) for u, hit in self._cache.items() if hit[0] > now]
            self._cache = dict(kept[-CACHE_MOST:])
        return answer

    def ask(self, call, *args):
        """`search` or `one` for someone who waits for the answer. The threads that they wait in are needed by all others too."""
        if not self._asking.acquire(blocking=False):
            raise Busy("Too many searches at once. Try again in a moment")
        try:
            return call(*args)
        finally:
            self._asking.release()

    def search(self, store, provider, query, series="", number="", code=""):
        """At most 10 results. Those with `full` false hold more, from `one`."""
        self._usable(store, provider)
        try:
            found = getattr(self, f"_search_{provider}")(query.strip(), series.strip(), str(number).strip())
            if provider == "google" and (code := isbn(code)):       # surely the right one
                right = self._search_google(f"isbn:{code}", "", "")
                found = right + [f for f in found if f["id"] not in {r["id"] for r in right}]
            return found[:10]
        except MatchError:
            raise
        except (TypeError, KeyError, AttributeError, ValueError, IndexError) as e:
            raise MatchError("The answer could not be read") from e

    def one(self, store, provider, key):
        """Everything about one result."""
        self._usable(store, provider)
        if provider == "google" or not re.fullmatch(r"\d{1,12}", str(key)):
            raise MatchError("There is no such result")
        try:
            return getattr(self, f"_one_{provider}")(key)
        except MatchError:
            raise
        except (TypeError, KeyError, AttributeError, ValueError, IndexError) as e:
            raise MatchError("The answer could not be read") from e

    # --- Google Books ---

    def _search_google(self, query, series, number):
        values = {"q": query or f"{series} {number}".strip(), "maxResults": 10, "key": self._keys["google"]}
        answer = self._json("https://www.googleapis.com/books/v1/volumes?" + urlencode(values))
        items = answer.get("items", [])
        if not isinstance(items, list):
            raise ValueError("items")
        found = []
        for item in items:
            info = item["volumeInfo"]
            found.append(_result("google", item["id"], title=info.get("title"), year=_year(info.get("publishedDate")),
                                 publisher=info.get("publisher"), description=info.get("description"),
                                 authors=info.get("authors", []), genres=info.get("categories", []), spoken=info.get("language"),
                                 number13=max((n.get("identifier") or "" for n in info.get("industryIdentifiers", []) if n.get("type") in ("ISBN_10", "ISBN_13")), key=len, default=""),
                                 cover=(info.get("imageLinks") or {}).get("thumbnail")))
        return found

    # --- Comic Vine ---

    def _vine(self, path, **values):
        url = f"https://comicvine.gamespot.com/api/{path}?" + urlencode({"api_key": self._keys["comicvine"], "format": "json", **values})
        answer = self._json(url)
        if answer.get("status_code") == 107:
            raise TooMany("Comic Vine")
        if answer.get("status_code") != 1:
            said = " ".join(str(answer.get("error") or "no").split())
            raise MatchError(f"Comic Vine said: {said if len(said) <= 200 else said[:200] + '…'}")
        return answer["results"]

    def _search_vine_one(self, issue, full):
        return _result("comicvine", issue["id"], title=issue.get("name"), series=(issue.get("volume") or {}).get("name"),
                       number=_number(issue.get("issue_number")), year=_year(issue.get("cover_date")),
                       description=issue.get("description") if full else "", cover=(issue.get("image") or {}).get("medium_url"),
                       full=full, **({"roles": _roles((c["name"], c["role"].split(",")) for c in issue.get("person_credits") or []),
                                      **{name: _named(issue.get(f"{one}_credits")) for name, one in (("characters", "character"), ("teams", "team"), ("arcs", "story_arc"))}}
                                     if full else {}))

    def _search_comicvine(self, query, series, number):
        found = self._vine("search/", resources="issue", query=query or f"{series} {number}".strip(), limit=10)
        found = [self._search_vine_one(issue, False) for issue in found]
        name, at_end = _split(query)       # the series in the form may have a typing error that the title has not
        wanted = _number(number or at_end)
        names = list(dict.fromkeys(filter(None, (_fold(series), _fold(name) if at_end else ""))))
        if wanted is None or not names:
            return found
        right = [f for f in found if f["series_index"] == wanted and _fold(f["series"]) in names]
        if not right:
            try:
                right = self._vine_numbered(names, wanted)
            except TooMany:
                if not found:
                    raise
            except (MatchError, TypeError, KeyError, AttributeError, ValueError):
                pass       # what was found is still good
        first = {f["id"] for f in right}
        return right + [f for f in found if f["id"] not in first]

    def _vine_numbered(self, names, number):
        """The issues with this number in the series with one of these names. The search knows issues only by their own names."""
        for name in names:
            series = self._vine("search/", resources="volume", query=name, limit=10, field_list="id,name")
            ids = [str(int(s["id"])) for s in series if _fold(s.get("name")) == name]
            if ids and (issues := self._vine("issues/", filter=f"volume:{'|'.join(ids)},issue_number:{number:g}", limit=5,
                                             field_list="id,name,issue_number,volume,cover_date,image")):
                return [self._search_vine_one(issue, False) for issue in issues]
        return []

    def _one_comicvine(self, key):
        issue = self._vine(f"issue/4000-{quote(str(key))}/",
                           field_list="id,name,issue_number,volume,cover_date,description,image,person_credits,character_credits,team_credits,story_arc_credits")
        one = self._search_vine_one(issue, True)
        one["authors"] = list(dict.fromkeys(name for name, _ in one["roles"]))
        return one

    # --- Metron ---

    def _metron(self, path):
        user, password = self._keys["metron"]
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        return self._json(f"https://metron.cloud/api/{path}", {"Authorization": f"Basic {token}"})

    def _search_metron(self, query, series, number):
        if not series and not number:
            query, number = _split(query)
        values = {"series_name": series or query}
        if number:
            values["number"] = number
        found = self._metron("issue/?" + urlencode(values))["results"]
        return [_result("metron", issue["id"], title=issue.get("issue"), series=(issue.get("series") or {}).get("name"),
                        number=_number(issue.get("number")), year=_year(issue.get("cover_date")), cover=issue.get("image"),
                        full=False) for issue in found]

    def _one_metron(self, key):
        issue = self._metron(f"issue/{quote(str(key))}/")
        roles = _roles((c["creator"], [r["name"] for r in c.get("role", [])]) for c in issue.get("credits", []))
        names = issue.get("name") or []
        series = issue.get("series") or {}
        return _result("metron", issue["id"], title=issue.get("title") or (names[0] if names else ""), series=series.get("name"),
                       number=_number(issue.get("number")), year=_year(issue.get("cover_date")),
                       publisher=(issue.get("publisher") or {}).get("name"), description=issue.get("desc"),
                       authors=list(dict.fromkeys(name for name, _ in roles)), roles=roles,
                       genres=[g["name"] for g in series.get("genres", [])], cover=issue.get("image"),
                       characters=_named(issue.get("characters")), teams=_named(issue.get("teams")), arcs=_named(issue.get("arcs")),
                       number13=str(issue.get("isbn") or ""))

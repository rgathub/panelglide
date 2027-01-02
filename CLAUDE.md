# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

PanelGlide is a self-hosted comic reader that moves panel to panel. A Python server (FastAPI, SQLite) indexes CBZ, CBR and EPUB files, and a background worker finds the panels on each comic page with ONNX models and classic gutter detection. A TypeScript and Preact web app reads them; EPUB books open as text. It runs in one Docker container, with comics mounted read-only and its state in `/data`.

## Commands

```sh
pip install -e ".[dev]"
cd web && npm ci && npm run build && cd ..          # the server serves web/ from src/panelglide/static
python -m ruff check .                               # unused code, mistakes and the order of imports
python tools/test.py                                 # all tests, split over the cores of the computer; `server` or `browser` for one kind
python -m pytest                                     # server tests, one after the other
python -m pytest tests/test_access.py -k name        # one test
cd web && npx tsc --noEmit && npm test              # web type check and unit tests
playwright install chromium && python -m pytest -m browser   # end to end, needs the built web app
```

CI (`.github/workflows/ci.yml`) runs all of these on every pull request and weekly, and builds the four images and checks they start with `tools/check_image.sh`. Images are published only from a `v*.*.*` tag (`release.yml`), which must match the version in `pyproject.toml` and `src/panelglide/__init__.py`, and have a section in `CHANGELOG.md`: that becomes the GitHub release. RAR tests need 7-Zip.

## Architecture

`ARCHITECTURE.md` has the whole picture.

`__main__.py` starts the web server and the worker process. Modules in `src/panelglide`:

- **`web.py`**: puts the app together, and serves the web app's files. **`routes/`**: the HTTP API of the web app, one module per topic, each with `add(app, parts)`; `parts` has the services and the checks.
- **`guard.py`**: signing in, sessions and the checks that routes depend on (`user`, `admin`, `wanted` …). **`bodies.py`**: what requests may send. **`answers.py`**: answers that several routes give. **`scanner.py`**: when to scan.
- **`access.py`**: which comics a user may see. Everything that shows comics to a person goes through `rule`; new endpoints must too.
- **`accounts.py`**: passwords, the main admin's account, and `runs`: whether a user is an admin. Never compare with `ADMIN` for a right. **`devices.py`**: names for signed-in devices. **`updates.py`**: whether a newer release is out. **`audit.py`**: who changed what, for admins; a new address that changes something goes into its `WHAT` or `LEFT_OUT`. **`log.py`**: the container's log. Use `log = logging.getLogger(__name__)`, never `print`.
- **`apps.py`**: the addresses for other apps, which take a key (**`keys.py`**) and never the cookie: the OPDS catalog (**`catalog.py`**, **`opds.py`**), KOReader's place sync (**`koreader.py`**) and the REST API (**`api.py`**, **`browse.py`** for what an app of its own shows, **`own.py`** for what a user keeps, and **`manage.py`** for what an admin key may do). `API.md` and `openapi.json` describe the API, and what is in them stays that way. After changing it, run `python tools/openapi.py`.
- **`busy.py`**: how much hard work goes on at the same time. What opens a file for a person goes through `BOOKS` or `PICTURES`, or takes a turn. **`patience.py`**: how long a connection may take to say what it wants.
- **`store.py`**: the SQLite index, the worker queue, settings, and the panel JSON files.
- **`scan.py`** and **`libraries.py`**: keep the index in step with the comics mount, where each top-level folder is a library.
- **`archive.py`**: read-only page access in ZIP and RAR archives, and in EPUB comics.
- **`epub.py`**: what an EPUB holds, and whether it is a comic or a book. **`chapters.py`**: a book's text, cleaned with an allowlist, its contents and pictures. **`contents.py`**: finds the chapters of books without a good contents table. **`xmls.py`**: reading XML from files safely.
- **`codes.py`**: one form for languages and ISBNs. **`details.py`**: a comic's details from `ComicInfo.xml`, `metadata.opf` and the name, and corrections to them.
- **`finders.py`**: the two ways to find panels (our own model, or Inkwell and Koharu), their files, and which one the admin chose.
- **`worker.py`**, **`model.py`**, **`combine.py`**, **`detect.py`**, **`leftover.py`**, **`order.py`**: panel finding, one comic and page at a time, and reading order.
- **`layout.py`**: the optional model for magazines, its download and looking at a page with it. **`columns.py`**: the rules that make pieces in reading order of what it saw. In the web app `down.ts` makes the steps for a screen.
- **`pages.py`**: resized pages, cached in `/data/cache`.
- **`fetch.py`**, **`match.py`**: fetching from the internet, never from private addresses, and details from Google Books, Comic Vine and Metron.
- **`shelves.py`**, **`stats.py`**, **`uploads.py`**, **`files.py`**: Home shelves and series, figures, uploads in pieces, and the files beside a comic.
- **`trash.py`**: deleted titles, which can be put back for 30 days. **`checkup.py`**: copies, missing files and missing details. **`like.py`**: More like this. **`exports.py`**: highlights and notes as text, and a list of titles as CSV. **`carry.py`**: details in a copy of a file, or as `metadata.opf` files.
- **`exchange.py`**: panels as files for another PanelGlide, and importing them. `PANELS.md` describes the format, and what is in it stays that way.
- **`names.py`**: one name for an author, a series or a publisher in all titles. **`lookup.py`**: details for many titles, saved only when accepted. **`lists.py`**: reading lists in `.cbl` files, and their gaps.
- **`people.py`**: the photo and text of authors, and looking them up in Wikipedia and Open Library, which are sent only the name. **`words.py`**: the dictionary for books, a database that `tools/dictionary.py` makes and the image build downloads.
- **`tongues.py`**: languages that the admin added, in `/data/languages`. In the web app `i18n.ts` (`t`), `say.tsx` (sentences with a link), `speaking.ts` (which language) and `heard.ts` (what the server says) translate, and `tongues/*.json` has the texts, with the English one as the key.

Tests: fixtures are in `tests/conftest.py` and `tests/browser/conftest.py`, and what several test files use is in `tests/helpers.py` and `tests/browser/screen.py`, not in another test file (only the table of all routes stays in `test_access.py`).
Browser tests share a server as long as they change nothing, which `tests/browser/conftest.py` finds out by itself. Where a test waits for a timer of the web app, it moves the clock (`page.clock.install()` first, then `page.clock.fast_forward(ms)`) instead of waiting for real.

## Rules

- Every text on the screen goes through `t` or `<Say>`, as a whole sentence written out. After changing texts run `python tools/texts.py` (texts of the server) and `npm run texts` in `web/`, and translate what it lists.
- Existing comic files are never changed, replaced or renamed. Corrections live in the database or `/data/corrections`. The only writes to the comics mount are new uploads, new library folders, the app's own `.panelglide` files, moving a title, or an EPUB that was left out, to the trash (`.panelglide-trash` in its library) and back when the admin asks, emptying that trash when the admin asks or 30 days after a title was deleted, and the admin deleting a supporting file (never a comic or a book) in Edit details, Files.
- No panel model is in the repository, and none may be added. Only PanelGlide's own model may be in an image: the `Dockerfile` downloads it by checksum, and the slim images have none. The model for magazines is in no image: the admin downloads it in Settings. The licenses of Inkwell and Koharu forbid them in any image.
- Settings in the README's table must stay in step with the code.
- Every release includes the public Unraid template: once the images of the new version are published, update `panelglide.xml` in `rgathub/aesthete-unraid-template` for that version, open a pull request and merge it when its checks, if any, pass. The user said so once for all releases, so do not ask again. Put the version at the top of `<Changes>`, and change its texts, settings and image choices if the version changed them.
- Pin GitHub Actions to commits, base images to digests, and Python packages by hash: after changing `pyproject.toml` or a `requirements/*.in`, run `sh requirements/lock.sh`.

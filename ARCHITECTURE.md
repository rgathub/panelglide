# Architecture

PanelGlide indexes a folder of comics, finds the panels on each page, and shows them in a web
app that moves from panel to panel. Books in EPUB files open as text. This document covers how the parts fit together and why.
[README.md](README.md) covers use and settings, and [CONTRIBUTING.md](CONTRIBUTING.md) covers
the development workflow.

## Goals that shape the design

- **What is in a file stays as it is.** Nothing writes into, replaces or renames an existing file. Only the admin can delete one. What
  people correct is kept in the database or in `/data`. The only writes to the comics mount are
  new uploads, new library folders, the app's own `.panelglide` files, and what the
  admin deletes: a title is moved to the trash with its files, and deleted for good when the admin
  empties the trash or after 30 days. A supporting file, such as a cover or notes, is deleted at once.
- **One container, no other services.** The index is SQLite, the queue is a table in it, and
  pictures are cached on disk.
- **Unsure means whole.** Panel finding is not perfect. A page where the panels are unsure is
  shown whole instead of cut in the wrong place, and people can correct any page.
- **Access is decided in one place.** Everything that shows comics to a person uses the same
  rule, `access.rule`.
- **Only our own panel model goes in an image.** The build downloads it from Hugging Face, by its checksum.
  The licenses of the other two do not allow that, so people download those themselves. No model is in the
  repository, and everything else works without one.

## Overview

```
  /comics ─────► scan ─────────► SQLite index ◄───────► web server ◄────► web app
  (read; uploads (thread in      and queue              (FastAPI)         (Preact, in
   and trash)     the server)    /data                      ▲              the browser)
     │                               ▲                      │
     │                               │ comics, state        │ panels, corrections
     └──────────► worker process ────┘                      │
                  (ONNX models, ──────► panel JSON files ───┘
                   gutter detection)    /data
```

`__main__.py` reads the settings, opens the store, and starts two things: the web server, and
the worker as a separate process. If a page crashes the worker, it is started again, and the
web server goes on.

## Modules

In `src/panelglide`:

| Module | Role |
|---|---|
| `web.py` | The app: its services and routes put together, and the files of the web app |
| `routes/` | The HTTP API of the web app, one module per topic: `accounts`, `labels` (tags, genres, names, filters, collections), `libraries`, `titles`, `books`, `reading`, `details`, `matching` and `files` (uploads, downloads, trash) |
| `guard.py` | Who is asking: signing in, sessions, and the checks that routes depend on |
| `bodies.py`, `answers.py` | What requests may send, and the answers that several routes give |
| `scanner.py` | When the libraries are looked through, and counting the pages of comics without panels after it |
| `access.py` | Which comics a user may see |
| `accounts.py` | Passwords (scrypt), the main admin's account, and who is an admin |
| `keys.py` | The keys that other apps use instead of a password |
| `apps.py` | The addresses for other apps: the OPDS catalog, KOReader's sync and the REST API |
| `api.py` | The API for scripts and other services, and its description as OpenAPI |
| `own.py` | The part of the API with what a user keeps: bookmarks, highlights, ratings, collections and what they read |
| `catalog.py`, `opds.py` | The lists for other apps, and writing them as OPDS |
| `koreader.py` | What KOReader calls a file, and its positions in books |
| `updates.py` | Whether a newer release is on GitHub |
| `audit.py` | Who changed what, for Settings, Activity |
| `log.py` | How the container's log looks, and what is kept out of it |
| `devices.py` | The name of a signed-in device, from what its browser says |
| `store.py` | The SQLite index, its upgrades, the queue, settings and the panel JSON files |
| `libraries.py` | Where the libraries are: each folder directly in the mount can be one |
| `scan.py` | Keeps the index in step with the files, and reads their details |
| `archive.py` | Read-only access to the pages in ZIP and RAR archives, and in EPUB comics |
| `busy.py` | How much hard work goes on at the same time, such as reading books and making pages. The rest waits, and is then refused with 429 |
| `patience.py` | How many connections there are, and how long each may take to say what it wants |
| `epub.py` | What an EPUB holds, and whether it is a comic or a book |
| `chapters.py` | A book's chapters, cleaned with an allowlist, its contents and pictures |
| `contents.py` | Finds the chapters of books without a good contents table |
| `xmls.py` | Reads XML from files, without entities |
| `details.py`, `codes.py` | The details of a comic, and the corrections to them. One form for languages and ISBNs |
| `worker.py` | Finds panels, one comic and one page at a time |
| `finders.py` | The two ways to find panels, their model files, and which one is chosen |
| `layout.py` | The model for magazines: whether its file is there and right, downloading and removing it, and looking at a page with it |
| `columns.py` | The pieces of a magazine's page in reading order, and which pages are comics. Only rules, without a model |
| `model.py`, `combine.py` | Runs the ONNX models, and joins what two of them found |
| `detect.py`, `leftover.py` | Classic detection from the gutters, and artwork the panels leave out |
| `order.py` | The reading order of panels |
| `pages.py` | Pages, covers and other pictures beside a comic, resized and cached |
| `shelves.py`, `stats.py` | Home's shelves and series, the figures and the reading history |
| `people.py` | Authors: their photo and text, and looking them up in Wikipedia and Open Library |
| `words.py` | The meaning of a word, from the dictionary in the image, which `tools/dictionary.py` makes |
| `uploads.py` | Uploads, which arrive in pieces |
| `files.py` | The files beside a comic, which of them are pictures, and deleting supporting ones |
| `trash.py` | Deleted titles and their files: moving them to the trash, back, and emptying it |
| `checkup.py` | What could be put in order: copies, files that are gone or broken, missing details |
| `like.py` | Titles that are like another one, by what they share and how rare that is |
| `exchange.py` | Panels as files for another PanelGlide, and those that come from one: which comics they are for, and what an import changes. [PANELS.md](PANELS.md) describes the files |
| `exports.py` | Highlights and notes as Markdown, and a list of titles as CSV |
| `carry.py` | Details to take along: in a copy of a file, made while it is sent, or as `metadata.opf` files |
| `names.py` | One name for an author, a series or a publisher in all titles, also those added later |
| `lookup.py` | Looking up the details of many titles in the background, and what was found until someone accepts it |
| `tongues.py` | Languages that the admin added: checking a file with texts, keeping and removing it |
| `lists.py` | Reading lists in `.cbl` files, which titles they name, and filling the gaps in them |
| `fetch.py`, `match.py` | Fetching from the internet, and details from Google Books, Comic Vine and Metron |

## Scanning

`Scanner`, in `scanner.py`, decides when to scan: every library when the app starts and then as often as the admin chose, once a day
unless they did, every library too when one is added or removed or a change of genres is undone, and one library when the admin
presses Rescan. Only one scan runs at a time. What is asked for meanwhile is done after it.
After a Rescan without panels, a setting `later:<id>` keeps each new or changed comic out of the worker's queue, until a Rescan, Find panels or the
library's switch takes it away. The folders are not watched, as many mounts, such as network shares, do not
report changes. So the scan at the start is the one that sees what changed while the app was off, and it runs even if the admin
chose never. When the last scan was is not looked at: the time until the next one counts from the start.

A scan walks each library's folder and compares it with the index. A comic is recognised by a
fingerprint: a hash of its size and of its first and last 64 KB. A file that was moved or
renamed therefore keeps its reading places, tags and corrections. A file that is gone is marked
as missing, not removed. A library whose folder is empty or not mounted is left alone, because
nobody can tell then whether its comics are really gone. If files move while a scan is under way, it
goes on, marks nothing as missing, and says to look again. A title whose file is missing answers 410, not 404, so that devices keep their copy of it.

A scan reads the details of a title only when something they come from is new: its file, name or folder, `metadata.opf` or
`cover.jpg` beside it (by size and dates), or the version of the app. `looked` has all that as it was when the title was last read
(`_seen` in `scan.py`). The version is among them so that a change in how details are read counts for every title, without anyone
having to remember it. The price is that the first scan after every update reads all of them again. The fingerprint, and what was
found inside a file (`comic_info`, `epubs`), are kept, so the archives stay closed. What cannot be read for a moment is not remembered, so the
next scan tries again. A change that relies on the next scan, such as undoing another name for an author, calls
`details.look_again`. Titles are saved 500 at a time.

Details come from the file name and folder, then what an EPUB says about itself, then Calibre's `metadata.opf`, then the
`ComicInfo.xml` in the archive, and the later ones win. A correction made in the app wins over
all of them, and the scan notes what it found beneath it, so that a correction can be undone.

What only `metadata.opf` can say (the date, how authors sort, one's own columns of Calibre, numbers at other sites) stays when that
file is deleted, until the comic itself is another file. `store.library` leaves out one's own columns for everyone but the admin,
except those the admin opened, and for the admin too those that nobody sees, unless details are taken along (`whole`). Collections that fill themselves are kept on the server, as `saved_filters`, but what they show is worked out in the browser, by `finding.ts` and
`library.ts`, so there is one set of rules. The library and their pages share the controls in `screens/narrowing.tsx`.

Every collection is of one library. One made by hand without one gets that of its first title, and `store.collect` refuses titles of others.

Settings that go with the account (`travel.ts`, `own_settings`) are kept on each device too, so that the app opens in the right look, also without a
connection. A device also remembers what the account had when it last heard, and sends only what was changed since. The server puts that into what it
has, so two devices do not undo each other.
Looks are only colors: `looks.ts` works out all the others from four, and checks that they can be read. The server takes nothing but colors, never CSS.

Star ratings are of two kinds: `comics.stars` is what the files say, here with Calibre before `ComicInfo.xml`, as one's own rating
says more than a community's, and `ratings` has those of each user, which count before it for them. They have nothing to do with age ratings.

An EPUB is looked into to tell comics from books. The list of its files settles most: a book has few
pictures, or pictures that are small beside its text. For the rest, the text is counted: a comic has
under 60 letters for each picture. The answer is kept with the fingerprint, so only new and changed
files are opened. What a person says about a file wins. Both are in the library. `left_out` has
the EPUBs that are not, with the reason: copy-protected, broken, or a comic that is there as CBZ or CBR too. `forgotten` has those
that the admin took off that list, with their size and time, so that a changed file is listed again.

A book has `kind='book'` in the index. Its chapters take the part of pages, and its paragraphs that
of panels, so places, bookmarks and the offline queue work the same for both.

A magazine is a comic in all of this, with `magazine=1`: only the panel queue, the reader and what titles are called look
at it. Only a CBZ or CBR can be one, and only a person says so. `magazines` has the fingerprints of their files, so it stays
through moves, scans and the trash. Panels that were found before stay on the disk, and count again once it is a comic.
Its columns are something else, see [Finding columns](#finding-columns).

When a book's own contents table has at most two entries, `contents.py` can make one from its cleaned text, when
asked. It is kept in `made_contents` under the file's fingerprint, never in the file. An empty list there means that nothing
was found, or that a person removed it, so a run over a library leaves that book alone.

A highlight is a chapter with where it starts and ends, counted in letters of the chapter's text, and that text itself. If the
file changes, the text is looked for near its old place. The browser draws highlights over the page with the CSS Custom Highlight API,
so the text is not touched. Searching is done in the web app, on the same chapters the reader shows, so it works without a connection too.

## Deleting

A deleted title is moved, never copied, to `.panelglide-trash` in its own library, so it stays on the same disk. Each has a folder
there with a note of where its files were, written before the first one moves. If the app stops halfway, the next start undoes it. The
comic stays in the index with `missing=2`, which hides it from everyone, so all that was known about it is there when it comes back.
If it went to another library meanwhile, with the same file, a new one comes back, with the tags and the rating that the note has.
Emptying happens once a day too. If the app was off, or the library not there, for more than two days, what is due waits one day more.

## Finding panels

The worker takes one comic at a time from the queue, for the libraries where finding is on. The admin
can also ask for a single comic, on its page, whatever its library's switch says. While the models look at a page, the next four are read and decoded on threads, as that
takes longer than looking; fewer with a low `PANELGLIDE_THREADS`. What needs much memory or time waits for its turn, so that
only one such page is open: files over 50 MB, pages over 25 megapixels, formats other than JPEG, PNG and WebP, and whatever could not be read early. How far it is is saved once a second. Magazines are done the same way. For each page:

1. `archive.py` reads and decodes the page, within limits on its size and pixels.
2. The finder that the admin chose looks for panels (`finders.py`; the worker asks which one before each comic).
   **PanelGlide's own model** sees the page and its mirror image. Panels that are the same in both are used.
   If it is less than 90% sure of them, `sure` says how sure, as below. If the two differ, the page is shown
   whole, and the boxes are kept as `maybe`. It skips step 3.
   **Inkwell and Koharu**: a fast model looks for panels. If it is not sure, a second, slower model does. If neither is
   sure of the page, `combine.py` joins the panels that each is sure of. That page is used only if nothing
   either model saw is left unexplained and no panel lies inside another. Else the page is shown whole, and the boxes found are kept as `maybe`, for Fix panels to start from.
   If they make a tidy page, `sure` says how sure the finder is of them. They are shown as panels
   from the percentage that is set for the library and for this finder, decided when a comic is opened (`Store.pages`).
3. `leftover.py` looks for artwork outside the panels. It adds a panel that was missed, or shows
   the page whole when that is not clear.
4. `order.py` sorts the panels, from left to right or from right to left.

A damaged page, or one larger than the admin allows, is shown whole and does not stop the comic. The result is one JSON file for each
comic. Corrections are kept in separate files in `/data/corrections`, so finding the panels
again does not lose them. Panels that were imported for only some pages of a comic wait in `/data/given` until the worker
does the others. A file that is being imported is in `/data/imports`, for at most a day. The models are unloaded after a minute without work, to give the GPU
memory back.

`PANELGLIDE_DEVICE` chooses an NVIDIA GPU (CUDA), an Intel GPU (OpenVINO) or the CPU. A GPU that
cannot be used leads to the CPU, with a warning in the app.

## Finding columns

The worker looks at a magazine when no comic waits, and leaves it between two pages when one comes. It goes on from there afterwards, unless the app was started again. `columns` in the database is the
queue, by the fingerprint of a file, so copies are done once. A library's switch is `guided`; a single magazine can be asked
for as well. Nothing is done without the model, which is in no image: `layout.py` downloads it when the admin asks, and takes
only the file whose checksum it knows. For each page:

1. The model says where text, titles and pictures are, and in which order they are read.
2. `columns.py` joins these to pieces that are as wide as a column. If they cover each other, leave much of the page out or are
   too many, the page is "not sure", and is shown in page width.
3. A page with little text may be a comic. PanelGlide's own panel model then looks at it, and it is one if the
   panels fill it. Its panels have a percentage, as in comics.

The result is one JSON file for each magazine, beside those with panels. Opening it gives each page `flow`, which is
`columns` or `panels`, and `boxes`. The web app makes the steps from these for its screen (`down.ts`): a piece that is higher
than the screen is gone down. The reader then takes them for panels. As the steps depend on the screen, a place or a
bookmark is only the page. None of this is in the API for other apps, where a magazine has no panels.

## Storage

`/data` holds everything the app writes: the database, panel files, corrections, uploaded covers,
photos of authors, added languages and the page cache. The database has a version number. An upgrade first saves a copy beside it,
such as `panelglide-before-v26.db`, and then changes it step by step.

## Access and security

- **Users** sign in with a password. The session is a random token in a cookie that scripts
  cannot read and that other sites cannot send.
- **Other apps** sign in with a key, and only at the addresses in `apps.py`, `api.py`, `browse.py`, `own.py` and `manage.py`, where the cookie does
  not work. A key can read what its user sees, and change only what that user keeps, such as their place, bookmarks and collections.
  An admin key, which only opens the API, also manages the library, at the addresses in `manage.py`. It ends when its user is no longer an admin.
  The database has only hashes of it (SHA-256). KOReader sends an MD5 of what was typed, which it has built in,
  so there is a second hash, of that, which opens nothing but the place sync.
- **Admins.** The main one has the key `admin` and is always there. It can make others (`users.admin`). `accounts.runs` says whether
  someone is one of them, and every check asks that. Only the main one can make, change or remove another.
- **What a user sees** depends on their libraries, on the tags the admin gave comics, and on
  their age limit. `access.rule` turns that into one SQL condition, which every query for comics
  uses. Genres, and the tags that files have (`labels` in the code), never decide access.
- **Files are not trusted.** Pages, pictures and details have size limits. XML with a DOCTYPE
  is refused in `ComicInfo.xml` and `metadata.opf`. In an EPUB it may have one, but without
  entities or defaults, and with few attributes. Names have at most 500 letters. RAR files are read by 7-Zip in its own
  process, with a time limit.
- **Books are not trusted** either. `chapters.py` builds each chapter anew from an allowlist of
  elements and attributes: no scripts, styles, event handlers or addresses outside the book.
- **Fetching** pictures and details from the internet takes only web addresses and refuses private and
  local addresses, also after a redirect. Without being asked, the server only asks GitHub for the
  latest release, which `PANELGLIDE_UPDATE_CHECK=off` stops. Looking up authors sends their names and
  compares the titles here. An author's photo and text are shown only to users who see one of their titles.
- **The browser** gets a Content-Security-Policy that allows only the app's own files.
- **The log** (`log.py`) has a time and a level on every line of the app, and the whole traceback of an error nobody
  expected. Without them are the first password, why the app could not start, and some lines of the libraries for GPUs.
  Line ends in names are written as codes, so no file name can look like a line of its own. Wrong passwords are
  logged with the address they came from, and never with what was typed as an unknown name.
- **The activity log** (`audit.py`, the table `activity`) has who changed what, when, and with which key, for admins.
  Every address that changes something is either in `WHAT` or in `LEFT_OUT`, which a test checks. What people read is left
  out. A line is written once the change is done, and a change never fails because its line could not be written.
  Lines go after 90 days. A wrong password for an unknown name is noted without the name, which may be a password.
- **Keys** for Match are settings of the container. They are never saved in the database,
  written to the log or sent to the browser.

## Other apps

Everything in [API.md](API.md) stays as it is described there. The addresses under `/api/` without `v1` are for the web app
alone, and change with it. `openapi.json` is written from the code by `python tools/openapi.py`, and a test compares them.

KOReader names a file by an MD5 of a few samples of it. These are kept in the table `files`: for one file when it is
downloaded, and for all of them, in the background, once KOReader asks for one that is not known. A position in a book is a path of elements, such as
`/body/DocFragment[3]/body/div/p[2]`. `koreader.py` finds the paragraph for it, and the other way round. What KOReader sent is
kept as it is too, so that two of them agree to the letter.

## The web app

`web/` is TypeScript and Preact, built with Vite into `src/panelglide/static`. Addresses are
after the `#`, handled by `route.ts`. The rules live in plain modules with their own unit tests
(`library.ts`, `place.ts`, `queue.ts`, `steps.ts` and others), and the screens in `screens/`
and `reader/` use them. `reader/reader.tsx` is for comics, with `reader/stage.tsx` for one page or two and `reader/roll.tsx` for pages to scroll through, and `reader/book.tsx` for books.

A service worker (`sw.ts`) keeps the comics and books that someone downloaded for reading without a
connection. Places, reading time, bookmarks and highlights wait in a queue until the server is back.
The fonts for books are saved with it only once they are used, as few people want them all.
Browsers allow service workers only at an `https` address, or on the same computer.

### Languages

The English text is its own key: `t("Delete {{name}}", { name })`. So the code can be read, and what is not translated is English. i18next chooses the
form for a number; the rest is a few lines in `i18n.ts`. `tongues/en.json` has every text. `npm run texts` collects them from the code, and a test
fails when one is missing, or when a translation lost a value or a link. A text with a link is one sentence too, `<Say>`, which makes only the marks
that the code knows, so a translation cannot bring HTML of its own.

The server says everything in English, as other apps read it too. `tools/texts.py` finds those texts in its code, and `heard.ts` recognises them on the
way to the screen, with their values.

`main.tsx` loads the texts before the rest of the app, which may then take texts for its constants. Another language therefore loads the app again,
but never while someone reads or has something unsaved. A device keeps the texts it had last, for the start and without a connection.

Languages that the admin adds are files in `/data/languages`, over those that come with the app (`tongues.py`). `/api/me` says which there are, each with
a hash, so that a device fetches one again when it changed. The page checks a file and leaves out texts that lost a value or a link.

## Images

One `Dockerfile` makes all four images: Intel GPU or CPU, and NVIDIA, each with our panel model and without it. Base images are pinned by
digest, and Python packages by hash in `requirements/`. Packages from Ubuntu are whatever the
distribution offers at build time. The container runs as a user without root rights.

## GitHub Actions

Each action is pinned to a commit.

- **`ci.yml`** runs all tests, the browser tests in four parts, and meanwhile builds the four images and checks that they start
  (`tools/check_image.sh`).
- **`release.yml`** runs on a tag such as `v2.3.0`, which must match the version in
  `pyproject.toml`. It runs `ci.yml` with a read-only token. A separate job, which runs none of
  the project's code, then publishes exactly the images that were checked and signs where they
  were built. The last job creates the GitHub release from the changelog.
- **`fuzz.yml`** feeds damaged comics, books and details to the parsers, with ClusterFuzzLite.
- **`audit.yml`** looks for known vulnerabilities in the locked Python and web packages.
- **`scorecard.yml`** scores the repository's security practices with OpenSSF Scorecard.

## Testing

- **Ruff** looks for unused code and common mistakes in all Python files.
- **Server** (`tests/`): pytest, with comics made by the tests. Also what users without the
  rights are refused. What several files share is in `conftest.py` and `helpers.py`, and in
  `browser/conftest.py` and `browser/screen.py`.
- **Web app** (`*.test.ts` in `web/src`): Vitest, for the plain modules.
- **Both together** (`tests/browser/`): Playwright with Chromium against a real server, at the
  sizes of a computer and a phone. The next test gets the same server if a test changed nothing on it,
  and else a new one.
- **Fuzzing** (`fuzz/`): Atheris, for `archive.py`, `epub.py`, `chapters.py`, `contents.py` and the parsers in `scan.py`.

No test needs a GPU or the panel models. `tools/check_image.sh` runs our own model once, in the built image.

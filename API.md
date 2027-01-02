# API

For scripts and other apps. It reads what one user may see, and changes only what that user keeps: their progress, bookmarks, highlights, ratings and collections, which others see too if they are shared. An admin key can also [manage the library](#managing-the-library). What is described here stays: within `v1`, fields and addresses may be added, but none is taken away or changes its meaning. The addresses under `/api/` without `v1` belong to the web app and can change at any time.

[openapi.json](openapi.json) describes all of it for programs, as OpenAPI 3.1 (Swagger). Your server has it too, at `/api/v1/openapi.json`, without a key. Import it into Postman, Insomnia, Home Assistant, n8n or a code generator, or open it in the [Swagger editor](https://editor.swagger.io).

## Signing in

Make a key in **Settings, Account, Other apps**, and send it with every request:

```sh
curl -H "Authorization: Bearer $KEY" http://localhost:8080/api/v1/me
```

Basic authentication works too, with any name and the key as the password. A key sees what its user sees: libraries, tags, age limit and the right to download. It stops working when it is removed, when it ends, and when the user's password is changed. Over plain `http` others on the network can read it, so use HTTPS or a VPN away from home.

## Answers

JSON, except for pictures and files. Times are in UTC, such as `2026-12-24T18:30:00Z`. What is not known is `null`.

A list has its entries in `items`, and in `total` how many there are in all.

A problem is [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) JSON, `application/problem+json`, with `title`, `status`, a sentence in `detail`, and for a wrong value its name in `field`:

| Status | Meaning |
| --- | --- |
| 401 | The key is missing, or does not work |
| 403 | This user may not do this, such as download |
| 404 | There is none, or this user may not see it |
| 405 | The address does not know this method |
| 409 | There is already one with this name, there are too many, or it cannot be done now |
| 413 | What was sent is too large |
| 422 | A value is not right, or the file cannot be read |
| 429 | Too much is going on at once. Try again in a moment |

Check the names of what you send after the `?`. With an admin key, a name that the address does not know is 422, so that a mistake never gives the whole library in place of a few titles. With other keys it is ignored, and when all went well, answers in JSON name it in the header `PanelGlide-Ignored`. `v` can be on every address and does nothing: with a `version` or `cover_version` in it, a new picture gets an address of its own.

## A comic or book

| Field | |
| --- | --- |
| `id` | Stays the same when the file is renamed or moved |
| `kind` | `comic` or `book` |
| `magazine` | Whether it is shown in whole pages, without panels. The `kind` of a magazine is `comic` |
| `title` | |
| `series`, `number` | The number does not have to be whole |
| `authors`, `genres`, `tags` | Lists of names. The tags are those of the file or Calibre, not those the admin gave in PanelGlide |
| `publisher`, `year` | |
| `library` | The id of its library |
| `pages` | Pages of a comic, or parts of a book. 0 when the file cannot be read |
| `direction` | `ltr` or `rtl` |
| `size` | Of the file, in bytes |
| `added_at` | When it was added |
| `version` | Changes with the file, and so with its pages. Keep pages under it |
| `cover_version` | Changes with the cover |
| `stars` | This user's own rating, from 1 to 5, or `null` |
| `hidden` | Whether this user left it out of Continue reading |
| `progress` | Where this user is, or `null` when not started |
| `description` | Only when asked for one comic |

## Progress

| Field | |
| --- | --- |
| `page` | In a comic the page, in a book the part. From 0 |
| `panel` | In a comic the panel of the page, in a book the paragraph of the part. From 0 |
| `share` | How far in the whole book, from 0 to 1. `null` in a comic |
| `finished`, `finished_at` | Whether it is finished, and since when |
| `updated_at` | When this last changed |

A comic whose file is missing for now, such as when a disk is not there, is in no list, and neither are its bookmarks and highlights. All of it comes back with the file, so an app should not delete what it has of it at once.

## Addresses

### `GET /api/v1/me`

`name`, `download` and `share`: whether this user may download files and share collections. `admin` tells whether this is an admin key. `server` is the version of PanelGlide.

### `GET /api/v1/libraries`

The libraries in which this user sees something: `id`, `name`, and how many `comics` and `books`.

### `GET /api/v1/libraries/{library_id}`

One of them.

### `GET /api/v1/comics`

Comics and books, in parts. All of these are optional:

| | |
| --- | --- |
| `q` | Words that are all in the title, series or authors |
| `library` | The id of a library |
| `kind` | `comic` or `book` |
| `magazine` | `true` for magazines only, `false` for what is none |
| `sort` | `title` (the default), or `added` for the newest first |
| `limit`, `offset` | How many, from 1 to 200 (50 if left out), and how many to skip |

The `Link` header has the addresses of the `first`, `prev`, `next` and `last` part, when there are several.

### `GET /api/v1/comics/{comic_id}`

One, with its `description`.

### `GET /api/v1/comics/{comic_id}/cover`

A JPEG. `width` is how wide it should be in pixels. The nearest size from 200 to 800 is sent.

### `GET /api/v1/comics/{comic_id}/pages/{number}`

A page of a comic as a JPEG, counted from 0. `width` works as for a cover, up to 3200. This does not change the progress.

### `GET /api/v1/comics/{comic_id}/file`

The file as it is in the library. Needs the right to download.

### `GET /api/v1/comics/{comic_id}/progress`

404 when this user has not started it.

### `PUT /api/v1/comics/{comic_id}/progress`

`{"page": 4}`, with `panel` and `share` if you know them, or `{"finished": true}`. Answers with the progress. A finished comic stays finished until a page after the first is set.

An app that was offline adds `at`, the time when the reader was there, such as `2026-12-24T18:30:00Z`, and best also `sent_at`, what its clock says as it sends this: then it does not matter if that clock is wrong. With `at` it can be sent again when the answer was lost, and is counted once. It does not replace a place that is newer: the answer has the one that counts. It is 404 when it was marked as unread since.

### `DELETE /api/v1/comics/{comic_id}/progress`

Marks it as unread: forgets the place, and that it was finished. Answers 204, also when there was none.

### `PUT /api/v1/comics/{comic_id}/stars`

`{"stars": 4}`, from 1 to 5. Answers 204.

### `DELETE /api/v1/comics/{comic_id}/stars`

Takes the rating away.

### `PUT /api/v1/comics/{comic_id}/hidden`

Leaves it out of Continue reading until it is read again. Answers 204. `hidden` is only true of a comic that was started and is not finished, as others are not there anyway.

### `DELETE /api/v1/comics/{comic_id}/hidden`

Has it there again.

### `GET /api/v1/bookmarks`

This user's bookmarks, the newest first, in parts as for the comics. `comic` is the id of the only one to look in. Each has `comic`, `page`, `panel`, `note` and `created_at`.

### `PUT /api/v1/comics/{comic_id}/bookmarks/{page}/{panel}`

Marks this spot, or changes its note: `{"note": "Look at this"}`, or `{}`. Answers with the bookmark.

### `DELETE /api/v1/comics/{comic_id}/bookmarks/{page}/{panel}`

Answers 204, also when there was none.

### `GET /api/v1/highlights`

This user's highlights in books, the newest first, in parts. `comic` works as for the bookmarks.

| Field | |
| --- | --- |
| `id`, `comic` | Its own id, and that of the book |
| `page`, `panel` | The part of the book, and the paragraph in which it starts. From 0 |
| `start`, `end` | Where it is in the text of the part, in UTF-16 units, as JavaScript and Java count |
| `text`, `note` | |
| `color` | `yellow`, `green`, `blue` or `pink` |
| `created_at` | |

### `PUT /api/v1/comics/{comic_id}/highlights/{highlight_id}`

You make the id, 32 of `0` to `9` and `a` to `f`, so that it can be sent again when the answer was lost. The body has the fields above without `id`, `comic` and `created_at`. Of one that is there, only `color` and `note` change.

### `DELETE /api/v1/comics/{comic_id}/highlights/{highlight_id}`

Answers 204, also when there was none.

### `GET /api/v1/collections`

This user's collections, then those that others share, with what this user sees of them, in parts. Each has `id`, `name`, `comics` (their ids, in order), `shared`, `owner`: the name of whose it is, or `null` for this user's own, and `library`: the id of the library that all its comics are of, or `null` as long as none is decided. Only one's own can be changed. Collections that fill themselves are not among them.

### `POST /api/v1/collections`

`{"name": "Best", "library": "main"}`. `library` is optional: without it, the first comic that is put in decides. Answers 201 with the collection, 404 if there is no such library, and 409 if the name is taken.

### `GET /api/v1/collections/{collection_id}`

One of them.

### `PATCH /api/v1/collections/{collection_id}`

`name`, `shared` and `order`, all optional. `order` has the ids of its comics as they should follow. Those that are not in it go last, and none is added or taken out. Sharing needs the right to.

### `DELETE /api/v1/collections/{collection_id}`

The comics stay.

### `PUT /api/v1/collections/{collection_id}/comics/{comic_id}`

Puts a comic in it, as the last. Answers 204, or 409 if the collection is for comics of another library.

### `DELETE /api/v1/collections/{collection_id}/comics/{comic_id}`

Takes it out.

### `POST /api/v1/comics/{comic_id}/reading`

Adds time that was spent reading, for the statistics: `seconds` (up to 600) and `pages`. With an `id` that you make, as for a highlight, it is counted once even when it is sent again. `day`, such as `2026-12-24`, is for what was read offline, up to 400 days ago. Answers 204. The progress is on its own.

### `GET /api/v1/statistics`

What this user has read, in all libraries: `finished`, `finished_this_year`, `run` and `longest_run` (days in a row), and `days`, those of the last 365 that were read on, with `day`, `seconds` and `pages`.

### `GET /api/v1/statistics/{year}`

`finished`, `seconds`, `pages`, `days` (how many), `longest_run`, `months` (the seconds of each, from January), and `years`: those that have something.

### `GET /api/v1/history`

What was read on each day, the last first, 30 days at a time. Each has the `day` and its `titles`, with `comic`, `title`, `seconds`, `pages`, `finished` (on this day) and `deleted` (not in the library any more). Give `next` as `before` for the days before these. It is `null` when there are none.

## Showing a library

What an app of its own needs beside the lists, such as one for a phone.

### `POST /api/v1/sign-in`

Gets a key for the app, so that nobody has to make one by hand: `{"name": "Ann", "password": "…", "app": "Comics on my phone"}`. It needs no key itself. Answers 201 with the `key`. Keep that, and never the password. It is a user key, also for an admin, and is under Settings, Account, Other apps, by the name in `app`, where it can be removed. It ends when the password changes.

401 is a wrong name or password, 429 too many attempts, 403 a user who has to choose a password in the web app first, and 409 one with too many keys.

### `DELETE /api/v1/me/key`

Signs out: ends the key that it is sent with. Answers 204.

### `GET /api/v1/home`

The shelves of Home, in all libraries or in one `library`. Each has an `id` and its `items`, which are comics as in the list. The ids are `continue_reading`, `continue_series`, `new_in_series`, `recently_added`, `discover` and `read_again`. Leave out one that you do not know: there can be more later.

### `GET /api/v1/series`

Series, in parts: `library`, `key`, `name`, `comics` (how many) and `cover_of`, the id of the title whose cover it can have. `library` narrows it down. For its volumes in order, ask `GET /api/v1/comics` with `library` and `series`, which is the key.

### `GET /api/v1/authors`

Authors, in parts: `name`, `comics` and `photo`, which changes with the photo and is `null` without one. For their titles, ask `GET /api/v1/comics` with `author`.

### `GET /api/v1/author`

`name` in the address. The same, with `text`, `years`, `source`, `link`, and `credit`: show it with the photo, as its license asks.

### `GET /api/v1/author/photo`

`name` in the address. A JPEG, which may be kept for a month: add `&v=` and the `photo` of the author, so that a new one gets an address of its own.

### `GET /api/v1/comics/{comic_id}/panels`

`version`, `direction`, and `items`, one for each page: `number`, `width`, `height`, `mode` (`panels`, or `full` for a page that is shown whole), `panels` in reading order, each with `x`, `y`, `w` and `h` as fractions of the page, and `corrected`. 422 for a book or a magazine, which have none. 409 while they have not been found; asking puts the comic first in line, if the panel finder is on.

### `GET /api/v1/comics/{comic_id}/contents`

The table of contents of a book: `items` with `title`, `part`, `anchor` and `depth`, and `sizes`, how long each part is. It leads to the element of the part whose id is `b-` and the `anchor`.

### `GET /api/v1/comics/{comic_id}/parts/{number}`

The text of one part, in `html`, with its `version`. Also for users who may not download. It has no scripts and no styles. Each paragraph has its number in `data-p`, which is the `panel` of a place, a bookmark or a highlight. A link in the book has `data-chapter`, the part it leads to, and `data-to`, the anchor there. Classes tell how it looks: `b-i` italic, `b-b` bold, `b-c` centered, `b-r` to the right, `b-caps` small capitals, `b-u` underlined and `b-up` raised. New ones can come.

### `GET /api/v1/comics/{comic_id}/pictures`

A picture in a book. Its address is in the text, and needs the key like any other.

### `GET /api/v1/changes`

What is different since the last time, so that an app can keep its own list. The first time, leave out `since`: `changed` then has the ids of all titles. Load them with `/comics?id=…&id=…`, up to 200 at once, and then keep `next`.

Later, ask `/changes?since=` with the `next` you kept. `changed` has the ids of titles that are new or in which anything of the list is different, also the user's own place, rating and `hidden`, and also when their panels were found again. Load those in the same way. `deleted` has the ids of titles that are gone, or that the user may not see any more. Then keep the new `next`, once all is saved.

A `next` works for the key that got it. The one that you send stays, so ask again with it when an answer was lost. 410 means that it is too old: begin again. Corrected panels are not in it, so ask for the panels again when a comic is opened.

### The QR code of a key

When a key is made in the web app, it can be shown as a QR code. It holds `panelglide:connect?url=https%3A%2F%2Fcomics.example.org&key=abcd-…`: the address of the server, and the key, both percent-encoded.

## Managing the library

These addresses need an **admin key**: one that an admin makes, with "Manage the library" as what it may do. With any other key they are 403. An admin key is for a script or an AI agent that looks after the library, so give it only to what you trust. It works only for this API, not for OPDS or KOReader, ends after 90 days unless you choose otherwise, and stops when its owner is no longer an admin.

What stays with you, in the web app: emptying the trash, removing a library, admins, passwords, keys, and deleting users. The files of comics are never changed. Titles go to the trash only after a preview, and can be put back for 30 days.

### `GET /api/v1/state`

`scanning`, `working_on` (the id of the comic whose panels are looked for), `pages_per_minute`, `problem` (why no panels are looked for), `finder` (the panel finder in use: `own` is PanelGlide's own model, `pair` is Inkwell and Koharu), `least_sureness` and `most_sureness` (what `sureness` can be with it), and `libraries`, each with `id`, `name`, `folder`, `find_panels`, `sureness`, `scanning`, `error` (of the last scan), `comics`, `books`, `panels` (how many comics are `waiting`, `working`, `done` and `failed`), `missing` and `unreadable`.

### `POST /api/v1/scan`

Scans all libraries, in the background. Answers 202.

### `GET /api/v1/folders`

The folders that could be a library, each with its `name`. `writable` tells whether the app can make a new one.

### `POST /api/v1/libraries`

`{"name": "Manga", "folder": "manga"}`, with `"new": true` to make the folder. Scans it. Answers 201 with its state.

### `PATCH /api/v1/libraries/{library_id}`

`name`, `find_panels`: whether the panels of its comics are looked for, and `sureness`: how sure the panel finder must be of a page to split it into panels, in percent. Pages of which it is less sure are shown whole. It counts at once, without a scan, for the panel finder in use. Only what is sent changes. Answers with the state of the library.

### `POST /api/v1/libraries/{library_id}/scan`

Scans one library. `panels=false` in the address leaves the panels of what it finds for later. Answers 202.

### `POST /api/v1/uploads`

`{"library": "main", "name": "Saga 1.cbz", "size": 12345}`. With `title`, and maybe `series`, `number` and `authors`, the file gets a folder of its own. Answers 201 with the `id` of the upload, and in `piece` the most bytes that can be sent at once.

### `PUT /api/v1/uploads/{upload_id}`

The bytes of the next piece. `at` in the address is where in the file it begins. Answers with `received`: where the next one begins. After a lost answer, send the same piece again and go on from there.

### `POST /api/v1/uploads/{upload_id}/finish`

Checks the file and puts it in the library. Answers with the `id` of the title, its file's `name`, and `known`: true when the same file was there already, so that nothing was added.

### `DELETE /api/v1/uploads/{upload_id}`

Throws away what was sent.

### `GET /api/v1/comics/{comic_id}/details`

All that can be corrected, and `corrected` (the fields that someone changed), `path`, `version`, `pages`, `cover` (`found`, `page` or `own`), `age`, `age_set`, `access_tags`, `panels` (`waiting`, `working`, `done`, `failed`, or `null` for a book or a magazine), `error`, and `match`: the `provider`, its `name`, the `id` and when (`at`) the details were looked up the last time, or `null` if that is not known.

### `PATCH /api/v1/comics/{comic_id}/details`

`title`, `series`, `number`, `authors`, `genres`, `tags`, `publisher`, `year`, `language`, `isbn`, `description`, `characters`, `teams`, `arcs`, and `roles`, such as `[{"name": "Fiona Staples", "role": "Penciller"}]`, for names that are among the `authors`. Only what is sent changes. `reset` has the names of fields to have again as the file says. `cover_page` with `version` makes a page the cover. `match`, such as `{"provider": "google", "id": "…"}`, remembers which match the details are from. Answers with all details.

### `PUT /api/v1/comics/{comic_id}/cover`

A JPEG, PNG or WebP of up to 20 MB, as the body. Answers 204.

### `POST /api/v1/comics/{comic_id}/cover`

`{"url": "https://…"}`: a picture from the internet, such as the `cover` of a match.

### `DELETE /api/v1/comics/{comic_id}/cover`

The cover that was found, again.

### `GET /api/v1/providers`

Where details can be looked up: `id`, `name`, `ready`, and `needs`, the settings that are missing. An admin turns them on in Settings, Match.

### `GET /api/v1/matches`

Looks details up. `provider`, and `q` (the title), `series`, `number` or `isbn`. Finds at most 10, and saves nothing: send what is right to the details, with the `provider` and `id` as `match`. When `full` is false, the next address knows more. 429 asks to wait.

### `GET /api/v1/matches/{provider}/{match_id}`

All about one of them.

### `PUT /api/v1/comics/{comic_id}/kind`

`{"kind": "comic"}` or `{"kind": "book"}`: what an EPUB is, when it was taken for the other. It keeps its `id`, and what was said stays after later scans. A comic waits for its panels then, and a book opens as text. Places, bookmarks and highlights in it are lost, of all users, as they count something else. Answers 204, and 409 for a file that cannot be that, or cannot be read.

A CBZ or CBR can be a magazine: `{"kind": "magazine"}`, and `{"kind": "comic"}` for a comic again. Its panels are not looked for, and those that were found are kept for when it is a comic again. Nothing that was read is lost.

### `PUT /api/v1/comics/{comic_id}/age`

`{"age": 13}`: 0, 10, 13, 17 or 18. Users with an age limit see what is within it.

### `DELETE /api/v1/comics/{comic_id}/age`

What the file says, again.

### `GET /api/v1/access-tags`

The admins' own tags, which decide who sees a title: `id`, `name`, `comics` (how many), and `users`, whose access it decides.

### `POST /api/v1/access-tags`

`{"name": "Kids"}`. Answers 201 with it.

### `PATCH /api/v1/access-tags/{tag_id}`

Another `name`.

### `PUT /api/v1/access-tags/{tag_id}/comics/{comic_id}`

Puts it on a title. Answers 204.

### `DELETE /api/v1/access-tags/{tag_id}/comics/{comic_id}`

Takes it off.

### `GET /api/v1/genres`

The genres and tags of the files, and in `changed` those that were changed, each with `name` and `now`.

### `POST /api/v1/genres/rename`

`{"name": "Sci-Fi", "now": "Science Fiction"}`, in all titles and in later ones. An empty `now` leaves it out everywhere.

### `POST /api/v1/genres/undo`

`{"name": "Sci-Fi"}`: as the files say, after the scan that this starts.

### `GET /api/v1/names/{kind}`

All `authors`, `series` or `publishers`, in parts: `name`, `library` (of a series) and `comics`. `changed` has those that were changed.

### `POST /api/v1/names/{kind}/rename`

`{"name": "Alan  Moor", "now": "Alan Moore"}`, for a series with its `library`.

### `POST /api/v1/names/{kind}/undo`

`{"name": "Alan  Moor"}`, for a series with its `library`. This starts a scan.

### `PUT /api/v1/comics/{comic_id}/panels/{page}`

Corrects one page: `{"version": "…", "mode": "panels", "panels": [{"x": 0, "y": 0, "w": 1, "h": 0.5}]}`, or `"mode": "full"` without panels. The `version` is that of the comic, so that a correction never lands on a page of another file.

### `DELETE /api/v1/comics/{comic_id}/panels/{page}`

As they were found, again. `version` goes in the address.

### `POST /api/v1/comics/{comic_id}/panels/find`

Finds them again, before those of other comics. Answers 202.

### `GET /api/v1/comics/{comic_id}/panels/export`

The panels as a file for another PanelGlide. [PANELS.md](PANELS.md) describes it. 409 while there are none.

### `GET /api/v1/libraries/{library_id}/panels/export`

A ZIP with such a file for each comic in the library that has panels.

### `POST /api/v1/panels/imports`

Send one of these files, JSON or ZIP, as the body. Answers 201 with the `id` of the import and `entries`, one for each comic in the file: `entry` (its number), `title`, `series`, `number`, `state` and `comics`, those in your library that it is for. No panels are saved yet. `state` is

- `ready`: the pages are the same,
- `same`: nothing would change,
- `unsure`: a comic with this name, but other pages. Only imported if you confirm it,
- `missing`: not in your library,
- `double`: another entry in the file is used for the same comic, as it has more of its pages or corrections,
- `broken`: cannot be used.

Each of the `comics` has `id`, `title`, `pages` (how many get panels), `of` (how many it has), `changes`, `corrected`, `kept` (pages that keep their correction, which is not the one in the file), `direction` (`ltr` or `rtl` if the file has another reading direction than your comic, else `null`) and `chosen` (if there is a `direction`: whether the one it has with you is not what its own files say, as when somebody chose it, or they cannot be read now). A comic can be `same` and still have a `direction`. With `?comic=` it is only for that one, whatever the file calls it. 413 if it is larger than 100 MB.

### `POST /api/v1/panels/imports/{import_id}`

Imports it: `{"confirmed": [{"entry": 3, "comic": "…"}]}`, or `{}` for only those that are `ready`. If you sent `?comic=`, say it here again: `{"comic": "…"}`. Comics keep their reading direction, unless you list their ids: `{"directions": ["…"]}`. Answers with `comics`, how many changed. The file is gone then. One that is never imported goes after a day.

### `DELETE /api/v1/panels/imports/{import_id}`

Throws the file away.

### `PUT /api/v1/comics/{comic_id}/direction`

`{"direction": "rtl"}` or `ltr`.

### `GET /api/v1/checkup`

What needs a look, in all libraries or in one `library`: `duplicates` (groups of the same title, each copy with `id`, `title`, `library`, `path`, `size` and `pages`), `missing` (files that are gone), `unreadable` (broken files), `failed` (no panels could be found) and `spellings` (names that differ only in capitals, accents, spaces or punctuation).

### `POST /api/v1/checkup/keep`

`{"comics": ["…", "…"]}`: these copies are meant to be there, and are not listed again.

### `POST /api/v1/checkup/apart`

`{"kind": "series", "library": "main", "names": ["Night World", "Nightworld"]}`: these names are meant to differ, and are not listed again in `spellings` until there is another one like them. `kind` is `authors`, `series` or `publishers`, and only a series has a `library`. Answers 204.

### `GET /api/v1/incomplete`

Titles that lack details, in parts, each with what it `lacks`: `author`, `publisher`, `year`, `genre`, `description`, `cover`, `series` or `number`. `lacks` and `library` in the address narrow it down.

### `GET /api/v1/unreadable`

Files that are in no list, in parts: `library`, `path`, `size` and `reason`.

### `POST /api/v1/missing/clear`

`{"comics": ["…"]}`: takes titles off the lists whose file is gone. Never a file. `cleared` is how many.

### `POST /api/v1/trash/preview`

`{"comics": ["…"], "files": [{"library": "main", "path": "Broken.epub"}]}`, either or both, up to 100 of each. Changes nothing. Answers with all `files` that would go with each title, the `problem` of those that cannot, and `confirm`.

### `POST /api/v1/trash`

The same, with the `confirm` of its preview. It is 409 when other files would go by now: look at a new preview then. Answers with what was `moved`, each with its `key`, and what was `refused`.

### `GET /api/v1/trash`

What is in it, with `key`, `title`, `files`, `deleted_at` and `days_left` until it is deleted for good.

### `POST /api/v1/trash/restore`

`{"keys": ["…"]}`: puts titles back where they were.

### `GET /api/v1/users`

All users: `id`, `name`, `admin`, how many `comics` they see, and the fields below.

### `GET /api/v1/users/{user_id}`

One of them.

### `POST /api/v1/users`

Adds one, with a `name` without spaces, a `password` that they have to change when they sign in, and any of these:

| Field | |
| --- | --- |
| `fix_panels`, `edit_details`, `upload`, `download`, `share`, `see_progress` | What they may do. All false if left out |
| `all_libraries`, `libraries` | Whether they have all libraries, or the ids of theirs |
| `tag_access`, `access_tags` | `all` titles, `only` those with one of these tags (if left out), or all `except` those |
| `age_limit`, `unrated` | 0, 10, 13, 17 or `null` for none, and whether they see what has no age |
| `disabled` | Cannot sign in |

### `PATCH /api/v1/users/{user_id}`

Changes these fields, but not the name or the password. Only what is sent changes. Admins can only be changed in the web app.

## Other ways in

- **OPDS** at `/opds`: a catalog for e-readers and comic apps, with page streaming. See the [README](README.md#other-apps).
- **KOReader's progress sync** at `/koreader`.

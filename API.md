# API

For scripts and other apps. It reads what one user may see, and changes only what that user keeps: their progress, bookmarks, highlights, ratings and collections, which others see too if they are shared. What is described here stays: within `v1`, fields and addresses may be added, but none is taken away or changes its meaning. The addresses under `/api/` without `v1` belong to the web app and can change at any time.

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
| 409 | There is already one with this name, or there are too many |
| 422 | A value is not right, or the file cannot be read |

## A comic or book

| Field | |
| --- | --- |
| `id` | Stays the same when the file is renamed or moved |
| `kind` | `comic` or `book` |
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

`name`, `download` and `share`: whether this user may download files and share collections. `server` is the version of PanelGlide.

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

This user's collections, then those that others share, with what this user sees of them, in parts. Each has `id`, `name`, `comics` (their ids, in order), `shared`, and `owner`: the name of whose it is, or `null` for this user's own. Only one's own can be changed.

### `POST /api/v1/collections`

`{"name": "Best"}`. Answers 201 with the collection.

### `GET /api/v1/collections/{collection_id}`

One of them.

### `PATCH /api/v1/collections/{collection_id}`

`name`, `shared` and `order`, all optional. `order` has the ids of its comics as they should follow. Those that are not in it go last, and none is added or taken out. Sharing needs the right to.

### `DELETE /api/v1/collections/{collection_id}`

The comics stay.

### `PUT /api/v1/collections/{collection_id}/comics/{comic_id}`

Puts a comic in it, as the last. Answers 204.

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

## Other ways in

- **OPDS** at `/opds`: a catalog for e-readers and comic apps, with page streaming. See the [README](README.md#other-apps).
- **KOReader's progress sync** at `/koreader`.

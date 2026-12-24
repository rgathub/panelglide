# API

For scripts and other apps. It reads what one user may see, and changes only that user's own reading. What is described here stays: within `v1`, fields and addresses may be added, but none is taken away or changes its meaning. The addresses under `/api/` without `v1` belong to the web app and can change at any time.

## Signing in

Make a key in **Settings, Account, Other apps**, and send it with every request:

```sh
curl -H "Authorization: Bearer $KEY" http://localhost:8080/api/v1/me
```

Basic authentication works too, with any name and the key as the password. A key sees what its user sees: libraries, tags, age limit and the right to download. It stops working when it is removed, when it ends, and when the user's password is changed. Over plain `http` others on the network can read it, so use HTTPS or a VPN away from home.

## Answers

JSON, except for pictures and files. Times are seconds since 1970, in UTC. A problem has a status of 400 or more and `{"detail": "a sentence"}`:

| Status | Meaning |
| --- | --- |
| 401 | The key is missing, or does not work |
| 403 | This user may not download |
| 404 | There is no such comic, or this user may not see it |
| 422 | A value is not right, or the file cannot be read |

## A comic or book

| Field | |
| --- | --- |
| `id` | Stays the same when the file is renamed or moved |
| `kind` | `comic` or `book` |
| `title` | |
| `series`, `number` | The series, or an empty text. The number can be missing (`null`), and does not have to be whole |
| `authors`, `genres` | Lists of names |
| `publisher`, `year` | An empty text, or `null`, when not known |
| `library` | The id of its library |
| `pages` | Pages of a comic, or parts of a book. 0 when the file cannot be read |
| `added` | When it was added |
| `direction` | `ltr` or `rtl` |
| `size` | Of the file, in bytes |
| `place` | `null`, or `page`, `panel`, `share` and `updated`, see below |
| `finished` | When it was finished, or `null` |
| `description` | Only when asked for one comic |

A **place** in a comic is a `page` and a `panel` on it, both counted from 0, and `share` is `null`. In a book, `page` is the part, `panel` the paragraph in it, and `share` how far that is in the whole book, from 0 to 1.

## Addresses

### `GET /api/v1/me`

`name`, and `download`: whether this user may download files.

### `GET /api/v1/libraries`

A list of `id`, `name`, and how many `comics` and `books` this user sees in each.

### `GET /api/v1/comics`

`{"total": 1234, "comics": [...]}`. All of these are optional:

| | |
| --- | --- |
| `q` | Words that are all in the title, series or authors |
| `library` | The id of a library |
| `kind` | `comic` or `book` |
| `sort` | `title` (the default), or `added` for the newest first |
| `limit`, `offset` | How many, from 1 to 200 (50 if left out), and how many to skip |

### `GET /api/v1/comics/{comic_id}`

One, with its `description`.

### `GET /api/v1/comics/{comic_id}/cover`

A JPEG. `width` is how wide it should be in pixels; the nearest size from 200 to 800 is sent.

### `GET /api/v1/comics/{comic_id}/pages/{number}`

A page of a comic as a JPEG, counted from 0. `width` works as for a cover, up to 3200. This does not move the place.

### `GET /api/v1/comics/{comic_id}/file`

The file as it is in the library. Needs the right to download.

### `PUT /api/v1/comics/{comic_id}/place`

`{"page": 4, "panel": 0}`, and `share` for a book, which is worked out if left out. Answers 204.

### `PUT /api/v1/comics/{comic_id}/finished`

`{"finished": true}`, or `false` to mark it as unread, which also forgets the place. Answers 204.

## Other ways in

- **OPDS** at `/opds`: a catalog for e-readers and comic apps, with page streaming. See the [README](README.md).
- **KOReader's progress sync** at `/koreader`.

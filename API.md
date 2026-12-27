# API

For scripts and other apps. It reads what one user may see, and changes only that user's own reading. What is described here stays: within `v1`, fields and addresses may be added, but none is taken away or changes its meaning. The addresses under `/api/` without `v1` belong to the web app and can change at any time.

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
| 403 | This user may not download |
| 404 | There is none, or this user may not see it |
| 405 | The address does not know this method |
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

## Addresses

### `GET /api/v1/me`

`name`, and `download`: whether this user may download files.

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

### `DELETE /api/v1/comics/{comic_id}/progress`

Marks it as unread: forgets the place, and that it was finished. Answers 204, also when there was none.

## Other ways in

- **OPDS** at `/opds`: a catalog for e-readers and comic apps, with page streaming. See the [README](README.md#other-apps).
- **KOReader's progress sync** at `/koreader`.

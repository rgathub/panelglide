# Files with panels

PanelGlide can save where the panels of a comic are, as a file that another PanelGlide can import. Other programs can read and write these files too. This page describes them.

- **One comic**: a JSON file in UTF-8.
- **A library**: a ZIP with one such JSON file for each comic. The names of the files in it mean nothing.

A file has no pictures, no paths, and nothing about users or what they read. It has the title, authors and series of the comic, which PanelGlide can have taken from the names of its file and folders.

## The file of a comic

```json
{
  "format": "panelglide-panels",
  "version": 1,
  "comic": {"title": "Good, Vol. 1", "authors": ["An Author"], "series": "Good", "number": 1, "language": "en"},
  "hashes": {"file": "0f6b96eb…", "pages": "5d41402a…"},
  "direction": "rtl",
  "finder": "own-1",
  "pages": [
    {"checksum": "1a2b3c4d-182734", "width": 1280, "height": 1807, "mode": "panels", "corrected": true,
     "panels": [{"x": 0.5, "y": 0, "w": 0.5, "h": 1}, {"x": 0, "y": 0, "w": 0.5, "h": 1}]},
    {"checksum": "5e6f7a8b-90211", "width": 1280, "height": 1807, "mode": "full", "panels": []}
  ]
}
```

| Field | |
| --- | --- |
| `format`, `version` | Always `panelglide-panels`, and `1` for what is described here |
| `comic` | `title`, `authors`, `series`, `number` in the series, and `language` as a code such as `en`. All can be left out. `number` and `language` can be `null` |
| `hashes.file` | SHA-256 of the size of the file in bytes, as decimal digits, followed by its first 65,536 bytes and its last 65,536 bytes. Of a file that is smaller, each of these is the whole file |
| `hashes.pages` | SHA-256 of the checksums of all pages, in order, with a line feed between them. `null` if a page has no checksum |
| `direction` | `ltr` or `rtl`: the direction in which the panels are sorted |
| `finder` | What found the panels: `own-1` is PanelGlide's own model, `pair-1` is Inkwell and Koharu. Another program can write its own name |
| `pages` | All pages, in the order they are read, at most 10,000 |

Each page has:

| Field | |
| --- | --- |
| `checksum` | The CRC-32 of the picture's file, as 8 small hexadecimal digits, then `-` and its size in bytes. ZIP and most RAR archives have both in their list of files, so nothing needs to be unpacked. `null` if it is not known |
| `width`, `height` | Of the picture, in pixels. `0` for a page that could not be read, which is then left out of an import |
| `mode` | `panels`, or `full` for a page that is shown whole |
| `panels` | The panels in reading order, at most 500. `x` and `y` are the top left corner, `w` and `h` the size, all as fractions of the page. Empty for a whole page |
| `corrected` | `true` if a person said so, and not the panel finder. Can be left out |
| `unsure` | `true` if the page is whole because the finder was not sure. Can be left out |
| `maybe`, `sure` | The panels that the finder saw on such a page, and how sure it was, from 0 to 1. A library can be set to show them. Can be left out |

A program that reads these files should ignore fields that it does not know. Fields can be added without a new `version`. A higher `version` means that older programs cannot read it.

## How a comic is recognized

PanelGlide compares the checksums of the pages, which stay the same when a file is renamed, packed again, or gets details written into it.

1. If at least half of the pages of a comic are in the file, it is that comic. The panels go to the pages with the same checksum. The panel finder does the others; in a library where it is off, they are shown whole. If several files in a ZIP are for the same comic, the one with the most of its pages is used, then the one with the most corrections.
2. If not, a comic with the same title, authors, series and number is suggested, but only if it has as many pages, of the same shape. It can be another edition, so an admin has to confirm it.
3. Else the comic is not in the library.

An import never replaces a page that was corrected on the PanelGlide that imports it. Panels are sorted for the direction that the comic has there. If the file has another one, the preview says so, and the admin decides whether the comic takes it over.

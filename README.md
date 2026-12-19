# PanelGlide

A self-hosted comic reader that moves panel to panel. A background worker finds the panels in each CBZ or CBR and saves them as JSON. The comics themselves are never changed.

- Home with shelves: continue reading at the panel where you stopped, the next volume of a series, recently added
- Library with search, filters, sorting, series and authors
- Your own collections, in your own order
- Stats: reading time, days in a row, and what the library holds
- Panel view with zoom, full-page view, left-to-right and right-to-left reading, on a computer or a phone
- Titles, series, authors and covers from Calibre's `metadata.opf` and `cover.jpg`, when they are there

Panel finding is not perfect. Pages where the panels are unsure are shown whole, and you can correct any page in the reader.

## Reading

| | |
|---|---|
| Next or previous panel | Tap or click the sides of the screen, arrow keys, Space, Page Down and Page Up |
| Show or hide the controls | Tap the middle, or press M |
| Zoom | Pinch or mouse wheel, then drag; the next step ends it |
| Close | Escape |

## Fixing panels

Open the page in the reader, show the controls and press Fix panels. The comic must be processed first.

- Drag on the page to draw a panel. Drag a panel to move it, or its handles to resize it.
- Renumber: tap the panels in reading order.
- Show page whole: removes all panels of this page.
- Use the panels found: drops your correction.
- With a keyboard: Tab to a panel, arrow keys to move it, Shift and arrow keys to resize it, Delete to remove it, Ctrl+Z to undo.

Corrections are kept apart from the panels found, in `/data/corrections`, so finding the panels again does not lose them. If the page itself changes in the file, its correction is no longer used.

## Images

| Image (64-bit Intel or AMD) | For |
|---|---|
| `ghcr.io/rgathub/panelglide:cuda` | NVIDIA GPU |
| `ghcr.io/rgathub/panelglide:latest` | Intel GPU or CPU |

These follow the main branch. A release such as `v1.2.0` also has `1.2.0`, `1.2` and, for NVIDIA, `1.2.0-cuda` and `1.2-cuda`.

To build them yourself:

```sh
docker build --build-arg GPU=nvidia -t panelglide:cuda .
docker build -t panelglide .
```

## Run

```sh
docker run -d --name panelglide --gpus all -p 8080:8080 \
  -e PANELGLIDE_PASSWORD_FILE=/run/secrets/password -v /path/to/password:/run/secrets/password:ro \
  -v /path/to/comics:/comics:ro -v panelglide-data:/data -v /path/to/models:/data/models:ro \
  ghcr.io/rgathub/panelglide:cuda
```

- Unraid: add `--runtime=nvidia`. If `/data` is a host folder, it must be writable by the container user; set one with `--user 99:100`.
- Intel GPU: use the `latest` image, and replace `--gpus all` with `--device /dev/dri/renderD128 --group-add <its group id>`.
- A new install starts paused. Open the page, sign in and press Start.
- `/data` must be on a local disk, because it holds a SQLite database.

### Panel models

Finding panels needs two models, which you download yourself into the models folder under these names. Without them you can still read full pages.

| Save as | Download | License |
|---|---|---|
| `inkwell.onnx` | `best.onnx` from [cedarrapidsboy/inkwell-panel-models](https://huggingface.co/cedarrapidsboy/inkwell-panel-models) | AGPL-3.0 |
| `koharu.onnx` | `rfdetr-seg-2xlarge.onnx` from [DevilishDaoSaint/koharu-layout-rfdetr](https://huggingface.co/DevilishDaoSaint/koharu-layout-rfdetr) | Non-commercial use only |

They are not part of the image, so do not publish an image that contains them.

| Setting | Default | Meaning |
|---|---|---|
| `PANELGLIDE_PASSWORD` or `PANELGLIDE_PASSWORD_FILE` | none, required | Login password |
| `PANELGLIDE_DEVICE` | `auto` | `auto`, `nvidia`, `intel` or `cpu` |
| `PANELGLIDE_THREADS` | `4` | CPU threads for detection |
| `PANELGLIDE_CACHE_GB` | `5` | Limit for resized pages in `/data/cache` |
| `TZ` | UTC | Time zone, such as `Europe/Paris`. Decides which day reading time is counted on |

An upgrade that changes the database first saves a copy in `/data`, such as `panelglide-before-v3.db`.

The app speaks plain HTTP. To reach it from outside your home network, put it behind a VPN or a reverse proxy with HTTPS.

## Reading direction

Comics with a "Manga" subject in Calibre start as right-to-left, the rest as left-to-right. The tag is often wrong, so check a new manga series. Change it for one comic on its page or in the reader, or for a whole series on the series page. This re-sorts the saved panels without finding them again.

## Develop

The server is Python (`src/panelglide`), the web app is TypeScript and Preact (`web`).

```sh
pip install -e ".[dev]"
cd web && npm ci && npm run build && cd ..    # the server serves the result
PANELGLIDE_PASSWORD=choose-one PANELGLIDE_LIBRARY=/path/to/comics PANELGLIDE_DATA=/path/to/data PYTHONPATH=src python -m panelglide
npm run dev                                   # or, in web/: live reload, with the server on port 8080
```

## Test

```sh
python -m pytest                     # server
npm test                             # web app, in web/
playwright install chromium && python -m pytest -m browser   # both, in a real browser
python tools/smoke.py http://127.0.0.1:8080 /path/to/password "Some Title"   # against a running container
sh tools/check_image.sh panelglide:cuda CUDAExecutionProvider                # does a built image start?
```

GitHub Actions runs the tests on every change, then builds, checks and publishes the images from main and from tags such as `v1.2.0`.

## License

MIT, see [LICENSE](LICENSE). It covers the code in this repository, not the [panel models](#panel-models), which have their own licenses.

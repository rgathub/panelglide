# PanelGlide

A self-hosted comic reader that moves panel to panel. A background worker finds the panels in each CBZ or CBR and saves them as JSON. The comics themselves are never changed.

So far: library scan, panel worker, API, login and a status page. The reader itself comes next.

## Build

```sh
docker build --build-arg GPU=nvidia -t panelglide:cuda .   # NVIDIA
docker build -t panelglide .                               # Intel GPU or CPU
```

## Run

```sh
docker run -d --name panelglide --gpus all -p 8080:8080 \
  -e PANELGLIDE_PASSWORD_FILE=/run/secrets/password -v /path/to/password:/run/secrets/password:ro \
  -v /path/to/comics:/comics:ro -v panelglide-data:/data -v /path/to/models:/data/models:ro \
  panelglide:cuda
```

- Unraid: add `--runtime=nvidia`. If `/data` is a host folder, it must be writable by the container user; set one with `--user 99:100`.
- Intel GPU: use `panelglide`, and replace `--gpus all` with `--device /dev/dri/renderD128 --group-add <its group id>`.
- A new install starts paused. Open the page, sign in and press Start.
- `/data` must be on a local disk, because it holds a SQLite database.

The models folder needs `inkwell.onnx` and `koharu.onnx`. They are not part of the image: the first is AGPL-3.0, the second is for non-commercial use, so do not publish an image that contains them.

| Setting | Default | Meaning |
|---|---|---|
| `PANELGLIDE_PASSWORD` or `PANELGLIDE_PASSWORD_FILE` | none, required | Login password |
| `PANELGLIDE_DEVICE` | `auto` | `auto`, `nvidia`, `intel` or `cpu` |
| `PANELGLIDE_THREADS` | `4` | CPU threads for detection |
| `PANELGLIDE_CACHE_GB` | `5` | Limit for resized pages in `/data/cache` |

## Reading direction

Comics with a "Manga" subject in Calibre start as right-to-left, the rest as left-to-right. The tag is often wrong, so check a new manga series. Changing the direction re-sorts the saved panels without finding them again:

`PUT /api/comics/<id>/direction` with `{"direction": "rtl"}` or `{"direction": "ltr"}`

## Test

```sh
python -m pytest
python tools/smoke.py http://127.0.0.1:8080 run/password "Some Title"   # against a running container
```

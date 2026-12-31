#!/bin/sh
# check_image.sh IMAGE PROVIDER [MODEL]: does a built image start, and is everything in it? MODEL is own, or none for a slim image. Needs no GPU.
# It runs locked down as the README and the compose files have it
set -eu
image=$1 provider=$2 model=${3:-own}
name=panelglide-check-$$
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT

docker run -d --name "$name" --read-only --tmpfs /tmp:size=256m --cap-drop ALL --security-opt no-new-privileges --tmpfs /comics/uploads:uid=1000 -e PANELGLIDE_PASSWORD="check-$$" "$image" >/dev/null
for _ in $(seq 60); do
  if docker exec "$name" python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/health', timeout=5)" 2>/dev/null; then ready=1; break; fi
  sleep 1
done
[ "${ready:-}" ] || { docker logs "$name"; echo "the app did not start"; exit 1; }

docker exec -i "$name" python - "$provider" "check-$$" "$model" <<'PY'
import hashlib
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import onnxruntime

page = urllib.request.urlopen("http://127.0.0.1:8080/").read().decode()
assert "<script" in page, "the web app is missing"
try:
    urllib.request.urlopen("http://127.0.0.1:8080/api/comics")
    sys.exit("the library is open without a login")
except urllib.error.HTTPError as e:
    assert e.code == 401, e.code
assert sys.argv[1] in onnxruntime.get_available_providers(), onnxruntime.get_available_providers()
if sys.argv[1] == "OpenVINOExecutionProvider":      # which also needs its own libraries. The model comes with ONNX Runtime
    model = str(Path(onnxruntime.__file__).parent / "datasets" / "sigmoid.onnx")
    used = onnxruntime.InferenceSession(model, providers=[(sys.argv[1], {"device_type": "CPU"})]).get_providers()
    assert used[0] == sys.argv[1], used
if sys.argv[1] == "CUDAExecutionProvider":      # without a GPU here: at least all it needs is there, but for the driver's own library
    home = Path(onnxruntime.__file__).parents[1]
    needs = subprocess.run(["ldd", str(home / "onnxruntime/capi/libonnxruntime_providers_cuda.so")], capture_output=True, text=True, check=True,
                           env={"LD_LIBRARY_PATH": f"{home}/nvidia/cu13/lib:{home}/nvidia/cudnn/lib", "PATH": "/usr/bin:/bin"}).stdout
    assert "libcublas.so" in needs, needs
    lost = [line.split()[0] for line in needs.splitlines() if "not found" in line and "libcuda.so" not in line]
    assert not lost, f"libraries for the GPU are missing: {lost}"
assert "Rar5" in subprocess.run(["7z", "i"], capture_output=True, text=True, check=True).stdout, "no RAR support"
# The worker process notes its state when it starts
for _ in range(60):
    if sqlite3.connect("/data/panelglide.db", timeout=30).execute("SELECT 1 FROM settings WHERE key='worker'").fetchone():
        break
    time.sleep(1)
else:
    sys.exit("the worker process did not start")
# An upload, as the user the container runs as
import http.cookiejar
import io
import json
import zipfile

from PIL import Image

client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(method, path, data=None, kind="application/json"):
    body = data if isinstance(data, bytes) or data is None else json.dumps(data).encode()
    answer = client.open(urllib.request.Request(f"http://127.0.0.1:8080/api/{path}", body, {"Content-Type": kind}, method=method)).read()
    return json.loads(answer or "null")


call("POST", "login", {"name": "admin", "password": sys.argv[2]})
call("PUT", "me/password", {"old": sys.argv[2], "password": sys.argv[2] + "-new"})
comic, picture = io.BytesIO(), io.BytesIO()
Image.new("RGB", (60, 90), "red").save(picture, "PNG")
with zipfile.ZipFile(comic, "w") as z:
    z.writestr("1.png", picture.getvalue())
assert call("GET", "libraries")["available"] == ["uploads"], "a folder in /comics is not offered as a library"
library = call("POST", "libraries", {"name": "Uploads", "folder": "uploads"})["id"]
key = call("POST", "uploads", {"library": library, "name": "Check.cbz", "size": len(comic.getvalue())})["id"]
call("PUT", f"uploads/{key}?at=0", comic.getvalue(), "application/octet-stream")
assert call("POST", f"uploads/{key}/finish")["id"] == call("GET", "comics")[0]["id"], "the upload did not become a comic"
assert call("GET", "words?word=mice")["found"][0]["word"] == "mouse", "the dictionary is missing"
# Only PanelGlide's own panel model may be in a published image: the licenses of the others forbid it
found = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for folder in ("/app", "/data", "/home", "/opt") for p in Path(folder).rglob("*.onnx")}
OWN = {"/app/panelglide/panelglide.onnx": "b8a83c47e22749ddaf9b1f35afc7981751b0df9f76f59ceaffd4ca3025c91eb4"}
assert found == (OWN if sys.argv[3] == "own" else {}), f"models in the image: {found}"
finders = {one["id"]: one for one in call("GET", "status")["finders"]}
assert finders["own"]["with_app"] == (sys.argv[3] == "own") and finders["pair"]["missing"], finders
if sys.argv[3] == "own":        # and it finds the four panels of a drawn page
    import numpy as np

    from panelglide.finders import Finders
    from panelglide.worker import Own
    page, dots = np.full((1500, 1000, 3), 255, np.uint8), np.random.default_rng(1)
    for x in (50, 520):
        for y in (50, 770):
            page[y:y + 680, x:x + 430] = 0
            page[y + 6:y + 674, x + 6:x + 424] = np.repeat(np.repeat(dots.integers(60, 200, (167, 209, 3), np.uint8), 4, 0), 2, 1)
    seen = Own(Finders("/none"), "cpu", 2).detect(page)
    assert len(seen.boxes) == 4 and (seen.mode == "panels" or seen.sure > .5), seen
PY
echo "$image is fine"

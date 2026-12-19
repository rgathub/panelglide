#!/bin/sh
# check_image.sh IMAGE PROVIDER: does a built image start, and is everything in it? Needs no GPU and no models.
set -eu
image=$1 provider=$2
name=panelglide-check-$$
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT

docker run -d --name "$name" -e PANELGLIDE_PASSWORD="check-$$" "$image" >/dev/null
for _ in $(seq 60); do
  if docker exec "$name" python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/health', timeout=5)" 2>/dev/null; then ready=1; break; fi
  sleep 1
done
[ "${ready:-}" ] || { docker logs "$name"; echo "the app did not start"; exit 1; }

docker exec -i "$name" python - "$provider" <<'PY'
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
assert "Rar5" in subprocess.run(["7z", "i"], capture_output=True, text=True, check=True).stdout, "no RAR support"
# The worker process notes its state when it starts
for _ in range(60):
    if sqlite3.connect("/data/panelglide.db", timeout=30).execute("SELECT 1 FROM settings WHERE key='worker'").fetchone():
        break
    time.sleep(1)
else:
    sys.exit("the worker process did not start")
# The panel models have their own licenses and must not be in a published image
found = [p for folder in ("/app", "/data", "/home", "/opt") for p in Path(folder).rglob("*.onnx")]
assert not found, f"models in the image: {found}"
PY
echo "$image is fine"

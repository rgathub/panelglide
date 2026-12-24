"""Writes openapi.json, the description of the API, from the code: python tools/openapi.py"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from panelglide import api  # noqa: E402
from panelglide.store import Store  # noqa: E402
from panelglide.web import create_app  # noqa: E402

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    app = create_app(Store(Path(folder) / "data"), Path(folder))
    ROOT.joinpath("openapi.json").write_text(json.dumps(api.described(app), indent=2, ensure_ascii=False) + "\n", "utf-8", newline="\n")

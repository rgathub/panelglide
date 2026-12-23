"""A name in any script can be in the log, whatever the terminal can show."""
import os
import subprocess
import sys
from pathlib import Path


def test_a_name_the_terminal_cannot_show_does_not_stop_the_worker():
    code = "from panelglide.worker import any_text; any_text(); print('done: \u732b.cbz', flush=True)"
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60,
                         env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(Path(__file__).parent.parent / "src")})
    assert ran.returncode == 0, ran.stderr
    assert rb"done: \u732b.cbz" in ran.stdout

"""Starting and stopping the app as a program, and settings it cannot use."""
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

import pytest

SOURCE = Path(__file__).parent.parent / "src"


@pytest.fixture
def start(tmp_path):
    (tmp_path / "comics").mkdir()
    running = []

    def start(**settings):
        names = {"LIBRARY": tmp_path / "comics", "DATA": tmp_path / "data", "HOST": "127.0.0.1", "UPDATE_CHECK": "off", **settings}
        env = {k: v for k, v in os.environ.items() if not k.startswith("PANELGLIDE_")}
        env |= {"PYTHONPATH": str(SOURCE), **{f"PANELGLIDE_{k}": str(v) for k, v in names.items()}}
        running.append(subprocess.Popen([sys.executable, "-m", "panelglide"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        start_new_session=True))
        return running[-1]

    yield start
    for process in running:
        if sys.platform != "win32":
            try:
                os.killpg(process.pid, signal.SIGKILL)      # also a worker that was left behind
            except ProcessLookupError:
                pass
        process.kill()
        process.communicate()


@pytest.mark.parametrize("name, value, right", [("THREADS", "many", "a whole number"), ("THREADS", "-1", "at least 0"), ("CACHE_GB", "5GB", "a number"),
                                                ("CACHE_GB", "nan", "a number"), ("CACHE_GB", "-1", "at least 0"), ("PORT", "http", "a whole number"),
                                                ("PORT", "70000", "65535")])
def test_a_setting_that_is_not_a_number_is_named(start, name, value, right):
    process = start(**{name: value})
    said = process.communicate(timeout=30)[0]
    assert process.returncode == 1 and "Traceback" not in said
    assert f"PANELGLIDE_{name}" in said and right in said and value in said


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signals")
@pytest.mark.parametrize("how, code", [("SIGTERM", 0), ("SIGKILL", -9)])
def test_the_worker_ends_with_the_app(start, how, code):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    process = start(PORT=port)
    end = time.monotonic() + 30
    while True:
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2):
                break
        except OSError:
            assert process.poll() is None and time.monotonic() < end
            time.sleep(.1)
    time.sleep(2)       # the worker is there too
    process.send_signal(getattr(signal, how))
    process.communicate(timeout=15)       # returns once nobody holds the output any more: the worker has it too
    assert process.returncode == code

"""Starting and stopping the app as a program, and settings it cannot use."""
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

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


def test_a_log_level_that_does_not_exist_is_named(start):
    process = start(LOG_LEVEL="loud")
    said = process.communicate(timeout=30)[0]
    assert process.returncode == 1 and "Traceback" not in said and "PANELGLIDE_LOG_LEVEL" in said and "loud" in said


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def answering(process, port):
    end = time.monotonic() + 30
    while True:
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2):
                return
        except OSError:
            assert process.poll() is None and time.monotonic() < end
            time.sleep(.1)


@pytest.mark.parametrize("level", ["info", "Error"])
def test_each_line_of_the_log_has_its_time_and_level(start, level):
    port = free_port()
    process = start(PORT=port, LOG_LEVEL=level)
    answering(process, port)
    time.sleep(1)
    process.kill()
    first, *lines = process.communicate(timeout=30)[0].splitlines()
    assert first.startswith("First start: sign in as admin")      # whatever the level is, else nobody could sign in
    assert all(re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d{4} (INFO|WARNING|ERROR) +\w+: ", line) for line in lines), lines
    assert any("INFO    uvicorn: " in line for line in lines) == (level == "info")


def test_who_never_says_what_they_want_is_hung_up_on(start):
    port = free_port()
    answering(start(PORT=port), port)
    with socket.create_connection(("127.0.0.1", port), timeout=45) as s:
        s.sendall(b"GET / HT")
        assert s.recv(9) == b""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signals")
@pytest.mark.parametrize("how, code", [("SIGTERM", 0), ("SIGKILL", -9)])
def test_the_worker_ends_with_the_app(start, how, code):
    port = free_port()
    process = start(PORT=port)
    answering(process, port)
    time.sleep(2)       # the worker is there too
    process.send_signal(getattr(signal, how))
    process.communicate(timeout=15)       # returns once nobody holds the output any more: the worker has it too
    assert process.returncode == code


@pytest.mark.parametrize("proxy, secure", [("127.0.0.1", True), ("10.0.0.1", False)])
def test_only_the_proxy_that_is_named_is_believed(start, proxy, secure):
    """It says where a request comes from, and whether it came by https."""
    port = free_port()
    answering(start(PORT=port, PROXY=proxy, PASSWORD="a good password"), port)
    request = Request(f"http://127.0.0.1:{port}/api/login", json.dumps({"name": "admin", "password": "a good password"}).encode(),
                      {"Content-Type": "application/json", "X-Forwarded-Proto": "https", "X-Forwarded-For": "10.9.9.9"})
    with urlopen(request, timeout=10) as answer:
        assert ("Secure" in answer.headers["Set-Cookie"]) == secure

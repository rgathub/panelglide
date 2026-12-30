"""A name in any script can be in the log, whatever the terminal can show."""
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panelglide import worker
from panelglide.log import Lines
from panelglide.web import create_app


def test_a_name_the_terminal_cannot_show_does_not_stop_the_worker():
    code = "from panelglide.worker import any_text; any_text(); print('done: \u732b.cbz', flush=True)"
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60,
                         env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(Path(__file__).parent.parent / "src")})
    assert ran.returncode == 0, ran.stderr
    assert rb"done: \u732b.cbz" in ran.stdout


def lines(message, *args, secrets=(), **more):
    record = logging.getLogger("panelglide.scan").makeRecord("panelglide.scan", logging.WARNING, "", 0, message, args, more.get("exc_info"))
    return Lines(secrets).format(record).splitlines()


def test_a_name_cannot_look_like_a_line_of_its_own():
    [one] = lines("cannot read %s: %s", "a\n2026-01-01 00:00:00+0000 ERROR   web: all is lost\x1b[2J.cbz", "no")
    assert " WARNING scan: cannot read a\\n2026-01-01" in one and "\\x1b" in one and "\x1b" not in one


def test_an_unexpected_error_is_there_in_full_and_indented():
    try:
        raise RuntimeError("odd\n2026-01-01 00:00:00+0000 INFO    web: fine")
    except RuntimeError:
        first, *rest = lines("it broke", exc_info=sys.exc_info())
    assert first.endswith("it broke") and any("test_logging.py" in line for line in rest) and any("RuntimeError: odd" in line for line in rest)
    assert all(line.startswith("    ") for line in rest)


def test_keys_are_never_in_the_log():
    said = "\n".join(lines("asked %s", "https://x.test/?api_key=se%2Fcret&k=se/cret", secrets=("se/cret", None, "")))
    assert "cret" not in said and said.count("…") == 2


def test_wrong_passwords_are_logged_without_what_was_typed_as_a_name(store, library, caplog):
    c = TestClient(create_app(store, library.parent, "secret"))
    for name in ("Admin", "my-secret-password"):
        assert c.post("/api/login", json={"name": name, "password": "wrong"}).status_code == 401
    said = [r.getMessage() for r in caplog.records if r.name == "panelglide.guard"]
    assert len(said) == 2 and "'admin' from " in said[0] and "a name that cannot sign in from " in said[1]
    assert "my-secret-password" not in caplog.text and "wrong\n" not in caplog.text


def test_a_worker_that_fails_says_so_in_the_log(store, library, monkeypatch, caplog):
    def fail(*_):
        raise RuntimeError("no more memory")
    monkeypatch.setattr(worker, "_run", fail)
    with pytest.raises(SystemExit) as ended:
        worker.run(store, library.parent, None)
    assert ended.value.code == 1 and "the worker failed" in caplog.text and "no more memory" in caplog.text

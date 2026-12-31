"""Start the web server and the worker process."""
import logging
import math
import multiprocessing
import os
import signal
import sys
import threading
from pathlib import Path

import uvicorn

from . import worker
from .accounts import ADMIN, made_up
from .finders import Finders
from .libraries import Folders
from .log import LEVELS, start
from .match import Providers
from .patience import MOST, Patient
from .store import Store
from .updates import Updates
from .web import Scanner, create_app

log = logging.getLogger("panelglide.main")      # __name__ is another one when it is run


def setting(name, default=None):
    """A setting from PANELGLIDE_NAME, or from the file named by PANELGLIDE_NAME_FILE."""
    if file := os.environ.get(f"PANELGLIDE_{name}_FILE"):
        return Path(file).read_text("utf-8").strip()
    return os.environ.get(f"PANELGLIDE_{name}") or default


def number(name, default, kind=int, most=math.inf):
    """A setting that is a number from 0 to `most`. Says which one is wrong, and ends."""
    text = setting(name, default)
    try:
        value = kind(text)
        if 0 <= value <= most and value != math.inf:
            return value
    except ValueError:
        pass
    sys.exit(f"PANELGLIDE_{name} must be {'a whole number' if kind is int else 'a number'}, {'at least 0' if most == math.inf else f'from 0 to {most}'}, not {text}")


def keep_alive(context, args, stopping):
    """Restart the worker if a page crashes it."""
    while not stopping.is_set():
        process = context.Process(target=worker.run, args=args, name="worker")
        process.start()
        while process.is_alive() and not stopping.is_set():
            process.join(1)
        if stopping.is_set():
            process.terminate()
            process.join(5)
            if process.is_alive():
                process.kill()
            return
        log.error("the worker stopped (code %s); restarting it", process.exitcode)
        stopping.wait(5)


def main():
    worker.any_text()
    if sys.argv[1:] not in ([], ["reset-admin"]):
        sys.exit("Usage: python -m panelglide [reset-admin]")
    device = setting("DEVICE", "auto")
    if device not in ("auto", "nvidia", "intel", "cpu"):
        sys.exit(f"PANELGLIDE_DEVICE must be auto, nvidia, intel or cpu, not {device}")
    check = setting("UPDATE_CHECK", "on")
    if check not in ("on", "off"):
        sys.exit(f"PANELGLIDE_UPDATE_CHECK must be on or off, not {check}")
    level = setting("LOG_LEVEL", "info").lower()
    if level not in LEVELS:
        sys.exit(f"PANELGLIDE_LOG_LEVEL must be debug, info, warning or error, not {level}")
    threads, cache, port = number("THREADS", "4"), number("CACHE_GB", "5", float), number("PORT", "8080", most=65535)
    library, data = Path(setting("LIBRARY", "/comics")).resolve(), Path(setting("DATA", "/data")).resolve()
    if data.is_relative_to(library) or library.is_relative_to(data):
        sys.exit("The data folder must not be inside the comics folder, nor around it")
    try:
        store = Store(data)
    except Exception as e:
        sys.exit(f"Cannot use the data folder {data}: {e}")
    if sys.argv[1:]:
        store.set_password(ADMIN, made := made_up(), change=True)
        sys.exit(print(f"Sign in as {ADMIN} with the password {made}, then choose a new one."))
    keys = [setting(name) for name in ("GOOGLE_KEY", "COMICVINE_KEY", "METRON_USER", "METRON_PASSWORD")]
    start(level, (keys[0], keys[1], keys[3]))
    library = Folders(library)
    finders = Finders(setting("MODELS", str(data / "models")))
    scanner = Scanner(store, library, finders)
    # Only for the first start or the upgrade. After that its file may be gone
    password = None if store.user(ADMIN)["password"] else setting("PASSWORD")
    providers = Providers(*keys)
    updates = Updates()
    app = create_app(store, library, password, int(cache * 1024 ** 3), scanner, match=providers, updates=updates)
    stopping = threading.Event()
    if check == "on":
        updates.start(stopping)
    args = (store, library, finders, device, threads, level)
    keeper = threading.Thread(target=keep_alive, args=(multiprocessing.get_context("spawn"), args, stopping))
    # Uvicorn sends itself the signal again once it has shut down. Without this it would end the app there, and leave the worker behind
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    try:
        keeper.start()
        scanner.repeat()
        app.state.trash.repeat()
        uvicorn.run(app, host=setting("HOST", "0.0.0.0"), port=port, access_log=False, log_config=None, forwarded_allow_ips=setting("PROXY"),
                    timeout_graceful_shutdown=2, http=Patient, limit_concurrency=MOST)
    finally:
        stopping.set()
        if keeper.ident:
            keeper.join()


if __name__ == "__main__":
    main()

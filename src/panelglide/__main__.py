"""Start the web server and the worker process."""
import multiprocessing
import os
import sys
import threading
from pathlib import Path

import uvicorn

from . import worker
from .accounts import ADMIN, STANDARD
from .libraries import Folders
from .match import Providers
from .store import Store
from .updates import Updates
from .web import Scanner, create_app


def setting(name, default=None):
    """A setting from PANELGLIDE_NAME, or from the file named by PANELGLIDE_NAME_FILE."""
    if file := os.environ.get(f"PANELGLIDE_{name}_FILE"):
        return Path(file).read_text("utf-8").strip()
    return os.environ.get(f"PANELGLIDE_{name}") or default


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
        print(f"the worker stopped (code {process.exitcode}); restarting it", flush=True)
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
    library, data = Path(setting("LIBRARY", "/comics")).resolve(), Path(setting("DATA", "/data")).resolve()
    if data.is_relative_to(library) or library.is_relative_to(data):
        sys.exit("The data folder must not be inside the comics folder, nor around it")
    try:
        store = Store(data)
    except Exception as e:
        sys.exit(f"Cannot use the data folder {data}: {e}")
    if sys.argv[1:]:
        store.set_password(ADMIN, STANDARD)
        sys.exit(print(f"Sign in as {ADMIN} with the password {STANDARD}, then choose a new one."))
    library = Folders(library)
    scanner = Scanner(store, library)
    # Only for the first start or the upgrade. After that its file may be gone
    password = None if store.user(ADMIN)["password"] else setting("PASSWORD")
    providers = Providers(setting("GOOGLE_KEY"), setting("COMICVINE_KEY"), setting("METRON_USER"), setting("METRON_PASSWORD"))
    updates = Updates()
    app = create_app(store, library, password, int(float(setting("CACHE_GB", "5")) * 1024 ** 3), scanner, match=providers, updates=updates)
    stopping = threading.Event()
    if check == "on":
        updates.start(stopping)
    args = (store, library, Path(setting("MODELS", str(data / "models"))), device, int(setting("THREADS", "4")))
    keeper = threading.Thread(target=keep_alive, args=(multiprocessing.get_context("spawn"), args, stopping))
    keeper.start()
    scanner.repeat()
    try:
        uvicorn.run(app, host=setting("HOST", "0.0.0.0"), port=int(setting("PORT", "8080")), access_log=False,
                    timeout_graceful_shutdown=2)
    finally:
        stopping.set()
        keeper.join()


if __name__ == "__main__":
    main()

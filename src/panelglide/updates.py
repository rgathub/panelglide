"""Whether a newer release of PanelGlide is out, from its releases on GitHub.

The server asks, not the browsers, and tells GitHub nothing but this version."""
import json
import re
import threading

from . import __version__, fetch

PROJECT = "https://github.com/rgathub/panelglide"
LATEST = "https://api.github.com/repos/rgathub/panelglide/releases/latest"      # without drafts and pre-releases
EVERY, AGAIN = 12 * 3600, 3600      # seconds: after an answer, and after none


def release(version):
    """The page of a release."""
    return f"{PROJECT}/releases/tag/v{version}"


def _parts(version):
    return tuple(map(int, version.split(".")))


class Updates:
    def __init__(self, version=__version__, get=None):
        self.version, self._get, self._latest = version, get or fetch.get, None

    def newer(self):
        """The latest release if it is newer than this one, with its page. None if not, or if that is not known."""
        latest = self._latest
        return {"version": latest, "url": release(latest)} if latest and _parts(latest) > _parts(self.version) else None

    def check(self):
        """Asks GitHub. False if there was no answer to use; what was known stays."""
        try:
            body, _ = self._get(LATEST, headers={"Accept": "application/vnd.github+json"}, limit=1024 ** 2)
            # Only numbers are taken from the answer, and the address is made here
            tag = re.fullmatch(r"v?(\d{1,6}\.\d{1,6}\.\d{1,6})", json.loads(body)["tag_name"], re.ASCII)
        except (fetch.FetchError, ValueError, KeyError, TypeError):
            return False
        if tag:
            self._latest = tag[1]
        return bool(tag)

    def start(self, stopping):
        """Checks now and then, until `stopping` is set."""
        def loop():
            while not stopping.wait(EVERY if self.check() else AGAIN):
                pass
        threading.Thread(target=loop, daemon=True).start()

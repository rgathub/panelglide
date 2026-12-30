"""The app's log: a line for each thing that happened, with its time and how serious it is. It goes to the output of the container.

What people read is not in it, and neither are passwords and keys."""
import logging
import re
import sys
import threading
from urllib.parse import quote, quote_plus

LEVELS = ("debug", "info", "warning", "error")


def one_line(text):
    """A name can have line ends, or codes that a terminal obeys."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", lambda m: m[0].encode("unicode_escape").decode(), str(text))


class Lines(logging.Formatter):
    """No text can look like another line of the log: each starts with a time, and what belongs to it is indented."""

    def __init__(self, secrets=()):
        super().__init__(datefmt="%Y-%m-%d %H:%M:%S%z")
        # The longest first, as one can be part of another. An address has them quoted
        self.secrets = sorted({form for s in secrets if s and len(s) > 3 for form in (s, quote(s, safe=""), quote_plus(s))}, key=len, reverse=True)

    def said(self, text):
        for secret in self.secrets:
            text = text.replace(secret, "…")
        return one_line(text)

    def format(self, record):
        name = record.name.removeprefix("panelglide.").partition(".")[0]
        lines = [f"{self.formatTime(record, self.datefmt)} {record.levelname:<7} {name}: {self.said(record.getMessage().strip())}"]
        if record.exc_info:
            lines += [f"    {self.said(line)}" for line in self.formatException(record.exc_info).splitlines()]
        return "\n".join(lines)


def start(level="info", secrets=()):
    """In each process, once. Other packages say only what is wrong."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(Lines(secrets))
    logging.basicConfig(handlers=[handler], level=logging.WARNING, force=True)
    for ours in ("panelglide", "uvicorn"):
        logging.getLogger(ours).setLevel(level.upper())
    logging.captureWarnings(True)
    sys.excepthook = lambda *e: logging.getLogger("panelglide.main").critical("the app stopped", exc_info=e)
    threading.excepthook = lambda e: e.exc_type is SystemExit or logging.getLogger("panelglide.threads").error(
        "%s ended", e.thread.name if e.thread else "a thread", exc_info=(e.exc_type, e.exc_value, e.exc_traceback))

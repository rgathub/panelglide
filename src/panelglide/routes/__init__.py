"""The addresses that the web app asks, by topic. Each module has an `add(app, parts)`."""
from types import SimpleNamespace

from . import accounts, books, columns, details, exchange, files, labels, libraries, matching, reading, titles


class Parts(SimpleNamespace):
    """What the routes work with: the store and the other services, and the checks of `guard`."""


def add(app, parts):
    for topic in (accounts, labels, libraries, columns, titles, books, reading, details, matching, files, exchange):
        topic.add(app, parts)

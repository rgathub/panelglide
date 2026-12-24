"""Keys, with which other apps read as one user. Only their sums are stored.

KOReader sends the MD5 of what someone typed instead of it, so there is a sum of that too, which opens only its sync."""
import hashlib
import re
import secrets

ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"        # none that look alike, as it may have to be typed on an e-reader
LENGTH = 20
MOST = 20       # of one user


def made():
    key = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    return "-".join(key[i:i + 4] for i in range(0, LENGTH, 4))


def tidy(typed):
    """What was typed, or nothing if it cannot be a key."""
    key = re.sub(r"[\s-]", "", typed[:100]).lower()
    return key if len(key) == LENGTH and all(c in ALPHABET for c in key) else ""


def _sum(text):
    return hashlib.sha256(text.encode()).hexdigest()


def opens(typed):
    """What to look for among the stored sums."""
    return _sum(tidy(typed))


def syncs(sent):
    return _sum(sent[:100].lower())


def sums(key):
    """Of a new key: for the catalog and the API, and for KOReader when it is typed with the dashes and without."""
    return opens(key), *(syncs(hashlib.md5(form.encode()).hexdigest()) for form in (key, tidy(key)))

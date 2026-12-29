"""Passwords, and the admin's account."""
import base64
import hashlib
import hmac
import secrets

ADMIN = "admin"             # both the key and the name of the main admin, who is always there
STANDARD = "panelglide"     # the admin's password on a fresh install before version 1.11. Everyone knows it, so it must be replaced
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"     # none that look alike
COST = {"n": 2 ** 14, "r": 8, "p": 1}


def runs(user):
    """Whether this is the admin, or a user whom the admin made one too."""
    return user["id"] == ADMIN or bool(user["admin"])


def made_up():
    """A password to sign in with once, easy to copy from a log."""
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(4))


def hashed(password):
    salt = secrets.token_bytes(16)
    return "$".join(base64.b64encode(b).decode() for b in (salt, hashlib.scrypt(password.encode(), salt=salt, **COST)))


NOBODY = hashed(secrets.token_hex())


def matches(password, stored):
    """With nothing stored it is False, after as much work as for a real password."""
    salt, wanted = (base64.b64decode(part) for part in (stored or NOBODY).split("$"))
    return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=salt, **COST), wanted) and bool(stored)

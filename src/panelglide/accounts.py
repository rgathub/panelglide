"""Passwords, and the admin's account."""
import base64
import hashlib
import hmac
import secrets

ADMIN = "admin"             # both the admin's key and name
STANDARD = "panelglide"     # the admin's password on a fresh install. Everyone knows it, so it must be replaced
COST = {"n": 2 ** 14, "r": 8, "p": 1}


def hashed(password):
    salt = secrets.token_bytes(16)
    return "$".join(base64.b64encode(b).decode() for b in (salt, hashlib.scrypt(password.encode(), salt=salt, **COST)))


NOBODY = hashed(secrets.token_hex())


def matches(password, stored):
    """With nothing stored it is False, after as much work as for a real password."""
    salt, wanted = (base64.b64decode(part) for part in (stored or NOBODY).split("$"))
    return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=salt, **COST), wanted) and bool(stored)

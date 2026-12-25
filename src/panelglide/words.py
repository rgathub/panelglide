"""The dictionary for books: Open English WordNet, made into words.db by tools/dictionary.py. It is only read."""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

DATABASE = Path(__file__).resolve().with_name("words.db")
LONGEST = 60
# Endings, and what is there instead in the word itself. Only words that exist are taken
RULES = {
    "noun": (("ies", "y"), ("ves", "f"), ("ves", "fe"), ("es", ""), ("s", "")),
    "verb": (("ies", "y"), ("ied", "y"), ("ying", "ie"), ("es", ""), ("s", ""), ("ed", "e"), ("ed", ""), ("ing", "e"), ("ing", "")),
    "adjective": (("ier", "y"), ("iest", "y"), ("er", "e"), ("est", "e"), ("er", ""), ("est", "")),
}


def bases(word):
    """What it may be a form of, by the usual rules: (kind, word)."""
    for kind, rules in RULES.items():
        for ending, instead in rules:
            stem = word.removesuffix(ending)
            if stem == word or len(stem) < 2:
                continue
            yield kind, stem + instead
            if not instead and ending in ("ed", "ing", "er", "est") and stem[-1] == stem[-2]:
                yield kind, stem[:-1]          # stopped, bigger


def _bare(text):
    """Without what is around it, such as quotes and spaces."""
    letters = [i for i, c in enumerate(text) if c.isalnum() or c == "_"]
    return text[letters[0]:letters[-1] + 1] if letters else ""


def look(text):
    """What a word means: its own entries first, then those of the word it is a form of. None without a dictionary."""
    if not DATABASE.is_file():
        return None
    word = _bare(text.replace("\u2019", "'").replace("\u00ad", ""))
    word = re.sub(r"'s$", "", word, flags=re.I)
    lower = word.lower()
    with closing(sqlite3.connect(f"{DATABASE.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
        def entries(lower, kind=None):
            found = {}
            for spelled, its, entry, text, example, same in db.execute(
                    "SELECT w.word, w.kind, w.entry, m.text, m.example, m.same FROM words w JOIN meanings m ON m.id=w.meaning WHERE w.lower=? ORDER BY w.entry, w.place", (lower,)):
                if kind in (None, its):
                    found.setdefault((spelled, entry), {"word": spelled, "kind": its, "meanings": []})["meanings"].append(
                        {"text": text, "example": example, "same": [w for w in json.loads(same) if w != spelled]})
            return found
        found = entries(lower)
        # As it is written comes first: Polish and polish
        found = dict(sorted(found.items(), key=lambda e: (e[0][0] != word, e[0][0] != lower)))
        for kind, base in [*db.execute("SELECT kind, lower FROM forms WHERE form=? ORDER BY lower", (lower,)), *bases(lower)]:
            for key, entry in entries(base, kind).items():
                found.setdefault(key, entry)
        return list(found.values())

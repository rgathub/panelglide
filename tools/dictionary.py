"""Makes the dictionary for books, src/panelglide/words.db, out of a release of Open English WordNet.

    python tools/dictionary.py              downloads the release, 9.4 MB
    python tools/dictionary.py FILE OUT     from a release that is here already, as the image does it

A newer release: change URL and SHA256 here, and both in the Dockerfile."""
import hashlib
import json
import sqlite3
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://github.com/globalwordnet/english-wordnet/releases/download/2026-edition/english-wordnet-2026-json.zip"
SHA256 = "126d271824ccfb57a991bbdfdf4d73b2662bda54b461a010b1aed83eb2a04597"
OUT = Path(__file__).parents[1] / "src" / "panelglide" / "words.db"
KINDS = {"n": "noun", "v": "verb", "a": "adjective", "s": "adjective", "r": "adverb"}
SCHEMA = """
CREATE TABLE meanings (id INTEGER PRIMARY KEY, text TEXT NOT NULL, example TEXT NOT NULL, same TEXT NOT NULL);
-- `lower` is what is looked for. `entry` tells words with the same letters apart, such as the two of bass
CREATE TABLE words (lower TEXT NOT NULL, word TEXT NOT NULL, kind TEXT NOT NULL, entry TEXT NOT NULL, place INTEGER NOT NULL, meaning INTEGER NOT NULL,
  PRIMARY KEY (lower, word, entry, place)) WITHOUT ROWID;
-- Forms no rule leads to: mice, ran
CREATE TABLE forms (form TEXT NOT NULL, kind TEXT NOT NULL, lower TEXT NOT NULL, PRIMARY KEY (form, kind, lower)) WITHOUT ROWID;
"""


def example(synset):
    first = (synset.get("example") or [""])[0]
    return first if isinstance(first, str) else first.get("text", "")


def make(release, out):
    words, synsets = {}, {}
    with zipfile.ZipFile(release) as z:
        for name in z.namelist():
            part = name.rsplit("/", 1)[-1]
            if part.endswith(".json") and part != "frames.json":
                (words if part.startswith("entries-") else synsets).update(json.loads(z.read(name)))
    new = Path(f"{out}.new")
    new.unlink(missing_ok=True)
    db = sqlite3.connect(new)
    db.executescript(SCHEMA)
    ids = {key: n for n, key in enumerate(sorted(synsets))}
    db.executemany("INSERT INTO meanings VALUES (?,?,?,?)", (
        (ids[key], s["definition"][0], example(s), json.dumps(s["members"], ensure_ascii=False)) for key, s in synsets.items()))
    for word, entries in words.items():
        for entry, found in entries.items():
            kind = KINDS[entry[0]]
            db.executemany("INSERT INTO words VALUES (?,?,?,?,?,?)", (
                (word.lower(), word, kind, entry, place, ids[sense["synset"]]) for place, sense in enumerate(found["sense"])))
            db.executemany("INSERT OR IGNORE INTO forms VALUES (?,?,?)", ((form.lower(), kind, word.lower()) for form in found.get("form", [])))
    db.commit()
    db.execute("VACUUM")
    db.close()
    new.replace(out)


def main(release=None, out=OUT):
    if release is None:
        print("Downloading", URL)
        release = Path(f"{out}.zip")
        with urllib.request.urlopen(URL, timeout=60) as answer:
            release.write_bytes(answer.read())
    try:
        if hashlib.sha256(Path(release).read_bytes()).hexdigest() != SHA256:
            sys.exit("This is not the release that was expected")
        make(release, out)
    finally:
        if str(release) == f"{out}.zip":
            Path(release).unlink()
    print(out, Path(out).stat().st_size, "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])

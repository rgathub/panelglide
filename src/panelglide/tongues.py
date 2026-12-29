"""Languages of the app that the admin added: one file of texts for each, in `languages` in the data folder. They are only ever shown as text."""
import hashlib
import json
import re
import secrets
import threading

CODE = re.compile(r"([a-z]{2,3})(?:-([a-z]{4}))?(?:-([a-z]{2}|\d{3}))?", re.IGNORECASE)
NEVER = {"en", "con", "prn", "aux", "nul"}      # what the app is written in, and names that Windows keeps for itself
MOST, LONGEST_KEY, LONGEST = 5000, 1000, 5000
SIZE = 4 * 1024 ** 2


def code_of(text):
    """The code in the form that browsers use, as "pt-BR". None if it is not one that can be added."""
    found = CODE.fullmatch(text)
    if not found or text.lower() in NEVER:
        return None
    root, script, region = found.groups()
    return "-".join(part for part in (root.lower(), script and script.title(), region and region.upper()) if part)


def texts_of(data):
    """ValueError says what is wrong with the file."""
    try:
        texts = json.loads(data)
    except (ValueError, RecursionError):
        raise ValueError("This is not a language file: it cannot be read as JSON") from None
    if not isinstance(texts, dict) or not texts or not all(isinstance(text, str) for text in texts.values()):
        raise ValueError("This is not a language file: it must have texts and their translations, and nothing else")
    if len(texts) > MOST or any(len(key) > LONGEST_KEY or len(text) > LONGEST for key, text in texts.items()):
        raise ValueError("This language file has too many or too long texts")
    return texts


class Tongues:
    def __init__(self, data):
        self.folder = data / "languages"
        self._using = threading.Lock()      # Windows does not let a file be replaced or deleted while it is read, or by two at once

    def _file(self, code):
        code = code_of(code)
        return self.folder / f"{code}.json" if code else None

    def _bytes(self, file):
        with self._using:
            return file.read_bytes()

    def all(self):
        """The codes, each with something that changes when its texts do."""
        found = {}
        for file in sorted(self.folder.glob("*.json")) if self.folder.is_dir() else ():
            if code_of(file.stem) == file.stem:
                try:
                    found[file.stem] = hashlib.md5(self._bytes(file), usedforsecurity=False).hexdigest()[:12]
                except OSError:      # deleted meanwhile
                    pass
        return found

    def read(self, code):
        """None if there is no such language."""
        file = self._file(code)
        try:
            return texts_of(self._bytes(file)) if file else None
        except FileNotFoundError:
            return None

    def save(self, code, data):
        """False if the code is not one that can be added."""
        texts, file = texts_of(data), self._file(code)
        if not file:
            return False
        self.folder.mkdir(exist_ok=True)
        temporary = self.folder / f"{file.stem}.{secrets.token_hex(4)}.tmp"
        try:
            temporary.write_text(json.dumps(texts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            with self._using:
                temporary.replace(file)
        finally:
            temporary.unlink(missing_ok=True)
        return True

    def delete(self, code):
        file = self._file(code)
        if not file or not file.exists():
            return False
        with self._using:
            file.unlink()
        return True

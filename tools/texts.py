"""Lists what the server can say to a person, for the translations of the web app: python tools/texts.py

Then run `npm run texts` in web/, which adds them to the texts to translate."""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIST = ROOT / "web" / "src" / "tongues" / "server.json"
SAYING = {"HTTPException", "Ended", "Problem", "ArchiveError", "TooLarge", "MatchError", "FetchError", "NotReady", "TooMany", "Busy", "TooMuch", "ValueError", "NameTooLong", "LibraryUnavailable", "Cannot"}
CALLED = {"check_password": 4, "received": 2, "warn": 0}      # these raise or keep it, with the text at this place
APPS = {"browse.py", "own.py", "manage.py"}      # the web app never shows what these say
KEPT = {"problem", "_problem"}      # what is told later, without raising it


def _texts(node, constants, words=None):
    """What this expression can come to, with {{name}} for the values in it."""
    words = words or {}
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else [f"{node.value:,}"] if isinstance(node.value, int) else []
    if isinstance(node, ast.Name):
        return _texts(constants[node.id], {}) if node.id in constants else []
    if isinstance(node, ast.IfExp):
        return _texts(node.body, constants, words) + _texts(node.orelse, constants, words)
    if isinstance(node, ast.BoolOp):
        return [text for value in node.values for text in _texts(value, constants, words)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in _texts(node.left, constants, words) for b in _texts(node.right, constants, words)]
    if isinstance(node, ast.JoinedStr):
        made, used = [""], set()
        for part in node.values:
            if isinstance(part, ast.Constant):
                made = [text + part.value for text in made]
                continue
            fixed = (words.get(part.value.id) or _texts(part.value, constants)) if isinstance(part.value, ast.Name) else []
            if not fixed:
                name = part.value.id if isinstance(part.value, ast.Name) else part.value.attr if isinstance(part.value, ast.Attribute) else "value"
                name = "value" if name.startswith("__") else name
                while name in used:
                    name += "2"
                used.add(name)
                fixed = [f"{{{{{name}}}}}"]
            made = [text + value for text in made for value in fixed]
        return made
    return []


def _constants(tree):
    return {target.id: node.value for node in tree.body if isinstance(node, ast.Assign) for target in node.targets
            if isinstance(target, ast.Name) and isinstance(node.value, (ast.Constant, ast.JoinedStr))}


def _words(tree, trees):
    """For everything in a function that is given a word as `what`, the words it is called with: whole sentences can be
    translated, and "The {what} cannot be empty" cannot."""
    called, found = {}, {}
    for node in (node for one in trees for node in ast.walk(one)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called.setdefault(node.func.id, []).append(node.args)
    for function in ast.walk(tree):
        if isinstance(function, ast.FunctionDef) and "what" in (names := [a.arg for a in function.args.args]):
            given = [args[names.index("what")] for args in called.get(function.name, ()) if len(args) > names.index("what")]
            words = sorted({value.value for value in given if isinstance(value, ast.Constant)})
            found.update((inside, {"what": words}) for inside in ast.walk(function) if words)
    return found


def said(folder=ROOT / "src" / "panelglide"):
    found, shelves = set(), set()
    trees = {file: ast.parse(file.read_text("utf-8")) for file in sorted(folder.rglob("*.py")) if file.name not in APPS}
    named = {file.stem: _constants(tree) for file, tree in trees.items()}
    for file, tree in trees.items():
        words = _words(tree, trees.values())
        constants = {alias.asname or alias.name: named[node.module][alias.name] for node in tree.body if isinstance(node, ast.ImportFrom) and node.level
                     for alias in node.names if alias.name in named.get(node.module, {})} | _constants(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any((getattr(target, "id", None) or getattr(target, "attr", None)) in KEPT for target in node.targets):
                found.update(_texts(node.value, constants))
            if isinstance(node, ast.Dict):
                found.update(text for key, value in zip(node.keys, node.values) if isinstance(key, ast.Constant) and key.value in KEPT for text in _texts(value, constants))
            if not isinstance(node, ast.Call):
                if file.name == "shelves.py" and isinstance(node, ast.Tuple) and len(node.elts) == 2 and isinstance(node.elts[0], ast.Constant) and str(node.elts[0].value)[:1].isupper():
                    shelves.update(_texts(node.elts[0], {}))
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if name in SAYING:
                for argument in node.args[-1:] if name in ("HTTPException", "Ended", "Problem") else node.args[:1]:
                    found.update(_texts(argument, constants, words.get(node, {})))
            elif name in CALLED and len(node.args) > CALLED[name]:
                found.update(_texts(node.args[CALLED[name]], constants))
    # Names of things, and texts that are only a value, say nothing
    return sorted(shelves | {text for text in found - {"a space", "Comic Vine"} if len(text.split()) > 1 and any(c.isalpha() for c in re.sub(r"\{\{\w+\}\}", "", text))})


if __name__ == "__main__":
    LIST.write_text(json.dumps(said(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(len(said()), "texts of the server")

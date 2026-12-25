"""Lists what the server can say to a person, for the translations of the web app: python tools/texts.py

Then run `npm run texts` in web/, which adds them to the texts to translate."""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIST = ROOT / "web" / "src" / "tongues" / "server.json"
SAYING = {"HTTPException", "Ended", "Problem", "ArchiveError", "MatchError", "NotReady", "TooMany", "ValueError", "NameTooLong", "LibraryUnavailable"}
CALLED = {"check_password": 4, "received": 2}      # these raise it, with the text at this place


def _texts(node, constants):
    """What this expression can come to, with {{name}} for the values in it."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else [f"{node.value:,}"] if isinstance(node.value, int) else []
    if isinstance(node, ast.Name):
        return _texts(constants[node.id], {}) if node.id in constants else []
    if isinstance(node, ast.IfExp):
        return _texts(node.body, constants) + _texts(node.orelse, constants)
    if isinstance(node, ast.BoolOp):
        return [text for value in node.values for text in _texts(value, constants)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in _texts(node.left, constants) for b in _texts(node.right, constants)]
    if isinstance(node, ast.JoinedStr):
        made, used = [""], set()
        for part in node.values:
            if isinstance(part, ast.Constant):
                made = [text + part.value for text in made]
                continue
            fixed = _texts(part.value, constants) if isinstance(part.value, ast.Name) else []
            if not fixed:
                name = part.value.id if isinstance(part.value, ast.Name) else part.value.attr if isinstance(part.value, ast.Attribute) else "value"
                while name in used:
                    name += "2"
                used.add(name)
                fixed = [f"{{{{{name}}}}}"]
            made = [text + value for text in made for value in fixed]
        return made
    return []


def said(folder=ROOT / "src" / "panelglide"):
    found, shelves = set(), set()
    for file in sorted(folder.glob("*.py")):
        tree = ast.parse(file.read_text("utf-8"))
        constants = {target.id: node.value for node in tree.body if isinstance(node, ast.Assign) for target in node.targets
                     if isinstance(target, ast.Name) and isinstance(node.value, (ast.Constant, ast.JoinedStr))}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                if file.name == "shelves.py" and isinstance(node, ast.Tuple) and len(node.elts) == 2 and isinstance(node.elts[0], ast.Constant):
                    shelves.update(_texts(node.elts[0], {}))
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if name in SAYING:
                for argument in node.args[-1:] if name in ("HTTPException", "Ended", "Problem") else node.args[:1]:
                    found.update(_texts(argument, constants))
            elif name in CALLED and len(node.args) > CALLED[name]:
                found.update(_texts(node.args[CALLED[name]], constants))
    # Names of things, and texts that are only a value, say nothing
    return sorted(shelves | {text for text in found - {"a space", "Comic Vine"} if len(text.split()) > 1 and any(c.isalpha() for c in re.sub(r"\{\{\w+\}\}", "", text))})


if __name__ == "__main__":
    LIST.write_text(json.dumps(said(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(len(said()), "texts of the server")

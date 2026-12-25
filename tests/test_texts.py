"""The list of what the server can say, which the web app translates."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("texts", ROOT / "tools" / "texts.py")
texts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(texts)


def test_the_list_is_up_to_date():
    assert json.loads(texts.LIST.read_text("utf-8")) == texts.said(), "Run: python tools/texts.py"


def test_values_get_names(tmp_path):
    (tmp_path / "a.py").write_text('''
MOST = 5
WRONG = "Wrong password"
def f(name, x):
    raise HTTPException(404, f"{name} has more than {MOST:,} and {x.y()}")
def g(p):
    raise Problem(403, WRONG if p else "Ask the admin")
def h():
    raise KeyError("never shown")
''')
    assert texts.said(tmp_path) == ["Ask the admin", "Wrong password", "{{name}} has more than 5 and {{value}}"]

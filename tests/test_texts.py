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


def test_a_word_that_is_given_to_a_function_makes_whole_texts(tmp_path):
    (tmp_path / "a.py").write_text('''
def line(what, longest):
    raise ValueError(f"The {what} is too long: {longest}")
line("title", 5)
line("name", longest=x)
def taken(what):
    raise ValueError(f"No other {what}")
taken("tag")
''')
    assert texts.said(tmp_path) == ["No other tag", "The name is too long: {{longest}}", "The title is too long: {{longest}}"]


def test_problems_and_warnings_that_are_not_raised_are_found_too(tmp_path):
    (tmp_path / "a.py").write_text('''
GONE = "It is gone"
def f(self, warn, name, e):
    problem = GONE if name else None
    self._problem = f"{name} did not work: {type(e).__name__}"
    warn(f"no {name} here")
    return {"problem": "No such thing", "other": "Never shown to anyone"}
''')
    assert texts.said(tmp_path) == ["It is gone", "No such thing", "no {{name}} here", "{{name}} did not work: {{value}}"]


def test_texts_and_words_from_another_file_count_too(tmp_path):
    (tmp_path / "routes").mkdir()
    (tmp_path / "a.py").write_text('''
WRONG = "Wrong password"
def taken(what):
    raise ValueError(f"No other {what}")
''')
    (tmp_path / "routes" / "b.py").write_text('''
from ..a import WRONG, taken
taken("tag")
def f():
    raise HTTPException(401, WRONG)
''')
    assert texts.said(tmp_path) == ["No other tag", "Wrong password"]

"""The locked packages must cover what pyproject.toml asks for."""
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]


def names(lines):
    return {re.match(r"[\w.-]+", line)[0].lower() for line in lines if re.match(r"\w", line)}


@pytest.mark.parametrize("name", ["image-intel", "image-nvidia", "dev"])
def test_the_lists_of_packages_agree(name):
    wanted = names(PROJECT["dependencies"] + (PROJECT["optional-dependencies"]["dev"] if name == "dev" else []))
    listed = names((ROOT / f"requirements/{name}.in").read_text("utf-8").splitlines())
    locked = names((ROOT / f"requirements/{name}.txt").read_text("utf-8").splitlines())
    assert wanted <= listed <= locked, "change the .in file, then run requirements/lock.sh"

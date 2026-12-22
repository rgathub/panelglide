"""Lets CI run the browser tests in parts, on several machines at once."""
import pytest


def part(text):
    this, of = (int(n) for n in text.split("/"))
    if not 1 <= this <= of:
        raise ValueError(text)
    return this, of


def pytest_addoption(parser):
    parser.addoption("--part", type=part, metavar="N/M", help="run only every Mth test, from the Nth on, such as 1/4")


@pytest.hookimpl(trylast=True)      # after -m and -k
def pytest_collection_modifyitems(config, items):
    if chosen := config.getoption("part"):
        this, of = chosen
        config.hook.pytest_deselected(items=[t for i, t in enumerate(items) if i % of != this - 1])
        items[:] = items[this - 1::of]

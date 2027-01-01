"""The optional model for magazines: whether it is there, and its download."""
import hashlib
import os
import threading
import time
from collections import namedtuple

import numpy as np
import pytest
from helpers import read_only

from panelglide import layout as layouts
from panelglide.fetch import FetchError, Stopped
from panelglide.layout import Cannot, Layout, Source
from panelglide.model import LayoutModel

MODEL = b"a model " * 100
SOURCE = Source("https://example.com/model", len(MODEL), hashlib.sha256(MODEL).hexdigest())


class Net:
    """Stands in for the internet. It gives half of the file, and the rest when it is let go."""

    def __init__(self, problem=None):
        self.problem, self.asked, self.half, self.go = problem, 0, threading.Event(), threading.Event()

    def __call__(self, url, to, *, size, sha256, told, stopping):
        assert (url, size, sha256) == SOURCE
        self.asked += 1
        told(size // 2)
        self.half.set()
        while not self.go.wait(.01):
            if stopping():
                raise Stopped("stopped")
        if self.problem:
            raise FetchError(self.problem)
        to.write_bytes(MODEL)


@pytest.fixture
def net():
    return Net()


@pytest.fixture
def layout(tmp_path, net):
    return Layout(tmp_path / "models", SOURCE, net)


def ends(layout):
    limit = time.monotonic() + 5
    while layout.state()["state"] == "downloading":
        assert time.monotonic() < limit
        time.sleep(.01)
    return layout.state()


def old(file):
    os.utime(file, (time.time() - 1000,) * 2)


def test_it_is_missing_then_comes_then_is_ready(layout, net):
    assert layout.state() == {"state": "missing", "done": 0, "size": len(MODEL), "writable": True, "problem": ""} and not layout.ready()
    layout.start()
    assert net.half.wait(5)
    assert (layout.state()["state"], layout.state()["done"]) == ("downloading", len(MODEL) // 2) and not layout.ready()
    net.go.set()
    assert ends(layout)["state"] == "ready" and layout.ready() and layout.file().name == "magazine-layout.onnx"


def test_a_second_download_is_refused(layout, net):
    layout.start()
    with pytest.raises(Cannot, match="already"):
        layout.start()
    net.go.set()
    ends(layout)
    with pytest.raises(Cannot, match="already there"):
        layout.start()
    assert net.asked == 1


def test_it_can_be_stopped_and_begun_again(layout, net):
    layout.start()
    assert net.half.wait(5)
    layout.stop()
    assert ends(layout) == {"state": "missing", "done": 0, "size": len(MODEL), "writable": True, "problem": ""}
    net.go.set()
    layout.start()
    assert ends(layout)["state"] == "ready"


def test_what_went_wrong_is_said_until_it_is_tried_again(tmp_path):
    net = Net("example.com took too long")
    layout = Layout(tmp_path, SOURCE, net)
    net.go.set()
    layout.start()
    found = ends(layout)
    assert (found["state"], found["problem"]) == ("missing", "example.com took too long")
    net.problem = None
    layout.start()
    assert ends(layout)["problem"] == ""


def test_another_file_put_there_by_hand_is_refused(layout):
    layout.folder.mkdir()
    layout.file().write_bytes(b"another model")
    assert "copied" in layout.state()["problem"]
    old(layout.file())
    found = layout.state()
    assert found["state"] == "wrong" and "magazine-layout.onnx" in found["problem"] and not layout.ready()
    layout.file().write_bytes(MODEL)
    assert layout.state()["state"] == "ready"


def test_another_file_of_the_same_size_is_refused(layout):
    layout.folder.mkdir()
    layout.file().write_bytes(MODEL[::-1])
    assert layout.state()["state"] == "wrong"


def test_a_file_is_read_once(layout, monkeypatch):
    layout.folder.mkdir()
    layout.file().write_bytes(MODEL)
    assert layout.ready()
    monkeypatch.setattr(layouts.hashlib, "file_digest", None)
    assert layout.ready()


def test_without_space_nothing_is_asked_for(layout, net, monkeypatch):
    monkeypatch.setattr(layouts.shutil, "disk_usage", lambda _: namedtuple("Usage", "free")(1000))
    with pytest.raises(Cannot, match="space"):
        layout.start()
    assert not net.asked


def test_a_folder_that_is_read_only_is_said(layout, net, monkeypatch):
    layout.folder.mkdir()
    read_only(monkeypatch, layout.folder)
    assert not layout.state()["writable"]
    for change in (layout.start, layout.remove):
        with pytest.raises(Cannot, match="written"):
            change()
    assert not net.asked


def test_removing_it_leaves_the_other_models(layout):
    layout.folder.mkdir()
    for name in ("panelglide.onnx", "magazine-layout.onnx"):
        (layout.folder / name).write_bytes(MODEL)
    layout.remove()
    layout.remove()
    assert [f.name for f in layout.folder.iterdir()] == ["panelglide.onnx"]


class Session:
    """Answers as the model does: a row for each block, and last the angle of the page."""

    def run(self, _, given):
        assert given["image"].shape == (1, 3, 800, 800) and given["image"].max() == 1
        assert given["scale_factor"][0] == pytest.approx([800 / 1400, .8]) and given["im_shape"].tolist() == [[800, 800]]
        def row(kind, score, x0, y0, x1, y1):
            return [kind, score, x0, y0, x1, y0, x1, y1, x0, y1]
        rows = np.float32([row(22, .9, 100, 140, 500, 700), row(14, .2, 0, 0, 1000, 1400)])
        return [rows, None, None, None, None, np.float32([[-88.98, 0]])]


def test_what_the_model_says_becomes_blocks():
    blocks, angle = LayoutModel(Session()).detect(np.full((1400, 1000, 3), 255, np.uint8))
    assert angle == pytest.approx(-88.98) and len(blocks) == 1
    assert blocks[0].kind == "text" and blocks[0][1:] == pytest.approx((.9, .1, .1, .5, .5))

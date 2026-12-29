"""The panel finders to choose from, and the model files each needs. Nothing here loads a model."""
import time
from pathlib import Path

OWN, PAIR = "own", "pair"
FILES = {OWN: ("panelglide.onnx",), PAIR: ("inkwell.onnx", "koharu.onnx")}
DONE_BY = {OWN: "own-1", PAIR: "pair-1"}        # saved with the panels, so that a comic is known to be from another finder
SURENESS = {OWN: 60, PAIR: 85}                  # percent, where the admin chose none
LEAST = {OWN: 50, PAIR: 70}
MOST = 90
COPYING = 120       # seconds after the last change of a file in which it may still be copied
BUILT_IN = Path(__file__).with_name(FILES[OWN][0])      # in the images that have it


def by(done_by):
    """The finder that did a comic. Those from before that was saved are from the two models."""
    return OWN if done_by == DONE_BY[OWN] else PAIR


class Finders:
    """Finds the files in the models folder. PanelGlide's own model can also come with the app; one in the folder goes first."""

    def __init__(self, folder, built_in=BUILT_IN):
        self.folder, self.built_in = Path(folder), Path(built_in)

    def files(self, finder):
        inside = [self.folder / name for name in FILES[finder]]
        return [self.built_in] if finder == OWN and not inside[0].is_file() and self.built_in.is_file() else inside

    def missing(self, finder):
        return [file.name for file in self.files(finder) if not file.is_file()]

    def arriving(self, finder):
        """Whether one of its files changed a moment ago, so that it may not be complete yet."""
        for file in self.files(finder):
            try:
                if abs(time.time() - file.stat().st_mtime) < COPYING:
                    return True
            except OSError:
                pass
        return False

    def comes_with_the_app(self, finder):
        return self.files(finder) == [self.built_in]

    def chosen(self, store):
        """The finder the admin chose. Until then the first one that is there, which is kept: it never changes by itself.
        Where comics were done before there was a choice, that is the two models they were done with."""
        if (chosen := store.get("finder")) in FILES:
            return chosen
        ready = [finder for finder in ((PAIR, OWN) if store.any_done() else (OWN, PAIR)) if not self.missing(finder)]
        if ready:
            store.set("finder", ready[0])
        return ready[0] if ready else OWN

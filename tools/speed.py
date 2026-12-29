"""Time each model that is there on generated pages: speed.py MODELS DEVICE"""
import sys
import time

import numpy as np

from panelglide.finders import FILES, Finders
from panelglide.model import load
from panelglide.worker import KINDS


def page(seed, w=1600, h=2400):
    rng = np.random.default_rng(seed)
    im = np.full((h, w, 3), 255, np.uint8)
    y = 60
    while y < h - 300:
        height, x, columns = int(rng.integers(350, 700)), 60, int(rng.integers(1, 4))
        width = (w - 120) // columns
        for _ in range(columns):
            y1, x1 = min(y + height, h - 60), x + width - 30
            im[y:y1, x:x1] = 0
            im[y + 6:y1 - 6, x + 6:x1 - 6] = rng.integers(60, 240, 3)
            x += width
        y += height + 30
    return im


pages = [page(i) for i in range(12)]
finders = Finders(sys.argv[1])
for kind, file in [pair for finder in FILES for pair in zip(KINDS[finder], finders.files(finder))]:
    if not file.is_file():
        print(f"{file.name} is not there", flush=True)
        continue
    started = time.perf_counter()
    model = load(file, kind, sys.argv[2], threads=4)
    ready, times, boxes = time.perf_counter() - started, [], []
    for im in pages:
        started = time.perf_counter()
        boxes.append(len(model.detect(im).boxes))
        times.append(time.perf_counter() - started)
    print(f"{file.name} on {model.device}: median {np.median(times) * 1000:.0f} ms, max {max(times) * 1000:.0f} ms, "
          f"load {ready:.0f} s, boxes {boxes}", flush=True)

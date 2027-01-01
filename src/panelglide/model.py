"""Panel detection with a trained ONNX model."""

import logging

import cv2
import numpy as np

from .columns import LEAST_SCORE, Block
from .detect import Detection
from .order import Box

log = logging.getLogger(__name__)

KEEP = 0.5
MAYBE = 0.25
SURE = 0.7      # of a page, or of one panel
PLAIN = 0.9     # so sure that no library asks for more


def _overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def corners(boxes):
    return [(x, y, x + w, y + h) for x, y, w, h in boxes]


def suppress(corners, scores, limit=0.6):
    """Keep the best of near-identical boxes. Insets inside a larger panel survive."""
    kept = []
    for i in np.argsort(-np.asarray(scores)):
        a = corners[i]
        if all(_overlap(a, corners[j]) <= limit * (_area(a) + _area(corners[j]) - _overlap(a, corners[j])) for j in kept):
            kept.append(i)
    return kept


def decide(corners, scores):
    """Turn scored boxes (x0, y0, x1, y1 as page fractions) into a Detection."""
    corners = np.clip(np.asarray(corners, float).reshape(-1, 4), 0, 1)
    scores = np.asarray(scores, float)
    usable = [i for i in range(len(scores)) if scores[i] >= MAYBE and _area(corners[i]) >= 0.004]
    corners, scores = corners[usable], scores[usable]
    picked = suppress(corners, scores)
    sure = [i for i in picked if scores[i] >= KEEP]
    doubtful = [i for i in picked if scores[i] < KEEP]
    boxes = [Box(float(a), float(b), float(c - a), float(d - b)) for a, b, c, d in corners[sure]]
    seen = ([(float(scores[i]), tuple(map(float, corners[i]))) for i in picked],)
    if not boxes:
        return Detection(reason="no panels", seen=seen)
    # An unsure extra box counts against the page as much as an unsure kept one
    confidence = min([scores[i] for i in sure] + [1 - scores[i] for i in doubtful])
    if len(boxes) == 1:
        return Detection(boxes, float(confidence), "full", "single image", seen=seen)
    return Detection(boxes, float(confidence), "panels", "unsure box" if doubtful else "", float(min(scores[sure])), seen)


class YoloModel:
    """Ultralytics YOLO export with one 'panel' class and no built-in suppression."""

    def __init__(self, session, size=640):
        self.session, self.size = session, size
        self.input = session.get_inputs()[0].name

    def detect(self, rgb):
        h, w = rgb.shape[:2]
        scale = self.size / max(h, w)
        nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
        px, py = (-nw) % 32 // 2, (-nh) % 32 // 2
        canvas = np.full((nh + (-nh) % 32, nw + (-nw) % 32, 3), 114, np.uint8)
        interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
        canvas[py:py + nh, px:px + nw] = cv2.resize(rgb, (nw, nh), interpolation=interpolation)
        data = canvas.transpose(2, 0, 1)[None].astype(np.float32) / 255
        out = self.session.run(None, {self.input: data})[0][0]
        cx, cy, bw, bh, score = out[:5]
        corners = np.stack([(cx - bw / 2 - px) / nw, (cy - bh / 2 - py) / nh,
                            (cx + bw / 2 - px) / nw, (cy + bh / 2 - py) / nh], 1)
        return decide(corners, score)


class RfDetrModel:
    """RF-DETR export with ImageNet normalisation and a fixed square input."""

    def __init__(self, session, panel_class=3):
        self.session, self.panel_class = session, panel_class
        self.size = session.get_inputs()[0].shape[2]

    def detect(self, rgb):
        small = cv2.resize(rgb, (self.size, self.size), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        data = (small - np.float32([0.485, 0.456, 0.406])) / np.float32([0.229, 0.224, 0.225])
        dets, labels = self.session.run(["dets", "labels"], {"input": data.transpose(2, 0, 1)[None]})
        cx, cy, bw, bh = dets[0].T
        score = 1 / (1 + np.exp(-labels[0][:, self.panel_class]))
        return decide(np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], 1), score)


class LayoutModel:
    """PP-DocLayoutV4, which finds the blocks on a page of a magazine."""
    SIZE = 800
    KINDS = ("abstract algorithm aside_text chart content display_formula doc_title figure_title footer footer_image footnote formula_number header header_image image "
             "inline_formula number paragraph_title reference reference_content seal table text vertical_text vision_footnote").split()

    def __init__(self, session):
        self.session = session

    def detect(self, rgb):
        """The blocks, and by how many degrees the page is turned."""
        h, w = rgb.shape[:2]
        small = cv2.resize(rgb, (self.SIZE, self.SIZE), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        rows, *_, turned = self.session.run(None, {"image": small.transpose(2, 0, 1)[None], "im_shape": np.array([[self.SIZE] * 2], np.float32),
                                                   "scale_factor": np.array([[self.SIZE / h, self.SIZE / w]], np.float32)})
        # A row is the kind, the score, and the four corners
        return [Block(self.KINDS[int(r[0])], float(r[1]), *(float(v) for v in (r[2::2].min() / w, r[3::2].min() / h, r[2::2].max() / w, r[3::2].max() / h)))
                for r in rows if r[1] > LEAST_SCORE], float(turned[0][0])


def same_panels(p, q):
    """True if two sets of boxes match one to one."""
    if len(p) != len(q):
        return False
    left = corners(q)
    for a in corners(p):
        match = next((b for b in left if _overlap(a, b) > 0.75 * (_area(a) + _area(b) - _overlap(a, b))), None)
        if match is None:
            return False
        left.remove(match)
    return True


class Mirrored:
    """Trust a model where it finds the same panels in the mirrored page, else show the full page. How sure it is decides the rest, by library."""

    def __init__(self, model):
        self.model, self.device = model, model.device

    def detect(self, rgb):
        found = self.model.detect(rgb)
        if found.mode != "panels":
            return found
        turned = self.model.detect(np.ascontiguousarray(rgb[:, ::-1])).boxes
        same = same_panels(found.boxes, [Box(1 - b.x - b.w, b.y, b.w, b.h) for b in turned])
        if same and found.confidence >= PLAIN:
            return found
        return Detection(found.boxes, found.confidence, "full", "models unsure", found.confidence if same else 0.0, found.seen)


class SecondOpinion:
    """Trust the fast model when it is sure, else a slower one, else show the full page."""

    def __init__(self, first, second, sure=SURE):
        self.first, self.second, self.sure = first, second, sure
        self.device = "/".join(sorted({first.device, second.device}))

    def detect(self, rgb):
        a = self.first.detect(rgb)
        if a.mode == "panels" and a.confidence >= self.sure:
            return a
        b = self.second.detect(rgb)
        if b.mode == "panels" and b.confidence >= self.sure:
            return b
        if a.mode == b.mode == "panels" and same_panels(a.boxes, b.boxes):
            return a
        if a.mode == "panels":      # a start for whoever fixes the page, or its panels in a library that asks for no more
            return Detection(a.boxes, a.confidence, "full", "models unsure", a.sure, a.seen + b.seen)
        boxes = b.boxes or a.boxes
        return Detection(boxes, a.confidence, "full", "models unsure" if boxes else "no panels", seen=a.seen + b.seen if boxes else ())


PROVIDERS = {"nvidia": "CUDAExecutionProvider", "intel": "OpenVINOExecutionProvider"}


def load(path, kind, device="auto", threads=0, warn=log.warning):
    """device: auto, nvidia, intel or cpu. Falls back to the CPU, with a warning, if the GPU is unusable."""
    import onnxruntime
    if device not in ("auto", "nvidia", "intel", "cpu"):
        raise ValueError(f"unknown device: {device}")
    onnxruntime.disable_telemetry_events()     # nothing here reports to anyone
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.log_severity_level = 3  # errors only
    make = {"yolo": YoloModel, "rfdetr": RfDetrModel, "own": lambda session: RfDetrModel(session, 0), "layout": LayoutModel}[kind]
    available = onnxruntime.get_available_providers()
    for name in ("nvidia", "intel") if device == "auto" else (device,):
        if name == "cpu":
            break
        provider = PROVIDERS[name]
        if provider not in available:
            if name == device:
                warn(f"this image has no {name} support, using the CPU")
            continue
        try:
            if name == "nvidia" and hasattr(onnxruntime, "preload_dlls"):
                onnxruntime.preload_dlls()
            # Reserve GPU memory as it is needed, instead of doubling the reservation each time
            settings = {"device_type": "GPU"} if name == "intel" else {"arena_extend_strategy": "kSameAsRequested"}
            session = onnxruntime.InferenceSession(str(path), options, providers=[(provider, settings)])
            if session.get_providers()[0] != provider:
                raise RuntimeError("the GPU could not be opened")
            model = make(session)
            model.detect(np.full((1500, 1000, 3), 255, np.uint8))  # fails here, not in the middle of a comic
            model.device = name
            return model
        except Exception as e:
            warn(f"{name} GPU unavailable, using the CPU: {str(e).splitlines()[0][:200]}")
    model = make(onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"]))
    model.device = "cpu"
    return model

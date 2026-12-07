"""Finding and naming everyday objects offline with EfficientDet-Lite0 (80 COCO objects).

Ported from SightBuddy (TommiMkl/SightBuddy, MIT, (c) 2026 Drophouse Ltd): ``TFLiteObjectAnalyzer``
(the same model, 320x320 input, score floor 0.4, up to 25 results) and ``DetectionRules`` (Find
takes the first detection of the wanted label; Discover asks 0.5, and 0.6 for the animals it got
wrong most). On Windows the model runs on Google's LiteRT runtime (``ai-edge-litert``).

Optional: needs ``pip install ai-edge-litert`` and the model files from
``scripts/download_sight_models.py``. Without them ``available()`` is False and online vision
(or a plain "needs the internet") answers instead.
"""

from __future__ import annotations

import io
import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path

from src.sight.offline.coco import resolve
from src.core.phrases import Phrase

log = logging.getLogger("inzwi.sight.objects")

MODEL_DIR = Path(os.getenv("INZWI_SIGHT_MODEL_DIR", Path(__file__).resolve().parents[3] / "models" / "sight"))
MODEL_FILE = "efficientdet-lite0.tflite"
LABEL_FILE = "labelmap.txt"
INPUT_SIZE = 320
MAX_RESULTS = 25

# DetectionRules (SightBuddy)
DETECTOR_FLOOR = 0.4
DISCOVER_MIN_SCORE = 0.5
DISCOVER_OFTEN_WRONG_MIN_SCORE = 0.6
OFTEN_WRONG = frozenset({"bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"})
DISCOVER_FRAMES_IN_A_ROW = 3  # SightBuddy names an object only after 3 frames in a row
# One still picture has no "frames in a row" to weed out wrong guesses (tested on Windows' abstract
# wallpapers: "person" 0.57, "mouse" 0.74), so a single image asks more, and Inzwi says "I think"
# below SURE_SCORE.
SINGLE_IMAGE_MIN_SCORE = 0.6
SURE_SCORE = 0.75


@dataclass
class Detection:
    label: str
    score: float
    box: tuple[float, float, float, float]  # left, top, right, bottom, 0..1

    @property
    def where(self) -> str:
        """Plain directions for a blind user: left / ahead / right, close / further away."""
        cx = (self.box[0] + self.box[2]) / 2
        side = Phrase("left", "on your left") if cx < 0.35 else Phrase("right", "on your right") if cx > 0.65 \
            else Phrase("ahead", "straight ahead")
        area = max(0.0, self.box[2] - self.box[0]) * max(0.0, self.box[3] - self.box[1])
        if area > 0.25:
            return Phrase("side_close", "{side}, close to you", side=side)
        if area < 0.03:
            return Phrase("side_far", "{side}, further away", side=side)
        return side


def discover_min_score(label: str) -> float:
    return DISCOVER_OFTEN_WRONG_MIN_SCORE if label in OFTEN_WRONG else DISCOVER_MIN_SCORE


def find_target(detections: list[Detection], target: str) -> Detection | None:
    """Find objects: the first detection of the wanted label (no extra threshold)."""
    return next((d for d in detections if d.label.lower() == target.lower()), None)


def discovered(detections: list[Detection], single_image: bool = False) -> list[Detection]:
    """Discover: what is confidently there, best first, one per label."""
    seen: set[str] = set()
    out = []
    for d in sorted(detections, key=lambda d: -d.score):
        need = max(discover_min_score(d.label), SINGLE_IMAGE_MIN_SCORE if single_image else 0.0)
        if d.score >= need and d.label not in seen:
            seen.add(d.label)
            out.append(d)
    return out


def confirmed(frames: list[list[Detection]]) -> list[Detection]:
    """Discover over camera frames: only what every frame names (SightBuddy's frames in a row).
    Returns the last frame's detection of each, so directions describe where it is now."""
    if not frames:
        return []
    per_frame = [{d.label: d for d in discovered(f)} for f in frames]
    common = set(per_frame[0]).intersection(*per_frame[1:])
    return sorted((per_frame[-1][label] for label in common), key=lambda d: -d.score)


class ObjectDetector:
    """EfficientDet-Lite0 on LiteRT. Loaded on first use; thread-safe."""

    def __init__(self, model_dir: Path = MODEL_DIR) -> None:
        self.model_dir = Path(model_dir)
        self._interp = None
        self._labels: list[str] = []
        self._lock = threading.Lock()
        self._failed = False

    def available(self) -> bool:
        if self._failed or not (self.model_dir / MODEL_FILE).is_file():
            return False
        try:
            import ai_edge_litert  # noqa: F401

            return True
        except Exception:
            return False

    def _load(self) -> bool:
        if self._interp is not None:
            return True
        if not self.available():
            return False
        try:
            from ai_edge_litert.interpreter import Interpreter

            self._interp = Interpreter(model_path=str(self.model_dir / MODEL_FILE))
            self._interp.allocate_tensors()
            labels_path = self.model_dir / LABEL_FILE
            self._labels = labels_path.read_text(encoding="utf-8").splitlines() if labels_path.is_file() else []
            log.info("EfficientDet-Lite0 loaded (LiteRT), %d labels", len(self._labels))
            return True
        except Exception as exc:
            log.warning("object detector failed to load: %s", exc)
            self._failed = True
            return False

    def _label(self, class_id: int) -> str:
        labels = self._labels
        # labelmap.txt starts with a "???" background line: class 0 is "person" on line 1.
        idx = class_id + 1 if labels and labels[0].strip() == "???" else class_id
        return labels[idx].strip() if 0 <= idx < len(labels) else ""

    def detect(self, image: bytes) -> list[Detection]:
        with self._lock:
            if not self._load():
                return []
            import numpy as np
            from PIL import Image

            img = Image.open(io.BytesIO(image)).convert("RGB").resize((INPUT_SIZE, INPUT_SIZE))
            interp = self._interp
            inp = interp.get_input_details()[0]
            data = np.asarray(img, dtype=inp["dtype"])[None, ...]
            interp.set_tensor(inp["index"], data)
            interp.invoke()
            outs = [interp.get_tensor(o["index"]) for o in interp.get_output_details()]
        return self._parse(outs)

    def _parse(self, outs: list) -> list[Detection]:
        """The model's fused NMS gives boxes [1,N,4], classes [1,N], scores [1,N], count [1]."""
        import numpy as np

        boxes = next((o[0] for o in outs if o.ndim == 3 and o.shape[-1] == 4), None)
        flat = [o[0] for o in outs if o.ndim == 2]
        count = next((int(o.reshape(-1)[0]) for o in outs if o.size == 1), None)
        if boxes is None or len(flat) < 2:
            return []
        # scores are all in 0..1; classes are whole numbers that may exceed 1
        scores = next((f for f in flat if np.all((f >= 0) & (f <= 1)) and not np.all(f == np.round(f))), flat[-1])
        classes = next(f for f in flat if f is not scores)
        n = min(count if count is not None else len(scores), len(scores), MAX_RESULTS)
        out = []
        for i in range(n):
            score = float(scores[i])
            label = self._label(int(classes[i]))
            if score < DETECTOR_FLOOR or not label or label == "???":
                continue
            top, left, bottom, right = (float(v) for v in boxes[i])  # TFLite order: ymin, xmin, ymax, xmax
            out.append(Detection(label, score, (left, top, right, bottom)))
        return out


def _listed(items: list[Detection]) -> Phrase:
    parts = [Phrase("a_thing_where", "a {thing} {where}", thing=d.label, where=d.where) for d in items]
    if len(parts) == 1:
        return parts[0]
    return Phrase("join_and", "{head} and {last}", head=Phrase.join(parts[:-1], ", "), last=parts[-1])


def _say_found(found: list[Detection]) -> str:
    sure = [d for d in found[:5] if d.score >= SURE_SCORE]
    unsure = [d for d in found[:5] if d.score < SURE_SCORE]
    said: list = []
    if sure:
        said.append(Phrase("i_see", "I can see {things}.", things=_listed(sure)))
    if unsure:
        said.append(Phrase("might_also_see", "I might also see {things}, but I'm not sure.", things=_listed(unsure))
                    if sure else Phrase("might_see", "I might see {things}, but I'm not sure.", things=_listed(unsure)))
    if len({d.label for d in found[:5]}) > 1:
        said.append(Phrase("find_one_hint", "Ask me to find one of them, or to look for something else."))
    else:
        said.append(Phrase("look_else_hint", "Ask me to look for something else, like a chair or your phone."))
    return Phrase.join(said)


NOTHING_SEEN = Phrase("nothing_seen", "I can't make out any everyday objects. Move the camera slowly, with more "
                      "light, and ask again.")


def describe_objects(detector: ObjectDetector, image: bytes, question: str = "") -> str:
    """One still picture (a photo or a screenshot): stricter, since there are no frames to confirm."""
    found = discovered(detector.detect(image), single_image=True)
    return _say_found(found) if found else NOTHING_SEEN


def describe_frames(detector: ObjectDetector, frames: list[bytes]) -> str:
    """Several camera frames: name only what every frame shows."""
    found = confirmed([detector.detect(f) for f in frames])
    return _say_found(found) if found else NOTHING_SEEN


def find_object(detector: ObjectDetector, image: bytes, question: str) -> str:
    wanted = resolve(question)
    if wanted.item is None:
        return Phrase("find_everyday_only", "Offline I can only look for everyday things like a cup, a chair, a "
                      "phone, a bottle or a person. Say one of those, or ask again when we're online.")
    hit = find_target(detector.detect(image), wanted.item)
    if hit is None:
        return Phrase("find_none", "I don't see a {thing}. Turn slowly and ask again.", thing=wanted.item)
    if hit.score < SINGLE_IMAGE_MIN_SCORE:
        return Phrase("find_maybe", "I think there may be a {thing} {where}, but I'm not sure. Move a little closer "
                      "and ask again.", thing=wanted.item, where=hit.where)
    return Phrase("find_yes", "Yes, there's a {thing} {where}.", thing=wanted.item, where=hit.where)

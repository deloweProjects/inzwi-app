"""The 80 everyday objects the offline detector knows (COCO), the words people use for them, and
matching what the user said to one of them.

Ported from SightBuddy (TommiMkl/SightBuddy, MIT, (c) 2026 Drophouse Ltd): ``CocoObjects``,
``CocoEnglish`` (synonyms) and the local path of ``ObjectCommandResolver`` (alias, exact label,
label inside a longer sentence, then a high-confidence fuzzy match). SightBuddy's API path is
not ported: online, Inzwi asks the vision model directly instead."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

COCO_OBJECTS: tuple[str, ...] = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
)

# SightBuddy's English synonyms, plus a few common in Zimbabwe.
ALIASES: dict[str, str] = {
    "bike": "bicycle", "cycle": "bicycle", "motorbike": "motorcycle", "motor cycle": "motorcycle",
    "plane": "airplane", "aeroplane": "airplane", "cellphone": "cell phone", "phone": "cell phone",
    "mobile": "cell phone", "tv screen": "tv", "television": "tv", "telly": "tv", "sofa": "couch",
    "fridge": "refrigerator", "table": "dining table", "plant": "potted plant",
    "trafficlight": "traffic light", "stoplight": "traffic light", "hydrant": "fire hydrant",
    "mug": "cup", "cup": "cup", "glass": "wine glass",
    # added for Inzwi
    "robot": "traffic light", "kombi": "bus", "minibus": "bus", "bag": "backpack", "school bag": "backpack",
    "purse": "handbag", "hair dryer": "hair drier", "remote control": "remote", "people": "person",
    "someone": "person", "anyone": "person", "man": "person", "woman": "person", "child": "person",
}

ACTIVATION = 0.80  # SightBuddy's local threshold
MIN_EMBEDDED_TOKEN = 3


@dataclass
class Resolved:
    item: str | None
    score: float
    how: str  # "alias" | "exact" | "embedded" | "fuzzy" | "none"


def fold(text: str) -> str:
    """Lower case, accents off, letters and digits only, single spaces; simple English plurals off."""
    t = unicodedata.normalize("NFD", (text or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^\w\s]", " ", t)
    words = [re.sub(r"(?<=[a-z]{3})(es|s)$", "", w) if w not in ("glass", "bus", "skis", "scissors") else w
             for w in t.split()]
    return " ".join(words)


def _has_phrase(text: str, term: str) -> bool:
    return bool(term) and f" {term} " in f" {text} "


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _fuzzy(inp: str, item: str) -> float:
    dist = 1 - _levenshtein(inp, item) / max(len(inp), len(item), 1)
    it, ii = set(item.split()), set(inp.split())
    overlap = len(ii & it) / len(it) if it and ii else 0.0
    contain = 1.0 if item in inp or inp in item else 0.0
    return max(0.0, min(1.0, dist * 0.55 + overlap * 0.30 + contain * 0.15))


def resolve(spoken: str) -> Resolved:
    """Which detector label the user meant: "my mug" -> cup, "the fridge" -> refrigerator."""
    norm = fold(spoken)
    if not norm:
        return Resolved(None, 0.0, "none")
    aliases = {fold(k): v for k, v in ALIASES.items()}
    if norm in aliases:
        return Resolved(aliases[norm], 1.0, "alias")
    for item in COCO_OBJECTS:
        if fold(item) == norm:
            return Resolved(item, 1.0, "exact")
    tokens, compact = set(norm.split()), norm.replace(" ", "")
    best: tuple[float, int, int, str] | None = None
    terms = [(fold(i), i) for i in COCO_OBJECTS] + list(aliases.items())
    for term, item in terms:
        parts = term.split()
        if _has_phrase(norm, term):
            score = 1.0
        elif all(p in tokens for p in parts):
            score = 0.98
        elif any(p in tokens for p in parts):
            score = 0.93
        elif any(len(p) >= MIN_EMBEDDED_TOKEN and p in compact for p in parts):
            score = 0.86
        else:
            continue
        key = (score, len(parts), -COCO_OBJECTS.index(item), item)
        if best is None or key > best:
            best = key
    if best is not None:
        return Resolved(best[3], best[0], "embedded")
    scored = max(((max(_fuzzy(norm, fold(i)), 0.0), i) for i in COCO_OBJECTS))
    if scored[0] >= ACTIVATION:
        return Resolved(scored[1], scored[0], "fuzzy")
    return Resolved(None, scored[0], "none")

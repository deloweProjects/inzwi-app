"""Light level from pixel brightness (no model needed).

Ported from SightBuddy's ``LightLevelAnalyzer`` (TommiMkl/SightBuddy, MIT, (c) 2026 Drophouse
Ltd): average luminance sampled across the frame, as 0-100 %, on the same seven-step scale."""

from __future__ import annotations

import io
from src.core.phrases import Phrase

# (upper bound in %, words). Same bands as SightBuddy.
LEVELS: tuple[tuple[int, str], ...] = (
    (10, "very dark"), (25, "dark"), (45, "dim"), (60, "moderately lit"), (75, "bright"),
    (90, "very bright"), (101, "extremely bright"),
)
NEXT_STEP = {
    "very dark": "A light is probably off, or the camera is covered.",
    "dark": "A light may be off.",
    "extremely bright": "The camera may be pointing at a lamp or a window.",
}


def light_percent(image: bytes) -> int | None:
    """Average luminance as 0-100 (None if the image can't be read)."""
    try:
        from PIL import Image, ImageStat

        img = Image.open(io.BytesIO(image)).convert("L")
        img.thumbnail((256, 256))  # a sample is enough, as SightBuddy reads every 16th byte
        return max(0, min(100, int(ImageStat.Stat(img).mean[0] / 255 * 100)))
    except Exception:
        return None


def light_words(percent: int) -> str:
    return next(words for limit, words in LEVELS if percent < limit)


def describe_light(image: bytes) -> str:
    pct = light_percent(image)
    if pct is None:
        return ""
    words = light_words(pct)
    extra = NEXT_STEP.get(words, "")
    said = Phrase("light", "It's {words}, about {pct} percent light.", pct=pct,
                  words=Phrase(f"light_{words.replace(' ', '_')}", words))
    return Phrase.join([said, Phrase(f"light_hint_{words.replace(' ', '_')}", extra) if extra else ""])

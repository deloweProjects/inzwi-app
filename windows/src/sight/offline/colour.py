"""The colour of the thing in the middle of the picture (no model needed).

Ported from SightBuddy's ``ColorIdAnalyzer`` (TommiMkl/SightBuddy, MIT, (c) 2026 Drophouse Ltd):
a small centre patch (about 10 % of the shorter side), the per-channel **median** (robust to
edges and highlights), then HSV bands with brown and beige for warm, muted hues."""

from __future__ import annotations

import colorsys
import io
from statistics import median_low
from src.core.phrases import Phrase


def colour_name(r: int, g: int, b: int) -> str:
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    hue = h * 360
    if v < 0.13:
        return "black"
    if v > 0.80 and s < 0.18:
        return "white"
    if s < 0.15:
        return "grey"
    if 10 <= hue <= 50:
        if v < 0.55 and s > 0.2:
            return "brown"
        if s < 0.35 and v > 0.6:
            return "beige"
    for limit, name in ((15, "red"), (40, "orange"), (70, "yellow"), (160, "green"), (200, "cyan"),
                        (260, "blue"), (290, "purple"), (340, "pink")):
        if hue < limit:
            return name
    return "red"


def centre_rgb(image: bytes) -> tuple[int, int, int] | None:
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(image)).convert("RGB")
        w, h = img.size
        patch = max(8, min(48, min(w, h) // 10))
        x, y = (w - patch) // 2, (h - patch) // 2
        raw = img.crop((x, y, x + patch, y + patch)).tobytes()  # R, G, B, R, G, B, ...
        return tuple(int(median_low(raw[c::3])) for c in range(3))  # type: ignore[return-value]
    except Exception:
        return None


def describe_colour(image: bytes) -> str:
    rgb = centre_rgb(image)
    if rgb is None:
        return ""
    return Phrase("colour", "It looks {colour}. Hold the thing in the middle of the camera to check another colour.",
                  colour=colour_name(*rgb))

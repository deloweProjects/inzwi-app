"""Offline sight: on-device vision, no internet. Ported from SightBuddy (TommiMkl/SightBuddy, MIT,
(c) 2026 Drophouse Ltd), adapted to Windows.

* ``light.py``   light level, SightBuddy's seven-step scale (pixel maths).
* ``colour.py``  colour of the centre patch, SightBuddy's median + HSV bands (pixel maths).
* ``text.py``    reading text with the OCR built into Windows (SightBuddy uses ML Kit, Android-only).
* ``objects.py`` finding / naming 80 everyday objects: SightBuddy's EfficientDet-Lite0 model and
                 detection rules, on LiteRT (optional install).
* ``coco.py``    the 80 object names, synonyms, and matching what the user said.

``OfflineSight`` routes a task to whichever of these can run; ``available(task)`` says if it can.
"""

from src.sight.offline.engine import OfflineSight

__all__ = ["OfflineSight"]

"""Routes an offline sight task to the on-device capability that can do it right now."""

from __future__ import annotations

from typing import Callable

from src.sight.offline import text as ocr
from src.sight.offline.colour import describe_colour
from src.sight.offline.light import describe_light
from src.sight.offline.objects import NOTHING_SEEN, ObjectDetector, describe_frames, describe_objects, find_object
from src.sight.tasks import SightTask
from src.core.phrases import Phrase

Capability = Callable[[bytes, str], str]  # (image, question) -> answer ('' = couldn't)


class OfflineSight:
    """Light and colour: always. Text: Windows OCR (built in). Objects: when the detector is installed."""

    def __init__(self, capabilities: dict[SightTask, Capability] | None = None,
                 detector: ObjectDetector | None = None, ocr_available: Callable[[], bool] = ocr.available) -> None:
        self.detector = detector if detector is not None else ObjectDetector()
        self._ocr_available = ocr_available
        self.capabilities: dict[SightTask, Capability] = {
            SightTask.LIGHT: lambda image, q: describe_light(image),
            SightTask.COLOUR: lambda image, q: describe_colour(image),
            SightTask.READ_TEXT: ocr.describe_text,
            SightTask.FIND: lambda image, q: find_object(self.detector, image, q),
            SightTask.DESCRIBE: lambda image, q: describe_objects(self.detector, image, q),
        }
        self.capabilities.update(capabilities or {})
        self._custom = set(capabilities or {})

    def available(self, task: SightTask) -> bool:
        if task not in self.capabilities:
            return False
        if task in self._custom:
            return True
        if task is SightTask.READ_TEXT:
            return self._ocr_available()
        if task in (SightTask.FIND, SightTask.DESCRIBE):
            return self.detector.available()
        return True

    def see(self, task: SightTask, image: bytes, question: str = "") -> str:
        cap = self.capabilities.get(task)
        return cap(image, question) if cap is not None and image and self.available(task) else ""

    def see_frames(self, task: SightTask, frames: list[bytes], question: str = "") -> str:
        """Several camera frames: DESCRIBE confirms objects across them; other tasks use the last frame."""
        frames = [f for f in frames if f]
        if not frames or not self.available(task):
            return ""
        if task is SightTask.DESCRIBE and SightTask.DESCRIBE not in self._custom:
            return with_light(describe_frames(self.detector, frames), frames[-1])
        return self.see(task, frames[-1], question)





def with_light(said: str, image: bytes) -> str:
    """"I can't make out any objects" alone leaves a blind user with nothing. The light level always
    works offline: say that instead (it often explains why nothing was found)."""
    if said != NOTHING_SEEN:
        return said
    light = describe_light(image)
    return Phrase("nothing_but_light", "I can't name any objects, but here's what I can tell: {light}", light=light) \
        if light else said

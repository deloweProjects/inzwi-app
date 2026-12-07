"""The one entry point: ``Sight.see(task, image, question)`` picks online or offline and always
returns something Inzwi can say."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

from src.sight.images import CameraCovered, from_file
from src.sight.reading import Reader
from src.sight.tasks import SightTask
from src.core.phrases import Phrase

Source = Callable[[], "tuple[bytes, str] | None"]  # () -> (image bytes, mime) or None

log = logging.getLogger("inzwi.sight")

# Phrases (src/core/phrases.py): Shona / Ndebele in src/language/access_phrases.py under the same id.
NO_IMAGE = Phrase("sight_no_image", "I couldn't get a picture. Check that the camera or screen is available, "
                  "then try again.")
NO_CAMERA = Phrase("sight_no_camera", "I can't reach a camera. Plug one in, or install the camera support "
                   "(opencv-python), then ask me again. I can look at your screen instead.")
CAMERA_COVERED = Phrase("sight_covered", "The camera is on but I only see black. It may be covered or switched off: "
                        "check the privacy shutter or the camera key, then ask me again.")
NO_FILE = Phrase("sight_no_file", "I couldn't open that picture. Say the file name again, or ask me to look at "
                 "the screen.")
NEEDS_INTERNET = {
    SightTask.FIND: Phrase("sight_find_offline", "Offline I can only find everyday things once the object finder "
                           "is installed. I can still read text, and tell you the light or a colour. Try again when "
                           "we're back online."),
}
NEEDS_INTERNET_DEFAULT = Phrase("sight_needs_internet", "Describing pictures needs the internet right now. I can "
                                "still read text, and tell you the light or a colour. Try again when we're back online.")
FAILED = Phrase("sight_failed", "I couldn't make out the picture. Try again, maybe with more light or a little closer.")


@dataclass
class SightAnswer:
    text: str
    source: str  # "online" | "offline" | "none"
    task: SightTask
    mode: str = ""   # screen only: read | summarise | describe | interface | find
    notes: str = ""  # screen only: details for the agent acting for the user; never spoken

    @property
    def ok(self) -> bool:
        return self.source != "none"


class Sight:
    """Online first (best answers), offline when there's no internet or online failed."""

    def __init__(self, online: Any = None, offline: Any = None, sources: dict[str, Source] | None = None) -> None:
        self.online = online
        self.offline = offline
        self.sources: dict[str, Source] = dict(sources or {})  # "screen", "camera" (plugged in by the app)
        self.reader = Reader()  # what's left after reading the first part of a page aloud

    def look_screen(self, question: str = "", title: str = "", language: str = "en") -> SightAnswer:
        """Answer the person's question about their screen the way a blind user needs it.

        Online, the vision model picks the mode (read the words, summarise, describe a picture, act as
        the interface, or find something) and keeps layout details in ``notes`` for the agent. Long
        text is read a part at a time ("read on"). Offline, Windows OCR reads the words."""
        task = SightTask.SCREEN
        grab = self.sources.get("screen")
        try:
            got = grab() if grab is not None else None
        except Exception as exc:
            log.warning("[sight] screen source failed: %s", exc)
            got = None
        if not got or not got[0]:
            return SightAnswer(NO_IMAGE, "none", task)
        image, mime = got
        if self.online is not None and self.online.available():
            view = self.online.screen(image, question, title=title, mime=mime, language=language)
            if view is not None:
                say = self.reader.start(view.text) if view.mode == "read" else view.say
                if view.mode != "read":
                    self.reader.rest = ""
                return SightAnswer(say, "online", task, view.mode, view.notes)
            log.info("[sight] online screen failed; trying offline reading")
        answer = self.see(SightTask.READ_TEXT, image, question, mime=mime, language=language)
        return SightAnswer(answer.text, answer.source, task, "read" if answer.ok else "")

    def read_on(self) -> SightAnswer:
        """The next part of the text being read."""
        more = self.reader.has_more
        return SightAnswer(self.reader.read_on(), "offline" if more else "none", SightTask.READ_TEXT, "read")

    def look(self, task: SightTask, source: str = "screen", question: str = "", path: str | None = None,
             language: str = "en") -> SightAnswer:
        """Get a picture from ``source`` ("screen", "camera" or "file" with ``path``) and look at it."""
        if source == "file":
            got = from_file(path or "")
            if got is None:
                return SightAnswer(NO_FILE, "none", task)
        else:
            grab = self.sources.get(source)
            try:
                got = grab() if grab is not None else None
            except CameraCovered:
                return SightAnswer(CAMERA_COVERED, "none", task)
            except Exception as exc:
                log.warning("[sight] %s source failed: %s", source, exc)
                got = None
            if not got or not got[0]:
                return SightAnswer(NO_CAMERA if source == "camera" else NO_IMAGE, "none", task)
        image, mime = got
        frames = self.sources.get(f"{source}_frames")
        online_ok = self.online is not None and self.online.available()
        if frames is not None and not online_ok and hasattr(self.offline, "see_frames") \
                and self.offline.available(task) and task is SightTask.DESCRIBE:
            try:
                text = self.offline.see_frames(task, [image, *frames()], question)
            except CameraCovered:
                text = ""  # the first frame was fine; describe that one alone
            except Exception as exc:
                log.warning("[sight] frames failed: %s", exc)
                text = ""
            if text:
                return SightAnswer(text, "offline", task)
        return self.see(task, image, question, mime=mime, language=language)

    def see(self, task: SightTask, image: bytes | None, question: str = "", mime: str = "image/png",
            language: str = "en") -> SightAnswer:
        if not image:
            return SightAnswer(NO_IMAGE, "none", task)
        if self.online is not None and self.online.available():
            text = self.online.see(task, image, question, mime=mime, language=language)
            if text:
                return SightAnswer(self._paged(task, text), "online", task)
            log.info("[sight] online failed for %s; trying offline", task.value)
        if self.offline is not None and self.offline.available(task):
            text = self.offline.see(task, image, question)
            if text:
                return SightAnswer(self._paged(task, text), "offline", task)
        online_down = self.online is None or not self.online.available()
        if online_down:
            return SightAnswer(NEEDS_INTERNET.get(task, NEEDS_INTERNET_DEFAULT), "none", task)
        return SightAnswer(FAILED, "none", task)

    def _paged(self, task: SightTask, text: str) -> str:
        """Read text a part at a time; any other answer clears what was left to read."""
        if task is SightTask.READ_TEXT:
            return self.reader.start(text)
        self.reader.rest = ""
        return text

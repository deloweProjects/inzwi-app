"""Sight: Inzwi's eyes. Describe what's in a picture, read its text, find something, tell a colour
or the light, from the screen, the camera or a photo file.

    sight = Sight(online=OnlineSight(client, model), offline=OfflineSight())
    answer = sight.see(SightTask.READ_TEXT, image, question, language)   # SightAnswer

Online (CAIMEx vision) when the internet is up, offline (on-device models, ported from SightBuddy)
when it isn't. May import: core. See README.md in this folder and docs/MODULES.md."""

from src.sight.sight import Sight, SightAnswer
from src.sight.tasks import SightTask, parse_task

__all__ = ["Sight", "SightAnswer", "SightTask", "parse_task"]

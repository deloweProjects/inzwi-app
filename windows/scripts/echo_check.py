"""Does the microphone hear Inzwi's own voice? Run before relying on hands-free answers.

    .venv\\Scripts\\python scripts\\echo_check.py

Inzwi says a sentence through the speakers, then listens the way hands-free answers do (after the
same settle delay) and transcribes what the mic picked up. Stay silent while it runs.
- Nothing heard: hands-free answers are safe here.
- It heard its own sentence: use a headset, turn the speakers down, or set INZWI_FOLLOW_UP=0.
Modules: speech (VoiceIO), app (main.is_echo / FOLLOW_UP_SETTLE_S).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core import config  # noqa: F401,E402  (loads .env)
from src.core.contracts import LanguageMode  # noqa: E402
from src.main import FOLLOW_UP_SECONDS, FOLLOW_UP_SETTLE_S, is_echo  # noqa: E402
from src.speech import VoiceIO  # noqa: E402

SENTENCE = "This is an echo test. If you can read this back, the microphone can hear my voice."


def main() -> int:
    voice = VoiceIO(None)
    voice.warm_up()
    print("Speaking... stay quiet.")
    voice.speak(SENTENCE, LanguageMode.EN)
    voice.earcon("listening")
    time.sleep(FOLLOW_UP_SETTLE_S)
    wav = voice.listen_once(max_seconds=FOLLOW_UP_SECONDS)
    heard = voice.transcribe(wav, LanguageMode.EN) if wav else ""
    print(f"Mic heard: {heard!r}")
    if not heard.strip():
        print("OK: the mic heard nothing. Hands-free answers are safe on this setup.")
        return 0
    if is_echo(heard, SENTENCE):
        print("ECHO: the mic heard Inzwi's own voice. Inzwi will ignore it, but for reliable hands-free "
              "answers use a headset, lower the speakers, or set INZWI_FOLLOW_UP=0.")
        return 1
    print("The mic heard something else (room noise or a voice). Try again somewhere quieter.")
    return 2


if __name__ == "__main__":
    sys.exit(main())

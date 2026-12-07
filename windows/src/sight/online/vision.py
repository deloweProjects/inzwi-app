"""Online sight through CAIMEx vision (OpenAI-compatible ``chat.completions`` with an image).

One prompt per task. Answers for the user are short spoken English that end with what they can do
next; SCREEN answers are notes for the agent's planner (exact on-screen text, not spoken)."""

from __future__ import annotations

import base64
import logging
import os
import re
from typing import Any

from src.core import netstate
from src.sight.images import prepare
from src.sight.online.screen import ScreenView, build_prompt, parse
from src.sight.tasks import SightTask

log = logging.getLogger("inzwi.sight.online")

VISION_MODEL = os.getenv("CAIMEX_VISION_MODEL", "caimex/auto")
VISION_TIMEOUT_S = float(os.getenv("INZWI_SIGHT_TIMEOUT_S", "25"))
MAX_TOKENS = int(os.getenv("INZWI_SIGHT_MAX_TOKENS", "400"))
SCREEN_MAX_TOKENS = 1600   # read mode copies the whole main text
SCREEN_MAX_SIDE = 1600     # screen text is small; keep more pixels than for photos
SCREEN_SENTENCES = 3

# Most sentences a spoken answer may have. The model is asked for this and the answer is cut to fit:
# the user listens to every word, so a long answer is slow and hard to follow.
# READ_TEXT isn't cut: the words are the answer, and Sight reads them a part at a time.
SENTENCES: dict[SightTask, int] = {SightTask.DESCRIBE: 3, SightTask.FIND: 2, SightTask.COLOUR: 2, SightTask.LIGHT: 2}
_SPOKEN = ("You are the eyes of Inzwi, an assistant for a blind person. Answer in plain spoken English: "
           "no markdown, no lists, no emojis, at most {n} short sentences of about 12 words each; leave "
           "out small details nobody asked about. Be concrete and honest; say "
           "when you are unsure or the picture is blurry, dark or cut off, and say how to fix it "
           "(move closer, more light, tilt it). ")
PROMPTS: dict[SightTask, str] = {
    SightTask.DESCRIBE: _SPOKEN.format(n=3) + "Describe what is in the picture, most important first: "
                        "people, objects, any text, and where things are (left, middle, right, near, far). "
                        "End by offering one useful next step, like reading the text you saw.",
    SightTask.READ_TEXT: ("You are the eyes of Inzwi, an assistant for a blind person. Plain text, no markdown. "
                          "Say in a few words what it is (a letter, a sign, a label, a medicine box), then copy "
                          "ALL of its text word for word, in reading order. Do not summarise; Inzwi reads it "
                          "aloud a part at a time. Skip decoration, logos and page furniture. If the picture "
                          "is blurry, cut off or has no readable text, say so and how to fix it (closer, "
                          "flatter, more light)."),
    SightTask.FIND: _SPOKEN.format(n=2) + "The person is looking for something (in their question). Say "
                    "whether it is in the picture and where, using left, right, top, bottom, near or far. "
                    "If it isn't there, say what is there instead.",
    SightTask.COLOUR: _SPOKEN.format(n=2) + "Name the main colour of the thing in the middle of the "
                      "picture in everyday words (navy blue, light grey), and any pattern.",
    SightTask.LIGHT: _SPOKEN.format(n=2) + "The person wants to know about the light. Start with a direct "
                     "answer: yes, a light looks on; no, the lights look off; or you can't tell. Then say "
                     "whether the place looks bright, dim or dark. Don't describe people or objects.",
    SightTask.SCREEN: "You are the eyes of Inzwi, a screen assistant for a blind user. Describe this "
                      "screenshot of a Windows app for the task below. Transcribe the important visible "
                      "text exactly (titles, headings, numbers, names, email senders and subjects, button "
                      "labels). Plain text, at most 12 short lines, no markdown. Write in English (it is "
                      "fed back to the planner, not spoken).",
}


def fit_sentences(text: str, most: int | None) -> str:
    """Cut a spoken answer to ``most`` sentences, keeping the last one (it offers the next step)."""
    if not most or not text:
        return text
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text) if p]
    if len(parts) <= most:
        return text
    return " ".join(parts[:most - 1] + parts[-1:]) if most > 1 else parts[0]


class OnlineSight:
    """CAIMEx vision. ``client`` is an ``openai.OpenAI``-style client (the brain's, passed in by the app)."""

    def __init__(self, client: Any | None, model: str = VISION_MODEL, timeout: float = VISION_TIMEOUT_S,
                 breaker: Any = None, max_tokens: int = MAX_TOKENS) -> None:
        self.client = client
        self.max_tokens = max_tokens
        self.model = model
        self.timeout = timeout
        self.breaker = breaker if breaker is not None else netstate.CAIMEX
        self.last_error = ""

    def available(self) -> bool:
        return self.client is not None and not self.breaker.is_down

    def see(self, task: SightTask, image: bytes, question: str = "", mime: str = "image/png",
            language: str = "en", shrink: bool = True, title: str = "") -> str:
        """The answer, or '' when it failed (the caller then says so or falls back to offline)."""
        prompt = PROMPTS[task]
        if question:
            prompt += f"\nThe person asked: {question}" if task is not SightTask.SCREEN else f"\nUser task: {question}"
        if task is SightTask.SCREEN:
            if title:
                prompt += f"\nThe window's real title is: {title} (use it; don't guess the app's name)."
            prompt += f"\nUser language: {language}"
        return fit_sentences(self._ask(prompt, image, mime, shrink, self.max_tokens), SENTENCES.get(task))

    def screen(self, image: bytes, question: str = "", title: str = "", mime: str = "image/png",
               language: str = "en") -> ScreenView | None:
        """Look at the screen for the person's question: the model picks read, summarise, describe,
        interface or find, and separates what's spoken from notes for the agent. None on failure."""
        raw = self._ask(build_prompt(question, title, language), image, mime, True, max(self.max_tokens, SCREEN_MAX_TOKENS),
                        max_side=SCREEN_MAX_SIDE)
        view = parse(raw)
        if view is not None:
            view.say = fit_sentences(view.say, SCREEN_SENTENCES)
        return view

    def _ask(self, prompt: str, image: bytes, mime: str, shrink: bool, max_tokens: int,
             max_side: int | None = None) -> str:
        if not self.available() or not image:
            return ""
        if shrink:
            image, mime = prepare(image, max_side) if max_side else prepare(image)
        b64 = base64.b64encode(image).decode("ascii")
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ]}],
                temperature=0.1,
                timeout=self.timeout,
                max_tokens=max_tokens,
            )
            self.breaker.mark_up()
            return str(resp.choices[0].message.content or "").strip()
        except Exception as exc:
            self.breaker.record_failure(exc)
            self.last_error = f"vision failed: {exc}"
            log.warning(self.last_error)
            return ""

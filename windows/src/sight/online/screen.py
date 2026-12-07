"""Looking at the screen for a blind user: the model decides how to answer, and splits what the user
hears from what only the assistant needs.

The person cares about their task, not about the app's layout. So the vision model first picks a
mode from what they asked:

- read:      they want the words (an email, an article, a letter, a message). Main content only,
             word for word, in reading order; menus, sidebars, toolbars and buttons are skipped.
- summarise: they want the gist ("what's this about", "anything important", a long page).
- describe:  they ask what something looks like (a photo, a chart, a video frame, a picture in a page).
- interface: they want to know where they are or what they can do ("what's on my screen",
             "where am I", "how do I..."). Inzwi is their interface: name the app or page and the
             one thing that matters, then what they can do next, as things they can say.
- find:      is something there? Yes or no, and what it says.

``say`` is spoken. ``notes`` (exact labels, titles, other content, positions) go to the agent
that acts for the user and are never read out. ``text`` is the full main text for read mode, so
Inzwi can read on without asking the model again."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

MODES = ("read", "summarise", "describe", "interface", "find")

SCREEN_PROMPT = """You are the eyes of Inzwi for a blind person, looking at their screen. They cannot see it. They care \
only about their task; the app's layout, colours, panels, icons and positions are of no use to them.

First choose ONE mode from what they asked:
- "read": they want the words (read this, read the email, article, message or page, what does it say). \
Copy word for word, in reading order, into "text", ONLY the part they asked for: "the last message" is \
just that one message, "the first email" just that one; if they name no part, the main content from the \
top. Leave out menus, sidebars, toolbars, tabs, buttons, ads, the app's own labels, and status clutter \
(progress lines, timers, counters, checklists, "ran a command", +/- numbers). Do not summarise.
- "summarise": they want the gist (what is this about, summarise, anything important, main points).
- "describe": they ask what something looks like (a photo, picture, chart, video, design).
- "interface": they want to know where they are or what they can do (what is on my screen, where am I, \
what can I do, how do I). You are their interface: say which app or page it is and the one thing that \
matters for them, then at most two things they can do next, phrased as things they can ask you.
- "find": they ask whether something is there. Say yes or no first, then what it says.

Reply with JSON only:
{"mode": "read|summarise|describe|interface|find",
 "say": "what Inzwi says out loud",
 "text": "read mode only: the full main text, word for word; otherwise empty",
 "notes": "for the assistant acting for them, never spoken: app and page, exact titles, button and field \
labels, anything else on screen that may help it act"}

Rules for "say": plain spoken English, no markdown, at most 3 short sentences (in read mode leave it \
empty; Inzwi reads "text" itself). Only what serves their task. Never describe layout or colours unless \
they asked. If the screen is blank, locked or unclear, say so and how to fix it. End with what they can do next."""


@dataclass
class ScreenView:
    mode: str
    say: str
    text: str = ""
    notes: str = ""


def build_prompt(question: str, title: str = "", language: str = "en") -> str:
    prompt = SCREEN_PROMPT
    if title:
        prompt += f"\nThe window's real title is: {title} (use it; don't guess the app's name)."
    if language and language != "en":
        prompt += f"\nWrite \"say\" in this language: {language}. Keep \"text\" in the screen's own language."
    return prompt + f"\nThe person asked: {question or 'What is on my screen?'}"


def parse(raw: str) -> ScreenView | None:
    """The model's JSON, tolerating code fences or text around it. None if there's nothing usable."""
    raw = (raw or "").strip()
    match = re.search(r"\{.*\}", raw, re.S)
    data = None
    if match:
        try:
            data = json.loads(match.group(0))
        except ValueError:
            data = None
    if not isinstance(data, dict):
        # Not JSON: treat the reply as plain speech rather than lose it.
        return ScreenView("interface", raw) if raw else None
    mode = str(data.get("mode") or "").strip().lower()
    mode = "summarise" if mode == "summarize" else mode
    if mode not in MODES:
        mode = "interface"
    view = ScreenView(mode, str(data.get("say") or "").strip(), str(data.get("text") or "").strip(),
                      str(data.get("notes") or "").strip())
    if mode == "read" and not view.text:
        view.mode = "summarise" if view.say else view.mode
    return view if (view.say or view.text) else None

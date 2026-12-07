# sight: Inzwi's eyes

Describe what's in a picture, read its text, find something, tell a colour or the light, from
the **camera** (the world in front of the user), the **screen** (images, scanned PDFs, apps the
accessibility tree can't read) or a **photo file**. May import: **core**. Used by: brain (the
agent's `see` tool and its screenshot fallback, the offline camera commands) and the app layer,
which plugs in the image sources.

```
sight/
  sight.py        Sight: see(task, image) / look(task, source) / look_screen(question, title) / read_on()
                  -> SightAnswer(text, source, task, mode, notes)
  reading.py      Reader: long text is read a part at a time (about 90 words), "read on" for more
  tasks.py        SightTask: describe, read_text, find, colour, light, screen; parse_task(request)
  images.py       prepare() (shrink to 1280 px JPEG), from_file(), from_camera() (needs opencv-python)
  online/         CAIMEx vision: OnlineSight(client, model).see(...), one prompt per task;
                  .screen(...) with screen.py: the screen modes below
  offline/        on-device, ported from SightBuddy: OfflineSight; light.py, colour.py (pixel maths),
                  text.py (Windows' built-in OCR), objects.py + coco.py (EfficientDet-Lite0 on LiteRT)
```

**Online first, offline as fallback.** `Sight.see` asks CAIMEx vision when the internet is up;
if it's down or fails, it asks `OfflineSight` if that can do the task; otherwise it says plainly
what needs the internet and what still works. It always returns something Inzwi can say.

**The screen, for a blind user** (`Sight.look_screen`). The person cares about their task, not the
app's layout. The vision model picks one mode from what they asked, and splits its answer:

| Mode | When | What the user hears |
|---|---|---|
| read | "read me this email", "what does it say" | the main content word for word, a part at a time; no menus, sidebars or buttons. "Say read on for more." |
| summarise | "what's this about", "anything important" | the gist in up to 3 sentences |
| describe | "what does this photo look like", a chart | the picture itself |
| interface | "what's on my screen", "where am I", "how do I..." | the app or page, the one thing that matters, and up to two things they can ask next |
| find | "is there a battery warning" | yes or no, then what it says |

`say` (spoken) and `notes` (exact labels, titles, layout) are kept apart: notes go to the agent
that acts for the user and are never read out. The agent's `see` tool returns `SAY: ...` and
`NOTES (for you only, never read out): ...`. The window's real title is passed in, so the model
doesn't guess the app's name. Offline, Windows OCR reads the screen's words instead.

**Reading a part at a time.** Any text read aloud (screen, camera or photo, online or offline) is
read about 90 words at a time, cut at a sentence end. "Read on", "keep reading" or "read more"
reads the next part (`Sight.read_on`).

**One vision path.** The brain's screenshot fallback (`CaimexClient.describe_image`, used by the
agent loop and the Gmail intent) calls `OnlineSight` with `SightTask.SCREEN`; no other module
calls a vision model.

**How the user reaches it**

| Say | Goes to |
|---|---|
| "What's in front of me?", "What do you see?" | camera, `describe` |
| "Read this with the camera", "What does this letter say?" | camera, `read_text` |
| "Is there a cup in front of me?" | camera, `find` |
| "What colour is this?" | camera, `colour` (works offline) |
| "Is the light on?", "Is it dark in here?" | camera, `light` (works offline) |
| "Read this with the camera" with no internet | Windows OCR (works offline) |
| "Read on", "Keep reading", "Read more" | the next part of what's being read |
| "Is there a cup in front of me?" / "What's in front of me?" with no internet | object finder (offline once installed) |
| anything else about pictures, online | the agent's `see` tool (camera, screen or a file) |

## Offline: ported from SightBuddy

Adapted from [TommiMkl/SightBuddy](https://github.com/TommiMkl/SightBuddy) (MIT, (c) 2026
Drophouse Ltd; see `THIRD_PARTY_NOTICES.md`), from Kotlin/Android to Python/Windows:

| Capability | SightBuddy | Inzwi | Needs |
|---|---|---|---|
| Light | `LightLevelAnalyzer`: mean luminance, 7 bands | `light.py`: same bands, "about 62 percent light" | nothing |
| Colour | `ColorIdAnalyzer`: median of a centre patch, HSV bands incl. brown/beige | `colour.py`: same | nothing |
| Read text | Google ML Kit (Android only) | `text.py`: `Windows.Media.Ocr` through PowerShell, about 1 s | nothing (built into Windows) |
| Find / name objects | `TFLiteObjectAnalyzer` (EfficientDet-Lite0), `DetectionRules`, `ObjectCommandResolver` (local path), `CocoEnglish` | `objects.py` (same model, floor 0.4, Find/Discover rules, left/right/ahead, close/far), `coco.py` (80 labels, synonyms, matcher) | `pip install ai-edge-litert` and `scripts/download_sight_models.py` |

**Wrong guesses.** SightBuddy names an object only after seeing it in 3 camera frames in a row.
Inzwi does the same with the camera (3 frames about 0.3 s apart). A single photo or screenshot has
no frames to confirm, so it needs a score of 0.6 and Inzwi says "I might see..., but I'm not
sure" below 0.75. Tested on Windows' abstract wallpapers: without this it said "a person" on a blur.
Still not perfect on abstract art (it calls the Windows 11 bloom "a vase").

Not ported: SightBuddy's live camera loops (continuous scanning, page-corner guidance,
haptics), its on-device Gemma chat, and the resolver's OpenAI fallback (online, Inzwi asks the
vision model directly). Each is a good next piece; add it as one file under `offline/` and
register it in `OfflineSight`.

**Install the object finder** (about 23 MB in total):

```
.venv\Scripts\python -m pip install ai-edge-litert
.venv\Scripts\python scripts\download_sight_models.py
```

**Camera:** needs `opencv-python` (not installed by default). Without it Inzwi says so and
offers the screen instead.

**Tests:** `tests/test_sight.py`.

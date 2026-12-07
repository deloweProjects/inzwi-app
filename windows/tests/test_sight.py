"""sight: tasks, online vision (CAIMEx), offline light/colour, the online -> offline fallback, wiring."""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest

from src.sight import Sight, SightTask, parse_task
from src.sight.images import from_file, prepare
from src.sight.offline import OfflineSight
from src.sight.offline.colour import colour_name
from src.sight.online import OnlineSight


def _png(colour=(200, 30, 30), size=(64, 64)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


class Breaker:
    def __init__(self, down=False):
        self.is_down, self.ups, self.failures = down, 0, []

    def mark_up(self):
        self.ups += 1

    def record_failure(self, exc):
        self.failures.append(exc)


class FakeClient:
    def __init__(self, reply="A red mug on a desk.", fail=False):
        self.calls, self.reply, self.fail = [], reply, fail
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("boom")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.reply))])


@pytest.mark.parametrize("text,task", [
    ("what does this letter say", SightTask.READ_TEXT), ("what colour is my shirt", SightTask.COLOUR),
    ("is the light on", SightTask.LIGHT), ("where are my keys", SightTask.FIND),
    ("what's in front of me", SightTask.DESCRIBE),
])
def test_parse_task(text, task):
    assert parse_task(text) is task


def test_online_sends_the_image_and_task_prompt():
    client, breaker = FakeClient(), Breaker()
    eyes = OnlineSight(client, "vision-x", breaker=breaker)
    assert eyes.see(SightTask.READ_TEXT, _png(), "read it please") == "A red mug on a desk."
    call = client.calls[0]
    text, image = call["messages"][0]["content"]
    assert call["model"] == "vision-x" and "word for word" in text["text"] and "read it please" in text["text"]
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")  # shrunk to JPEG
    assert breaker.ups == 1


def test_online_failure_and_offline_breaker():
    breaker = Breaker()
    assert OnlineSight(FakeClient(fail=True), breaker=breaker).see(SightTask.DESCRIBE, _png()) == ""
    assert breaker.failures
    assert not OnlineSight(FakeClient(), breaker=Breaker(down=True)).available()
    assert not OnlineSight(None).available()


class NoDetector:
    def available(self):
        return False


def _off(**kw):
    return OfflineSight(detector=kw.pop("detector", NoDetector()), **kw)


def test_offline_light_and_colour():
    off = _off(ocr_available=lambda: False)
    assert off.available(SightTask.LIGHT) and not off.available(SightTask.READ_TEXT)
    assert not off.available(SightTask.FIND)
    assert off.see(SightTask.LIGHT, _png((5, 5, 5))).startswith("It's very dark, about 1 percent light.")
    assert off.see(SightTask.LIGHT, _png((240, 240, 240))).startswith("It's extremely bright")
    assert off.see(SightTask.COLOUR, _png((200, 30, 30))).startswith("It looks red.")


@pytest.mark.parametrize("pct,words", [(5, "very dark"), (20, "dark"), (40, "dim"), (55, "moderately lit"),
                                       (70, "bright"), (85, "very bright"), (95, "extremely bright")])
def test_light_scale_matches_sightbuddy(pct, words):
    from src.sight.offline.light import light_words

    assert light_words(pct) == words


@pytest.mark.parametrize("rgb,name", [((0, 0, 0), "black"), ((255, 255, 255), "white"), ((128, 128, 128), "grey"),
                                      ((20, 40, 200), "blue"), ((40, 160, 40), "green"), ((110, 60, 20), "brown"),
                                      ((230, 210, 180), "beige"), ((20, 200, 210), "cyan"), ((230, 120, 20), "orange")])
def test_colour_names(rgb, name):
    assert colour_name(*rgb) == name


def test_sight_prefers_online_then_falls_back():
    online = OnlineSight(FakeClient(), breaker=Breaker())
    ans = Sight(online, _off()).see(SightTask.COLOUR, _png())
    assert ans.source == "online" and ans.ok
    down = OnlineSight(FakeClient(), breaker=Breaker(down=True))
    ans = Sight(down, _off()).see(SightTask.COLOUR, _png())
    assert ans.source == "offline" and "red" in ans.text
    ans = Sight(down, _off()).see(SightTask.DESCRIBE, _png())
    assert ans.source == "none" and "needs the internet" in ans.text and "read text" in ans.text
    failing = OnlineSight(FakeClient(fail=True), breaker=Breaker())
    assert Sight(failing, _off()).see(SightTask.DESCRIBE, _png()).text.startswith("I couldn't make out")


def test_look_uses_sources_and_files(tmp_path):
    online = OnlineSight(FakeClient("Your screen shows a photo of a dog."), breaker=Breaker())
    sight = Sight(online, _off(), sources={"screen": lambda: (_png(), "image/png"), "camera": lambda: None})
    assert sight.look(SightTask.DESCRIBE, "screen").text == "Your screen shows a photo of a dog."
    assert "camera" in sight.look(SightTask.DESCRIBE, "camera").text
    photo = tmp_path / "dog.png"
    photo.write_bytes(_png())
    assert sight.look(SightTask.DESCRIBE, "file", path=str(photo)).ok
    assert not sight.look(SightTask.DESCRIBE, "file", path=str(tmp_path / "notes.txt")).ok
    assert from_file(tmp_path / "missing.png") is None


def test_prepare_shrinks_big_images():
    data, mime = prepare(_png(size=(3000, 1000)))
    from PIL import Image

    assert mime == "image/jpeg" and max(Image.open(io.BytesIO(data)).size) == 1280


def test_brain_screenshot_fallback_goes_through_sight():
    from src.brain.online.client import CaimexClient

    client = FakeClient("Inbox with 3 unread emails.")
    brain = CaimexClient(openai_client=client)
    from src.core import netstate

    netstate.CAIMEX.mark_up()
    from src.core.contracts import LanguageMode

    assert brain.describe_image(_png(), "read my inbox", LanguageMode.EN) == "Inbox with 3 unread emails."
    assert "screenshot of a Windows app" in client.calls[0]["messages"][0]["content"][0]["text"]


def test_offline_camera_commands_use_sight():
    import src.brain.offline.commands as oc

    class FakeSight:
        def __init__(self):
            self.asked = []

        def look(self, task, source, question="", **kw):
            self.asked.append((task, source, question))
            return SimpleNamespace(text="It looks bright.", ok=True)

    eyes = FakeSight()
    res = oc.run(oc.match("is the light on"), oc.CommandContext(sight=eyes))
    assert res.reply == "It looks bright." and eyes.asked == [(SightTask.LIGHT, "camera", "")]
    oc.run(oc.match("is there a cup in front of me"), oc.CommandContext(sight=eyes))
    assert eyes.asked[-1] == (SightTask.FIND, "camera", "Looking for: cup")
    assert "can't see" in oc.run(oc.match("what's in front of me"), oc.CommandContext()).reply


# --------------------------------------------------------------------------- SightBuddy port: objects, text
from src.sight.offline import coco, objects  # noqa: E402
from src.sight.offline.objects import Detection, ObjectDetector  # noqa: E402


@pytest.mark.parametrize("said,item", [
    ("my mug", "cup"), ("is there a fridge", "refrigerator"), ("cups", "cup"), ("the remote control", "remote"),
    ("phone", "cell phone"), ("teddy", "teddy bear"), ("hot dog", "hot dog"), ("a kombi", "bus"),
])
def test_resolver_maps_words_to_detector_labels(said, item):
    assert coco.resolve(said).item == item


def test_resolver_refuses_unknown_things():
    assert coco.resolve("my keys").item is None and coco.resolve("").item is None


def test_detection_rules():
    dets = [Detection("dog", 0.55, (0, 0, .1, .1)), Detection("cup", 0.45, (.4, .4, .6, .6)),
            Detection("chair", 0.7, (.7, .2, 1, 1)), Detection("chair", 0.5, (0, 0, .2, .2))]
    assert objects.find_target(dets, "cup").label == "cup"  # Find: no extra threshold
    assert [d.label for d in objects.discovered(dets)] == ["chair"]  # dog < 0.6, cup < 0.5, one chair
    assert objects.discover_min_score("cat") == 0.6 and objects.discover_min_score("cup") == 0.5


@pytest.mark.parametrize("box,where", [((0, 0, .2, .2), "on your left"), ((.4, .3, .6, .5), "straight ahead"),
                                       ((.8, .4, .95, .5), "on your right, further away"),
                                       ((.1, .1, .9, .9), "straight ahead, close to you")])
def test_detection_directions(box, where):
    assert Detection("cup", .9, box).where == where


def test_detector_parses_litert_outputs():
    import numpy as np

    det = ObjectDetector()
    det._labels = ["???", "person", "bicycle", "car"] + ["x"] * 40 + ["cup"]  # cup at class 43 (+1 for ???)
    boxes = np.array([[[0.1, 0.2, 0.5, 0.6], [0.0, 0.0, 0.1, 0.1], [0, 0, 0, 0]]], dtype=np.float32)
    classes = np.array([[0, 43, 2]], dtype=np.float32)
    scores = np.array([[0.81, 0.47, 0.2]], dtype=np.float32)
    out = det._parse([boxes, classes, scores, np.array([3], dtype=np.float32)])
    assert [(d.label, round(d.score, 2)) for d in out] == [("person", 0.81), ("cup", 0.47)]
    assert out[0].box == pytest.approx((0.2, 0.1, 0.6, 0.5))  # ymin,xmin,ymax,xmax -> left,top,right,bottom


class FakeDetector:
    def __init__(self, dets):
        self.dets = dets

    def available(self):
        return True

    def detect(self, image):
        return self.dets


def test_offline_find_and_describe():
    off = _off(detector=FakeDetector([Detection("cup", 0.45, (0.7, 0.4, 0.9, 0.6)),
                                      Detection("person", 0.9, (0.3, 0.1, 0.7, 0.95))]))
    assert off.see(SightTask.FIND, _png(), "where is my mug").startswith("I think there may be a cup on your right")
    assert off.see(SightTask.FIND, _png(), "is there a laptop") == "I don't see a laptop. Turn slowly and ask again."
    assert "everyday things" in off.see(SightTask.FIND, _png(), "my keys")
    said = off.see(SightTask.DESCRIBE, _png())
    assert said.startswith("I can see a person straight ahead, close to you.") and "cup" not in said  # 0.45 < 0.6
    sure = _off(detector=FakeDetector([Detection("cup", 0.9, (0.7, 0.4, 0.9, 0.6))]))
    assert sure.see(SightTask.FIND, _png(), "my mug") == "Yes, there's a cup on your right."
    maybe = _off(detector=FakeDetector([Detection("chair", 0.65, (0.4, 0.2, 0.6, 0.6))]))
    assert maybe.see(SightTask.DESCRIBE, _png()).startswith("I might see a chair straight ahead, but I'm not sure.")


def test_detector_unavailable_without_model(tmp_path):
    assert not ObjectDetector(tmp_path).available()
    assert ObjectDetector(tmp_path).detect(_png()) == []


@pytest.mark.skipif(__import__("os").name != "nt", reason="Windows OCR")
def test_windows_ocr_reads_text():
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (900, 260), "white")
    try:
        font = ImageFont.truetype("arial.ttf", 48)
    except OSError:
        pytest.skip("no Arial font")
    ImageDraw.Draw(img).text((40, 80), "Exam timetable", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    from src.sight.offline.text import describe_text, read_lines

    lines = read_lines(buf.getvalue())
    if lines is None:
        pytest.skip("Windows OCR not available on this machine")
    assert lines == ["Exam timetable"]
    assert describe_text(buf.getvalue()) == "It says: Exam timetable"
    assert "can't find any text" in describe_text(_png((255, 255, 255)))


class FrameDetector:
    """Returns a different detection list for each frame, like a moving camera."""

    def __init__(self, per_frame):
        self.per_frame = list(per_frame)

    def available(self):
        return True

    def detect(self, image):
        return self.per_frame.pop(0) if self.per_frame else []


def test_camera_frames_confirm_objects_like_sightbuddy():
    chair = Detection("chair", 0.8, (0.4, 0.2, 0.6, 0.9))
    ghost = Detection("person", 0.55, (0.0, 0.0, 0.3, 0.3))  # a wrong guess in one frame only
    assert objects.confirmed([[chair, ghost], [chair], [chair]]) == [chair]
    off = _off(detector=FrameDetector([[chair, ghost], [chair], [chair]]))
    said = off.see_frames(SightTask.DESCRIBE, [_png(), _png(), _png()])
    assert said.startswith("I can see a chair straight ahead") and "person" not in said


def test_offline_camera_describe_uses_frames():
    chair = Detection("chair", 0.8, (0.4, 0.2, 0.6, 0.9))
    off = _off(detector=FrameDetector([[chair], [chair], []]))  # gone in the last frame: not named
    sight = Sight(OnlineSight(None), off, sources={"camera": lambda: (_png(), "image/jpeg"),
                                                   "camera_frames": lambda: [_png(), _png()]})
    assert sight.look(SightTask.DESCRIBE, "camera").text.startswith("I can't name any objects, but")


_real = ObjectDetector()


@pytest.mark.skipif(not _real.available(), reason="object finder not installed (scripts/download_sight_models.py)")
def test_real_model_runs_and_stays_quiet_on_a_tree():
    from pathlib import Path

    import importlib.util

    spec = importlib.util.find_spec("pygame")  # its docs ship a real camera photo; no need to import it
    if spec is None or not spec.origin:
        pytest.skip("pygame not installed")
    photo = Path(spec.origin).parent / "docs" / "generated" / "_images" / "camera_rgb.jpg"
    if not photo.exists():
        pytest.skip("sample photo missing")
    data = photo.read_bytes()  # a brick wall and a tree: none of the 80 objects
    assert _real.detect(data) == []
    assert objects.describe_objects(_real, data).startswith("I can't make out")


def test_black_frame_means_camera_covered() -> None:
    np = pytest.importorskip("numpy")
    from src.sight.images import _is_black

    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    blank[0:3, 0:37:3, 0] = 244  # some drivers draw a few lit pixels of status text over the blanked frame
    assert _is_black(blank)
    dark_room = np.random.default_rng(0).integers(0, 12, (480, 640, 3), dtype=np.uint8)  # sensor noise
    assert not _is_black(dark_room)


def test_look_says_when_the_camera_is_covered() -> None:
    from src.sight.images import CameraCovered
    from src.sight.sight import CAMERA_COVERED

    def covered():
        raise CameraCovered()

    answer = Sight(None, None, {"camera": covered}).look(SightTask.LIGHT, "camera")
    assert answer.text == CAMERA_COVERED and not answer.ok


def test_online_answers_are_cut_to_fit_keeping_the_next_step() -> None:
    from src.sight.online.vision import fit_sentences

    long = "A man sits ahead. He wears white. A bottle is in the middle. A switch is on the wall. Want me to read the text?"
    assert fit_sentences(long, 3) == "A man sits ahead. He wears white. Want me to read the text?"
    assert fit_sentences("Short one.", 3) == "Short one."


def test_light_prompt_asks_for_a_direct_answer() -> None:
    from src.sight.online.vision import PROMPTS

    assert "direct answer" in PROMPTS[SightTask.LIGHT]


def test_one_thing_found_is_not_called_them() -> None:
    from src.sight.offline.objects import Detection, _say_found

    one = _say_found([Detection("person", 0.95, (0.0, 0.1, 1.0, 1.0))])
    assert "one of them" not in one and "person" in one
    two = _say_found([Detection("person", 0.95, (0.0, 0.1, 1.0, 1.0)), Detection("cup", 0.9, (0.5, 0.5, 0.7, 0.7))])
    assert "one of them" in two


# ---------------------------------------------------------------- the screen, for a blind user

LONG = " ".join(f"Sentence number {i} of the email." for i in range(1, 61))  # 360 words


def test_reader_reads_a_part_at_a_time() -> None:
    from src.sight.reading import DONE, MORE, NOTHING_MORE, Reader

    r = Reader()
    first = r.start(LONG)
    assert first.startswith("Sentence number 1 ") and first.endswith(MORE) and len(first.split()) < 100
    assert first.split(MORE)[0].strip().endswith(".")  # cut at a sentence end, not mid-sentence
    parts = [r.read_on() for _ in range(5)]
    assert parts[-1] == NOTHING_MORE and any(p.endswith(DONE) for p in parts)
    assert Reader().start("Short note.") == "Short note."


def test_screen_reply_is_parsed_into_spoken_and_agent_parts() -> None:
    from src.sight.online.screen import build_prompt, parse

    v = parse('```json\n{"mode": "interface", "say": "You are in Gmail, on the inbox.", '
              '"notes": "Compose button top left; 3 unread"}\n```')
    assert (v.mode, v.say, v.notes) == ("interface", "You are in Gmail, on the inbox.", "Compose button top left; 3 unread")
    assert parse('{"mode": "summarize", "say": "It is a bill for 40 dollars."}').mode == "summarise"
    assert parse("Just plain words.").say == "Just plain words."  # not JSON: keep it as speech
    assert parse('{"mode": "read", "say": "", "text": ""}') is None
    prompt = build_prompt("read me this email", title="Inbox - Gmail - Google Chrome")
    assert "Inbox - Gmail - Google Chrome" in prompt and "read me this email" in prompt
    assert "of no use to them" in prompt and '"notes"' in prompt


def _screen_sight(reply: str, offline=None) -> tuple[Sight, FakeClient]:
    import json as _json

    client = FakeClient(reply if isinstance(reply, str) else _json.dumps(reply))
    eyes = OnlineSight(client, "vision-x", breaker=Breaker())
    return Sight(eyes, offline, {"screen": lambda: (_png(), "image/png")}), client


def test_read_mode_reads_the_main_text_in_parts_and_reads_on() -> None:
    sight, client = _screen_sight({"mode": "read", "say": "", "text": LONG, "notes": "Gmail, Reply button"})
    first = sight.look_screen("read me this email", title="Inbox - Gmail")
    assert first.mode == "read" and first.text.startswith("Sentence number 1 ") and first.text.endswith("Say read on for more.")
    assert first.notes == "Gmail, Reply button" and "Reply" not in first.text  # layout stays out of speech
    assert "Inbox - Gmail" in client.calls[0]["messages"][0]["content"][0]["text"]
    assert sight.read_on().text.startswith("Sentence number")


def test_interface_mode_speaks_only_the_task_and_keeps_layout_for_the_agent() -> None:
    sight, _ = _screen_sight({"mode": "interface", "say": "You're in Word, writing your CV. Say read it, or what's next.",
                              "notes": "Ribbon: Home tab; Save icon top left; page 1 of 2"})
    a = sight.look_screen("what's on my screen")
    assert a.text == "You're in Word, writing your CV. Say read it, or what's next." and "Ribbon" in a.notes
    assert sight.read_on().text.startswith("There's nothing more")  # a non-read answer leaves nothing to read on


def test_screen_falls_back_to_offline_reading() -> None:
    class Ocr:
        def available(self, task):
            return task is SightTask.READ_TEXT

        def see(self, task, image, question=""):
            return "It says: " + LONG

    client = FakeClient(fail=True)
    sight = Sight(OnlineSight(client, "v", breaker=Breaker()), Ocr(), {"screen": lambda: (_png(), "image/png")})
    a = sight.look_screen("read the screen")
    assert a.source == "offline" and a.mode == "read" and a.text.endswith("Say read on for more.")


def test_offline_describe_with_nothing_found_still_says_the_light() -> None:
    """Live test: "describe my surroundings" offline gave only "I can't make out any everyday
    objects", which tells a blind user nothing. The light level always works offline."""
    from src.sight.offline import engine
    from src.sight.offline.objects import NOTHING_SEEN

    real = engine.describe_light
    engine.describe_light = lambda image: "It's dim, about 30 percent light."
    try:
        assert engine.with_light(NOTHING_SEEN, b"x") == ("I can't name any objects, but here's what I can tell: "
                                                         "It's dim, about 30 percent light.")
        assert engine.with_light("I can see a chair.", b"x") == "I can see a chair."
    finally:
        engine.describe_light = real

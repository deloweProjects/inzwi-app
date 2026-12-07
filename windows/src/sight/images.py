"""Where pictures come from, and getting them small enough to send quickly.

Sources are plain functions returning (bytes, mime) or None, so the app layer can plug in the
screen (``actions.Desktop.screenshot``), a camera, or a file without sight importing them."""

from __future__ import annotations

import io
import logging
import mimetypes
import os
import time
from pathlib import Path

log = logging.getLogger("inzwi.sight")

MAX_SIDE = 1280      # px: plenty for reading text, a quarter of the bytes of a 4K screenshot
JPEG_QUALITY = 80
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
BLACK_MAX = 2        # a pixel at or below this is pure black
BLACK_SHARE = 0.999  # a frame this black = no picture at all (a real dark room still has sensor noise everywhere);
                     # not 100%: some drivers draw a tiny status line over the blanked frame


class CameraCovered(Exception):
    """The camera opened but sends pure black: a privacy shutter or the camera key is off.

    A blind user can't see the shutter, so this must be said, not reported as "it's dark"."""


def _is_black(frame) -> bool:
    try:
        return float((frame <= BLACK_MAX).mean()) >= BLACK_SHARE
    except Exception:
        return False


def prepare(image: bytes, max_side: int = MAX_SIDE) -> tuple[bytes, str]:
    """Shrink to ``max_side`` and re-encode as JPEG. Returns the input unchanged if Pillow can't read it."""
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(image))
        img.load()
        scale = max_side / max(img.size)
        if scale < 1:
            img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        return buf.getvalue(), "image/jpeg"
    except Exception as exc:
        log.debug("prepare image: %s", exc)
        return image, "image/png"


def from_file(path: str | Path) -> tuple[bytes, str] | None:
    """A photo or scan on disk ("describe the photo in my Downloads")."""
    p = Path(path)
    if p.suffix.lower() not in IMAGE_SUFFIXES or not p.is_file():
        return None
    try:
        return p.read_bytes(), mimetypes.guess_type(p.name)[0] or "image/png"
    except OSError:
        return None


def camera_available() -> bool:
    try:
        import cv2  # noqa: F401

        return True
    except Exception:
        return False


def _open_camera(cv2, index: int):
    """Open the webcam. On Windows, DirectShow first: on some laptop cameras (e.g. HP True Vision HD) the
    default Media Foundation backend opens the device but never delivers a frame."""
    backends = ([cv2.CAP_DSHOW] if os.name == "nt" else []) + [cv2.CAP_ANY]
    for api in backends:
        cap = cv2.VideoCapture(index, api)
        if cap.isOpened():
            for _ in range(10):  # the first reads can fail while the sensor starts
                ok, _frame = cap.read()
                if ok:
                    return cap
                time.sleep(0.05)
        cap.release()
    return None


def from_camera(index: int = 0, warmup_frames: int = 5) -> tuple[bytes, str] | None:
    """One frame from the webcam (needs ``opencv-python``; None if missing or no camera)."""
    try:
        import cv2
    except Exception:
        return None
    cap = _open_camera(cv2, index)
    if cap is None:
        return None
    try:
        frame = None
        for _ in range(max(1, warmup_frames)):  # the first frames are often dark while exposure settles
            ok, frame = cap.read()
            if not ok:
                return None
        if _is_black(frame):
            raise CameraCovered()
        ok, buf = cv2.imencode(".jpg", frame)
        return (buf.tobytes(), "image/jpeg") if ok else None
    finally:
        cap.release()


def camera_frames(count: int = 3, gap_s: float = 0.3, index: int = 0, warmup_frames: int = 5) -> list[bytes]:
    """``count`` webcam frames about ``gap_s`` apart (for confirming objects across frames). [] if no camera."""
    try:
        import cv2
    except Exception:
        return []
    cap = _open_camera(cv2, index)
    if cap is None:
        return []
    out: list[bytes] = []
    black = 0
    try:
        for _ in range(max(0, warmup_frames)):
            cap.read()
        for i in range(count):
            ok, frame = cap.read()
            if not ok:
                break
            if _is_black(frame):
                black += 1
                continue
            ok, buf = cv2.imencode(".jpg", frame)
            if ok:
                out.append(buf.tobytes())
            if i < count - 1:
                time.sleep(gap_s)
        if black and not out:
            raise CameraCovered()
        return out
    finally:
        cap.release()

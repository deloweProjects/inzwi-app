"""Clean up push-to-talk audio before speech recognition (plan §3.1).

* ``trim_silence``  energy VAD: cut leading/trailing silence (keeps a little padding), so the model only
                    hears speech and can't invent text from silence.
* ``normalize``     peak-normalise to about -3 dBFS (gain capped), so a quiet laptop mic doesn't wreck
                    recognition confidence.
* ``speech_ended``  for hands-free listening: has the speaker started and then gone quiet?
All functions take/return 16-bit mono PCM bytes.
"""

from __future__ import annotations

import numpy as np

FRAME_S = 0.03
PAD_S = 0.15
MIN_SPEECH_RMS = 0.006   # ~ -44 dBFS: quieter than any real speech on a laptop mic
NOISE_FACTOR = 2.5       # speech must be this much louder than the room's noise floor
TARGET_PEAK = 0.708      # -3 dBFS
MAX_GAIN = 12.0


def _frames_rms(audio: np.ndarray, rate: int) -> tuple[np.ndarray, int]:
    n = max(1, int(rate * FRAME_S))
    usable = len(audio) // n * n
    if usable == 0:
        return np.array([float(np.sqrt(np.mean(audio ** 2)))]) if len(audio) else np.array([]), n
    frames = audio[:usable].reshape(-1, n)
    return np.sqrt(np.mean(frames ** 2, axis=1)), n


def _threshold(rms: np.ndarray) -> float:
    if not len(rms):
        return MIN_SPEECH_RMS
    floor = float(np.percentile(rms, 20))
    # A clip that is speech from end to end has no quiet frames to measure the room with:
    # never demand more than half the loudest frame.
    return max(MIN_SPEECH_RMS, min(floor * NOISE_FACTOR, 0.5 * float(rms.max())))


def to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def to_pcm(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


def trim_silence(pcm: bytes, rate: int) -> bytes:
    """Speech-only PCM (with PAD_S either side), or b'' if the clip holds no speech at all."""
    audio = to_float(pcm)
    if not len(audio):
        return b""
    rms, n = _frames_rms(audio, rate)
    voiced = np.nonzero(rms >= _threshold(rms))[0]
    if not len(voiced):
        return b""
    pad = int(PAD_S * rate)
    start = max(0, voiced[0] * n - pad)
    end = min(len(audio), (voiced[-1] + 1) * n + pad)
    return to_pcm(audio[start:end])


def normalize(pcm: bytes) -> bytes:
    audio = to_float(pcm)
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if peak <= 0:
        return pcm
    gain = min(MAX_GAIN, TARGET_PEAK / peak)
    return to_pcm(audio * gain)


def clean(pcm: bytes, rate: int) -> bytes:
    """trim_silence + normalize; b'' when there is no speech."""
    trimmed = trim_silence(pcm, rate)
    return normalize(trimmed) if trimmed else b""


def speech_ended(pcm: bytes, rate: int, silence_s: float = 0.8) -> tuple[bool, bool]:
    """(heard_speech, ended): ended = speech was heard and the last ``silence_s`` seconds are quiet."""
    audio = to_float(pcm)
    rms, _n = _frames_rms(audio, rate)
    if not len(rms):
        return False, False
    thr = _threshold(rms)
    voiced = np.nonzero(rms >= thr)[0]
    if not len(voiced):
        return False, False
    tail_frames = int(silence_s / FRAME_S)
    return True, len(rms) - 1 - voiced[-1] >= tail_frames

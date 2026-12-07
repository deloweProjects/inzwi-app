"""Generate one sample WAV per language (English, Shona) with the offline TTS and print timings (no network).

    .venv\\Scripts\\python scripts\\tts_offline_demo.py [--out tts_samples]

First call per language includes lazy model loading; the second call shows the warm (cached) speed.
"""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SAMPLES = {
    "en": "Hello, I am Inzwi. You have 3 new emails, and it is 21 degrees in Bulawayo.",
    "sn": "Mhoro, ndini Inzwi. Ndingakubatsirai sei nhasi?",
}


def _block_network() -> None:
    """Prove the offline claim: any socket connection attempt raises."""
    def refuse(*_a, **_k):
        raise OSError("network disabled by tts_offline_demo")

    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.create_connection = refuse  # type: ignore[assignment]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tts_samples")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    _block_network()

    from scipy.io import wavfile

    from src.speech.offline.mms_tts import get_engine, synthesize_speech

    engine = get_engine()
    out = Path(args.out)
    print(f"{'lang':4} {'model':24} {'first (load+synth)':>19} {'warm':>7} {'audio':>7}  file")
    for lang, text in SAMPLES.items():
        path = out / f"sample_{lang}.wav"
        t0 = time.perf_counter()
        synthesize_speech(text, lang, str(path))
        first = time.perf_counter() - t0
        t0 = time.perf_counter()
        synthesize_speech(text, lang, str(path))
        warm = time.perf_counter() - t0
        rate, data = wavfile.read(path)
        print(f"{lang:4} {engine.model_id(lang).split('/')[-1]:24} {first:>18.2f}s {warm:>6.2f}s "
              f"{len(data) / rate:>6.1f}s  {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

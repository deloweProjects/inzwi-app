r"""Download every on-PC speech model into ./models/ (run once, online).

    .venv\Scripts\python scripts\download_speech_models.py [--force]

  speech -> text  (models/stt/): openai/whisper-base.en, CasperMuz/whisper-base-sna
  text -> speech  (models/tts/): facebook/mms-tts-eng, facebook/mms-tts-sna  (CC-BY-NC 4.0)
  English voice   (models/kokoro/): Kokoro-82M int8 ONNX + voices (Apache-2.0, ~120 MB)

After this Inzwi does all English/Shona speech on the PC; CAIMEx is only the fallback.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import urllib.request
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "0"  # the one place allowed online
os.environ["TRANSFORMERS_OFFLINE"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from huggingface_hub import snapshot_download  # noqa: E402

from scripts.download_tts_models import fetch as fetch_tts  # noqa: E402
from src.speech.offline import local_voices as speech_engines  # noqa: E402
from src.speech.offline import mms_tts as offline_tts  # noqa: E402
from src.speech.offline import whisper_stt as offline_stt  # noqa: E402

log = logging.getLogger("download_speech_models")
STT_PATTERNS = ["*.json", "*.txt", "model.safetensors"]
TOKENIZER_PATTERNS = ["vocab.json", "merges.txt", "tokenizer.json", "tokenizer_config.json",
                      "added_tokens.json", "special_tokens_map.json", "normalizer.json"]


def fetch_stt(model_id: str, force: bool = False) -> bool:
    target = offline_stt.local_dir(model_id)
    try:
        snapshot_download(model_id, local_dir=target, allow_patterns=STT_PATTERNS, force_download=force)
        base = offline_stt.TOKENIZER_FROM.get(model_id)
        if base and not (target / "vocab.json").exists():
            log.info("  %s has no tokenizer; adding the stock one from %s", model_id, base)
            snapshot_download(base, local_dir=target, allow_patterns=TOKENIZER_PATTERNS)
    except Exception as exc:
        log.error("  %s failed: %s", model_id, exc)
        return False
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) / 1e6
    log.info("  %s -> %s (%.0f MB)", model_id, target, size)
    return True


KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def fetch_kokoro(force: bool = False) -> bool:
    target = speech_engines.KOKORO_DIR
    target.mkdir(parents=True, exist_ok=True)
    for name in (speech_engines.KOKORO_MODEL, speech_engines.KOKORO_VOICES):
        dest = target / name
        if dest.exists() and not force:
            log.info("  %s already there", name)
            continue
        part = dest.with_suffix(dest.suffix + ".part")
        try:
            urllib.request.urlretrieve(KOKORO_URL + name, part)  # noqa: S310 - fixed https URL
            part.replace(dest)
        except Exception as exc:
            log.error("  %s failed: %s", name, exc)
            return False
        log.info("  %s -> %s (%.0f MB)", name, dest, dest.stat().st_size / 1e6)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    ok = True
    for lang, model_id in offline_stt.MODEL_IDS.items():
        log.info("[stt %s] %s", lang, model_id)
        ok &= fetch_stt(model_id, args.force)
    for lang, model_id in offline_tts.MODEL_IDS.items():
        log.info("[tts %s] %s", lang, model_id)
        ok &= fetch_tts(model_id, args.force) is not None
    log.info("[tts en] Kokoro-82M (pip install kokoro-onnx)")
    ok &= fetch_kokoro(args.force)
    log.info("Done - English and Shona speech now run on this PC." if ok else "Some downloads failed.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

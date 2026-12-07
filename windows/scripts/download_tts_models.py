"""Download and cache the offline TTS models (English + Shona) into ./models/tts/ (run once, online).

    .venv\\Scripts\\python scripts\\download_tts_models.py [--force]

After this, src/speech/offline/mms_tts.py runs with zero network calls.

Licence: facebook/mms-tts-* models are CC-BY-NC 4.0 (non-commercial use only).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "0"  # this script is the one place allowed online
os.environ["TRANSFORMERS_OFFLINE"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from huggingface_hub import list_repo_files, snapshot_download  # noqa: E402
from huggingface_hub.utils import GatedRepoError, RepositoryNotFoundError  # noqa: E402

from src.speech.offline.mms_tts import MODEL_IDS, MODELS_DIR, local_dir  # noqa: E402

log = logging.getLogger("download_tts_models")

BASE_PATTERNS = ["config.json", "vocab.json", "tokenizer_config.json", "special_tokens_map.json",
                 "added_tokens.json", "README.md"]


def fetch(model_id: str, force: bool = False) -> Path | None:
    """Download one model; None if the repository doesn't exist or is gated."""
    target = local_dir(model_id, MODELS_DIR)
    try:
        files = list_repo_files(model_id)
    except (RepositoryNotFoundError, GatedRepoError) as exc:
        log.error("  %s is not available on Hugging Face (%s)", model_id, type(exc).__name__)
        return None
    weights = ["*.safetensors"] if any(f.endswith(".safetensors") for f in files) else ["pytorch_model.bin"]
    snapshot_download(model_id, local_dir=target, allow_patterns=BASE_PATTERNS + weights, force_download=force)
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) / 1e6
    log.info("  %s -> %s (%.0f MB)", model_id, target, size)
    return target


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="re-download even if cached")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    ok = True
    for lang, model_id in MODEL_IDS.items():
        log.info("[%s] %s", lang, model_id)
        ok &= fetch(model_id, args.force) is not None

    log.info("Done. Models in %s - the app now runs offline." if ok else "Some models failed to download.",
             MODELS_DIR)
    log.info("Licence: facebook/mms-tts-* are CC-BY-NC 4.0 (non-commercial).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

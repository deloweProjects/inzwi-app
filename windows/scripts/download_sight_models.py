r"""Download the offline object detector for Inzwi's eyes (src/sight/offline/objects.py).

    .venv\Scripts\python -m pip install ai-edge-litert
    .venv\Scripts\python scripts\download_sight_models.py

Fetches, from TommiMkl/SightBuddy at a pinned commit (the repo is MIT; the model is Google's
EfficientDet-Lite0, Apache-2.0):
- efficientdet-lite0.tflite (about 4.6 MB)
- labelmap.txt
- EFFICIENTDET_LICENSE.txt (kept next to the model)
into models/sight/ (or INZWI_SIGHT_MODEL_DIR). Files already there are kept.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.sight.offline.objects import MODEL_DIR  # noqa: E402

COMMIT = "a20c5a30b8c297869f57ebfb2ff0a3e0782d5530"
BASE = f"https://raw.githubusercontent.com/TommiMkl/SightBuddy/{COMMIT}/"
FILES = {
    "efficientdet-lite0.tflite": "app/src/main/assets/efficientdet-lite0.tflite",
    "labelmap.txt": "app/src/main/assets/labelmap.txt",
    "EFFICIENTDET_LICENSE.txt": "legal/EFFICIENTDET_LICENSE.txt",
}


def main() -> int:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, remote in FILES.items():
        dest = MODEL_DIR / name
        if dest.exists() and dest.stat().st_size > 0:
            print(f"have {dest}")
            continue
        print(f"downloading {name} ...")
        with urllib.request.urlopen(BASE + remote, timeout=60) as resp:
            data = resp.read()
        dest.write_bytes(data)
        print(f"  {len(data) / 1e6:.1f} MB, sha256 {hashlib.sha256(data).hexdigest()[:16]}...")
    try:
        import ai_edge_litert  # noqa: F401
    except ImportError:
        print(r"Now install the runtime: .venv\Scripts\python -m pip install ai-edge-litert")
        return 1
    print("Offline object finding is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Reading text offline with the OCR built into Windows 10/11 (``Windows.Media.Ocr``).

SightBuddy reads text on the phone with Google ML Kit, which is Android-only. On Windows the
equivalent is already on every PC: no download, no internet. Python reaches it through Windows
PowerShell's WinRT bridge, so no extra package is needed either."""

from __future__ import annotations

import io
import logging
import os
import subprocess
import tempfile
from src.core.phrases import Phrase

log = logging.getLogger("inzwi.sight.text")

MAX_SIDE = 2600  # OcrEngine.MaxImageDimension is 2600 px on current Windows
TIMEOUT_S = 25.0
_PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Op($op, [Type]$type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
$file = Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:INZWI_OCR_IMAGE)) ([Windows.Storage.StorageFile])
$stream = Wait-Op ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Wait-Op ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { Write-Error 'no OCR language installed' }
$result = Wait-Op ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$stream.Dispose()
foreach ($line in $result.Lines) { $line.Text }
"""


def available() -> bool:
    return os.name == "nt"


def _as_png(image: bytes) -> bytes:
    """PNG no larger than the OCR engine accepts; small text is enlarged, which reads better."""
    from PIL import Image

    img = Image.open(io.BytesIO(image)).convert("RGB")
    longest = max(img.size)
    scale = MAX_SIDE / longest if longest > MAX_SIDE else (2.0 if longest < 800 else 1.0)
    if scale != 1.0:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def read_lines(image: bytes, timeout: float = TIMEOUT_S) -> list[str] | None:
    """The text lines in reading order, [] if there's no text, None if OCR isn't available."""
    if not available() or not image:
        return None
    try:
        png = _as_png(image)
    except Exception as exc:
        log.debug("ocr: unreadable image: %s", exc)
        return None
    fd, path = tempfile.mkstemp(suffix=".png", prefix="inzwi-ocr-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(png)
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS],
            capture_output=True, timeout=timeout, env={**os.environ, "INZWI_OCR_IMAGE": path},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out.returncode != 0:
            log.warning("ocr failed: %s", out.stderr.decode("utf-8", "replace").strip()[:300])
            return None
        return [ln.strip() for ln in out.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    except Exception as exc:
        log.warning("ocr failed: %s", exc)
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def describe_text(image: bytes, question: str = "") -> str:
    lines = read_lines(image)
    if lines is None:
        return ""
    if not lines:
        return Phrase("no_text", "I can't find any text. Hold the page flat, in good light, about a forearm away, "
                      "and try again.")
    return "It says: " + " ".join(lines)  # Sight reads it a part at a time ("read on")

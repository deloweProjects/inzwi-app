# PyInstaller spec for Inzwi.exe (one-folder build). Build with packaging\build.ps1.
# Output: dist\Inzwi\Inzwi.exe + dist\Inzwi\_internal\ (the speech models are copied next to the
# exe by build.ps1, not bundled here, so rebuilding code never re-copies ~1 GB of models).

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = SPECPATH + "\\.."

datas, binaries, hiddenimports = [], [], []
for pkg in ("kokoro_onnx", "espeakng_loader", "phonemizer", "onnxruntime", "uiautomation",
            "transformers", "tokenizers", "edge_tts", "language_tags", "segments", "csvw", "mcp"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules("src")
datas += [(ROOT + "\\mcp_servers.json", ".")]  # src/actions/mcp_hub.py finds it in _internal (PROJECT_ROOT)
hiddenimports += ["comtypes.stream", "scipy.signal", "sounddevice", "keyboard", "pygame", "winreg"]

a = Analysis(
    [ROOT + "\\packaging\\launcher.py"],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "tests", "tkinter", "matplotlib", "IPython", "jupyter", "notebook",
              "torch.utils.tensorboard", "tensorflow", "jax", "flax"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Inzwi",
    console=False,  # windowed: the HUD is the interface; logs go to %LOCALAPPDATA%\Inzwi\inzwi.log
    icon=None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Inzwi", upx=False)

"""Build the single-file NexAi app for this OS:  python tools/build.py
Windows -> dist/NexAi.exe   macOS -> dist/NexAi.app   Linux -> dist/NexAi
Run `python tools/fetch_models.py` first."""
import os, sys
import PyInstaller.__main__ as pyi

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
APP = os.path.join(ROOT, "app")
sep = os.pathsep

args = ["--noconfirm", "--name", "NexAi", "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", os.path.join(ROOT, "build"), "--specpath", os.path.join(ROOT, "build")]
icon = {"win32": "icon.ico", "darwin": "icon.icns"}.get(sys.platform)   # the program and installer show the NexAi logo
if icon:
    args += ["--icon", os.path.join(ROOT, "assets", icon)]
if sys.platform == "darwin":
    args += ["--onedir", "--windowed"]          # a proper NexAi.app
elif sys.platform == "win32":
    args += ["--onefile", "--windowed"]         # one NexAi.exe, no console
else:
    args += ["--onefile"]                       # one Linux executable
for f in ("index.html", "signin.html", "logo.png", "manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png"):
    args += ["--add-data", os.path.join(APP, f) + sep + "."]
args += ["--add-data", os.path.join(APP, "models") + sep + "models"]
for pkg in ("faster_whisper", "piper", "ctranslate2", "onnxruntime", "av", "tokenizers", "cryptography"):
    args += ["--collect-all", pkg]
args += ["--hidden-import", "numpy", os.path.join(APP, "serve.py")]
pyi.run(args)

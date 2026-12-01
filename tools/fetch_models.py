"""Download the offline voice + speech models into app/models (used by the build)."""
import os, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "app", "models")
os.makedirs(OUT, exist_ok=True)
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/"
VOICES = ["en_GB/alan/medium/en_GB-alan-medium", "en_GB/jenny_dioco/medium/en_GB-jenny_dioco-medium",
          "en_US/ryan/medium/en_US-ryan-medium", "en_US/amy/medium/en_US-amy-medium"]

for v in VOICES:
    name = v.split("/")[-1]
    for ext in (".onnx", ".onnx.json"):
        dst = os.path.join(OUT, name + ext)
        if not os.path.exists(dst):
            print("downloading", name + ext, flush=True)
            urllib.request.urlretrieve(BASE + v + ext, dst)

os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
import shutil
from huggingface_hub import snapshot_download
# A plain folder of files (no Hugging Face cache with symbolic links, which Windows tools can't unpack)
FLAT = os.path.join(OUT, "whisper-base.en")
shutil.rmtree(os.path.join(OUT, "whisper"), ignore_errors=True)
snapshot_download("Systran/faster-whisper-base.en", local_dir=FLAT)
shutil.rmtree(os.path.join(FLAT, ".cache"), ignore_errors=True)
print("whisper files:", sorted(os.listdir(FLAT)))
print("models ready:", sorted(os.listdir(OUT)))

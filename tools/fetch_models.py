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
from faster_whisper import WhisperModel  # downloads base.en into the folder
WhisperModel("base.en", device="cpu", compute_type="int8", download_root=os.path.join(OUT, "whisper"))
print("models ready:", sorted(os.listdir(OUT)))

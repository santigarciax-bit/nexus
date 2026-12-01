"""Make every icon NexAi needs from the logo (assets/logo-source.png: a white atom on a black circle).
Run:  python tools/make_icons.py        (needs: pip install pillow)"""
import os, shutil
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
A = os.path.join(ROOT, "assets")
src = Image.open(os.path.join(A, "logo-source.png")).convert("RGBA")
master = src.resize((1024, 1024), Image.LANCZOS)          # transparent corners, black circle


def square(size, fill=0.92):
    """Opaque black square with the circle inside (apps, home-screen icons, maskable icons)."""
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    c = master.resize((int(size * fill), int(size * fill)), Image.LANCZOS)
    bg.alpha_composite(c, ((size - c.width) // 2, (size - c.height) // 2))
    return bg.convert("RGB")


square(1024).save(os.path.join(A, "icon-1024.png"))       # iOS App Store size (no transparency)
square(512).save(os.path.join(A, "icon-512.png"))
square(192).save(os.path.join(A, "icon-192.png"))
master.resize((512, 512), Image.LANCZOS).save(os.path.join(A, "logo-512.png"))        # transparent circle (website, Linux)
master.resize((256, 256), Image.LANCZOS).save(os.path.join(A, "logo-256.png"))
master.save(os.path.join(A, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
master.save(os.path.join(A, "icon.icns"))
master.resize((64, 64), Image.LANCZOS).save(os.path.join(A, "favicon.png"))

# put them where the apps look for them
for n in ("icon-192.png", "icon-512.png"):
    shutil.copy(os.path.join(A, n), os.path.join(ROOT, "app", n))
shutil.copy(os.path.join(A, "logo-256.png"), os.path.join(ROOT, "app", "logo.png"))
res = os.path.join(ROOT, "android", "app", "src", "main", "res")
shutil.copy(os.path.join(A, "icon-192.png"), os.path.join(res, "mipmap-xxhdpi", "ic_launcher.png"))
shutil.copy(os.path.join(A, "icon-512.png"), os.path.join(res, "mipmap-xxxhdpi", "ic_launcher.png"))
shutil.copy(os.path.join(A, "icon-1024.png"), os.path.join(ROOT, "ios", "Nexus", "Assets.xcassets", "AppIcon.appiconset", "icon-1024.png"))
print("icons written:", ", ".join(sorted(os.listdir(A))))

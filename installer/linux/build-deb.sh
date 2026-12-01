#!/usr/bin/env bash
# Build a Debian/Ubuntu/Raspberry Pi OS package:  bash installer/linux/build-deb.sh amd64|arm64 VERSION
# Expects dist/NexAi (from tools/build.py). Writes out/NexAi-linux-<arch>.deb
set -euo pipefail
ARCH="${1:?amd64 or arm64}"; VER="${2:?version, e.g. 2.3.0}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PKG="$ROOT/build/deb/nexai_${VER}_${ARCH}"

rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" "$PKG/opt/nexai" "$PKG/usr/bin" "$PKG/usr/share/applications" "$PKG/usr/share/icons/hicolor/512x512/apps" "$ROOT/out"
install -m 0755 "$ROOT/dist/NexAi" "$PKG/opt/nexai/NexAi"
ln -s /opt/nexai/NexAi "$PKG/usr/bin/nexai"
install -m 0644 "$ROOT/assets/logo-512.png" "$PKG/usr/share/icons/hicolor/512x512/apps/nexai.png"

cat > "$PKG/usr/share/applications/nexai.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=NexAi
Comment=Your AI assistant
Exec=/opt/nexai/NexAi
Icon=nexai
Terminal=false
Categories=Utility;Network;
EOF

SIZE_KB=$(du -sk "$PKG/opt" | cut -f1)
cat > "$PKG/DEBIAN/control" <<EOF
Package: nexai
Version: ${VER}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${SIZE_KB}
Maintainer: NexAi <noreply@users.noreply.github.com>
Homepage: https://santigarciax-bit.github.io/nexus/
Description: NexAi, your AI assistant
 Chat, talk hands-free and ask about your photos. Sign in with your NexAi
 account, or run models privately on this computer with Ollama.
EOF

cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
exit 0
EOF
chmod 0755 "$PKG/DEBIAN/postinst"

dpkg-deb --root-owner-group -Zgzip -z6 --build "$PKG" "$ROOT/out/NexAi-linux-${ARCH}.deb"
ls -lh "$ROOT/out/NexAi-linux-${ARCH}.deb"

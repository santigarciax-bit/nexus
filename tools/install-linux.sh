#!/usr/bin/env bash
# Install Nexus on Linux or Raspberry Pi (64-bit):
#   curl -fsSL https://raw.githubusercontent.com/santigarciax-bit/nexus/main/tools/install-linux.sh | bash
# Options:  --service   also run Nexus in the background at login (good for a headless Raspberry Pi that serves your phone)
set -euo pipefail

REPO="santigarciax-bit/nexus"
case "$(uname -m)" in
  x86_64|amd64)  ARCH="x86_64" ;;
  aarch64|arm64) ARCH="arm64" ;;
  *) echo "Nexus needs a 64-bit system (x86_64 or arm64). This one reports: $(uname -m)."; echo "On a Raspberry Pi, use the 64-bit Raspberry Pi OS."; exit 1 ;;
esac
[ "$(uname -s)" = "Linux" ] || { echo "This installer is for Linux."; exit 1; }

DEST="$HOME/.local/opt/nexus"
BIN="$HOME/.local/bin"
mkdir -p "$DEST" "$BIN"

echo "Downloading Nexus ($ARCH)..."
curl -fL --progress-bar "https://github.com/$REPO/releases/latest/download/Nexus-linux-$ARCH.tar.gz" -o /tmp/nexus.tar.gz
tar -xzf /tmp/nexus.tar.gz -C "$DEST"
rm -f /tmp/nexus.tar.gz
chmod +x "$DEST/Nexus"
ln -sf "$DEST/Nexus" "$BIN/nexus"

mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/nexus.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Nexus
Comment=Your private AI assistant
Exec=$DEST/Nexus
Terminal=false
Categories=Utility;
EOF

if [ "${1:-}" = "--service" ]; then
  mkdir -p "$HOME/.config/systemd/user"
  cat > "$HOME/.config/systemd/user/nexus.service" <<EOF
[Unit]
Description=Nexus private AI assistant
After=network-online.target

[Service]
Environment=NEXUS_HEADLESS=1
ExecStart=$DEST/Nexus --no-browser --lan
Restart=on-failure

[Install]
WantedBy=default.target
EOF
  systemctl --user daemon-reload
  systemctl --user enable --now nexus.service
  loginctl enable-linger "$USER" 2>/dev/null || true
  echo "Nexus is running in the background (phone access on)."
fi

if ! command -v ollama >/dev/null 2>&1; then
  echo
  echo "Nexus also needs Ollama (the free program that runs the AI model). Install it with:"
  echo "    curl -fsSL https://ollama.com/install.sh | sh"
  echo "then download a small model, for example:  ollama pull qwen2.5:1.5b"
fi
echo
echo "Done. Start Nexus with:  nexus      (then open http://127.0.0.1:8765 if a window does not open)"

#!/usr/bin/env bash
# Build a macOS disk image with the usual "drag NexAi to Applications" layout:  bash installer/macos/build-dmg.sh arm64|x86_64
# Expects dist/NexAi.app (from tools/build.py). Writes out/NexAi-macos-<arch>.dmg
set -euo pipefail
ARCH="${1:?arm64 or x86_64}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STAGE="$ROOT/build/dmg"

rm -rf "$STAGE"
mkdir -p "$STAGE" "$ROOT/out"
ditto "$ROOT/dist/NexAi.app" "$STAGE/NexAi.app"      # ditto keeps the app bundle intact
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "NexAi" -srcfolder "$STAGE" -ov -format UDZO "$ROOT/out/NexAi-macos-${ARCH}.dmg"
ls -lh "$ROOT/out/NexAi-macos-${ARCH}.dmg"

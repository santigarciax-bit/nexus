#!/usr/bin/env bash
# Runs inside the Android emulator job:  bash android/test/run_test.sh path/to/NexAi-android.apk
#  1. first launch: the bundled standalone app (no computer needed)  2. "connect to my computer" via a nexus:// link
set -uxo pipefail
APK="$1"; OUT=out; mkdir -p "$OUT"
PKG=app.nexus.assistant

adb install -r "$APK" | tee "$OUT/install.txt"
adb shell pm grant $PKG android.permission.RECORD_AUDIO
adb logcat -c

# ---- 1. standalone: first launch shows the bundled app and its setup screen
adb shell am start -n $PKG/.MainActivity
sleep 10
adb exec-out screencap -p > "$OUT/1-standalone-app.png"
adb logcat -d -s NexusWeb:I > "$OUT/web-console.txt"
cat "$OUT/web-console.txt"

# ---- 2. connect to a computer: a nexus:// link only pre-fills the setup screen, then we tap Connect
adb shell "am start -a android.intent.action.VIEW -d 'nexus://connect?url=https%3A%2F%2F10.0.2.2%3A8766%2F%3Fkey%3Dabc123' $PKG/.MainActivity"
sleep 4
adb exec-out screencap -p > "$OUT/2-connect-screen.png"
adb shell uiautomator dump /sdcard/ui.xml && adb pull /sdcard/ui.xml "$OUT/ui2.xml"
read CX CY < <(python3 android/test/ui.py "$OUT/ui2.xml" connect)
adb shell input tap "$CX" "$CY"
sleep 12
adb exec-out screencap -p > "$OUT/3-connected-to-computer.png"
# ---- 4. Google / Apple sign-in hand-back: the browser page opens nexus://signin?token=...
adb logcat -c
adb shell "am start -a android.intent.action.VIEW -d 'nexus://signin?token=TESTTOKEN123' $PKG/.MainActivity"
sleep 12
adb logcat -d -s NexusWeb:I > "$OUT/signin-console.txt"
adb exec-out screencap -p > "$OUT/4-after-signin-handoff.png"
adb logcat -d -t 600 > "$OUT/logcat.txt" || true
echo done

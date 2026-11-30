#!/usr/bin/env bash
# Runs inside the Android emulator job:  bash android/test/run_test.sh path/to/Nexus-android.apk
set -uxo pipefail
APK="$1"; OUT=out; mkdir -p "$OUT"
PKG=app.nexus.assistant

adb install -r "$APK" | tee "$OUT/install.txt"
adb shell pm grant $PKG android.permission.RECORD_AUDIO
adb shell am start -n $PKG/.MainActivity
sleep 6
adb exec-out screencap -p > "$OUT/1-setup-screen.png"

adb shell uiautomator dump /sdcard/ui.xml && adb pull /sdcard/ui.xml "$OUT/ui1.xml"
read EX EY < <(python3 android/test/ui.py "$OUT/ui1.xml" edit)
adb shell input tap "$EX" "$EY"; sleep 1
adb shell "input text 'https://10.0.2.2:8766/?key=abc123'"; sleep 1
adb exec-out screencap -p > "$OUT/2-link-typed.png"

adb shell uiautomator dump /sdcard/ui.xml && adb pull /sdcard/ui.xml "$OUT/ui2.xml"
read CX CY < <(python3 android/test/ui.py "$OUT/ui2.xml" connect)
adb shell input tap "$CX" "$CY"
sleep 12
adb exec-out screencap -p > "$OUT/3-after-connect.png"
adb logcat -d -t 400 > "$OUT/logcat.txt" || true
echo done

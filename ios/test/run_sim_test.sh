#!/usr/bin/env bash
# Runs the app in an iPhone and an iPad simulator and checks it reaches the stand-in Nexus server.
#   bash ios/test/run_sim_test.sh path/to/Nexus.app
set -uxo pipefail
APP="$1"; OUT=out; mkdir -p "$OUT"
BUNDLE=app.nexus.assistant

pick() {  # pick the first available simulator whose name starts with $1
  xcrun simctl list devices available -j | python3 -c "
import json, sys
want = sys.argv[1]
d = json.load(sys.stdin)['devices']
for rt in sorted(d, reverse=True):
    for dev in d[rt]:
        if dev['name'].startswith(want) and dev.get('isAvailable', True):
            print(dev['udid']); sys.exit(0)
sys.exit(1)" "$1"
}

run_one() {
  local KIND="$1" KEY="$2"
  local UDID; UDID=$(pick "$KIND") || { echo "no $KIND simulator"; return 1; }
  echo "== $KIND simulator $UDID"
  xcrun simctl boot "$UDID" || true
  xcrun simctl bootstatus "$UDID" -b
  xcrun simctl install "$UDID" "$APP"
  xcrun simctl privacy "$UDID" grant microphone $BUNDLE || true
  local BEFORE; BEFORE=$(wc -l < "$OUT/server.log")
  # first launch with no link: the setup screen
  xcrun simctl launch "$UDID" $BUNDLE
  sleep 5
  xcrun simctl io "$UDID" screenshot "$OUT/$KIND-1-setup.png"
  xcrun simctl terminate "$UDID" $BUNDLE || true
  # then with a link, as if the user had pasted it
  xcrun simctl launch "$UDID" $BUNDLE -NexusURL "https://127.0.0.1:8766/?key=$KEY"
  for i in $(seq 1 40); do   # wait for the page to report in (slow simulators need longer)
    tail -n +"$((BEFORE + 1))" "$OUT/server.log" | grep -q "REPORT MIC" && break
    sleep 3
  done
  sleep 3
  xcrun simctl io "$UDID" screenshot "$OUT/$KIND-2-connected.png"
  tail -n +"$((BEFORE + 1))" "$OUT/server.log" > "$OUT/$KIND-server.log"
  xcrun simctl terminate "$UDID" $BUNDLE || true
  xcrun simctl shutdown "$UDID" || true
}

run_one iPhone iphone
run_one iPad ipad
echo done

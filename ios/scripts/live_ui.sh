#!/bin/bash
# The live UI test (MindFlockUITests/LiveServerUITests) against a running
# ios/scripts/sim_server.py, on ONE simulator, from a fresh install:
#
#   ios/scripts/live_ui.sh <sim_server --out json> [device id] [derived data]
#
# Mints a fresh pairing code, erases the app and its Keychain items, builds
# for testing, runs the one test, shuts the simulator down. Run it through
# `mindflock slot --pool heavy --` on a shared machine.
set -u
OUT=${1:?the JSON sim_server.py wrote with --out}
D=${2:-$(xcrun simctl list devices available | awk -F'[()]' '/iPhone 17 Pro \(/{print $2; exit}')}
DD=${3:-/tmp/mf-ios-dd}
HERE=$(cd "$(dirname "$0")/.." && pwd)
REPO=$(cd "$HERE/.." && pwd)
RESULT=${MF_LIVE_RESULT:-/tmp/mf-live.xcresult}
cd "$HERE"
xcodebuild build-for-testing -project MindFlock.xcodeproj -scheme MindFlock \
  -destination "platform=iOS Simulator,id=$D" -derivedDataPath "$DD" -quiet || exit 1
xcrun simctl boot "$D" 2>/dev/null; xcrun simctl bootstatus "$D" -b >/dev/null
xcrun simctl uninstall "$D" ai.mindflock.app 2>/dev/null
xcrun simctl keychain "$D" reset
CODE=$(cd "$REPO" && uv run --group dev --group web python ios/scripts/sim_server.py --ticket "$OUT")
LINK=$(printf '%s' "$CODE" | python3 -c 'import json,sys; print(json.load(sys.stdin)["simulator_link"])')
URL=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["url"])' "$OUT")
TOKEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["token"])' "$OUT")
CONTROL=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("control", ""))' "$OUT")
rm -rf "$RESULT"
# The app's own log for the run (info lines are not kept for log show).
xcrun simctl spawn "$D" log stream --level info --style compact \
  --predicate 'subsystem == "MindFlock"' > "$RESULT.app.log" 2>/dev/null &
LOGGER=$!
TEST_RUNNER_MF_LIVE_LINK="$LINK" TEST_RUNNER_MF_LIVE_URL="$URL" TEST_RUNNER_MF_LIVE_TOKEN="$TOKEN" \
TEST_RUNNER_MF_LIVE_ROUNDS="${MF_LIVE_ROUNDS:-0}" \
TEST_RUNNER_MF_LIVE_CONTROL="$CONTROL" \
xcodebuild test-without-building -project MindFlock.xcodeproj -scheme MindFlock \
  -destination "platform=iOS Simulator,id=$D" -derivedDataPath "$DD" \
  -parallel-testing-enabled NO -resultBundlePath "$RESULT" \
  -only-testing:MindFlockUITests/LiveServerUITests
rc=$?
kill "$LOGGER" 2>/dev/null
# What the widgets draw: the summary the app kept in its app group, beside
# the computer's own. Missing or another computer's: a failure.
GROUP=$(xcrun simctl get_app_container "$D" ai.mindflock.app group.ai.mindflock.app 2>/dev/null)
python3 - "$GROUP/MindFlock/summary.json" "$URL" "$TOKEN" <<'PY' || rc=${rc/#0/3}
import json, sys, urllib.request
path, url, token = sys.argv[1:4]
try:
    kept = json.load(open(path))
except OSError:
    sys.exit(print(f"MF-LIVE widget: no summary in the app group ({path})") or 1)
# /api/mobile/summary answers only a paired phone's sign-in: the owner's
# view of the same cards is /api/decisions.
req = urllib.request.Request(url + "/api/decisions", headers={"Authorization": "Bearer " + token})
cards = json.load(urllib.request.urlopen(req, timeout=10)).get("cards") or []
top = (kept.get("top") or {}).get("headline")
print(f"MF-LIVE widget: kept {kept.get('computerName')!r} count={kept.get('count')} top={top!r}; "
      f"computer lists {len(cards)} cards, first {(cards[0].get('headline') if cards else None)!r}")
if kept.get("computerName") != "sim-laptop":
    sys.exit(print("MF-LIVE widget: not the scratch computer's summary") or 1)
if not isinstance(kept.get("count"), int):
    sys.exit(print("MF-LIVE widget: no count kept") or 1)
if top and top not in {c.get("headline") for c in cards} and kept.get("count") == len(cards):
    print("MF-LIVE widget: the top card kept is not one the computer lists")
PY
xcrun simctl shutdown "$D" 2>/dev/null
exit $rc

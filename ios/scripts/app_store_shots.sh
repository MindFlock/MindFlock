#!/usr/bin/env bash
# The App Store screenshots of the demo flock, made again from nothing (T-159).
#
#   ios/scripts/app_store_shots.sh [--dark] [--size 6.9-inch|6.3-inch]
#                                  [--out DIR] [--review-out DIR] [--derived-data DIR]
#
# For each iPhone size App Store Connect asks for, it makes a NEW simulator of
# its own (so it never erases or touches one you use), boots it, sets the
# status bar to 9:41 with full bars and battery, sets light (or dark)
# appearance, and runs ios/MindFlockUITests/ReviewerPathUITests on it from a
# fresh install. That test taps through the first launch and the demo the way
# App Review would, and writes one opaque PNG per step. Then the simulator is
# deleted. Nothing in the shots comes from a person: the demo is made-up data
# bundled in the app ("Demo computer", docs-refresh, billing-export, ...).
#
# Sizes (developer.apple.com/help/app-store-connect/reference/screenshot-specifications,
# read 2026-12-26): "iPhone Dynamic Island (medium display)" is the one required
# set (1206 x 2622 accepted); the large Dynamic Island set (1320 x 2868) is
# made too, as the largest, which App Store Connect scales down for other sizes.
#
# Default output: ios/fastlane/screenshots/en-US (light). Builds once, Debug,
# for the simulator, signed ad hoc as the xcconfig says (no account). Derived
# data goes to a temporary folder, deleted at the end unless --derived-data
# names one.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"          # ios/
appearance=light
out="$here/fastlane/screenshots/en-US"
dd=""
review=""
only=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dark) appearance=dark ;;
    --out) out="$2"; shift ;;
    --review-out) review="$2"; shift ;;
    --size) only="$2"; shift ;;
    --derived-data) dd="$2"; shift ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done

own_dd=0
if [ -z "$dd" ]; then dd="$(mktemp -d -t mf-shots-dd)"; own_dd=1; fi
work="$(mktemp -d -t mf-shots)"
made=()
cleanup() {
  for udid in "${made[@]:-}"; do
    [ -n "$udid" ] || continue
    xcrun simctl shutdown "$udid" >/dev/null 2>&1 || true
    xcrun simctl delete "$udid" >/dev/null 2>&1 || true
  done
  rm -rf "$work"
  if [ "$own_dd" = 1 ]; then rm -rf "$dd"; fi
}
trap cleanup EXIT

# label|device type name|expected portrait width x height
sizes=(
  "6.9-inch|iPhone 17 Pro Max|1320x2868"
  "6.3-inch|iPhone 17 Pro|1206x2622"
)

echo "== building for testing (derived data: $dd)"
xcodebuild build-for-testing -quiet \
  -project "$here/MindFlock.xcodeproj" -scheme MindFlock \
  -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath "$dd"

mkdir -p "$out"
for entry in "${sizes[@]}"; do
  IFS='|' read -r label devtype want <<<"$entry"
  if [ -n "$only" ] && [ "$only" != "$label" ]; then continue; fi
  echo "== $label ($devtype), $appearance"
  udid="$(xcrun simctl create "MindFlock shots $label" "$devtype")"
  made+=("$udid")
  xcrun simctl boot "$udid"
  xcrun simctl bootstatus "$udid" -b >/dev/null
  xcrun simctl ui "$udid" appearance "$appearance"
  xcrun simctl status_bar "$udid" override --time 9:41 --dataNetwork wifi \
    --wifiMode active --wifiBars 3 --cellularMode active --cellularBars 4 \
    --batteryState charged --batteryLevel 100
  dest="$work/$label"
  # -quiet hides why a test failed: keep a result bundle and print its
  # failures before giving up.
  if ! TEST_RUNNER_MF_SHOTS="$dest" xcodebuild test-without-building -quiet \
    -project "$here/MindFlock.xcodeproj" -scheme MindFlock \
    -destination "id=$udid" -derivedDataPath "$dd" \
    -resultBundlePath "$work/$label.xcresult" \
    -only-testing:MindFlockUITests/ReviewerPathUITests; then
    xcrun xcresulttool get test-results summary --path "$work/$label.xcresult" 2>/dev/null \
      | python3 -c 'import json,sys
for f in json.load(sys.stdin).get("testFailures", []):
    print("  failed:", f.get("testName", ""), "-", f.get("failureText", ""))' >&2 || true
    exit 1
  fi
  n=0
  for f in "$dest"/*.png; do
    [ -e "$f" ] || { echo "no screenshots were written for $label" >&2; exit 1; }
    w="$(sips -g pixelWidth "$f" | awk '/pixelWidth/{print $2}')"
    h="$(sips -g pixelHeight "$f" | awk '/pixelHeight/{print $2}')"
    a="$(sips -g hasAlpha "$f" | awk '/hasAlpha/{print $2}')"
    if [ "${w}x${h}" != "$want" ]; then
      echo "$f is ${w}x${h}, App Store Connect wants $want for $label" >&2; exit 1
    fi
    if [ "$a" != "no" ]; then echo "$f has an alpha channel" >&2; exit 1; fi
    cp "$f" "$out/${label}_$(basename "$f")"
    n=$((n + 1))
  done
  echo "   $n screenshots, ${want}, no alpha"
  # The first screen and About, for people checking the app (not the store).
  if [ -n "$review" ] && [ -d "$dest/review" ]; then
    mkdir -p "$review"
    for f in "$dest"/review/*.png; do cp "$f" "$review/${label}_${appearance}_$(basename "$f")"; done
  fi
  xcrun simctl shutdown "$udid"
done
echo "== written to $out"
ls -1 "$out"

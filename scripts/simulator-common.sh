#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. https://mozilla.org/MPL/2.0/.
# Sourcing this file never touches a simulator.

inkle_options() {
  INKLE_DEVICE=all
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --device)
        [[ $# -ge 2 ]] || { echo '--device braucht iphone, ipad oder all' >&2; exit 64; }
        INKLE_DEVICE="$2"; shift 2 ;;
      --help|-h)
        echo "Aufruf: $0 [--device iphone|ipad|all] (Standard: beide Projektgeräte)"
        exit 0 ;;
      *) echo "Unbekannte Option: $1" >&2; exit 64 ;;
    esac
  done
  case "$INKLE_DEVICE" in iphone|ipad|all) ;; *) echo 'Ungültiges Gerät' >&2; exit 64 ;; esac
}

inkle_begin() {
  INKLE_DERIVED_DATA="${LOCAL_CI_DERIVED_DATA:-$PWD/build/DerivedData}"
  mkdir -p "$INKLE_DERIVED_DATA" build/ci
  INKLE_DERIVED_DATA="$(cd "$INKLE_DERIVED_DATA" && pwd -P)"
  INKLE_LOGS="$PWD/build/ci"
  INKLE_LOCK="$INKLE_DERIVED_DATA/.inkle-simulators.lock"
  if ! mkdir "$INKLE_LOCK" 2>/dev/null; then
    echo "Build/Test läuft bereits oder wurde hart beendet: $INKLE_LOCK" >&2
    exit 75
  fi
  INKLE_SIM_IDS=()
  INKLE_SIM_FAMILIES=()
  trap 'inkle_cleanup $?' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
}

inkle_cleanup() {
  local status="$1" udid
  trap - EXIT INT TERM
  for udid in ${INKLE_SIM_IDS[@]+"${INKLE_SIM_IDS[@]}"}; do
    # Shutdown of an already stopped device returns nonzero. Verify that case
    # rather than hiding shutdown failures or touching unrelated devices.
    if ! xcrun simctl shutdown "$udid" >> "$INKLE_LOGS/shutdown.log" 2>&1; then
      if ! xcrun simctl list devices --json | python3 scripts/simulator-devices.py stopped "$udid"; then
        echo "Projektgerät $udid konnte nicht heruntergefahren werden (build/ci/shutdown.log)." >&2
        [[ "$status" -ne 0 ]] || status=1
      fi
    fi
  done
  rm -f "$INKLE_LOCK/plan" "$INKLE_LOCK/devices.json"
  rmdir "$INKLE_LOCK"
  exit "$status"
}

inkle_log() {
  local log="$1" status
  shift
  echo "Läuft: $1 (Log: $log)"
  if "$@" > "$log" 2>&1; then
    return 0
  else
    status=$?
    tail -n 60 "$log" >&2
    return "$status"
  fi
}

inkle_devices() {
  local family udid type runtime
  xcrun simctl list --json > "$INKLE_LOCK/devices.json"
  python3 scripts/simulator-devices.py plan "$INKLE_DEVICE" \
    < "$INKLE_LOCK/devices.json" > "$INKLE_LOCK/plan"
  while IFS='|' read -r family udid type runtime; do
    if [[ -z "$udid" ]]; then
      udid="$(xcrun simctl create "inkle-md $([[ "$family" == iphone ]] && echo iPhone || echo iPad)" "$type" "$runtime")"
    fi
    [[ "$udid" =~ ^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$ ]] || {
      echo "Ungültige Simulator-ID für $family" >&2; return 65;
    }
    INKLE_SIM_IDS+=("$udid")
    INKLE_SIM_FAMILIES+=("$family")
  done < "$INKLE_LOCK/plan"
}

inkle_build() {
  local index device
  for index in "${!INKLE_SIM_IDS[@]}"; do
    device="${INKLE_SIM_FAMILIES[$index]}"
    inkle_log "$INKLE_LOGS/build-$device.log" xcodebuild build \
      -project hosts/demo/StoryWeaverDemo.xcodeproj -scheme StoryWeaverDemo \
      -configuration Debug -destination "platform=iOS Simulator,id=${INKLE_SIM_IDS[$index]}" \
      -derivedDataPath "$INKLE_DERIVED_DATA" CODE_SIGNING_ALLOWED=NO
  done
}

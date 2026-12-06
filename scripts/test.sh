#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. https://mozilla.org/MPL/2.0/.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source scripts/simulator-common.sh
inkle_options "$@"
inkle_begin
./scripts/ci-prepare.sh
npm test --silent
# These tests invoke Node via Foundation.Process and therefore run on macOS.
swift test --package-path hosts/ios --scratch-path "$INKLE_DERIVED_DATA/swift-package"
inkle_devices
# The central pre-push hook calls only test.sh for projects with a test target.
# Include the explicit demo build here as well as the simulator tests.
inkle_build
result_dir="$(mktemp -d "$INKLE_LOGS/tests.XXXXXX")"
for index in "${!INKLE_SIM_IDS[@]}"; do
  udid="${INKLE_SIM_IDS[$index]}"
  device="${INKLE_SIM_FAMILIES[$index]}"
  inkle_log "$INKLE_LOGS/boot-$device.log" xcrun simctl bootstatus "$udid" -b
  inkle_log "$INKLE_LOGS/test-$device.log" xcodebuild test \
    -project hosts/demo/StoryWeaverDemo.xcodeproj -scheme StoryWeaverDemo \
    -configuration Debug -destination "platform=iOS Simulator,id=$udid" \
    -derivedDataPath "$INKLE_DERIVED_DATA" -resultBundlePath "$result_dir/$device.xcresult" \
    -parallel-testing-enabled NO -maximum-concurrent-test-simulator-destinations 1 \
    CODE_SIGNING_ALLOWED=NO
done

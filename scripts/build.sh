#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. https://mozilla.org/MPL/2.0/.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source scripts/simulator-common.sh
inkle_options "$@"
inkle_begin
./scripts/ci-prepare.sh
inkle_devices
inkle_build

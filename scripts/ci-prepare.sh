#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. https://mozilla.org/MPL/2.0/.
# Prepares generated inputs in a fresh tree without Xcode or a simulator.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
./scripts/check-simulator-broker-retired.sh
npm run --silent build:example
for name in thornwood-book house nightside leuchtturm intercept; do
  node src/cli.js bundle "examples/$name/book.yaml" --out "hosts/demo/Books/$name" --quiet
done
(cd hosts/demo && xcodegen generate)

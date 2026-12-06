#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. https://mozilla.org/MPL/2.0/.
# Marker for the central pre-push consistency gate and repository-only ratchet.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python3 - <<'PY'
import json
import os
from pathlib import Path
import re
import subprocess
import sys

errors = []
required = ("build.sh", "test.sh", "ci-prepare.sh", "check-simulator-broker-retired.sh",
            "hook-block-naked-xcodebuild.py", "simulator-devices.py", "simulator-common.sh")
for name in required:
    path = Path("scripts") / name
    if not path.is_file() or not os.access(path, os.X_OK):
        errors.append(f"{path} fehlt oder ist nicht ausführbar")

# Include new, untracked scripts so a regression is caught before a commit.
paths = subprocess.check_output([
    "git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--",
    "scripts", ".claude/settings.json", ".localci.conf", "hosts/demo/project.yml",
]).decode().split("\0")
for name in sorted(set(paths) - {"", "scripts/check-simulator-broker-retired.sh"}):
    path = Path(name)
    if not path.is_file():
        continue
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        line = line.replace("check-simulator-broker-retired.sh", "")
        if re.search(r"simulator[-_]broker|sim-lauf\.sh|xcode-lauf\.sh|\bsim_(?:build|test)\b", line):
            errors.append(f"{name}:{number}: externer Build-/Simulator-Einstieg")

try:
    settings = json.loads(Path(".claude/settings.json").read_text())
    hooks = settings["hooks"]["PreToolUse"]
    if not any(group.get("matcher") == "Bash" and any(
        "scripts/hook-block-naked-xcodebuild.py" in hook.get("command", "")
        for hook in group.get("hooks", [])) for group in hooks):
        errors.append("Projekt-Hook gegen direkte Xcode-/Simulator-Aufrufe fehlt")
except (OSError, ValueError, KeyError, TypeError):
    errors.append(".claude/settings.json ist ungültig oder enthält keinen Projekt-Hook")

config = Path(".localci.conf").read_text()
for setting in ("CI_XCODEPROJ=hosts/demo/StoryWeaverDemo.xcodeproj", "CI_SCHEME=StoryWeaverDemo",
                "CI_PREPARE=scripts/ci-prepare.sh", "CI_TESTS=an",
                "CI_LINT=scripts/check-simulator-broker-retired.sh"):
    if setting not in config.splitlines():
        errors.append(f".localci.conf: {setting} fehlt")

for error in errors:
    print(error, file=sys.stderr)
if errors:
    sys.exit(1)
print("Projekt-Skripte und Hook verwenden den direkten Build-/Test-Weg.")
PY

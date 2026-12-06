#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. https://mozilla.org/MPL/2.0/.
"""Pure selection of the two project devices from simctl JSON; no subprocesses."""

import json
import re
import sys


def version(value):
    return tuple(int(part) for part in value.split("."))


def plan(data, selection):
    runtimes = [r for r in data["runtimes"]
                if r.get("isAvailable") and r["identifier"].startswith("com.apple.CoreSimulator.SimRuntime.iOS-")]
    if not runtimes:
        raise ValueError("Keine verfügbare iOS-Simulator-Runtime installiert")
    runtime = max(runtimes, key=lambda r: version(r["version"]))
    parts = version(runtime["version"]) + (0, 0)
    runtime_version = (parts[0] << 16) | (parts[1] << 8) | parts[2]
    families = {"iphone": "iPhone", "ipad": "iPad"}
    rows = []
    for family, name in families.items():
        if selection not in ("all", family):
            continue
        types = [t for t in data["devicetypes"] if t["name"].startswith(name)
                 and t.get("minRuntimeVersion", 0) <= runtime_version <= t.get("maxRuntimeVersion", 0xFFFFFFFF)]
        existing = [(r, d) for r, devices in data["devices"].items() for d in devices
                    if d["name"] == f"inkle-md {name}"]
        if len(existing) > 1:
            raise ValueError(f"Mehrdeutiger Simulatorname: inkle-md {name}; bitte manuell bereinigen")
        if existing:
            runtime_id, device = existing[0]
            known_types = {t["identifier"] for t in data["devicetypes"] if t["name"].startswith(name)}
            if (not device.get("isAvailable") or runtime_id not in {r["identifier"] for r in runtimes}
                    or device.get("deviceTypeIdentifier") not in known_types):
                raise ValueError(f"inkle-md {name} ist nicht als {name} verfügbar; bitte manuell reparieren")
            udid = device["udid"]
            if not re.fullmatch(r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}", udid):
                raise ValueError("Ungültige Simulator-ID")
            rows.append((family, udid, device["deviceTypeIdentifier"], runtime_id))
        else:
            if not types:
                raise ValueError(f"Kein kompatibler Gerätetyp für {name}")
            rows.append((family, "", types[-1]["identifier"], runtime["identifier"]))
    return rows


def main():
    data = json.load(sys.stdin)
    if len(sys.argv) != 3:
        raise ValueError("Aufruf: simulator-devices.py plan iphone|ipad|all oder stopped UDID")
    if sys.argv[1] == "stopped":
        matches = [d for devices in data["devices"].values() for d in devices if d["udid"] == sys.argv[2]]
        return 0 if len(matches) == 1 and matches[0]["state"] == "Shutdown" else 1
    if sys.argv[1] != "plan" or sys.argv[2] not in ("iphone", "ipad", "all"):
        raise ValueError("Ungültiger Auswahlmodus")
    for row in plan(data, sys.argv[2]):
        print("|".join(row))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError) as error:
        print(f"Simulator-Auswahl: {error}", file=sys.stderr)
        sys.exit(65)

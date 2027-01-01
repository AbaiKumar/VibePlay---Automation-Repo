#!/usr/bin/env python3
"""Turns the choices made when starting the workflow into its list of test jobs.

Reads TAGS, ANDROID, DEVICE and PRIVATE from the environment and prints the jobs as JSON.
ANDROID and DEVICE are the texts of the dropdowns in .github/workflows/e2e.yml. Keep the two in step:
a version added here must be added there, and the other way round.
"""
import json
import os
import re
import sys

# API level: Android version. It starts at the oldest version the app supports.
VERSIONS = {30: "11", 31: "12", 32: "12L", 33: "13", 34: "14", 35: "15", 36: "16", 37: "17"}
# Emulator images that are not named after the API level alone.
IMAGES = {37: "37.0"}


def parts(tags, private):
    """How the screen is held, and the share of the flows that each job runs."""
    def split(tag, count):
        return [(tag, "portrait", f"{n}/{count}") for n in range(1, count + 1)]

    if tags == "all":
        ui, functional = (1, 3) if private else (2, 7)
        return split("ui", ui) + split("functional", functional) + [("basic", "landscape", "1/1")]
    if tags in ("basic", "formats"):
        return [(tags, "portrait", "1/1"), (tags, "landscape", "1/1")]
    if tags in ("functional", "regression"):
        return split(tags, 2)
    return [(tags, "portrait", "1/1")]


def levels(choice):
    if choice == "All versions":
        return list(VERSIONS)
    match = re.search(r"API (\d+)", choice)
    if not match or int(match[1]) not in VERSIONS:
        sys.exit(f"Unknown Android version: {choice}")
    return [int(match[1])]


def types(choice):
    if choice == "Mobile and tablet":
        return ["Mobile", "Tablet"]
    if choice not in ("Mobile", "Tablet"):
        sys.exit(f"Unknown device: {choice}")
    return [choice]


def profile(api, device):
    if device == "Tablet":
        return "Nexus 10"
    # A small screen on the oldest version.
    return "Nexus 4" if api == min(VERSIONS) else "pixel_6"


def build(tags, android, device, private):
    return [
        {
            "id": f"api{api}-{kind.lower()}-{re.sub('[^A-Za-z0-9]+', '-', tag)}-{orientation}-{shard.replace('/', 'of')}",
            "android": VERSIONS[api],
            "api": api,
            "image": IMAGES.get(api, str(api)),
            "device": kind,
            "profile": profile(api, kind),
            "tags": tag,
            "orientation": orientation,
            "shard": shard,
        }
        for api in levels(android)
        for kind in types(device)
        for tag, orientation, shard in parts(tags, private)
    ]


if __name__ == "__main__":
    print(json.dumps(build(
        (os.environ.get("TAGS") or "basic").strip(),
        os.environ.get("ANDROID") or "Android 11 (API 30)",
        os.environ.get("DEVICE") or "Mobile",
        os.environ.get("PRIVATE") == "true",
    )))

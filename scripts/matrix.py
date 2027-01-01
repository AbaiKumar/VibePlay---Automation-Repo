#!/usr/bin/env python3
"""Turns the choices made when starting the workflow into its list of test jobs.

Reads TAGS, ANDROID, DEVICE and SIZE from the environment and prints the jobs as JSON. ANDROID is a list of
API levels, such as "30 34". The others are the texts of the dropdowns in .github/workflows/e2e.yml.
Keep the two in step: a choice added here must be added there, and the other way round.
"""
import json
import os
import sys

# API level: Android version. It starts at the oldest version the app supports.
VERSIONS = {30: "11", 31: "12", 32: "12L", 33: "13", 34: "14", 35: "15", 36: "16", 37: "17"}
# Emulator images that are not named after the API level alone.
IMAGES = {37: "37.0"}
# Resolution, upright, and density. Together they decide the width that the app lays itself out for (dp).
SCREENS = {
    "Mobile": {
        "small": ("720x1280", 320),    # 360 dp wide
        "medium": ("1080x2400", 420),  # 411 dp
        "large": ("1440x3120", 480),   # 480 dp
    },
    "Tablet": {
        "small": ("1200x1920", 320),   # 600 dp, about 7 inches
        "medium": ("1600x2560", 320),  # 800 dp, about 10 inches
        "large": ("1848x2960", 280),   # 1056 dp, about 14 inches
    },
}
# The screen of these is replaced by scripts/prepare-avd.sh.
PROFILES = {"Mobile": "pixel_6", "Tablet": "Nexus 10"}

# How the screen is held, and the share of the flows that each job runs. A job should stay well under
# the 45 minutes that the workflow allows; a flow takes about half a minute.
PARTS = {
    # Pull requests, which have no form to choose in.
    "basic": [("portrait", "1/1"), ("landscape", "1/1")],
    "ui": [("portrait", "1/1")],
    "functional": [("portrait", f"{part}/4") for part in range(1, 5)],
    "regression": [("portrait", "1/2"), ("portrait", "2/2")],
}


def levels(choice):
    chosen = choice.split()
    if not chosen:
        # Only pull requests have no form to tick a version in.
        if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
            sys.exit("Tick at least one Android version.")
        return [min(VERSIONS)]
    unknown = [level for level in chosen if level not in map(str, VERSIONS)]
    if unknown:
        sys.exit(f"Unknown API level: {', '.join(unknown)}")
    return [int(level) for level in chosen]


def types(choice):
    if choice == "Mobile and tablet":
        return ["Mobile", "Tablet"]
    if choice not in SCREENS:
        sys.exit(f"Unknown device: {choice}")
    return [choice]


def sizes(choice):
    """The dropdown says "Small - mobile 720x1280, tablet 1200x1920"; only its first word counts."""
    size = choice.split(" ")[0].lower()
    if size == "all":
        return ["small", "medium", "large"]
    if size not in SCREENS["Mobile"]:
        sys.exit(f"Unknown screen size: {choice}")
    return [size]


def build(tags, android, device, screen):
    if tags not in PARTS:
        sys.exit(f"Unknown tests: {tags}")
    return [
        {
            "id": f"api{api}-{kind.lower()}-{size}-{tags}-{orientation}-{shard.replace('/', 'of')}",
            "android": VERSIONS[api],
            "api": api,
            "image": IMAGES.get(api, str(api)),
            "device": kind,
            "profile": PROFILES[kind],
            "size": size,
            "screen": SCREENS[kind][size][0],
            "density": SCREENS[kind][size][1],
            "tags": tags,
            "orientation": orientation,
            "shard": shard,
        }
        for api in levels(android)
        for kind in types(device)
        for size in sizes(screen)
        for orientation, shard in PARTS[tags]
    ]


if __name__ == "__main__":
    print(json.dumps(build(
        (os.environ.get("TAGS") or "basic").lower(),
        os.environ.get("ANDROID", ""),
        os.environ.get("DEVICE") or "Mobile",
        # Most layout problems show on a small screen first, so pull requests use that.
        os.environ.get("SIZE") or "Small",
    )))

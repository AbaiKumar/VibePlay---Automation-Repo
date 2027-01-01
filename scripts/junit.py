#!/usr/bin/env python3
"""Reads the JUnit files of a run. Used by scripts/run-e2e.sh and scripts/make_report.py.

    python3 scripts/junit.py lost build/e2e       # the flows that did not really run, one per line
    python3 scripts/junit.py failed build/e2e     # how many cases failed or did not run

When the connection to the device breaks, Maestro fails every remaining flow at once. Those flows are
"lost": run-e2e.sh runs them again, and the new result, in report-2.xml and so on, replaces the old one.
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

LOST = re.compile(r"Device server died|device '[^']*' not found|device offline|StatusRuntimeException: UNAVAILABLE")


def outcome(test):
    """passed, failed or lost, and the error."""
    failure = test.find("failure")
    if failure is None:
        failure = test.find("error")
    if failure is None:
        return ("passed", "") if test.get("status", "SUCCESS") in ("SUCCESS", "WARNING") else ("failed", "Failed")
    error = (failure.text or failure.get("message") or "Failed").strip()
    return ("lost" if LOST.search(error) else "failed"), error


def read(folder):
    """The last result of every case, by name, in the order in which they first ran."""
    tests = {}
    number = lambda path: int(re.sub(r"\D", "", path.stem) or 1)
    for path in sorted(Path(folder).glob("report*.xml"), key=number):
        try:
            tests.update((test.get("name"), test) for test in ET.parse(path).getroot().iter("testcase"))
        except ET.ParseError:
            # Maestro was stopped while writing it.
            print(f"{path} is incomplete", file=sys.stderr)
    return tests


def flow_file(test):
    """The path from "flows/" on, which is the same in every copy of the flows."""
    return re.sub(r"^.*?(?=flows/)", "", (test.get("file") or "").replace("\\", "/"))


if __name__ == "__main__":
    action, results = sys.argv[1], read(sys.argv[2]).values()
    if action == "lost":
        for case in results:
            if outcome(case)[0] == "lost":
                print(flow_file(case))
    elif action == "failed":
        print(sum(outcome(case)[0] != "passed" for case in results))
    else:
        sys.exit(f"Unknown action: {action}")

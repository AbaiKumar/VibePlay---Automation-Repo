#!/usr/bin/env python3
"""Makes one HTML report from the results of one or more runs of the end-to-end tests.

    python scripts/make_report.py build/e2e                      # a local run
    python scripts/make_report.py results --plan plan.json       # all the jobs of a GitHub run

The report is a folder: index.html and the screenshots it shows. It needs no internet connection.
--plan is the list of jobs from scripts/matrix.py. A job in it that left no results is then reported too.
"""
import argparse
import datetime
import html
import json
import os
import re
import shutil
from pathlib import Path

import junit

esc = lambda value: html.escape(str(value), quote=True)

STATUS = {"passed": "Passed", "failed": "Failed", "stopped": "Not finished", "lost": "Not run"}
# Steps that only prepare Maestro itself.
HIDDEN = {"defineVariablesCommand", "applyConfigurationCommand"}


# ---------- Reading the results ----------

def selector(value):
    """The element a step looks for, in words."""
    if not isinstance(value, dict):
        return str(value)
    found = [f'"{value[key]}"' for key in ("textRegex", "idRegex") if value.get(key)]
    text = " ".join(found) or "an element"
    if value.get("index") not in (None, ""):
        text += f" (number {value['index']}, counted from 0)"
    for key, word in (("below", "below"), ("above", "above"), ("childOf", "inside"),
                      ("leftOf", "left of"), ("rightOf", "right of"), ("containsChild", "containing")):
        if value.get(key):
            text += f" {word} {selector(value[key])}"
    for key in ("enabled", "checked", "selected", "focused"):
        if value.get(key) is not None:
            text += f", {'' if value[key] in (True, 'true') else 'not '}{key}"
    return text


def condition(value):
    found = []
    if value.get("visible"):
        found.append(f"{selector(value['visible'])} is visible")
    if value.get("notVisible"):
        found.append(f"{selector(value['notVisible'])} is not visible")
    if value.get("scriptCondition"):
        found.append(f"{value['scriptCondition']} is true")
    if value.get("platform"):
        found.append(f"the platform is {value['platform']}")
    return " and ".join(found) or "the condition holds"


def describe(kind, args):
    """One step of a flow, in words."""
    if args.get("label"):
        return args["label"]
    if kind == "tapOnElement":
        taps = "Long press" if args.get("longPress") else "Double tap" if args.get("repeat") else "Tap"
        return f"{taps} {selector(args.get('selector'))}"
    if kind == "tapOnPointV2Command":
        return f"{'Long press' if args.get('longPress') else 'Tap'} the screen at {args.get('point')}"
    if kind == "assertConditionCommand":
        return f"Check that {condition(args.get('condition') or {})}"
    if kind == "launchAppCommand":
        return "Open the app" + (" with cleared data" if args.get("clearState") else "")
    if kind == "stopAppCommand":
        return "Close the app"
    if kind == "inputTextCommand":
        return f'Type "{args.get("text", "")}"'
    if kind == "eraseTextCommand":
        return "Erase the text"
    if kind == "scrollUntilVisible":
        return f"Scroll {str(args.get('direction', '')).lower()} to {selector(args.get('selector'))}"
    if kind == "swipeCommand":
        if args.get("startRelative"):
            return f"Swipe from {args['startRelative']} to {args.get('endRelative')}"
        return f"Swipe {str(args.get('direction', '')).lower()}".strip()
    if kind == "setOrientationCommand":
        return f"Turn the screen: {str(args.get('orientation', '')).replace('_', ' ').lower()}"
    if kind == "pressKeyCommand":
        return f"Press the {str(args.get('code', '')).replace('_', ' ').lower()} key"
    if kind == "backPressCommand":
        return "Go back"
    if kind == "openLinkCommand":
        return f"Open {args.get('link')}"
    if kind == "takeScreenshotCommand":
        return "Take a screenshot"
    if kind == "evalScriptCommand":
        return f"Calculate {args.get('scriptString', '')}"
    if kind == "runFlowCommand":
        if args.get("sourceDescription"):
            return "Steps: " + Path(args["sourceDescription"]).stem.replace("_", " ")
        return f"If {condition(args['condition'])}" if args.get("condition") else "Steps"
    if kind == "repeatCommand":
        return "Repeat" + (f" while {condition(args['condition'])}" if args.get("condition") else "")
    if kind == "retryCommand":
        return "Try, and again if it fails"
    words = re.sub(r"(?<!^)(?=[A-Z])", " ", re.sub(r"(V\d+)?Command$", "", kind)).lower()
    return words.capitalize()


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def read_flow(folder):
    """The steps and screenshots that Maestro kept for one flow."""
    steps, failures, shots, config = [], [], [], {}
    for entry in read_json(folder / "commands.json", []):
        kind, raw = next(iter(entry["command"].items()))
        meta = entry.get("metadata") or {}
        if kind == "applyConfigurationCommand" and meta.get("depth", 0) == 0:
            config = raw.get("config") or {}
        if kind in HIDDEN:
            continue
        args = (meta.get("evaluatedCommand") or {}).get(kind) or raw
        state = meta.get("status", "PENDING")
        step = {
            "text": describe(kind, args), "state": state, "depth": meta.get("depth", 0),
            "ms": meta.get("duration") or 0, "error": (meta.get("error") or {}).get("message", ""),
        }
        steps.append(step)
        images = [folder / a["path"] for a in meta.get("artifacts") or [] if a.get("type") in ("SCREENSHOT", "TAKE_SCREENSHOT")]
        if state == "FAILED":
            # A group that fails repeats the picture of the step in it that failed: only steps count.
            if kind not in ("runFlowCommand", "retryCommand", "repeatCommand"):
                failures += [(f"When it failed: {step['text']}", image) for image in images]
        elif kind == "takeScreenshotCommand":
            name = str(args.get("path", ""))
            label = "Last screen" if name == "final-screen" else name
            shots += [(label, image) for image in images]
    # Only the last failure decides the result; earlier ones were tried again.
    return {"config": config, "steps": steps, "failure": failures[-1:], "shots": shots}


def pictures(flow, status):
    """A case can pass although a step failed first, so only a failed case shows the failure."""
    return (flow["failure"] if status == "failed" else []) + flow["shots"]


def read_job(folder):
    """The cases of one job, from Maestro's JUnit files and its folder for each flow."""
    flows = {}
    for path in sorted(folder.rglob("commands.json")):
        flow = read_flow(path.parent)
        flows[flow["config"].get("name") or path.parent.name] = flow
    cases = []
    for name, test in junit.read(folder).items():
        flow = flows.pop(name, {"config": {}, "steps": [], "failure": [], "shots": []})
        status, error = junit.outcome(test)
        if status == "lost":
            error = f"The connection to the device was lost, so this case says nothing about the app.\n{error}"
        tags = [t.strip() for p in test.iter("property") if p.get("name") == "tags" for t in p.get("value", "").split(",")]
        cases.append({
            "name": name, "file": junit.flow_file(test),
            "status": status,
            "error": error,
            "seconds": float(test.get("time") or 0), "started": test.get("timestamp", ""),
            "tags": tags or flow["config"].get("tags") or [], "steps": flow["steps"], "shots": pictures(flow, status),
        })
    # Maestro writes the JUnit file at the very end, so a job that was stopped only has the folders.
    for name, flow in flows.items():
        top = [s for s in flow["steps"] if s["depth"] == 0]
        failed = [s for s in top if s["state"] == "FAILED"]
        done = top and all(s["state"] in ("COMPLETED", "SKIPPED", "WARNED") for s in top)
        status = "failed" if failed else "passed" if done else "stopped"
        cases.append({
            "name": name, "file": "", "status": status,
            "error": failed[-1]["error"] if failed else "" if done else "The run stopped during this case.",
            "seconds": sum(s["ms"] for s in top) / 1000, "started": "",
            "tags": flow["config"].get("tags") or [], "steps": flow["steps"], "shots": pictures(flow, status),
        })
    return cases


def environment(info):
    """What a case ran on. Jobs that only run another share of the flows belong together."""
    width = info["screen"].split("x")[0]
    return (int(info["api"]), info["device"], int(width) if width.isdigit() else 0, info["size"], info["screen"], info["orientation"])


def environment_name(key, versions):
    api, device, _, size, screen, orientation = key
    return f"Android {versions[api]} (API {api}), {f'{size} {device}'.strip().lower()} {screen}, {orientation}"


# ---------- Writing the page ----------

STYLE = """
:root{--bg:#f6f7f9;--card:#fff;--text:#1b2230;--soft:#5b6577;--line:#dde1e8;--ok:#177245;--okbg:#e2f4ea;--bad:#b3261e;--badbg:#fce8e6;--warn:#8a5300;--warnbg:#fff1d6;--link:#2456c7}
@media(prefers-color-scheme:dark){:root{--bg:#12151b;--card:#1b2029;--text:#e7eaf0;--soft:#a3adbd;--line:#323a47;--ok:#7bd8a4;--okbg:#173626;--bad:#ffaba4;--badbg:#45201d;--warn:#f5c673;--warnbg:#3d2e12;--link:#9dbcff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,"Segoe UI",Roboto,sans-serif}
main{max-width:1180px;margin:auto;padding:28px 20px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:34px 0 12px}h4{font-size:14px;margin:16px 0 6px}
a{color:var(--link)}.soft{color:var(--soft)}
.totals{display:flex;flex-wrap:wrap;gap:12px;margin:22px 0}
.totals div{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 18px;min-width:118px}
.totals b{display:block;font-size:25px;line-height:1.25}
.passed{color:var(--ok)}.failed{color:var(--bad)}.stopped,.lost{color:var(--warn)}
.tag{display:inline-block;border-radius:5px;padding:1px 8px;font-size:13px;font-weight:600;white-space:nowrap}
.tag.passed{background:var(--okbg)}.tag.failed{background:var(--badbg)}.tag.stopped,.tag.lost{background:var(--warnbg)}
.scroll{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top}
tr:last-child td{border-bottom:0}th{font-size:13px;color:var(--soft)}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.filters{display:flex;flex-wrap:wrap;gap:10px;position:sticky;top:0;background:var(--bg);padding:10px 0;z-index:1}
.filters label{font-size:13px;color:var(--soft)}
.filters select,.filters input{display:block;font:inherit;color:var(--text);background:var(--card);border:1px solid var(--line);border-radius:7px;padding:6px 9px;max-width:100%}
.case{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:8px 0}
.case>summary{cursor:pointer;padding:11px 14px;display:flex;gap:12px;align-items:baseline}
.case>summary .name{flex:1;font-weight:600;overflow-wrap:anywhere}
.body{padding:0 14px 14px;border-top:1px solid var(--line)}
.result{padding:12px 0;border-bottom:1px solid var(--line)}.result:last-child{border-bottom:0}
.error{background:var(--badbg);color:var(--bad);border-radius:7px;padding:8px 12px;margin:8px 0;white-space:pre-wrap;overflow-wrap:anywhere}
.shots{display:flex;flex-wrap:wrap;gap:14px;margin:10px 0}.shots figure{margin:0;max-width:270px}
.shots img{display:block;max-width:100%;max-height:400px;border:1px solid var(--line);border-radius:7px}
figcaption{font-size:13px;color:var(--soft);overflow-wrap:anywhere}
ol.steps{margin:8px 0;padding:0;list-style:none;font-size:14px}ol.steps li{display:flex;gap:10px;padding:2px 0;overflow-wrap:anywhere}
ol.steps .what{flex:1}ol.steps .SKIPPED,ol.steps .PENDING{color:var(--soft)}ol.steps .FAILED{color:var(--bad);font-weight:600}ol.steps .WARNED,ol.steps .RUNNING{color:var(--warn)}
ol.steps .state{width:76px;flex:none;font-size:13px}ol.steps .time{font-variant-numeric:tabular-nums;color:var(--soft)}
[hidden]{display:none!important}
"""

SCRIPT = """
const $=id=>document.getElementById(id), cases=[...document.querySelectorAll('.case')];
function filter(){
  const status=$('status').value, env=$('env').value, feature=$('feature').value, text=$('text').value.trim().toLowerCase();
  let shown=0;
  for(const item of cases){
    let any=false;
    for(const result of item.querySelectorAll('.result')){
      const ok=(!status||result.dataset.status===status)&&(!env||result.dataset.env===env);
      result.hidden=!ok; any=any||ok;
    }
    item.hidden=!(any&&(!feature||item.dataset.feature===feature)&&(!text||item.dataset.text.includes(text)));
    if(!item.hidden) shown++;
  }
  $('shown').textContent=shown+' of '+cases.length+' cases shown';
}
for(const id of ['status','env','feature','text']) $(id).addEventListener('input',filter);
filter();
"""

STATES = {"COMPLETED": "Done", "FAILED": "Failed", "SKIPPED": "Skipped", "WARNED": "Not met", "RUNNING": "Stopped", "PENDING": "Not run"}


def duration(seconds):
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes} min {seconds} s" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def badge(status, text=None):
    return f'<span class="tag {status}">{esc(text or STATUS[status])}</span>'


SEVERITY = ("failed", "stopped", "lost", "passed")


def worst(results):
    found = {r["status"] for r in results}
    return next(s for s in SEVERITY if s in found)


def counts(results):
    return {status: sum(r["status"] == status for r in results) for status in STATUS}


def options(values, every):
    return f'<option value="">{every}</option>' + "".join(f'<option value="{esc(v)}">{esc(t)}</option>' for v, t in values)


def feature_of(case):
    """"Audio - albums open their tracks" is about Audio."""
    return case["name"].split(" - ")[0] if " - " in case["name"] else "Other"


def copy_shots(results, out):
    """Puts the pictures next to the page, under short names that work in a link."""
    images = out / "screenshots"
    number = 0
    for result in results:
        kept = []
        for label, source in result["shots"]:
            # A picture that could not be taken leaves an empty file.
            if source.is_file() and source.stat().st_size:
                number += 1
                images.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, images / f"{number:04}.png")
                kept.append((label, f"screenshots/{number:04}.png"))
        result["shots"] = kept


def result_html(result):
    shots = "".join(
        f'<figure><a href="{link}"><img loading="lazy" src="{link}" alt="{esc(label)}"></a><figcaption>{esc(label)}</figcaption></figure>'
        for label, link in result["shots"])
    steps = "".join(
        f'<li class="{s["state"]}"><span class="state">{STATES.get(s["state"], s["state"])}</span>'
        f'<span class="what" style="padding-left:{s["depth"] * 18}px">{esc(s["text"])}</span><span class="time">{s["ms"] / 1000:.1f} s</span></li>'
        for s in result["steps"])
    started = f', started {esc(result["started"].replace("T", " "))}' if result["started"] else ""
    return (
        f'<section class="result" data-status="{result["status"]}" data-env="{esc(result["env"])}">'
        f'{badge(result["status"])} <b>{esc(result["env"])}</b> <span class="soft">{duration(result["seconds"])}{started}</span>'
        + (f'<div class="error">{esc(result["error"])}</div>' if result["error"] else "")
        + (f'<div class="shots">{shots}</div>' if shots else '<p class="soft">No screenshot was kept.</p>')
        + (f'<details{" open" if result["status"] == "failed" else ""}><summary>{len(result["steps"])} steps</summary><ol class="steps">{steps}</ol></details>' if steps else "")
        + "</section>")


def page(title, facts, results, environments, missing):
    total = counts(results)
    cases = {}
    for result in results:
        cases.setdefault(result["name"], []).append(result)
    order = sorted(cases.items(), key=lambda item: (SEVERITY.index(worst(item[1])), item[0]))
    # Of the cases that ran to an end; the others say nothing about the app.
    ran = total["passed"] + total["failed"]
    rate = f"{100 * total['passed'] // ran}%" if ran else "-"

    parts = [
        f"<h1>{esc(title)}</h1>",
        '<p class="soft">' + "<br>".join(facts) + "</p>",
        '<div class="totals">'
        f'<div><b>{len(cases)}</b>Cases</div><div><b>{len(results)}</b>Results</div>'
        f'<div><b class="passed">{total["passed"]}</b>Passed</div><div><b class="failed">{total["failed"]}</b>Failed</div>'
        + (f'<div><b class="stopped">{total["stopped"]}</b>Not finished</div>' if total["stopped"] else "")
        + (f'<div><b class="lost">{total["lost"]}</b>Not run</div>' if total["lost"] else "")
        + f'<div><b>{rate}</b>Pass rate</div><div><b>{duration(sum(r["seconds"] for r in results))}</b>Test time</div></div>',
    ]
    if missing:
        parts.append('<h2>Jobs without complete results</h2><p>These did not finish, so cases are missing from this report. Their logs on GitHub say why.</p>'
                     '<div class="scroll"><table><tr><th>Job</th><th>What is missing</th></tr>'
                     + "".join(f"<tr><td>{esc(job)}</td><td>{esc(why)}</td></tr>" for job, why in missing) + "</table></div>")

    rows = ""
    for name, info in environments:
        own = [r for r in results if r["env"] == name]
        count = counts(own)
        rows += (f"<tr><td>{esc(name)}</td><td>{esc(info['model'])}, {esc(info['screen'])}, {esc(info['density'])} dpi</td><td>{esc(info['tags'])}</td>"
                 f'<td class="n">{len(own)}</td><td class="n passed">{count["passed"]}</td><td class="n failed">{count["failed"]}</td>'
                 f'<td class="n stopped">{count["stopped"]}</td><td class="n lost">{count["lost"]}</td><td class="n">{duration(sum(r["seconds"] for r in own))}</td></tr>')
    parts.append('<h2>Devices</h2><div class="scroll"><table><tr><th>Ran on</th><th>Emulator</th><th>Tags</th><th class="n">Results</th><th class="n">Passed</th>'
                 f'<th class="n">Failed</th><th class="n">Not finished</th><th class="n">Not run</th><th class="n">Time</th></tr>{rows}</table></div>')

    features = sorted({feature_of(r) for r in results})
    parts.append('<h2>Cases</h2><div class="filters">'
                 f'<label>Result<select id="status">{options(STATUS.items(), "All results")}</select></label>'
                 f'<label>Ran on<select id="env">{options([(n, n) for n, _ in environments], "All devices")}</select></label>'
                 f'<label>Feature<select id="feature">{options([(f, f) for f in features], "All features")}</select></label>'
                 '<label>Name, tag or error<input id="text" type="search"></label></div><p class="soft" id="shown"></p>')
    for name, found in order:
        status, first = worst(found), found[0]
        number = sum(r["status"] == status for r in found)
        label = STATUS[status] + (f" on {number} of {len(found)}" if len(found) > 1 and status != "passed" else "")
        text = " ".join([name, *first["tags"], *(r["error"] for r in found)]).lower()
        source = f'<br>File: {esc(first["file"])}' if first["file"] else ""
        parts.append(
            f'<details class="case" data-feature="{esc(feature_of(first))}" data-text="{esc(text)}">'
            f'<summary>{badge(status, label)}<span class="name">{esc(name)}</span><span class="soft">{duration(sum(r["seconds"] for r in found))}</span></summary>'
            f'<div class="body"><p class="soft">Tags: {esc(", ".join(first["tags"]) or "none")}{source}</p>{"".join(result_html(r) for r in found)}</div></details>')
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)}</title><style>{STYLE}</style></head><body><main>{''.join(parts)}</main><script>{SCRIPT}</script></body></html>")


def summary(results, environments, missing):
    """The short version that GitHub shows on the run's page."""
    cell = lambda text: " ".join(str(text).split()).replace("|", "\\|").replace("<", "&lt;")
    total = counts(results)
    lines = [f"## {total['passed']} of {len(results)} results passed", "",
             "| Ran on | Passed | Failed | Not finished | Not run |", "| --- | ---: | ---: | ---: | ---: |"]
    for name, _ in environments:
        count = counts([r for r in results if r["env"] == name])
        lines.append(f"| {cell(name)} | {count['passed']} | {count['failed']} | {count['stopped']} | {count['lost']} |")
    if missing:
        lines += ["", "**Jobs without complete results**", ""] + [f"- {cell(job)}: {cell(why)}" for job, why in missing]
    bad = [r for r in results if r["status"] != "passed"]
    if bad:
        lines += ["", "| Case | Ran on | Error |", "| --- | --- | --- |"]
        lines += [f"| {cell(r['name'])} | {cell(r['env'])} | {cell(r['error'])[:200]} |" for r in bad[:100]]
        if len(bad) > 100:
            lines.append(f"\n{len(bad) - 100} more are in the report.")
    return "\n".join(lines) + "\n\nThe full report with screenshots is the artifact **e2e-html-report** below. Unzip it and open `index.html`.\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, help="folder of one run, or a folder with one folder per job")
    parser.add_argument("--out", type=Path, default=Path("build/report"), help="replaced if it is an earlier report (default: build/report)")
    parser.add_argument("--plan", type=Path, help="jobs from scripts/matrix.py")
    parser.add_argument("--title", default="VibePlay end-to-end tests")
    args = parser.parse_args()

    plan = {job["id"]: job for job in json.loads(args.plan.read_text(encoding="utf-8"))} if args.plan else {}
    single = (args.results / "run.json").is_file() or (args.results / "report.xml").is_file()
    folders = [args.results] if single else sorted(p for p in args.results.glob("*") if p.is_dir()) if args.results.is_dir() else []

    results, devices, versions, missing, seen = [], {}, {}, [], set()
    for folder in folders:
        job = folder.name.removeprefix("maestro-")
        seen.add(job)
        planned = plan.get(job, {})
        info = {"api": "0", "android": "?", "device": "Mobile", "orientation": "portrait", "model": "unknown", "size": "", "screen": "?",
                "density": "?", "tags": "", "app": "", "apk": "", **planned, **read_json(folder / "run.json", {})}
        cases = read_job(folder)
        if not cases:
            missing.append((job, "No case ran."))
            continue
        if not (folder / "report.xml").is_file():
            missing.append((job, f"It stopped after starting {len(cases)} cases."))
        lost = sum(case["status"] == "lost" for case in cases)
        if lost:
            missing.append((job, f"{lost} cases did not run, because the connection to the device was lost. See diagnostics in its results."))
        key = environment(info)
        versions[key[0]] = planned.get("android") or info["android"]
        known = devices.setdefault(key, info)
        if info["tags"] not in known["tags"].split(", "):
            known["tags"] += f", {info['tags']}"
        results += [{**case, "key": key} for case in cases]
    missing += [(job, "It left no results. The emulator may not have started.") for job in plan if job not in seen]

    for result in results:
        result["env"] = environment_name(result["key"], versions)
    results.sort(key=lambda r: (r["key"], r["name"]))
    environments = [(environment_name(key, versions), devices[key]) for key in sorted(devices)]

    if args.out.exists():
        # Never empties a folder that holds something else.
        if any(args.out.iterdir()) and not (args.out / "index.html").is_file():
            parser.error(f"{args.out} exists and is not an earlier report")
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)
    copy_shots(results, args.out)

    facts = [f"Made on {datetime.datetime.now(datetime.timezone.utc):%d %B %Y, %H:%M} UTC"]
    apps = sorted({f"{i['app']} ({i['apk']})" for i in devices.values() if i["app"]})
    if apps:
        facts.append("App version: " + esc(", ".join(apps)))
    env = os.environ
    if env.get("GITHUB_RUN_ID"):
        link = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
        facts.append(f'<a href="{esc(link)}">Run {esc(env.get("GITHUB_RUN_NUMBER", ""))} on GitHub</a>, '
                     f'branch {esc(env.get("GITHUB_HEAD_REF") or env.get("GITHUB_REF_NAME", ""))}, commit {esc(env.get("GITHUB_SHA", "")[:7])}')
    (args.out / "index.html").write_text(page(args.title, facts, results, environments, missing), encoding="utf-8")
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as file:
            file.write(summary(results, environments, missing))
    total = counts(results)
    print(f"{args.out / 'index.html'}: {total['passed']} passed, {total['failed']} failed, {total['stopped']} not finished, {total['lost']} not run, {len(missing)} jobs incomplete")


if __name__ == "__main__":
    main()

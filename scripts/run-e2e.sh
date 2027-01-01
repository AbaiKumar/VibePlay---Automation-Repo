#!/usr/bin/env bash
# CI version of run-e2e.ps1. Tests the QA debug APK in apk/.
# TAGS=smoke by default; TAGS=ui or functional runs one category, TAGS=regression the basic checks of both, TAGS=all everything.
# ORIENTATION=landscape turns the screen for the flows tagged basic; the others ignore it.
# SHARD=2/6 runs the second of six equal parts of the flows.
# DEVICE_TYPE=Mobile or Tablet is only written in the report.
set -euo pipefail
cd "$(dirname "$0")/.."
TAGS="${TAGS:-smoke}"
SHARD="${SHARD:-1/1}"
ORIENTATION="${ORIENTATION:-portrait}"
export MAESTRO_CLI_NO_ANALYTICS=1 MAESTRO_CLI_ANALYSIS_NOTIFICATION_DISABLED=true

# Progress lines carry the time since the script started.
clock() { printf '%02d:%02d' $(($1 / 60)) $(($1 % 60)); }
log() { echo "[$(clock $SECONDS)] $*"; }

shopt -s nullglob
apks=(apk/*.apk)
if [[ ${#apks[@]} -ne 1 ]]; then
  echo "Expected exactly one APK in apk/, found ${#apks[@]}." >&2
  exit 1
fi
log "Setup 1/4: waiting for the emulator"

adb wait-for-device
# Shared storage is mounted some time after the device says it has booted.
timeout 300 bash -c 'until adb shell ls -d /sdcard/Movies /sdcard/Download >/dev/null 2>&1; do sleep 3; done'

SDK=$(adb shell getprop ro.build.version.sdk | tr -d '\r')
if (( SDK < 30 )); then
  echo "VibePlay needs Android 11 (API 30) or newer; this device has API $SDK." >&2
  exit 1
fi

log "Setup 2/4: copying the test media (API $SDK)"
push() { adb shell rm -rf "$2"; adb push ".maestro/media/$1" "$2"; }
push video       /sdcard/Movies/QA_Videos
push clips       /sdcard/Movies/QA_Clips
push edits       /sdcard/Movies/QA_Edits
push audio       /sdcard/Music/QA_Music
push edits_audio /sdcard/Music/QA_Edits
push audio_formats /sdcard/Music/QA_Audio_Formats
push podcast     /sdcard/Podcasts/QA_Podcasts
push subs        /sdcard/Download/QA_Subs
# Only for the flows that play them. They are the newest files, so that each has a next video and
# the player shows "Up next" at its end.
case ",$TAGS," in
  *,all,* | *,basic,* | *,formats,* | *,functional,* | *,regression,* | *,positive,* | *,negative,*)
    touch .maestro/media/formats/*
    push formats /sdcard/Movies/QA_Formats ;;
  *) adb shell rm -rf /sdcard/Movies/QA_Formats ;;
esac
log "Setup 3/4: adding the media to the library"
adb shell content call --uri content://media --method scan_volume --arg external_primary

# Android's own tips otherwise cover the app.
adb shell settings put secure immersive_mode_confirmations confirmed
adb shell settings put secure stylus_handwriting_enabled 0
log "Setup 4/4: installing ${apks[0]}"
adb install -r "${apks[0]}"

# The address other apps use for a file, which has a different number on every device.
media_uri() {
  local id
  for _ in {1..30}; do
    id=$(adb shell content query --uri "content://media/external/$1/media" --projection _id:_display_name |
      tr -d '\r' | sed -n "s/.*_id=\([0-9]*\), _display_name=$2\$/\1/p")
    if [[ -n "$id" ]]; then echo "content://media/external/$1/media/$id"; return; fi
    sleep 2
  done
  echo "$2 is not in the media library" >&2
  return 1
}
VIDEO_URI=$(media_uri video QA_Golf_Clip.mp4)
AUDIO_URI=$(media_uri audio qa_song_two.mp3)

EXCLUDE=suspected-bug

# What ran where, for scripts/make_report.py.
mkdir -p build/e2e
prop() { adb shell getprop "$1" | tr -d '\r'; }
printf '{"api":"%s","android":"%s","device":"%s","model":"%s","screen":"%s","density":"%s","app":"%s","apk":"%s","tags":"%s","orientation":"%s","shard":"%s"}\n' \
  "$SDK" "$(prop ro.build.version.release)" "${DEVICE_TYPE:-Mobile}" "$(prop ro.product.model)" \
  "$(adb shell wm size | tr -d '\r' | sed -n 's/^Physical size: //p')" "$(adb shell wm density | tr -d '\r' | sed -n 's/^Physical density: //p')" \
  "$(adb shell dumpsys package com.vibelabs.vibeplay | tr -d '\r' | sed -n 's/^ *versionName=//p' | head -n 1)" \
  "$(basename "${apks[0]}")" "$TAGS" "$ORIENTATION" "$SHARD" > build/e2e/run.json

# The flows run from a copy in which each one ends with a screenshot, also when it fails.
SUITE=build/suite
rm -rf "$SUITE"
mkdir -p "$SUITE"
cp -r .maestro/config.yaml .maestro/flows .maestro/subflows .maestro/js "$SUITE"
find "$SUITE/flows" -name '*.yaml' | while IFS= read -r flow; do
  awk '
    { sub(/\r$/, "") }
    !body && /^onFlowComplete:/ { print; print "  - takeScreenshot:\n      path: final-screen\n      optional: true"; hook = 1; next }
    !body && /^---/ { if (!hook) { print "onFlowComplete:"; print "  - takeScreenshot:\n      path: final-screen\n      optional: true" } body = 1 }
    { print }' "$flow" > "$SUITE/flow.tmp"
  mv "$SUITE/flow.tmp" "$flow"
done

# Every n-th flow, so that each part gets some of every feature.
mapfile -t flows < <(cd .maestro && find flows -name '*.yaml' | LC_ALL=C sort |
  awk -v part="${SHARD%/*}" -v parts="${SHARD#*/}" 'NR % parts == part % parts')
CONFIG="$SUITE/config.yaml"
if [[ "$SHARD" != 1/1 ]]; then
  CONFIG=build/shard.yaml
  { echo "flows:"; printf '  - "%s"\n' "${flows[@]}"; } > "$CONFIG"
fi

# How many of them the tags leave, for the progress below.
total=$(cd .maestro && awk -v want="$TAGS" -v skip="$EXCLUDE" '
  function has(list,  n, i, t) { n = split(list, t, /, */); for (i = 1; i <= n; i++) if (t[i] in tags) return 1; return 0 }
  FNR == 1 { split("", tags); header = 1 }
  { sub(/\r$/, "") }
  header && /^ *- / { tag = $0; sub(/^ *- */, "", tag); tags[tag] = 1 }
  header && /^---/ { header = 0; if (!has(skip) && (want == "all" || has(want))) count++ }
  END { print count + 0 }' "${flows[@]}")

args=(--test-output-dir build/e2e --exclude-tags "$EXCLUDE"
  -e "ORIENTATION=$ORIENTATION" -e "ANDROID_SDK=$SDK" -e "EXTERNAL_VIDEO_URI=$VIDEO_URI" -e "EXTERNAL_AUDIO_URI=$AUDIO_URI")
if [[ "$TAGS" != all ]]; then args+=(--include-tags "$TAGS"); fi

# Adds the count, the time and an estimate to the line Maestro prints after each flow.
progress() {
  local line start=$SECONDS finished=0 failed=0 spent left
  while IFS= read -r line; do
    if [[ "$line" =~ ^\[(Passed|Failed)\] ]]; then
      finished=$((finished + 1))
      if [[ "${BASH_REMATCH[1]}" == Failed ]]; then failed=$((failed + 1)); fi
      spent=$((SECONDS - start))
      left=$((total > finished ? spent * (total - finished) / finished : 0))
      log "$finished/$total ($((total > 0 ? finished * 100 / total : 100))%) $line | failed: $failed | about $(clock $left) left"
    else
      echo "$line"
    fi
  done
  log "Finished $finished of $total flows in $(clock $((SECONDS - start))), $failed failed"
}

# Android's warnings, and every 15 seconds its uptime and the free memory on both sides. When the
# connection breaks, an uptime that starts again means that Android restarted.
watch_device() {
  while true; do
    echo "== $(date -u +%T) connected"
    adb wait-for-device logcat -b main,system,crash -v threadtime '*:W' || true
    echo "== $(date -u +%T) connection lost"
    sleep 1
  done
}
watch_health() {
  while true; do
    echo "== $(date -u +%T) uptime: $(timeout 10 adb shell cat /proc/uptime 2>&1 | head -n 1 | tr -d '\r')"
    echo "   device: $(timeout 10 adb shell grep MemAvailable /proc/meminfo 2>&1 | head -n 1 | tr -d '\r')"
    echo "   host: $(grep MemAvailable /proc/meminfo), load $(cut -d ' ' -f 1-3 /proc/loadavg), emulator running: $(pgrep -c qemu-system || true)"
    sleep 15
  done
}
mkdir -p build/e2e/diagnostics
watch_device > build/e2e/diagnostics/device.log 2>&1 < /dev/null &
watchers=($!)
watch_health > build/e2e/diagnostics/health.log 2>&1 < /dev/null &
watchers+=($!)
trap 'kill "${watchers[@]}" 2>/dev/null || true' EXIT

device_ready() {
  local _
  for _ in $(seq "$1"); do
    if [[ "$(timeout 10 adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == 1 ]] &&
      timeout 10 adb shell ls -d /sdcard/Movies >/dev/null 2>&1; then return 0; fi
    sleep 3
  done
  return 1
}
recover() {
  log "The connection to the device was lost. Waiting for it to come back"
  if ! device_ready 30; then
    log "Still gone. Starting adb again"
    adb kill-server || true
    adb start-server || true
    device_ready 30 || return 1
  fi
  log "The device is back, up for $(timeout 10 adb shell cat /proc/uptime | cut -d ' ' -f 1 || true) seconds"
}

# run_flows CONFIG REPORT. pipefail keeps Maestro's exit code.
run_flows() {
  maestro test --config "$1" --format junit --output "$2" "${args[@]}" "$SUITE" 2>&1 |
    sed -u 's/\x1b\[[0-9;]*m//g' | progress
}

log "Running $total flows (API $SDK, tags: $TAGS, $ORIENTATION, part $SHARD)"
code=0
run_flows "$CONFIG" build/e2e/report.xml || code=$?

# Flows that failed only because the device was gone are run again. Android 11's adbd restarts about 12
# minutes after the emulator starts, and Maestro does not connect again by itself:
# https://github.com/mobile-dev-inc/Maestro/issues/3720. A long job may meet this more than once.
for round in {2..8}; do
  if (( code == 0 )) || [[ ! -s build/e2e/report.xml ]]; then break; fi
  mapfile -t lost < <(python3 scripts/junit.py lost build/e2e)
  if (( ${#lost[@]} == 0 )); then break; fi
  if ! recover; then
    log "The device did not come back. ${#lost[@]} flows did not run"
    break
  fi
  # The first is the one that was running. It may be the cause, so it waits until the others are done.
  if (( ${#lost[@]} > 1 )); then lost=("${lost[@]:1}"); fi
  { echo "flows:"; printf '  - "%s"\n' "${lost[@]}"; } > build/retry.yaml
  total=${#lost[@]}
  log "Round $round: running $total lost flows again"
  # Another round may still be needed for the flow that waits, also when this one passes.
  run_flows build/retry.yaml "build/e2e/report-$round.xml" || true
done

if [[ ! -s build/e2e/report.xml ]]; then
  log "Maestro left no report"
  exit $(( code ? code : 1 ))
fi
failed=$(python3 scripts/junit.py failed build/e2e)
log "Result: $failed cases failed or did not run"
if (( failed > 0 )); then exit 1; fi

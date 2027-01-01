#!/usr/bin/env bash
# Runs on GitHub after the emulator is created and before it starts. Gives it the screen that was chosen:
# SCREEN=1600x2560 (width x height, upright) and DENSITY=320. The last value in config.ini counts.
# The width is always the short side, also on tablets, which are landscape by nature: Maestro's PORTRAIT
# means "the natural way", so portrait and landscape would otherwise be swapped there.
set -euo pipefail
printf 'hw.lcd.width=%s\nhw.lcd.height=%s\nhw.lcd.density=%s\nhw.initialOrientation=portrait\n' \
  "${SCREEN%x*}" "${SCREEN#*x}" "$DENSITY" >> "${ANDROID_AVD_HOME:-$HOME/.android/avd}/test.avd/config.ini"

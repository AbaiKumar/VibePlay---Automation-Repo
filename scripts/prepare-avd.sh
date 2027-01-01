#!/usr/bin/env bash
# Runs on GitHub after the emulator is created and before it starts.
# 10-inch tablets are landscape by nature, and Maestro's PORTRAIT means "the natural way". Without this,
# portrait and landscape would be swapped on a tablet. The last value in config.ini counts.
set -euo pipefail
if [[ "${DEVICE_TYPE:-Mobile}" == Tablet ]]; then
  printf 'hw.lcd.width=1600\nhw.lcd.height=2560\nhw.initialOrientation=portrait\n' \
    >> "${ANDROID_AVD_HOME:-$HOME/.android/avd}/test.avd/config.ini"
fi

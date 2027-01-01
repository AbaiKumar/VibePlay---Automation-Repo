<#
.SYNOPSIS
    Runs the Maestro end-to-end tests in .maestro on an emulator or a connected phone.
.DESCRIPTION
    Copies the test media to the device, installs the QA debug APK and runs the flows. See .maestro/README.md.
    The flows clear VibePlay's app data (history, playlists, settings) on the chosen device.
.EXAMPLE
    .\scripts\run-e2e.ps1 -StartEmulator
.EXAMPLE
    .\scripts\run-e2e.ps1 -Tags smoke
.EXAMPLE
    .\scripts\run-e2e.ps1 -Tags regression
.EXAMPLE
    .\scripts\run-e2e.ps1 -Flow player\resume_position
.EXAMPLE
    .\scripts\run-e2e.ps1 -Tags smoke -FontScale 1.3
#>
[CmdletBinding()]
param(
    # Only flows with one of these tags, e.g. ui, functional, regression, negative, smoke or player,audio.
    [string]$Tags,
    # One or more flows or folders, without .yaml: player in both categories, or functional\player in one.
    [string[]]$Flow,
    # adb serial; needed only when several devices are connected.
    [string]$Device,
    # Opens the emulator window when no device is connected.
    [switch]$StartEmulator,
    [string]$Avd = 'VibePlay_QA_API36',
    # Builds the APK first.
    [switch]$Build,
    # Leaves the app and the test media on the device as they are.
    [switch]$SkipSetup,
    # Stops after preparing the device.
    [switch]$SetupOnly,
    # Also runs the flows that are expected to fail until the bugs they describe are fixed.
    [switch]$IncludeSuspectedBugs,
    # Android's text size during the run, e.g. 1.3. It is put back afterwards.
    [ValidateRange(0.85, 2.0)]
    [double]$FontScale
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$suite = Join-Path $root '.maestro'
$appId = 'com.vibelabs.vibeplay'

if (-not $env:JAVA_HOME) { $env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr' }
if (-not (Test-Path "$env:JAVA_HOME\bin\java.exe")) { throw "No JDK at $env:JAVA_HOME. Set JAVA_HOME." }

if (-not $env:ANDROID_HOME) {
    $line = Get-Content (Join-Path $root 'local.properties') | Where-Object { $_ -match '^sdk\.dir=' } | Select-Object -First 1
    $env:ANDROID_HOME = ($line -replace '^sdk\.dir=', '') -replace '\\\\', '\' -replace '\\:', ':'
}
$adb = Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe'
if (-not (Test-Path $adb)) { throw "adb was not found at $adb" }
$env:Path = "$env:JAVA_HOME\bin;$(Split-Path $adb);$env:Path"

$maestro = Join-Path $env:USERPROFILE '.maestro\bin\maestro.bat'
if (-not (Test-Path $maestro)) { throw 'Maestro is not installed. See .maestro\README.md.' }
$env:MAESTRO_CLI_NO_ANALYTICS = '1'
$env:MAESTRO_CLI_ANALYSIS_NOTIFICATION_DISABLED = 'true'

function Get-ReadyDevice {
    @(& $adb devices | Where-Object { $_ -match '^(\S+)\s+device$' } | ForEach-Object { ($_ -split '\s+')[0] })
}

function Invoke-Adb {
    & $adb -s $Device @args
    if ($LASTEXITCODE -ne 0) { throw "adb $args failed" }
}

if ($Build) {
    & (Join-Path $PSScriptRoot 'build-variants.ps1')
    if ($LASTEXITCODE -ne 0) { throw 'The build failed.' }
}

if (@(Get-ReadyDevice).Count -eq 0 -and $StartEmulator) {
    Write-Host "Starting $Avd..."
    Start-Process (Join-Path $env:ANDROID_HOME 'emulator\emulator.exe') "-avd $Avd -no-boot-anim"
    $deadline = (Get-Date).AddMinutes(6)
    while (@(Get-ReadyDevice).Count -eq 0) {
        if ((Get-Date) -gt $deadline) { throw 'The emulator did not start.' }
        Start-Sleep 3
    }
}
$ready = @(Get-ReadyDevice)
if (-not $Device) {
    if ($ready.Count -ne 1) { throw "Found $($ready.Count) devices. Connect one, use -StartEmulator, or pass -Device." }
    $Device = $ready[0]
}

$sdk = [int](& $adb -s $Device shell getprop ro.build.version.sdk)
if ($sdk -lt 30) { throw "VibePlay needs Android 11 (API 30) or newer; $Device has API $sdk." }

if (-not $SkipSetup) {
    # Shared storage is mounted some time after the device says it has booted.
    $deadline = (Get-Date).AddMinutes(5)
    while ((& $adb -s $Device shell 'getprop sys.boot_completed; ls -d /sdcard/Movies /sdcard/Download 2>/dev/null' | Measure-Object -Line).Lines -lt 3) {
        if ((Get-Date) -gt $deadline) { throw 'The device did not finish booting.' }
        Start-Sleep 3
    }

    $apk = Get-ChildItem (Join-Path $root 'app\build\outputs\apk\qa\debug\*.apk') -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime | Select-Object -Last 1
    if (-not $apk) { throw 'No QA debug APK. Run again with -Build.' }

    # Only these folders, which the suite owns, are emptied.
    $folders = [ordered]@{
        video   = '/sdcard/Movies/QA_Videos'
        clips   = '/sdcard/Movies/QA_Clips'
        edits   = '/sdcard/Movies/QA_Edits'
        audio   = '/sdcard/Music/QA_Music'
        edits_audio = '/sdcard/Music/QA_Edits'
        audio_formats = '/sdcard/Music/QA_Audio_Formats'
        podcast = '/sdcard/Podcasts/QA_Podcasts'
        subs    = '/sdcard/Download/QA_Subs'
        formats = '/sdcard/Movies/QA_Formats'
    }
    Invoke-Adb shell "rm -rf $($folders.Values -join ' ')"
    # The newest files, so that each has a next video and the player shows "Up next" at its end.
    Get-ChildItem (Join-Path $suite 'media\formats') -File | ForEach-Object { $_.LastWriteTime = Get-Date }
    foreach ($entry in $folders.GetEnumerator()) {
        Invoke-Adb push (Join-Path $suite "media\$($entry.Key)") $entry.Value | Select-Object -Last 1
    }
    Invoke-Adb shell 'content call --uri content://media --method scan_volume --arg external_primary' | Out-Null
    # Otherwise Android's one-time full screen tip covers the player.
    Invoke-Adb shell settings put secure immersive_mode_confirmations confirmed
    # A tablet emulator otherwise opens its handwriting tutorial over the first text field.
    Invoke-Adb shell settings put secure stylus_handwriting_enabled 0
    Invoke-Adb install -r $apk.FullName
}
if ($SetupOnly) { return }

# The address other apps use for a file, which has a different number on every device.
function Get-MediaUri([string]$Kind, [string]$FileName) {
    $deadline = (Get-Date).AddMinutes(1)
    do {
        $row = & $adb -s $Device shell "content query --uri content://media/external/$Kind/media --projection _id:_display_name" |
            Where-Object { $_ -match "_id=(\d+), _display_name=$([regex]::Escape($FileName))\s*$" } | Select-Object -First 1
        if ($row -match '_id=(\d+)') { return "content://media/external/$Kind/media/$($Matches[1])" }
        Start-Sleep 2
    } while ((Get-Date) -lt $deadline)
    throw "$FileName is not in the device's media library. Run again without -SkipSetup."
}

# A folder is passed as its files: config.yaml only fits the whole suite.
$targets = @(if ($Flow) {
    $Flow | ForEach-Object {
        # With the category (functional\player) or without it (player), which takes it from both.
        $found = @("flows\$_", "flows\*\$_" | ForEach-Object {
            $path = Join-Path $suite $_
            if (Test-Path "$path.yaml") { (Get-Item "$path.yaml").FullName }
            if (Test-Path $path) { (Get-ChildItem $path -Recurse -Filter *.yaml).FullName }
        })
        if (-not $found) { throw "No flow or folder $_ in $suite\flows" }
        $found
    }
} else {
    $suite
})
$output = Join-Path $root "build\e2e\$(Get-Date -Format 'yyyyMMdd-HHmmss')"
New-Item -ItemType Directory -Force $output | Out-Null
$arguments = @('--device', $Device, 'test', '--config', (Join-Path $suite 'config.yaml'),
    '--format', 'junit', '--output', (Join-Path $output 'report.xml'), '--test-output-dir', $output)
if ($Tags) { $arguments += @('--include-tags', $Tags) }
if (-not $IncludeSuspectedBugs -and -not $Flow) { $arguments += @('--exclude-tags', 'suspected-bug') }
$arguments += @('-e', "ANDROID_SDK=$sdk")
$arguments += @('-e', "EXTERNAL_VIDEO_URI=$(Get-MediaUri video 'QA_Golf_Clip.mp4')",
    '-e', "EXTERNAL_AUDIO_URI=$(Get-MediaUri audio 'qa_song_two.mp3')")

$oldFontScale = $null
try {
    if ($FontScale) {
        $oldFontScale = "$(& $adb -s $Device shell settings get system font_scale)".Trim()
        $value = $FontScale.ToString([cultureinfo]::InvariantCulture)
        Invoke-Adb shell settings put system font_scale $value
    }
    & $maestro @arguments @targets
    $result = $LASTEXITCODE
} finally {
    if ($oldFontScale) {
        if ($oldFontScale -eq 'null') { $oldFontScale = '1.0' }
        & $adb -s $Device shell settings put system font_scale $oldFontScale
    }
}
Write-Host "Report: $output (app: $appId)"
exit $result

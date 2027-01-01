# End-to-end tests

[Maestro](https://docs.maestro.dev) flows that use VibePlay the way a person does, on an emulator or a phone. They need no change to the app: they find things by their English text and content descriptions.

> **Not run yet.** The flows were written from the source code. Expect to adjust some selectors and waits on the first run.

## Run

From the project folder, in PowerShell:

```powershell
.\scripts\run-e2e.ps1 -StartEmulator -Build     # everything, in a visible emulator
.\scripts\run-e2e.ps1 -Tags smoke               # the short set
.\scripts\run-e2e.ps1 -Tags ui                  # one category: ui or functional
.\scripts\run-e2e.ps1 -Tags regression          # the basic positive and negative flows of every feature
.\scripts\run-e2e.ps1 -Tags negative            # only the negative ones
.\scripts\run-e2e.ps1 -Flow player              # one feature, in both categories
.\scripts\run-e2e.ps1 -Flow functional\player   # one feature, in one category
.\scripts\run-e2e.ps1 -Flow player\ab_repeat -SkipSetup
.\scripts\run-e2e.ps1 -Tags smoke -FontScale 1.3
.\scripts\run-e2e.ps1 -IncludeSuspectedBugs
```

The script installs the QA debug APK, copies the test media and runs the flows. The JUnit report and screenshots of failures go to `build/e2e/<time>`.

It **clears VibePlay's data** on the device and empties its own `QA_*` media folders. Nothing else is deleted. The flows tagged `destructive` rename or delete files made for that, so run them without `-SkipSetup`.

## Run on GitHub

In **Actions > E2E tests > Run workflow**, choose:

- **Password of the APK:** the one it was protected with, see below
- **Tests to run:** UI, Functional or Regression. Pull requests run the flows tagged `basic`
- **Android versions:** tick one or more, from Android 11 (API 30) to Android 17 (API 37)
- **Device:** Mobile, Tablet, or both
- **Screen size:** one of these, or all of them. Pull requests use the small phone

| Size | Mobile | Tablet |
| --- | --- | --- |
| Small | 720x1280 (360 dp wide) | 1200x1920 (600 dp, about 7 inches) |
| Medium | 1080x2400 (411 dp) | 1600x2560 (800 dp, about 10 inches) |
| Large | 1440x3120 (480 dp) | 1848x2960 (1056 dp, about 14 inches) |

Each ticked Android version starts its own jobs. "All sizes" starts 3 times as many and "Mobile and tablet" twice as many. Begin with one of each.

The last job makes one HTML report from all the others. Download the artifact `e2e-html-report` from the run's page, unzip it and open `index.html`. It lists every case with its result, error, steps, duration, tags, device and screenshots, and can be filtered. Every case has a screenshot of its last screen, and a failed one also of the step that failed. A short summary is on the run's page itself.

When the connection to the emulator breaks, the script waits for it and runs the lost cases again. A case that still could not run is shown as "Not run", not as failed. To find the cause, download the artifact `maestro-...` of that job: `diagnostics/health.log` has the emulator's uptime and free memory every 15 seconds, and `diagnostics/device.log` Android's warnings. An uptime that starts again means that Android restarted.

To add an Android version or a screen size, change both `scripts/matrix.py` and the list in `.github/workflows/e2e.yml`.

The same report for a local run, with the screenshots Maestro took:

```powershell
python scripts\make_report.py build\e2e\<time> --out build\report
```

## The APK's password

The repository holds the APK only as `apk/app.zip`, encrypted with a password. After putting a new APK in `apk/` (one file, in place of the old one):

```powershell
pip install pyzipper==0.4.0
python scripts\protect_apk.py encrypt "the password"
```

Commit `apk/app.zip`. Git ignores the APK itself. Use a long random password of 16 characters or more: anyone who can download the zip file can try passwords on it. Leave the password out of the command to be asked for it, which keeps it out of the shell's history. `decrypt` in place of `encrypt` gives the APK back.

GitHub asks for the password in **Run workflow** and hides it in the logs, but shows it while you type. Pull requests have no such form: they take it from the repository secret `APK_PASSWORD` (**Settings > Secrets and variables > Actions**), and fail without it. Pull requests from forks cannot read the secret.

## Needed once

- Maestro 2.14 in `%USERPROFILE%\.maestro` ([install](https://docs.maestro.dev/getting-started/installing-maestro))
- A JDK, or Android Studio in its usual folder
- Android 11 (API 30) or newer, the oldest version the app supports
- The device in English. The emulator `VibePlay_QA_API36` is a Pixel 7 with API 36 and Google Play; use `-Avd` for another one
- On a phone: USB debugging on, and the screen unlocked

## Two categories, and regression

Every flow is in exactly one category, as a folder and as a tag.

| Category | Question | Content |
| --- | --- | --- |
| `ui` | Do screens, layout and navigation behave? | Rotation, landscape, empty screens, lists, panels, languages |
| `functional` | Does each feature do its job? | The basic and the detailed flows, with edge cases |

`regression` is a tag, not a category: it marks the flows of both that check the basics after a change. Each of 14 features has 1 flow named `positive_...` (normal use works) and 3 named `negative_...` (wrong input, refusal, cancelling or missing data is handled). They also have the tag `positive` or `negative`. Give a new feature the same four.

`external` and `formats` have no screens of their own, so they have no `ui` flows. `layout` covers several features and is only in `ui`.

## What is where

| Path | Content |
| --- | --- |
| `flows/<category>/<feature>/` | One test per file. Each starts from cleared data, so any of them runs alone |
| `subflows/` | Shared steps, such as opening a video or pausing the player |
| `media/` | Test files: long, short, silent HD, portrait, several audio tracks, damaged, names in other scripts |
| `config.yaml` | Which flows belong to a full run |

Tags: `basic` (the main features, in portrait and landscape on GitHub), `formats` (one short video per format, also part of `basic`), `smoke`, `ui`, `functional`, `regression`, `positive`, `negative`, the feature's name, `orientation`, `background`, `gestures`, `network`, `system-ui` (uses Android's own dialogs, whose wording differs between versions and brands), `destructive` and `suspected-bug`.

## Covered

| Feature | Checks |
| --- | --- |
| Onboarding | All pages, back, Skip, interrupted, allowed, denied, Not now, usage choice |
| Home | Navigation, sort order, grid and list, continue watching, background, access removed later |
| Search | Partial and lower-case text, filters, no match, symbols, other scripts, recent searches and their limit of six, audio |
| Browse | Video and audio folders, opening a folder, no trace in search history |
| Player | Seek, resume, stopped while playing, finished, next and previous, lock, speed, picture size, mute, rotation, gestures, A-B repeat, loop, timer, equalizer, audio tracks, background, pop-out, damaged file, quick taps |
| Subtitles | Built-in, none, import of SRT, VTT, ASS, SSA, TTML, DFXP, SMI and SUB, wrong file, file without captions, cancelled import |
| Moments | Save, duplicate, one-second steps, search, play, remove, clear all |
| History | Video and audio, finished, remove, clear, paused |
| Playlists | Create, name rules, empty, long name, add, remove, search, delete |
| Files | Properties, rename, delete, refused delete, share |
| Audio | Player, queue, repeat, speed, timer, albums, filters, favorites, playlists, history, properties, delete, damaged file, background, video takes over, access missing |
| Settings | Eight languages, theme, player size, clearing, usage sharing, problem report, about, reset, offline |
| Open with | Video, audio, missing file |
| Formats | MP4, M4V, MOV, TS, MKV, WEBM, AVI and 3GP, with H.264, H.265, VP8, VP9, MPEG-4, H.263 and AV1, and the message for a picture that cannot be decoded. Music: M4A, OGG, WAV and OPUS, besides the MP3 and FLAC files of the Audio flows |
| Layout | Landscape, rotation with open dialogs |

## Not covered: check by hand

- Whether sound, picture, subtitles, night mode and mirror look and sound right. The flows only see text and state
- The forced update screen, which depends on Remote Config
- The sleep timer running out (15 minutes at least)
- "Allow limited access" with selected photos and videos
- Sending a problem report. The flows never send one on purpose, as it reaches the QA backend
- Phone calls, headphones and Bluetooth, lock screen and notification controls
- SD cards, foldables, TalkBack, very large libraries, and 4K or HDR on real hardware

## Suspected bugs

Found by reading the code and not confirmed. Their flows describe the expected behavior, so they fail in a normal run while the bugs exist.

- `functional/search/folder_opens_itself`: a folder in the search results opens the Browse tab instead of that folder
- `functional/settings/reset_while_music_plays`: Reset settings clears the video history but keeps the listening history

## Maestro in Claude Code

`.mcp.json` starts `maestro mcp`, so Claude Code can look at the screen and try out steps. It holds the JDK and SDK paths of one computer: change `JAVA_HOME` and `ANDROID_HOME` if yours differ.

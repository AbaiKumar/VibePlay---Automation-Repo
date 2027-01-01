# VibePlay automation: bugs and improvements

1 January 2027

**No test has run yet.** GitHub shows no runs of the E2E workflow. Everything below comes from reading the flows, scripts, workflow and APK, so this report contains no pass or fail results for the app.

## Do these first

1. Decide whether the debug APK may stay in a public repository (S1).
2. Run the workflow with the tag `smoke`, then `all`, and update this report with the results.

## Possible app bugs

The README lists both as found by reading the app's code. Neither is confirmed.

| ID | Suspected bug | Expected | Test that will confirm it |
| --- | --- | --- | --- |
| A1 | A folder in the search results opens the Browse tab | That folder opens | `functional/search/folder_opens_itself` |
| A2 | Reset settings keeps the listening history | Video and listening history are both cleared | `functional/settings/reset_while_music_plays` |

## Security

| ID | Priority | Finding | Action |
| --- | --- | --- | --- |
| S1 | High | The repository is public and contains the QA **debug** APK. Anyone can download and inspect it. | If that is not intended, make the repository private or keep the APK elsewhere. Deleting the file is not enough, as it stays in Git history. |
| S2 | Medium | The APK contains one Google API key. Apps that use Firebase normally ship one, so this is not a leak by itself. | In Google Cloud, check that the key only works for this app and the APIs it needs. |
| S3 | Low | The workflow runs Maestro's install script from its `main` branch, and uses actions by version tag. Either can change without notice. | Pin both to a commit. |

## Bugs in the tests and scripts

| ID | Priority | Problem | Effect | Fix |
| --- | --- | --- | --- | --- |
| T1 | High | `functional/files/negative_android_refuses_delete` expected a question that Android 7 does not ask. | On Android 7 it would have deleted `QA_Golf_Clip`. | **Fixed:** the oldest supported version is now Android 11, which always asks |
| T2 | High | `run-e2e.ps1` looks for the APK in `app\build\outputs`, which is not in this repository. | Local runs stop with "No QA debug APK" | Use `apk\`, as `run-e2e.sh` does |
| T3 | Medium | `-Build` calls `build-variants.ps1`, which is missing. The README's first command uses `-Build`. | That command fails | Remove `-Build` from the script and README |
| T4 | Medium | The README says the tests for A1 and A2 are left out of normal runs. No flow has the `suspected-bug` tag. (The README is corrected.) | If the bugs are real, full runs fail | Tag both until fixed, or correct the README |
| T6 | Low | The README mentions `.mcp.json`, which is missing. The script points to `.maestro\README.md`, but the README is in the main folder. | Setup instructions cannot be followed | Correct the references |

## Gaps in coverage

| ID | Priority | Gap | Suggested action |
| --- | --- | --- | --- |
| C1 | High | Rename and delete, which need Android's approval, are not in the `smoke` set that pull requests run. | Tag `functional/files/rename` and `functional/files/delete` as `smoke` |
| C2 | High | Android 13 has separate video and audio permissions, but no test allows one and refuses the other. | Add both combinations |
| C3 | Medium | No test changes the app's language from Android 13's own settings, only inside the app. | Add one for Android 13 |
| C4 | Medium | Only Android 11 is tested. Android 13 split the video and audio permissions, and Android 14 added access to selected photos and videos only. | Add Android 13 and a current version to the matrix |
| C6 | Low | `smoke` has 17 of the 178 flows, and none for subtitles or layout. | Add one of each |

The README also lists checks that must be done by hand, such as sound and picture quality, Bluetooth and TalkBack.

## Watch in the first runs

These may fail because of the test, not the app.

- **File picker:** the subtitle import tests use the IDs of Google's picker, which may differ between Android versions.
- **Airplane mode:** `settings/offline_use` and `settings/report_offline` depend on it. If it does not switch on, `report_offline` could send a real report to the QA backend.
- **Screen positions:** some player tests and one search test tap at a percentage of the screen, which may miss on the small test screen.
- **Time limits:** 45 minutes for smoke and 90 for a full run are estimates.

## Other improvements

- Show failed tests on the pull request. Today the report must be downloaded.
- Add a `.gitignore` for `build/`, where local runs save reports.
- Record the APK's version. The file name no longer shows that it was 1.0.0.

# Release guide

Version: **1.1.0**. Keep these files in sync when the version changes:
`files/paths.py` (`VERSION`), `packaging/version_info.txt`,
`installer/Custom Discord RPCs.iss`, `files/extension/manifest.json`,
`CHANGELOG.md`.

## What the release contains

| Artifact | Path | Notes |
|---|---|---|
| Installer | `dist\Custom-Discord-RPCs-Setup-1.1.0.exe` | The only file end users need. |
| App folder | `dist\Custom Discord RPCs\` | `Custom Discord RPCs.exe` + `_internal\` (icon, manifest, version resource). Produced by PyInstaller. |
| Dev test ZIP | `dist\Custom-Discord-RPCs-v1.1.0-test.zip` | Optional. Source checkout for testers with Python 3.13. |

## Build prerequisites (developers only)

- Windows 10 or 11 x64.
- 64-bit Python 3.13 with Tkinter. Run `Setup.bat` once: it creates `.venv`
  and installs the bundled `pypresence==4.6.2` and `Pillow==13.0.0` wheels
  offline.
- PyInstaller: `.venv\Scripts\python.exe -m pip install pyinstaller`
- Inno Setup: download from https://jrsoftware.org/isdl.php (the build below
  was compiled with Inno Setup 7.1.1; 6.3 or newer should also work because
  the script uses only long-supported directives and `UninstallSilent`).

## Build steps

Run from the repository root in PowerShell or Git Bash:

1. Run the test suite:

   ```
   .venv\Scripts\python.exe -m unittest discover -s tests -t tests
   ```

2. Build the exe folder:

   ```
   .venv\Scripts\python.exe -m PyInstaller --noconfirm --clean "Custom Discord RPCs.spec"
   ```

   Result: `dist\Custom Discord RPCs\Custom Discord RPCs.exe` and
   `dist\Custom Discord RPCs\_internal\`.

3. Compile the installer (adjust the ISCC path if Inno Setup is elsewhere):

   ```
   "C:\Program Files (x86)\Inno Setup 7\ISCC.exe" "installer\Custom Discord RPCs.iss"
   ```

   Result: `dist\Custom-Discord-RPCs-Setup-1.1.0.exe`.

4. Optional dev ZIP:

   ```
   .venv\Scripts\python.exe files\scripts\build_test_zip.py
   ```

5. Record the hashes for the release page:

   ```
   powershell -NoProfile -Command "Get-FileHash 'dist\Custom-Discord-RPCs-Setup-1.1.0.exe','dist\Custom Discord RPCs\Custom Discord RPCs.exe' -Algorithm SHA256 | Format-List"
   ```

## What was verified automatically (build machine, 2026-12-26)

- Full unittest suite: 217 tests pass, including the new 1.1.0 cases:
  - tray status aggregation for all 8 combinations of Discord, bridge, and
    extension, the tooltip text, the 3-minute heartbeat timeout, edge-triggered
    icon switches (no repeats), the `/ping` heartbeat store, the green icon
    build from the existing icon, and a `RuntimeService` integration test with
    a real bridge and a short heartbeat timeout;
  - update checker: semver edge cases (prereleases, build metadata, invalid
    versions, leading zeros), strictly-newer detection, the 24-hour rate limit
    and stored timestamp, the download URL allow-list, mocked GitHub API
    responses (offered, up to date, draft/prerelease, missing asset, HTTP
    errors, offline, bad JSON, oversized body), installer download checks
    (name, size, SHA-256, redirect hosts, partial-file cleanup), and the
    Settings status texts;
  - UI probe on the real window: Settings > Updates category, the toggle, and
    the **Update now** button state.
- PyInstaller 6.22.3 rebuilt `dist\Custom Discord RPCs\Custom Discord RPCs.exe`
  (3,887,827 bytes, SHA-256
  `87EABB6F4889DE6104FC818BCE9FC5A8E3748314CDD707307AA39FE236CBA1E1`) with
  file/product version 1.1.0. The bundled extension manifest is 1.1.0 and its
  `worker.js` contains the `/ping` heartbeat.
- Inno Setup 7.1.1 compiled `installer\Custom Discord RPCs.iss` to
  `dist\Custom-Discord-RPCs-Setup-1.1.0.exe` (18,434,487 bytes, SHA-256
  `1CA026B2D6B316D1BCBCCBD8DF16AD7A66A523DFB631C8CE29CEFD1428F7E6E4`).
- `--diag` on the built exe against running Discord desktop (Sunbird): 5 of 5
  PASS (`config`, `discord-pipe`, `discord-ipc`, `bridge`, `extension`), exit
  code 0, report written to `diag-report.txt`.
- `--smoke-quit-ms` on the built exe: starts and quits cleanly, `logs\app.log`
  ends with `Application exited`, no traceback, and no `settings.json` is
  written (headless modes skip update checks).
- `files\scripts\build_test_zip.py` built
  `dist\Custom-Discord-RPCs-v1.1.0-test.zip` (88 files) and passed its path and
  text checks.

## What was NOT verified automatically

Do these before publishing, using `scripts/VERIFY_LIVE.md` and
`docs/CLEAN_VM_CHECKLIST.md`:

- Running the installer wizard and uninstaller on a clean Windows 10/11 VM
  (shortcuts, Apps & features entry, optional startup task, keep/delete data
  prompt, silent uninstall keeps data).
- The unpacked MV3 extension in real Chrome, Edge, and Brave, including the
  new empty badge when disconnected and the once-a-minute `/ping` heartbeat.
- The green tray icon in the real Windows tray (Discord + bridge + extension),
  the tooltip text, and the return to the normal icon after the 3-minute
  timeout.
- A live update offer and **Update now** against a real newer GitHub release
  (the API, URL, download, size, and digest checks are tested with mocks).
- Real Discord presence display (artwork, buttons, timers) and the tray
  behavior with Discord restarts.
- Physical multi-monitor and mixed-DPI setups.
- Upgrade from a real 0.1.0 data folder (the migration itself is unit tested).

## SmartScreen and code signing

- The installer and exe are **unsigned**. On another PC, SmartScreen can show
  "Windows protected your PC" because the publisher is unknown. The user clicks
  **More info > Run anyway**. Say this in the release notes so users do not
  think the download is damaged. Never tell users to disable SmartScreen.
- A new certificate does not remove the warning at once; SmartScreen reputation
  builds over time. An EV certificate gets reputation faster.
- To sign, use an Authenticode certificate (OV or EV) and `signtool.exe` from
  the Windows SDK. Sign the app exe **before** compiling the installer so the
  installer carries the signed exe, then sign the installer:

  ```
  .venv\Scripts\python.exe -m PyInstaller --noconfirm --clean "Custom Discord RPCs.spec"
  signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f cert.pfx /p <password> "dist\Custom Discord RPCs\Custom Discord RPCs.exe"
  ISCC.exe "installer\Custom Discord RPCs.iss"
  signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f cert.pfx /p <password> "dist\Custom-Discord-RPCs-Setup-1.1.0.exe"
  ```

  Do not commit the certificate or password. Verify with
  `signtool verify /pa /v <file>`.
- Inno Setup can sign automatically through its `SignTool` directive; if you
  use it, keep the certificate outside the repository.

## Release notes checklist

- [ ] Version 1.1.0 everywhere (see top of this file).
- [ ] Test suite green on the release commit.
- [ ] PyInstaller and Inno Setup builds done from that commit.
- [ ] `--diag` all PASS on a machine with real Discord desktop.
- [ ] `scripts/VERIFY_LIVE.md` signed off (at least Chrome and one clean VM).
- [ ] SHA-256 hashes and the SmartScreen note in the release notes.
- [ ] `CHANGELOG.md` has the 1.1.0 section.

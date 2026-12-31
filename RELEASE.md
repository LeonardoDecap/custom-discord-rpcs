# Release guide

Version: **1.3.1**. Keep these files in sync when the version changes:
`files/paths.py` (`VERSION`), `packaging/version_info.txt`,
`installer/Discord RPCs.iss`, `files/extension/manifest.json`,
`CHANGELOG.md`.

## What the release contains

The upgrade retains the existing Inno Setup AppId and install directory
(`Custom Discord RPCs`) so previous installations are updated in place.
The executable and shortcut names change to `Discord RPCs`; user data stays
in `%LOCALAPPDATA%\Custom Discord RPCs` and the sign-in registry value keeps
its original name. Do not change these compatibility identifiers.

| Artifact | Path | Notes |
|---|---|---|
| Installer | `dist\Discord-RPCs-Setup-1.3.1.exe` | The only file end users need. |
| App folder | `dist\Discord RPCs\` | `Discord RPCs.exe` + `_internal\` (icon, manifest, version resource). Produced by PyInstaller. |
| Dev test ZIP | `dist\Discord-RPCs-v1.3.1-test.zip` | Optional. Source checkout for testers with Python 3.13. |

## Build prerequisites (developers only)

- Windows 10 or 11 x64.
- 64-bit Python 3.13 with Tkinter. Run `Setup.bat` once: it creates `.venv`
  and installs the bundled `pypresence==4.6.2` and `Pillow==13.0.0` wheels
  offline.
- PyInstaller: `.venv\Scripts\python.exe -m pip install pyinstaller`
- Inno Setup: download from https://jrsoftware.org/isdl.php (the 1.3.0 build
  below was compiled with Inno Setup 6.7.3; 6.3 or newer should also work
  because the script uses only long-supported directives and `UninstallSilent`).

## Build steps

Run from the repository root in PowerShell or Git Bash:

1. Run the test suite:

   ```
   .venv\Scripts\python.exe -m unittest discover -s tests -t tests
   ```

2. Build the exe folder:

   ```
   .venv\Scripts\python.exe -m PyInstaller --noconfirm --clean "Discord RPCs.spec"
   ```

   Result: `dist\Discord RPCs\Discord RPCs.exe` and
   `dist\Discord RPCs\_internal\`.

3. Compile the installer (adjust the ISCC path if Inno Setup is elsewhere):

   ```
   "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "installer\Discord RPCs.iss"
   ```

   Result: `dist\Discord-RPCs-Setup-1.3.1.exe`.

4. Optional dev ZIP:

   ```
   .venv\Scripts\python.exe files\scripts\build_test_zip.py
   ```

5. Record the hashes for the release page:

   ```
   powershell -NoProfile -Command "Get-FileHash 'dist\Discord-RPCs-Setup-1.3.1.exe','dist\Discord RPCs\Discord RPCs.exe' -Algorithm SHA256 | Format-List"
   ```

## 1.3.1 verification (build machine, 2026-12-31)

- 221 tests completed (3 skipped). The built executable passed 155/155 UI
  checks and 5/5 diagnostics using a free test bridge port.
- Upgrade keeps the existing Inno Setup AppId, program directory, data folder,
  and Windows sign-in registry value. The installer replaces old shortcuts and
  updates the sign-in command to the renamed executable.
- `dist\Discord RPCs\Discord RPCs.exe`: 3,888,864 bytes, file/product version
  1.3.1, SHA-256
  `8A0FCC7C4E9233D4970B3180A1826683137E7ACD014E4F9ECA3B70C6023D5ABB`.
- `dist\Discord-RPCs-Setup-1.3.1.exe`: 18,439,726 bytes, SHA-256
  `346CF933D8A6F6284CEF1CFDDD33533B114D7BE273E4922658C9F3B29FB3522B`.
- `dist\Discord-RPCs-v1.3.1-test.zip`: 10,405,194 bytes, SHA-256
  `27D65255A8AFD685AE9E55E8B53F46B09250E2A47F44F2CBC02E673E03F67C9C`.

## 1.3.0 verification (build machine, 2026-12-30)

- 221 unit and smoke tests pass. The built executable passed 155/155 UI
  checks and 5/5 diagnostics against the running Discord desktop app.
- Schema 3 data copied from the real user folder upgraded to schema 4 with
  `presets.json.v3.bak`; the custom name, artwork, button, and website rule
  remained intact. The live user data was not migrated by this build.
- `dist\Custom Discord RPCs\Custom Discord RPCs.exe`: 3,888,810 bytes,
  file/product version 1.3.0,
  SHA-256 `56C67B70378A83BD46993B24216F1D5BC71653EF3CA203E8A080BBD5927767E2`.
- `dist\Custom-Discord-RPCs-Setup-1.3.0.exe`: 18,440,876 bytes,
  SHA-256 `1976541B100D18A963ABC1C1755CBAA922F49D0E1993B46B23FAC329CB3886A2`.
- `dist\Custom-Discord-RPCs-v1.3.0-test.zip`: 10,405,943 bytes,
  SHA-256 `AB8B2BD7E9B99D356AB6D456C4188EC9D96A71D13D0CB09DCE8EC1CE923ECD9F`.
- The installed executable at `C:\Program Files\Custom Discord RPCs` is
  version 1.3.0 and matches the built executable's SHA-256. The public
  desktop shortcut targets it. On first launch the live presets migrated
  from schema 3 to 4 and `presets.json.v3.bak` was created.

## Previous 1.2.0 verification (build machine, 2026-12-30)

- Full unittest suite: 217 tests pass, including the 1.2.0 cases:
  - generic rule validation and matching for `desktop` / `website` / `either`
    presets (including built-ins), list-order priority, per-preset timer keys
    (`preset:<id>`), the 4 s hold, paused status, and idle reasons;
  - presets schema version 3 migration from v2 (and older) payloads, bundled
    rule backfill for `source_type: "builtin"` presets, `presets.json.v2.bak`
    backup, and preservation of custom names, details, buttons, and integration;
  - built-in Detection Information editing, `_draft_to_preset` blanking of
    disabled drafts, and `_restore_default_presets` restoring only missing
    built-ins while keeping surviving edits;
  - Settings categories: **Browser Helper** (globe icon) between Appearance and
    Advanced, Advanced storage-only, and no helper entry in Advanced;
  - UI probe on the real window: editable built-in detection fields, the
    `BUILT-IN` badge layout, the new settings category, and reset restoration.
- Headless renders inspected for preset list (full and minimal), built-in
  desktop/either presets, and Settings > General / Browser Helper / Advanced:
  `BUILT-IN` badges fit in the header and Application ID field, built-in
  Detection Information is editable, Browser Helper has its own category, and
  Advanced shows storage only.
- v2 -> v3 migration against a copy of the real user data (four presets,
  schema 2, renamed `"Clipping Fortnite with Lyre"` with custom details, state,
  artwork, and button): `presets.json` upgraded to version 3, custom name,
  text, artwork, and button preserved, default rules filled
  (`builtin-fortnite-lyre` -> website `https://play.geforcenow.com/fortnite`,
  `builtin-fortnite-minimal` -> website Xbox URL, `builtin-roblox-lyre` ->
  desktop `RobloxPlayerBeta.exe`, `minecraft-test` kept as `either`), and
  `presets.json.v2.bak` written with version 2 and the original
  `source_type: "builtin"` data.
- PyInstaller 6.22.3 rebuilt `dist\Custom Discord RPCs\Custom Discord RPCs.exe`
  (3,883,848 bytes, SHA-256
  `D59A1F52D8F419C745E64CDA03F9B00F594CF1238E42682D088C19A9CB6AB72E`) with
  file/product version 1.2.0. The bundled extension manifest is 1.2.0.
- Inno Setup 6.7.3 compiled `installer\Custom Discord RPCs.iss` to
  `dist\Custom-Discord-RPCs-Setup-1.2.0.exe` (18,436,175 bytes, SHA-256
  `98F3796C239F99267F89146FC9A7AF6195EAE3459E18A1B8E93FF41FAA019F26`).
  A sandboxed silent install/uninstall with a temporary AppId installed the
  app files and removed them cleanly.
- `--diag` on the built exe against running Discord desktop (Sunbird): 5 of 5
  PASS (`config`, `discord-pipe`, `discord-ipc`, `bridge`, `extension`), exit
  code 0, report written to `diag-report.txt`.
- `--ui-probe` on the built exe: 145 checks, 0 failed, exit code 0.
- `--smoke-quit-ms` on the built exe: starts and quits cleanly, `logs\app.log`
  ends with `Application exited`, no traceback, and no `settings.json` is
  written (headless modes skip update checks).
- `files\scripts\build_test_zip.py` built
  `dist\Custom-Discord-RPCs-v1.2.0-test.zip` (88 files, 10,403,805 bytes,
  SHA-256 `27E1ABA251D30B24426401E768EE226017801D8ABCE876EA240B5114210F145D`)
  and passed its path and text checks.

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
  signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f cert.pfx /p <password> "dist\Custom-Discord-RPCs-Setup-1.3.0.exe"
  ```

  Do not commit the certificate or password. Verify with
  `signtool verify /pa /v <file>`.
- Inno Setup can sign automatically through its `SignTool` directive; if you
  use it, keep the certificate outside the repository.

## Release notes checklist

- [ ] Version 1.3.1 in the current release configuration (see top of this file).
- [ ] Test suite green on the release commit.
- [ ] PyInstaller and Inno Setup builds done from that commit.
- [ ] `--diag` all PASS on a machine with real Discord desktop.
- [ ] `scripts/VERIFY_LIVE.md` signed off (at least Chrome and one clean VM).
- [ ] SHA-256 hashes and the SmartScreen note in the release notes.
- [ ] `CHANGELOG.md` has the 1.3.1 section.

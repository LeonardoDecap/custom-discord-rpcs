# Release guide

Version: **1.0.2**. Keep these files in sync when the version changes:
`files/paths.py` (`VERSION`), `packaging/version_info.txt`,
`installer/Custom Discord RPCs.iss`, `files/extension/manifest.json`,
`CHANGELOG.md`.

## What the release contains

| Artifact | Path | Notes |
|---|---|---|
| Installer | `dist\Custom-Discord-RPCs-Setup-1.0.2.exe` | The only file end users need. |
| App folder | `dist\Custom Discord RPCs\` | `Custom Discord RPCs.exe` + `_internal\` (icon, manifest, version resource). Produced by PyInstaller. |
| Dev test ZIP | `dist\Custom-Discord-RPCs-v1.0.2-test.zip` | Optional. Source checkout for testers with Python 3.13. |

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

   Result: `dist\Custom-Discord-RPCs-Setup-1.0.2.exe`.

4. Optional dev ZIP:

   ```
   .venv\Scripts\python.exe files\scripts\build_test_zip.py
   ```

5. Record the hashes for the release page:

   ```
   powershell -NoProfile -Command "Get-FileHash 'dist\Custom-Discord-RPCs-Setup-1.0.2.exe','dist\Custom Discord RPCs\Custom Discord RPCs.exe' -Algorithm SHA256 | Format-List"
   ```

## What was verified automatically (build machine, 2026-12-25)

- Full unittest suite: 174 tests pass, including the new 1.0.2 cases for the
  idle `Ready` state (probe true, probe false, probe error, paused, connect on
  match, the Overview card and footer text) and the 1.0.1 cases for the
  multi-pipe fallback, cancelled handshakes, the 4 s dropout hold, and the
  in-progress snapshot during a slow handshake.
- PyInstaller build with `.venv\Scripts\python.exe -m PyInstaller` (PyInstaller
  6.22.3). The built `Custom Discord RPCs.exe`:
  - passed `--diag` with 5 of 5 checks (`[PASS] config`, `discord-pipe`,
    `discord-ipc`, `bridge`, `extension`) against a running Sunbird (new
    Discord desktop client) that exposes `discord-ipc-0` and `discord-ipc-1`;
  - started and quit cleanly with `--smoke-quit-ms` and wrote `logs\app.log`
    with start, bridge, worker, shutdown, and exit entries;
  - reported its embedded PerMonitorV2 manifest and 1.0.2 version resource.
- Live run of the real worker (`RuntimeService` + `PypresenceClient`) against
  running Sunbird: connected in 0.6 s to `discord-ipc-0`, Sunbird acknowledged
  `SET_ACTIVITY` for application `1578202618239393863` (name, details, state,
  timestamps), the timer was kept, and the presence cleared about 4 s after
  the trigger went away.
- With Discord desktop open and nothing matching (only the Lyre overlay
  running), the real `RuntimeService` worker reported `discord=Ready` and
  `preset=None`, sent no handshake, and the real Overview card and footer
  functions returned "Discord ready - Nothing shared".
- Inno Setup 7.1.1 compiled `installer\Custom Discord RPCs.iss` to
  `dist\Custom-Discord-RPCs-Setup-1.0.2.exe` without errors.

## What was NOT verified automatically

Do these before publishing, using `scripts/VERIFY_LIVE.md` and
`docs/CLEAN_VM_CHECKLIST.md`:

- Running the installer wizard and uninstaller on a clean Windows 10/11 VM
  (shortcuts, Apps & features entry, optional startup task, keep/delete data
  prompt, silent uninstall keeps data).
- The unpacked MV3 extension in real Chrome, Edge, and Brave.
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
  signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /f cert.pfx /p <password> "dist\Custom-Discord-RPCs-Setup-1.0.2.exe"
  ```

  Do not commit the certificate or password. Verify with
  `signtool verify /pa /v <file>`.
- Inno Setup can sign automatically through its `SignTool` directive; if you
  use it, keep the certificate outside the repository.

## Release notes checklist

- [ ] Version 1.0.2 everywhere (see top of this file).
- [ ] Test suite green on the release commit.
- [ ] PyInstaller and Inno Setup builds done from that commit.
- [ ] `--diag` all PASS on a machine with real Discord desktop.
- [ ] `scripts/VERIFY_LIVE.md` signed off (at least Chrome and one clean VM).
- [ ] SHA-256 hashes and the SmartScreen note in the release notes.
- [ ] `CHANGELOG.md` has the 1.0.2 section.

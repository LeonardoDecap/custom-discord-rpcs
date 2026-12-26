# Development

End users do not need any of this.

Requirements: 64-bit Python 3.13 with Tkinter (python.org installer).

1. Run `Setup.bat` once. It creates `.venv` and installs the bundled
   `pypresence==4.6.2` and `Pillow==13.0.0` wheels offline.
2. Double-click `Run.vbs` (or run `.venv\Scripts\pythonw.exe files\app.py`).
3. Run the tests:

   ```
   .venv\Scripts\python.exe -m unittest discover -s tests -t tests
   ```

4. Build the exe and installer: see [RELEASE.md](../RELEASE.md). The
   PyInstaller spec is `Custom Discord RPCs.spec`; the installer script is
   `installer\Custom Discord RPCs.iss`. To make the Desktop shortcut start the
   built exe, run
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\Create-Desktop-Shortcut.ps1`.
5. Optional dev helpers in `files\scripts\`: `fake_ipc_probe.py` (PypresenceClient
   against a fake local named pipe), `measure_reconnect.py`, `setup.py`,
   `build_test_zip.py`, and the artwork generators.

## Project layout

- `files\` - app source: `app.py` (window, pages wiring, main), `applog.py`
  (logging, redaction, crash hooks), `storage.py` (config, migration,
  recovery), `runtime.py` (worker), `presence.py` (Discord IPC), `bridge.py`
  (loopback bridge), `detection.py` (matching), `engine.py` (priority/timers),
  `tray.py`, `status_agg.py` (tray status), `status_icon.py` (green icon),
  `updater.py` (release check and installer download), `startup.py`,
  `windowing.py`, `diag.py`, `ui_*.py`, `aurora.py`, `paths.py`,
  `processes.py`; `assets\`, `defaults\`, `extension\`, `dependencies\`,
  `scripts\`.
- `tests\` - unittest suite (`support.py` adds `files\` to `sys.path`).
- `installer\` - Inno Setup script. `packaging\` - Windows version resource.
- `scripts\` - `VERIFY_LIVE.md`, `Create-Desktop-Shortcut.ps1`.
- `docs\` - user docs, verification, and checklists.
- `RELEASE.md`, `CHANGELOG.md`, `BUGS_FIXED.md`, `THIRD_PARTY_NOTICES.md`.

## Dependencies and artwork

- `pypresence==4.6.2` (MIT) and `Pillow==13.0.0` (MIT-CMU) are bundled as
  unchanged wheels under `files\dependencies\`. See
  [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) and the license files
  inside the wheels. The app's own code is under the MIT License in
  [LICENSE](../LICENSE).
- `pypresence` is pinned. The app works around a pypresence 4.6.2 IPC pipe
  lookup problem on Python 3.13 / Windows 11 (see
  [BUGS_FIXED.md](../BUGS_FIXED.md)); retest that workaround before changing
  the pinned version.
- The app icon, preset artwork, and UI tile sources are listed in
  [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

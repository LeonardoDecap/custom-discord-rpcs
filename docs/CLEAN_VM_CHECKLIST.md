# Clean Windows VM checklist

Use a fresh Windows 10 or 11 x64 virtual machine with **no Python** and no dev
tools. Take a snapshot first so the test can be repeated.

Copy `Custom-Discord-RPCs-Setup-1.0.2.exe` to the VM. Optional: record its
SHA-256 and compare it with the release notes.

## Install

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Double-click the setup exe | Wizard opens. An unsigned build shows SmartScreen: **More info > Run anyway**. | |
| 2 | Welcome page | Shows Custom Discord RPCs 1.0.2 and the publisher name. | |
| 3 | Tasks page | "Start with Windows" is **off** by default. "Desktop shortcut" is off by default. | |
| 4 | Install | No administrator prompt (per-user install to `%LOCALAPPDATA%\Programs\Custom Discord RPCs`). | |
| 5 | Finish page | "Launch Custom Discord RPCs" is checked. | |
| 6 | Start Menu | `Custom Discord RPCs` shortcut exists (and an uninstall shortcut). | |
| 7 | Apps & features | `Custom Discord RPCs 1.0.2` is listed with the app icon. | |
| 8 | Program folder | `Custom Discord RPCs.exe` and `_internal\` exist. The extension is in `_internal\extension`. | |

## First run

| # | Step | Expected | Result |
|---|---|---|---|
| 9 | App launches after install | Window opens centered at 1500x860 (shrunk to fit smaller screens), Overview page renders, tray icon appears. | |
| 10 | No console window | Only the app window appears. | |
| 11 | Data folder | `%LOCALAPPDATA%\Custom Discord RPCs` has `pairing.key`, `presets.json`, and `logs\app.log`. | |
| 12 | Log contents | `app.log` has "Starting Custom Discord RPCs 1.0.2", the data folder line, and the display scaling mode. No pairing key value. | |
| 13 | Desktop scaling | Try 100%, 125%, and 150% in Windows display settings: text stays readable and controls do not overlap. | |
| 14 | Multi-monitor | Move the window to a second monitor, close and reopen: the window opens on screen. Disconnect the second monitor and reopen: the window is fully on the remaining monitor. | |

## Discord (desktop app installed and signed in)

| # | Step | Expected | Result |
|---|---|---|---|
| 15 | `"Custom Discord RPCs.exe" --diag` from the install folder | Five `[PASS]` lines, exit code 0, `diag-report.txt` written to the data folder. | |
| 16 | Trigger a preset (for example run `Minecraft.exe` with the test preset enabled) | Footer shows connected and sharing; Discord profile shows the activity. | |
| 17 | Close Discord, then reopen it | Footer goes to `Reconnecting`, then back to connected within a few seconds (up to about 40 s for the new Discord desktop client, which delays READY after quick reconnects). Same timer. | |
| 18 | Pause / Resume / Quit | Activity clears on Pause and Quit; returns on Resume; tray icon is gone after Quit. | |
| 19 | Tray while hidden + Discord restart | Presence reconnects while the window is hidden; the tray icon restores the window. | |

## Browser helper (Chrome or Edge)

| # | Step | Expected | Result |
|---|---|---|---|
| 20 | Settings > Advanced > Browser Helper > Open Browser Helper | Dialog opens; shows the relay status; the key is hidden; Copy key works. | |
| 21 | Open extension folder from the dialog | Explorer opens `_internal\extension` with `manifest.json`. | |
| 22 | Load unpacked extension and paste the key | Badge `ON`; popup shows Connected. | |
| 23 | Open a matching website tab | App matches the Website source and shows the preset. | |
| 24 | Check `app.log` | No key, no tab URL, no tab title. | |

## Settings, startup, and recovery

| # | Step | Expected | Result |
|---|---|---|---|
| 25 | Settings > General > enable "Launch on Windows sign-in" > Save | `reg query HKCU\Software\Microsoft\Windows\CurrentVersion\Run` shows `Custom Discord RPCs` pointing at `"<install folder>\Custom Discord RPCs.exe" --startup`. | |
| 26 | Sign out and sign back in | App starts hidden in the tray, no window and no console. | |
| 27 | Turn the setting off and Save | The Run value is removed. Start with Windows does not launch the app. | |
| 28 | Close the app. Replace `presets.json` with `{broken`. Start the app | Recovery dialog "Damaged files were reset" appears; `presets.json.corrupt-<timestamp>` exists; the app continues with the four built-in presets. | |
| 29 | Close the app. Replace `pairing.key` with `short`. Start the app | Recovery dialog mentions the pairing key; `pairing.key.corrupt-<timestamp>` exists; a new 64-character key is created. | |
| 30 | Close the app. Replace `settings.json` with `[]`. Start the app | Recovery dialog; `settings.json.corrupt-<timestamp>` exists; settings return to defaults. | |
| 31 | Settings > General > Reset all settings, then check the Advanced storage cards | "Open folder" opens the data folder; "Open logs folder" opens `logs`. | |

## Upgrade path

| # | Step | Expected | Result |
|---|---|---|---|
| 32 | Install 0.1.0 test data (flat `settings.json` without `schema_version`, `presets.json` with `"version": 1`, a custom preset) into the data folder, then start 1.0.2 | App starts; custom preset is kept; `settings.json.v0.1.bak` and `presets.json.v1.bak` exist; `presets.json` now has `"version": 2`. | |

## Uninstall

| # | Step | Expected | Result |
|---|---|---|---|
| 33 | Apps & features > Uninstall | Uninstaller asks "Keep your presets, settings, logs, and pairing key?". | |
| 34 | Choose **Yes** | Program files removed; data folder still exists. Reinstall and start: presets and settings are still there. | |
| 35 | Uninstall again and choose **No** | Data folder `%LOCALAPPDATA%\Custom Discord RPCs` is removed. | |
| 36 | Check the Run key and Start Menu | No `Custom Discord RPCs` Run value and no Start Menu folder remain. | |
| 37 | Check the install folder | `%LOCALAPPDATA%\Programs\Custom Discord RPCs` is gone (except any file the user put there). | |

## Sign-off

- Tester:
- Windows version and build:
- VM snapshot name:
- Installer SHA-256:
- Failures found (with step numbers):

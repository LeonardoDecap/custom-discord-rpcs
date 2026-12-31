# Changelog

All notable changes to Discord RPCs are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
semantic versioning.

## [1.3.1] - 2026-12-31

### Changed
- Renamed the app, browser helper, installer, and repository to Discord RPCs.
- Existing user data and Windows sign-in settings remain in their original
  locations so upgrades preserve presets and pairing.
- Updated the in-app release checker and download validation for the new
  repository and installer filename.

## [1.3.0] - 2026-12-30

### Added
- Multiple executable and website detections per preset. Use **Add app** or
  **Add site** and the remove button; any listed detection can activate the
  preset. Browse is available for each desktop entry.
- Browser Helper in the main left navigation, with a browser icon.

### Changed
- Preset schema version 4 migrates existing single-value rules to lists and
  saves a backup of the previous file.
- General shows only startup and tray controls. Theme remains in Appearance,
  Discord controls remain in Discord. Settings has a distinct gear icon.

## [1.2.0] - 2026-12-30

Editable detection for every preset, a dedicated Browser Helper settings page,
and a fix for clipped built-in badges.

### Added
- **Detection Information** for all presets, built-ins included: choose
  **Desktop app**, **Website**, or **Either**, edit the executable (**Browse**
  picks it) and website URL, and test or save the change. Built-in presets keep
  the `BUILT-IN` badge, default artwork and Default/Custom integration
  switching, while their trigger rules are fully editable.
- **Browser Helper** is now its own category in **Settings**, with a globe
  icon, moved out of **Advanced**. It shows the relay status and **Open Browser
  Helper**; **Advanced** now holds only the data and logs folders.

### Changed
- Detection is rule-driven for every preset: an enabled preset matches from
  its own source type, executable, and website URL. The first enabled matching
  preset in list order wins.
- Built-in defaults ship with real editable rules: **Fortnite** watches the
  Xbox Cloud Gaming Fortnite page, **Fortnite with Lyre** watches the GeForce
  NOW Fortnite page, and **Roblox with Lyre** watches
  `RobloxPlayerBeta.exe`. Names and official artwork are unchanged.
- Source labels are **Desktop app**, **Website**, and **Either** (previously
  `Cloud gaming` / `Desktop or cloud`). `Lyre.exe` is no longer required for
  any built-in and is treated as an ordinary process.
- Each preset has its own timer. A short trigger dropout (up to 4 s) holds the
  current preset, presence, and timer; switching presets starts a new timer for
  the newly selected preset. Pausing clears presence, and resuming keeps the
  timer if the trigger stayed active.
- `presets.json` schema version 3. Existing version 2 data upgrades on first
  start: built-ins that used `source_type: "builtin"` get their default
  editable rules filled in, blank rule fields are filled, and names, details,
  artwork, integration choice, and custom presets are kept. A
  `presets.json.v2.bak` backup is written first.

### Fixed
- The `BUILT-IN` badge no longer clips or overflows: scene text with centered
  or middle anchoring is now positioned from its measured bounds, and the
  badge uses the new `globe` icon for website detection.
- Preset sidebar tip and help text describe list-order priority instead of the
  removed Fortnite/Lyre priority rules.
- Version 1.2.0 (app, extension manifest, file version resource, installer).

### Notes
- The unpacked browser extension does not update itself. Reload it in
  `chrome://extensions` after an app update.

## [1.1.0] - 2026-12-26

A green tray icon when everything is connected, and an update checker that asks
before it does anything.

### Added
- Green tray status icon: the tray icon turns green only when Discord IPC is
  connected, the local bridge is running, and the browser extension sent an
  authenticated message in the last 3 minutes. When any of the three drops, the
  icon goes back to the normal app icon. No warning badge and no notification on
  a flip. The tooltip names what is missing, for example "waiting for Discord /
  extension", or says "everything connected". The green icon is built from the
  existing app icon with Pillow at startup: its brightness is mapped to a green
  gradient and the alpha channel is kept.
- Browser helper heartbeat: the extension pings the bridge once a minute
  (`/ping`) so the app can tell the extension is still there without a tab
  change. The ping does not change the open-tab list.
- Update checker in **Settings > Updates**: asks the GitHub Releases API once at
  startup and then at most once every 24 hours. The last check time is stored in
  `settings.json`, so restarts do not repeat the request. Only a strictly newer
  version is offered (semver compare; drafts and prereleases are ignored).
- **Check for updates** button and an **Update status** line in Settings.
- When an update exists, the tray shows a notification and Settings shows the
  new version with an **Update now** button. **Update now** downloads the
  `Custom-Discord-RPCs-Setup-<version>.exe` asset from this repository's GitHub
  release only (HTTPS, exact file name, size and SHA-256 when GitHub publishes
  one), closes the app cleanly, and starts the installer. Update failures leave
  the app running and are logged at debug level.
- **Check for updates automatically** setting, on by default.

### Changed
- The browser helper no longer shows the orange `!` badge when the app is
  unreachable or the key is missing. The badge is empty then and `ON` while
  connected.
- Version 1.1.0 (app, extension manifest, file version resource, installer).

### Notes
- The unpacked browser extension does not update itself. Reload it in
  `chrome://extensions` after an app update.

## [1.0.2] - 2026-12-25

Fixes the false "Discord not connected" report while Discord desktop is open.

### Fixed
- With no active preset, the worker now checks for a Discord IPC pipe
  (`discord-ipc-0..9`) on every tick. An open Discord desktop app shows
  `Discord ready` in the footer and the Overview card ("Discord is running.
  Sharing starts when a preset matches.") instead of `Discord not connected`
  with "The Discord desktop app isn't running". No handshake is sent while
  nothing matches.
- `Discord not connected` now means no pipe was found. Paused still wins over
  the idle check, a closed Discord returns to `Discord not connected`, and a
  probe error is treated as no pipe.
- The idle state `Ready` is handled by the footer, the Overview connection
  card, the tray tooltip logic, "Open Discord when it isn't running", and the
  Home/Overview status helpers. `Ready` with a matching preset shows
  `Connecting` and never claims the activity is shared.

## [1.0.1] - 2026-12-24

Fixes for the "Connected but no activity is visible" report on Discord and
Sunbird.

### Fixed
- Discord IPC handshake timeout raised from 3 s to 40 s, pipe connect timeout
  from 2 s to 5 s, and reply timeout from 2 s to 8 s. The new Discord desktop
  client and Sunbird can take about 30 s to answer READY after two quick
  connections; the old 3 s cap kept the app looping on timeouts.
- The app now tries every existing `discord-ipc-0..9` pipe in order instead of
  only the first one, and a busy single-instance pipe counts as present.
- A trigger that disappears for a moment (for example one missing browser-tab
  report) keeps the preset, the presence, and the timer for 4 s before it
  clears.
- The window shows "Waiting for Discord" or "Reconnecting" while a slow
  handshake runs, and Quit cancels a waiting handshake instead of freezing.
- The Overview card and the How-to dialog explain that Discord hides Rich
  Presence when Activity Privacy "Display current activity as a status
  message" is off or the account status is Invisible. README troubleshooting
  covers the same setting and the multi-account pipe order.

## [1.0.0] - 2026-12-24

First public release. Everything from the 0.1.0 private beta is kept, with the
production hardening below.

### Added
- Rotating log file at `%LOCALAPPDATA%\Custom Discord RPCs\logs\app.log`
  (1 MB, three backups, timestamps, levels, module names) with a redaction
  filter for pairing keys, tab titles/URLs, and HTTP secrets.
- **Open logs folder** button in Settings > Advanced and in the error and
  recovery dialogs.
- Global crash handling: `sys.excepthook`, `threading.excepthook`, and Tk
  `report_callback_exception` log the full traceback and show an error dialog
  ("Something went wrong - details were saved to the log") with **Open logs
  folder**.
- Self-healing configs: a damaged `presets.json`, `settings.json`, or
  `pairing.key` is renamed to `<name>.corrupt-<timestamp>`, replaced with safe
  defaults, and reported in a recovery dialog. The app keeps starting.
- Settings and presets schema versions with automatic migration and a
  pre-migration backup (`settings.json.v0.1.bak`, `presets.json.v1.bak`).
- High-DPI awareness (PerMonitorV2 manifest plus runtime call) and multi-monitor
  placement: window and dialogs are clamped to visible monitor work areas.
- Resume-from-sleep recovery: a clock jump re-creates the browser bridge and
  retries Discord immediately.
- `--diag` self-check: config, Discord pipe, Discord IPC handshake, bridge
  reachability, and browser-helper pairing. PASS/FAIL per step, an actionable
  fix per failure, and `<data folder>\diag-report.txt`.
- PyInstaller build (`Custom Discord RPCs.spec`, version resource, icon,
  manifest) producing `dist\Custom Discord RPCs\Custom Discord RPCs.exe`.
- Inno Setup script (`installer\Custom Discord RPCs.iss`): per-user wizard,
  Start Menu shortcut, Add/Remove Programs entry, optional "Start with
  Windows" task, and an uninstaller that asks whether to keep the data folder.
- Documents: `RELEASE.md`, `BUGS_FIXED.md`, `scripts/VERIFY_LIVE.md`,
  `docs/CLEAN_VM_CHECKLIST.md`.

### Fixed
- Discord IPC discovery on Python 3.13 / Windows 11: pypresence 4.6.2 scanned
  `\\?\pipe` and found nothing (WinError 22) while Discord was running. The
  app now finds `\\.\pipe\discord-ipc-N` itself.
- `Authorization: Bearer <token>` redaction now removes the token as well.
- Startup registry failures show a readable message instead of a raw OSError.
- Tray icon failures no longer fail silently; add, remove, and Explorer
  restarts are logged.
- Long-running worker threads and Tk callbacks can no longer fail silently
  under `pythonw.exe`.

### Changed
- Version 1.0.0 (app, extension manifest, file version resource).
- `main()` installs logging, exception hooks, and config recovery before the
  window opens.
- `paths` and `startup` understand a frozen (PyInstaller) build.
- End users install one setup exe. Python 3.13, `Setup.bat`, and `Run.vbs` are
  now only the developer path.
- `files/scripts/build_test_zip.py` includes the new modules and writes
  `dist/Custom-Discord-RPCs-v1.0.0-test.zip`.

### Security
- No change to the browser bridge: loopback only, Host header check,
  constant-time pairing-key compare, bounded body, tab schema validation, and
  in-memory tab storage only (never written to disk or logs).

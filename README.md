# Custom Discord RPCs 1.0.2

Local Discord Rich Presence for Windows. Pick a game or a website, and the app
shows your activity on Discord through the Discord desktop app. No bot token,
no OAuth secret, and no Discord login are needed or accepted.

- Small native Windows window (Tkinter, Pillow-rendered Aurora glass UI) with
  a system tray icon, dark / light / system themes, and a built-in preset
  editor.
- Detects a desktop app by its running `.exe` name, a website by its open
  browser tab, or either one.
- Optional browser helper (Chrome, Edge, Brave): an unpacked extension sends
  open http/https tab URLs and titles only to `127.0.0.1`.
- Per-install pairing key, loopback-only bridge, in-memory tab storage.
- Rotating local log, crash dialog, self-healing config files, and a
  `--diag` self-check.

## Install (end users)

1. Download
   [`Custom-Discord-RPCs-Setup-1.0.2.exe`](https://github.com/LeonardoDecap/custom-discord-rpcs/releases/latest).
2. Run it. The installer is per-user (no administrator prompt) and includes
   everything the app needs. **Python is not required.**
3. Choose the optional tasks: desktop shortcut, and "Start with Windows".
4. Launch **Custom Discord RPCs** from the Start Menu or the Finish page.

**SmartScreen:** the current build is unsigned, so Windows can show "Windows
protected your PC" on another PC. Click **More info > Run anyway**. Compare the
file's SHA-256 with the release page if you want to be sure the download is
intact.

Requirements:

- Windows 10 or 11, 64-bit.
- Discord **desktop** app, running and signed in, for Rich Presence. The
  browser version of Discord has no local IPC pipe.
- Optional: Chrome, Edge, or Brave for website and cloud-Fortnite detection.
- The game apps (for example Lyre) only if you use the built-in presets.

Uninstall from **Settings > Apps > Installed apps** (or Apps & features). The
uninstaller asks whether to keep your data folder. A silent uninstall
(`unins000.exe /VERYSILENT`) keeps the data folder.

## Quick start

1. Open the app. **Overview** shows your presets and the live status bar.
2. Open Discord desktop and sign in. With Discord open and no preset active,
   the footer shows `Discord ready - Nothing shared`. When a preset matches,
   it changes to `Connected - Sharing <preset>`.
3. To test without a game: **Presets > Minecraft (test preset)**, turn
   **Enabled** on, **Save**, then run `Minecraft.exe` or open
   `https://minecraft.net/` with the browser helper paired.
4. To make your own: **+ Add Preset**, fill in the name, Discord Application
   ID, and trigger (desktop app, website, or either), then **Save**. Use
   **Test Detection** to check the trigger before saving.

Discord needs an Application ID with artwork for custom presets. The
**Connect Rich Presence** dialog (`?` in the left rail) explains the four
one-time steps and opens the Discord Developer Portal.

## The window

- **Overview:** connection card, **Presets at a glance** list with reorder
  arrows, **Live Preview** popout that mirrors what friends see, **Test
  Detection**, and **Open Presets**. A `DRAFT` badge marks unsaved edits.
- **Presets:** a library of compact cards on the left and an editor on the
  right with **Basic Information**, **Discord Integration**, and **Detection
  Information**. Built-in presets can switch between `Default` (locked app ID
  and artwork) and `Custom`. `Save` and `Test Detection` stay at the bottom.
  List order is priority for custom presets.
- **Settings:** **General** (launch on Windows sign-in, start minimized to
  tray, close button minimizes to tray, notify when a preset activates),
  **Discord** (reconnect automatically, open Discord when it is not running),
  **Appearance** (Dark / Light / System), and **Advanced** (config location,
  data folder with **Open folder**, logs folder with **Open logs folder**,
  browser helper status with **Open Browser Helper**, **Reset all settings**,
  **Uninstall app**).
- **Footer:** a live status pill (for example `Discord connected · Sharing
  Fortnite`), **Pause / Resume**, and **Quit**. Pause clears presence and keeps
  timers; Resume reconnects with the same timer. Quit clears presence, stops
  the worker and bridge, and exits.
- **Tray:** left-click restores the window; right-click gives Open,
  Pause/Resume, and Quit.
- **Keyboard and mouse:** `Tab` / `Shift+Tab` move focus, `Enter` or `Space`
  activates the focused control, `Enter` in a preset field saves, `Esc`
  closes a dialog. The mouse wheel scrolls long pages. The window opens
  centered at 1500x860 (shrunk to fit the monitor) with a minimum of
  1180x740.

## Browser helper (optional)

Website detection needs the unpacked extension. Desktop-app detection works
without it.

1. **Settings > Advanced > Browser Helper > Open Browser Helper**.
2. Click **Open extension folder**, then in Chrome, Edge, or Brave open the
   extensions page (`chrome://extensions`, `edge://extensions`, or
   `brave://extensions`), turn on **Developer mode**, click **Load unpacked**,
   and select that folder.
3. Back in the dialog, click **Copy key**. The key is never shown on screen.
4. Open the extension popup, paste the key, and click **Save**. The badge shows
   `ON` and the popup shows "Reporting N open http/https tab(s)".

The extension asks for `tabs`, `storage`, and `alarms`, plus host access to
`http://127.0.0.1/*`. It has no content scripts. It keeps only the pairing key
in extension storage; open http/https tab URLs and titles are read in memory
and posted with the key to `127.0.0.1:18766`. Stale snapshots expire after
75 seconds. **Clear** in the popup unpairs the extension.

The bridge listens on `127.0.0.1` only. It rejects a wrong `Host` header or a
wrong pairing key (constant-time compare), limits the body to 256 KiB, checks
every tab's schema, and keeps tabs in memory only. The key is generated with
`secrets.token_hex` on first launch. It is never written to logs, presets, or
docs.

## Built-in presets and matching rules

Built-in presets:

- **Fortnite** (minimal): cloud Fortnite tab, `Lyre.exe` not running.
- **Fortnite with Lyre**: cloud Fortnite tab and `Lyre.exe` running. Details
  `Clipping Fortnite`, state `with Lyre`, cover + small icon, public button.
- **Roblox with Lyre**: `RobloxPlayerBeta.exe` and `Lyre.exe` running, no
  Fortnite tab. Details `Clipping Roblox`, state `with Lyre`, cover + small
  icon, public button.
- **Roblox without Lyre:** presence clears, the Roblox timer is kept while
  Roblox stays open, and the timer resumes when Lyre returns.
- **Minecraft (test preset):** ships disabled. Source type `Either`, desktop
  `Minecraft.exe`, website `https://minecraft.net/`.
- **Priority:** Fortnite beats Roblox and all custom presets. Roblox with Lyre
  beats custom presets. Custom presets follow list order.
- **Timers:** switching Fortnite minimal to Fortnite with Lyre (or back) keeps
  the same timer. Switching games starts a separate timer. Closing the last
  matching trigger clears presence and resets that timer.

Website URLs match the parsed host, not text inside the URL:

- A rule for `youtube.com` matches `youtube.com` and `www.youtube.com` only.
  It does not match `fake-youtube.com`, `youtube.com.example.org`, or
  `music.youtube.com` (enter that host to match it).
- A rule with `www.` matches that `www.` host only.
- A path narrows the match to that path and its descendants: `/watch` matches
  `/watch/` and `/watch/series`, not `/watching`. Paths are case-sensitive.
- Query strings, fragments, and ports are ignored. Only http and https tab
  URLs can match.

Desktop apps compare the executable base name, case-insensitively, with the
running process list. A bare file name such as `Minecraft.exe` is accepted; a
full path must exist when saved.

Cloud Fortnite: Xbox Cloud Gaming (`xbox.com` / `*.xbox.com` with `/play` or
`play.xbox.com` plus a Fortnite product URL, path slug, or page title) and
GeForce NOW (`play.geforcenow.com` with a Fortnite title, Fortnite query IDs,
or `/fortnite`). Fortnite Festival, Save the World, LEGO Fortnite, `/play`
home pages, and catalog pages do not activate Fortnite.

## Discord reconnect behavior

- A live connection is checked on every worker tick (0.25 s) without sending
  IPC traffic. If Discord closes or restarts, the dead pipe is noticed on the
  next tick instead of after the 30 s activity refresh.
- Failed connects retry with a small backoff: 0.5 s, 1 s, 2 s, then 3 s. The
  worker thread does the handshake, so the window stays responsive. The pipe
  connect timeout is 5 s, the reply timeout is 8 s, and the handshake may wait
  up to 40 s: the new Discord desktop client (and Sunbird) can take about 30 s
  to answer after quick reconnects or a restart.
- Every Discord IPC pipe that exists (`discord-ipc-0` to `discord-ipc-9`) is
  tried in order until a handshake succeeds. The new Discord client keeps one
  listener instance per pipe, so the app checks pipe names without opening
  them.
- Status shows `Waiting for Discord` (or `Connecting`) for a first connect and
  `Reconnecting` after a lost connection. Temporary failures are not shown as
  final errors.
- With no active preset, the worker still checks for a Discord IPC pipe on
  every tick (no handshake is sent). An open Discord app shows `Discord ready`
  in the footer and the Overview card. `Discord not connected` means no
  `discord-ipc-0..9` pipe was found.
- The active preset and its timer are kept while the trigger stays valid. A
  match that disappears for a moment (for example one browser-helper report
  while a page reloads) stays active for 4 s before the presence clears and the
  timer resets.
- After sleep or a clock jump, the app re-creates the browser bridge and
  retries Discord immediately.
- If Discord is open but the IPC pipe cannot be found, run `--diag` (below).

## Data, logs, and recovery

User data lives in `%LOCALAPPDATA%\Custom Discord RPCs`:

- `presets.json` - your presets (schema version 2).
- `settings.json` - written when you click **Save Settings** (schema version 2).
- `pairing.key` - the per-install secret for the browser helper.
- `logs\app.log` - rotating log: 1 MB, three backups, timestamps, levels, and
  module names.
- `diag-report.txt` - written by `--diag` when the data folder exists.

Logs never contain the pairing key, tab titles or URLs, or message contents.
A redaction filter scrubs the pairing key, 64-character hex strings, URLs,
`Authorization` / `Cookie` / `X-CustomRPC-Key` headers, and key/value secrets
before a line reaches the file, including tracebacks.

Corrupt configs self-heal. On startup each file is validated. If a file is
damaged (empty, invalid JSON, wrong types, truncated, bad key length or
encoding), it is renamed to `<name>.corrupt-<timestamp>`, safe defaults are
written, and the app shows a recovery dialog and keeps starting.

Upgrades migrate automatically. A 0.1.0 data folder (flat `settings.json`,
`presets.json` version 1) upgrades to the current schema on first start, keeps
your presets and settings, and leaves a backup next to each file
(`settings.json.v0.1.bak`, `presets.json.v1.bak`).

Unhandled errors never fail silently. Exceptions in Tk callbacks, worker
threads, and the main thread are logged with the full traceback, and the app
shows an error dialog ("Something went wrong - details were saved to the log")
with **Open logs folder**. The tray icon shows a notification too.

**Settings > General > Reset all settings** restores settings defaults and
brings back any deleted built-in presets. **Uninstall app** on the Settings
page removes local data and turns off launch on sign-in; the installer's
uninstaller asks whether to keep the data folder.

## Diagnostics and troubleshooting

Run the built-in self-check from the install folder (or the dev checkout):

```
"%LOCALAPPDATA%\Programs\Custom Discord RPCs\Custom Discord RPCs.exe" --diag
```

(In a dev checkout: `.venv\Scripts\python.exe files\app.py --diag`.)

It prints PASS or FAIL for five steps and a fix for each failure:

1. `config` - data files are valid (read-only; nothing is changed).
2. `discord-pipe` - a Discord desktop IPC pipe (`discord-ipc-0..9`) exists.
3. `discord-ipc` - the pypresence IPC handshake succeeds.
4. `bridge` - the loopback bridge answers `/ping` with the pairing key.
5. `extension` - the browser helper protocol pairs and a wrong key gets 403.

The same report is written to `%LOCALAPPDATA%\Custom Discord RPCs\diag-report.txt`.
Exit code is 0 only when all five pass.

Common fixes:

- `discord-pipe` fails: open the Discord desktop app and sign in. If the
  footer says `Discord not connected` while Discord is open (for example the
  browser version of Discord), restart Discord desktop and run `--diag`.
- `discord-ipc` fails: restart Discord, then run `--diag` again.
- Discord shows `Connected` but nothing appears on your profile: in Discord open
  **User Settings > Activity Privacy** and turn on **Display current activity
  as a status message**. Your status must not be **Invisible**. Discord accepts
  the activity first and hides it afterwards when either setting is off; the
  app cannot see or change that setting. If several Discord accounts are signed
  in, the app uses the first Discord pipe that answers; the activity shows on
  that account only.
- `bridge` fails: another program uses port 18766. Close it or set
  `CUSTOM_RPC_PORT` for both the app and the extension.
- Pairing fails: open **Browser Helper**, copy the key again, and paste it into
  the extension popup. If `pairing.key` was reset, the old extension key no
  longer works.
- Anything else: open **Settings > Advanced > Open logs folder** and read the
  latest `app.log` entries. The log has no secrets, so it is safe to share.

Command-line options: `--data-dir PATH` (use another data folder), `--port N`
(bridge port, 0 picks a free port), `--no-bridge`, `--diag`, `--minimized`,
`--startup`.

## What is verified

Automated (run on the build machine on 2026-12-25; see `RELEASE.md`):

- The full unittest suite passes: 174 tests, covering logging, redaction,
  exception hooks (including a real Tk callback), every corrupt-config mode,
  schema migration from 0.1.0 data, windowing clamps, startup registry errors,
  frozen paths, resume recovery, the `--diag` steps, the IPC pipe lookup and
  multi-pipe fallback, cancelled handshakes, the 4 s dropout hold, the
  connecting state during a slow handshake, the idle `Ready` state (probe
  true, false, error, paused, connect on match, Overview card and footer
  text), and a real window probe that drives Overview, Presets, Settings,
  dialogs, keyboard focus, and the minimum size. The suite uses a fake Discord
  client.
- The PyInstaller build (`dist\Custom Discord RPCs\Custom Discord RPCs.exe`)
  ran `--diag` with 5 of 5 checks passing against Discord desktop running on
  the build machine, and reported file and product version 1.0.2.
- A live run of the real worker against Sunbird connected to `discord-ipc-0`
  in 0.6 s; Sunbird acknowledged `SET_ACTIVITY` for application
  `1578202618239393863` (name, details, state, timestamps). The presence
  cleared about 4 s after the trigger went away.
- With Discord desktop open and nothing matching, the real worker reported
  `Ready` (no handshake sent), and the Overview card and footer functions
  returned "Discord ready".
- The Inno Setup script compiled to `dist\Custom-Discord-RPCs-Setup-1.0.2.exe`.

Not verified here - manual steps still required (follow `scripts/VERIFY_LIVE.md`):

- Real Discord presence display (artwork, buttons, timer) on a signed-in
  account, Pause / Resume / Quit, and reconnect after a Discord restart.
- The unpacked extension in real Chrome, Edge, and Brave.
- Running the installer and uninstaller on a clean Windows 10/11 VM (see
  `docs/CLEAN_VM_CHECKLIST.md`): shortcuts, Apps & features entry, startup
  task, keep/delete data prompt.
- Physical multi-monitor and mixed-DPI setups, and the tray with a real
  Explorer restart.

Do not claim these as verified until the checklist is signed off.

## Developer setup

End users do not need any of this.

Requirements: 64-bit Python 3.13 with Tkinter (python.org installer).

1. Run `Setup.bat` once. It creates `.venv` and installs the bundled
   `pypresence==4.6.2` and `Pillow==13.0.0` wheels offline.
2. Double-click `Run.vbs` (or run `.venv\Scripts\pythonw.exe files\app.py`).
3. Run the tests:

   ```
   .venv\Scripts\python.exe -m unittest discover -s tests -t tests
   ```

4. Build the exe and installer: see `RELEASE.md`. The PyInstaller spec is
   `Custom Discord RPCs.spec`; the installer script is
   `installer\Custom Discord RPCs.iss`. To make the Desktop shortcut start the
   built exe, run
   `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\Create-Desktop-Shortcut.ps1`.
5. Optional dev helpers in `files\scripts\`: `fake_ipc_probe.py` (PypresenceClient
   against a fake local named pipe), `measure_reconnect.py`, `setup.py`,
   `build_test_zip.py`, and the artwork generators.

Project layout:

- `files\` - app source: `app.py` (window, pages wiring, main), `applog.py`
  (logging, redaction, crash hooks), `storage.py` (config, migration,
  recovery), `runtime.py` (worker), `presence.py` (Discord IPC), `bridge.py`
  (loopback bridge), `detection.py` (matching), `engine.py` (priority/timers),
  `tray.py`, `startup.py`, `windowing.py`, `diag.py`, `ui_*.py`, `aurora.py`,
  `paths.py`, `processes.py`; `assets\`, `defaults\`, `extension\`,
  `dependencies\`, `scripts\`.
- `tests\` - unittest suite (`support.py` adds `files\` to `sys.path`).
- `installer\` - Inno Setup script. `packaging\` - Windows version resource.
- `scripts\VERIFY_LIVE.md`, `scripts\Create-Desktop-Shortcut.ps1`,
  `docs\CLEAN_VM_CHECKLIST.md`, `RELEASE.md`, `CHANGELOG.md`, `BUGS_FIXED.md`.

## Artwork, licenses, and release notes

- The Orbit app icon (`files\assets\icon*.png`, `icon.ico`, and
  `files\extension\icon*.png`) is used for the title bar, tray, brand mark,
  extension, and shortcut icon.
- `files\assets\artwork\` holds the Fortnite, Lyre, and Roblox artwork;
  `files\assets\artwork\ui\` holds the 25 generated UI tiles and `tiles.json`
  (`files\scripts\make_preset_art.py` rebuilds them). Presets without local
  artwork show a monogram tile.
- The built-in Fortnite and Roblox presets keep the public Discord Application
  IDs, asset keys (`fortnite_cover`, `lyre_icon`, `roblox_cover`), and the
  Fortnite cover URL from the earlier project. Before publishing, confirm that
  you have the right to keep those names, Application IDs, and Discord assets
  in the public defaults.
- `pypresence==4.6.2` (MIT) and `Pillow==13.0.0` (MIT-CMU) are bundled as
  unchanged wheels under `files\dependencies\`; see `THIRD_PARTY_NOTICES.md`
  and the license files inside the wheels. The app's own code is under the MIT
  License in `LICENSE` ("Custom Discord RPCs contributors" - confirm the
  copyright holder name before publishing).
- `pypresence` is pinned. The app works around a pypresence 4.6.2 IPC pipe
  lookup problem on Python 3.13 / Windows 11 (see `BUGS_FIXED.md`); retest
  that workaround before changing the pinned version.
- Changes per release: `CHANGELOG.md`. Build and signing steps: `RELEASE.md`.

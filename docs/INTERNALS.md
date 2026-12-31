# How it works

The window is a Tkinter app. A worker thread checks presets and talks to
Discord over the local IPC pipes (`discord-ipc-0..9`). The optional browser
helper extension posts open tab URLs and titles to a small HTTP bridge on
`127.0.0.1`. No Discord login, bot token, or OAuth secret is involved.

## Discord connection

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
- If Discord is open but the IPC pipe cannot be found, run `--diag` (see
  [TROUBLESHOOTING.md](TROUBLESHOOTING.md)).

## Browser bridge and security

- The bridge listens on `127.0.0.1` only. It rejects a wrong `Host` header or
  a wrong pairing key (constant-time compare), limits the body to 256 KiB,
  checks every tab's schema, and keeps tabs in memory only.
- The pairing key is generated with `secrets.token_hex` on first launch. It is
  never written to logs, presets, or docs.
- Logs never contain the pairing key, tab titles or URLs, or message contents.
  A redaction filter scrubs the pairing key, 64-character hex strings, URLs,
  `Authorization` / `Cookie` / `X-CustomRPC-Key` headers, and key/value secrets
  before a line reaches the file, including tracebacks.

## Tray status icon

- Three signals are combined on the existing worker tick (0.25 s): Discord IPC
  connected, bridge running, and the last authenticated extension message (tab
  update or `/ping` heartbeat) less than 180 s ago
  (`paths.EXTENSION_TIMEOUT_SECONDS`).
- All three true: the tray icon switches to a green version of the app icon.
  Anything missing: the normal app icon. There is no other icon color, badge,
  or notification for these changes.
- The green icon is built at startup in a temp folder. `status_icon.py` maps
  the brightness of `files/assets/icon.ico` to a green gradient
  (`(6, 92, 46)` to `(186, 255, 210)`) and keeps the alpha channel, then saves
  a multi-size `.ico`. The temp folder is removed on quit.
- The window's existing status poll calls `TrayIcon.set_ready()` only when the
  combined state flips, and `set_ready()` sends `NIM_MODIFY` once per change.
  `status_agg.py` logs transitions at debug level only. No new threads, timers,
  or polling loops are added.
- The extension sends `/ping` once a minute with the pairing key. An
  authenticated ping updates the "last seen" time but not the tab list.

## Update checks

- `updater.py` asks
  `https://api.github.com/repos/LeonardoDecap/custom-discord-rpcs/releases/latest`
  once at startup (about 1.5 s after the window opens) and then at most once
  every 24 hours. The repo and URL are hardcoded.
- The last check time is saved as `last_update_check` in `settings.json`. While
  a recent timestamp is stored, restarts wait for the rest of the 24 hours
  instead of asking again. **Settings > Updates** has **Check for updates** for
  a manual check, and **Check for updates automatically** (on by default) to
  turn checks off.
- A release is offered only when its tag is valid semver and strictly newer
  than `paths.VERSION`. Drafts and prereleases are ignored.
- The offered installer must be the release asset
  `Custom-Discord-RPCs-Setup-<version>.exe` with an HTTPS
  `github.com/<repo>/releases/download/<tag>/<asset>` URL. Nothing is downloaded
  or installed until the user clicks **Update now**.
- **Update now** downloads into a temp folder in a background thread, allows
  only the release hosts (`github.com`, `objects.githubusercontent.com`,
  `release-assets.githubusercontent.com`) after redirects, and checks the
  maximum size (200 MB), the release asset size, and the SHA-256 `digest` when
  GitHub publishes one. Then the app saves settings, disconnects Discord
  cleanly, and starts the installer.
- Network errors, rate limits, bad responses, and failed downloads are logged
  at debug level and never raise into the window. The app tries again on the
  next cycle.
- Headless modes (`--diag`, `--smoke-quit-ms`, `--ui-probe`) skip update checks
  so tests never touch the network.

## Data files

User data lives in `%LOCALAPPDATA%\Custom Discord RPCs`:

- `presets.json` - your presets (schema version 4). Every preset, built-ins
  included, stores editable detection rules: `source_type` (`desktop`,
  `website`, `either`), `app_paths` and `website_urls` arrays. `app_path`
  and `website_url` mirror the first entries for compatibility.
- `settings.json` - written when you click **Save Settings** and after an update
  check (to store `last_update_check`; schema version 2). It holds the
  `check_for_updates` toggle (default on).
- `pairing.key` - the per-install secret for the browser helper.
- `logs\app.log` - rotating log: 1 MB, three backups, timestamps, levels, and
  module names.
- `diag-report.txt` - written by `--diag` when the data folder exists.

## Recovery, upgrades, and crashes

- Corrupt configs self-heal. On startup each file is validated. If a file is
  damaged (empty, invalid JSON, wrong types, truncated, bad key length or
  encoding), it is renamed to `<name>.corrupt-<timestamp>`, safe defaults are
  written, and the app shows a recovery dialog and keeps starting.
- Upgrades migrate automatically. A 0.1.0 data folder (flat `settings.json`,
  `presets.json` version 1) upgrades to the current schema on first start,
  keeps your presets and settings, and leaves a backup next to each file
  (`settings.json.v0.1.bak`, `presets.json.v1.bak`). A version 2
  `presets.json` upgrades to version 4 the same way: built-ins get their
  bundled editable rules where the old file used `source_type: "builtin"` or
  left rule fields blank, existing edits are kept, and the previous file is
  saved as `presets.json.v2.bak`. Version 3 upgrades to version 4 with
  `presets.json.v3.bak`; its single app and website values become one-entry
  arrays without changing existing names or artwork.
- The engine evaluates enabled presets in list order on every tick. The first
  preset whose rule matches (desktop process, open website tab, or either)
  wins. Timer state is kept per preset (`preset:<id>`), and a 4 s hold keeps
  the current preset through short trigger dropouts. Paused clears the
  selection while detection and timers keep running.
- Unhandled errors never fail silently. Exceptions in Tk callbacks, worker
  threads, and the main thread are logged with the full traceback, and the app
  shows an error dialog ("Something went wrong - details were saved to the
  log") with **Open logs folder**. The tray icon shows a notification too.

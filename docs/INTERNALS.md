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

## Data files

User data lives in `%LOCALAPPDATA%\Custom Discord RPCs`:

- `presets.json` - your presets (schema version 2).
- `settings.json` - written when you click **Save Settings** (schema version 2).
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
  (`settings.json.v0.1.bak`, `presets.json.v1.bak`).
- Unhandled errors never fail silently. Exceptions in Tk callbacks, worker
  threads, and the main thread are logged with the full traceback, and the app
  shows an error dialog ("Something went wrong - details were saved to the
  log") with **Open logs folder**. The tray icon shows a notification too.

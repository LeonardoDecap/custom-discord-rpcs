# Bugs fixed during the 1.0.0 hardening work

Bugs found beyond the planned task list, with the fix and the regression test.

## 1. Discord IPC was never found on Python 3.13 / Windows 11

**Symptom:** Discord desktop was running and signed in, the `discord-ipc-0`
pipe existed, but the app stayed on "Waiting for Discord" and `--diag` failed
the handshake with `DiscordNotFound: Could not find Discord installed and
running on this machine`.

**Cause:** pypresence 4.6.2 looks for pipes by scanning `\\?\pipe` and calling
`open()` on each entry. On this Python/Windows combination the scan finds the
entries but `os.path.exists()` returns false and `open("\\?\pipe\discord-ipc-0")`
raises `WinError 22`. `get_ipc_path()` therefore returns `None`.

**Fix:** `files/presence.py` adds `find_ipc_pipe()`, which probes
`\\.\pipe\discord-ipc-0..9` with `WaitNamedPipeW`, and points pypresence's
handshake at it (`_use_own_ipc_lookup()`, pinned `pypresence==4.6.2`).
`files/diag.py` uses the same lookup.

**Test:** `tests/test_hardening.py` -> `IpcLookupTests`.
**Live check:** `--diag` on the build machine: `[PASS] discord-ipc handshake
succeeded` with real Discord desktop running.

## 2. Bearer tokens leaked past the redaction filter

**Symptom:** a logged `Authorization: Bearer <token>` line became
`Authorization: [redacted] <token>`; the token itself stayed in the log.

**Cause:** the header regex stopped at the first space.

**Fix:** the header regex now consumes an optional `Bearer` / `Basic` / `Token`
scheme and the value after it.

**Test:** `tests/test_applog.py` ->
`test_tab_titles_urls_headers_and_hex_secrets_are_redacted`.

## 3. Startup and worker failures were not wired into logging or recovery

**Symptom:** `main()` used the plain `load_*` functions and never called
`configure_logging` or the exception hooks. A damaged config ended in a message
box and exit 1 with no log entry. Under `pythonw.exe` an unhandled error in a
thread or Tk callback disappeared. The recovery dialog and `applog` module were
present but unused.

**Fix:** `main()` now configures logging first, installs `sys.excepthook` and
`threading.excepthook`, loads every config through `load_or_recover_*`, passes
pending recovery events to the window, and redirects later main-thread and
worker-thread crashes to the window's error dialog.

**Test:** `tests/test_applog.py` (`ExceptionHookTests`, including a real Tk
callback), `tests/test_recovery.py`, and
`tests/test_ui_smoke.py` -> `test_corrupt_config_self_heals_on_real_start`.

## 4. Window and dialogs only knew about the primary monitor

**Symptom:** placement used `winfo_screenwidth()/winfo_screenheight()` and
clamped to `0..screen`. On a multi-monitor setup with negative coordinates or
a monitor above the primary, a window or dialog could be placed fully
off-screen. There was no DPI manifest for the bundled exe.

**Fix:** `files/windowing.py` adds `list_monitors()` (real work areas through
`EnumDisplayMonitors`) and pure `clamp_rect()` / `centered_rect()` helpers.
The main window and dialogs use them. `files/assets/app.manifest` declares
PerMonitorV2 DPI awareness and is embedded in the exe.

**Test:** `tests/test_hardening.py` -> `WindowingTests`.

## 5. Sign-in entry pointed at Run.vbs in a packaged build

**Symptom:** the "Launch on Windows sign-in" feature and the installer's
startup task would register `wscript.exe "...\Run.vbs"`, which does not exist
next to a PyInstaller exe.

**Fix:** `files/startup.py` registers `"<exe>" --startup` when `sys.frozen` is
set and keeps `Run.vbs` for the dev tree. `files/paths.py` gains frozen-aware
`files_dir()`, `bundle_root()`, `app_root()`.

**Test:** `tests/test_hardening.py` -> `StartupRegistryTests`,
`FrozenPathTests`.

## 6. Startup registry errors were raw OSErrors and not logged

**Symptom:** a denied or locked `HKCU\...\Run` write raised a bare
`PermissionError`; callers showed the raw text and nothing was logged.

**Fix:** `set_startup()` and `startup_command()` wrap registry failures in
`StartupError` with a readable message and log the failure.

**Test:** `tests/test_hardening.py` -> `StartupRegistryTests`.

## 7. Tray icon failures were silent

**Symptom:** if `Shell_NotifyIconW` failed (Explorer not ready at sign-in),
nothing was logged; Explorer restarts were invisible in the log.

**Fix:** `tray.py` logs icon add (with a one-time retry warning), removal, and
`TaskbarCreated` restores.

**Test:** `tests/test_tray.py` (lifecycle still passes) and the runtime log
check in `tests/test_ui_smoke.py`.

## Note: caught during this work, fixed before release

- The first version of the `--diag` check used `storage.load_presets()` to find
  an Application ID, which seeded `presets.json` in a folder that should stay
  read-only. `_default_application_id()` now reads the file directly and
  falls back to the bundled defaults without writing. Covered by
  `tests/test_diag.py` -> `test_all_steps_pass_with_fake_discord_and_real_bridge`.
- The frozen DPI call reported "system" when the manifest had already set
  PerMonitorV2. `enable_dpi_awareness()` now reports the manifest mode.

# Bugs fixed in 1.0.1

Report: the app showed `Connected · Sharing Fortnite` but the activity was not
visible in Sunbird or in the normal Discord app.

## 8. Reconnect loop against the new Discord client and Sunbird

**Symptom:** the app log showed `TimeoutError`, `DiscordError`, and `PipeClosed`
after reconnects, the timer reset, and the activity never stayed set.

**Cause:** three separate limits. The handshake was capped at 3 s, but the new
Discord desktop client and Sunbird can take about 30 s to answer READY after
two quick connections. Only `discord-ipc-0` was tried. And `_pipe_exists()`
treated `ERROR_PIPE_BUSY` (231) as "no pipe", which the single-instance
Phoenix pipes can return.

**Fix:** `files/presence.py`: `HANDSHAKE_TIMEOUT = 40`, `CONNECTION_TIMEOUT = 5`,
`RESPONSE_TIMEOUT = 8`; `ipc_pipe_candidates()` lists every existing pipe and
`PypresenceClient` tries each one until a handshake succeeds;
`_pipe_exists()` accepts `ERROR_PIPE_BUSY` as present.

**Test:** `tests/test_hardening.py` -> `test_ipc_pipe_candidates_keep_index_order`,
`test_client_tries_every_pipe_when_the_first_handshake_fails`.
**Live check:** Sunbird running: the real worker connected in 0.6 s and Sunbird
(libdiscord) acknowledged `SET_ACTIVITY` for application `1578202618239393863`
with name, details, state, and timestamps. A fake pipe with a 31 s delayed
READY also connected and acknowledged the update.

## 9. Presence and timer flickered on one missing tab report

**Symptom:** one browser-helper report without the game tab cleared the
presence, closed the connection, and reset the timer; the app reconnected a
second later.

**Fix:** `files/engine.py` keeps the last match for `HOLD_SECONDS = 4` while
nothing else matches. A longer loss clears the presence and resets the timer,
as before. Roblox without Lyre still clears at once.

**Test:** `tests/test_engine.py` -> `test_short_dropout_keeps_fortnite_presence_and_timer`,
`test_roblox_without_lyre_clears_without_holding`.

## 10. Connecting state was invisible and Quit could freeze

**Symptom:** while a slow handshake ran, the window showed the previous status
(or "Starting" on the first connect). Closing the app waited for the
handshake to finish on the window thread.

**Fix:** `files/runtime.py` overlays the worker's current state (engine result
and `PresenceRuntime.discord`) on `snapshot()`, so `Waiting for Discord` /
`Reconnecting` shows during the handshake. `PypresenceClient` registers its
handshake task; `PresenceRuntime.cancel_connect()` (called by
`RuntimeService.shutdown()` before the join) cancels it, and a cancelled
handshake raises `ConnectionAbortedError` without trying more pipes.

**Test:** `tests/test_runtime.py` -> `test_snapshot_shows_connecting_state_during_slow_handshake`;
`tests/test_hardening.py` -> `test_cancel_handshake_returns_at_once_and_skips_other_pipes`.

## 11. No hint that Discord itself can hide the activity

**Symptom:** the app said `Connected` while the profile showed nothing. The
tested account had status `Invisible` and Activity Privacy "Display current
activity as a status message" off. Discord acknowledges `SET_ACTIVITY` first
and filters the activity afterwards.

**Fix:** the Overview connection card (`files/ui_pages.py`) and the How-to
dialog step (`files/ui_dialogs.py`) now say to check Activity Privacy and the
account status; README troubleshooting has the full setting path. If several
accounts are signed in, the first pipe that answers is used; the README says
so.

**Live check:** on the build machine, Sunbird exposed `discord-ipc-0` for one
account and `discord-ipc-1` for the other; both accounts were set to
`Invisible` when checked, so the activity stayed hidden on the Discord side.

# Bugs fixed in 1.0.2

Report: the app said `Discord not connected` ("The Discord desktop app isn't
running") while Discord desktop was open.

## 12. Idle state never checked for a running Discord

**Symptom:** Discord desktop was open, the app window was on Overview, and
the card and footer said `Discord not connected` / "The Discord desktop app
isn't running, so the RPC pipe can't open yet". The log showed no connection
attempt after the app started at 14:31:00. Only the Lyre overlay was running,
so no preset matched.

**Cause:** `PresenceRuntime.tick()` only looked for Discord when a preset was
active. With no match it set `discord = "Disconnected"` unconditionally, and
the UI maps `Disconnected` to "Discord isn't running".

**Fix:** With no active preset (and not paused), `PresenceRuntime.tick()` calls
a probe (`discord_pipes_present()`, default `ipc_pipe_candidates()`) and sets
the new state `Ready` when a pipe exists. No handshake is sent while idle.
`RuntimeService` accepts an injectable `discord_probe` for tests. The footer
shows `Discord ready - Nothing shared`, the Overview card shows `Discord ready`
with "Discord is running. Sharing starts when a preset matches.", and the
Home/Overview helpers and "Open Discord when it isn't running" treat `Ready`
like an open Discord. `Ready` with an active preset shows `Connecting`.

**Test:** `tests/test_presence.py` -> `test_idle_reports_ready_when_discord_pipe_exists`,
`test_ready_idle_connects_when_a_preset_matches`;
`tests/test_runtime.py` -> `test_idle_with_discord_open_reports_ready_not_disconnected`;
`tests/test_home_state.py` -> `test_ready_when_discord_is_open_and_idle`,
`test_ready_no_preset_shows_idle_and_ready_card`, `ConnectionCardTests`.
**Live check:** with Discord desktop running and nothing matching, the real
`RuntimeService` worker reported `discord=Ready`, `preset=None`, zero
handshakes, and the real Overview card and footer functions returned
"Discord ready".

# Fixed after the 1.0.2 release (Desktop shortcut)

## 13. Desktop shortcut started the dev launcher, not the compiled app

**Symptom:** the desktop shortcut `Custom Discord RPCs.lnk` opened `Run.vbs`
in the source checkout. It depended on the dev Python environment and did not
start the compiled app.

**Fix:** the shortcut now targets
`dist\Custom Discord RPCs\Custom Discord RPCs.exe`, uses that folder as its
working directory, uses the exe icon (index 0), and has the description
"Custom Discord Rich Presence Manager". Arguments stay empty and the window
style stays normal. No app code changed; `scripts\Create-Desktop-Shortcut.ps1`
creates the same shortcut for a built exe. The original shortcut is saved as
`Custom Discord RPCs.original.lnk.bak` in the Codex task folder
`Documents\Codex\2026-12-25\task-audit-and-repair-desktop-shortcut\work\`.

**Check:** the saved shortcut was read back with `WScript.Shell`: target,
working directory, icon location, description, arguments, and window style
all match. The icon was compared with the exe icon at 16 and 32 pixels. The
shortcut itself was not launched during the check.

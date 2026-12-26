# Troubleshooting

## Self-check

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

## Common fixes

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

## Command-line options

`--data-dir PATH` (use another data folder), `--port N` (bridge port, 0 picks a
free port), `--no-bridge`, `--diag`, `--minimized`, `--startup`.

The connection states and retry timings behind these messages are in
[INTERNALS.md](INTERNALS.md).

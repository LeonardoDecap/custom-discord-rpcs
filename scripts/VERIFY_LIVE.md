# Live verification checklist

Automated tests use a fake Discord client and a simulated bridge. They cannot
prove what happens against real Discord, a real browser, or a clean Windows
install. Use this checklist on a real desktop and record the result of each
step.

Result tracking:

| Area | Tester | Date | Pass / Fail | Notes |
|---|---|---|---|---|
| Real Discord desktop IPC | | | | |
| Unpacked MV3 extension (Chrome) | | | | |
| Unpacked MV3 extension (Edge) | | | | |
| Unpacked MV3 extension (Brave) | | | | |
| Tray status icon and updates | | | | |
| Clean Windows VM install | | | | |

## 0. Prepare

1. Install the build: run `Custom-Discord-RPCs-Setup-1.3.0.exe` (or, for a dev
   checkout, run `Setup.bat` once, then `Run.vbs`).
2. Confirm the app opens to **Overview** and the status bar shows Discord state.
3. Open **Settings > Advanced** and confirm the **Open logs folder** button
   opens `%LOCALAPPDATA%\Custom Discord RPCs\logs`.
4. Open **Browser Helper** in the main left rail and confirm it is its own page with
   a globe icon beside Overview, Presets, and Settings, the relay status is visible, and **Open
   Browser Helper** opens the dialog. Confirm **Advanced** no longer contains
   the helper.
5. Open **Presets**, select a built-in such as **Fortnite**, and confirm
   **Detection Information** is editable (Website selected with the Xbox URL;
   switch to Desktop app/Either to see the executable field and Browse). Check
   that the `BUILT-IN` badge fits in the header and Application ID field.
6. Edit a built-in rule, **Save**, and restart the app. Expected: the edited
   rule persists (for example point Fortnite at
   `https://example.com/fortnite` and open that page with the helper paired).

## 1. Real Discord desktop IPC

Prerequisite: Discord **desktop** app installed and signed in. The browser
version has no IPC pipe.

1. Run `"Custom Discord RPCs.exe" --diag` (dev: `.venv\Scripts\python.exe files\app.py --diag`).
   Expected: all five lines `[PASS]`, exit code 0, and
   `%LOCALAPPDATA%\Custom Discord RPCs\diag-report.txt` written.
   - If `discord-pipe` fails: Discord desktop is not running.
   - If `discord-ipc` fails: restart Discord and run `--diag` again.
2. With the app open and no matching game, confirm the footer says
   `Discord ready - Nothing shared` while Discord is open, and
   `Discord not connected` after Discord is closed (nothing is shown in
   Discord).
3. Start a preset trigger. Easiest: enable the bundled **Minecraft (test
   preset)** (`Either`, `Minecraft.exe`), or run `Minecraft.exe` / open
   `https://minecraft.net/` with the browser helper paired.
   Expected: footer shows `Discord connected - Sharing ...`, and your Discord
   profile shows the activity with the correct artwork, details, state, and
   elapsed timer.
4. Confirm the timer keeps counting and does not reset on the 30 s refresh.
5. Close Discord while the app stays open.
   Expected: within about a second the footer shows `Reconnecting`; the
   selected preset and timer are kept.
6. Start Discord desktop again and wait for it to sign in.
   Expected: presence returns within a few seconds (the new Discord desktop
   client can take about 30 s to answer after quick reconnects) with the same
   elapsed timer.
7. Click **Pause**. Expected: activity disappears from Discord; the footer shows
   paused. Click **Resume**. Expected: activity returns with the same timer.
8. Click **Quit**. Expected: activity disappears from Discord, the tray icon is
   gone, and `app.log` ends with `Application exited`.
9. Hide the window to the tray (close button with "Close button minimizes to
   tray" on), restart Discord, then restore the window from the tray.
   Expected: presence reconnects while hidden; the tray icon and window still
   respond.
10. Open the log and confirm it has no pairing key, no tab URL, and no tab
    title.

Record: pass/fail and any `publication_error` value shown in the footer.

## 2. Unpacked MV3 extension in Chrome / Edge / Brave

Repeat for each browser you support.

1. In the app: **Settings > Browser Helper > Open Browser Helper** (or the
   `?` rail button > browser helper section). Click **Copy key**.
   Confirm the key is never shown on screen.
2. Open the browser extension page:
   - Chrome: `chrome://extensions`
   - Edge: `edge://extensions`
   - Brave: `brave://extensions`
3. Enable **Developer mode**.
4. Click **Load unpacked** and select the extension folder:
   - Installed app: the folder opened by **Open extension folder** in the app
     (`_internal\extension` inside the install folder).
   - Dev checkout: `files\extension`.
5. Pin **Custom Discord RPCs Browser Helper** to the toolbar. Open its popup,
   paste the key, click **Save** (or press Enter).
   Expected: badge `ON` and "Local app: Connected - Reporting N open http/https
   tab(s)".
6. In the same browser, open `https://minecraft.net/` with the test preset
   enabled. Expected: the app matches the Website source and shows the preset.
7. Close the tab. Expected: the website match clears after the short hold
   window (about 4 s) on the next tab update, or within the bridge timeout
   (75 s) if no update arrives.
8. In the popup click **Clear**, then try a bad key (`0000`).
   Expected: no badge on the toolbar icon (empty, not `!`), error text in the
   popup, and `app.log` shows a 403 rejection with no key value.
9. Check `app.log`: no key, no tab URL, no tab title anywhere.
10. The extension never updates itself. After you install a new app build,
    click **Reload** on the extension card in the extensions page. Expected:
    the badge shows `ON` again and the saved pairing key is still there.

Record: browser version, pass/fail per step.

## 3. Tray status icon and updates

1. With Discord desktop open, the app open, and the extension paired, look at
   the tray icon. Expected: green version of the app icon. Hover it: tooltip
   `Custom Discord RPCs — everything connected`.
2. Close the browser (or unpair the extension). Expected: the icon stays green
   for about 3 minutes, then returns to the normal app icon. No notification,
   no warning badge. Tooltip: `waiting for extension`.
3. Close Discord. Expected: the icon returns to the normal app icon right away
   and the tooltip names Discord. Restart Discord: the icon turns green again
   when Discord reconnects and the extension heartbeats.
4. Open **Settings > Updates**. Expected: only if a newer release exists, the
   status shows `Version X is available` with **Update now**, and the tray
   shows one notification. Without clicking, confirm nothing downloads (no
   `CustomDiscordRPCs-update-*` folder in `%TEMP%`).
5. Click **Check for updates**. Expected: `Checking...`, then the result. In
   `app.log` (debug level) there is at most one update check per 24 hours for
   automatic checks.
6. Turn **Check for updates automatically** off and **Save Settings**. Restart
   the app and confirm the check does not run.
7. Optional, when a newer release exists: click **Update now**. Expected: the
   app closes cleanly (activity clears from Discord), the Setup wizard opens,
   and the new version starts. Nothing restarts while a preset is active
   without the click.

Record: pass/fail per step, and the `app.log` lines for update checks
(debug level).

## 4. Clean Windows VM install

Follow `docs/CLEAN_VM_CHECKLIST.md` on a fresh Windows 10/11 x64 virtual
machine with no Python installed. Record pass/fail and screenshots of any
failure.

## 5. Signing and SmartScreen

1. On a downloaded copy (not a local build), confirm the expected SmartScreen
   prompt for an unsigned build: "Windows protected your PC" > **More info** >
   **Run anyway**.
2. If a code-signing certificate is available, sign the exe and the installer,
   then confirm `signtool verify /pa /v` succeeds and the UAC/SmartScreen
   publisher shows the certificate subject.

## Sign-off

- [ ] All automated tests green on the release commit.
- [ ] `--diag` all PASS on a real Discord desktop.
- [ ] At least Chrome verified with the unpacked extension.
- [ ] Clean VM install, uninstall with "keep data", and uninstall with
      "delete data" verified.
- [ ] `CHANGELOG.md`, `README.md` and the release notes match the build.

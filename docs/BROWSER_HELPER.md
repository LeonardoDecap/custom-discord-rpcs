# Browser helper

The optional browser helper lets presets match open website tabs in Chrome,
Edge, or Brave. Desktop-app detection works without it.

## Setup

1. In the app, open **Settings > Advanced > Browser Helper > Open Browser
   Helper**.
2. Click **Open extension folder**. In your browser, open the extensions page
   (`chrome://extensions`, `edge://extensions`, or `brave://extensions`), turn
   on **Developer mode**, click **Load unpacked**, and select that folder.
3. Back in the dialog, click **Copy key**. The key is never shown on screen.
4. Open the extension popup, paste the key, and click **Save**. The badge shows
   `ON` and the popup shows "Reporting N open http/https tab(s)".

## What the extension does

The extension asks for `tabs`, `storage`, and `alarms`, plus host access to
`http://127.0.0.1/*`. It has no content scripts. It keeps only the pairing key
in extension storage; open http/https tab URLs and titles are read in memory
and posted with the key to `127.0.0.1:18766`. Stale snapshots expire after
75 seconds.

Every minute the extension also sends a small authenticated ping to
`127.0.0.1:18766/ping`. The ping has no tab data and does not change the open-tab
list. The app uses the last authenticated message (tab update or ping) to
decide whether the extension is connected: the tray icon turns green only when
Discord, the bridge, and an extension message within the last 3 minutes all
line up. If the app was closed when the browser started, the ping makes the
extension send its tabs again as soon as the app is back.

When the app is not reachable or the key is wrong, the toolbar badge is empty
(no `!` badge); the popup shows the error. The badge shows `ON` while
connected.

**Clear** in the popup unpairs the extension. If `pairing.key` is reset, copy
the key again and paste it into the popup. If pairing still fails, see
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Updating the extension

The extension is loaded unpacked, so the app cannot update it. After you
install a new app version, open the extensions page (`chrome://extensions`,
`edge://extensions`, or `brave://extensions`) and click **Reload** on the
Custom Discord RPCs card. The saved pairing key is kept. If you remove the
extension and load it again, paste the key once more.

The bridge only listens on `127.0.0.1`. Its checks and the log redaction rules
are in [INTERNALS.md](INTERNALS.md).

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

**Clear** in the popup unpairs the extension. If `pairing.key` is reset, copy
the key again and paste it into the popup. If pairing still fails, see
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).

The bridge only listens on `127.0.0.1`. Its checks and the log redaction rules
are in [INTERNALS.md](INTERNALS.md).

# User guide

## The window

- **Overview:** connection card, **Presets at a glance** list with reorder
  arrows, **Live Preview** popout that mirrors what friends see, **Test
  Detection**, and **Open Presets**. A `DRAFT` badge marks unsaved edits.
- **Presets:** compact cards on the left and an editor on the right with
  **Basic Information**, **Discord Integration**, and **Detection
  Information**. Built-in presets can switch between `Default` (locked app ID
  and artwork) and `Custom`. `Save` and `Test Detection` stay at the bottom.
  List order is priority for custom presets. Presets without local artwork
  show a monogram tile.
- **Settings:** **General** (launch on Windows sign-in, start minimized to
  tray, close button minimizes to tray, notify when a preset activates),
  **Discord** (reconnect automatically, open Discord when it is not running),
  **Appearance** (Dark / Light / System), **Advanced** (config location,
  data folder with **Open folder**, logs folder with **Open logs folder**,
  browser helper status with **Open Browser Helper**, **Reset all settings**,
  **Uninstall app**), and **Updates** (automatic update checks, update
  status, **Check for updates**, **Update now**).
- **Footer:** a live status pill (for example `Discord connected · Sharing
  Fortnite`), **Pause / Resume**, and **Quit**. Pause clears presence and keeps
  timers; Resume reconnects with the same timer. Quit clears presence, stops
  the worker and bridge, and exits.
- **Tray:** left-click restores the window; right-click gives Open,
  Pause/Resume, and Quit. The tray icon turns green when everything is
  connected; see [Tray status icon and updates](#tray-status-icon-and-updates).
- **Keyboard and mouse:** `Tab` / `Shift+Tab` move focus, `Enter` or `Space`
  activates the focused control, `Enter` in a preset field saves, `Esc`
  closes a dialog. The mouse wheel scrolls long pages. The window opens
  centered at 1500x860 (shrunk to fit the monitor) with a minimum of
  1180x740.

## Status and testing

- With Discord open and no preset active, the footer shows `Discord ready ·
  Nothing shared`. When a preset matches, it changes to `Connected · Sharing
  <preset>`.
- To test without a game: **Presets > Minecraft (test preset)**, turn
  **Enabled** on, **Save**, then run `Minecraft.exe` or open
  `https://minecraft.net/` with the browser helper paired.
- To make your own preset: **+ Add Preset**, fill in the name, Discord
  Application ID, and trigger (desktop app, website, or either), then **Save**.
  Use **Test Detection** to check the trigger before saving.
- Custom presets need a Discord Application ID with artwork. The **Connect
  Rich Presence** dialog (`?` in the left rail) explains the four one-time
  steps and opens the Discord Developer Portal.

## Tray status icon and updates

- The tray icon turns green only when all three are true: Discord IPC is
  connected, the local bridge is running, and the browser extension sent a
  message in the last 3 minutes. The extension pings the app once a minute, so
  the icon stays green while the browser is open.
- When anything drops, the icon goes back to the normal app icon. There is no
  red or yellow icon, no warning badge, and no notification for these
  switches. Hover the tray icon to see the detail, for example
  `Custom Discord RPCs — waiting for Discord / extension` or
  `Custom Discord RPCs — everything connected`.
- **Settings > Updates** checks GitHub Releases once at startup and then at
  most once every 24 hours. You can turn this off, or click **Check for
  updates** to check right away.
- When a newer version exists, a tray notification appears and Settings shows
  the new version with **Update now**. Nothing downloads or installs until you
  click **Update now**. The app then downloads the installer from this
  project's GitHub release, closes cleanly, and starts the installer.
- The browser extension is not updated by the app. Reload it by hand after an
  app update (see [BROWSER_HELPER.md](BROWSER_HELPER.md)).

## Reset and uninstall

- **Settings > General > Reset all settings** restores settings defaults and
  brings back any deleted built-in presets.
- **Uninstall app** on the Settings page removes local data and turns off
  launch on sign-in.
- You can also uninstall from **Settings > Apps > Installed apps** (or Apps &
  features). The uninstaller asks whether to keep your data folder. A silent
  uninstall (`unins000.exe /VERYSILENT`) keeps the data folder.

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

# Discord RPCs

Custom Discord Rich Presence for Windows. Pick a game or a website, and the
app shows it on your Discord profile through the Discord desktop app. It needs
no bot token and no Discord login. It ships with built-in presets for Fortnite
and Roblox, plus a test preset, and you can add your own.

## Download and install

1. Download the latest installer from the [Releases page](https://github.com/LeonardoDecap/discord-rpcs/releases/latest).
2. Run it. It installs for your user only, with no admin prompt and no Python
   needed.
3. Open **Discord RPCs** from the Start Menu.

You need Windows 10 or 11 (64-bit) and the Discord desktop app. The build is
unsigned, so Windows SmartScreen may warn you. Click **More info > Run
anyway**.

Upgrading from Custom Discord RPCs keeps your existing presets, settings, and
browser pairing. The installer updates the same program folder; your data
remains in `%LOCALAPPDATA%\Custom Discord RPCs`.

## Quick start

1. Open Discord desktop and sign in. Rich Presence doesn't work with Discord
   in a browser.
2. Open the app and pick a preset on the **Presets** page, or click **+ Add
   Preset** to make your own. Turn on **Enabled** and click **Save**.
3. Start the game or open the site that the preset watches. Your Discord
   profile shows the activity while it matches.

To try it without a game, turn on **Minecraft (test preset)**, click **Save**,
then run `Minecraft.exe` or open `https://minecraft.net/` in a paired browser.

Website detection is optional and needs the browser helper extension for
Chrome, Edge, or Brave. Setup steps are in
[docs/BROWSER_HELPER.md](docs/BROWSER_HELPER.md).

The tray icon turns green when Discord, the browser helper, and the extension
are all connected. It stays the normal icon otherwise.

The app checks GitHub for a new version once a day and shows it in **Settings
> Updates**. Nothing installs until you click **Update now**. The unpacked
browser extension does not update itself: reload it in `chrome://extensions`
after an app update.

## Links

- [Changelog](CHANGELOG.md) - what changed in each release.
- [Docs](docs/) - user guide, presets, browser helper, troubleshooting, how it
  works, verification, and development.
- [Issues](https://github.com/LeonardoDecap/discord-rpcs/issues) - bug
  reports and feature requests.

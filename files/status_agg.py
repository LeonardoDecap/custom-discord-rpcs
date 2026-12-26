"""Aggregate the health signals for the tray status icon.

The tray icon turns green only when all three are true:
- Discord IPC is connected (the pypresence handshake is alive).
- The local browser bridge is running.
- The browser extension sent an authenticated message in the last 3 minutes
  (tab update or heartbeat ping).

When any signal drops, the icon goes back to the normal app icon. There is no
warning badge and no notification for these flips.

This app runs 24/7, so this module has no threads, timers, or polling loops.
The worker evaluates it on its existing tick. Transitions are logged at debug
level only.
"""
from __future__ import annotations

import applog
from paths import APP_NAME, EXTENSION_TIMEOUT_SECONDS

log = applog.get_logger("status")


class StatusAggregator:
    """Combine Discord, bridge, and extension health into one tray status."""

    def __init__(self, extension_timeout: float = EXTENSION_TIMEOUT_SECONDS, name: str = APP_NAME):
        self.extension_timeout = float(extension_timeout)
        self.name = name
        self._last_good = None
        self._state = self._build(False, False, False, False)

    def _build(self, discord: bool, bridge: bool, extension: bool, paused: bool) -> dict:
        all_good = bool(discord and bridge and extension)
        missing: list[str] = []
        if not discord:
            missing.append("Discord")
        if not bridge:
            missing.append("bridge")
        if not extension:
            missing.append("extension")
        if all_good:
            tooltip = f"{self.name} \u2014 everything connected"
        elif paused:
            tooltip = f"{self.name} \u2014 paused"
        else:
            tooltip = f"{self.name} \u2014 waiting for " + " / ".join(missing)
        return {
            "discord": bool(discord),
            "bridge": bool(bridge),
            "extension": bool(extension),
            "all_good": all_good,
            "missing": missing,
            "tooltip": tooltip,
            "paused": bool(paused),
        }

    def evaluate(
        self,
        now: float,
        *,
        discord_connected: bool = False,
        bridge_ok: bool = False,
        extension_last_seen: float = 0.0,
        paused: bool = False,
    ) -> dict:
        """Return the combined state for this moment without logging a transition."""
        now = float(now)
        try:
            last = float(extension_last_seen or 0.0)
        except (TypeError, ValueError):
            last = 0.0
        elapsed = now - last
        extension_ok = last > 0.0 and 0.0 <= elapsed < self.extension_timeout
        self._state = self._build(bool(discord_connected), bool(bridge_ok), extension_ok, bool(paused))
        return dict(self._state)

    def update(
        self,
        now: float,
        *,
        discord_connected: bool = False,
        bridge_ok: bool = False,
        extension_last_seen: float = 0.0,
        paused: bool = False,
    ) -> tuple[dict, bool]:
        """Recompute and return (state, changed).

        ``changed`` is True only when the combined green state flips, so callers
        switch the icon on transitions and not on every heartbeat or tick.
        """
        state = self.evaluate(
            now,
            discord_connected=discord_connected,
            bridge_ok=bridge_ok,
            extension_last_seen=extension_last_seen,
            paused=paused,
        )
        changed = state["all_good"] != self._last_good
        if changed:
            self._last_good = state["all_good"]
            if state["all_good"]:
                log.debug("Status: all connected")
            else:
                log.debug("Status: not ready (missing: %s)", ", ".join(state["missing"]) or "none")
        state["changed"] = changed
        return state, changed

    @property
    def last_good(self):
        return self._last_good

    @property
    def state(self) -> dict:
        return dict(self._state)

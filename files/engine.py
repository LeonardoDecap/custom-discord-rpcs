"""Preset priority and timer state engine (pure and testable)."""
from __future__ import annotations

from dataclasses import dataclass, field

from detection import (
    LYRE_PROCESS,
    ROBLOX_PROCESS,
    TriggerResult,
    match_preset,
)

FORTNITE_GROUP = "fortnite"
ROBLOX_GROUP = "roblox"
# One browser-helper report can miss a tab for a moment (the page title or URL
# changes while the game loads). Keep the last match for a few seconds so the
# presence, its connection, and its timer do not flicker or reset.
HOLD_SECONDS = 4.0


@dataclass
class Selection:
    preset: dict | None
    application_id: str | None
    start: int | None
    matched_source: str
    reason: str
    game: str
    paused: bool = False
    group_starts: dict[str, int] = field(default_factory=dict)


class Engine:
    """Compute the selected preset and session timers from snapshots.

    One session group is active at a time:
    - Fortnite stream tabs (Fortnite minimal / with Lyre) share one timer.
    - Roblox uses one timer while it runs. Lyre off clears presence but keeps
      the timer; closing Roblox resets it. Fortnite tabs take priority.
    - Each custom preset has its own timer when it is the selected preset.
    - A match that disappears for a moment stays selected for HOLD_SECONDS.
      A longer loss clears the presence and resets the timer.
    """

    def __init__(self, hold_seconds: float = HOLD_SECONDS) -> None:
        self.group_starts: dict[str, int] = {}
        self.hold_seconds = max(0.0, float(hold_seconds))
        self._held: dict | None = None

    def reset(self) -> None:
        self.group_starts.clear()
        self._held = None

    def _advance_timer(self, now: float, session_group: str | None) -> None:
        for group in list(self.group_starts):
            if group != session_group:
                del self.group_starts[group]
        if session_group is not None:
            self.group_starts.setdefault(session_group, int(now))

    def step(
        self,
        now: float,
        presets: list[dict],
        running_processes: set[str] | list[str],
        tabs: list[dict],
        browser_fresh: bool = True,
        paused: bool = False,
    ) -> Selection:
        running = {str(name).casefold() for name in (running_processes or set())}
        tabs = list(tabs or [])
        enabled = [p for p in presets if p.get("enabled")]

        fortnite_presets = [
            p for p in enabled if p.get("kind") in ("fortnite_minimal", "fortnite_lyre")
        ]
        roblox_presets = [p for p in enabled if p.get("kind") == "roblox_lyre"]
        custom_presets = [p for p in enabled if p.get("kind") == "custom"]

        fortnite_result = TriggerResult(False, "", "Fortnite presets are disabled.")
        if fortnite_presets:
            fortnite_result = match_preset(
                fortnite_presets[0], running, tabs, browser_fresh
            )

        roblox_running = ROBLOX_PROCESS in running
        roblox_active = bool(roblox_presets) and roblox_running
        lyre_running = LYRE_PROCESS in running
        custom_results: list[tuple[dict, TriggerResult]] = [
            (preset, match_preset(preset, running, tabs, browser_fresh))
            for preset in custom_presets
        ]
        first_custom: tuple[dict, TriggerResult] | None = next(
            ((preset, result) for preset, result in custom_results if result.matched),
            None,
        )

        chosen: dict | None = None
        matched_source = ""
        reason = ""
        game = "None"
        session_group: str | None = None
        roblox_note = ""

        # 1. Fortnite has priority over Roblox and custom presets.
        if fortnite_presets and fortnite_result.matched:
            session_group = FORTNITE_GROUP
            game = "Fortnite"
            wanted_kind = "fortnite_lyre" if lyre_running else "fortnite_minimal"
            chosen = next(
                (p for p in fortnite_presets if p.get("kind") == wanted_kind),
                fortnite_presets[0],
            )
            matched_source = fortnite_result.source_label
            reason = "Lyre.exe is running." if lyre_running else "Lyre.exe is not running."
        # 2. Roblox publishes its custom preset only while Lyre also runs.
        elif roblox_active and lyre_running:
            session_group = ROBLOX_GROUP
            game = "Roblox"
            chosen = roblox_presets[0]
            matched_source = "Desktop app: RobloxPlayerBeta.exe + Lyre.exe"
        # 3. Custom presets in list order.
        elif first_custom is not None:
            preset, result = first_custom
            session_group = "custom:" + preset["id"]
            game = str(preset.get("name", "Custom"))
            chosen = preset
            matched_source = result.source_label
        # 4. Roblox without Lyre: no custom presence, but keep the Roblox timer.
        elif roblox_active:
            session_group = ROBLOX_GROUP
            game = "Roblox"
            roblox_note = (
                "RobloxPlayerBeta.exe is running, but Lyre.exe is not running. "
                "No custom Roblox presence is shown without Lyre."
            )

        held_match = False
        if paused:
            self._held = None
        elif chosen is None:
            if session_group is None and not roblox_note and self._held is not None:
                held = self._held
                if now - held["at"] <= self.hold_seconds:
                    # Use the current version of the preset, in case it was edited.
                    kept = next(
                        (
                            p
                            for p in enabled
                            if p.get("id") == held["preset"].get("id")
                            and p.get("kind") == held["preset"].get("kind")
                        ),
                        None,
                    )
                    if kept is not None:
                        chosen = kept
                        session_group = held["session_group"]
                        matched_source = held["matched_source"]
                        reason = held["reason"]
                        game = (
                            str(kept.get("name") or "Custom")
                            if kept.get("kind") == "custom"
                            else held["game"]
                        )
                        held_match = True
                    else:
                        self._held = None
                else:
                    self._held = None
            else:
                self._held = None
        if chosen is not None and session_group is not None and not paused and not held_match:
            # Only a real match refreshes the hold time; a held match must expire.
            self._held = {
                "preset": chosen,
                "session_group": session_group,
                "matched_source": matched_source,
                "reason": reason,
                "game": game,
                "at": float(now),
            }

        self._advance_timer(now, session_group)

        if paused:
            return Selection(
                preset=None,
                application_id=None,
                start=None,
                matched_source="",
                reason="Paused. Presence is cleared; detection and timers keep running.",
                game="None",
                paused=True,
                group_starts=dict(self.group_starts),
            )

        if chosen is not None and session_group is not None:
            return Selection(
                preset=chosen,
                application_id=str(chosen.get("application_id") or ""),
                start=self.group_starts.get(session_group),
                matched_source=matched_source,
                reason=reason,
                game=game,
                group_starts=dict(self.group_starts),
            )

        # Nothing selected: explain the most useful reason.
        if roblox_note:
            no_match_reason = roblox_note
        elif not browser_fresh and any(
            p.get("kind") == "custom" and p.get("source_type") in ("website", "either")
            for p in enabled
        ):
            no_match_reason = (
                "No enabled preset matched running apps. "
                "The browser helper is not connected, so website rules cannot match."
            )
        elif not enabled:
            no_match_reason = "No presets are enabled."
        else:
            no_match_reason = "No enabled preset matched the running apps or open browser tabs."
        return Selection(
            preset=None,
            application_id=None,
            start=None,
            matched_source="",
            reason=no_match_reason,
            game="None",
            group_starts=dict(self.group_starts),
        )

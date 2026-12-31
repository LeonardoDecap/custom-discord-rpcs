"""Preset priority and timer state engine (pure and testable)."""
from __future__ import annotations

from dataclasses import dataclass, field

from detection import TriggerResult, match_preset

# One browser-helper report can miss a tab for a moment (the page title or URL
# changes while the game loads). Keep the last match for a few seconds so the
# presence, its connection, and its timer do not flicker or reset.
HOLD_SECONDS = 4.0


def preset_group(preset: dict) -> str:
    """Timer key for one preset. Every preset has its own timer."""
    return "preset:" + str(preset.get("id") or "")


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

    - Presets are checked in list order; the first enabled preset whose rule
      matches the running apps or open browser tabs wins.
    - Every preset has its own timer. Switching presets resets the old timer;
      staying on the same preset keeps its start time.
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

        chosen: dict | None = None
        matched_source = ""
        result: TriggerResult | None = None
        for preset in enabled:
            candidate = match_preset(preset, running, tabs, browser_fresh)
            if candidate.matched:
                chosen = preset
                result = candidate
                break

        session_group = preset_group(chosen) if chosen is not None else None
        game = str(chosen.get("name") or "Preset") if chosen is not None else "None"
        if result is not None:
            matched_source = result.source_label

        held_match = False
        if paused:
            self._held = None
        elif chosen is None:
            if self._held is not None:
                held = self._held
                if now - held["at"] <= self.hold_seconds:
                    # Use the current version of the preset, in case it was edited.
                    kept = next(
                        (p for p in enabled if p.get("id") == held["preset"].get("id")),
                        None,
                    )
                    if kept is not None and preset_group(kept) == held["session_group"]:
                        chosen = kept
                        session_group = held["session_group"]
                        matched_source = held["matched_source"]
                        game = str(kept.get("name") or "Preset")
                        held_match = True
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
            active_result = result if not held_match else None
            reason = active_result.reason if active_result is not None else ""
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
        if not enabled:
            no_match_reason = "No presets are enabled."
        elif not browser_fresh and any(
            str(p.get("source_type") or "").strip().lower() in ("website", "either")
            for p in enabled
        ):
            no_match_reason = (
                "No enabled preset matched running apps. "
                "The browser helper is not connected, so website rules cannot match."
            )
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

"""Measure Discord reconnect timing with a simulated Discord IPC pipe.

This script is a local diagnostic. It does not connect to real Discord and it is
not included in the test ZIP. It models the worker thread's tick loop and the
pypresence handshake/update call durations so the "before" and "after" numbers
are directly comparable.

Run: .venv\\Scripts\\python.exe files\\scripts\\measure_reconnect.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "files"
TESTS = ROOT / "tests"
for entry in (FILES, TESTS):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from presence import PresenceRuntime, PypresenceClient  # noqa: E402
import support  # noqa: E402

FORTNITE_XBOX = support.tab(
    "https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2",
    "Fortnite | Xbox Cloud Gaming",
    1,
)
POLL = 0.25


class SimDiscord:
    """Virtual Discord process with launch/close events and IPC call costs."""

    def __init__(
        self,
        *,
        ready: bool = False,
        handshake_ready: float = 0.3,
        handshake_absent: float = 0.02,
        handshake_stall: float | None = None,
        update_cost: float = 0.05,
    ):
        self.t = 0.0
        self.ready = ready
        self.generation = 1 if ready else 0
        self.handshake_ready = handshake_ready
        self.handshake_absent = handshake_absent
        self.handshake_stall = (
            float(getattr(PypresenceClient, "HANDSHAKE_TIMEOUT", 5.0))
            if handshake_stall is None
            else handshake_stall
        )
        self.update_cost = update_cost
        self.events: list[tuple[float, str]] = []
        self.pipe_stalled = False

    def schedule(self, when: float, action: str) -> None:
        self.events.append((when, action))
        self.events.sort()

    def _apply_due(self, limit: float) -> None:
        while self.events and self.events[0][0] <= limit:
            when, action = self.events.pop(0)
            self.t = max(self.t, when)
            if action == "launch":
                self.ready = True
                self.generation += 1
            elif action == "close":
                self.ready = False
                self.generation += 1
            elif action == "stall":
                self.pipe_stalled = True
            elif action == "un-stall":
                self.pipe_stalled = False

    def advance(self, seconds: float) -> None:
        target = self.t + seconds
        self._apply_due(target)
        self.t = max(self.t, target)


class SimClient:
    def __init__(self, application_id: str, discord: SimDiscord):
        self.client_id = str(application_id)
        self.discord = discord
        self.bound_generation = discord.generation
        self.updates: list[dict] = []
        self.cleared = 0
        self.closed = 0
        self.is_alive_calls = 0

    def _connected(self) -> bool:
        return self.discord.ready and self.discord.generation == self.bound_generation

    def is_alive(self) -> bool:
        self.is_alive_calls += 1
        self.discord.advance(0.001)
        return self._connected()

    def update(self, fields: dict) -> dict:
        self.discord.advance(self.discord.update_cost)
        if not self._connected():
            raise ConnectionError("simulated Discord pipe closed")
        self.updates.append(dict(fields))
        return {"name": "Sim App", "application_id": self.client_id}

    def clear(self) -> None:
        self.discord.advance(self.discord.update_cost)
        self.cleared += 1
        if not self._connected():
            raise ConnectionError("simulated Discord pipe closed")

    def close(self) -> None:
        self.discord.advance(0.01)
        self.closed += 1


class SimFactory:
    def __init__(self, discord: SimDiscord):
        self.discord = discord
        self.calls = 0
        self.attempt_times: list[float] = []

    def __call__(self, application_id: str) -> SimClient:
        disc = self.discord
        self.calls += 1
        self.attempt_times.append(round(disc.t, 3))
        if disc.ready and not disc.pipe_stalled:
            disc.advance(disc.handshake_ready)
            return SimClient(application_id, disc)
        if disc.pipe_stalled:
            disc.advance(disc.handshake_stall)
            raise TimeoutError("simulated Discord handshake timeout")
        disc.advance(disc.handshake_absent)
        raise ConnectionError("simulated Discord not running")


def run_loop(factory: SimFactory, runtime: PresenceRuntime, duration: float, presets):
    discord = factory.discord
    t = 0.0
    transitions: list[tuple[float, str]] = []
    last = runtime.discord
    while t <= duration:
        # Time advances inside simulated IPC calls; events are applied in order.
        discord.t = max(discord.t, t)
        discord._apply_due(discord.t)
        start_t = discord.t
        runtime.tick(start_t, presets, set(), [FORTNITE_XBOX], True, False)
        end_t = discord.t
        if runtime.discord != last:
            transitions.append((round(end_t, 3), runtime.discord))
            last = runtime.discord
        t = end_t + POLL if end_t > start_t else start_t + POLL
    return transitions


def first_connected_after(transitions, ready_time):
    for when, state in transitions:
        if state == "Connected" and when >= ready_time:
            return when
    return None


def scenario_start_before_discord(launch_offsets):
    results = []
    for offset in launch_offsets:
        disc = SimDiscord(ready=False)
        factory = SimFactory(disc)
        runtime = PresenceRuntime(client_factory=factory)
        disc.schedule(offset, "launch")
        transitions = run_loop(factory, runtime, offset + 25.0, support.default_presets())
        connected = first_connected_after(transitions, offset)
        results.append(
            {
                "discord_ready_at": offset,
                "connected_at": connected,
                "recovery_seconds": None if connected is None else round(connected - offset, 3),
                "handshake_attempts_at": factory.attempt_times[:8],
                "transitions": transitions,
            }
        )
    return results


def scenario_stalled_pipe(ready_at=6.0):
    disc = SimDiscord(ready=False)
    disc.pipe_stalled = True
    factory = SimFactory(disc)
    runtime = PresenceRuntime(client_factory=factory)
    disc.schedule(6.0, "launch")
    disc.schedule(6.0, "un-stall")
    transitions = run_loop(factory, runtime, ready_at + 25.0, support.default_presets())
    connected = first_connected_after(transitions, ready_at)
    return {
        "discord_ready_at": ready_at,
        "connected_at": connected,
        "recovery_seconds": None if connected is None else round(connected - ready_at, 3),
        "handshake_attempts_at": factory.attempt_times[:8],
        "transitions": transitions,
    }


def scenario_restart_while_active(relaunch_at, close_at=2.0, duration=120.0):
    disc = SimDiscord(ready=True, handshake_stall=3.0)
    factory = SimFactory(disc)
    runtime = PresenceRuntime(client_factory=factory)
    disc.schedule(close_at, "close")
    disc.schedule(relaunch_at, "launch")
    transitions = run_loop(factory, runtime, duration, support.default_presets())
    connected = first_connected_after(transitions, relaunch_at)
    return {
        "discord_closed_at": close_at,
        "discord_ready_again_at": relaunch_at,
        "connected_at": connected,
        "recovery_seconds": None if connected is None else round(connected - relaunch_at, 3),
        "handshake_attempts_at": factory.attempt_times[:12],
        "transitions": transitions,
    }


def main() -> int:
    print("Simulated Discord IPC reconnect measurements (poll=0.25s)")
    print("\n1. RPC starts before Discord (Discord absent at first)")
    for row in scenario_start_before_discord([0.1, 2.5, 5.0, 7.5, 9.9]):
        print(
            f"  ready at {row['discord_ready_at']:>4}s -> connected at {row['connected_at']}s "
            f"(recovery {row['recovery_seconds']}s); attempts={row['handshake_attempts_at']}"
        )
    print("\n2. RPC starts while Discord pipe is open but handshake stalls")
    row = scenario_stalled_pipe()
    print(
        f"  ready at {row['discord_ready_at']}s -> connected at {row['connected_at']}s "
        f"(recovery {row['recovery_seconds']}s); attempts={row['handshake_attempts_at']}"
    )
    print("\n3. Discord restarts while RPC is active")
    for relaunch in (5.0, 25.0, 45.0, 95.0):
        row = scenario_restart_while_active(relaunch)
        print(
            f"  closed at {row['discord_closed_at']}s, ready again at {row['discord_ready_again_at']}s "
            f"-> connected at {row['connected_at']}s (recovery {row['recovery_seconds']}s); "
            f"transitions={row['transitions'][:6]}"
        )
        print(f"      attempts={row['handshake_attempts_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

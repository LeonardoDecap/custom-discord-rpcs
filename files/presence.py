"""Discord local IPC client and presence state machine.

The Discord IPC handshake/close logic is adapted from the original RPC bridge.py
and uses pypresence with a public Application ID only. No bot or user token is
used.

Reconnect behavior:
- A live connection is checked without sending IPC traffic. If Discord closes or
  restarts, the dead pipe is noticed on the next worker tick.
- Failed connects retry quickly with a small backoff (0.5, 1, 2, then 3 s).
  Each retry is cheap when Discord is not running. The worker thread does the
  handshake, so the window stays responsive.
- The handshake wait is long enough for Discord's rate-limited replies. The new
  Discord desktop client and Sunbird can take about 30 s to answer READY after
  two quick connections, so a short cap would keep reconnecting forever.
- Every existing pipe (discord-ipc-0..9) is tried in order, not only the first
  one. One pipe per signed-in account or per client can exist.
- Status shows "Waiting for Discord" for a first connect and "Reconnecting"
  after a lost connection. Temporary failures are never shown as final errors.
- With no active preset the app still checks for a Discord IPC pipe. An open
  Discord app shows "Ready" instead of "Disconnected".
"""
from __future__ import annotations

import ctypes
import json
import os
import threading
import time

import applog
from detection import activity_fields
from engine import Engine, Selection

log = applog.get_logger("presence")
IPC_PIPE_COUNT = 10
ERROR_PIPE_BUSY = 231  # every instance is busy (some pipe servers report this)
ERROR_SEM_TIMEOUT = 121  # pipe exists but every instance is busy


def _pipe_exists(path: str) -> bool:
    """Check a pipe name without taking its only free instance.

    The new Discord desktop client keeps a single listening instance per pipe.
    Opening the pipe to test it (``open()`` / ``os.path.exists()``) fails with
    ERROR_PIPE_BUSY and hides the pipe. ``WaitNamedPipeW`` only looks for a
    free instance; a busy pipe still counts as present because asyncio retries
    ERROR_PIPE_BUSY while connecting.
    """
    if os.name != "nt":
        return False
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.WaitNamedPipeW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint]
        kernel.WaitNamedPipeW.restype = ctypes.c_int
        ctypes.set_last_error(0)
        opened = kernel.WaitNamedPipeW(path, 0)
        error = ctypes.get_last_error()
        return bool(opened) or error in (ERROR_SEM_TIMEOUT, ERROR_PIPE_BUSY)
    except Exception:
        return False


def _pipe_path(index) -> str:
    return rf"\\.\pipe\discord-ipc-{index}"


def ipc_pipe_candidates() -> list[tuple[int, str]]:
    """Return ``(index, path)`` for every Discord IPC pipe that exists, 0 first."""
    candidates: list[tuple[int, str]] = []
    for index in range(IPC_PIPE_COUNT):
        path = _pipe_path(index)
        if _pipe_exists(path):
            candidates.append((index, path))
    return candidates


def discord_pipes_present() -> bool:
    """True when a Discord IPC pipe exists, so Discord desktop is running."""
    return bool(ipc_pipe_candidates())


def find_ipc_pipe(pipe=None) -> str | None:
    r"""Return a usable Discord IPC pipe path (``\\.\pipe\discord-ipc-N``).

    pypresence 4.6.2 scans ``\\?\pipe`` and opens every entry it finds. On
    Python 3.13 / Windows 11 that scan finds nothing (WinError 22), and opening
    a single-instance pipe can report it busy, so the app locates the pipe
    itself and hands the path to pypresence's handshake.
    """
    if pipe is not None:
        path = _pipe_path(pipe)
        return path if _pipe_exists(path) else None
    candidates = ipc_pipe_candidates()
    return candidates[0][1] if candidates else None


def _use_own_ipc_lookup() -> None:
    """Point pypresence's handshake at find_ipc_pipe() (pinned pypresence==4.6.2)."""
    import pypresence.baseclient as baseclient

    baseclient.get_ipc_path = find_ipc_pipe


# Handshakes run on the worker thread. They are registered here so app quit can
# cancel a wait for READY from the window thread instead of freezing the close.
_handshakes_lock = threading.Lock()
_handshakes: set[tuple] = set()
_connect_cancelled = threading.Event()
CANCELLED_MESSAGE = "Discord connection cancelled."


def _reset_cancel() -> None:
    with _handshakes_lock:
        _connect_cancelled.clear()


def _register_handshake(loop, task) -> bool:
    with _handshakes_lock:
        if _connect_cancelled.is_set():
            return False
        _handshakes.add((loop, task))
        return True


def _unregister_handshake(loop, task) -> None:
    with _handshakes_lock:
        _handshakes.discard((loop, task))


def cancel_handshakes() -> None:
    """Cancel handshakes that wait for READY, so app quit does not block."""
    with _handshakes_lock:
        _connect_cancelled.set()
        active = list(_handshakes)
    for loop, task in active:
        try:
            loop.call_soon_threadsafe(task.cancel)
        except Exception:
            pass


CONNECTED = "Connected"
READY = "Ready"
WAITING = "Waiting for Discord"
RECONNECTING = "Reconnecting"
PAUSED = "Paused"
DISCONNECTED = "Disconnected"


class PypresenceClient:
    """Thin wrapper around pypresence.Presence using only a public app ID."""

    CONNECTION_TIMEOUT = 5.0
    # Discord normally answers SET_ACTIVITY in a few milliseconds. A slow reply
    # must not drop a working connection and start another handshake.
    RESPONSE_TIMEOUT = 8.0
    # Discord's new desktop client (and Sunbird) delays the READY reply by about
    # 30 s after two quick connections. Waiting through it is what makes a
    # reconnect succeed instead of looping on timeouts.
    HANDSHAKE_TIMEOUT = 40.0

    def __init__(self, application_id: str):
        self.client_id = str(application_id)
        self.pipe = None
        self._rpc = None
        self._loop = None
        self._shown = False
        self._asyncio = None
        _reset_cancel()
        try:
            import asyncio
            from pypresence import Presence
            from pypresence.exceptions import DiscordNotFound
            from pypresence.types import ActivityType, StatusDisplayType

            _use_own_ipc_lookup()
            self._asyncio = asyncio
            self._activity_type = ActivityType
            self._status_display_type = StatusDisplayType
            loop = asyncio.ProactorEventLoop()
            self._loop = loop
            candidates = ipc_pipe_candidates()
            if not candidates:
                raise DiscordNotFound()
            last_error: Exception | None = None
            for index, _path in candidates:
                rpc = Presence(
                    self.client_id,
                    loop=loop,
                    pipe=str(index),
                    connection_timeout=self.CONNECTION_TIMEOUT,
                    response_timeout=self.RESPONSE_TIMEOUT,
                )
                task = None
                error: Exception | None = None
                try:
                    task = loop.create_task(rpc.handshake())
                    if not _register_handshake(loop, task):
                        raise ConnectionAbortedError(CANCELLED_MESSAGE)
                    loop.run_until_complete(
                        asyncio.wait_for(task, self.HANDSHAKE_TIMEOUT)
                    )
                except asyncio.CancelledError:
                    error = ConnectionAbortedError(CANCELLED_MESSAGE)
                except Exception as exc:
                    error = exc
                finally:
                    if task is not None:
                        _unregister_handshake(loop, task)
                        if not task.done():
                            task.cancel()
                if error is not None:
                    # A stale or unresponsive pipe must not hide a working one.
                    last_error = error
                    self._abandon(rpc)
                    if isinstance(error, ConnectionAbortedError) or _connect_cancelled.is_set():
                        break
                    continue
                self._rpc = rpc
                self.pipe = index
                break
            if self._rpc is None:
                raise last_error or RuntimeError("Discord IPC handshake failed.")
        except Exception:
            self.close(clear=False)
            raise

    def _abandon(self, rpc) -> None:
        """Drop a pipe whose handshake failed and keep the loop for the next one."""
        try:
            writer = getattr(rpc, "sock_writer", None)
            if writer is not None and not writer.is_closing():
                writer.close()
            if self._loop is not None and not self._loop.is_closed() and self._asyncio is not None:
                self._loop.run_until_complete(self._asyncio.sleep(0))
        except Exception:
            pass

    def update(self, fields: dict) -> dict:
        if self._rpc is None:
            raise RuntimeError("Discord IPC is not connected.")
        payload = dict(fields)
        payload["activity_type"] = self._activity_type.PLAYING
        payload["status_display_type"] = self._status_display_type.NAME
        response = self._rpc.update(**payload)
        activity = response.get("data") if isinstance(response, dict) else None
        if (
            not isinstance(response, dict)
            or response.get("cmd") != "SET_ACTIVITY"
            or response.get("evt") is not None
            or not isinstance(activity, dict)
            or str(activity.get("application_id")) != self.client_id
        ):
            raise ValueError("Discord did not acknowledge the selected application.")
        self._shown = True
        return {
            key: activity[key]
            for key in (
                "name",
                "type",
                "application_id",
                "details",
                "state",
                "timestamps",
                "assets",
                "buttons",
            )
            if key in activity
        }

    def is_alive(self) -> bool:
        """Return False when Discord closed the pipe. Sends no IPC traffic."""
        rpc = self._rpc
        if rpc is None:
            return False
        try:
            loop = self._loop
            if loop is not None and not loop.is_closed() and self._asyncio is not None:
                # Let the proactor deliver a pending connection_lost callback.
                loop.run_until_complete(self._asyncio.sleep(0))
            writer = getattr(rpc, "sock_writer", None)
            reader = getattr(rpc, "sock_reader", None)
            if writer is None or writer.is_closing():
                return False
            if reader is not None:
                if reader.at_eof():
                    return False
                exception = reader.exception() if hasattr(reader, "exception") else None
                if exception is not None:
                    return False
            return True
        except Exception:
            return False

    def clear(self) -> None:
        rpc = self._rpc
        if rpc is not None and self._shown:
            try:
                rpc.clear()
            except Exception:
                pass
            self._shown = False

    def close(self, clear: bool = True) -> None:
        if clear:
            self.clear()
        rpc = self._rpc
        loop = self._loop
        self._rpc = None
        self._loop = None
        self._shown = False
        if rpc is not None:
            try:
                writer = rpc.sock_writer
                if writer is not None:
                    try:
                        if not writer.is_closing():
                            rpc.send_data(2, {"v": 1, "client_id": rpc.client_id})
                    finally:
                        writer.close()
                        if self._asyncio is not None:
                            rpc.loop.run_until_complete(self._asyncio.sleep(0))
            except Exception:
                pass
            try:
                rpc.loop.close()
            except Exception:
                pass
        elif loop is not None:
            try:
                loop.close()
            except Exception:
                pass


class PresenceRuntime:
    """Stateful controller that connects, updates, clears, and retries Discord IPC."""

    UPDATE_INTERVAL = 30.0
    RETRY_DELAYS = (0.5, 1.0, 2.0, 3.0)
    RETRY_MAX = RETRY_DELAYS[-1]

    def __init__(self, engine: Engine | None = None, client_factory=None, discord_probe=None):
        self.engine = engine or Engine()
        self.client_factory = client_factory or PypresenceClient
        self.discord_probe = discord_probe or discord_pipes_present
        self.client = None
        self.last_update = 0.0
        self.retry_at = 0.0
        self.retry_count = 0
        self.retry_delay = 0.0
        self.last_target_key = None
        self.last_error_name = ""
        self.discord = DISCONNECTED
        self.had_connection = False
        self.published_preset = "None"
        self.published_application_id = None
        self.published_activity = None
        self.publication_error = ""
        self.last_result: Selection | None = None
        # When False, a failed or lost connection is not retried automatically;
        # retry_now() (the tray/window "Retry" or re-enabling the setting) is needed.
        self.auto_reconnect = True
        self._closing = False

    def cancel_connect(self) -> None:
        """Stop a handshake in progress and keep it stopped (used on quit)."""
        self._closing = True
        cancel_handshakes()

    def _reset_retry(self) -> None:
        self.retry_at = 0.0
        self.retry_count = 0
        self.retry_delay = 0.0

    def retry_now(self) -> None:
        """Ask the next worker tick to try Discord again without waiting."""
        self.retry_at = 0.0
        self.retry_count = 0
        self.retry_delay = 0.0

    def _discord_present(self) -> bool:
        """Ask the probe whether a Discord IPC pipe exists; errors mean no pipe."""
        try:
            return bool(self.discord_probe())
        except Exception:
            return False

    @staticmethod
    def _client_alive(client) -> bool:
        check = getattr(client, "is_alive", None)
        if not callable(check):
            return True
        try:
            return bool(check())
        except Exception:
            return False

    def _disconnect(self, clear: bool) -> None:
        client = self.client
        self.client = None
        self.last_target_key = None
        if client is None:
            return
        log.info("Discord IPC disconnected (clear=%s)", bool(clear))
        # A dead pipe cannot receive a clear frame; skip it so we do not wait.
        if clear and self._client_alive(client):
            try:
                client.clear()
            except Exception:
                pass
        try:
            client.close()
        except Exception:
            pass

    @staticmethod
    def _target_key(preset: dict, application_id: str, start: int, fields: dict) -> tuple:
        return (
            str(preset.get("id", "")),
            str(application_id),
            int(start),
            json.dumps(fields, sort_keys=True, ensure_ascii=False),
        )

    def _clear_published(self) -> None:
        self.published_preset = "None"
        self.published_application_id = None
        self.published_activity = None

    def tick(
        self,
        now: float,
        presets: list[dict],
        running_processes: set[str] | list[str],
        tabs: list[dict],
        browser_fresh: bool = True,
        paused: bool = False,
    ) -> Selection:
        result = self.engine.step(
            now, presets, running_processes, tabs, browser_fresh, paused
        )
        self.last_result = result
        preset = result.preset

        if preset is None or not result.application_id:
            if self.client is not None:
                self._disconnect(clear=True)
            self._clear_published()
            self.publication_error = ""
            self.last_error_name = ""
            self.last_update = 0.0
            self.had_connection = False
            self._reset_retry()
            if result.paused:
                self.discord = PAUSED
            else:
                # Nothing to share: an open Discord app is Ready, not missing.
                self.discord = READY if self._discord_present() else DISCONNECTED
            return result

        application_id = str(result.application_id)
        start = int(result.start if result.start is not None else now)
        fields = activity_fields(preset, start)
        target_key = self._target_key(preset, application_id, start, fields)

        if self.client is not None and str(self.client.client_id) != application_id:
            # Switching between presets with different Application IDs (for
            # example Fortnite minimal to Fortnite with Lyre) keeps the engine
            # timer. Reconnect without waiting for a retry delay.
            self._disconnect(clear=True)
            self._clear_published()
            self.last_update = 0.0
            self.had_connection = False
            self.publication_error = ""
            self.last_error_name = ""
            self._reset_retry()

        if self.client is not None and not self._client_alive(self.client):
            # Discord closed or restarted. Drop the dead pipe now, keep the
            # active preset and timer, and retry immediately.
            log.warning("Discord closed the IPC pipe; reconnecting")
            self._disconnect(clear=False)
            self._clear_published()
            self.last_update = 0.0
            self._reset_retry()
            self.discord = RECONNECTING if self.had_connection else WAITING
            if not self.auto_reconnect:
                self.retry_at = float("inf")

        due = (
            self.client is None
            or target_key != self.last_target_key
            or self.last_update <= 0
            or now < self.last_update
            or now - self.last_update >= self.UPDATE_INTERVAL
        )
        if now >= self.retry_at and due and not self._closing:
            started = time.monotonic()
            was_connected = self.discord == CONNECTED
            try:
                if self.client is None:
                    # The handshake can wait up to HANDSHAKE_TIMEOUT, so show a
                    # connecting state while it runs.
                    self.discord = RECONNECTING if self.had_connection else WAITING
                    self.client = self.client_factory(application_id)
                    if self._closing:
                        self._disconnect(clear=False)
                        self.discord = DISCONNECTED
                        return result
                    log.info("Discord IPC handshake succeeded (application %s)", application_id)
                acknowledged = self.client.update(fields)
                self.last_update = now
                self.last_target_key = target_key
                self.last_error_name = ""
                self.publication_error = ""
                self.discord = CONNECTED
                self.had_connection = True
                self._reset_retry()
                self.published_preset = str(preset.get("name", "None"))
                self.published_application_id = application_id
                self.published_activity = acknowledged
                if not was_connected:
                    log.info("Discord presence connected (preset %s)", self.published_preset)
            except Exception as exc:
                if self._closing:
                    self._disconnect(clear=False)
                    self.discord = DISCONNECTED
                    self._clear_published()
                    self.last_update = 0.0
                    return result
                elapsed = max(0.0, time.monotonic() - started)
                previous_error = self.last_error_name
                self.last_error_name = type(exc).__name__
                self.publication_error = self.last_error_name
                self._disconnect(clear=False)
                self._clear_published()
                self.last_update = 0.0
                delay = self.RETRY_DELAYS[min(self.retry_count, len(self.RETRY_DELAYS) - 1)]
                self.retry_count += 1
                self.retry_delay = delay if self.auto_reconnect else 0.0
                self.retry_at = (now + elapsed + delay) if self.auto_reconnect else float("inf")
                self.discord = RECONNECTING if self.had_connection else WAITING
                if self.retry_count <= 1 or previous_error != self.last_error_name:
                    if self.auto_reconnect:
                        log.warning("Discord request failed (%s); retry in %.1fs", self.last_error_name, delay)
                    else:
                        log.warning("Discord request failed (%s); automatic reconnect is off", self.last_error_name)
        return result

    def shutdown(self) -> None:
        self._closing = True
        if self.client is not None:
            log.info("Discord presence shutting down")
        self._disconnect(clear=True)
        self.discord = DISCONNECTED
        self._clear_published()
        self.publication_error = ""
        self.last_error_name = ""
        self.last_update = 0.0
        self.had_connection = False
        self.last_target_key = None
        self._reset_retry()

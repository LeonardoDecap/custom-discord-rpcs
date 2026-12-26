"""Background worker joining detection, Discord presence, and the local bridge."""
from __future__ import annotations

import copy
import os
import subprocess
import threading
import time
from pathlib import Path

import applog
import processes
import storage
from bridge import BrowserTabStore, LocalBridge
from detection import TriggerResult, match_preset, validate_preset_for_detection
from engine import Engine
from presence import PresenceRuntime
from status_agg import StatusAggregator

log = applog.get_logger("runtime")
DISCORD_LAUNCH_INTERVAL = 60.0


def find_discord_executable() -> str | None:
    """Locate the installed Discord desktop launcher or executable, if any."""
    local = os.environ.get("LOCALAPPDATA", "")
    candidates: list[Path] = []
    if local:
        base = Path(local) / "Discord"
        candidates.append(base / "Update.exe")
        candidates.append(base / "Discord.exe")
        try:
            for app_dir in sorted(base.glob("app-*"), reverse=True):
                candidates.append(app_dir / "Discord.exe")
        except OSError:
            pass
    for env_name in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        root = os.environ.get(env_name)
        if root:
            candidates.append(Path(root) / "Discord" / "Discord.exe")
    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def launch_discord_desktop() -> bool:
    """Best-effort start of the Discord desktop app. Returns True if launched."""
    target = find_discord_executable()
    if not target:
        return False
    try:
        args = [target, "--processStart", "Discord.exe"] if target.lower().endswith("update.exe") else [target]
        subprocess.Popen(args, close_fds=True)
        return True
    except Exception:
        return False


class RuntimeService:
    """Owns the worker thread, browser bridge, and current status snapshot."""

    POLL_SECONDS = 0.25

    def __init__(
        self,
        data_dir: Path,
        pairing_key: str,
        port: int = 0,
        process_provider=None,
        client_factory=None,
        bridge_enabled: bool = True,
        settings: dict | None = None,
        discord_launcher=None,
        presets: list[dict] | None = None,
        discord_probe=None,
        status_aggregator=None,
    ):
        self.data_dir = Path(data_dir)
        self.pairing_key = pairing_key
        self._presets_lock = threading.Lock()
        if presets is None:
            presets = storage.load_presets(self.data_dir)
        self._presets = copy.deepcopy(presets)
        self._paused = False
        self._settings_lock = threading.Lock()
        self._settings = storage.normalize_settings(settings or {})
        self._discord_launcher = discord_launcher or launch_discord_desktop
        self._last_discord_launch = float("-inf")
        self.engine = Engine()
        self.runtime = PresenceRuntime(
            engine=self.engine, client_factory=client_factory, discord_probe=discord_probe
        )
        self.runtime.auto_reconnect = bool(self._settings["auto_reconnect"])
        self.tabs_store = BrowserTabStore()
        self.bridge: LocalBridge | None = None
        self.bridge_error = ""
        self.port = None
        self._bridge_port = port
        self._bridge_enabled = bool(bridge_enabled)
        if bridge_enabled:
            try:
                self.bridge = LocalBridge(pairing_key, port, self.tabs_store)
                self.port = self.bridge.port
                log.info("Browser bridge listening on 127.0.0.1:%s", self.port)
            except OSError as exc:
                self.bridge_error = (
                    f"Browser bridge unavailable: could not listen on 127.0.0.1:{port} ({exc}). "
                    "Desktop and process detection still work."
                )
                log.warning("Browser bridge unavailable on 127.0.0.1:%s: %s", port, type(exc).__name__)
        self.process_provider = process_provider or processes.running_process_names
        self._process_error = ""
        self.aggregator = status_aggregator or StatusAggregator()
        self._status_lock = threading.Lock()
        self._status = {
            "discord": "Disconnected",
            "preset": "None",
            "matched_source": "",
            "reason": "Starting...",
            "paused": False,
            "publication_error": "",
            "retry_delay": 0.0,
            "timer_start": None,
            "browser_connected": False,
            "tabs_count": 0,
            "bridge_error": self.bridge_error,
            "process_error": "",
            "extension_last_seen": 0.0,
            "extension_connected": False,
            "discord_connected": False,
            "bridge_ok": False,
            "all_good": False,
            "tray_tooltip": f"{self.aggregator.name} \u2014 starting",
            "live": False,
            "beta_ready": False,
        }
        self.stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._shutdown_done = False
        self._last_tick: float | None = None

    def start(self) -> None:
        if self.bridge is not None and self._thread is None:
            try:
                self.bridge.start()
            except OSError as exc:
                self.bridge_error = f"Browser bridge unavailable: {exc}"
                log.warning("Browser bridge failed to start: %s", type(exc).__name__)
                self.bridge = None
                self.port = None
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._run, name="custom-rpc-worker", daemon=True
            )
            self._thread.start()
            log.info("Background worker started")

    def _run(self) -> None:
        try:
            while not self.stop_event.wait(self.POLL_SECONDS):
                try:
                    self._tick(time.time())
                except Exception as exc:  # keep the window alive on a transient error
                    log.exception("Worker tick failed")
                    with self._status_lock:
                        self._status["reason"] = f"Worker error: {type(exc).__name__}: {exc}"
                        self._status["live"] = True
        finally:
            log.info("Background worker stopping")
            try:
                self.runtime.shutdown()
            except Exception:
                log.exception("Could not shut down Discord presence cleanly")
            with self._status_lock:
                self._status.update(
                    discord="Disconnected",
                    preset="None",
                    matched_source="",
                    reason="Stopped.",
                    paused=False,
                    publication_error="",
                    retry_delay=0.0,
                    timer_start=None,
                    browser_connected=False,
                    tabs_count=0,
                    discord_connected=False,
                    bridge_ok=False,
                    extension_connected=False,
                    all_good=False,
                    tray_tooltip=f"{self.aggregator.name} \u2014 stopped",
                )

    def _tick(self, now: float) -> None:
        # A large gap between ticks usually means the PC slept or resumed.
        previous = self._last_tick
        self._last_tick = now
        if previous is not None and now - previous > 5.0:
            log.info("Clock jump of %.1fs detected; retrying Discord", now - previous)
            self.on_resume()
        with self._presets_lock:
            presets = copy.deepcopy(self._presets)
            paused = self._paused
        try:
            running = set(self.process_provider())
            self._process_error = ""
        except Exception as exc:
            running = set()
            self._process_error = type(exc).__name__
        event_tabs, browser_fresh, _stamp = self.tabs_store.snapshot(now)
        result = self.runtime.tick(
            now, presets, running, event_tabs, browser_fresh, paused
        )
        preset_name = "None"
        if result.preset is not None:
            preset_name = str(result.preset.get("name", "None"))
        reason = result.reason
        if self._process_error and not reason.startswith("Paused"):
            reason = (
                f"Process enumeration failed ({self._process_error}). "
                + (reason if reason else "")
            ).strip()
        with self._status_lock:
            self._status.update(
                discord=self.runtime.discord,
                preset=preset_name,
                matched_source=result.matched_source,
                reason=reason,
                paused=bool(result.paused),
                publication_error=self.runtime.publication_error,
                retry_delay=self.runtime.retry_delay,
                timer_start=result.start,
                browser_connected=bool(self.tabs_store.connected(now)),
                tabs_count=len(event_tabs) if browser_fresh else 0,
                bridge_error=self.bridge_error,
                process_error=self._process_error,
                live=True,
                beta_ready=True,
            )
        self._update_aggregate(now, bool(result.paused))
        self._maybe_launch_discord(now, result.preset is not None, bool(result.paused))

    def _bridge_ok(self) -> bool:
        """True when the loopback bridge is listening on this PC."""
        return bool(
            self.bridge is not None
            and self.bridge.is_alive()
            and self.port is not None
            and not self.bridge_error
        )

    def _aggregate_state(self, now: float, discord_raw: str, client, paused: bool) -> dict:
        """Read-only status for the green tray icon (no transition log)."""
        return self.aggregator.evaluate(
            now,
            discord_connected=bool(client is not None and discord_raw == "Connected"),
            bridge_ok=self._bridge_ok(),
            extension_last_seen=self.tabs_store.last_seen(),
            paused=paused,
        )

    @staticmethod
    def _aggregate_fields(state: dict) -> dict:
        return {
            "extension_connected": state["extension"],
            "discord_connected": state["discord"],
            "bridge_ok": state["bridge"],
            "all_good": state["all_good"],
            "tray_tooltip": state["tooltip"],
        }

    def _update_aggregate(self, now: float, paused: bool) -> None:
        """Recompute the tray status on the existing worker tick.

        No extra thread or timer is used. Transitions are logged at debug level
        only by the aggregator.
        """
        state, _changed = self.aggregator.update(
            now,
            discord_connected=bool(self.runtime.client is not None and self.runtime.discord == "Connected"),
            bridge_ok=self._bridge_ok(),
            extension_last_seen=self.tabs_store.last_seen(),
            paused=paused,
        )
        fields = self._aggregate_fields(state)
        fields["extension_last_seen"] = float(self.tabs_store.last_seen())
        with self._status_lock:
            self._status.update(fields)

    def _maybe_launch_discord(self, now: float, active: bool, paused: bool) -> None:
        if not active or paused:
            return
        with self._settings_lock:
            enabled = bool(self._settings.get("launch_discord"))
        if not enabled or self.runtime.discord in ("Connected", "Ready"):
            return
        if now - self._last_discord_launch < DISCORD_LAUNCH_INTERVAL:
            return
        self._last_discord_launch = now
        try:
            launched = self._discord_launcher()
        except Exception:
            log.exception("Discord launcher failed")
            return
        if launched is False:
            log.warning("Could not launch Discord: executable not found or start failed")
        else:
            log.info("Asked Discord desktop to start")

    def snapshot(self) -> dict:
        with self._status_lock:
            data = dict(self._status)
        if not self.stop_event.is_set():
            self._merge_in_progress(data)
        if self.bridge_error:
            data["bridge_error"] = self.bridge_error
        return data

    def _merge_in_progress(self, data: dict) -> None:
        """Overlay the state the worker has reached, even while a tick is blocked.

        A slow Discord handshake (up to 40 s) blocks the worker inside
        runtime.tick(). The engine result and the connection state are known
        before the handshake starts, so show them without waiting for the tick.
        """
        runtime = self.runtime
        result = runtime.last_result
        if result is None:
            return
        preset_name = "None"
        if result.preset is not None:
            preset_name = str(result.preset.get("name", "None"))
        reason = result.reason
        if self._process_error and not reason.startswith("Paused"):
            reason = (
                f"Process enumeration failed ({self._process_error}). "
                + (reason if reason else "")
            ).strip()
        data.update(
            discord=runtime.discord,
            preset=preset_name,
            matched_source=result.matched_source,
            reason=reason,
            paused=bool(result.paused),
            publication_error=runtime.publication_error,
            retry_delay=runtime.retry_delay,
            timer_start=result.start,
            live=True,
            beta_ready=True,
        )
        state = self._aggregate_state(time.time(), runtime.discord, runtime.client, bool(result.paused))
        data.update(self._aggregate_fields(state))

    def set_presets(self, presets: list[dict]) -> None:
        with self._presets_lock:
            self._presets = copy.deepcopy(presets)

    def presets(self) -> list[dict]:
        with self._presets_lock:
            return copy.deepcopy(self._presets)

    def retry_discord_now(self) -> None:
        """Skip the current retry wait. The worker tries Discord on its next tick."""
        self.runtime.retry_now()

    def set_paused(self, paused: bool) -> None:
        with self._presets_lock:
            self._paused = bool(paused)

    def paused(self) -> bool:
        with self._presets_lock:
            return self._paused

    def set_settings(self, settings: dict) -> None:
        """Apply app-wide settings to the running worker immediately."""
        cleaned = storage.normalize_settings(settings)
        with self._settings_lock:
            previous = self._settings
            self._settings = cleaned
        self.runtime.auto_reconnect = bool(cleaned["auto_reconnect"])
        if cleaned["auto_reconnect"] and not previous.get("auto_reconnect", True):
            self.runtime.retry_now()
        if not cleaned["auto_reconnect"] and self.runtime.discord not in ("Connected", "Paused", "Ready"):
            self.runtime.retry_at = float("inf")
            self.runtime.retry_delay = 0.0

    def settings(self) -> dict:
        with self._settings_lock:
            return dict(self._settings)

    def test_detection(self, preset: dict, now: float | None = None) -> TriggerResult:
        """Validate the source rule and test it against the current snapshot."""
        checked = validate_preset_for_detection(preset)
        stamp = time.time() if now is None else float(now)
        tabs, fresh, _ = self.tabs_store.snapshot(stamp)
        try:
            running = set(self.process_provider())
        except Exception:
            running = set()
        return match_preset(checked, running, tabs, fresh)

    def _ensure_bridge(self) -> None:
        """Re-create the loopback bridge after sleep, resume, or a port conflict."""
        if not self._bridge_enabled:
            return
        if self.bridge is not None and self.bridge.is_alive():
            return
        if self.bridge is not None:
            try:
                self.bridge.stop()
            except Exception:
                pass
            self.bridge = None
        try:
            self.bridge = LocalBridge(self.pairing_key, self._bridge_port, self.tabs_store)
            self.port = self.bridge.port
            self.bridge.start()
            self.bridge_error = ""
            log.info("Browser bridge restarted on 127.0.0.1:%s", self.port)
        except OSError as exc:
            self.bridge = None
            self.port = None
            self.bridge_error = (
                f"Browser bridge unavailable: could not listen on 127.0.0.1:{self._bridge_port} ({exc}). "
                "Desktop and process detection still work."
            )
            log.warning("Browser bridge could not restart: %s", type(exc).__name__)

    def on_resume(self) -> None:
        """Re-check Discord and the local bridge after resume from sleep or a long pause."""
        log.info("Resume detected: retrying Discord and checking the browser bridge")
        try:
            self.runtime.retry_now()
        except Exception:
            pass
        self._ensure_bridge()
        self._last_tick = time.time()

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        log.info("Runtime service shutting down")
        self.stop_event.set()
        thread = self._thread
        if thread is not None:
            # Stop a Discord handshake that is waiting for READY, so quit is fast.
            try:
                self.runtime.cancel_connect()
            except Exception:
                pass
            thread.join(timeout=10)
            self._thread = None
        try:
            self.runtime.shutdown()
        except Exception:
            log.exception("Discord shutdown failed")
        if self.bridge is not None:
            try:
                self.bridge.stop()
            except Exception:
                log.exception("Bridge shutdown failed")
            self.bridge = None
            self.port = None
        with self._status_lock:
            self._status.update(
                discord="Disconnected",
                preset="None",
                matched_source="",
                reason="Stopped.",
                paused=False,
                publication_error="",
                retry_delay=0.0,
                timer_start=None,
                browser_connected=False,
                tabs_count=0,
                discord_connected=False,
                bridge_ok=False,
                extension_connected=False,
                all_good=False,
                tray_tooltip=f"{self.aggregator.name} \u2014 stopped",
            )

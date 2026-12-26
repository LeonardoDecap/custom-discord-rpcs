"""Loopback-only local HTTP bridge for the optional browser helper.

Security notes:
- Binds to 127.0.0.1 only.
- Validates the Host header and a per-install pairing key from the app's data folder.
- Stores current browser tabs in memory only; never writes them to disk or logs.
"""
from __future__ import annotations

import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import applog
from paths import APP_NAME, BRIDGE_TIMEOUT_SECONDS, EXTENSION_TIMEOUT_SECONDS, VERSION

log = applog.get_logger("bridge")
KEY_HEADER = "X-CustomRPC-Key"
MAX_BODY = 262144
MAX_TABS = 200


class BrowserTabStore:
    """Thread-safe in-memory snapshot of open http/https tabs."""

    def __init__(self, timeout: float = BRIDGE_TIMEOUT_SECONDS):
        self.timeout = float(timeout)
        self._lock = threading.Lock()
        self._tabs: list[dict] = []
        self._updated_at = 0.0
        self._last_seen = 0.0

    def update(self, tabs: list[dict], now: float | None = None) -> None:
        stamp = time.time() if now is None else float(now)
        with self._lock:
            self._tabs = list(tabs)
            self._updated_at = stamp
            self._last_seen = stamp

    def touch(self, now: float | None = None) -> None:
        """Record an authenticated extension message (heartbeat ping) without changing tabs."""
        stamp = time.time() if now is None else float(now)
        with self._lock:
            self._last_seen = stamp

    def last_seen(self) -> float:
        with self._lock:
            return self._last_seen

    def extension_connected(self, now: float | None = None, timeout: float | None = None) -> bool:
        """True when the extension sent an authenticated message within ``timeout`` seconds."""
        stamp = time.time() if now is None else float(now)
        limit = EXTENSION_TIMEOUT_SECONDS if timeout is None else float(timeout)
        with self._lock:
            last = self._last_seen
        return last > 0.0 and 0.0 <= stamp - last < limit

    def clear(self) -> None:
        with self._lock:
            self._tabs = []
            self._updated_at = 0.0
            self._last_seen = 0.0

    def snapshot(self, now: float | None = None):
        stamp = time.time() if now is None else float(now)
        with self._lock:
            fresh = self._updated_at > 0 and 0 <= stamp - self._updated_at <= self.timeout
            tabs = list(self._tabs) if fresh else []
            return tabs, fresh, self._updated_at

    def connected(self, now: float | None = None) -> bool:
        return self.snapshot(now)[1]


def _tab_schema_ok(item) -> bool:
    if not isinstance(item, dict) or set(item) != {"id", "url", "title"}:
        return False
    tab_id = item.get("id")
    url = item.get("url")
    title = item.get("title")
    if not isinstance(tab_id, int) or isinstance(tab_id, bool):
        return False
    if not isinstance(url, str) or not isinstance(title, str):
        return False
    if len(url) > 4096 or len(title) > 512:
        return False
    return True


def _valid_tab(item) -> dict | None:
    if not _tab_schema_ok(item):
        return None
    lowered = item["url"].lower()
    if not (lowered.startswith("http://") or lowered.startswith("https://")):
        return None
    return {"id": item["id"], "url": item["url"], "title": item["title"]}


class _BridgeHandler(BaseHTTPRequestHandler):
    server_version = f"CustomDiscordRPCs/{VERSION}"

    def log_message(self, format, *args):  # noqa: A002 - silence request logging
        return

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def _send_json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self) -> bool:
        port = self.server.server_port
        return self.headers.get("Host") == f"127.0.0.1:{port}"

    def _key_ok(self) -> bool:
        supplied = self.headers.get(KEY_HEADER, "")
        expected = self.server.pairing_key
        return hmac.compare_digest(str(supplied).encode("utf-8"), str(expected).encode("utf-8"))

    def _drain_body(self) -> None:
        """Read a bounded request body before rejecting it, so Windows does not send an RST."""
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if 1 <= size <= MAX_BODY:
            try:
                self.rfile.read(size)
            except OSError:
                pass

    def do_POST(self):
        if self.path not in ("/activity", "/ping"):
            self._drain_body()
            self.send_error(404)
            return
        if not self._host_ok():
            self._drain_body()
            log.warning("Bridge rejected request with invalid Host header (%s)", self.path)
            self.send_error(404)
            return
        if not self._key_ok():
            self._drain_body()
            log.warning("Bridge rejected request with a missing or wrong pairing key (%s)", self.path)
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 1 <= size <= MAX_BODY or self.headers.get_content_type() != "application/json":
            self.send_error(400)
            return
        try:
            payload = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError):
            self.send_error(400)
            return

        if self.path == "/ping":
            if not isinstance(payload, dict):
                self.send_error(400)
                return
            self.server.tab_store.touch()
            self._send_json(
                200,
                {"ok": True, "service": APP_NAME, "version": VERSION},
            )
            return

        if not isinstance(payload, dict) or set(payload) != {"tabs"} or not isinstance(payload["tabs"], list):
            self.send_error(400)
            return
        if len(payload["tabs"]) > MAX_TABS:
            self.send_error(400)
            return
        if not all(_tab_schema_ok(item) for item in payload["tabs"]):
            self.send_error(400)
            return
        tabs = []
        for item in payload["tabs"]:
            tab = _valid_tab(item)
            if tab is not None:
                tabs.append(tab)
                # Tab titles/URLs must never appear in logs, even if something logs them later.
                try:
                    applog.register_sensitive(tab["title"])
                    applog.register_sensitive(tab["url"])
                except Exception:
                    pass
        self.server.tab_store.update(tabs)
        self._send_json(200, {"ok": True, "count": len(tabs)})


class _BridgeServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


class LocalBridge:
    """Controllable loopback HTTP server wrapping a BrowserTabStore."""

    def __init__(self, pairing_key: str, port: int = 0, tab_store: BrowserTabStore | None = None):
        self.pairing_key = str(pairing_key)
        self.store = tab_store or BrowserTabStore()
        self._server = _BridgeServer(("127.0.0.1", int(port)), _BridgeHandler)
        self._server.pairing_key = self.pairing_key
        self._server.tab_store = self.store
        self.port = self._server.server_port
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None or self._server is None:
            return
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="custom-rpc-bridge",
            daemon=True,
        )
        self._thread.start()
        log.info("Browser bridge server started on 127.0.0.1:%s", self.port)

    def is_alive(self) -> bool:
        thread = self._thread
        server = self._server
        return bool(thread is not None and thread.is_alive() and server is not None)

    def stop(self) -> None:
        thread = self._thread
        self._thread = None
        server = self._server
        self._server = None
        if server is not None and thread is not None:
            log.info("Browser bridge server stopping (port %s)", self.port)
        if server is not None:
            if thread is not None:
                try:
                    server.shutdown()
                except Exception:
                    pass
            try:
                server.server_close()
            except Exception:
                pass
        if thread is not None:
            thread.join(timeout=3)

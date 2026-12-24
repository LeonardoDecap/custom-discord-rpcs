"""Temporary local check: PypresenceClient against a fake local IPC pipe.

No Discord account or Discord process is used. The fake server only speaks the
small Discord IPC subset needed by the client (handshake, activity, close).
"""
from __future__ import annotations

import asyncio
import json
import struct
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "files"
if str(FILES) not in sys.path:
    sys.path.insert(0, str(FILES))

PIPE = r"\\.\pipe\custom-rpc-fake-ipc-test"
connections: list = []


class FakeDiscordProtocol(asyncio.Protocol):
    def connection_made(self, transport):
        self.transport = transport
        self.buffer = b""
        self.client_id = "0"
        connections.append(transport)

    def data_received(self, data):
        self.buffer += data
        while len(self.buffer) >= 8:
            op, length = struct.unpack("<II", self.buffer[:8])
            if len(self.buffer) < 8 + length:
                return
            payload = json.loads(self.buffer[8 : 8 + length].decode("utf-8"))
            self.buffer = self.buffer[8 + length :]
            if op == 0:
                self.client_id = str(payload.get("client_id", "0"))
                self._send(
                    {
                        "cmd": "DISPATCH",
                        "evt": "READY",
                        "data": {"v": 1, "user": {"id": "1", "username": "fake"}},
                    }
                )
            elif op == 1:
                self._send(
                    {
                        "cmd": "SET_ACTIVITY",
                        "evt": None,
                        "nonce": payload.get("nonce"),
                        "data": {
                            "application_id": self.client_id,
                            "name": "Fake Discord",
                            "details": "fake",
                        },
                    }
                )
            elif op == 2:
                self.transport.close()

    def _send(self, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.transport.write(struct.pack("<II", 1, len(body)) + body)


def main() -> int:
    server_loop = asyncio.ProactorEventLoop()

    async def start_server():
        return await server_loop.start_serving_pipe(FakeDiscordProtocol, PIPE)

    server = server_loop.run_until_complete(start_server())
    thread = threading.Thread(target=server_loop.run_forever, daemon=True)
    thread.start()
    time.sleep(0.1)

    import pypresence.baseclient as baseclient

    baseclient.get_ipc_path = lambda pipe=None: PIPE
    import presence

    # PypresenceClient restores the app's own lookup on every connect, so patch
    # the app's helpers, not only baseclient.get_ipc_path.
    presence.find_ipc_pipe = lambda pipe=None: PIPE
    presence.ipc_pipe_candidates = lambda: [(0, PIPE)]
    from presence import PypresenceClient

    client = PypresenceClient("123456789012345678")
    print("connected_alive:", client.is_alive())
    ack = client.update({"details": "Test details", "start": 1000})
    print("update_ack:", ack.get("application_id"), ack.get("details"))
    print("alive_after_update:", client.is_alive())

    def close_server_connection():
        for transport in list(connections):
            transport.close()

    server_loop.call_soon_threadsafe(close_server_connection)
    deadline = time.time() + 2.0
    while time.time() < deadline and client.is_alive():
        time.sleep(0.05)
    print("alive_after_server_close:", client.is_alive())
    client.close(clear=False)
    server_loop.call_soon_threadsafe(server_loop.stop)
    thread.join(timeout=2.0)
    server_loop.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

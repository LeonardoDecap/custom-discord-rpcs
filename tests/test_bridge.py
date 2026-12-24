import http.client
import json
import tempfile
import time
import unittest
from pathlib import Path

import support  # noqa: F401
from bridge import BrowserTabStore, LocalBridge
from paths import VERSION


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.key = "ab" * 32
        self.store = BrowserTabStore(timeout=75)
        self.bridge = LocalBridge(self.key, port=0, tab_store=self.store)
        self.bridge.start()
        self.port = self.bridge.port

    def tearDown(self):
        if self.bridge is not None:
            self.bridge.stop()

    def post(self, path, payload, *, key=None, content_type="application/json", host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            body = payload if isinstance(payload, (bytes, str)) else json.dumps(payload)
            if isinstance(body, str):
                body = body.encode("utf-8")
            headers = {"Content-Type": content_type, "Content-Length": str(len(body))}
            if key is not None:
                headers["X-CustomRPC-Key"] = key
            conn.putrequest("POST", path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", host or f"127.0.0.1:{self.port}")
            for name, value in headers.items():
                conn.putheader(name, value)
            conn.endheaders(body)
            response = conn.getresponse()
            data = response.read()
            return response.status, data
        finally:
            conn.close()

    def test_binds_loopback_only(self):
        self.assertEqual(self.bridge._server.server_address[0], "127.0.0.1")
        self.assertGreater(self.port, 0)

    def test_ping_and_activity_require_key(self):
        status, data = self.post("/ping", {}, key=self.key)
        self.assertEqual(status, 200)
        info = json.loads(data)
        self.assertTrue(info["ok"])
        self.assertEqual(info["version"], VERSION)

        status, _ = self.post("/ping", {}, key=None)
        self.assertEqual(status, 403)
        status, _ = self.post("/activity", {"tabs": []}, key="wrong")
        self.assertEqual(status, 403)
        status, _ = self.post("/activity", {"tabs": []}, key=self.key)
        self.assertEqual(status, 200)

    def test_wrong_host_header_is_rejected(self):
        status, _ = self.post("/ping", {}, key=self.key, host=f"localhost:{self.port}")
        self.assertEqual(status, 404)
        status, _ = self.post("/ping", {}, key=self.key, host=f"127.0.0.1:{self.port + 1}")
        self.assertEqual(status, 404)

    def test_unknown_path_and_bad_body_are_rejected(self):
        status, _ = self.post("/other", {}, key=self.key)
        self.assertEqual(status, 404)
        status, _ = self.post("/activity", "{not json", key=self.key)
        self.assertEqual(status, 400)
        status, _ = self.post("/activity", {"tabs": []}, key=self.key, content_type="text/plain")
        self.assertEqual(status, 400)
        status, _ = self.post("/activity", {"wrong": []}, key=self.key)
        self.assertEqual(status, 400)
        status, _ = self.post("/activity", {"tabs": "no"}, key=self.key)
        self.assertEqual(status, 400)
        status, _ = self.post("/activity", {"tabs": [{"id": "x", "url": "https://a.test", "title": ""}]}, key=self.key)
        self.assertEqual(status, 400)

    def test_activity_stores_only_valid_http_tabs_in_memory(self):
        payload = {
            "tabs": [
                {"id": 1, "url": "https://youtube.com/watch?v=1", "title": "Video"},
                {"id": 2, "url": "chrome://extensions/", "title": "Extensions"},
                {"id": 3, "url": "http://example.com/path", "title": "Example"},
            ]
        }
        status, data = self.post("/activity", payload, key=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["count"], 2)
        tabs, fresh, _ = self.store.snapshot(time.time() + 0.1)
        self.assertTrue(fresh)
        self.assertEqual(len(tabs), 2)
        self.assertEqual(tabs[0]["url"], "https://youtube.com/watch?v=1")
        self.assertEqual(tabs[1]["url"], "http://example.com/path")

    def test_tabs_expire_when_helper_stops_reporting(self):
        self.store.update([{"id": 1, "url": "https://example.com/", "title": "x"}], now=100.0)
        tabs, fresh, _ = self.store.snapshot(now=101.0)
        self.assertTrue(fresh)
        self.assertEqual(len(tabs), 1)
        tabs, fresh, _ = self.store.snapshot(now=176.0)
        self.assertFalse(fresh)
        self.assertEqual(tabs, [])
        self.assertFalse(self.store.connected(now=176.0))

    def test_stop_closes_port(self):
        port = self.port
        self.bridge.stop()
        self.bridge = None
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        with self.assertRaises(OSError):
            conn.request("POST", "/ping", body=b"{}")
            conn.getresponse()
        conn.close()


if __name__ == "__main__":
    unittest.main()

"""HTTP framing, authentication and early-return contract."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ovue.config import Config
from ovue.http import make_handler


class HttpContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        roster = root / "roster.json"
        roster.write_text(json.dumps({"agents": []}), encoding="utf-8")
        config = Config("127.0.0.1", 0, "test-secret", str(roster),
                        str(root / "roles"), str(root / "projects"), str(root), "", "",
                        max_body_bytes=64)
        handler_type = make_handler(config)
        self.handler = handler_type.__new__(handler_type)
        self.responses = []
        self.handler._send = lambda status, body: self.responses.append((status, body))
        self.handler.headers = {}

    def tearDown(self):
        self.temp.cleanup()

    def request(self, method, path, body=b"", headers=None):
        self.responses.clear()
        self.handler.path = path
        self.handler.headers = headers or {}
        self.handler.rfile = BytesIO(body)
        getattr(self.handler, "do_" + method)()
        return self.responses[0]

    def test_health_is_public_and_protected_paths_require_secret(self):
        self.assertEqual(self.request("GET", "/health?probe=1")[0], 200)
        for method, path in [("GET", "/status/abc"), ("POST", "/"), ("POST", "/ovue")]:
            with self.subTest(method=method, path=path):
                self.assertEqual(self.request(method, path)[0], 401)
                self.assertEqual(self.request(method, path, headers={"Authorization": "Bearer wrong"})[0], 401)

    def test_unknown_paths_are_rejected_before_authentication(self):
        self.assertEqual(self.request("GET", "/missing")[0], 404)
        self.assertEqual(self.request("POST", "/missing")[0], 404)

    def test_post_limits_and_invalid_payload(self):
        auth = {"X-Ovue-Secret": "test-secret"}
        for length in ("bad", "0", "65"):
            with self.subTest(length=length):
                self.assertEqual(self.request("POST", "/", headers={**auth, "Content-Length": length})[0], 400)
        self.assertEqual(self.request("POST", "/ovue", b"{bad", {
            **auth, "Content-Length": "4", "Content-Type": "application/json",
        })[0], 400)

    def test_both_post_paths_dispatch_after_authentication(self):
        for path in ("/", "/ovue"):
            with self.subTest(path=path), patch("ovue.http.server.deliver", return_value=(200, {"ok": True})) as deliver:
                result = self.request("POST", path, b"hello", {
                    "Authorization": "Bearer test-secret", "Content-Length": "5",
                })
                self.assertEqual(result, (200, {"ok": True}))
                deliver.assert_called_once()

    def test_status_rejects_invalid_id_before_loading_registry(self):
        with patch("ovue.http.server.load_registry") as load:
            status, body = self.request("GET", "/status/../bad", headers={"X-Ovue-Secret": "test-secret"})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "Invalid conversation_id")
        load.assert_not_called()


if __name__ == "__main__":
    unittest.main()

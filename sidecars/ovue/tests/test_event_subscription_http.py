import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from ovue.config import Config
from ovue.http import make_handler


class EventSubscriptionHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        roster = root / "roster.json"
        roster.write_text(json.dumps({"agents": [{"name": "DevOne", "conversation_id": "session-1"}]}))
        config = Config("127.0.0.1", 0, "test-secret", str(roster), str(root / "roles"), str(root),
                        str(root), "", "", event_subscriptions_path=str(root / "events.json"))
        self.server = ThreadingHTTPServer((config.host, config.port), make_handler(config))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def request(self, method, path, body=None, auth=True):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["X-Ovue-Secret"] = "test-secret"
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            response = urlopen(req)
        except HTTPError as exc:
            response = exc
        return response.code, json.loads(response.read())

    def test_authenticated_register_list_dispatch_and_delete(self):
        item = {
            "id": "new-item", "source": "email", "provider": "atlassian", "event": "confluence_mention",
            "match": {"from_domains": ["example.test"], "require_verified_sender": True,
                      "subject_regex": "New item [A-Za-z0-9_-]+",
                      "allowed_resource_url_prefix": "https://service.example.test/items/"},
            "extract_only": {"item_id": "/items/([A-Za-z0-9_-]{1,128})$"},
            "fixed_prompt": "Check item {item_id}.", "include_raw_body": False,
            "include_raw_subject": False,
        }
        registration = {"target_agent": "@DevOne", "rate_limit": {"max_wakeups_per_10m": 4,
                        "dedupe_window_seconds": 60}, "subscriptions": [item]}
        self.assertEqual(self.request("POST", "/subscriptions", registration, auth=False)[0], 401)
        self.assertEqual(self.request("POST", "/subscriptions", registration)[0], 201)
        self.assertEqual(self.request("GET", "/subscriptions?target_agent=%40DevOne")[1]["subscriptions"], [item])
        event = {"source": "email", "provider": "atlassian", "event_type": "confluence_mention",
                 "sender_domain": "notify.example.test", "sender_verified": True,
                 "subject": "New item abc-42", "resource_urls": ["https://service.example.test/items/abc-42"],
                 "occurred_at": "2026-12-31T12:00:00Z"}
        with patch("ovue.http.server.deliver", return_value=(200, {"ok": True})) as deliver:
            status, body = self.request("POST", "/events", event)
            self.assertTrue(deliver.called, f"dispatch was not invoked: {body}")
            self.assertEqual(deliver.return_value, (200, {"ok": True}))
        self.assertEqual(status, 202, body)
        self.assertEqual((status, body["wakeups"]), (202, 1))
        self.assertEqual(deliver.call_args.args[0].prompt, "Check item abc-42.")
        self.assertEqual(self.request("DELETE", "/subscriptions/new-item?target_agent=%40DevOne")[0], 200)
        self.assertEqual(self.request("GET", "/subscriptions?target_agent=%40DevOne")[1]["subscriptions"], [])


if __name__ == "__main__":
    unittest.main()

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
    def test_subscription_token_configuration_is_private_and_unique(self):
        token_map = {"session-1": "dev-one-subscription-token-1234567890",
                     "session-2": "dev-two-subscription-token-1234567890"}
        config = Config.from_env({"OVUE_SUBSCRIPTION_TOKENS": json.dumps(token_map)})
        self.assertEqual(config.subscription_tokens, token_map)
        self.assertNotIn("dev-one-subscription-token", repr(config))
        with self.assertRaisesRegex(ValueError, "unique"):
            Config.from_env({"OVUE_SUBSCRIPTION_TOKENS": json.dumps({
                "session-1": "same-subscription-token-1234567890",
                "session-2": "same-subscription-token-1234567890",
            })})

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        roster = root / "roster.json"
        roster.write_text(json.dumps({"agents": [
            {"name": "DevOne", "conversation_id": "session-1"},
            {"name": "DevTwo", "conversation_id": "session-2"},
        ]}))
        self.dev_one_token = "dev-one-subscription-token-1234567890"
        self.dev_two_token = "dev-two-subscription-token-1234567890"
        config = Config("127.0.0.1", 0, "test-secret", str(roster), str(root / "roles"), str(root),
                        str(root), "", "", event_subscriptions_path=str(root / "events.json"),
                        subscription_tokens={"session-1": self.dev_one_token, "session-2": self.dev_two_token})
        self.server = ThreadingHTTPServer((config.host, config.port), make_handler(config))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def request(self, method, path, body=None, auth=True, subscription_token=None):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["X-Ovue-Secret"] = "test-secret"
        if subscription_token:
            headers["X-Ovue-Subscription-Token"] = subscription_token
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
        self.assertEqual(self.request("POST", "/subscriptions", registration)[0], 401)
        self.assertEqual(self.request("POST", "/subscriptions", registration,
                                      subscription_token=self.dev_one_token)[0], 201)
        self.assertEqual(self.request("GET", "/subscriptions?target_agent=%40DevOne",
                                      subscription_token=self.dev_one_token)[1]["subscriptions"], [item])

        dev_two_registration = {**registration, "target_agent": "@DevTwo",
                                "subscriptions": [{**item, "id": "dev-two-item", "event": "jira_mention_or_assign"}]}
        self.assertEqual(self.request("POST", "/subscriptions", dev_two_registration,
                                      subscription_token=self.dev_two_token)[0], 201)
        self.assertEqual(self.request("GET", "/subscriptions?target_agent=%40DevTwo",
                                      subscription_token=self.dev_one_token)[0], 403)
        self.assertEqual(self.request("POST", "/subscriptions", dev_two_registration,
                                      subscription_token=self.dev_one_token)[0], 403)
        self.assertEqual(self.request("DELETE", "/subscriptions/dev-two-item?target_agent=%40DevTwo",
                                      subscription_token=self.dev_one_token)[0], 403)
        self.assertEqual(self.request("GET", "/subscriptions?target_agent=%40DevTwo",
                                      subscription_token=self.dev_two_token)[1]["subscriptions"],
                         [{**item, "id": "dev-two-item", "event": "jira_mention_or_assign"}])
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
        self.assertEqual(self.request("DELETE", "/subscriptions/new-item?target_agent=%40DevOne",
                                      subscription_token=self.dev_one_token)[0], 200)
        self.assertEqual(self.request("GET", "/subscriptions?target_agent=%40DevOne",
                                      subscription_token=self.dev_one_token)[1]["subscriptions"], [])

    def test_recipient_filtering_and_validation(self):
        base_match = {
            "from_domains": ["example.test"],
            "require_verified_sender": True,
            "subject_regex": "New item [A-Za-z0-9_-]+",
            "allowed_resource_url_prefix": "https://service.example.test/items/",
        }
        sub_one = {
            "id": "dev-one-recipient",
            "source": "daebox",
            "provider": "email",
            "event": "email.received",
            "match": {**base_match, "recipients": ["DevOne@agent.example.test"]},
            "extract_only": {"item_id": "/items/([A-Za-z0-9_-]{1,128})$"},
            "fixed_prompt": "Check item {item_id}.",
            "include_raw_body": False,
            "include_raw_subject": False,
        }
        sub_two = {
            **sub_one,
            "id": "dev-two-unfiltered",
            "match": dict(base_match),
        }
        self.assertEqual(
            self.request(
                "POST",
                "/subscriptions",
                {
                    "target_agent": "@DevOne",
                    "rate_limit": {"max_wakeups_per_10m": 10, "dedupe_window_seconds": 1},
                    "subscriptions": [sub_one],
                },
                subscription_token=self.dev_one_token,
            )[0],
            201,
        )
        self.assertEqual(
            self.request(
                "POST",
                "/subscriptions",
                {
                    "target_agent": "@DevTwo",
                    "rate_limit": {"max_wakeups_per_10m": 10, "dedupe_window_seconds": 1},
                    "subscriptions": [sub_two],
                },
                subscription_token=self.dev_two_token,
            )[0],
            201,
        )

        # (a) Matching recipient wakes DevOne (+ DevTwo which omits match.recipients),
        # and let's also verify isolated DevOne-only routing wakes exactly 1.
        event_for_one = {
            "source": "daebox",
            "provider": "email",
            "event_type": "email.received",
            "sender_domain": "notify.example.test",
            "sender_verified": True,
            "subject": "New item abc-42",
            "resource_urls": ["https://service.example.test/items/abc-42"],
            "occurred_at": "2026-12-31T12:00:00Z",
            "recipient": "DEVONE@agent.example.test",
        }
        # Delete DevTwo momentarily to test (a) matching recipient wakes 1 and (b) wrong recipient wakes 0
        self.assertEqual(
            self.request("DELETE", "/subscriptions/dev-two-unfiltered?target_agent=%40DevTwo",
                         subscription_token=self.dev_two_token)[0],
            200,
        )
        with patch("ovue.http.server.deliver", return_value=(200, {"ok": True})) as deliver:
            status, body = self.request("POST", "/events", event_for_one)
            self.assertEqual((status, body["wakeups"]), (202, 1))
            self.assertEqual(deliver.call_count, 1)

        # (b) Wrong recipient wakes 0
        event_for_other = {**event_for_one, "recipient": "someone-else@agent.example.test"}
        with patch("ovue.http.server.deliver", return_value=(200, {"ok": True})) as deliver:
            status, body = self.request("POST", "/events", event_for_other)
            self.assertEqual((status, body["wakeups"]), (202, 0))
            self.assertEqual(deliver.call_count, 0)

        # (c) Omitted match.recipients keeps existing behavior (wakes even without recipient or with any recipient)
        self.assertEqual(
            self.request(
                "POST",
                "/subscriptions",
                {
                    "target_agent": "@DevTwo",
                    "rate_limit": {"max_wakeups_per_10m": 10, "dedupe_window_seconds": 1},
                    "subscriptions": [sub_two],
                },
                subscription_token=self.dev_two_token,
            )[0],
            201,
        )
        with patch("ovue.http.server.deliver", return_value=(200, {"ok": True})) as deliver:
            status, body = self.request("POST", "/events", event_for_other)
            self.assertEqual((status, body["wakeups"]), (202, 1))
            self.assertEqual(deliver.call_count, 1)

        # (d) Invalid recipient is rejected cleanly with 400
        for bad_recipient in ("", "not-an-email", "a@b@c.example", None, 123):
            status, body = self.request("POST", "/events", {**event_for_one, "recipient": bad_recipient})
            self.assertEqual(status, 400, f"expected 400 for {bad_recipient!r}, got {status}: {body}")
            self.assertFalse(body["ok"])


if __name__ == "__main__":
    unittest.main()

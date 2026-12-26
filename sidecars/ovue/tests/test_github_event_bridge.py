import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ovue.config import Config
from ovue.github_event_bridge import (
    GitHubEventBridge, GitHubEventStore,
    make_traffic_control_hook, make_ovue_sender, normalize_event, verify_signature,
)
from ovue.http import make_handler
from ovue.traffic_control import TaskStatusStore


SECRET = "throwaway-test-webhook-secret"
REPOSITORY = "owner/repo"


def signed(body, secret=SECRET):
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def pr_payload(action="ready_for_review", merged=False):
    return {
        "action": action,
        "number": 17,
        "repository": {"full_name": REPOSITORY},
        "sender": {"login": "actor"},
        "pull_request": {
            "number": 17,
            "title": "Bridge work",
            "html_url": "https://github.com/owner/repo/pull/17",
            "merged": merged,
            "head": {"sha": "abc123"},
        },
    }


class GitHubEventBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config_path = root / "private-routing.json"
        self.state_path = root / "event-state.json"
        self.config_path.write_text(json.dumps({
            "debounce_seconds": 10,
            "repositories": {
                REPOSITORY: {
                    "routes": {
                        "pull_request.ready_for_review": "@reviewer",
                        "pull_request.closed": "@ops",
                        "pull_request.merged": {"roles": ["@tpm", "@cos"]},
                        "review.approved": "@author",
                        "review.changes_requested": "@author",
                        "check.failed": "@dev",
                    },
                    "required_checks": ["CI"],
                    "traffic_control": {
                        "review.approved": [{
                            "agent_id": "dev-agent",
                            "task": {"task_id": "WB-110", "state": "approved"},
                        }],
                        "check.failed": [{
                            "agent_id": "dev-agent",
                            "task": {"task_id": "WB-110", "state": "changes_requested"},
                        }],
                    },
                },
            },
        }), encoding="utf-8")
        self.sent = []
        self.hooked = []
        self.bridge = GitHubEventBridge(
            SECRET, str(self.config_path), str(self.state_path),
            lambda event, route: (self.sent.append((event, route)) or (200, {"ok": True})),
            self.hooked.append,
        )
        self.at = datetime(2026, 12, 26, tzinfo=timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, payload, event_name="pull_request", delivery="delivery-1", signature=True, at=None):
        body = json.dumps(payload, separators=(",", ":")).encode()
        sig = signed(body) if signature is True else signature
        return self.bridge.handle(event_name, delivery, sig, body, at)

    def test_signature_valid_invalid_missing_and_secret_not_echoed(self):
        body = b'{"event":"private-marker"}'
        self.assertTrue(verify_signature(SECRET, body, signed(body)))
        self.assertFalse(verify_signature(SECRET, body + b"x", signed(body)))
        self.assertFalse(verify_signature(SECRET, body, None))
        self.assertFalse(verify_signature("", body, signed(body)))

        status, response = self.send(pr_payload(), signature=None)
        self.assertEqual(status, 401)
        self.assertNotIn(SECRET, json.dumps(response))
        self.assertEqual(self.sent, [])

    def test_webhook_secret_config_is_not_in_repr(self):
        config = Config.from_env({
            "OVUE_GITHUB_WEBHOOK_SECRET": SECRET,
            "OVUE_GITHUB_EVENT_CONFIG": str(self.config_path),
            "OVUE_GITHUB_EVENT_STATE_PATH": str(self.state_path),
        })
        self.assertEqual(config.github_webhook_secret, SECRET)
        self.assertEqual(config.github_event_config_path, str(self.config_path))
        self.assertEqual(config.github_event_state_path, str(self.state_path))
        self.assertNotIn(SECRET, repr(config))

    def test_normalizes_pr_review_and_configured_required_check_events(self):
        ready = normalize_event("pull_request", pr_payload(), "1")
        closed = normalize_event("pull_request", pr_payload("closed"), "2")
        merged = normalize_event("pull_request", pr_payload("closed", merged=True), "3")
        review_payload = {
            "action": "submitted", "number": 17,
            "repository": {"full_name": REPOSITORY},
            "review": {"state": "changes_requested", "user": {"login": "reviewer"}},
            "pull_request": {"number": 17, "title": "Bridge work"},
        }
        review = normalize_event("pull_request_review", review_payload, "4")
        check_payload = {
            "repository": {"full_name": REPOSITORY}, "context": "CI", "state": "failure",
            "sha": "abc123", "pull_requests": [{"number": 17, "title": "Bridge work"}],
        }
        check = normalize_event("status", check_payload, "5", ("CI",))
        check_run = normalize_event("check_run", {
            "action": "completed", "repository": {"full_name": REPOSITORY},
            "check_run": {
                "name": "CI", "head_sha": "abc123", "conclusion": "failure",
                "pull_requests": [{"number": 17, "title": "Bridge work"}],
            },
        }, "5b", ("CI",))
        startup_failure = normalize_event("check_run", {
            "action": "completed", "repository": {"full_name": REPOSITORY},
            "check_run": {
                "name": "CI", "head_sha": "abc123", "conclusion": "startup_failure",
                "pull_requests": [{"number": 17, "title": "Bridge work"}],
            },
        }, "5c", ("CI",))
        irrelevant_check = normalize_event("status", {**check_payload, "context": "preview"}, "6", ("CI",))

        self.assertEqual(ready.kind, "pull_request.ready_for_review")
        self.assertEqual(closed.kind, "pull_request.closed")
        self.assertEqual(merged.kind, "pull_request.merged")
        self.assertEqual(review.kind, "review.changes_requested")
        self.assertEqual(check.kind, "check.failed")
        self.assertEqual(check.number, 17)
        self.assertEqual(check_run.kind, "check.failed")
        self.assertEqual(check_run.number, 17)
        self.assertEqual(startup_failure.kind, "check.failed")
        self.assertEqual(startup_failure.check_name, "CI")
        self.assertEqual(startup_failure.number, 17)
        self.assertIsNone(irrelevant_check)

    def test_routes_configured_startup_failure_to_subscriber_and_traffic_control(self):
        tasks = TaskStatusStore(str(Path(self.tmp.name) / "startup-failure-tasks.json"))
        tasks.heartbeat_batch("dev-agent", [{"task_id": "WB-110", "state": "active"}], self.at)
        bridge = GitHubEventBridge(
            SECRET, str(self.config_path), str(Path(self.tmp.name) / "startup-failure-events.json"),
            lambda event, route: (self.sent.append((event, route)) or (200, {"ok": True})),
            make_traffic_control_hook(tasks, str(self.config_path)),
        )
        payload = {
            "repository": {"full_name": REPOSITORY},
            "check_run": {
                "name": "CI", "head_sha": "abc123", "conclusion": "startup_failure",
                "pull_requests": [{"number": 17, "title": "Bridge work"}],
            },
            "action": "completed",
        }
        body = json.dumps(payload, separators=(",", ":")).encode()

        status, response = bridge.handle("check_run", "startup-failure", signed(body), body, self.at)

        self.assertEqual(status, 202)
        self.assertEqual(response["event"], "check.failed")
        self.assertEqual(self.sent[0][1], "@dev")
        self.assertEqual(self.sent[0][0].check_name, "CI")
        self.assertEqual(tasks.get("dev-agent", "WB-110")["state"], "changes_requested")

    def test_routes_configured_subscriber_and_hook_once_for_duplicate_delivery(self):
        status, response = self.send(pr_payload(), delivery="same-delivery", at=self.at)
        self.assertEqual((status, response["ok"]), (202, True))
        self.assertEqual(self.sent[0][1], "@reviewer")
        self.assertEqual(self.sent[0][0].kind, "pull_request.ready_for_review")
        self.assertEqual(self.hooked, [self.sent[0][0]])

        status, response = self.send(pr_payload(), delivery="same-delivery", at=self.at + timedelta(seconds=1))
        self.assertEqual(status, 202)
        self.assertTrue(response["duplicate"])
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.hooked), 1)

    def test_debounce_and_delivery_dedupe_survive_restart(self):
        status, _ = self.send(pr_payload(), delivery="first", at=self.at)
        self.assertEqual(status, 202)
        status, response = self.send(pr_payload(), delivery="second", at=self.at + timedelta(seconds=1))
        self.assertEqual(status, 202)
        self.assertTrue(response["debounced"])
        self.assertEqual(len(self.sent), 1)

        restarted = GitHubEventBridge(
            SECRET, str(self.config_path), str(self.state_path),
            lambda event, route: (self.sent.append((event, route)) or (200, {"ok": True})),
        )
        body = json.dumps(pr_payload(), separators=(",", ":")).encode()
        status, response = restarted.handle("pull_request", "first", signed(body), body, self.at)
        self.assertEqual(status, 202)
        self.assertTrue(response["duplicate"])
        self.assertEqual(len(self.sent), 1)

    def test_pending_delivery_is_retryable_after_restart(self):
        body = json.dumps(pr_payload(), separators=(",", ":")).encode()
        first_store = GitHubEventStore(str(self.state_path))
        fingerprint = "pending-fingerprint"
        self.assertEqual(first_store.claim("restart-retry", fingerprint, 10, self.at), "dispatch")

        restarted_store = GitHubEventStore(str(self.state_path))
        restarted = GitHubEventBridge(
            SECRET, str(self.config_path), str(self.state_path),
            lambda event, route: (self.sent.append((event, route)) or (200, {})),
            store=restarted_store,
        )
        status, response = restarted.handle(
            "pull_request", "restart-retry", signed(body), body, self.at + timedelta(seconds=1)
        )
        self.assertEqual(status, 202)
        self.assertEqual(response["event"], "pull_request.ready_for_review")
        self.assertEqual(len(self.sent), 1)

    def test_overlapping_pending_retry_is_retryable_after_first_send_fails(self):
        payload = pr_payload()
        body = json.dumps(payload, separators=(",", ":")).encode()

        for overlap_with_same_delivery_id in (True, False):
            with self.subTest(same_delivery_id=overlap_with_same_delivery_id):
                sender_started = threading.Event()
                release_sender = threading.Event()
                calls = []

                def sender(event, route):
                    calls.append((event, route))
                    if len(calls) == 1:
                        sender_started.set()
                        if not release_sender.wait(timeout=2):
                            return 503, {"ok": False}
                        return 503, {"ok": False}
                    return 200, {"ok": True}

                bridge = GitHubEventBridge(
                    SECRET,
                    str(self.config_path),
                    str(Path(self.tmp.name) / f"overlap-{overlap_with_same_delivery_id}.json"),
                    sender,
                )
                first_delivery = "same-delivery" if overlap_with_same_delivery_id else "first-delivery"
                overlap_delivery = "same-delivery" if overlap_with_same_delivery_id else "overlap-delivery"
                first_result = []
                first_thread = threading.Thread(
                    target=lambda: first_result.append(
                        bridge.handle(
                            "pull_request", first_delivery, signed(body), body, self.at
                        )
                    ),
                    daemon=True,
                )
                first_thread.start()
                try:
                    self.assertTrue(sender_started.wait(timeout=2))
                    overlap_status, overlap_response = bridge.handle(
                        "pull_request",
                        overlap_delivery,
                        signed(body),
                        body,
                        self.at + timedelta(seconds=1),
                    )
                    self.assertEqual(overlap_status, 503)
                    self.assertTrue(overlap_response["error"].endswith("retry is safe"))
                    self.assertEqual(len(calls), 1)
                finally:
                    release_sender.set()
                    first_thread.join(timeout=2)

                self.assertFalse(first_thread.is_alive())
                self.assertEqual(first_result[0][0], 503)

                retry_status, retry_response = bridge.handle(
                    "pull_request",
                    overlap_delivery,
                    signed(body),
                    body,
                    self.at + timedelta(seconds=2),
                )
                self.assertEqual(retry_status, 202)
                self.assertEqual(retry_response["event"], "pull_request.ready_for_review")
                self.assertEqual(len(calls), 2)

    def test_failed_delivery_is_retryable_and_state_does_not_store_secret(self):
        calls = []
        bridge = GitHubEventBridge(
            SECRET, str(self.config_path), str(self.state_path),
            lambda event, route: (calls.append(event) or (503, {})),
        )
        payload = pr_payload()
        body = json.dumps(payload, separators=(",", ":")).encode()
        self.assertEqual(bridge.handle("pull_request", "retryable", signed(body), body, self.at)[0], 503)
        bridge.sender = lambda event, route: (calls.append(event) or (200, {}))
        self.assertEqual(bridge.handle("pull_request", "retryable", signed(body), body, self.at)[0], 202)
        self.assertEqual(len(calls), 2)
        self.assertNotIn(SECRET, self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(self.state_path.stat().st_mode & 0o777, 0o600)

    def test_traffic_control_mapping_hook_updates_task_store(self):
        tasks = TaskStatusStore(str(Path(self.tmp.name) / "tasks.json"))
        tasks.heartbeat_batch("dev-agent", [{"task_id": "WB-110", "state": "active"}], self.at)
        hook = make_traffic_control_hook(tasks, str(self.config_path))
        event = normalize_event("pull_request_review", {
            "action": "submitted", "number": 17, "repository": {"full_name": REPOSITORY},
            "review": {"state": "approved"}, "pull_request": {"number": 17},
        }, "approved")
        hook(event)
        self.assertEqual(tasks.get("dev-agent", "WB-110")["state"], "approved")

    def test_traffic_control_mapping_runs_without_a_subscriber_route(self):
        config = json.loads(self.config_path.read_text(encoding="utf-8"))
        del config["repositories"][REPOSITORY]["routes"]["review.approved"]
        self.config_path.write_text(json.dumps(config), encoding="utf-8")
        tasks = TaskStatusStore(str(Path(self.tmp.name) / "direct-tasks.json"))
        tasks.heartbeat_batch("dev-agent", [{"task_id": "WB-110", "state": "active"}], self.at)
        bridge = GitHubEventBridge(
            SECRET, str(self.config_path), str(Path(self.tmp.name) / "direct-events.json"),
            lambda event, route: self.fail("no Ovue subscriber route should be called"),
            make_traffic_control_hook(tasks, str(self.config_path)),
        )
        payload = {
            "action": "submitted", "number": 17, "repository": {"full_name": REPOSITORY},
            "review": {"state": "approved"}, "pull_request": {"number": 17},
        }
        body = json.dumps(payload, separators=(",", ":")).encode()
        status, response = bridge.handle("pull_request_review", "tc-only", signed(body), body, self.at)
        self.assertEqual(status, 202)
        self.assertTrue(response["ok"])
        self.assertEqual(tasks.get("dev-agent", "WB-110")["state"], "approved")

    def test_sender_uses_existing_ovue_selector_and_delivery_path(self):
        config = object()
        registry = object()
        event = normalize_event("pull_request", pr_payload(), "sender-test")
        with patch("ovue.messaging.routing.parse_route", return_value="parsed-route") as parse_route, \
                patch("ovue.delivery.dispatch.deliver", return_value=(200, {"ok": True})) as deliver:
            sender = make_ovue_sender(lambda: registry, config)
            self.assertEqual(sender(event, "@reviewer"), (200, {"ok": True}))
        parse_route.assert_called_once_with("@reviewer", registry)
        self.assertEqual(deliver.call_args.args[0].route, "parsed-route")
        self.assertIn("pull_request.ready_for_review", deliver.call_args.args[0].prompt)

    def test_http_endpoint_uses_github_signature_without_ovue_secret(self):
        config = Config(
            "127.0.0.1", 0, "", "", "", "", self.tmp.name, "", "",
            task_status_path=str(Path(self.tmp.name) / "tasks.json"),
        )
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
            config, github_event_bridge=self.bridge
        )) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                body = json.dumps(pr_payload(), separators=(",", ":")).encode()
                request = Request(
                    f"http://127.0.0.1:{server.server_port}/github/events",
                    data=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-GitHub-Event": "pull_request",
                        "X-GitHub-Delivery": "http-delivery",
                        "X-Hub-Signature-256": signed(body),
                    },
                    method="POST",
                )
                with urlopen(request) as response:
                    self.assertEqual(response.status, 202)
                    result = json.loads(response.read())
                self.assertEqual(result["event"], "pull_request.ready_for_review")
                self.assertEqual(len(self.sent), 1)

                request = Request(
                    f"http://127.0.0.1:{server.server_port}/github/events",
                    data=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-GitHub-Event": "pull_request",
                        "X-GitHub-Delivery": "missing-signature",
                    },
                    method="POST",
                )
                try:
                    urlopen(request)
                    self.fail("unsigned webhook should be rejected")
                except HTTPError as exc:
                    response_body = exc.read().decode()
                    self.assertEqual(exc.code, 401)
                    self.assertNotIn(SECRET, response_body)
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()

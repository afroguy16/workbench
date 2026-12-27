"""Tests for the thin GitHub webhook adapter calling Traffic Control."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
import unittest

from ovue.github_event_bridge import GitHubEventBridge, normalize_event, verify_signature
from ovue.traffic_control import TaskStatusStore


def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


class GitHubEventBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config_path = self.root / "github-events.json"
        self.state_path = self.root / "github-event-state.json"
        self.task_path = self.root / "task-status.json"
        self.secret = "webhook-secret-123"
        self.at = datetime(2026, 12, 27, 11, 0, tzinfo=timezone.utc)
        self.config_path.write_text(json.dumps({
            "debounce_seconds": 5,
            "repositories": {
                "afroguy16/workbench": {
                    "required_checks": ["Review evidence gate"],
                    "traffic_control": {
                        "review.approved": [
                            {"task_id": "PR-{number}", "action": "handoff", "handoff_to": "@tpm"}
                        ],
                        "pull_request.merged": [
                            {"task_id": "PR-{number}", "action": "state", "state": "done"}
                        ],
                        "check.failed": [
                            {"task_id": "PR-{number}", "action": "reset", "note": "check {check_name} failed"}
                        ],
                    },
                }
            },
        }), encoding="utf-8")
        self.tasks = TaskStatusStore(str(self.task_path))
        self.tasks.start("PR-130", assigned_to="@dev", manager="@tpm", interval_seconds=60, actor="@tpm", at=self.at)
        self.bridge = GitHubEventBridge(self.secret, str(self.config_path), str(self.state_path), self.tasks)

    def tearDown(self):
        self.temp.cleanup()

    def test_signature_and_normalization(self):
        body = b'{"ok":true}'
        sig = _sign(self.secret, body)
        self.assertTrue(verify_signature(self.secret, body, sig))
        self.assertFalse(verify_signature(self.secret, body, "sha256=" + "0" * 64))

        event = normalize_event(
            "pull_request_review",
            {
                "action": "submitted",
                "repository": {"full_name": "afroguy16/workbench"},
                "pull_request": {"number": 130, "title": "Simplify wakeup", "html_url": "https://github.com/afroguy16/workbench/pull/130"},
                "review": {"state": "approved", "user": {"login": "kemi"}},
            },
            "deliv-1",
        )
        self.assertEqual(event.kind, "review.approved")
        self.assertEqual(event.number, 130)

    def test_webhook_calls_traffic_control_handoff_reset_done_and_dedupes(self):
        approved_body = json.dumps({
            "action": "submitted",
            "repository": {"full_name": "afroguy16/workbench"},
            "pull_request": {"number": 130, "title": "Simplify wakeup", "html_url": "https://github.com/afroguy16/workbench/pull/130"},
            "review": {"state": "approved", "user": {"login": "kemi"}},
        }).encode("utf-8")
        st, resp = self.bridge.handle("pull_request_review", "d-1", _sign(self.secret, approved_body), approved_body, at=self.at)
        self.assertEqual((st, resp), (202, {"ok": True, "event": "review.approved"}))
        self.assertEqual(self.tasks.get("PR-130")["assigned_to"], "@tpm")
        self.assertEqual(self.tasks.get("PR-130")["last_event"]["type"], "handoff")

        # Duplicate delivery is ignored without repeating Traffic Control action.
        st_dup, resp_dup = self.bridge.handle("pull_request_review", "d-1", _sign(self.secret, approved_body), approved_body, at=self.at + timedelta(seconds=1))
        self.assertEqual((st_dup, resp_dup), (202, {"ok": True, "duplicate": True, "event": "review.approved"}))

        # Check failure resets countdown.
        fail_body = json.dumps({
            "action": "completed",
            "repository": {"full_name": "afroguy16/workbench"},
            "check_run": {
                "name": "Review evidence gate",
                "head_sha": "abc123",
                "conclusion": "failure",
                "pull_requests": [{"number": 130, "title": "Simplify wakeup", "html_url": "https://github.com/afroguy16/workbench/pull/130"}],
            },
            "sender": {"login": "github-actions"},
        }).encode("utf-8")
        st_chk, _ = self.bridge.handle("check_run", "d-2", _sign(self.secret, fail_body), fail_body, at=self.at + timedelta(seconds=10))
        self.assertEqual(st_chk, 202)
        self.assertEqual(self.tasks.get("PR-130")["last_event"]["type"], "reset")

        # Merged PR marks task done.
        merged_body = json.dumps({
            "action": "closed",
            "repository": {"full_name": "afroguy16/workbench"},
            "pull_request": {"number": 130, "merged": True, "title": "Simplify wakeup", "html_url": "https://github.com/afroguy16/workbench/pull/130", "head": {"sha": "abc123"}},
            "sender": {"login": "kemi"},
        }).encode("utf-8")
        st_m, _ = self.bridge.handle("pull_request", "d-3", _sign(self.secret, merged_body), merged_body, at=self.at + timedelta(seconds=20))
        self.assertEqual(st_m, 202)
        self.assertEqual(self.tasks.get("PR-130")["state"], "done")


if __name__ == "__main__":
    unittest.main()

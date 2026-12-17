"""Tests for the durable Antigravity Remote Agents inbox adapter and HTTP endpoints."""

import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from uuid import UUID

from ovue import antigravity_remote
from ovue.config import Config
from ovue.http import _Server, make_handler
from ovue.http.server import _parse_wait

REMOTE_ID = "44444444-4444-4444-8444-444444444444"
LOCAL_ID = "11111111-1111-4111-8111-111111111111"
CODEX_ID = "22222222-2222-4222-8222-222222222222"
SENDER_ID = "33333333-3333-4333-8333-333333333333"
DEV_ROLE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PROJ_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _http_request(url: str, method: str = "GET", headers: dict = None, body: dict = None,
                  raw_body: bytes = None, timeout: float = 10.0):
    data = raw_body if raw_body is not None else (
        json.dumps(body).encode("utf-8") if body is not None else None
    )
    req_headers = dict(headers or {})
    if data is not None and "Content-Type" not in req_headers:
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


class AntigravityRemoteUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inbox_dir = str(Path(self.tmp.name) / "inbox")

    def test_config_reads_ovue_inbox_dir_and_has_runtime_default(self):
        custom = Config.from_env({"OVUE_INBOX_DIR": self.inbox_dir})
        self.assertEqual(custom.inbox_dir, self.inbox_dir)
        default = Config.from_env({})
        self.assertEqual(default.inbox_dir, os.path.expanduser("~/.gemini/config/ovue/inbox"))

    def test_parse_wait_caps_at_30_seconds_and_rejects_malformed(self):
        self.assertEqual(_parse_wait(""), 0.0)
        self.assertEqual(_parse_wait("wait=0"), 0.0)
        self.assertEqual(_parse_wait("wait=12.5"), 12.5)
        self.assertEqual(_parse_wait("wait=90"), 30.0)
        for bad in ("wait=-1", "wait=abc", "wait=", "wait=nan", "wait=inf", "wait=1&wait=2"):
            with self.subTest(query=bad):
                with self.assertRaises(ValueError):
                    _parse_wait(bad)

    def test_send_read_fifo_persistence_and_idempotent_ack(self):
        first = antigravity_remote.send_message(REMOTE_ID, "first prompt", self.inbox_dir)
        second = antigravity_remote.send_message(REMOTE_ID, "second prompt", self.inbox_dir)
        self.assertTrue(first.ok)
        self.assertTrue(second.ok)
        self.assertNotEqual(first.message_id, second.message_id)
        UUID(first.message_id)
        UUID(second.message_id)

        # Simulate process restart by clearing in-memory wait states.
        with antigravity_remote._states_lock:
            antigravity_remote._states.clear()

        messages = antigravity_remote.read_messages(REMOTE_ID, self.inbox_dir)
        self.assertEqual([m["message_id"] for m in messages], [first.message_id, second.message_id])
        self.assertEqual([m["prompt"] for m in messages], ["first prompt", "second prompt"])
        for msg in messages:
            self.assertRegex(msg["created_at"], ISO_UTC_RE)
        self.assertEqual(antigravity_remote.pending_count(REMOTE_ID, self.inbox_dir), 2)

        acked, already, remaining = antigravity_remote.ack_messages(
            REMOTE_ID, [first.message_id], self.inbox_dir
        )
        self.assertEqual((acked, already, remaining), ([first.message_id], [], 1))

        # Re-acking the same message_id is idempotent even after a restart.
        with antigravity_remote._states_lock:
            antigravity_remote._states.clear()
        acked2, already2, remaining2 = antigravity_remote.ack_messages(
            REMOTE_ID, [first.message_id], self.inbox_dir
        )
        self.assertEqual((acked2, already2, remaining2), ([], [first.message_id], 1))

        # A valid UUID that was never queued for this recipient fails cleanly without mutation.
        never_queued = "88888888-8888-4888-8888-888888888888"
        with self.assertRaises(antigravity_remote.UnknownMessageError) as ctx:
            antigravity_remote.ack_messages(REMOTE_ID, [never_queued], self.inbox_dir)
        self.assertEqual(ctx.exception.unknown_ids, [never_queued])

        # Mixed batch with a pending ID and an unknown ID rejects atomically without mutating state.
        with self.assertRaises(antigravity_remote.UnknownMessageError) as mixed_ctx:
            antigravity_remote.ack_messages(REMOTE_ID, [second.message_id, never_queued], self.inbox_dir)
        self.assertEqual(mixed_ctx.exception.unknown_ids, [never_queued])

        remaining_msgs = antigravity_remote.read_messages(REMOTE_ID, self.inbox_dir)
        self.assertEqual([m["message_id"] for m in remaining_msgs], [second.message_id])

    def test_storage_errors_never_leak_prompt_or_secrets(self):
        blocked = Path(self.tmp.name) / "not-a-dir"
        blocked.write_text("file", encoding="utf-8")
        secret_prompt = "TOP_SECRET_PROMPT_VALUE_12345"
        delivery = antigravity_remote.send_message(REMOTE_ID, secret_prompt, str(blocked))
        self.assertFalse(delivery.ok)
        self.assertIn("unavailable", delivery.error)
        self.assertNotIn(secret_prompt, delivery.error)

        inbox_path = Path(self.inbox_dir)
        inbox_path.mkdir(parents=True, exist_ok=True)
        (inbox_path / f"{REMOTE_ID}.json").write_text("{corrupt", encoding="utf-8")
        bad_delivery = antigravity_remote.send_message(REMOTE_ID, secret_prompt, self.inbox_dir)
        self.assertFalse(bad_delivery.ok)
        self.assertIn("corrupted", bad_delivery.error)
        self.assertNotIn(secret_prompt, bad_delivery.error)
        with self.assertRaises(antigravity_remote.InboxError):
            antigravity_remote.read_messages(REMOTE_ID, self.inbox_dir)


class AntigravityRemoteHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.inbox_dir = root / "inbox"
        projects = root / "projects"
        projects.mkdir()
        (projects / "p.json").write_text(json.dumps({"id": PROJ_ID, "name": "Workbench"}), encoding="utf-8")
        (root / "roles.json").write_text(
            json.dumps({"roles": [{"id": DEV_ROLE, "name": "dev"}]}), encoding="utf-8"
        )
        (root / "roster.json").write_text(json.dumps({"agents": [
            {"name": "Cloud", "conversation_id": REMOTE_ID, "harness": "antigravity-remote",
             "role_id": DEV_ROLE, "project_id": PROJ_ID},
            {"name": "Local", "conversation_id": LOCAL_ID, "harness": "antigravity",
             "role_id": DEV_ROLE, "project_id": PROJ_ID},
            {"name": "Codex", "conversation_id": CODEX_ID, "harness": "codex",
             "workspace_path": str(root), "role_id": DEV_ROLE, "project_id": PROJ_ID},
            {"name": "Sender", "conversation_id": SENDER_ID, "harness": "antigravity-remote",
             "role_id": DEV_ROLE, "project_id": PROJ_ID},
        ]}), encoding="utf-8")
        self.secret = "ovue-test-secret-token"
        self.config = Config(
            "127.0.0.1", 0, self.secret, str(root / "roster.json"),
            str(root / "roles.json"), str(projects), str(root), "", "",
            inbox_dir=str(self.inbox_dir),
        )
        self.server = self._start_server(self.config)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def _start_server(self, config: Config):
        server = _Server(("127.0.0.1", 0), make_handler(config))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def _auth_bearer(self):
        return {"Authorization": f"Bearer {self.secret}"}

    def _auth_header(self):
        return {"X-Ovue-Secret": self.secret}

    def test_post_ovue_persists_across_restart_and_inbox_ack_flow(self):
        status, body = _http_request(
            f"{self.base_url}/ovue", method="POST", headers=self._auth_bearer(),
            body={"message": {"from": "@Sender", "to": "@Cloud", "prompt": "Hello cloud"}},
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["sent"], 1)
        result = body["results"][0]
        self.assertEqual(result["harness"], "antigravity-remote")
        self.assertEqual(result["delivery_state"], "queued")
        first_mid = result["message_id"]
        UUID(first_mid)

        status2, body2 = _http_request(
            f"{self.base_url}/ovue", method="POST", headers=self._auth_header(),
            body={"message": {"from": "@Sender", "to": REMOTE_ID, "prompt": "Second task"}},
        )
        self.assertEqual(status2, 200)
        second_mid = body2["results"][0]["message_id"]

        # Restart HTTP server and clear in-memory states to verify disk durability.
        self.server.shutdown()
        self.server.server_close()
        with antigravity_remote._states_lock:
            antigravity_remote._states.clear()
        restarted = self._start_server(self.config)
        url = f"http://127.0.0.1:{restarted.server_port}"

        # Read via @handle with Authorization: Bearer.
        st, inbox = _http_request(f"{url}/inbox/@Cloud", headers=self._auth_bearer())
        self.assertEqual(st, 200)
        self.assertTrue(inbox["ok"])
        self.assertEqual(inbox["name"], "Cloud")
        self.assertEqual(inbox["conversation_id"], REMOTE_ID)
        self.assertEqual(inbox["count"], 2)
        self.assertEqual([m["message_id"] for m in inbox["messages"]], [first_mid, second_mid])
        self.assertRegex(
            inbox["messages"][0]["prompt"],
            r"^From: @Sender \(Dev\)\nTo: @Cloud\nSent: \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\n\nHello cloud$",
        )
        self.assertRegex(
            inbox["messages"][1]["prompt"],
            r"^From: @Sender \(Dev\)\nTo: @Cloud\nSent: \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\n\nSecond task$",
        )

        # Read via raw conversation_id with X-Ovue-Secret.
        st_id, inbox_id = _http_request(f"{url}/inbox/{REMOTE_ID}", headers=self._auth_header())
        self.assertEqual(st_id, 200)
        self.assertEqual(inbox_id["count"], 2)

        # Status endpoint reports 501 with pending_inbox_count=2.
        st_stat, stat_body = _http_request(f"{url}/status/{REMOTE_ID}", headers=self._auth_bearer())
        self.assertEqual(st_stat, 501)
        self.assertFalse(stat_body["status_supported"])
        self.assertIsNone(stat_body["run_state"])
        self.assertIsNone(stat_body["latest_reply"])
        self.assertEqual(stat_body["pending_inbox_count"], 2)

        # Ack first message via %40Cloud URL-encoded handle.
        st_ack, ack_body = _http_request(
            f"{url}/inbox/%40Cloud/ack", method="POST", headers=self._auth_bearer(),
            body={"message_ids": [first_mid]},
        )
        self.assertEqual(st_ack, 200)
        self.assertEqual(ack_body["acknowledged"], [first_mid])
        self.assertEqual(ack_body["already_acknowledged"], [])
        self.assertEqual(ack_body["remaining"], 1)

        # Idempotent re-ack of first_mid succeeds with 200 after restart.
        restarted.shutdown()
        restarted.server_close()
        with antigravity_remote._states_lock:
            antigravity_remote._states.clear()
        restarted2 = self._start_server(self.config)
        url2 = f"http://127.0.0.1:{restarted2.server_port}"

        st_ack2, ack_body2 = _http_request(
            f"{url2}/inbox/{REMOTE_ID}/ack", method="POST", headers=self._auth_header(),
            body={"message_id": first_mid},
        )
        self.assertEqual(st_ack2, 200)
        self.assertEqual(ack_body2["acknowledged"], [])
        self.assertEqual(ack_body2["already_acknowledged"], [first_mid])
        self.assertEqual(ack_body2["remaining"], 1)

        # Acking a valid UUID that was never queued for this recipient returns 404 without mutating state.
        never_queued = "88888888-8888-4888-8888-888888888888"
        st_unknown, unknown_body = _http_request(
            f"{url2}/inbox/@Cloud/ack", method="POST", headers=self._auth_bearer(),
            body={"message_ids": [second_mid, never_queued]},
        )
        self.assertEqual(st_unknown, 404)
        self.assertFalse(unknown_body["ok"])
        self.assertEqual(unknown_body["unknown_message_ids"], [never_queued])

        # Only second message remains unacknowledged.
        st_after, inbox_after = _http_request(f"{url2}/inbox/@Cloud", headers=self._auth_bearer())
        self.assertEqual(st_after, 200)
        self.assertEqual([m["message_id"] for m in inbox_after["messages"]], [second_mid])

    def test_long_poll_wakes_immediately_on_concurrent_post_without_blocking_health(self):
        poll_result = {}

        def poll():
            started = time.monotonic()
            st, body = _http_request(
                f"{self.base_url}/inbox/@Cloud?wait=10", headers=self._auth_bearer(), timeout=15.0
            )
            poll_result["status"] = st
            poll_result["body"] = body
            poll_result["elapsed"] = time.monotonic() - started

        poller = threading.Thread(target=poll, daemon=True)
        poller.start()
        time.sleep(0.15)

        # Concurrent GET /health must respond immediately while long-poll is waiting.
        health_start = time.monotonic()
        st_health, health_body = _http_request(f"{self.base_url}/health")
        self.assertEqual(st_health, 200)
        self.assertEqual(health_body["status"], "ok")
        self.assertLess(time.monotonic() - health_start, 1.0)

        # Concurrent POST /ovue must wake the waiting poller immediately.
        st_post, post_body = _http_request(
            f"{self.base_url}/ovue", method="POST", headers=self._auth_bearer(),
            body={"message": {"from": "@Sender", "to": "@Cloud", "prompt": "Wake up"}},
        )
        self.assertEqual(st_post, 200)
        poller.join(timeout=5.0)
        self.assertFalse(poller.is_alive())
        self.assertEqual(poll_result["status"], 200)
        self.assertLess(poll_result["elapsed"], 2.0)
        self.assertEqual(poll_result["body"]["count"], 1)
        self.assertEqual(
            poll_result["body"]["messages"][0]["message_id"],
            post_body["results"][0]["message_id"],
        )

    def test_long_poll_returns_empty_after_short_timeout(self):
        started = time.monotonic()
        st, body = _http_request(f"{self.base_url}/inbox/@Cloud?wait=0.15", headers=self._auth_bearer())
        elapsed = time.monotonic() - started
        self.assertEqual(st, 200)
        self.assertEqual(body["count"], 0)
        self.assertEqual(body["messages"], [])
        self.assertGreaterEqual(elapsed, 0.1)
        self.assertLess(elapsed, 2.0)

    def test_authentication_enforced_on_inbox_and_ack(self):
        for method, path, body in (
            ("GET", "/inbox/@Cloud", None),
            ("POST", "/inbox/@Cloud/ack", {"message_ids": [REMOTE_ID]}),
        ):
            for headers in ({}, {"Authorization": "Bearer wrong"}, {"X-Ovue-Secret": "wrong"}):
                with self.subTest(method=method, path=path, headers=headers):
                    st, resp = _http_request(f"{self.base_url}{path}", method=method,
                                             headers=headers, body=body)
                    self.assertEqual(st, 401)
                    self.assertFalse(resp["ok"])

    def test_error_paths_return_clear_codes_without_leaking_secrets(self):
        # Unknown recipients -> 404.
        for path in ("/inbox/@Ghost", "/inbox/99999999-9999-4999-8999-999999999999"):
            st, body = _http_request(f"{self.base_url}{path}", headers=self._auth_bearer())
            self.assertEqual(st, 404)
            self.assertIn("Unknown", body["error"])

        # Wrong harness (local Antigravity or Codex) -> 409.
        for recipient in ("@Local", "@Codex", LOCAL_ID, CODEX_ID):
            st, body = _http_request(f"{self.base_url}/inbox/{recipient}", headers=self._auth_bearer())
            self.assertEqual(st, 409)
            self.assertIn("remote inbox", body["error"])

        # Invalid recipient encoding -> 400.
        st_bad, _ = _http_request(f"{self.base_url}/inbox/bad%2Fpath", headers=self._auth_bearer())
        self.assertEqual(st_bad, 400)

        # Malformed wait -> 400.
        for query in ("wait=-5", "wait=notanumber", "wait=nan", "wait=", "wait=1&wait=2"):
            st, body = _http_request(f"{self.base_url}/inbox/@Cloud?{query}", headers=self._auth_bearer())
            self.assertEqual(st, 400)
            self.assertIn("wait", body["error"])

        # Invalid ack payloads -> 400.
        for payload in (
            {},
            {"message_ids": []},
            {"message_ids": ["not-a-uuid"]},
            {"message_id": "not-a-uuid"},
            {"message_id": REMOTE_ID, "message_ids": [REMOTE_ID]},
        ):
            st, body = _http_request(
                f"{self.base_url}/inbox/@Cloud/ack", method="POST",
                headers=self._auth_bearer(), body=payload,
            )
            self.assertEqual(st, 400)
            self.assertFalse(body["ok"])

        st_nonjson, _ = _http_request(
            f"{self.base_url}/inbox/@Cloud/ack", method="POST",
            headers=self._auth_bearer(), raw_body=b"{not json",
        )
        self.assertEqual(st_nonjson, 400)

        # Corrupted storage -> 500 on /inbox without leaking secrets.
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        (self.inbox_dir / f"{REMOTE_ID}.json").write_text("{broken", encoding="utf-8")
        st_corrupt, corrupt_body = _http_request(f"{self.base_url}/inbox/@Cloud", headers=self._auth_bearer())
        self.assertEqual(st_corrupt, 500)
        self.assertNotIn(self.secret, json.dumps(corrupt_body))


if __name__ == "__main__":
    unittest.main()

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import ANY, Mock, patch

from ovue.harnesses.result import Delivery
from ovue.config import Config
from ovue.delivery.dispatch import deliver
from ovue.delivery.queue_store import QueueError
from ovue.messaging.models import Message
from ovue.registry.identity import registered_agent, target_harness
from ovue.registry.store import load_registry
from ovue.messaging.models import Route

SID = "12345678-1234-7123-8123-123456789abc"
REMOTE_SID = "44444444-4444-4444-8444-444444444444"


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roster = root / "roster.json"
        self.inbox_dir = str(root / "inbox")
        self.agents = [
            {"name": "Legacy", "conversation_id": "old-1", "role_id": "role-dev", "project_id": "p"},
            {"name": "Codex", "session_id": SID, "harness": "codex",
             "workspace_path": str(root), "role_id": "role-dev", "project_id": "p"},
            {"name": "Cloud", "conversation_id": REMOTE_SID, "harness": "antigravity-remote",
             "role_id": "role-dev", "project_id": "p"},
        ]
        self.roster.write_text(json.dumps({"agents": self.agents}))
        (root / "roles").write_text(json.dumps({"roles": [{"id": "role-dev", "name": "dev"}]}))
        self.config = Config("127.0.0.1", 0, "test", str(self.roster),
                             str(root / "roles"), str(root), str(root), "", "",
                             inbox_dir=self.inbox_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mixed_routing_preserves_legacy_and_selects_all_three_harnesses(self):
        registry = load_registry(self.config)
        self.assertEqual(registry.agent_handles["codex"], SID)
        self.assertEqual(registry.agent_handles["cloud"], REMOTE_SID)
        queue = Mock()
        queue.enqueue.return_value = "message-id"
        message = Message("hi", Route(roles=("role-dev",)), sent_at="2026-01-02T03:04:05.000Z")
        with patch("ovue.delivery.dispatch.codex.send_message", return_value=Delivery(True)) as cx, \
             patch("ovue.delivery.dispatch.antigravity_remote.send_message",
                   return_value=Delivery(True, REMOTE_SID, message_id="mid-1")) as ar:
            status, body = deliver(message, registry, self.config, queue)
        self.assertEqual((status, body["sent"]), (200, 3))
        prompt = "To: @Dev\nSent: 2026-01-02T03:04:05.000Z\n\nhi"
        queue.enqueue.assert_called_once_with("old-1", prompt, message.sent_at)
        cx.assert_called_once_with(SID, self.agents[1]["workspace_path"], prompt, executable="codex")
        ar.assert_called_once_with(REMOTE_SID, prompt, inbox_dir=self.inbox_dir)
        self.assertEqual(body["results"][0]["message_id"], "message-id")
        self.assertEqual(body["results"][0]["delivery_state"], "queued")

    def test_antigravity_never_falls_back_to_direct_send_when_queue_fails(self):
        registry = load_registry(self.config)
        queue = Mock()
        queue.enqueue.side_effect = QueueError("storage unavailable")
        with patch("ovue.harnesses.antigravity.agentapi.send_message") as send:
            status, body = deliver(Message("hi", Route(conversations=("old-1",))),
                                   registry, self.config, queue)
        self.assertEqual(status, 502)
        self.assertFalse(body["results"][0]["ok"])
        self.assertEqual(body["results"][0]["error"], "Antigravity queue unavailable")
        send.assert_not_called()

    def test_registered_recipient_can_wait_when_language_server_is_unavailable(self):
        registry = load_registry(self.config)
        queue = Mock()
        queue.enqueue.return_value = "message-id"
        with patch("ovue.delivery.dispatch.conversations.exists", return_value=False) as exists:
            status, body = deliver(Message("hi", Route(conversations=("old-1",))),
                                   registry, self.config, queue)
        self.assertEqual(status, 200)
        self.assertEqual(body["results"][0]["delivery_state"], "queued")
        exists.assert_not_called()
        queue.enqueue.assert_called_once()

    def test_codex_success_reports_queued_state(self):
        registry = load_registry(self.config)
        with patch("ovue.delivery.dispatch.codex.send_message", return_value=Delivery(True, SID)):
            status, body = deliver(Message("hi", Route(conversations=(SID,))), registry, self.config)
        self.assertEqual(status, 200)
        self.assertEqual(body["results"][0]["delivery_state"], "queued")

    def test_antigravity_remote_success_reports_queued_state_and_message_id(self):
        registry = load_registry(self.config)
        status, body = deliver(Message("hi", Route(conversations=(REMOTE_SID,))), registry, self.config)
        self.assertEqual(status, 200)
        item = body["results"][0]
        self.assertEqual(item["harness"], "antigravity-remote")
        self.assertEqual(item["delivery_state"], "queued")
        self.assertTrue(item["message_id"])

    def test_failures_are_reported_without_falling_back(self):
        registry = load_registry(self.config)
        with patch("ovue.delivery.dispatch.codex.send_message", return_value=Delivery(False, SID, "rejected")), \
             patch("ovue.delivery.dispatch.agentapi.send_message") as ag:
            status, body = deliver(Message("hi", Route(conversations=(SID,))), registry, self.config)
        self.assertEqual(status, 502)
        self.assertEqual(body["results"][0]["error"], "rejected")
        ag.assert_not_called()

        with patch("ovue.delivery.dispatch.antigravity_remote.send_message",
                   return_value=Delivery(False, REMOTE_SID, "inbox unavailable")), \
             patch("ovue.delivery.dispatch.agentapi.send_message") as ag:
            status, body = deliver(Message("hi", Route(conversations=(REMOTE_SID,))), registry, self.config)
        self.assertEqual(status, 502)
        self.assertEqual(body["results"][0]["error"], "inbox unavailable")
        ag.assert_not_called()

    def test_unknown_harness_and_ambiguous_sessions_fail(self):
        self.agents[1]["harness"] = "unknown"
        self.roster.write_text(json.dumps({"agents": self.agents}))
        registry = load_registry(self.config)
        status, body = deliver(Message("hi", Route(conversations=(SID,))), registry, self.config)
        self.assertEqual(status, 502)
        self.assertIn("Unsupported", body["results"][0]["error"])
        self.agents.append({"name": "Duplicate", "conversation_id": SID})
        self.roster.write_text(json.dumps({"agents": self.agents}))
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            registered_agent(load_registry(self.config), SID)

    def test_conflicting_session_fields_fail(self):
        with self.assertRaisesRegex(ValueError, "disagree"):
            target_harness({"conversation_id": "a", "session_id": "b"})

    def test_unlisted_legacy_id_still_checks_existence(self):
        with patch("ovue.delivery.dispatch.conversations.exists", return_value=False) as exists:
            status, body = deliver(Message("hi", Route(conversations=("missing",))),
                                   load_registry(self.config), self.config)
        self.assertEqual(status, 502)
        self.assertIn("not found", body["results"][0]["error"])
        exists.assert_called_once_with("missing", self.config, ANY)


if __name__ == "__main__":
    unittest.main()

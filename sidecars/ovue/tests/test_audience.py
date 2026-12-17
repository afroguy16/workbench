"""Check the prompt seen by both harnesses and the recipients selected for it."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from ovue.harnesses.result import Delivery
from ovue.config import Config
from ovue.delivery.dispatch import deliver
from ovue.messaging.payload import parse_message
from ovue.registry.store import load_registry


def uid(number):
    return str(UUID(int=number))


class AudienceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        projects = root / "projects"
        projects.mkdir()
        self.dev, self.qa, self.pa, self.pb = map(uid, (101, 102, 201, 202))
        self.ids = {name: uid(i) for i, name in enumerate(
            ("AgentA", "AgentB", "AgentC", "AgentD", "AgentE", "AgentF", "AgentG"), 1)}
        agents = [
            {"name": "AgentA", "conversation_id": self.ids["AgentA"],
             "role_id": self.dev, "project_id": self.pa},
            {"name": "AgentB", "conversation_id": self.ids["AgentB"], "harness": "codex",
             "workspace_path": str(root), "role_id": self.dev, "project_id": self.pa},
            {"name": "AgentC", "conversation_id": self.ids["AgentC"],
             "role_id": self.qa, "project_id": self.pa},
            {"name": "AgentD", "conversation_id": self.ids["AgentD"],
             "role_id": self.dev, "project_id": self.pb},
            {"name": "AgentE", "conversation_id": self.ids["AgentE"], "harness": "codex",
             "workspace_path": str(root), "role_id": self.dev, "project_id": self.pa},
            {"name": "AgentF", "conversation_id": self.ids["AgentF"],
             "role_id": self.dev, "project_id": self.pa},
            {"name": "AgentG", "conversation_id": self.ids["AgentG"], "harness": "antigravity-remote",
             "role_id": self.dev, "project_id": self.pa},
        ]
        (root / "roster.json").write_text(json.dumps({"agents": agents}))
        (root / "roles.json").write_text(json.dumps({"roles": [
            {"id": self.dev, "name": "dev"}, {"id": self.qa, "name": "qa"}]}))
        for name, pid in (("ProjectA", self.pa), ("ProjectB", self.pb)):
            (projects / f"{name}.json").write_text(json.dumps({"id": pid, "name": name}))
        self.config = Config("127.0.0.1", 0, "test", str(root / "roster.json"),
                             str(root / "roles.json"), str(projects), str(root), "", "",
                             inbox_dir=str(root / "inbox"))
        self.registry = load_registry(self.config)

    def send(self, body):
        message = parse_message(json.dumps(body).encode(), "application/json", self.registry)
        queue = Mock()
        queue.enqueue.return_value = "test-message-id"
        with patch("ovue.delivery.dispatch.conversations.exists", return_value=True), \
             patch("ovue.delivery.dispatch.codex.send_message", return_value=Delivery(True)) as cx, \
             patch("ovue.delivery.dispatch.antigravity_remote.send_message",
                   return_value=Delivery(True, message_id=uid(900))) as ar:
            status, result = deliver(message, self.registry, self.config, queue)
        calls = [(call.args[0], call.args[1]) for call in queue.enqueue.call_args_list]
        calls += [(call.args[0], call.args[2]) for call in cx.call_args_list]
        calls += [(call.args[0], call.args[1]) for call in ar.call_args_list]
        for _, prompt in calls:
            self.assertIn(f"Sent: {message.sent_at}\n", prompt)
        calls = [(cid, prompt.replace(f"Sent: {message.sent_at}\n", "")) for cid, prompt in calls]
        return status, result, calls

    def test_labels_and_targets_on_all_harnesses(self):
        cases = [
            ("@AgentB", "@AgentB", {"AgentB"}),
            ("@AgentC", "@AgentC", {"AgentC"}),
            ("@AgentG", "@AgentG", {"AgentG"}),
            ({"conversations": ["@AgentB", "@AgentC", "@AgentG"]},
             "@AgentB, @AgentC, @AgentG", {"AgentB", "AgentC", "AgentG"}),
            ({"roles": ["@dev"]}, "@Dev", {"AgentB", "AgentD", "AgentE", "AgentF", "AgentG"}),
            ({"roles": ["@dev"], "projects": ["@ProjectA"]},
             "@Dev in @ProjectA", {"AgentB", "AgentE", "AgentF", "AgentG"}),
            ({"conversations": ["@AgentB", "@AgentC"], "roles": ["@dev"], "projects": ["@ProjectA"]},
             "@AgentB, @AgentC, @Dev in @ProjectA", {"AgentB", "AgentC", "AgentE", "AgentF", "AgentG"}),
        ]
        for route, audience, expected in cases:
            with self.subTest(route=route):
                status, result, calls = self.send({
                    "id": {"name": "External", "role": "qa"},
                    "message": {"from": "@agentA", "to": route, "prompt": "hello"}})
                self.assertEqual(status, 200)
                self.assertEqual(result["sent"], len(expected))
                self.assertEqual({cid for cid, _ in calls}, {self.ids[n] for n in expected})
                self.assertEqual(len(calls), len(expected))
                for _, prompt in calls:
                    sender_exclusion = "Except: sender @AgentA\n" if isinstance(route, dict) and "roles" in route else ""
                    self.assertEqual(prompt, f"From: @AgentA (Dev)\nTo: {audience}\n"
                                             f"{sender_exclusion}Caller: name=External, role=qa\n\nhello")
                    labels = prompt.split("\n\n", 1)[0]
                    for routing_id in [*self.ids.values(), self.dev, self.qa, self.pa, self.pb]:
                        self.assertNotIn(routing_id, labels)

    def test_exclusions_sender_and_overlap_apply_after_selection(self):
        route = {"conversations": ["@AgentB", "@AgentC", "@AgentD", "@AgentE", "@AgentA"],
                 "roles": ["@dev"], "projects": ["@ProjectA"],
                 "exclude": {"conversations": ["@AgentE"], "roles": ["@qa"],
                             "projects": ["@ProjectB"]}}
        status, result, calls = self.send({"message": {
            "from": "@AgentA", "to": route, "prompt": "hello"}})
        self.assertEqual((status, result["sent"]), (200, 3))
        expected = ("From: @AgentA (Dev)\nTo: @AgentB, @AgentC, @AgentD, @AgentE, @AgentA, "
                    "@Dev in @ProjectA\nExcept: @AgentE, role @QA, project @ProjectB, "
                    "sender @AgentA\n\nhello")
        self.assertCountEqual(calls, [
            (self.ids["AgentB"], expected),
            (self.ids["AgentF"], expected),
            (self.ids["AgentG"], expected),
        ])
        for _, prompt in calls:
            for routing_id in [*self.ids.values(), self.dev, self.qa, self.pa, self.pb]:
                self.assertNotIn(routing_id, prompt.split("\n\n", 1)[0])

    def test_missing_and_unregistered_sender_never_become_agent_identity(self):
        for sender in (None, uid(999)):
            with self.subTest(sender=sender):
                message = {"to": "@AgentB", "prompt": "hello"}
                if sender:
                    message["from"] = sender
                _, _, calls = self.send({"id": {"name": "AgentA", "role": "dev"},
                                         "message": message})
                self.assertEqual(calls[0][1], "To: @AgentB\nCaller: name=AgentA, role=dev\n\nhello")
                self.assertNotIn("From:", calls[0][1])

    def test_raw_registered_ids_use_names_and_unknown_ids_are_not_displayed(self):
        _, _, calls = self.send({"message": {"from": self.ids["AgentA"],
            "to": self.ids["AgentB"], "prompt": "hello"}})
        self.assertEqual(calls[0][1], "From: @AgentA (Dev)\nTo: @AgentB\n\nhello")
        _, _, calls = self.send({"message": {"to": uid(999), "prompt": "hello"}})
        self.assertEqual(calls[0][1], "To: unregistered conversation\n\nhello")

    def test_project_only(self):
        _, _, calls = self.send({"message": {"to": {"projects": ["@ProjectB"]}, "prompt": "hello"}})
        self.assertEqual(calls[0][1], "To: agents in @ProjectB\n\nhello")

    def test_registered_sender_requires_a_resolvable_role_before_any_delivery(self):
        for role_id in (None, "", uid(999)):
            with self.subTest(role_id=role_id):
                self.registry.agents[0]["role_id"] = role_id
                status, result, calls = self.send({"message": {
                    "from": "@AgentA", "to": {"conversations": ["@AgentB", "@AgentC"]},
                    "prompt": "hello"}})
                self.assertEqual(status, 503)
                self.assertEqual(result["error"], "Registered sender role is missing or unknown")
                self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()

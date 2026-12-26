from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ovue.traffic_control import TaskStatusStore, validate_heartbeat_request


class TrafficControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "task-status.json")
        self.store = TaskStatusStore(self.path)
        self.at = datetime(2026, 12, 26, tzinfo=timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def update(self, task_id, state, **kwargs):
        item = {"task_id": task_id, "state": state, "debounce_seconds": 2,
                "cooldown_seconds": 30, **kwargs}
        return self.store.heartbeat_batch("agent-a", [item], self.at)[0]

    def test_batch_heartbeat_refreshes_all_tasks_and_same_state_is_silent(self):
        agent, tasks = validate_heartbeat_request({"agent_id": "agent-a", "tasks": [
            {"task_id": "one", "state": "active"},
            {"task_id": "two", "state": "blocked", "note": "waiting", "subscribers": "@review"},
        ]})
        self.assertEqual(agent, "agent-a")
        self.assertEqual(len(self.store.heartbeat_batch(agent, tasks, self.at)), 2)
        self.assertEqual(self.store.run_due(lambda _event: (200, {}), self.at + timedelta(seconds=5)), 0)
        later = self.at + timedelta(minutes=1)
        refreshed = self.store.heartbeat_batch("agent-a", [
            {"task_id": "one", "state": "active"},
            {"task_id": "two", "state": "blocked", "note": "still waiting", "subscribers": "@review"},
        ], later)
        self.assertTrue(all(item["heartbeat_at"].endswith("Z") for item in refreshed))
        self.assertEqual(refreshed[1]["state_changed_at"], "2026-12-26T00:00:00Z")
        self.assertEqual(refreshed[1]["note"], "still waiting")
        self.assertEqual(self.store.run_due(lambda _event: (200, {}), later + timedelta(seconds=5)), 0)

    def test_actionable_transition_dispatches_after_debounce_to_its_selector(self):
        self.update("one", "active", subscribers="@review")
        self.update("two", "active", subscribers="@ops")
        transition_at = self.at + timedelta(seconds=1)
        self.store.heartbeat_batch("agent-a", [{"task_id": "one", "state": "ready_for_review",
            "note": "PR ready", "subscribers": "@review", "debounce_seconds": 2,
            "cooldown_seconds": 30}], transition_at)
        sent = []
        self.assertEqual(self.store.run_due(lambda event: (sent.append(event) or 200, {}),
                                            transition_at + timedelta(seconds=1)), 0)
        self.assertEqual(self.store.run_due(lambda event: (sent.append(event) or 200, {}),
                                            transition_at + timedelta(seconds=2)), 1)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["subscribers"], "@review")
        self.assertEqual(sent[0]["transition"]["from_state"], "active")
        self.assertEqual(sent[0]["state"], "ready_for_review")
        self.assertEqual(self.store.get("agent-a", "two")["state"], "active")

    def test_cooldown_suppresses_dispatch_until_window_ends(self):
        self.update("one", "active", subscribers="@review", debounce_seconds=0, cooldown_seconds=30)
        first = self.at + timedelta(seconds=1)
        self.store.heartbeat_batch("agent-a", [{"task_id": "one", "state": "blocked",
            "subscribers": "@review", "debounce_seconds": 0, "cooldown_seconds": 30}], first)
        calls = []
        sender = lambda event: (calls.append(event) or 200, {})
        self.assertEqual(self.store.run_due(sender, first), 1)
        second = first + timedelta(seconds=1)
        self.store.heartbeat_batch("agent-a", [{"task_id": "one", "state": "changes_requested",
            "subscribers": "@review", "debounce_seconds": 0, "cooldown_seconds": 30}], second)
        self.assertEqual(self.store.run_due(sender, second + timedelta(seconds=1)), 0)
        self.assertEqual(self.store.run_due(sender, first + timedelta(seconds=31)), 1)
        self.assertEqual([event["state"] for event in calls], ["blocked", "changes_requested"])

    def test_status_and_pending_transition_survive_restart(self):
        self.update("one", "active", subscribers="@review", debounce_seconds=0)
        self.store.heartbeat_batch("agent-a", [{"task_id": "one", "state": "approved",
            "note": "accepted", "subscribers": "@review", "debounce_seconds": 0,
            "cooldown_seconds": 30}], self.at + timedelta(seconds=1))
        restarted = TaskStatusStore(self.path)
        status = restarted.get("agent-a", "one")
        self.assertEqual(status["state"], "approved")
        self.assertEqual(status["previous_state"], "active")
        self.assertEqual(status["note"], "accepted")
        self.assertIsNotNone(status["pending_transition"])
        sent = []
        self.assertEqual(restarted.run_due(lambda event: (sent.append(event) or 200, {}),
                                           self.at + timedelta(seconds=1)), 1)
        self.assertEqual(sent[0]["state"], "approved")

    def test_transition_back_to_non_actionable_cancels_pending_notification(self):
        self.update("one", "active", subscribers="@review", debounce_seconds=5)
        self.store.heartbeat_batch("agent-a", [{"task_id": "one", "state": "blocked",
            "subscribers": "@review", "debounce_seconds": 5}], self.at + timedelta(seconds=1))
        self.store.heartbeat_batch("agent-a", [{"task_id": "one", "state": "active",
            "subscribers": "@review", "debounce_seconds": 5}], self.at + timedelta(seconds=2))
        sent = []
        self.assertEqual(self.store.run_due(lambda event: (sent.append(event) or 200, {}),
                                            self.at + timedelta(seconds=20)), 0)
        self.assertEqual(sent, [])

    def test_dispatch_uses_only_transition_task_selector(self):
        from ovue.traffic_control import dispatch_transition

        event = {"agent_id": "agent-a", "task_id": "one", "state": "blocked",
                 "note": "needs input", "subscribers": "@ops", "transition": {
                     "from_state": "active", "changed_at": "2026-12-26T00:00:01Z"}}
        with patch("ovue.delivery.dispatch.deliver", return_value=(200, {"ok": True})) as deliver, \
             patch("ovue.messaging.routing.parse_route", return_value="parsed-ops") as parse_route:
            self.assertEqual(dispatch_transition(event, object(), object()), (200, {"ok": True}))
        parse_route.assert_called_once_with("@ops", deliver.call_args.args[1])
        self.assertEqual(deliver.call_args.args[0].route, "parsed-ops")
        self.assertIn("Task: one", deliver.call_args.args[0].prompt)


if __name__ == "__main__":
    unittest.main()

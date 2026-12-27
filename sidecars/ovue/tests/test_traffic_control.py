"""Tests for Traffic Control stopwatch, status board, role routing, and event log."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from ovue.registry.identity import Registry
from ovue.traffic_control import TaskStatusStore, TrafficControlError, resolve_least_busy_target


def _sample_registry() -> Registry:
    return Registry(
        agents=[
            {"name": "DevA", "role": "@dev", "role_id": "role-dev", "conversation_id": "11111111-1111-4111-8111-111111111111", "harness": "codex", "status": "active"},
            {"name": "DevB", "role": "@dev", "role_id": "role-dev", "conversation_id": "22222222-2222-4222-8222-222222222222", "harness": "codex", "status": "active"},
            {"name": "Ola", "role": "@tpm", "role_id": "role-tpm", "conversation_id": "33333333-3333-4333-8333-333333333333", "harness": "codex", "status": "active"},
        ],
        agent_handles={
            "deva": "11111111-1111-4111-8111-111111111111",
            "devb": "22222222-2222-4222-8222-222222222222",
            "ola": "33333333-3333-4333-8333-333333333333",
        },
        role_handles={"dev": "role-dev", "tpm": "role-tpm"},
        role_names={"role-dev": "dev", "role-tpm": "tpm"},
    )


class TrafficControlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "task-status.json"
        self.store = TaskStatusStore(str(self.path))
        self.at = datetime(2026, 12, 27, 11, 0, tzinfo=timezone.utc)
        self.registry = _sample_registry()

    def tearDown(self):
        self.temp.cleanup()

    def test_start_reset_and_write_only_event_log_with_virtual_last_event(self):
        task = self.store.start(
            "WB-130",
            title="Simplify wakeup",
            assigned_to="@DevA",
            manager="@tpm",
            interval_seconds=60,
            max_resets=2,
            actor="@tpm",
            at=self.at,
        )
        self.assertEqual(task["state"], "active")
        self.assertEqual(task["last_event"]["type"], "start")
        self.assertEqual(len(task["events"]), 1)

        # Pure reads never append events.
        read_one = self.store.get("WB-130")
        listed = self.store.list_tasks()
        self.assertEqual(len(read_one["events"]), 1)
        self.assertEqual(len(listed[0]["events"]), 1)
        self.assertEqual(read_one["last_event"]["id"], task["last_event"]["id"])

        # Reset restarts X countdown and appends a reset event.
        reset_task = self.store.reset("WB-130", actor="@DevA", note="running tests", at=self.at + timedelta(seconds=30))
        self.assertEqual(reset_task["resets_used"], 1)
        self.assertEqual(reset_task["last_event"]["type"], "reset")
        self.assertEqual(reset_task["next_ping_at"], "2026-12-27T11:01:30Z")

    def test_least_busy_role_selection(self):
        self.store.start("T1", assigned_to="@DevA", manager="@tpm", actor="@tpm", at=self.at)
        picked = self.store.start(
            "T2",
            assigned_to="@dev",
            manager="@tpm",
            actor="@tpm",
            registry=self.registry,
            at=self.at + timedelta(seconds=1),
        )
        self.assertEqual(picked["assigned_to"], "@DevB")
        self.assertEqual(resolve_least_busy_target("@DevA", self.store._tasks, self.registry), "@DevA")

    def test_silence_expiry_pings_assigned_first_then_escalates_to_manager(self):
        sent = []
        self.store.start(
            "WB-130",
            assigned_to="@DevA",
            manager="@tpm",
            interval_seconds=60,
            follow_up_seconds=30,
            max_resets=2,
            actor="@tpm",
            at=self.at,
        )
        # Before X expires: nothing sent.
        self.assertEqual(self.store.run_due(lambda n: (sent.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=59)), 0)

        # At X expiry: ping assigned_to directly first.
        self.assertEqual(self.store.run_due(lambda n: (sent.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=60)), 1)
        self.assertEqual(sent[-1]["kind"], "silence_ping")
        self.assertEqual(sent[-1]["target"], "@DevA")

        # Still silent after follow-up window: escalate to manager.
        self.assertEqual(self.store.run_due(lambda n: (sent.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=90)), 1)
        self.assertEqual(sent[-1]["kind"], "escalate")
        self.assertEqual(sent[-1]["target"], "@tpm")

    def test_inquire_dedupes_against_recent_nudge(self):
        sent = []
        self.store.start(
            "WB-130", assigned_to="@DevA", manager="@tpm", interval_seconds=60, actor="@tpm", at=self.at
        )
        t1 = self.store.inquire("WB-130", actor="@tpm", at=self.at + timedelta(seconds=10))
        self.assertFalse(t1["last_event"]["data"]["deduped"])
        t2 = self.store.inquire("WB-130", actor="@tpm", at=self.at + timedelta(seconds=20))
        self.assertTrue(t2["last_event"]["data"]["deduped"])
        self.store.run_due(lambda n: (sent.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=20))
        self.assertEqual(len(sent), 1)

    def test_done_autostarts_next_queued_task_or_notifies_manager_idle(self):
        sent = []
        self.store.start("T1", assigned_to="@DevA", manager="@tpm", actor="@tpm", at=self.at)
        self.store.start("T2", assigned_to="@DevA", manager="@tpm", state="paused", queued=True, actor="@tpm", at=self.at + timedelta(seconds=1))

        self.store.transition("T1", state="done", actor="@DevA", at=self.at + timedelta(seconds=5))
        t2 = self.store.get("T2")
        self.assertEqual(t2["state"], "active")
        self.assertEqual(t2["last_event"]["type"], "auto_start")

        self.store.transition("T2", state="done", actor="@DevA", at=self.at + timedelta(seconds=10))
        self.store.run_due(lambda n: (sent.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=10))
        self.assertEqual([n["kind"] for n in sent], ["auto_start", "idle"])
        self.assertEqual(sent[1]["target"], "@tpm")

    def test_blocked_handoff_pause_resume_and_restart_persistence(self):
        self.store.start("T1", assigned_to="@DevA", manager="@tpm", interval_seconds=60, actor="@tpm", at=self.at)
        blocked = self.store.transition(
            "T1", state="blocked", unblocker="admin", reason="waiting on DNS", actor="@DevA", at=self.at + timedelta(seconds=5)
        )
        self.assertEqual(blocked["state"], "blocked")
        self.assertEqual(blocked["unblocker"], "admin")

        handed = self.store.transition("T1", handoff_to="@DevB", actor="@DevA", at=self.at + timedelta(seconds=10))
        self.assertEqual(handed["state"], "active")
        self.assertEqual(handed["assigned_to"], "@DevB")

        self.store.pause(actor="@tpm", at=self.at + timedelta(seconds=12))
        reloaded = TaskStatusStore(str(self.path))
        self.assertTrue(reloaded.global_paused)
        self.assertEqual(reloaded.get("T1")["assigned_to"], "@DevB")
        reloaded.resume(actor="@tpm", at=self.at + timedelta(seconds=15))
        self.assertFalse(reloaded.global_paused)

        with self.assertRaises(TrafficControlError):
            reloaded.transition("missing", state="done", actor="@tpm")

    def test_migrates_v1_task_records_without_data_loss(self):
        pending_tx = {
            "id": "tx-1",
            "from_state": "active",
            "state": "blocked",
            "note": "waiting on DNS",
            "changed_at": "2026-12-27T09:50:00Z",
            "not_before": "2026-12-27T09:50:02Z",
            "retry_after": None,
        }
        self.path.write_text(
            '{"version": 1, "tasks": ['
            '{"agent_id": "agent-a", "task_id": "WB-99", "state": "blocked", "note": "waiting on DNS", '
            '"previous_state": "active", "debounce_seconds": 5, "cooldown_seconds": 45, '
            '"last_notified_at": "2026-12-27T09:40:00Z", '
            f'"pending_transition": {json.dumps(pending_tx)}, '
            '"heartbeat_at": "2026-12-27T10:00:00Z", "state_changed_at": "2026-12-27T09:50:00Z", '
            '"subscribers": "@tpm"}, '
            '{"agent_id": "agent-b", "task_id": "WB-100", "state": "merged", "note": null, '
            '"heartbeat_at": "2026-12-27T10:05:00Z", "state_changed_at": "2026-12-27T10:05:00Z", '
            '"subscribers": null}'
            ']}',
            encoding="utf-8",
        )
        migrated = TaskStatusStore(str(self.path))
        wb99 = migrated.get("WB-99")
        wb100 = migrated.get("WB-100")
        self.assertIsNotNone(wb99)
        self.assertEqual(wb99["state"], "blocked")
        self.assertEqual(wb99["previous_state"], "active")
        self.assertEqual(wb99["debounce_seconds"], 5)
        self.assertEqual(wb99["cooldown_seconds"], 45)
        self.assertEqual(wb99["last_notified_at"], "2026-12-27T09:40:00Z")
        self.assertEqual(wb99["pending_transition"], pending_tx)
        self.assertEqual(wb99["assigned_to"], "@agent-a")
        self.assertEqual(wb99["manager"], "@tpm")
        self.assertEqual(wb99["reason"], "waiting on DNS")
        self.assertEqual(wb99["last_event"]["type"], "migrated_v1")
        self.assertEqual(wb100["state"], "done")
        self.assertEqual(len(migrated._outbox), 1)

        # Writing a new task preserves migrated records, v1 fields, and queued pending_transition across restart.
        migrated.start("WB-130", assigned_to="@DevA", manager="@tpm", actor="@tpm", at=self.at)
        reloaded = TaskStatusStore(str(self.path))
        wb99_reloaded = reloaded.get("WB-99")
        self.assertEqual(wb99_reloaded["state"], "blocked")
        self.assertEqual(wb99_reloaded["previous_state"], "active")
        self.assertEqual(wb99_reloaded["debounce_seconds"], 5)
        self.assertEqual(wb99_reloaded["cooldown_seconds"], 45)
        self.assertEqual(wb99_reloaded["last_notified_at"], "2026-12-27T09:40:00Z")
        self.assertEqual(wb99_reloaded["pending_transition"], pending_tx)
        self.assertEqual(reloaded.get("WB-100")["state"], "done")
        self.assertEqual(reloaded.get("WB-130")["state"], "active")

        # Restarted store delivers the migrated pending_transition notification exactly once.
        delivered = []
        self.assertEqual(reloaded.run_due(lambda n: (delivered.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=1)), 1)
        self.assertEqual([n["kind"] for n in delivered], ["pending_transition"])
        self.assertEqual(delivered[0]["task_id"], "WB-99")
        self.assertIsNone(reloaded.get("WB-99")["pending_transition"])

        reloaded_after = TaskStatusStore(str(self.path))
        self.assertEqual(reloaded_after.run_due(lambda n: (delivered.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=2)), 0)
        self.assertEqual(len(delivered), 1)

        # Duplicate task_id across different agents fails closed instead of silently overwriting.
        dup_path = Path(self.temp.name) / "dup-v1.json"
        dup_path.write_text(
            '{"version": 1, "tasks": ['
            '{"agent_id": "agent-a", "task_id": "WB-99", "state": "active", '
            '"heartbeat_at": "2026-12-27T10:00:00Z", "state_changed_at": "2026-12-27T09:50:00Z"}, '
            '{"agent_id": "agent-b", "task_id": "WB-99", "state": "blocked", '
            '"heartbeat_at": "2026-12-27T10:05:00Z", "state_changed_at": "2026-12-27T10:05:00Z"}'
            ']}',
            encoding="utf-8",
        )
        with self.assertRaises(TrafficControlError):
            TaskStatusStore(str(dup_path))

        # Malformed v1 records fail closed.
        bad_path = Path(self.temp.name) / "bad-v1.json"
        bad_path.write_text('{"version": 1, "tasks": [{"agent_id": "a", "task_id": "bad"}]}', encoding="utf-8")
        with self.assertRaises(TrafficControlError):
            TaskStatusStore(str(bad_path))

    def test_max_resets_still_pings_assigned_first_before_escalating(self):
        sent = []
        self.store.start(
            "WB-130",
            assigned_to="@DevA",
            manager="@tpm",
            interval_seconds=60,
            follow_up_seconds=30,
            max_resets=1,
            actor="@tpm",
            at=self.at,
        )
        self.store.reset("WB-130", actor="@DevA", at=self.at + timedelta(seconds=10))
        # At X expiry (11:01:10Z), resets_used (1) >= max_resets (1), must STILL ping assigned_to first.
        self.assertEqual(self.store.run_due(lambda n: (sent.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=70)), 1)
        self.assertEqual(sent[-1]["kind"], "silence_ping")
        self.assertEqual(sent[-1]["target"], "@DevA")

        # After follow-up window (11:01:40Z), escalate to manager with max_resets_reached.
        self.assertEqual(self.store.run_due(lambda n: (sent.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=100)), 1)
        self.assertEqual(sent[-1]["kind"], "escalate")
        self.assertEqual(sent[-1]["target"], "@tpm")
        self.assertEqual(sent[-1]["reason"], "max_resets_reached")

    def test_outbox_retains_failed_or_non_2xx_notifications_until_delivered(self):
        self.store.start("WB-130", assigned_to="@DevA", manager="@tpm", interval_seconds=60, actor="@tpm", at=self.at)
        self.store.transition("WB-130", state="blocked", reason="DNS", actor="@DevA", at=self.at + timedelta(seconds=5))

        # First attempt returns 503 -> retained in outbox.
        self.assertEqual(self.store.run_due(lambda _n: (503, {"ok": False}), self.at + timedelta(seconds=5)), 0)
        self.assertEqual(len(self.store._outbox), 1)

        # Second attempt raises exception -> still retained in outbox.
        def boom(_n):
            raise RuntimeError("network down")

        self.assertEqual(self.store.run_due(boom, self.at + timedelta(seconds=6)), 0)
        self.assertEqual(len(self.store._outbox), 1)

        # Third attempt returns 200 -> delivered and cleared from outbox.
        delivered = []
        self.assertEqual(self.store.run_due(lambda n: (delivered.append(n) or 200, {"ok": True}), self.at + timedelta(seconds=7)), 1)
        self.assertEqual(len(self.store._outbox), 0)
        self.assertEqual(delivered[0]["kind"], "blocked")


if __name__ == "__main__":
    unittest.main()

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ovue.config import Config
from ovue.registry.identity import Registry
from ovue.scheduler import ScheduleError, ScheduleStore, dispatch_schedule


START = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
PROMPT = "  Keep this exact text.\n\nDo not interpret the wording.  "
TARGET = {"roles": ["@dev"], "projects": ["@work"],
          "exclude": {"conversations": ["@skip"], "roles": ["@qa"]}}
REGISTRY = Registry(
    agents=[], agent_handles={"skip": "session-skip"},
    role_handles={"dev": "role-dev", "qa": "role-qa"},
    project_handles={"work": "project-work"},
)


def request(**changes):
    value = {"prompt": PROMPT, "target": TARGET, "interval_seconds": 10,
             "max_runs": None, "expires_at": None}
    value.update(changes)
    return value


class ScheduleStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "schedules.json")
        self.store = ScheduleStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_preserves_raw_prompt_selector_and_private_storage(self):
        schedule = self.store.create(request(), "test-client", START)
        self.assertEqual(schedule["prompt"], PROMPT)
        self.assertEqual(schedule["target"], TARGET)
        self.assertEqual(schedule["state"], "draft")
        self.assertEqual(schedule["events"][0]["actor"], "test-client")
        self.assertNotIn("prompt", schedule["events"][0])
        self.assertEqual(Path(self.path).stat().st_mode & 0o777, 0o600)

    def test_validate_rejects_bad_interval_limit_or_timezone(self):
        for changes in ({"interval_seconds": 0}, {"interval_seconds": True},
                        {"max_runs": 0}, {"max_runs": False},
                        {"expires_at": "2026-12-25T12:00:00"}):
            with self.subTest(changes=changes), self.assertRaises(ScheduleError):
                self.store.create(request(**changes), "client", START)

    def test_lifecycle_and_edits_have_explicit_transitions(self):
        schedule = self.store.create(request(), "client", START)
        sid = schedule["id"]
        active = self.store.transition(sid, "activate", "client", START)
        self.assertEqual(active["state"], "active")
        with self.assertRaisesRegex(ScheduleError, "Only draft or paused"):
            self.store.update(sid, request(prompt="edited"), "client", START)
        self.assertEqual(active["next_run_at"], "2026-12-25T12:00:10Z")
        paused = self.store.transition(sid, "pause", "client", START + timedelta(seconds=2))
        self.assertEqual(paused["state"], "paused")
        edited = self.store.update(sid, request(prompt="edited"), "client", START + timedelta(seconds=3))
        self.assertEqual(edited["prompt"], "edited")
        resumed = self.store.transition(sid, "resume", "client", START + timedelta(seconds=4))
        self.assertEqual(resumed["state"], "active")
        paused = self.store.transition(sid, "pause", "client", START + timedelta(seconds=5))
        self.assertEqual(paused["state"], "paused")
        archived = self.store.transition(sid, "archive", "client", START + timedelta(seconds=6))
        self.assertEqual(archived["state"], "archived")
        with self.assertRaises(ScheduleError):
            self.store.transition(sid, "resume", "client", START + timedelta(seconds=7))

    def test_expired_before_activation_and_at_due_time_is_terminal(self):
        expired_early = self.store.create(
            request(expires_at="2026-12-25T12:00:02Z"), "client", START)
        result = self.store.transition(expired_early["id"], "activate", "client",
                                       START + timedelta(seconds=2))
        self.assertEqual(result["state"], "expired")
        expired_due = self.store.create(request(expires_at="2026-12-25T12:00:11Z"), "client", START)
        self.store.transition(expired_due["id"], "activate", "client", START)
        attempts = self.store.run_due(lambda: REGISTRY,
                                      lambda _schedule, _registry: (200, {"ok": True}),
                                      START + timedelta(seconds=11))
        self.assertEqual(attempts, 0)
        self.assertEqual(self.store.get(expired_due["id"])["state"], "expired")
        paused_expiry = self.store.create(
            request(expires_at="2026-12-25T12:00:04Z"), "client", START)
        self.store.transition(paused_expiry["id"], "activate", "client", START)
        self.store.transition(paused_expiry["id"], "pause", "client", START + timedelta(seconds=1))
        attempts = self.store.run_due(lambda: REGISTRY,
                                      lambda _schedule, _registry: (200, {"ok": True}),
                                      START + timedelta(seconds=4))
        self.assertEqual(attempts, 0)
        self.assertEqual(self.store.get(paused_expiry["id"])["state"], "expired")

    def test_due_schedules_are_independent_failures_are_not_successes_and_limit_completes(self):
        limited = self.store.create(request(max_runs=1), "client", START)
        failing = self.store.create(request(), "client", START)
        self.store.transition(limited["id"], "activate", "client", START)
        self.store.transition(failing["id"], "activate", "client", START)
        calls = []

        def send(schedule, registry):
            calls.append((schedule["id"], registry))
            if schedule["id"] == failing["id"]:
                raise RuntimeError("credential or prompt must not be logged")
            return 200, {"ok": True}

        attempts = self.store.run_due(lambda: REGISTRY, send, START + timedelta(seconds=10))
        self.assertEqual(attempts, 2)
        completed = self.store.get(limited["id"])
        failed = self.store.get(failing["id"])
        self.assertEqual(completed["state"], "completed")
        self.assertEqual(completed["run_count"], 1)
        self.assertEqual(failed["state"], "active")
        self.assertEqual(failed["run_count"], 0)
        self.assertEqual(failed["last_attempt"]["result"], "delivery-failed")
        self.assertEqual(failed["next_run_at"], "2026-12-25T12:00:20Z")
        self.assertNotIn("credential", json.dumps(failed))

    def test_pause_waits_for_inflight_delivery_and_preserves_its_result(self):
        schedule = self.store.create(request(), "client", START)
        self.store.transition(schedule["id"], "activate", "client", START)
        delivery_started = threading.Event()
        finish_delivery = threading.Event()
        pause_started = threading.Event()
        pause_finished = threading.Event()

        def send(_schedule, _registry):
            delivery_started.set()
            if not finish_delivery.wait(timeout=2):
                raise RuntimeError("delivery release timed out")
            return 200, {"ok": True}

        runner = threading.Thread(target=lambda: self.store.run_due(
            lambda: REGISTRY, send, START + timedelta(seconds=10)))

        def pause():
            pause_started.set()
            self.store.transition(schedule["id"], "pause", "client",
                                  START + timedelta(seconds=11))
            pause_finished.set()

        runner.start()
        self.assertTrue(delivery_started.wait(timeout=1))
        pauser = threading.Thread(target=pause)
        pauser.start()
        self.assertTrue(pause_started.wait(timeout=1))
        try:
            self.assertFalse(pause_finished.wait(timeout=0.05))
            self.assertEqual(self.store.get(schedule["id"])["state"], "active")
        finally:
            finish_delivery.set()
            runner.join(timeout=2)
            pauser.join(timeout=2)

        self.assertFalse(runner.is_alive())
        self.assertFalse(pauser.is_alive())
        paused = self.store.get(schedule["id"])
        self.assertEqual(paused["state"], "paused")
        self.assertEqual(paused["run_count"], 1)
        self.assertEqual(paused["attempt_count"], 1)
        self.assertEqual(paused["last_attempt"]["result"], "delivered")
        self.assertIsNone(paused["next_run_at"])
        self.assertEqual([event["action"] for event in paused["events"][-2:]],
                         ["dispatch", "pause"])

    def test_state_survives_store_restart(self):
        schedule = self.store.create(request(), "client", START)
        self.store.transition(schedule["id"], "activate", "client", START)
        restarted = ScheduleStore(self.path)
        self.assertEqual(restarted.get(schedule["id"])["state"], "active")
        self.assertEqual(restarted.get(schedule["id"])["next_run_at"], "2026-12-25T12:00:10Z")

    def test_delivery_http_failure_is_recorded_without_success_count(self):
        schedule = self.store.create(request(), "client", START)
        self.store.transition(schedule["id"], "activate", "client", START)
        self.store.run_due(lambda: REGISTRY,
                           lambda _schedule, _registry: (502, {"ok": False, "error": "private detail"}),
                           START + timedelta(seconds=10))
        current = self.store.get(schedule["id"])
        self.assertEqual(current["run_count"], 0)
        self.assertEqual(current["last_attempt"], {
            "at": "2026-12-25T12:00:10Z", "actor": "ovue-scheduler",
            "result": "delivery-failed", "http_status": 502,
        })
        self.assertNotIn("private detail", json.dumps(current))

    def test_dispatch_uses_existing_selector_and_keeps_prompt_bytes_unchanged(self):
        schedule = self.store.create(request(), "client", START)
        config = Config("127.0.0.1", 0, "secret", "roster", "roles", "projects", "brain", "", "")
        with patch("ovue.delivery.dispatch.deliver", return_value=(200, {"ok": True})) as deliver:
            result = dispatch_schedule(schedule, REGISTRY, config)
        self.assertEqual(result[0], 200)
        message = deliver.call_args.args[0]
        self.assertEqual(message.prompt, PROMPT)
        self.assertEqual(message.route.roles, ("role-dev",))
        self.assertEqual(message.route.projects, ("project-work",))
        self.assertEqual(message.route.exclude.conversations, ("session-skip",))

    def test_dispatch_accepts_an_individual_handle_selector(self):
        schedule = self.store.create(request(target="@skip"), "client", START)
        config = Config("127.0.0.1", 0, "secret", "roster", "roles", "projects", "brain", "", "")
        with patch("ovue.delivery.dispatch.deliver", return_value=(200, {"ok": True})) as deliver:
            dispatch_schedule(schedule, REGISTRY, config)
        self.assertEqual(deliver.call_args.args[0].route.conversations, ("session-skip",))


if __name__ == "__main__":
    unittest.main()

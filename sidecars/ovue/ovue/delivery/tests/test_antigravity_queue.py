"""Exercise queue ordering and recovery without contacting Antigravity."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ovue.config import Config
from ovue import runtime
from ovue.delivery.antigravity_queue import AntigravityQueue, is_idle
from ovue.delivery.queue_store import QueueError, QueueStore
from ovue.harnesses.result import Delivery


SENT = "2026-01-02T03:04:05.000Z"
IDLE = {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
BUSY = {"conversation": {"state": {"runState": "RUN_STATE_RUNNING"}}}
CLI_METADATA_WITHOUT_RUN_STATE = {
    "response": {"conversationMetadata": {"metadata": {"conversationId": "cli"}}}
}


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "queue.sqlite3")
        self.config = Config("127.0.0.1", 0, "test", "", "", "", "", "", "", queue_path=self.path)
        self.store = QueueStore(self.path)
        self.queue = AntigravityQueue(self.config, self.store)

    def test_only_explicit_idle_authorizes_a_send(self):
        self.assertTrue(is_idle(IDLE))
        for meta in (None, {}, {"state": {}}, BUSY, {"state": {"runState": "IDLE"}}, []):
            with self.subTest(meta=meta):
                self.assertFalse(is_idle(meta))
        self.assertTrue(is_idle(CLI_METADATA_WITHOUT_RUN_STATE, allow_missing_run_state=True))
        self.assertFalse(is_idle(BUSY, allow_missing_run_state=True))

    def test_cli_metadata_without_run_state_drains_queued_message(self):
        message_id = self.queue.enqueue("cli", "hello", SENT)
        connection = runtime.Connection("127.0.0.1:2345", "local", "/brain", "/cli/agentapi", True)
        with patch("ovue.delivery.antigravity_queue.runtime.resolve", return_value=connection), \
             patch("ovue.delivery.antigravity_queue.conversations.get_meta",
                   return_value=CLI_METADATA_WITHOUT_RUN_STATE) as get_meta, \
             patch("ovue.delivery.antigravity_queue.agentapi.send_message",
                   return_value=Delivery(True)) as send:
            self.queue.run_once()
        send.assert_called_once_with("cli", "hello", connection=connection)
        self.assertEqual(get_meta.call_count, 2)
        self.assertEqual(self.store.status(message_id)["state"], "delivered")

    def test_hub_busy_state_waits_then_idle_state_drains_in_fifo_order(self):
        first = self.queue.enqueue("hub", "first", SENT)
        second = self.queue.enqueue("hub", "second", SENT)
        connection = runtime.Connection("127.0.0.1:2345", "hub-token", "/brain")
        with patch("ovue.delivery.antigravity_queue.runtime.resolve", return_value=connection), \
             patch("ovue.delivery.antigravity_queue.conversations.get_meta",
                   side_effect=[BUSY, IDLE, IDLE, IDLE, IDLE]), \
             patch("ovue.delivery.antigravity_queue.agentapi.send_message",
                   return_value=Delivery(True)) as send:
            self.queue.run_once()
            self.assertEqual(self.store.status(first)["state"], "pending")
            self.assertEqual(self.store.status(second)["state"], "pending")
            send.assert_not_called()
            self.queue.run_once()
            self.assertEqual(self.store.status(first)["state"], "delivered")
            self.assertEqual(self.store.status(second)["state"], "pending")
            self.queue.run_once()
        self.assertEqual([call.args[1] for call in send.call_args_list], ["first", "second"])
        self.assertEqual(self.store.status(second)["state"], "delivered")

    def test_busy_or_unknown_recipient_does_not_block_another_recipient(self):
        first = self.queue.enqueue("a", "first", SENT)
        second = self.queue.enqueue("a", "second", SENT)
        other = self.queue.enqueue("b", "other", SENT)
        def meta(recipient, config):
            return BUSY if recipient == "a" else IDLE
        with patch("ovue.delivery.antigravity_queue.conversations.get_meta", side_effect=meta), \
             patch("ovue.delivery.antigravity_queue.agentapi.send_message", return_value=Delivery(True)) as send:
            self.queue.run_once()
        send.assert_called_once_with("b", "other")
        self.assertEqual(self.store.status(first)["state"], "pending")
        self.assertEqual(self.store.status(second)["state"], "pending")
        self.assertEqual(self.store.status(other)["state"], "delivered")
        with patch("ovue.delivery.antigravity_queue.conversations.get_meta", return_value=None), \
             patch("ovue.delivery.antigravity_queue.agentapi.send_message") as send:
            self.queue.run_once()
        send.assert_not_called()

    def test_rechecks_idle_after_claim_before_sending(self):
        message_id = self.queue.enqueue("a", "private", SENT)
        with patch("ovue.delivery.antigravity_queue.conversations.get_meta", side_effect=[IDLE, BUSY]), \
             patch("ovue.delivery.antigravity_queue.agentapi.send_message") as send:
            self.queue.run_once()
        send.assert_not_called()
        self.assertEqual(self.store.status(message_id)["state"], "pending")

    def test_fifo_and_uncertain_send_blocks_later_messages_until_resolved(self):
        first = self.queue.enqueue("a", "first", SENT)
        second = self.queue.enqueue("a", "second", SENT)
        with patch("ovue.delivery.antigravity_queue.conversations.get_meta", return_value=IDLE), \
             patch("ovue.delivery.antigravity_queue.agentapi.send_message",
                   return_value=Delivery(False, error="private failure")) as send:
            self.queue.run_once()
            self.queue.run_once()
        send.assert_called_once_with("a", "first")
        status = self.store.status(first)
        self.assertEqual(status["state"], "uncertain")
        self.assertNotIn("prompt", status)
        self.assertNotIn("private failure", str(status))
        self.assertEqual(self.store.status(second)["state"], "pending")
        self.assertTrue(self.store.resolve(first, "delivered"))
        with patch("ovue.delivery.antigravity_queue.conversations.get_meta", return_value=IDLE), \
             patch("ovue.delivery.antigravity_queue.agentapi.send_message", return_value=Delivery(True)) as send:
            self.queue.run_once()
        send.assert_called_once_with("a", "second")
        self.assertEqual(self.store.status(second)["state"], "delivered")

    def test_restart_marks_inflight_uncertain_and_never_retries_it(self):
        first = self.queue.enqueue("a", "first", SENT)
        second = self.queue.enqueue("a", "second", SENT)
        self.assertIsNotNone(self.store.claim(first))
        restarted = AntigravityQueue(self.config)
        with patch.object(restarted, "_run", return_value=None):
            with restarted:
                self.assertEqual(self.store.status(first)["state"], "uncertain")
                self.assertEqual(self.store.status(first)["reason"], "worker_restarted")
                self.assertEqual(self.store.heads(), [])
        self.assertEqual(self.store.status(second)["state"], "pending")
        self.assertTrue(self.store.resolve(first, "retry"))
        self.assertEqual(self.store.heads()[0]["id"], first)
        self.assertFalse(self.store.resolve(first, "delivered"))
        self.assertEqual(self.store.status(first)["state"], "pending")

    def test_concurrent_enqueues_have_one_claimable_head_per_recipient(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(lambda n: self.queue.enqueue("a", str(n), SENT), range(32)))
        self.assertEqual(len(set(ids)), 32)
        heads = self.store.heads()
        self.assertEqual(len(heads), 1)
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(self.store.claim, ids))
        self.assertEqual(sum(row is not None for row in claims), 1)
        self.assertEqual(self.store.status(heads[0]["id"])["state"], "sending")

    def test_private_storage_and_single_worker(self):
        path = Path(self.path)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        fd = self.store.acquire_worker()
        try:
            with self.assertRaisesRegex(QueueError, "Another Ovue worker"):
                self.store.acquire_worker()
        finally:
            self.store.release_worker(fd)
        path.chmod(0o644)
        with self.assertRaisesRegex(QueueError, "private"):
            QueueStore(self.path, create=False)

    def test_operator_can_discard_pending_and_cannot_retry_delivered(self):
        message_id = self.queue.enqueue("a", "private", SENT)
        self.assertTrue(self.store.resolve(message_id, "discard"))
        self.assertEqual(self.store.status(message_id)["state"], "discarded")
        self.assertFalse(self.store.resolve(message_id, "retry"))
        self.assertEqual(self.store.recent(), [])

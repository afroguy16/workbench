"""Deliver Antigravity messages in order after a fresh idle check."""

import logging
import threading

from .. import runtime
from ..harnesses.antigravity import agentapi, conversations
from .queue_store import QueueError, QueueStore


def is_idle(meta, allow_missing_run_state=False):
    """Accept only idle state, except runtimes that expose no run state."""
    if not isinstance(meta, dict):
        return False
    conversation = meta.get("conversation", meta)
    if not isinstance(conversation, dict):
        return False
    if "state" not in conversation:
        return allow_missing_run_state
    state = conversation["state"]
    if not isinstance(state, dict):
        return False
    if "runState" not in state:
        return allow_missing_run_state
    return state["runState"] == "RUN_STATE_IDLE"


class AntigravityQueue:
    def __init__(self, config, store=None):
        self.config = config
        self.store = store if store is not None else QueueStore(config.queue_path)
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.worker = None
        self.lock_fd = None

    def __enter__(self):
        self.lock_fd = self.store.acquire_worker()
        try:
            self.store.recover()
            self.worker = threading.Thread(target=self._run, name="ovue-antigravity-queue", daemon=True)
            self.worker.start()
        except Exception:
            self.store.release_worker(self.lock_fd)
            self.lock_fd = None
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.stopping.set()
        self.wake.set()
        if self.worker:
            self.worker.join()
        if self.lock_fd is not None:
            self.store.release_worker(self.lock_fd)
            self.lock_fd = None

    def enqueue(self, recipient, prompt, sent_at):
        message_id = self.store.enqueue(recipient, prompt, sent_at)
        self.wake.set()
        return message_id

    def status(self, message_id):
        return self.store.status(message_id)

    def _connection(self, recipient):
        try:
            return runtime.resolve(recipient, self.config)
        except runtime.RuntimeUnavailable:
            return None

    def _idle(self, recipient):
        try:
            connection = self._connection(recipient)
            if connection is None:
                return is_idle(conversations.get_meta(recipient, self.config))
            # CLI metadata has no runState field. That runtime accepts direct
            # delivery, while Hub conversations keep the explicit idle gate.
            return is_idle(conversations.get_meta(recipient, self.config, connection),
                           allow_missing_run_state=connection.cli)
        except (OSError, ValueError, TypeError):
            return False

    def run_once(self):
        for head in self.store.heads():
            if self.stopping.is_set():
                break
            if not self._idle(head["recipient"]):
                continue
            # Claim durably, then check again immediately before sending.
            # A crash after the claim is conservatively treated as uncertain.
            message = self.store.claim(head["id"])
            if message is None:
                continue
            if self.stopping.is_set() or not self._idle(message["recipient"]):
                self.store.release(head["id"])
                continue
            try:
                connection = self._connection(message["recipient"])
                if connection is None:
                    result = agentapi.send_message(message["recipient"], message["prompt"])
                else:
                    result = agentapi.send_message(message["recipient"], message["prompt"], connection=connection)
                confirmed = result.ok
            except Exception:
                confirmed = False
            self.store.finish(head["id"], confirmed)

    def _run(self):
        while not self.stopping.is_set():
            self.wake.clear()
            try:
                self.run_once()
            except Exception:
                # The worker is the sole owner of in-flight sends. If recording
                # a result failed, leave it uncertain rather than retrying it.
                logging.error("Ovue Antigravity queue worker could not complete a cycle")
                try:
                    self.store.recover()
                except QueueError:
                    pass
            self.wake.wait(1)

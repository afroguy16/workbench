"""Persistent, client-independent task heartbeats and transition notifications."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Callable, Literal, Optional, TypedDict, Union
from uuid import uuid4


TaskState = Literal[
    "active", "blocked", "ready_for_review", "changes_requested", "approved", "merged"
]
TASK_STATES = frozenset({
    "active", "blocked", "ready_for_review", "changes_requested", "approved", "merged"
})
ACTIONABLE_STATES = frozenset({
    "blocked", "ready_for_review", "changes_requested", "approved", "merged"
})
DEFAULT_DEBOUNCE_SECONDS = 2
DEFAULT_COOLDOWN_SECONDS = 30
MAX_DEBOUNCE_SECONDS = 300
MAX_COOLDOWN_SECONDS = 86_400
MAX_AGENT_ID_LENGTH = 128
MAX_TASK_ID_LENGTH = 256
MAX_NOTE_LENGTH = 500


class TrafficControlError(ValueError):
    """A task heartbeat or persisted task state is invalid or unavailable."""


class TaskHeartbeat(TypedDict, total=False):
    task_id: str
    state: TaskState
    note: Optional[str]
    subscribers: Optional[Union[str, dict]]
    debounce_seconds: int
    cooldown_seconds: int


class TaskStatus(TypedDict, total=False):
    agent_id: str
    task_id: str
    state: TaskState
    note: Optional[str]
    heartbeat_at: str
    state_changed_at: str
    previous_state: Optional[TaskState]
    subscribers: Optional[Union[str, dict]]
    debounce_seconds: int
    cooldown_seconds: int
    last_notified_at: Optional[str]
    pending_transition: Optional[dict]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise TrafficControlError("Persisted task timestamp is invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TrafficControlError("Persisted task timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def validate_heartbeat_request(data: dict) -> tuple[str, list[TaskHeartbeat]]:
    """Validate the complete per-agent open-task snapshot supplied at turn end."""
    if not isinstance(data, dict):
        raise TrafficControlError("Heartbeat body must be an object")
    if set(data) != {"agent_id", "tasks"}:
        raise TrafficControlError("Heartbeat body must contain only 'agent_id' and 'tasks'")
    agent_id = data.get("agent_id")
    if not isinstance(agent_id, str) or not agent_id.strip():
        raise TrafficControlError("'agent_id' must be a non-empty string")
    agent_id = agent_id.strip()
    if len(agent_id) > MAX_AGENT_ID_LENGTH or not agent_id.isprintable():
        raise TrafficControlError(f"'agent_id' must be printable and at most {MAX_AGENT_ID_LENGTH} characters")
    tasks = data.get("tasks")
    if not isinstance(tasks, list):
        raise TrafficControlError("'tasks' must be an array")

    normalized: list[TaskHeartbeat] = []
    seen = set()
    allowed = {"task_id", "state", "note", "subscribers", "debounce_seconds", "cooldown_seconds"}
    for index, raw in enumerate(tasks):
        if not isinstance(raw, dict):
            raise TrafficControlError(f"tasks[{index}] must be an object")
        if set(raw) - allowed:
            raise TrafficControlError(f"tasks[{index}] contains unsupported fields")
        task_id = raw.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip():
            raise TrafficControlError(f"tasks[{index}].task_id must be a non-empty string")
        task_id = task_id.strip()
        if len(task_id) > MAX_TASK_ID_LENGTH or not task_id.isprintable():
            raise TrafficControlError(
                f"tasks[{index}].task_id must be printable and at most {MAX_TASK_ID_LENGTH} characters"
            )
        if task_id in seen:
            raise TrafficControlError(f"Duplicate task_id '{task_id}' in heartbeat")
        seen.add(task_id)

        state = raw.get("state")
        if not isinstance(state, str) or state not in TASK_STATES:
            raise TrafficControlError(f"tasks[{index}].state must be one of: {', '.join(sorted(TASK_STATES))}")
        item: TaskHeartbeat = {"task_id": task_id, "state": state}

        if "note" in raw:
            note = raw["note"]
            if note is not None and not isinstance(note, str):
                raise TrafficControlError(f"tasks[{index}].note must be a string or null")
            if isinstance(note, str) and len(note) > MAX_NOTE_LENGTH:
                raise TrafficControlError(f"tasks[{index}].note must be at most {MAX_NOTE_LENGTH} characters")
            item["note"] = note.strip() if isinstance(note, str) else None

        if "subscribers" in raw:
            subscribers = raw["subscribers"]
            if subscribers is not None and not isinstance(subscribers, (str, dict)):
                raise TrafficControlError(f"tasks[{index}].subscribers must be a selector string, object, or null")
            if isinstance(subscribers, str) and not subscribers.strip():
                raise TrafficControlError(f"tasks[{index}].subscribers must not be blank")
            item["subscribers"] = deepcopy(subscribers)

        for field, default, maximum in (
            ("debounce_seconds", DEFAULT_DEBOUNCE_SECONDS, MAX_DEBOUNCE_SECONDS),
            ("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS, MAX_COOLDOWN_SECONDS),
        ):
            value = raw.get(field, default)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
                raise TrafficControlError(f"tasks[{index}].{field} must be an integer from 0 to {maximum}")
            item[field] = value
        normalized.append(item)
    return agent_id, normalized


class TaskStatusStore:
    """Store task state and pending notifications in a private atomic JSON file."""

    def __init__(self, path: str):
        self.path = Path(path).expanduser()
        self._lock = threading.RLock()
        self._inflight: set[tuple[str, str]] = set()
        self._tasks = self._load()

    @staticmethod
    def _key(agent_id: str, task_id: str) -> tuple[str, str]:
        return agent_id, task_id

    def _load(self) -> dict[tuple[str, str], TaskStatus]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as exc:
            raise TrafficControlError("Task status storage is unavailable or invalid") from exc
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("tasks"), list):
            raise TrafficControlError("Task status storage is unavailable or invalid")
        tasks: dict[tuple[str, str], TaskStatus] = {}
        for item in data["tasks"]:
            if not isinstance(item, dict):
                raise TrafficControlError("Task status storage is unavailable or invalid")
            agent_id, task_id, state = item.get("agent_id"), item.get("task_id"), item.get("state")
            if (not isinstance(agent_id, str) or not agent_id or not isinstance(task_id, str) or not task_id
                    or state not in TASK_STATES or not isinstance(item.get("heartbeat_at"), str)
                    or not isinstance(item.get("state_changed_at"), str)):
                raise TrafficControlError("Task status storage is unavailable or invalid")
            parse_timestamp(item["heartbeat_at"])
            parse_timestamp(item["state_changed_at"])
            key = self._key(agent_id, task_id)
            if key in tasks:
                raise TrafficControlError("Task status storage contains duplicate tasks")
            tasks[key] = deepcopy(item)
        return tasks

    def _save(self, tasks: dict[tuple[str, str], TaskStatus]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        data = json.dumps({"version": 1, "tasks": list(tasks.values())}, ensure_ascii=False)
        fd, temp_path = tempfile.mkstemp(prefix=".task-status-", dir=str(self.path.parent))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            os.chmod(self.path, 0o600)
        finally:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass

    def heartbeat_batch(
        self, agent_id: str, updates: list[TaskHeartbeat], at: Optional[datetime] = None
    ) -> list[TaskStatus]:
        """Refresh each task in one end-of-turn snapshot and persist atomically."""
        at = at or now_utc()
        at_text = timestamp(at)
        with self._lock:
            working = deepcopy(self._tasks)
            changed: list[TaskStatus] = []
            for update in updates:
                task_id = update["task_id"]
                key = self._key(agent_id, task_id)
                current = working.get(key)
                if current is None:
                    current = {
                        "agent_id": agent_id,
                        "task_id": task_id,
                        "state": update["state"],
                        "note": update.get("note"),
                        "heartbeat_at": at_text,
                        "state_changed_at": at_text,
                        "previous_state": None,
                        "subscribers": deepcopy(update.get("subscribers")),
                        "debounce_seconds": update.get("debounce_seconds", DEFAULT_DEBOUNCE_SECONDS),
                        "cooldown_seconds": update.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS),
                        "last_notified_at": None,
                        "pending_transition": None,
                    }
                    working[key] = current
                else:
                    old_state = current["state"]
                    new_state = update["state"]
                    current["heartbeat_at"] = at_text
                    if "subscribers" in update:
                        current["subscribers"] = deepcopy(update["subscribers"])
                    if "debounce_seconds" in update:
                        current["debounce_seconds"] = update["debounce_seconds"]
                    if "cooldown_seconds" in update:
                        current["cooldown_seconds"] = update["cooldown_seconds"]

                    if new_state != old_state:
                        current["previous_state"] = old_state
                        current["state"] = new_state
                        current["state_changed_at"] = at_text
                        current["note"] = update.get("note")
                        if new_state in ACTIONABLE_STATES and current.get("subscribers") is not None:
                            current["pending_transition"] = self._pending(old_state, current, at)
                        else:
                            current["pending_transition"] = None
                    elif "note" in update:
                        current["note"] = update["note"]
                    if current.get("subscribers") is None:
                        current["pending_transition"] = None
                changed.append(deepcopy(current))
            if updates:
                self._save(working)
                self._tasks = working
            return changed

    @staticmethod
    def _pending(old_state: Optional[str], task: TaskStatus, at: datetime) -> dict:
        return {
            "id": str(uuid4()),
            "from_state": old_state,
            "state": task["state"],
            "note": task.get("note"),
            "changed_at": timestamp(at),
            "not_before": timestamp(at + timedelta(seconds=task["debounce_seconds"])),
            "retry_after": None,
        }

    def list_for_agent(self, agent_id: str) -> list[TaskStatus]:
        with self._lock:
            return [deepcopy(item) for (owner, _task_id), item in sorted(self._tasks.items()) if owner == agent_id]

    def get(self, agent_id: str, task_id: str) -> Optional[TaskStatus]:
        with self._lock:
            item = self._tasks.get(self._key(agent_id, task_id))
            return deepcopy(item) if item is not None else None

    def run_due(self, sender: Callable[[dict], tuple[int, dict]], at: Optional[datetime] = None) -> int:
        """Send stable actionable transitions; retain failed sends for throttled retry."""
        at = at or now_utc()
        ready: list[tuple[tuple[str, str], dict, dict]] = []
        with self._lock:
            for key, task in self._tasks.items():
                pending = task.get("pending_transition")
                if key in self._inflight or not isinstance(pending, dict):
                    continue
                if task.get("subscribers") is None or pending.get("state") != task.get("state"):
                    continue
                not_before = parse_timestamp(pending["not_before"])
                retry_after = parse_timestamp(pending["retry_after"]) if pending.get("retry_after") else None
                last_notified = parse_timestamp(task["last_notified_at"]) if task.get("last_notified_at") else None
                cooldown_until = (
                    last_notified + timedelta(seconds=task.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))
                    if last_notified else None
                )
                if at < not_before or (retry_after and at < retry_after) or (cooldown_until and at < cooldown_until):
                    continue
                self._inflight.add(key)
                ready.append((key, deepcopy(task), deepcopy(pending)))

        attempted = 0
        for key, snapshot, pending in ready:
            attempted += 1
            event = {
                "agent_id": snapshot["agent_id"],
                "task_id": snapshot["task_id"],
                "state": snapshot["state"],
                "note": pending.get("note"),
                "subscribers": deepcopy(snapshot.get("subscribers")),
                "transition": pending,
                "heartbeat_at": snapshot["heartbeat_at"],
            }
            success = False
            try:
                status, _body = sender(event)
                success = isinstance(status, int) and 200 <= status < 300
            except Exception:
                success = False
            try:
                with self._lock:
                    working = deepcopy(self._tasks)
                    current = working.get(key)
                    if current is not None:
                        current_pending = current.get("pending_transition")
                        if success:
                            current["last_notified_at"] = timestamp(at)
                            if isinstance(current_pending, dict) and current_pending.get("id") == pending.get("id"):
                                current["pending_transition"] = None
                        elif isinstance(current_pending, dict) and current_pending.get("id") == pending.get("id"):
                            retry_seconds = max(30, current.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))
                            current_pending["retry_after"] = timestamp(at + timedelta(seconds=retry_seconds))
                        self._save(working)
                        self._tasks = working
            finally:
                with self._lock:
                    self._inflight.discard(key)
        return attempted


def dispatch_transition(event: dict, registry, config, queue=None):
    """Deliver one status transition to only its stored selector via Ovue."""
    from .delivery.dispatch import deliver
    from .messaging.models import Message
    from .messaging.routing import parse_route

    route = parse_route(event.get("subscribers"), registry)
    if route is None:
        return 400, {"ok": False, "error": "Task has no configured subscribers"}
    transition = event.get("transition") or {}
    old_state = transition.get("from_state") or "untracked"
    lines = [
        "Traffic Control task state changed",
        f"Agent: {event['agent_id']}",
        f"Task: {event['task_id']}",
        f"State: {old_state} -> {event['state']}",
        f"Changed at: {transition.get('changed_at', '')}",
    ]
    note = event.get("note")
    if note:
        lines.append(f"Note: {note}")
    return deliver(Message(prompt="\n".join(lines), route=route), registry, config, queue=queue)


def run_worker(store: TaskStatusStore, sender: Callable[[dict], tuple[int, dict]], stop: threading.Event) -> None:
    while not stop.wait(1.0):
        try:
            store.run_due(sender)
        except (TrafficControlError, OSError):
            continue

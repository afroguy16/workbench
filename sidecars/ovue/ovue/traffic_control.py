"""Single deterministic task stopwatch, status board, and write-only event log."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
import threading
from typing import Callable, Optional, Union
from uuid import uuid4

from .wakeup_store import (
    atomic_write_json,
    now_utc,
    parse_optional_timestamp,
    parse_timestamp,
    timestamp,
)


TASK_STATES = frozenset({"active", "blocked", "paused", "done"})
DEFAULT_INTERVAL_SECONDS = 900
MAX_INTERVAL_SECONDS = 86_400
DEFAULT_MAX_RESETS = 3
MAX_RESETS_LIMIT = 100
DEFAULT_FOLLOW_UP_CAP_SECONDS = 300
INQUIRE_DEDUPE_CAP_SECONDS = 60
MAX_EVENTS_PER_TASK = 50
MAX_TASK_ID_LENGTH = 256
MAX_TITLE_LENGTH = 500
MAX_TEXT_LENGTH = 500


class TrafficControlError(ValueError):
    """A task action or persisted task state is invalid or unavailable."""


def _clean_text(value: object, field: str, maximum: int, required: bool = False) -> Optional[str]:
    if value is None:
        if required:
            raise TrafficControlError(f"'{field}' must be a non-empty string")
        return None
    if not isinstance(value, str):
        raise TrafficControlError(f"'{field}' must be a string")
    cleaned = value.strip()
    if required and not cleaned:
        raise TrafficControlError(f"'{field}' must be a non-empty string")
    if len(cleaned) > maximum or not cleaned.isprintable():
        raise TrafficControlError(f"'{field}' must be printable and at most {maximum} characters")
    return cleaned or None


def _validate_target(value: object, field: str, required: bool = False) -> Optional[Union[str, dict]]:
    if value is None:
        if required:
            raise TrafficControlError(f"'{field}' is required")
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise TrafficControlError(f"'{field}' must not be blank")
        return cleaned
    if isinstance(value, dict) and value:
        return deepcopy(value)
    raise TrafficControlError(f"'{field}' must be an Ovue target string or non-empty selector object")


def _validate_int(value: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise TrafficControlError(f"'{field}' must be an integer from {minimum} to {maximum}")
    return value


def _role_name(target: Optional[Union[str, dict]]) -> Optional[str]:
    if isinstance(target, str) and target.startswith("@") and " " not in target:
        return target
    if isinstance(target, dict) and isinstance(target.get("role"), str):
        return target["role"].strip() or None
    return None


def _is_role_selector(target: Optional[Union[str, dict]], registry) -> bool:
    if registry is None:
        return False
    role = _role_name(target)
    if not role:
        return False
    role_handles = getattr(registry, "role_handles", None) or {}
    role_names = getattr(registry, "role_names", None) or {}
    key = role.lstrip("@").lower()
    return key in role_handles or role in role_names or key in role_names


def _to_route_selector(target: Optional[Union[str, dict]], registry) -> Optional[Union[str, dict]]:
    if target is None or registry is None:
        return target
    if isinstance(target, str):
        key = target.strip().lstrip("@").lower()
        agent_handles = getattr(registry, "agent_handles", None) or {}
        role_handles = getattr(registry, "role_handles", None) or {}
        if key not in agent_handles and key in role_handles:
            return {"roles": [target.strip()]}
    return target


def resolve_least_busy_target(
    target: Optional[Union[str, dict]],
    tasks: dict[str, dict],
    registry=None,
) -> Optional[Union[str, dict]]:
    """Resolve a @role target to the least-busy active agent handle, or return target unchanged."""
    if target is None or registry is None or not _is_role_selector(target, registry):
        return deepcopy(target)
    from .messaging.routing import parse_route, select_targets

    route = parse_route(_to_route_selector(target, registry), registry)
    if route is None or route.is_direct:
        return deepcopy(target)
    candidates = select_targets(route, registry)
    if not candidates:
        return deepcopy(target)

    counts: dict[str, int] = {}
    for task in tasks.values():
        if task.get("state") != "active":
            continue
        owner = task.get("assigned_to")
        if isinstance(owner, str):
            counts[owner.lstrip("@").lower()] = counts.get(owner.lstrip("@").lower(), 0) + 1

    best = min(
        candidates,
        key=lambda agent: (
            counts.get(str(agent.get("name", "")).lower(), 0),
            str(agent.get("name", "")).lower(),
        ),
    )
    name = best.get("name")
    return f"@{name}" if isinstance(name, str) and name else deepcopy(target)


class TaskStatusStore:
    """Persistent task stopwatch, status board, and append-only write event log."""

    def __init__(self, path: str):
        self.path = Path(path).expanduser()
        self._lock = threading.RLock()
        self._inflight: set[str] = set()
        self.global_paused = False
        self._tasks: dict[str, dict] = {}
        self._outbox: list[dict] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TrafficControlError("Task status storage is unavailable or invalid") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("tasks"), list):
            raise TrafficControlError("Task status storage is unavailable or invalid")
        version = raw.get("version")
        if version == 1:
            self._tasks, migrated_outbox = self._migrate_v1_tasks(raw["tasks"])
            self._outbox.extend(migrated_outbox)
            return
        if version != 2:
            raise TrafficControlError("Task status storage is unavailable or invalid")
        self.global_paused = bool(raw.get("global_paused", False))
        loaded: dict[str, dict] = {}
        for item in raw["tasks"]:
            if not isinstance(item, dict):
                raise TrafficControlError("Task status storage is unavailable or invalid")
            task_id = item.get("task_id")
            state = item.get("state")
            if not isinstance(task_id, str) or not task_id or state not in TASK_STATES or task_id in loaded:
                raise TrafficControlError("Task status storage is unavailable or invalid")
            parse_timestamp(item.get("created_at"), "created_at", TrafficControlError)
            parse_timestamp(item.get("updated_at"), "updated_at", TrafficControlError)
            parse_optional_timestamp(item.get("next_ping_at"), "next_ping_at", TrafficControlError)
            parse_optional_timestamp(item.get("escalation_due_at"), "escalation_due_at", TrafficControlError)
            loaded[task_id] = deepcopy(item)
        raw_outbox = raw.get("outbox", [])
        if not isinstance(raw_outbox, list) or any(
            not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("kind"), str)
            for item in raw_outbox
        ):
            raise TrafficControlError("Task status storage is unavailable or invalid")
        self._outbox = deepcopy(raw_outbox)
        self._tasks = loaded

    @classmethod
    def _migrate_v1_tasks(cls, items: list) -> tuple[dict[str, dict], list[dict]]:
        v1_state_map = {
            "active": "active",
            "blocked": "blocked",
            "ready_for_review": "active",
            "changes_requested": "active",
            "approved": "active",
            "merged": "done",
        }
        migrated: dict[str, dict] = {}
        migrated_outbox: list[dict] = []
        for item in items:
            if not isinstance(item, dict):
                raise TrafficControlError("Task status storage is unavailable or invalid")
            agent_id = item.get("agent_id")
            task_id = item.get("task_id")
            legacy_state = item.get("state")
            if (
                not isinstance(agent_id, str)
                or not agent_id
                or not isinstance(task_id, str)
                or not task_id
                or legacy_state not in v1_state_map
                or task_id in migrated
            ):
                raise TrafficControlError("Task status storage is unavailable or invalid")
            heartbeat_dt = parse_timestamp(item.get("heartbeat_at"), "heartbeat_at", TrafficControlError)
            changed_dt = parse_timestamp(item.get("state_changed_at"), "state_changed_at", TrafficControlError)
            state = v1_state_map[legacy_state]
            assigned = agent_id if agent_id.startswith("@") else f"@{agent_id}"
            pending_transition = deepcopy(item.get("pending_transition"))
            record = {
                "task_id": task_id,
                "title": task_id,
                "assigned_to": assigned,
                "manager": deepcopy(item.get("subscribers")),
                "state": state,
                "previous_state": item.get("previous_state"),
                "unblocker": None,
                "reason": item.get("note") if state == "blocked" else None,
                "queued": False,
                "interval_seconds": DEFAULT_INTERVAL_SECONDS,
                "follow_up_seconds": DEFAULT_FOLLOW_UP_CAP_SECONDS,
                "max_resets": DEFAULT_MAX_RESETS,
                "resets_used": 0,
                "debounce_seconds": item.get("debounce_seconds"),
                "cooldown_seconds": item.get("cooldown_seconds"),
                "last_notified_at": item.get("last_notified_at"),
                "pending_transition": pending_transition,
                "created_at": timestamp(changed_dt),
                "updated_at": timestamp(heartbeat_dt),
                "countdown_started_at": None,
                "next_ping_at": None,
                "assigned_pinged_at": None,
                "escalation_due_at": None,
                "escalated_at": None,
                "last_nudge_at": None,
                "events": [
                    {
                        "id": str(uuid4()),
                        "task_id": task_id,
                        "type": "migrated_v1",
                        "actor": "traffic_control",
                        "at": timestamp(heartbeat_dt),
                        "data": {"legacy_state": legacy_state},
                    }
                ],
            }
            if state == "active":
                cls._arm_countdown(record, heartbeat_dt)
            if isinstance(pending_transition, dict) and record.get("manager") is not None:
                cls._queue_notification(
                    migrated_outbox,
                    "pending_transition",
                    record.get("manager"),
                    record,
                    heartbeat_dt,
                    {"note": pending_transition.get("note")},
                )
            migrated[task_id] = record
        return migrated, migrated_outbox

    def _save(self, tasks: dict[str, dict], global_paused: bool, outbox: Optional[list[dict]] = None) -> None:
        persisted_outbox = self._outbox if outbox is None else outbox
        atomic_write_json(
            self.path,
            {
                "version": 2,
                "global_paused": global_paused,
                "tasks": list(tasks.values()),
                "outbox": list(persisted_outbox),
            },
            prefix=".task-status-",
        )

    @staticmethod
    def _with_virtual_last_event(task: dict) -> dict:
        view = deepcopy(task)
        events = view.get("events") or []
        view["last_event"] = deepcopy(events[-1]) if events else None
        return view

    @staticmethod
    def _append_event(task: dict, event_type: str, actor: str, at: datetime, data: Optional[dict] = None) -> dict:
        event = {
            "id": str(uuid4()),
            "task_id": task["task_id"],
            "type": event_type,
            "actor": actor,
            "at": timestamp(at),
            "data": deepcopy(data or {}),
        }
        events = task.setdefault("events", [])
        events.append(event)
        if len(events) > MAX_EVENTS_PER_TASK:
            del events[: len(events) - MAX_EVENTS_PER_TASK]
        return event

    @staticmethod
    def _arm_countdown(task: dict, at: datetime) -> None:
        interval = task["interval_seconds"]
        task["countdown_started_at"] = timestamp(at)
        task["next_ping_at"] = timestamp(at + timedelta(seconds=interval))
        task["assigned_pinged_at"] = None
        task["escalation_due_at"] = None
        task["escalated_at"] = None

    @staticmethod
    def _disarm_countdown(task: dict) -> None:
        task["next_ping_at"] = None
        task["assigned_pinged_at"] = None
        task["escalation_due_at"] = None
        task["escalated_at"] = None

    @staticmethod
    def _queue_notification(
        outbox: list[dict],
        kind: str,
        target: Optional[Union[str, dict]],
        task: dict,
        at: datetime,
        extra: Optional[dict] = None,
    ) -> None:
        if target is None:
            return
        outbox.append({
            "id": str(uuid4()),
            "kind": kind,
            "target": deepcopy(target),
            "task_id": task["task_id"],
            "title": task.get("title") or task["task_id"],
            "state": task["state"],
            "assigned_to": deepcopy(task.get("assigned_to")),
            "manager": deepcopy(task.get("manager")),
            "at": timestamp(at),
            **(deepcopy(extra) if extra else {}),
        })

    def start(
        self,
        task_id: object,
        *,
        title: object = None,
        assigned_to: object = None,
        manager: object = None,
        interval_seconds: object = DEFAULT_INTERVAL_SECONDS,
        max_resets: object = DEFAULT_MAX_RESETS,
        follow_up_seconds: object = None,
        state: object = "active",
        unblocker: object = None,
        reason: object = None,
        queued: bool = False,
        actor: str = "system",
        registry=None,
        at: Optional[datetime] = None,
    ) -> dict:
        """Create or update a task and start its stopwatch when active."""
        at = at or now_utc()
        tid = _clean_text(task_id, "task_id", MAX_TASK_ID_LENGTH, required=True)
        actor_name = _clean_text(actor, "actor", MAX_TASK_ID_LENGTH, required=True)
        if state not in TASK_STATES:
            raise TrafficControlError(f"'state' must be one of: {', '.join(sorted(TASK_STATES))}")
        interval = _validate_int(interval_seconds, "interval_seconds", 1, MAX_INTERVAL_SECONDS)
        resets_cap = _validate_int(max_resets, "max_resets", 0, MAX_RESETS_LIMIT)
        follow_up = (
            _validate_int(follow_up_seconds, "follow_up_seconds", 1, MAX_INTERVAL_SECONDS)
            if follow_up_seconds is not None
            else min(interval, DEFAULT_FOLLOW_UP_CAP_SECONDS)
        )
        with self._lock:
            working = deepcopy(self._tasks)
            existing = working.get(tid)
            is_new = existing is None
            resolved_assigned = (
                resolve_least_busy_target(_validate_target(assigned_to, "assigned_to"), working, registry)
                if assigned_to is not None
                else (deepcopy(existing.get("assigned_to")) if existing else None)
            )
            if resolved_assigned is None:
                raise TrafficControlError("'assigned_to' is required")
            resolved_manager = (
                _validate_target(manager, "manager")
                if manager is not None
                else (deepcopy(existing.get("manager")) if existing else None)
            )
            resolved_title = (
                _clean_text(title, "title", MAX_TITLE_LENGTH)
                if title is not None
                else (existing.get("title") if existing else tid)
            ) or tid
            if existing is None:
                task = {
                    "task_id": tid,
                    "title": resolved_title,
                    "assigned_to": resolved_assigned,
                    "manager": resolved_manager,
                    "state": state,
                    "unblocker": _clean_text(unblocker, "unblocker", MAX_TEXT_LENGTH),
                    "reason": _clean_text(reason, "reason", MAX_TEXT_LENGTH),
                    "queued": bool(queued and state == "paused"),
                    "interval_seconds": interval,
                    "follow_up_seconds": follow_up,
                    "max_resets": resets_cap,
                    "resets_used": 0,
                    "created_at": timestamp(at),
                    "updated_at": timestamp(at),
                    "countdown_started_at": None,
                    "next_ping_at": None,
                    "assigned_pinged_at": None,
                    "escalation_due_at": None,
                    "escalated_at": None,
                    "last_nudge_at": None,
                    "events": [],
                }
                working[tid] = task
            else:
                task = existing
                task["title"] = resolved_title
                task["assigned_to"] = resolved_assigned
                task["manager"] = resolved_manager
                task["state"] = state
                task["queued"] = bool(queued and state == "paused")
                task["interval_seconds"] = interval
                task["follow_up_seconds"] = follow_up
                task["max_resets"] = resets_cap
                task["updated_at"] = timestamp(at)
                if unblocker is not None:
                    task["unblocker"] = _clean_text(unblocker, "unblocker", MAX_TEXT_LENGTH)
                if reason is not None:
                    task["reason"] = _clean_text(reason, "reason", MAX_TEXT_LENGTH)

            if state == "active":
                task["resets_used"] = 0
                self._arm_countdown(task, at)
            else:
                self._disarm_countdown(task)
            self._append_event(
                task,
                "start" if is_new else "update",
                actor_name,
                at,
                {"state": state, "assigned_to": resolved_assigned, "interval_seconds": interval},
            )
            self._save(working, self.global_paused)
            self._tasks = working
            return self._with_virtual_last_event(task)

    def reset(
        self,
        task_id: object,
        *,
        actor: str = "system",
        note: object = None,
        if_active: bool = False,
        at: Optional[datetime] = None,
    ) -> Optional[dict]:
        """Restart the X countdown for an active task."""
        at = at or now_utc()
        tid = _clean_text(task_id, "task_id", MAX_TASK_ID_LENGTH, required=True)
        actor_name = _clean_text(actor, "actor", MAX_TASK_ID_LENGTH, required=True)
        cleaned_note = _clean_text(note, "note", MAX_TEXT_LENGTH)
        with self._lock:
            working = deepcopy(self._tasks)
            task = working.get(tid)
            if task is None:
                if if_active:
                    return None
                raise TrafficControlError(f"Task '{tid}' not found")
            if task["state"] != "active":
                if if_active:
                    return self._with_virtual_last_event(task)
                raise TrafficControlError(f"Task '{tid}' cannot be reset in state '{task['state']}'")
            task["resets_used"] = int(task.get("resets_used", 0)) + 1
            task["updated_at"] = timestamp(at)
            self._arm_countdown(task, at)
            self._append_event(
                task,
                "reset",
                actor_name,
                at,
                {"resets_used": task["resets_used"], **({"note": cleaned_note} if cleaned_note else {})},
            )
            self._save(working, self.global_paused)
            self._tasks = working
            return self._with_virtual_last_event(task)

    def transition(
        self,
        task_id: object,
        *,
        state: object = None,
        handoff_to: object = None,
        unblocker: object = None,
        reason: object = None,
        note: object = None,
        actor: str = "system",
        registry=None,
        at: Optional[datetime] = None,
    ) -> dict:
        """Change task state and/or hand off assigned_to."""
        at = at or now_utc()
        tid = _clean_text(task_id, "task_id", MAX_TASK_ID_LENGTH, required=True)
        actor_name = _clean_text(actor, "actor", MAX_TASK_ID_LENGTH, required=True)
        cleaned_note = _clean_text(note, "note", MAX_TEXT_LENGTH)
        if state is None and handoff_to is None:
            raise TrafficControlError("'state' or 'handoff_to' is required")
        if state is not None and state not in TASK_STATES:
            raise TrafficControlError(f"'state' must be one of: {', '.join(sorted(TASK_STATES))}")

        with self._lock:
            working = deepcopy(self._tasks)
            task = working.get(tid)
            if task is None:
                raise TrafficControlError(f"Task '{tid}' not found")

            old_state = task["state"]
            old_assigned = deepcopy(task.get("assigned_to"))
            outbox: list[dict] = []

            if handoff_to is not None:
                new_assigned = resolve_least_busy_target(
                    _validate_target(handoff_to, "handoff_to", required=True),
                    working,
                    registry,
                )
                task["assigned_to"] = new_assigned
                new_state = state or "active"
            else:
                new_state = state

            task["state"] = new_state
            task["queued"] = False
            task["updated_at"] = timestamp(at)

            if new_state == "blocked":
                task["unblocker"] = _clean_text(unblocker, "unblocker", MAX_TEXT_LENGTH)
                task["reason"] = _clean_text(reason, "reason", MAX_TEXT_LENGTH) or cleaned_note
                self._disarm_countdown(task)
                self._queue_notification(
                    outbox,
                    "blocked",
                    task.get("manager"),
                    task,
                    at,
                    {"unblocker": task.get("unblocker"), "reason": task.get("reason")},
                )
            elif new_state == "active":
                task["unblocker"] = None
                task["reason"] = None
                task["resets_used"] = 0
                self._arm_countdown(task, at)
                if handoff_to is not None:
                    self._queue_notification(
                        outbox,
                        "handoff",
                        task.get("assigned_to"),
                        task,
                        at,
                        {"from_assigned_to": old_assigned, "note": cleaned_note},
                    )
            elif new_state == "paused":
                self._disarm_countdown(task)
            elif new_state == "done":
                self._disarm_countdown(task)
                next_task = self._find_next_queued(working, old_assigned, exclude_id=tid)
                if next_task is not None:
                    next_task["state"] = "active"
                    next_task["queued"] = False
                    next_task["resets_used"] = 0
                    next_task["updated_at"] = timestamp(at)
                    self._arm_countdown(next_task, at)
                    self._append_event(
                        next_task,
                        "auto_start",
                        "traffic_control",
                        at,
                        {"after_task_id": tid},
                    )
                    self._queue_notification(
                        outbox,
                        "auto_start",
                        next_task.get("assigned_to"),
                        next_task,
                        at,
                        {"after_task_id": tid},
                    )
                else:
                    self._queue_notification(
                        outbox,
                        "idle",
                        task.get("manager"),
                        task,
                        at,
                        {"idle_target": old_assigned},
                    )

            event_type = "handoff" if handoff_to is not None else "state"
            self._append_event(
                task,
                event_type,
                actor_name,
                at,
                {
                    "from_state": old_state,
                    "state": new_state,
                    "assigned_to": task.get("assigned_to"),
                    **({"unblocker": task.get("unblocker")} if task.get("unblocker") else {}),
                    **({"reason": task.get("reason")} if task.get("reason") else {}),
                    **({"note": cleaned_note} if cleaned_note else {}),
                },
            )
            self._save(working, self.global_paused, self._outbox + outbox)
            self._tasks = working
            self._outbox.extend(outbox)
            return self._with_virtual_last_event(task)

    @staticmethod
    def _find_next_queued(
        tasks: dict[str, dict],
        assigned_to: Optional[Union[str, dict]],
        exclude_id: str,
    ) -> Optional[dict]:
        candidates = [
            item
            for item in tasks.values()
            if item["task_id"] != exclude_id
            and item["state"] == "paused"
            and item.get("queued")
            and item.get("assigned_to") == assigned_to
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item["created_at"], item["task_id"]))
        return candidates[0]

    def pause(self, task_id: Optional[object] = None, *, actor: str = "system", at: Optional[datetime] = None) -> dict:
        """Pause a single task or pause all countdowns globally."""
        at = at or now_utc()
        actor_name = _clean_text(actor, "actor", MAX_TASK_ID_LENGTH, required=True)
        if task_id is None:
            with self._lock:
                self._save(self._tasks, True)
                self.global_paused = True
                return {"global_paused": True}
        return self.transition(task_id, state="paused", actor=actor_name, at=at)

    def resume(self, task_id: Optional[object] = None, *, actor: str = "system", at: Optional[datetime] = None) -> dict:
        """Resume a single paused task or resume all countdowns globally."""
        at = at or now_utc()
        actor_name = _clean_text(actor, "actor", MAX_TASK_ID_LENGTH, required=True)
        if task_id is None:
            with self._lock:
                self._save(self._tasks, False)
                self.global_paused = False
                return {"global_paused": False}
        return self.transition(task_id, state="active", actor=actor_name, at=at)

    def inquire(
        self,
        task_id: object,
        *,
        actor: str = "system",
        note: object = None,
        at: Optional[datetime] = None,
    ) -> dict:
        """Record an active status inquiry and queue a nudge unless deduped against a recent nudge."""
        at = at or now_utc()
        tid = _clean_text(task_id, "task_id", MAX_TASK_ID_LENGTH, required=True)
        actor_name = _clean_text(actor, "actor", MAX_TASK_ID_LENGTH, required=True)
        cleaned_note = _clean_text(note, "note", MAX_TEXT_LENGTH)
        with self._lock:
            working = deepcopy(self._tasks)
            task = working.get(tid)
            if task is None:
                raise TrafficControlError(f"Task '{tid}' not found")
            dedupe_window = timedelta(seconds=min(task["interval_seconds"], INQUIRE_DEDUPE_CAP_SECONDS))
            last_nudge = (
                parse_optional_timestamp(task.get("last_nudge_at"), "last_nudge_at", TrafficControlError)
                or parse_optional_timestamp(task.get("assigned_pinged_at"), "assigned_pinged_at", TrafficControlError)
            )
            deduped = last_nudge is not None and (at - last_nudge) < dedupe_window
            task["updated_at"] = timestamp(at)
            if not deduped:
                task["last_nudge_at"] = timestamp(at)
                self._queue_notification(
                    self._outbox,
                    "inquire",
                    task.get("assigned_to"),
                    task,
                    at,
                    {"note": cleaned_note},
                )
            self._append_event(
                task,
                "inquire",
                actor_name,
                at,
                {"deduped": deduped, **({"note": cleaned_note} if cleaned_note else {})},
            )
            self._save(working, self.global_paused)
            self._tasks = working
            return self._with_virtual_last_event(task)

    def get(self, task_id: str) -> Optional[dict]:
        """Pure read of one task with virtual last_event; never writes an event."""
        with self._lock:
            task = self._tasks.get(task_id)
            return self._with_virtual_last_event(task) if task is not None else None

    def list_tasks(self, assigned_to: Optional[str] = None, state: Optional[str] = None) -> list[dict]:
        """Pure read of tasks with virtual last_event; never writes an event."""
        with self._lock:
            items = []
            for task_id in sorted(self._tasks):
                task = self._tasks[task_id]
                if state is not None and task.get("state") != state:
                    continue
                if assigned_to is not None and task.get("assigned_to") != assigned_to:
                    continue
                items.append(self._with_virtual_last_event(task))
            return items

    def run_due(self, sender: Callable[[dict], tuple[int, dict]], at: Optional[datetime] = None) -> int:
        """Flush queued transition notifications and process expired stopwatch countdowns."""
        at = at or now_utc()
        sent_count = 0

        with self._lock:
            pending_outbox = deepcopy(self._outbox)

        delivered_ids: set[str] = set()
        delivered_pending_tasks: set[str] = set()
        for notification in pending_outbox:
            try:
                status, _body = sender(notification)
                if isinstance(status, int) and 200 <= status < 300:
                    delivered_ids.add(notification["id"])
                    if notification.get("kind") == "pending_transition" and isinstance(notification.get("task_id"), str):
                        delivered_pending_tasks.add(notification["task_id"])
                    sent_count += 1
            except Exception:
                continue

        if delivered_ids:
            with self._lock:
                working = deepcopy(self._tasks)
                for tid in delivered_pending_tasks:
                    if tid in working:
                        working[tid]["pending_transition"] = None
                remaining_outbox = [item for item in self._outbox if item.get("id") not in delivered_ids]
                self._save(working, self.global_paused, remaining_outbox)
                self._tasks = working
                self._outbox = remaining_outbox

        with self._lock:
            if self.global_paused:
                return sent_count
            working = deepcopy(self._tasks)
            to_send: list[tuple[str, str, dict]] = []
            for tid, task in working.items():
                if tid in self._inflight or task["state"] != "active":
                    continue
                next_ping = parse_optional_timestamp(task.get("next_ping_at"), "next_ping_at", TrafficControlError)
                escalation_due = parse_optional_timestamp(
                    task.get("escalation_due_at"), "escalation_due_at", TrafficControlError
                )
                if task.get("assigned_pinged_at") is None and next_ping is not None and at >= next_ping:
                    self._inflight.add(tid)
                    to_send.append((
                        tid,
                        "silence_ping",
                        {
                            "kind": "silence_ping",
                            "target": deepcopy(task["assigned_to"]),
                            "task_id": tid,
                            "title": task["title"],
                            "state": task["state"],
                            "assigned_to": deepcopy(task["assigned_to"]),
                            "manager": deepcopy(task.get("manager")),
                            "at": timestamp(at),
                        },
                    ))
                elif (
                    task.get("assigned_pinged_at") is not None
                    and task.get("escalated_at") is None
                    and escalation_due is not None
                    and at >= escalation_due
                    and task.get("manager") is not None
                ):
                    self._inflight.add(tid)
                    reason = (
                        "max_resets_reached"
                        if int(task.get("resets_used", 0)) >= int(task.get("max_resets", DEFAULT_MAX_RESETS))
                        else "silence_after_ping"
                    )
                    to_send.append((
                        tid,
                        "escalate",
                        {
                            "kind": "escalate",
                            "target": deepcopy(task["manager"]),
                            "task_id": tid,
                            "title": task["title"],
                            "state": task["state"],
                            "assigned_to": deepcopy(task["assigned_to"]),
                            "manager": deepcopy(task["manager"]),
                            "at": timestamp(at),
                            "reason": reason,
                        },
                    ))

        for tid, action, notification in to_send:
            success = False
            try:
                status, _body = sender(notification)
                success = isinstance(status, int) and 200 <= status < 300
                if success:
                    sent_count += 1
            except Exception:
                success = False
            finally:
                with self._lock:
                    try:
                        if success:
                            working = deepcopy(self._tasks)
                            task = working.get(tid)
                            if task is not None and task["state"] == "active":
                                if action == "silence_ping":
                                    task["assigned_pinged_at"] = timestamp(at)
                                    task["last_nudge_at"] = timestamp(at)
                                    task["escalation_due_at"] = timestamp(
                                        at + timedelta(seconds=task.get("follow_up_seconds", DEFAULT_FOLLOW_UP_CAP_SECONDS))
                                    )
                                    self._append_event(task, "silence_ping", "traffic_control", at, {})
                                elif action == "escalate":
                                    task["escalated_at"] = timestamp(at)
                                    self._append_event(
                                        task,
                                        "escalate",
                                        "traffic_control",
                                        at,
                                        {"reason": notification.get("reason", "silence")},
                                    )
                                self._save(working, self.global_paused)
                                self._tasks = working
                    finally:
                        self._inflight.discard(tid)
        return sent_count


def dispatch_notification(event: dict, registry, config, queue=None):
    """Deliver one Traffic Control notification to its Ovue target."""
    from .delivery.dispatch import deliver
    from .messaging.models import Message
    from .messaging.routing import parse_route

    route = parse_route(_to_route_selector(event.get("target"), registry), registry)
    if route is None:
        return 400, {"ok": False, "error": "Traffic Control target is unavailable"}

    kind = event.get("kind", "update")
    tid = event.get("task_id", "")
    title = event.get("title") or tid
    if kind == "silence_ping":
        lines = [
            f"Task check-in: {tid} ({title})",
            "Still working, blocked, or done?",
        ]
    elif kind == "escalate":
        lines = [
            f"Task escalation: {tid} ({title})",
            f"Assigned to: {event.get('assigned_to')}",
            f"Reason: {event.get('reason', 'silence')}",
        ]
    elif kind == "blocked":
        lines = [
            f"Task blocked: {tid} ({title})",
            f"Assigned to: {event.get('assigned_to')}",
            f"Unblocker: {event.get('unblocker') or 'unspecified'}",
            f"Reason: {event.get('reason') or 'unspecified'}",
        ]
    elif kind == "handoff":
        lines = [
            f"Task handoff: {tid} ({title})",
            f"Assigned to: {event.get('assigned_to')}",
        ]
    elif kind == "auto_start":
        lines = [
            f"Next queued task started: {tid} ({title})",
            f"After completed task: {event.get('after_task_id', '')}",
        ]
    elif kind == "idle":
        lines = [
            f"Agent idle after completing task: {tid} ({title})",
            f"Agent: {event.get('idle_target')}",
        ]
    elif kind == "inquire":
        lines = [
            f"Status inquiry for task: {tid} ({title})",
            "Please reset, update state, or hand off.",
        ]
    else:
        lines = [f"Traffic Control update: {tid} ({title}) -> {event.get('state')}"]

    if event.get("note"):
        lines.append(f"Note: {event['note']}")
    return deliver(Message(prompt="\n".join(lines), route=route), registry, config, queue=queue)


def run_worker(store: TaskStatusStore, sender: Callable[[dict], tuple[int, dict]], stop: threading.Event) -> None:
    while not stop.wait(1.0):
        try:
            store.run_due(sender)
        except (TrafficControlError, OSError):
            continue

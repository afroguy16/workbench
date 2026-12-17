"""Persistent, client-independent recurring Ovue dispatch schedules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Callable, Optional, TypedDict, Union
from uuid import uuid4


class ScheduleError(ValueError):
    """A schedule request or transition is invalid."""


LIFECYCLE = {"draft", "active", "paused", "completed", "expired", "archived"}


class ScheduleSpec(TypedDict):
    target: Union[str, dict]
    prompt: str
    interval_seconds: int
    max_runs: Optional[int]
    expires_at: Optional[str]


class ScheduleRecord(TypedDict, total=False):
    id: str
    target: Union[str, dict]
    prompt: str
    interval_seconds: int
    max_runs: Optional[int]
    expires_at: Optional[str]
    state: str
    created_at: str
    updated_at: str
    next_run_at: Optional[str]
    run_count: int
    attempt_count: int
    last_attempt: Optional[dict]
    events: list


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_timestamp(value, field: str) -> Optional[datetime]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ScheduleError(f"'{field}' must be an ISO 8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ScheduleError(f"'{field}' must be an ISO 8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ScheduleError(f"'{field}' must include a timezone")
    return parsed.astimezone(timezone.utc)


def validate_request(data: dict) -> ScheduleSpec:
    if not isinstance(data, dict):
        raise ScheduleError("Schedule body must be an object")
    fields = {"target", "prompt", "interval_seconds", "max_runs", "expires_at"}
    if set(data) - fields:
        raise ScheduleError("Schedule body contains unsupported fields")
    prompt = data.get("prompt")
    if not isinstance(prompt, str) or not prompt:
        raise ScheduleError("'prompt' must be a non-empty string")
    target = data.get("target")
    if not isinstance(target, (str, dict)):
        raise ScheduleError("'target' must use an Ovue selector string or object")
    interval = data.get("interval_seconds")
    if isinstance(interval, bool) or not isinstance(interval, int) or interval < 1:
        raise ScheduleError("'interval_seconds' must be a positive integer")
    max_runs = data.get("max_runs")
    if max_runs is not None and (isinstance(max_runs, bool) or not isinstance(max_runs, int) or max_runs < 1):
        raise ScheduleError("'max_runs' must be a positive integer or null")
    expiry = parse_timestamp(data.get("expires_at"), "expires_at")
    return {
        "target": target,
        "prompt": prompt,
        "interval_seconds": interval,
        "max_runs": max_runs,
        "expires_at": timestamp(expiry) if expiry else None,
    }


class ScheduleStore:
    """Serialize schedule state to an atomic private JSON file."""

    def __init__(self, path: str):
        self.path = Path(path).expanduser()
        self._lock = threading.RLock()
        self._dispatch_condition = threading.Condition(self._lock)
        self._inflight_schedules: set[str] = set()
        self._schedules = self._load()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as exc:
            raise ScheduleError("Schedule storage is unavailable or invalid") from exc
        if not isinstance(data, dict) or not isinstance(data.get("schedules"), list):
            raise ScheduleError("Schedule storage is unavailable or invalid")
        schedules = {}
        for item in data["schedules"]:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise ScheduleError("Schedule storage is unavailable or invalid")
            if item.get("state") not in LIFECYCLE or item["id"] in schedules:
                raise ScheduleError("Schedule storage is unavailable or invalid")
            schedules[item["id"]] = item
        return schedules

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        data = json.dumps({"version": 1, "schedules": list(self._schedules.values())}, ensure_ascii=False)
        fd, temp_path = tempfile.mkstemp(prefix=".schedules-", dir=str(self.path.parent))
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

    def _event(self, schedule: dict, action: str, actor: str, result: str, at: datetime) -> None:
        schedule.setdefault("events", []).append({
            "at": timestamp(at), "schedule_id": schedule["id"],
            "actor": actor, "action": action, "result": result,
        })

    def list(self) -> list[ScheduleRecord]:
        with self._lock:
            return [json.loads(json.dumps(item)) for item in self._schedules.values()]

    def get(self, schedule_id: str) -> Optional[ScheduleRecord]:
        with self._lock:
            item = self._schedules.get(schedule_id)
            return json.loads(json.dumps(item)) if item is not None else None

    def create(self, data: dict, actor: str, at: Optional[datetime] = None) -> ScheduleRecord:
        values = validate_request(data)
        at = at or now_utc()
        schedule = {
            "id": str(uuid4()), **values,
            "state": "expired" if values["expires_at"] and parse_timestamp(values["expires_at"], "expires_at") <= at else "draft",
            "created_at": timestamp(at),
            "updated_at": timestamp(at), "next_run_at": None, "run_count": 0,
            "attempt_count": 0, "last_attempt": None, "events": [],
        }
        with self._lock:
            self._event(schedule, "created", actor,
                        "expired-at-creation" if schedule["state"] == "expired" else "ok", at)
            self._schedules[schedule["id"]] = schedule
            self._save()
            return json.loads(json.dumps(schedule))

    def update(self, schedule_id: str, data: dict, actor: str, at: Optional[datetime] = None) -> Optional[ScheduleRecord]:
        at = at or now_utc()
        with self._lock:
            schedule = self._schedules.get(schedule_id)
            if schedule is None:
                return None
            if schedule["state"] not in ("draft", "paused"):
                raise ScheduleError("Only draft or paused schedules can be edited")
            fields = ("target", "prompt", "interval_seconds", "max_runs", "expires_at")
            if not isinstance(data, dict) or set(data) - set(fields):
                raise ScheduleError("Schedule update contains unsupported fields")
            values = validate_request({**{key: schedule[key] for key in fields}, **data})
            schedule.update(values)
            schedule["updated_at"] = timestamp(at)
            expiry = parse_timestamp(schedule.get("expires_at"), "expires_at")
            if expiry and expiry <= at:
                schedule["state"] = "expired"
                schedule["next_run_at"] = None
            elif schedule["state"] == "paused":
                schedule["next_run_at"] = timestamp(at + timedelta(seconds=schedule["interval_seconds"]))
            self._event(schedule, "updated", actor, "ok", at)
            self._save()
            return json.loads(json.dumps(schedule))

    def transition(self, schedule_id: str, action: str, actor: str, at: Optional[datetime] = None) -> Optional[ScheduleRecord]:
        at = at or now_utc()
        allowed = {"activate": ({"draft"}, "active"), "resume": ({"paused"}, "active"),
                   "pause": ({"active"}, "paused"),
                   "archive": ({"draft", "paused", "completed", "expired"}, "archived")}
        if action not in allowed:
            raise ScheduleError("Unknown schedule action")
        source, destination = allowed[action]
        with self._dispatch_condition:
            schedule = self._schedules.get(schedule_id)
            if schedule is None:
                return None
            while action == "pause" and schedule_id in self._inflight_schedules:
                self._dispatch_condition.wait()
                schedule = self._schedules.get(schedule_id)
                if schedule is None:
                    return None
            if schedule["state"] not in source:
                raise ScheduleError(f"Cannot {action} a schedule in state '{schedule['state']}'")
            if action in ("activate", "resume"):
                expiry = parse_timestamp(schedule.get("expires_at"), "expires_at")
                if expiry and expiry <= at:
                    schedule["state"] = "expired"
                    schedule["next_run_at"] = None
                    result = "expired-before-activation"
                else:
                    schedule["state"] = destination
                    schedule["next_run_at"] = timestamp(at + timedelta(seconds=schedule["interval_seconds"]))
                    result = "ok"
            else:
                schedule["state"] = destination
                if destination in ("paused", "archived"):
                    schedule["next_run_at"] = None
                result = "ok"
            schedule["updated_at"] = timestamp(at)
            self._event(schedule, action, actor, result, at)
            self._save()
            return json.loads(json.dumps(schedule))

    def run_due(self, registry_loader: Callable, sender: Callable, at: Optional[datetime] = None) -> int:
        """Attempt all due schedules independently; failures never increment run_count."""
        at = at or now_utc()
        with self._lock:
            expired = False
            for schedule in self._schedules.values():
                expiry = parse_timestamp(schedule.get("expires_at"), "expires_at")
                if (schedule["id"] not in self._inflight_schedules
                        and schedule["state"] in ("draft", "active", "paused")
                        and expiry and expiry <= at):
                    schedule["state"] = "expired"
                    schedule["next_run_at"] = None
                    schedule["updated_at"] = timestamp(at)
                    self._event(schedule, "expired", "ovue-scheduler", "expiry-reached", at)
                    expired = True
            if expired:
                self._save()
            due_ids = [sid for sid, item in self._schedules.items()
                       if item["state"] == "active" and item.get("next_run_at")
                       and parse_timestamp(item["next_run_at"], "next_run_at") <= at]
        attempted = 0
        for schedule_id in due_ids:
            with self._dispatch_condition:
                schedule = self._schedules.get(schedule_id)
                if (not schedule or schedule["state"] != "active"
                        or schedule_id in self._inflight_schedules):
                    continue
                self._inflight_schedules.add(schedule_id)
                snapshot = json.loads(json.dumps(schedule))
            try:
                try:
                    http_status, _body = sender(snapshot, registry_loader())
                    success = 200 <= http_status < 300
                except Exception:
                    http_status, success = 500, False
                attempted += 1
                with self._lock:
                    schedule = self._schedules.get(schedule_id)
                    if schedule and schedule["state"] == "active":
                        schedule["attempt_count"] += 1
                        if success:
                            schedule["run_count"] += 1
                        result = "delivered" if success else "delivery-failed"
                        schedule["last_attempt"] = {
                            "at": timestamp(at), "actor": "ovue-scheduler", "result": result,
                            "http_status": http_status,
                        }
                        self._event(schedule, "dispatch", "ovue-scheduler", result, at)
                        expiry = parse_timestamp(schedule.get("expires_at"), "expires_at")
                        if expiry and expiry <= at:
                            schedule["state"] = "expired"
                            schedule["next_run_at"] = None
                        elif success and schedule.get("max_runs") is not None and schedule["run_count"] >= schedule["max_runs"]:
                            schedule["state"] = "completed"
                            schedule["next_run_at"] = None
                        else:
                            schedule["next_run_at"] = timestamp(at + timedelta(seconds=schedule["interval_seconds"]))
                        schedule["updated_at"] = timestamp(at)
                        self._save()
            finally:
                with self._dispatch_condition:
                    self._inflight_schedules.discard(schedule_id)
                    self._dispatch_condition.notify_all()
        return attempted


def validate_target(target, registry) -> None:
    """Validate that a schedule target selects at least one recipient."""
    from .messaging.routing import parse_route

    route = parse_route(target, registry)
    if route is None:
        raise ValueError("'target' must select at least one recipient")


def dispatch_schedule(schedule: dict, registry, config, queue=None):
    """Send the stored prompt via Ovue's existing selector and delivery path."""
    from .delivery.dispatch import deliver
    from .messaging.models import Message
    from .messaging.routing import parse_route

    route = parse_route(schedule["target"], registry)
    if route is None:
        raise ScheduleError("Scheduled target cannot be empty")
    return deliver(Message(prompt=schedule["prompt"], route=route), registry, config, queue)


def run_worker(store: ScheduleStore, registry_loader: Callable, sender: Callable, stop: threading.Event) -> None:
    while not stop.wait(1.0):
        try:
            store.run_due(registry_loader, sender)
        except (ScheduleError, OSError):
            # A storage fault is visible to the API and does not kill the service loop.
            continue

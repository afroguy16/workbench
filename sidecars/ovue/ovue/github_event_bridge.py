"""Authenticated, configurable GitHub webhook normalization and dispatch."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import tempfile
import threading
from typing import Callable, Optional, Union


EVENT_KINDS = frozenset({
    "pull_request.ready_for_review",
    "pull_request.closed",
    "pull_request.merged",
    "review.approved",
    "review.changes_requested",
    "check.failed",
})
DEFAULT_DEBOUNCE_SECONDS = 5
MAX_DEBOUNCE_SECONDS = 3600
DELIVERY_RETENTION = timedelta(days=7)
MAX_STORED_DELIVERIES = 10_000
_SIGNATURE = re.compile(r"^sha256=[0-9a-f]{64}$")


class GitHubEventError(ValueError):
    """Invalid webhook input or event routing configuration."""


@dataclass(frozen=True)
class GitHubTransition:
    """Safe structured details for one supported GitHub state transition."""

    kind: str
    repository: str
    number: Optional[int]
    title: str
    url: str
    actor: str
    head_sha: str
    check_name: str
    delivery_id: str


def verify_signature(secret: str, body: bytes, signature: Optional[str]) -> bool:
    """Validate GitHub's sha256 HMAC without comparing signatures normally."""
    if not secret or not isinstance(body, bytes) or not isinstance(signature, str):
        return False
    if not _SIGNATURE.fullmatch(signature):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def _text(value: object, maximum: int = 500) -> str:
    if not isinstance(value, str):
        return ""
    printable = "".join(character for character in value if character.isprintable())
    return " ".join(printable.split())[:maximum]


def _repository(payload: dict) -> str:
    repository = payload.get("repository")
    full_name = repository.get("full_name") if isinstance(repository, dict) else None
    if not isinstance(full_name, str) or not re.fullmatch(r"[^/\s]+/[^/\s]+", full_name):
        raise GitHubEventError("Webhook repository is invalid")
    return full_name


def normalize_event(event_name: str, payload: dict, delivery_id: str,
                    required_checks: tuple[str, ...] = ()) -> Optional[GitHubTransition]:
    """Normalize supported event classes; return None for irrelevant events."""
    if not isinstance(payload, dict):
        raise GitHubEventError("Webhook payload must be an object")
    repository = _repository(payload)
    actor_obj = payload.get("sender")
    actor = _text(actor_obj.get("login")) if isinstance(actor_obj, dict) else ""
    pr = payload.get("pull_request")
    if event_name == "pull_request" and isinstance(pr, dict):
        action = payload.get("action")
        if action == "ready_for_review":
            kind = "pull_request.ready_for_review"
        elif action == "closed":
            kind = "pull_request.merged" if pr.get("merged") is True else "pull_request.closed"
        else:
            return None
        number = payload.get("number", pr.get("number"))
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise GitHubEventError("Webhook pull request number is invalid")
        head = pr.get("head")
        return GitHubTransition(
            kind=kind, repository=repository, number=number, title=_text(pr.get("title")),
            url=_text(pr.get("html_url"), 2048), actor=actor,
            head_sha=_text(head.get("sha")) if isinstance(head, dict) else "",
            check_name="", delivery_id=delivery_id,
        )

    review = payload.get("review")
    if (
        event_name == "pull_request_review"
        and payload.get("action") == "submitted"
        and isinstance(pr, dict)
        and isinstance(review, dict)
    ):
        state = review.get("state")
        if state not in ("approved", "changes_requested"):
            return None
        number = payload.get("number", pr.get("number"))
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise GitHubEventError("Webhook pull request number is invalid")
        review_user = review.get("user")
        review_actor = _text(review_user.get("login")) if isinstance(review_user, dict) else actor
        return GitHubTransition(
            kind=f"review.{state}", repository=repository, number=number,
            title=_text(pr.get("title")), url=_text(pr.get("html_url"), 2048),
            actor=review_actor, head_sha="", check_name="", delivery_id=delivery_id,
        )

    check_name = ""
    check_sha = ""
    check_state = ""
    if event_name == "check_run":
        check = payload.get("check_run")
        if not isinstance(check, dict) or payload.get("action") != "completed":
            return None
        check_name = _text(check.get("name"), 200)
        check_sha = _text(check.get("head_sha"), 100)
        check_state = _text(check.get("conclusion"), 100)
        prs = check.get("pull_requests")
    elif event_name == "status":
        check_name = _text(payload.get("context"), 200)
        check_sha = _text(payload.get("sha"), 100)
        check_state = _text(payload.get("state"), 100)
        prs = payload.get("pull_requests")
    else:
        return None

    if check_state not in {"failure", "error", "timed_out", "action_required", "startup_failure"} or check_name not in required_checks:
        return None
    pr_data = prs[0] if isinstance(prs, list) and prs and isinstance(prs[0], dict) else None
    number = pr_data.get("number") if pr_data else None
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        number = None
    return GitHubTransition(
        kind="check.failed", repository=repository, number=number,
        title=_text(pr_data.get("title")) if pr_data else "",
        url=_text(pr_data.get("html_url"), 2048) if pr_data else "",
        actor=actor, head_sha=check_sha, check_name=check_name, delivery_id=delivery_id,
    )


def _read_routing_config(path: str, repository: str) -> tuple[dict, int]:
    try:
        raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise GitHubEventError("GitHub event routing configuration is unavailable or invalid") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("repositories"), dict):
        raise GitHubEventError("GitHub event routing configuration is invalid")
    repo_config = raw["repositories"].get(repository)
    if repo_config is None:
        return {}, _debounce_seconds(raw.get("debounce_seconds", DEFAULT_DEBOUNCE_SECONDS))
    if not isinstance(repo_config, dict) or not isinstance(repo_config.get("routes", {}), dict):
        raise GitHubEventError("GitHub repository routing configuration is invalid")
    routes = repo_config.get("routes", {})
    for kind, route in routes.items():
        if (
            kind not in EVENT_KINDS
            or not isinstance(route, (str, dict))
            or (isinstance(route, str) and not route.strip())
        ):
            raise GitHubEventError("GitHub repository route is invalid")
    checks = repo_config.get("required_checks", [])
    if not isinstance(checks, list) or any(not isinstance(item, str) or not item.strip() for item in checks):
        raise GitHubEventError("GitHub required checks configuration is invalid")
    task_rules = repo_config.get("traffic_control", {})
    if not isinstance(task_rules, dict):
        raise GitHubEventError("GitHub Traffic Control mappings are invalid")
    for kind, updates in task_rules.items():
        if kind not in EVENT_KINDS or not isinstance(updates, list):
            raise GitHubEventError("GitHub Traffic Control mappings are invalid")
        for update in updates:
            if not isinstance(update, dict) or set(update) != {"agent_id", "task"}:
                raise GitHubEventError("GitHub Traffic Control mappings are invalid")
            from .traffic_control import TrafficControlError, validate_heartbeat_request
            try:
                validate_heartbeat_request({"agent_id": update["agent_id"], "tasks": [update["task"]]})
            except (TrafficControlError, KeyError, TypeError):
                raise GitHubEventError("GitHub Traffic Control mappings are invalid") from None
    selected = dict(repo_config)
    selected["routes"] = routes
    selected["required_checks"] = tuple(checks)
    selected["traffic_control"] = task_rules
    return selected, _debounce_seconds(raw.get("debounce_seconds", DEFAULT_DEBOUNCE_SECONDS))


def _debounce_seconds(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_DEBOUNCE_SECONDS:
        raise GitHubEventError("GitHub event debounce must be an integer from 0 to 3600")
    return value


def _fingerprint(event: GitHubTransition, route: Union[str, dict]) -> str:
    route_key = json.dumps(route, sort_keys=True, separators=(",", ":"))
    resource = f"#{event.number}" if event.number is not None else f"sha:{event.head_sha} check:{event.check_name}"
    raw = f"{event.repository}|{resource}|{event.kind}|{route_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class GitHubEventStore:
    """Atomic private delivery ledger for webhook dedupe and debounce."""

    def __init__(self, path: str):
        self.path = Path(path).expanduser()
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"version": 1, "deliveries": {}, "last_routed": {}}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GitHubEventError("GitHub event state storage is unavailable or invalid") from exc
        if (not isinstance(data, dict) or data.get("version") != 1
                or not isinstance(data.get("deliveries"), dict)
                or not isinstance(data.get("last_routed"), dict)):
            raise GitHubEventError("GitHub event state storage is unavailable or invalid")
        # A pending record belongs to a process that no longer owns this store.
        # Let GitHub retry it after a restart instead of treating it as delivered.
        data["deliveries"] = {
            key: value for key, value in data["deliveries"].items()
            if not (isinstance(value, dict) and value.get("state") == "pending")
        }
        return data

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temp_path = tempfile.mkstemp(prefix=".github-events-", dir=str(self.path.parent))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self._data, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            os.chmod(self.path, 0o600)
        finally:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass

    @staticmethod
    def _now_text(at: datetime) -> str:
        return at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _parse_time(value: object) -> Optional[datetime]:
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None

    def claim(self, delivery_id: str, fingerprint: str, debounce_seconds: int,
              at: Optional[datetime] = None) -> str:
        """Return dispatch, duplicate or debounced while durably claiming a delivery."""
        at = at or datetime.now(timezone.utc)
        with self._lock:
            snapshot = deepcopy(self._data)
            deliveries = self._data["deliveries"]
            if delivery_id in deliveries:
                entry = deliveries[delivery_id]
                if isinstance(entry, dict) and entry.get("state") == "pending":
                    return "in_progress"
                return "duplicate"
            cutoff = at - DELIVERY_RETENTION
            for key, entry in list(deliveries.items()):
                stamp = self._parse_time(entry.get("at")) if isinstance(entry, dict) else None
                if stamp is None or stamp < cutoff:
                    deliveries.pop(key, None)
            if len(deliveries) >= MAX_STORED_DELIVERIES:
                oldest = sorted(deliveries, key=lambda key: deliveries[key].get("at", ""))
                for key in oldest[: max(1, len(deliveries) - MAX_STORED_DELIVERIES + 1)]:
                    deliveries.pop(key, None)

            last = self._parse_time(self._data["last_routed"].get(fingerprint))
            if last is not None and at - last < timedelta(seconds=debounce_seconds):
                deliveries[delivery_id] = {"state": "debounced", "at": self._now_text(at)}
                try:
                    self._save()
                except OSError:
                    self._data = snapshot
                    raise
                return "debounced"
            if any(item.get("state") == "pending" and item.get("fingerprint") == fingerprint
                   for item in deliveries.values() if isinstance(item, dict)):
                return "in_progress"
            deliveries[delivery_id] = {
                "state": "pending", "fingerprint": fingerprint, "at": self._now_text(at),
            }
            try:
                self._save()
            except OSError:
                self._data = snapshot
                raise
            return "dispatch"

    def finish(self, delivery_id: str, success: bool, at: Optional[datetime] = None) -> None:
        at = at or datetime.now(timezone.utc)
        with self._lock:
            snapshot = deepcopy(self._data)
            delivery = self._data["deliveries"].get(delivery_id)
            if not isinstance(delivery, dict) or delivery.get("state") != "pending":
                return
            if success:
                delivery["state"] = "delivered"
                delivery["at"] = self._now_text(at)
                self._data["last_routed"][delivery["fingerprint"]] = self._now_text(at)
                if len(self._data["last_routed"]) > MAX_STORED_DELIVERIES:
                    self._data["last_routed"] = dict(list(self._data["last_routed"].items())[-MAX_STORED_DELIVERIES:])
            else:
                self._data["deliveries"].pop(delivery_id, None)
            try:
                self._save()
            except OSError:
                self._data = snapshot
                raise


class GitHubEventBridge:
    """Verify, normalize, deduplicate and route GitHub webhooks through Ovue."""

    def __init__(self, secret: str, config_path: str, state_path: str,
                 sender: Callable[[GitHubTransition, Union[str, dict]], tuple[int, dict]],
                 transition_hook: Optional[Callable[[GitHubTransition], None]] = None,
                 store: Optional[GitHubEventStore] = None):
        self._secret = secret
        self.config_path = config_path
        self.store = store or GitHubEventStore(state_path)
        self.sender = sender
        self.transition_hook = transition_hook

    def handle(self, event_name: str, delivery_id: str, signature: Optional[str],
               body: bytes, at: Optional[datetime] = None) -> tuple[int, dict]:
        if not event_name or len(event_name) > 100 or not event_name.isprintable():
            return 400, {"ok": False, "error": "Missing or invalid GitHub event name"}
        if not delivery_id or len(delivery_id) > 200 or not delivery_id.isprintable():
            return 400, {"ok": False, "error": "Missing or invalid GitHub delivery ID"}
        if not verify_signature(self._secret, body, signature):
            return 401, {"ok": False, "error": "Invalid GitHub webhook signature"}
        try:
            payload = json.loads(body.decode("utf-8"))
            if not isinstance(payload, dict):
                raise GitHubEventError("Webhook payload must be an object")
            repository = _repository(payload)
            repo_config, debounce = _read_routing_config(self.config_path, repository)
            event = normalize_event(event_name, payload, delivery_id, repo_config.get("required_checks", ()))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return 400, {"ok": False, "error": "Webhook payload must be valid JSON"}
        except GitHubEventError as exc:
            return 400, {"ok": False, "error": str(exc)}
        if event is None:
            return 202, {"ok": True, "ignored": True}
        route = repo_config.get("routes", {}).get(event.kind)
        task_rules = repo_config.get("traffic_control", {}).get(event.kind, [])
        if route is None and not task_rules:
            return 202, {"ok": True, "ignored": True, "event": event.kind}
        fingerprint_route = route if route is not None else {"traffic_control": task_rules}
        try:
            claim = self.store.claim(delivery_id, _fingerprint(event, fingerprint_route), debounce, at)
        except (GitHubEventError, OSError):
            return 503, {"ok": False, "error": "GitHub event state storage is unavailable"}
        if claim == "duplicate":
            return 202, {"ok": True, "duplicate": True, "event": event.kind}
        if claim == "debounced":
            return 202, {"ok": True, "debounced": True, "event": event.kind}
        if claim == "in_progress":
            return 503, {
                "ok": False,
                "error": "Matching GitHub event delivery is still in progress; retry is safe",
            }
        try:
            if self.transition_hook is not None:
                self.transition_hook(event)
            if route is None:
                status = 200
                success = True
            else:
                status, _body = self.sender(event, route)
                success = isinstance(status, int) and 200 <= status < 300
        except Exception:
            success = False
            status = 503
        try:
            self.store.finish(delivery_id, success, at)
        except (GitHubEventError, OSError):
            return 503, {"ok": False, "error": "GitHub event state storage is unavailable"}
        if not success:
            return 503, {"ok": False, "error": "GitHub event delivery failed; retry is safe"}
        return 202, {"ok": True, "event": event.kind}


def make_traffic_control_hook(store, routing_config_path: str):
    """Apply optional external per-repository task mappings to Traffic Control."""
    def update(event: GitHubTransition) -> None:
        repo_config, _ = _read_routing_config(routing_config_path, event.repository)
        rules = repo_config.get("traffic_control", {}).get(event.kind, [])
        for rule in rules:
            store.heartbeat_batch(rule["agent_id"], [rule["task"]])
    return update


def make_ovue_sender(registry_loader: Callable[[], object], config: object):
    """Build the existing Ovue selector and delivery path for a bridge."""
    def send(event: GitHubTransition, selector: Union[str, dict]) -> tuple[int, dict]:
        from .delivery.dispatch import deliver
        from .messaging.models import Message
        from .messaging.routing import parse_route

        try:
            registry = registry_loader()
            route = parse_route(selector, registry)
        except (ValueError, OSError):
            return 503, {"ok": False, "error": "GitHub event route is unavailable"}
        if route is None:
            return 503, {"ok": False, "error": "GitHub event route is unavailable"}
        resource = f"Pull request #{event.number}" if event.number is not None else "Required check failure"
        lines = [
            f"GitHub event: {event.kind}",
            f"Repository: {event.repository}",
            f"{resource}: {event.title}" if event.title else resource,
        ]
        if event.url:
            lines.append(f"URL: {event.url}")
        if event.actor:
            lines.append(f"Actor: @{event.actor}")
        if event.check_name:
            lines.append(f"Required check: {event.check_name}")
        if event.head_sha:
            lines.append(f"Head: {event.head_sha}")
        return deliver(Message(prompt="\n".join(lines), route=route), registry, config)
    return send

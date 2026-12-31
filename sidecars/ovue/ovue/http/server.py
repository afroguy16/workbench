"""HTTP surface: authenticate, parse, hand off, answer. No business logic here."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import sys
import threading
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import UUID

from .. import registration
from .auth import is_authorized
from ..config import Config
from ..delivery.antigravity_queue import AntigravityQueue, QueueError
from ..delivery.dispatch import deliver
from ..delivery import inbox as delivery_inbox
from ..delivery import status as delivery_status
from ..messaging.payload import parse_message
from ..messaging.models import Message, Route
from ..registry.store import empty_registry, load_registry
from ..scheduler import ScheduleError, ScheduleStore, dispatch_schedule, run_worker, validate_target
from ..github_event_bridge import GitHubEventBridge
from ..event_subscriptions import (
    EventRouterError,
    EventSubscriptionStore,
    InvalidSubscriptionCredential,
    SubscriptionTargetMismatch,
    authorize_subscription_target,
)
from ..traffic_control import (
    TaskStatusStore, TrafficControlError, dispatch_notification,
    run_worker as run_traffic_worker,
)


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _parse_wait(query: str) -> float:
    params = parse_qs(query, keep_blank_values=True)
    if "wait" not in params:
        return 0.0
    values = params["wait"]
    if len(values) != 1:
        raise ValueError("Invalid 'wait' query parameter")
    raw = values[0].strip()
    if not raw:
        raise ValueError("Invalid 'wait' query parameter: must be a non-negative number")
    try:
        wait = float(raw)
    except ValueError:
        raise ValueError("Invalid 'wait' query parameter: must be a non-negative number") from None
    if not math.isfinite(wait) or wait < 0:
        raise ValueError("Invalid 'wait' query parameter: must be a non-negative number")
    return min(wait, delivery_inbox.MAX_WAIT_SECONDS)


def _parse_ack_message_ids(raw_body: bytes):
    text = raw_body.decode("utf-8")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("JSON body must be an object")
    has_many = "message_ids" in data
    has_one = "message_id" in data
    if has_many and has_one:
        raise ValueError("Provide either 'message_ids' or 'message_id', not both")
    if has_many:
        ids = data["message_ids"]
        if not isinstance(ids, list) or not ids:
            raise ValueError("'message_ids' must be a non-empty array of valid message_id UUIDs")
        if not all(delivery_inbox.is_valid_message_id(mid) for mid in ids):
            raise ValueError("'message_ids' must contain only valid UUIDs")
        return ids
    if has_one:
        mid = data["message_id"]
        if not delivery_inbox.is_valid_message_id(mid):
            raise ValueError("'message_id' must be a valid UUID")
        return [mid]
    raise ValueError("'message_ids' is required")


def make_handler(config: Config, queue=None, schedule_store=None, task_status_store=None, github_event_bridge=None,
                 event_subscription_store=None):
    schedules = schedule_store or ScheduleStore(config.schedules_path)
    task_statuses = task_status_store or TaskStatusStore(config.task_status_path)
    github_events = github_event_bridge
    if github_events is None and config.github_webhook_secret and config.github_event_config_path:
        github_events = GitHubEventBridge(
            config.github_webhook_secret,
            config.github_event_config_path,
            config.github_event_state_path,
            task_statuses,
            registry_loader=lambda: load_registry(config),
        )
    event_subscriptions = event_subscription_store or EventSubscriptionStore(config.event_subscriptions_path)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            sys.stderr.write(f"[ovue] {self.address_string()} - {format % args}\n")
            sys.stderr.flush()

        def _send(self, status: int, body: dict):
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self) -> bool:
            if not config.secret:
                self._send(500, {"ok": False, "error": "OVUE_SECRET is not configured"})
                return False
            if not is_authorized(self.headers, config.secret):
                self._send(401, {"ok": False, "error": "Unauthorized"})
                return False
            return True

        def _subscription_registry(self, target):
            try:
                registry = load_registry(config)
            except ValueError:
                self._send(503, {"ok": False, "error": "Ovue registry is unavailable"})
                return None
            try:
                authorize_subscription_target(self.headers, target, registry, config.subscription_tokens)
            except InvalidSubscriptionCredential:
                self._send(401, {"ok": False, "error": "Unauthorized"})
                return None
            except SubscriptionTargetMismatch:
                self._send(403, {"ok": False, "error": "Subscription credential does not own target"})
                return None
            except ValueError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return None
            return registry

        def _read_body(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"ok": False, "error": "Invalid Content-Length"})
                return None
            if length <= 0 or length > config.max_body_bytes:
                self._send(400, {"ok": False, "error": "Body missing or exceeds 1 MiB limit"})
                return None
            return self.rfile.read(length)

        def _resolve_inbox_target(self, raw_recipient: str):
            if not raw_recipient.strip():
                self._send(400, {"ok": False, "error": "Invalid recipient"})
                return None
            try:
                registry = load_registry(config)
            except ValueError:
                self._send(503, {"ok": False, "error": "Ovue registry is unavailable"})
                return None
            target, err = delivery_inbox.resolve_inbox_target(raw_recipient, registry)
            if err is not None:
                self._send(*err)
                return None
            return target

        def do_GET(self):
            parsed = urlsplit(self.path)
            path = parsed.path
            if path == "/health":
                self._send(200, {"status": "ok", "service": "ovue"})
            elif path.startswith("/status/"):
                self._get_status(path[len("/status/"):].strip("/"))
            elif path.startswith("/inbox/"):
                segment = path[len("/inbox/"):].rstrip("/")
                if not segment or "/" in segment:
                    self._send(404, {"ok": False, "error": "Not found"})
                    return
                self._get_inbox(unquote(segment), parsed.query)
            elif path == "/schedules":
                self._get_schedules()
            elif path == "/subscriptions":
                self._get_subscriptions(parsed.query)
            elif path == "/traffic-control/tasks":
                self._get_task_statuses(parsed.query)
            elif path.startswith("/traffic-control/tasks/"):
                self._get_task(unquote(path[len("/traffic-control/tasks/"):].strip("/")))
            elif path.startswith("/schedules/"):
                self._get_schedule(unquote(path[len("/schedules/"):].strip("/")))
            elif path.startswith("/messages/"):
                self._get_message(path[len("/messages/"):].strip("/"))
            else:
                self._send(404, {"ok": False, "error": "Not found"})

        def _get_message(self, message_id):
            if not self._authorized():
                return
            try:
                if str(UUID(message_id)) != message_id:
                    raise ValueError
            except ValueError:
                self._send(404, {"ok": False, "error": "Message not found"})
                return
            if queue is None:
                self._send(503, {"ok": False, "error": "Antigravity queue unavailable"})
                return
            try:
                message = queue.status(message_id)
            except QueueError:
                self._send(503, {"ok": False, "error": "Antigravity queue unavailable"})
                return
            if message is None:
                self._send(404, {"ok": False, "error": "Message not found"})
            else:
                self._send(200, {"ok": True, **message})

        def _get_schedules(self):
            if not self._authorized():
                return
            try:
                items = schedules.list()
            except ScheduleError as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return
            self._send(200, {"ok": True, "schedules": items})

        def _get_subscriptions(self, query: str):
            params = parse_qs(query, keep_blank_values=True)
            targets = params.get("target_agent", [])
            if len(targets) != 1:
                self._send(400, {"ok": False, "error": "Provide one target_agent query parameter"})
                return
            registry = self._subscription_registry(targets[0])
            if registry is None:
                return
            try:
                result = event_subscriptions.list_for(targets[0], registry)
            except (EventRouterError, ValueError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Event subscription storage is unavailable"})
                return
            self._send(200, {"ok": True, **result})

        def _get_task_statuses(self, query: str):
            if not self._authorized():
                return
            params = parse_qs(query, keep_blank_values=True)
            assigned_to = params.get("assigned_to", [None])[0]
            state = params.get("state", [None])[0]
            try:
                items = task_statuses.list_tasks(
                    assigned_to=assigned_to.strip() if isinstance(assigned_to, str) and assigned_to.strip() else None,
                    state=state.strip() if isinstance(state, str) and state.strip() else None,
                )
            except (TrafficControlError, OSError):
                self._send(503, {"ok": False, "error": "Task status storage is unavailable"})
                return
            self._send(200, {"ok": True, "global_paused": task_statuses.global_paused, "tasks": items})

        def _get_task(self, task_id: str):
            if not self._authorized():
                return
            if not task_id or "/" in task_id:
                self._send(404, {"ok": False, "error": "Not found"})
                return
            task = task_statuses.get(task_id)
            if task is None:
                self._send(404, {"ok": False, "error": "Task not found"})
                return
            self._send(200, {"ok": True, "task": task})

        def _get_schedule(self, schedule_id: str):
            if not self._authorized():
                return
            if not schedule_id or "/" in schedule_id:
                self._send(404, {"ok": False, "error": "Not found"})
                return
            try:
                schedule = schedules.get(schedule_id)
            except ScheduleError as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return
            if schedule is None:
                self._send(404, {"ok": False, "error": "Schedule not found"})
            else:
                self._send(200, {"ok": True, "schedule": schedule})

        def _schedule_request(self):
            raw_body = self._read_body()
            if raw_body is None:
                return None
            try:
                data = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send(400, {"ok": False, "error": "Request body must be valid JSON"})
                return None
            if not isinstance(data, dict):
                self._send(400, {"ok": False, "error": "Request body must be an object"})
                return None
            return data

        def _validate_schedule_target(self, data, required=True):
            if not required and "target" not in data:
                return True
            try:
                registry = load_registry(config)
            except ValueError as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return False
            try:
                validate_target(data.get("target"), registry)
            except ValueError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return False
            return True

        def do_PATCH(self):
            path = urlsplit(self.path).path.rstrip("/")
            if not path.startswith("/schedules/"):
                self._send(404, {"ok": False, "error": "Not found"})
                return
            if not self._authorized():
                return
            schedule_id = unquote(path[len("/schedules/"):])
            if not schedule_id or "/" in schedule_id:
                self._send(404, {"ok": False, "error": "Not found"})
                return
            data = self._schedule_request()
            if data is None or not self._validate_schedule_target(data, required=False):
                return
            try:
                schedule = schedules.update(schedule_id, data, "authenticated-caller")
            except ScheduleError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Schedule storage is unavailable"})
                return
            if schedule is None:
                self._send(404, {"ok": False, "error": "Schedule not found"})
            else:
                self._send(200, {"ok": True, "schedule": schedule})

        def _get_status(self, conversation_id: str):
            if not self._authorized():
                return
            if not delivery_status.valid_conversation_id(conversation_id):
                self._send(400, {"ok": False, "error": "Invalid conversation_id"})
                return
            try:
                registry = load_registry(config)
            except ValueError as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return
            status, body = delivery_status.get_status(conversation_id, registry, config)
            self._send(status, body)

        def _get_inbox(self, raw_recipient: str, query: str):
            if not self._authorized():
                return
            try:
                wait = _parse_wait(query)
            except ValueError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            target = self._resolve_inbox_target(raw_recipient)
            if target is None:
                return
            status, body = delivery_inbox.read_inbox(target, wait, config)
            self._send(status, body)

        def _post_inbox_ack(self, raw_recipient: str):
            if not self._authorized():
                return
            target = self._resolve_inbox_target(raw_recipient)
            if target is None:
                return
            raw_body = self._read_body()
            if raw_body is None:
                return
            try:
                message_ids = _parse_ack_message_ids(raw_body)
            except (UnicodeDecodeError, ValueError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            status, body = delivery_inbox.ack_inbox(target, message_ids, config)
            self._send(status, body)

        def _post_agents_register(self):
            if not self._authorized():
                return
            raw_body = self._read_body()
            if raw_body is None:
                return
            try:
                req = registration.parse_request(raw_body)
            except (UnicodeDecodeError, ValueError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            status, body = registration.register_agent(req, config)
            self._send(status, body)

        def do_POST(self):
            path = urlsplit(self.path).path
            trimmed = path.rstrip("/")
            if trimmed == "/subscriptions":
                self._post_subscriptions()
                return
            if trimmed == "/events":
                self._post_event()
                return
            if trimmed == "/agents/register":
                self._post_agents_register()
                return
            if trimmed == "/schedules":
                self._post_schedule()
                return
            if trimmed == "/traffic-control/tasks":
                self._post_task_start()
                return
            if trimmed == "/traffic-control/pause":
                self._post_traffic_global("pause")
                return
            if trimmed == "/traffic-control/resume":
                self._post_traffic_global("resume")
                return
            if trimmed.startswith("/traffic-control/tasks/"):
                self._post_task_action(trimmed[len("/traffic-control/tasks/"):])
                return
            if trimmed == "/github/events":
                self._post_github_event()
                return
            if trimmed.startswith("/schedules/"):
                self._post_schedule_action(trimmed[len("/schedules/"):])
                return
            if trimmed.startswith("/inbox/") and trimmed.endswith("/ack"):
                middle = trimmed[len("/inbox/"):-len("/ack")]
                if not middle or "/" in middle:
                    self._send(404, {"ok": False, "error": "Not found"})
                    return
                self._post_inbox_ack(unquote(middle))
                return
            if path not in ("/", "/ovue"):
                self._send(404, {"ok": False, "error": "Not found"})
                return
            if not self._authorized():
                return
            raw_body = self._read_body()
            if raw_body is None:
                return

            registry_error = None
            try:
                registry = load_registry(config)
            except ValueError as exc:
                registry, registry_error = empty_registry(), str(exc)
            try:
                message = parse_message(raw_body, self.headers.get("Content-Type", ""), registry)
            except (UnicodeDecodeError, ValueError) as exc:  # JSONDecodeError is a ValueError
                if registry_error:
                    self._send(503, {"ok": False, "error": registry_error})
                else:
                    self._send(400, {"ok": False, "error": str(exc)})
                return
            if registry_error and message.route is not None:
                self._send(503, {"ok": False, "error": registry_error})
                return

            status, body = deliver(message, registry, config, queue)
            self._send(status, body)

        def _post_subscriptions(self):
            raw_body = self._read_body()
            if raw_body is None:
                return
            try:
                data = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            if not isinstance(data, dict):
                self._send(400, {"ok": False, "error": "Registration must be a JSON object"})
                return
            registry = self._subscription_registry(data.get("target_agent"))
            if registry is None:
                return
            try:
                result = event_subscriptions.register(data, registry)
            except (EventRouterError, ValueError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Event subscription storage is unavailable"})
                return
            self._send(201, {"ok": True, **result})

        def _post_event(self):
            if not self._authorized():
                return
            raw_body = self._read_body()
            if raw_body is None:
                return
            try:
                data = json.loads(raw_body.decode("utf-8"))
                registry = load_registry(config)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except ValueError:
                self._send(503, {"ok": False, "error": "Ovue registry is unavailable"})
                return

            def send(target_id, prompt):
                message = Message(prompt=prompt, route=Route(conversations=(target_id,)))
                return deliver(message, registry, config, queue)

            try:
                status, body = event_subscriptions.route(data, registry, send)
            except OSError:
                self._send(503, {"ok": False, "error": "Event subscription storage is unavailable"})
                return
            self._send(status, body)

        def do_DELETE(self):
            parsed = urlsplit(self.path)
            prefix = "/subscriptions/"
            if not parsed.path.startswith(prefix) or "/" in parsed.path[len(prefix):]:
                self._send(404, {"ok": False, "error": "Not found"})
                return
            subscription_id = unquote(parsed.path[len(prefix):])
            params = parse_qs(parsed.query, keep_blank_values=True)
            targets = params.get("target_agent", [])
            if len(targets) != 1:
                self._send(400, {"ok": False, "error": "Provide one target_agent query parameter"})
                return
            registry = self._subscription_registry(targets[0])
            if registry is None:
                return
            try:
                deleted = event_subscriptions.delete(targets[0], subscription_id, registry)
            except (EventRouterError, ValueError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Event subscription storage is unavailable"})
                return
            self._send(200 if deleted else 404, {"ok": deleted})

        def _post_github_event(self):
            if github_events is None:
                self._send(503, {"ok": False, "error": "GitHub event bridge is not configured"})
                return
            raw_body = self._read_body()
            if raw_body is None:
                return
            event_name = self.headers.get("X-GitHub-Event", "")
            delivery_id = self.headers.get("X-GitHub-Delivery", "")
            signature = self.headers.get("X-Hub-Signature-256")
            status, body = github_events.handle(event_name, delivery_id, signature, raw_body)
            self._send(status, body)

        def _read_json_object(self, required: bool = True) -> dict | None:
            raw_body = self._read_body()
            if raw_body is None:
                return None
            if not raw_body.strip() and not required:
                return {}
            try:
                data = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return None
            if not isinstance(data, dict):
                self._send(400, {"ok": False, "error": "Request body must be a JSON object"})
                return None
            return data

        def _post_task_start(self):
            if not self._authorized():
                return
            data = self._read_json_object()
            if data is None:
                return
            try:
                registry = load_registry(config)
            except ValueError:
                registry = None
            try:
                task = task_statuses.start(
                    data.get("task_id"),
                    title=data.get("title"),
                    assigned_to=data.get("assigned_to"),
                    manager=data.get("manager"),
                    interval_seconds=data.get("interval_seconds", 900),
                    max_resets=data.get("max_resets", 3),
                    follow_up_seconds=data.get("follow_up_seconds"),
                    state=data.get("state", "active"),
                    unblocker=data.get("unblocker"),
                    reason=data.get("reason"),
                    queued=bool(data.get("queued", False)),
                    actor=data.get("actor", "authenticated-caller"),
                    registry=registry,
                )
            except TrafficControlError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Task status storage is unavailable"})
                return
            self._send(200, {"ok": True, "task": task})

        def _post_traffic_global(self, action: str):
            if not self._authorized():
                return
            data = self._read_json_object(required=False)
            if data is None:
                return
            actor = data.get("actor", "authenticated-caller")
            try:
                result = task_statuses.pause(actor=actor) if action == "pause" else task_statuses.resume(actor=actor)
            except TrafficControlError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Task status storage is unavailable"})
                return
            self._send(200, {"ok": True, **result})

        def _post_task_action(self, suffix: str):
            if not self._authorized():
                return
            parts = suffix.split("/")
            if len(parts) != 2 or not all(parts):
                self._send(404, {"ok": False, "error": "Not found"})
                return
            task_id, action = map(unquote, parts)
            if action not in {"reset", "state", "handoff", "inquire", "pause", "resume"}:
                self._send(404, {"ok": False, "error": "Not found"})
                return
            data = self._read_json_object(required=False)
            if data is None:
                return
            actor = data.get("actor", "authenticated-caller")
            try:
                registry = load_registry(config)
            except ValueError:
                registry = None
            try:
                if action == "reset":
                    task = task_statuses.reset(task_id, actor=actor, note=data.get("note"))
                elif action in {"state", "handoff"}:
                    task = task_statuses.transition(
                        task_id,
                        state=data.get("state"),
                        handoff_to=data.get("handoff_to") or data.get("assigned_to"),
                        unblocker=data.get("unblocker"),
                        reason=data.get("reason"),
                        note=data.get("note"),
                        actor=actor,
                        registry=registry,
                    )
                elif action == "inquire":
                    task = task_statuses.inquire(task_id, actor=actor, note=data.get("note"))
                elif action == "pause":
                    task = task_statuses.pause(task_id, actor=actor)
                else:
                    task = task_statuses.resume(task_id, actor=actor)
            except TrafficControlError as exc:
                code = 404 if "not found" in str(exc).lower() else 400
                self._send(code, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Task status storage is unavailable"})
                return
            self._send(200, {"ok": True, "task": task})

        def _post_schedule(self):
            if not self._authorized():
                return
            data = self._schedule_request()
            if data is None or not self._validate_schedule_target(data):
                return
            try:
                schedule = schedules.create(data, "authenticated-caller")
            except ScheduleError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Schedule storage is unavailable"})
                return
            self._send(201, {"ok": True, "schedule": schedule})

        def _post_schedule_action(self, suffix: str):
            if not self._authorized():
                return
            parts = suffix.split("/")
            if len(parts) != 2 or not all(parts):
                self._send(404, {"ok": False, "error": "Not found"})
                return
            schedule_id, action = map(unquote, parts)
            try:
                schedule = schedules.transition(schedule_id, action, "authenticated-caller")
            except ScheduleError as exc:
                self._send(409, {"ok": False, "error": str(exc)})
                return
            except OSError:
                self._send(503, {"ok": False, "error": "Schedule storage is unavailable"})
                return
            if schedule is None:
                self._send(404, {"ok": False, "error": "Schedule not found"})
            else:
                self._send(200, {"ok": True, "schedule": schedule})

    return Handler


def serve(config: Config) -> None:
    schedules = ScheduleStore(config.schedules_path)
    task_statuses = TaskStatusStore(config.task_status_path)

    def registry_loader():
        return load_registry(config)

    with AntigravityQueue(config) as queue:
        worker = threading.Thread(
            target=run_worker,
            args=(schedules, registry_loader,
                  lambda item, registry: dispatch_schedule(item, registry, config, queue),
                  threading.Event()),
            name="ovue-scheduler", daemon=True,
        )
        worker.start()

        def send_transition(event):
            try:
                registry = load_registry(config)
            except ValueError:
                return 503, {"ok": False, "error": "Ovue registry is unavailable"}
            return dispatch_notification(event, registry, config, queue=queue)

        traffic_stop = threading.Event()
        traffic_worker = threading.Thread(
            target=run_traffic_worker,
            args=(task_statuses, send_transition, traffic_stop),
            name="ovue-traffic-control", daemon=True,
        )
        traffic_worker.start()
        with _Server((config.host, config.port), make_handler(config, queue=queue, schedule_store=schedules, task_status_store=task_statuses)) as server:
            sys.stderr.write(f"[ovue] Listening on http://{config.host}:{config.port}\n")
            sys.stderr.flush()
            server.serve_forever()

"""HTTP surface: authenticate, parse, hand off, answer. No business logic here."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import sys
import threading
from urllib.parse import parse_qs, unquote, urlsplit

from . import antigravity_remote, registration, runtime
from .harnesses.antigravity import conversations
from .auth import is_authorized
from .config import Config
from .dispatch import deliver
from .messaging.payload import parse_message
from .registry.identity import (
    Registry,
    find_registered_agent,
    is_valid_id,
    registered_agent,
    resolve_handle,
    target_harness,
)
from .registry.store import load_registry
from .scheduler import ScheduleError, ScheduleStore, dispatch_schedule, run_worker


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
    return min(wait, antigravity_remote.MAX_WAIT_SECONDS)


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
        if not all(antigravity_remote.is_valid_message_id(mid) for mid in ids):
            raise ValueError("'message_ids' must contain only valid UUIDs")
        return ids
    if has_one:
        mid = data["message_id"]
        if not antigravity_remote.is_valid_message_id(mid):
            raise ValueError("'message_id' must be a valid UUID")
        return [mid]
    raise ValueError("'message_ids' is required")


def make_handler(config: Config, schedule_store=None):
    schedules = schedule_store or ScheduleStore(config.schedules_path)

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

        def _resolve_inbox_agent(self, raw_recipient: str):
            recipient = raw_recipient.strip()
            if not recipient:
                self._send(400, {"ok": False, "error": "Invalid recipient"})
                return None
            try:
                registry = load_registry(config)
            except ValueError:
                self._send(503, {"ok": False, "error": "Ovue registry is unavailable"})
                return None
            if recipient.startswith("@"):
                try:
                    cid = resolve_handle(recipient, registry.agent_handles, "recipient")
                except ValueError:
                    self._send(404, {"ok": False, "error": "Unknown inbox recipient"})
                    return None
            else:
                if not is_valid_id(recipient):
                    self._send(400, {"ok": False, "error": "Invalid recipient"})
                    return None
                cid = recipient
            try:
                agent = find_registered_agent(registry, cid)
            except ValueError as exc:
                self._send(409, {"ok": False, "error": str(exc)})
                return None
            if agent is None:
                self._send(404, {"ok": False, "error": "Unknown inbox recipient"})
                return None
            try:
                harness = target_harness(agent)
            except ValueError as exc:
                self._send(409, {"ok": False, "error": str(exc)})
                return None
            if harness != "antigravity-remote":
                self._send(409, {"ok": False, "error": "Recipient harness does not use the remote inbox"})
                return None
            if not antigravity_remote.is_valid_conversation_id(cid):
                self._send(409, {"ok": False, "error": "Antigravity remote conversation_id must be a UUID"})
                return None
            return agent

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
            elif path.startswith("/schedules/"):
                self._get_schedule(unquote(path[len("/schedules/"):].strip("/")))
            else:
                self._send(404, {"ok": False, "error": "Not found"})

        def _get_schedules(self):
            if not self._authorized():
                return
            try:
                items = schedules.list()
            except ScheduleError as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return
            self._send(200, {"ok": True, "schedules": items})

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
                from .messaging.routing import parse_route
                route = parse_route(data.get("target"), registry)
                if route is None:
                    raise ValueError("'target' must select at least one recipient")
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
            if not is_valid_id(conversation_id):
                self._send(400, {"ok": False, "error": "Invalid conversation_id"})
                return
            try:
                registry = load_registry(config)
            except ValueError as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return
            try:
                agent = registered_agent(registry, conversation_id)
                harness = target_harness(agent)
            except ValueError as exc:
                self._send(409, {"ok": False, "error": str(exc)})
                return
            if harness == "codex":
                self._send(501, {
                    "ok": False, "conversation_id": conversation_id, "harness": "codex",
                    "status_supported": False, "run_state": None, "latest_reply": None,
                    "error": "Codex conversation status and latest reply are not supported",
                })
                return
            if harness == "antigravity-remote":
                if not antigravity_remote.is_valid_conversation_id(conversation_id):
                    self._send(409, {"ok": False, "error": "Antigravity remote conversation_id must be a UUID"})
                    return
                try:
                    pending = antigravity_remote.pending_count(conversation_id, config.inbox_dir)
                except antigravity_remote.InboxError as exc:
                    self._send(500, {"ok": False, "error": str(exc)})
                    return
                self._send(501, {
                    "ok": False, "conversation_id": conversation_id, "harness": "antigravity-remote",
                    "status_supported": False, "run_state": None, "latest_reply": None,
                    "pending_inbox_count": pending,
                    "error": "Antigravity remote conversation status and latest reply are not supported",
                })
                return
            try:
                found = conversations.status(conversation_id, config)
            except runtime.RuntimeUnavailable as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return
            if found is None:
                self._send(404, {"ok": False, "error": "Conversation not found"})
            else:
                self._send(200, found)

        def _get_inbox(self, raw_recipient: str, query: str):
            if not self._authorized():
                return
            try:
                wait = _parse_wait(query)
            except ValueError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            agent = self._resolve_inbox_agent(raw_recipient)
            if agent is None:
                return
            cid = agent["conversation_id"]
            try:
                messages = antigravity_remote.read_messages(cid, config.inbox_dir, wait_seconds=wait)
            except antigravity_remote.InboxError as exc:
                self._send(500, {"ok": False, "error": str(exc)})
                return
            self._send(200, {
                "ok": True,
                "name": agent.get("name"),
                "conversation_id": cid,
                "harness": "antigravity-remote",
                "count": len(messages),
                "messages": messages,
            })

        def _post_inbox_ack(self, raw_recipient: str):
            if not self._authorized():
                return
            agent = self._resolve_inbox_agent(raw_recipient)
            if agent is None:
                return
            raw_body = self._read_body()
            if raw_body is None:
                return
            try:
                message_ids = _parse_ack_message_ids(raw_body)
            except (UnicodeDecodeError, ValueError) as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            cid = agent["conversation_id"]
            try:
                acked, already_acked, remaining = antigravity_remote.ack_messages(
                    cid, message_ids, config.inbox_dir
                )
            except antigravity_remote.UnknownMessageError as exc:
                self._send(404, {
                    "ok": False,
                    "conversation_id": cid,
                    "unknown_message_ids": exc.unknown_ids,
                    "error": str(exc),
                })
                return
            except ValueError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except antigravity_remote.InboxError as exc:
                self._send(500, {"ok": False, "error": str(exc)})
                return
            self._send(200, {
                "ok": True,
                "name": agent.get("name"),
                "conversation_id": cid,
                "harness": "antigravity-remote",
                "acknowledged": acked,
                "already_acknowledged": already_acked,
                "remaining": remaining,
            })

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
            if trimmed == "/agents/register":
                self._post_agents_register()
                return
            if trimmed == "/schedules":
                self._post_schedule()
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
                registry, registry_error = Registry(), str(exc)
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

            status, body = deliver(message, registry, config)
            self._send(status, body)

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

    def registry_loader():
        return load_registry(config)

    worker = threading.Thread(
        target=run_worker,
        args=(schedules, registry_loader,
              lambda item, registry: dispatch_schedule(item, registry, config),
              threading.Event()),
        name="ovue-scheduler", daemon=True,
    )
    worker.start()
    server = _Server((config.host, config.port), make_handler(config, schedules))
    sys.stderr.write(f"[ovue] Listening on http://{config.host}:{config.port}\n")
    sys.stderr.flush()
    server.serve_forever()

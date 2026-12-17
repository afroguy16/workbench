"""HTTP surface: authenticate, parse, hand off, answer. No business logic here."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
from uuid import UUID

from .auth import is_authorized
from ..config import Config
from ..delivery.dispatch import deliver
from ..delivery.antigravity_queue import AntigravityQueue, QueueError
from ..delivery import status as delivery_status
from ..messaging.payload import parse_message
from ..registry.store import empty_registry, load_registry


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def make_handler(config: Config, queue=None):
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

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/health":
                self._send(200, {"status": "ok", "service": "ovue"})
            elif path.startswith("/status/"):
                self._get_status(path[len("/status/"):].strip("/"))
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

        def do_POST(self):
            if self.path.split("?", 1)[0] not in ("/", "/ovue"):
                self._send(404, {"ok": False, "error": "Not found"})
                return
            if not self._authorized():
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"ok": False, "error": "Invalid Content-Length"})
                return
            if length <= 0 or length > config.max_body_bytes:
                self._send(400, {"ok": False, "error": "Body missing or exceeds 1 MiB limit"})
                return

            registry_error = None
            try:
                registry = load_registry(config)
            except ValueError as exc:
                registry, registry_error = empty_registry(), str(exc)
            try:
                message = parse_message(self.rfile.read(length), self.headers.get("Content-Type", ""), registry)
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

    return Handler


def serve(config: Config) -> None:
    with AntigravityQueue(config) as queue:
        with _Server((config.host, config.port), make_handler(config, queue)) as server:
            sys.stderr.write(f"[ovue] Listening on http://{config.host}:{config.port}\n")
            sys.stderr.flush()
            server.serve_forever()

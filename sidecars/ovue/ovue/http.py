"""HTTP surface: authenticate, parse, hand off, answer. No business logic here."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys

from .harnesses.antigravity import conversations
from .auth import is_authorized
from .config import Config
from .dispatch import deliver
from .messaging.payload import parse_message
from .registry.identity import Registry, is_valid_id, registered_agent, target_harness
from .registry.store import load_registry


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def make_handler(config: Config):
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
            else:
                self._send(404, {"ok": False, "error": "Not found"})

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
            found = conversations.status(conversation_id, config)
            if found is None:
                self._send(404, {"ok": False, "error": "Conversation not found"})
            else:
                self._send(200, found)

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
                registry, registry_error = Registry(), str(exc)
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

            status, body = deliver(message, registry, config)
            self._send(status, body)

    return Handler


def serve(config: Config) -> None:
    server = _Server((config.host, config.port), make_handler(config))
    sys.stderr.write(f"[ovue] Listening on http://{config.host}:{config.port}\n")
    sys.stderr.flush()
    server.serve_forever()

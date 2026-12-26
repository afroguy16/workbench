"""Exercise registration, lookup and delivery over isolated loopback runtimes."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ovue import runtime
from ovue.harnesses.antigravity import agentapi, conversations
from ovue.config import Config
from ovue.delivery.dispatch import deliver
from ovue.messaging.models import Message
from ovue.registry.store import load_registry
from ovue.messaging.routing import Route
from tests.test_runtime import CID, helper


@contextmanager
def language_server(token, host="127.0.0.1", ipv6=False, port=0, received=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if received is not None and self.headers.get("x-antigravity-csrf-token"):
                received.append(self.path)
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.headers.get("x-antigravity-csrf-token") != token:
                self.send_error(401)
                return
            if data.get("conversationId") != CID:
                self.send_error(404)
                return
            body = json.dumps({"conversation": {"id": CID, "state": {"runState": "IDLE"}}}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    class Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6 if ipv6 else socket.AF_INET

    server = Server((host, port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"{host}:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class RuntimeHttpTests(unittest.TestCase):
    def test_cli_localhost_preserves_ipv6_for_registration_status_and_delivery(self):
        try:
            server = language_server("cli-test", "::1", True)
            address = server.__enter__()
        except OSError as exc:
            self.skipTest("IPv6 loopback unavailable: " + str(exc))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                cli = root / "cli"
                executable = cli / "bin/agentapi"
                executable.parent.mkdir(parents=True)
                pinned = f"[::1]:{address.rsplit(':', 1)[1]}"
                executable.write_text(
                    "#!/usr/bin/env python3\nimport os, pathlib, sys\n"
                    "if sys.argv[1] == 'get-conversation-metadata':\n"
                    " assert sys.argv[2] == '" + CID + "'\n"
                    " assert os.environ['ANTIGRAVITY_LS_ADDRESS'] == " + repr(pinned) + "\n"
                    " assert os.environ['ANTIGRAVITY_CSRF_TOKEN'] == 'cli-test'\n"
                    " print(" + repr(json.dumps({"conversation": {"id": CID,
                        "state": {"runState": "IDLE"}}})) + ")\n"
                    " sys.exit(0)\n"
                    "assert sys.argv[1:3] == ['send-message', '" + CID + "']\n"
                    "assert os.environ['ANTIGRAVITY_LS_ADDRESS'] == " + repr(pinned) + "\n"
                    "assert os.environ['ANTIGRAVITY_CSRF_TOKEN'] == 'cli-test'\n"
                    "pathlib.Path(" + repr(str(root / "delivered")) + ").write_text('ok')\n"
                )
                executable.chmod(0o700)
                roster = root / "roster.json"
                roster.write_text(json.dumps({"agents": [
                    {"name": "Example", "conversation_id": CID, "harness": "antigravity"}]}))
                config = Config("127.0.0.1", 0, "test", str(roster), str(root / "roles"), str(root),
                                str(root / "hub-brain"), "", "", runtime_dir=str(root / "records"),
                                cli_home=str(cli))
                advertised = "localhost:" + address.rsplit(":", 1)[1]
                env = {"ANTIGRAVITY_CONVERSATION_ID": CID, "ANTIGRAVITY_AGENTAPI_EXE": str(executable),
                       "ANTIGRAVITY_LS_ADDRESS": advertised, "ANTIGRAVITY_CSRF_TOKEN": "cli-test"}
                helper.register(env, str(roster), config.runtime_dir, str(cli))
                record = json.loads((Path(config.runtime_dir) / (CID + ".json")).read_text())
                self.assertEqual(record["address"], pinned)
                self.assertEqual(runtime.resolve(CID, config).address, pinned)
                self.assertEqual(conversations.status(CID, config)["run_state"], "IDLE")
                status, result = deliver(Message("hello", Route(conversations=(CID,))),
                                         load_registry(config), config)
                self.assertEqual(status, 200)
                self.assertTrue(result["results"][0]["ok"])
                self.assertEqual((root / "delivered").read_text(), "ok")
        finally:
            server.__exit__(None, None, None)

    def test_hub_preserves_configured_loopback_family_for_status_and_delivery(self):
        for host, ipv6, advertised in (("127.0.0.2", False, "127.0.0.2"),
                                       ("::1", True, "localhost")):
            with self.subTest(host=host), tempfile.TemporaryDirectory() as tmp:
                try:
                    server = language_server("hub-test", host, ipv6)
                    address = server.__enter__()
                except OSError as exc:
                    self.skipTest("Loopback address unavailable: " + str(exc))
                try:
                    root = Path(tmp)
                    roster = root / "roster.json"
                    roster.write_text(json.dumps({"agents": [
                        {"name": "Example", "conversation_id": CID, "harness": "antigravity"}]}))
                    port = address.rsplit(":", 1)[1]
                    config = Config("127.0.0.1", 0, "test", str(roster), str(root / "roles"), str(root),
                                    str(root / "brain"), f"{advertised}:{port}", "hub-test",
                                    runtime_dir=str(root / "records"))
                    self.assertEqual(conversations.status(CID, config)["run_state"], "IDLE")
                    with patch("ovue.harnesses.antigravity.agentapi.send_message", return_value=agentapi.Delivery(True)) as send:
                        code, result = deliver(Message("hello", Route(conversations=(CID,))),
                                               load_registry(config), config)
                    self.assertEqual(code, 200)
                    pinned = f"[::1]:{port}" if ipv6 else f"{host}:{port}"
                    self.assertEqual(send.call_args.kwargs["connection"].address, pinned)
                finally:
                    server.__exit__(None, None, None)

    def test_restart_requires_reregistration_and_uses_new_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cli = root / "cli"
            executable = cli / "bin/agentapi"
            executable.parent.mkdir(parents=True)
            executable.write_text(
                "#!/usr/bin/env python3\n"
                "import os, pathlib, sys\n"
                "assert sys.argv[1:3] == ['send-message', '" + CID + "']\n"
                "assert os.environ['ANTIGRAVITY_CSRF_TOKEN'] == 'second-test'\n"
                "pathlib.Path(" + repr(str(root / "delivered")) + ").write_text('ok')\n"
            )
            executable.chmod(0o700)
            roster = root / "roster.json"
            roster.write_text(json.dumps({"agents": [
                {"name": "Example", "conversation_id": CID, "harness": "antigravity"}]}))
            config = Config("127.0.0.1", 0, "test", str(roster), str(root / "roles"), str(root),
                            str(root / "hub-brain"), "", "", runtime_dir=str(root / "records"),
                            cli_home=str(cli))
            env = {"ANTIGRAVITY_CONVERSATION_ID": CID,
                   "ANTIGRAVITY_AGENTAPI_EXE": str(executable)}
            active_tokens = set()

            def metadata_lookup(conversation_id, connection, timeout=5):
                if connection.token not in active_tokens:
                    return agentapi.MetadataLookup(ok=False, error="unavailable")
                return agentapi.MetadataLookup(
                    ok=True, metadata={"conversation": {"id": conversation_id,
                                                        "state": {"runState": "IDLE"}}})

            with patch("ovue.harnesses.antigravity.agentapi.get_conversation_metadata", side_effect=metadata_lookup):
                with language_server("first-test") as address:
                    active_tokens.add("first-test")
                    env.update(ANTIGRAVITY_LS_ADDRESS=address, ANTIGRAVITY_CSRF_TOKEN="first-test")
                    helper.register(env, str(roster), config.runtime_dir, str(cli))
                    self.assertEqual(conversations.status(CID, config)["run_state"], "IDLE")
                active_tokens.discard("first-test")
                with language_server("second-test") as address:
                    active_tokens.add("second-test")
                    with self.assertRaises(runtime.RuntimeUnavailable):
                        conversations.status(CID, config)
                    env.update(ANTIGRAVITY_LS_ADDRESS=address, ANTIGRAVITY_CSRF_TOKEN="second-test")
                    helper.register(env, str(roster), config.runtime_dir, str(cli))
                    status, result = deliver(Message("hello", Route(conversations=(CID,))),
                                             load_registry(config), config)
                    self.assertEqual(status, 200)
                    self.assertTrue(result["results"][0]["ok"])
                    self.assertEqual((root / "delivered").read_text(), "ok")
                    self.assertEqual(conversations.status(CID, config)["run_state"], "IDLE")
                    (root / "delivered").unlink()
                    runtime.write_record(config.runtime_dir, CID, address, "rejected-test")
                    with self.assertRaises(runtime.RuntimeUnavailable):
                        conversations.status(CID, config)
                    status, result = deliver(Message("hello", Route(conversations=(CID,))),
                                             load_registry(config), config)
                    self.assertEqual(status, 502)
                    self.assertFalse(result["results"][0]["ok"])
                    self.assertFalse((root / "delivered").exists())


if __name__ == "__main__":
    unittest.main()

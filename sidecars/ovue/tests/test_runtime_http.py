"""Exercise registration, lookup and delivery over isolated loopback runtimes."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

from ovue import conversations, runtime
from ovue.config import Config
from ovue.dispatch import deliver
from ovue.payload import Message
from ovue.registry import load_registry
from ovue.routing import Route
from test_runtime import CID, helper


@contextmanager
def language_server(token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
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

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class RuntimeHttpTests(unittest.TestCase):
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
            with language_server("first-test") as address:
                env.update(ANTIGRAVITY_LS_ADDRESS=address, ANTIGRAVITY_CSRF_TOKEN="first-test")
                helper.register(env, str(roster), config.runtime_dir, str(cli))
                self.assertEqual(conversations.status(CID, config)["run_state"], "IDLE")
            with language_server("second-test") as address:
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

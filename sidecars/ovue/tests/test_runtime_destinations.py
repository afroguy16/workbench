"""Verify that credentials stay on the selected loopback runtime."""

import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from ovue import agentapi, conversations, runtime
from ovue.config import Config
from ovue.dispatch import deliver
from ovue.payload import Message
from ovue.registry import load_registry
from ovue.routing import Route
from test_runtime import CID, helper
from test_runtime_http import language_server


def resolved_ipv4(address, port):
    return (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port))


class RuntimeDestinationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.roster = self.root / "roster.json"
        self.roster.write_text(json.dumps({"agents": [
            {"name": "Example", "conversation_id": CID, "harness": "antigravity"}]}))
        self.config = Config("127.0.0.1", 0, "test", str(self.roster), str(self.root / "roles"),
                             str(self.root), str(self.root / "brain"), "localhost:2345", "synthetic",
                             runtime_dir=str(self.root / "records"), cli_home=str(self.root / "cli"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_non_loopback_resolution_denies_cli_and_hub_before_credentials(self):
        for cli in (False, True):
            with self.subTest(cli=cli):
                if cli:
                    runtime.write_record(self.config.runtime_dir, CID, "localhost:2345", "synthetic")
                with patch("ovue.runtime.socket.getaddrinfo", return_value=[
                        resolved_ipv4("203.0.113.8", 2345)]), \
                     patch("urllib.request.OpenerDirector.open") as request, \
                     patch("ovue.agentapi.subprocess.run") as send:
                    with self.assertRaises(runtime.RuntimeUnavailable):
                        conversations.status(CID, self.config)
                    code, result = deliver(Message("hello", Route(conversations=(CID,))),
                                           load_registry(self.config), self.config)
                    self.assertEqual(code, 502)
                    self.assertFalse(result["results"][0]["ok"])
                    request.assert_not_called()
                    send.assert_not_called()

    def test_mixed_loopback_and_non_loopback_answers_fail_closed(self):
        with patch("ovue.runtime.socket.getaddrinfo", return_value=[
                resolved_ipv4("127.0.0.1", 2345), resolved_ipv4("203.0.113.8", 2345)]):
            with self.assertRaises(runtime.RuntimeUnavailable):
                runtime.resolve(CID, self.config)

    def test_scoped_ipv6_and_malformed_addresses_are_rejected(self):
        for address in ("[::1%lo]:2345", "localhost:2345/path", "example.com:2345"):
            for validate in (runtime.local_address, runtime.hub_address):
                with self.subTest(address=address, validate=validate.__name__):
                    with self.assertRaises(runtime.RuntimeUnavailable):
                        validate(address)

    def test_registration_rejects_non_loopback_before_lookup_or_record(self):
        env = {"ANTIGRAVITY_CONVERSATION_ID": CID,
               "ANTIGRAVITY_AGENTAPI_EXE": str(self.root / "cli/bin/agentapi"),
               "ANTIGRAVITY_LS_ADDRESS": "localhost:2345",
               "ANTIGRAVITY_CSRF_TOKEN": "synthetic"}
        with patch("ovue.runtime.socket.getaddrinfo", return_value=[
                resolved_ipv4("203.0.113.8", 2345)]), \
             patch("urllib.request.OpenerDirector.open") as request:
            with self.assertRaises(runtime.RuntimeUnavailable):
                helper.register(env, str(self.roster), self.config.runtime_dir, self.config.cli_home)
            request.assert_not_called()
        self.assertFalse(Path(self.config.runtime_dir).exists())
        self.assertNotIn("antigravity_runtime", json.loads(self.roster.read_text())["agents"][0])

    def test_lookup_and_send_share_one_numeric_address_after_resolution(self):
        original = socket.getaddrinfo
        for cli in (False, True):
            with self.subTest(cli=cli), language_server("synthetic") as address:
                port = int(address.rsplit(":", 1)[1])
                advertised = f"localhost:{port}"
                config = Config("127.0.0.1", 0, "test", str(self.roster), str(self.root / "roles"),
                                str(self.root), str(self.root / "brain"), advertised, "synthetic",
                                runtime_dir=str(self.root / ("cli-records" if cli else "hub-records")),
                                cli_home=str(self.root / "cli"))
                if cli:
                    runtime.write_record(config.runtime_dir, CID, advertised, "synthetic")
                hostname_lookups = []

                def changing_resolver(host, service, *args, **kwargs):
                    if host == "localhost":
                        hostname_lookups.append(host)
                        ip = "127.0.0.1" if len(hostname_lookups) == 1 else "203.0.113.8"
                        return [resolved_ipv4(ip, int(service))]
                    return original(host, service, *args, **kwargs)

                with patch("ovue.runtime.socket.getaddrinfo", side_effect=changing_resolver), \
                     patch("ovue.agentapi.send_message", return_value=agentapi.Delivery(True)) as send:
                    code, _ = deliver(Message("hello", Route(conversations=(CID,))),
                                      load_registry(config), config)
                self.assertEqual(code, 200)
                self.assertEqual(hostname_lookups, ["localhost"])
                self.assertEqual(send.call_args.kwargs["connection"].address, address)

    def test_cli_child_does_not_inherit_proxy_settings(self):
        connection = runtime.Connection("127.0.0.1:2345", "synthetic", "/brain", cli=True)
        with patch.dict("os.environ", {"HTTP_PROXY": "http://proxy.invalid",
                                      "https_proxy": "http://proxy.invalid",
                                      "ALL_PROXY": "http://proxy.invalid"}), \
             patch("ovue.agentapi.subprocess.run") as run:
            run.return_value.returncode = 0
            self.assertTrue(agentapi.send_message(CID, "hello", connection=connection).ok)
        env = run.call_args.kwargs["env"]
        self.assertFalse(any(key.lower() in ("http_proxy", "https_proxy", "all_proxy") for key in env))


if __name__ == "__main__":
    unittest.main()

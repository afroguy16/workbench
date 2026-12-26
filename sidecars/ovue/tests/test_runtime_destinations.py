"""Verify that credentials stay on the selected loopback runtime."""

import json
from contextlib import ExitStack
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from ovue import runtime
from ovue.harnesses.antigravity import agentapi, conversations
from ovue.config import Config
from ovue.delivery.dispatch import deliver
from ovue.messaging.models import Message
from ovue.registry.store import load_registry
from ovue.messaging.routing import Route
from tests.test_runtime import CID, helper
from tests.test_runtime_http import language_server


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
                     patch("ovue.harnesses.antigravity.agentapi.subprocess.run") as send:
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

                metadata = json.dumps({"conversation": {"id": CID, "state": {"runState": "IDLE"}}})
                with patch("ovue.runtime.socket.getaddrinfo", side_effect=changing_resolver), \
                     patch("ovue.harnesses.antigravity.agentapi.subprocess.run", return_value=MagicMock(
                         returncode=0, stdout=metadata)), \
                     patch("ovue.harnesses.antigravity.agentapi.send_message", return_value=agentapi.Delivery(True)) as send:
                    code, _ = deliver(Message("hello", Route(conversations=(CID,))),
                                      load_registry(config), config)
                self.assertEqual(code, 200)
                self.assertEqual(hostname_lookups, ["localhost"])
                self.assertEqual(send.call_args.kwargs["connection"].address, address)

    def test_competing_loopback_listeners_receive_no_credentials(self):
        ipv4_requests, ipv6_requests = [], []
        with ExitStack() as servers:
            address = servers.enter_context(language_server("synthetic", received=ipv4_requests))
            port = int(address.rsplit(":", 1)[1])
            try:
                servers.enter_context(language_server(
                    "synthetic", host="::1", ipv6=True, port=port, received=ipv6_requests))
            except OSError as exc:
                self.skipTest("IPv6 loopback unavailable: " + str(exc))

            original = socket.getaddrinfo
            ipv4 = resolved_ipv4("127.0.0.1", port)
            ipv6 = (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", port, 0, 0))

            for answers in ([ipv4, ipv6], [ipv6, ipv4]):
                for cli in (False, True):
                    with self.subTest(first=answers[0][0], cli=cli):
                        config = Config("127.0.0.1", 0, "test", str(self.roster), str(self.root / "roles"),
                                        str(self.root), str(self.root / "brain"), f"localhost:{port}",
                                        "synthetic", runtime_dir=str(self.root / "records"),
                                        cli_home=str(self.root / "cli"))

                        def resolver(host, service, *args, **kwargs):
                            if host == "localhost":
                                return answers
                            return original(host, service, *args, **kwargs)

                        env = {"ANTIGRAVITY_CONVERSATION_ID": CID,
                               "ANTIGRAVITY_AGENTAPI_EXE": str(self.root / "cli/bin/agentapi"),
                               "ANTIGRAVITY_LS_ADDRESS": f"localhost:{port}",
                               "ANTIGRAVITY_CSRF_TOKEN": "synthetic"}
                        with patch("ovue.runtime.socket.getaddrinfo", side_effect=resolver), \
                             patch("ovue.harnesses.antigravity.agentapi.subprocess.run") as send:
                            if cli:
                                with self.assertRaisesRegex(runtime.RuntimeUnavailable, "(?i)ambiguous"):
                                    helper.register(env, str(self.roster), config.runtime_dir, config.cli_home)
                                self.assertFalse((Path(config.runtime_dir) / (CID + ".json")).exists())
                                runtime.write_record(config.runtime_dir, CID, f"localhost:{port}", "synthetic")
                            with self.assertRaisesRegex(runtime.RuntimeUnavailable, "(?i)ambiguous"):
                                conversations.status(CID, config)
                            code, result = deliver(Message("hello", Route(conversations=(CID,))),
                                                   load_registry(config), config)
                            self.assertEqual(code, 502)
                            self.assertFalse(result["results"][0]["ok"])
                            send.assert_not_called()
                        self.assertEqual(ipv4_requests, [])
                        self.assertEqual(ipv6_requests, [])
                        if cli:
                            (Path(config.runtime_dir) / (CID + ".json")).unlink()

    def test_localhost_with_one_reachable_family_still_works(self):
        original = socket.getaddrinfo
        for ipv6 in (False, True):
            with self.subTest(ipv6=ipv6), ExitStack() as servers:
                received = []
                host = "::1" if ipv6 else "127.0.0.1"
                try:
                    address = servers.enter_context(language_server("synthetic", host, ipv6, received=received))
                    port = int(address.rsplit(":", 1)[1])
                    # Reserve the other address without listening so its
                    # connection is refused and no other process can claim it.
                    family = socket.AF_INET if ipv6 else socket.AF_INET6
                    unused = servers.enter_context(socket.socket(family, socket.SOCK_STREAM))
                    unused.bind(("127.0.0.1" if ipv6 else "::1", port))
                except OSError as exc:
                    self.skipTest("Dual loopback unavailable: " + str(exc))
                ipv4 = resolved_ipv4("127.0.0.1", port)
                ipv6_answer = (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", port, 0, 0))
                answers = [ipv4, ipv6_answer] if ipv6 else [ipv6_answer, ipv4]
                pinned = f"[::1]:{port}" if ipv6 else f"127.0.0.1:{port}"

                def resolver(name, service, *args, **kwargs):
                    if name == "localhost":
                        return answers
                    return original(name, service, *args, **kwargs)

                for cli in (False, True):
                    config = Config("127.0.0.1", 0, "test", str(self.roster), str(self.root / "roles"),
                                    str(self.root), str(self.root / "brain"), f"localhost:{port}",
                                    "synthetic", runtime_dir=str(self.root / "records"),
                                    cli_home=str(self.root / "cli"))
                    if cli:
                        runtime.write_record(config.runtime_dir, CID, f"localhost:{port}", "synthetic")
                    metadata = json.dumps({"conversation": {"id": CID, "state": {"runState": "IDLE"}}})
                    with patch("ovue.runtime.socket.getaddrinfo", side_effect=resolver), \
                         patch("ovue.harnesses.antigravity.agentapi.subprocess.run", return_value=MagicMock(
                             returncode=0, stdout=metadata)), \
                         patch("ovue.harnesses.antigravity.agentapi.send_message", return_value=agentapi.Delivery(True)) as send:
                        self.assertEqual(conversations.status(CID, config)["run_state"], "IDLE")
                        code, _ = deliver(Message("hello", Route(conversations=(CID,))),
                                          load_registry(config), config)
                    self.assertEqual(code, 200)
                    self.assertEqual(send.call_args.kwargs["connection"].address, pinned)
                    if cli:
                        (Path(config.runtime_dir) / (CID + ".json")).unlink()
                self.assertEqual(len(received), 2)

    def test_cli_child_does_not_inherit_proxy_settings(self):
        connection = runtime.Connection("127.0.0.1:2345", "synthetic", "/brain", cli=True)
        with patch.dict("os.environ", {"HTTP_PROXY": "http://proxy.invalid",
                                      "https_proxy": "http://proxy.invalid",
                                      "ALL_PROXY": "http://proxy.invalid"}), \
             patch("ovue.harnesses.antigravity.agentapi.subprocess.run") as run:
            run.return_value.returncode = 0
            self.assertTrue(agentapi.send_message(CID, "hello", connection=connection).ok)
        env = run.call_args.kwargs["env"]
        self.assertFalse(any(key.lower() in ("http_proxy", "https_proxy", "all_proxy") for key in env))


if __name__ == "__main__":
    unittest.main()

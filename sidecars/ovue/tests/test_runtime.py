"""Per-session runtime registration and fail-closed routing."""
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from ovue import runtime
from ovue.harnesses.antigravity import agentapi, conversations
from ovue.config import Config
from ovue.delivery.dispatch import deliver
from ovue.messaging.models import Message
from ovue.registry.store import load_registry
from ovue.messaging.routing import Route

CID = "12345678-1234-7123-8123-123456789abc"
OTHER = "abcdefab-1234-7123-8123-123456789abc"
spec = importlib.util.spec_from_file_location(
    "register_cli_runtime", Path(__file__).resolve().parents[1] / "register_cli_runtime.py")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = str(self.root / "private")
        self.roster = self.root / "roster.json"
        self.roster.write_text(json.dumps({"agents": [
            {"name": "Example", "conversation_id": CID, "harness": "antigravity"}]}))
        self.config = Config("127.0.0.1", 0, "test", str(self.roster),
                             str(self.root / "roles"), str(self.root), str(self.root / "hub-brain"),
                             "127.0.0.1:1234", "hub-test", runtime_dir=self.directory,
                             cli_home=str(self.root / "cli"))
        self.env = {
            "ANTIGRAVITY_CONVERSATION_ID": CID,
            "ANTIGRAVITY_ROOT_CONVERSATION_ID": CID,
            "ANTIGRAVITY_AGENTAPI_EXE": str(self.root / "cli/bin/agentapi"),
            "ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:2345",
            "ANTIGRAVITY_CSRF_TOKEN": "synthetic-first",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def register(self):
        with patch.object(helper, "conversation_meta", return_value={"conversation": {"id": CID}}):
            helper.register(self.env, str(self.roster), self.directory, self.config.cli_home)

    def test_registration_recognizes_agy_wrapper_from_app_data_dir(self):
        env = {**self.env, "ANTIGRAVITY_AGENTAPI_EXE": "/usr/local/bin/agy",
               "ANTIGRAVITY_APP_DATA_DIR": self.config.cli_home, "ANTIGRAVITY_GEMINI_DIR": ""}
        with patch.object(helper, "conversation_meta", return_value={"conversation": {"id": CID}}) as lookup:
            helper.register(env, str(self.roster), self.directory, self.config.cli_home)
        self.assertEqual(lookup.call_args.args[1].executable,
                         str(Path(self.config.cli_home) / "bin" / "agentapi"))
        record = json.loads((Path(self.directory) / (CID + ".json")).read_text())
        self.assertEqual(record["conversation_id"], CID)

    def test_unrelated_wrapper_or_app_data_is_rejected_before_credentials(self):
        cases = (
            {"ANTIGRAVITY_AGENTAPI_EXE": "/usr/local/bin/agy",
             "ANTIGRAVITY_APP_DATA_DIR": str(self.root / "other"), "ANTIGRAVITY_GEMINI_DIR": ""},
            {"ANTIGRAVITY_AGENTAPI_EXE": str(self.root / "other/bin/agy"),
             "ANTIGRAVITY_APP_DATA_DIR": self.config.cli_home, "ANTIGRAVITY_GEMINI_DIR": ""},
        )
        for changes in cases:
            with self.subTest(changes=changes), patch.object(helper, "conversation_meta") as lookup:
                with self.assertRaises(runtime.RuntimeUnavailable):
                    helper.register({**self.env, **changes}, str(self.roster), self.directory,
                                    self.config.cli_home)
                lookup.assert_not_called()
        self.assertFalse(Path(self.directory).exists())

    def test_registration_is_private_and_resolves_current_connection(self):
        self.register()
        path = Path(self.directory) / (CID + ".json")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        conn = runtime.resolve(CID, self.config)
        self.assertTrue(conn.cli)
        self.assertEqual(conn.address, "127.0.0.1:2345")
        self.assertNotIn("synthetic-first", repr(conn))
        self.assertEqual(conn.brain_dir, str(self.root / "cli/brain"))
        self.env.update(ANTIGRAVITY_LS_ADDRESS="127.0.0.1:3456",
                        ANTIGRAVITY_CSRF_TOKEN="synthetic-second")
        self.register()
        conn = runtime.resolve(CID, self.config)
        self.assertEqual((conn.address, conn.token), ("127.0.0.1:3456", "synthetic-second"))
        self.assertFalse(runtime.resolve(OTHER, self.config).cli)

    def test_rejects_wrong_session_harness_and_unverified_connection(self):
        for changes in ({"ANTIGRAVITY_ROOT_CONVERSATION_ID": OTHER},
                        {"ANTIGRAVITY_AGENTAPI_EXE": "/different/bin/agentapi"},
                        {"ANTIGRAVITY_LS_ADDRESS": "example.com:123"},
                        {"ANTIGRAVITY_CSRF_TOKEN": ""}):
            with self.subTest(changes=changes), self.assertRaises(runtime.RuntimeUnavailable):
                helper.register({**self.env, **changes}, str(self.roster), self.directory, self.config.cli_home)
        with patch.object(helper, "conversation_meta", side_effect=runtime.RuntimeUnavailable("lookup failed")):
            with self.assertRaises(runtime.RuntimeUnavailable):
                helper.register(self.env, str(self.roster), self.directory, self.config.cli_home)
        self.assertFalse(Path(self.directory).exists())
        self.roster.write_text(json.dumps({"agents": [
            {"conversation_id": CID, "harness": "antigravity-remote"}]}))
        with self.assertRaises(runtime.RuntimeUnavailable):
            helper.register(self.env, str(self.roster), self.directory, self.config.cli_home)

    def test_unsafe_record_and_directory_do_not_fall_back_to_hub(self):
        self.register()
        path = Path(self.directory) / (CID + ".json")
        path.chmod(0o644)
        with self.assertRaises(runtime.RuntimeUnavailable):
            runtime.resolve(CID, self.config)
        path.unlink()
        path.symlink_to(self.roster)
        with self.assertRaises(runtime.RuntimeUnavailable):
            runtime.resolve(CID, self.config)
        path.unlink()
        Path(self.directory).chmod(0o755)
        with self.assertRaises(runtime.RuntimeUnavailable):
            runtime.write_record(self.directory, CID, "127.0.0.1:2345", "synthetic")

    def test_missing_cli_record_never_selects_hub(self):
        self.register()
        path = Path(self.directory) / (CID + ".json")
        path.unlink()
        self.assertEqual(json.loads(self.roster.read_text())["agents"][0]["antigravity_runtime"], "cli")
        with patch("ovue.runtime.conversation_meta") as lookup, patch("ovue.harnesses.antigravity.agentapi.send_message") as send:
            with self.assertRaisesRegex(runtime.RuntimeUnavailable, "registration is missing"):
                conversations.status(CID, self.config)
            code, result = deliver(Message("hello", Route(conversations=(CID,))),
                                   load_registry(self.config), self.config)
            self.assertEqual(code, 502)
            self.assertFalse(result["results"][0]["ok"])
            lookup.assert_not_called()
            send.assert_not_called()

    def test_remote_inbox_identity_is_never_changed_by_registration(self):
        roster = {"agents": [{"name": "Example", "conversation_id": CID, "harness": "antigravity-remote"}]}
        self.roster.write_text(json.dumps(roster))
        with patch.object(helper, "conversation_meta", return_value={"conversation": {"id": CID}}):
            with self.assertRaises(runtime.RuntimeUnavailable):
                helper.register(self.env, str(self.roster), self.directory, self.config.cli_home)
        self.assertEqual(json.loads(self.roster.read_text()), roster)

    def test_custom_roster_and_identity_lock_are_preserved(self):
        agents_dir = self.root / "agents"
        agents_dir.mkdir()
        with patch.object(helper, "conversation_meta", return_value={"conversation": {"id": CID}}):
            helper.register(self.env, str(self.roster), self.directory, self.config.cli_home, agents_dir)
        self.assertTrue((agents_dir / ".register_me.lock").exists())
        self.assertFalse((self.root / ".register_me.lock").exists())
        self.assertEqual(json.loads(self.roster.read_text())["agents"][0]["antigravity_runtime"], "cli")

    def test_local_addresses_only(self):
        for address in ("http://localhost:123", "evil.example:123", "localhost:0",
                        "localhost:123/path", "user@localhost:123", "127.0.0.1:123?x=1"):
            with self.subTest(address=address), self.assertRaises(runtime.RuntimeUnavailable):
                runtime.local_address(address)
        self.assertEqual(runtime.local_address("[::1]:2345"), "[::1]:2345")

    def test_status_and_delivery_use_same_cli_runtime(self):
        self.register()
        meta = {"conversation": {"id": CID, "state": {"runState": "IDLE"}}}
        with patch("ovue.runtime.conversation_meta", return_value=meta) as lookup:
            status = conversations.status(CID, self.config)
            with patch("ovue.harnesses.antigravity.agentapi.subprocess.run", return_value=MagicMock(returncode=0)) as run:
                registry = load_registry(self.config)
                code, result = deliver(Message("hello", Route(conversations=(CID,))), registry, self.config)
            self.assertEqual(status["run_state"], "IDLE")
            self.assertEqual(code, 200)
            self.assertTrue(result["results"][0]["ok"])
            self.assertTrue(all(call.args[1].cli for call in lookup.call_args_list))
            args, kwargs = run.call_args
            self.assertEqual(args[0][0], str(self.root / "cli/bin/agentapi"))
            self.assertEqual(kwargs["env"]["ANTIGRAVITY_CSRF_TOKEN"], "synthetic-first")
            self.assertNotIn("synthetic-first", args[0])

    def test_stale_lookup_blocks_status_and_delivery(self):
        self.register()
        with patch("ovue.runtime.conversation_meta", side_effect=runtime.RuntimeUnavailable("stale connection")), \
             patch("ovue.harnesses.antigravity.agentapi.subprocess.run") as run:
            with self.assertRaises(runtime.RuntimeUnavailable):
                conversations.status(CID, self.config)
            code, result = deliver(Message("hello", Route(conversations=(CID,))),
                                   load_registry(self.config), self.config)
            self.assertEqual(code, 502)
            self.assertIn("stale", result["results"][0]["error"])
            run.assert_not_called()

    def test_status_uses_one_connection_for_metadata_and_transcript(self):
        first = runtime.Connection("127.0.0.1:2345", "first", str(self.root / "first"), cli=True)
        second = runtime.Connection("127.0.0.1:3456", "second", str(self.root / "second"), cli=True)
        for connection, content in ((first, "first reply"), (second, "second reply")):
            path = Path(connection.brain_dir) / CID / ".system_generated/logs/transcript.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"type": "PLANNER_RESPONSE", "content": content}) + "\n")
        with patch("ovue.runtime.resolve", side_effect=[first, second]) as resolve, \
             patch("ovue.runtime.conversation_meta", return_value={"conversation": {"id": CID}}) as lookup:
            status = conversations.status(CID, self.config)
        self.assertEqual(status["latest_reply"], "first reply")
        resolve.assert_called_once()
        lookup.assert_called_once_with(CID, first)

    def test_delivery_uses_one_connection_for_lookup_and_send(self):
        first = runtime.Connection("127.0.0.1:2345", "first", "/first", cli=True)
        second = runtime.Connection("127.0.0.1:3456", "second", "/second", cli=True)
        with patch("ovue.runtime.resolve", side_effect=[first, second]) as resolve, \
             patch("ovue.runtime.conversation_meta", return_value={"conversation": {"id": CID}}) as lookup, \
             patch("ovue.harnesses.antigravity.agentapi.send_message", return_value=agentapi.Delivery(True)) as send:
            code, result = deliver(Message("hello", Route(conversations=(CID,))),
                                   load_registry(self.config), self.config)
        self.assertEqual(code, 200)
        resolve.assert_called_once()
        lookup.assert_called_once_with(CID, first)
        self.assertIs(send.call_args.kwargs["connection"], first)

    def test_agentapi_errors_do_not_return_credentials(self):
        conn = runtime.Connection("127.0.0.1:2345", "synthetic-private", "/brain", "/bin/agentapi", True)
        with patch("ovue.harnesses.antigravity.agentapi.subprocess.run", return_value=MagicMock(
                returncode=1, stderr="synthetic-private", stdout="")):
            result = agentapi.send_message(CID, "hello", connection=conn)
        self.assertFalse(result.ok)
        self.assertNotIn("synthetic-private", result.error)

    def test_cli_metadata_uses_agentapi_and_pinned_connection_without_proxy(self):
        conn = runtime.Connection("127.0.0.1:2345", "synthetic-private", "/brain",
                                  "/synthetic/cli/bin/agentapi", True)
        metadata = {"conversation": {"id": CID, "state": {"runState": "IDLE"}}}
        with patch.dict("os.environ", {"HTTP_PROXY": "http://proxy.invalid",
                                      "https_proxy": "http://proxy.invalid"}), \
             patch("ovue.harnesses.antigravity.agentapi.subprocess.run", return_value=MagicMock(
                 returncode=0, stdout=json.dumps(metadata))) as run, \
             patch("ovue.runtime.urllib.request.OpenerDirector.open") as hub_request:
            result = runtime.conversation_meta(CID, conn)
        self.assertEqual(result, metadata)
        self.assertEqual(run.call_args.args[0],
                         [conn.executable, "get-conversation-metadata", CID])
        self.assertEqual(run.call_args.kwargs["env"]["ANTIGRAVITY_LS_ADDRESS"], conn.address)
        self.assertEqual(run.call_args.kwargs["env"]["ANTIGRAVITY_CSRF_TOKEN"], "synthetic-private")
        self.assertFalse(any(key.lower() in ("http_proxy", "https_proxy", "all_proxy")
                             for key in run.call_args.kwargs["env"]))
        hub_request.assert_not_called()

    def test_cli_metadata_failures_are_safe_and_reject_other_conversations(self):
        conn = runtime.Connection("127.0.0.1:2345", "synthetic-private", "/brain",
                                  "/synthetic/cli/bin/agentapi", True)
        failures = (
            MagicMock(returncode=1, stdout="", stderr="synthetic-private"),
            MagicMock(returncode=0, stdout="not-json", stderr=""),
            MagicMock(returncode=0, stdout=json.dumps({"conversation": {"id": OTHER}}), stderr=""),
        )
        for result in failures:
            with self.subTest(returncode=result.returncode, stdout=result.stdout), \
                 patch("ovue.harnesses.antigravity.agentapi.subprocess.run", return_value=result):
                with self.assertRaises(runtime.RuntimeUnavailable) as error:
                    runtime.conversation_meta(CID, conn)
                self.assertNotIn("synthetic-private", str(error.exception))

    def test_hub_still_uses_configured_connection(self):
        conn = runtime.resolve(CID, self.config)
        self.assertFalse(conn.cli)
        self.assertEqual(conn.address, self.config.ls_address)


if __name__ == "__main__":
    unittest.main()

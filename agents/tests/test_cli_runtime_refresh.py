"""Identity recovery refreshes only the caller's CLI registration."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from agents import register_me


class CliRuntimeRefreshTests(unittest.TestCase):
    def test_hub_and_other_harnesses_do_not_run_helper(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(register_me.subprocess, "run") as run:
            self.assertIsNone(register_me.refresh_cli_runtime("antigravity", "123", Path("/agents"), Path("/custom/roster.json")))
            self.assertIsNone(register_me.refresh_cli_runtime("codex", "123", Path("/agents"), Path("/custom/roster.json")))
            run.assert_not_called()

    def test_cli_runs_installed_helper_without_publishing_output(self):
        home = "/synthetic/cli"
        env = {"OVUE_CLI_HOME": home, "ANTIGRAVITY_AGENTAPI_EXE": home + "/bin/agentapi",
               "OVUE_CLI_REGISTER_SCRIPT": "/synthetic/helper", "ANTIGRAVITY_CONVERSATION_ID": "123"}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(register_me.os.path, "isfile", return_value=True), \
             patch.object(register_me.subprocess, "run", return_value=MagicMock(returncode=0)) as run:
            self.assertEqual(register_me.refresh_cli_runtime("antigravity", "123", Path("/agents"), Path("/custom/roster.json")), "registered")
            self.assertEqual(run.call_args.args[0], [register_me.sys.executable, "/synthetic/helper", "--agents-dir", "/agents",
                                                  "--roster-path", "/custom/roster.json", "--conversation-id", "123"])
            self.assertTrue(run.call_args.kwargs["capture_output"])

    def test_agy_wrapper_uses_matching_app_data_dir_when_gemini_dir_is_empty(self):
        env = {"OVUE_CLI_HOME": "/synthetic/cli",
               "ANTIGRAVITY_AGENTAPI_EXE": "/usr/local/bin/agy",
               "ANTIGRAVITY_APP_DATA_DIR": "/synthetic/cli",
               "ANTIGRAVITY_GEMINI_DIR": "",
               "OVUE_CLI_REGISTER_SCRIPT": "/synthetic/helper",
               "ANTIGRAVITY_CONVERSATION_ID": "current"}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(register_me.os.path, "isfile", return_value=True), \
             patch.object(register_me.subprocess, "run", return_value=MagicMock(returncode=0)) as run:
            self.assertEqual(register_me.refresh_cli_runtime(
                "antigravity", "current", Path("/agents"), Path("/custom/roster.json")), "registered")
            run.assert_called_once()

    def test_unrelated_wrapper_or_app_data_does_not_run_registration(self):
        for changes in (
                {"ANTIGRAVITY_AGENTAPI_EXE": "/usr/local/bin/agy",
                 "ANTIGRAVITY_APP_DATA_DIR": "/other/cli", "ANTIGRAVITY_GEMINI_DIR": ""},
                {"ANTIGRAVITY_AGENTAPI_EXE": "/other/bin/agy",
                 "ANTIGRAVITY_APP_DATA_DIR": "/synthetic/cli", "ANTIGRAVITY_GEMINI_DIR": ""}):
            env = {"OVUE_CLI_HOME": "/synthetic/cli", "ANTIGRAVITY_CONVERSATION_ID": "current", **changes}
            with self.subTest(changes=changes), \
                 patch.dict(os.environ, env, clear=True), \
                 patch.object(register_me.subprocess, "run") as run:
                self.assertIsNone(register_me.refresh_cli_runtime(
                    "antigravity", "current", Path("/agents"), Path("/custom/roster.json")))
                run.assert_not_called()

    def test_recovering_another_identity_does_not_register_the_current_session(self):
        env = {"OVUE_CLI_HOME": "/synthetic/cli",
               "ANTIGRAVITY_AGENTAPI_EXE": "/synthetic/cli/bin/agentapi",
               "ANTIGRAVITY_CONVERSATION_ID": "current"}
        with patch.dict(os.environ, env, clear=True), patch.object(register_me.subprocess, "run") as run:
            self.assertEqual(register_me.refresh_cli_runtime(
                "antigravity", "other", Path("/agents"), Path("/custom/roster.json")), "different_session")
            run.assert_not_called()

    def test_recovery_subprocess_uses_requested_identity_and_custom_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            agents = root / "agents"
            profiles = agents / "profiles"
            profiles.mkdir(parents=True)
            custom = root / "custom"
            custom.mkdir()
            roster = custom / "roster.json"
            ids = ["12345678-1234-7123-8123-123456789abc", "abcdefab-1234-7123-8123-123456789abc"]
            roster.write_text(json.dumps({"agents": [
                {"name": name, "conversation_id": cid, "harness": "antigravity"}
                for name, cid in zip(("First", "Second"), ids)]}))
            for name in ("First", "Second"):
                (profiles / (name.lower() + ".json")).write_text(json.dumps({"name": name}))
            helper = root / "helper.py"
            capture = root / "args.json"
            helper.write_text("import json, pathlib, sys\npathlib.Path(" + repr(str(capture)) +
                              ").write_text(json.dumps(sys.argv[1:]))\n")
            env = dict(os.environ, ANTIGRAVITY_CONVERSATION_ID=ids[0],
                       ANTIGRAVITY_AGENTAPI_EXE="/usr/local/bin/agy",
                       ANTIGRAVITY_APP_DATA_DIR="/synthetic/cli",
                       ANTIGRAVITY_GEMINI_DIR="",
                       OVUE_CLI_HOME="/synthetic/cli", OVUE_CLI_REGISTER_SCRIPT=str(helper))
            script = Path(register_me.__file__)
            def recover(cid):
                result = subprocess.run(
                    [sys.executable, str(script), "--recover", "--harness", "antigravity",
                     "--conversation-id", cid, "--agents-dir", str(agents), "--roster-path", str(roster)],
                    env=env, text=True, capture_output=True, check=True)
                return json.loads(result.stdout)
            self.assertEqual(recover(ids[0])["ovue_cli_runtime"], "registered")
            self.assertEqual(json.loads(capture.read_text()),
                             ["--agents-dir", str(agents), "--roster-path", str(roster),
                              "--conversation-id", ids[0]])
            capture.unlink()
            self.assertEqual(recover(ids[1])["ovue_cli_runtime"], "different_session")
            self.assertFalse(capture.exists())

    def test_failure_is_reported_without_disclosing_helper_output(self):
        env = {"OVUE_CLI_HOME": "/synthetic/cli", "ANTIGRAVITY_GEMINI_DIR": "/synthetic/cli",
               "ANTIGRAVITY_CONVERSATION_ID": "123"}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(register_me.os.path, "isfile", return_value=True), \
             patch.object(register_me.subprocess, "run", return_value=MagicMock(returncode=1, stderr=b"private")):
            self.assertEqual(register_me.refresh_cli_runtime("antigravity", "123", Path("/agents"), Path("/custom/roster.json")), "registration_failed")


if __name__ == "__main__":
    unittest.main()

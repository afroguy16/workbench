"""Identity recovery refreshes only the caller's CLI registration."""
import os
import unittest
from unittest.mock import patch, MagicMock

from agents import register_me


class CliRuntimeRefreshTests(unittest.TestCase):
    def test_hub_and_other_harnesses_do_not_run_helper(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(register_me.subprocess, "run") as run:
            self.assertIsNone(register_me.refresh_cli_runtime("antigravity"))
            self.assertIsNone(register_me.refresh_cli_runtime("codex"))
            run.assert_not_called()

    def test_cli_runs_installed_helper_without_publishing_output(self):
        home = "/synthetic/cli"
        env = {"OVUE_CLI_HOME": home, "ANTIGRAVITY_AGENTAPI_EXE": home + "/bin/agentapi",
               "OVUE_CLI_REGISTER_SCRIPT": "/synthetic/helper"}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(register_me.os.path, "isfile", return_value=True), \
             patch.object(register_me.subprocess, "run", return_value=MagicMock(returncode=0)) as run:
            self.assertEqual(register_me.refresh_cli_runtime("antigravity"), "registered")
            self.assertEqual(run.call_args.args[0], [register_me.sys.executable, "/synthetic/helper"])
            self.assertTrue(run.call_args.kwargs["capture_output"])

    def test_failure_is_reported_without_disclosing_helper_output(self):
        env = {"OVUE_CLI_HOME": "/synthetic/cli", "ANTIGRAVITY_GEMINI_DIR": "/synthetic/cli"}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(register_me.os.path, "isfile", return_value=True), \
             patch.object(register_me.subprocess, "run", return_value=MagicMock(returncode=1, stderr=b"private")):
            self.assertEqual(register_me.refresh_cli_runtime("antigravity"), "registration_failed")


if __name__ == "__main__":
    unittest.main()

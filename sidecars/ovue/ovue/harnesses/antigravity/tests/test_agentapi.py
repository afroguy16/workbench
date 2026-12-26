import json
import subprocess
from unittest import TestCase
from unittest.mock import patch

from ovue.harnesses.antigravity import agentapi


class AgentApiTests(TestCase):
    def test_new_conversation_extracts_id(self):
        output = json.dumps({"response": {"newConversation": {"conversationId": "id-1"}}})
        completed = subprocess.CompletedProcess([], 0, output, "")
        with patch.object(agentapi.subprocess, "run", return_value=completed) as run:
            result = agentapi.new_conversation("hello")
        self.assertTrue(result.ok)
        self.assertEqual(result.conversation_id, "id-1")
        self.assertEqual(run.call_args.args[0], ["agentapi", "new-conversation", "--", "hello"])

    def test_send_failure_and_timeout_are_reported(self):
        with patch.object(agentapi.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "failed")):
            result = agentapi.send_message("id-1", "hello")
        self.assertFalse(result.ok)
        self.assertEqual(result.error, "failed")
        with patch.object(agentapi.subprocess, "run", side_effect=subprocess.TimeoutExpired("agentapi", 1)):
            self.assertFalse(agentapi.send_message("id-1", "hello").ok)

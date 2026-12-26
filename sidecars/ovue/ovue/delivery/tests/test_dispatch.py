import unittest
from unittest.mock import patch

from ovue.config import Config
from ovue.delivery.dispatch import deliver
from ovue.harnesses.result import Delivery
from ovue.messaging.models import Message, Route
from ovue.registry.identity import Registry


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.config = Config("127.0.0.1", 0, "test", "", "", "", "", "", "")

    def test_new_conversation_uses_existing_antigravity_path(self):
        with patch("ovue.harnesses.antigravity.agentapi.new_conversation",
                   return_value=Delivery(True, "new-id")) as start:
            status, body = deliver(Message("hello"), Registry(), self.config)
        self.assertEqual(status, 200)
        self.assertEqual(body["status_url"], "/status/new-id")
        start.assert_called_once_with("hello")

    def test_no_matching_recipients_does_not_invoke_a_harness(self):
        with patch("ovue.harnesses.antigravity.agentapi.send_message") as legacy, \
             patch("ovue.harnesses.codex.adapter.send_message") as codex:
            status, body = deliver(Message("hello", Route(roles=("unknown",))), Registry(), self.config)
        self.assertEqual(status, 404)
        self.assertEqual(body["error"], "No matching active agents")
        legacy.assert_not_called()
        codex.assert_not_called()

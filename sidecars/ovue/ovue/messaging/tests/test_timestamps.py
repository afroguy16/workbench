from datetime import datetime, timezone
import unittest

from ovue.messaging.labels import render_prompt
from ovue.messaging.models import Message, Route
from ovue.registry.identity import Registry


class TimestampTests(unittest.TestCase):
    def test_timestamp_is_utc_and_is_preserved_when_rendered_later(self):
        message = Message("hello", Route(conversations=("recipient",)))
        parsed = datetime.fromisoformat(message.sent_at.replace("Z", "+00:00"))
        self.assertEqual(parsed.utcoffset(), timezone.utc.utcoffset(None))
        self.assertTrue(message.sent_at.endswith("Z"))
        first = render_prompt(message, Registry())
        second = render_prompt(message, Registry())
        self.assertEqual(first, second)
        self.assertIn("Sent: " + message.sent_at + chr(10), first)

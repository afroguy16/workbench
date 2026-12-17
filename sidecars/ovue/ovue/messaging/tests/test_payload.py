import json
import unittest

from ovue.messaging.models import Caller
from ovue.messaging.payload import parse_message
from ovue.messaging.labels import render_prompt
from ovue.registry.identity import Registry

REGISTRY = Registry(
    agents=[{"name": "One", "conversation_id": "conv-1", "role_id": "role-dev", "project_id": "proj-a"}],
    agent_handles={"one": "conv-1", "two": "conv-2"},
    role_handles={"dev": "role-dev"},
    project_handles={"a": "proj-a"},
)


def parse(body, content_type="application/json"):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
    return parse_message(raw, content_type, REGISTRY)


class ParseMessageTests(unittest.TestCase):
    def test_plain_text_starts_a_new_conversation(self):
        message = parse(b"hello there", "text/plain")
        self.assertEqual(message.prompt, "hello there")
        self.assertIsNone(message.route)

    def test_structured_message_to_one_agent(self):
        message = parse({"message": {"from": "@one", "to": "@two", "prompt": " hi "}})
        self.assertEqual(message.prompt, "hi")
        self.assertEqual(message.sender, "conv-1")
        self.assertEqual(message.route.conversations, ("conv-2",))

    def test_structured_message_without_to_starts_a_new_conversation(self):
        self.assertIsNone(parse({"message": {"prompt": "hi"}}).route)

    def test_legacy_shape_still_works(self):
        message = parse({"prompt": "hi", "conversation_id": "@two"})
        self.assertEqual(message.route.conversations, ("conv-2",))

    def test_caller_fields_are_trimmed_and_blank_ones_dropped(self):
        message = parse({"id": {"name": " Kai ", "type": "agent", "role": "  "},
                         "message": {"prompt": "hi"}})
        self.assertEqual(message.caller, Caller(name="Kai", type="agent", role=None))

    def test_prompt_is_required(self):
        for body in ({"message": {"to": "@two"}}, {"message": {"prompt": "   "}}, {}):
            with self.assertRaises(ValueError):
                parse(body)

    def test_wrong_types_are_rejected(self):
        for body in ({"id": "x", "message": {"prompt": "hi"}},
                     {"message": "hi"},
                     {"id": {"name": 5}, "message": {"prompt": "hi"}},
                     {"message": {"prompt": "hi", "from": 5}}):
            with self.assertRaises(ValueError):
                parse(body)

    def test_invalid_json_is_a_value_error(self):
        with self.assertRaises(ValueError):
            parse(b"{not json", "application/json")

    def test_unknown_sender_handle_is_rejected(self):
        with self.assertRaises(ValueError):
            parse({"message": {"from": "@ghost", "prompt": "hi"}})


class OutgoingPromptTests(unittest.TestCase):
    def test_timestamp_without_sender_or_caller(self):
        message = parse({"message": {"prompt": "hi"}})
        self.assertEqual(render_prompt(message, REGISTRY), f"Sent: {message.sent_at}\n\nhi")

    def test_prefix_names_sender_and_caller(self):
        message = parse({"id": {"name": "Kai", "role": "po"},
                         "message": {"from": "@one", "prompt": "hi"}})
        self.assertEqual(render_prompt(message, REGISTRY),
                         f"From: @One (Dev)\nCaller: name=Kai, role=po\nSent: {message.sent_at}\n\nhi")


if __name__ == "__main__":
    unittest.main()

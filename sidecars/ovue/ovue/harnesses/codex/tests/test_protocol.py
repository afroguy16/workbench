from io import StringIO
import json
from types import SimpleNamespace
import unittest

from ovue.harnesses.codex.protocol import Client, ProtocolError


class ProtocolTests(unittest.TestCase):
    def client(self, responses):
        process = SimpleNamespace(stdin=StringIO(), stdout=StringIO(responses))
        return Client(process), process

    def test_request_ignores_notifications_and_declines_interactive_requests(self):
        client, process = self.client(
            '{"method":"event"}\n{"id":99,"method":"approve"}\n{"id":1,"result":{"ok":true}}\n'
        )
        self.assertEqual(client.request("initialize", {}), {"ok": True})
        written = [json.loads(line) for line in process.stdin.getvalue().splitlines()]
        self.assertEqual(written[0]["method"], "initialize")
        self.assertEqual(written[1]["id"], 99)
        self.assertEqual(written[1]["error"]["code"], -32601)

    def test_rejects_malformed_closed_and_rejected_responses(self):
        for response, error in [
            ("", "closed"), ("not-json\n", "Invalid"), ("[]\n", "Invalid"),
            ('{"id":1,"error":{}}\n', "rejected"),
        ]:
            with self.subTest(response=response):
                client, _ = self.client(response)
                with self.assertRaisesRegex(ProtocolError, error):
                    client.request("thread/read", {})

"""Small JSON line client for the Codex app-server protocol."""

import json


class ProtocolError(Exception):
    """A safe, non-sensitive delivery error."""


class Client:
    def __init__(self, process):
        self.process = process
        self.sequence = 0

    def write(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise ProtocolError("Codex app-server closed before acknowledgement")
        try:
            message = json.loads(line)
        except ValueError:
            raise ProtocolError("Invalid Codex app-server response") from None
        if not isinstance(message, dict):
            raise ProtocolError("Invalid Codex app-server response")
        # Ovue cannot approve actions or answer interactive requests.
        if "method" in message and "id" in message:
            self.write({"id": message["id"], "error": {
                "code": -32601, "message": "Interactive requests are unsupported by Ovue"
            }})
        return message

    def request(self, method, params):
        self.sequence += 1
        request_id = self.sequence
        self.write({"id": request_id, "method": method, "params": params})
        while True:
            message = self.read()
            if "method" not in message and message.get("id") == request_id:
                if "error" in message or "result" not in message:
                    raise ProtocolError(f"Codex rejected {method}")
                return message["result"]

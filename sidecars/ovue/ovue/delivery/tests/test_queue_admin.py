from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ovue.delivery import queue_admin
from ovue.delivery.queue_store import QueueStore


class QueueAdminTests(unittest.TestCase):
    def test_inspection_and_resolution_do_not_print_message_content(self):
        with tempfile.TemporaryDirectory() as root:
            path = str(Path(root) / "queue.sqlite3")
            store = QueueStore(path)
            message_id = store.enqueue("recipient", "private prompt", "2026-01-02T03:04:05.000Z")
            store.claim(message_id)
            store.finish(message_id, False)
            for args in (["list"], ["inspect", message_id], ["resolve", message_id, "--decision", "discard"]):
                with self.subTest(args=args), patch("sys.argv", ["queue_admin", "--db", path, *args]):
                    out, err = StringIO(), StringIO()
                    with redirect_stdout(out), redirect_stderr(err):
                        queue_admin.main()
                    self.assertNotIn("private prompt", out.getvalue() + err.getvalue())
                    self.assertTrue(json.loads(out.getvalue()))
            self.assertEqual(store.status(message_id)["state"], "discarded")

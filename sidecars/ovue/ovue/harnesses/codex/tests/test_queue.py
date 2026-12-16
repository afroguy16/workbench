import unittest

from ovue.harnesses.codex.queue import queue_args, queue_result


class QueueTests(unittest.TestCase):
    def test_prompt_is_one_argument_even_when_it_starts_with_a_flag(self):
        self.assertEqual(queue_args("codex", "id", "--example"),
                         ["codex", "queue", "--thread", "id", "--message=--example", "--resume"])

    def test_acknowledgement_requires_success_without_warnings(self):
        self.assertIsNone(queue_result(0, "Queued message", ""))
        for code, out, err in [
            (0, "Queued message", "Warning: could not resume"),
            (1, "Queued message", ""), (0, "unknown", ""),
        ]:
            with self.subTest(code=code, out=out, err=err):
                self.assertIsNotNone(queue_result(code, out, err))

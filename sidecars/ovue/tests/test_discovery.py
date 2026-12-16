"""Verify the two CI discovery commands include nested and cross-module tests."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


def test_ids(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from test_ids(item)
        else:
            yield item.id()


class DiscoveryTests(unittest.TestCase):
    def test_ci_discovers_nested_harness_and_cross_module_tests(self):
        unit = set(test_ids(unittest.TestLoader().discover(str(ROOT / "ovue"), top_level_dir=str(ROOT))))
        cross = set(test_ids(unittest.TestLoader().discover(str(ROOT / "tests"), top_level_dir=str(ROOT))))
        self.assertTrue(any(name.startswith("ovue.harnesses.codex.tests.test_protocol.") for name in unit))
        self.assertTrue(any(name.startswith("ovue.harnesses.antigravity.tests.test_agentapi.") for name in unit))
        self.assertTrue(any(name.startswith("tests.test_http_delivery.") for name in cross))
        self.assertFalse(unit & cross)
        self.assertFalse(any("e2e_codex" in name for name in unit | cross))

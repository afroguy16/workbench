import json
from pathlib import Path
import tempfile
import unittest

from ovue.config import Config
from ovue.registry.identity import registered_agent
from ovue.registry.store import load_registry


class RegistryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.roster = self.root / "roster.json"
        self.roles = self.root / "roles.json"
        self.projects = self.root / "projects"
        self.projects.mkdir()
        self.config = Config("127.0.0.1", 0, "test", str(self.roster), str(self.roles),
                             str(self.projects), str(self.root), "", "")

    def tearDown(self):
        self.temp.cleanup()

    def test_reads_fresh_snapshot_and_keeps_registered_spelling(self):
        self.roster.write_text(json.dumps({"agents": [{"name": "First", "session_id": "id-1"}]}))
        self.roles.write_text(json.dumps({"roles": [{"id": "role-dev", "name": "Dev"}]}))
        (self.projects / "p.json").write_text(json.dumps({"id": "p", "name": "Project"}))
        first = load_registry(self.config)
        self.assertEqual(first.agent_handles, {"first": "id-1"})
        self.assertEqual(first.display_name("project", "p"), "Project")
        self.roster.write_text(json.dumps({"agents": [{"name": "Second", "conversation_id": "id-2"}]}))
        self.assertEqual(load_registry(self.config).agent_handles, {"second": "id-2"})
        self.assertEqual(first.agent_handles, {"first": "id-1"})

    def test_invalid_roster_fails_and_missing_optional_files_do_not(self):
        for body in ("{", "{}", '{"agents": [null]}', '{"agents": [{"conversation_id": "../bad"}]}'):
            with self.subTest(body=body):
                self.roster.write_text(body)
                with self.assertRaises(ValueError):
                    load_registry(self.config)
        self.roster.write_text('{"agents": []}')
        self.assertEqual(load_registry(self.config).agents, [])

    def test_ambiguous_names_and_ids_are_not_selected(self):
        self.roster.write_text(json.dumps({"agents": [
            {"name": "Same", "conversation_id": "id-1"},
            {"name": "Same", "conversation_id": "id-1"},
        ]}))
        registry = load_registry(self.config)
        self.assertEqual(registry.agent_handles, {})
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            registered_agent(registry, "id-1")

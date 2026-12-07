import json
from pathlib import Path
import tempfile
import unittest

from agents.register_me import register_me

ROLES = {
    "roles": [
        {
            "id": "11111111-1111-4111-8111-111111111111",
            "name": "dev",
            "description": "Developer",
            "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/dev.md",
        },
        {
            "id": "22222222-2222-4222-8222-222222222222",
            "name": "po",
            "description": "PO",
            "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/product-owner.md",
        },
        {
            "id": "33333333-3333-4333-8333-333333333333",
            "name": "broken",
            "description": "Role missing role_doc",
        },
    ]
}

NAMES_MD = """# Agent Names Registry

| # | Name | Region / Origin | Status | Role of Taker |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Ovie | Niger Delta | Taken | po |
| 2 | Kome | Niger Delta | Not Taken | — |
| 3 | Efe | Niger Delta | Not Taken | — |
"""


class RegisterMeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.workspace = root / "email-management"
        self.workspace.mkdir()
        self.agents_dir = root / "agents"
        self.agents_dir.mkdir()
        self.projects_dir = root / "projects"
        self.projects_dir.mkdir()

        (self.agents_dir / "roles.json").write_text(json.dumps(ROLES), encoding="utf-8")
        (self.agents_dir / "agent_names.md").write_text(NAMES_MD, encoding="utf-8")
        (self.agents_dir / "roster.json").write_text(json.dumps({"agents": []}), encoding="utf-8")
        (self.projects_dir / "p1.json").write_text(
            json.dumps({
                "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                "name": "email-management",
                "projectResources": {"resources": [{"gitFolder": {"folderUri": self.workspace.as_uri()}}]},
            }),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_claims_first_free_name_and_writes_profile_and_roster(self):
        res = register_me("@dev", "conv-1", self.workspace, self.agents_dir, self.projects_dir)
        self.assertEqual(res["name"], "Kome")
        self.assertEqual(res["project"], "@email-management")
        self.assertEqual(res["role_doc"], "https://github.com/afroguy16/workbench/blob/main/roles/dev.md")
        self.assertTrue((self.agents_dir / "profiles" / "kome.json").is_file())
        roster = json.loads((self.agents_dir / "roster.json").read_text(encoding="utf-8"))
        self.assertEqual(len(roster["agents"]), 1)
        self.assertEqual(roster["agents"][0]["name"], "Kome")

        res2 = register_me("dev", "conv-2", self.workspace, self.agents_dir, self.projects_dir)
        self.assertEqual(res2["name"], "Efe")

    def test_unknown_role_raises(self):
        with self.assertRaises(ValueError):
            register_me("@unknown", "conv-1", self.workspace, self.agents_dir, self.projects_dir)

    def test_missing_role_doc_raises(self):
        with self.assertRaises(ValueError):
            register_me("@broken", "conv-1", self.workspace, self.agents_dir, self.projects_dir)


if __name__ == "__main__":
    unittest.main()

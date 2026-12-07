import json
from pathlib import Path
import tempfile
import unittest

from agents.add_role import add_role

SCHEMA = {
    "properties": {
        "roles": {
            "items": {
                "properties": {
                    "name": {"type": "string", "enum": ["dev", "po"]}
                }
            }
        }
    }
}


class AddRoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.agents_dir = Path(self.tmp.name)
        (self.agents_dir / "roles.schema.json").write_text(json.dumps(SCHEMA), encoding="utf-8")
        (self.agents_dir / "roles.json").write_text(json.dumps({"roles": []}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_adds_role_to_schema_and_roles_json(self):
        res = add_role("@design", "Product Designer: turns user problems into clear experiences.", self.agents_dir)
        self.assertEqual(res["name"], "design")
        self.assertEqual(res["role_doc"], "https://github.com/afroguy16/workbench/blob/main/roles/design.md")
        schema = json.loads((self.agents_dir / "roles.schema.json").read_text(encoding="utf-8"))
        self.assertIn("design", schema["properties"]["roles"]["items"]["properties"]["name"]["enum"])
        roles = json.loads((self.agents_dir / "roles.json").read_text(encoding="utf-8"))
        self.assertEqual(roles["roles"][0]["name"], "design")
        self.assertEqual(roles["roles"][0]["role_doc"], res["role_doc"])

    def test_custom_role_doc(self):
        custom = "https://example.com/roles/custom.md"
        res = add_role("qa", "Quality Assurance", self.agents_dir, role_doc=custom)
        self.assertEqual(res["role_doc"], custom)

    def test_duplicate_role_raises(self):
        add_role("qa", "Quality Assurance", self.agents_dir)
        with self.assertRaises(ValueError):
            add_role("qa", "Duplicate", self.agents_dir)


if __name__ == "__main__":
    unittest.main()

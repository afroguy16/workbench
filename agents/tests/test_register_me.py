import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agents import register_me as registration
from agents.register_me import register_me, recover_identity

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

    def test_shared_codex_registration_and_recovery(self):
        sid = "12345678-1234-7123-8123-123456789abc"
        legacy = register_me("@dev", "old-session", self.workspace, self.agents_dir, self.projects_dir)
        codex = register_me("@dev", sid, self.workspace, self.agents_dir, self.projects_dir, "codex")
        roster = json.loads((self.agents_dir / "roster.json").read_text())["agents"]
        self.assertEqual([a["name"] for a in roster], [legacy["name"], codex["name"]])
        self.assertEqual(roster[1]["workspace_path"], str(self.workspace.resolve()))
        self.assertEqual(roster[1]["harness"], "codex")
        self.assertEqual(roster[0]["project_id"], roster[1]["project_id"])
        self.assertEqual(roster[0]["role_id"], roster[1]["role_id"])
        # Older Antigravity entries without a harness still recover.
        roster[0].pop("harness")
        (self.agents_dir / "roster.json").write_text(json.dumps({"agents": roster}))
        for harness, session, expected in [("antigravity", "old-session", legacy),
                                            ("codex", sid, codex)]:
            recovered = recover_identity(harness, session, self.agents_dir)
            self.assertEqual(recovered["profile"]["name"], expected["name"])
            self.assertEqual(recovered["role_id"], expected["role_id"])
            self.assertEqual(recovered["project_id"], expected["project_id"])

    def test_unknown_duplicate_and_wrong_harness_fail_without_claiming(self):
        sid = "12345678-1234-7123-8123-123456789abc"
        register_me("@dev", sid, self.workspace, self.agents_dir, self.projects_dir, "codex")
        before = (self.agents_dir / "agent_names.md").read_text()
        with self.assertRaisesRegex(ValueError, "already registered"):
            register_me("@dev", sid, self.workspace, self.agents_dir, self.projects_dir, "codex")
        with self.assertRaisesRegex(ValueError, "UUID"):
            register_me("@dev", "last", self.workspace, self.agents_dir, self.projects_dir, "codex")
        with self.assertRaisesRegex(ValueError, "not found"):
            recover_identity("antigravity", sid, self.agents_dir)
        with self.assertRaisesRegex(ValueError, "not found"):
            recover_identity("antigravity", "unknown", self.agents_dir)
        self.assertEqual((self.agents_dir / "agent_names.md").read_text(), before)

    def test_missing_or_mismatched_profile_fails(self):
        result = register_me("@dev", "old-session", self.workspace, self.agents_dir, self.projects_dir)
        profile = Path(result["profile_path"])
        profile.write_text('{"name": "SomeoneElse"}')
        with self.assertRaisesRegex(ValueError, "does not match"):
            recover_identity("antigravity", "old-session", self.agents_dir)
        profile.unlink()
        with self.assertRaises(FileNotFoundError):
            recover_identity("antigravity", "old-session", self.agents_dir)

    def test_concurrent_boots_claim_unique_names(self):
        def boot(session):
            return register_me("@dev", session, self.workspace, self.agents_dir, self.projects_dir)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(boot, ["session-one", "session-two"]))
        self.assertEqual(len({r["name"] for r in results}), 2)
        roster = json.loads((self.agents_dir / "roster.json").read_text())["agents"]
        self.assertEqual(len(roster), 2)
        for result in results:
            self.assertEqual(recover_identity("antigravity", result["conversation_id"],
                                              self.agents_dir)["profile"]["name"], result["name"])

    def test_session_detection_and_ambiguity(self):
        args = SimpleNamespace(harness=None, conversation_id=None, session_id=None)
        with patch.dict(os.environ, {"CODEX_THREAD_ID": "codex-id",
                                     "ANTIGRAVITY_CONVERSATION_ID": ""}):
            self.assertEqual(registration._session_args(args), ("codex", "codex-id"))
        with patch.dict(os.environ, {"CODEX_THREAD_ID": "codex-id",
                                     "ANTIGRAVITY_CONVERSATION_ID": "ag-id"}):
            with self.assertRaisesRegex(ValueError, "Both harness IDs"):
                registration._session_args(args)
            args.harness = "antigravity"
            self.assertEqual(registration._session_args(args), ("antigravity", "ag-id"))

    def test_failed_write_restores_shared_state(self):
        write = registration._write_atomic
        names = self.agents_dir / "agent_names.md"
        roster = self.agents_dir / "roster.json"
        original_names, original_roster = names.read_text(), roster.read_text()
        failed = False

        def fail_once(path, content):
            nonlocal failed
            if path == names and not failed:
                failed = True
                raise OSError("test write failure")
            write(path, content)

        with patch.object(registration, "_write_atomic", side_effect=fail_once):
            with self.assertRaises(OSError):
                register_me("@dev", "old-session", self.workspace, self.agents_dir, self.projects_dir)
        self.assertEqual(names.read_text(), original_names)
        self.assertEqual(roster.read_text(), original_roster)
        self.assertFalse((self.agents_dir / "profiles" / "kome.json").exists())

    def test_unknown_role_raises(self):
        with self.assertRaises(ValueError):
            register_me("@unknown", "conv-1", self.workspace, self.agents_dir, self.projects_dir)

    def test_missing_role_doc_raises(self):
        with self.assertRaises(ValueError):
            register_me("@broken", "conv-1", self.workspace, self.agents_dir, self.projects_dir)

    def test_antigravity_remote_registration_project_id_and_recovery(self):
        cid = "44444444-4444-4444-8444-444444444444"
        unrelated_dir = Path(self.tmp.name) / "elsewhere"
        unrelated_dir.mkdir()
        res = register_me(
            "@dev", cid, unrelated_dir, self.agents_dir, self.projects_dir,
            harness="antigravity-remote", project_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        )
        self.assertEqual(res["harness"], "antigravity-remote")
        self.assertEqual(res["conversation_id"], cid)
        self.assertEqual(res["project"], "@email-management")
        roster = json.loads((self.agents_dir / "roster.json").read_text(encoding="utf-8"))["agents"]
        self.assertEqual(len(roster), 1)
        self.assertEqual(roster[0]["harness"], "antigravity-remote")
        self.assertEqual(roster[0]["conversation_id"], cid)
        self.assertNotIn("workspace_path", roster[0])

        recovered = recover_identity("antigravity-remote", cid, self.agents_dir)
        self.assertEqual(recovered["harness"], "antigravity-remote")
        self.assertEqual(recovered["profile"]["name"], res["name"])
        self.assertEqual(recovered["project_id"], res["project_id"])
        with self.assertRaisesRegex(ValueError, "not found"):
            recover_identity("antigravity", cid, self.agents_dir)

        cid2 = "12345678-1234-4123-8123-123456789def"
        exit_code = registration.main([
            "--role", "@po", "--harness", "antigravity-remote",
            "--conversation-id", cid2, "--project-id", "@email-management",
            "--workspace", str(unrelated_dir),
            "--agents-dir", str(self.agents_dir), "--projects-dir", str(self.projects_dir),
        ])
        self.assertEqual(exit_code, 0)
        recovered2 = recover_identity("antigravity-remote", cid2, self.agents_dir)
        self.assertEqual(recovered2["profile"]["role"], "@po")

    def test_antigravity_remote_validation_fails_without_claiming_name(self):
        before = (self.agents_dir / "agent_names.md").read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "UUID"):
            register_me("@dev", "not-a-uuid", self.workspace, self.agents_dir,
                        self.projects_dir, "antigravity-remote")
        with self.assertRaisesRegex(ValueError, "Unknown project"):
            register_me("@dev", "44444444-4444-4444-8444-444444444444", self.workspace,
                        self.agents_dir, self.projects_dir, "antigravity-remote",
                        project_id="missing-project")
        self.assertEqual((self.agents_dir / "agent_names.md").read_text(encoding="utf-8"), before)

    def test_roster_schema_supports_antigravity_remote(self):
        schema_path = Path(__file__).resolve().parents[1] / "roster.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        item = schema["properties"]["agents"]["items"]
        self.assertEqual(
            item["properties"]["harness"]["enum"],
            ["antigravity", "codex", "antigravity-remote"],
        )
        self.assertNotIn("harness", item["required"])
        self.assertEqual(item["allOf"][0]["if"]["properties"]["harness"]["const"], "codex")
        self.assertEqual(item["allOf"][0]["then"]["required"], ["workspace_path"])

    def test_retired_and_archived_names_are_never_recycled(self):
        pool = """# Agent Names Registry

| # | Name | Region / Origin | Status | Role of Taker |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Ovie | Niger Delta | Retired | po |
| 2 | Ese | Niger Delta | Archived | dev |
| 3 | Kome | Niger Delta | Not Taken | — |
| 4 | Efe | Niger Delta | Not Taken | — |
| 5 | Tari | Niger Delta | Not Taken | — |
| 6 | Ima | Niger Delta | Not Taken | — |
"""
        (self.agents_dir / "agent_names.md").write_text(pool, encoding="utf-8")
        # Kome has an archived profile in archive/, Efe in archived_profiles/, Tari in an archived roster.
        archive_dir = self.agents_dir / "archive"
        archive_dir.mkdir()
        (archive_dir / "kome.json").write_text('{"name": "Kome"}', encoding="utf-8")
        (archive_dir / "old-roster.json").write_text(
            json.dumps({"agents": [{"name": "Tari"}]}), encoding="utf-8"
        )
        archived_profiles = self.agents_dir / "archived_profiles"
        archived_profiles.mkdir()
        (archived_profiles / "efe.json").write_text('{"name": "Efe"}', encoding="utf-8")

        res = register_me(
            "@dev", "44444444-4444-4444-8444-444444444444", self.workspace,
            self.agents_dir, self.projects_dir, "antigravity-remote",
        )
        self.assertEqual(res["name"], "Ima")

        # Next registration fails cleanly because only retired/archived/taken names remain.
        with self.assertRaisesRegex(RuntimeError, "No unused names left"):
            register_me(
                "@dev", "55555555-5555-4555-8555-555555555555", self.workspace,
                self.agents_dir, self.projects_dir, "antigravity-remote",
            )

    def test_idempotent_same_session_retry_and_conflict_rejection(self):
        cid = "44444444-4444-4444-8444-444444444444"
        first = register_me(
            "@dev", cid, self.workspace, self.agents_dir, self.projects_dir,
            "antigravity-remote", project_id="@email-management", idempotent=True,
        )
        self.assertFalse(first["already_registered"])
        second = register_me(
            "@dev", cid, self.workspace, self.agents_dir, self.projects_dir,
            "antigravity-remote", project_id="@email-management", idempotent=True,
        )
        self.assertTrue(second["already_registered"])
        self.assertEqual(second["name"], first["name"])
        roster = json.loads((self.agents_dir / "roster.json").read_text(encoding="utf-8"))["agents"]
        self.assertEqual(len(roster), 1)

        with self.assertRaisesRegex(ValueError, "different role"):
            register_me(
                "@po", cid, self.workspace, self.agents_dir, self.projects_dir,
                "antigravity-remote", project_id="@email-management", idempotent=True,
            )
        with self.assertRaisesRegex(ValueError, "different harness"):
            register_me(
                "@dev", cid, self.workspace, self.agents_dir, self.projects_dir,
                "antigravity", project_id="@email-management", idempotent=True,
            )

        # Concurrent idempotent retries for the same session claim only one name.
        cid2 = "55555555-5555-4555-8555-555555555555"
        def boot_retry(_):
            return register_me(
                "@dev", cid2, self.workspace, self.agents_dir, self.projects_dir,
                "antigravity-remote", project_id="@email-management", idempotent=True,
            )
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(boot_retry, range(4)))
        self.assertEqual(len({r["name"] for r in results}), 1)
        self.assertEqual(sum(1 for r in results if not r["already_registered"]), 1)
        self.assertEqual(sum(1 for r in results if r["already_registered"]), 3)

    def test_custom_roster_path_and_roles_path(self):
        # Remove default roster.json to ensure the override never creates or writes it.
        default_roster = self.agents_dir / "roster.json"
        default_roster.unlink()
        custom_roster = self.agents_dir / "team-roster.json"
        custom_roster.write_text('{"agents": []}\n', encoding="utf-8")

        custom_roles_dir = Path(self.tmp.name) / "external-roles"
        custom_roles_dir.mkdir()
        custom_roles = custom_roles_dir / "custom-roles.json"
        qa_role_id = "33333333-3333-4333-8333-333333333333"
        custom_roles.write_text(json.dumps({"roles": [{
            "id": qa_role_id,
            "name": "custom-qa",
            "description": "Custom QA",
            "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/qa.md",
        }]}), encoding="utf-8")

        cid = "66666666-6666-4666-8666-666666666666"
        res = register_me(
            "@custom-qa", cid, self.workspace, self.agents_dir, self.projects_dir,
            "antigravity-remote", project_id="@email-management", idempotent=True,
            roster_path=custom_roster, roles_path=custom_roles,
        )
        self.assertEqual(res["name"], "Kome")
        self.assertEqual(res["role"], "@custom-qa")
        self.assertEqual(res["role_id"], qa_role_id)
        self.assertFalse(default_roster.exists())

        roster_agents = json.loads(custom_roster.read_text(encoding="utf-8"))["agents"]
        self.assertEqual(len(roster_agents), 1)
        self.assertEqual(roster_agents[0]["conversation_id"], cid)

        # CLI --roster-path / --roles-path idempotent retry and --recover honor the overrides.
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            rc = registration.main([
                "--idempotent",
                "--role", "@custom-qa",
                "--harness", "antigravity-remote",
                "--conversation-id", cid,
                "--project-id", "@email-management",
                "--agents-dir", str(self.agents_dir),
                "--projects-dir", str(self.projects_dir),
                "--roster-path", str(custom_roster),
                "--roles-path", str(custom_roles),
            ])
        self.assertEqual(rc, 0)
        cli_res = json.loads(out.getvalue())
        self.assertTrue(cli_res["already_registered"])
        self.assertEqual(cli_res["name"], "Kome")
        self.assertFalse(default_roster.exists())

        with patch("sys.stdout", new_callable=io.StringIO) as out:
            rc_rec = registration.main([
                "--recover",
                "--harness", "antigravity-remote",
                "--conversation-id", cid,
                "--agents-dir", str(self.agents_dir),
                "--roster-path", str(custom_roster),
            ])
        self.assertEqual(rc_rec, 0)
        recovered = json.loads(out.getvalue())
        self.assertEqual(recovered["profile"]["name"], "Kome")


if __name__ == "__main__":
    unittest.main()

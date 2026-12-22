"""Tests for Ovue's authenticated POST /agents/register endpoint."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from ovue.config import Config
from ovue.http import _Server, make_handler

ROOT = Path(__file__).resolve().parents[3]
DEV_ROLE = "11111111-1111-4111-8111-111111111111"
PO_ROLE = "22222222-2222-4222-8222-222222222222"
PROJ_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PROJ_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EXISTING_CID = "99999999-9999-4999-8999-999999999999"

NAMES_MD = """# Agent Names Registry

| # | Name | Region / Origin | Status | Role of Taker |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Ovie | Niger Delta | Taken | po |
| 2 | Ese | Niger Delta | Retired | dev |
| 3 | Kome | Niger Delta | Archived | dev |
| 4 | Efe | Niger Delta | Not Taken | — |
| 5 | Tari | Niger Delta | Not Taken | — |
| 6 | Boma | Niger Delta | Not Taken | — |
| 7 | Ebi | Niger Delta | Not Taken | — |
| 8 | Ima | Niger Delta | Not Taken | — |
| 9 | Osas | Niger Delta | Not Taken | — |
| 10 | Terfa | Middle Belt | Not Taken | — |
| 11 | Oche | Middle Belt | Not Taken | — |
"""


def _http_post(url: str, headers: dict = None, body: dict = None, raw_body: bytes = None):
    data = raw_body if raw_body is not None else json.dumps(body).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, method="POST", headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def _http_get(url: str, headers: dict = None):
    req = urllib.request.Request(url, method="GET", headers=dict(headers or {}))
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


class RegistrationEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.agents_dir = self.root / "agents"
        self.projects_dir = self.root / "projects"
        self.workspace_a = self.root / "project-a"
        self.workspace_b = self.root / "project-b"
        self.inbox_dir = self.root / "inbox"
        for directory in (self.agents_dir, self.projects_dir, self.workspace_a, self.workspace_b):
            directory.mkdir()

        shutil.copy2(ROOT / "agents" / "register_me.py", self.agents_dir / "register_me.py")
        (self.agents_dir / "roles.json").write_text(json.dumps({"roles": [
            {"id": DEV_ROLE, "name": "dev", "description": "Developer",
             "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/dev.md"},
            {"id": PO_ROLE, "name": "po", "description": "PO",
             "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/product-owner.md"},
        ]}), encoding="utf-8")
        (self.agents_dir / "agent_names.md").write_text(NAMES_MD, encoding="utf-8")
        # Pre-seed an existing agent and an archived profile to verify isolation and retirement rules.
        profiles = self.agents_dir / "profiles"
        profiles.mkdir()
        (profiles / "ovie.json").write_text(json.dumps({"name": "Ovie", "secret_note": "private"}), encoding="utf-8")
        archive = self.agents_dir / "archive"
        archive.mkdir()
        (archive / "efe.json").write_text(json.dumps({"name": "Efe"}), encoding="utf-8")
        (self.agents_dir / "roster.json").write_text(json.dumps({"agents": [{
            "name": "Ovie",
            "conversation_id": EXISTING_CID,
            "harness": "antigravity",
            "role_id": PO_ROLE,
            "project_id": PROJ_A,
        }]}), encoding="utf-8")

        (self.projects_dir / "pa.json").write_text(json.dumps({
            "id": PROJ_A, "name": "ProjectA",
            "projectResources": {"resources": [{"gitFolder": {"folderUri": self.workspace_a.as_uri()}}]},
        }), encoding="utf-8")
        (self.projects_dir / "pb.json").write_text(json.dumps({
            "id": PROJ_B, "name": "ProjectB",
            "projectResources": {"resources": [{"gitFolder": {"folderUri": self.workspace_b.as_uri()}}]},
        }), encoding="utf-8")

        self.secret = "ovue-registration-test-secret"
        self.config = Config(
            "127.0.0.1", 0, self.secret,
            str(self.agents_dir / "roster.json"),
            str(self.agents_dir / "roles.json"),
            str(self.projects_dir),
            str(self.root), "", "",
            inbox_dir=str(self.inbox_dir),
        )
        self.server = _Server(("127.0.0.1", 0), make_handler(self.config))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def _bearer(self):
        return {"Authorization": f"Bearer {self.secret}"}

    def _header(self):
        return {"X-Ovue-Secret": self.secret}

    def test_config_reads_ovue_register_me_path(self):
        cfg = Config.from_env({"OVUE_REGISTER_ME_PATH": "/opt/custom/register_me.py"})
        self.assertEqual(cfg.register_me_path, "/opt/custom/register_me.py")
        default_cfg = Config.from_env({})
        self.assertEqual(default_cfg.register_me_path, "")

    def test_authentication_is_enforced_and_accepts_both_headers(self):
        payload = {
            "role": "@dev", "harness": "antigravity-remote",
            "conversation_id": "44444444-4444-4444-8444-444444444444",
            "project_id": "@ProjectA",
        }
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"X-Ovue-Secret": "wrong"}):
            st, body = _http_post(f"{self.base_url}/agents/register", headers=headers, body=payload)
            self.assertEqual(st, 401)
            self.assertFalse(body["ok"])

        st_bearer, body_bearer = _http_post(
            f"{self.base_url}/agents/register", headers=self._bearer(), body=payload
        )
        self.assertEqual(st_bearer, 200)
        self.assertTrue(body_bearer["ok"])

        payload2 = dict(payload, conversation_id="55555555-5555-4555-8555-555555555555")
        st_hdr, body_hdr = _http_post(
            f"{self.base_url}/agents/register", headers=self._header(), body=payload2
        )
        self.assertEqual(st_hdr, 200)
        self.assertTrue(body_hdr["ok"])
        self.assertNotEqual(body_bearer["name"], body_hdr["name"])

    def test_skips_retired_and_archived_names_and_returns_safe_payload(self):
        cid = "44444444-4444-4444-8444-444444444444"
        st, body = _http_post(
            f"{self.base_url}/agents/register",
            headers=self._bearer(),
            body={"role": "@dev", "harness": "antigravity-remote",
                  "conversation_id": cid, "project_id": PROJ_A},
        )
        self.assertEqual(st, 200)
        # Ovie (Taken), Ese (Retired), Kome (Archived), Efe (in archive/efe.json) must all be skipped.
        self.assertEqual(body["name"], "Tari")
        self.assertTrue(body["registered"])
        self.assertFalse(body["already_registered"])
        self.assertEqual(set(body.keys()), {
            "ok", "registered", "already_registered", "name", "role", "role_id",
            "project", "project_id", "harness", "conversation_id", "role_doc", "policies",
        })
        serialized = json.dumps(body)
        for forbidden in (self.secret, str(self.root), "profile_path", "roster_dir",
                          "workspace_path", EXISTING_CID, "Ovie", "secret_note"):
            self.assertNotIn(forbidden, serialized)

        # Registered cloud agent is immediately reachable via Ovue dispatch and inbox.
        st_send, send_body = _http_post(
            f"{self.base_url}/ovue",
            headers=self._bearer(),
            body={"message": {"from": "@Ovie", "to": "@Tari", "prompt": "Welcome Tari"}},
        )
        self.assertEqual(st_send, 200)
        self.assertEqual(send_body["results"][0]["delivery_state"], "queued")
        st_inbox, inbox_body = _http_get(f"{self.base_url}/inbox/@Tari", headers=self._bearer())
        self.assertEqual(st_inbox, 200)
        self.assertEqual(inbox_body["count"], 1)
        self.assertIn("Welcome Tari", inbox_body["messages"][0]["prompt"])

    def test_idempotent_retry_and_conflicting_reregistration(self):
        cid = "44444444-4444-4444-8444-444444444444"
        req = {"role": "@dev", "harness": "antigravity-remote",
               "conversation_id": cid, "project_id": "@ProjectA"}
        st1, body1 = _http_post(f"{self.base_url}/agents/register", headers=self._bearer(), body=req)
        self.assertEqual(st1, 200)
        self.assertTrue(body1["registered"])
        self.assertFalse(body1["already_registered"])

        st2, body2 = _http_post(f"{self.base_url}/agents/register", headers=self._bearer(), body=req)
        self.assertEqual(st2, 200)
        self.assertFalse(body2["registered"])
        self.assertTrue(body2["already_registered"])
        self.assertEqual(body2["name"], body1["name"])

        # Conflicting role, project, or harness returns 409 without claiming another name.
        for bad in (
            dict(req, role="@po"),
            dict(req, project_id="@ProjectB"),
            dict(req, harness="antigravity"),
        ):
            st_c, body_c = _http_post(f"{self.base_url}/agents/register", headers=self._bearer(), body=bad)
            self.assertEqual(st_c, 409)
            self.assertFalse(body_c["ok"])
            self.assertNotIn(str(self.root), json.dumps(body_c))

        roster = json.loads((self.agents_dir / "roster.json").read_text(encoding="utf-8"))["agents"]
        self.assertEqual(len(roster), 2)

    def test_concurrent_registrations_allocate_unique_names_and_dedupe_retries(self):
        cids = [f"4444444{i}-4444-4444-8444-444444444444" for i in range(6)]

        def register_one(cid):
            return _http_post(
                f"{self.base_url}/agents/register",
                headers=self._bearer(),
                body={"role": "@dev", "harness": "antigravity-remote",
                      "conversation_id": cid, "project_id": "@ProjectA"},
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(register_one, cids))

        self.assertTrue(all(st == 200 for st, _ in results), results)
        names = [body["name"] for _, body in results]
        self.assertEqual(len(set(names)), 6)
        self.assertTrue({"Ovie", "Ese", "Kome", "Efe"}.isdisjoint(names))

        # Concurrent retries for one already-registered session all return the same name.
        with ThreadPoolExecutor(max_workers=4) as pool:
            retries = list(pool.map(register_one, [cids[0]] * 4))
        self.assertTrue(all(st == 200 and body["name"] == names[0] and body["already_registered"]
                            for st, body in retries))

    def test_invalid_inputs_codex_workspace_pool_exhausted_and_missing_script(self):
        cid = "44444444-4444-4444-8444-444444444444"
        # Invalid request payloads -> 400.
        bad_requests = [
            {},
            {"role": "@dev", "harness": "unknown", "conversation_id": cid, "project_id": "@ProjectA"},
            {"role": "@dev", "harness": "antigravity-remote", "conversation_id": "not-a-uuid",
             "project_id": "@ProjectA"},
            {"role": "@dev", "harness": "antigravity-remote", "conversation_id": cid,
             "session_id": cid, "project_id": "@ProjectA"},
            {"role": "@dev", "harness": "antigravity-remote", "conversation_id": cid},
            {"role": "@dev", "harness": "codex", "session_id": cid, "project_id": "@ProjectA"},
            {"role": "@dev", "harness": "codex", "session_id": cid, "workspace_path": "relative/path"},
            {"role": "@dev", "harness": "codex", "session_id": cid,
             "workspace_path": str(self.root / "missing-dir")},
        ]
        for payload in bad_requests:
            with self.subTest(payload=payload):
                st, body = _http_post(f"{self.base_url}/agents/register", headers=self._bearer(), body=payload)
                self.assertEqual(st, 400)
                self.assertFalse(body["ok"])
                self.assertNotIn(str(self.root), json.dumps(body))

        # Unknown role or project -> 404 without path leakage.
        for payload in (
            {"role": "@ghost", "harness": "antigravity-remote", "conversation_id": cid, "project_id": "@ProjectA"},
            {"role": "@dev", "harness": "antigravity-remote", "conversation_id": cid, "project_id": "@MissingProj"},
        ):
            st, body = _http_post(f"{self.base_url}/agents/register", headers=self._bearer(), body=payload)
            self.assertEqual(st, 404)
            self.assertNotIn(str(self.root), json.dumps(body))

        # Valid Codex registration via workspace_path succeeds and omits workspace_path from response.
        codex_cid = "77777777-7777-4777-8777-777777777777"
        st_cx, body_cx = _http_post(
            f"{self.base_url}/agents/register",
            headers=self._bearer(),
            body={"role": "@dev", "harness": "codex", "session_id": codex_cid,
                  "workspace_path": str(self.workspace_a)},
        )
        self.assertEqual(st_cx, 200)
        self.assertEqual(body_cx["harness"], "codex")
        self.assertNotIn(str(self.workspace_a), json.dumps(body_cx))

        # Exhausted pool -> 409.
        (self.agents_dir / "agent_names.md").write_text(
            "| 1 | Ovie | Niger Delta | Retired | po |\n", encoding="utf-8"
        )
        st_full, body_full = _http_post(
            f"{self.base_url}/agents/register",
            headers=self._bearer(),
            body={"role": "@dev", "harness": "antigravity-remote",
                  "conversation_id": "88888888-8888-4888-8888-888888888888",
                  "project_id": "@ProjectA"},
        )
        self.assertEqual(st_full, 409)
        self.assertIn("No unused", body_full["error"])

        # Missing register_me.py -> 503 without path leakage.
        (self.agents_dir / "register_me.py").unlink()
        st_unavail, body_unavail = _http_post(
            f"{self.base_url}/agents/register",
            headers=self._bearer(),
            body={"role": "@dev", "harness": "antigravity-remote",
                  "conversation_id": "88888888-8888-4888-8888-888888888888",
                  "project_id": "@ProjectA"},
        )
        self.assertEqual(st_unavail, 503)
        self.assertNotIn(str(self.root), json.dumps(body_unavail))

    def test_custom_roster_and_roles_paths_are_honored_end_to_end(self):
        # Set up an Ovue instance with a non-default roster filename (no sibling roster.json)
        # and a custom roles file located outside agents_dir with a role absent from default roles.json.
        custom_agents = self.root / "custom-agents"
        custom_agents.mkdir()
        shutil.copy2(ROOT / "agents" / "register_me.py", custom_agents / "register_me.py")
        (custom_agents / "agent_names.md").write_text(NAMES_MD, encoding="utf-8")
        custom_roster = custom_agents / "live-roster.json"
        custom_roster.write_text(json.dumps({"agents": [{
            "name": "Ovie",
            "conversation_id": EXISTING_CID,
            "harness": "antigravity",
            "role_id": PO_ROLE,
            "project_id": PROJ_A,
        }]}), encoding="utf-8")

        custom_roles_dir = self.root / "custom-roles"
        custom_roles_dir.mkdir()
        custom_roles = custom_roles_dir / "team-roles.json"
        qa_role_id = "33333333-3333-4333-8333-333333333333"
        custom_roles.write_text(json.dumps({"roles": [
            {"id": PO_ROLE, "name": "po", "description": "PO",
             "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/product-owner.md"},
            {"id": qa_role_id, "name": "custom-qa", "description": "Custom QA",
             "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/qa.md"},
        ]}), encoding="utf-8")

        custom_inbox = self.root / "custom-inbox"
        cfg = Config(
            "127.0.0.1", 0, self.secret,
            str(custom_roster),
            str(custom_roles),
            str(self.projects_dir),
            str(self.root), "", "",
            inbox_dir=str(custom_inbox),
        )
        server = _Server(("127.0.0.1", 0), make_handler(cfg))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base_url = f"http://127.0.0.1:{server.server_port}"

        cid = "66666666-6666-4666-8666-666666666666"
        req = {
            "role": "@custom-qa",
            "harness": "antigravity-remote",
            "conversation_id": cid,
            "project_id": "@ProjectA",
        }
        st, body = _http_post(f"{base_url}/agents/register", headers=self._bearer(), body=req)
        self.assertEqual(st, 200, body)
        self.assertTrue(body["registered"])
        self.assertFalse(body["already_registered"])
        self.assertEqual(body["name"], "Efe")
        self.assertEqual(body["role"], "@custom-qa")
        self.assertEqual(body["role_id"], qa_role_id)
        self.assertNotIn(str(self.root), json.dumps(body))

        # Must write to custom_roster and never create a sibling roster.json.
        self.assertFalse((custom_agents / "roster.json").exists())
        roster_agents = json.loads(custom_roster.read_text(encoding="utf-8"))["agents"]
        self.assertTrue(any(a["name"] == "Efe" and a["conversation_id"] == cid for a in roster_agents))

        # Idempotent retry against custom paths succeeds cleanly.
        st_retry, body_retry = _http_post(f"{base_url}/agents/register", headers=self._bearer(), body=req)
        self.assertEqual(st_retry, 200)
        self.assertTrue(body_retry["already_registered"])
        self.assertEqual(body_retry["name"], "Efe")

        # Ovue dispatch and inbox immediately see the identity written to custom_roster.
        st_send, send_body = _http_post(
            f"{base_url}/ovue",
            headers=self._bearer(),
            body={"message": {"from": "@Ovie", "to": "@Efe", "prompt": "Check custom paths"}},
        )
        self.assertEqual(st_send, 200, send_body)
        self.assertEqual(send_body["results"][0]["delivery_state"], "queued")
        st_inbox, inbox_body = _http_get(f"{base_url}/inbox/@Efe", headers=self._bearer())
        self.assertEqual(st_inbox, 200, inbox_body)
        self.assertEqual(inbox_body["count"], 1)
        self.assertIn("Check custom paths", inbox_body["messages"][0]["prompt"])

        # Missing custom roles file fails closed with 503 and no path leakage.
        custom_roles.unlink()
        st_missing, body_missing = _http_post(
            f"{base_url}/agents/register",
            headers=self._bearer(),
            body=dict(req, conversation_id="77777777-7777-4777-8777-777777777777"),
        )
        self.assertEqual(st_missing, 503)
        self.assertNotIn(str(self.root), json.dumps(body_missing))


if __name__ == "__main__":
    unittest.main()

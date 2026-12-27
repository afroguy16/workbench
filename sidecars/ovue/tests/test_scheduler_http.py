import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from ovue.config import Config
from ovue.http import make_handler


class SchedulerHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        roster = root / "roster.json"
        roster.write_text(json.dumps({"agents": [
            {"name": "DevOne", "conversation_id": "session-1", "role_id": "role-dev", "project_id": "project-a"},
            {"name": "DevTwo", "conversation_id": "session-2", "role_id": "role-dev", "project_id": "project-a"},
        ]}))
        roles = root / "roles.json"
        roles.write_text(json.dumps({"roles": [{"id": "role-dev", "name": "dev"}]}))
        projects = root / "projects"
        projects.mkdir()
        (projects / "project-a.json").write_text(json.dumps({"id": "project-a", "name": "work"}))
        config = Config("127.0.0.1", 0, "test-secret", str(roster), str(roles), str(projects),
                        str(root), "", "", schedules_path=str(root / "schedules.json"),
                        task_status_path=str(root / "task-status.json"))
        self.server = ThreadingHTTPServer((config.host, config.port), make_handler(config))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def request(self, method, path, body=None, auth=True):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["X-Ovue-Secret"] = "test-secret"
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            response = urlopen(req)
        except HTTPError as exc:
            response = exc
        return response.code, json.loads(response.read())

    def test_create_list_update_pause_resume_archive_and_authentication(self):
        body = {"target": {"roles": ["@dev"], "projects": ["@work"],
                           "exclude": {"conversations": ["@devone"]}},
                "prompt": "  exact prompt\n\n", "interval_seconds": 60,
                "max_runs": 2, "expires_at": None}
        status, created = self.request("POST", "/schedules", body)
        self.assertEqual(status, 201)
        item = created["schedule"]
        self.assertEqual(item["state"], "draft")
        self.assertEqual(item["prompt"], body["prompt"])
        sid = item["id"]
        self.assertEqual(self.request("GET", "/schedules")[1]["schedules"][0]["id"], sid)
        self.assertEqual(self.request("GET", f"/schedules/{sid}")[1]["schedule"]["target"], body["target"])
        self.assertEqual(self.request("POST", f"/schedules/{sid}/activate")[1]["schedule"]["state"], "active")
        self.assertEqual(self.request("POST", f"/schedules/{sid}/pause")[1]["schedule"]["state"], "paused")
        updated = {"prompt": "  edited without trimming  "}
        edited = self.request("PATCH", f"/schedules/{sid}", updated)[1]["schedule"]
        self.assertEqual(edited["prompt"], updated["prompt"])
        self.assertEqual(edited["target"], body["target"])
        self.assertEqual(edited["interval_seconds"], body["interval_seconds"])
        self.assertEqual(self.request("POST", f"/schedules/{sid}/resume")[1]["schedule"]["state"], "active")
        self.assertEqual(self.request("POST", f"/schedules/{sid}/pause")[1]["schedule"]["state"], "paused")
        self.assertEqual(self.request("POST", f"/schedules/{sid}/archive")[1]["schedule"]["state"], "archived")
        self.assertEqual(self.request("GET", "/schedules", auth=False)[0], 401)

    def test_invalid_selector_and_unknown_schedule_are_rejected(self):
        body = {"target": {"roles": ["@missing"]}, "prompt": "x", "interval_seconds": 3}
        self.assertEqual(self.request("POST", "/schedules", body)[0], 400)
        self.assertEqual(self.request("GET", "/schedules/missing")[0], 404)

    def test_traffic_control_task_actions_and_reads(self):
        start_body = {
            "task_id": "WB-130",
            "title": "Simplify wakeup",
            "assigned_to": "@DevOne",
            "manager": "@tpm",
            "interval_seconds": 120,
        }
        status, started = self.request("POST", "/traffic-control/tasks", start_body)
        self.assertEqual(status, 200)
        self.assertEqual(started["task"]["state"], "active")

        status, reset = self.request("POST", "/traffic-control/tasks/WB-130/reset", {"note": "running tests"})
        self.assertEqual(status, 200)
        self.assertEqual(reset["task"]["resets_used"], 1)

        status, inquired = self.request("POST", "/traffic-control/tasks/WB-130/inquire", {})
        self.assertEqual(status, 200)
        self.assertEqual(inquired["task"]["last_event"]["type"], "inquire")

        status, paused = self.request("POST", "/traffic-control/pause", {})
        self.assertEqual(status, 200)
        self.assertTrue(paused["global_paused"])

        status, resumed = self.request("POST", "/traffic-control/resume", {})
        self.assertEqual(status, 200)
        self.assertFalse(resumed["global_paused"])

        status, done = self.request("POST", "/traffic-control/tasks/WB-130/state", {"state": "done"})
        self.assertEqual(status, 200)
        self.assertEqual(done["task"]["state"], "done")

        status, listed = self.request("GET", "/traffic-control/tasks?assigned_to=@DevOne")
        self.assertEqual(status, 200)
        self.assertEqual(listed["tasks"][0]["last_event"]["type"], "state")
        self.assertEqual(self.request("POST", "/traffic-control/tasks", start_body, auth=False)[0], 401)


if __name__ == "__main__":
    unittest.main()

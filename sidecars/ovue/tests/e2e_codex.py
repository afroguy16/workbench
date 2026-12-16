"""Opt-in live check against an explicitly selected, disposable Codex session."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sidecars" / "ovue"))

from ovue import codex
from ovue.config import Config
from ovue.http import _Server, make_handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--confirm-test-session", action="store_true", required=True,
                        help="Confirm this is a disposable, idle test session")
    args = parser.parse_args()
    workspace = args.workspace.resolve(strict=True)
    marker = "OVUE_CHECK_" + secrets.token_hex(4)
    evidence = {"registration": False, "recovery": False, "delivery": False,
                "reply_marker": False, "workspace": False, "completed": False}
    finished = threading.Event()
    read = codex._Client.read

    def observe(client):
        message = read(client)
        params = message.get("params") or {}
        if message.get("method") == "item/completed":
            item = params.get("item") or {}
            if item.get("type") == "agentMessage":
                text = item.get("text") or ""
                evidence["reply_marker"] |= marker in text
                evidence["workspace"] |= str(workspace) in text
        if message.get("method") == "turn/completed":
            evidence["completed"] = (params.get("turn") or {}).get("status") == "completed"
            finished.set()
        return message

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        agents, projects = base / "agents", base / "projects"
        agents.mkdir()
        projects.mkdir()
        role_id = "11111111-1111-4111-8111-111111111111"
        project_id = "22222222-2222-4222-8222-222222222222"
        (agents / "roles.json").write_text(json.dumps({"roles": [{
            "id": role_id, "name": "dev", "role_doc": "https://example.com/role"
        }]}), encoding="utf-8")
        (agents / "roster.json").write_text('{"agents": []}', encoding="utf-8")
        (agents / "agent_names.md").write_text(
            "| 1 | TestAgent | Test | Not Taken | |\n", encoding="utf-8")
        (projects / "test.json").write_text(json.dumps({
            "id": project_id, "name": "test", "projectResources": {
                "resources": [{"gitFolder": {"folderUri": workspace.as_uri()}}]
            }
        }), encoding="utf-8")
        # Exercise the installed runtime script used by the identity skill.
        installed_script = agents / "register_me.py"
        shutil.copy2(ROOT / "agents" / "register_me.py", installed_script)
        command = [sys.executable, str(installed_script),
                   "--harness", "codex", "--session-id", args.session_id,
                   "--agents-dir", str(agents), "--projects-dir", str(projects),
                   "--workspace", str(workspace)]
        registration = subprocess.run(command + ["--role", "@dev"], capture_output=True, text=True)
        if registration.returncode:
            print("Registration failed")
            return 1
        identity = json.loads(registration.stdout)
        evidence["registration"] = identity["conversation_id"] == args.session_id
        recovery = subprocess.run(command + ["--recover"], capture_output=True, text=True)
        if recovery.returncode:
            print("Recovery failed")
            return 1
        recovered = json.loads(recovery.stdout)
        evidence["recovery"] = recovered["profile"]["name"] == identity["name"]
        secret = secrets.token_hex(24)
        config = Config("127.0.0.1", 0, secret, str(agents / "roster.json"),
                        str(agents / "roles.json"), str(projects), tmp, "", "")
        server = _Server(("127.0.0.1", 0), make_handler(config))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with patch.object(codex._Client, "read", observe):
                body = json.dumps({"message": {"to": "@" + identity["name"], "prompt":
                    f"Run pwd and reply with {marker} and the working directory. Do not edit files."
                }}).encode()
                request = urllib.request.Request(
                    f"http://127.0.0.1:{server.server_port}/ovue", data=body,
                    headers={"X-Ovue-Secret": secret, "Content-Type": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=40) as response:
                    result = json.load(response)
                    evidence["delivery"] = (response.status == 200 and result.get("sent") == 1
                        and result["results"][0]["conversation_id"] == args.session_id)
                finished.wait(90)
        finally:
            server.shutdown()
            server.server_close()
    print(json.dumps(evidence, sort_keys=True))
    return 0 if all(evidence.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

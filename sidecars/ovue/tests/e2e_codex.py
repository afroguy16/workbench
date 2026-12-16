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
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sidecars" / "ovue"))

from ovue.harnesses.codex import adapter as codex
from ovue.harnesses.codex import process as codex_process
from ovue.harnesses.codex.protocol import Client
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
    def read_test_thread():
        process = subprocess.Popen(
            ["codex", "app-server"], cwd=workspace, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            encoding="utf-8", start_new_session=True,
        )
        timer = threading.Timer(10, codex_process._stop, args=(process,))
        timer.start()
        try:
            client = Client(process)
            client.request("initialize", {"clientInfo": {
                "name": "ovue-check", "title": "Ovue check", "version": "1.0"
            }})
            client.write({"method": "initialized", "params": {}})
            thread = client.request("thread/read", {
                "threadId": args.session_id, "includeTurns": True
            })["thread"]
            if (thread.get("id") != args.session_id
                    or not codex._workspace_matches(thread.get("cwd"), workspace)):
                raise RuntimeError("Test thread or workspace changed")
            return thread.get("turns", [])
        finally:
            timer.cancel()
            codex_process._stop(process)
            for stream in (process.stdin, process.stdout):
                if stream:
                    stream.close()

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
                    and result["results"][0]["conversation_id"] == args.session_id
                    and result["results"][0].get("delivery_state") == "queued")
            deadline = time.monotonic() + 90
            while evidence["delivery"] and time.monotonic() < deadline:
                for turn in read_test_thread():
                    for item in turn.get("items", []):
                        if item.get("type") == "agentMessage":
                            text = item.get("text") or ""
                            if marker in text:
                                evidence["reply_marker"] = True
                                evidence["workspace"] = str(workspace) in text
                                evidence["completed"] = turn.get("status") == "completed"
                if all(evidence.values()):
                    break
                time.sleep(2)
        finally:
            server.shutdown()
            server.server_close()
    print(json.dumps(evidence, sort_keys=True))
    return 0 if all(evidence.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

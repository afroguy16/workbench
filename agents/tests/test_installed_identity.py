import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class InstalledIdentityTests(unittest.TestCase):
    def test_documented_install_boot_recover_and_update(self):
        readme = (ROOT / "agents/README.md").read_text(encoding="utf-8")
        section = readme.split("## 6. Install or update identity for Codex", 1)[1]
        install, initialize = re.findall(r"```bash\n(.*?)\n```", section, re.S)[:2]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            workspace = home / "project"
            workspace.mkdir()
            env = dict(os.environ, HOME=str(home), WORKBENCH=str(ROOT), WORKSPACE=str(workspace))
            for key in ("AGENTS_DIR", "PROJECTS_DIR", "CODEX_SKILLS", "ANTIGRAVITY_CONVERSATION_ID"):
                env.pop(key, None)
            env["CODEX_THREAD_ID"] = "12345678-1234-7123-8123-123456789abc"
            def shell(command, check=True):
                return subprocess.run(["bash", "-e", "-c", command], env=env, text=True,
                                      capture_output=True, check=check)

            shell(install)
            shell(initialize)
            runtime = home / ".gemini/config/agents"
            skills = home / ".agents/skills"
            self.assertTrue((skills / "identity/SKILL.md").is_file())
            self.assertTrue((skills / "agents/SKILL.md").is_file())
            script = runtime / "register_me.py"
            def register(*args):
                result = subprocess.run([sys.executable, str(script), *args], env=env,
                                        text=True, capture_output=True, check=True, cwd=workspace)
                return json.loads(result.stdout)

            codex = register("--role", "@dev")
            ag = register("--role", "@dev", "--harness", "antigravity", "--conversation-id", "legacy-id")
            self.assertNotEqual(codex["name"], ag["name"])
            self.assertEqual(register("--recover")["profile"]["name"], codex["name"])
            self.assertEqual(register("--recover", "--harness", "antigravity",
                                      "--conversation-id", "legacy-id")["profile"]["name"], ag["name"])
            state = [runtime / "roster.json", runtime / "roles.json", runtime / "agent_names.md",
                     runtime / "profiles" / (codex["name"].lower() + ".json"),
                     home / ".gemini/config/projects/workbench-project.json"]
            before = [path.read_bytes() for path in state]
            shell(install)
            self.assertEqual([path.read_bytes() for path in state], before)
            self.assertNotEqual(shell(initialize, check=False).returncode, 0)
            self.assertEqual([path.read_bytes() for path in state], before)


if __name__ == "__main__":
    unittest.main()

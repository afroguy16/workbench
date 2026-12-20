"""Automated tests for the reusable isolated self-hosted runner kit.

Author: Dapo (Antigravity Agent) · Driver: Jonathan
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KIT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = KIT_DIR.parents[1]
sys.path.insert(0, str(KIT_DIR))

import healthcheck  # noqa: E402
import runner_supervisor  # noqa: E402


class RunnerConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.example_env = runner_supervisor.parse_env_file(KIT_DIR / "runner.env.example")

    def test_example_env_validates(self) -> None:
        cfg = runner_supervisor.validate_config(self.example_env)
        self.assertEqual(cfg.repository, "example-org/example-repo")
        self.assertEqual(cfg.runner_arch, "arm64")
        self.assertEqual(cfg.runner_network, "gha_runner_net")
        self.assertEqual(cfg.pids_limit, 256)
        self.assertGreaterEqual(cfg.min_free_disk_mib, 512)
        self.assertEqual(
            runner_supervisor.build_jit_labels(cfg),
            ["self-hosted", "linux", "arm64", "example-repo-isolated"],
        )

    def test_rejects_default_or_host_docker_network(self) -> None:
        for forbidden in ("host", "bridge", "none"):
            env = dict(self.example_env)
            env["RUNNER_NETWORK"] = forbidden
            with self.assertRaises(ValueError):
                runner_supervisor.validate_config(env)

    def test_rejects_swap_smaller_than_memory(self) -> None:
        env = dict(self.example_env)
        env["MEMORY_LIMIT"] = "1280m"
        env["MEMORY_SWAP_LIMIT"] = "1024m"
        with self.assertRaises(ValueError):
            runner_supervisor.validate_config(env)

    def test_rejects_missing_required_fields(self) -> None:
        for key in ("REPO_OWNER", "REPO_NAME", "RUNNER_LABELS", "GITHUB_TOKEN_FILE"):
            env = dict(self.example_env)
            env[key] = ""
            with self.assertRaises(ValueError):
                runner_supervisor.validate_config(env)

    def test_docker_run_command_is_hardened_and_secret_free(self) -> None:
        cfg = runner_supervisor.validate_config(self.example_env)
        cmd = runner_supervisor.build_docker_run_cmd(
            cfg,
            container_name="gha-example-repo-1234abcd",
            work_volume_name="gha-work-example-repo-1234abcd",
        )
        self.assertIn("--rm", cmd)
        self.assertIn("--read-only", cmd)
        self.assertIn("--cap-drop=ALL", cmd)
        self.assertIn("--security-opt=no-new-privileges:true", cmd)
        self.assertIn("10001:10001", cmd)
        self.assertIn("--network", cmd)
        self.assertIn("gha_runner_net", cmd)
        self.assertIn("ENCODED_JIT_CONFIG", cmd)

        joined = " ".join(cmd)
        self.assertNotIn("docker.sock", joined)
        self.assertNotIn("--privileged", joined)
        self.assertNotIn("-v", cmd)
        self.assertNotIn("--volume", cmd)
        # Secret must be forwarded by env name only, never as KEY=VALUE in argv.
        self.assertFalse(any(arg.startswith("ENCODED_JIT_CONFIG=") for arg in cmd))

    def test_disk_headroom_circuit_breaker(self) -> None:
        with mock.patch("runner_supervisor.shutil.disk_usage") as mocked:
            mocked.return_value = mock.Mock(free=2048 * 1024 * 1024)
            ok, free_mib = runner_supervisor.check_disk_headroom("/", 3072)
            self.assertFalse(ok)
            self.assertEqual(free_mib, 2048)

            mocked.return_value = mock.Mock(free=4096 * 1024 * 1024)
            ok, free_mib = runner_supervisor.check_disk_headroom("/", 3072)
            self.assertTrue(ok)
            self.assertEqual(free_mib, 4096)

    def test_token_permission_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            token_path = Path(tmpdir) / "token"
            token_path.write_text("dummy-token-value\n", encoding="utf-8")
            os.chmod(token_path, stat.S_IRUSR | stat.S_IWUSR | stat.S_IROTH)
            with self.assertRaises(PermissionError):
                runner_supervisor.read_token(str(token_path), strict_perms=True)

            os.chmod(token_path, stat.S_IRUSR | stat.S_IWUSR)
            self.assertEqual(
                runner_supervisor.read_token(str(token_path), strict_perms=True),
                "dummy-token-value",
            )


class EgressFenceTests(unittest.TestCase):
    def test_dry_run_generates_forward_and_input_fences(self) -> None:
        script = KIT_DIR / "egress-fence.sh"
        proc = subprocess.run(
            ["bash", str(script), "apply", "--network", "gha_runner_net", "--subnet", "172.30.0.0/24", "--dry-run"],
            capture_output=True,
            text=True,
            check=True,
        )
        out = proc.stdout
        self.assertIn("com.docker.network.bridge.enable_icc=false", out)
        self.assertIn("DOCKER-USER", out)
        self.assertIn("INPUT", out)
        for blocked in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16"):
            self.assertIn(blocked, out)
        self.assertIn("--dport 443", out)
        self.assertIn("--dport 53", out)


class HealthcheckTests(unittest.TestCase):
    def test_health_evaluation_and_no_secret_fields(self) -> None:
        report = healthcheck.evaluate_health(
            repository="example-org/example-repo",
            disk_ok=True,
            free_mib=5120,
            min_free_disk_mib=3072,
            containers=[{"name": "gha-example-repo-aaaa", "status": "Up 2 minutes", "image": "workbench-gha-runner:latest"}],
            systemd_state="active",
            github_state={"ok": True, "total_count": 1, "online_count": 1, "runners": [{"status": "online"}]},
        )
        self.assertEqual(report["status"], "healthy")
        self.assertTrue(report["concurrency_within_limit"])
        serialized = json.dumps(report)
        self.assertNotIn("token", serialized.lower())

        offline_github = healthcheck.evaluate_health(
            repository="example-org/example-repo",
            disk_ok=True,
            free_mib=5120,
            min_free_disk_mib=3072,
            containers=[],
            systemd_state="active",
            github_state={"ok": True, "total_count": 1, "online_count": 0, "runners": [{"status": "offline"}]},
        )
        self.assertEqual(offline_github["status"], "degraded")

        degraded = healthcheck.evaluate_health(
            repository="example-org/example-repo",
            disk_ok=False,
            free_mib=1024,
            min_free_disk_mib=3072,
            containers=[],
            systemd_state="active",
        )
        self.assertEqual(degraded["status"], "degraded")


class HygieneTests(unittest.TestCase):
    def test_dockerfile_pins_checksums_and_runs_non_root(self) -> None:
        content = (KIT_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("RUNNER_SHA256_X64=", content)
        self.assertIn("RUNNER_SHA256_ARM64=", content)
        self.assertIn("sha256sum -c -", content)
        self.assertIn("USER 10001:10001", content)

    def test_entrypoint_uses_env_jitconfig_without_cli_argument(self) -> None:
        entry = (KIT_DIR / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("ACTIONS_RUNNER_INPUT_JITCONFIG", entry)
        self.assertIn("unset ENCODED_JIT_CONFIG", entry)
        self.assertIn("exec /runner/bin/Runner.Listener run", entry)
        self.assertNotIn("--jitconfig", entry)

    def test_guide_follows_workbench_style_and_has_no_em_dash(self) -> None:
        guide = (REPO_ROOT / "docs" / "self-hosted-runners.md").read_text(encoding="utf-8")
        self.assertNotIn("\u2014", guide)
        self.assertIn("Author: Dapo (Antigravity Agent) · Driver: Jonathan", guide)

    def test_runner_skill_frontmatter_links_and_workflow_are_valid(self) -> None:
        skill_path = REPO_ROOT / "skills" / "self-hosted-runners" / "SKILL.md"
        self.assertTrue(skill_path.is_file(), "Missing skills/self-hosted-runners/SKILL.md")
        content = skill_path.read_text(encoding="utf-8")
        self.assertNotIn("\u2014", content)
        self.assertIn("Author: Dapo (Antigravity Agent) · Driver: Jonathan", content)
        self.assertTrue(content.startswith("---\nname: self-hosted-runners\ndescription: "))

        def heading_slugs(md_path: Path) -> set[str]:
            slugs: set[str] = set()
            for line in md_path.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
                if not m:
                    continue
                raw = m.group(1).lower()
                raw = re.sub(r"[^a-z0-9\s-]", "", raw)
                slug = re.sub(r"\s+", "-", raw.strip())
                slugs.add(slug)
            return slugs

        links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", content)
        self.assertGreaterEqual(len(links), 10)
        linked_files: set[Path] = set()
        for target in links:
            if target.startswith(("http://", "https://")):
                continue
            rel_path, _, anchor = target.partition("#")
            resolved = (skill_path.parent / rel_path).resolve()
            self.assertTrue(resolved.is_file(), f"Broken link target in SKILL.md: {target}")
            linked_files.add(resolved)
            if anchor:
                self.assertIn(
                    anchor,
                    heading_slugs(resolved),
                    f"Broken anchor #{anchor} in {resolved.relative_to(REPO_ROOT)}",
                )

        self.assertIn((REPO_ROOT / "docs" / "self-hosted-runners.md").resolve(), linked_files)
        self.assertIn((REPO_ROOT / "runners" / "self-hosted" / "README.md").resolve(), linked_files)
        for required_anchor in (
            "#21-execution-boundary",
            "#22-eligible-and-excluded-jobs",
            "#31-host-requirements",
            "#32-repository-scoped-credential",
            "#33-runner-labels-and-resource-limits",
            "#34-build-and-install",
            "#35-cleanup-and-decommissioning",
            "#41-workflow-configuration",
            "#42-verification-checklist",
            "#51-availability-monitoring",
            "#52-concurrency-and-backpressure",
            "#53-failure-recovery",
            "#54-rollback-to-github-hosted-runners",
            "#6-measuring-before-and-after-usage",
            "#7-automated-configuration-checks",
        ):
            self.assertIn(required_anchor, content, f"SKILL.md missing link to {required_anchor}")
        # Credential lifecycle stays owner-only per policies/secrets-and-keys.md.
        self.assertNotIn("revoke and delete", content.lower())
        self.assertIn("credential owner", content.lower())


if __name__ == "__main__":
    unittest.main()

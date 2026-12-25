"""Unit tests for reusable break-glass routing engine and separate deploy runner (#98).

Author: Tari (Antigravity Agent) · Driver: Jonathan
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

KIT_DIR = Path(__file__).resolve().parents[1]
if str(KIT_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_DIR))

import break_glass_routing as bgr  # noqa: E402
import runner_supervisor  # noqa: E402


class _MutableClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, minutes: int) -> None:
        self.now = self.now + timedelta(minutes=minutes)


class BreakGlassRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "routing.sqlite3"
        self.clock = _MutableClock(datetime(2026, 12, 25, 18, 0, 0, tzinfo=timezone.utc))
        self.calls: list[dict] = []
        self.gh_state = {
            "var_status": 204,
            "runners": [
                {
                    "name": "isolated-01",
                    "status": "online",
                    "labels": [
                        {"name": "self-hosted"},
                        {"name": "linux"},
                        {"name": "arm64"},
                        {"name": "example-repo-isolated"},
                    ],
                },
                {
                    "name": "deploy-01",
                    "status": "online",
                    "labels": [
                        {"name": "self-hosted"},
                        {"name": "linux"},
                        {"name": "arm64"},
                        {"name": "example-repo-deploy"},
                    ],
                },
                {
                    "name": "bg-01",
                    "status": "online",
                    "labels": [
                        {"name": "self-hosted"},
                        {"name": "linux"},
                        {"name": "arm64"},
                        {"name": "example-repo-break-glass"},
                    ],
                },
            ],
        }
        self.catalog = {
            "CI": bgr.WorkflowPolicySpec(
                workflow_file="ci.yml",
                job_class="read_only_ci",
                allows_untrusted_pr=True,
                requires_pr_context=True,
            ),
            "Deploy Dev": bgr.WorkflowPolicySpec(
                workflow_file="deploy-dev.yml",
                job_class="deployment",
                uses_deploy_secrets=True,
                allows_untrusted_pr=False,
                requires_pr_context=False,
                allow_break_glass_deploy=True,
                allowed_refs=("dev",),
            ),
            "Deploy Prod": bgr.WorkflowPolicySpec(
                workflow_file="deploy-prod.yml",
                job_class="deployment",
                uses_deploy_secrets=True,
                allows_untrusted_pr=False,
                requires_pr_context=False,
                allow_break_glass_deploy=False,
                allowed_refs=("main",),
            ),
        }

        def _http_call(method, url, _headers, body):
            self.calls.append({"method": method, "url": url, "body": body})
            if "/actions/runners" in url:
                return 200, {"runners": self.gh_state["runners"]}
            if "/actions/variables" in url:
                return self.gh_state["var_status"], {}
            if url.endswith("/pulls/101"):
                return 200, {
                    "number": 101,
                    "author_association": "CONTRIBUTOR",
                    "head": {"repo": {"fork": True, "full_name": "external/example-repo"}},
                    "base": {"repo": {"full_name": "example-org/example-repo"}},
                }
            if url.endswith("/pulls/102"):
                return 200, {
                    "number": 102,
                    "author_association": "COLLABORATOR",
                    "head": {"repo": {"fork": False, "full_name": "example-org/example-repo"}},
                    "base": {"repo": {"full_name": "example-org/example-repo"}},
                }
            if url.endswith("/actions/runs/9010"):
                return 200, {
                    "id": 9010,
                    "path": ".github/workflows/deploy-dev.yml",
                    "event": "push",
                    "head_branch": "dev",
                    "pull_requests": [],
                }
            if url.endswith("/actions/runs/9011"):
                return 200, {
                    "id": 9011,
                    "path": ".github/workflows/deploy-dev.yml",
                    "event": "pull_request",
                    "head_branch": "feat/pr",
                    "pull_requests": [{"number": 102}],
                }
            return 204, {}

        self.client = bgr.GitHubActionsRoutingClient(
            repo="example-org/example-repo",
            token="test-token",
            http_call=_http_call,
        )
        self.engine = bgr.BreakGlassRoutingEngine(
            self.db_path,
            workflow_catalog=self.catalog,
            allowlist=("Deploy Dev",),
            github_client=self.client,
            isolated_labels=("self-hosted", "linux", "arm64", "example-repo-isolated"),
            break_glass_labels=("self-hosted", "linux", "arm64", "example-repo-break-glass"),
            deploy_labels=("self-hosted", "linux", "arm64", "example-repo-deploy"),
            now_fn=self.clock,
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_deploy_env_example_is_valid_and_distinct_from_isolated(self) -> None:
        iso_cfg = runner_supervisor.validate_config(
            runner_supervisor.parse_env_file(KIT_DIR / "runner.env.example")
        )
        dep_cfg = runner_supervisor.validate_config(
            runner_supervisor.parse_env_file(KIT_DIR / "deploy.runner.env.example")
        )
        self.assertNotEqual(iso_cfg.runner_labels, dep_cfg.runner_labels)
        self.assertNotEqual(iso_cfg.runner_network, dep_cfg.runner_network)
        self.assertNotEqual(iso_cfg.runner_subnet, dep_cfg.runner_subnet)
        self.assertNotEqual(iso_cfg.github_token_file, dep_cfg.github_token_file)
        self.assertNotEqual(iso_cfg.runner_name_prefix, dep_cfg.runner_name_prefix)
        self.assertEqual(
            runner_supervisor.build_jit_labels(dep_cfg),
            ["self-hosted", "linux", "arm64", "example-repo-deploy"],
        )

    def test_hosted_default_enabled_deploy_routing_and_pr_rejection(self) -> None:
        # Hosted default when toggle is off
        strict_dev = self.engine.resolve_dispatch(actor="ops", workflow="Deploy Dev", dispatch_ref="dev")
        self.assertTrue(strict_dev["allowed"])
        self.assertEqual(strict_dev["selected_runner_class"], "github_hosted")
        self.assertEqual(strict_dev["runs_on"], ["ubuntu-latest"])

        # Enable break-glass -> routes Deploy Dev to separate example-repo-deploy
        self.engine.enable_break_glass(
            actor="ops",
            confirmed=True,
            confirmation_phrase=bgr.BREAK_GLASS_CONFIRMATION_PHRASE,
            reason="Hosted minutes exhausted",
            duration_minutes=15,
        )
        bg_push = self.engine.resolve_dispatch(
            actor="ops", workflow="Deploy Dev", run_id=9010, dispatch_ref="dev"
        )
        self.assertTrue(bg_push["allowed"])
        self.assertEqual(bg_push["selected_runner_class"], "break_glass_self_hosted")
        self.assertEqual(bg_push["runs_on"], ["self-hosted", "linux", "arm64", "example-repo-deploy"])

        # Dev-only manual dispatch
        bg_dispatch = self.engine.resolve_dispatch(
            actor="ops", workflow="Deploy Dev", dispatch=True, dispatch_ref="dev"
        )
        self.assertTrue(bg_dispatch["allowed"])
        self.assertEqual(
            self.calls[-1]["body"]["inputs"]["runs_on"],
            json.dumps(["self-hosted", "linux", "arm64", "example-repo-deploy"]),
        )
        with self.assertRaises(ValueError):
            self.engine.resolve_dispatch(actor="ops", workflow="Deploy Dev", dispatch_ref="main")

        # PR and isolated-runner rejections
        self.assertFalse(
            self.engine.resolve_dispatch(actor="ops", workflow="Deploy Dev", pr_number=102)["allowed"]
        )
        self.assertFalse(
            self.engine.resolve_dispatch(actor="ops", workflow="Deploy Dev", run_id=9011)["allowed"]
        )
        self.assertFalse(
            self.engine.resolve_dispatch(
                actor="ops",
                workflow="Deploy Dev",
                requested_runner_class=bgr.ISOLATED_RUNNER_CLASS,
            )["allowed"]
        )

        # Deploy Prod remains hosted in break-glass mode
        prod = self.engine.resolve_dispatch(actor="ops", workflow="Deploy Prod", dispatch_ref="main")
        self.assertTrue(prod["allowed"])
        self.assertEqual(prod["selected_runner_class"], "github_hosted")
        self.assertFalse(
            self.engine.resolve_dispatch(
                actor="ops",
                workflow="Deploy Prod",
                dispatch_ref="main",
                requested_runner_class=bgr.BREAK_GLASS_RUNNER_CLASS,
            )["allowed"]
        )

    def test_fail_closed_when_deploy_runner_missing_or_shared_with_isolated(self) -> None:
        # Remove deploy-01 runner -> enable_break_glass fails closed
        self.gh_state["runners"] = [r for r in self.gh_state["runners"] if r["name"] != "deploy-01"]
        with self.assertRaises(LookupError):
            self.engine.enable_break_glass(
                actor="ops",
                confirmed=True,
                confirmation_phrase=bgr.BREAK_GLASS_CONFIRMATION_PHRASE,
                reason="Missing deploy runner",
                duration_minutes=15,
            )
        self.assertEqual(self.engine.get_state()["effective_mode"], "strict")

    def test_generated_contract_is_fail_closed_and_enforces_event_ref_guards(self) -> None:
        contract = self.engine.get_workflow_integration_contract()
        self.assertNotIn("inputs.runs_on != ''", contract["runs_on_expression"])
        self.assertNotIn("BREAK_GLASS_RUNNER_LABELS", contract["runs_on_expression"])
        self.assertIn("vars.BREAK_GLASS_RUNNER_ENABLED == 'true'", contract["runs_on_expression"])
        self.assertIn("github.event_name == 'push' || github.event_name == 'workflow_dispatch'", contract["runs_on_expression"])
        for bad_general_event in ("pull_request", "pull_request_target", "workflow_run"):
            self.assertEqual(
                bgr.evaluate_workflow_runs_on_expression(
                    event_name=bad_general_event,
                    break_glass_var_enabled=True,
                    break_glass_labels=["self-hosted", "linux", "arm64", "example-repo-break-glass"],
                    ref="refs/heads/dev",
                    allowed_refs=("dev", "main"),
                    is_deploy=False,
                ),
                "ubuntu-latest",
            )
        self.assertIn("github.event_name == 'push' || github.event_name == 'workflow_dispatch'", contract["deploy_job_if_expression"])
        self.assertIn("github.ref == 'refs/heads/dev'", contract["deploy_job_if_expression"])
        self.assertIn("github.event_name == 'push' || github.event_name == 'workflow_dispatch'", contract["deploy_dev_runs_on_expression"])
        self.assertIn("github.ref == 'refs/heads/dev'", contract["deploy_dev_runs_on_expression"])

        deploy_labels = ["self-hosted", "linux", "arm64", "example-repo-deploy"]
        # 1. Manual override while toggle is off -> ubuntu-latest
        self.assertEqual(
            bgr.evaluate_workflow_runs_on_expression(
                event_name="workflow_dispatch",
                break_glass_var_enabled=False,
                dispatch_runs_on=deploy_labels,
                break_glass_labels=deploy_labels,
                ref="refs/heads/dev",
                allowed_refs=("dev",),
                is_deploy=True,
            ),
            "ubuntu-latest",
        )
        # 2. Arbitrary labels on manual dispatch while toggle is on -> ubuntu-latest
        self.assertEqual(
            bgr.evaluate_workflow_runs_on_expression(
                event_name="workflow_dispatch",
                break_glass_var_enabled=True,
                dispatch_runs_on=["self-hosted", "linux", "arm64", "example-repo-isolated"],
                break_glass_labels=deploy_labels,
                ref="refs/heads/dev",
                allowed_refs=("dev",),
                is_deploy=True,
            ),
            "ubuntu-latest",
        )
        # 3. Untrusted events (pull_request, pull_request_target) -> guard False and ubuntu-latest
        for bad_event in ("pull_request", "pull_request_target"):
            self.assertFalse(
                bgr.evaluate_deploy_job_if_guard(
                    event_name=bad_event, ref="refs/heads/dev", allowed_refs=("dev",)
                )
            )
            self.assertEqual(
                bgr.evaluate_workflow_runs_on_expression(
                    event_name=bad_event,
                    break_glass_var_enabled=True,
                    break_glass_labels=deploy_labels,
                    ref="refs/heads/dev",
                    allowed_refs=("dev",),
                    is_deploy=True,
                ),
                "ubuntu-latest",
            )
        # 4. Disallowed ref (refs/heads/main) -> guard False and ubuntu-latest
        self.assertFalse(
            bgr.evaluate_deploy_job_if_guard(
                event_name="push", ref="refs/heads/main", allowed_refs=("dev",)
            )
        )
        self.assertEqual(
            bgr.evaluate_workflow_runs_on_expression(
                event_name="push",
                break_glass_var_enabled=True,
                break_glass_labels=deploy_labels,
                ref="refs/heads/main",
                allowed_refs=("dev",),
                is_deploy=True,
            ),
            "ubuntu-latest",
        )
        # 5. Valid dev push and valid dev manual dispatch when toggle is on -> deploy_labels
        self.assertTrue(
            bgr.evaluate_deploy_job_if_guard(
                event_name="push", ref="refs/heads/dev", allowed_refs=("dev",)
            )
        )
        self.assertEqual(
            bgr.evaluate_workflow_runs_on_expression(
                event_name="push",
                break_glass_var_enabled=True,
                break_glass_labels=deploy_labels,
                ref="refs/heads/dev",
                allowed_refs=("dev",),
                is_deploy=True,
            ),
            deploy_labels,
        )
        self.assertEqual(
            bgr.evaluate_workflow_runs_on_expression(
                event_name="workflow_dispatch",
                break_glass_var_enabled=True,
                dispatch_runs_on=deploy_labels,
                break_glass_labels=deploy_labels,
                ref="refs/heads/dev",
                allowed_refs=("dev",),
                is_deploy=True,
            ),
            deploy_labels,
        )


if __name__ == "__main__":
    unittest.main()

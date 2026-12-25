"""Repo-agnostic break-glass runner routing and dispatch policy engine (#98).

Author: Tari (Antigravity Agent) · Driver: Jonathan

Pure Python 3 standard-library module designed to be consumed by downstream
private Ops dashboards without embedding private repository names, host paths,
or credentials.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Callable, Dict, Iterable, List, Literal, Optional, Sequence, Tuple
import urllib.error
import urllib.request
import uuid

STRICT_MODE = "strict"
BREAK_GLASS_MODE = "break_glass"
BREAK_GLASS_CONFIRMATION_PHRASE = "ENABLE BREAK-GLASS"

ISOLATED_RUNNER_CLASS = "isolated_self_hosted"
GITHUB_HOSTED_RUNNER_CLASS = "github_hosted"
BREAK_GLASS_RUNNER_CLASS = "break_glass_self_hosted"

GITHUB_HOSTED_LABELS = ["ubuntu-latest"]
BREAK_GLASS_VAR_NAME = "BREAK_GLASS_RUNNER_ENABLED"
TRUSTED_DEPLOY_EVENTS: Tuple[str, ...] = ("push", "workflow_dispatch")
TRUSTED_ALLOWLIST_EVENTS: Tuple[str, ...] = (
    "push",
    "workflow_dispatch",
    "issues",
    "pull_request_review",
    "issue_comment",
)

DEFAULT_BREAK_GLASS_MINUTES = 30
MAX_BREAK_GLASS_MINUTES = 120

HttpCall = Callable[[str, str, Dict[str, str], Optional[Dict[str, Any]]], Tuple[int, Any]]


@dataclass(frozen=True)
class WorkflowPolicySpec:
    """Server-owned routing policy for a single named GitHub Actions workflow."""

    workflow_file: str
    job_class: Literal["read_only_ci", "review_gate", "write_automation", "deployment"]
    uses_deploy_secrets: bool = False
    allows_untrusted_pr: bool = False
    requires_pr_context: bool = False
    allow_break_glass_deploy: bool = False
    allowed_refs: Tuple[str, ...] = ("dev", "main")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        text = raw.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _default_http_call(
    method: str,
    url: str,
    headers: Dict[str, str],
    body: Optional[Dict[str, Any]],
) -> Tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            parsed = {"message": raw}
        return exc.code, parsed
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API request failed: {exc.reason}") from exc


def evaluate_deploy_job_if_guard(
    *,
    event_name: str,
    ref: str,
    allowed_refs: Sequence[str] = ("dev",),
) -> bool:
    """Evaluate the trusted-event and protected-ref guard for a deploy job."""
    if event_name not in {"push", "workflow_dispatch"}:
        return False
    allowed_full_refs = {f"refs/heads/{r}" for r in allowed_refs}
    return ref in allowed_full_refs


def evaluate_workflow_runs_on_expression(
    *,
    event_name: str,
    break_glass_var_enabled: bool,
    dispatch_runs_on: Optional[Sequence[str]] = None,
    break_glass_labels: Optional[Sequence[str]] = None,
    ref: str = "refs/heads/dev",
    allowed_refs: Sequence[str] = ("dev", "main"),
    is_deploy: bool = False,
) -> Any:
    """Mirror the fail-closed GitHub Actions runs-on expression for allowlisted workflows."""
    if not break_glass_var_enabled:
        return "ubuntu-latest"
    if not break_glass_labels:
        raise ValueError("No registered break-glass runner labels configured")
    allowed_full_refs = {f"refs/heads/{r}" for r in allowed_refs}
    if ref not in allowed_full_refs:
        return "ubuntu-latest"
    allowed_events = TRUSTED_DEPLOY_EVENTS if is_deploy else TRUSTED_ALLOWLIST_EVENTS
    if event_name not in allowed_events:
        return "ubuntu-latest"
    expected_labels = list(break_glass_labels)
    if event_name == "workflow_dispatch":
        if dispatch_runs_on is None or list(dispatch_runs_on) != expected_labels:
            return "ubuntu-latest"
        return expected_labels
    return expected_labels


class GitHubActionsRoutingClient:
    """Syncs BREAK_GLASS_RUNNER_ENABLED, verifies separate online runners, and inspects PR/run trust."""

    def __init__(
        self,
        *,
        repo: str = "",
        token: str = "",
        api_base: str = "https://api.github.com",
        http_call: Optional[HttpCall] = None,
    ) -> None:
        self.repo = repo.strip()
        self._token = token.strip()
        self.api_base = api_base.rstrip("/")
        self._http_call: HttpCall = http_call or _default_http_call

    @property
    def is_configured(self) -> bool:
        return bool(self.repo and self._token)

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def verify_registered_runner(
        self,
        *,
        required_labels: Sequence[str],
        forbidden_labels: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Ensure an online registered runner matches required_labels and is separate from forbidden_labels."""
        if not self.is_configured:
            raise RuntimeError("Target repository and GitHub token are required")
        if not required_labels:
            raise ValueError("Required runner labels are not configured")
        url = f"{self.api_base}/repos/{self.repo}/actions/runners"
        status_code, data = self._http_call("GET", url, self._headers(), None)
        if status_code != 200 or not isinstance(data, dict):
            raise RuntimeError(f"GitHub runner inventory check failed with HTTP {status_code}")

        req_set = {lbl.lower() for lbl in required_labels}
        forb_set = {lbl.lower() for lbl in (forbidden_labels or [])}
        for runner in data.get("runners", []):
            if str(runner.get("status", "")).lower() != "online":
                continue
            labels = {str(lbl.get("name", "")).lower() for lbl in runner.get("labels", [])}
            if req_set.issubset(labels):
                if forb_set and forb_set.issubset(labels):
                    continue
                return {"runner_name": runner.get("name"), "labels": sorted(labels)}
        raise LookupError(
            f"No separate online registered runner found for labels {list(required_labels)}"
        )

    def sync_break_glass_var(self, enabled: bool) -> Dict[str, Any]:
        """Update BREAK_GLASS_RUNNER_ENABLED repository variable on GitHub (fail-closed)."""
        if not self.is_configured:
            raise RuntimeError("Target repository and GitHub token are required to sync GitHub routing")
        value = "true" if enabled else "false"
        patch_url = f"{self.api_base}/repos/{self.repo}/actions/variables/{BREAK_GLASS_VAR_NAME}"
        create_url = f"{self.api_base}/repos/{self.repo}/actions/variables"
        status_code, _ = self._http_call(
            "PATCH", patch_url, self._headers(), {"name": BREAK_GLASS_VAR_NAME, "value": value}
        )
        if status_code == 404:
            status_code, _ = self._http_call(
                "POST", create_url, self._headers(), {"name": BREAK_GLASS_VAR_NAME, "value": value}
            )
        if status_code not in (200, 201, 204):
            raise RuntimeError(f"GitHub variable sync failed with HTTP {status_code}")
        return {"synced": True, "repo": self.repo, "variable": BREAK_GLASS_VAR_NAME, "value": value}

    def dispatch_workflow(
        self,
        *,
        workflow_file: str,
        ref: str,
        effective_mode: str,
        selected_runner_class: str,
        runs_on: Sequence[str],
        pr_number: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Trigger workflow_dispatch with server-validated workflow_file, routing inputs, and bound PR."""
        if not self.is_configured:
            raise RuntimeError("Target repository and GitHub token are required to dispatch workflows")
        url = f"{self.api_base}/repos/{self.repo}/actions/workflows/{workflow_file}/dispatches"
        inputs: Dict[str, str] = {
            "routing_mode": effective_mode,
            "selected_runner_class": selected_runner_class,
            "runs_on": json.dumps(list(runs_on)),
        }
        if pr_number is not None:
            inputs["pr_number"] = str(pr_number)
        status_code, _ = self._http_call("POST", url, self._headers(), {"ref": ref, "inputs": inputs})
        if status_code not in (200, 201, 204):
            raise RuntimeError(f"GitHub workflow dispatch failed with HTTP {status_code}")
        return {
            "dispatched": True,
            "repo": self.repo,
            "workflow_file": workflow_file,
            "ref": ref,
            "pr_number": pr_number,
        }

    def inspect_pull_request(self, pr_number: int) -> Dict[str, Any]:
        """Derive PR trust authoritatively from GitHub pull request metadata."""
        if not self.is_configured:
            raise RuntimeError("Target repository and GitHub token are required to verify PR trust")
        url = f"{self.api_base}/repos/{self.repo}/pulls/{pr_number}"
        status_code, pr_data = self._http_call("GET", url, self._headers(), None)
        if status_code != 200 or not isinstance(pr_data, dict):
            raise RuntimeError(f"GitHub PR trust lookup failed with HTTP {status_code}")

        head_repo = (pr_data.get("head") or {}).get("repo")
        base_repo = (pr_data.get("base") or {}).get("repo")
        is_fork = not isinstance(head_repo, dict) or bool(head_repo.get("fork", True))
        head_full_name = head_repo.get("full_name") if isinstance(head_repo, dict) else None
        base_full_name = base_repo.get("full_name") if isinstance(base_repo, dict) else self.repo
        same_repo = bool(head_full_name and head_full_name == (base_full_name or self.repo))
        author_association = str(pr_data.get("author_association") or "").upper()
        trusted_association = author_association in {"OWNER", "MEMBER", "COLLABORATOR"}
        is_untrusted_pr = is_fork or (not same_repo) or (not trusted_association)
        return {
            "pr_number": pr_number,
            "is_untrusted_pr": is_untrusted_pr,
            "is_fork": is_fork,
            "same_repo": same_repo,
            "author_association": author_association,
        }

    def inspect_workflow_run(
        self,
        run_id: int,
        *,
        expected_workflow_file: Optional[str] = None,
        require_pr: bool = False,
    ) -> Dict[str, Any]:
        """Derive event and PR trust authoritatively from a GitHub Actions workflow run."""
        if not self.is_configured:
            raise RuntimeError("Target repository and GitHub token are required to verify run trust")
        url = f"{self.api_base}/repos/{self.repo}/actions/runs/{run_id}"
        status_code, run_data = self._http_call("GET", url, self._headers(), None)
        if status_code != 200 or not isinstance(run_data, dict):
            raise RuntimeError(f"GitHub workflow run lookup failed with HTTP {status_code}")

        run_path = str(run_data.get("path") or "").strip()
        if expected_workflow_file is not None:
            allowed_paths = {expected_workflow_file, f".github/workflows/{expected_workflow_file}"}
            if run_path not in allowed_paths:
                raise RuntimeError(
                    f"GitHub workflow run {run_id} belongs to '{run_path or 'unknown'}', "
                    f"expected '{expected_workflow_file}'"
                )

        event = str(run_data.get("event") or "").strip()
        head_branch = str(run_data.get("head_branch") or "").strip()
        pull_requests = run_data.get("pull_requests") or []
        if isinstance(pull_requests, list) and pull_requests and isinstance(pull_requests[0], dict):
            pr_number = pull_requests[0].get("number")
            if pr_number:
                pr_info = self.inspect_pull_request(int(pr_number))
                return {
                    **pr_info,
                    "run_id": run_id,
                    "event": event,
                    "workflow_path": run_path,
                    "head_branch": head_branch,
                }
        if require_pr or event in {"pull_request", "pull_request_target", "pull_request_review", "issue_comment"}:
            raise RuntimeError(
                f"GitHub workflow run {run_id} ({event or 'unknown'}) has no authoritative pull request reference"
            )

        head_repo = run_data.get("head_repository")
        if isinstance(head_repo, dict):
            is_fork = bool(head_repo.get("fork", False))
            same_repo = head_repo.get("full_name") == self.repo
            is_untrusted_pr = is_fork or not same_repo
        else:
            is_untrusted_pr = False
        return {
            "run_id": run_id,
            "event": event,
            "workflow_path": run_path,
            "head_branch": head_branch,
            "is_untrusted_pr": is_untrusted_pr,
        }


class BreakGlassRoutingEngine:
    """Thread-safe SQLite-backed break-glass runner routing and audit engine."""

    def __init__(
        self,
        db_path: Path,
        *,
        workflow_catalog: Dict[str, WorkflowPolicySpec],
        allowlist: Iterable[str],
        github_client: GitHubActionsRoutingClient,
        isolated_labels: Sequence[str] = (),
        break_glass_labels: Sequence[str] = (),
        deploy_labels: Sequence[str] = (),
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._workflow_catalog = dict(workflow_catalog)
        self._allowlist = tuple(allowlist)
        self._github_client = github_client
        self._isolated_labels = list(isolated_labels)
        self._break_glass_labels = list(break_glass_labels)
        self._deploy_labels = list(deploy_labels)
        self._now_fn = now_fn
        self._lock = threading.RLock()
        self._init_and_reset_on_startup()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _revert_to_strict_with_sync(
        self,
        conn: sqlite3.Connection,
        *,
        now_iso: str,
        reason: str,
        actor: str = "system",
        event_type: str = "mode_expired",
    ) -> None:
        sync_status = "synced"
        sync_error: Optional[str] = None
        try:
            self._github_client.sync_break_glass_var(False)
        except RuntimeError as exc:
            sync_status = "reconciliation_required"
            sync_error = str(exc)

        conn.execute(
            """UPDATE runner_routing_state
               SET mode = 'strict', enabled_by = NULL, reason = NULL,
                   enabled_at = NULL, expires_at = NULL,
                   remote_sync_status = ?, last_sync_error = ?, updated_at = ?
               WHERE id = 1""",
            (sync_status, sync_error, now_iso),
        )
        self._append_audit(
            conn,
            event_type=event_type if sync_error is None else "mode_sync_failed",
            actor=actor,
            timestamp_utc=now_iso,
            reason=reason if sync_error is None else f"{reason} (GitHub sync failed: {sync_error})",
            workflow=None,
            selected_runner_class=None,
            effective_mode=STRICT_MODE,
            outcome="reverted_to_strict" if sync_error is None else "reconciliation_required",
        )

    def _init_and_reset_on_startup(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runner_routing_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    mode TEXT NOT NULL CHECK (mode IN ('strict', 'break_glass')),
                    enabled_by TEXT,
                    reason TEXT,
                    enabled_at TEXT,
                    expires_at TEXT,
                    remote_sync_status TEXT NOT NULL DEFAULT 'synced',
                    last_sync_error TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runner_routing_audit (
                    id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    workflow TEXT,
                    selected_runner_class TEXT,
                    effective_mode TEXT NOT NULL,
                    outcome TEXT NOT NULL
                );
                """
            )
            cols = {row[1] for row in conn.execute("PRAGMA table_info(runner_routing_state)")}
            if "remote_sync_status" not in cols:
                conn.execute(
                    "ALTER TABLE runner_routing_state ADD COLUMN remote_sync_status TEXT NOT NULL DEFAULT 'synced'"
                )
            if "last_sync_error" not in cols:
                conn.execute("ALTER TABLE runner_routing_state ADD COLUMN last_sync_error TEXT")

            now_iso = iso_utc(self._now_fn())
            row = conn.execute("SELECT * FROM runner_routing_state WHERE id = 1").fetchone()
            if row is None:
                conn.execute(
                    """INSERT INTO runner_routing_state
                       (id, mode, enabled_by, reason, enabled_at, expires_at,
                        remote_sync_status, last_sync_error, updated_at)
                       VALUES (1, 'strict', NULL, NULL, NULL, NULL, 'synced', NULL, ?)""",
                    (now_iso,),
                )
            elif row["mode"] != STRICT_MODE:
                self._revert_to_strict_with_sync(
                    conn,
                    now_iso=now_iso,
                    reason="Service restart reverted runner routing to strict isolation",
                )

    def _append_audit(
        self,
        conn: sqlite3.Connection,
        *,
        event_type: str,
        actor: str,
        timestamp_utc: str,
        reason: str,
        workflow: Optional[str],
        selected_runner_class: Optional[str],
        effective_mode: str,
        outcome: str,
    ) -> Dict[str, Any]:
        entry_id = f"rra_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """INSERT INTO runner_routing_audit (
                   id, event_type, actor, timestamp_utc, reason, workflow,
                   selected_runner_class, effective_mode, outcome
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                entry_id,
                event_type,
                actor,
                timestamp_utc,
                reason,
                workflow,
                selected_runner_class,
                effective_mode,
                outcome,
            ),
        )
        return {
            "id": entry_id,
            "event_type": event_type,
            "actor": actor,
            "timestamp_utc": timestamp_utc,
            "reason": reason,
            "workflow": workflow,
            "selected_runner_class": selected_runner_class,
            "effective_mode": effective_mode,
            "outcome": outcome,
        }

    def _expire_if_needed(self, conn: sqlite3.Connection, now: datetime) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM runner_routing_state WHERE id = 1").fetchone()
        assert row is not None
        if row["mode"] == BREAK_GLASS_MODE:
            expires_dt = parse_iso_utc(row["expires_at"])
            if expires_dt is None or now >= expires_dt:
                self._revert_to_strict_with_sync(
                    conn,
                    now_iso=iso_utc(now),
                    reason="Break-glass window expired automatically",
                )
                row = conn.execute("SELECT * FROM runner_routing_state WHERE id = 1").fetchone()
                assert row is not None
        return row

    def get_state(self, *, audit_limit: int = 25) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            now = self._now_fn()
            row = self._expire_if_needed(conn, now)
            audit_rows = conn.execute(
                """SELECT id, event_type, actor, timestamp_utc, reason, workflow,
                          selected_runner_class, effective_mode, outcome
                   FROM runner_routing_audit
                   ORDER BY rowid DESC
                   LIMIT ?""",
                (audit_limit,),
            ).fetchall()

            break_glass: Optional[Dict[str, Any]] = None
            if row["mode"] == BREAK_GLASS_MODE:
                expires_dt = parse_iso_utc(row["expires_at"])
                remaining = max(0, int((expires_dt - now).total_seconds())) if expires_dt else 0
                break_glass = {
                    "active": True,
                    "enabled_by": row["enabled_by"],
                    "reason": row["reason"],
                    "enabled_at": row["enabled_at"],
                    "expires_at": row["expires_at"],
                    "remaining_seconds": remaining,
                    "affected_workflows": list(self._allowlist),
                }

            return {
                "effective_mode": row["mode"],
                "default_mode": STRICT_MODE,
                "remote_sync_status": row["remote_sync_status"],
                "reconciliation_required": row["remote_sync_status"] == "reconciliation_required",
                "last_sync_error": row["last_sync_error"],
                "allowlisted_workflows": list(self._allowlist),
                "confirmation_phrase": BREAK_GLASS_CONFIRMATION_PHRASE,
                "configured_runners": {
                    "isolated_labels": list(self._isolated_labels),
                    "break_glass_labels": list(self._break_glass_labels),
                    "deploy_labels": list(self._deploy_labels),
                    "github_sync_configured": self._github_client.is_configured,
                    "target_repo": self._github_client.repo or None,
                },
                "break_glass": break_glass,
                "recent_audit": [dict(r) for r in audit_rows],
            }

    def enable_break_glass(
        self,
        *,
        actor: str,
        confirmed: bool,
        confirmation_phrase: str,
        reason: str,
        duration_minutes: int,
    ) -> Dict[str, Any]:
        if not confirmed or confirmation_phrase.strip() != BREAK_GLASS_CONFIRMATION_PHRASE:
            raise ValueError(
                f"Explicit confirmation and exact phrase '{BREAK_GLASS_CONFIRMATION_PHRASE}' are required"
            )
        clean_reason = reason.strip()
        if len(clean_reason) < 5:
            raise ValueError("A non-empty reason (at least 5 characters) is required")
        if not self._break_glass_labels and not self._deploy_labels:
            raise ValueError("No registered break-glass or deploy runner labels configured")

        with self._lock, self._connect() as conn:
            now = self._now_fn()
            self._expire_if_needed(conn, now)
            now_iso = iso_utc(now)
            expires_iso = iso_utc(now + timedelta(minutes=duration_minutes))

            if self._break_glass_labels:
                self._github_client.verify_registered_runner(
                    required_labels=self._break_glass_labels,
                    forbidden_labels=self._isolated_labels,
                )
            if self._deploy_labels:
                self._github_client.verify_registered_runner(
                    required_labels=self._deploy_labels,
                    forbidden_labels=self._isolated_labels,
                )
            self._github_client.sync_break_glass_var(True)

            conn.execute(
                """UPDATE runner_routing_state
                   SET mode = 'break_glass', enabled_by = ?, reason = ?,
                       enabled_at = ?, expires_at = ?,
                       remote_sync_status = 'synced', last_sync_error = NULL, updated_at = ?
                   WHERE id = 1""",
                (actor, clean_reason, now_iso, expires_iso, now_iso),
            )
            self._append_audit(
                conn,
                event_type="mode_enabled",
                actor=actor,
                timestamp_utc=now_iso,
                reason=clean_reason,
                workflow=", ".join(self._allowlist),
                selected_runner_class=BREAK_GLASS_RUNNER_CLASS,
                effective_mode=BREAK_GLASS_MODE,
                outcome="enabled",
            )
        return self.get_state()

    def disable_break_glass(self, *, actor: str, reason: str) -> Dict[str, Any]:
        clean_reason = reason.strip() or "Operator disabled break-glass mode"
        with self._lock, self._connect() as conn:
            now = self._now_fn()
            now_iso = iso_utc(now)
            self._github_client.sync_break_glass_var(False)
            conn.execute(
                """UPDATE runner_routing_state
                   SET mode = 'strict', enabled_by = NULL, reason = NULL,
                       enabled_at = NULL, expires_at = NULL,
                       remote_sync_status = 'synced', last_sync_error = NULL, updated_at = ?
                   WHERE id = 1""",
                (now_iso,),
            )
            self._append_audit(
                conn,
                event_type="mode_disabled",
                actor=actor,
                timestamp_utc=now_iso,
                reason=clean_reason,
                workflow=None,
                selected_runner_class=None,
                effective_mode=STRICT_MODE,
                outcome="reverted_to_strict",
            )
        return self.get_state()

    def get_workflow_integration_contract(self) -> Dict[str, Any]:
        """Return the exact workflow_dispatch inputs and runs-on contract for allowlisted workflows."""
        if not self._break_glass_labels:
            raise ValueError("No registered break-glass runner labels configured")
        if not self._deploy_labels:
            raise ValueError("No registered deploy runner labels configured")
        bg_labels = list(self._break_glass_labels)
        deploy_labels = list(self._deploy_labels)
        bg_labels_json = json.dumps(bg_labels)
        deploy_labels_json = json.dumps(deploy_labels)

        deploy_specs = [
            spec for spec in self._workflow_catalog.values() if spec.allow_break_glass_deploy
        ]
        deploy_refs: List[str] = []
        for spec in deploy_specs:
            for ref in spec.allowed_refs:
                if ref not in deploy_refs:
                    deploy_refs.append(ref)
        if not deploy_refs:
            deploy_refs = ["dev"]
        deploy_ref_guard = " || ".join(f"github.ref == 'refs/heads/{ref}'" for ref in deploy_refs)
        deploy_event_guard = "(github.event_name == 'push' || github.event_name == 'workflow_dispatch')"
        deploy_job_if_expr = f"{deploy_event_guard} && ({deploy_ref_guard})"

        allowlist_refs: List[str] = []
        for name in self._allowlist:
            spec = self._workflow_catalog.get(name)
            if spec and not spec.allow_break_glass_deploy:
                for ref in spec.allowed_refs:
                    if ref not in allowlist_refs:
                        allowlist_refs.append(ref)
        if not allowlist_refs:
            allowlist_refs = ["dev", "main"]
        allowlist_ref_guard = " || ".join(f"github.ref == 'refs/heads/{ref}'" for ref in allowlist_refs)

        allowlist_event_guard = "(" + " || ".join(f"github.event_name == '{ev}'" for ev in TRUSTED_ALLOWLIST_EVENTS) + ")"
        runs_on_expr = (
            f"${{{{ (vars.{BREAK_GLASS_VAR_NAME} == 'true' && {allowlist_event_guard} && ({allowlist_ref_guard}) && "
            f"((github.event_name == 'workflow_dispatch' && inputs.runs_on == '{bg_labels_json}') "
            f"|| github.event_name != 'workflow_dispatch') && fromJSON('{bg_labels_json}')) "
            "|| 'ubuntu-latest' }}"
        )
        deploy_dev_runs_on_expr = (
            f"${{{{ (vars.{BREAK_GLASS_VAR_NAME} == 'true' && {deploy_event_guard} && ({deploy_ref_guard}) && "
            f"((github.event_name == 'workflow_dispatch' && inputs.runs_on == '{deploy_labels_json}') "
            f"|| github.event_name == 'push') && fromJSON('{deploy_labels_json}')) || 'ubuntu-latest' }}}}"
        )
        return {
            "repo": self._github_client.repo or None,
            "variable_name": BREAK_GLASS_VAR_NAME,
            "break_glass_labels": bg_labels,
            "deploy_labels": deploy_labels,
            "live_target_workflows_integrated": False,
            "runs_on_expression": runs_on_expr,
            "deploy_job_if_expression": deploy_job_if_expr,
            "deploy_dev_runs_on_expression": deploy_dev_runs_on_expr,
            "workflow_dispatch_inputs": {
                "routing_mode": {"required": False, "default": "strict", "type": "string"},
                "selected_runner_class": {"required": False, "default": "github_hosted", "type": "string"},
                "runs_on": {"required": False, "default": "", "type": "string"},
                "pr_number": {"required": False, "default": "", "type": "string"},
            },
            "allowlisted_workflows": [
                {
                    "workflow": name,
                    "workflow_file": self._workflow_catalog[name].workflow_file,
                    "allowed_refs": list(self._workflow_catalog[name].allowed_refs),
                    "allows_untrusted_pr": self._workflow_catalog[name].allows_untrusted_pr,
                    "requires_pr_context": self._workflow_catalog[name].requires_pr_context,
                }
                for name in self._allowlist
                if name in self._workflow_catalog
            ],
        }

    def resolve_dispatch(
        self,
        *,
        actor: str,
        workflow: str,
        run_id: Optional[int] = None,
        pr_number: Optional[int] = None,
        requested_runner_class: Optional[str] = None,
        dispatch: bool = False,
        dispatch_ref: str = "dev",
    ) -> Dict[str, Any]:
        workflow_name = workflow.strip()
        spec = self._workflow_catalog.get(workflow_name)
        if spec is None:
            raise ValueError(f"Unknown or unmanaged workflow: {workflow_name}")
        if dispatch_ref not in spec.allowed_refs:
            raise ValueError(f"Ref '{dispatch_ref}' is not allowed for workflow '{workflow_name}'")

        pr_trust_error: Optional[str] = None
        derived_is_untrusted_pr = False
        pr_trust_source = "protected_branch_ref"
        resolved_pr_number: Optional[int] = pr_number

        if spec.allow_break_glass_deploy and pr_number is not None:
            pr_trust_error = (
                f"{workflow_name} may run only for trusted pushes or manual dispatch on "
                f"{', '.join(spec.allowed_refs)}; never pull requests"
            )
        elif run_id is not None:
            try:
                run_info = self._github_client.inspect_workflow_run(
                    run_id,
                    expected_workflow_file=spec.workflow_file,
                    require_pr=spec.requires_pr_context,
                )
                derived_is_untrusted_pr = bool(run_info["is_untrusted_pr"])
                run_pr = run_info.get("pr_number")
                if spec.allow_break_glass_deploy and (
                    run_info.get("event") not in {"push", "workflow_dispatch"}
                    or run_pr is not None
                    or run_info.get("head_branch") not in spec.allowed_refs
                ):
                    pr_trust_error = (
                        f"{workflow_name} may run only for trusted pushes or manual dispatch on "
                        f"{', '.join(spec.allowed_refs)}; never pull requests"
                    )
                elif pr_number is not None and run_pr is not None and pr_number != int(run_pr):
                    pr_trust_error = (
                        f"Supplied pr_number ({pr_number}) does not match "
                        f"workflow run {run_id} PR ({run_pr})"
                    )
                else:
                    resolved_pr_number = int(run_pr) if run_pr is not None else pr_number
                pr_trust_source = f"github_run:{run_id}"
            except RuntimeError as exc:
                pr_trust_error = f"Authoritative run trust context unavailable: {exc}"
        elif pr_number is not None:
            try:
                pr_info = self._github_client.inspect_pull_request(pr_number)
                derived_is_untrusted_pr = bool(pr_info["is_untrusted_pr"])
                resolved_pr_number = int(pr_info["pr_number"])
                pr_trust_source = f"github_pr:{pr_number}"
            except RuntimeError as exc:
                pr_trust_error = f"Authoritative PR trust context unavailable: {exc}"
        elif spec.requires_pr_context:
            pr_trust_error = (
                f"Authoritative PR or workflow run trust context (pr_number or run_id) is required for '{workflow_name}'"
            )

        with self._lock, self._connect() as conn:
            now = self._now_fn()
            row = self._expire_if_needed(conn, now)
            effective_mode = row["mode"]
            now_iso = iso_utc(now)

            rejection_reason: Optional[str] = pr_trust_error
            selected_class: Optional[str] = None
            selected_labels: List[str] = []

            if rejection_reason is not None:
                pass
            elif derived_is_untrusted_pr and spec.uses_deploy_secrets:
                rejection_reason = "Untrusted pull-request code cannot access deployment secrets"
            elif derived_is_untrusted_pr and not spec.allows_untrusted_pr:
                rejection_reason = f"Workflow '{workflow_name}' does not allow untrusted pull-request code"
            elif spec.allow_break_glass_deploy:
                if requested_runner_class == ISOLATED_RUNNER_CLASS:
                    rejection_reason = f"{workflow_name} cannot run on the isolated PR runner"
                elif effective_mode == BREAK_GLASS_MODE:
                    if not self._deploy_labels:
                        rejection_reason = "No registered deploy runner labels configured"
                    else:
                        selected_class = BREAK_GLASS_RUNNER_CLASS
                        selected_labels = list(self._deploy_labels)
                elif requested_runner_class == BREAK_GLASS_RUNNER_CLASS:
                    rejection_reason = "Break-glass mode is not active"
                else:
                    selected_class = GITHUB_HOSTED_RUNNER_CLASS
                    selected_labels = list(GITHUB_HOSTED_LABELS)
            elif spec.uses_deploy_secrets and requested_runner_class in (
                ISOLATED_RUNNER_CLASS,
                BREAK_GLASS_RUNNER_CLASS,
            ):
                rejection_reason = "Deployment secrets cannot be accessed on self-hosted or break-glass runners"
            elif spec.job_class == "deployment" or spec.uses_deploy_secrets:
                selected_class = GITHUB_HOSTED_RUNNER_CLASS
                selected_labels = list(GITHUB_HOSTED_LABELS)
            elif spec.job_class in ("read_only_ci", "review_gate"):
                if requested_runner_class == BREAK_GLASS_RUNNER_CLASS:
                    rejection_reason = "Read-only CI and review gates must run on the isolated self-hosted runner"
                elif not self._isolated_labels:
                    rejection_reason = "No registered isolated runner labels configured"
                else:
                    selected_class = ISOLATED_RUNNER_CLASS
                    selected_labels = list(self._isolated_labels)
            else:
                in_allowlist = workflow_name in self._allowlist
                if derived_is_untrusted_pr and (
                    requested_runner_class == BREAK_GLASS_RUNNER_CLASS
                    or (effective_mode == BREAK_GLASS_MODE and in_allowlist)
                ):
                    rejection_reason = "Untrusted pull-request code cannot run on break-glass runners"
                elif effective_mode == BREAK_GLASS_MODE and in_allowlist:
                    if not self._break_glass_labels:
                        rejection_reason = "No registered break-glass runner labels configured"
                    else:
                        selected_class = BREAK_GLASS_RUNNER_CLASS
                        selected_labels = list(self._break_glass_labels)
                elif requested_runner_class == BREAK_GLASS_RUNNER_CLASS:
                    rejection_reason = (
                        "Workflow is not in the break-glass allowlist"
                        if effective_mode == BREAK_GLASS_MODE
                        else "Break-glass mode is not active"
                    )
                else:
                    selected_class = GITHUB_HOSTED_RUNNER_CLASS
                    selected_labels = list(GITHUB_HOSTED_LABELS)

            if rejection_reason is not None:
                audit = self._append_audit(
                    conn,
                    event_type="dispatch_rejected",
                    actor=actor,
                    timestamp_utc=now_iso,
                    reason=rejection_reason,
                    workflow=workflow_name,
                    selected_runner_class="rejected",
                    effective_mode=effective_mode,
                    outcome="rejected",
                )
                return {
                    "allowed": False,
                    "workflow": workflow_name,
                    "workflow_file": spec.workflow_file,
                    "effective_mode": effective_mode,
                    "selected_runner_class": None,
                    "runs_on": [],
                    "dispatched": False,
                    "derived_is_untrusted_pr": derived_is_untrusted_pr,
                    "pr_trust_source": pr_trust_source,
                    "reason": rejection_reason,
                    "audit": audit,
                }

            assert selected_class is not None
            dispatched_info: Optional[Dict[str, Any]] = None
            if dispatch:
                dispatched_info = self._github_client.dispatch_workflow(
                    workflow_file=spec.workflow_file,
                    ref=dispatch_ref,
                    effective_mode=effective_mode,
                    selected_runner_class=selected_class,
                    runs_on=selected_labels,
                    pr_number=resolved_pr_number,
                )

            dispatch_reason = (
                "Routed via audited break-glass allowlist"
                if selected_class == BREAK_GLASS_RUNNER_CLASS
                else (
                    "Read-only check routed to isolated self-hosted runner"
                    if selected_class == ISOLATED_RUNNER_CLASS
                    else "Write/deployment workflow routed to GitHub-hosted ubuntu-latest"
                )
            )
            audit = self._append_audit(
                conn,
                event_type="dispatch_resolved",
                actor=actor,
                timestamp_utc=now_iso,
                reason=dispatch_reason,
                workflow=workflow_name,
                selected_runner_class=selected_class,
                effective_mode=effective_mode,
                outcome="allowed",
            )
            return {
                "allowed": True,
                "workflow": workflow_name,
                "workflow_file": spec.workflow_file,
                "effective_mode": effective_mode,
                "selected_runner_class": selected_class,
                "runs_on": selected_labels,
                "dispatched": bool(dispatched_info),
                "dispatch_target": dispatched_info,
                "derived_is_untrusted_pr": derived_is_untrusted_pr,
                "pr_trust_source": pr_trust_source,
                "reason": dispatch_reason,
                "audit": audit,
            }

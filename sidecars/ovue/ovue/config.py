"""Runtime configuration, read once from environment variables."""

from dataclasses import dataclass, field
import json
import os
from typing import Mapping, Optional


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    secret: str
    roster_path: str
    roles_path: str
    projects_dir: str
    brain_dir: str
    ls_address: str
    csrf_token: str
    max_body_bytes: int = 1024 * 1024
    codex_bin: str = "codex"
    inbox_dir: str = os.path.expanduser("~/.gemini/config/ovue/inbox")
    register_me_path: str = ""
    runtime_dir: str = os.path.expanduser("~/.gemini/config/ovue/antigravity-runtime")
    cli_home: str = os.path.expanduser("~/.gemini/antigravity-cli")
    schedules_path: str = os.path.expanduser("~/.gemini/config/ovue/schedules.json")
    task_status_path: str = os.path.expanduser("~/.gemini/config/ovue/task-status.json")
    queue_path: str = ""
    github_webhook_secret: str = field(default="", repr=False)
    github_event_config_path: str = ""
    github_event_state_path: str = os.path.expanduser("~/.gemini/config/ovue/github-event-state.json")
    event_subscriptions_path: str = os.path.expanduser("~/.gemini/config/ovue/event-subscriptions.json")
    subscription_tokens: Mapping[str, str] = field(default_factory=dict, repr=False)

    @property
    def has_language_server(self) -> bool:
        """True when the Antigravity language server can be queried."""
        return bool(self.ls_address and self.csrf_token)

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "Config":
        env = os.environ if env is None else env
        home = lambda p: os.path.expanduser(p)  # noqa: E731
        raw_subscription_tokens = env.get("OVUE_SUBSCRIPTION_TOKENS", "").strip()
        if raw_subscription_tokens:
            try:
                subscription_tokens = json.loads(raw_subscription_tokens)
            except json.JSONDecodeError as exc:
                raise ValueError("OVUE_SUBSCRIPTION_TOKENS must be a JSON object") from exc
            if not isinstance(subscription_tokens, dict):
                raise ValueError("OVUE_SUBSCRIPTION_TOKENS must be a JSON object")
            if any(not isinstance(key, str) or not key.strip() for key in subscription_tokens):
                raise ValueError("OVUE_SUBSCRIPTION_TOKENS keys must be registered target IDs")
            if any(not isinstance(token, str) or len(token) < 32 for token in subscription_tokens.values()):
                raise ValueError("OVUE_SUBSCRIPTION_TOKENS values must be credentials of at least 32 characters")
            if len(set(subscription_tokens.values())) != len(subscription_tokens):
                raise ValueError("Each target must have a unique subscription credential")
        else:
            subscription_tokens = {}
        return cls(
            host=env.get("OVUE_HOST", "127.0.0.1"),
            port=int(env.get("OVUE_PORT", "8787")),
            secret=env.get("OVUE_SECRET", ""),
            roster_path=env.get("OVUE_ROSTER_PATH", home("~/.gemini/config/agents/roster.json")),
            roles_path=env.get("OVUE_ROLES_PATH", home("~/.gemini/config/agents/roles.json")),
            projects_dir=env.get("OVUE_PROJECTS_DIR", home("~/.gemini/config/projects")),
            brain_dir=env.get("OVUE_BRAIN_DIR", home("~/.gemini/antigravity/brain")),
            ls_address=env.get("ANTIGRAVITY_LS_ADDRESS", "").strip(),
            csrf_token=env.get("ANTIGRAVITY_CSRF_TOKEN", "").strip(),
            codex_bin=env.get("OVUE_CODEX_BIN", "codex"),
            inbox_dir=env.get("OVUE_INBOX_DIR", "").strip() or home("~/.gemini/config/ovue/inbox"),
            register_me_path=env.get("OVUE_REGISTER_ME_PATH", "").strip(),
            runtime_dir=env.get("OVUE_RUNTIME_DIR", "").strip() or home("~/.gemini/config/ovue/antigravity-runtime"),
            cli_home=env.get("OVUE_CLI_HOME", "").strip() or home("~/.gemini/antigravity-cli"),
            schedules_path=env.get("OVUE_SCHEDULES_PATH", "").strip() or home("~/.gemini/config/ovue/schedules.json"),
            task_status_path=(
                env.get("OVUE_TASK_STATUS_PATH", "").strip()
                or home("~/.gemini/config/ovue/task-status.json")
            ),
            queue_path=env.get("OVUE_QUEUE_PATH", home("~/.local/state/ovue/queue.sqlite3")),
            github_webhook_secret=env.get("OVUE_GITHUB_WEBHOOK_SECRET", ""),
            github_event_config_path=env.get("OVUE_GITHUB_EVENT_CONFIG", "").strip(),
            github_event_state_path=env.get("OVUE_GITHUB_EVENT_STATE_PATH", "").strip()
            or home("~/.gemini/config/ovue/github-event-state.json"),
            event_subscriptions_path=env.get("OVUE_EVENT_SUBSCRIPTIONS_PATH", "").strip()
            or home("~/.gemini/config/ovue/event-subscriptions.json"),
            subscription_tokens=subscription_tokens,
        )

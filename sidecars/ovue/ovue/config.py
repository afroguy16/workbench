"""Runtime configuration, read once from environment variables."""

from dataclasses import dataclass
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
    queue_path: str = ""

    @property
    def has_language_server(self) -> bool:
        """True when the Antigravity language server can be queried."""
        return bool(self.ls_address and self.csrf_token)

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "Config":
        env = os.environ if env is None else env
        home = lambda p: os.path.expanduser(p)  # noqa: E731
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
            queue_path=env.get("OVUE_QUEUE_PATH", home("~/.local/state/ovue/queue.sqlite3")),
        )

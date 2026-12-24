"""Delivery: the only module that runs the `agentapi` command-line tool."""

from dataclasses import dataclass
import json
import os
import re
import subprocess
from typing import Optional

UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


@dataclass(frozen=True)
class Delivery:
    ok: bool
    conversation_id: Optional[str] = None
    error: Optional[str] = None
    message_id: Optional[str] = None


@dataclass(frozen=True)
class MetadataLookup:
    ok: bool
    metadata: Optional[dict] = None
    error: Optional[str] = None


def _run(args: list, timeout: int, env=None):
    try:
        return subprocess.run(args, check=False, capture_output=True, text=True, timeout=timeout, env=env), None
    except Exception as exc:  # missing binary, timeout, permissions
        return None, "Failed to invoke agentapi"


def _connection_environment(connection):
    env = os.environ.copy()
    # A local runtime credential must never be forwarded through a proxy.
    for key in list(env):
        if key.lower() in ("http_proxy", "https_proxy", "all_proxy"):
            del env[key]
    env["ANTIGRAVITY_LS_ADDRESS"] = connection.address
    env["ANTIGRAVITY_CSRF_TOKEN"] = connection.token
    return env


def _conversation_id(stdout: str) -> Optional[str]:
    try:
        created = json.loads(stdout).get("response", {}).get("newConversation", {})
        if isinstance(created, dict) and created.get("conversationId"):
            return created["conversationId"]
    except (json.JSONDecodeError, AttributeError):
        pass
    match = UUID_RE.search(stdout or "")
    return match.group(0) if match else None


def new_conversation(prompt: str, timeout: int = 30) -> Delivery:
    result, error = _run(["agentapi", "new-conversation", "--", prompt], timeout)
    if result is None:
        return Delivery(ok=False, error=error)
    cid = _conversation_id(result.stdout)
    if result.returncode == 0:
        return Delivery(ok=True, conversation_id=cid)
    return Delivery(ok=False, conversation_id=cid,
                    error=result.stderr.strip() or result.stdout.strip() or "agentapi failed")


def get_conversation_metadata(conversation_id: str, connection, timeout: int = 5) -> MetadataLookup:
    """Fetch metadata through the CLI's supported command with local credentials."""
    result, error = _run(
        [connection.executable, "get-conversation-metadata", conversation_id],
        timeout, _connection_environment(connection),
    )
    if result is None:
        return MetadataLookup(ok=False, error=error)
    if result.returncode != 0:
        return MetadataLookup(ok=False, error="agentapi metadata lookup failed")
    try:
        metadata = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError):
        return MetadataLookup(ok=False, error="agentapi metadata response was invalid")
    if not isinstance(metadata, dict) or not metadata:
        return MetadataLookup(ok=False, error="agentapi metadata response was invalid")
    return MetadataLookup(ok=True, metadata=metadata)


def send_message(conversation_id: str, prompt: str, timeout: int = 30, connection=None) -> Delivery:
    executable = connection.executable if connection else "agentapi"
    env = _connection_environment(connection) if connection else None
    result, error = _run([executable, "send-message", conversation_id, "--", prompt], timeout, env)
    if result is None:
        return Delivery(ok=False, conversation_id=conversation_id, error=error)
    if result.returncode == 0:
        return Delivery(ok=True, conversation_id=conversation_id)
    return Delivery(ok=False, conversation_id=conversation_id,
                    error="agentapi delivery failed; check the runtime connection" if connection
                    else result.stderr.strip() or result.stdout.strip() or "agentapi failed")

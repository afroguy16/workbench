"""Delivery: the only module that runs the `agentapi` command-line tool."""

from dataclasses import dataclass
import json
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


def _run(args: list, timeout: int):
    try:
        return subprocess.run(args, check=False, capture_output=True, text=True, timeout=timeout), None
    except Exception as exc:  # missing binary, timeout, permissions
        return None, f"Failed to invoke agentapi: {exc}"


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


def send_message(conversation_id: str, prompt: str, timeout: int = 30) -> Delivery:
    result, error = _run(["agentapi", "send-message", conversation_id, "--", prompt], timeout)
    if result is None:
        return Delivery(ok=False, conversation_id=conversation_id, error=error)
    if result.returncode == 0:
        return Delivery(ok=True, conversation_id=conversation_id)
    return Delivery(ok=False, conversation_id=conversation_id,
                    error=result.stderr.strip() or result.stdout.strip() or "agentapi failed")

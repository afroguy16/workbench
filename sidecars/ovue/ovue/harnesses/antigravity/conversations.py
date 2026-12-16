"""Reading conversation state: does it exist, what is it doing, what did it last say."""

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from ...config import Config


def get_meta(conversation_id: str, config: Config) -> Optional[dict]:
    """Ask the Antigravity language server about a conversation."""
    if not config.has_language_server:
        return None
    request = urllib.request.Request(
        f"http://{config.ls_address}/product.v1.ConversationService/GetConversation",
        data=json.dumps({"conversationId": conversation_id}).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": config.csrf_token,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError):
        return None


def latest_reply(conversation_id: str, config: Config) -> Optional[dict]:
    """Last agent reply, read from the conversation transcript."""
    path = os.path.join(config.brain_dir, conversation_id, ".system_generated", "logs", "transcript.jsonl")
    if not os.path.isfile(path):
        return None
    latest = None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("type") == "PLANNER_RESPONSE" and entry.get("content"):
                    latest = {
                        "content": entry["content"],
                        "status": entry.get("status"),
                        "created_at": entry.get("created_at"),
                    }
    except OSError:
        return None
    return latest


def exists(conversation_id: str, config: Config) -> bool:
    """Prefer the language server; fall back to the transcript folder."""
    if config.has_language_server:
        return get_meta(conversation_id, config) is not None
    return os.path.isdir(os.path.join(config.brain_dir, conversation_id))


def status(conversation_id: str, config: Config) -> Optional[dict]:
    """Run state, summary and latest reply, or `None` when nothing is known."""
    meta = get_meta(conversation_id, config)
    reply = latest_reply(conversation_id, config)
    if meta is None and reply is None:
        return None
    conversation = meta.get("conversation", meta) if isinstance(meta, dict) else {}
    state = conversation.get("state", {})
    return {
        "ok": True,
        "conversation_id": conversation_id,
        "project_id": conversation.get("metadata", {}).get("projectId"),
        "run_state": state.get("runState"),
        "summary": state.get("summary"),
        "update_time": state.get("updateTime"),
        "latest_reply": reply["content"] if reply else None,
        "latest_reply_status": reply["status"] if reply else None,
        "latest_reply_at": reply["created_at"] if reply else None,
    }

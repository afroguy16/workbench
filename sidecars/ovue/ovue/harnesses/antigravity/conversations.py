"""Reading conversation state: does it exist, what is it doing, what did it last say."""

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from ... import runtime
from ...config import Config


def get_meta(conversation_id: str, config: Config, connection=None) -> Optional[dict]:
    """Ask the resolved Antigravity runtime about this conversation."""
    connection = connection or runtime.resolve(conversation_id, config)
    if not connection.cli and not config.has_language_server:
        return None
    try:
        return runtime.conversation_meta(conversation_id, connection)
    except runtime.RuntimeUnavailable:
        if connection.cli:
            raise
        return None


def latest_reply(conversation_id: str, config: Config, connection=None) -> Optional[dict]:
    """Last agent reply, read from the conversation transcript."""
    connection = connection or runtime.resolve(conversation_id, config)
    path = os.path.join(connection.brain_dir, conversation_id, ".system_generated", "logs", "transcript.jsonl")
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


def exists(conversation_id: str, config: Config, connection=None) -> bool:
    """Prefer the language server; fall back to the transcript folder."""
    connection = connection or runtime.resolve(conversation_id, config)
    if connection.cli or config.has_language_server:
        return get_meta(conversation_id, config, connection) is not None
    return os.path.isdir(os.path.join(config.brain_dir, conversation_id))


def status(conversation_id: str, config: Config) -> Optional[dict]:
    """Run state, summary and latest reply, or `None` when nothing is known."""
    connection = runtime.resolve(conversation_id, config)
    meta = get_meta(conversation_id, config, connection)
    reply = latest_reply(conversation_id, config, connection)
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

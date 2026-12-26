"""Choose the supported status implementation for a registered conversation."""

from .. import antigravity_remote, runtime
from ..config import Config
from ..harnesses.antigravity import conversations
from ..registry.identity import Registry, is_valid_id, registered_agent, target_harness


def valid_conversation_id(conversation_id: str) -> bool:
    return is_valid_id(conversation_id)


def get_status(conversation_id: str, registry: Registry, config: Config) -> tuple:
    try:
        agent = registered_agent(registry, conversation_id)
        harness = target_harness(agent)
    except ValueError as exc:
        return 409, {"ok": False, "error": str(exc)}
    if harness == "codex":
        return 501, {
            "ok": False, "conversation_id": conversation_id, "harness": "codex",
            "status_supported": False, "run_state": None, "latest_reply": None,
            "error": "Codex conversation status and latest reply are not supported",
        }
    if harness == "antigravity-remote":
        if not antigravity_remote.is_valid_conversation_id(conversation_id):
            return 409, {"ok": False, "error": "Antigravity remote conversation_id must be a UUID"}
        try:
            pending = antigravity_remote.pending_count(conversation_id, config.inbox_dir)
        except antigravity_remote.InboxError as exc:
            return 500, {"ok": False, "error": str(exc)}
        return 501, {
            "ok": False, "conversation_id": conversation_id, "harness": "antigravity-remote",
            "status_supported": False, "run_state": None, "latest_reply": None,
            "pending_inbox_count": pending,
            "error": "Antigravity remote conversation status and latest reply are not supported",
        }
    try:
        found = conversations.status(conversation_id, config)
    except runtime.RuntimeUnavailable as exc:
        return 503, {"ok": False, "error": str(exc)}
    if found is None:
        return 404, {"ok": False, "error": "Conversation not found"}
    return 200, found

"""Choose the supported status implementation for a registered conversation."""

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
    found = conversations.status(conversation_id, config)
    if found is None:
        return 404, {"ok": False, "error": "Conversation not found"}
    return 200, found

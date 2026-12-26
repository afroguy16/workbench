"""Orchestrate remote inbox reads and acknowledgements for registered agents."""

from .. import antigravity_remote
from ..config import Config
from ..registry.identity import (
    Registry,
    find_registered_agent,
    is_valid_id,
    resolve_handle,
    target_harness,
)

MAX_WAIT_SECONDS = antigravity_remote.MAX_WAIT_SECONDS
is_valid_message_id = antigravity_remote.is_valid_message_id


def resolve_inbox_target(raw_recipient: str, registry: Registry):
    """Resolve and validate an antigravity-remote inbox recipient."""
    recipient = raw_recipient.strip()
    if not recipient:
        return None, (400, {"ok": False, "error": "Invalid recipient"})
    if recipient.startswith("@"):
        try:
            cid = resolve_handle(recipient, registry.agent_handles, "recipient")
        except ValueError:
            return None, (404, {"ok": False, "error": "Unknown inbox recipient"})
    else:
        if not is_valid_id(recipient):
            return None, (400, {"ok": False, "error": "Invalid recipient"})
        cid = recipient
    try:
        agent = find_registered_agent(registry, cid)
    except ValueError as exc:
        return None, (409, {"ok": False, "error": str(exc)})
    if agent is None:
        return None, (404, {"ok": False, "error": "Unknown inbox recipient"})
    try:
        harness = target_harness(agent)
    except ValueError as exc:
        return None, (409, {"ok": False, "error": str(exc)})
    if harness != "antigravity-remote":
        return None, (409, {"ok": False, "error": "Recipient harness does not use the remote inbox"})
    if not antigravity_remote.is_valid_conversation_id(cid):
        return None, (409, {"ok": False, "error": "Antigravity remote conversation_id must be a UUID"})
    return {"conversation_id": cid, "name": agent.get("name")}, None


def read_inbox(target: dict, wait_seconds: float, config: Config) -> tuple:
    """Read queued messages for a validated inbox target."""
    cid = target["conversation_id"]
    try:
        messages = antigravity_remote.read_messages(cid, config.inbox_dir, wait_seconds=wait_seconds)
    except antigravity_remote.InboxError as exc:
        return 500, {"ok": False, "error": str(exc)}
    return 200, {
        "ok": True,
        "name": target.get("name"),
        "conversation_id": cid,
        "harness": "antigravity-remote",
        "count": len(messages),
        "messages": messages,
    }


def ack_inbox(target: dict, message_ids: list, config: Config) -> tuple:
    """Acknowledge queued messages for a validated inbox target."""
    cid = target["conversation_id"]
    try:
        acked, already_acked, remaining = antigravity_remote.ack_messages(
            cid, message_ids, config.inbox_dir
        )
    except antigravity_remote.UnknownMessageError as exc:
        return 404, {
            "ok": False,
            "conversation_id": cid,
            "unknown_message_ids": exc.unknown_ids,
            "error": str(exc),
        }
    except ValueError as exc:
        return 400, {"ok": False, "error": str(exc)}
    except antigravity_remote.InboxError as exc:
        return 500, {"ok": False, "error": str(exc)}
    return 200, {
        "ok": True,
        "name": target.get("name"),
        "conversation_id": cid,
        "harness": "antigravity-remote",
        "acknowledged": acked,
        "already_acknowledged": already_acked,
        "remaining": remaining,
    }

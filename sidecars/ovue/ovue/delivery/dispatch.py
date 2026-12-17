"""Put a Message in front of the right agents and report what happened."""

from typing import Tuple

from .. import antigravity_remote, runtime
from ..harnesses.antigravity import agentapi, conversations
from ..harnesses.codex import adapter as codex
from ..config import Config
from ..messaging.labels import render_prompt
from ..messaging.models import Message
from ..registry.identity import Registry, find_registered_agent, registered_agent, target_harness
from ..messaging.routing import select_targets
from .antigravity_queue import QueueError


def deliver(message: Message, registry: Registry, config: Config, queue=None) -> Tuple[int, dict]:
    """Return `(http_status, json_body)`."""
    try:
        prompt = render_prompt(message, registry)
    except ValueError as exc:
        return 503, {"ok": False, "error": str(exc)}
    if message.route is None:
        return _start_conversation(prompt)
    return _route_to_agents(message, registry, config, prompt, queue)


def _start_conversation(prompt: str) -> Tuple[int, dict]:
    result = agentapi.new_conversation(prompt)
    if not result.ok:
        return 502, {
            "ok": False,
            "mode": "new-conversation",
            "conversation_id": result.conversation_id,
            "error": result.error,
        }
    body = {"ok": True, "mode": "new-conversation", "conversation_id": result.conversation_id}
    if result.conversation_id:
        body["status_url"] = f"/status/{result.conversation_id}"
    return 200, body


def _route_to_agents(message: Message, registry: Registry, config: Config, prompt: str, queue) -> Tuple[int, dict]:
    targets = select_targets(message.route, registry, message.sender)
    mode = "send-message" if message.route.is_direct else "broadcast"
    if not targets:
        return 404, {"ok": False, "mode": mode, "error": "No matching active agents"}

    results = []
    for agent in targets:
        cid = agent["conversation_id"]
        item = {"name": agent.get("name"), "conversation_id": cid}
        try:
            agent = registered_agent(registry, cid)
            harness = target_harness(agent)
        except ValueError as exc:
            results.append({**item, "ok": False, "error": str(exc)})
            continue
        item["harness"] = harness
        if harness == "codex":
            delivery = codex.send_message(
                cid, agent.get("workspace_path"), prompt, executable=config.codex_bin
            )
        elif harness == "antigravity-remote":
            delivery = antigravity_remote.send_message(
                cid, prompt, inbox_dir=config.inbox_dir
            )
        else:
            if queue is None:
                try:
                    connection = runtime.resolve(cid, config)
                    if not conversations.exists(cid, config, connection):
                        results.append({**item, "ok": False, "error": "Conversation not found"})
                        continue
                    delivery = agentapi.send_message(cid, prompt, connection=connection)
                except runtime.RuntimeUnavailable as exc:
                    results.append({**item, "ok": False, "error": str(exc)})
                    continue
            else:
                # Raw legacy IDs still require an existence check. Registered agents
                # can be queued while the language server is temporarily unavailable.
                if find_registered_agent(registry, cid) is None:
                    try:
                        connection = runtime.resolve(cid, config)
                        if not conversations.exists(cid, config, connection):
                            results.append({**item, "ok": False, "error": "Conversation not found"})
                            continue
                    except runtime.RuntimeUnavailable as exc:
                        results.append({**item, "ok": False, "error": str(exc)})
                        continue
                try:
                    message_id = queue.enqueue(cid, prompt, message.sent_at)
                except QueueError:
                    results.append({**item, "ok": False, "error": "Antigravity queue unavailable"})
                    continue
                results.append({**item, "ok": True, "delivery_state": "queued",
                                "message_id": message_id, "message_url": f"/messages/{message_id}",
                                "status_url": f"/status/{cid}"})
                continue
        if delivery.ok:
            if harness in ("codex", "antigravity-remote"):
                item["delivery_state"] = "queued"
            if delivery.message_id:
                item["message_id"] = delivery.message_id
            results.append({**item, "ok": True, "status_url": f"/status/{cid}"})
        else:
            results.append({**item, "ok": False, "error": delivery.error})

    sent = sum(1 for r in results if r["ok"])
    return (200 if sent else 502), {"ok": sent > 0, "mode": mode, "sent": sent, "results": results}

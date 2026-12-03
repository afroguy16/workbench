#!/usr/bin/env python3
"""Portable webhook listener sidecar for Antigravity.

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Endpoints:
  - GET  /health                  -> liveness check
  - GET  /status/<conversationId> -> conversation state + latest agent reply
  - POST / or /webhook            -> start new conversation or route to agents/roles
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request


HOST = os.environ.get("WEBHOOK_HOST", "127.0.0.1")
PORT = int(os.environ.get("WEBHOOK_PORT", "8787"))
SECRET = os.environ.get("WEBHOOK_SECRET", "")
ROSTER_PATH = os.environ.get("ROSTER_PATH", os.path.expanduser("~/.gemini/config/agents/roster.json"))
ROLES_PATH = os.environ.get("ROLES_PATH", os.path.expanduser("~/.gemini/config/agents/roles.json"))
PROJECTS_DIR = os.environ.get("PROJECTS_DIR", os.path.expanduser("~/.gemini/config/projects"))
BRAIN_DIR = os.environ.get("BRAIN_DIR", os.path.expanduser("~/.gemini/antigravity/brain"))
MAX_BODY_BYTES = 1024 * 1024  # 1 MiB
CONV_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _extract_token(headers) -> str:
    """Extract secret token from X-Webhook-Secret or Authorization: Bearer."""
    direct = headers.get("X-Webhook-Secret", "").strip()
    if direct:
        return direct
    auth = headers.get("Authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _load_mappers():
    """Build case-insensitive handle -> UUID maps from roster.json, roles.json, and projects/*.json."""
    agents = []
    agent_map = {}
    role_map = {}
    project_map = {}

    if os.path.isfile(ROSTER_PATH):
        try:
            with open(ROSTER_PATH, "r", encoding="utf-8") as fh:
                agents = json.load(fh).get("agents", [])
            for a in agents:
                name = (a.get("name") or "").strip().lower()
                cid = (a.get("conversation_id") or "").strip()
                if name and cid:
                    agent_map[name] = cid
        except (OSError, json.JSONDecodeError):
            pass

    if os.path.isfile(ROLES_PATH):
        try:
            with open(ROLES_PATH, "r", encoding="utf-8") as fh:
                for r in json.load(fh).get("roles", []):
                    name = (r.get("name") or "").strip().lower()
                    rid = (r.get("id") or "").strip()
                    if name and rid:
                        role_map[name] = rid
        except (OSError, json.JSONDecodeError):
            pass

    if os.path.isdir(PROJECTS_DIR):
        try:
            for fname in os.listdir(PROJECTS_DIR):
                if not fname.endswith(".json"):
                    continue
                with open(os.path.join(PROJECTS_DIR, fname), "r", encoding="utf-8") as fh:
                    proj = json.load(fh)
                name = (proj.get("name") or "").strip().lower()
                pid = (proj.get("id") or "").strip()
                if name and pid:
                    project_map[name] = pid
        except (OSError, json.JSONDecodeError):
            pass

    return agents, agent_map, role_map, project_map


def _resolve_handle(value: str, mapping: dict, label: str) -> str:
    """Resolve @handle via mapping, or validate as a raw ID."""
    val = value.strip()
    if val.startswith("@"):
        key = val[1:].strip().lower()
        if not key or key not in mapping:
            raise ValueError(f"Unknown {label} handle '{val}'")
        return mapping[key]
    if not CONV_ID_RE.match(val):
        raise ValueError(f"Invalid {label} '{val}'")
    return val


def _resolve_list(raw_val, mapping: dict, label: str, field_name: str) -> list:
    """Validate and resolve a list of @handles or raw IDs."""
    if raw_val is None:
        return []
    if not isinstance(raw_val, list):
        raise ValueError(f"'{field_name}' must be an array")
    resolved = []
    for item in raw_val:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"Every item in '{field_name}' must be a non-empty string")
        resolved.append(_resolve_handle(item, mapping, label))
    return resolved


def _parse_to_filter(raw_to, agent_map: dict, role_map: dict, project_map: dict) -> dict | None:
    """Parse message.to into a unified {conversations, roles, projects, exclude} filter."""
    if raw_to is None:
        return None

    if isinstance(raw_to, str):
        if not raw_to.strip():
            return None
        return {
            "conversations": [_resolve_handle(raw_to, agent_map, "target agent")],
            "roles": [],
            "projects": [],
            "exclude": {"conversations": [], "roles": [], "projects": []},
        }

    if not isinstance(raw_to, dict):
        raise ValueError("'message.to' must be a string, object, or null")

    conversations = _resolve_list(raw_to.get("conversations"), agent_map, "target agent", "message.to.conversations")
    roles = _resolve_list(raw_to.get("roles"), role_map, "role", "message.to.roles")
    projects = _resolve_list(raw_to.get("projects"), project_map, "project", "message.to.projects")

    if not conversations and not roles and not projects:
        raise ValueError("'message.to' must include at least one of 'conversations', 'roles', or 'projects'")

    raw_exclude = raw_to.get("exclude")
    if raw_exclude is None:
        exclude = {"conversations": [], "roles": [], "projects": []}
    elif isinstance(raw_exclude, dict):
        exclude = {
            "conversations": _resolve_list(
                raw_exclude.get("conversations"), agent_map, "excluded agent", "message.to.exclude.conversations"
            ),
            "roles": _resolve_list(
                raw_exclude.get("roles"), role_map, "excluded role", "message.to.exclude.roles"
            ),
            "projects": _resolve_list(
                raw_exclude.get("projects"), project_map, "excluded project", "message.to.exclude.projects"
            ),
        }
    else:
        raise ValueError("'message.to.exclude' must be an object")

    return {
        "conversations": conversations,
        "roles": roles,
        "projects": projects,
        "exclude": exclude,
    }


def _parse_payload(raw_body: bytes, content_type: str, agent_map: dict, role_map: dict, project_map: dict):
    """Parse JSON {id?, message: {from?, to?, prompt}} or plain text."""
    text = raw_body.decode("utf-8")
    caller_id = None
    msg_from = None
    if "application/json" in (content_type or "").lower() or text.lstrip().startswith("{"):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")

        raw_id = data.get("id")
        if raw_id is not None:
            if not isinstance(raw_id, dict):
                raise ValueError("'id' must be an object")
            caller_name = raw_id.get("name")
            caller_type = raw_id.get("type")
            caller_role = raw_id.get("role")
            if caller_name is not None and not isinstance(caller_name, str):
                raise ValueError("'id.name' must be a string")
            if caller_type is not None and not isinstance(caller_type, str):
                raise ValueError("'id.type' must be a string")
            if caller_role is not None and not isinstance(caller_role, str):
                raise ValueError("'id.role' must be a string")
            caller_id = {
                "name": caller_name.strip() if isinstance(caller_name, str) and caller_name.strip() else None,
                "type": caller_type.strip() if isinstance(caller_type, str) and caller_type.strip() else None,
                "role": caller_role.strip() if isinstance(caller_role, str) and caller_role.strip() else None,
            }

        raw_msg = data.get("message")
        if raw_msg is not None:
            if not isinstance(raw_msg, dict):
                raise ValueError("'message' must be an object")
            prompt = raw_msg.get("prompt")
            raw_to = raw_msg.get("to")
            raw_from = raw_msg.get("from")
            if raw_from is not None:
                if not isinstance(raw_from, str):
                    raise ValueError("'message.from' must be a string")
                if raw_from.strip():
                    msg_from = _resolve_handle(raw_from, agent_map, "source agent")
        else:
            prompt = data.get("prompt")
            raw_to = data.get("conversation_id")
    else:
        prompt = text
        raw_to = None

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("'message.prompt' (or 'prompt') must be a non-empty string")

    to_filter = _parse_to_filter(raw_to, agent_map, role_map, project_map)
    return prompt.strip(), to_filter, caller_id, msg_from


def _get_conversation_meta(conversation_id: str) -> dict | None:
    """Query Antigravity ConversationService/GetConversation if env is available."""
    ls_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not ls_addr or not csrf:
        return None

    url = f"http://{ls_addr}/product.v1.ConversationService/GetConversation"
    body = json.dumps({"conversationId": conversation_id}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError):
        return None


def _get_latest_reply(conversation_id: str) -> dict | None:
    """Read the latest PLANNER_RESPONSE content from the conversation transcript."""
    transcript_path = os.path.join(
        BRAIN_DIR, conversation_id, ".system_generated", "logs", "transcript.jsonl"
    )
    if not os.path.isfile(transcript_path):
        return None

    latest = None
    try:
        with open(transcript_path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("type") == "PLANNER_RESPONSE" and entry.get("content"):
                    latest = {
                        "content": entry.get("content"),
                        "status": entry.get("status"),
                        "created_at": entry.get("created_at"),
                    }
    except OSError:
        return None

    return latest


class WebhookHandler(BaseHTTPRequestHandler):
    """HTTP handler for /health, /status/<id>, and /webhook."""

    def log_message(self, format, *args):
        sys.stderr.write(f"[webhook-trigger] {self.address_string()} - {format % args}\n")
        sys.stderr.flush()

    def _send_json(self, status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _require_auth(self) -> bool:
        if not SECRET:
            self._send_json(500, {"ok": False, "error": "WEBHOOK_SECRET is not configured"})
            return False
        token = _extract_token(self.headers)
        if not token or not hmac.compare_digest(token, SECRET):
            self._send_json(401, {"ok": False, "error": "Unauthorized"})
            return False
        return True

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send_json(200, {"status": "ok", "sidecar": "webhook-trigger"})
            return

        if path.startswith("/status/"):
            if not self._require_auth():
                return
            conversation_id = path[len("/status/"):].strip("/")
            if not CONV_ID_RE.match(conversation_id):
                self._send_json(400, {"ok": False, "error": "Invalid conversation_id"})
                return

            meta = _get_conversation_meta(conversation_id)
            reply = _get_latest_reply(conversation_id)
            if meta is None and reply is None:
                self._send_json(404, {"ok": False, "error": "Conversation not found"})
                return

            conv = meta.get("conversation", meta) if isinstance(meta, dict) else {}
            state = conv.get("state", {}) if isinstance(conv, dict) else {}
            metadata = conv.get("metadata", {}) if isinstance(conv, dict) else {}

            self._send_json(
                200,
                {
                    "ok": True,
                    "conversation_id": conversation_id,
                    "project_id": metadata.get("projectId"),
                    "run_state": state.get("runState"),
                    "summary": state.get("summary"),
                    "update_time": state.get("updateTime"),
                    "latest_reply": reply.get("content") if reply else None,
                    "latest_reply_status": reply.get("status") if reply else None,
                    "latest_reply_at": reply.get("created_at") if reply else None,
                },
            )
            return

        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path not in ("/", "/webhook"):
            self._send_json(404, {"ok": False, "error": "Not found"})
            return

        if not self._require_auth():
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
            return

        if length <= 0 or length > MAX_BODY_BYTES:
            self._send_json(400, {"ok": False, "error": "Body missing or exceeds 1 MiB limit"})
            return

        raw_body = self.rfile.read(length)
        roster_agents, agent_map, role_map, project_map = _load_mappers()
        try:
            prompt, to_filter, caller_id, msg_from = _parse_payload(
                raw_body,
                self.headers.get("Content-Type", ""),
                agent_map,
                role_map,
                project_map,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
            return

        outgoing_prompt = prompt
        parts = []
        if msg_from:
            parts.append(f"from={msg_from}")
        if caller_id:
            if caller_id.get("name"):
                parts.append(f"name={caller_id['name']}")
            if caller_id.get("type"):
                parts.append(f"type={caller_id['type']}")
            if caller_id.get("role"):
                parts.append(f"role={caller_id['role']}")
        if parts:
            outgoing_prompt = f"[caller: {', '.join(parts)}]\n\n{prompt}"

        if isinstance(to_filter, dict):
            roles_set = set(to_filter["roles"])
            projects_set = set(to_filter["projects"])
            conv_list = to_filter["conversations"]

            roster_by_cid = {
                a["conversation_id"]: a
                for a in roster_agents
                if a.get("conversation_id")
            }

            target_map = {}
            if roles_set or projects_set:
                for a in roster_agents:
                    cid = a.get("conversation_id")
                    if not cid:
                        continue
                    if roles_set and a.get("role_id") not in roles_set:
                        continue
                    if projects_set and a.get("project_id") not in projects_set:
                        continue
                    target_map[cid] = a

            for cid in conv_list:
                if cid not in target_map:
                    target_map[cid] = roster_by_cid.get(cid, {"conversation_id": cid})

            excl = to_filter["exclude"]
            excl_convs = set(excl["conversations"])
            excl_roles = set(excl["roles"])
            excl_projects = set(excl["projects"])
            if msg_from:
                excl_convs.add(msg_from)

            targets = [
                a for cid, a in target_map.items()
                if cid not in excl_convs
                and a.get("role_id") not in excl_roles
                and a.get("project_id") not in excl_projects
            ]
            if not targets:
                self._send_json(404, {"ok": False, "mode": "broadcast", "error": "No matching active agents"})
                return

            ls_configured = bool(
                os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
                and os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
            )
            results = []
            for agent in targets:
                cid = agent["conversation_id"]
                exists = (
                    _get_conversation_meta(cid) is not None
                    if ls_configured
                    else os.path.isdir(os.path.join(BRAIN_DIR, cid))
                )
                if not exists:
                    results.append({"name": agent.get("name"), "conversation_id": cid, "ok": False, "error": "Conversation not found"})
                    continue
                try:
                    res = subprocess.run(
                        ["agentapi", "send-message", cid, "--", outgoing_prompt],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    item = {"name": agent.get("name"), "conversation_id": cid, "ok": res.returncode == 0}
                    if res.returncode == 0:
                        item["status_url"] = f"/status/{cid}"
                    else:
                        item["error"] = res.stderr.strip() or res.stdout.strip() or "agentapi failed"
                    results.append(item)
                except Exception as exc:
                    results.append({"name": agent.get("name"), "conversation_id": cid, "ok": False, "error": str(exc)})

            sent_count = sum(1 for r in results if r.get("ok"))
            mode = (
                "send-message"
                if len(targets) == 1 and conv_list == [targets[0]["conversation_id"]] and not roles_set and not projects_set
                else "broadcast"
            )
            self._send_json(
                200 if sent_count > 0 else 502,
                {"ok": sent_count > 0, "mode": mode, "sent": sent_count, "results": results},
            )
            return

        try:
            result = subprocess.run(
                ["agentapi", "new-conversation", "--", outgoing_prompt],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except Exception as exc:
            self._send_json(500, {"ok": False, "mode": "new-conversation", "error": f"Failed to invoke agentapi: {exc}"})
            return

        resolved_id = None
        if result.stdout:
            try:
                parsed_stdout = json.loads(result.stdout)
                new_conv = parsed_stdout.get("response", {}).get("newConversation", {})
                if isinstance(new_conv, dict):
                    resolved_id = new_conv.get("conversationId")
            except (json.JSONDecodeError, AttributeError):
                pass
            if not resolved_id:
                match = UUID_RE.search(result.stdout)
                if match:
                    resolved_id = match.group(0)

        if result.returncode == 0:
            payload = {"ok": True, "mode": "new-conversation", "conversation_id": resolved_id}
            if resolved_id:
                payload["status_url"] = f"/status/{resolved_id}"
            self._send_json(200, payload)
            return

        self._send_json(
            502,
            {
                "ok": False,
                "mode": "new-conversation",
                "conversation_id": resolved_id,
                "returncode": result.returncode,
                "error": result.stderr.strip() or result.stdout.strip() or "agentapi failed",
            },
        )


def main():
    server = ReusableThreadingHTTPServer((HOST, PORT), WebhookHandler)
    sys.stderr.write(f"[webhook-trigger] Listening on http://{HOST}:{PORT}\n")
    sys.stderr.flush()
    server.serve_forever()


if __name__ == "__main__":
    main()

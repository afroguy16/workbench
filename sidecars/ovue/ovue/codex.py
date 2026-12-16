"""Deliver to a registered local Codex thread using the app-server protocol."""

import atexit
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
from typing import Optional

from .agentapi import Delivery

# Codex session IDs can be UUIDv4 or UUIDv7. Never select by name or recency.
SESSION_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_lock = threading.Lock()
_active = {}


def _stop(process: subprocess.Popen) -> None:
    """Stop only the process group created for this delivery."""
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    except ProcessLookupError:
        pass


def _shutdown() -> None:
    with _lock:
        processes = list(_active.values())
    for process in processes:
        _stop(process)


atexit.register(_shutdown)


class _ProtocolError(Exception):
    """A safe, non-sensitive delivery error."""


class _Client:
    def __init__(self, process):
        self.process = process
        self.sequence = 0
        self.completed = set()

    def write(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise _ProtocolError("Codex app-server closed before acknowledgement")
        try:
            message = json.loads(line)
        except ValueError:
            raise _ProtocolError("Invalid Codex app-server response") from None
        if not isinstance(message, dict):
            raise _ProtocolError("Invalid Codex app-server response")
        # Ovue cannot approve actions or answer interactive requests.
        if "method" in message and "id" in message:
            self.write({"id": message["id"], "error": {
                "code": -32601, "message": "Interactive requests are unsupported by Ovue"
            }})
        elif message.get("method") == "turn/completed":
            params = message.get("params") or {}
            turn = params.get("turn") or {}
            self.completed.add((params.get("threadId"), turn.get("id")))
        return message

    def request(self, method, params):
        self.sequence += 1
        request_id = self.sequence
        self.write({"id": request_id, "method": method, "params": params})
        while True:
            message = self.read()
            if "method" not in message and message.get("id") == request_id:
                error = message.get("error")
                if (method == "thread/resume" and isinstance(error, dict)
                        and error.get("code") == -32600
                        and "already has an active writer" in str(error.get("message", ""))):
                    raise _ProtocolError(
                        "Codex session is open in another client; close it there "
                        "and retry after the writer is released"
                    )
                if "error" in message or "result" not in message:
                    raise _ProtocolError(f"Codex rejected {method}")
                return message["result"]


def _workspace_matches(value, workspace: Path) -> bool:
    if not isinstance(value, str) or not os.path.isabs(value):
        return False
    try:
        return Path(value).resolve(strict=True) == workspace
    except (OSError, ValueError, RuntimeError):
        return False


def send_message(session_id: str, workspace_path: Optional[str], prompt: str,
                 executable: str = "codex", timeout: float = 30) -> Delivery:
    """Start a turn in the registered thread and drain it without waiting for completion."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return Delivery(False, error="Codex session_id must be a UUID")
    if not isinstance(workspace_path, str) or not os.path.isabs(workspace_path):
        return Delivery(False, session_id, "Codex workspace_path must be an absolute directory")
    try:
        workspace = Path(workspace_path).resolve(strict=True)
        if not workspace.is_dir():
            raise ValueError("not a directory")
    except (OSError, ValueError, RuntimeError):
        return Delivery(False, session_id, "Codex workspace_path is unavailable")

    key = session_id.lower()
    with _lock:
        if key in _active:
            return Delivery(False, session_id, "Codex session already has an active delivery")
        try:
            process = subprocess.Popen(
                [executable, "app-server"], cwd=workspace,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                start_new_session=True,
            )
        except (OSError, ValueError):
            return Delivery(False, session_id, "Could not start Codex app-server")
        _active[key] = process

    ready = threading.Event()
    state = {"error": "Codex delivery failed before acknowledgement", "cancelled": False}
    state_lock = threading.Lock()

    def consume():
        try:
            client = _Client(process)
            client.request("initialize", {"clientInfo": {
                "name": "ovue", "title": "Ovue", "version": "1.0"
            }})
            client.write({"method": "initialized", "params": {}})
            result = client.request("thread/read", {"threadId": session_id, "includeTurns": False})
            thread = result.get("thread") or {}
            if str(thread.get("id", "")).lower() != key:
                raise _ProtocolError("Codex returned a different session")
            if not _workspace_matches(thread.get("cwd"), workspace):
                raise _ProtocolError("Codex session workspace does not match workspace_path")
            status = (thread.get("status") or {}).get("type")
            if status == "active":
                raise _ProtocolError("Codex session is already active")
            if status not in ("idle", "notLoaded"):
                raise _ProtocolError("Codex session status is unavailable")
            result = client.request("thread/resume", {"threadId": session_id, "cwd": str(workspace)})
            thread = result.get("thread") or {}
            if (str(thread.get("id", "")).lower() != key
                    or not _workspace_matches(thread.get("cwd"), workspace)
                    or not _workspace_matches(result.get("cwd"), workspace)):
                raise _ProtocolError("Codex resumed a different session or workspace")
            result = client.request("turn/start", {
                "threadId": session_id, "cwd": str(workspace),
                "input": [{"type": "text", "text": prompt}],
            })
            turn = result.get("turn") or {}
            turn_id = turn.get("id")
            if not turn_id or turn.get("status") in ("failed", "interrupted"):
                raise _ProtocolError("Codex did not acknowledge a turn")
            with state_lock:
                if state["cancelled"]:
                    return
                state["error"] = None
                ready.set()
            while (session_id, turn_id) not in client.completed:
                client.read()
        except _ProtocolError as exc:
            with state_lock:
                if not ready.is_set() and not state["cancelled"]:
                    state["error"] = str(exc)
        except (OSError, UnicodeError, ValueError, AttributeError, TypeError):
            pass
        finally:
            _stop(process)
            for stream in (process.stdin, process.stdout):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass
            with _lock:
                _active.pop(key, None)
            ready.set()

    threading.Thread(target=consume, name="ovue-codex-delivery", daemon=True).start()
    if not ready.wait(timeout):
        with state_lock:
            if not ready.is_set():
                state["cancelled"] = True
                state["error"] = "Codex delivery timed out before acknowledgement"
        if state["cancelled"]:
            _stop(process)
    with state_lock:
        error = state["error"]
        return Delivery(error is None, session_id, error)

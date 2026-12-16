"""Queue delivery to a registered local Codex thread."""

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

# Never select a thread by name or recency.
SESSION_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_lock = threading.Lock()
_active = {}


def _stop(process: subprocess.Popen) -> None:
    """Stop only a process group created for this delivery."""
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
        processes = [process for group in _active.values() for process in group]
    for process in processes:
        _stop(process)


atexit.register(_shutdown)


class _ProtocolError(Exception):
    """A safe, non-sensitive delivery error."""


class _Client:
    def __init__(self, process):
        self.process = process
        self.sequence = 0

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
        return message

    def request(self, method, params):
        self.sequence += 1
        request_id = self.sequence
        self.write({"id": request_id, "method": method, "params": params})
        while True:
            message = self.read()
            if "method" not in message and message.get("id") == request_id:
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


def _queue_result(returncode: int, stdout: str, stderr: str) -> Optional[str]:
    """Codex can exit successfully even when its resume attempt failed."""
    output = (stdout + "\n" + stderr).lower()
    if "queued message" in output and returncode == 0:
        if "warning" not in output and "could not resume" not in output and "failed to resume" not in output:
            return None
        return ("Codex queued the message but could not confirm resumption. "
                "Check the target before retrying")
    return "Codex queue acknowledgement is uncertain. Check the target before retrying"


def send_message(session_id: str, workspace_path: Optional[str], prompt: str,
                 executable: str = "codex", timeout: float = 30) -> Delivery:
    """Verify the registered thread and queue a follow-up through the local Codex daemon."""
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
        processes = [process]
        _active[key] = processes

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
            if (thread.get("status") or {}).get("type") not in ("active", "idle", "notLoaded"):
                raise _ProtocolError("Codex session status is unavailable")

            # The daemon can already own the thread. Queue there instead of
            # opening a competing writer with thread/resume.
            with state_lock:
                if state["cancelled"]:
                    return
                try:
                    queued = subprocess.Popen(
                        [executable, "queue", "--thread", session_id, "--message=" + prompt, "--resume"],
                        cwd=workspace, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, text=True, encoding="utf-8", start_new_session=True,
                    )
                except (OSError, ValueError):
                    raise _ProtocolError("Could not start Codex queue") from None
                with _lock:
                    processes.append(queued)
            stdout, stderr = queued.communicate(timeout=timeout)
            error = _queue_result(queued.returncode, stdout, stderr)
            with state_lock:
                if not state["cancelled"]:
                    state["error"] = error
        except _ProtocolError as exc:
            with state_lock:
                if not state["cancelled"]:
                    state["error"] = str(exc)
        except (OSError, UnicodeError, ValueError, AttributeError, TypeError, subprocess.TimeoutExpired):
            with state_lock:
                if not state["cancelled"]:
                    state["error"] = "Codex delivery is uncertain. Check the target before retrying"
        finally:
            for child in processes:
                _stop(child)
                for stream in (child.stdin, child.stdout, child.stderr):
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
                state["error"] = "Codex delivery timed out. Check the target before retrying"
            children = list(processes)
        for child in children:
            _stop(child)
    with state_lock:
        error = state["error"]
        return Delivery(error is None, session_id, error)

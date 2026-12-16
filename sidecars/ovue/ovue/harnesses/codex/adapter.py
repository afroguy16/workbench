"""Verify a registered Codex thread and queue a follow-up."""

import os
from pathlib import Path
import re
import threading
from typing import Optional

from ..result import Delivery
from .process import ProcessBusy, Processes
from .protocol import Client, ProtocolError
from .queue import queue_args, queue_result

# Never select a thread by name or recency.
SESSION_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _workspace_matches(value, workspace: Path) -> bool:
    if not isinstance(value, str) or not os.path.isabs(value):
        return False
    try:
        return Path(value).resolve(strict=True) == workspace
    except (OSError, ValueError, RuntimeError):
        return False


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
    try:
        processes = Processes.start(key, executable, workspace)
    except ProcessBusy:
        return Delivery(False, session_id, "Codex session already has an active delivery")
    except (OSError, ValueError):
        return Delivery(False, session_id, "Could not start Codex app-server")

    ready = threading.Event()
    state = {"error": "Codex delivery failed before acknowledgement", "cancelled": False}
    state_lock = threading.Lock()

    def consume():
        try:
            client = Client(processes.server)
            client.request("initialize", {"clientInfo": {
                "name": "ovue", "title": "Ovue", "version": "1.0"
            }})
            client.write({"method": "initialized", "params": {}})
            result = client.request("thread/read", {"threadId": session_id, "includeTurns": False})
            thread = result.get("thread") or {}
            if str(thread.get("id", "")).lower() != key:
                raise ProtocolError("Codex returned a different session")
            if not _workspace_matches(thread.get("cwd"), workspace):
                raise ProtocolError("Codex session workspace does not match workspace_path")
            if (thread.get("status") or {}).get("type") not in ("active", "idle", "notLoaded"):
                raise ProtocolError("Codex session status is unavailable")

            # Queue through the daemon without opening a competing writer.
            with state_lock:
                if state["cancelled"]:
                    return
                try:
                    child = processes.start_queue(queue_args(executable, session_id, prompt), workspace)
                except (OSError, ValueError):
                    raise ProtocolError("Could not start Codex queue") from None
            stdout, stderr = processes.communicate(child, timeout)
            error = queue_result(child.returncode, stdout, stderr)
            with state_lock:
                if not state["cancelled"]:
                    state["error"] = error
        except ProtocolError as exc:
            with state_lock:
                if not state["cancelled"]:
                    state["error"] = str(exc)
        except (OSError, UnicodeError, ValueError, AttributeError, TypeError):
            with state_lock:
                if not state["cancelled"]:
                    state["error"] = "Codex delivery is uncertain. Check the target before retrying"
        finally:
            processes.close()
            ready.set()

    threading.Thread(target=consume, name="ovue-codex-delivery", daemon=True).start()
    if not ready.wait(timeout):
        with state_lock:
            if not ready.is_set():
                state["cancelled"] = True
                state["error"] = "Codex delivery timed out. Check the target before retrying"
        processes.stop()
    with state_lock:
        error = state["error"]
        return Delivery(error is None, session_id, error)

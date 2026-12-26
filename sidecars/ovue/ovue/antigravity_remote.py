"""Durable per-recipient disk inbox for registered Antigravity Remote Agents."""

from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Dict, List, Tuple
import uuid

from .harnesses.result import Delivery

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
MAX_WAIT_SECONDS = 30.0


class InboxError(Exception):
    """A safe, non-sensitive inbox storage error."""


class UnknownMessageError(Exception):
    """One or more message_ids were never queued for this recipient."""

    def __init__(self, unknown_ids: List[str]):
        self.unknown_ids = list(unknown_ids)
        super().__init__("Unknown message_id for recipient")


class _InboxState:
    def __init__(self):
        self.cond = threading.Condition()


_states_lock = threading.Lock()
_states: Dict[Tuple[str, str], _InboxState] = {}


def is_valid_conversation_id(value) -> bool:
    return isinstance(value, str) and bool(UUID_RE.fullmatch(value))


def is_valid_message_id(value) -> bool:
    return isinstance(value, str) and bool(UUID_RE.fullmatch(value))


def _state_for(root: Path, key: str) -> _InboxState:
    state_key = (str(root), key)
    with _states_lock:
        state = _states.get(state_key)
        if state is None:
            state = _InboxState()
            _states[state_key] = state
        return state


def _inbox_root(inbox_dir: str) -> Path:
    if not isinstance(inbox_dir, str) or not inbox_dir.strip():
        raise InboxError("Antigravity remote inbox storage is unavailable")
    try:
        path = Path(os.path.expanduser(inbox_dir.strip()))
        os.makedirs(path, mode=0o700, exist_ok=True)
        resolved = path.resolve(strict=True)
        if not resolved.is_dir():
            raise InboxError("Antigravity remote inbox storage is unavailable")
        return resolved
    except InboxError:
        raise
    except (OSError, ValueError, RuntimeError):
        raise InboxError("Antigravity remote inbox storage is unavailable") from None


class _FileLock:
    def __init__(self, root: Path, key: str, shared: bool = False):
        self.path = root / f"{key}.lock"
        self.shared = shared
        self.fh = None

    def __enter__(self):
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
            self.fh = os.fdopen(fd, "a+", encoding="utf-8")
            fcntl.flock(self.fh, fcntl.LOCK_SH if self.shared else fcntl.LOCK_EX)
            return self
        except OSError:
            if self.fh is not None:
                try:
                    self.fh.close()
                except OSError:
                    pass
                self.fh = None
            raise InboxError("Antigravity remote inbox storage is unavailable") from None

    def __exit__(self, exc_type, exc, tb):
        if self.fh is not None:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                self.fh.close()
            except OSError:
                pass
            self.fh = None


def _inbox_file(root: Path, key: str) -> Path:
    return root / f"{key}.json"


def _load_state(root: Path, key: str) -> Tuple[List[dict], List[str]]:
    path = _inbox_file(root, key)
    if not path.exists():
        return [], []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        raise InboxError("Antigravity remote inbox storage is corrupted") from None
    if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
        raise InboxError("Antigravity remote inbox storage is corrupted")
    messages = []
    for item in data["messages"]:
        if not isinstance(item, dict):
            raise InboxError("Antigravity remote inbox storage is corrupted")
        mid = item.get("message_id")
        created_at = item.get("created_at")
        prompt = item.get("prompt")
        if not (is_valid_message_id(mid) and isinstance(created_at, str) and isinstance(prompt, str)):
            raise InboxError("Antigravity remote inbox storage is corrupted")
        messages.append({"message_id": mid, "created_at": created_at, "prompt": prompt})

    raw_acked = data.get("acknowledged_ids", [])
    if not isinstance(raw_acked, list) or not all(is_valid_message_id(mid) for mid in raw_acked):
        raise InboxError("Antigravity remote inbox storage is corrupted")
    return messages, list(raw_acked)


def _save_state(root: Path, key: str, conversation_id: str,
                messages: List[dict], acknowledged_ids: List[str]) -> None:
    path = _inbox_file(root, key)
    payload = json.dumps({
        "conversation_id": conversation_id,
        "messages": messages,
        "acknowledged_ids": acknowledged_ids,
    }, indent=2) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=root, prefix=f".{key}.", delete=False
        ) as fh:
            temporary = Path(fh.name)
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError:
        raise InboxError("Antigravity remote inbox storage write failed") from None
    finally:
        if temporary is not None and temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def send_message(conversation_id: str, prompt: str, inbox_dir: str) -> Delivery:
    """Persist a formatted message into the recipient's durable FIFO inbox."""
    if not is_valid_conversation_id(conversation_id):
        return Delivery(False, error="Antigravity remote conversation_id must be a UUID")
    if not isinstance(prompt, str) or not prompt:
        return Delivery(False, conversation_id, "Prompt must be a non-empty string")
    try:
        root = _inbox_root(inbox_dir)
        key = conversation_id.lower()
        state = _state_for(root, key)
        message_id = str(uuid.uuid4())
        entry = {
            "message_id": message_id,
            "created_at": _utc_now(),
            "prompt": prompt,
        }
        with state.cond:
            with _FileLock(root, key, shared=False):
                messages, acknowledged_ids = _load_state(root, key)
                messages.append(entry)
                _save_state(root, key, conversation_id, messages, acknowledged_ids)
            state.cond.notify_all()
        return Delivery(True, conversation_id=conversation_id, message_id=message_id)
    except InboxError as exc:
        return Delivery(False, conversation_id=conversation_id, error=str(exc))


def read_messages(conversation_id: str, inbox_dir: str, wait_seconds: float = 0.0) -> List[dict]:
    """Return pending messages in FIFO order, optionally long-polling up to MAX_WAIT_SECONDS."""
    if not is_valid_conversation_id(conversation_id):
        raise InboxError("Antigravity remote conversation_id must be a UUID")
    wait = min(max(float(wait_seconds), 0.0), MAX_WAIT_SECONDS)
    root = _inbox_root(inbox_dir)
    key = conversation_id.lower()
    state = _state_for(root, key)
    deadline = time.monotonic() + wait
    with state.cond:
        while True:
            with _FileLock(root, key, shared=True):
                messages, _ = _load_state(root, key)
            if messages or wait <= 0:
                return messages
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return []
            state.cond.wait(timeout=remaining)


def ack_messages(conversation_id: str, message_ids: List[str],
                 inbox_dir: str) -> Tuple[List[str], List[str], int]:
    """Acknowledge queued message_ids idempotently; reject unknown IDs atomically."""
    if not is_valid_conversation_id(conversation_id):
        raise InboxError("Antigravity remote conversation_id must be a UUID")
    unique_ids = []
    seen = set()
    for mid in message_ids:
        if not is_valid_message_id(mid):
            raise ValueError("Every message_id must be a valid UUID")
        lowered = mid.lower()
        if lowered not in seen:
            seen.add(lowered)
            unique_ids.append(mid)

    root = _inbox_root(inbox_dir)
    key = conversation_id.lower()
    state = _state_for(root, key)
    with state.cond:
        with _FileLock(root, key, shared=False):
            messages, acknowledged_ids = _load_state(root, key)
            present = {m["message_id"].lower() for m in messages}
            acked_history = {mid.lower() for mid in acknowledged_ids}
            unknown = [
                mid for mid in unique_ids
                if mid.lower() not in present and mid.lower() not in acked_history
            ]
            if unknown:
                raise UnknownMessageError(unknown)
            acked = [mid for mid in unique_ids if mid.lower() in present]
            already_acked = [
                mid for mid in unique_ids
                if mid.lower() not in present and mid.lower() in acked_history
            ]
            if acked:
                acked_set = {mid.lower() for mid in acked}
                remaining_messages = [m for m in messages if m["message_id"].lower() not in acked_set]
                updated_history = list(acknowledged_ids)
                for mid in acked:
                    if mid.lower() not in acked_history:
                        updated_history.append(mid)
                        acked_history.add(mid.lower())
                _save_state(root, key, conversation_id, remaining_messages, updated_history)
                return acked, already_acked, len(remaining_messages)
            return acked, already_acked, len(messages)


def pending_count(conversation_id: str, inbox_dir: str) -> int:
    """Return the number of unacknowledged messages queued for this recipient."""
    if not is_valid_conversation_id(conversation_id):
        raise InboxError("Antigravity remote conversation_id must be a UUID")
    root = _inbox_root(inbox_dir)
    key = conversation_id.lower()
    state = _state_for(root, key)
    with state.cond:
        with _FileLock(root, key, shared=True):
            messages, _ = _load_state(root, key)
            return len(messages)

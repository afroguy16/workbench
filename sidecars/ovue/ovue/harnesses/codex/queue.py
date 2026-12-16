"""Codex queue command and acknowledgement interpretation."""

from typing import Optional


def queue_args(executable: str, session_id: str, prompt: str) -> list:
    return [executable, "queue", "--thread", session_id, "--message=" + prompt, "--resume"]


def queue_result(returncode: int, stdout: str, stderr: str) -> Optional[str]:
    """Codex can exit successfully even when its resume attempt failed."""
    output = (stdout + "\n" + stderr).lower()
    if "queued message" in output and returncode == 0:
        if "warning" not in output and "could not resume" not in output and "failed to resume" not in output:
            return None
        return ("Codex queued the message but could not confirm resumption. "
                "Check the target before retrying")
    return "Codex queue acknowledgement is uncertain. Check the target before retrying"

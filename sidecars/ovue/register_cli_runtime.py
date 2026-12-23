#!/usr/bin/env python3
"""Register the calling CLI session's own connection for Ovue.

Run inside that session's tool shell on boot and after runtime recovery.
Never pass connection credentials as arguments or print them.
"""

import fcntl
import json
import os
from pathlib import Path
import sys

from ovue.runtime import (
    Connection, RuntimeUnavailable, UUID, conversation_meta, local_address, write_record,
)


def register(env, roster_path, runtime_dir, cli_home):
    cid = env.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    root = env.get("ANTIGRAVITY_ROOT_CONVERSATION_ID", "").strip()
    if not UUID.fullmatch(cid) or (root and root.lower() != cid.lower()):
        raise RuntimeUnavailable("Run registration in the root Antigravity CLI session")
    exe = env.get("ANTIGRAVITY_AGENTAPI_EXE", "").strip()
    gemini_dir = env.get("ANTIGRAVITY_GEMINI_DIR", "").strip()
    expected = os.path.abspath(os.path.join(cli_home, "bin", "agentapi"))
    if exe:
        if os.path.abspath(os.path.expanduser(exe)) != expected:
            raise RuntimeUnavailable("The current tool shell is not using the configured CLI runtime")
    elif not gemini_dir or os.path.abspath(os.path.expanduser(gemini_dir)) != os.path.abspath(cli_home):
        raise RuntimeUnavailable("The current tool shell does not identify the configured CLI runtime")
    address = local_address(env.get("ANTIGRAVITY_LS_ADDRESS", "").strip())
    token = env.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not token:
        raise RuntimeUnavailable("The current tool shell has no Antigravity connection context")

    # Use the same lock as identity registration. Do not claim or change names.
    try:
        with open(Path(roster_path).parent / ".register_me.lock", "a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            roster = json.loads(Path(roster_path).read_text(encoding="utf-8"))
            matches = [a for a in roster["agents"] if isinstance(a, dict)
                       and str(a.get("conversation_id") or a.get("session_id") or "").lower() == cid.lower()]
            if len(matches) != 1 or matches[0].get("harness", "antigravity") != "antigravity":
                raise RuntimeUnavailable("The current session is not a unique local Antigravity roster entry")
            entry = matches[0]
            if entry.get("session_id") and entry.get("conversation_id") and (
                    entry["session_id"].lower() != entry["conversation_id"].lower()):
                raise RuntimeUnavailable("The roster session identifiers disagree")
            connection = Connection(address, token, str(Path(cli_home) / "brain"), expected, True)
            conversation_meta(cid, connection)
            write_record(runtime_dir, cid, address, token)
    except RuntimeUnavailable:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeUnavailable("Could not validate the current session against the shared roster") from None


def main():
    home = Path.home()
    roster = os.environ.get("OVUE_ROSTER_PATH") or str(home / ".gemini/config/agents/roster.json")
    runtime = os.environ.get("OVUE_RUNTIME_DIR") or str(home / ".gemini/config/ovue/antigravity-runtime")
    cli_home = os.environ.get("OVUE_CLI_HOME") or str(home / ".gemini/antigravity-cli")
    try:
        register(os.environ, roster, runtime, cli_home)
    except RuntimeUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("Ovue CLI runtime registration updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

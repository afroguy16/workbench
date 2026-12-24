#!/usr/bin/env python3
"""Register the calling CLI session's own connection for Ovue.

Run inside that session's tool shell on boot and after runtime recovery.
Never pass connection credentials as arguments or print them.
"""

import argparse
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile

from ovue.runtime import (
    Connection, RuntimeUnavailable, UUID, conversation_meta, local_address, write_record,
)


def _is_configured_cli_runtime(cli_home, exe, gemini_dir, app_data_dir):
    cli_home = os.path.abspath(os.path.expanduser(cli_home))

    def matches_home(value):
        return not value or os.path.abspath(os.path.expanduser(value)) == cli_home

    if not matches_home(gemini_dir) or not matches_home(app_data_dir):
        return False
    expected_agentapi = os.path.abspath(os.path.join(cli_home, "bin", "agentapi"))
    if exe:
        actual_exe = os.path.abspath(os.path.expanduser(exe))
        if actual_exe == expected_agentapi:
            return True
        return (actual_exe == "/usr/local/bin/agy" and not gemini_dir
                and bool(app_data_dir) and matches_home(app_data_dir))
    return bool(gemini_dir and matches_home(gemini_dir))


def _save_roster(path, roster):
    """Replace the shared roster atomically while retaining its permissions."""
    path = Path(path)
    mode = path.stat().st_mode & 0o777
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as fh:
            temporary = Path(fh.name)
            os.fchmod(fh.fileno(), mode)
            json.dump(roster, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def register(env, roster_path, runtime_dir, cli_home, agents_dir=None):
    cid = env.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    root = env.get("ANTIGRAVITY_ROOT_CONVERSATION_ID", "").strip()
    if not UUID.fullmatch(cid) or (root and root.lower() != cid.lower()):
        raise RuntimeUnavailable("Run registration in the root Antigravity CLI session")
    exe = env.get("ANTIGRAVITY_AGENTAPI_EXE", "").strip()
    gemini_dir = env.get("ANTIGRAVITY_GEMINI_DIR", "").strip()
    app_data_dir = env.get("ANTIGRAVITY_APP_DATA_DIR", "").strip()
    if not _is_configured_cli_runtime(cli_home, exe, gemini_dir, app_data_dir):
        raise RuntimeUnavailable("The current tool shell does not identify the configured CLI runtime")
    expected = os.path.abspath(os.path.join(cli_home, "bin", "agentapi"))
    address = local_address(env.get("ANTIGRAVITY_LS_ADDRESS", "").strip())
    token = env.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not token:
        raise RuntimeUnavailable("The current tool shell has no Antigravity connection context")

    # Use the same lock as identity registration. Do not claim or change names.
    try:
        with open(Path(agents_dir or Path(roster_path).parent) / ".register_me.lock", "a", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            roster = json.loads(Path(roster_path).read_text(encoding="utf-8"))
            matches = [a for a in roster["agents"] if isinstance(a, dict)
                       and str(a.get("conversation_id") or a.get("session_id") or "").lower() == cid.lower()]
            if len(matches) != 1:
                raise RuntimeUnavailable("The current session is not a unique Antigravity roster entry")
            entry = matches[0]
            harness = entry.get("harness", "antigravity")
            if harness != "antigravity":
                raise RuntimeUnavailable("The current session is not a local Antigravity roster entry")
            if entry.get("antigravity_runtime") not in (None, "cli"):
                raise RuntimeUnavailable("The roster identifies this session as a different runtime")
            if entry.get("session_id") and entry.get("conversation_id") and (
                    entry["session_id"].lower() != entry["conversation_id"].lower()):
                raise RuntimeUnavailable("The roster session identifiers disagree")
            connection = Connection(address, token, str(Path(cli_home) / "brain"), expected, True)
            conversation_meta(cid, connection)
            # Mark the identity first so a missing record can never fall back to Hub.
            if entry.get("antigravity_runtime") != "cli":
                entry["antigravity_runtime"] = "cli"
                _save_roster(roster_path, roster)
            write_record(runtime_dir, cid, connection.address, token)
    except RuntimeUnavailable:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeUnavailable("Could not validate the current session against the shared roster") from None


def main():
    home = Path.home()
    parser = argparse.ArgumentParser(description="Register the current CLI session with Ovue")
    parser.add_argument("--agents-dir", default=str(home / ".gemini/config/agents"))
    parser.add_argument("--roster-path")
    parser.add_argument("--conversation-id", help="Require this ID to match the current tool session")
    args = parser.parse_args()
    if args.conversation_id and args.conversation_id.lower() != os.environ.get(
            "ANTIGRAVITY_CONVERSATION_ID", "").strip().lower():
        print("The requested identity is not the current tool session", file=sys.stderr)
        return 1
    roster = args.roster_path or os.environ.get("OVUE_ROSTER_PATH") or str(Path(args.agents_dir) / "roster.json")
    runtime = os.environ.get("OVUE_RUNTIME_DIR") or str(home / ".gemini/config/ovue/antigravity-runtime")
    cli_home = os.environ.get("OVUE_CLI_HOME") or str(home / ".gemini/antigravity-cli")
    try:
        register(os.environ, roster, runtime, cli_home, args.agents_dir)
    except RuntimeUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("Ovue CLI runtime registration updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

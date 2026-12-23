# Agent Roster & Name Pool

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared harness registration and recovery.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented Antigravity Remote Agents shared registration and --project-id support.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented remote Ovue registration, retired and archived name preservation, and name pool expansion.

## 1. Purpose

Provides shared schemas, a reusable agent name pool, and an automated boot tool for multi-agent projects without committing live session IDs or runtime state into product repositories.

## 2. Files

- `roles.schema.json`: schema for defining reusable agent roles (`id`, `name`, `description`).
- `roster.schema.json`: schema for tracking active agent sessions (`name`, `conversation_id`, `harness`, `role_id`, `project_id`).
- `profile.schema.json` & `profile.example.json`: per-agent identity and onboarding config.
- `boot.schema.json`: structured `{"boot": {"role": "...", "task": "..."}}` startup payload.
- `agent_names.md`: pool of 20 short (1-2 syllable) Nigerian names for claiming agent identities.
- `register_me.py`: CLI that claims the next free name, resolves the project from `--workspace` or `--project-id`, recovers existing identities with `--recover`, supports idempotent same-session retries with `--idempotent`, writes `profiles/<name>.json`, and registers the session in `roster.json`.
- `add_role.py`: CLI that adds a new role to `roles.schema.json` and appends `{id, name, description}` to `roles.json`.

## 3. Runtime Placement

Keep live `roles.json`, `roster.json`, `profiles/`, `register_me.py`, and `add_role.py` in a per-host runtime configuration directory (`~/.gemini/config/agents/`) outside product repositories.

## 4. Booting a New Agent

1. Open a new agent session in your target workspace and paste the `agents` Skill URL:
   `https://raw.githubusercontent.com/afroguy16/workbench/main/skills/agents/SKILL.md`
2. When the agent asks for the boot JSON, paste:
   ```json
   {
     "boot": {
       "role": "@dev",
       "task": "Optional: take ticket ..."
     }
   }
   ```
3. The agent runs `register_me.py`, reads its role doc and policies, and starts `task` (or waits if `task` is omitted).

## 5. Shared harness identities

Registration uses the same name pool, role and project registries, profile format and lock for local Antigravity (`antigravity`), Codex (`codex`), and Antigravity Remote Agents (`antigravity-remote`). New entries include `harness` and `conversation_id`, which holds the Antigravity conversation UUID, the Codex thread UUID, or the cloud Remote Agents conversation UUID. Existing entries without `harness` remain Antigravity entries. Ovue's CLI
registration adds `antigravity_runtime: "cli"` under the identity lock so
a missing runtime record cannot select Hub delivery. Codex entries also record the absolute `workspace_path` used to verify delivery. Antigravity Remote Agents entries do not require a local `workspace_path` and can map their project with either `--project-id` (project UUID or `@handle`) or `--workspace`.

The [identity skill](../skills/identity/SKILL.md) owns the boot and recovery commands. Set `--agents-dir` and `--projects-dir` when using a runtime directory outside the defaults. Keep live roster and profile files outside the repository. Registration claims a name under the shared lock and replaces each file atomically. Keep a backup of runtime state for recovery after a host failure.

## 6. Install or update identity for Codex

Use a Workbench checkout as `WORKBENCH`. The Codex skill location follows the [Codex skill discovery paths](https://learn.chatgpt.com/docs/build-skills). The shared agent directory defaults to the same location used by Antigravity. Set `AGENTS_DIR` to the existing shared directory if it differs.

```bash
: "${WORKBENCH:?Set WORKBENCH to the Workbench checkout}"
AGENTS_DIR="${AGENTS_DIR:-$HOME/.gemini/config/agents}"
CODEX_SKILLS="${CODEX_SKILLS:-$HOME/.agents/skills}"
install -d "$AGENTS_DIR" "$CODEX_SKILLS/identity" "$CODEX_SKILLS/agents"
install -m 0644 "$WORKBENCH/agents/register_me.py" "$AGENTS_DIR/register_me.py"
cp -R "$WORKBENCH/skills/identity/." "$CODEX_SKILLS/identity/"
cp -R "$WORKBENCH/skills/agents/." "$CODEX_SKILLS/agents/"
```

This updates the script and skill files only. It leaves the live roster, profiles, role registry, project registry and name pool in place. Back up customized skill instructions and the installed script before replacing them. If a skill does not appear, restart Codex and check for duplicate skills with the same name.

### 6.1 Initialize a new shared runtime

Skip this section when a shared runtime already exists. Reuse its role and project IDs and name pool. For a new host with no shared registry, the following initializes one development role and one project. Set `WORKSPACE` to the existing project directory and `PROJECTS_DIR` to the shared project registry directory if it differs from the default.

```bash
: "${WORKSPACE:?Set WORKSPACE to the existing project directory}"
AGENTS_DIR="${AGENTS_DIR:-$HOME/.gemini/config/agents}"
PROJECTS_DIR="${PROJECTS_DIR:-$HOME/.gemini/config/projects}"
python3 - "$WORKBENCH" "$AGENTS_DIR" "$PROJECTS_DIR" "$WORKSPACE" <<'PY'
import json
from pathlib import Path
import sys
import uuid

source, agents, projects, workspace = map(Path, sys.argv[1:])
workspace = workspace.resolve(strict=True)
if not workspace.is_dir():
    raise SystemExit("Workspace must be a directory")
files = [agents / "roles.json", agents / "roster.json", agents / "agent_names.md"]
if any(path.exists() for path in files) or (agents / "profiles").exists() or any(projects.glob("*.json")):
    raise SystemExit("Runtime state already exists. Reuse the shared registry.")
agents.mkdir(parents=True, exist_ok=True)
projects.mkdir(parents=True, exist_ok=True)
roles = {"roles": [{"id": str(uuid.uuid4()), "name": "dev", "description": "Developer",
                    "role_doc": "https://github.com/afroguy16/workbench/blob/main/roles/dev.md"}]}
project = {"id": str(uuid.uuid4()), "name": workspace.name,
           "projectResources": {"resources": [{"gitFolder": {"folderUri": workspace.as_uri()}}]}}
for path, content in [
    (files[0], json.dumps(roles, indent=2) + "\n"),
    (files[1], '{"agents": []}\n'),
    (files[2], (source / "agents/agent_names.md").read_text(encoding="utf-8")),
    (projects / "workbench-project.json", json.dumps(project, indent=2) + "\n"),
]:
    with path.open("x", encoding="utf-8") as file:
        file.write(content)
PY
```

### 6.2 Verify the installed workflow

Use an idle test session and its registered project workspace. With the default paths, the installed skill runs `python3 "$AGENTS_DIR/register_me.py" --role "@dev" --harness codex --session-id "$CODEX_THREAD_ID" --workspace "$WORKSPACE"`. Pass `--agents-dir "$AGENTS_DIR" --projects-dir "$PROJECTS_DIR"` if using nondefault paths. Recover with the same harness, session and agent directory and `--recover`. The result must name the same profile. A missing ID, unknown role or unmatched workspace fails before claiming a name. Do not register an existing session again to recover it.

## 7. Registering Antigravity Remote Agents

Antigravity Remote Agents run in an isolated cloud environment and do not mount the Ovue host's `~/.gemini/config/agents/` directory. Register a cloud session through Ovue's authenticated `POST $OVUE_URL/agents/register` endpoint (described in [Antigravity Remote Agents setup](../sidecars/ovue/README.md#7-antigravity-remote-agents-setup)) so the host `register_me.py` lock allocates a unique name without clashing with local or archived agents.

To register or recover directly on the Ovue host instead:

```bash
python3 ~/.gemini/config/agents/register_me.py \
  --role "@dev" \
  --harness antigravity-remote \
  --conversation-id "<cloud-conversation-uuid>" \
  --project-id "<project-uuid-or-handle>"
```

Pass `--workspace "<local-project-path>"` instead of `--project-id` if you prefer matching by local folder URI. Recover the same identity without claiming a duplicate name:

```bash
python3 ~/.gemini/config/agents/register_me.py \
  --recover \
  --harness antigravity-remote \
  --conversation-id "<cloud-conversation-uuid>"
```

Once registered, Ovue routes `@handle`, role, and project messages to the agent's durable inbox as described in [Antigravity Remote Agents setup](../sidecars/ovue/README.md#7-antigravity-remote-agents-setup).

### 7.1 Retiring names and expanding the pool

Agent names are permanent attribution records across commits, pull requests, and reviews. Never recycle a retired or archived name:

- In runtime `agent_names.md`, mark a retired identity with `Retired` or `Archived` (any status other than `Not Taken`). `register_me.py` only allocates rows whose status is literally `Not Taken`.
- Keep retired profile JSON files in `profiles/` or move them to `archive/`, `archived_profiles/`, or `retired/` under `~/.gemini/config/agents/`. `register_me.py` scans all four directories (including archived `roster.json` snapshots) and skips every matching name even if its row in `agent_names.md` still reads `Not Taken`.
- When free `Not Taken` names run low (or `POST /agents/register` returns HTTP `409` with no unused names available), expand the pool by appending new numbered rows with unique short names (letters, digits, `_`, or `-` only) and `Not Taken` status to the host's runtime `agent_names.md` and to [`agents/agent_names.md`](agent_names.md).

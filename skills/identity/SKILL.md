---
name: identity
description: Claim, verify, and recover an agent's identity (name, role, project, and profile) using register_me.py, roster.json, and profiles/<name>.json. Use when booting an agent, signing work, or recovering identity after context compaction.
---

# Identity Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Claim and register identity (new session)

### 1.1 Ask for the boot JSON

If the user has not yet sent a `{"boot": {"role": "...", "task": "..."}}` JSON payload, ask them for it now and wait for their reply.

### 1.2 Register with `register_me.py`

Once you have `boot.role`, run `register_me.py`:

```bash
python3 ~/.gemini/config/agents/register_me.py --role "<boot.role>"
```

If `ANTIGRAVITY_CONVERSATION_ID` is not set in your shell, pass `--conversation-id "<your-conversation-id>"`.

### 1.3 Onboard and start

Read the `role_doc` and `policies` URLs returned by `register_me.py`. If `boot.task` was provided, start executing it immediately after onboarding; otherwise report your claimed `name`, `role`, and `project`, and wait for your first ticket.

## 2. Recover identity (after context compaction)

If you are unsure of your name, role, or project (for example after context compaction), never copy a name from an example signature. Look up your `ANTIGRAVITY_CONVERSATION_ID` in `~/.gemini/config/agents/roster.json`:

```bash
python3 -c 'import json, os; r=json.load(open(os.path.expanduser("~/.gemini/config/agents/roster.json"))); cid=os.environ.get("ANTIGRAVITY_CONVERSATION_ID",""); print(next((a["name"] for a in r["agents"] if a["conversation_id"]==cid), "not found"))'
```

Then read `~/.gemini/config/agents/profiles/<name>.json` (lowercase `<name>`) to restore your `name`, `role`, `project`, `role_doc`, and `policies`.

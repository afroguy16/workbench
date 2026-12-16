---
name: identity
description: Claim or recover an agent identity in the shared Workbench roster for Antigravity or Codex. Use when booting, signing work, or recovering identity after context compaction.
---

# Identity Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: added shared Codex registration and recovery.

## 1. Claim and register identity

### 1.1 Ask for the boot JSON

If the user has not yet sent a `{"boot": {"role": "...", "task": "..."}}` payload, ask for it and wait.

### 1.2 Register with `register_me.py`

Run the script with the boot role. It detects `ANTIGRAVITY_CONVERSATION_ID` or `CODEX_THREAD_ID` when exactly one is set.

```bash
python3 ~/.gemini/config/agents/register_me.py --role "<boot.role>"
```

If the harness or ID cannot be detected, pass `--harness antigravity --conversation-id "<conversation-id>"` or `--harness codex --session-id "<thread-uuid>"`. Run from the intended project workspace or pass `--workspace` with its path. Both harnesses use the same name pool, roles, project registry, roster and profiles.

### 1.3 Onboard and start

Read the `role_doc` and `policies` URLs returned by the script. If `boot.task` was provided, start it after onboarding. Otherwise report the claimed name, role and project and wait for a ticket.

## 2. Recover identity

After context compaction, recover the existing identity without claiming another name. Use the same harness ID as at registration.

```bash
python3 ~/.gemini/config/agents/register_me.py --recover
```

Pass the explicit harness and ID options from [registration](#1-claim-and-register-identity) when the environment does not identify the session. The command looks up the shared roster and reads the matching profile. If the ID is missing, unknown or ambiguous, stop and establish the correct ID before signing work. Read the profile's role and policy links to restore context.

---
name: identity
description: Claim or recover an agent identity in the shared Workbench roster for Antigravity, Antigravity Remote Agents, or Codex. Use when booting, signing work, or recovering identity after context compaction.
---

# Identity Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: clarified installed Codex boot and recovery.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented Antigravity Remote Agents registration and recovery.

## 1. Claim and register identity

### 1.1 Ask for the boot JSON

Use the same [boot JSON](https://github.com/afroguy16/workbench/blob/main/agents/boot.schema.json) for Antigravity, Antigravity Remote Agents, and Codex. For example, `{"boot": {"role": "@dev", "task": "Take ticket 123"}}`. The task is optional. Ask for the payload if the user has not provided one.

### 1.2 Register with `register_me.py`

Run the installed script with the boot role. It detects `ANTIGRAVITY_CONVERSATION_ID` or `CODEX_THREAD_ID` when exactly one is set.

```bash
python3 ~/.gemini/config/agents/register_me.py --role "<boot.role>"
```

If the harness or ID cannot be detected, pass one of:

- Local Antigravity: `--harness antigravity --conversation-id "<conversation-id>"`
- Codex: `--harness codex --session-id "<thread-uuid>"`
- Antigravity Remote Agents (run on the Ovue host, mapping the cloud session UUID into the shared roster): `--harness antigravity-remote --conversation-id "<cloud-conversation-uuid>" --project-id "<project-uuid-or-handle>"`

Run from the intended project workspace or pass `--workspace` with its path (or `--project-id` when registering a cloud session on a host without a local checkout). For Codex, use the current thread UUID supplied by the runtime. Never substitute another thread. All three harnesses share the same name pool, roles, project registry, roster and profiles.

If the script or flags are missing, follow the [installation and update guide](https://github.com/afroguy16/workbench/blob/main/agents/README.md#6-install-or-update-identity-for-codex). For a nondefault runtime, invoke `register_me.py` from its installed location and pass `--agents-dir` and `--projects-dir`. If `boot.profile` is supplied for an existing identity, use recovery and confirm it matches the returned profile. Do not claim a new name.

### 1.3 Onboard and start

Read the `role_doc` and `policies` URLs returned by the script. If `boot.task` was provided, start it after onboarding. Otherwise report the claimed name, role and project and wait for a ticket. For Antigravity Remote Agents, receive queued Ovue messages and acknowledge them using [Antigravity Remote Agents setup](https://github.com/afroguy16/workbench/blob/main/sidecars/ovue/README.md#7-antigravity-remote-agents-setup).

## 2. Recover identity

After context compaction, recover the existing identity without claiming another name. Use the same harness ID as at registration.

```bash
python3 ~/.gemini/config/agents/register_me.py --recover
```

Pass the explicit harness and ID options from [registration](#1-claim-and-register-identity) when the environment does not identify the session (for example `--recover --harness antigravity-remote --conversation-id "<cloud-conversation-uuid>"` on the Ovue host). The command looks up the shared roster and reads the matching profile. If the ID is missing, unknown or ambiguous, stop and establish the correct ID before signing work. Read the profile's role and policy links to restore context.

---
name: identity
description: Claim or recover an agent identity in the shared Workbench roster for Antigravity, Antigravity Remote Agents, or Codex. Use when booting, signing work, or recovering identity after context compaction.
---

# Identity Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: clarified installed Codex boot and recovery.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented Antigravity Remote Agents registration and recovery.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: added authenticated Ovue remote registration flow for cloud agents.

Updated 23 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: documented CLI runtime recovery.

## 1. Claim and register identity

### 1.1 Ask for the boot JSON

Use the same [boot JSON](https://github.com/afroguy16/workbench/blob/main/agents/boot.schema.json) for Antigravity, Antigravity Remote Agents, and Codex. For example, `{"boot": {"role": "@dev", "task": "Take ticket 123"}}`. The task is optional. Ask for the payload if the user has not provided one.

### 1.2 Register locally with `register_me.py`

When running on a host with `~/.gemini/config/agents/`, run the installed script with the boot role. It detects `ANTIGRAVITY_CONVERSATION_ID` or `CODEX_THREAD_ID` when exactly one is set.

```bash
python3 ~/.gemini/config/agents/register_me.py --role "<boot.role>"
```

If the harness or ID cannot be detected, pass one of:

- Local Antigravity: `--harness antigravity --conversation-id "<conversation-id>"`
- Codex: `--harness codex --session-id "<thread-uuid>"`
- Antigravity Remote Agents (host-side override): `--harness antigravity-remote --conversation-id "<cloud-conversation-uuid>" --project-id "<project-uuid-or-handle>"`

Run from the intended project workspace or pass `--workspace` with its path (or `--project-id` when registering a cloud session on a host without a local checkout). For Codex, use the current thread UUID supplied by the runtime. Never substitute another thread. All three harnesses share the same name pool, roles, project registry, roster and profiles. Retired and archived names are never recycled (see [retiring names and expanding the pool](https://github.com/afroguy16/workbench/blob/main/agents/README.md#71-retiring-names-and-expanding-the-pool)).

If the script or flags are missing, follow the [installation and update guide](https://github.com/afroguy16/workbench/blob/main/agents/README.md#6-install-or-update-identity-for-codex). For a nondefault runtime, invoke `register_me.py` from its installed location and pass `--agents-dir` and `--projects-dir`. If `boot.profile` is supplied for an existing identity, use recovery and confirm it matches the returned profile. Do not claim a new name.

### 1.3 Register from Antigravity Remote Agents via Ovue

Cloud agents do not mount the host's `~/.gemini/config/agents/` directory and must never pick names directly from the repository template `agents/agent_names.md`. Call the Ovue host's authenticated registration endpoint using `OVUE_URL` and the host-scoped `OVUE_SECRET` Network Secret so the host lock allocates the next free name without clashing with active, retired, or archived names:

```bash
curl -fsS -X POST \
  -H "Authorization: Bearer $OVUE_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"role": "<boot.role>", "harness": "antigravity-remote", "conversation_id": "<cloud-conversation-uuid>", "project_id": "<project-uuid-or-handle>"}' \
  "$OVUE_URL/agents/register"
```

Retries from the same `(harness, conversation_id)` with the same role and project return HTTP `200` idempotently with the existing identity (`already_registered: true`) without claiming another name. See [Antigravity Remote Agents setup](https://github.com/afroguy16/workbench/blob/main/sidecars/ovue/README.md#7-antigravity-remote-agents-setup) for Network Secrets setup and troubleshooting.

### 1.4 Onboard and start

For a local CLI session, check the `ovue_cli_runtime` result as described in section 2 before relying on native Ovue delivery.

Read the `role_doc` and `policies` URLs returned by `register_me.py` or `POST /agents/register`. If `boot.task` was provided, start it after onboarding. Otherwise report the claimed name, role and project and wait for a ticket. For Antigravity Remote Agents, receive queued Ovue messages and acknowledge them using [Antigravity Remote Agents setup](https://github.com/afroguy16/workbench/blob/main/sidecars/ovue/README.md#7-antigravity-remote-agents-setup).

## 2. Recover identity

For a local Antigravity CLI remote-control session, identity registration and recovery also refresh its private Ovue runtime connection when the installed helper is present. Check `ovue_cli_runtime` in the result. If it is `helper_not_installed`, update the Ovue sidecar and identity script together. If it is `different_session`, recover from the requested session's own tool shell. If it is `registration_failed`, run the [CLI runtime registration procedure](https://github.com/afroguy16/workbench/blob/main/sidecars/ovue/README.md#9-local-antigravity-hub-and-cli-remote-control-sessions) from the session's own tool shell. Repeat recovery after a daemon restart. An idle session cannot refresh until it runs a tool turn. Never copy or print connection keys.

After context compaction, recover the existing identity without claiming another name. Use the same harness ID as at registration.

```bash
python3 ~/.gemini/config/agents/register_me.py --recover
```

Pass the explicit harness and ID options from [local registration](#12-register-locally-with-register_mepy) when the environment does not identify the session (for example `--recover --harness antigravity-remote --conversation-id "<cloud-conversation-uuid>"` on the Ovue host). From a cloud VM without host filesystem access, repeat the same `POST "$OVUE_URL/agents/register"` call from [remote registration](#13-register-from-antigravity-remote-agents-via-ovue) to retrieve the existing identity idempotently. The command looks up the shared roster and reads the matching identity. If the ID is missing, unknown or ambiguous, stop and establish the correct ID before signing work. Read the returned role and policy links to restore context.

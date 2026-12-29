---
name: browse-bridge
description: Connect a user's paired local Chrome browser to a remote agent session via Browse and an SSH tunnel. Use when setting up, verifying, reconnecting, or driving a user's real browser session from a remote host.
---

# Browse bridge

Author: Ola · Driver: Jonathan
Updated 29 Dec 2026 by Ebi (Antigravity Agent) · Driver: Jonathan: generalized for public reuse across any computer and remote host.

## Purpose

Browse connects a user's real Chrome session on their local computer to a remote agent session. It consists of three pieces:

1. The **Browse extension** in the user's local Chrome profile.
2. The **Browse relay** on the remote host (exposed to agents through the `browse` CLI or MCP tools).
3. An **SSH tunnel** forwarding the relay port (`19988`) between the remote host and the user's local computer.

Use this bridge only for browser tasks the user authorized. Do not treat it as generic permission to explore unrelated tabs or accounts.

## Restore and verify access

1. On the remote host, check `browse status --json` (typically `~/.local/bin/browse` if not on `PATH`). Confirm `connected: true`, then list tabs with `browse tabs --json '{}'`.
2. If the relay is stopped, start it by running a Browse CLI command (for example, `browse tabs --json '{}'`) and check status again.
3. If the relay is running but the browser is offline (`pairingState: "paired-offline"`), confirm that the SSH tunnel is open on the user's local computer and that the Browse extension is enabled in the paired Chrome profile. The extension normally reconnects automatically. Do not reinstall or re-pair an existing `paired-offline` setup.
4. If no tabs appear, Chrome may still be connected. Open a task tab with `browse navigate <URL>`, or ask the user to click the Browse toolbar button on an already-open tab to lend it to the agent. Confirm the tab appears before claiming access to it.
5. Pair again only when status says the browser is unknown or unpaired. Follow the `nextStep` shown by `browse status --json` and use a fresh one-time pairing code.

Treat the live connection status and tab list as the source of truth rather than any browser label name.

## Start the SSH tunnel

On the user's local computer, forward the Browse relay port (`19988`) from the remote host and leave the terminal open while working:

```sh
ssh -N -L 19988:127.0.0.1:19988 <remote-user>@<remote-host>
```

If a task also needs to view a local service running on the remote host, forward that port explicitly as needed. Restarting SSH briefly interrupts Browse; check `browse status --json` after it reconnects.

## Using the bridge

- Open a task-specific tab or use a tab the user has lent, and stay strictly within the requested site and workflow.
- Browse can read page content, navigate, click, fill forms, take screenshots, inspect console or network activity, and hand control back to the user for login, 2FA, or other human-only steps.
- Confirm the live tab and page state before reporting results. Do not assume a page load means the user is signed in or that a task succeeded.
- Prefer MCP tools when available; otherwise use the `browse` CLI (`status`, `tabs`, `navigate`, `snapshot`, and interaction commands). If neither is available in the session, report that limitation instead of claiming access to the user's Chrome.

For installation, supported browsers, commands, and security details, refer to the [official Browse README](https://github.com/anomalyco/browse).

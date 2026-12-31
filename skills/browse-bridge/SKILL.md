---
name: browse-bridge
description: Connect a user's paired Chrome browser to an agent session via Browse, either locally on the same computer or from a remote host over an SSH tunnel. Use when setting up, verifying, reconnecting, or driving a user's real browser session.
---

# Browse bridge

Author: Ola · Driver: Jonathan
Updated 29 Dec 2026 by Ebi (Antigravity Agent) · Driver: Jonathan: generalized for public reuse across local and remote agent sessions.
Updated 31 Dec 2026 by Tolu (Dev Agent) · Driver: Jonathan: removed numbering from prose paragraphs per documentation style 1.1.

## 1. Purpose

Browse lets an agent borrow a user's real Chrome session (including signed-in sites and normal browser context). It has two core pieces, plus an optional SSH tunnel when the agent runs on a remote host:

- The **Browse extension** in the user's Chrome profile.
- The **Browse relay** (exposed to agents through the `browse` CLI or MCP tools on port `19988`).
- An **SSH tunnel** (only needed when the agent runs on a different machine from Chrome).

Use this bridge only for browser tasks the user authorized. Do not treat it as generic permission to explore unrelated tabs or accounts.

## 2. Choose the connection mode

### 2.1 Same computer (local agent)

When the agent and Chrome run on the same computer, **no SSH tunnel is needed**. Keep the Browse extension enabled in Chrome and run `browse` (or Browse MCP tools) locally against the default local relay port (`19988`).

### 2.2 Remote host (SSH tunnel)

When the agent runs on a remote host, forward the Browse relay port (`19988`) from the remote host to the local port on the computer running Chrome, and leave the terminal open while working:

```sh
ssh -N -L 19988:<local-loopback>:19988 <remote-user>@<remote-host>
```

If a task also needs to view a local service running on the remote host, forward that port explicitly as needed. Restarting SSH briefly interrupts Browse; check `browse status --json` after it reconnects.

## 3. Restore and verify access

1. On the machine running the agent, check `browse status --json` using the installed `browse` CLI. Confirm `connected: true`, then list tabs with `browse tabs --json '{}'`.
2. If the relay is stopped, start it by running a Browse CLI command (for example, `browse tabs --json '{}'`) and check status again.
3. If the relay is running but the browser is offline (`pairingState: "paired-offline"`), confirm that the Browse extension is enabled in the paired Chrome profile (and, for remote sessions, that the SSH tunnel is open). The extension normally reconnects automatically. Do not reinstall or re-pair an existing `paired-offline` setup.
4. If no tabs appear, Chrome may still be connected. Open a task tab with `browse navigate <URL>`, or ask the user to click the Browse toolbar button on an already-open tab to lend it to the agent. Confirm the tab appears before claiming access to it.
5. Pair again only when status says the browser is unknown or unpaired. Follow the `nextStep` shown by `browse status --json` and use a fresh one-time pairing code.

Treat the live connection status and tab list as the source of truth rather than any browser label name.

## 4. Using the bridge

- Open a task-specific tab or use a tab the user has lent, and stay strictly within the requested site and workflow.
- Browse can read page content, navigate, click, fill forms, take screenshots, inspect console or network activity, and hand control back to the user for login, 2FA, or other human-only steps.
- Confirm the live tab and page state before reporting results. Do not assume a page load means the user is signed in or that a task succeeded.
- Prefer MCP tools when available; otherwise use the `browse` CLI (`status`, `tabs`, `navigate`, `snapshot`, and interaction commands). If neither is available in the session, report that limitation instead of claiming access to the user's Chrome.

## 5. Reference

For installation, supported browsers, commands, and security details, refer to the [official Browse README](https://github.com/anomalyco/browse).

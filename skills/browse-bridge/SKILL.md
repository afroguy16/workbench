---
name: browse-bridge
description: Use a user's paired local Chrome browser from a remote agent session via Browse and an SSH tunnel for signed-in web work and manual UI testing. Use when setting up, verifying, reconnecting, or using the Browse bridge.
---

# Browse bridge

Author: Ola · Driver: Jonathan
Updated 29 Dec 2026 by Ebi (Antigravity Agent) · Driver: Jonathan: sanitized for public reuse across any computer and remote host.

## Purpose

Browse connects a user's real Chrome session on their local computer to a remote agent session. A browser extension connects Chrome to the Browse relay on the remote host, and an SSH tunnel carries the connection between them. When available, a remote session can use Browse through its MCP integration or through the installed `browse` CLI on the host.

Use this bridge for tasks that need the user's actual browser context, such as a signed-in web service or manual UI testing of a local app worktree in real Chrome. Do not treat it as generic permission to explore accounts: stay strictly within the task the user authorized.

## Restore and verify access

1. On the remote host, check `browse status --json` (usually `~/.local/bin/browse` if not on `PATH`). Confirm `connected: true`, then list tabs with `browse tabs --json '{}'`.
2. If the relay is stopped, start it by running a Browse CLI command (for example, `browse tabs --json '{}'`) and check status again.
3. If the relay is running but the paired browser is offline (`pairingState: "paired-offline"`), confirm that the SSH tunnel is open on the user's local computer and that the Browse extension is enabled in the paired Chrome profile. The extension normally reconnects automatically. Do not reinstall or re-pair an existing `paired-offline` setup.
4. If no tabs appear, Chrome may still be connected. Open a task tab with `browse navigate <URL>`, or ask the user to click the Browse toolbar button on an already-open tab to lend that tab to the agent. Confirm the tab appears before claiming access to it.
5. Pair again only when status says the browser is unknown or unpaired. Follow the `nextStep` shown by `browse status --json` and use a fresh one-time pairing code.

Treat the live connection status and tab list as the source of truth rather than any browser label name.

## Start the local-to-host SSH tunnel

Forward the Browse relay port (default `19988`) from the remote host to localhost on the user's local computer. Add optional app ports only when testing a local frontend or backend worktree. Leave the terminal open while working:

```sh
ssh -N -L 19988:127.0.0.1:19988 <remote-user>@<remote-host>
```

With optional local UI test ports:

```sh
ssh -N -L 19988:127.0.0.1:19988 -L <frontend-port>:127.0.0.1:<frontend-port> -L <backend-port>:127.0.0.1:<backend-port> <remote-user>@<remote-host>
```

Restarting SSH briefly interrupts Browse; check `browse status --json` after it reconnects.

## Use cases

### Signed-in web work

Open a task-specific tab or use a tab the user has lent, then inspect and interact with only the requested site and workflow. Browse can read page content, navigate, click, fill forms, take screenshots, inspect console or network activity, and hand control back to the user for login, 2FA, or other human-only steps. Confirm the live tab and page state before reporting results. Do not assume a page load means the user is signed in or that a task succeeded.

### Local app UI testing

When manual visual verification is needed for an unmerged worktree, start its frontend and backend on the remote host using isolated test data, forward those ports through the SSH tunnel, and open `http://localhost:<frontend-port>` in the paired local Chrome. Exercise the acceptance criteria, capture browser evidence, then stop the temporary services and remove temporary data. Do not use shared deployed environments or production data for local worktree tests.

## Tool reference

The Browse CLI and MCP tools expose the same browser bridge. Prefer MCP tools when present. Otherwise use the `browse` CLI (`status`, `tabs`, `navigate`, `snapshot`, and interaction commands). If a session has neither the Browse MCP tools nor the CLI, report that concrete limitation instead of claiming access to the user's real Chrome.

For installation, supported browsers, commands, and security details, refer to the [official Browse README](https://github.com/anomalyco/browse).

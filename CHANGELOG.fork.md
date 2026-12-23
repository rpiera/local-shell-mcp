# Downstream changelog

This file documents downstream changes relative to upstream
[local-shell-mcp v6.1.6](https://github.com/fwerkor/local-shell-mcp/tree/v6.1.6).
It does not replace the original project's release history.

## 6.1.6+imremote.4 — source release candidate

- Prepare a source-only fork with explicit upstream attribution and installation instructions.
- Retain the upstream release and Pages workflows as inactive references. Keep the validation matrix active without package, container or Pages publication.
- Include the original license texts for all dependencies bundled in the inline terminal, including in its self-contained HTML resource.
- Deny unrelated routes and methods at the terminal-only public hostname in the controller, in addition to the documented external proxy allowlist and existing worker-bound bearer checks.
- Default the Compose build to this checkout rather than pulling an upstream image by mistake; keep independent container names and credentials.

## 6.1.6+imremote.3

- Add an optional private Unix socket for a read-only, sanitized snapshot of the live worker roster. No public HTTP endpoint or additional administrative token.

## 6.1.6+imremote.2

- Handle late terminal-device attribute responses during remote PTY startup, avoiding spurious terminal output; preserve reconnect and resize behavior.

## 6.1.6+imremote.1

- Synchronize downstream version declarations for Python and DSH and derive Docker-compatible tags from the canonical version.
- Introduce the inline xterm.js MCP App, with session selection and persistent remote shell access directly in the conversation.
- Recover terminal context and credentials across host remounts; isolate the optional public terminal origin and restrict it to the selected worker.
- Correct verified GNOME window geometry and portal input handling.
- Keep worker HTTP credentials out of subprocess argument lists.

The initial downstream reconciliation builds on upstream's existing controller,
worker protocols, Live Workspace, UI, authentication and desktop tooling.

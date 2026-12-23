# Local Shell MCP — downstream fork

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A source-only fork of [fwerkor/local-shell-mcp](https://github.com/fwerkor/local-shell-mcp), maintained by [Raul Piera](https://github.com/rpiera). It builds on upstream [v6.1.6](https://github.com/fwerkor/local-shell-mcp/tree/v6.1.6), retaining its original authorship, history, license and functionality.

The focus of this fork is integrating the existing controller and its remote development machines more closely with MCP clients such as ChatGPT, especially through a compact interactive terminal directly in the conversation. The controller, remote workers, dynamic MCP servers, native desktop use and WebUI are upstream capabilities; this fork extends them rather than reimplementing them.

## What's different

| Area | Downstream changes |
|---|---|
| Inline terminal | A first-class MCP App using xterm.js. Open a persistent remote shell in the conversation, select sessions, reconnect and resize, including inline and fullscreen views. |
| Remote terminal | Reconciliation of terminal context on host remounts, a native reverse WebSocket/PTY path, and handling of late device reports during PTY startup. |
| Deployment | Optional separate HTTPS/WSS origin for the terminal, restricted to the selected worker and live-channel bearer. A controller-side path/method allowlist complements the dedicated proxy. |
| Worker transport | Prevent worker HTTP authorization headers from appearing in subprocess arguments. |
| Linux desktop | Corrections to verified GNOME window geometry and portal pointer/input handling. |
| Operations | Opt-in private Unix socket for a read-only, sanitized view of the live worker roster. |
| Maintenance | Downstream versions derived from the upstream version and synchronized across the Python and DSH source declarations. |

The existing Live Workspace MCP App remains available. The inline terminal is an additional, smaller interaction surface, not a replacement for the WebUI or a separate controller.

![Inline terminal MCP App running Python commands in a Linux shell](docs/assets/inline-terminal-demo.png)

*The compiled inline terminal in an isolated MCP App demo host, connected to a real Bash PTY.*

## Architecture

```text
MCP client / conversation                  Upstream WebUI
         |                                       |
         | MCP (private authenticated endpoint)  |
         +-------------------+-------------------+
                             |
                        Controller ---- External MCP servers
                             |
                      outbound-connected workers
                             |
                     persistent remote shells

Inline terminal widget -- HTTPS/WSS --> terminal-only proxy
                                            |
                                     same Controller
```

The AI model can remain accessible through its usual client; no model needs to run on the development machine. Worker processes, project files and persistent shells reside in the selected execution environment. A worker has the authority of its runtime user. Isolate that environment appropriately; workspace scoping is not a host security boundary.

## Get started from source

This fork is distributed as **source code only**. Upstream PyPI, npm, Docker, Snap, VS Code and standalone binary releases are the original project's distributions, not this fork.

Use a separate checkout and an isolated development machine, VM or container. Do not reuse the configuration or identity of an existing controller or enrolled worker.

```bash
git clone --branch fork/6.1.6 https://github.com/rpiera/local-shell-mcp.git
cd local-shell-mcp
```

For a local container build, see [Fork deployment](FORK-DEPLOYMENT.md). It starts the controller on a loopback port with generated OAuth credentials; nothing is published to the internet by default. To expose the MCP interface to a remote client, follow upstream's authenticated deployment and worker enrollment guides for the controller. If the inline widget additionally needs a publicly reachable endpoint, follow the separate terminal-only proxy instructions in the same deployment guide.

For source development, use Python 3.11+ and Bun 1.3.14 (the version used by the upstream Docker build):

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
(cd ui && bun install --frozen-lockfile && bun run build:web)
python scripts/check-release-version.py --check-source
```

Use the [upstream v6.1.6 documentation](https://github.com/fwerkor/local-shell-mcp/tree/v6.1.6/docs) for controller configuration, OAuth, worker enrollment, permissions and native capabilities. The inherited documentation in this checkout also describes upstream installation and release methods; its external package/image links intentionally refer to upstream, not downstream artifacts.

## Security and limitations

- The terminal-only public origin is optional and disabled by default. Never expose the entire controller to make the inline terminal work.
- The terminal uses the existing live-channel credential and selected-worker restrictions, not a general-purpose CLI token. Keep the controller and worker credentials private and use separate identities for separate installations.
- Tests and operational validation of the downstream changes focus on Linux. GNOME/Wayland geometry and physical Unicode input still have limitations; upstream graphical backends remain available.
- The public terminal depends on MCP App host support and network reachability. Reconnect and resize have been tested, but other clients and graphical environments may differ.
- An interrupted in-flight logical session may remain marked active after a controller recreation. This does not imply that the associated operation is still running; inspect it before attempting any retry.

## Versions and development

Downstream versions use `<upstream-version>+imremote.<revision>` (for example, `6.1.6+imremote.4`). This distinguishes the fork from official upstream releases. See the [downstream changelog](CHANGELOG.fork.md) for the corresponding changes.

The active CI workflow validates source, builds and tests. The original distribution workflows are retained as [inactive reference templates](.github/upstream-workflows/README.md), not connected to package registries and not authorized to publish under upstream's namespaces.

## Credits and licensing

The original project is [local-shell-mcp by fwerkor and contributors](https://github.com/fwerkor/local-shell-mcp). Its application code is licensed under the [MIT license](LICENSE); the original copyright and history are retained. The downstream changes are maintained separately and do not imply endorsement or affiliation with upstream.

See [WebUI third-party notices](ui/static/third-party-notices.txt) and [inline terminal third-party notices](ui/static/terminal-third-party-notices.txt) for bundled components. For upstream issues and features, consult the original project; for downstream changes, use this fork's issue tracker.

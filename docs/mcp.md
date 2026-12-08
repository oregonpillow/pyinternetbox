# MCP server

`ibox mcp` is an [MCP](https://modelcontextprotocol.io/) server: it lets an AI app such as [OpenCode](https://opencode.ai/) or Claude Desktop look at your router, e.g. "which devices are on the Wi-Fi?" or "why is my internet slow?", and change settings if you allow it. The app starts the server itself and talks to it over stdio, on your computer.

It needs the optional `mcp` dependencies: `pip install "pyinternetbox[mcp]"`, or no install at all with `uvx --from "pyinternetbox[mcp]" ibox mcp`.

![OpenCode answering "what devices are connected to my wifi?" with the ibox MCP server](mcp-example.jpg)

## Setup

Every app starts the server with the same command, `uvx --from "pyinternetbox[mcp]" ibox mcp`, and passes it the router password in the environment variable `IB_PASSWORD`. What differs is where you add it, and how it refers to the password: see your app below. Options for the router, e.g. `-H`, go before `mcp`, and the server's options after it:

```sh
uvx --from "pyinternetbox[mcp]" ibox -H 192.168.1.1 mcp --allow-writes
```

Most apps can take the password from the environment they run in, so it isn't written in their settings: e.g. `export IB_PASSWORD='…'` in your shell before you start the app. The first start downloads pyinternetbox, which can take some seconds.

### OpenCode

Add the server to `opencode.json` in a project, or to `~/.config/opencode/opencode.json` for every project:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "ibox": {
        "type": "local",
        "command": ["uvx", "--from", "pyinternetbox[mcp]", "ibox", "mcp"],
        "environment": {
          "IB_PASSWORD": "{env:IB_PASSWORD}"
        }
      }
    }
  }
}
```

`{env:IB_PASSWORD}` takes the password from the environment OpenCode runs in. `opencode mcp list` checks that the server starts. See also [OpenCode's MCP docs](https://opencode.ai/docs/mcp-servers/).

### Claude Code

```sh
claude mcp add --scope user --env 'IB_PASSWORD=${IB_PASSWORD}' --transport stdio ibox -- uvx --from "pyinternetbox[mcp]" ibox mcp
```

`--scope user` adds it for all your projects. The single quotes keep `${IB_PASSWORD}` as it's written, so Claude Code saves the reference, not the password, and takes the password from the environment it runs in. `claude mcp list` checks that the server starts, and warns if `IB_PASSWORD` isn't set. See also [Claude Code's MCP docs](https://code.claude.com/docs/en/mcp).

### Claude Desktop

In Claude Desktop's settings, open **Developer** and click **Edit Config**. This opens `claude_desktop_config.json`, in `~/Library/Application Support/Claude/` on macOS and in `%APPDATA%\Claude\` on Windows. Add the server to its `mcpServers`:

```json
{
  "mcpServers": {
    "ibox": {
      "command": "/Users/you/.local/bin/uvx",
      "args": ["--from", "pyinternetbox[mcp]", "ibox", "mcp"],
      "env": {
        "IB_PASSWORD": "your router password"
      }
    }
  }
}
```

- Claude Desktop doesn't start the server from your shell, so it needs the full path of `uvx`: `which uvx` shows it (`where uvx` on Windows).
- It doesn't pass your environment variables on either, so the password is written in the file.
- Quit Claude Desktop completely and open it again to start the server. If its tools don't show up, the server's log is `~/Library/Logs/Claude/mcp-server-ibox.log` on macOS.

See also [Connect to local MCP servers](https://modelcontextprotocol.io/docs/develop/connect-local-servers).

### VS Code (GitHub Copilot)

Add the server to `~/.copilot/mcp-config.json` for all your workspaces, or to `.mcp.json` at the root of a workspace. The GitHub Copilot CLI reads the same files.

```json
{
  "mcpServers": {
    "ibox": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "pyinternetbox[mcp]", "ibox", "mcp"],
      "env": {
        "IB_PASSWORD": "${IB_PASSWORD}"
      },
      "tools": ["*"]
    }
  }
}
```

`${IB_PASSWORD}` takes the password from the environment VS Code runs in. **MCP: List Servers** in the Command Palette shows the server and can start it. VS Code's older `.vscode/mcp.json` has another format: see [VS Code's MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).

### Codex

Add the server to `~/.codex/config.toml`:

```toml
[mcp_servers.ibox]
command = "uvx"
args = ["--from", "pyinternetbox[mcp]", "ibox", "mcp"]
env_vars = ["IB_PASSWORD"]
startup_timeout_sec = 60
```

`env_vars` passes `IB_PASSWORD` on from the environment Codex runs in. `startup_timeout_sec` gives the first start, which downloads pyinternetbox, more than the default 10 seconds. `codex mcp list` shows the server, and `/mcp` in a session shows its tools. See also [Codex's MCP docs](https://developers.openai.com/codex/mcp).

### Gemini CLI

Add the server to `~/.gemini/settings.json`:

```json
{
  "mcpServers": {
    "ibox": {
      "command": "uvx",
      "args": ["--from", "pyinternetbox[mcp]", "ibox", "mcp"],
      "env": {
        "IB_PASSWORD": "${IB_PASSWORD}"
      }
    }
  }
}
```

Gemini CLI doesn't pass on environment variables with `PASSWORD` in their name unless they're in `env`, so the server needs this line. `/mcp list` in a session shows the server and its tools: it starts only in folders you trust. See also [Gemini CLI's MCP docs](https://geminicli.com/docs/tools/mcp-server/).

### Hermes Agent

Add the server to `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  ibox:
    command: uvx
    args: ["--from", "pyinternetbox[mcp]", "ibox", "mcp"]
    env:
      IB_PASSWORD: "${IB_PASSWORD}"
```

And the password to `~/.hermes/.env`, as `IB_PASSWORD=…`. Hermes passes a server only the variables in its `env`, and takes `${IB_PASSWORD}` from `~/.hermes/.env` or the environment it runs in. `hermes mcp test ibox` checks that the server starts and lists its tools, and `/reload mcp` adds them to sessions that are open. See also [Hermes Agent's MCP docs](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp).

### Other apps

Most other apps take the `mcpServers` JSON of Claude Desktop, each in its own file and with its own way to refer to an environment variable, e.g. `${env:IB_PASSWORD}` in Cursor's `~/.cursor/mcp.json`: see your app's MCP docs. An app started from the Dock or the Start menu may not find `uvx` or see your shell's variables: then give the full path of `uvx`, and write the password in the settings, as for Claude Desktop.

## What the AI may do

| **Option**           | **Effect**                                                                                                                                                                                                                                          |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| _(none)_             | Read only: overviews of the router, devices, Wi-Fi, internet connection, firewall, DNS, home network, parental controls and remote access, and every other read function of the library through `list_router_functions` and `call_router_function`. |
| `--allow-writes`     | Also changes: rename, block, schedule, wake or forget devices, port forwards, fixed IP addresses, DNS servers for devices, the speed test, and the library's other settings through `change_router_setting`.                                        |
| `--allow-disruptive` | Also changes that cut the Wi-Fi or internet for others: Wi-Fi, guest Wi-Fi and WPS on or off, Wi-Fi names, passwords and channels, and restarting the router. Implies `--allow-writes`.                                                             |
| `--show-secrets`     | Shows passwords and keys, e.g. the Wi-Fi password or a new WireGuard client's private key. Without it they show as `<hidden>`. Confirmation questions always hide them.                                                                             |
| `--metrics-url URL`  | Sends usage metrics to `ibox mcp-exporter` (see below).                                                                                                                                                                                             |

Changes that cut connections ask you first, in the app, like the CLI does: e.g. turning Wi-Fi off, changing Wi-Fi names, passwords or channels, or restarting the router. If you say no, nothing changes. In apps that can't ask (MCP elicitation), these changes are refused: make them with the CLI or the web interface. Other changes don't ask: allow them only if you're happy for the AI to make them, or use your app's permission settings for tools.

The server never offers restoring a backup, factory reset, firmware upgrades, password or LAN address changes, or telephony (calls, DECT, phone book).

`run_speed_test` runs the router's speed test and waits for the ping, download and upload speed: about a minute, during which it uses the whole connection, so everyone's internet is slower. The router doesn't keep the result, so `speed_test_results` shows a test running now and the last result of this server.

Answers are compact JSON, cut off after 25,000 characters so they don't fill the model's context.

## Usage metrics

AI apps start an `ibox mcp` process per window or project, which Prometheus can't scrape. Instead, each one sends an event per tool call to a collector, `ibox mcp-exporter`, which Prometheus scrapes:

```sh
ibox mcp-exporter    # listens on 127.0.0.1:9102; needs no router access
```

Then add `"--metrics-url", "http://127.0.0.1:9102"` after `mcp` in the app's command, or set `IB_MCP_METRICS_URL` to `http://127.0.0.1:9102` where the app sets `IB_PASSWORD`. Events carry the tool, the library function it called, its outcome and duration, and the app's name, never the arguments or the answer. When the collector isn't running, events are dropped with one warning, and tool calls never wait for it.

```yaml
scrape_configs:
  - job_name: "ibox-mcp"
    static_configs:
      - targets: ["localhost:9102"]
```

If Prometheus runs in Docker, start the collector with `--host 0.0.0.0`. It then accepts events from anyone who can reach the port.

| **Metric**                            | **Type**  | **Labels**                                                                                                                                                                                                                                                                          |
| ------------------------------------- | --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ibox_mcp_tool_calls_total`           | Counter   | `tool`, e.g. `list_devices`; `function`, the library function it called, e.g. `wifi.summary`; `action`: `read`, `write` or `disruptive`; `outcome`: `ok`, `error`, `refused` (not allowed, or the app can't ask) or `declined` (you said no); `client`, the AI app, e.g. `opencode` |
| `ibox_mcp_tool_call_duration_seconds` | Histogram | `tool`                                                                                                                                                                                                                                                                              |
| `ibox_mcp_events_received_total`      | Counter   |                                                                                                                                                                                                                                                                                     |
| `ibox_mcp_events_rejected_total`      | Counter   | `reason`, e.g. `invalid tool`                                                                                                                                                                                                                                                       |

For example, the tool calls of the last day: `sum by (tool) (increase(ibox_mcp_tool_calls_total[1d]))`.

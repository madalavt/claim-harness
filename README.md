# ClaimHarness POC

A minimal local browser UI for a P&C insurance workmate: React + Tailwind,
FastAPI, the **Strands Harness SDK** (`strands-agents`) and Amazon Bedrock.
Repository: https://github.com/madalavt/claim-harness.
Local execution uses the Strands SDK; optional cloud execution uses AWS AgentCore managed Harness.

## Run

Requires Python 3.14+, Node 22+, npm and [uv](https://docs.astral.sh/uv/).
Configure a local AWS profile with Bedrock access first. No AWS keys are entered in the UI.

**Quick start on this Mac:** double-click **Start Harness.command** in Finder, or run:

```sh
./"Start Harness.command"
```

It opens http://127.0.0.1:8787, reuses an existing server, and starts the installed application
without reinstalling or rebuilding. macOS `launchd` keeps it running when Terminal or Codex closes
and restarts it after an unexpected exit. Double-click **Stop Harness.command** to stop it.
Start it again after logging out or rebooting; this does not install a login item.
Persistent logs: `.data/logs/server.log` and `.data/logs/server-error.log`.

**Initial setup or dependency/UI rebuild:**

```sh
./run.sh
```

Open **http://127.0.0.1:8787**. Settings → Bedrock models selects the local
AWS profile and region. Default region is `us-east-1`; `AWS_PROFILE` is used
when set, otherwise the default credential chain.
The model catalog comes from Bedrock at runtime, including active inference profiles.
Latest available Claude Sonnet is preferred, with a US profile preferred over its base ID.
Model availability is checked with `GetFoundationModelAvailability`; unavailable entries
are disabled, and unverified entries are labeled. These checks are not a guarantee of invocation permission or Converse
compatibility for every provider. Errors appear in the UI; select another model if needed.
US/global inference routes are labeled because they can run outside the selected region.

After dependencies are installed and the UI is built, start without reinstalling:

```sh
.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8787
```

For development, run that server and `npm --prefix frontend run dev` in separate terminals.
The Vite UI uses http://127.0.0.1:5175 and proxies `/api` to port 8787.

## Included

- Streaming chat with Send/Stop, saved draft and a model picker.
- Sidebar conversations: create, reopen, rename and delete. The first request generates a short phrase title; user prompts align right.
- Clean forest-green and charcoal theme.
- Per-prompt Local / Cloud agent selection, action-specific human-input cards, and a toggleable right Live View panel.
- Read-only Markdown conversations with tables, lists and code; clean right-aligned user bubbles.
- Expanded Live View, actual-size zoom/scroll, reconnect, and forced takeover that preserves the cloud browser.
- Cloud session tool inventory and Harness selector under Settings → Cloud agent.
- Separate persistent UI transcript (SQLite) and full Strands conversation/tool state
  (`FileSessionManager`), so reopening or changing the model retains agent context.
- Settings: JSON configuration, connection test, discovered tool names and enable/disable
  for both local stdio and remote Streamable HTTP MCP servers.
- Configuration changes apply on the next message without restarting the browser UI.
  MCP connections are opened per turn and closed after it. Test is a connection probe,
  not a continuously maintained connection. One turn at a time in this POC.

## MCP configuration

Settings accepts the common `mcpServers` envelope. A server is enabled by default;
set `"enabled": false` to retain its configuration without loading it. Server-name
prefixes keep tools from different servers distinct. Save settings to use them next turn.
Large MCP schemas are exposed on demand so a newly connected server cannot flood every model
request with multi-megabyte definitions. Tool names remain visible; the agent can inspect exact schema
fields/pages with `inspect_mcp_schema`, then forward original arguments to the same MCP server.
Small tool definitions stay native. The model-facing catalog is bounded to 64,000 characters;
this is a prompt-size safeguard, not a tool permission or sandbox boundary.


**Stdio example** (bundled demo; two harmless tools):

```json
{
  "mcpServers": {
    "demo": {
      "command": ".venv/bin/python",
      "args": ["examples/demo_mcp.py"]
    }
  }
}
```

Commands/relative paths resolve from the project directory when started with `run.sh`.
Use absolute executable and script paths for your own servers if needed. Install each
server's dependencies yourself. Executables are started directly, not through a shell.

**Streamable HTTP demo:** start this in another terminal first:

```sh
.venv/bin/python examples/demo_mcp.py --http
```

```json
{
  "mcpServers": {
    "remote": {
      "transport": "streamable_http",
      "url": "http://127.0.0.1:8788/mcp"
    }
  }
}
```

For remote services, use HTTPS. Authentication can use headers with environment references:
`"headers": {"Authorization": "Bearer ${MCP_TOKEN}"}`. Set `MCP_TOKEN` in the backend
environment before launching. Stdio `env` values also support `${ENV_NAME}`. Missing
variables produce a failed connection test. OAuth login flows are not implemented.

## Data and scope

Data is in ignored `.data/`: settings/transcripts in `harness.sqlite3`, SDK state in
`checkpoints/`. The directory is user-only, the DB is mode 0600; this is filesystem
protection, not application-level encryption. `HARNESS_DATA_DIR` overrides the directory.
Delete removes the visible conversation and SDK state. Logs/settings/history are never
committed. Keep credentials in environment variables rather than pasted JSON.

The server binds to loopback, checks Host/Origin on browser requests, and requires a
custom mutation header. It has no multi-user login and must not be exposed to a network.
MCP servers are user-trusted processes/services; this build does not sandbox them or
enforce human approvals on their tool calls. Only add tools you are comfortable allowing
the model to invoke. Stop is cooperative; an already running tool may finish and its
external effects cannot be undone. Use synthetic insurance data for the POC.

The local path supports optional Strands browser and desktop tools under Settings → Local tools.
Shell/filesystem capabilities require connected MCP servers.
The cloud path exposes native shell, file operations, managed Browser, Code Interpreter and human-input handoff.
Skill loading, groups, WebMCP and Strands Box are not included. See [cloud integration](docs/cloud-integration.md) for deployment and verification status.

### Strands package distinction

On 2026-10-14, installing `strands-harness` yielded version `0.0.0`, whose published
metadata explicitly says it contains only version/greeting functions. The referenced
`harness-py` repository was unavailable. This project therefore uses the working,
official **Strands Harness SDK** `Agent` + `BedrockModel` + `FileSessionManager` +
`MCPClient`; it does not pretend to use the unavailable assembled `create_harness` factory.
No homemade reasoning loop or fake model responses are used in the app.

## Verify

```sh
.venv/bin/python -m pytest -q
npm --prefix frontend run build
npm --prefix frontend test
```

Tests cover persisted session CRUD, drafts, request boundaries, MCP configuration
validation, model discovery/selection, and streamed transcript/error persistence.
The bundled demo also permits real stdio/HTTP transport checks without AWS calls.

The Live View browser regression check uses a mock DCV stream and makes no AWS
calls. With Playwright and its Chromium browser installed, run
`npm --prefix frontend run test:live-view`. If Playwright is installed in another
local project, set `NODE_PATH` to that project's absolute `node_modules` path.
It checks repeated full-screen changes, resize-event bursts, retained human
control, and switching browser sessions inside the same cloud runtime.

During local verification, Sonnet 5.5 invocation returned a Marketplace-related
`AccessDeniedException`, despite later catalog/availability results listing it as ready.
Sonnet 5 successfully completed chat and MCP calls. The saved local setting uses
`us.anthropic.claude-sonnet-5`; other installations still discover their own default.
App startup does not create IAM roles or change Marketplace agreements. Cloud deployment is a separate explicit operation.

## WordCraft and GridCraft

Use **Settings → MCP servers → WordCraft + GridCraft** to merge their entries into your JSON.
[Example JSON](examples/mcp-craft.json) enables headless mode and leaves the optional desktop bridges disabled.
Headless mode reads/edits/saves DOCX and XLSX without an open desktop window.
The desktop bridges require apps started with `wordcraft --control 7981` and `gridcraft --control 7979`.
An enabled bridge with no listener now reports the exact startup instruction instead of a generic MCP initialization failure.
The saved local configuration was corrected to disable these two unavailable bridges; all other servers were preserved.

Servers restart each local turn. Save documents/workbooks to files and reopen them in subsequent turns;
an unsaved headless document is not durable agent memory. Tool filesystem access is currently user-trusted and unsandboxed.

References: [Strands SDK](https://github.com/strands-agents/harness-sdk),
[MCP tools](https://strandsagents.com/docs/user-guide/sdk/tools/mcp-tools/),
[Bedrock models](https://docs.aws.amazon.com/bedrock/latest/userguide/models-supported.html).

### PDF drafts from cloud chat

For the approved Texas DWC001 URL, the managed agent can call `fill_pdf_form`: inspect field names,
fill requested non-sensitive values, and receive a verified downloadable PDF draft in the conversation.
The PDF handler runs locally in the app, leaves unknown/sensitive fields blank, and checks saved values.
The original PDF in cloud Live View is unchanged. Drafts are stored privately under `.data/artifacts/`
and removed when their conversation is deleted. Other source URLs are not enabled in this POC.
See [cloud integration](docs/cloud-integration.md) for limits and security considerations.

## Local browser and desktop automation

Enable **Settings → Local tools → Browser automation / Desktop automation**, save, and use
**Local** mode. Both are disabled by default on a new installation. This Mac has them enabled.
The registered tools are `local_browser` (official Strands `LocalChromiumBrowser`) and
`local_use_computer` (official Strands `use_computer`), exposed through a private stdio helper.
No manually pasted MCP configuration is needed. Cloud agents do not receive these tools.

The browser opens a visible, separate Chromium window and keeps its named sessions across
messages in the same conversation. It does not attach to personal Chrome. Deleting a
conversation, changing the local tool toggles, or restarting Harness closes the helper/browser.
Browser cookies and open tabs are not durable across a server restart. The helper's working
directory and screenshots are private under `.data/local-automation/<conversation-id>/`.

Desktop automation requires macOS Accessibility and Screen Recording for the Python/Harness
process. Settings shows their status and can open macOS permissions. After granting access,
restart Harness. `tesseract` must be on the server PATH for OCR (`brew install tesseract` on macOS).
`run.sh` installs the matching Playwright Chromium; after `uv sync` alone, run
`.venv/bin/python -m playwright install chromium` yourself.

Enabling desktop automation grants it user-level desktop access. It is **not sandboxed**.
The upstream terminal consent flag is enabled only in the dedicated helper after explicit
Settings opt-in, not globally in the server or other MCP processes. Every action checks macOS
permissions; app interactions require the exact app name and verified foreground focus.
Screenshots/OCR and tool results can be included in model requests. Consequential-action
approvals remain agent instructions, not an enforced approval system. Stop is cooperative;
already running OS actions may complete. Moving the mouse to a screen corner activates the
upstream PyAutoGUI failsafe. Use the browser tool for websites and enter credentials manually.

Manual synthetic test (opens a temporary page, types harmless text, captures/OCRs only its heading):

```sh
.venv/bin/python scripts/check-local-tools.py
```

The helper preserves native validation fields and references while removing repeated field
descriptions/titles from the browser schema. This keeps it below the per-tool size threshold
and avoids unnecessary schema-discovery round trips. The bounded MCP schema adapter still
applies if the overall catalog grows. Its Playwright loop runs on a dedicated thread without the upstream
process-wide `nest_asyncio` patch, which otherwise stalls MCP on Python 3.14.

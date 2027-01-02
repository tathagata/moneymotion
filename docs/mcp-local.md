# MoneyMotion local reports

Use invented data only. The server reads the current native demo at .state/demo/ledger.db. It needs neither the web server nor a browser session. Each call reads a fresh snapshot. Use the revision and date to check whether two answers describe the same state. The separate ops/mcp-preview.mjs fixture generates a fixed example and can differ from these reports.

## Install or rebuild

From app run `make setup mcp-build` using Node 22 and Python 3.12. On a fresh install run `make demo` once to initialize the native demo. Stop it with Control-C if only using MCP. Starting the web demo can upgrade old demo data. The bridge never runs migrations. Install Chromium with `node_modules/.bin/playwright install chromium` for `make mcp-verify`. Run `make verify` for the web project. Audit the separate dependency tree with `npm --prefix mcp audit`.

The host starts Node on demand over stdio. No listener, URL, token or daemon is needed. Keep Node, the virtual environment and the project in place. After moving the folder or changing Node versions, regenerate the entry and restart the host.

| Host | Generate local configuration from app |
|---|---|
| [LM Studio](https://lmstudio.ai/docs/app/mcp) | Run `node mcp/config.js` and merge the moneymotion-demo entry into mcpServers in ~/.lmstudio/mcp.json. |
| [Claude Desktop](https://modelcontextprotocol.io/docs/develop/connect-local-servers) or Cursor | Use the same mcpServers entry in the desktop MCP configuration. |
| [VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | Run `node mcp/config.js --vscode` and merge into the user MCP servers map. |
| Other stdio hosts | Copy command and args separately from `node mcp/config.js`. For older embedded MCP-UI renderers append `--legacy-ui` to the generator command. |

Preserve other servers and keep machine paths out of shared configuration. Only enable a trusted host. For local-only testing use a local model, disable unrelated tools, require approval and avoid remote inference or synced chats. Some hosts may send tool output to a provider. HTTP-only hosts are outside this deployment.

## Test in LM Studio

Reload the MCP configuration or restart LM Studio. Enable moneymotion-demo in a fresh chat with tool support. Try these prompts individually.

- “Call money_reserve with no arguments. Explain the 30-day constraint and state the demo date.”
- “Use money_allocation to reconcile income to spending, investing, principal and residual. Do not add residual to cash.”
- “Call money_budget. Which amounts are unavailable? Never infer missing values.”

Each tool takes an empty object. Text reports use dollars and structuredContent.report.values uses integer USD cents. Null means unavailable. Any blocked Today decision suppresses all amounts. Open Today to resolve the issue. An unavailable demo error can also mean the file is missing, locked or incompatible. Check native setup without pointing the server at a different ledger.

[MCP Apps](https://modelcontextprotocol.io/extensions/apps/overview) hosts can display the interactive card with a dollars/cents toggle. Plain clients get the full text. Legacy mode embeds a static HTML report alongside text. The automated tests cover stdio, a sandboxed browser host simulation and legacy payloads. Rendering in individual products depends on the host.

To uninstall, disable the server, remove only moneymotion-demo from the host configuration and restart the host. Remove retained chats separately. No ledger deletion is needed.

See the [project security review](mcp-security.md) and [Codex prompts for the core API](api-prompts.md).

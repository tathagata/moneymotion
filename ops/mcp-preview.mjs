import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  registerAppResource,
  registerAppTool,
  RESOURCE_MIME_TYPE,
} from "@modelcontextprotocol/ext-apps/server";
import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
const root = fileURLToPath(new URL("../", import.meta.url));
const uri = "ui://moneymotion/overview-v1.html";
export async function preview() {
  const server = new McpServer({
    name: "moneymotion-synthetic",
    version: "1.0.0",
  });
  const { outputFiles } = await build({
    entryPoints: [resolve(root, "ops/card.mjs")],
    write: false,
    minify: true,
    bundle: true,
    platform: "browser",
  });
  const html = `<!doctype html><meta charset=utf-8><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'"><style>body{font:15px system-ui;margin:0;color:#163834}main{background:#eef7eb;padding:20px;border-radius:18px}button{background:#163834;color:white;padding:10px;border:0;border-radius:10px}h2{margin:6px 0}</style><main>Waiting for preview</main><script>${outputFiles[0].text.replaceAll("</script", "<\\/script")}</script>`;
  registerAppResource(server, "Synthetic overview", uri, {}, async () => ({
    contents: [
      {
        uri,
        mimeType: RESOURCE_MIME_TYPE,
        text: html,
        _meta: { ui: { csp: { connectDomains: [], resourceDomains: [] } } },
      },
    ],
  }));
  registerAppTool(
    server,
    "preview_household",
    {
      description: "Show a fixed invented household. Amounts in USD cents.",
      inputSchema: {},
      annotations: { readOnlyHint: true, openWorldHint: false },
      _meta: { ui: { resourceUri: uri } },
    },
    async () => {
      const o = JSON.parse(
        execFileSync(
          resolve(root, ".venv/bin/python"),
          [
            "-I",
            "-c",
            `
import sys,os,tempfile,json
sys.path.insert(0,os.getcwd())
import ledger
with tempfile.TemporaryDirectory() as tmp:
 os.environ['MM_DB']=os.path.join(tmp,'example.db')
 ledger.initialize(True,'')
 with ledger.transaction() as run:
  print(json.dumps(ledger.dashboard(run,ledger.read(run)[1])['overview']))
`,
          ],
          { cwd: root, env: {}, encoding: "utf8", timeout: 5000 },
        ),
      );
      const data = { synthetic: true, currency: "USD" };
      for (const k of [
        "free",
        "availableCredit",
        "owed",
        "remaining",
        "bills",
        "flexible",
      ]) {
        if (!Number.isSafeInteger(o[k])) throw new Error("Unavailable preview");
        data[k] = o[k];
      }
      return {
        structuredContent: data,
        content: [
          { type: "text", text: "Synthetic family cash and credit snapshot." },
        ],
      };
    },
  );
  return server;
}
if (
  process.argv[1] &&
  resolve(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  if (process.argv[2] !== "--synthetic")
    throw Error(
      "Preview disabled. Use --synthetic for an invented household only.",
    );
  await (await preview()).connect(new StdioServerTransport());
}

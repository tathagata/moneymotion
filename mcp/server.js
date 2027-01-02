import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  registerAppResource,
  registerAppTool,
  RESOURCE_MIME_TYPE,
} from "@modelcontextprotocol/ext-apps/server";
import { z } from "zod";
import { views, summary } from "./format.js";

const root = fileURLToPath(new URL("../", import.meta.url));
if (
  process.argv[2] !== "--native-demo" ||
  process.argv.slice(3).some((arg) => arg !== "--legacy-ui")
) {
  console.error("Explicit --native-demo required.");
  process.exit(1);
}
const legacy = process.argv.includes("--legacy-ui");
const uri = "ui://moneymotion/report.html";
const server = new McpServer({ name: "moneymotion-demo", version: "1.0.0" });
const policy = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">`;
if (!legacy) {
  const script = readFileSync(
    new URL("./dist/card.js", import.meta.url),
    "utf8",
  );
  const html = readFileSync(new URL("./card.html", import.meta.url), "utf8")
    .replace("<!--policy-->", policy)
    .replace(
      "<!--script-->",
      () =>
        "<script>" +
        script.replaceAll(/<\/script/gi, "<\\/script") +
        "</script>",
    );
  registerAppResource(server, "MoneyMotion report", uri, {}, async () => ({
    contents: [
      {
        uri,
        mimeType: RESOURCE_MIME_TYPE,
        text: html,
        _meta: {
          ui: {
            csp: { connectDomains: [], resourceDomains: [], frameDomains: [] },
          },
        },
      },
    ],
  }));
}
let active = 0;
for (const [view, spec] of Object.entries(views)) {
  const common = {
    asOf: z.iso.date(),
    demo: z.literal(true),
    unit: z.literal("USD cents"),
    revision: z.int().nonnegative(),
    view: z.literal(view),
  };
  const fields = Object.fromEntries(
    Object.keys(spec.fields).map((k) => [
      k,
      view === "budget" ? z.int().nullable() : z.int(),
    ]),
  );
  const ready = z.strictObject({
    ...common,
    status: z.literal("ready"),
    values: z.strictObject(fields),
    ...(view === "reserve"
      ? {
          until: z.iso.date(),
          constraint: z.enum([
            "Cash reserve",
            "Investment target",
            "Contribution room",
          ]),
        }
      : {}),
  });
  const withheld = z.strictObject({
    ...common,
    status: z.literal("withheld"),
    values: z.strictObject({}),
  });
  const schema = z.object({
    report: z.discriminatedUnion("status", [ready, withheld]),
  });
  const name = "money_" + view;
  const config = {
    title: spec.title,
    description:
      "Read synthetic MoneyMotion demo only. " +
      spec.description +
      " Structured amounts are USD cents. Respect withheld status.",
    inputSchema: z.strictObject({}),
    outputSchema: schema,
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: false,
    },
  };
  async function call(args, { signal }) {
    if (active >= 4) return failure("Busy. Retry shortly.");
    active++;
    try {
      const { stdout } = await promisify(execFile)(
        root + ".venv/bin/python",
        ["-E", "-s", "-B", "mcp_report.py", view],
        { cwd: root, env: {}, signal, timeout: 6000, maxBuffer: 8192 },
      );
      const structuredContent = schema.parse({ report: JSON.parse(stdout) });
      const text = summary(structuredContent.report);
      const content = [{ type: "text", text }];
      if (legacy)
        content.push({
          type: "resource",
          resource: {
            uri: "ui://moneymotion/" + view + ".html",
            mimeType: "text/html",
            text:
              policy +
              '<pre style="white-space:pre-wrap;font:16px/1.6 system-ui">' +
              text.replaceAll("&", "&amp;").replaceAll("<", "&lt;") +
              "</pre>",
          },
        });
      return { content, structuredContent };
    } catch {
      return failure(
        "Demo unavailable. Check the native MoneyMotion demo and local setup.",
      );
    } finally {
      active--;
    }
  }
  if (legacy) server.registerTool(name, config, call);
  else
    registerAppTool(
      server,
      name,
      { ...config, _meta: { ui: { resourceUri: uri } } },
      call,
    );
}
function failure(text) {
  return { isError: true, content: [{ type: "text", text }] };
}
await server.connect(new StdioServerTransport());

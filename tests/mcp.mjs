import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { InMemoryTransport } from "@modelcontextprotocol/sdk/inMemory.js";
import { chromium } from "playwright";
import { preview } from "../ops/mcp-preview.mjs";
import assert from "node:assert/strict";
const client = new Client({ name: "local-test", version: "1.0.0" });
const [a, b] = InMemoryTransport.createLinkedPair();
const server = await preview();
await server.connect(b);
await client.connect(a);
const { tools } = await client.listTools();
assert.equal(tools.length, 1);
assert(tools[0].annotations.readOnlyHint);
const uri = tools[0]._meta.ui.resourceUri;
const result = await client.callTool({ name: tools[0].name, arguments: {} });
assert.deepEqual(result.structuredContent, {
  synthetic: true,
  currency: "USD",
  free: 50000,
  availableCredit: 1140000,
  owed: 360000,
  remaining: 250000,
  bills: 150000,
  flexible: 100000,
});
const { contents } = await client.readResource({ uri });
assert.equal(contents[0].mimeType, "text/html;profile=mcp-app");
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  const requests = [];
  page.on("request", (r) => requests.push(r.url()));
  await page.setContent('<iframe sandbox="allow-scripts"></iframe>');
  await page.evaluate(
    ({ html, result }) => {
      window.addEventListener("message", ({ data, source }) => {
        if (data.method === "ui/initialize")
          source.postMessage(
            {
              jsonrpc: "2.0",
              id: data.id,
              result: {
                protocolVersion: data.params.protocolVersion,
                hostInfo: { name: "mock", version: "1.0.0" },
                hostCapabilities: {},
                hostContext: {},
              },
            },
            "*",
          );
        if (data.method === "ui/notifications/initialized")
          source.postMessage(
            {
              jsonrpc: "2.0",
              method: "ui/notifications/tool-result",
              params: result,
            },
            "*",
          );
      });
      document.querySelector("iframe").srcdoc = html;
    },
    { html: contents[0].text, result },
  );
  const card = page.frameLocator("iframe");
  await card.getByText("$500 available cash").waitFor({ timeout: 3000 });
  await card.getByRole("button").click();
  await card.getByText(/upcoming outflows/).waitFor({ timeout: 3000 });
  assert.deepEqual(requests, []);
  console.log(
    "Synthetic MCP tool, sandbox handshake and read-only card passed",
  );
} finally {
  await browser.close();
  await client.close();
  await server.close();
}

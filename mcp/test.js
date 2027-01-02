import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { chromium } from "playwright";
import { views } from "./format.js";

const command = process.execPath,
  server = fileURLToPath(new URL("./server.js", import.meta.url));
for (const legacy of [false, true]) {
  const client = new Client({ name: "local-check", version: "1.0.0" });
  await client.connect(
    new StdioClientTransport({
      command,
      args: [server, "--native-demo", ...(legacy ? ["--legacy-ui"] : [])],
      cwd: "/",
    }),
  );
  try {
    const { tools } = await client.listTools();
    assert.equal(tools.length, 3);
    for (const view of Object.keys(views)) {
      const name = "money_" + view;
      const tool = tools.find((t) => t.name === name);
      assert.ok(tool.annotations.readOnlyHint);
      const result = await client.callTool({ name, arguments: {} });
      assert.ok(!result.isError, result.content[0].text);
      assert.equal(result.structuredContent.report.view, view);
      assert.match(result.content[0].text, /Synthetic demo/);
      if (legacy) {
        assert.equal(result.content[1].resource.mimeType, "text/html");
        continue;
      }
      const invalid = await client
        .callTool({ name, arguments: { path: "private" } })
        .catch(() => ({ isError: true }));
      assert.ok(invalid.isError);
      const { contents } = await client.readResource({
        uri: tool._meta.ui.resourceUri,
      });
      assert.equal(contents[0].mimeType, "text/html;profile=mcp-app");
      if (view === "reserve" && process.argv.includes("--browser"))
        await render(contents[0].text, result);
    }
    console.log(legacy ? "Legacy MCP-UI passed" : "MCP Apps and text passed");
  } finally {
    await client.close();
  }
}

async function render(html, result) {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({
      viewport: { width: 340, height: 580 },
    });
    const requests = [];
    page.on("request", (r) => requests.push(r.url()));
    page.on("pageerror", (e) => console.error(e.message));
    await page.setContent(`<iframe sandbox="allow-scripts"></iframe><script>
 const frame=document.querySelector("iframe")
 window.addEventListener("message",({data})=>{
 if(data.method==="ui/initialize")frame.contentWindow.postMessage({jsonrpc:"2.0",id:data.id,result:{protocolVersion:data.params.protocolVersion,hostInfo:{name:"test",version:"1"},hostCapabilities:{},hostContext:{}}},"*")
 if(data.method==="ui/notifications/initialized")window.ready=true
 })
 </script>`);
    await page.evaluate(
      (html) => (document.querySelector("iframe").srcdoc = html),
      html,
    );
    await page.waitForFunction(() => window.ready, null, { timeout: 5000 });
    const send = (r) =>
      page.evaluate(
        (params) =>
          document
            .querySelector("iframe")
            .contentWindow.postMessage(
              {
                jsonrpc: "2.0",
                method: "ui/notifications/tool-result",
                params,
              },
              "*",
            ),
        r,
      );
    await send(result);
    const frame = page.frameLocator("iframe");
    await frame.getByText("30-day reserve").waitFor({ timeout: 3000 });
    if (result.structuredContent.report.status === "ready") {
      await frame.getByText("Show cents").click({ timeout: 2000 });
      await frame.getByText("Show dollars").waitFor({ timeout: 2000 });
    }
    await send({
      content: [],
      structuredContent: {
        report: {
          ...result.structuredContent.report,
          status: "withheld",
          values: {},
        },
      },
    });
    await frame.getByText(/Figures withheld/).waitFor({ timeout: 2000 });
    assert.equal(await frame.locator("strong").count(), 0);
    assert.deepEqual(requests, []);
    console.log("Sandboxed card passed");
  } finally {
    await browser.close();
  }
}

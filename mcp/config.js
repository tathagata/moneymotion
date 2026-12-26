import { fileURLToPath } from "node:url";
const server = {
  command: process.execPath,
  args: [
    fileURLToPath(new URL("./server.js", import.meta.url)),
    "--native-demo",
  ],
};
if (process.argv.includes("--legacy-ui")) server.args.push("--legacy-ui");
const key = process.argv.includes("--vscode") ? "servers" : "mcpServers";
if (key === "servers") server.type = "stdio";
console.log(JSON.stringify({ [key]: { "moneymotion-demo": server } }, null, 2));

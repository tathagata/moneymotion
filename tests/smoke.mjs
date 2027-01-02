import assert from "node:assert/strict";
const origin = "http://127.0.0.1:" + Number(process.argv[2]);
async function post(op, cookie = "") {
  return fetch(origin + "/api", {
    method: "POST",
    headers: { origin, cookie, "Content-Type": "application/json" },
    body: JSON.stringify({ op, user: "Alex" }),
  });
}
const login = await post("login");
assert.equal(login.status, 200);
const r = await post("state", login.headers.get("set-cookie").split(";")[0]);
const data = await r.json();
assert.equal(data.demo, true);
assert.equal(data.decision.action, 50000);
console.log("Demo API and calculation verified");

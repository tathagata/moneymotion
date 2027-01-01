import { chromium } from "playwright";
import assert from "node:assert/strict";
let input = "";
for await (const chunk of process.stdin) input += chunk;
const { token, pin, pdf, excel } = JSON.parse(input);
const b = await chromium.launch({
  args: ["--ignore-certificate-errors-spki-list=" + pin],
});
try {
  const page = await b.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const origin = "https://127.0.0.1:18742";
  await page.addInitScript(
    ({ token, origin }) => {
      if (location.origin === origin) window.__moneyMotionActivation = token;
    },
    { token, origin },
  );
  await page.goto(origin);
  const password = "synthetic-only-for-this-test";
  await page.getByText("Create your household", { exact: true }).waitFor();
  await page.getByLabel(/Owner password/).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button", { name: "Create owner account" }).click();
  await page.getByRole("button", { name: "Joint review" }).click();
  await page.getByText(/Signed in as Owner/).waitFor();
  await page.getByTitle("Sign out").click();
  await page.getByText("Private household", { exact: true }).waitFor();
  await page.getByLabel(/Password · minimum/).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Statements", exact: true }).click();
  assert.equal(await page.getByText("Everyday checking").count(), 0);
  const upload = (name, raw) =>
    page.locator("input[type=file]").setInputFiles({
      name,
      mimeType: "application/octet-stream",
      buffer: Buffer.from(raw, "base64"),
    });
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).click();
  page.on("response", async (response) => {
    if (response.status() === 400) console.log(await response.text());
  });
  await page.setViewportSize({ width: 375, height: 812 });
  await upload("checking.pdf", pdf);
  await page.getByText(/Coffee shop/).waitFor();
  await page.getByLabel("Destination").selectOption("new");
  await page
    .getByLabel("Account name", { exact: true })
    .first()
    .fill("Test checking");
  await click("Review entries");
  await click("Mark unassigned outflows as Spend");
  await page.getByLabel("Category 1").selectOption("Income");
  await click("Cancel");
  assert.equal(await page.locator(".account").count(), 0);
  await click("Review entries");
  await click("Mark unassigned outflows as Spend");
  await page.getByLabel("Category 1").selectOption("Income");
  await click("Confirm statement");
  await page.locator(".account").first().waitFor();
  await upload("checking.xlsx", excel);
  await page.getByLabel("Worksheet").selectOption("Transactions");
  await click("Retry file");
  await page.getByText(/Book shop/).waitFor();
  assert(
    await page.evaluate(() => document.documentElement.scrollWidth <= 375),
  );
  await page.getByLabel("Destination").selectOption({ index: 2 });
  await page
    .getByLabel("Closing balance", { exact: true })
    .first()
    .fill("107.50");
  await click("Review entries");
  await click("Mark unassigned outflows as Spend");
  await page.getByLabel("Category 1").selectOption("Spend");
  await click("Confirm statement");
  await page.locator("input[type=file]").waitFor({ state: "attached" });
  assert.deepEqual(errors, []);
} finally {
  await b.close();
}

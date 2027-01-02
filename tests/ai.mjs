import { chromium } from "playwright";
import assert from "node:assert/strict";
let input = "";
for await (const chunk of process.stdin) input += chunk;
const { token, pin, pdf } = JSON.parse(input);
const b = await chromium.launch({
  args: ["--ignore-certificate-errors-spki-list=" + pin],
});
try {
  const page = await b.newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const origin = "https://127.0.0.1:18742";
  await page.addInitScript(
    ({ token, origin }) => {
      if (location.origin === origin) window.__moneyMotionActivation = token;
    },
    { token, origin },
  );
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(origin);
  const password = "synthetic-only-for-this-test";
  await page.getByText("Create your household", { exact: true }).waitFor();
  await page.getByLabel(/Owner password/).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button", { name: "Create owner account" }).click();
  await page.getByRole("button", { name: "Statements", exact: true }).click();
  await page.locator("input[type=file]").setInputFiles({
    name: "unusual.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from(pdf, "base64"),
  });
  await page.getByText("Try AI extraction").waitFor();
  const extract = page.getByRole("button", { name: "Extract with AI" });
  assert(await extract.isVisible(), "AI button must be visible at phone width");
  const button = await extract.boundingBox();
  const offer = await page.locator(".aiOffer").boundingBox();
  assert(
    button.width >= 120 && button.height <= 60,
    "AI button must not be squeezed",
  );
  assert(
    offer.height < 260,
    "AI offer must stack, not split into narrow columns",
  );
  assert(
    await page.evaluate(() => document.documentElement.scrollWidth <= 375),
    "no horizontal overflow",
  );
  await extract.click();
  await page.getByText(/Your AWS sign-in has expired/).waitFor();
  await page.getByText("No transactions were added.").waitFor();
  assert.deepEqual(errors, []);
  console.log("AI offer and sign-in prompt passed");
} finally {
  await b.close();
}

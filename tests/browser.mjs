import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import assert from "node:assert/strict";
mkdirSync(".state", { recursive: true });
const root = mkdtempSync(join(tmpdir(), "mm-"));
const url = "http://127.0.0.1:18741";
const server = spawn(".venv/bin/python", ["start.py", "demo"], {
  env: {
    ...process.env,
    DATABASE_URL: "",
    MM_DEMO_PORT: "18741",
    MM_TEST_ROOT: root,
    MM_CONTAINER: "",
  },
  stdio: "inherit",
});
let browser;
try {
  browser = await chromium.launch();
  const p = await browser.newPage({ viewport: { width: 1360, height: 880 } });
  const external = [];
  p.on("request", (r) => {
    if (new URL(r.url()).origin !== url) external.push(r.url());
  });
  p.on("pageerror", (e) => console.error(e.message));
  p.setDefaultTimeout(4000);
  for (let i = 0; i < 50; i++) {
    try {
      if ((await fetch(url)).ok) break;
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
  }
  await p.goto(url);
  const click = (name) => p.getByRole("button", { name, exact: true }).click();
  const see = (text) => p.getByText(text, { exact: true }).first().waitFor();
  await see("Invest up to $500");
  await p.screenshot({ path: ".state/desktop.png" });
  await p.setViewportSize({ width: 375, height: 812 });
  await p.screenshot({ path: ".state/phone.png" });
  await see("$11,400");
  await see("$2,500");
  await click("June 2026 day 2 $3,200");
  await p.locator(".dayDetail").getByText("Home rent").waitFor();
  await click("Previous month");
  await see("May 2026");
  await click("Next month");
  await see("June 2026");
  for (const x of [
    "Today",
    "Cash flow",
    "Wealth",
    "What-if",
    "Joint review",
    "Statements",
  ]) {
    await click(x);
    assert(
      await p.evaluate(() => document.documentElement.scrollWidth <= 375),
      x,
    );
  }
  p.on("dialog", (d) => d.accept());
  await click("Undo");
  await see("Reversed");
  await p.getByLabel("Closing balance").fill("12000");
  await click("Preview example CSV");
  await see("Expected closing");
  await click("Confirm statement");
  await see("Undo");
  await click("Today");
  await see("Invest up to $500");
  for (const x of ["55%", "20%", "5%"]) await see(x);
  await click("See calculation");
  await see("Cash reserve");
  await click("What-if");
  await click("Cut spending");
  await see("+$12,000");
  await p.screenshot({ path: ".state/lab.png" });
  await click("Big purchase");
  await see("$500 short");
  await click("Reset");
  for (let i = 1; i <= 3; i++) {
    await p.getByLabel("Scenario", { exact: true }).fill("Test " + i);
    await click("Save comparison");
    await see("Test " + i);
  }
  await click("Joint review");
  await click("Propose policy");
  await see("Pending proposal");
  const partner = await browser.newPage();
  await partner.goto(url);
  await partner.getByRole("button", { name: "Alex" }).click();
  await partner.getByRole("button", { name: "Sam" }).waitFor();
  await partner.getByRole("button", { name: "Joint review" }).click();
  await partner.getByRole("button", { name: "Accept", exact: true }).click();
  await partner.getByText("Household policy · v2").waitFor();
  await p.reload();
  await click("Joint review");
  await p.getByLabel("Amount", { exact: true }).fill("-2300");
  await click("Apply in demo");
  await see("Household policy · v3");
  await click("Today");
  await see("Cover a $300 shortfall");
  await click("Statements");
  const statement = (day, amount, id, opening, closing, status) => ({
    name: id + ".csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "date,description,amount,category,currency,id,institution,account_id,account_name,owner,start,end,opening,closing,status\n" +
        day +
        ",Test," +
        amount +
        ",Other,USD," +
        id +
        ",TestBank,12345678,Holiday,Sam," +
        day +
        "," +
        day +
        "," +
        opening +
        "," +
        closing +
        "," +
        status,
    ),
  });
  await p
    .locator("input[type=file]")
    .setInputFiles([
      statement("2026-06-17", 100, "first", 0, 100, "opened"),
      statement("2026-06-18", 500, "second", 100, 600, ""),
    ]);
  await click("Review entries");
  await click("Confirm statement");
  await see("Matched Holiday · Sam");
  await click("Review entries");
  await click("Confirm statement");
  await click("Today");
  await see("Invest up to $300");
  await click("What-if");
  await see("Updated with current family balances");
  await click("Statements");
  const upload = async (name, rows) => {
    await p.locator("input[type=file]").setInputFiles({
      name: name + ".csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        "date,description,amount,category,currency,id,institution,account_id,account_name,owner,kind,start,end,opening,closing,limit,payment,due\n" +
          rows,
      ),
    });
    await click("Review entries");
    await click("Confirm statement");
    await p.locator("input[type=file]").waitFor({ state: "attached" });
  };
  await upload(
    "card",
    "2026-06-08,Movies,-50,Spend,USD,m1,Bank,345678,Travel,Sam,Credit Card,2026-06-01,2026-06-18,-100,-150,1000,25,2026-06-26",
  );
  await upload(
    "fund",
    "2026-06-08,Revaluation,80,Market,USD,m2,Bank,456789,Index fund,Alex,Investment,2026-06-01,2026-06-18,1000,1080,,,",
  );
  await upload(
    "subscriptions",
    ["01", "08", "15"]
      .map(
        (d) =>
          "2026-06-" +
          d +
          ",Music,-10,Spend,USD,s" +
          d +
          ",Bank,987650,Wallet,Sam,Cash,2026-06-01,2026-06-18,100,70,,,",
      )
      .join("\n"),
  );
  await click("Today");
  await see("$850");
  await click("Wealth");
  await see("$13,600");
  await p
    .getByText(/Music · weekly/)
    .first()
    .waitFor();
  await see("2026-06-26 · Travel");
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= 375));
  await click("Statements");
  async function importDetails(name, csv, text) {
    await p.locator("input[type=file]").setInputFiles({
      name: name + ".csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csv),
    });
    await click("Review entries");
    await see(text);
    await click("Confirm statement");
    await p.locator("input[type=file]").waitFor({ state: "attached" });
  }
  await importDetails(
    "positions",
    `category,currency,institution,account_id,account_name,owner,kind,start,end,symbol,quantity,price,cost_basis,lot_id,acquired,annual_return
Lot,USD,Bank,456789,Index fund,Alex,Investment,2026-06-18,2026-06-18,DEMO,10,100,930,first,2026-06-10,5
Lot,USD,Bank,456789,Index fund,Alex,Investment,2026-06-18,2026-06-18,DEMO,0.5,100,50,second,2026-06-11,5
Holding,USD,Bank,456789,Index fund,Alex,Investment,2026-06-18,2026-06-18,CASH,50,1,,,,`,
    "Holdings · 2",
  );
  await importDetails(
    "terms",
    `category,currency,institution,account_id,account_name,owner,kind,start,end,opening,closing,due,apr,remaining_months,payment
Balance,USD,Bank,987654,Auto,Sam,Loan,2026-06-01,2026-06-18,-1000,-1000,2026-06-30,12,2,510`,
    "12% fixed annual rate",
  );
  await click("Wealth");
  await see("$12,620");
  await see("Holdings · 2");
  await see("Cost $980 · Gain / loss $70");
  await see("2026-06-30 · Auto");
  await p.getByText("Amortization schedule · 2 payments").click();
  await p.locator("tbody").getByText("$505").first().waitFor();
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= 375));
  await p.getByText("DEMO · 2 open tax lots").click();
  await see("$70 unrealized");
  await p.getByText("DEMO · Pricing and return").click();
  await p.getByLabel("Annual return for DEMO").fill("10");
  await click("Save DEMO settings");
  await see("Annual return · 10%");
  await click("What-if");
  await p.getByText("Holding projections · 5 yr").click();
  await see("10% annual return");
  await click("Statements");
  await importDetails(
    "sale",
    `category,currency,institution,account_id,account_name,owner,kind,start,end,symbol,quantity,price,cost_basis,lot_id,acquired,annual_return,date,id,proceeds
Lot,USD,Bank,456789,Index fund,Alex,Investment,2026-06-18,2026-06-18,DEMO,9,100,837,first,2026-06-10,5,,,
Lot,USD,Bank,456789,Index fund,Alex,Investment,2026-06-18,2026-06-18,DEMO,0.5,100,50,second,2026-06-11,5,,,
Holding,USD,Bank,456789,Index fund,Alex,Investment,2026-06-18,2026-06-18,CASH,150,1,,,,,,,
Sale,USD,Bank,456789,Index fund,Alex,Investment,2026-06-18,2026-06-18,DEMO,1,,,first,,,2026-06-18,tx1,100`,
    "Realized gain / loss · $7",
  );
  await click("Wealth");
  await see("Realized gain / loss · $7");
  await see("$12,620");
  await click("Statements");
  await click("Mark stale");
  await p.getByText(/Through .*Reconcile$/).waitFor();
  await click("Today");
  await see("Reconcile Everyday checking");
  assert.deepEqual(external, []);
  console.log("Phone and desktop checks passed");
} finally {
  if (browser) await browser.close();
  server.kill();
  rmSync(root, { recursive: true, force: true });
}

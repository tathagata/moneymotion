# MoneyMotion on a Mac

## Private desktop installation

Open MoneyMotion in your user Applications folder. Choose a unique owner password in the Mac window. Read the [daily use, releases and recovery guide](docs/daily.md) before entering records. Keep the recovery key and identity files on a separate protected offline medium. The [S3 vault](vault/README.md) is disabled until you provision and verify it independently. Never enter real data into the demonstration website.

For a new Mac with FileVault enabled, developer tools, Homebrew Python 3.12, Node 22 and uv, use a fresh trusted copy and run the following once.

    make setup
    node_modules/.bin/playwright install chromium
    make install-local

Run make status-local to check the installed version. Keep application updates separate from the household home. Never reset or delete an existing installation to solve a failed update.

## Synthetic demo only

A local household finance demo. Use invented data only. The demo opens as Alex and lets anyone with local access switch to Sam. No bank connections, telemetry or funds transfers.

### Demo quick start

On a Mac mini with Docker Desktop running, extract the local kit, open Terminal in MoneyMotion and run

    docker compose up --build -d

Open http://127.0.0.1:8743 after the database becomes healthy. Check with `docker compose ps`. Stop with `docker compose down`. To also erase this Compose demo use `docker compose down -v`. The demo volume is separate from native installs. The first build downloads pinned images and dependencies.

For a native installation use Node 22 with npm, uv, Python 3.12 and macOS command line tools. With Homebrew available, install missing prerequisites using `brew install node@22 uv`, add Node to the current shell with `export PATH="$(brew --prefix node@22)/bin:$PATH"` and run `uv python install 3.12`. From the project directory run

    make setup demo

Open http://127.0.0.1:8741. After setup double-click **MoneyMotion Demo.command** or run `make demo`. The launcher prints the address. Keep its Terminal window open. Stop with Control-C. Native state survives restarts in .state/demo. Run `make clean-demo` only after stopping the demo to erase it. Avoid cloud-synced directories.

See the [family dashboard, fast scenarios and MCP UI guide](docs/overview.md).

## A two-minute tour

1. Open Today → See calculation. The demo is fixed at June 18, 2026. Current cash already includes the historical residual.
2. In Joint review, change the upcoming bill from −1500 to −2300. Apply in demo and return to Today. The reserve is short by $300. Change the bill back to −1500.
3. To try shared approval use Propose policy. Switch via Alex in the header and accept as Sam. In a separate browser profile reload before voting if the proposal is new.
4. In What-if enter a goal and assumptions, add a one-time change with matching start and end month, and save. Repeat for alternatives. All modeled results depend on the assumptions.
5. In Statements undo the seeded import. Enter a closing balance of 12000, preview the example CSV and confirm. Mark stale to see advice withheld. To clear a stale flag on the same date, verify the unchanged balance and confirm.

## Family account lifecycle

Drop files into **Statements** before creating an account. Review one file at a time, in date order for each account. The first confirmation creates or links the account and posts the entries in one transaction. Later files with the same institution and stable account ID select that account across the household. A new identifier suggests a new account. Check the destination for existing unlinked accounts. Files without usable identifiers require a choice. Never use masked numbers, recycled IDs, names or last-four digits as stable identifiers.

For a synthetic example, save the following as CSV and import it into the June demo.

    date,description,amount,category,currency,id,institution,account_id,account_name,owner,kind,start,end,opening,closing,status
    2026-06-12,Bonus,250.00,Income,USD,bonus1,ExampleBank,DEMO001,Holiday,Sam,Savings,2026-06-12,2026-06-18,0,250.00,opened

The columns after id are optional. Repeat identical metadata on every row. OFX bank statements can supply BANKID, ACCTID, ACCTTYPE, BANKTRANLIST dates and LEDGERBAL. The ledger stores a matching digest of the institution and ID. This does not anonymize the file or its transaction details. Confirm the actual coverage dates, especially when only transaction dates are available. Verify the opening and closing balances independently.

- Use opened only for an actual opening on the first covered day. Otherwise an uncovered part of the current month pauses guidance. To extend history backwards, import the immediately preceding statement. Its closing balance must match the existing opening. Current cash stays unchanged.
- Use closed for a final statement ending at zero. Record both sides of internal transfers. A missing statement or a zero balance alone never closes an account. Closed accounts remain in the timeline and historical reports. Undo the latest import for that account first to correct a mistake.
- Today recomputes household cash and the 30-day outlook after confirmation. What-if recalculates deterministic comparisons from current cash and month-to-date flows while retaining original simulations and solver results. Future bills, assumptions and targets remain user-managed. Wealth shows detected patterns and statement payments.
- Accounts support USD and INR. Wealth groups each account under its owner and counts shared accounts once. Balances come from reviewed statements. Optional market quotes are available on the native server. There is no automatic bank sync or folder monitoring.

## PDF and Excel statements

In **Statements**, choose one file per account, or drop a batch and review the files in order. Check the first entries, dates, currency and sign convention. Select an existing account or create one, verify its statement period and balances, then choose **Review entries**. Check categories and repeated purchases before **Confirm statement**. Cancel or skip to leave the journal untouched.

- **Excel** accepts .xlsx and .xls. Select a visible worksheet if prompted. Use a single table with a Date column, a Description column and either Amount or separate Debit and Credit columns. Posting Date, Narration, Withdrawal and Deposit are examples of recognized headings. Map unusual headers under CSV and Excel column names. Use real date cells or text dates. Keep identifiers as text to preserve zeros. Use values-only sheets. Formulas in .xlsx are rejected and .xls uses saved values. No macros are executed. Remove workbook protection, external links and total rows first.
- **PDF** accepts searchable text tables with one transaction per line, a full date, description and a signed amount with two decimals. A header identifying a final running balance or aligned debit and credit columns is supported. Every page needs readable transactions. A PDF password is used only for the current read. Scans, rotated or wrapped tables, pages of legal terms and complex layouts may require a spreadsheet export. No OCR service is used.
- Dollar and rupee symbols or an explicit USD or INR column identify the currency. For ambiguous dates, choose month-first or day-first. Supply a missing year only for a single-year PDF. Check for sign reversal on credit card statements.
- Limits are 2 MB per file, 30 PDF pages, 10,000 transactions and 3 MB per review request. Split large files into consecutive statement periods. No cloud service receives the upload from the installed Mac app.

## Debt, investments and recurring payments

Use one file per account and statement. CSV and text PDF support all seven account kinds. XML OFX/QFX supports bank and card STMTTRN records. For a card, use CCACCTFROM with FI/FID or FI/ORG and ACCTID for repeat matching. Convert loan and investment exports to the CSV contract below. The optional limit, payment and due fields are repeated on every row. Amounts use the statement currency. Use positive limits and next payments, with the due date after the statement end.

    date,description,amount,category,currency,id,institution,account_id,account_name,owner,kind,start,end,opening,closing,limit,payment,due
    2026-06-08,Books,-50,Spend,USD,b1,ExampleBank,CARD001,Travel,Sam,Credit Card,2026-06-01,2026-06-18,-100,-150,1000,25,2026-06-26

| Account kind | Balance and movements |
| --- | --- |
| Checking, Savings, Cash | Use signed cash. For payments to another tracked account, record a negative Transfer and a positive Transfer on the receiving side. |
| Credit Card | Use negative debt. Purchases are negative Spend, refunds positive Spend. Imported cards replace the manual credit snapshot. Limits do not increase cash. |
| Mortgage, Loan | Use negative principal owed. A $300 payment with $60 interest has a +300 Transfer and a −60 Interest on the loan, with a −300 Transfer in cash. Principal reduction is $240. |
| Investment | Use total account market value. Record deposits and withdrawals as Transfer and price changes as Market. Example with a $1,000 opening, +200 Transfer and −30 Market gives a $1,170 close. Include Holding rows for a complete position snapshot. |

Wealth shows tracked net worth, owner balances and up to 50 likely transfers. A link needs exactly one opposite pair of equal size on the same day in the same currency. Ambiguous pairs remain unlinked. Review missing counterparts in Cash flow. Manual credit estimates and untracked property values are excluded from net worth.

Patterns use up to 120 days of unreversed history per account, normalized description and category. The latest three occurrences must have consistent weekly, biweekly or monthly spacing and amounts within 20% of their median. Overdue patterns expire. Estimates are provisional and can miss changes or match coincidences. Statement payment dates override inferred transfer payments. Update them on each statement. A confirmed event replaces one estimate of the same sign with a matching name within three days or the same amount on the same day.

The reserve includes estimated cash outflows and confirmed income. Estimated ending cash also includes predicted income. Card purchases and interest appear in spending without a second cash charge. What-if starts with tracked cash, investments and debt, adjusts current-month flows for recurring patterns and repeats contributions. Loans use contractual schedules when available. Otherwise they repeat observed monthly principal and interest until paid off. Card debt stays constant in this simplified long-term model. Future rate changes and returns are not inferred. Scenarios depend on the selected assumptions. Review missing payments and other obligations in Joint review. Incomplete coverage or stale rates pause guidance.

## Investment positions and loan contracts

Use these synthetic CSV examples in Statements. A printed CSV table is also accepted as a searchable PDF. XML investment and loan statements are unsupported. Keep account metadata identical across rows. Preview the positions or payment table before confirming. Wealth shows the current breakdown. Undo restores the preceding snapshot and forecasts.

### Holdings

    category,currency,institution,account_id,account_name,owner,kind,start,end,closing,symbol,quantity,price,cost_basis
    Holding,USD,ExampleBank,FUND01,Retirement,Alex,Investment,2026-06-01,2026-06-18,1100,DEMO,10.5,100,980
    Holding,USD,ExampleBank,FUND01,Retirement,Alex,Investment,2026-06-01,2026-06-18,1100,CASH,50,1,

Supply a full replacement snapshot with one row per symbol, up to 1,000 positions. Use positive quantities and nonnegative prices with at most eight decimal places. Optional cost_basis is the total position cost in account currency. Use CASH at a price of 1 for settlement cash. Position values round individually to cents or paise, and must sum to closing. If closing is blank, the preview uses the sum. Wealth groups repeated symbols within a currency across accounts. Use unique identifiers for different securities. Short positions are unsupported.

Position rows carry no transaction amount. For a first snapshot without movements, the opening defaults to the closing value. On a later snapshot with no movement rows, the preview proposes the change as Market. Use this only when no external money moved. Otherwise include posted Transfer and Market rows for the entire change alongside the holdings. A later total-only statement clears the previous breakdown. Holdings are included once in the account total. What-if applies individual return assumptions as described below.

### Live quotes and individual returns

The default is offline statement pricing. To opt in on a native installation, set the server environment variable `TWELVE_DATA_API_KEY` using your local secret manager, then restart the native app. Keep the key out of source files, browser inputs and statements. The bundled Compose app network stays isolated.

1. In Wealth expand **Pricing and return** for a holding. Enter the corresponding Twelve Data ticker, optionally qualified by exchange, and save. Review the listing and currency before relying on the price. Clearing the ticker disables external pricing for that holding.
2. While the app is visible, it checks for updates on load, after edits, on tab return and every minute. The server batches up to 50 due tickers, with a five-minute cooldown per ticker. Only explicitly configured tickers are sent, together with provider authentication. See [provider authentication](https://twelvedata.com/docs/introduction/libraries) and [batch request limits](https://support.twelvedata.com/en/articles/5203360-batch-api-requests). Data can be delayed by market hours or subscription limits.
3. Check each source and timestamp. A request failure can retain the last valid price for 15 minutes from retrieval. Quotes older than four days, dated before the statement, or in a different currency fall back to the statement. Market prices update Wealth, unrealized gains and projections. Statement balances, tax costs and cash stay unchanged. The fixed-date demo can show newer quotes than the ledger date.
4. Set an annual return assumption per account and symbol in Wealth or add `annual_return` in percent to Holding or Lot rows. A saved override takes precedence. Clear the override to use the imported assumption, then the scenario default. CASH defaults to zero. Assumptions are user inputs, independent of the latest price.
5. In What-if, expand **Holding projections** to see the selected horizon in nominal USD. Current positions compound monthly after scenario fees and tax assumptions. New contributions earn the scenario return. Withdrawals use unallocated assets before reducing positions proportionally. Simulation uses a shared random shock for existing holdings. Historical snapshots keep their original calculations. Engine v4 corrects an earlier percent conversion error for nonzero returns and fees.

### Tax lots and sales

For a first synthetic import, use the following complete snapshot. Each Lot row includes its total cost, acquisition date and stable lot ID. Keep price and annual return consistent within the symbol.

    category,currency,institution,account_id,account_name,owner,kind,start,end,symbol,quantity,price,cost_basis,lot_id,acquired,annual_return
    Lot,USD,ExampleBank,LOTS01,Funds,Sam,Investment,2026-06-01,2026-06-17,DEMO,10,100,930,first,2026-06-10,5
    Lot,USD,ExampleBank,LOTS01,Funds,Sam,Investment,2026-06-01,2026-06-17,DEMO,0.5,100,50,second,2026-06-11,5

The next file sells one unit from the first lot for $100 net and retains the proceeds as settlement cash. The remaining cost of that lot is $837. Wealth records a $7 realized gain, with no additional deposit.

    category,currency,institution,account_id,account_name,owner,kind,start,end,symbol,quantity,price,cost_basis,lot_id,acquired,annual_return,date,id,proceeds
    Lot,USD,ExampleBank,LOTS01,Funds,Sam,Investment,2026-06-18,2026-06-18,DEMO,9,100,837,first,2026-06-10,5,,,
    Lot,USD,ExampleBank,LOTS01,Funds,Sam,Investment,2026-06-18,2026-06-18,DEMO,0.5,100,50,second,2026-06-11,5,,,
    Holding,USD,ExampleBank,LOTS01,Funds,Sam,Investment,2026-06-18,2026-06-18,CASH,100,1,,,,,,,
    Sale,USD,ExampleBank,LOTS01,Funds,Sam,Investment,2026-06-18,2026-06-18,DEMO,1,,,first,,,2026-06-18,tx1,100

Use a unique sale ID for each lot disposal and a previously imported lot. Costs are allocated proportionally from the remaining basis, rounded to cents or paise. Supply all open positions after the sale and separate Transfer movements for money leaving the account. A Sale row records proceeds for gain tracking only. Omitted positions never imply a sale. A summary Holding row preserves previously known lots only if units and cost still reconcile. Sales must be imported in chronological statements. This is specific-lot bookkeeping with no tax filing, automatic lot selection, wash-sale adjustment or corporate-action processing.

### Fixed monthly loans

    category,currency,institution,account_id,account_name,owner,kind,start,end,opening,closing,due,apr,remaining_months,payment
    Balance,USD,ExampleBank,AUTO01,Car,Sam,Loan,2026-06-01,2026-06-18,-1000,-1000,2026-06-30,12,2,510

Use a single Balance row for a Loan or Mortgage with no posted movements. Otherwise repeat the terms on the posted rows. Supply the annual nominal contract rate as a percentage in apr, next due date in due and remaining_months from 1 to 600. The optional payment is monthly principal plus interest, excluding escrow and fees. If omitted, the app calculates a level payment. Interest uses the annual rate divided by 12, rounded to minor units each month. Due dates clamp to month end. The final payment clears all remaining principal, including any balloon. Review the last payment before confirming.

Subsequent statements without revised terms roll the fixed contract forward using the new outstanding balance and original payment. Import revised terms if the lender changes the contract. For irregular dates, changing rates, interest-only periods or different accrual conventions, import the actual lender table.

### Lender installment table

    date,category,principal,interest,currency,institution,account_id,account_name,owner,kind,start,end,opening,closing
    2026-06-25,Installment,0,10,USD,ExampleBank,HOME01,Home,Shared,Mortgage,2026-06-01,2026-06-18,-1000,-1000
    2026-07-25,Installment,1000,10,USD,ExampleBank,HOME01,Home,Shared,Mortgage,2026-06-01,2026-06-18,-1000,-1000

Supply up to 600 future installments in increasing date order, with nonnegative principal and interest. The principal must clear the entire closing debt. Leave fixed-term columns blank. A later statement retains only future installments and must reconcile to them. Import a replacement table after a prepayment or contract change.

Schedules never post future transactions. The reserve includes upcoming payments and the long-term model replaces observed loan costs with scheduled principal and interest. Only principal reduces debt. The first modeled month runs through the next monthly anniversary of the household date. Archived simulations retain their original inputs.

## Import contract

Use UTF-8 with ISO dates, decimal point, signed movements, explicit USD or INR and stable transaction IDs where available. Opening balance is immediately before the first covered day. Check the closing balance against the source. Outflows are negative, refunds are positive Spend and withdrawals are positive Invest. Interest counts as spending. Use Principal only for principal and Transfer for both sides of internal movements. Other is outside allocation. Do not duplicate transfers as purchases. Only include posted items.

    date,description,amount,category,currency,id
    2026-06-01,Synthetic payroll,1000.00,Income,USD,pay1
    2026-06-02,Synthetic books,-25.50,Spend,USD,b1

CSV headers can be remapped per account. XML OFX/QFX needs a single CURDEF, STMTTRN records with DTPOSTED, NAME or MEMO, TRNAMT, FITID. Choose categories during review. Searchable PDF statements may contain up to 30 pages. See the statement guide above. Scanned files and legacy SGML are unsupported. Stay below 2 MB per file, 3 MB per request and 10,000 rows per confirmation. Split large statements into consecutive periods. The server checks accepted rows again. Original files are discarded.

## Checks

After native setup install the test browser once with `node_modules/.bin/playwright install chromium`. Run `make verify` for lint, formatting, type checks, domain/API tests and browser flows. `make benchmark` loads a disposable 100,000-row ledger. `make rehearse` checks synthetic SQLite recovery and schema restart. `make bundle` creates a local source kit one directory above this folder. Never distribute it as a verified release.

See [operations](docs/operations.md), [security](SECURITY.md) and [tested scope and remaining gaps](docs/progress.md). The 2010 shell/HTML files in the original repository are unused and excluded from the kit.

## Temporary phone demo on macOS

On trusted home Wi-Fi only, run `make phone` after native setup. This uses en0 and DHCP, with a separate synthetic ledger at .state/phone. Open the printed HTTP URL from the same subnet and enter username **demo** and the temporary password in .state/phone/password. Keep the Mac awake. Stop with Control-C or wait 24 hours. The password changes on restart. Do not use real information, reuse a password or expose this port outside the LAN. HTTP provides no transport encryption. If Wi-Fi changes, stop and restart.

## Local read-only demo reports

[Local MCP reports and LM Studio setup](docs/mcp-local.md) covers the native demo bridge. Enabled clients can retain aggregate figures. Use invented data only.

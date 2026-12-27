# Evaluation record

Local demo GO. Public source NO-GO. Artifact release NO-GO. Private financial use NO-GO.

Native FastAPI, one transactional SQLite writer, bundled React/TypeScript and a separate PostgreSQL Compose demo. SQLite keeps the native Mac path independent of Docker. One household per installation avoids shared tenant queries. PostgreSQL uses a transaction advisory lock. schema.sql initializes tables idempotently. No forward migration track for future incompatible schemas yet.

## Calculation reference

Amounts are signed cents or paise. Decimal calculations round half up to cents. Display percentages round to a tenth. INR uses one dated USD per INR quote in millionths, applied to grouped amounts. Historical periods use this same quote. Missing current quotes suppress combined reporting. Reversals cancel the original journal amounts. Every movement pairs a cash amount with an equal opposite category entry.

Allocation income is posted take-home pay. Spending includes interest net of refunds. Net investing excludes transfers. Residual equals income less spending, investing and principal. Other funding and unmatched transfers are separate. Periods are calendar months including the partial current month. Zero or negative income has no percentages.

Policy uses the minimum closing cash along confirmed events through day 30, with outflows first on a date. Subtract floor and distinct earmarks. Clamp investment to nonnegative headroom, remaining target and contribution room. Do not add historical residual. Coverage, policy and FX checks apply at the household date. This depends on correct user classification and complete confirmed obligations.

Scenario engine v3 starts with tracked cash, investments and debt. It adjusts monthly residual for detected recurring flows and individual loan payoffs over 240 months. Each month it applies the net annual rate divided by 12 to prior investments, then adds contributions. Net rate is return less fees multiplied by one minus tax fraction. Real values discount by compounded monthly inflation. Changes adjust cash by month index. Month one is the first modeled month. The solver searches integer cents for the smallest total extra monthly investment reaching the goal by year 20 while preserving the floor. Purchase capacity is minimum remaining excess cash. Stochastic results use 200 independent paths of independent additive normal monthly return shocks, annual volatility divided by square root of 12, seed 42. No asset correlations or historical inputs. The goal test is first touch with no floor breach anywhere. Contractual loan payments are scheduled in monthly buckets. Other Today events are not independently added. Results represent modeled tracked net worth.

## Historical baseline evidence

- 20 Python tests including a generated allocation property, XML and malformed inputs, actual demo CSV, invariants, duplicates, reversal/retry, dated INR, policy caps, shortfalls, stale inputs, timing, projection repeatability, solver, separate household databases, invitation, two sessions, optimistic conflicts, CSRF, host, origin and canary suppression. Starlette warns that its httpx test client will be deprecated.
- Chromium desktop and 375px phone manually inspected. Script checks six views for overflow, undo then preview and confirm sample, allocation, three alternatives, two partner contexts, approval, larger bill, stale suppression and page requests confined to loopback. Baseline shows $10,000 income, $5,500 spending, $2,000 investing, $500 principal and $2,000 residual. Cash $12,000 less $1,500 bill and $10,000 reserve leaves $500, with $500 target gap. Raising bill to $2,300 yields no investment and $300 shortage.
- Apple M1 Pro, Python 3.12, native SQLite, 20 × 5,000 synthetic rows. Parse, confirm and commit in 0.753 s. Median of ten dashboard computations 131.24 ms excluding HTTP and rendering. Separate from fast tests.
- Local Docker Desktop ARM64 build and loopback login plus PostgreSQL decision smoke passed. No AWS deployment. Local rehearsal verified backup round trip, wrong key, tampering, existing-file refusal, schema restart and interrupted SQL rollback.
- Gitleaks found no recognized secrets across five reachable commits. A separate history check flagged possible financial references in legacy categories, process and historical index.html. Keep source quarantined for owner review. The local kit omits legacy history.

## Remaining work and release checklist

Next security test is an isolated parser escape assessment with synthetic sentinel files and denied outbound access. Current subprocess has a clean environment, temporary directory, CPU and wall timeout, Linux address-space cap and PDF page cap. It shares host file permissions. Mac worker memory and network isolation, encrypted temporary storage verification, TLS activation and physical device tests are outstanding. No OCR, arbitrary bank layouts or pending transition matching. Duplicate IDs are strict. Same-day memo and amount matches require review. Files are confirmed separately. See README for matching and recurrence coverage. Original file hashes and a detailed split editor remain open.

Wealth includes loan schedules, holdings, and optional total position costs. Payroll waterfalls, tax lots, historical FX bridge, budget bands, realized outcomes, comprehensive reminders, variable asset/debt paths and richer sensitivity tools remain open. AI is disabled. Synthetic MCP Apps and legacy card tests are available. See [dashboard notes](overview.md). No third-party service receives ledger content.

Before release require independent review of history, workflow ownership, protected branches/tags, dependency and license audit, action lint, static and image scans, SBOM, provenance, immutable digest verification, signed owner promotions and rollback tests. The check workflow and dependency update configuration are unactivated. No live GitHub verification, signed updater, disaster failover, immutable object backup or power-loss testing. The local rehearsal covers only SQLite and encrypted recovery. Do not enable auto-deployment.

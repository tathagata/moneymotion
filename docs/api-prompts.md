# Codex prompts for the MoneyMotion core API

Run one at a time from app. Keep all fixtures synthetic, preserve browser compatibility and keep private and LAN access disabled for MCP.

## 1. Separate the reporting contract from household state

> Inspect api.execute, ledger.dashboard, engine.allocation and mcp_report.report. The state operation returns most household fields plus CSRF, while MCP must map positional amounts and inspect decision fields. Implement a shared, versioned reporting service with named fields, an explicit response allowlist, revision, as-of date, currency, integer minor units and nullable budget fields. Use it in the MCP reader and a session-authorized browser read operation. Preserve existing state clients. Seed canaries in account names, memos, notes, new household keys and secrets. Prove none reach report payloads or errors. Compare the three reports against the dashboard on identical snapshots.

## 2. Make blocked and missing data unambiguous

> Replace reliance on free-text decision.block in engine.decide and ledger.dashboard with stable reason codes alongside the existing UI messages. Cover stale or incomplete accounts, missing FX, absent policy, nonpositive income and unmatched transfers. Keep account names out of machine responses. Specify when each report can safely return figures. Preserve MCP’s conservative all-amounts-withheld behavior until this policy is reviewed. Test an older demo without budget, a zero budget, negative headroom, INR rounding and partial month coverage. Verify no caller interprets null as zero.

## 3. Keep reads and parsing out of the writer queue

> Trace ledger.transaction and api.execute. SQLite begins immediate transactions and PostgreSQL takes an advisory lock even for reads. Add consistent read-only snapshots for reports and move expensive preview parsing outside exclusive write sections. Revalidate the session, revision and input invariants before any confirmation. Add concurrent reader, stale confirmation and rollback tests. Benchmark p50 and p95 writer latency with the existing 100,000-row synthetic ledger before and after. Document SQLite and PostgreSQL evidence separately.

## 4. Define predictable errors and safe retries

> Introduce typed request validation by operation for POST /api. Preserve browser error text while adding stable codes and meaningful HTTP status for validation, authentication, CSRF, revision conflicts and throttling. Prevent raw exception and request-body disclosure. Add household- and member-scoped idempotency for confirm and undo with bounded retention and atomic persistence. Test lost responses, identical retries, key reuse with changed payloads, expired sessions and simultaneous partner edits. Verify no duplicate journal entries.

## 5. Design consent before expanding access

> Produce a design and synthetic contract tests for revocable, expiring, household-scoped aggregate access. Compare per-client grants with the existing browser session model. Specify data minimization, reauthentication, local approval, revocation, audit retention without balances and denial after membership changes. Keep implementation disabled. Do not export cookies, create a generic operation proxy, expose a listener or grant the current MCP process private access.

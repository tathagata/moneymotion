# Family overview

The dashboard refreshes on return to a visible tab, once per minute while Today is visible, and after saved edits. It pauses polling during credit edits. It does not retrieve bank data, execute transfers or run background advice when closed.

- Cash on hand sums dated cash balances. Available cash is the lowest projected balance over 30 days less protected cash. Negative capacity becomes a shortfall.
- With no imported cards, tap available credit to record a combined USD limit and debt balance. The dated credit snapshot expires on the next household date. Credit availability is floored at zero and never funds an investment. Schedule debt minimums in Joint review.
- Daily spending uses signed Spend and Interest movements, including refunds. Tap a day for up to 100 entries. Reversals cancel. Shading is relative to the selected month's highest expense day. A past month with incomplete statement coverage is labeled partial. INR amounts use the current dated conversion rate.
- The monthly spending limit is a recurring household policy field in Joint review. It covers spending and interest. The forecast conservatively sets aside every future outflow in the same month, including minimum payments. Remaining budget is the limit less posted expenses. New spending is capped at the lower of the post-bill budget and available cash. The daily pace divides that cap by the remaining days from tomorrow. The slider shows the cost of using the same cash for spending or investing.
- The sample has an $8,000 spending limit and $15,000 aggregate credit limit with $3,600 owed. The daily sample expands the original purchases without changing cash flow totals. The one-time demo upgrade reverses the original batch only when it matches the shipped seed exactly and is the only active import.

## Fast scenarios

Tap Invest more, Cut spending, Big purchase or Income pause. Choose an amount and a horizon. A plus sign on the monthly cash change means positive net cash flow. The stress check applies the preset loss or purchase immediately against confirmed events, without assuming future savings. Long-term projections include tracked assets and debt and adjust recurring flows and loan payoffs as described in the [import guide](../README.md). They do not repeat the separate bill schedule. The income pause defaults to one full month of lost income. A spending cut repeats for 240 months. A purchase occurs in month one. Presets replace one another and retain custom changes. Reset clears the draft. Only Save comparison stores a result and runs the 200-path simulation.

## MCP UI development

Run `node tests/mcp.mjs` after installing the test browser. This uses a disposable invented ledger, the official Apps SDK, an in-memory transport and a sandboxed mock host. `node ops/mcp-preview.mjs --synthetic` exposes a single local stdio tool with a fixed synthetic snapshot and a ui://moneymotion/overview-v1.html resource. There is no listener. The tool never reads the phone or installed household ledger. No client is configured by the demo.

The separate native demo adapter in mcp/ uses the native synthetic database. Run the native demo once, then `make mcp-build mcp-verify` for read-only aggregate, text and legacy compatibility checks. Keep these test tools disconnected from private households and cloud clients.

## Design references

The design adapts the cash-flow view from [Empower](https://www.empower.com/tools/budgeting-cash-flow), flexible monthly planning from [Monarch](https://help.monarch.com/hc/en-us/articles/360048883631-Creating-Your-Budget-in-Monarch), and explicit targets from [YNAB](https://support.ynab.com/en_us/getting-started-with-targets-ryAEP08xC). The UI resource follows the [MCP Apps overview](https://modelcontextprotocol.io/extensions/apps/overview).

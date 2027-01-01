# Boundary and retention

The browser demos are for synthetic evaluation only. See [installed Mac security and recovery](docs/daily.md) for the separately managed private desktop app and [the optional backup account](vault/README.md) for AWS isolation. The following demo guidance does not grant public deployment approval. The desktop app uses ephemeral certificate pinning, authenticated local access, isolated statement parsing, and no outbound network access from the app server. The backup controller sees plaintext in memory and owns the recovery key. Protect the entire OS account.

## Demo and shared household boundaries
 Keep the service on loopback. One installation is one household. Both members can see all sources, transactions, policies, comments, scenarios and exports. Separate households need separate OS accounts, origins and data stores. Local admins, malware and an unlocked browser can read the ledger. Log out and lock the Mac. Use FileVault including temporary and swap storage, encrypted Time Machine and offline recovery keys. No public ingress. Report issues privately with invented reproductions.

Browser → same-origin API → bounded parser → reviewed preview → transactional journal → calculations → browser. Originals are discarded, previews live in browser memory, ledger history and comments persist until the installation is deleted. Undo appends compensating entries. Remove exports separately and expire backup copies under your own retention schedule. Keep backups and recovery keys separate. Losing both the installed data and the recovery key is irreversible.

Threats include malicious files and spreadsheet formulas, hostile sites, stolen sessions, insecure updates, accidental commits and compromised dependencies. Restrict inputs, render text, check origin and host, use expiring cookies, inspect locks before installation, keep data out of source and verify restore before updates. These measures cannot contain a parser exploit or a compromised host on their own. Legacy files include apparent statement references and category data. Quarantine all publication pending history review, removal of sensitive material by the owner and credential rotation if relevant. Never run or serve legacy HTML or process.

## Optional native price lookup

By default no market provider is contacted. Both a server-side TWELVE_DATA_API_KEY and an explicit per-holding ticker mapping in Wealth are required. Both household members can manage these mappings. They persist by account and symbol across statements. The native server contacts only api.twelvedata.com over HTTPS with configured tickers and API authentication. Provider logs may reveal interest in particular securities and the server IP. Statement files, balances, quantities, identifiers of family members, lots and scenario parameters stay local. Never enter credentials as tickers. The app does not follow HTTP redirects. Raw quotes live in memory. Saved scenario inputs and outputs may retain derived valuations. Clear mappings and remove the environment variable before restarting to disable the integration.

## Local read-only demo reports

[MCP and project security review](docs/mcp-security.md) covers the native demo bridge. Enabled clients can retain aggregate figures. Use invented data only.

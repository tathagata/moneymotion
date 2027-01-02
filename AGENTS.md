# AGENTS.md

Guidance for coding agents working in this repository. Humans: start with README.md.

MoneyMotion is a local-first household finance app: a FastAPI + SQLite ledger, a React/TS
UI (`web/app.tsx`, one bundle built by esbuild), and a native macOS desktop install with
its own supervisor. **This repository is public.** Treat every committed byte as public
forever.

## Non-negotiables

- **Synthetic data only.** Never read, copy or commit real statements, ledgers, keys,
  snapshots or anything under `~/Library/Application Support/MoneyMotion/data|keys|snapshots`.
  Tests build their own PDFs and workbooks (`tests/test_statements.py` helpers).
- **No network from the app.** The server and parser run in deny-by-default macOS sandboxes
  (`isolation.py`). The only outbound path is the optional AI extractor child (see below).
  Do not add other egress, analytics, CDNs or remote fonts.
- **Never log content.** No statement text, amounts, descriptions, filenames or identifiers
  in logs, errors or exceptions returned to the UI.
- **Before every commit:** `python3 ops/boundary.py` and `gitleaks git --staged --redact .`.
  Stage explicit paths. No account IDs, URLs of private endpoints or personal paths.
- **Never touch the live install** without the owner asking: no `ctl update`, upgrade
  scripts, quitting or relaunching the app, or running `native/install.py` again.

## Commands

```bash
make setup           # uv sync --locked + npm ci
make build           # esbuild web/app.tsx -> dist/
make verify          # everything CI runs on macOS: tsc, prettier, ruff, pytest, browser, MCP
make review-local    # verify + print the release digest to approve
.venv/bin/python -m pytest -q tests/test_extractor.py      # one file
.venv/bin/ruff format <files> && .venv/bin/ruff check <files>
node_modules/.bin/prettier --write web/app.tsx web/app.css
```

`make verify` must pass before a PR. macOS-only tests (sandbox, supervisor, browser) are
skipped elsewhere; CI runs them on `macos-15`.

## Layout

| Path                                                                                      | Role                                                                                                                                                   |
| ----------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `api.py`, `ledger.py`, `engine.py`, `family.py`, `instruments.py`, `lots.py`, `market.py` | server and domain logic                                                                                                                                |
| `parser.py`                                                                               | statement readers (CSV/OFX/PDF/Excel) and the AI text mode + masking; runs sandboxed with no ledger access                                             |
| `extractor.py`                                                                            | optional AI client; runs in its own sandbox child (reads only itself, `parser.py`, runtime; Bedrock: `~/.aws`, outbound 443; local: one loopback port) |
| `controller.py`, `isolation.py`, `storage.py`, `recovery.py`                              | local supervisor: sandboxes, releases, snapshots                                                                                                       |
| `native/`                                                                                 | first install, Swift shell, one-time upgrade scripts                                                                                                   |
| `web/`                                                                                    | UI source; `dist/` is generated                                                                                                                        |
| `docs/daily.md`, `SECURITY.md`                                                            | install, release, recovery and the privacy boundary                                                                                                    |

## Releases to the installed app

- Normal release: `make review-local`, then the owner runs `ctl update "$PWD" <digest>`.
  It copies only `controller.FILES` and **refuses** changes to `uv.lock` or `schema.sql`.
  Adding a release file means adding it to `controller.FILES` (and `ops/bundle.py`).
- `ctl update` never updates `control/` (the supervisor). A change to `controller.py`,
  `isolation.py` or the dependency lock needs a one-time, hash-pinned upgrade script like
  `native/upgrade_ai.py`: pin before/after hashes, install wheels **by the locked URL and
  SHA-256** (not `--offline name==version`; a fresh uv cache cannot resolve offline),
  snapshot, roll back on failure, provide `--check`. `tests/test_upgrade_ai.py` pins the
  current supervisor and lock; update its pins when they change.
- Tests that start a supervisor use port **18742**. The real app listens on 8742, and a
  freshly imported `controller` module defaults back to it.

## Optional AI extraction

Off unless an owner-only `extractor.json` exists; it picks the provider (see
`docs/daily.md`). PDF/Excel text is masked in the parser sandbox (Luhn card numbers, 9+
digit runs), re-checked in `extractor.py`, then sent either to an IAM-authenticated
zero-retention Bedrock Lambda maintained in a separate infrastructure repository (model
optional, from the Lambda's allowlist) or to an OpenAI-compatible server on one
`127.0.0.1` port (`provider: local`, no `~/.aws`, loopback-only sandbox). Both return
the Lambda's response shape, converted to CSV through the normal parser and review. An
absent `MM_EXTRACTOR_PROVIDER` means `bedrock`: `extractor.py` ships with normal
releases and must keep working under the old supervisor. The masking rules must stay
identical to that service's contract: `tests/fixtures/redaction-vectors.json` is a copy
pinned by SHA-256 in `tests/test_extractor.py`; change both sides together. For the
local provider `extractor.py` mirrors the service's system prompt, output schema and
validation, also pinned by SHA-256; change them only together with the service.

## UI rules

Two global rules in `web/app.css` silently break new panels while tests still pass:
`footer` is absolutely positioned on desktop and hidden on phones, and
`.readback > div:not(.fields)` turns direct child divs into space-between rows. For any UI
change, add Playwright layout assertions (bounding boxes, no horizontal overflow at 375px),
look at a phone-width screenshot, and run prettier.

## Git workflow

Branch from `master`, open a PR, wait for both CI jobs (`mac`, `public-image`: tests,
gitleaks history, boundary, Trivy, image scan), let the owner merge. Only then prepare a
release from `master`. Commit messages explain why; keep unrelated refactors out.

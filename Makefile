.PHONY: setup build demo private verify clean-demo rehearse benchmark bundle
setup:
	uv sync --locked
	npm ci --ignore-scripts --no-audit --no-fund
build:
	node_modules/.bin/esbuild web/app.tsx --bundle --minify --legal-comments=none --outdir=dist
demo: build
	.venv/bin/python start.py demo
private: build
	.venv/bin/python start.py private
verify: build verify-vault
	node_modules/.bin/tsc --noEmit
	node_modules/.bin/prettier --check web tests/*.mjs package.json tsconfig.json
	.venv/bin/ruff format --check *.py tests ops native vault/*.py
	.venv/bin/ruff check *.py tests ops native vault/*.py
	.venv/bin/python -m pytest -q
	node tests/browser.mjs
	node tests/mcp.mjs
clean-demo:
	.venv/bin/python -c "import shutil; shutil.rmtree('.state/demo',ignore_errors=True)"
rehearse:
	.venv/bin/python rehearsal.py
benchmark:
	.venv/bin/python benchmark.py
bundle:
	.venv/bin/python ops/bundle.py
.PHONY: phone
phone: build
	.venv/bin/python phone.py

.PHONY: mcp-build mcp-verify
mcp-build:
	npm --prefix mcp ci --ignore-scripts --no-audit --no-fund
	node_modules/.bin/esbuild mcp/card.js --bundle --minify --outfile=mcp/dist/card.js
mcp-verify:
	.venv/bin/python -m pytest -q tests/test_mcp_report.py
	.venv/bin/python ops/check_mcp.py

LOCAL_HOME := $(HOME)/Library/Application Support/MoneyMotion
CONTROL := "$(LOCAL_HOME)/runtime-env/bin/python" -I -B "$(LOCAL_HOME)/control/controller.py"
.PHONY: install-local review-local update-local rollback-local backup-local status-local verify-vault
install-local: verify
	mkdir -p .state
	swiftc -module-cache-path .state/swift native/MoneyMotion.swift -o .state/MoneyMotion
	.venv/bin/python native/install.py
review-local: verify
	.venv/bin/python -c "from controller import digest,Path;print(digest(Path.cwd()))"
update-local:
	$(CONTROL) update "$(CURDIR)" "$(APPROVED)"
rollback-local:
	$(CONTROL) rollback
backup-local:
	$(CONTROL) backup
status-local:
	$(CONTROL) status
verify-vault:
	cd vault && uv sync --locked && .venv/bin/python -m pytest -q

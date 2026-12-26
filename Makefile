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
verify: build
	node_modules/.bin/tsc --noEmit
	node_modules/.bin/prettier --check web tests/*.mjs package.json tsconfig.json
	.venv/bin/ruff format --check *.py tests ops
	.venv/bin/ruff check *.py tests ops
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
	node mcp/test.js --browser

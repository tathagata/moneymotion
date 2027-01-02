"""Copy only the runnable kit. Exclude state, generated binaries and history."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

files = (
    """.dockerignore .gitignore Dockerfile Makefile README.md SECURITY.md
api.py benchmark.py compose.yaml engine.py family.py instruments.py lots.py market.py ledger.py package-lock.json package.json
phone.py parser.py pyproject.toml recovery.py rehearsal.py schema.sql start.py tsconfig.json uv.lock
web/index.html web/app.tsx web/app.css web/style.d.ts tests/browser.mjs tests/smoke.mjs tests/test_system.py tests/test_family.py
mcp_report.py tests/test_mcp_report.py mcp/package.json mcp/package-lock.json mcp/server.js mcp/card.html mcp/card.js mcp/format.js mcp/test.js mcp/config.js
docs/overview.md ops/card.mjs ops/mcp-preview.mjs tests/mcp.mjs
docs/mcp-local.md docs/mcp-security.md docs/api-prompts.md
ops/nginx.conf ops/bundle.py ops/boundary.py ops/check_mcp.py docs/daily.md
native/install.py native/upgrade_excel.py native/MoneyMotion.swift controller.py daily_server.py isolation.py storage.py tests/owner.mjs tests/test_daily.py tests/test_statements.py
extractor.py tests/ai.mjs tests/test_extractor.py tests/fixtures/redaction-vectors.json native/upgrade_ai.py tests/test_upgrade_ai.py
native/upgrade_models.py tests/test_upgrade_models.py
tests/test_extractor_providers.py tests/test_extractor_sandbox.py tests/test_extractor_api.py
vault/bucket.yaml vault/README.md vault/pyproject.toml vault/uv.lock vault/s3.py vault/test_s3.py
.github/workflows/verify.yml .github/dependabot.yml docs/operations.md docs/progress.md""".split()
    + ["MoneyMotion Demo.command"]
)


def bundle():
    target = Path("../MoneyMotion-daily.zip")
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as z:
        for file in files:
            if (
                Path(file).resolve() != Path(file).absolute()
                or not Path(file).is_file()
            ):
                raise ValueError()
            z.write(file, "MoneyMotion/" + file)
    with ZipFile(target) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(files) == len(set(files))
        print(len(files), "files validated")


if __name__ == "__main__":
    bundle()

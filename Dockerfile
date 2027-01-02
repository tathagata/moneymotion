FROM node:26-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS ui
WORKDIR /ui
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/app.tsx web/app.css web/index.html web/
RUN node_modules/.bin/esbuild web/app.tsx --bundle --minify --legal-comments=none --outdir=dist

FROM ghcr.io/astral-sh/uv@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS tools
FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS deps
COPY --from=tools /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-build

FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
RUN apk add --no-cache --upgrade busybox=1.38.0-r13 ssl_client=1.38.0-r13 sqlite-libs=3.54.1-r2
WORKDIR /app
COPY --from=deps /app /app
COPY api.py ledger.py start.py parser.py engine.py family.py instruments.py lots.py market.py schema.sql ./
COPY web/index.html web/index.html
COPY --from=ui /ui/dist dist
ENV PYTHONDONTWRITEBYTECODE=1 MM_TEST_ROOT=/tmp/state MM_CONTAINER=demo
USER 10001:10001
CMD [".venv/bin/python","start.py","demo"]

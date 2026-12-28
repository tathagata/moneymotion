FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS ui
WORKDIR /ui
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web web
RUN node_modules/.bin/esbuild web/app.tsx --bundle --minify --legal-comments=none --outdir=dist

FROM ghcr.io/astral-sh/uv@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS tools
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
COPY --from=tools /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY api.py ledger.py start.py parser.py engine.py family.py instruments.py lots.py market.py schema.sql ./
COPY web/index.html web/index.html
COPY --from=ui /ui/dist dist
ENV PYTHONDONTWRITEBYTECODE=1 MM_TEST_ROOT=/tmp/state MM_CONTAINER=demo
USER 10001:10001
CMD [".venv/bin/python","start.py","demo"]

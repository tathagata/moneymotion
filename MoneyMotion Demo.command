#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ ! -x .venv/bin/python || ! -f dist/app.js || ! -f dist/app.css ]]; then
    make setup build
fi
unset DATABASE_URL MM_CONTAINER MM_DEMO_PORT MM_TEST_ROOT
echo 'Open http://127.0.0.1:8741 in your browser. Press Control-C to stop.'
exec .venv/bin/python start.py demo

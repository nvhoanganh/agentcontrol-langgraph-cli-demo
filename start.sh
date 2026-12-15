#!/usr/bin/env bash
# Run the configured live demo from any working directory.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
  echo "Missing virtual environment. Run: python3 -m venv .venv && .venv/bin/python -m pip install -e '.[live]'" >&2
  exit 1
fi

if [[ -f .env ]]; then
  set -a
  source .env
  set +a
fi

# The running CLI needs no management API token.
unset LAUNCHDARKLY_ACCESS_TOKEN

: "${LAUNCHDARKLY_SDK_KEY:?Set LAUNCHDARKLY_SDK_KEY in .env}"
: "${OPENAI_API_KEY:?Set OPENAI_API_KEY in .env}"

exec .venv/bin/python -m seller_demo --live --seller local-demo-smoke --trace "$@"

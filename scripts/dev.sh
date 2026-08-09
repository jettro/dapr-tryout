#!/usr/bin/env bash
# Run the whole system locally with the Dapr CLI multi-app run (no Kubernetes).
#
# Requires:
#   * `dapr init` (self-hosted) already run once
#   * A local Redis on localhost:6379  (docker run -d -p 6379:6379 redis:7-alpine)
#   * dapr/secrets.local.json created from the example (with your OpenAI key),
#     or OPENAI_API_KEY exported in the environment.
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -f dapr/secrets.local.json ]; then
  echo "Create dapr/secrets.local.json from dapr/secrets.local.json.example first." >&2
  exit 1
fi

dapr run -f dapr/dapr.yaml

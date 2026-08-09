#!/usr/bin/env bash
# Deploy (or upgrade) the case-management app to the current kube context.
#
# Requires:
#   * Dapr installed in the cluster (dapr init -k)
#   * OPENAI_API_KEY set in the environment
#   * The image built (scripts/build-image.sh)
set -euo pipefail

cd "$(dirname "$0")/.."

RELEASE="${RELEASE:-ccm}"
NAMESPACE="${NAMESPACE:-case-management}"
IMAGE_REPO="${IMAGE_REPO:-ccm}"
IMAGE_TAG="${IMAGE_TAG:-dev}"

: "${OPENAI_API_KEY:?Set OPENAI_API_KEY in your environment first}"

helm upgrade --install "${RELEASE}" charts/case-management \
  --namespace "${NAMESPACE}" --create-namespace \
  --set image.repository="${IMAGE_REPO}" \
  --set image.tag="${IMAGE_TAG}" \
  --set openai.apiKey="${OPENAI_API_KEY}" \
  --wait --timeout 5m

echo
echo "Deployed. Frontend: http://localhost:30080   Intake API docs: http://localhost:30081/docs"
kubectl -n "${NAMESPACE}" get pods

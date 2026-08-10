#!/usr/bin/env bash
# Deploy (or upgrade) the case-management app to the current kube context.
#
# Requires:
#   * Dapr installed in the cluster (dapr init -k)
#   * OPENAI_API_KEY set in the environment, or an existing Kubernetes Secret
#   * The image built (scripts/build-image.sh)
set -euo pipefail

cd "$(dirname "$0")/.."

RELEASE="${RELEASE:-ccm}"
NAMESPACE="${NAMESPACE:-case-management}"
IMAGE_REPO="${IMAGE_REPO:-ccm}"
IMAGE_TAG="${IMAGE_TAG:-dev}"
OPENAI_SECRET_NAME="${OPENAI_SECRET_NAME:-ccm-openai}"

kubectl create namespace "${NAMESPACE}" \
  --dry-run=client --output yaml | \
  kubectl apply --server-side --field-manager=ccm-deploy --filename - >/dev/null

if [[ -n "${OPENAI_API_KEY:-}" ]]; then
  # Feed the key over stdin so it is not stored in shell history, process
  # arguments, or Helm release values.
  printf '%s' "${OPENAI_API_KEY}" | \
    kubectl --namespace "${NAMESPACE}" create secret generic "${OPENAI_SECRET_NAME}" \
      --from-file=OPENAI_API_KEY=/dev/stdin \
      --dry-run=client --output yaml | \
    kubectl apply --server-side --field-manager=ccm-deploy --filename - >/dev/null
  unset OPENAI_API_KEY
elif ! kubectl --namespace "${NAMESPACE}" get secret "${OPENAI_SECRET_NAME}" >/dev/null 2>&1; then
  echo "Set OPENAI_API_KEY or create Secret ${NAMESPACE}/${OPENAI_SECRET_NAME} first." >&2
  exit 1
fi

helm upgrade --install "${RELEASE}" charts/case-management \
  --namespace "${NAMESPACE}" \
  --set image.repository="${IMAGE_REPO}" \
  --set image.tag="${IMAGE_TAG}" \
  --set openai.existingSecret="${OPENAI_SECRET_NAME}" \
  --wait --timeout 5m

# The OpenAI client resolves and caches the secret on first use. Restart the
# agent after an install/upgrade so a rotated external Secret is picked up.
kubectl --namespace "${NAMESPACE}" rollout restart deployment \
  --selector="app.kubernetes.io/instance=${RELEASE},app.kubernetes.io/component=agent" >/dev/null
kubectl --namespace "${NAMESPACE}" rollout status deployment \
  --selector="app.kubernetes.io/instance=${RELEASE},app.kubernetes.io/component=agent" \
  --timeout=5m

echo
echo "Deployed. Frontend: http://localhost:30080   Intake API docs: http://localhost:30081/docs"
kubectl -n "${NAMESPACE}" get pods

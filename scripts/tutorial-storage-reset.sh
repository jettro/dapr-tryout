#!/bin/sh
# Intentionally discard only the tutorial namespace and restore chapter 5's baseline.
set -eu
cd "$(dirname "$0")/.."
context=${1:?Usage: tutorial-storage-reset.sh KUBECTL_CONTEXT}
namespace=ccm-kubernetes
printf 'Resetting tutorial namespace %s in context %s\n' "$namespace" "$context"
kubectl --context "$context" --request-timeout=10s get nodes >/dev/null
kubectl --context "$context" delete namespace "$namespace" --ignore-not-found --wait=true --timeout=180s
kubectl --context "$context" apply -k deploy/monitoring
kubectl --context "$context" apply -k deploy/client
for deployment in redis triage cases frontend prometheus grafana; do
    kubectl --context "$context" -n "$namespace" rollout status "deployment/$deployment" --timeout=180s
done
kubectl --context "$context" -n "$namespace" wait pod/lab-client --for=condition=Ready --timeout=120s
printf '\nDisposable baseline: expect appendonly=no, an empty save setting, and 0 cases.\n'
kubectl --context "$context" -n "$namespace" exec deployment/redis -- redis-cli CONFIG GET appendonly save
kubectl --context "$context" -n "$namespace" exec deployment/redis -- redis-cli HLEN kubernetes-tutorial:cases
printf '\nChapter 5 baseline ready. Restart monitoring port-forwards if needed.\n'

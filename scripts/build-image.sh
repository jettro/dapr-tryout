#!/usr/bin/env bash
# Build the single application image used by every service.
# With OrbStack the image is immediately available to the local cluster.
set -euo pipefail

cd "$(dirname "$0")/.."

IMAGE="${IMAGE:-ccm:dev}"

echo "Building ${IMAGE} ..."
docker build -f docker/Dockerfile -t "${IMAGE}" .
echo "Done: ${IMAGE}"

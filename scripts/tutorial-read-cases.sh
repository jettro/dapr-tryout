#!/bin/sh
# Run the checkout's GET-only reader inside the lab, avoiding stale image copies.
set -eu
script_directory=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
subject=${1:?Usage: tutorial-read-cases.sh SUBJECT [reader options]}
shift
exec kubectl -n ccm-kubernetes exec -i lab-client -- \
    python - --subject "$subject" "$@" < "$script_directory/tutorial-records.py"

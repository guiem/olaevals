#!/usr/bin/env bash
# Recompute every number in manuscript v0.2 and check it against the reported value.
#   bash reproduce_v02.sh           use this checkout (public repository or lab)
#   bash reproduce_v02.sh --pinned  use the manuscript's commit 1679f91 (lab only)
set -euo pipefail
PIN=1679f91280ec007ad06d1a4789912e53a440b28e
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
ROOT="$REPO"
if [ "${1:-}" = "--pinned" ]; then
  ROOT="$(mktemp -d)"
  trap 'rm -rf "$ROOT"' EXIT
  git -C "$REPO" archive "$PIN" evaluations/political_affinity/artifacts/public-candidates \
    evaluations/political_affinity/src/political_affinity/data/scoring.json \
    evaluations/political_affinity/experiments/p06-elicitation/results-v2.json | tar -x -C "$ROOT"
fi
CAND="$(ls -d "$ROOT"/eval*/political_affinity/artifacts/public-candidates/pa-2026-10-29-v1)"
(cd "$CAND" && sha256sum -c --quiet checksums.sha256)
python3 "$HERE/reproduce_v02.py" "$ROOT" "$HERE/claim_table_v02.csv"

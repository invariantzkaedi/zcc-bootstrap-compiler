#!/usr/bin/env bash
# CHRONOS v2 bootstrap provenance & fail-closed drift verifier.
# Preserves legacy BOOTSTRAP_BASELINES.tsv untouched; never auto-approves baselines.
set -euo pipefail
cd "$(dirname "$0")/.."

BUILD_LOG=$(mktemp)
trap 'rm -f "$BUILD_LOG"' EXIT

make selfhost >"$BUILD_LOG" 2>&1 || {
  echo "SELFHOST FAILED — cannot verify bootstrap provenance" >&2
  cat "$BUILD_LOG" >&2
  exit 2
}

REG="${BOOTSTRAP_V2_REGISTRY:-BOOTSTRAP_BASELINES_V2.json}"
OUT="${BOOTSTRAP_PROVENANCE_OUT:-evidence/anamphisbetetos/BOOTSTRAP_PROVENANCE.json}"

exec python3 -O -B scripts/bootstrap_provenance.py \
  --repo-root . \
  --cc "${CC:-gcc}" \
  --registry "$REG" \
  --output "$OUT" \
  --check

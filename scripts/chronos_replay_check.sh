#!/usr/bin/env bash
# ZKAEDI SPHRAGIS OMEGA IV — CHRONOS INFINITY (`G36`)
# Pre-configured multi-calendar-date replay & preregistered digest verifier.
# Usage:
#   ./scripts/chronos_replay_check.sh [COMMIT_SHA] [PREREGISTERED_STAGE3_SHA256]
set -euo pipefail

REPO="${REPO:-invariantzkaedi/zcc-bootstrap-compiler}"
COMMIT_SHA="${1:-$(git rev-parse HEAD)}"
EXPECTED_STAGE3_SHA256="${2:-fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad}"

echo "=== CHRONOS INFINITY Replay Check ==="
echo "Date (UTC):            $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "Repository:            ${REPO}"
echo "Target Commit:         ${COMMIT_SHA}"
echo "Preregistered SHA-256: ${EXPECTED_STAGE3_SHA256}"

if command -v docker >/dev/null 2>&1; then
  TMPD=$(mktemp -d)
  trap 'rm -rf "${TMPD}"' EXIT
  docker build --no-cache --target=athanasia-boundary-audit -f Dockerfile.reproducible -t zcc-chronos-check "${PWD}"
  CID=$(docker create zcc-chronos-check)
  trap 'docker rm -f "${CID}" >/dev/null 2>&1 || true; rm -rf "${TMPD}"' EXIT
  docker cp "${CID}:/out/zcc-stage3-linux-x86_64" "${TMPD}/zcc-stage3-linux-x86_64"
  ACTUAL_SHA=$(sha256sum "${TMPD}/zcc-stage3-linux-x86_64" | awk '{print $1}')
  echo "Observed Stage-3 SHA:  ${ACTUAL_SHA}"
  if [ "${ACTUAL_SHA}" != "${EXPECTED_STAGE3_SHA256}" ]; then
    echo "CHRONOS DIVERGENCE: ${ACTUAL_SHA} != ${EXPECTED_STAGE3_SHA256}" >&2
    exit 1
  fi
  echo "CHRONOS_LOCAL_REPLAY=PASS (${ACTUAL_SHA})"
else
  echo "Docker not present; dispatch hosted replay via:"
  echo "  gh workflow run sphragis-aion-absolute.yml --repo ${REPO} --ref main -f qualification_mode=measurement_only -f preregistered_expected_stage3_sha256=${EXPECTED_STAGE3_SHA256}"
fi

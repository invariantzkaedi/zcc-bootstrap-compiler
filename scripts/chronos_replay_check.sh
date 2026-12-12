#!/usr/bin/env bash
# ZKAEDI SPHRAGIS OMEGA IV/V — CHRONOS / AUTARKEIA (`G36` / `G47`)
# Pre-configured replay & preregistered digest verifier.
# Usage:
#   ./scripts/chronos_replay_check.sh [COMMIT_SHA] [PREREGISTERED_STAGE3_SHA256] [PREREGISTERED_ALL63_SHA256]
set -euo pipefail

REPO="${REPO:-invariantzkaedi/zcc-bootstrap-compiler}"
COMMIT_SHA="${1:-$(git rev-parse HEAD)}"
FROZEN_ATHANASIA_COMMIT="c1be19b537dc3f41909279f0affb06fedf1f6390"
FROZEN_ATHANASIA_STAGE3_SHA256="fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad"

if [ -n "${2:-}" ]; then
  EXPECTED_STAGE3_SHA256="$2"
elif [ "${COMMIT_SHA}" = "${FROZEN_ATHANASIA_COMMIT}" ]; then
  EXPECTED_STAGE3_SHA256="${FROZEN_ATHANASIA_STAGE3_SHA256}"
else
  EXPECTED_STAGE3_SHA256=""
fi
EXPECTED_ALL63_SHA256="${3:-}"

echo "=== CHRONOS / AUTARKEIA Replay Check ==="
echo "Date (UTC):                  $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "Repository:                  ${REPO}"
echo "Target Commit:               ${COMMIT_SHA}"
echo "Preregistered Stage-3 SHA:   ${EXPECTED_STAGE3_SHA256:-<REQUIRE_EXPLICIT_ON_SUCCESSOR>}"
echo "Preregistered All-63 SHA:    ${EXPECTED_ALL63_SHA256:-<OPTIONAL>}"
echo "Multi-Calendar-Date Status:  PENDING_FUTURE_CALENDAR_DATE"

if [ -z "${EXPECTED_STAGE3_SHA256}" ]; then
  echo "FATAL: Pass explicit PREREGISTERED_STAGE3_SHA256 for successor commits != ${FROZEN_ATHANASIA_COMMIT}." >&2
  exit 2
fi

if command -v docker >/dev/null 2>&1; then
  TMPD=$(mktemp -d)
  trap 'rm -rf "${TMPD}"' EXIT
  docker build --no-cache --target=athanasia-boundary-audit -f Dockerfile.reproducible -t zcc-chronos-check "${PWD}"
  CID=$(docker create zcc-chronos-check)
  trap 'docker rm -f "${CID}" >/dev/null 2>&1 || true; rm -rf "${TMPD}"' EXIT
  docker cp "${CID}:/out/zcc-stage3-linux-x86_64" "${TMPD}/zcc-stage3-linux-x86_64"
  ACTUAL_SHA=$(sha256sum "${TMPD}/zcc-stage3-linux-x86_64" | awk '{print $1}')
  echo "Observed Stage-3 SHA:        ${ACTUAL_SHA}"
  if [ "${ACTUAL_SHA}" != "${EXPECTED_STAGE3_SHA256}" ]; then
    echo "CHRONOS DIVERGENCE: ${ACTUAL_SHA} != ${EXPECTED_STAGE3_SHA256}" >&2
    exit 1
  fi
  if docker cp "${CID}:/out/zcc-stage3-autarkeia-all63-linux-x86_64" "${TMPD}/zcc-stage3-autarkeia-all63-linux-x86_64" 2>/dev/null; then
    ACTUAL_ALL63_SHA=$(sha256sum "${TMPD}/zcc-stage3-autarkeia-all63-linux-x86_64" | awk '{print $1}')
    echo "Observed All-63 SHA:         ${ACTUAL_ALL63_SHA}"
    if [ -n "${EXPECTED_ALL63_SHA256}" ] && [ "${ACTUAL_ALL63_SHA}" != "${EXPECTED_ALL63_SHA256}" ]; then
      echo "AUTARKEIA ALL-63 DIVERGENCE: ${ACTUAL_ALL63_SHA} != ${EXPECTED_ALL63_SHA256}" >&2
      exit 1
    fi
  fi
  echo "CHRONOS_LOCAL_REPLAY=PASS (${ACTUAL_SHA})"
else
  echo "Docker not present; dispatch hosted preregistered replay via:"
  echo "  gh workflow run sphragis-aion-absolute.yml --repo ${REPO} --ref main -f qualification_mode=measurement_only -f temporal_replay_mode=true -f preregistered_expected_stage3_sha256=${EXPECTED_STAGE3_SHA256}"
fi

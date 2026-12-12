#!/usr/bin/env bash
# ZKAEDI SPHRAGIS OMEGA IV/V/VI — CHRONOS / AUTOGENESIS (`G36` / `G47` / `G58`)
# Commit-bound isolated replay & dual-preregistered digest verifier (closes AUT-03 & AUT-04).
# Usage:
#   ./scripts/chronos_replay_check.sh <COMMIT_SHA> [PREREGISTERED_STAGE3_SHA256] [PREREGISTERED_ALL63_SHA256]
set -euo pipefail

REPO="${REPO:-invariantzkaedi/zcc-bootstrap-compiler}"
COMMIT_SHA="${1:-$(git rev-parse HEAD)}"
RESOLVED_SHA="$(git rev-parse --verify "${COMMIT_SHA}^{commit}" 2>/dev/null || true)"
if [ -z "${RESOLVED_SHA}" ]; then
  echo "FATAL (AUT-03): Target commit '${COMMIT_SHA}' does not resolve in local Git history." >&2
  exit 2
fi
COMMIT_SHA="${RESOLVED_SHA}"

FROZEN_ATHANASIA_COMMIT="c1be19b537dc3f41909279f0affb06fedf1f6390"
FROZEN_ATHANASIA_STAGE3_SHA256="fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad"
FROZEN_AUTARKEIA_COMMIT="525215c6604b43af83efb4f6056131f80f995473"
FROZEN_AUTARKEIA_STAGE3_SHA256="1be3df58eb8fa113600677b5e51919373ef2c87b02208124a9637f4805b434fb"
FROZEN_AUTARKEIA_ALL63_SHA256="f626d87b675c72e18368287e92a35f5abe1bd6b29011b4315c8b7e2ecc8557c5"

EXPECTED_STAGE3_SHA256="${2:-}"
EXPECTED_ALL63_SHA256="${3:-}"
REQUIRE_ALL63=1

if [ -z "${EXPECTED_STAGE3_SHA256}" ]; then
  if [ "${COMMIT_SHA}" = "${FROZEN_ATHANASIA_COMMIT}" ]; then
    EXPECTED_STAGE3_SHA256="${FROZEN_ATHANASIA_STAGE3_SHA256}"
    REQUIRE_ALL63=0
  elif [ "${COMMIT_SHA}" = "${FROZEN_AUTARKEIA_COMMIT}" ]; then
    EXPECTED_STAGE3_SHA256="${FROZEN_AUTARKEIA_STAGE3_SHA256}"
    if [ -z "${EXPECTED_ALL63_SHA256}" ]; then
      EXPECTED_ALL63_SHA256="${FROZEN_AUTARKEIA_ALL63_SHA256}"
    fi
  fi
fi

if [ -z "${EXPECTED_STAGE3_SHA256}" ] || { [ "${REQUIRE_ALL63}" -eq 1 ] && [ -z "${EXPECTED_ALL63_SHA256}" ]; }; then
  echo "FATAL: Pass explicit COMMIT_SHA, PREREGISTERED_STAGE3_SHA256, and PREREGISTERED_ALL63_SHA256 for successor commits." >&2
  exit 2
fi

ISO_TREE_SHA="$(git rev-parse "${COMMIT_SHA}^{tree}")"
echo "=== CHRONOS / AUTOGENESIS Commit-Bound Replay Check ==="
echo "Date (UTC):                  $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "Repository:                  ${REPO}"
echo "Verified Commit:             ${COMMIT_SHA}"
echo "Verified Tree SHA:           ${ISO_TREE_SHA}"
echo "Preregistered Stage-3 SHA:   ${EXPECTED_STAGE3_SHA256}"
echo "Preregistered All-63 SHA:    ${EXPECTED_ALL63_SHA256:-<NOT_APPLICABLE_FOR_ATHANASIA>}"
echo "Multi-Calendar-Date Status:  PENDING_FUTURE_CALENDAR_DATE"

if command -v docker >/dev/null 2>&1; then
  TMPD="$(mktemp -d)"
  CID=""
  cleanup() {
    if [ -n "${CID}" ]; then
      docker rm -f "${CID}" >/dev/null 2>&1 || true
    fi
    rm -rf "${TMPD}"
  }
  trap cleanup EXIT

  # AUT-03 fix: Export isolated source tree strictly from verified COMMIT_SHA via git archive
  ISO_SRC="${TMPD}/src"
  mkdir -p "${ISO_SRC}"
  git archive --format=tar "${COMMIT_SHA}" | tar -x -C "${ISO_SRC}"

  if [ "${REQUIRE_ALL63}" -eq 1 ]; then
    TARGET="autogenesis-gen4-audit"
    if ! grep -q "AS autogenesis-gen4-audit" "${ISO_SRC}/Dockerfile.reproducible"; then
      TARGET="athanasia-boundary-audit"
    fi
  else
    TARGET="athanasia-boundary-audit"
  fi

  docker build --no-cache --target="${TARGET}" -f "${ISO_SRC}/Dockerfile.reproducible" -t zcc-chronos-check "${ISO_SRC}"
  CID="$(docker create zcc-chronos-check)"
  docker cp "${CID}:/out/zcc-stage3-linux-x86_64" "${TMPD}/zcc-stage3-linux-x86_64"
  ACTUAL_SHA="$(sha256sum "${TMPD}/zcc-stage3-linux-x86_64" | awk '{print $1}')"
  echo "Observed Stage-3 SHA:        ${ACTUAL_SHA}"
  if [ "${ACTUAL_SHA}" != "${EXPECTED_STAGE3_SHA256}" ]; then
    echo "CHRONOS DIVERGENCE: Stage-3 ${ACTUAL_SHA} != ${EXPECTED_STAGE3_SHA256}" >&2
    exit 1
  fi

  # AUT-04 fix: Never ignore missing All-63 artifact when contract requires it
  if [ "${REQUIRE_ALL63}" -eq 1 ]; then
    if ! docker cp "${CID}:/out/zcc-stage3-autarkeia-all63-linux-x86_64" "${TMPD}/zcc-stage3-autarkeia-all63-linux-x86_64"; then
      echo "FATAL (AUT-04): Missing mandatory /out/zcc-stage3-autarkeia-all63-linux-x86_64!" >&2
      exit 1
    fi
    ACTUAL_ALL63_SHA="$(sha256sum "${TMPD}/zcc-stage3-autarkeia-all63-linux-x86_64" | awk '{print $1}')"
    echo "Observed All-63 SHA:         ${ACTUAL_ALL63_SHA}"
    if [ "${ACTUAL_ALL63_SHA}" != "${EXPECTED_ALL63_SHA256}" ]; then
      echo "CHRONOS DIVERGENCE: All-63 ${ACTUAL_ALL63_SHA} != ${EXPECTED_ALL63_SHA256}" >&2
      exit 1
    fi
  fi
  echo "CHRONOS_LOCAL_REPLAY=PASS (${ACTUAL_SHA} / ${ACTUAL_ALL63_SHA:-N/A})"
else
  echo "Docker not present; to inspect commit-bound provenance on ${COMMIT_SHA}, dispatch from exact verified commit or tag (never unpinned branch):" >&2
  echo "  gh api repos/${REPO}/actions/runs --paginate ... # or dispatch workflow on ref matching ${COMMIT_SHA}"
  if [ "${REQUIRE_ALL63}" -eq 1 ]; then
    echo "  gh workflow run sphragis-aion-absolute.yml --repo ${REPO} --ref main -f qualification_mode=measurement_only -f temporal_replay_mode=true -f preregistered_expected_stage3_sha256=${EXPECTED_STAGE3_SHA256} -f preregistered_expected_all63_sha256=${EXPECTED_ALL63_SHA256}"
  else
    echo "  gh workflow run sphragis-aion-absolute.yml --repo ${REPO} --ref main -f qualification_mode=measurement_only -f temporal_replay_mode=true -f preregistered_expected_stage3_sha256=${EXPECTED_STAGE3_SHA256}"
  fi
fi

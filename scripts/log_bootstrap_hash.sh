#!/usr/bin/env bash
# Fail-closed bootstrap verification & separated enrollment wrapper (SYNKRISIS OMEGA).
#
# Verification mode (default AND `--check` / `--readonly`):
#   Strictly read-only against BOOTSTRAP_BASELINES.tsv and contracts/bootstrap_active_baselines.json.
#   Verifies stage2 == stage3 byte identity, MD5 legacy parity, SHA-256, normalized SHA-256,
#   and environment qualification. Unknown environments fail closed (`UNQUALIFIED_ENVIRONMENT`).
#
# Enrollment mode (explicit `--enroll` only):
#   Separately records active environment digests into contracts/bootstrap_active_baselines.json
#   without silently rewriting an existing mismatched baseline unless `--allow-update` is passed.
set -euo pipefail
cd "$(dirname "$0")/.."

MODE="verify"
ALLOW_UPDATE=0
SKIP_BUILD=0
RECEIPT_OUT=""
COMMENT=""

while [ $# -gt 0 ]; do
  case "$1" in
    --check|--readonly)
      if [ "$MODE" = "enroll" ]; then
        echo "ERROR: cannot combine --enroll with --check/--readonly" >&2
        exit 2
      fi
      MODE="verify"
      shift
      ;;
    --enroll)
      MODE="enroll"
      shift
      ;;
    --allow-update)
      ALLOW_UPDATE=1
      shift
      ;;
    --skip-build)
      SKIP_BUILD=1
      shift
      ;;
    --receipt-out)
      RECEIPT_OUT="${2:?--receipt-out requires a path}"
      shift 2
      ;;
    *)
      if [ -z "$COMMENT" ]; then
        COMMENT="$1"
      else
        COMMENT="$COMMENT $1"
      fi
      shift
      ;;
  esac
done

LEDGER="${BOOTSTRAP_LEDGER:-BOOTSTRAP_BASELINES.tsv}"
REGISTRY="${BOOTSTRAP_ACTIVE_REGISTRY:-contracts/bootstrap_active_baselines.json}"

if [ ! -f "$LEDGER" ]; then
  echo "BOOTSTRAP CHECK FAILED — legacy ledger missing: $LEDGER" >&2
  exit 2
fi
if [ ! -f "$REGISTRY" ]; then
  echo "BOOTSTRAP CHECK FAILED — active baseline registry missing: $REGISTRY" >&2
  exit 2
fi

ELISIONS="0"
if [ "$SKIP_BUILD" -eq 0 ]; then
  BUILD_LOG=$(mktemp)
  make selfhost >"$BUILD_LOG" 2>&1 || { echo "SELFHOST FAILED — cannot verify/enroll" >&2; cat "$BUILD_LOG" >&2; rm -f "$BUILD_LOG"; exit 2; }
  ELISIONS=$(grep -oE '[0-9]+ elided' "$BUILD_LOG" | head -1 | grep -oE '[0-9]+' || echo "0")
  rm -f "$BUILD_LOG"
fi

if [ ! -s zcc2.s ] || [ ! -s zcc3.s ]; then
  echo "BOOTSTRAP CHECK FAILED — zcc2.s or zcc3.s missing/empty" >&2
  exit 6
fi

if ! cmp -s zcc2.s zcc3.s; then
  echo "STAGE2_STAGE3_DIVERGENCE — cmp zcc2.s zcc3.s failed" >&2
  exit 6
fi

COMMIT=$(git rev-parse --short=8 HEAD 2>/dev/null || echo "HEAD")
CC_ID=$(${CC:-gcc} --version | head -1)
UNAME=$(uname -srm)
DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)

PY_ARGS=(
  --stage2-s zcc2.s
  --stage3-s zcc3.s
  --registry "$REGISTRY"
  --legacy-tsv "$LEDGER"
  --uname "$UNAME"
  --cc-version "$CC_ID"
  --checkout-root "$PWD"
  --commit "$COMMIT"
  --elisions "$ELISIONS"
)

if [ -f zcc2 ] && [ -f zcc3 ]; then
  PY_ARGS+=(--stage2-bin zcc2 --stage3-bin zcc3)
fi

if [ "$MODE" = "verify" ]; then
  if [ -n "$RECEIPT_OUT" ]; then
    PY_ARGS+=(--receipt-out "$RECEIPT_OUT")
  fi
  exec python3 -O -B scripts/synkrisis_bootstrap.py verify "${PY_ARGS[@]}"
else
  PY_ARGS+=(--timestamp "$DATE" --comment "$COMMENT")
  if [ "$ALLOW_UPDATE" -eq 1 ]; then
    PY_ARGS+=(--allow-update)
  fi
  exec python3 -O -B scripts/synkrisis_bootstrap.py enroll "${PY_ARGS[@]}"
fi

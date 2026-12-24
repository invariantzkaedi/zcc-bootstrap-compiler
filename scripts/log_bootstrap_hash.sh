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
NORMALIZED_OUT="${SYNKRISIS_NORMALIZED_OUT:-}"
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
    --normalized-out)
      NORMALIZED_OUT="${2:?--normalized-out requires a path}"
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
COMMIT_FULL=$(git rev-parse HEAD 2>/dev/null || echo "")
TREE_SHA=$(git rev-parse 'HEAD^{tree}' 2>/dev/null || echo "")
PARENTS=$(git show -s --format='%P' HEAD 2>/dev/null || echo "")
CC_BIN="${CC:-gcc}"
CC_ID=$($CC_BIN --version | head -1)
UNAME=$(uname -srm)
DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)

CAPSULE_JSON=$(mktemp)
trap 'rm -f "$CAPSULE_JSON"' EXIT
python3 -O -B - "$CC_BIN" "$CAPSULE_JSON" <<'PYEOF'
import hashlib, json, os, shutil, subprocess, sys
cc_bin, out_p = sys.argv[1], sys.argv[2]
def cmd_out(args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=10)
        return (p.stdout or "").strip().splitlines()[0] if p.returncode == 0 and (p.stdout or "").strip() else ""
    except Exception:
        return ""
def bin_info(name):
    w = shutil.which(name)
    if not w:
        return {"path": "", "sha256": ""}
    rp = os.path.realpath(w)
    h = hashlib.sha256(open(rp, "rb").read()).hexdigest() if os.path.isfile(rp) else ""
    return {"path": rp, "sha256": h}
pr_head, pr_base = "", ""
ep = os.environ.get("GITHUB_EVENT_PATH", "")
if ep and os.path.isfile(ep):
    try:
        ev = json.loads(open(ep, encoding="utf-8").read())
        pr = ev.get("pull_request") or {}
        pr_head = (pr.get("head") or {}).get("sha") or ""
        pr_base = (pr.get("base") or {}).get("sha") or ""
    except Exception:
        pass
data = {
    "gcc_dumpfullversion": cmd_out([cc_bin, "-dumpfullversion"]),
    "gcc_dumpmachine": cmd_out([cc_bin, "-dumpmachine"]),
    "ld_version": cmd_out(["ld", "--version"]),
    "libc_version": cmd_out(["getconf", "GNU_LIBC_VERSION"]),
    "binaries": {"gcc": bin_info(cc_bin), "as": bin_info("as"), "ld": bin_info("ld")},
    "pr_head_sha": pr_head,
    "pr_base_sha": pr_base,
}
open(out_p, "w", encoding="utf-8").write(json.dumps(data))
PYEOF
PR_HEAD_SHA=$(python3 -O -B -c "import json,sys; print(json.loads(open(sys.argv[1]).read()).get('pr_head_sha',''))" "$CAPSULE_JSON" 2>/dev/null || echo "")
PR_BASE_SHA=$(python3 -O -B -c "import json,sys; print(json.loads(open(sys.argv[1]).read()).get('pr_base_sha',''))" "$CAPSULE_JSON" 2>/dev/null || echo "")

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
  PY_ARGS+=(
    --toolchain-capsule "$CAPSULE_JSON"
    --commit-full "$COMMIT_FULL"
    --tree-sha "$TREE_SHA"
    --parents "$PARENTS"
    --github-sha "${GITHUB_SHA:-}"
    --pr-head-sha "$PR_HEAD_SHA"
    --pr-base-sha "$PR_BASE_SHA"
    --event-name "${GITHUB_EVENT_NAME:-}"
    --run-id "${GITHUB_RUN_ID:-}"
    --run-attempt "${GITHUB_RUN_ATTEMPT:-}"
  )
  if [ -n "$RECEIPT_OUT" ]; then
    PY_ARGS+=(--receipt-out "$RECEIPT_OUT")
  fi
  if [ -n "$NORMALIZED_OUT" ]; then
    PY_ARGS+=(--normalized-out "$NORMALIZED_OUT")
  fi
  set +e
  python3 -O -B scripts/synkrisis_bootstrap.py verify "${PY_ARGS[@]}"
  rc=$?
  set -e
  exit "$rc"
else
  PY_ARGS+=(--timestamp "$DATE" --comment "$COMMENT")
  if [ "$ALLOW_UPDATE" -eq 1 ]; then
    PY_ARGS+=(--allow-update)
  fi
  set +e
  python3 -O -B scripts/synkrisis_bootstrap.py enroll "${PY_ARGS[@]}"
  rc=$?
  set -e
  exit "$rc"
fi

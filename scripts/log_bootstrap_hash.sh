#!/usr/bin/env bash
# TR-08: Toolchain- and source-bound bootstrap hash verifier & v2 ledger logger.
# Compares Stage 2/3 assembly (SHA-256 + MD5 legacy field) strictly against rows
# matching (source_sha256, cc_version, cflags, arch) instead of azure/wsl uname substrings.
set -euo pipefail
cd "$(dirname "$0")/.."

CHECK_ONLY=0
NO_BUILD=0
COMMENT=""
for arg in "$@"; do
  case "$arg" in
    --check|--readonly)
      CHECK_ONLY=1
      ;;
    --no-build)
      NO_BUILD=1
      ;;
    *)
      if [ -z "$COMMENT" ]; then
        COMMENT="$arg"
      else
        COMMENT="$COMMENT $arg"
      fi
      ;;
  esac
done

LEDGER_V2="${BOOTSTRAP_LEDGER_V2:-BOOTSTRAP_BASELINES_V2.tsv}"
if [ "$CHECK_ONLY" -eq 1 ] && [ ! -f "$LEDGER_V2" ]; then
  echo "BOOTSTRAP CHECK FAILED — v2 ledger missing: $LEDGER_V2"
  echo "CLASSIFICATION=NO_BASELINE_FOR_TOOLCHAIN"
  echo "BOOTSTRAP_HASH_EXIT=2"
  exit 2
fi

BUILD_LOG=$(mktemp)
trap 'rm -f "$BUILD_LOG"' EXIT

if [ "$NO_BUILD" -eq 0 ]; then
  make selfhost >"$BUILD_LOG" 2>&1 || { echo "SELFHOST FAILED — cannot baseline"; cat "$BUILD_LOG"; exit 2; }
  ELISIONS=$(grep -oE '[0-9]+ elided' "$BUILD_LOG" | tail -n 1 | grep -oE '[0-9]+' || echo "?")
else
  if [ ! -f zcc2.s ]; then
    echo "NO_BUILD FAILED — zcc2.s missing"
    exit 2
  fi
  ELISIONS="cached"
fi

SHA256_2S=$(sha256sum zcc2.s | cut -d' ' -f1 | tr -d ' \t\r\n')
MD5_2S=$(md5sum zcc2.s | cut -d' ' -f1 | tr -d ' \t\r\n')
if [ -f zcc3.s ]; then
  SHA256_3S=$(sha256sum zcc3.s | cut -d' ' -f1 | tr -d ' \t\r\n')
  if cmp -s zcc2.s zcc3.s; then
    FIXED_POINT="true"
  else
    FIXED_POINT="false"
  fi
else
  SHA256_3S="ABSENT"
  FIXED_POINT="unknown"
fi

COMMIT=$(git rev-parse --short=8 HEAD 2>/dev/null || echo "nogit")
CC_BIN="${CC:-gcc}"
CC_ID=$($CC_BIN --version | awk 'NR==1' | tr '\t\r\n' ' ')
CFLAGS_EFFECTIVE="${CFLAGS:-$(make -s --no-print-directory -p -n 2>/dev/null | awk -F' = ' '/^CFLAGS =/{if (!found) {print $2; found=1}}')}"
CFLAGS_CLEAN=$(printf "%s" "$CFLAGS_EFFECTIVE" | tr '\t\r\n' ' ' | sed 's/  */ /g; s/^ //; s/ $//')
ARCH=$(uname -m)
UNAME=$(uname -srm | tr '\t\r\n' ' ')
DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)

export OIK_LEDGER="$LEDGER_V2"
export OIK_SHA256_2S="$SHA256_2S"
export OIK_SHA256_3S="$SHA256_3S"
export OIK_FIXED_POINT="$FIXED_POINT"
export OIK_MD5_2S="$MD5_2S"
export OIK_COMMIT="$COMMIT"
export OIK_ELISIONS="$ELISIONS"
export OIK_CC_ID="$CC_ID"
export OIK_CFLAGS="$CFLAGS_CLEAN"
export OIK_ARCH="$ARCH"
export OIK_UNAME="$UNAME"
export OIK_COMMENT="$COMMENT"
export OIK_DATE="$DATE"
export OIK_CHECK_ONLY="$CHECK_ONLY"

python3 - <<'PY'
import glob
import hashlib
import os
import pathlib

repo = pathlib.Path(".").resolve()

# Deterministic source fingerprint across compiler parts, passes, and headers
src_patterns = [
    "*.h",
    "part*.c",
    "ir*.c",
    "compiler_passes*.c",
    "regalloc.c",
    "sym_type_ast_ir.c",
    "transient_state.c",
    "zcc_ast_serializer.c",
    "zcc_layout*.c",
    "zcc_static_assert.c",
    "zcc_telemetry.c",
    "zcc_lucky_alert_injector.c",
    "ir_telemetry_stub.c",
    "forgezero_receipt_stub.c",
    "include/*.h",
    "include/**/*.h",
    "src/**/*.c",
    "src/**/*.h",
]
seen = set()
files = []
for pat in src_patterns:
    for match in glob.glob(pat, recursive=True):
        p = pathlib.Path(match)
        if p.is_file():
            rel = p.as_posix()
            # Exclude generated bridge artifacts so source_sha256 reflects only tracked inputs
            if rel in ("zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc", "zcc.c"):
                continue
            if rel not in seen:
                seen.add(rel)
                files.append(rel)

h = hashlib.sha256()
for rel in sorted(files):
    fhash = hashlib.sha256((repo / rel).read_bytes()).hexdigest()
    h.update(f"{rel}:{fhash}\n".encode("utf-8"))
source_sha256 = h.hexdigest()

ledger_path = pathlib.Path(os.environ["OIK_LEDGER"])
sha2s = os.environ["OIK_SHA256_2S"].strip()
sha3s = os.environ["OIK_SHA256_3S"].strip()
fixed_point = os.environ["OIK_FIXED_POINT"].strip()
md5_2s = os.environ["OIK_MD5_2S"].strip()
commit = os.environ["OIK_COMMIT"].strip()
elisions = os.environ["OIK_ELISIONS"].strip()
cc_id = os.environ["OIK_CC_ID"].strip()
cflags = os.environ["OIK_CFLAGS"].strip()
arch = os.environ["OIK_ARCH"].strip()
uname = os.environ["OIK_UNAME"].strip()
comment = os.environ["OIK_COMMENT"].replace("\t", " ").strip()
date = os.environ["OIK_DATE"].strip()
check_only = int(os.environ["OIK_CHECK_ONLY"])

header = (
    "date\tcommit\tsha256_zcc2s\tsha256_zcc3s\tfixed_point_match\tmd5_zcc2s\t"
    "elisions\tsource_sha256\tcc_version\tcflags\tarch\tuname\tcomment\n"
)

rows = []
if ledger_path.exists():
    for raw in ledger_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip() or raw.startswith("date\t"):
            continue
        parts = raw.split("\t")
        if len(parts) >= 12:
            rows.append({
                "sha256_zcc2s": parts[2].strip(),
                "sha256_zcc3s": parts[3].strip(),
                "fixed_point_match": parts[4].strip(),
                "source_sha256": parts[7].strip(),
                "cc_version": parts[8].strip(),
                "cflags": parts[9].strip(),
                "arch": parts[10].strip(),
            })

print(f"BOOTSTRAP SHA256(zcc2.s): {sha2s}  md5={md5_2s}  fixed_point={fixed_point}  commit={commit}  elisions={elisions}  check_only={check_only}")
print(f"TOOLCHAIN_KEY: source_sha256={source_sha256[:16]}... | cc={cc_id} | cflags={cflags} | arch={arch}")

if fixed_point == "false":
    print(f"CLASSIFICATION=FIXED_POINT_MISMATCH (zcc2.s={sha2s} != zcc3.s={sha3s})")
    print("BOOTSTRAP_HASH_EXIT=1")
    raise SystemExit(1)

exact_rows = [
    r for r in rows
    if r["source_sha256"] == source_sha256
    and r["cc_version"] == cc_id
    and r["cflags"] == cflags
    and r["arch"] == arch
]
toolchain_only_rows = [
    r for r in rows
    if r["cc_version"] == cc_id
    and r["cflags"] == cflags
    and r["arch"] == arch
    and r["source_sha256"] != source_sha256
]

if check_only == 0:
    if exact_rows and any(r["sha256_zcc2s"] != sha2s for r in exact_rows):
        print("CLASSIFICATION=UNEXPLAINED_DRIFT (refusing to record divergent hash for identical toolchain+source key)")
        print("BOOTSTRAP_HASH_EXIT=1")
        raise SystemExit(1)
    if not ledger_path.exists():
        ledger_path.write_text(header, encoding="utf-8", newline="\n")
    with ledger_path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(
            f"{date}\t{commit}\t{sha2s}\t{sha3s}\t{fixed_point}\t{md5_2s}\t"
            f"{elisions}\t{source_sha256}\t{cc_id}\t{cflags}\t{arch}\t{uname}\t{comment}\n"
        )
    cls = "MATCH" if exact_rows else ("EXPECTED_SOURCE_EVOLUTION_RECORDED" if toolchain_only_rows else "BASELINE_LOCKED_V2")
    print(f"CLASSIFICATION={cls}")
    print("BOOTSTRAP_HASH_EXIT=0")
    raise SystemExit(0)

# check_only == 1
if exact_rows:
    expected = {r["sha256_zcc2s"] for r in exact_rows}
    if sha2s in expected:
        print("CLASSIFICATION=MATCH")
        print("BOOTSTRAP_HASH_EXIT=0")
        raise SystemExit(0)
    print(f"CLASSIFICATION=UNEXPLAINED_DRIFT (expected={sorted(expected)}, got={sha2s})")
    print("BOOTSTRAP_HASH_EXIT=1")
    raise SystemExit(1)

if toolchain_only_rows:
    print("CLASSIFICATION=EXPECTED_SOURCE_EVOLUTION (toolchain matches prior row, source_sha256 evolved; lock new v2 baseline after review)")
    print("BOOTSTRAP_HASH_EXIT=1")
    raise SystemExit(1)

print("CLASSIFICATION=NO_BASELINE_FOR_TOOLCHAIN")
print("BOOTSTRAP_HASH_EXIT=1")
raise SystemExit(1)
PY

#!/usr/bin/env bash
# Offline canonical cleanroom reproduction script for ZCC Delivery Target (ANAMPHISBETETOS OMEGA)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/zcc_delivery_repro_XXXXXX")"
OUT_DIR="${ZCC_REPRO_OUT_DIR:-$WORK_DIR/out}"
mkdir -p "$OUT_DIR"

cleanup() {
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT

cd "$REPO_ROOT"
# Build zcc from source cleanly using canonical flags if not built or clean build in WORK_DIR
mkdir -p "$WORK_DIR/src"
tar -cf - --exclude='.git' --exclude='build' . | tar -xf - -C "$WORK_DIR/src"
cd "$WORK_DIR/src"

make -j4 CC=gcc zcc >/dev/null
export LC_ALL=C LANG=C TZ=UTC
export ZCC_DEBUG_PREFIX_MAP="$WORK_DIR/src=."
export ZCC_HOST_COMPILER_POLICY=AUDIT

./zcc "$WORK_DIR/src/zcc.c" -S -o "$WORK_DIR/zcc2.s"
./zcc "$WORK_DIR/src/zcc.c" -o "$WORK_DIR/zcc2"
strip --strip-all "$WORK_DIR/zcc2"

"$WORK_DIR/zcc2" "$WORK_DIR/src/zcc.c" -S -o "$WORK_DIR/zcc3.s"
"$WORK_DIR/zcc2" "$WORK_DIR/src/zcc.c" -o "$WORK_DIR/zcc3"
strip --strip-all "$WORK_DIR/zcc3"

cmp "$WORK_DIR/zcc2.s" "$WORK_DIR/zcc3.s"
cmp "$WORK_DIR/zcc2" "$WORK_DIR/zcc3"

GOT_S="$(sha256sum "$WORK_DIR/zcc2.s" | cut -d' ' -f1)"
GOT_ELF="$(sha256sum "$WORK_DIR/zcc2" | cut -d' ' -f1)"

EXP_S="9f7cd044fe59dfa7ca5ff328bf56373f45700a961008f1a2e2ddfc1f51cfbdbc"
EXP_ELF="dd7da965593472e761572f6a4356c2951b2a0b0155581e135a79e7de4b8445fa"

if [ "$GOT_S" != "$EXP_S" ]; then
  echo "DELIVERY_BIN_MISMATCH_REJECT: zcc2.s got=$GOT_S expected=$EXP_S" >&2
  exit 1
fi
if [ "$GOT_ELF" != "$EXP_ELF" ]; then
  echo "DELIVERY_BIN_MISMATCH_REJECT: zcc2 ELF got=$GOT_ELF expected=$EXP_ELF" >&2
  exit 1
fi

cp "$WORK_DIR/zcc2.s" "$OUT_DIR/zcc2.s"
cp "$WORK_DIR/zcc2" "$OUT_DIR/zcc2.delivery"
echo "DELIVERY_REPRO_PASS zcc2.s=$GOT_S zcc2=$GOT_ELF"

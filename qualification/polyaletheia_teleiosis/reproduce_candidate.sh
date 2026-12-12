#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== ZKAEDI POLYALETHEIA OMEGA VI - CLEAN CANDIDATE ACCEPTANCE (R6 / TELEIOSIS) ==="
echo "[1/5] Verifying mandatory toolchain and dependencies..."
for cmd in gcc python3 sha256sum cmp readelf; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo "FAIL: Missing required executable: $cmd" >&2
        exit 1
    fi
done

if ! python3 -c "import jsonschema, importlib.metadata; importlib.metadata.version('jsonschema')" >/dev/null 2>&1; then
    echo "FAIL: Missing required Python package: jsonschema" >&2
    exit 1
fi

gcc --version | head -n 1
python3 --version
python3 -c "import importlib.metadata; print('jsonschema ' + importlib.metadata.version('jsonschema'))"

echo "[2/5] Verifying qualification directory SHA256SUMS..."
sha256sum -c SHA256SUMS

echo "[3/5] Running DIKASTES --verify-candidate (204 inputs, generated zcc.c, SHA-pinned workflow, zero secrets)..."
python3 -O -B DIKASTES_CANDIDATE_VERIFIER.py --verify-candidate

echo "[4/5] Running DIKASTES --selftest (8 positive/negative controls)..."
python3 -O -B DIKASTES_CANDIDATE_VERIFIER.py --selftest

echo "[5/5] Running DIKASTES --reexecute (90 C tests, 29 layout, 14 ZXR, 2-workspace 3-stage R6 ELF identity)..."
python3 -O -B DIKASTES_CANDIDATE_VERIFIER.py --reexecute

echo "=== CLEAN CANDIDATE REPRODUCTION COMPLETE ==="

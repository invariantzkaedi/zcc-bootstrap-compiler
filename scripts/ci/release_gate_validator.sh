#!/usr/bin/env bash
# release_gate_validator.sh — Fail-Closed ZCC Release Eligibility & Gate Validator
set -euo pipefail

echo "=== Running ZCC Release Eligibility Validator ==="

# ── 1. Clean Secret Scanning (Fail-Closed on non-test source) ──
echo "[1/5] Secret Scanning..."
if grep -rnE -- "-----BEGIN ([A-Z0-9 ]* )?PRIVATE KEY-----" src/ include/ release_artifacts/ evidence/ 2>/dev/null; then
  echo "FAIL: Private key material detected in source/release/evidence directories." >&2
  exit 2
fi
echo "Secret scan completed. Status: PASS (0 private keys found)"

# ── 2. SAST and Quality Checks ──
echo "[2/5] SAST / Quality Checks..."
make codegen-strict
PATH="$PWD:$PATH" make -C tests/verify test-negative
PATH="$PWD:$PATH" make -C tests/verify-positive test-positive
PATH="$PWD:$PATH" make -C tests/opt/instcombine test-normalized
PATH="$PWD:$PATH" make -C tests/opt/sccp test-normalized

# ── 3. Bundle Integrity & Authenticated Signature Verification ──
echo "[3/5] Release Bundle Integrity & Signature Check..."
for bin in zcc zcc-opt zcc-verify; do
  if [ ! -x "$bin" ]; then
    echo "FAIL: Missing mandatory release binary '$bin'." >&2
    exit 2
  fi
done
if [ ! -f release_artifacts/manifest.json ] || [ ! -f release_artifacts/manifest.sig.json ] || [ ! -f release_artifacts/provenance.intoto.json ]; then
  echo "FAIL: Signed SPHRAGIS v2 release artifacts missing (run make release-sign first)." >&2
  exit 2
fi
python3 verify_release_artifacts.py

# ── 4. CycloneDX Inventory ──
echo "[4/5] Generating Release SBOM..."
mkdir -p evidence
python3 - <<'PY'
import hashlib, json, uuid
from pathlib import Path

comps = []
for rel in ("zcc", "zcc-opt", "zcc-verify"):
    p = Path("release_artifacts") / rel
    if not p.is_file():
        p = Path(rel)
    if p.is_file():
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        comps.append({"name": rel, "type": "application", "hashes": [{"alg": "SHA-256", "content": h}]})

sbom = {
    "bomFormat": "CycloneDX",
    "specVersion": "1.5",
    "serialNumber": f"urn:uuid:{uuid.uuid4()}",
    "version": 1,
    "metadata": {"component": {"name": "Zkaedi C Compiler (ZCC)", "version": "stage-qualification"}},
    "components": comps,
}
Path("evidence/release_sbom.json").write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")
PY

# ── 5. Segregation of Duties & Human Approval Gate (Never Auto-Approve) ──
echo "[5/5] Segregation of Duties & External Approval Gate..."
BUILD_USER=$(git config user.name 2>/dev/null || echo "builder")
APPROVAL_FILE="${ZCC_APPROVAL_RECEIPT:-evidence/human_approval.json}"

RELEASE_STATUS="HOLD"
BLOCKERS='["independent human reviewer approval required", "production signing key ceremony pending"]'
if [ -f "$APPROVAL_FILE" ]; then
  APPROVER=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("approver",""))' "$APPROVAL_FILE")
  APPROVED_FLAG=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(str(d.get("approved",False)).lower())' "$APPROVAL_FILE")
  if [ -z "$APPROVER" ] || [ "$APPROVER" = "$BUILD_USER" ]; then
    echo "FAIL: Invalid or self-approving approver ('$APPROVER' vs '$BUILD_USER')." >&2
    exit 2
  fi
  if [ "$APPROVED_FLAG" = "true" ]; then
    RELEASE_STATUS="APPROVED"
    BLOCKERS='[]'
  fi
fi

cat > evidence/release_decision.json <<EOF
{
  "release_status": "$RELEASE_STATUS",
  "builder_role": "$BUILD_USER",
  "signature_present": true,
  "hard_release_blockers": $BLOCKERS
}
EOF
echo "RELEASE VERDICT: $RELEASE_STATUS"
echo "Decision log written to: evidence/release_decision.json"

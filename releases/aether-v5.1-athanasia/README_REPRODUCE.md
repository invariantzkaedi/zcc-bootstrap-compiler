# Reproducing & Independently Verifying ZKAEDI AETHER v5.1.0 ("ATHANASIA II")

## 1. Download Immutable Release & Out-of-Band Anchor
```powershell
gh release download v5.1.0-athanasia --repo invariantzkaedi/zcc-bootstrap-compiler
gh attestation verify ZKAEDI_AETHER_V5_1_ATHANASIA_II.zip --repo invariantzkaedi/zcc-bootstrap-compiler --format json
Get-FileHash ZKAEDI_AETHER_V5_1_ATHANASIA_II.zip -Algorithm SHA256
```

## 2. Consumer Offline Verification (Hybrid ES256 + ZCC-WASM ML-DSA-65 + 38 Adversarial Controls)
Requires Python 3.12+ and Node.js (zero third-party pip/npm packages for core verification):
```bash
python3 -O -B -W error::ResourceWarning tools/aether_v5_1_verify_release.py \
  --zip ZKAEDI_AETHER_V5_1_ATHANASIA_II.zip \
  --hybrid-sig ZKAEDI_AETHER_V5_1_ATHANASIA_II.zip.hybrid_sig.json \
  --trust-anchor EXTERNAL_ROOT_ANCHOR.json \
  --self-test
```

## 3. Clean-Room Network-Denied Compiler + WASM Reconstruction (Linux)
```bash
unshare -r -n python3 -O -B -W error::ResourceWarning tools/aether_v5_1_autogenesis_offline.py --verify-network-denied
python3 -O -B -W error::ResourceWarning tools/aether_v5_1_seal_and_zip.py \
  --rebuild-only-zip /tmp/rebuilt_v51.zip \
  --verify-against ZKAEDI_AETHER_V5_1_ATHANASIA_II.zip.sha256
```

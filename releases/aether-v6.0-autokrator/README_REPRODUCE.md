# Reproducing ZKAEDI AETHER v6.0.0 (AUTOKRATOR OMEGA)

## 1. Verify Canonical Archive & Zero-Shared-Code Signatures (Windows / Linux / macOS)
```bash
python3 -O -B releases/aether-v6.0-autokrator/AUTOKRATOR_INDEPENDENT_VERIFIER.py \
  --zip releases/ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.0-autokrator/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict
```

## 2. Reproduce Byte-Identical Canonical ZIP Across Python Runtimes (zlib & zlib-ng)
```bash
python3 -O -B tools/aether_v6_seal_and_zip.py \
  --rebuild-only-zip /tmp/rebuilt_v60.zip \
  --verify-against releases/ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip.sha256
```

## 3. Clean-Room Compiler & WASM Reconstruction (Linux Network-Isolated)
```bash
unshare -r -n python3 -O -B tools/aether_v6_autogenesis_iii.py --verify-network-denied
```

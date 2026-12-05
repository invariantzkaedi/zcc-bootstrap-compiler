# Reproducing ZKAEDI AETHER v6.1.0 (AXIOKRATOR OMEGA)

## 1. Zero-Shared-Code Independent Verification
```bash
python3 -O -B releases/aether-v6.1-axiokrator/AXIOKRATOR_INDEPENDENT_VERIFIER.py \
  --zip releases/ZKAEDI_AETHER_V6_1_AXIOKRATOR.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_1_AXIOKRATOR.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.1-axiokrator/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict
```

## 2. Bit-Identical Canonical ZIP_STORED Rebuild
```bash
python3 -O -B tools/aether_v6_1_seal_and_zip.py \
  --rebuild-only-zip /tmp/rebuilt_v61.zip \
  --verify-against releases/ZKAEDI_AETHER_V6_1_AXIOKRATOR.zip.sha256
```

## 3. Clean-Room Compiler & WASM Offline Reconstruction (Linux `unshare -r -n`)
```bash
unshare -r -n python3 -O -B tools/aether_v6_1_autogenesis_iv.py --verify-network-denied
```

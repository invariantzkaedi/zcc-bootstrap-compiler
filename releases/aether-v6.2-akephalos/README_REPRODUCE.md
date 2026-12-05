# Reproducing ZKAEDI AETHER v6.2.0 (AKEPHALOS OMEGA)

```bash
# 1. Authenticate & Verify External Canonical Release Bundle (0 pre-auth archive execution)
python3 -O -B releases/aether-v6.2-akephalos/AKEPHALOS_INDEPENDENT_VERIFIER.py \
  --zip releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.2-akephalos/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict

# 2. Reproduce Bit-Identical Unsigned Canonical ZIP_STORED Archive
python3 -O -B tools/aether_v6_2_seal_and_zip.py \
  --rebuild-only-zip /tmp/rebuilt_v62.zip \
  --verify-against releases/ZKAEDI_AETHER_V6_2_AKEPHALOS.zip.sha256

# 3. Clean-Room Offline Compiler & WASM Reconstruction
unshare -r -n python3 -O -B tools/aether_v6_2_autogenesis_v.py --verify-network-denied
```

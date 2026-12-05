# Reproducing ZKAEDI AETHER v6.3.0 (ANEXELEGKTOS OMEGA)

```bash
# 1. Verify Canonical Archive Offline (0 pre-auth archive execution)
python3 -O -B releases/aether-v6.3-anexelegktos/ANEXELEGKTOS_INDEPENDENT_VERIFIER.py \
  --zip releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip \
  --hybrid-sig releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.hybrid_sig.json \
  --trust-anchor releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json \
  --self-test --strict

# 2. Reproduce Bit-Identical Unsigned Canonical ZIP_STORED Archive
python3 -O -B tools/aether_v6_3_seal_and_zip.py \
  --rebuild-only-zip /tmp/rebuilt_v63.zip \
  --verify-against releases/ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip.sha256

# 3. Clean-Room Offline Compiler, Z3 SMT Proofs, and Containment Suite (Linux)
unshare -r -n python3 -O -B tools/aether_v6_3_anastasis_vi.py --verify-network-denied
unshare -r -n python3 -O -B tools/aether_v6_3_apodeixis_vii.py
unshare -r -n python3 -O -B tools/aether_v6_3_metron_exelenchos.py
```

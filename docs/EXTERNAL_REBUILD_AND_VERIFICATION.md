# External Consumer Verification & Cleanroom Rebuild Guide (`G36` / `G37` ATHANASIA)

> **Governance Notice:** Non-production / measurement-only deliverable.  
> `MODEL_B_SINGLE_MAINTAINER_NON_PRODUCTION` · `RELEASE_AUTHORITY: NONE` · `AUTHORITATIVE_COMPILER_EXPECTATION_HOLD` · `INDEPENDENT_HUMAN_REVIEW_HOLD`

This guide enables an independent consumer with **zero access to the author's workstation** to acquire the immutable source, verify the pre-built compiler against Sigstore + TUF, or rebuild the raw unstripped Stage-3 compiler bit-for-bit from source.

---

## 1. Required Tools (Standard Linux x86-64 Cleanroom)

- `git`, `curl`, `tar`, `sha256sum`, `readelf`
- **For path A (Verify pre-built binary):** either `gh` CLI (`>= 2.60`) OR `python3` (`>= 3.11`) with `sigstore` and `tuf` + `util-linux` (`unshare -rn` for offline verification)
- **For path B (Rebuild from source):** `docker` (Engine / BuildKit with standard OCI image pull + `snapshot.debian.org` HTTPS/HTTP access)

---

## 2. Primary Compiler Subject

- **Repository:** `https://github.com/invariantzkaedi/zcc-bootstrap-compiler`
- **AION Baseline Tag (Immutable Pre-Release):** `aion-absolute-nonprod-v0.1.0-rc0`
- **Attested Stage-3 Executable:** `zcc-stage3-linux-x86_64`
- **Expected Exact Byte Size:** `3503920` bytes
- **Expected Raw Unstripped SHA-256:** `fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad`
- **Pinned Base Image:** `python:3.14-slim-bookworm@sha256:8113e7fe6bf6713f1db2c837e440008dee31fa8455f28f7cc9b087044436edba`
- **Pinned Debian Snapshot:** `20261211T203604Z`

---

## 3. Path A — Download & Offline Verify Pre-Built Binary (Zero Build Required)

```bash
mkdir -p /tmp/zcc_verify && cd /tmp/zcc_verify

# 1. Fetch public immutable release assets + checksum manifest
BASE="https://github.com/invariantzkaedi/zcc-bootstrap-compiler/releases/download/aion-absolute-nonprod-v0.1.0-rc0"
curl -fsSL -O "${BASE}/minimal_consumer_verify_bundle.tar.gz"
curl -fsSL -O "${BASE}/RELEASE_SHA256SUMS.txt"

sha256sum --ignore-missing -c RELEASE_SHA256SUMS.txt
tar -xzf minimal_consumer_verify_bundle.tar.gz
cd minimal_consumer_verify_bundle
sha256sum -c BUNDLE_SHA256SUMS.txt

# 2. Acquire fresh TUF trusted root directly from Sigstore (never rely on bundled keys alone)
python3 - <<'PY'
from pathlib import Path
from tuf.ngclient import Updater

Path("tuf_meta/root_history").mkdir(parents=True, exist_ok=True)
Path("tuf_targets").mkdir(parents=True, exist_ok=True)
updater = Updater(
    metadata_dir="tuf_meta",
    target_dir="tuf_targets",
    metadata_base_url="https://tuf-repo-cdn.sigstore.dev",
    target_base_url="https://tuf-repo-cdn.sigstore.dev/targets",
)
updater.refresh()
info = updater.get_targetinfo("trusted_root.json")
Path("trusted_root.json").write_bytes(Path(updater.download_target(info)).read_bytes())
PY

# 3. Verify offline in a networkless Linux user/network namespace (`unshare -rn`)
unshare -rn python3 - <<'PY'
from pathlib import Path
from sigstore.models import Bundle, ClientTrustConfig
from sigstore.verify import Verifier, policy

artifact = Path("zcc-stage3-linux-x86_64").read_bytes()
bundle = Bundle.from_json(Path("sha256-fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad.jsonl").read_text().splitlines()[0])
trust_cfg = ClientTrustConfig.from_json(Path("trusted_root.json").read_text())
verifier = Verifier(trusted_root=trust_cfg.trusted_root)
pol = policy.AllOf([
    policy.Identity(
        identity="https://github.com/invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/sphragis-aion-absolute.yml@refs/heads/main",
        issuer="https://token.actions.githubusercontent.com",
    ),
    policy.GitHubWorkflowRepository("invariantzkaedi/zcc-bootstrap-compiler"),
])
verifier.verify_artifact(artifact, bundle, pol)
print("SIGSTORE_OFFLINE_VERIFY=PASS")
PY

# 4. Execute verified compiler on an independent test program
chmod +x zcc-stage3-linux-x86_64
cat > hello_fib.c <<'EOF'
#include <stdio.h>
int fib(int n) { return (n <= 1) ? n : fib(n - 1) + fib(n - 2); }
int main(void) { printf("XENIA_TOTALIS_OK=%d\n", fib(12)); return 0; }
EOF
./zcc-stage3-linux-x86_64 hello_fib.c -o hello_fib
./hello_fib
```

---

## 4. Path B — Bit-Identical Rebuild From Public Source (`G35` / `G36`)

```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git
cd zcc-bootstrap-compiler
git checkout <PINNED_COMMIT_SHA>

docker build --no-cache --target=athanasia-boundary-audit -f Dockerfile.reproducible -t zcc-athanasia-verify .
CID=$(docker create zcc-athanasia-verify)
mkdir -p extracted_out
docker cp "${CID}:/out/zcc-stage3-linux-x86_64" extracted_out/zcc-stage3-linux-x86_64
docker cp "${CID}:/out/ddc_in_container_receipt.json" extracted_out/ddc_in_container_receipt.json
docker cp "${CID}:/out/g35_ddc_boundary_receipt.json" extracted_out/g35_ddc_boundary_receipt.json
docker cp "${CID}:/out/container_dpkg_lock.txt" extracted_out/container_dpkg_lock.txt
docker rm -f "${CID}"

sha256sum extracted_out/zcc-stage3-linux-x86_64
# Must match: fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad
```

---

## 5. Declared Trusted Computing Base (TCB) Boundary (`AION-02`)

Per `g35_ddc_boundary_receipt.json`:
- **Self-hosted DDC core (`zcc.c` -> `stage_zcc.o`):** Demonstrated identical assembly and raw unstripped ELF64 output across separate GCC `4:12.2.0-3` and Clang `1:14.0-55.7~deb12u1` Stage-1 bootstrap paths (`s2_gcc == s3_gcc == s2_clang == s3_clang`).
- **62 Runtime Pass Objects (`PASS_SRCS`):** Compiled with GCC inside the delivered `zcc-stage3-linux-x86_64` executable; behavioral equivalence under Clang compilation and ZCC Stage-1 seed pass-assembly equivalence are explicitly audited in `g35_ddc_boundary_receipt.json`.
- **Remaining TCB Dependencies (`full_tcb_independence: HOLD`):** Debian Bookworm `snapshot.debian.org` (`20261211T203604Z`), OCI base image `python:3.14-slim-bookworm`, GNU `binutils` (`as`/`ld`), and `glibc` (`libc6-dev`).

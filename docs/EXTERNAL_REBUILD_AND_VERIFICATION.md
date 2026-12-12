# External Consumer Verification & Cleanroom Rebuild Guide (`G36` / `G47` ATHANASIA -> AUTARKEIA)

> **Governance Notice:** Non-production / measurement-only deliverable.  
> `MODEL_B_SINGLE_MAINTAINER_NON_PRODUCTION` · `RELEASE_AUTHORITY: NONE` · `AUTHORITATIVE_COMPILER_EXPECTATION_HOLD` · `INDEPENDENT_HUMAN_REVIEW_HOLD`

This guide enables an independent consumer with **zero access to the author's workstation** to acquire the immutable source, verify pre-built binaries against Sigstore + TUF, or rebuild the raw unstripped Stage-3 and whole-executable `63/63` AUTARKEIA compilers bit-for-bit from source.

---

## 1. Required Tools (Standard Linux x86-64 Cleanroom)

- `git`, `curl`, `tar`, `sha256sum`, `readelf`
- **For Path A (Verify pre-built binary):** either `gh` CLI (`>= 2.60`) OR `python3` (`>= 3.11`) with `sigstore` and `tuf` + `util-linux` (`unshare -rn` for offline verification)
- **For Path B (Rebuild from source):** `docker` (Engine / BuildKit with standard OCI image pull + `snapshot.debian.org` HTTPS/HTTP access)

---

## 2. Historical AION/ATHANASIA Contract vs AUTARKEIA Successor Contract (`ATH-05`)

- **Repository:** `https://github.com/invariantzkaedi/zcc-bootstrap-compiler`
- **Pinned Base Image:** `python:3.14-slim-bookworm@sha256:8113e7fe6bf6713f1db2c837e440008dee31fa8455f28f7cc9b087044436edba`
- **Pinned Debian Snapshot:** `20261211T203604Z`

| Generation | Commit / Tag | Scope | Preregistered Stage-3 SHA-256 (`zcc-stage3-linux-x86_64`) | Status |
| :--- | :--- | :--- | :--- | :--- |
| **AION / ATHANASIA Baseline (Frozen Immutable)** | Pre-Release `aion-absolute-nonprod-v0.1.0-rc0` / commit `c1be19b537dc3f41909279f0affb06fedf1f6390` | `zcc.c` self-hosted + `60/62` pass-DDC (`compiler_passes_ir.c` & `src/codegen.c` excluded) | `fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad` (`3503920` B) | **IMMUTABLE HISTORICAL** |
| **AUTARKEIA Successor (`G43`–`G50`)** | Current `HEAD` (successor commit > `c1be19b5`) | `zcc.c` + **all `62/62` pass TUs** (`63/63` self-compiled executable `zcc-stage3-autarkeia-all63-linux-x86_64`) | New digest produced from current `HEAD` container build & attested in hosted workflow runs | **ACTIVE SUCCESSOR** (`multi_calendar_date_replay: PENDING_FUTURE_CALENDAR_DATE`) |

> Do **not** compare AUTARKEIA successor binaries against the frozen AION/ATHANASIA hash `fb8cd5eaa0...` — source changes in `part*.c` and whole-executable linking produce distinct successor digests, verified independently by preregistering the Run-1 observed digest in Run-2 (`temporal_replay_mode=true`).

---

## 3. Path A — Download & Offline Verify Frozen Pre-Release Baseline (`aion-absolute-nonprod-v0.1.0-rc0`)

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
```

For AUTARKEIA hosted workflow bundles (`aion-absolute-attested-bundle`), download both `zcc-stage3-linux-x86_64` and `zcc-stage3-autarkeia-all63-linux-x86_64` alongside their `.sigstore.json` bundles and verify with `--source-digest <AUTARKEIA_COMMIT_SHA>`.

---

## 4. Path B — Bit-Identical Rebuild From Public Source (`G35` / `G44` / `G45`)

```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git
cd zcc-bootstrap-compiler
git checkout <PINNED_COMMIT_SHA>

docker build --no-cache --target=athanasia-boundary-audit -f Dockerfile.reproducible -t zcc-autarkeia-verify .
CID=$(docker create zcc-autarkeia-verify)
mkdir -p extracted_out
docker cp "${CID}:/out/zcc-stage3-linux-x86_64" extracted_out/zcc-stage3-linux-x86_64
docker cp "${CID}:/out/zcc-stage3-autarkeia-all63-linux-x86_64" extracted_out/zcc-stage3-autarkeia-all63-linux-x86_64
docker cp "${CID}:/out/ddc_in_container_receipt.json" extracted_out/ddc_in_container_receipt.json
docker cp "${CID}:/out/g35_ddc_boundary_receipt.json" extracted_out/g35_ddc_boundary_receipt.json
docker cp "${CID}:/out/container_dpkg_lock.txt" extracted_out/container_dpkg_lock.txt
docker rm -f "${CID}"

sha256sum extracted_out/zcc-stage3-linux-x86_64 extracted_out/zcc-stage3-autarkeia-all63-linux-x86_64
```

To run the preregistered replay helper locally or dispatch hosted replay:
```bash
./scripts/chronos_replay_check.sh <COMMIT_SHA> <EXPECTED_STAGE3_SHA256> [EXPECTED_ALL63_SHA256]
```
Note: `multi_calendar_date_replay` remains `PENDING_FUTURE_CALENDAR_DATE` until re-executed on a distinct UTC calendar date.

---

## 5. Declared Trusted Computing Base (TCB) Boundary (`AION-02` / `AUTARKEIA`)

Per `g35_ddc_boundary_receipt.json`:
- **Self-hosted DDC core (`zcc.c` -> `stage_zcc.o`):** Identical `.s` and raw unstripped ELF64 output under GCC `4:12.2.0-3` vs Clang `1:14.0-55.7~deb12u1` Stage-1 bootstrap paths (`s2_gcc == s3_gcc == s2_clang == s3_clang`).
- **All `62/62` Runtime Pass TUs (`PASS_SRCS`, verified against `scripts/sphragis_pass_inventory.json`):** `100%` self-compiled by both GCC-seeded and Clang-seeded ZCC with bit-identical `.s` and `.o` outputs (`0` exclusions), and linked into `zcc-stage3-autarkeia-all63-linux-x86_64` (`63/63` ZCC-compiled TUs, verified through Gen-3 self-compilation fixpoint).
- **Remaining TCB Dependencies (`full_tcb_independence: HOLD`):** Debian Bookworm `snapshot.debian.org` (`20261211T203604Z`), OCI base image `python:3.14-slim-bookworm`, GNU `binutils` (`as`/`ld`), and `glibc` (`libc6-dev`).

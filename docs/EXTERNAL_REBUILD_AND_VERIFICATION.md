# External Consumer Verification & Cleanroom Rebuild Guide (`G36` / `G47` / `G62` AUTOGENESIS INFINITY)

> **Governance Notice:** Non-production / measurement-only deliverable.  
> `MODEL_B_SINGLE_MAINTAINER_NON_PRODUCTION` · `RELEASE_AUTHORITY: NONE` · `AUTHORITATIVE_COMPILER_EXPECTATION_HOLD` · `INDEPENDENT_HUMAN_REVIEW_HOLD`

This guide enables an independent consumer with **zero access to the author's workstation** to acquire an exact immutable commit, verify pre-built binaries against Sigstore + TUF, or rebuild BOTH the standard Stage-3 compiler and the `4`-generation `63/63` freshly reconstructed compiler bit-for-bit from source.

---

## 1. Required Tools (Standard Linux x86-64 Cleanroom)

- `git`, `curl`, `tar`, `sha256sum`, `readelf`
- **For Path A (Verify pre-built binary):** either `gh` CLI (`>= 2.60`) OR `python3` (`>= 3.11`) with `sigstore` and `tuf` + `util-linux` (`unshare -rn` for offline verification)
- **For Path B (Rebuild from source):** `docker` (Engine / BuildKit with standard OCI image pull + `snapshot.debian.org` HTTPS/HTTP access)

---

## 2. Historical Contracts vs AUTOGENESIS Successor Contract (`G57` / `G58`)

- **Repository:** `https://github.com/invariantzkaedi/zcc-bootstrap-compiler`
- **Pinned Base Image:** `python:3.14-slim-bookworm@sha256:8113e7fe6bf6713f1db2c837e440008dee31fa8455f28f7cc9b087044436edba`
- **Pinned Debian Snapshot:** `20261211T203604Z`

| Generation | Commit / Tag | Scope | Preregistered Stage-3 & All-63 Digests | Status |
| :--- | :--- | :--- | :--- | :--- |
| **AION / ATHANASIA (Frozen Immutable)** | Pre-Release `aion-absolute-nonprod-v0.1.0-rc0` (`c1be19b537dc3f41909279f0affb06fedf1f6390`) | `zcc.c` self-hosted + `60/62` pass-DDC | Stage-3: `fb8cd5eaa080ff24a71af4a4463a3bf285d2892bdd0bba3eca26ac8b151fafad` (`3,503,920` B) | **IMMUTABLE HISTORICAL** |
| **AUTARKEIA Historical (`G41`–`G50`)** | Commit `525215c6604b43af83efb4f6056131f80f995473` | `62/62` pass-DDC + `63/63` scoped All-63 fixpoint (reused pass `.o`s in Gen-3) | Stage-3: `1be3df58eb8fa113600677b5e51919373ef2c87b02208124a9637f4805b434fb` (`3,512,568` B)<br>All-63: `f626d87b675c72e18368287e92a35f5abe1bd6b29011b4315c8b7e2ecc8557c5` (`4,892,968` B) | **HISTORICAL BASELINE** |
| **AUTOGENESIS INFINITY (`G51`–`G64`)** | Current `HEAD` (> `525215c6`) | **Fresh `Gen1`–`Gen4` reconstruction of all `63/63` TUs across GCC & Clang seeds (`0` reused `.o`s)** + dual preregistered replay | Both Stage-3 and Gen-4 All-63 digests preregistered & enforced together | **ACTIVE SUCCESSOR** |

> Never mix historical expected digests with a successor commit, and always bind local replay to an isolated `git archive` tree of the requested commit (`scripts/chronos_replay_check.sh`).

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

# 3. Verify offline in a networkless Linux namespace (`unshare -rn`)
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

For AUTOGENESIS hosted workflow bundles (`aion-absolute-attested-bundle`), download `zcc-stage3-linux-x86_64`, `zcc-stage3-autarkeia-all63-linux-x86_64`, and `g52_g54_autogenesis_generational_receipt.json` alongside their `.jsonl` bundles and verify with `--source-digest <AUTOGENESIS_COMMIT_SHA>`.

---

## 4. Path B — Commit-Bound Cleanroom Rebuild & Dual Replay (`G52`–`G54`, `G58`)

```bash
git clone https://github.com/invariantzkaedi/zcc-bootstrap-compiler.git
cd zcc-bootstrap-compiler

# Isolated commit-bound rebuild & strict dual-binary verification (AUT-03 & AUT-04)
./scripts/chronos_replay_check.sh <COMMIT_SHA> <EXPECTED_STAGE3_SHA256> <EXPECTED_ALL63_SHA256>
```

Or run `docker build` manually on an exported clean tree (`git archive`):
```bash
TMPD=$(mktemp -d)
git archive --format=tar <COMMIT_SHA> | tar -x -C "${TMPD}"
docker build --no-cache --target=autogenesis-gen4-audit -f "${TMPD}/Dockerfile.reproducible" -t zcc-autogenesis-verify "${TMPD}"
```

---

## 5. Declared Trusted Computing Base (TCB) Boundary (`G54`)

Per `g35_ddc_boundary_receipt.json` and `g52_g54_autogenesis_generational_receipt.json`:
- **Fresh Complete Generational Reconstruction (`63/63` TUs x `4` generations x `2` seeds):** Both GCC `4:12.2.0-3` and Clang `1:14.0-55.7~deb12u1` Stage-1 seeds enter 4 full generational cycles compiling all `63/63` C TUs (`zcc.c` + `62` passes) with **`0` reused object files**, converging to byte-identical `.s`, `.o`, and raw unstripped ELF64 executables (`zcc-stage3-autarkeia-all63-linux-x86_64`).
- **Remaining TCB Dependencies (`full_tcb_independence: HOLD`):** Debian Bookworm `snapshot.debian.org` (`20261211T203604Z`), OCI base image `python:3.14-slim-bookworm`, GNU `binutils` (`as`/`ld`), `glibc` (`libc6-dev` + CRT startup objects `crt1.o`/`crti.o`/`crtbegin.o`/`crtend.o`/`crtn.o`), and Stage-1 GCC/Clang seeds.

#!/usr/bin/env python3
"""
DIKASTES CANDIDATE INDEPENDENT VERIFIER — ZKAEDI POLYALETHEIA OMEGA VI (TELEIOSIS R6)
Zero ast.Assert invariant: safe under `python -O -B`.
Four clean-separation verification modes + adversarial selftest:
  --verify-history           : Verify all 6 sealed local historical campaigns (100 entries / 106 files).
  --verify-candidate         : Clean-checkout-safe verification of CANDIDATE_MANIFEST (204 inputs),
                               generated zcc.c, SHA-pinned CI workflow, LF script, and secrets/PII hygiene
                               (zero dependency on audits/ or .git on a clean checkout).
  --reexecute                : Enforce 204 inputs, freshly compile & run 90/90 C tests, 29/29 layout,
                               14/14 ZXR + source tamper, probes, AND 2-workspace 3-stage R6 bootstrap
                               proving 4-way whole-binary ELF identity with preserved .debug_str & Build ID.
  --verify-external <json>   : Validate an externally produced GitHub Actions witness receipt (fail-closed).
  --selftest                 : Run 8 positive & negative controls across candidate, external, and history modes.
"""

import ast
import base64
import hashlib
import importlib.metadata
import json
import pathlib
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

BASELINE_COMMIT = "3a98693d306f6e83eb480f58ce8f6894ac470c67"
POLY_FILES = {
    "src/zcc_oracle_substrate.h",
    "src/zcc_oracle_substrate.c",
    "src/win64_runtime_bridge.c",
    "src/wasm_zcc_stubs.c",
}
EXPECTED_CANDIDATE_FILES = sorted([
    "CANDIDATE_FROM_BASELINE.patch",
    "CANDIDATE_MANIFEST.json",
    "CLEAN_CHECKOUT_ACCEPTANCE_RECEIPT.json",
    "DIKASTES_CANDIDATE_VERIFIER.py",
    "ELF_REPRODUCIBILITY_RECEIPT.json",
    "PROPOSED_BRANCH_INVENTORY.json",
    "SECRET_HYGIENE_SCAN_RECEIPT.json",
    "ZXR_V2_JSON_SCHEMA.json",
    "polyaletheia-teleiosis-witness.yml",
    "probe_empty.c",
    "probe_representative.c",
    "reproduce_candidate.sh",
    "test_aparabatos_substrate.c",
    "test_exomartyria_substrate.c",
    "test_teleiosis_substrate.c",
])
PINNED_HISTORICAL_MANIFESTS = {
    "audits/polyaletheia_omega_genesis_20261211": ("b044414516ed3f3a7a672e6423f143e08f18e4890c8e4e89c3e52ae8a5897cff", 7),
    "audits/polyaletheia_omega_ii_antimartyria_20261211": ("ba9cabcae0749b142425abc6034e8076569c6586fb89861fba7adf2cbe3ab873", 15),
    "audits/polyaletheia_omega_iii_akeraiotes_20261211": ("2e04f6ff2407cd0193377d7e70eb216847d17ff0f417dcab260dbdf51e8598c8", 14),
    "audits/polyaletheia_omega_iv_aparabatos_20261211": ("5318223e9d9fd627d3be2d1189d4ad851ec48b9832216fe8a562111fe81d317a", 19),
    "audits/polyaletheia_omega_v_exomartyria_20261211": ("70b13ec7c355d463d28e9d9cd157883102f15fe322785f4dbd8b8f9b7624ec21", 21),
    "audits/polyaletheia_omega_vi_teleiosis_20261211": ("8cec7dc673b104d957106d18a327a31b5be9f21023e0f030bf8ff30801249405", 24),
}
STAGE_TIMEOUTS_SEC = {
    "preflight": 15,
    "unit_compile": 60,
    "unit_run": 60,
    "layout": 60,
    "zxr": 60,
    "compile_c": 120,
    "bootstrap_step": 120,
    "wsl_bridge": 360,
}
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")


def _secret_rules():
    return [
        ("PRIVATE_KEY_PEM", re.compile("BEGIN [A-Z ]*" + "PRIVATE " + "KEY")),
        ("GITHUB_PAT_CLASSIC", re.compile("ghp_" + "[A-Za-z0-9]{20,}")),
        ("GITHUB_PAT_FINE", re.compile("github_pat_" + "[A-Za-z0-9_]{20,}")),
        ("AWS_ACCESS_KEY", re.compile("AKIA" + "[0-9A-Z]{16}")),
        ("SLACK_TOKEN", re.compile("xox[baprs]-" + "[0-9A-Za-z-]{10,}")),
        ("PERSONAL_WIN_USER_PATH", re.compile("[Cc]:[/\\\\]{1,2}[Uu]sers[/\\\\]{1,2}")),
        ("LOCAL_DRIVE_PREFIX", re.compile("[Hh]:[/\\\\]{1,2}__DOWNLOADS")),
    ]


class GitObjectReader:
    """Minimal read-only loose & packfile Git object reader used ONLY on local dirty worktrees."""

    def __init__(self, git_dir: pathlib.Path):
        self.obj_dir = git_dir / "objects"
        self.packs = []
        self.cache = {}
        pack_dir = self.obj_dir / "pack"
        if pack_dir.exists():
            for idx_path in sorted(pack_dir.glob("*.idx")):
                if idx_path.name.startswith(".tmp-"):
                    continue
                pack_path = idx_path.with_suffix(".pack")
                if pack_path.exists():
                    self.packs.append((pack_path, self._parse_idx_v2(idx_path)))

    def _parse_idx_v2(self, idx_path: pathlib.Path):
        data = idx_path.read_bytes()
        fanout = struct.unpack(">256I", data[8:1032])
        n = fanout[255]
        names_off = 1032
        crc_off = names_off + n * 20
        off32_off = crc_off + n * 4
        off64_off = off32_off + n * 4
        return {
            "fanout": fanout,
            "names": data[names_off:crc_off],
            "off32": data[off32_off:off64_off],
            "data": data,
            "off64_off": off64_off,
        }

    def _find_in_pack(self, hex_sha: str):
        raw_sha = bytes.fromhex(hex_sha)
        b0 = raw_sha[0]
        for pack_path, meta in self.packs:
            lo = 0 if b0 == 0 else meta["fanout"][b0 - 1]
            hi = meta["fanout"][b0]
            names = meta["names"]
            while lo < hi:
                mid = (lo + hi) // 2
                msha = names[mid * 20:(mid + 1) * 20]
                if msha < raw_sha:
                    lo = mid + 1
                elif msha > raw_sha:
                    hi = mid
                else:
                    raw_off = struct.unpack(">I", meta["off32"][mid * 4:(mid + 1) * 4])[0]
                    if raw_off & 0x80000000:
                        idx64 = raw_off & 0x7FFFFFFF
                        p64 = meta["off64_off"] + idx64 * 8
                        raw_off = struct.unpack(">Q", meta["data"][p64:p64 + 8])[0]
                    return pack_path, raw_off
        return None

    @staticmethod
    def _apply_delta(base_bytes: bytes, delta: bytes) -> bytes:
        def read_sz(buf, pos):
            shift, sz = 0, 0
            while True:
                b = buf[pos]
                pos += 1
                sz |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            return sz, pos

        src_sz, pos = read_sz(delta, 0)
        dst_sz, pos = read_sz(delta, pos)
        if src_sz != len(base_bytes):
            raise ValueError("Delta base size mismatch")
        out = bytearray()
        while pos < len(delta):
            cmd = delta[pos]
            pos += 1
            if cmd & 0x80:
                off, sz = 0, 0
                for bit, sh in ((0x01, 0), (0x02, 8), (0x04, 16), (0x08, 24)):
                    if cmd & bit:
                        off |= delta[pos] << sh
                        pos += 1
                for bit, sh in ((0x10, 0), (0x20, 8), (0x40, 16)):
                    if cmd & bit:
                        sz |= delta[pos] << sh
                        pos += 1
                if sz == 0:
                    sz = 0x10000
                out.extend(base_bytes[off:off + sz])
            elif cmd > 0:
                out.extend(delta[pos:pos + cmd])
                pos += cmd
            else:
                raise ValueError("Invalid delta instruction 0")
        return bytes(out)

    def _read_pack_at(self, pack_path: pathlib.Path, offset: int):
        with pack_path.open("rb") as f:
            f.seek(offset)
            c = f.read(1)[0]
            otype = (c >> 4) & 7
            while c & 0x80:
                c = f.read(1)[0]
            if otype in (1, 2, 3, 4):
                tname = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}[otype]
                dobj = zlib.decompressobj()
                chunks = []
                while not dobj.eof:
                    blk = f.read(32768)
                    if not blk:
                        break
                    chunks.append(dobj.decompress(blk))
                return tname, b"".join(chunks)
            elif otype == 6:
                c = f.read(1)[0]
                back = c & 0x7F
                while c & 0x80:
                    c = f.read(1)[0]
                    back = ((back + 1) << 7) | (c & 0x7F)
                dobj = zlib.decompressobj()
                chunks = []
                while not dobj.eof:
                    blk = f.read(32768)
                    if not blk:
                        break
                    chunks.append(dobj.decompress(blk))
                btype, bdata = self._read_pack_at(pack_path, offset - back)
                return btype, self._apply_delta(bdata, b"".join(chunks))
            elif otype == 7:
                ref_sha = f.read(20).hex()
                dobj = zlib.decompressobj()
                chunks = []
                while not dobj.eof:
                    blk = f.read(32768)
                    if not blk:
                        break
                    chunks.append(dobj.decompress(blk))
                btype, bdata = self.read_object(ref_sha)
                return btype, self._apply_delta(bdata, b"".join(chunks))
            raise ValueError(f"Unknown pack type {otype}")

    def read_object(self, hex_sha: str):
        if hex_sha in self.cache:
            return self.cache[hex_sha]
        loose = self.obj_dir / hex_sha[:2] / hex_sha[2:]
        if loose.exists():
            raw = zlib.decompress(loose.read_bytes())
            hdr, body = raw.split(b"\x00", 1)
            res = (hdr.decode("ascii").split(" ", 1)[0], body)
            self.cache[hex_sha] = res
            return res
        loc = self._find_in_pack(hex_sha)
        if not loc:
            raise KeyError(f"Missing git object {hex_sha}")
        res = self._read_pack_at(*loc)
        self.cache[hex_sha] = res
        return res

    def walk_tree(self, tree_sha: str, prefix: str = "") -> dict:
        otype, body = self.read_object(tree_sha)
        out = {}
        pos = 0
        while pos < len(body):
            sp = body.index(b" ", pos)
            mode = body[pos:sp].decode("ascii")
            nul = body.index(b"\x00", sp + 1)
            name = body[sp + 1:nul].decode("utf-8", errors="replace")
            escha = body[nul + 1:nul + 21].hex()
            pos = nul + 21
            rel = f"{prefix}/{name}" if prefix else name
            if mode in ("40000", "040000"):
                out.update(self.walk_tree(escha, rel))
            else:
                out[rel] = escha
        return out


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def check_zero_ast_assert(py_path: pathlib.Path) -> int:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    return sum(1 for node in ast.walk(tree) if isinstance(node, ast.Assert))


def is_safe_basename(fname: str) -> bool:
    if not fname or "/" in fname or "\\" in fname or ".." in fname:
        return False
    return fname == pathlib.PurePosixPath(fname).name


def check_strict_manifest(directory: pathlib.Path, expected_files: list):
    errors = []
    sums_path = directory / "SHA256SUMS"
    if not sums_path.is_file():
        return [f"Missing SHA256SUMS in {directory}"], 0
    lines = [l.strip() for l in sums_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    seen_names = []
    verified = 0
    for idx, line in enumerate(lines, 1):
        if "  " not in line:
            errors.append(f"{directory.name}: line {idx} malformed")
            continue
        digest, fname = line.split("  ", 1)
        if not HEX64_RE.match(digest):
            errors.append(f"{directory.name}: invalid 64-hex digest on line {idx}")
            continue
        if not is_safe_basename(fname):
            errors.append(f"{directory.name}: unsafe path rejected: {fname}")
            continue
        if fname in seen_names:
            errors.append(f"{directory.name}: duplicate entry rejected: {fname}")
            continue
        seen_names.append(fname)
        target = directory / fname
        if not target.is_file():
            errors.append(f"{directory.name}: missing file {fname}")
            continue
        if sha256_file(target) != digest:
            errors.append(f"{directory.name}: digest mismatch on {fname}")
        else:
            verified += 1
    disk_files = sorted(p.name for p in directory.iterdir() if p.is_file())
    if sorted(seen_names) != sorted(expected_files):
        errors.append(f"{directory.name}: manifest filename set mismatch")
    if disk_files != sorted(expected_files + ["SHA256SUMS"]):
        errors.append(f"{directory.name}: disk file set mismatch ({len(disk_files)} files)")
    return errors, verified


def scan_candidate_hygiene(qual_dir: pathlib.Path, repo_root: pathlib.Path) -> list:
    findings = []
    rules = _secret_rules()
    targets = sorted(p for p in qual_dir.iterdir() if p.is_file())
    for rel in sorted(POLY_FILES):
        fp = repo_root / rel
        if fp.is_file():
            targets.append(fp)
    wf = repo_root / ".github" / "workflows" / "polyaletheia-teleiosis-witness.yml"
    if wf.is_file():
        targets.append(wf)
    for fp in targets:
        raw = fp.read_bytes()
        if b"\x00" in raw:
            findings.append(f"Binary null byte in candidate file: {fp.name}")
            continue
        txt = raw.decode("utf-8", errors="replace")
        for rname, pat in rules:
            if pat.search(txt):
                findings.append(f"Hygiene hit {rname} in {fp.name}")
    return findings


def verify_workflow_sha_pins(yml_path: pathlib.Path) -> list:
    errors = []
    if not yml_path.is_file():
        return [f"Missing workflow file {yml_path.name}"]
    txt = yml_path.read_text(encoding="utf-8")
    uses = re.findall(r"uses:\s*([^\s#]+)", txt)
    if not uses:
        errors.append(f"No action uses entries found in {yml_path.name}")
    for ref in uses:
        if "@" not in ref:
            errors.append(f"Unpinned action ref {ref}")
            continue
        _, pin = ref.rsplit("@", 1)
        if not HEX40_RE.match(pin):
            errors.append(f"Mutable non-SHA action pin rejected: {ref}")
    return errors


def collect_candidate_files(repo_root: pathlib.Path, man: dict):
    """Load exact 204 candidate inputs from direct clean checkout OR read-only local baseline+4-POLY fallback."""
    inputs = man["candidate_inputs"]
    if all((repo_root / rel).is_file() and sha256_file(repo_root / rel) == exp for rel, exp in inputs.items()):
        return "direct_clean_checkout", {rel: (repo_root / rel).read_bytes() for rel in inputs}, []

    git_dir = repo_root / ".git"
    if not git_dir.exists():
        errs = [
            f"Candidate mismatch/missing: {rel}"
            for rel, exp in inputs.items()
            if not (repo_root / rel).is_file() or sha256_file(repo_root / rel) != exp
        ]
        return "direct_clean_checkout", {}, errs

    reader = GitObjectReader(git_dir)
    _, cbody = reader.read_object(BASELINE_COMMIT)
    tree_sha = [l.split()[1] for l in cbody.decode("utf-8").splitlines() if l.startswith("tree ")][0]
    base_tree = reader.walk_tree(tree_sha)
    files = {}
    errs = []
    for rel, exp in inputs.items():
        if rel in POLY_FILES or rel.startswith("qualification/"):
            p = repo_root / rel
            if not p.is_file():
                errs.append(f"Missing {rel}")
                continue
            data = p.read_bytes()
        elif rel in base_tree:
            _, data = reader.read_object(base_tree[rel])
        else:
            errs.append(f"Missing baseline object {rel}")
            continue
        if hashlib.sha256(data).hexdigest() != exp:
            errs.append(f"SHA-256 mismatch on {rel}")
        else:
            files[rel] = data
    return "isolated_baseline_plus_4_poly_from_git_objects", files, errs


def verify_history(repo_root: pathlib.Path, pinned_override: dict | None = None) -> dict:
    pinned = pinned_override if pinned_override is not None else PINNED_HISTORICAL_MANIFESTS
    errors = []
    counts = {}
    total_files = 0
    for rel_dir, (pinned_digest, exp_entries) in pinned.items():
        d = repo_root / rel_dir
        sums = d / "SHA256SUMS"
        if not sums.is_file():
            errors.append(f"Missing SHA256SUMS in {rel_dir}")
            continue
        actual_msha = sha256_file(sums)
        if actual_msha != pinned_digest:
            errors.append(f"Pinned manifest drift on {rel_dir}: expected {pinned_digest}, got {actual_msha}")
        lines = [l.strip() for l in sums.read_text(encoding="utf-8").splitlines() if l.strip()]
        disk = sorted(p.name for p in d.iterdir() if p.is_file())
        if len(lines) != exp_entries or len(disk) != exp_entries + 1:
            errors.append(f"Entry/file count mismatch in {rel_dir}")
        ok = 0
        for l in lines:
            dig, fn = l.split("  ", 1)
            if (d / fn).is_file() and sha256_file(d / fn) == dig:
                ok += 1
            else:
                errors.append(f"File mismatch: {rel_dir}/{fn}")
        counts[rel_dir] = ok
        total_files += len(disk)
    return {
        "history_verdict": "PASS" if not errors else "FAIL",
        "campaigns_verified": len(counts),
        "entries_verified": sum(counts.values()),
        "total_files": total_files,
        "details": counts,
        "errors": errors,
    }


def verify_candidate(qual_dir: pathlib.Path, repo_root: pathlib.Path) -> dict:
    errors = []
    vself = qual_dir / "DIKASTES_CANDIDATE_VERIFIER.py"
    if not vself.is_file():
        errors.append("Missing DIKASTES_CANDIDATE_VERIFIER.py")
    else:
        n_assert = check_zero_ast_assert(vself)
        if n_assert != 0:
            errors.append(f"Forbidden ast.Assert count={n_assert}")

    sum_errs, n_sum = check_strict_manifest(qual_dir, EXPECTED_CANDIDATE_FILES)
    errors.extend(sum_errs)

    man_path = qual_dir / "CANDIDATE_MANIFEST.json"
    staging_mode = "unknown"
    zcc_sha_ok = False
    n_inputs = 0
    if not man_path.is_file():
        errors.append("Missing CANDIDATE_MANIFEST.json")
    else:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        staging_mode, raw_files, s_errs = collect_candidate_files(repo_root, man)
        errors.extend(s_errs)
        n_inputs = len(raw_files)
        if not s_errs:
            zcc_bytes = b"".join(raw_files[p] for p in man["parts_order"])
            got_zcc = hashlib.sha256(zcc_bytes).hexdigest()
            zcc_sha_ok = (got_zcc == man["generated_zcc_c_sha256"])
            if not zcc_sha_ok:
                errors.append(f"Generated zcc.c SHA-256 mismatch: {got_zcc}")

    errors.extend(verify_workflow_sha_pins(qual_dir / "polyaletheia-teleiosis-witness.yml"))
    wf_repo = repo_root / ".github" / "workflows" / "polyaletheia-teleiosis-witness.yml"
    if wf_repo.is_file():
        errors.extend(verify_workflow_sha_pins(wf_repo))

    sh_path = qual_dir / "reproduce_candidate.sh"
    if not sh_path.is_file():
        errors.append("Missing reproduce_candidate.sh")
    else:
        sh_raw = sh_path.read_bytes()
        if b"\r\n" in sh_raw:
            errors.append("reproduce_candidate.sh contains CRLF")
        sh_txt = sh_raw.decode("utf-8", errors="replace")
        if "wsl" in sh_txt.lower():
            errors.append("reproduce_candidate.sh contains forbidden WSL reference")
        if "jsonschema" not in sh_txt or "optional" in sh_txt.lower():
            errors.append("reproduce_candidate.sh must unconditionally require jsonschema")

    hyg_hits = scan_candidate_hygiene(qual_dir, repo_root)
    errors.extend(hyg_hits)

    return {
        "candidate_verdict": "PASS" if not errors else "FAIL",
        "source_staging_mode": staging_mode,
        "sha256sums_entries_verified": n_sum,
        "candidate_inputs_verified": n_inputs,
        "generated_zcc_c_ok": zcc_sha_ok,
        "hygiene_hits": len(hyg_hits),
        "errors": errors,
    }


def verify_external_receipt(qual_dir: pathlib.Path, receipt_path: pathlib.Path) -> dict:
    errors = []
    if not receipt_path.is_file():
        return {"external_verdict": "FAIL", "errors": [f"Missing external receipt: {receipt_path}"]}
    try:
        rec = json.loads(receipt_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"external_verdict": "FAIL", "errors": [f"Malformed JSON: {exc}"]}

    if rec.get("github_actions") is not True:
        errors.append("github_actions must be true")
    if rec.get("github_repository") != "invariantzkaedi/zcc-bootstrap-compiler":
        errors.append(f"Unexpected github_repository: {rec.get('github_repository')}")
    if not rec.get("github_run_id") or not rec.get("github_run_attempt"):
        errors.append("Missing github_run_id / github_run_attempt")
    commit_sha = str(rec.get("checked_out_commit_sha", ""))
    if not HEX40_RE.match(commit_sha) or commit_sha == BASELINE_COMMIT:
        errors.append(f"Invalid or un-advanced checked_out_commit_sha: {commit_sha}")

    exp_man_sha = sha256_file(qual_dir / "CANDIDATE_MANIFEST.json")
    if rec.get("candidate_manifest_sha256") != exp_man_sha:
        errors.append("candidate_manifest_sha256 mismatch")

    reexec = rec.get("reexecute", {})
    cr = reexec.get("cleanroom", {})
    if reexec.get("reexecute_verdict") != "PASS":
        errors.append("Hosted reexecute_verdict != PASS")
    if reexec.get("source_staging_mode") != "direct_clean_checkout":
        errors.append(f"Hosted staging mode must be direct_clean_checkout, got {reexec.get('source_staging_mode')}")
    if cr.get("four_way_exact_elf_identity") is not True:
        errors.append("Hosted four_way_exact_elf_identity != True")
    if cr.get("layout_29", {}).get("exact_match") is not True:
        errors.append("Hosted layout_29 != exact_match")
    if cr.get("zxr_14_parity", {}).get("all_agreed") is not True:
        errors.append("Hosted zxr_14_parity != all_agreed")
    if cr.get("cleanup_verified") is not True:
        errors.append("Hosted cleanup_verified != True")

    return {"external_verdict": "PASS" if not errors else "FAIL", "errors": errors}


def fnv1a64_py(data: bytes) -> int:
    h = 14695981039346656037
    for b in data:
        h ^= b
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def execute_linux_cleanroom_worker(pkg: dict) -> dict:
    """Runs on native Linux OR WSL2 transport with strict timeouts, R6 4-way ELF identity & verified cleanup."""
    try:
        import jsonschema
    except Exception as exc:
        return {"verdict": "FAIL", "stage": "preflight_missing_jsonschema", "error": str(exc)}

    for tool in ("gcc", "readelf", "cmp"):
        p = subprocess.run([tool, "--version"], capture_output=True, text=True, timeout=STAGE_TIMEOUTS_SEC["preflight"])
        if p.returncode != 0:
            return {"verdict": "FAIL", "stage": f"preflight_missing_{tool}", "stderr": p.stderr}

    toolchain = {
        "gcc": subprocess.run(["gcc", "--version"], capture_output=True, text=True, timeout=STAGE_TIMEOUTS_SEC["preflight"]).stdout.splitlines()[0],
        "python": platform.python_version(),
        "jsonschema": importlib.metadata.version("jsonschema"),
        "binutils_as": subprocess.run(["as", "--version"], capture_output=True, text=True, timeout=STAGE_TIMEOUTS_SEC["preflight"]).stdout.splitlines()[0],
        "platform": platform.platform(),
    }

    man = pkg["manifest"]
    parts = man["parts_order"]
    passes = man["passes_order"]
    core_flags = man["core_build_flags"]

    created_dirs = []
    cleanup_report = {}

    def stage_dir(prefix: str) -> pathlib.Path:
        d = pathlib.Path(tempfile.mkdtemp(prefix=prefix))
        created_dirs.append(d)
        for rel, b64 in pkg["files"].items():
            dst = d / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(base64.b64decode(b64))
        for rel, exp in man["candidate_inputs"].items():
            fp = d / rel
            if not fp.is_file() or sha256_file(fp) != exp:
                raise RuntimeError(f"Cleanroom input SHA-256 mismatch: {rel}")
        zcc_bytes = b"".join((d / p).read_bytes() for p in parts)
        (d / "zcc.c").write_bytes(zcc_bytes)
        if hashlib.sha256(zcc_bytes).hexdigest() != man["generated_zcc_c_sha256"]:
            raise RuntimeError("Generated zcc.c SHA-256 mismatch")
        return d

    try:
        ws_a = stage_dir("cand_wsA_alpha_")
        qsub = "qualification/polyaletheia_teleiosis"

        # 1. All 29 layout metrics
        sub_pre = (ws_a / "src/zcc_oracle_substrate.c").read_text().split("/* ORACLE GATE AND VERDICT INTERFACES")[0]
        p1_pre = (ws_a / "part1.c").read_text().split("typedef struct TargetBackend {")[0]
        metrics_29 = [
            ("Compiler_sizeof", "sizeof(Compiler)"),
            ("Compiler_strings", "offsetof(Compiler, strings)"),
            ("Compiler_num_strings", "offsetof(Compiler, num_strings)"),
            ("Compiler_structs", "offsetof(Compiler, structs)"),
            ("Compiler_num_structs", "offsetof(Compiler, num_structs)"),
            ("Compiler_globals", "offsetof(Compiler, globals)"),
            ("Compiler_num_globals", "offsetof(Compiler, num_globals)"),
            ("Compiler_out", "offsetof(Compiler, out)"),
            ("Compiler_errors", "offsetof(Compiler, errors)"),
            ("Compiler_abi_scratch_offset", "offsetof(Compiler, abi_scratch_offset)"),
            ("Compiler_sret_offset", "offsetof(Compiler, sret_offset)"),
            ("Compiler_safe_div", "offsetof(Compiler, safe_div)"),
            ("Node_sizeof", "sizeof(Node)"),
            ("Node_kind", "offsetof(Node, kind)"),
            ("Node_line", "offsetof(Node, line)"),
            ("Node_type", "offsetof(Node, type)"),
            ("Node_func_type", "offsetof(Node, func_type)"),
            ("Node_func_params", "offsetof(Node, func_params)"),
            ("Node_num_params", "offsetof(Node, num_params)"),
            ("Node_stack_size", "offsetof(Node, stack_size)"),
            ("Node_next", "offsetof(Node, next)"),
            ("Node_func_def_name", "offsetof(Node, func_def_name)"),
            ("Type_sizeof", "sizeof(Type)"),
            ("Type_size", "offsetof(Type, size)"),
            ("Type_align", "offsetof(Type, align)"),
            ("Type_fields", "offsetof(Type, fields)"),
            ("Type_is_complete", "offsetof(Type, is_complete)"),
            ("StructField_sizeof", "sizeof(StructField)"),
            ("StructField_offset", "offsetof(StructField, offset)"),
        ]
        p_stmts = " ".join(f'printf("{k}=%zu,", (size_t)({expr}));' for k, expr in metrics_29)
        ltail = "\n#include <stddef.h>\nint main(void) { " + p_stmts + " return 0; }\n"
        (ws_a / "src/chk_sub.c").write_text(sub_pre + ltail)
        (ws_a / "chk_p1.c").write_text(p1_pre + "\nint is_pointer(Type *t){(void)t;return 0;} long long type_size(Type *t){(void)t;return 0;}" + ltail)
        subprocess.run(["gcc", "-w", "-I", str(ws_a), "-I", str(ws_a / "src"), str(ws_a / "src/chk_sub.c"), "-o", str(ws_a / "chk_sub")], check=True, timeout=STAGE_TIMEOUTS_SEC["layout"])
        subprocess.run(["gcc", "-w", "-I", str(ws_a), str(ws_a / "chk_p1.c"), "-o", str(ws_a / "chk_p1")], check=True, timeout=STAGE_TIMEOUTS_SEC["layout"])
        s_items = [t for t in subprocess.run([str(ws_a / "chk_sub")], capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS_SEC["layout"]).stdout.strip().split(",") if t]
        p_items = [t for t in subprocess.run([str(ws_a / "chk_p1")], capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS_SEC["layout"]).stdout.strip().split(",") if t]
        layout_mismatches = {}
        for si, pi in zip(s_items, p_items):
            sk, sv = si.split("=", 1)
            _, pv = pi.split("=", 1)
            if sv != pv:
                layout_mismatches[sk] = {"sub": sv, "p1": pv}
        layout_ok = (len(s_items) == 29 and len(layout_mismatches) == 0)

        # 2. Combined 90 C qualification checks
        subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(ws_a), "-I", str(ws_a / "src"), "-c", str(ws_a / "src/zcc_oracle_substrate.c"), "-o", str(ws_a / "sub.o")], check=True, timeout=STAGE_TIMEOUTS_SEC["unit_compile"])
        unit_summaries = {}
        unit_all_ok = True
        for uname, ufile, uexp in [
            ("aparabatos", f"{qsub}/test_aparabatos_substrate.c", "SUMMARY pass=43 fail=0"),
            ("exomartyria", f"{qsub}/test_exomartyria_substrate.c", "SUMMARY pass=19 fail=0"),
            ("teleiosis", f"{qsub}/test_teleiosis_substrate.c", "SUMMARY pass=28 fail=0"),
        ]:
            exe = ws_a / f"u_{uname}"
            subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(ws_a), "-I", str(ws_a / "src"), str(ws_a / ufile), str(ws_a / "sub.o"), "-o", str(exe)], check=True, timeout=STAGE_TIMEOUTS_SEC["unit_compile"])
            urp = subprocess.run([str(exe)], capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS_SEC["unit_run"])
            sline = [l for l in urp.stdout.splitlines() if l.startswith("SUMMARY ")]
            unit_summaries[uname] = sline
            if not sline or sline[0] != uexp:
                unit_all_ok = False

        # 3. 14 ZXR parity cases + runtime disk source tamper
        zdir = ws_a / "zpar"
        zdir.mkdir()
        (zdir / "src.c").write_text("int f(int a){return a;}\n")
        subprocess.run([str(ws_a / "u_exomartyria"), "--emit-valid-zxr", str(zdir / "src.c"), str(zdir / "ok.zxr")], check=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["zxr"])
        ok_raw = (zdir / "ok.zxr").read_text()
        schema = json.loads((ws_a / f"{qsub}/ZXR_V2_JSON_SCHEMA.json").read_text())
        val = jsonschema.Draft202012Validator(schema)

        def eval_zxr_case(cid, expected, mutator):
            p = zdir / f"{cid}.zxr"
            if isinstance(mutator, str):
                p.write_text(mutator)
                try:
                    val.validate(json.loads(mutator))
                    py_ok = True
                except Exception:
                    py_ok = False
            else:
                doc = json.loads(ok_raw)
                mutator(doc)
                p.write_text(json.dumps(doc))
                try:
                    val.validate(doc)
                    py_ok = True
                except Exception:
                    py_ok = False
            c_ok = (subprocess.run([str(ws_a / "u_exomartyria"), "--check-zxr", str(p)], capture_output=True, timeout=STAGE_TIMEOUTS_SEC["zxr"]).returncode == 0)
            return {"id": cid, "expected": expected, "native_c": c_ok, "jsonschema_2020_12": py_ok, "agreed": (c_ok == py_ok == expected)}

        zxr_cases = [
            eval_zxr_case("01_valid_baseline", True, lambda d: None),
            eval_zxr_case("02_wrong_version", False, lambda d: d.__setitem__("zxr_version", "1.0.0")),
            eval_zxr_case("03_epoch_zero", False, lambda d: d.__setitem__("deterministic_epoch", 0)),
            eval_zxr_case("04_evidence_complete_string", False, lambda d: d.__setitem__("evidence_complete", "true")),
            eval_zxr_case("05_evidence_complete_false", False, lambda d: d.__setitem__("evidence_complete", False)),
            eval_zxr_case("06_spoofed_top_authority", False, lambda d: d.__setitem__("proof_authority", "external_lean_verified_proof")),
            eval_zxr_case("07_spoofed_proof_authority", False, lambda d: d["proofs"][0].__setitem__("authority", "external_proof")),
            eval_zxr_case("08_events_dropped_1", False, lambda d: d.__setitem__("events_dropped", 1)),
            eval_zxr_case("09_proofs_dropped_1", False, lambda d: d.__setitem__("proofs_dropped", 1)),
            eval_zxr_case("10_oom_error_1", False, lambda d: d.__setitem__("oom_error", 1)),
            eval_zxr_case("11_missing_source_identity", False, lambda d: d.pop("source_identity", None)),
            eval_zxr_case("12_bad_sha256_hex", False, lambda d: d["source_identity"].__setitem__("sha256", "not_hex")),
            eval_zxr_case("13_bad_pipeline_hash_fmt", False, lambda d: d["fingerprint"].__setitem__("pass_pipeline_hash", "12345")),
            eval_zxr_case("14_malformed_trailing_garbage", False, ok_raw + "\nTRAILING_GARBAGE"),
        ]
        (zdir / "src.c").write_text("int f(int a){return a+1;}\n")
        zxr_tamper_rejected = (subprocess.run([str(ws_a / "u_exomartyria"), "--check-zxr", str(zdir / "01_valid_baseline.zxr")], capture_output=True, timeout=STAGE_TIMEOUTS_SEC["zxr"]).returncode != 0)
        zxr_ok = (len(zxr_cases) == 14 and all(c["agreed"] for c in zxr_cases) and zxr_tamper_rejected)

        # 4. R6 deterministic build + 3-stage bootstrap helper
        def build_r6(ws: pathlib.Path, run_probes: bool):
            pm = f"{ws}=/build"
            repro_c = [f"-ffile-prefix-map={pm}", f"-fdebug-prefix-map={pm}", f"-Wa,--debug-prefix-map={pm}"]
            obj_dir = ws / "obj_passes"
            obj_dir.mkdir(exist_ok=True)
            pass_objs = []
            for idx, ps in enumerate(passes):
                obj = obj_dir / f"pass_{idx:03d}.o"
                subprocess.run(["gcc"] + core_flags + repro_c + ["-c", ps, "-o", str(obj)], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["compile_c"])
                pass_objs.append(str(obj.relative_to(ws)))

            subprocess.run(["gcc"] + core_flags + repro_c + ["-c", "zcc.c", "-o", "zcc0.o"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["compile_c"])
            subprocess.run(["gcc", "-no-pie", "-Wl,--build-id=sha1", "zcc0.o"] + pass_objs + ["-o", "zcc0", "-lm", "-ldl"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["compile_c"])

            probe_info = {}
            if run_probes:
                empty_sts, rep_cnts = {}, {}
                for fkind in ["abi", "layout", "stack"]:
                    pe = subprocess.run(["./zcc0", "-S", f"{qsub}/probe_empty.c", f"--oracle-{fkind}"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS_SEC["zxr"])
                    pr = subprocess.run(["./zcc0", "-S", f"{qsub}/probe_representative.c", f"--oracle-{fkind}"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS_SEC["zxr"])
                    je = json.JSONDecoder().raw_decode(pe.stdout[pe.stdout.find("{"):])[0]
                    jr = json.JSONDecoder().raw_decode(pr.stdout[pr.stdout.find("{"):])[0]
                    empty_sts[fkind] = je.get("status")
                    rep_cnts[fkind] = jr.get("observation_count")
                probe_info = {"empty_statuses": empty_sts, "rep_counts": rep_cnts}

            for prev_bin, asm_out, elf_out in [("zcc0", "zcc1.s", "zcc1"), ("zcc1", "zcc2.s", "zcc2"), ("zcc2", "zcc3.s", "zcc3")]:
                subprocess.run([f"./{prev_bin}", "-DZCC_REAL_TELEMETRY", "-Dmain=zcc_main", "-Iinclude", "-I.", "zcc.c", "-S", "-o", asm_out], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["bootstrap_step"])
                subprocess.run(["gcc", "-no-pie", f"-Wa,--debug-prefix-map={pm}", "-c", asm_out, "-o", "stage.o"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["bootstrap_step"])
                subprocess.run(["gcc", "-no-pie", "-Wl,--build-id=sha1", "stage.o"] + pass_objs + ["-o", elf_out, "-lm", "-ldl"], cwd=str(ws), check=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["bootstrap_step"])

            asm_cmp = subprocess.run(["cmp", "zcc2.s", "zcc3.s"], cwd=str(ws), timeout=STAGE_TIMEOUTS_SEC["preflight"]).returncode
            elf_cmp = subprocess.run(["cmp", "zcc2", "zcc3"], cwd=str(ws), timeout=STAGE_TIMEOUTS_SEC["preflight"]).returncode
            bid = subprocess.run(["readelf", "-n", "zcc2"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS_SEC["preflight"]).stdout
            dbg = subprocess.run(["readelf", "-p", ".debug_str", "zcc2"], cwd=str(ws), capture_output=True, text=True, check=True, timeout=STAGE_TIMEOUTS_SEC["preflight"]).stdout
            return {
                "zcc0_elf_sha256": sha256_file(ws / "zcc0"),
                "zcc2_s_bytes": (ws / "zcc2.s").stat().st_size,
                "zcc2_s_sha256": sha256_file(ws / "zcc2.s"),
                "zcc3_s_sha256": sha256_file(ws / "zcc3.s"),
                "asm_cmp_rc": asm_cmp,
                "zcc2_elf_bytes": (ws / "zcc2").stat().st_size,
                "zcc2_elf_sha256": sha256_file(ws / "zcc2"),
                "zcc3_elf_sha256": sha256_file(ws / "zcc3"),
                "elf_cmp_rc": elf_cmp,
                "build_id_note": [l.strip() for l in bid.splitlines() if "Build ID" in l],
                "debug_str_lines": [l.strip() for l in dbg.splitlines() if l.strip()],
                "probes": probe_info,
            }

        ws_b = stage_dir("cand_wsB_bravo_longer_name_")
        boot_a = build_r6(ws_a, run_probes=True)
        boot_b = build_r6(ws_b, run_probes=False)
        cross_asm_ok = (boot_a["asm_cmp_rc"] == 0 and boot_b["asm_cmp_rc"] == 0 and boot_a["zcc2_s_sha256"] == boot_b["zcc2_s_sha256"])
        four_way_elf_ok = (
            boot_a["elf_cmp_rc"] == 0
            and boot_b["elf_cmp_rc"] == 0
            and boot_a["zcc2_elf_sha256"] == boot_a["zcc3_elf_sha256"] == boot_b["zcc2_elf_sha256"] == boot_b["zcc3_elf_sha256"]
            and any("/build" in l for l in boot_a["debug_str_lines"])
            and len(boot_a["build_id_note"]) == 1
        )
    finally:
        cleanup_errs = []
        for d in created_dirs:
            try:
                if d.exists():
                    shutil.rmtree(d)
                cleanup_report[str(d)] = not d.exists()
                if d.exists():
                    cleanup_errs.append(str(d))
            except Exception as exc:
                cleanup_report[str(d)] = f"ERROR: {exc}"
                cleanup_errs.append(str(d))

    cleanup_verified = (len(created_dirs) == 2 and all(v is True for v in cleanup_report.values()) and len(cleanup_errs) == 0)
    overall_pass = (
        layout_ok
        and unit_all_ok
        and zxr_ok
        and cross_asm_ok
        and four_way_elf_ok
        and cleanup_verified
        and all(boot_a["probes"].get("empty_statuses", {}).get(k) == "NO_OBSERVATIONS" for k in ("abi", "layout", "stack"))
        and all(boot_a["probes"].get("rep_counts", {}).get(k) == 2 for k in ("abi", "layout", "stack"))
    )
    return {
        "verdict": "PASS" if overall_pass else "FAIL",
        "toolchain": toolchain,
        "timeouts_sec": STAGE_TIMEOUTS_SEC,
        "layout_29": {"metric_count": len(s_items), "exact_match": layout_ok, "mismatches": layout_mismatches},
        "unit_suites": unit_summaries,
        "zxr_14_parity": {"total": len(zxr_cases), "all_agreed": zxr_ok, "runtime_source_tamper_rejected": zxr_tamper_rejected},
        "probes": boot_a["probes"],
        "bootstrap_ws_A": {k: v for k, v in boot_a.items() if k != "probes"},
        "bootstrap_ws_B": {k: v for k, v in boot_b.items() if k != "probes"},
        "cross_workspace_asm_identity": cross_asm_ok,
        "four_way_exact_elf_identity": four_way_elf_ok,
        "cleanup_verified": cleanup_verified,
        "cleanup_report": cleanup_report,
    }


def run_reexecute(qual_dir: pathlib.Path, repo_root: pathlib.Path) -> int:
    cand_res = verify_candidate(qual_dir, repo_root)
    if cand_res["candidate_verdict"] != "PASS":
        print(json.dumps({"reexecute_verdict": "FAIL", "stage": "verify_candidate", "detail": cand_res}, indent=2))
        return 1

    man = json.loads((qual_dir / "CANDIDATE_MANIFEST.json").read_text(encoding="utf-8"))
    staging_mode, raw_files, stage_errs = collect_candidate_files(repo_root, man)
    if stage_errs:
        print(json.dumps({"reexecute_verdict": "FAIL", "stage": "collect_candidate_files", "errors": stage_errs}, indent=2))
        return 1

    canary = b"ZKAEDI_AKERAIOTES_MCU_CANARY_V1"
    a, b = 0, 1
    for _ in range(30):
        a, b = b, a + b
    mcu_ok = (zlib.crc32(canary) & 0xFFFFFFFF == 0x4FF80127 and fnv1a64_py(canary) == 0x9C56587F37A18C19 and a == 832040)

    pkg = {
        "manifest": man,
        "files": {rel: base64.b64encode(raw).decode("ascii") for rel, raw in raw_files.items()},
    }

    if platform.system() == "Windows":
        marker = chr(10) + "def " + "main() -> int:"
        self_defs = (qual_dir / "DIKASTES_CANDIDATE_VERIFIER.py").read_text(encoding="utf-8").split(marker)[0]
        driver = self_defs + "\nres = execute_linux_cleanroom_worker(json.loads(sys.stdin.read()))\nprint(json.dumps(res))\nsys.exit(0 if res.get('verdict') == 'PASS' else 1)\n"
        drv_b64 = base64.b64encode(driver.encode("utf-8")).decode("ascii")
        boot_cmd = "import base64, sys; exec(compile(base64.b64decode(sys.stdin.readline()), '<dikastes_cand>', 'exec'))"
        proc = subprocess.run(
            ["wsl", "python3", "-c", boot_cmd],
            input=drv_b64 + "\n" + json.dumps(pkg), text=True, capture_output=True, timeout=STAGE_TIMEOUTS_SEC["wsl_bridge"]
        )
        if proc.returncode != 0:
            print(json.dumps({"reexecute_verdict": "FAIL", "stdout": proc.stdout[:2000], "stderr": proc.stderr[:2000]}, indent=2))
            return 1
        wres = json.loads(proc.stdout)
    else:
        wres = execute_linux_cleanroom_worker(pkg)

    ok = (
        wres.get("verdict") == "PASS"
        and mcu_ok
        and wres.get("four_way_exact_elf_identity") is True
        and wres.get("cleanup_verified") is True
    )
    print(json.dumps({
        "reexecute_verdict": "PASS" if ok else "FAIL",
        "source_staging_mode": staging_mode,
        "candidate_inputs_enforced": len(raw_files),
        "mcu_host_kats_ok": mcu_ok,
        "cleanroom": wres,
    }, indent=2))
    return 0 if ok else 1


def _rewrite_sha256_line(sums_path: pathlib.Path, target_name: str, new_digest: str):
    lines = []
    for l in sums_path.read_text(encoding="utf-8").splitlines():
        if l.endswith("  " + target_name):
            lines.append(f"{new_digest}  {target_name}")
        else:
            lines.append(l)
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_selftest(qual_dir: pathlib.Path, repo_root: pathlib.Path) -> int:
    controls = []
    man = json.loads((qual_dir / "CANDIDATE_MANIFEST.json").read_text(encoding="utf-8"))
    _, raw_files, _ = collect_candidate_files(repo_root, man)

    with tempfile.TemporaryDirectory(prefix="dikastes_cand_st_") as tmp:
        td = pathlib.Path(tmp)
        cand_root = td / "clean_repo"
        for rel, raw in raw_files.items():
            dst = cand_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(raw)
        # Ensure all 16 files in qual_dir exist in clean_repo/qualification/polyaletheia_teleiosis
        q_clean = cand_root / "qualification" / "polyaletheia_teleiosis"
        shutil.copytree(qual_dir, q_clean, dirs_exist_ok=True)

        # C0: clean checkout verification (no .git, no audits!)
        r0 = verify_candidate(q_clean, cand_root)
        controls.append(("C0_POS_CLEAN_CHECKOUT_NO_AUDITS", r0["candidate_verdict"] == "PASS", r0["errors"]))

        # C1: tampered CANDIDATE_MANIFEST
        c1 = td / "c1"
        shutil.copytree(cand_root, c1)
        q1 = c1 / "qualification" / "polyaletheia_teleiosis"
        (q1 / "CANDIDATE_MANIFEST.json").write_text((q1 / "CANDIDATE_MANIFEST.json").read_text().replace("3a98693d", "deadbeef"), encoding="utf-8")
        r1 = verify_candidate(q1, c1)
        controls.append(("C1_NC_TAMPERED_MANIFEST", r1["candidate_verdict"] == "FAIL", r1["errors"]))

        # C2: mutable @v4 tag in workflow rejected
        c2 = td / "c2"
        shutil.copytree(cand_root, c2)
        q2 = c2 / "qualification" / "polyaletheia_teleiosis"
        wf2 = q2 / "polyaletheia-teleiosis-witness.yml"
        wf2.write_text(wf2.read_text().replace("11bd71901bbe5b1630ceea73d27597364c9af683", "v4"), encoding="utf-8")
        _rewrite_sha256_line(q2 / "SHA256SUMS", "polyaletheia-teleiosis-witness.yml", sha256_file(wf2))
        r2 = verify_candidate(q2, c2)
        controls.append(("C2_NC_MUTABLE_WORKFLOW_TAG", r2["candidate_verdict"] == "FAIL", r2["errors"]))

        # C3: secret / private key header rejected even with valid SHA256SUMS
        c3 = td / "c3"
        shutil.copytree(cand_root, c3)
        q3 = c3 / "qualification" / "polyaletheia_teleiosis"
        (q3 / "probe_empty.c").write_text("/* -----BEGIN RSA " + "PRIVATE KEY----- */\nint x = 0;\n", encoding="utf-8")
        _rewrite_sha256_line(q3 / "SHA256SUMS", "probe_empty.c", sha256_file(q3 / "probe_empty.c"))
        r3 = verify_candidate(q3, c3)
        controls.append(("C3_NC_SECRET_HYGIENE_BLOCK", r3["candidate_verdict"] == "FAIL", r3["errors"]))

        # C4: missing harness file rejected
        c4 = td / "c4"
        shutil.copytree(cand_root, c4)
        q4 = c4 / "qualification" / "polyaletheia_teleiosis"
        (q4 / "ZXR_V2_JSON_SCHEMA.json").unlink()
        r4 = verify_candidate(q4, c4)
        controls.append(("C4_NC_MISSING_HARNESS", r4["candidate_verdict"] == "FAIL", r4["errors"]))

        # C5: unsafe path traversal in SHA256SUMS
        c5 = td / "c5"
        shutil.copytree(cand_root, c5)
        q5 = c5 / "qualification" / "polyaletheia_teleiosis"
        s5 = q5 / "SHA256SUMS"
        s5.write_text(s5.read_text().replace("  probe_empty.c", "  ../probe_empty.c"), encoding="utf-8")
        r5 = verify_candidate(q5, c5)
        controls.append(("C5_NC_UNSAFE_MANIFEST_PATH", r5["candidate_verdict"] == "FAIL", r5["errors"]))

        # C6: unauthenticated synthetic receipt rejected by --verify-external
        synth_p = td / "synth_external.json"
        synth_p.write_text(json.dumps({"github_actions": False, "reexecute": {"reexecute_verdict": "PASS"}}), encoding="utf-8")
        r6 = verify_external_receipt(q_clean, synth_p)
        controls.append(("C6_NC_UNAUTHENTICATED_EXTERNAL", r6["external_verdict"] == "FAIL", r6["errors"]))

        # C7: tampered historical pin rejected by --verify-history
        bad_pins = dict(PINNED_HISTORICAL_MANIFESTS)
        fk = next(iter(bad_pins.keys()))
        bad_pins[fk] = ("0" * 64, bad_pins[fk][1])
        r7 = verify_history(repo_root, pinned_override=bad_pins)
        controls.append(("C7_NC_TAMPERED_HIST_PIN", r7["history_verdict"] == "FAIL", r7["errors"]))

    all_ok = all(ok for _, ok, _ in controls)
    print(json.dumps({
        "selftest_verdict": "PASS" if all_ok else "FAIL",
        "controls": [{"name": n, "passed": ok, "errors": err} for n, ok, err in controls],
    }, indent=2))
    return 0 if all_ok else 1


def main() -> int:
    qual_dir = pathlib.Path(__file__).resolve().parent
    repo_root = qual_dir.parent.parent
    if "--verify-history" in sys.argv:
        res = verify_history(repo_root)
        print(json.dumps(res, indent=2))
        return 0 if res["history_verdict"] == "PASS" else 1
    if "--verify-candidate" in sys.argv:
        res = verify_candidate(qual_dir, repo_root)
        print(json.dumps(res, indent=2))
        return 0 if res["candidate_verdict"] == "PASS" else 1
    if "--verify-external" in sys.argv:
        idx = sys.argv.index("--verify-external")
        if idx + 1 >= len(sys.argv):
            print(json.dumps({"external_verdict": "FAIL", "errors": ["Missing receipt path argument"]}))
            return 1
        res = verify_external_receipt(qual_dir, pathlib.Path(sys.argv[idx + 1]))
        print(json.dumps(res, indent=2))
        return 0 if res["external_verdict"] == "PASS" else 1
    if "--selftest" in sys.argv:
        return run_selftest(qual_dir, repo_root)
    if "--reexecute" in sys.argv:
        return run_reexecute(qual_dir, repo_root)
    res = verify_candidate(qual_dir, repo_root)
    print(json.dumps(res, indent=2))
    return 0 if res["candidate_verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

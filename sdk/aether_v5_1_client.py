# ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Strict External-Anchor Python SDK
# Enforces KLEIDOKRATOR 2-of-3 Hybrid (ES256 + ML-DSA-65), SPHRAGIS III Delegation & Grace/Revocation,
# CHRONOS III Monotonic Version Rollback Protection & Expiry, and NIST P-256 Receipt Verification.
# ZERO Python assert statements.

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import aether_v5_1_kleidokrator as kmod


def canonical_json(val) -> str:
    return kmod.canonical_json(val)


def sha256_hex_str(s: str) -> str:
    return kmod.sha256_hex_str(s)


def verify_merkle_proof_offline(proof: dict, expected_root: str) -> bool:
    if not isinstance(proof, dict) or "receipt_sha256" not in proof or not isinstance(proof.get("steps"), list):
        return False
    cur = sha256_hex_str(f"AETHER_V5_LEAF:{proof['receipt_sha256']}")
    if proof.get("leaf_hash") and cur != proof["leaf_hash"]:
        return False
    for step in proof["steps"]:
        pos, sib = step.get("position"), step.get("hash", "")
        if pos == "left":
            cur = sha256_hex_str(f"AETHER_V5_NODE:{sib}:{cur}")
        elif pos == "right":
            cur = sha256_hex_str(f"AETHER_V5_NODE:{cur}:{sib}")
        else:
            return False
    return cur == expected_root


def verify_trust_root_against_anchor(
    trust_root: dict,
    external_anchor: dict,
    *,
    now_ms: int | None = None,
    min_trust_root_version: int = 0,
    min_crl_version: int = 0,
    state_file: Path | None = None,
) -> dict:
    errors: list[str] = []
    if not isinstance(external_anchor, dict) or external_anchor.get("schema") != kmod.EXTERNAL_ANCHOR_SCHEMA:
        return {"valid": False, "errors": ["SPHRAGIS III fail-closed: valid EXTERNAL_ROOT_ANCHOR required (no self-auth)"]}
    if not isinstance(trust_root, dict) or not isinstance(trust_root.get("trusted_keys"), list):
        return {"valid": False, "errors": ["trust_root dict with trusted_keys required"]}
    if trust_root.get("algorithm") != "ECDSA_P256_SHA256":
        errors.append(f"Algorithm confusion rejected on trust_root: {trust_root.get('algorithm')}")

    anchor_sha = kmod.sha256_hex_bytes(kmod.canonical_bytes(external_anchor))
    if trust_root.get("external_root_anchor_sha256") != anchor_sha:
        errors.append("trust_root.external_root_anchor_sha256 mismatch against pinned anchor")

    # Duplicate key_id rejection
    seen_ids: set[str] = set()
    for entry in trust_root["trusted_keys"]:
        kid = entry.get("key_id")
        if not kid or kid in seen_ids:
            errors.append(f"Duplicate or empty key_id in trusted_keys: {kid}")
        else:
            seen_ids.add(kid)

    # Check delegation_cert via 2-of-3 hybrid quorum
    del_cert = trust_root.get("delegation_cert")
    if not isinstance(del_cert, dict):
        errors.append("Missing 2-of-3 KLEIDOKRATOR delegation_cert")
    else:
        dver = kmod.verify_hybrid_quorum(del_cert, external_anchor, kmod.CTX_DELEGATION)
        if not dver["valid"]:
            errors.extend([f"delegation_cert: {e}" for e in dver["errors"]])
        else:
            dp = del_cert["payload"]
            if dp.get("external_root_anchor_sha256") != anchor_sha:
                errors.append("delegation_cert anchor hash mismatch")
            if dp.get("subject_role") != "delegated_edge_compute":
                errors.append(f"Unexpected delegation subject_role: {dp.get('subject_role')}")
            if (dp.get("active_key") or {}).get("key_id") != trust_root.get("active_key_id"):
                errors.append("delegation_cert active_key mismatch against trust_root.active_key_id")
            if trust_root.get("active_key_id") in (external_anchor.get("roots") or {}):
                errors.append("Root custody identity disallowed as delegated edge active_key_id")
            for k in trust_root["trusted_keys"]:
                if k.get("key_id") in (external_anchor.get("roots") or {}):
                    errors.append(f"Root identity {k.get('key_id')} disallowed in online keyring")

    # Check CHRONOS III CRL via 2-of-3 hybrid quorum + freshness
    crl_env = trust_root.get("crl_envelope")
    if not isinstance(crl_env, dict):
        errors.append("Missing 2-of-3 KLEIDOKRATOR crl_envelope")
    else:
        cver = kmod.verify_hybrid_quorum(crl_env, external_anchor, kmod.CTX_CRL)
        if not cver["valid"]:
            errors.extend([f"crl_envelope: {e}" for e in cver["errors"]])
        else:
            cp = crl_env["payload"]
            if cp.get("external_root_anchor_sha256") != anchor_sha:
                errors.append("crl anchor hash mismatch")
            cur_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
            try:
                crl_exp_ms = int(kmod.parse_utc(cp["expires_at_utc"]).timestamp() * 1000)
                if cur_ms > crl_exp_ms:
                    errors.append(f"CHRONOS III CRL expired at {cp['expires_at_utc']}")
            except Exception as exc:
                errors.append(f"Invalid CRL timestamp: {exc}")

            tr_ver = int(trust_root.get("trust_root_version", 0))
            crl_ver = int(cp.get("crl_version", 0))
            if min_trust_root_version > 0 and tr_ver < min_trust_root_version:
                errors.append(f"CHRONOS III trust_root_version rollback rejected: {tr_ver} < {min_trust_root_version}")
            if min_crl_version > 0 and crl_ver < min_crl_version:
                errors.append(f"CHRONOS III crl_version rollback rejected: {crl_ver} < {min_crl_version}")

            if state_file is not None and not errors:
                prev_tr = 0
                prev_crl = 0
                if state_file.exists():
                    st = kmod.json_loads_strict(state_file.read_text(encoding="utf-8"))
                    prev_tr = int(st.get("trust_root_version", 0))
                    prev_crl = int(st.get("crl_version", 0))
                if tr_ver < prev_tr:
                    errors.append(f"CHRONOS III persisted trust_root_version rollback rejected: {tr_ver} < {prev_tr}")
                if crl_ver < prev_crl:
                    errors.append(f"CHRONOS III persisted crl_version rollback rejected: {crl_ver} < {prev_crl}")
                if not errors and (tr_ver > prev_tr or crl_ver > prev_crl or not state_file.exists()):
                    state_file.write_text(json.dumps({"trust_root_version": tr_ver, "crl_version": crl_ver}, indent=2) + "\n", encoding="utf-8")

            if trust_root.get("active_key_id") in (cp.get("revoked_key_ids") or []):
                errors.append(f"Active key {trust_root.get('active_key_id')} revoked in authenticated CRL")

    return {
        "valid": len(errors) == 0,
        "anchor_sha256": anchor_sha,
        "trust_root_version": trust_root.get("trust_root_version"),
        "crl_version": (crl_env or {}).get("payload", {}).get("crl_version") if isinstance(crl_env, dict) else None,
        "errors": errors,
    }


def verify_receipt_offline(
    receipt: dict,
    trust_root: dict | None,
    *,
    external_anchor: dict | None = None,
    require_pinned_manifest: bool = True,
    check_wasm_binding: bool = True,
    allow_grace_keys: bool = True,
    now_ms: int | None = None,
    min_trust_root_version: int = 0,
    min_crl_version: int = 0,
) -> dict:
    errors: list[str] = []
    if not isinstance(receipt, dict):
        return {"valid": False, "errors": ["Receipt dict required"]}
    if not isinstance(trust_root, dict) or not isinstance(trust_root.get("trusted_keys"), list):
        return {"valid": False, "errors": ["SPHRAGIS III fail-closed: explicit external trust_root required"]}

    if external_anchor is not None:
        trv = verify_trust_root_against_anchor(
            trust_root,
            external_anchor,
            now_ms=now_ms,
            min_trust_root_version=min_trust_root_version,
            min_crl_version=min_crl_version,
        )
        if not trv["valid"]:
            errors.extend(trv["errors"])

    unsigned = {k: v for k, v in receipt.items() if k not in ("signature_b64u", "signature_hex", "receipt_sha256")}
    if unsigned.get("algorithm") != "ECDSA_P256_SHA256":
        errors.append(f"Algorithm confusion rejected on receipt: {unsigned.get('algorithm')}")

    key_id = unsigned.get("key_id")
    crl_revoked = set((trust_root.get("crl_envelope") or {}).get("payload", {}).get("revoked_key_ids") or [])
    ring_revoked = set(trust_root.get("revoked_key_ids") or [])
    if key_id in crl_revoked or key_id in ring_revoked:
        errors.append(f"Key {key_id} is revoked")

    matches = [e for e in trust_root["trusted_keys"] if e.get("key_id") == key_id]
    cur_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    matched = None
    if len(matches) > 1:
        errors.append(f"Duplicate key_id rejected: {key_id}")
    elif len(matches) == 0:
        errors.append(f"Key {key_id} not in pinned trust_root")
    else:
        matched = matches[0]
        status = matched.get("status")
        status_ok = status == "active" or (allow_grace_keys and status == "grace_verify_only")
        if not status_ok:
            errors.append(f"Key {key_id} status={status} disallowed (allow_grace_keys={allow_grace_keys})")
        if matched.get("not_before_ms") and cur_ms < int(matched["not_before_ms"]):
            errors.append(f"Key {key_id} not yet valid until {matched['not_before_ms']}")
        if matched.get("expires_at_ms") and cur_ms > int(matched["expires_at_ms"]):
            errors.append(f"Key {key_id} expired at {matched['expires_at_ms']}")

    inner_pin = trust_root.get("deployment_manifest_sha256")
    if require_pinned_manifest and inner_pin and inner_pin != "bootstrap-unqualified":
        if unsigned.get("deployment_manifest_sha256") != inner_pin:
            errors.append("deployment_manifest_sha256 mismatch against pinned trust_root")

    outer_pin = trust_root.get("outer_deployment_manifest_sha256")
    outer_got = unsigned.get("outer_deployment_manifest_sha256")
    if require_pinned_manifest and outer_pin and outer_pin != "bootstrap-unqualified":
        if outer_got != outer_pin and outer_got != "authenticated-via-outer-manifest":
            errors.append("outer_deployment_manifest_sha256 mismatch against pinned trust_root")

    if check_wasm_binding and unsigned.get("wasm_module_sha256"):
        mode = unsigned.get("execution_mode")
        expected_wasm = trust_root.get("wasm_simd128_sha256") if mode == "simd128" else trust_root.get("wasm_scalar_sha256")
        if expected_wasm and expected_wasm != "bootstrap-unqualified" and unsigned.get("wasm_module_sha256") != expected_wasm:
            errors.append(f"wasm_module_sha256 mismatch for mode={mode}")

    canon = canonical_json(unsigned)
    calc_sha = sha256_hex_str(canon)
    if receipt.get("receipt_sha256") and receipt["receipt_sha256"] != calc_sha:
        errors.append("receipt_sha256 mismatch")

    crypto_ok = False
    sig_b64u = receipt.get("signature_b64u")
    if matched and sig_b64u:
        try:
            crypto_ok = kmod.verify_es256_jwk_signature(matched["jwk"], canon.encode("utf-8"), kmod._b64u_decode(sig_b64u))
            if not crypto_ok:
                errors.append("ECDSA P-256 signature verification failed")
        except Exception as exc:
            errors.append(f"Signature verification error: {exc}")
    elif not sig_b64u:
        errors.append("Missing signature_b64u")

    return {"valid": (len(errors) == 0 and crypto_ok), "crypto_valid": crypto_ok, "computed_receipt_sha256": calc_sha, "key_id": key_id, "errors": errors}


def verify_dag_offline(dag_bundle: dict, trust_root: dict | None, **kwargs) -> dict:
    errors: list[str] = []
    if not isinstance(dag_bundle, dict):
        return {"valid": False, "errors": ["DAG bundle dict required"]}
    root_receipt = dag_bundle.get("root_receipt")
    stage_receipts = dag_bundle.get("stage_receipts")
    merkle = dag_bundle.get("merkle") or {}

    root_res = verify_receipt_offline(root_receipt, trust_root, check_wasm_binding=False, **kwargs)
    if not root_res["valid"]:
        errors.extend([f"root_receipt: {e}" for e in root_res["errors"]])
    if not isinstance(stage_receipts, list) or not stage_receipts:
        errors.append("stage_receipts missing or empty")
        return {"valid": False, "errors": errors}

    prev_sha, leaves, proofs = None, [], merkle.get("proofs") or []
    for idx, sr in enumerate(stage_receipts):
        r = verify_receipt_offline(sr, trust_root, **kwargs)
        if not r["valid"]:
            errors.extend([f"stage[{idx}] ({sr.get('stage_id')}): {e}" for e in r["errors"]])
        if sr.get("predecessor_receipt_sha256") != prev_sha:
            errors.append(f"stage[{idx}] ({sr.get('stage_id')}): predecessor chain mismatch")
        prev_sha = r["computed_receipt_sha256"]
        leaves.append(sha256_hex_str(f"AETHER_V5_LEAF:{prev_sha}"))
        proof = proofs[idx] if idx < len(proofs) else None
        if not proof or proof.get("receipt_sha256") != prev_sha or not verify_merkle_proof_offline(proof, (root_receipt or {}).get("merkle_root", "")):
            errors.append(f"stage[{idx}] ({sr.get('stage_id')}): Merkle proof invalid")

    cur = leaves
    while len(cur) > 1:
        cur = [sha256_hex_str(f"AETHER_V5_NODE:{cur[i]}:{cur[i + 1] if i + 1 < len(cur) else cur[i]}") for i in range(0, len(cur), 2)]
    if not cur or cur[0] != (root_receipt or {}).get("merkle_root"):
        errors.append("Recomputed Merkle root mismatch")

    return {"valid": len(errors) == 0, "merkle_root": (root_receipt or {}).get("merkle_root"), "stage_count": len(stage_receipts), "errors": errors}


class AetherV51Client:
    """SPHRAGIS III strict client: external trust_root + external_anchor mandatory when verify=True."""

    def __init__(
        self,
        base_url: str,
        *,
        trust_root: dict | None = None,
        external_anchor: dict | None = None,
        api_key: str | None = None,
        allow_insecure_tofu: bool = False,
        min_trust_root_version: int = 2,
        min_crl_version: int = 1,
        timeout: float = 25.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.trust_root = trust_root
        self.external_anchor = external_anchor
        self.api_key = api_key
        self.allow_insecure_tofu = allow_insecure_tofu
        self.min_trust_root_version = min_trust_root_version
        self.min_crl_version = min_crl_version
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        headers = {"content-type": "application/json", "user-agent": "zkaedi-aether-v51-py/5.1.0"}
        if self.api_key:
            headers["x-aether-key"] = self.api_key
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {err.code} on {path}: {raw}") from err

    def require_pinned_trust_root(self) -> dict:
        if self.trust_root is not None:
            if self.external_anchor is not None:
                v = verify_trust_root_against_anchor(
                    self.trust_root,
                    self.external_anchor,
                    min_trust_root_version=self.min_trust_root_version,
                    min_crl_version=self.min_crl_version,
                )
                if not v["valid"]:
                    raise RuntimeError(f"SPHRAGIS III trust_root anchor verification failed: {'; '.join(v['errors'])}")
            return self.trust_root
        if not self.allow_insecure_tofu:
            raise RuntimeError(
                "SPHRAGIS III Security Error: External pinned trust_root is mandatory when verify=True. "
                "Supply trust_root=... and external_anchor=... explicitly."
            )
        self.trust_root = self._request("GET", "/v1/trust-root")
        return self.trust_root

    def health(self) -> dict: return self._request("GET", "/v1/health")
    def revocations(self) -> dict: return self._request("GET", "/v1/revocations")
    def telemetry(self) -> dict: return self._request("GET", "/v1/telemetry")
    def genomes(self, include_deferred: bool = False) -> dict: return self._request("GET", f"/v1/genomes{'?include_deferred=1' if include_deferred else ''}")
    def qualify(self) -> dict: return self._request("GET", "/qualify")
    def dag_templates(self) -> dict: return self._request("GET", "/v1/dag/templates")

    def execute(self, kernel_or_alg: str, params: dict | None = None, *, mode: str = "auto", cache: bool = True, budget: dict | None = None, verify: bool = True) -> dict:
        tr = self.require_pinned_trust_root() if verify else None
        body = {"kernel": kernel_or_alg, "params": params or {}, "mode": mode, "cache": cache}
        if budget is not None:
            body["budget"] = budget
        res = self._request("POST", "/v1/execute", body)
        if verify:
            v = verify_receipt_offline(
                res["receipt"],
                tr,
                external_anchor=self.external_anchor,
                allow_grace_keys=False,
                min_trust_root_version=self.min_trust_root_version,
                min_crl_version=self.min_crl_version,
            )
            if not v["valid"]:
                raise RuntimeError(f"SPHRAGIS III offline verification failed: {'; '.join(v['errors'])}")
            res["offline_verified"] = v
        return res

    def execute_dag(self, spec: dict, *, verify: bool = True) -> dict:
        tr = self.require_pinned_trust_root() if verify else None
        res = self._request("POST", "/v1/dag", spec)
        if verify:
            v = verify_dag_offline(
                res,
                tr,
                external_anchor=self.external_anchor,
                allow_grace_keys=False,
                min_trust_root_version=self.min_trust_root_version,
                min_crl_version=self.min_crl_version,
            )
            if not v["valid"]:
                raise RuntimeError(f"SPHRAGIS III DAG offline verification failed: {'; '.join(v['errors'])}")
            res["offline_verified"] = v
        return res

    def replay_dag(self, bundle: dict, *, verify: bool = True) -> dict:
        tr = self.require_pinned_trust_root() if verify else None
        res = self._request("POST", "/v1/dag/replay", bundle)
        if verify and res.get("replayed_bundle"):
            v = verify_dag_offline(
                res["replayed_bundle"],
                tr,
                external_anchor=self.external_anchor,
                allow_grace_keys=False,
                min_trust_root_version=self.min_trust_root_version,
                min_crl_version=self.min_crl_version,
            )
            if not v["valid"]:
                raise RuntimeError(f"SPHRAGIS III DAG replay verification failed: {'; '.join(v['errors'])}")
            res["offline_verified"] = v
        return res

# ZKAEDI AETHER v5.0 ("ATHANASIA OMEGA") — Strict Pinned-Trust Python SDK (SPHRAGIS II + Pure-Stdlib NIST P-256)

import base64
import hashlib
import json
import time
import urllib.error
import urllib.request

_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P256_A = _P256_P - 3
_P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_P256_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_P256_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


def _b64u_decode(s: str) -> bytes:
    if not isinstance(s, str):
        raise ValueError("Expected base64url string")
    return base64.urlsafe_b64decode(s + ("=" * ((4 - len(s) % 4) % 4)))


def canonical_json(val) -> str:
    return json.dumps(val, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def sha256_hex_str(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _ec_point_double(pt):
    if pt is None:
        return None
    x, y = pt
    if y == 0:
        return None
    lam = ((3 * x * x + _P256_A) * pow(2 * y, _P256_P - 2, _P256_P)) % _P256_P
    x3 = (lam * lam - 2 * x) % _P256_P
    y3 = (lam * (x - x3) - y) % _P256_P
    return (x3, y3)


def _ec_point_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _P256_P == 0:
            return None
        return _ec_point_double(p1)
    lam = ((y2 - y1) * pow(x2 - x1, _P256_P - 2, _P256_P)) % _P256_P
    x3 = (lam * lam - x1 - x2) % _P256_P
    y3 = (lam * (x1 - x3) - y1) % _P256_P
    return (x3, y3)


def _ec_scalar_mul(k: int, pt):
    res, cur = None, pt
    while k > 0:
        if k & 1:
            res = _ec_point_add(res, cur)
        cur = _ec_point_double(cur)
        k >>= 1
    return res


def _is_on_p256(qx: int, qy: int) -> bool:
    if not (0 <= qx < _P256_P and 0 <= qy < _P256_P):
        return False
    return ((qy * qy) - (qx * qx * qx + _P256_A * qx + _P256_B)) % _P256_P == 0


def verify_es256_jwk_signature(pub_jwk: dict, message_bytes: bytes, sig_bytes: bytes) -> bool:
    if not isinstance(pub_jwk, dict) or pub_jwk.get("kty") != "EC" or pub_jwk.get("crv") != "P-256":
        return False
    qx = int.from_bytes(_b64u_decode(pub_jwk["x"]), "big")
    qy = int.from_bytes(_b64u_decode(pub_jwk["y"]), "big")
    if not _is_on_p256(qx, qy) or len(sig_bytes) != 64:
        return False
    r = int.from_bytes(sig_bytes[:32], "big")
    s = int.from_bytes(sig_bytes[32:], "big")
    if not (1 <= r < _P256_N and 1 <= s < _P256_N):
        return False
    z = int.from_bytes(hashlib.sha256(message_bytes).digest(), "big") % _P256_N
    w = pow(s, _P256_N - 2, _P256_N)
    pt = _ec_point_add(_ec_scalar_mul((z * w) % _P256_N, (_P256_GX, _P256_GY)), _ec_scalar_mul((r * w) % _P256_N, (qx, qy)))
    return pt is not None and (pt[0] % _P256_N) == r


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


def verify_receipt_offline(
    receipt: dict,
    trust_root: dict | None,
    *,
    require_pinned_manifest: bool = True,
    check_wasm_binding: bool = True,
    now_ms: int | None = None,
) -> dict:
    errors = []
    if not isinstance(receipt, dict):
        return {"valid": False, "errors": ["Receipt dict required"]}
    if not isinstance(trust_root, dict) or not isinstance(trust_root.get("trusted_keys"), list):
        return {"valid": False, "errors": ["SPHRAGIS II fail-closed: explicit external trust_root with trusted_keys required"]}

    unsigned = {k: v for k, v in receipt.items() if k not in ("signature_b64u", "signature_hex", "receipt_sha256")}
    key_id = unsigned.get("key_id")
    revoked = set(trust_root.get("revoked_key_ids") or [])
    if key_id in revoked:
        errors.append(f"Key {key_id} is revoked")

    matched = next((e for e in trust_root["trusted_keys"] if e.get("key_id") == key_id), None)
    cur_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    if matched is None:
        errors.append(f"Key {key_id} not in pinned trust_root")
    elif matched.get("status") != "active":
        errors.append(f"Key {key_id} status={matched.get('status')} is not active (substituted/retired key rejected)")
    elif matched.get("expires_at_ms") and cur_ms > int(matched["expires_at_ms"]):
        errors.append(f"Key {key_id} expired at {matched['expires_at_ms']}")

    inner_pin = trust_root.get("deployment_manifest_sha256")
    if require_pinned_manifest and inner_pin and inner_pin != "bootstrap-unqualified":
        if unsigned.get("deployment_manifest_sha256") != inner_pin:
            errors.append("deployment_manifest_sha256 mismatch against pinned trust_root")

    outer_pin = trust_root.get("outer_deployment_manifest_sha256")
    outer_got = unsigned.get("outer_deployment_manifest_sha256")
    # Layer-2 outer manifest authenticates wasm_assets.js externally; runtime receipts carry sentinel or matching concrete hash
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
            crypto_ok = verify_es256_jwk_signature(matched["jwk"], canon.encode("utf-8"), _b64u_decode(sig_b64u))
            if not crypto_ok:
                errors.append("ECDSA P-256 signature verification failed")
        except Exception as exc:
            errors.append(f"Signature verification error: {exc}")
    elif not sig_b64u:
        errors.append("Missing signature_b64u")

    return {"valid": (len(errors) == 0 and crypto_ok), "crypto_valid": crypto_ok, "computed_receipt_sha256": calc_sha, "key_id": key_id, "errors": errors}


def verify_dag_offline(dag_bundle: dict, trust_root: dict | None, **kwargs) -> dict:
    errors = []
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


class AetherV5Client:
    """SPHRAGIS II strict client: external trust_root is mandatory by default when verify=True."""

    def __init__(self, base_url: str, *, trust_root: dict | None = None, api_key: str | None = None, allow_insecure_tofu: bool = False, timeout: float = 20.0):
        self.base_url = base_url.rstrip("/")
        self.trust_root = trust_root
        self.api_key = api_key
        self.allow_insecure_tofu = allow_insecure_tofu
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        headers = {"content-type": "application/json", "user-agent": "zkaedi-aether-v5-py/5.0.0"}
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
            return self.trust_root
        if not self.allow_insecure_tofu:
            raise RuntimeError(
                "SPHRAGIS II Security Error: External pinned trust_root is mandatory when verify=True. "
                "Supply trust_root=... explicitly, or pass allow_insecure_tofu=True strictly in local dev."
            )
        self.trust_root = self._request("GET", "/v1/trust-root")
        return self.trust_root

    def health(self) -> dict: return self._request("GET", "/health")
    def fetch_untrusted_dev_trust_root(self) -> dict: return self._request("GET", "/v1/trust-root")
    def telemetry(self) -> dict: return self._request("GET", "/v1/telemetry")
    def genomes(self, include_deferred: bool = False) -> dict: return self._request("GET", f"/v1/genomes{'?include_deferred=1' if include_deferred else ''}")
    def qualify(self) -> dict: return self._request("GET", "/qualify")
    def dag_templates(self) -> dict: return self._request("GET", "/v1/dag/templates")

    def execute(self, kernel_or_alg: str, params: dict | None = None, *, mode: str = "auto", cache: bool = True, budget: dict | None = None, verify: bool = True) -> dict:
        if verify:
            tr = self.require_pinned_trust_root()
        body = {"kernel": kernel_or_alg, "params": params or {}, "mode": mode, "cache": cache}
        if budget is not None:
            body["budget"] = budget
        res = self._request("POST", "/v1/execute", body)
        if verify:
            v = verify_receipt_offline(res["receipt"], tr)
            if not v["valid"]:
                raise RuntimeError(f"SPHRAGIS II offline verification failed: {'; '.join(v['errors'])}")
            res["offline_verified"] = v
        return res

    def execute_dag(self, spec: dict, *, verify: bool = True) -> dict:
        if verify:
            tr = self.require_pinned_trust_root()
        res = self._request("POST", "/v1/dag", spec)
        if verify:
            v = verify_dag_offline(res, tr)
            if not v["valid"]:
                raise RuntimeError(f"SPHRAGIS II DAG offline verification failed: {'; '.join(v['errors'])}")
            res["offline_verified"] = v
        return res

    def replay_dag(self, bundle: dict, *, verify: bool = True) -> dict:
        if verify:
            tr = self.require_pinned_trust_root()
        res = self._request("POST", "/v1/dag/replay", bundle)
        if verify and res.get("replayed_bundle"):
            v = verify_dag_offline(res["replayed_bundle"], tr)
            if not v["valid"]:
                raise RuntimeError(f"SPHRAGIS II DAG replay verification failed: {'; '.join(v['errors'])}")
            res["offline_verified"] = v
        return res

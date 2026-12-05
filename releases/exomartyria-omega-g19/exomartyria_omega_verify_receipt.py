#!/usr/bin/env python3
"""
Standalone, Zero-Assert Fail-Closed Receipt Validator & Sign Helper for
EXOMARTYRIA OMEGA (ZKAEDI AETHER v6.3.0 ANEXELEGKTOS OMEGA — G19).

Rules enforced:
  - ZCC-EF-0: Independent verification authority; zero self-certification.
  - ZCC-EF-7: Bound evidence classification & chronological tier assignment.
  - Zero AST `assert` statements (`python3 -O -B` safe).
  - Zero repository imports; relies solely on Python 3.12+ stdlib + Node.js crypto.
"""

from __future__ import annotations

import argparse
import ast
import base64
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

PINNED_TARGET: dict[str, Any] = {
    "commit_sha": "6db9916180dd9b3f565112c5622ca599a622ba28",
    "branch": "aether/v6.3.0-anexelegktos",
    "archive_name": "ZKAEDI_AETHER_V6_3_ANEXELEGKTOS.zip",
    "archive_bytes": 7209927,
    "archive_sha256": "51bb863e49fea0ddc70195659588b9432733262f754138abc840f74788d4b5ba",
    "archive_entry_count": 413,
    "verifier_sha256": "c7103e76f04967abc0bf5cdde0e1f593a62569e2bab39f06cbdb0cce60bf632a",
    "post_ci_receipt_sha256": "d1191533a25936905f3fdf876b2b4e159ecea38180380d5ae9bda9c8cdc33000",
    "compiler_closure_sha256": "750b05b43cb0623e2eca0e7e13d45e5d50196e445df5f9766a77ed8a69adc1db",
    "ddc_raw_assembly_sha256": "5489e5e852178cda3826295260fae0bb36b94c07eb80f229333284a30e52fee2",
}

REQUIRED_CHECKLIST_STEPS: tuple[str, ...] = (
    "step_01_pin_commit",
    "step_02_verify_zip_digest",
    "step_03_provision_fourth_env",
    "step_04_authenticate_archive_413",
    "step_05_verify_sigs_and_provenance",
    "step_06_offline_compiler_reconstruct",
    "step_07_stage2_stage3_identity",
    "step_08_standalone_formal_diff_adv",
    "step_09_record_aporia_vii",
    "step_10_signed_receipt",
)

DOMAIN_STRING = "ZKAEDI-EXOMARTYRIA-OMEGA-G19-V1"
DOMAIN_PREFIX = b"ZKAEDI-EXOMARTYRIA-OMEGA-G19-V1\n"
SIG_SCHEMA = "ZKAEDI_EXOMARTYRIA_OMEGA_DETACHED_SIG_V1"
RECEIPT_SCHEMA = "ZKAEDI_EXOMARTYRIA_OMEGA_G19_RECEIPT_V1"
ALLOWED_STEP_STATUSES = frozenset(
    {"PASS", "FAIL", "DISCREPANCY_RECORDED", "INCONCLUSIVE", "NOT_EXECUTED"}
)
ALLOWED_G19_VERDICTS = frozenset(
    {
        "PASS",
        "FAIL",
        "DISCREPANCY_RECORDED",
        "INCONCLUSIVE",
        "NOT_EXECUTED_AWAITING_THIRD_PARTY",
    }
)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
B64U_CHARS_RE = re.compile(r"^[A-Za-z0-9_-]+$")
UTC_TS_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")

P256_SPKI_PREFIX = bytes.fromhex(
    "3059301306072a8648ce3d020106082a8648ce3d03010703420004"
)

NODE_HELPER_JS = r"""
const fs = require('fs');
const crypto = require('crypto');
const raw = fs.readFileSync(0, 'utf8');
const req = JSON.parse(raw);

if (req.op === 'inspect_pub') {
  const pub = crypto.createPublicKey(req.pem);
  const der = pub.export({ type: 'spki', format: 'der' });
  const jwk = pub.export({ format: 'jwk' });
  process.stdout.write(JSON.stringify({
    asymmetricKeyType: pub.asymmetricKeyType || null,
    asymmetricKeyDetails: pub.asymmetricKeyDetails || {},
    spki_sha256: crypto.createHash('sha256').update(der).digest('hex'),
    jwk: { kty: jwk.kty || null, crv: jwk.crv || null, x: jwk.x || null, y: jwk.y || null }
  }));
} else if (req.op === 'verify') {
  const pub = crypto.createPublicKey(req.pem);
  const der = pub.export({ type: 'spki', format: 'der' });
  const jwk = pub.export({ format: 'jwk' });
  const msg = Buffer.from(req.msg_b64, 'base64');
  const sig = Buffer.from(req.sig_b64, 'base64');
  let ok = false;
  if (req.algorithm === 'ED25519') {
    if (pub.asymmetricKeyType !== 'ed25519') {
      throw new Error('key type mismatch for ED25519');
    }
    ok = crypto.verify(null, msg, pub, sig);
  } else if (req.algorithm === 'ES256') {
    if (pub.asymmetricKeyType !== 'ec' || (pub.asymmetricKeyDetails || {}).namedCurve !== 'prime256v1') {
      throw new Error('key type mismatch for ES256');
    }
    ok = crypto.verify('sha256', msg, { key: pub, dsaEncoding: 'ieee-p1363' }, sig);
  } else {
    throw new Error('unsupported algorithm');
  }
  process.stdout.write(JSON.stringify({
    verified: Boolean(ok),
    asymmetricKeyType: pub.asymmetricKeyType || null,
    asymmetricKeyDetails: pub.asymmetricKeyDetails || {},
    spki_sha256: crypto.createHash('sha256').update(der).digest('hex'),
    jwk: { kty: jwk.kty || null, crv: jwk.crv || null, x: jwk.x || null, y: jwk.y || null }
  }));
} else if (req.op === 'sign') {
  const priv = crypto.createPrivateKey(req.pem);
  const pub = crypto.createPublicKey(priv);
  const der = pub.export({ type: 'spki', format: 'der' });
  const msg = Buffer.from(req.msg_b64, 'base64');
  let sig;
  if (req.algorithm === 'ED25519') {
    sig = crypto.sign(null, msg, priv);
  } else if (req.algorithm === 'ES256') {
    sig = crypto.sign('sha256', msg, { key: priv, dsaEncoding: 'ieee-p1363' });
  } else {
    throw new Error('unsupported algorithm');
  }
  process.stdout.write(JSON.stringify({
    spki_sha256: crypto.createHash('sha256').update(der).digest('hex'),
    sig_b64: sig.toString('base64')
  }));
} else if (req.op === 'keygen_selftest') {
  const kpEd = crypto.generateKeyPairSync('ed25519', {
    publicKeyEncoding: { type: 'spki', format: 'pem' },
    privateKeyEncoding: { type: 'pkcs8', format: 'pem' }
  });
  const kpEc = crypto.generateKeyPairSync('ec', {
    namedCurve: 'prime256v1',
    publicKeyEncoding: { type: 'spki', format: 'pem' },
    privateKeyEncoding: { type: 'pkcs8', format: 'pem' }
  });
  process.stdout.write(JSON.stringify({ ed25519: kpEd, es256: kpEc }));
} else {
  throw new Error('unknown op');
}
"""


class ValidationFailure(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def find_node_binary() -> str:
    candidates: list[str] = []
    which_node = shutil.which("node")
    if which_node:
        candidates.append(which_node)
    candidates.extend(
        [
            r"C:\Program Files\nodejs\node.exe",
            os.path.expanduser("~/.local/bin/node"),
            "/usr/local/bin/node",
            "/usr/bin/node",
        ]
    )
    for cand in candidates:
        if cand and pathlib.Path(cand).is_file():
            return cand
    raise ValidationFailure(
        "ERR_PREREQUISITE_MISSING", "Node.js binary (>= 24.8.0) not found on host"
    )


def run_node_crypto(payload: dict[str, Any]) -> dict[str, Any]:
    node_bin = find_node_binary()
    proc = subprocess.run(
        [node_bin, "-e", NODE_HELPER_JS],
        input=json.dumps(payload, ensure_ascii=True).encode("utf-8"),
        capture_output=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        err_txt = proc.stderr.decode("utf-8", errors="replace").strip()
        raise ValidationFailure(
            "ERR_CRYPTO_BACKEND",
            f"Node.js crypto backend failed (rc={proc.returncode}): {err_txt}",
        )
    try:
        out = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:
        raise ValidationFailure("ERR_CRYPTO_BACKEND", f"Malformed crypto response: {exc}") from exc
    if not isinstance(out, dict):
        raise ValidationFailure("ERR_CRYPTO_BACKEND", "Crypto backend output must be JSON object")
    return out


def strict_json_loads(raw_text: str, label: str) -> Any:
    def _no_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValidationFailure("ERR_JSON_DUPLICATE_KEY", f"{label}: duplicate key {k!r}")
            obj[k] = v
        return obj

    def _reject_const(val: str) -> Any:
        raise ValidationFailure("ERR_JSON_NON_FINITE", f"{label}: non-finite constant {val!r}")

    def _parse_float(val: str) -> float:
        f = float(val)
        if not (f == f and abs(f) != float("inf")):
            raise ValidationFailure("ERR_JSON_NON_FINITE", f"{label}: float overflow {val!r}")
        return f

    try:
        return json.loads(
            raw_text,
            object_pairs_hook=_no_dups,
            parse_constant=_reject_const,
            parse_float=_parse_float,
        )
    except ValidationFailure:
        raise
    except Exception as exc:
        raise ValidationFailure("ERR_JSON_PARSE", f"{label}: invalid JSON: {exc}") from exc


def canon_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def strict_hex(value: Any, label: str) -> str:
    if not isinstance(value, str) or not HEX64_RE.match(value):
        raise ValidationFailure("ERR_HEX_INVALID", f"{label}: expected 64-char lowercase hex")
    return value


def strict_b64u_decode(value: Any, label: str, expected_len: int | None = None) -> bytes:
    if not isinstance(value, str) or not value or not B64U_CHARS_RE.match(value):
        raise ValidationFailure("ERR_NONCANONICAL_B64U", f"{label}: invalid base64url characters")
    if len(value) % 4 == 1:
        raise ValidationFailure("ERR_NONCANONICAL_B64U", f"{label}: impossible base64url length")
    padded = value + ("=" * ((-len(value)) % 4))
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception as exc:
        raise ValidationFailure("ERR_NONCANONICAL_B64U", f"{label}: decode error: {exc}") from exc
    reencoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    if reencoded != value:
        raise ValidationFailure(
            "ERR_NONCANONICAL_B64U",
            f"{label}: non-canonical trailing pad bits in base64url encoding",
        )
    if expected_len is not None and len(raw) != expected_len:
        raise ValidationFailure(
            "ERR_LENGTH_MISMATCH",
            f"{label}: expected {expected_len} decoded bytes, got {len(raw)}",
        )
    return raw


def parse_utc_iso8601(value: Any, label: str) -> datetime.datetime:
    if not isinstance(value, str) or not UTC_TS_RE.match(value):
        raise ValidationFailure("ERR_TIMELINE_INVALID", f"{label}: expected YYYY-MM-DDTHH:MM:SSZ")
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc
        )
    except ValueError as exc:
        raise ValidationFailure("ERR_TIMELINE_INVALID", f"{label}: invalid calendar timestamp: {exc}") from exc


def extract_author_key_identities(
    anchor_obj: dict[str, Any],
) -> tuple[set[str], set[tuple[str, str]], set[str]]:
    roots = anchor_obj.get("roots")
    if not isinstance(roots, dict) or not roots:
        raise ValidationFailure("ERR_AUTHOR_ANCHOR_INVALID", "author anchor missing 'roots' mapping")
    blocked_spki_sha256: set[str] = set()
    blocked_ec_xy: set[tuple[str, str]] = set()
    blocked_mldsa_sha256: set[str] = set()
    for root_id, root_entry in roots.items():
        if not isinstance(root_entry, dict):
            raise ValidationFailure("ERR_AUTHOR_ANCHOR_INVALID", f"invalid root entry {root_id!r}")
        jwk = root_entry.get("es256_public_jwk")
        if not isinstance(jwk, dict):
            raise ValidationFailure("ERR_AUTHOR_ANCHOR_INVALID", f"{root_id}: missing es256_public_jwk")
        x_b64u = jwk.get("x")
        y_b64u = jwk.get("y")
        x_bytes = strict_b64u_decode(x_b64u, f"{root_id}.es256_public_jwk.x", expected_len=32)
        y_bytes = strict_b64u_decode(y_b64u, f"{root_id}.es256_public_jwk.y", expected_len=32)
        spki_der = P256_SPKI_PREFIX + x_bytes + y_bytes
        blocked_spki_sha256.add(hashlib.sha256(spki_der).hexdigest())
        blocked_ec_xy.add((str(x_b64u), str(y_b64u)))
        mldsa_sha = root_entry.get("mldsa65_pk_sha256")
        if isinstance(mldsa_sha, str) and HEX64_RE.match(mldsa_sha):
            blocked_mldsa_sha256.add(mldsa_sha)
    return blocked_spki_sha256, blocked_ec_xy, blocked_mldsa_sha256


def p256_jwk_to_spki_pem(x_b64u: str, y_b64u: str) -> str:
    x_bytes = strict_b64u_decode(x_b64u, "jwk.x", expected_len=32)
    y_bytes = strict_b64u_decode(y_b64u, "jwk.y", expected_len=32)
    der = P256_SPKI_PREFIX + x_bytes + y_bytes
    b64 = base64.encodebytes(der).decode("ascii").strip()
    return f"-----BEGIN PUBLIC KEY-----\n{b64}\n-----END PUBLIC KEY-----\n"


def check_exact_keys(obj: Any, expected: set[str], label: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"{label}: must be a JSON object")
    actual = set(obj.keys())
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise ValidationFailure(
            "ERR_SCHEMA_VIOLATION",
            f"{label}: key mismatch (missing={missing}, unexpected={extra})",
        )
    return obj


def validate_receipt_and_signature(
    receipt_obj: Any,
    sig_obj: Any,
    operator_pubkey_pem: str,
    author_anchor_obj: dict[str, Any],
) -> dict[str, Any]:
    top_keys = {
        "schema",
        "version",
        "codename",
        "authority",
        "governing_rule_version",
        "evidence_tier_assigned_at",
        "executed_at_utc",
        "target",
        "operator",
        "environment",
        "checklist",
        "aporia_vii",
        "verdicts",
    }
    r = check_exact_keys(receipt_obj, top_keys, "receipt")

    if r["schema"] != RECEIPT_SCHEMA:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"bad schema {r['schema']!r}")
    if r["version"] != "6.3.0" or r["codename"] != "ANEXELEGKTOS-OMEGA":
        raise ValidationFailure("ERR_TARGET_MISMATCH", "version/codename mismatch")
    if r["authority"] != "EXOMARTYRIA_OMEGA" or r["governing_rule_version"] != "ZCC-EF-7 1.0.0":
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", "authority/governing_rule_version mismatch")

    assigned_dt = parse_utc_iso8601(r["evidence_tier_assigned_at"], "evidence_tier_assigned_at")
    executed_dt = parse_utc_iso8601(r["executed_at_utc"], "executed_at_utc")
    if assigned_dt > executed_dt:
        raise ValidationFailure(
            "ERR_TIMELINE_INVALID",
            "ZCC-EF-7 s5 violation: evidence_tier_assigned_at must predate or equal executed_at_utc",
        )

    target = check_exact_keys(r["target"], set(PINNED_TARGET.keys()), "receipt.target")
    for k, expected_val in PINNED_TARGET.items():
        if type(target[k]) is not type(expected_val) or target[k] != expected_val:
            raise ValidationFailure(
                "ERR_TARGET_MISMATCH",
                f"target.{k}: expected {expected_val!r}, got {target[k]!r}",
            )

    operator = check_exact_keys(
        r["operator"],
        {
            "operator_authority_id",
            "operator_key_algorithm",
            "operator_public_key_sha256",
            "independence_declaration",
        },
        "receipt.operator",
    )
    auth_id = operator["operator_authority_id"]
    if not isinstance(auth_id, str) or len(auth_id.strip()) < 3 or len(auth_id) > 128:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", "invalid operator_authority_id")
    alg = operator["operator_key_algorithm"]
    if alg not in ("ED25519", "ES256"):
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"unsupported operator_key_algorithm {alg!r}")
    op_pub_sha = strict_hex(operator["operator_public_key_sha256"], "operator.operator_public_key_sha256")

    indep = check_exact_keys(
        operator["independence_declaration"],
        {
            "author_workstation_used",
            "author_private_keys_used",
            "author_working_dir_used",
            "fourth_independent_environment",
        },
        "receipt.operator.independence_declaration",
    )
    if (
        indep["author_workstation_used"] is not False
        or indep["author_private_keys_used"] is not False
        or indep["author_working_dir_used"] is not False
        or indep["fourth_independent_environment"] is not True
    ):
        raise ValidationFailure(
            "ERR_INDEPENDENCE_VIOLATED",
            "independence_declaration must attest non-author workstation/keys/cwd and 4th env",
        )

    env = check_exact_keys(
        r["environment"],
        {
            "os",
            "kernel",
            "arch",
            "python_version",
            "node_version",
            "z3_version",
            "gcc_version",
            "clang_version",
            "network_isolated_anastasis",
        },
        "receipt.environment",
    )
    for k in (
        "os",
        "kernel",
        "arch",
        "python_version",
        "node_version",
        "z3_version",
        "gcc_version",
        "clang_version",
    ):
        if not isinstance(env[k], str) or not env[k].strip():
            raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"environment.{k} must be non-empty string")
    if type(env["network_isolated_anastasis"]) is not bool:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", "environment.network_isolated_anastasis must be bool")

    checklist = check_exact_keys(r["checklist"], set(REQUIRED_CHECKLIST_STEPS), "receipt.checklist")
    step_keys = {"status", "command", "observed_value", "exit_code", "evidence_class"}
    failed_steps: list[str] = []
    for step_name in REQUIRED_CHECKLIST_STEPS:
        entry = check_exact_keys(checklist[step_name], step_keys, f"receipt.checklist.{step_name}")
        if entry["status"] not in ALLOWED_STEP_STATUSES:
            raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"{step_name}: invalid status {entry['status']!r}")
        if not isinstance(entry["command"], str) or not entry["command"].strip():
            raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"{step_name}: empty command")
        if not isinstance(entry["observed_value"], str) or not entry["observed_value"].strip():
            raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"{step_name}: empty observed_value")
        if type(entry["exit_code"]) is not int:
            raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"{step_name}: exit_code must be int")
        if entry["evidence_class"] != "OBSERVED":
            raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"{step_name}: evidence_class must be OBSERVED")
        if entry["status"] != "PASS" or entry["exit_code"] != 0:
            failed_steps.append(step_name)

    aporia = check_exact_keys(
        r["aporia_vii"],
        {"discrepancy_log_sha256", "blocking_discrepancy_count", "discrepancy_ids"},
        "receipt.aporia_vii",
    )
    strict_hex(aporia["discrepancy_log_sha256"], "aporia_vii.discrepancy_log_sha256")
    if type(aporia["blocking_discrepancy_count"]) is not int or aporia["blocking_discrepancy_count"] < 0:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", "invalid blocking_discrepancy_count")
    if not isinstance(aporia["discrepancy_ids"], list) or not all(
        isinstance(x, str) and x.strip() for x in aporia["discrepancy_ids"]
    ):
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", "invalid discrepancy_ids list")

    verdicts = check_exact_keys(
        r["verdicts"],
        {"g01_to_g18_preserved", "g19_verdict", "g20_verdict"},
        "receipt.verdicts",
    )
    if verdicts["g01_to_g18_preserved"] is not True:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", "g01_to_g18_preserved must be true")
    if verdicts["g19_verdict"] not in ALLOWED_G19_VERDICTS:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"invalid g19_verdict {verdicts['g19_verdict']!r}")
    if verdicts["g20_verdict"] != "BLOCKED_WITHHELD_RELEASE_AUTHORIZATION":
        raise ValidationFailure(
            "ERR_POLICY_PROMOTION_FORBIDDEN",
            "G20 must remain BLOCKED_WITHHELD_RELEASE_AUTHORIZATION",
        )

    blocked_spki, blocked_xy, blocked_mldsa = extract_author_key_identities(author_anchor_obj)
    pub_info = run_node_crypto({"op": "inspect_pub", "pem": operator_pubkey_pem})
    actual_spki_sha = strict_hex(pub_info.get("spki_sha256"), "inspected_pubkey.spki_sha256")
    jwk = pub_info.get("jwk") or {}
    xy_pair = (str(jwk.get("x") or ""), str(jwk.get("y") or ""))

    if actual_spki_sha in blocked_spki or xy_pair in blocked_xy or actual_spki_sha in blocked_mldsa:
        raise ValidationFailure(
            "ERR_SELF_CERTIFICATION_AUTHOR_KEY",
            "Supplied operator public key matches an author qualification root key (ZCC-EF-0 anti-self-certification)",
        )

    if op_pub_sha != actual_spki_sha:
        raise ValidationFailure(
            "ERR_PUBKEY_DIGEST_MISMATCH",
            f"receipt operator_public_key_sha256 {op_pub_sha} != {actual_spki_sha}",
        )

    sig = check_exact_keys(
        sig_obj,
        {
            "schema",
            "algorithm",
            "domain",
            "payload_sha256",
            "operator_public_key_sha256",
            "signature_b64u",
        },
        "detached_sig",
    )
    if sig["schema"] != SIG_SCHEMA:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"bad sig schema {sig['schema']!r}")
    if sig["domain"] != DOMAIN_STRING:
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"bad sig domain {sig['domain']!r}")
    if sig["algorithm"] != alg:
        raise ValidationFailure("ERR_SIGNATURE_INVALID", f"sig algorithm {sig['algorithm']} != receipt {alg}")
    if strict_hex(sig["operator_public_key_sha256"], "sig.operator_public_key_sha256") != actual_spki_sha:
        raise ValidationFailure("ERR_PUBKEY_DIGEST_MISMATCH", "sig operator_public_key_sha256 mismatch")

    payload_raw = canon_bytes(r)
    payload_digest = hashlib.sha256(payload_raw).hexdigest()
    sig_payload_digest = strict_hex(sig["payload_sha256"], "sig.payload_sha256")
    if sig_payload_digest != payload_digest:
        raise ValidationFailure(
            "ERR_PAYLOAD_DIGEST_MISMATCH",
            f"sig payload_sha256 {sig_payload_digest} != receipt canon sha256 {payload_digest}",
        )

    sig_bytes = strict_b64u_decode(sig["signature_b64u"], "sig.signature_b64u", expected_len=64)
    ver_res = run_node_crypto(
        {
            "op": "verify",
            "algorithm": alg,
            "pem": operator_pubkey_pem,
            "msg_b64": base64.b64encode(DOMAIN_PREFIX + payload_raw).decode("ascii"),
            "sig_b64": base64.b64encode(sig_bytes).decode("ascii"),
        }
    )
    if ver_res.get("verified") is not True:
        raise ValidationFailure("ERR_SIGNATURE_INVALID", f"{alg} detached signature verification failed")

    if verdicts["g19_verdict"] != "PASS":
        raise ValidationFailure(
            "ERR_G19_NOT_PASS",
            f"Receipt declares g19_verdict={verdicts['g19_verdict']} (cannot validate G19 PASS)",
        )
    if failed_steps:
        raise ValidationFailure(
            "ERR_CHECKLIST_STEP_FAILED",
            f"Incomplete/failed steps for PASS verdict: {failed_steps}",
        )
    if aporia["blocking_discrepancy_count"] > 0:
        raise ValidationFailure(
            "ERR_BLOCKING_DISCREPANCIES",
            f"blocking_discrepancy_count={aporia['blocking_discrepancy_count']} blocks G19 PASS",
        )
    if env["network_isolated_anastasis"] is not True:
        raise ValidationFailure(
            "ERR_NETWORK_ISOLATION_NOT_ATTESTED",
            "network_isolated_anastasis must be true for offline reconstruction PASS",
        )

    return {
        "VERDICT": "PASS",
        "g19_receipt_verified": True,
        "operator_authority_id": auth_id,
        "operator_key_algorithm": alg,
        "operator_public_key_sha256": actual_spki_sha,
        "payload_sha256": payload_digest,
        "commit_sha": target["commit_sha"],
        "archive_sha256": target["archive_sha256"],
        "g20_verdict": verdicts["g20_verdict"],
    }


def sign_receipt_detached(
    receipt_path: pathlib.Path,
    privkey_path: pathlib.Path,
    algorithm: str,
    out_sig_path: pathlib.Path,
) -> dict[str, Any]:
    if algorithm not in ("ED25519", "ES256"):
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", f"unsupported algorithm {algorithm!r}")
    receipt_obj = strict_json_loads(receipt_path.read_text(encoding="utf-8"), str(receipt_path))
    if not isinstance(receipt_obj, dict):
        raise ValidationFailure("ERR_SCHEMA_VIOLATION", "receipt must be JSON object")
    priv_pem = privkey_path.read_text(encoding="utf-8")
    payload_raw = canon_bytes(receipt_obj)
    payload_digest = hashlib.sha256(payload_raw).hexdigest()
    res = run_node_crypto(
        {
            "op": "sign",
            "algorithm": algorithm,
            "pem": priv_pem,
            "msg_b64": base64.b64encode(DOMAIN_PREFIX + payload_raw).decode("ascii"),
        }
    )
    sig_raw = base64.b64decode(res["sig_b64"])
    sig_b64u = base64.urlsafe_b64encode(sig_raw).decode("ascii").rstrip("=")
    detached = {
        "schema": SIG_SCHEMA,
        "algorithm": algorithm,
        "domain": DOMAIN_STRING,
        "payload_sha256": payload_digest,
        "operator_public_key_sha256": strict_hex(res["spki_sha256"], "spki_sha256"),
        "signature_b64u": sig_b64u,
    }
    out_sig_path.write_text(json.dumps(detached, indent=2) + "\n", encoding="utf-8")
    return detached


def build_synthetic_receipt(pub_sha256: str, algorithm: str) -> dict[str, Any]:
    steps: dict[str, Any] = {}
    for s in REQUIRED_CHECKLIST_STEPS:
        steps[s] = {
            "status": "PASS",
            "command": f"synthetic selftest command for {s}",
            "observed_value": f"SYNTHETIC_SELFTEST_FIXTURE_NOT_G19_EVIDENCE:{s}",
            "exit_code": 0,
            "evidence_class": "OBSERVED",
        }
    return {
        "schema": RECEIPT_SCHEMA,
        "version": "6.3.0",
        "codename": "ANEXELEGKTOS-OMEGA",
        "authority": "EXOMARTYRIA_OMEGA",
        "governing_rule_version": "ZCC-EF-7 1.0.0",
        "evidence_tier_assigned_at": "2026-12-05T12:00:00Z",
        "executed_at_utc": "2026-12-05T12:15:00Z",
        "target": dict(PINNED_TARGET),
        "operator": {
            "operator_authority_id": "SYNTHETIC_SELFTEST_FIXTURE_NOT_G19_EVIDENCE",
            "operator_key_algorithm": algorithm,
            "operator_public_key_sha256": pub_sha256,
            "independence_declaration": {
                "author_workstation_used": False,
                "author_private_keys_used": False,
                "author_working_dir_used": False,
                "fourth_independent_environment": True,
            },
        },
        "environment": {
            "os": "SyntheticTestOS",
            "kernel": "0.0.0-selftest",
            "arch": "x86_64",
            "python_version": "3.12.0",
            "node_version": "v24.8.0",
            "z3_version": "4.13.3",
            "gcc_version": "13.3.0",
            "clang_version": "18.1.3",
            "network_isolated_anastasis": True,
        },
        "checklist": steps,
        "aporia_vii": {
            "discrepancy_log_sha256": "0" * 64,
            "blocking_discrepancy_count": 0,
            "discrepancy_ids": ["APORIA-VII-001"],
        },
        "verdicts": {
            "g01_to_g18_preserved": True,
            "g19_verdict": "PASS",
            "g20_verdict": "BLOCKED_WITHHELD_RELEASE_AUTHORIZATION",
        },
    }


def make_sig_for_receipt(
    receipt_obj: dict[str, Any], priv_pem: str, algorithm: str
) -> tuple[dict[str, Any], str]:
    payload_raw = canon_bytes(receipt_obj)
    res = run_node_crypto(
        {
            "op": "sign",
            "algorithm": algorithm,
            "pem": priv_pem,
            "msg_b64": base64.b64encode(DOMAIN_PREFIX + payload_raw).decode("ascii"),
        }
    )
    sig_raw = base64.b64decode(res["sig_b64"])
    sig_b64u = base64.urlsafe_b64encode(sig_raw).decode("ascii").rstrip("=")
    sig_obj = {
        "schema": SIG_SCHEMA,
        "algorithm": algorithm,
        "domain": DOMAIN_STRING,
        "payload_sha256": hashlib.sha256(payload_raw).hexdigest(),
        "operator_public_key_sha256": res["spki_sha256"],
        "signature_b64u": sig_b64u,
    }
    return sig_obj, str(res["spki_sha256"])


def check_self_zero_asserts() -> int:
    src = pathlib.Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    count = sum(1 for node in ast.walk(tree) if isinstance(node, ast.Assert))
    if count != 0:
        raise ValidationFailure("ERR_AST_ASSERTS", f"Found {count} AST assert statements")
    return count


def run_self_test(author_anchor_path: pathlib.Path) -> dict[str, Any]:
    anchor_obj = strict_json_loads(
        author_anchor_path.read_text(encoding="utf-8"), str(author_anchor_path)
    )
    if not isinstance(anchor_obj, dict):
        raise ValidationFailure("ERR_AUTHOR_ANCHOR_INVALID", "anchor must be JSON object")

    assert_count = check_self_zero_asserts()
    keys = run_node_crypto({"op": "keygen_selftest"})
    ed_pub = keys["ed25519"]["publicKey"]
    ed_priv = keys["ed25519"]["privateKey"]
    ec_pub = keys["es256"]["publicKey"]
    ec_priv = keys["es256"]["privateKey"]

    ed_pub_sha = run_node_crypto({"op": "inspect_pub", "pem": ed_pub})["spki_sha256"]
    ec_pub_sha = run_node_crypto({"op": "inspect_pub", "pem": ec_pub})["spki_sha256"]

    controls: dict[str, bool] = {}
    controls["01_zero_ast_asserts"] = assert_count == 0

    with tempfile.TemporaryDirectory(prefix="exomartyria_selftest_") as tmp_dir:
        tmp_path = pathlib.Path(tmp_dir)

        # 02: valid Ed25519 synthetic receipt
        r_ed = build_synthetic_receipt(ed_pub_sha, "ED25519")
        s_ed, _ = make_sig_for_receipt(r_ed, ed_priv, "ED25519")
        res_ed = validate_receipt_and_signature(r_ed, s_ed, ed_pub, anchor_obj)
        controls["02_valid_ed25519_synthetic_receipt"] = res_ed.get("VERDICT") == "PASS"

        # 03: valid ES256 synthetic receipt
        r_ec = build_synthetic_receipt(ec_pub_sha, "ES256")
        s_ec, _ = make_sig_for_receipt(r_ec, ec_priv, "ES256")
        res_ec = validate_receipt_and_signature(r_ec, s_ec, ec_pub, anchor_obj)
        controls["03_valid_es256_synthetic_receipt"] = res_ec.get("VERDICT") == "PASS"

        def expect_fail(name: str, fn: Any, expected_code: str) -> None:
            try:
                fn()
            except ValidationFailure as exc:
                controls[name] = exc.code == expected_code
                if not controls[name]:
                    raise ValidationFailure(
                        "ERR_SELFTEST_CONTROL_WRONG_CODE",
                        f"{name}: expected {expected_code}, got {exc.code} ({exc.message})",
                    ) from exc
                return
            raise ValidationFailure(
                "ERR_SELFTEST_FALSE_ACCEPT",
                f"{name}: expected failure {expected_code}, unexpectedly passed",
            )

        # 04: reject author qualification root key (root-01 public key from anchor)
        root01_jwk = anchor_obj["roots"]["root-01"]["es256_public_jwk"]
        root01_pem = p256_jwk_to_spki_pem(root01_jwk["x"], root01_jwk["y"])
        root01_sha = run_node_crypto({"op": "inspect_pub", "pem": root01_pem})["spki_sha256"]
        r_self = build_synthetic_receipt(root01_sha, "ES256")
        s_self, _ = make_sig_for_receipt(r_self, ec_priv, "ES256")
        expect_fail(
            "04_reject_author_qualification_root_key",
            lambda: validate_receipt_and_signature(r_self, s_self, root01_pem, anchor_obj),
            "ERR_SELF_CERTIFICATION_AUTHOR_KEY",
        )

        # 05: wrong commit SHA
        r_bad_commit = build_synthetic_receipt(ed_pub_sha, "ED25519")
        r_bad_commit["target"]["commit_sha"] = "0" * 40
        s_bad_commit, _ = make_sig_for_receipt(r_bad_commit, ed_priv, "ED25519")
        expect_fail(
            "05_reject_wrong_commit_sha",
            lambda: validate_receipt_and_signature(r_bad_commit, s_bad_commit, ed_pub, anchor_obj),
            "ERR_TARGET_MISMATCH",
        )

        # 06: wrong archive SHA-256
        r_bad_zip = build_synthetic_receipt(ed_pub_sha, "ED25519")
        r_bad_zip["target"]["archive_sha256"] = "f" * 64
        s_bad_zip, _ = make_sig_for_receipt(r_bad_zip, ed_priv, "ED25519")
        expect_fail(
            "06_reject_wrong_archive_sha256",
            lambda: validate_receipt_and_signature(r_bad_zip, s_bad_zip, ed_pub, anchor_obj),
            "ERR_TARGET_MISMATCH",
        )

        # 07: tampered receipt post-signing
        r_tamper = build_synthetic_receipt(ed_pub_sha, "ED25519")
        s_tamper, _ = make_sig_for_receipt(r_tamper, ed_priv, "ED25519")
        r_tamper["operator"]["operator_authority_id"] = "tampered-id"
        expect_fail(
            "07_reject_tampered_receipt_payload",
            lambda: validate_receipt_and_signature(r_tamper, s_tamper, ed_pub, anchor_obj),
            "ERR_PAYLOAD_DIGEST_MISMATCH",
        )

        # 08: non-canonical base64url trailing pad bit flip on 64-byte signature
        r_b64 = build_synthetic_receipt(ed_pub_sha, "ED25519")
        s_b64, _ = make_sig_for_receipt(r_b64, ed_priv, "ED25519")
        raw_sig_str = s_b64["signature_b64u"]
        b64_alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        last_ch = raw_sig_str[-1]
        # 64 bytes => len(b64u)=86 => 86%4==2 => 4 unused trailing bits in final char; flip low bit 1
        alt_idx = b64_alpha.index(last_ch) ^ 1
        s_b64["signature_b64u"] = raw_sig_str[:-1] + b64_alpha[alt_idx]
        expect_fail(
            "08_reject_noncanonical_b64u_signature",
            lambda: validate_receipt_and_signature(r_b64, s_b64, ed_pub, anchor_obj),
            "ERR_NONCANONICAL_B64U",
        )

        # 09: incomplete checklist (9 of 10)
        r_inc = build_synthetic_receipt(ed_pub_sha, "ED25519")
        del r_inc["checklist"]["step_10_signed_receipt"]
        s_inc, _ = make_sig_for_receipt(r_inc, ed_priv, "ED25519")
        expect_fail(
            "09_reject_incomplete_checklist_9_of_10",
            lambda: validate_receipt_and_signature(r_inc, s_inc, ed_pub, anchor_obj),
            "ERR_SCHEMA_VIOLATION",
        )

        # 10: failed step exit code with PASS verdict
        r_step_fail = build_synthetic_receipt(ed_pub_sha, "ED25519")
        r_step_fail["checklist"]["step_08_standalone_formal_diff_adv"]["exit_code"] = 1
        s_step_fail, _ = make_sig_for_receipt(r_step_fail, ed_priv, "ED25519")
        expect_fail(
            "10_reject_nonzero_step_exit_code",
            lambda: validate_receipt_and_signature(r_step_fail, s_step_fail, ed_pub, anchor_obj),
            "ERR_CHECKLIST_STEP_FAILED",
        )

        # 11: blocking discrepancies present when claiming PASS
        r_block = build_synthetic_receipt(ed_pub_sha, "ED25519")
        r_block["aporia_vii"]["blocking_discrepancy_count"] = 1
        s_block, _ = make_sig_for_receipt(r_block, ed_priv, "ED25519")
        expect_fail(
            "11_reject_blocking_discrepancies_on_pass",
            lambda: validate_receipt_and_signature(r_block, s_block, ed_pub, anchor_obj),
            "ERR_BLOCKING_DISCREPANCIES",
        )

        # 12: G20 promotion override attempt
        r_g20 = build_synthetic_receipt(ed_pub_sha, "ED25519")
        r_g20["verdicts"]["g20_verdict"] = "AUTHORIZED"
        s_g20, _ = make_sig_for_receipt(r_g20, ed_priv, "ED25519")
        expect_fail(
            "12_reject_g20_promotion_override",
            lambda: validate_receipt_and_signature(r_g20, s_g20, ed_pub, anchor_obj),
            "ERR_POLICY_PROMOTION_FORBIDDEN",
        )

        # 13: retroactive tier assignment timestamp
        r_time = build_synthetic_receipt(ed_pub_sha, "ED25519")
        r_time["evidence_tier_assigned_at"] = "2026-12-05T13:00:00Z"
        s_time, _ = make_sig_for_receipt(r_time, ed_priv, "ED25519")
        expect_fail(
            "13_reject_retroactive_tier_timestamp",
            lambda: validate_receipt_and_signature(r_time, s_time, ed_pub, anchor_obj),
            "ERR_TIMELINE_INVALID",
        )

        # 14a: duplicate JSON key rejected + 14b: author workstation used rejected
        dup_path = tmp_path / "dup.json"
        dup_path.write_text('{"a":1,"a":2}', encoding="utf-8")
        expect_fail(
            "14_reject_duplicate_json_key",
            lambda: strict_json_loads(dup_path.read_text(encoding="utf-8"), "dup.json"),
            "ERR_JSON_DUPLICATE_KEY",
        )

        r_author_host = build_synthetic_receipt(ed_pub_sha, "ED25519")
        r_author_host["operator"]["independence_declaration"]["author_workstation_used"] = True
        s_author_host, _ = make_sig_for_receipt(r_author_host, ed_priv, "ED25519")
        expect_fail(
            "15_reject_author_workstation_flag",
            lambda: validate_receipt_and_signature(r_author_host, s_author_host, ed_pub, anchor_obj),
            "ERR_INDEPENDENCE_VIOLATED",
        )

    all_ok = all(controls.values()) and len(controls) == 15
    if not all_ok:
        raise ValidationFailure("ERR_SELFTEST_FAILED", f"Controls did not all pass: {controls}")

    return {
        "SELFTEST_VERDICT": "PASS",
        "g19_real_status": "NOT_EXECUTED_AWAITING_THIRD_PARTY",
        "g20_real_status": "BLOCKED_WITHHELD_RELEASE_AUTHORIZATION",
        "ast_assert_count": assert_count,
        "controls_passed": sum(1 for v in controls.values() if v),
        "controls_total": len(controls),
        "controls": controls,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="EXOMARTYRIA OMEGA G19 Detached Reproduction Receipt Validator"
    )
    parser.add_argument("--receipt", type=pathlib.Path, help="Path to G19 reproduction receipt JSON")
    parser.add_argument("--sig", type=pathlib.Path, help="Path to detached signature JSON")
    parser.add_argument("--operator-pubkey", type=pathlib.Path, help="Independent operator PEM public key")
    parser.add_argument(
        "--author-anchor",
        type=pathlib.Path,
        default=pathlib.Path("releases/aether-v6.3-anexelegktos/QUALIFICATION_ROOT_ANCHOR.json"),
        help="Path to QUALIFICATION_ROOT_ANCHOR.json for anti-self-certification check",
    )
    parser.add_argument("--self-test", action="store_true", help="Run adversarial self-test suite")
    parser.add_argument("--sign-helper", action="store_true", help="Sign receipt with operator private key")
    parser.add_argument("--operator-privkey", type=pathlib.Path, help="Operator private PEM for --sign-helper")
    parser.add_argument("--algorithm", choices=["ED25519", "ES256"], default="ED25519")
    parser.add_argument("--out-sig", type=pathlib.Path, help="Output detached signature JSON path")

    args = parser.parse_args(argv)
    try:
        if args.self_test:
            out = run_self_test(args.author_anchor)
            print(json.dumps(out, indent=2))
            return 0
        if args.sign_helper:
            if not args.receipt or not args.operator_privkey or not args.out_sig:
                raise ValidationFailure(
                    "ERR_USAGE",
                    "--sign-helper requires --receipt, --operator-privkey, and --out-sig",
                )
            detached = sign_receipt_detached(
                args.receipt, args.operator_privkey, args.algorithm, args.out_sig
            )
            print(json.dumps({"SIGNED_HELPER": True, "payload_sha256": detached["payload_sha256"]}, indent=2))
            return 0
        if not args.receipt or not args.sig or not args.operator_pubkey:
            raise ValidationFailure(
                "ERR_USAGE",
                "Verification requires --receipt, --sig, --operator-pubkey, and --author-anchor",
            )
        receipt_obj = strict_json_loads(args.receipt.read_text(encoding="utf-8"), str(args.receipt))
        sig_obj = strict_json_loads(args.sig.read_text(encoding="utf-8"), str(args.sig))
        anchor_obj = strict_json_loads(
            args.author_anchor.read_text(encoding="utf-8"), str(args.author_anchor)
        )
        if not isinstance(anchor_obj, dict):
            raise ValidationFailure("ERR_AUTHOR_ANCHOR_INVALID", "anchor must be JSON object")
        op_pem = args.operator_pubkey.read_text(encoding="utf-8")
        res = validate_receipt_and_signature(receipt_obj, sig_obj, op_pem, anchor_obj)
        print(json.dumps(res, indent=2))
        return 0
    except ValidationFailure as exc:
        print(
            json.dumps(
                {
                    "VERDICT": "FAIL",
                    "error_code": exc.code,
                    "error_message": exc.message,
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2
    except Exception as exc:
        print(
            json.dumps(
                {
                    "VERDICT": "FAIL",
                    "error_code": "ERR_INTERNAL",
                    "error_message": str(exc),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

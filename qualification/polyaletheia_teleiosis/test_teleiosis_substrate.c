#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#include "zcc_oracle_substrate.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Minimal compiler-side type helpers for standalone unit linking */
int is_float_type(void *t) { (void)t; return 0; }
void classify_aggregate(void *type, int classes[2]) { (void)type; classes[0] = 0; classes[1] = 0; }
long long type_size(void *t) { (void)t; return 8; }
int type_align(void *t) { (void)t; return 8; }
void dom_build_cfg(void *fn, void *cfg) { (void)fn; (void)cfg; }

static int g_pass = 0;
static int g_fail = 0;

static void check_str(const char *name, const char *got, const char *exp) {
    if (got && strcmp(got, exp) == 0) {
        printf("PASS %s -> %s\n", name, got);
        g_pass++;
    } else {
        printf("FAIL %s -> got='%s' expected='%s'\n", name, got ? got : "NULL", exp);
        g_fail++;
    }
}

static void check_int(const char *name, int got, int exp) {
    if (got == exp) {
        printf("PASS %s -> %d\n", name, got);
        g_pass++;
    } else {
        printf("FAIL %s -> got=%d expected=%d\n", name, got, exp);
        g_fail++;
    }
}

typedef struct {
    size_t min_bytes;
    int force_pass;
    int call_count;
} PredContext;

static int pred_check_artifact(const void *vctx, const char *computed_sha256, size_t artifact_bytes) {
    PredContext *ctx = (PredContext *)(uintptr_t)vctx;
    if (ctx) ctx->call_count++;
    if (!computed_sha256 || strlen(computed_sha256) != 64) return 0;
    if (ctx && artifact_bytes < ctx->min_bytes) return 0;
    return (ctx && ctx->force_pass) ? 1 : 0;
}

static void test_tr_v_01_three_tier_evidence(void) {
    char tmpdir[] = "/tmp/teleiosis_trv01_XXXXXX";
    if (!mkdtemp(tmpdir)) { g_fail++; return; }
    char art_path[256];
    snprintf(art_path, sizeof(art_path), "%s/artifact.txt", tmpdir);

    /* Write exact bytes "hello" whose NIST FIPS 180-4 SHA-256 is independently known */
    FILE *f = fopen(art_path, "wb");
    if (!f) { g_fail++; rmdir(tmpdir); return; }
    fwrite("hello", 1, 5, f);
    fclose(f);

    static const char *const sha_hello =
        "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824";
    static const char *const sha_wrong =
        "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff";
    const char *ids1[1] = {"G56"};
    OracleGateSpec spec1 = {ids1, 1};
    const char *ids2[2] = {"G55", "G56"};
    OracleGateSpec spec2 = {ids2, 2};

    /* 1. Format-only admission keeps artifact_hash_independently_verified == 0 */
    {
        OracleVerdict v;
        OracleEvidenceRef ev_ref = {"ev-format-only", sha_wrong, "synthetic_pred == 1", 2};
        oracle_init_verdict_authoritative(&v, &spec1);
        oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_PASS, "obs=2", &ev_ref);
        check_int("TRV01_auth_ref_format_valid", v.gates[0].evidence_digest_format_valid, 1);
        check_int("TRV01_auth_ref_artifact_unverified", v.gates[0].artifact_hash_independently_verified, 0);
        check_int("TRV01_auth_ref_pred_unevaluated", v.gates[0].predicate_independently_evaluated, 0);
        check_str("TRV01_auth_structural_mode_green", oracle_finalize_authoritative(&v), "GREEN");
    }

    /* 2. Strict-verified mode REJECTS synthetic OracleEvidenceRef */
    {
        OracleVerdict v;
        OracleEvidenceRef ev_synth = {"ev-synth", sha_hello, "synthetic_only", 2};
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_PASS, "obs=2", &ev_synth);
        check_str("TRV01_strict_rejects_synthetic_ref", oracle_finalize_strict_verified(&v), "RED_UNVERIFIED_SYNTHETIC_EVIDENCE");
    }

    /* 3. Valid real artifact SHA-256 + passing C predicate -> GREEN_VERIFIED */
    {
        OracleVerdict v;
        OracleVerifiedEvidence vev;
        PredContext ctx = {5, 1, 0};
        int ok = oracle_verify_artifact_evidence(
            "ev-real-1", art_path, sha_hello, "size_ge_5_and_pass",
            pred_check_artifact, &ctx, 4, &vev);
        check_int("TRV01_real_verify_ok", ok, 1);
        check_int("TRV01_real_pred_called_once", ctx.call_count, 1);
        check_int("TRV01_real_artifact_verified_flag", vev.artifact_hash_verified, 1);
        check_int("TRV01_real_pred_evaluated_flag", vev.predicate_evaluated, 1);
        check_int("TRV01_real_pred_passed_flag", vev.predicate_passed, 1);
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_PASS, "obs=4", &vev);
        check_str("TRV01_strict_verified_green", oracle_finalize_strict_verified(&v), "GREEN_VERIFIED");
    }

    /* 4. Wrong artifact SHA-256 fails closed before running predicate */
    {
        OracleVerdict v;
        OracleVerifiedEvidence vev;
        PredContext ctx = {1, 1, 0};
        int ok = oracle_verify_artifact_evidence(
            "ev-bad-sha", art_path, sha_wrong, "size_ge_1",
            pred_check_artifact, &ctx, 2, &vev);
        check_int("TRV01_wrong_sha_returns_0", ok, 0);
        check_int("TRV01_wrong_sha_skips_pred", ctx.call_count, 0);
        check_int("TRV01_wrong_sha_flag_0", vev.artifact_hash_verified, 0);
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_PASS, "obs=2", &vev);
        check_str("TRV01_wrong_sha_verdict_red", oracle_finalize_strict_verified(&v), "RED_ARTIFACT_DIGEST_UNVERIFIED");
    }

    /* 5. Missing artifact on disk fails closed */
    {
        OracleVerdict v;
        OracleVerifiedEvidence vev;
        PredContext ctx = {1, 1, 0};
        int ok = oracle_verify_artifact_evidence(
            "ev-missing-file", "/tmp/does_not_exist_teleiosis_xyz", sha_hello, "size_ge_1",
            pred_check_artifact, &ctx, 2, &vev);
        check_int("TRV01_missing_file_returns_0", ok, 0);
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_PASS, "obs=2", &vev);
        check_str("TRV01_missing_file_verdict_red", oracle_finalize_strict_verified(&v), "RED_ARTIFACT_DIGEST_UNVERIFIED");
    }

    /* 6. Matching SHA-256 + failing predicate -> RED_PREDICATE_NOT_EVALUATED */
    {
        OracleVerdict v;
        OracleVerifiedEvidence vev;
        PredContext ctx = {5, 0, 0};
        int ok = oracle_verify_artifact_evidence(
            "ev-pred-fail", art_path, sha_hello, "force_fail",
            pred_check_artifact, &ctx, 2, &vev);
        check_int("TRV01_pred_fail_returns_0", ok, 0);
        check_int("TRV01_pred_fail_artifact_ok", vev.artifact_hash_verified, 1);
        check_int("TRV01_pred_fail_evaluated", vev.predicate_evaluated, 1);
        check_int("TRV01_pred_fail_passed_0", vev.predicate_passed, 0);
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_PASS, "obs=2", &vev);
        check_str("TRV01_pred_fail_verdict_red", oracle_finalize_strict_verified(&v), "RED_PREDICATE_NOT_EVALUATED");
    }

    /* 7. NULL predicate callback rejected */
    {
        OracleVerdict v;
        OracleVerifiedEvidence vev;
        int ok = oracle_verify_artifact_evidence(
            "ev-null-pred", art_path, sha_hello, "null_pred",
            NULL, NULL, 2, &vev);
        check_int("TRV01_null_pred_returns_0", ok, 0);
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_PASS, "obs=2", &vev);
        check_str("TRV01_null_pred_verdict_red", oracle_finalize_strict_verified(&v), "RED_PREDICATE_NOT_EVALUATED");
    }

    /* 8. Hand-forged struct (nonzero flags without verification seal) rejected */
    {
        OracleVerdict v;
        OracleVerifiedEvidence forged;
        memset(&forged, 0, sizeof(forged));
        strcpy(forged.evidence_id, "ev-forged");
        strcpy(forged.artifact_path, art_path);
        strcpy(forged.expected_sha256, sha_hello);
        strcpy(forged.computed_sha256, sha_hello);
        strcpy(forged.predicate_name, "forged_pred");
        forged.artifact_bytes = 5;
        forged.observation_count = 3;
        forged.digest_format_valid = 1;
        forged.artifact_hash_verified = 1;
        forged.predicate_evaluated = 1;
        forged.predicate_passed = 1;
        forged.verification_seal_fnv1a64 = 0xdeadbeefULL;
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_PASS, "obs=3", &forged);
        check_str("TRV01_forged_struct_rejected", oracle_finalize_strict_verified(&v), "RED_FORGED_EVIDENCE_OBJECT");
    }

    /* 9. Post-verification field mutation invalidates seal */
    {
        OracleVerdict v;
        OracleVerifiedEvidence vev;
        PredContext ctx = {5, 1, 0};
        oracle_verify_artifact_evidence("ev-tamper", art_path, sha_hello, "tamper_test", pred_check_artifact, &ctx, 2, &vev);
        vev.observation_count = 999;
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_PASS, "obs=999", &vev);
        check_str("TRV01_post_seal_mutation_rejected", oracle_finalize_strict_verified(&v), "RED_FORGED_EVIDENCE_OBJECT");
    }

    /* 10. Strict-verified verdict with 1 verified PASS + 1 HOLD propagates HOLD_UNQUALIFIED_GATES */
    {
        OracleVerdict v;
        OracleVerifiedEvidence vev;
        PredContext ctx = {5, 1, 0};
        oracle_verify_artifact_evidence("ev-hold", art_path, sha_hello, "ok_pred", pred_check_artifact, &ctx, 2, &vev);
        oracle_init_verdict_strict_verified(&v, &spec2);
        oracle_add_gate_verified(&v, "G55", ORACLE_GATE_PASS, "obs=2", &vev);
        oracle_add_gate_verified(&v, "G56", ORACLE_GATE_HOLD, "awaiting_external_witness", NULL);
        check_str("TRV01_strict_hold_propagated", oracle_finalize_strict_verified(&v), "HOLD_UNQUALIFIED_GATES");
    }

    /* 11. Strict-verified rejects legacy oracle_add_gate */
    {
        OracleVerdict v;
        oracle_init_verdict_strict_verified(&v, &spec1);
        oracle_add_gate(&v, "G56", 1, "legacy");
        check_str("TRV01_strict_rejects_legacy", oracle_finalize_strict_verified(&v), "RED_LEGACY_COMPAT_PROHIBITED");
    }

    remove(art_path);
    rmdir(tmpdir);
}

int main(void) {
    test_tr_v_01_three_tier_evidence();
    printf("SUMMARY pass=%d fail=%d\n", g_pass, g_fail);
    return (g_fail == 0) ? 0 : 1;
}

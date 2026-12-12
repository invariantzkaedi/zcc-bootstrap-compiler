#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#include "zcc_oracle_substrate.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dirent.h>
#include <sys/stat.h>
#include <sys/wait.h>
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

static int count_zcc_det_dirs(void) {
    DIR *d = opendir("/tmp");
    if (!d) return -1;
    int cnt = 0;
    struct dirent *de;
    while ((de = readdir(d)) != NULL) {
        if (strncmp(de->d_name, "zcc_det_", 8) == 0) cnt++;
    }
    closedir(d);
    return cnt;
}

static int run_det_child(const char *bin_env, const char *timeout_env, const char *input_arg,
                         char *out_buf, size_t out_cap) {
    int pfd[2];
    if (pipe(pfd) != 0) return -1;
    pid_t pid = fork();
    if (pid == 0) {
        close(pfd[0]);
        dup2(pfd[1], STDOUT_FILENO);
        dup2(pfd[1], STDERR_FILENO);
        close(pfd[1]);
        if (bin_env) setenv("ZCC_ORACLE_COMPILER_BIN", bin_env, 1);
        else unsetenv("ZCC_ORACLE_COMPILER_BIN");
        if (timeout_env) setenv("ZCC_ORACLE_TIMEOUT_SEC", timeout_env, 1);
        else unsetenv("ZCC_ORACLE_TIMEOUT_SEC");
        run_oracle_determinism(NULL, input_arg, "", "");
        _exit(0);
    }
    close(pfd[1]);
    size_t tot = 0;
    while (tot + 1 < out_cap) {
        ssize_t n = read(pfd[0], out_buf + tot, out_cap - 1 - tot);
        if (n <= 0) break;
        tot += (size_t)n;
    }
    out_buf[tot] = '\0';
    close(pfd[0]);
    int st = 0;
    waitpid(pid, &st, 0);
    return WIFEXITED(st) ? WEXITSTATUS(st) : -1;
}

static void setup_parity_recorders(void) {
    zxr_reset_recorders();
    record_pass_begin("p1");
    record_transform("p1", 101, "fold");
    record_pass_end("p1");
    record_proof("cfg_topology_invariance", "p1", 0x1234ULL, 1, 0, 1, 1);
}

static void test_g55_owned_immutable_spec(void) {
    OracleVerdict v;
    const char *mutable_ids[3] = {"G55", "G56", "G57"};
    OracleGateSpec spec = {mutable_ids, 3};
    static const char *const valid_sha =
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    OracleEvidenceRef ev = {"ev-1", valid_sha, "unit_pass == 1", 3};

    oracle_init_verdict_authoritative(&v, &spec);
    /* Caller attempts to mutate spec array after initialization */
    mutable_ids[0] = "G99_HIJACKED";
    spec.required_count = 1;

    oracle_add_gate_authoritative(&v, "G55", ORACLE_GATE_PASS, "obs=3", &ev);
    oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_PASS, "obs=3", &ev);
    oracle_add_gate_authoritative(&v, "G57", ORACLE_GATE_PASS, "obs=3", &ev);
    check_str("G55_owned_spec_resists_mutation", oracle_finalize_authoritative(&v), "GREEN");

    /* Confirm mutated hijacked ID is rejected */
    OracleVerdict v2;
    const char *mutable_ids2[2] = {"G55", "G56"};
    OracleGateSpec spec2 = {mutable_ids2, 2};
    oracle_init_verdict_authoritative(&v2, &spec2);
    mutable_ids2[1] = "G99_HIJACKED";
    oracle_add_gate_authoritative(&v2, "G55", ORACLE_GATE_PASS, "obs=3", &ev);
    oracle_add_gate_authoritative(&v2, "G99_HIJACKED", ORACLE_GATE_PASS, "obs=3", &ev);
    check_str("G55_hijacked_id_rejected", oracle_finalize_authoritative(&v2), "RED_INVALID_GATE_REGISTRY");
}

static void test_g56_authoritative_separation(void) {
    OracleVerdict v;
    const char *ids[2] = {"G55", "G56"};
    OracleGateSpec spec = {ids, 2};
    static const char *const valid_sha =
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    OracleEvidenceRef ok_ev = {"ev-a", valid_sha, "pred_ok", 2};
    OracleEvidenceRef bad_hex = {"ev-b", "not_a_64_hex_digest", "pred_ok", 2};
    OracleEvidenceRef zero_obs = {"ev-c", valid_sha, "pred_ok", 0};

    /* 1. Legacy oracle_add_gate prohibited in authoritative verdict */
    oracle_init_verdict_authoritative(&v, &spec);
    oracle_add_gate(&v, "G55", 1, "synthesized_compat");
    oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_PASS, "obs=2", &ok_ev);
    check_str("G56_legacy_compat_prohibited", oracle_finalize_authoritative(&v), "RED_LEGACY_COMPAT_PROHIBITED");

    /* 2. Calling oracle_finalize() on authoritative verdict delegates to authoritative rules */
    oracle_init_verdict_authoritative(&v, &spec);
    oracle_add_gate(&v, "G55", 1, "synthesized_compat");
    check_str("G56_finalize_delegates_authoritative", oracle_finalize(&v), "RED_LEGACY_COMPAT_PROHIBITED");

    /* 3. Non-hex evidence digest rejected */
    oracle_init_verdict_authoritative(&v, &spec);
    oracle_add_gate_authoritative(&v, "G55", ORACLE_GATE_PASS, "obs=2", &bad_hex);
    oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_PASS, "obs=2", &ok_ev);
    check_str("G56_invalid_sha256_rejected", oracle_finalize_authoritative(&v), "RED_INVALID_EVIDENCE_DIGEST");

    /* 4. Zero observations rejected */
    oracle_init_verdict_authoritative(&v, &spec);
    oracle_add_gate_authoritative(&v, "G55", ORACLE_GATE_PASS, "obs=0", &zero_obs);
    oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_PASS, "obs=2", &ok_ev);
    check_str("G56_zero_obs_rejected", oracle_finalize_authoritative(&v), "RED_MISSING_GATE_EVIDENCE");

    /* 5. Passing gate injected via non-authoritative typed API without verified sha256 rejected */
    oracle_init_verdict_authoritative(&v, &spec);
    oracle_add_gate_typed(&v, "G55", ORACLE_GATE_PASS, 2, "m", "ref_only");
    oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_PASS, "obs=2", &ok_ev);
    check_str("G56_unvalidated_typed_gate_rejected", oracle_finalize_authoritative(&v), "RED_UNVALIDATED_EVIDENCE");

    /* 6. Uninitialized / missing spec rejected */
    oracle_init_verdict(&v, 2);
    check_str("G56_missing_auth_spec_rejected", oracle_finalize_authoritative(&v), "RED_MISSING_AUTHORITATIVE_SPEC");

    /* 7. Explicit HOLD gate propagates HOLD_UNQUALIFIED_GATES */
    oracle_init_verdict_authoritative(&v, &spec);
    oracle_add_gate_authoritative(&v, "G55", ORACLE_GATE_PASS, "obs=2", &ok_ev);
    oracle_add_gate_authoritative(&v, "G56", ORACLE_GATE_HOLD, "awaiting_auth", NULL);
    check_str("G56_hold_gate_held", oracle_finalize_authoritative(&v), "HOLD_UNQUALIFIED_GATES");
}

static void test_g62_process_lifecycle(void) {
    char tmpdir[] = "/tmp/exo_proc_XXXXXX";
    if (!mkdtemp(tmpdir)) { g_fail++; return; }
    char src[256], slow_sh[256], sig_sh[256], out[2048];
    snprintf(src, sizeof(src), "%s/in.c", tmpdir);
    snprintf(slow_sh, sizeof(slow_sh), "%s/slow.sh", tmpdir);
    snprintf(sig_sh, sizeof(sig_sh), "%s/sig.sh", tmpdir);

    FILE *f = fopen(src, "wb");
    fputs("int x = 1;\n", f);
    fclose(f);
    f = fopen(slow_sh, "wb");
    fputs("#!/bin/sh\nsleep 5\n", f);
    fclose(f);
    chmod(slow_sh, 0755);
    f = fopen(sig_sh, "wb");
    fputs("#!/bin/sh\nkill -KILL $$\n", f);
    fclose(f);
    chmod(sig_sh, 0755);

    int det_before = count_zcc_det_dirs();

    int rc_unavail = run_det_child("/nonexistent_compiler_xyz_99", "2", src, out, sizeof(out));
    check_int("G62_unavailable_compiler_rc", rc_unavail, 2);
    check_int("G62_unavailable_compiler_json", strstr(out, "\"DETERMINISM_COMPILER_UNAVAILABLE\"") != NULL ? 1 : 0, 1);

    int rc_to = run_det_child(slow_sh, "1", src, out, sizeof(out));
    check_int("G62_timeout_rc", rc_to, 2);
    check_int("G62_timeout_json", strstr(out, "\"DETERMINISM_TIMEOUT\"") != NULL ? 1 : 0, 1);
    check_int("G62_timeout_cleanup", strstr(out, "\"cleanup_verified\": true") != NULL ? 1 : 0, 1);

    int rc_sig = run_det_child(sig_sh, "5", src, out, sizeof(out));
    check_int("G62_signaled_rc", rc_sig, 2);
    check_int("G62_signaled_json", strstr(out, "\"DETERMINISM_SIGNALED\"") != NULL ? 1 : 0, 1);

    int rc_bad = run_det_child(NULL, "5", "bad|pipe.c", out, sizeof(out));
    check_int("G62_unsafe_input_rc", rc_bad, 2);
    check_int("G62_unsafe_input_json", strstr(out, "\"DETERMINISM_INVALID_INPUT\"") != NULL ? 1 : 0, 1);

    int det_after = count_zcc_det_dirs();
    check_int("G62_zero_leftover_det_dirs", (det_after == det_before) ? 1 : 0, 1);

    remove(src);
    remove(slow_sh);
    remove(sig_sh);
    rmdir(tmpdir);
}

int main(int argc, char **argv) {
    if (argc == 4 && strcmp(argv[1], "--emit-valid-zxr") == 0) {
        setup_parity_recorders();
        zxr_emit_record(argv[2], argv[3]);
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "--check-zxr") == 0) {
        setup_parity_recorders();
        return zxr_replay_record(argv[2]) == 1 ? 0 : 1;
    }
    test_g55_owned_immutable_spec();
    test_g56_authoritative_separation();
    test_g62_process_lifecycle();
    printf("SUMMARY pass=%d fail=%d\n", g_pass, g_fail);
    return (g_fail == 0) ? 0 : 1;
}

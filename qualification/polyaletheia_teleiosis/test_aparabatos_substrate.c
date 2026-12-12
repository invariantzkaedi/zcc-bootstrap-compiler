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

static void check_u64(const char *name, uint64_t got, uint64_t exp) {
    if (got == exp) {
        printf("PASS %s -> 0x%016llx\n", name, (unsigned long long)got);
        g_pass++;
    } else {
        printf("FAIL %s -> got=0x%016llx expected=0x%016llx\n",
               name, (unsigned long long)got, (unsigned long long)exp);
        g_fail++;
    }
}

static void write_file_str(const char *path, const char *content) {
    FILE *f = fopen(path, "wb");
    if (!f) { fprintf(stderr, "open fail %s\n", path); exit(2); }
    fwrite(content, 1, strlen(content), f);
    fclose(f);
}

static char *read_file_str(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *b = (char *)malloc((size_t)sz + 1);
    if (!b) { fclose(f); return NULL; }
    size_t n = fread(b, 1, (size_t)sz, f);
    b[n] = '\0';
    fclose(f);
    return b;
}

static int replace_once_in_file(const char *src_path, const char *dst_path, const char *old_s, const char *new_s) {
    char *s = read_file_str(src_path);
    if (!s) return 0;
    char *pos = strstr(s, old_s);
    if (!pos) { free(s); return 0; }
    size_t pre = (size_t)(pos - s);
    size_t old_len = strlen(old_s);
    size_t new_len = strlen(new_s);
    size_t total = strlen(s) - old_len + new_len;
    char *out = (char *)malloc(total + 1);
    memcpy(out, s, pre);
    memcpy(out + pre, new_s, new_len);
    strcpy(out + pre + new_len, pos + old_len);
    write_file_str(dst_path, out);
    free(out);
    free(s);
    return 1;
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

static void test_g41_g42_constitutional_gates(void) {
    OracleVerdict v;
    static const char *const req_ids[] = {"G41", "G42", "G43"};
    static const OracleGateSpec spec = {req_ids, 3};

    oracle_init_verdict(&v, 0);
    check_str("G41_req_zero", oracle_finalize(&v), "RED_INVALID_CONFIG");

    oracle_init_verdict(&v, -2);
    check_str("G41_req_negative", oracle_finalize(&v), "RED_INVALID_CONFIG");

    oracle_init_verdict(&v, 17);
    check_str("G41_req_over_max", oracle_finalize(&v), "RED_INVALID_CONFIG");

    oracle_init_verdict(&v, 2);
    check_str("G41_empty_registry", oracle_finalize(&v), "HOLD_EMPTY_REGISTRY");

    oracle_init_verdict(&v, 3);
    oracle_add_gate(&v, "G1", 1, "metric_ok");
    check_str("G41_incomplete_count", oracle_finalize(&v), "HOLD_INCOMPLETE_MANDATORY_GATES");

    oracle_init_verdict(&v, 1);
    oracle_add_gate(&v, "G1", -1, "neg_bool");
    check_str("G41_negative_bool_status", oracle_finalize(&v), "RED_INVALID_GATE_STATUS");

    oracle_init_verdict(&v, 1);
    oracle_add_gate(&v, "G1", 1, "");
    check_str("G42_absent_metric_legacy", oracle_finalize(&v), "RED_MISSING_GATE_EVIDENCE");

    oracle_init_verdict_spec(&v, &spec);
    oracle_add_gate_typed(&v, "G41", ORACLE_GATE_PASS, 1, "m", "e");
    oracle_add_gate_typed(&v, "G99", ORACLE_GATE_PASS, 1, "m", "e");
    oracle_add_gate_typed(&v, "G43", ORACLE_GATE_PASS, 1, "m", "e");
    check_str("G41_unknown_gate_id", oracle_finalize(&v), "RED_INVALID_GATE_REGISTRY");

    oracle_init_verdict_spec(&v, &spec);
    oracle_add_gate_typed(&v, "G41", ORACLE_GATE_PASS, 1, "m", "e");
    oracle_add_gate_typed(&v, "G42", ORACLE_GATE_PASS, 1, "m", "e");
    check_str("G41_spec_missing_id", oracle_finalize(&v), "HOLD_INCOMPLETE_MANDATORY_GATES");

    oracle_init_verdict_spec(&v, &spec);
    oracle_add_gate_typed(&v, "G41", ORACLE_GATE_PASS, 1, "m", "e");
    oracle_add_gate_typed(&v, "G42", ORACLE_GATE_PASS, 1, "m", "e");
    oracle_add_gate_typed(&v, "G43", ORACLE_GATE_HOLD, 0, "held", "ref");
    check_str("G41_typed_hold_gate", oracle_finalize(&v), "HOLD_UNQUALIFIED_GATES");

    oracle_init_verdict_spec(&v, &spec);
    oracle_add_gate_typed(&v, "G41", ORACLE_GATE_PASS, 1, "m", "e");
    oracle_add_gate_typed(&v, "G42", ORACLE_GATE_PASS, 0, "m", "e");
    oracle_add_gate_typed(&v, "G43", ORACLE_GATE_PASS, 1, "m", "e");
    check_str("G42_zero_observations_pass", oracle_finalize(&v), "RED_MISSING_GATE_EVIDENCE");

    oracle_init_verdict_spec(&v, &spec);
    oracle_add_gate_typed(&v, "G41", ORACLE_GATE_PASS, 1, "m", "e");
    oracle_add_gate_typed(&v, "G42", ORACLE_GATE_PASS, 2, "m", "");
    oracle_add_gate_typed(&v, "G43", ORACLE_GATE_PASS, 1, "m", "e");
    check_str("G42_missing_evidence_ref", oracle_finalize(&v), "RED_MISSING_GATE_EVIDENCE");

    oracle_init_verdict_spec(&v, &spec);
    oracle_add_gate_typed(&v, "G41", ORACLE_GATE_PASS, 3, "m1", "ref1");
    oracle_add_gate_typed(&v, "G42", ORACLE_GATE_PASS, 4, "m2", "ref2");
    oracle_add_gate_typed(&v, "G43", ORACLE_GATE_PASS, 5, "m3", "ref3");
    check_str("G41_G42_valid_spec_green", oracle_finalize(&v), "GREEN");

    oracle_init_verdict(&v, 16);
    static const char *names17[] = {
        "G01","G02","G03","G04","G05","G06","G07","G08",
        "G09","G10","G11","G12","G13","G14","G15","G16","G17"
    };
    for (int i = 0; i < 16; i++) oracle_add_gate(&v, names17[i], 1, "ok");
    oracle_add_gate(&v, names17[16], 0, "fail17");
    check_str("G27_overflow_17th_fail", oracle_finalize(&v), "RED_CAPACITY_EXHAUSTED");
}

static void test_g43_g44_zxr_structural(void) {
    char tmpdir[] = "/tmp/apara_zxr_XXXXXX";
    if (!mkdtemp(tmpdir)) { g_fail++; return; }
    char src[256], zxr_ok[256], zxr_mut[256];
    snprintf(src, sizeof(src), "%s/src.c", tmpdir);
    snprintf(zxr_ok, sizeof(zxr_ok), "%s/ok.zxr", tmpdir);
    snprintf(zxr_mut, sizeof(zxr_mut), "%s/mut.zxr", tmpdir);

    write_file_str(src, "int add_apara(int a, int b) { return a + b; }\n");

    zxr_reset_recorders();
    record_pass_begin("p1");
    record_transform("p1", 101, "fold");
    record_pass_end("p1");
    record_proof("cfg_topology_invariance", "p1", 0x1234ULL, 1, 0, 1, 1);
    zxr_emit_record(src, zxr_ok);

    check_int("G43_valid_v2_replay", zxr_replay_record(zxr_ok), 1);

    replace_once_in_file(zxr_ok, zxr_mut, "\"zxr_version\": \"2.0.0\"", "\"zxr_version\": \"1.0.0\"");
    check_int("G43_nc_wrong_version", zxr_replay_record(zxr_mut), 0);

    replace_once_in_file(zxr_ok, zxr_mut, "\"evidence_complete\": true", "\"evidence_complete\": \"true\"");
    check_int("G43_nc_type_confusion_bool", zxr_replay_record(zxr_mut), 0);

    replace_once_in_file(zxr_ok, zxr_mut, "internal_compiler_record_not_external_proof", "external_lean_verified_proof");
    check_int("G44_nc_spoofed_top_authority", zxr_replay_record(zxr_mut), 0);

    replace_once_in_file(zxr_ok, zxr_mut, "\"authority\": \"internal_compiler_record\"", "\"authority\": \"external_proof\"");
    check_int("G44_nc_spoofed_proof_authority", zxr_replay_record(zxr_mut), 0);

    char *ok_txt = read_file_str(zxr_ok);
    size_t ok_len = strlen(ok_txt);
    char *trail = (char *)malloc(ok_len + 32);
    snprintf(trail, ok_len + 32, "%s\nTRAILING_GARBAGE", ok_txt);
    write_file_str(zxr_mut, trail);
    free(trail);
    free(ok_txt);
    check_int("G43_nc_trailing_garbage", zxr_replay_record(zxr_mut), 0);

    replace_once_in_file(zxr_ok, zxr_mut, "\"events_dropped\": 0", "\"events_dropped\": 1");
    check_int("G43_nc_dropped_count_field", zxr_replay_record(zxr_mut), 0);

    /* Modify source file on disk -> source_identity reconciliation must fail */
    write_file_str(src, "int add_apara(int a, int b) { return a + b + 1; }\n");
    check_int("G43_nc_source_identity_tamper", zxr_replay_record(zxr_ok), 0);
    write_file_str(src, "int add_apara(int a, int b) { return a + b; }\n");
    check_int("G43_source_restored_passes", zxr_replay_record(zxr_ok), 1);

    /* Unverified proof rejected */
    zxr_reset_recorders();
    record_proof("cfg_topology_invariance", "p1", 0x55ULL, 0, 0, 1, 1);
    zxr_emit_record(src, zxr_mut);
    check_int("G44_nc_unverified_proof", zxr_replay_record(zxr_mut), 0);

    remove(zxr_mut);
    remove(zxr_ok);
    remove(src);
    rmdir(tmpdir);
}

static void test_g47_g48_process_and_io(void) {
    char tmpdir[] = "/tmp/apara_io_XXXXXX";
    if (!mkdtemp(tmpdir)) { g_fail++; return; }
    char f_a[256], f_b[256], f_c[256], f_empty[256], f_miss[256];
    snprintf(f_a, sizeof(f_a), "%s/a.bin", tmpdir);
    snprintf(f_b, sizeof(f_b), "%s/b.bin", tmpdir);
    snprintf(f_c, sizeof(f_c), "%s/c.bin", tmpdir);
    snprintf(f_empty, sizeof(f_empty), "%s/empty.bin", tmpdir);
    snprintf(f_miss, sizeof(f_miss), "%s/missing.bin", tmpdir);

    write_file_str(f_a, "ABCD1234");
    write_file_str(f_b, "ABCD1234");
    write_file_str(f_c, "ABCD9999");
    write_file_str(f_empty, "");

    size_t n1 = 0, n2 = 0;
    uint64_t h1 = 0, h2 = 0;
    int ident = -1;
    check_int("G48_identical_rc", zcc_compare_and_hash_files(f_a, f_b, &n1, &n2, &h1, &h2, &ident), 0);
    check_int("G48_identical_flag", ident, 1);
    check_int("G48_diverged_rc", zcc_compare_and_hash_files(f_a, f_c, &n1, &n2, &h1, &h2, &ident), 0);
    check_int("G48_diverged_flag", ident, 0);
    check_int("G48_empty_0B_err", zcc_compare_and_hash_files(f_empty, f_b, &n1, &n2, &h1, &h2, &ident), -1);
    check_int("G48_dir_nonreg_err", zcc_compare_and_hash_files(tmpdir, f_b, &n1, &n2, &h1, &h2, &ident), -1);
    check_int("G48_missing_err", zcc_compare_and_hash_files(f_miss, f_b, &n1, &n2, &h1, &h2, &ident), -1);

    /* G47 timeout + signal + cleanup verification */
    char slow_sh[256], sig_sh[256], out[2048];
    snprintf(slow_sh, sizeof(slow_sh), "%s/slow_helper.sh", tmpdir);
    snprintf(sig_sh, sizeof(sig_sh), "%s/sig_helper.sh", tmpdir);
    write_file_str(slow_sh, "#!/bin/sh\nsleep 5\n");
    chmod(slow_sh, 0755);
    write_file_str(sig_sh, "#!/bin/sh\nkill -KILL $$\n");
    chmod(sig_sh, 0755);

    int det_before = count_zcc_det_dirs();
    int rc_to = run_det_child(slow_sh, "1", f_a, out, sizeof(out));
    check_int("G47_timeout_rc", rc_to, 2);
    check_int("G47_timeout_json", strstr(out, "\"DETERMINISM_TIMEOUT\"") != NULL ? 1 : 0, 1);
    check_int("G47_timeout_cleanup", strstr(out, "\"cleanup_verified\": true") != NULL ? 1 : 0, 1);

    int rc_sig = run_det_child(sig_sh, "5", f_a, out, sizeof(out));
    check_int("G47_signaled_rc", rc_sig, 2);
    check_int("G47_signaled_json", strstr(out, "\"DETERMINISM_SIGNALED\"") != NULL ? 1 : 0, 1);

    int rc_bad = run_det_child(NULL, "5", "bad;cmd.c", out, sizeof(out));
    check_int("G47_unsafe_input_rc", rc_bad, 2);
    check_int("G47_unsafe_json", strstr(out, "\"DETERMINISM_INVALID_INPUT\"") != NULL ? 1 : 0, 1);

    int det_after = count_zcc_det_dirs();
    check_int("G47_no_leftover_det_dirs", (det_after == det_before) ? 1 : 0, 1);

    remove(slow_sh);
    remove(sig_sh);
    remove(f_a);
    remove(f_b);
    remove(f_c);
    remove(f_empty);
    rmdir(tmpdir);
}

static void test_g29_fnv(void) {
    check_u64("G29_fnv_empty", stable_hash_string(""), 0xcbf29ce484222325ULL);
    check_u64("G29_fnv_a", stable_hash_string("a"), 0xaf63dc4c8601ec8cULL);
    check_u64("G29_fnv_foobar", stable_hash_string("foobar"), 0x85944171f73967e8ULL);
    check_u64("G29_fnv_bytes", zcc_fnv1a64_bytes("foobar", 6), 0x85944171f73967e8ULL);
}

int main(void) {
    test_g41_g42_constitutional_gates();
    test_g43_g44_zxr_structural();
    test_g47_g48_process_and_io();
    test_g29_fnv();
    printf("SUMMARY pass=%d fail=%d\n", g_pass, g_fail);
    return (g_fail == 0) ? 0 : 1;
}

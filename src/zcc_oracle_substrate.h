/* ================================================================= */
/* 🔱 ZCC SOVEREIGN CONSTITUTIONAL ORACLE SUBSTRATE HEADER          */
/* Pure C Declarations for the Verifiable Computational Substrate    */
/* ================================================================= */

#ifndef ZCC_ORACLE_SUBSTRATE_H
#define ZCC_ORACLE_SUBSTRATE_H

#include <stdio.h>
#include <stdint.h>
#include <stddef.h>

#define MAX_FINDINGS 1024
#define FINGERPRINT_LEN 64
#define ORACLE_MAX_GATES 16
#define ORACLE_GATE_ID_MAX 64

/* Telemetry Invariant telemetry elements */
typedef struct {
    char type[64];
    char message[256];
    int line_number;
    int critical;
} InvariantFinding;

/* Core Oracle Report profile */
typedef struct {
    const char *oracle_name;
    const char *status; /* "VERIFIED" or "DIVERGENCE_DETECTED" */
    char fingerprint[FINGERPRINT_LEN + 1];
    InvariantFinding findings[MAX_FINDINGS];
    int num_findings;
} OracleReport;

/* Decoupled invariant checker abstraction */
typedef struct {
    const char *name;
    int (*run)(void *cc, OracleReport *report);
} InvariantOracle;

/* Shared Oracle Registry */
typedef struct {
    InvariantOracle oracles[32];
    int num_oracles;
} OracleRegistry;

/* ================================================================= */
/* STABLE COMPILER FINGERPRINTS                                      */
/* ================================================================= */

typedef struct {
    uint64_t cfg_topology_hash;      /* Structural control-flow complexity */
    uint64_t abi_lowering_hash;      /* Calling convention register maps */
    uint64_t stack_geometry_hash;    /* Local/spill alignments and offsets */
    uint64_t regalloc_sequence_hash; /* Graph coloring allocation order */
    uint64_t pass_pipeline_hash;     /* Active optimization pass traces */
    uint64_t entropy_seed_hash;      /* Environmental baseline signature */
} CompilerFingerprint;

/* ================================================================= */
/* MINIMAL DETERMINISTIC RUNTIME CONTEXT                             */
/* ================================================================= */

typedef enum {
    ORACLE_GATE_FAIL = 0,
    ORACLE_GATE_PASS = 1,
    ORACLE_GATE_HOLD = 2,
    ORACLE_GATE_NOT_EXECUTED = 3
} OracleGateStatus;

typedef struct {
    const char *const *required_ids;
    int required_count;
} OracleGateSpec;

typedef struct {
    const char *evidence_id;
    const char *artifact_sha256;
    const char *predicate;
    int observation_count;
} OracleEvidenceRef;

typedef int (*OraclePredicateFn)(const void *ctx, const char *computed_sha256, size_t artifact_bytes);

typedef struct {
    char evidence_id[64];
    char artifact_path[512];
    char expected_sha256[65];
    char computed_sha256[65];
    size_t artifact_bytes;
    char predicate_name[128];
    int observation_count;
    int digest_format_valid;
    int artifact_hash_verified;
    int predicate_evaluated;
    int predicate_passed;
    uint64_t verification_seal_fnv1a64;
} OracleVerifiedEvidence;

typedef struct {
    const char *gate_name;
    int passed;
    OracleGateStatus status;
    int observation_count;
    const char *metric;
    const char *evidence_ref;
    char evidence_sha256[65];
    int evidence_digest_format_valid;
    int artifact_hash_independently_verified;
    int predicate_independently_evaluated;
} OracleGate;

typedef struct {
    OracleGate gates[ORACLE_MAX_GATES];
    int gate_count;
    int required_gates;
    const OracleGateSpec *spec;
    char owned_required_ids[ORACLE_MAX_GATES][ORACLE_GATE_ID_MAX];
    int spec_owned_count;
    int authoritative_mode;
    int require_verified_evidence;
    int legacy_compat_used;
    int overflow_error;
    int duplicate_error;
    int invalid_gate_error;
    int invalid_config_error;
    int invalid_status_error;
    int missing_evidence_error;
    int unknown_gate_error;
    int invalid_evidence_digest_error;
    int unverified_artifact_error;
    int unevaluated_predicate_error;
    int forged_evidence_error;
    const char *constitutional_verdict;
} OracleVerdict;

void oracle_init_verdict_spec(OracleVerdict *v, const OracleGateSpec *spec);
void oracle_init_verdict_authoritative(OracleVerdict *v, const OracleGateSpec *spec);
void oracle_init_verdict_strict_verified(OracleVerdict *v, const OracleGateSpec *spec);
void oracle_init_verdict(OracleVerdict *v, int required_gates);
void oracle_add_gate_typed(
    OracleVerdict *v,
    const char *name,
    OracleGateStatus status,
    int observation_count,
    const char *metric,
    const char *evidence_ref
);
void oracle_add_gate_authoritative(
    OracleVerdict *v,
    const char *name,
    OracleGateStatus status,
    const char *metric,
    const OracleEvidenceRef *ev
);
int oracle_verify_artifact_evidence(
    const char *evidence_id,
    const char *artifact_path,
    const char *expected_sha256,
    const char *predicate_name,
    OraclePredicateFn predicate_fn,
    const void *predicate_ctx,
    int observation_count,
    OracleVerifiedEvidence *out_ev
);
void oracle_add_gate_verified(
    OracleVerdict *v,
    const char *name,
    OracleGateStatus status,
    const char *metric,
    const OracleVerifiedEvidence *vev
);
void oracle_add_gate(OracleVerdict *v, const char *name, int passed, const char *metric);
const char *oracle_finalize_authoritative(OracleVerdict *v);
const char *oracle_finalize_strict_verified(OracleVerdict *v);
const char *oracle_finalize(OracleVerdict *v);

#define ZCC_FNV1A64_OFFSET_BASIS 14695981039346656037ULL
#define ZCC_FNV1A64_PRIME        1099511628211ULL
uint64_t zcc_fnv1a64_bytes(const void *data, size_t len);
uint64_t stable_hash_string(const char *s);
int zcc_compare_and_hash_files(
    const char *path1,
    const char *path2,
    size_t *out_bytes1,
    size_t *out_bytes2,
    uint64_t *out_fnv1,
    uint64_t *out_fnv2,
    int *out_identical
);
int zxr_evidence_is_complete(void);
void zxr_get_recorder_stats(int *events_recorded, int *events_dropped, int *proofs_recorded, int *proofs_dropped, int *oom_error);
void zxr_reset_recorders(void);

/* ================================================================= */
/* CANONICAL PASS EVENT RECORDER (ZXR PRIMITIVES)                    */
/* ================================================================= */

void record_pass_begin(const char *pass_name);
void record_pass_end(const char *pass_name);
void record_transform(const char *pass_name, uint64_t node_id, const char *transform_details);

void zxr_emit_record(const char *source_filename, const char *zxr_output_filename);
int zxr_replay_record(const char *zxr_input_filename);

/* ================================================================= */
/* PUSH/POP MICRO-THEOREM PROTOTYPE                                 */
/* ================================================================= */

typedef struct {
    char theorem_name[64];
    char target_pass[64];
    uint64_t node_id;
    int verified;
    int delta_rsp;
    int preserves_register;
    int preserves_flags;
} ZXRProof;

void record_proof(
    const char *theorem_name,
    const char *target_pass,
    uint64_t node_id,
    int verified,
    int delta_rsp,
    int preserves_register,
    int preserves_flags
);

typedef struct {
    int stack_delta;
    int preserves_rax;
    int preserves_flags;
} PushPopTheorem;

/* ================================================================= */
/* CANONICAL CFG FINGERPRINTER DFS TOPOLOGY                          */
/* ================================================================= */

typedef struct CFGNode CFGNode;

struct CFGNode {
    int id;
    CFGNode *edges[8];
    int edge_count;
    int visited;
};

uint64_t compute_cfg_topology_hash(void *fn_ptr);
void assert_cfg_invariance(const char *pass_name, uint64_t hash_pre, uint64_t hash_post);


/* ================================================================= */
/* OBSERVATIONAL DOMAIN SEPARATION                                   */
/* ================================================================= */

typedef struct {
    void *ast_codegen;
    void *ssa_ir;
    void *telemetry;
    void *oracle;
    void *proof;
} SovereignDomains;

/* ================================================================= */
/* SYMBOLIC ABI LOWERING ORACLE                                      */
/* ================================================================= */

typedef enum {
    ABI_GPR,
    ABI_SSE,
    ABI_STACK,
    ABI_SRET
} AbiClass;

typedef struct {
    const char *name;
    AbiClass cls;
    int slot;
} AbiLane;

void run_oracle_abi(void *cc, void *prog);
void run_oracle_layout(void *cc);
void run_oracle_determinism(void *cc, const char *input_file, const char *include_paths, const char *define_flags);
void run_oracle_selfhost(void);
void run_oracle_stack(void *cc, void *prog);
void zcc_oracle_log_event(const char *context, const char *title, const char *body);

#endif /* ZCC_ORACLE_SUBSTRATE_H */

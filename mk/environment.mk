# ZKAEDI OIKODOME - mk/environment.mk

SOURCE_DATE_EPOCH ?= 1700000000
export SOURCE_DATE_EPOCH

UNAME_S := $(shell uname -s 2>/dev/null || echo Unknown)

ZCC_TMP_DIR ?= $(CURDIR)/.zcc_tmp
ZCC_TMPDIR ?= $(ZCC_TMP_DIR)
ZCC_PYTHON ?= $(if $(wildcard $(HOME)/.venv/bin/python),$(HOME)/.venv/bin/python,python3)
ZCC_MODEL_DIR ?= $(CURDIR)/models
WARN_FLAGS ?= -Wall -Wextra

ifeq ($(STRICT_WARNINGS),1)
WARN_FLAGS += -Werror
endif

PREFIX_MAP_FLAG := -ffile-prefix-map="$(CURDIR)=."
MINGW_STDIO_FLAG := $(if $(findstring MINGW,$(UNAME_S))$(findstring MSYS,$(UNAME_S)),-D__USE_MINGW_ANSI_STDIO=1,)
CODEGEN_STRICT_CFLAGS = -O0 -Wall -Wextra -Werror -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY $(PREFIX_MAP_FLAG) $(MINGW_STDIO_FLAG) -Iinclude -I. -Isrc

CFLAGS = -O0 $(WARN_FLAGS) -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY $(PREFIX_MAP_FLAG) $(MINGW_STDIO_FLAG) -Iinclude -I.
LDFLAGS = -lm
ifneq ($(NO_STRIP),1)
ifneq ($(UNAME_S),Darwin)
LDFLAGS += -Wl,-s
endif
endif

STRIP_FLAGS := $(if $(filter Darwin,$(UNAME_S)),-x,--strip-all)

ifeq ($(BASELINE),1)
CFLAGS += -DZCC_BASELINE
endif
FAST_CFLAGS = -O2 -DNDEBUG $(WARN_FLAGS) -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY $(PREFIX_MAP_FLAG) $(MINGW_STDIO_FLAG) -Iinclude -I.
FORTIFY_PACK_DIR ?= fortify_zcc_clean
CORE_HEADERS = $(wildcard *.h include/*.h src/*.h src/opt/*.h src/evm/*.h src/zk/*.h src/quantum/*.h src/gfx/*.h) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc

PARTS = part1.c part0_pp.c part2.c part3.c ir.h ir_emit_dispatch.h sym_type_ast_ir.c part4.c zcc_ast_serializer.c part5.c part7_rust.c part6_arm.c part6_riscv.c part6_wasm.c part6_ptx.c ir.c ir_to_x86.c regalloc.c ir_telemetry_stub.c forgezero_receipt_stub.c zcc_layout.c zcc_layout_dump.c zcc_static_assert.c
PASSES = compiler_passes.c compiler_passes_ir.c ir_pass_manager.c ir_pass_warden.c ir_pass_taint.c ir_pass_healer.c ir_symbolic_cfg.c ir_dominance.c ir_ssa.c evm_lifter.c ir_vuln_tag.c ir_to_evm.c ir_evm_stack.c src/ir_lower_float.c src/x86_codegen_sse.c src/evm/decompiler.c src/evm/jit.c src/evm/symbolic.c src/evm/memory_v2.c src/evm/abi_extractor.c src/evm/jit_memory.c src/evm/proof_export.c src/evm/ipc_bridge.c src/evm/yul_weaver.c src/evm/yul_fixed_point.c src/evm/yul_frontend.c src/gfx/sdf_compiler.c src/gfx/mesh_warden.c src/evm/evm_symbolic_harness.c ir_telemetry.c zcc_telemetry.c src/zcc_oracle_substrate.c src/elf_emit.c src/codegen.c src/ir_serialization.c src/zcc_smt_prover.c src/gguf_emit.c src/zld.c src/zcc_resource_oracle.c transient_state.c zcc_lucky_alert_injector.c src/opt/ir_verify.c src/opt/zcc_ir_opt_helpers.c src/opt/instcombine_pass.c src/opt/instcombine_rules.c src/opt/instcombine_dispatch.c src/opt/sccp_pass.c src/opt/cfg_simplify_pass.c src/opt/clone_remap.c src/opt/loop_validator.c src/opt/loop_unroll_pass.c src/opt/inline_pass.c src/opt/pointer_ssa.c src/opt/prime_v2_regalloc_opt.c src/opt/q_licm_pass.c src/opt/cap_tripwire.c src/evm/evm2native_pass.c src/evm/evm2native_fuzzer.c src/zk/zk_air_trace.c src/zk/zk_witness_bridge.c src/zk/zk_stark_emit.c src/codegen/avxzkd_jit_x86.c src/engine/zcc_hyper_engine.c src/ai/bare_gguf_jit.c src/optics/optiqpu_emitter.c src/dynamic/oneiro_kernel.c src/crypto/fhe_encrypted_ssa.c src/crypto/lattice_guard.c src/concurrency/chrono_spec.c src/neuromorphic/zcc_neuromorphic.c src/vector/zcc_hyper_vector_db.c src/quantum/zcc_topological_qpu.c src/physics/zcc_celestial_nbody.c src/zk/zcc_pq_light_client.c src/security/zcc_enclave_seal.c src/wasm_emit.c src/arm64_codegen.c src/riscv_codegen.c src/win64_pe_emit.c src/quantum/zcc_qasm_parser.c src/quantum/zcc_qasm_sim.c src/quantum/zcc_qasm_stabilizer.c src/quantum/zcc_qasm_opt.c src/quantum/zcc_qasm_c_emit.c src/quantum/zcc_qasm_clifford_t.c src/zcc_binary_vector_engine.c src/part6_spirv.c
COMPAT_SMOKE_SRCS = \
	exp1_raytracer_simd.c \
	exp2_voxel_engine.c \
	exp3_audio_visualizer.c \
	exp4_vr_stereo.c \
	exp5_physics_engine.c \
	test_asm_real.c \
	test_vla.c \
	tests/test_abi.c \
	tests/test_asm_real.c \
	tests/regressions/t_zkaedi_rigging_regressions.c
COMPAT_EXTENDED_SRCS = $(COMPAT_SMOKE_SRCS) raytracer.c

.PHONY: all clean selfhost selfhost-fast verify-lexicon compat-smoke compat-extended compat-report compat-report-ci pp-crlf-gate fortify-ad fortify-ci fortify-snapshot fortify-recursive fortify-recursive-ci fortify-pack-init fortify-pack-preflight fortify-pack-layout fortify-pack-production fortify-pack-replay fortify-pack-clean supercharge-ad test test-float test-ir rust-front-smoke check-rust-c-ffi check-evm-lifter check-ir-vuln-tag check-forgezero-receipt check-ir-bridge-guard check-copy-const-prop verify-attestation verify-replay-pack verify-genome-diff genome_diff verify-lineage stability_observatory topology_bisector cross_genome build_ledger verify-stability verify-bisector verify-cross-genome verify-ledger runtime_probe behavioral_diff verify-runtime-probe impact_attribution function_ranker verify-impact-attribution health_report verify-golden freeze-golden zcc_calibration_corpus verify-calibration zjs test-zjs visualize-svg-diffs wasm-svg-bridge test_zcc_dag abi-lanes dream dream-auto apply-blueprints test-upgrade-div test-avxzkd fullcov check-fullcov


.SECONDARY: zcc zcc2 zcc3

# =========================================================================
# AVXzkd Supreme SIMD Engine Target
# =========================================================================
AVXZKD_CFLAGS = -O3 -mavx2 -mfma -fopenmp -Wall -Wextra -Iinclude -I.

# =========================================================================
# Freestanding OS Kernel Targets (zkernel)
# =========================================================================
.PHONY: kernel kernel-stage2 kernel-stage3 kernel-verify test-quantum-dex-avx2 test-py-quantum-dex

# =========================================================================
# Fused Quantum-Compiler Subsystem Targets
# =========================================================================
.PHONY: test-quantum-unified test-py-quantum-unified

# =========================================================================
# libcurl 8.7.1 Sovereign Verification Target
# =========================================================================
.PHONY: curl-verify

# =========================================================================
# CQAS Quantum-Superposition Self-Synthesizing JIT Target
# =========================================================================
.PHONY: test-cqas-superposition

# =========================================================================
# Multi-Threaded Cache-Tiled AVX2 Parallel Dispatch Target
# =========================================================================
.PHONY: test-parallel-dispatch

# =========================================================================
# ZCC Triton GPU C-Native Bridge Target
# =========================================================================
.PHONY: test-triton-bridge

# =========================================================================
# ZCC Topological QPU Non-Abelian Majorana Braid Target
# =========================================================================
.PHONY: test-topological-qpu

.PHONY: test-qasm-stabilizer

# =========================================================================
# ZKAEDI Temporal Drift Substrate Target
# =========================================================================
.PHONY: test-temporal-drift pico-hil-verify wots-zk-verify

# =========================================================================
# Milestone 23: Native Blackwell PTX / SM 12.0 Direct Tensor Backend Target
# =========================================================================
.PHONY: blackwell-tensor-verify

# =========================================================================
# Milestone 24: Unified Sovereign Observatory Live JIT WebSocket Bridge
# =========================================================================
.PHONY: observatory-ws-verify



# =========================================================================
# ZCC Multi-Architecture Quantum Hybrid Dispatcher Target
# =========================================================================
.PHONY: test-multi-arch-qasm

# =========================================================================
# ZCC OpenQASM 3.0 Dynamic Feed-Forward & Surface-17 QEC Target
# =========================================================================
.PHONY: test-qasm3-surface-qec

# =========================================================================
# ZCC Hardware-Intrinsic Fault-Tolerant QEC Syndrome Decoder Target
# =========================================================================
.PHONY: test-qec-decoder

# =========================================================================
# ZCC Microarchitectural Profiler & RAPL Energy Harvester Target
# =========================================================================
.PHONY: test-perf-energy

# =========================================================================
# ZCC Sovereign Hardening Shield Target (H1-H5)
# =========================================================================
.PHONY: test-sovereign-hardening

# =========================================================================
# ZCC Sovereign 8-Tier Hardware Benchmark Gauntlet
# =========================================================================
.PHONY: benchmark-all competition-arena


# =========================================================================
# ZCC HyperVectorDB & Binary Vector Engine Targets (V1-V5, B1-B4)
# =========================================================================
.PHONY: test-hyper-vector-db test-binary-vector-engine

# =========================================================================
# ZCC AI Tensor SSA & Polyhedral Engine Target (T1-T5)
# =========================================================================
.PHONY: test-ai-tensor-ir

# =========================================================================
# ZCC Mixed-Precision Quantization Optimizer Target (Q1-Q5)
# =========================================================================
.PHONY: test-mixed-precision-quant

# =========================================================================
# ZCC Speculative NPU/GPU Asynchronous DMA Ring Scheduler (R1-R5)
# =========================================================================
.PHONY: test-speculative-dma-ring

# =========================================================================
# ZCC FlashAttention Tiled AVX2 Multi-Head Attention Target (A1-A5)
# =========================================================================
.PHONY: test-flash-attention-avx2

# =========================================================================
# ZKAEDI Prime Omega Native ZCC Standalone Target
# =========================================================================
.PHONY: test-prime-omega

# =========================================================================
# Fused Grand-Slam Sovereign Gauntlet Target
# =========================================================================
.PHONY: fuse-all-gauntlet
.PHONY: selfhost-sovereign

.PHONY: incident-pack incident-pack-ci chmod-scripts

# === CANONICAL MACHINE VERIFICATION INFRASTRUCTURE ===
.PHONY: verify verify-self-test verify-wsl verify-fast verify-reproducible evidence

.PHONY: boundary-gates selfhost-raw
.PHONY: test-zjs
.PHONY: visualize-svg-diffs
.PHONY: wasm-svg-bridge

# === ZCC OPENQASM 2.0 VERIFICATION SUITE ===
.PHONY: check-qasm check-qasm-opt check-qasm-c check-qasm-gauntlet

.PHONY: check-quantum-dsp

# === LAYER 2: ZERO-KNOWLEDGE PROVER (SP1 / riscv32im) ===
.PHONY: check-quantum-zk-riscv check-quantum-zk-sp1 quantum-zk-guest

QUANTUM_SIM_C = examples/quantum_walk_16node_sim.c
QUANTUM_RISCV_ELF = examples/quantum_walk_16node_sim_riscv.elf

.PHONY: sp1-prove-diff sp1-prove-local sp1-prove-network sp1-vkey

.PHONY: test-foundry-quantum deploy-anvil-quantum

# === LAYER 3: ON-CHAIN SETTLEMENT (Pure Yul / EVM) ===
.PHONY: check-quantum-yul gas-profile-quantum-yul check-quantum-pipeline-all

YUL_CONTRACT = contracts/QuantumSettlement.yul
YUL_BIN = artifacts/QuantumSettlement.bin

# === ZCC PROMPT GUARD V4 INTEGRATION ===
.PHONY: prompt-guard-verify

.PHONY: test-xmm

.PHONY: readme

# === SWARMDECOMPILE TARGETS ===
.PHONY: swarm-fuzz swarm-fuzz-clean

# === RELEASE GATES ===
.PHONY: release-gate courtroom-gate ci-gate


# === BOUNDARY CONTRACT PACK ===
.PHONY: boundaries-validate boundaries-matrix boundaries-test evidence-report workflows-validate

.PHONY: max-day1 max-quality max-perf max-audit max-report max-all max-all-with-day1

OWNER_REPO ?= invariantzkaedi/zcc-bootstrap-compiler
BASE ?= build/base/zcc
CAND ?= build/cand/zcc
SUITE ?= benchmarks/list.txt

OPT_SRCS = src/opt/zcc_opt_main.c src/opt/ir_parser.c src/opt/ir_verify.c src/opt/zcc_ir_opt_helpers.c src/opt/instcombine_pass.c src/opt/instcombine_rules.c src/opt/instcombine_dispatch.c src/opt/sccp_pass.c src/opt/cfg_simplify_pass.c src/opt/clone_remap.c src/opt/loop_validator.c src/opt/loop_unroll_pass.c src/opt/inline_pass.c src/opt/q_licm_pass.c src/opt/cap_tripwire.c

VERIFY_SRCS = src/opt/zcc_verify_main.c src/opt/ir_parser.c src/opt/ir_verify.c

.PHONY: gate-red gate-fault gate-green test-qopt verify-argon4 verify-differential rebuild-m5-2 test-quad-isa

.PHONY: selfhost-win64-sovereign selfhost-wasm test-quad-elf-sovereign build-lua-wasm build-sqlite-wasm test-wasm-lua-sqlite build-wasm-playground test-wasm-playground build-doom-wasm test-wasm-doom build-quickjs-wasm test-wasm-quickjs test-wasm-setjmp build-micropython-wasm test-wasm-micropython build-lua-win64 build-sqlite-win64 test-win64-lua-sqlite build-quickjs-win64 build-micropython-win64 build-doom-win64 test-win64-quickjs-micropython test-win64-doom build-gpu-win64 test-win64-gpu-ptx build-gpu-llm-win64 test-win64-gpu-llm test-win64-gpu-aot-gguf build-gpu-llm-dll-win64 test-win64-gpu-track17 build-gpu-llm-server-win64 test-win64-gpu-track18 build-gpu-lora-win64 test-win64-gpu-track19 build-gpu-lora-studio-win64 test-win64-gpu-track20 build-gpu-qllm-win64 test-win64-gpu-qllm test-win64-gpu-qllm-v2 test-win64-gpu-qllm-v3 test-win64-gpu-qllm-v4 test-win64-sovereign-suite

# ─── Gate 4 Target Harnesses (SQLite, QuickJS, MicroPython, DOOM, QEMU, Valgrind) ─
.PHONY: test-sqlite test-quickjs test-micropython test-doom qemu valgrind

# ─── Track 21A — Portable Verified Compute Foundation ─────────────────────────
.PHONY: track21a-build track21a-ptx track21a-c-suite track21a-diff track21a-mutate track21a-verify

# ─── Track 21B — Portable Verified SPIR-V & Vulkan Compute Backend ──────────
.PHONY: track21b-build track21b-spirv track21b-c-suite track21b-diff track21b-mutate track21b-verify track21b-hw-dzn

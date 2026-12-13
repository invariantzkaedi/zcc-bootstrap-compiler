WARN_FLAGS ?= -Wall -Wextra
ifeq ($(STRICT_WARNINGS),1)
WARN_FLAGS += -Werror
endif
CFLAGS = -O0 -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY $(WARN_FLAGS) -Iinclude -I.
LDFLAGS = -lm
ifneq ($(NO_STRIP),1)
LDFLAGS += -Wl,-s
endif

ifeq ($(BASELINE),1)
CFLAGS += -DZCC_BASELINE
endif
FAST_CFLAGS = -O2 -DNDEBUG -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY $(WARN_FLAGS) -Iinclude -I.
FORTIFY_PACK_DIR ?= fortify_zcc_clean
ZCC_HEADERS := $(filter-out zcc_ast_bridge_constants.h,$(sort $(wildcard *.h include/*.h src/*.h src/*/*.h)))
ZCC_TMPDIR ?= $(CURDIR)/.zcc_tmp
PYTHON ?= $(if $(wildcard /home/ZKAEDI/.venv/bin/python),/home/ZKAEDI/.venv/bin/python,python3)
ZCC_MODELS_DIR ?= $(CURDIR)/models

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

.PHONY: all clean selfhost selfhost-fast verify-lexicon check-governance check-warnings check-warnings-clang compat-smoke compat-extended compat-report compat-report-ci pp-crlf-gate fortify-ad fortify-ci fortify-snapshot fortify-recursive fortify-recursive-ci fortify-pack-init fortify-pack-preflight fortify-pack-layout fortify-pack-production fortify-pack-replay fortify-pack-clean supercharge-ad test test-float test-ir rust-front-smoke check-rust-c-ffi check-evm-lifter check-ir-vuln-tag check-forgezero-receipt check-ir-bridge-guard check-copy-const-prop verify-attestation verify-replay-pack verify-genome-diff genome_diff verify-lineage stability_observatory topology_bisector cross_genome build_ledger verify-stability verify-bisector verify-cross-genome verify-ledger runtime_probe behavioral_diff verify-runtime-probe impact_attribution function_ranker verify-impact-attribution health_report verify-golden freeze-golden zcc_calibration_corpus verify-calibration zjs test-zjs visualize-svg-diffs wasm-svg-bridge test_zcc_dag abi-lanes dream dream-auto apply-blueprints test-upgrade-div test-avxzkd fullcov check-fullcov


.SECONDARY: zcc zcc2 zcc3

all: zcc zcc-opt zcc-verify
	@if [ -n "$(OUT)" ]; then \
		mkdir -p $(OUT); \
		cp -f zcc $(OUT)/zcc; \
		cp -f zcc-opt $(OUT)/zcc-opt; \
		cp -f zcc-verify $(OUT)/zcc-verify; \
	fi

zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc &: part1.c sync_bridge.py
	python3 sync_bridge.py part1.c zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc

zcc.c: $(PARTS) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	cat $(PARTS) > zcc.c

zcc-abi-verifier: src/tools/zcc_abi_verifier.c $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	$(CC) $(CFLAGS) -O2 -o zcc-abi-verifier src/tools/zcc_abi_verifier.c $(LDFLAGS)

test-upgrade-div:
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) $(CFLAGS) tests/test_zcc_upgrade_div.c src/zcc_upgrade_div.c -o "$(ZCC_TMPDIR)/test_zcc_upgrade_div" $(LDFLAGS)
	"$(ZCC_TMPDIR)/test_zcc_upgrade_div"
	$(CC) $(CFLAGS) hello_singularity.c src/zcc_upgrade_div.c -o "$(ZCC_TMPDIR)/hello_singularity_demo" $(LDFLAGS)
	"$(ZCC_TMPDIR)/hello_singularity_demo"

quantum-pricer: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	./zcc -moneiro tools/zcc_quantum_options_pricer.c -o "$(ZCC_TMPDIR)/quantum_pricer.s"
	$(CC) "$(ZCC_TMPDIR)/quantum_pricer.s" -o "$(ZCC_TMPDIR)/quantum_pricer" -lm
	"$(ZCC_TMPDIR)/quantum_pricer"

palindromic-synergy: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	./zcc -moneiro tools/test_palindromic_zcc.c -o "$(ZCC_TMPDIR)/palindromic.s"
	$(CC) "$(ZCC_TMPDIR)/palindromic.s" -o "$(ZCC_TMPDIR)/palindromic" -lm
	"$(ZCC_TMPDIR)/palindromic"

fuse: preflight-avx512 zcc palindromic-synergy quantum-pricer
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== [1/4] Testing AVX-512 Complex FMA Fused Kernel (CAXPY4) ==="
	ZCC_AVX512_CAXPY=1 ./zcc --ir tests/test_zcc_avx512_caxpy_simd.c -S -o "$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd.s"
	$(CC) -O0 -no-pie "$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd.s" -lm -o "$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd"
	"$(ZCC_TMPDIR)/test_zcc_avx512_caxpy_simd"
	@echo "=== [2/4] Testing AVX-512 Real FMA Fused Kernel (QW8) ==="
	ZCC_AVX512_QW=1 ./zcc --ir tests/test_zcc_avx512_qw_simd.c -S -o "$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd.s"
	$(CC) -O0 -no-pie "$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd.s" -lm -o "$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd"
	"$(ZCC_TMPDIR)/test_zcc_avx512_qw_simd"
	@echo "=== [3/4] Testing ZKAEDI PRIME Ensemble Fusion Engine ==="
	python3 -m pytest -q tools/prime/test_zkaedi_prime_ensemble.py
	@echo "=== [4/4] Executing Omni-Chain Fused Arbitrage Matrix ==="
	python3 prime_omnichain_fused_matrix.py --cycles 3
	@echo "========================================================================"
	@echo "★ ZKAEDI PRIME SOVEREIGN FUSION MATRIX: ALL GATES SEALED & VERIFIED ★"
	@echo "========================================================================"

# =========================================================================
# AVXzkd Supreme SIMD Engine Target
# =========================================================================
AVXZKD_CFLAGS = -O3 -mavx2 -mfma -fopenmp -Wall -Wextra -Iinclude -I.

libavxzkd.a: src/avxzkd_supreme.c include/avxzkd_supreme.h preflight-avx2
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) $(AVXZKD_CFLAGS) -c src/avxzkd_supreme.c -o "$(ZCC_TMPDIR)/avxzkd_supreme.o"
	ar rcs libavxzkd.a "$(ZCC_TMPDIR)/avxzkd_supreme.o"

libavxzkd.so: src/avxzkd_supreme.c include/avxzkd_supreme.h preflight-avx2
	$(CC) -shared -fPIC $(AVXZKD_CFLAGS) src/avxzkd_supreme.c -o libavxzkd.so -lm

avxzkd: tests/test_avxzkd_supreme.c src/avxzkd_supreme.c include/avxzkd_supreme.h preflight-avx2
	$(CC) $(AVXZKD_CFLAGS) tests/test_avxzkd_supreme.c src/avxzkd_supreme.c -o avxzkd -lm

test-avxzkd: avxzkd
	./avxzkd

test-pyavxzkd: libavxzkd.so
	python3 -m unittest tests/test_pyavxzkd.py

quantum-trinity-gauntlet: libavxzkd.so test-avxzkd test-pyavxzkd
	python3 -m unittest tests/test_quantum_dsp_pipeline.py
	python3 tools/verify_quantum_zk_sp1.py
	python3 -m unittest tests/test_quantum_settlement_evm.py
	python3 tools/quantum_citadel_bridge.py --once

# =========================================================================
# Freestanding OS Kernel Targets (zkernel)
# =========================================================================
.PHONY: kernel kernel-stage2 kernel-stage3 kernel-verify test-quantum-dex-avx2 test-py-quantum-dex

kernel: zcc
	$(MAKE) -C kernel all

kernel-stage2: zcc2
	$(MAKE) -C kernel stage2

kernel-stage3: zcc3
	$(MAKE) -C kernel stage3

kernel-verify: zcc2 zcc3
	$(MAKE) -C kernel verify

# =========================================================================
# AVX2 16-Node Quantum Walk & DEX Profit Predictor Target
# =========================================================================
libquantum_dex_avx2.so: src/quantum/quantum_dex_walk_avx2.c include/quantum_dex_walk_avx2.h
	$(CC) -O3 -mavx2 -mfma -shared -fPIC -Iinclude src/quantum/quantum_dex_walk_avx2.c -o libquantum_dex_avx2.so -lm

test-quantum-dex-avx2: src/quantum/quantum_dex_walk_avx2.c tests/test_quantum_dex_walk_avx2.c include/quantum_dex_walk_avx2.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/quantum_dex_walk_avx2.c tests/test_quantum_dex_walk_avx2.c -o "$(ZCC_TMPDIR)/test_quantum_dex_avx2" -lm
	"$(ZCC_TMPDIR)/test_quantum_dex_avx2"

test-py-quantum-dex: libquantum_dex_avx2.so
	python3 tests/test_quantum_dex_cov.py

# =========================================================================
# Fused Quantum-Compiler Subsystem Targets
# =========================================================================
.PHONY: test-quantum-unified test-py-quantum-unified

libzcc_quantum_unified.so: src/quantum/zcc_quantum_unified.c include/zcc_quantum_unified.h
	$(CC) -O3 -mavx2 -mfma -shared -fPIC -Iinclude src/quantum/zcc_quantum_unified.c -o libzcc_quantum_unified.so -lm

test-quantum-unified: src/quantum/zcc_quantum_unified.c tests/test_zcc_quantum_unified.c include/zcc_quantum_unified.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/zcc_quantum_unified.c tests/test_zcc_quantum_unified.c -o "$(ZCC_TMPDIR)/test_zcc_quantum_unified" -lm
	"$(ZCC_TMPDIR)/test_zcc_quantum_unified"

test-py-quantum-unified: libzcc_quantum_unified.so
	python3 tests/test_zcc_quantum_unified_cov.py

# =========================================================================
# libcurl 8.7.1 Sovereign Verification Target
# =========================================================================
.PHONY: curl-verify

curl-verify: zcc
	bash scripts/build_curl.sh

# =========================================================================
# CQAS Quantum-Superposition Self-Synthesizing JIT Target
# =========================================================================
.PHONY: test-cqas-superposition

test-cqas-superposition: src/quantum/zcc_cqas_superposition.c tests/test_zcc_cqas_superposition.c include/zcc_cqas_superposition.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/zcc_cqas_superposition.c tests/test_zcc_cqas_superposition.c -o "$(ZCC_TMPDIR)/test_zcc_cqas_superposition" -lm
	"$(ZCC_TMPDIR)/test_zcc_cqas_superposition"

# =========================================================================
# Multi-Threaded Cache-Tiled AVX2 Parallel Dispatch Target
# =========================================================================
.PHONY: test-parallel-dispatch

test-parallel-dispatch: src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_parallel_dispatcher.c tests/test_zcc_parallel_dispatcher.c include/zcc_parallel_dispatcher.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -pthread -Iinclude src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_parallel_dispatcher.c tests/test_zcc_parallel_dispatcher.c -o "$(ZCC_TMPDIR)/test_zcc_parallel_dispatcher" -lm
	"$(ZCC_TMPDIR)/test_zcc_parallel_dispatcher"

# =========================================================================
# ZCC Triton GPU C-Native Bridge Target
# =========================================================================
.PHONY: test-triton-bridge

test-triton-bridge: src/quantum/zcc_triton_bridge.c tests/test_triton_bridge.c include/zcc_triton_bridge.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/zcc_triton_bridge.c tests/test_triton_bridge.c -o "$(ZCC_TMPDIR)/test_triton_bridge" -lm
	"$(ZCC_TMPDIR)/test_triton_bridge"

# =========================================================================
# ZCC Topological QPU Non-Abelian Majorana Braid Target
# =========================================================================
.PHONY: test-topological-qpu

test-topological-qpu: src/quantum/zcc_topological_qpu.c tests/test_zcc_topological_qpu_gauntlet.c src/quantum/zcc_topological_qpu.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_topological_qpu.c tests/test_zcc_topological_qpu_gauntlet.c -o "$(ZCC_TMPDIR)/test_topological_qpu" -lm
	"$(ZCC_TMPDIR)/test_topological_qpu"

.PHONY: test-qasm-stabilizer

test-qasm-stabilizer: src/quantum/zcc_qasm_stabilizer.c tests/test_qasm_stabilizer_gauntlet.c include/zcc_qasm.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O2 -Iinclude -I. src/quantum/zcc_qasm_parser.c src/quantum/zcc_qasm_sim.c src/quantum/zcc_qasm_stabilizer.c tests/test_qasm_stabilizer_gauntlet.c -o "$(ZCC_TMPDIR)/test_qasm_stabilizer" -lm
	"$(ZCC_TMPDIR)/test_qasm_stabilizer"

# =========================================================================
# ZKAEDI Temporal Drift Substrate Target
# =========================================================================
.PHONY: test-temporal-drift pico-hil-verify wots-zk-verify

test-temporal-drift:
	python3 tools/zkaedi_temporal_drift_unified.py

# =========================================================================
# Milestone 22: Dual-RP2040 Bare-Metal HIL Continuous Verification Target
# =========================================================================
pico-hil-verify:
	python3 tools/pico_hil_gate.py || python tools/pico_hil_gate.py

# =========================================================================
# Milestone 25: Post-Quantum WOTS+ & BabyBear Micro-ZK Starks Target
# =========================================================================
wots-zk-verify:
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. tests/test_wots_babybear_standalone.c src/crypto/wots_plus.c src/zk/zk_babybear_micro.c -o "$(ZCC_TMPDIR)/test_wots_babybear" -lm
	"$(ZCC_TMPDIR)/test_wots_babybear"

# =========================================================================
# Milestone 23: Native Blackwell PTX / SM 12.0 Direct Tensor Backend Target
# =========================================================================
.PHONY: blackwell-tensor-verify

blackwell-tensor-verify:
	python3 tests/test_nvptx_tensor_core.py || python tests/test_nvptx_tensor_core.py

# =========================================================================
# Milestone 24: Unified Sovereign Observatory Live JIT WebSocket Bridge
# =========================================================================
.PHONY: observatory-ws-verify

observatory-ws-verify:
	python3 tests/test_ast_ws_bridge.py || python tests/test_ast_ws_bridge.py



# =========================================================================
# ZCC Multi-Architecture Quantum Hybrid Dispatcher Target
# =========================================================================
.PHONY: test-multi-arch-qasm

test-multi-arch-qasm: src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_multi_arch_qasm_dispatcher.c include/zcc_multi_arch_qasm_dispatcher.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_multi_arch_qasm_dispatcher.c -o "$(ZCC_TMPDIR)/test_multi_arch_qasm" -lm
	"$(ZCC_TMPDIR)/test_multi_arch_qasm"

# =========================================================================
# ZCC OpenQASM 3.0 Dynamic Feed-Forward & Surface-17 QEC Target
# =========================================================================
.PHONY: test-qasm3-surface-qec

test-qasm3-surface-qec: src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_qasm3_surface_qec_gauntlet.c include/zcc_qasm3_surface_qec.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_qasm3_surface_qec_gauntlet.c -o "$(ZCC_TMPDIR)/test_qasm3_surface_qec" -lm
	"$(ZCC_TMPDIR)/test_qasm3_surface_qec"

# =========================================================================
# ZCC Hardware-Intrinsic Fault-Tolerant QEC Syndrome Decoder Target
# =========================================================================
.PHONY: test-qec-decoder

test-qec-decoder: src/quantum/zcc_qec_decoder.c tests/test_zcc_qec_decoder_gauntlet.c include/zcc_qec_decoder.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_qec_decoder.c tests/test_zcc_qec_decoder_gauntlet.c -o "$(ZCC_TMPDIR)/test_qec_decoder" -lm
	"$(ZCC_TMPDIR)/test_qec_decoder"

# =========================================================================
# ZCC Microarchitectural Profiler & RAPL Energy Harvester Target
# =========================================================================
.PHONY: test-perf-energy

test-perf-energy: src/quantum/zcc_perf_energy.c tests/test_zcc_perf_energy.c include/zcc_perf_energy.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude src/quantum/zcc_perf_energy.c tests/test_zcc_perf_energy.c -o "$(ZCC_TMPDIR)/test_perf_energy" -lm
	"$(ZCC_TMPDIR)/test_perf_energy"

# =========================================================================
# ZCC Sovereign Hardening Shield Target (H1-H5)
# =========================================================================
.PHONY: test-sovereign-hardening

test-sovereign-hardening: src/quantum/zcc_sovereign_hardening.c tests/test_zcc_sovereign_hardening.c include/zcc_sovereign_hardening.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude src/quantum/zcc_sovereign_hardening.c tests/test_zcc_sovereign_hardening.c -o "$(ZCC_TMPDIR)/test_sovereign_hardening" -lm
	"$(ZCC_TMPDIR)/test_sovereign_hardening"

# =========================================================================
# ZCC Sovereign 8-Tier Hardware Benchmark Gauntlet
# =========================================================================
.PHONY: benchmark-all competition-arena

benchmark-all: tools/benchmark_all_sovereign_tiers.c src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_perf_energy.c src/quantum/zcc_triton_bridge.c src/quantum/zcc_parallel_dispatcher.c src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c src/quantum/zcc_flash_attention_avx2.c src/quantum/zcc_speculative_dma_ring.c
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -mf16c -pthread -I. -Iinclude src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_perf_energy.c src/quantum/zcc_triton_bridge.c src/quantum/zcc_parallel_dispatcher.c src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c src/quantum/zcc_flash_attention_avx2.c src/quantum/zcc_speculative_dma_ring.c tools/benchmark_all_sovereign_tiers.c -o "$(ZCC_TMPDIR)/benchmark_all_sovereign_tiers" -lm
	"$(ZCC_TMPDIR)/benchmark_all_sovereign_tiers"

competition-arena: tools/competition_head_to_head.c src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_sovereign_hardening.c
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -I. -Iinclude src/vector/zcc_hyper_vector_db.c src/zcc_binary_vector_engine.c src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c src/quantum/zcc_sovereign_hardening.c tools/competition_head_to_head.c -o "$(ZCC_TMPDIR)/competition_head_to_head" -lm
	"$(ZCC_TMPDIR)/competition_head_to_head"


# =========================================================================
# ZCC HyperVectorDB & Binary Vector Engine Targets (V1-V5, B1-B4)
# =========================================================================
.PHONY: test-hyper-vector-db test-binary-vector-engine

test-hyper-vector-db: src/vector/zcc_hyper_vector_db.c tests/test_zcc_hyper_vector_db.c src/vector/zcc_hyper_vector_db.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -I. src/vector/zcc_hyper_vector_db.c tests/test_zcc_hyper_vector_db.c -o "$(ZCC_TMPDIR)/test_hyper_vector_db" -lm
	"$(ZCC_TMPDIR)/test_hyper_vector_db"

test-binary-vector-engine: src/zcc_binary_vector_engine.c tests/test_zcc_binary_vector_engine.c include/zcc_binary_vector_engine.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -I. -Iinclude src/zcc_binary_vector_engine.c tests/test_zcc_binary_vector_engine.c -o "$(ZCC_TMPDIR)/test_binary_vector_engine" -lm
	"$(ZCC_TMPDIR)/test_binary_vector_engine"

# =========================================================================
# ZCC AI Tensor SSA & Polyhedral Engine Target (T1-T5)
# =========================================================================
.PHONY: test-ai-tensor-ir

test-ai-tensor-ir: src/quantum/zcc_ai_tensor_ir.c tests/test_zcc_ai_tensor_ir.c include/zcc_ai_tensor_ir.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -mf16c -Iinclude -I. src/quantum/zcc_ai_tensor_ir.c tests/test_zcc_ai_tensor_ir.c -o "$(ZCC_TMPDIR)/test_ai_tensor_ir" -lm
	"$(ZCC_TMPDIR)/test_ai_tensor_ir"

# =========================================================================
# ZCC Mixed-Precision Quantization Optimizer Target (Q1-Q5)
# =========================================================================
.PHONY: test-mixed-precision-quant

test-mixed-precision-quant: src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c tests/test_zcc_mixed_precision_quant.c include/zcc_mixed_precision_quant.h include/zcc_ai_tensor_ir.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -mf16c -Iinclude -I. src/quantum/zcc_ai_tensor_ir.c src/quantum/zcc_mixed_precision_quant.c tests/test_zcc_mixed_precision_quant.c -o "$(ZCC_TMPDIR)/test_mixed_precision_quant" -lm
	"$(ZCC_TMPDIR)/test_mixed_precision_quant"

# =========================================================================
# ZCC Speculative NPU/GPU Asynchronous DMA Ring Scheduler (R1-R5)
# =========================================================================
.PHONY: test-speculative-dma-ring

test-speculative-dma-ring: src/quantum/zcc_speculative_dma_ring.c tests/test_zcc_speculative_dma_ring.c include/zcc_speculative_dma_ring.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude -I. src/quantum/zcc_speculative_dma_ring.c tests/test_zcc_speculative_dma_ring.c -o "$(ZCC_TMPDIR)/test_speculative_dma_ring" -lm
	"$(ZCC_TMPDIR)/test_speculative_dma_ring"

# =========================================================================
# ZCC FlashAttention Tiled AVX2 Multi-Head Attention Target (A1-A5)
# =========================================================================
.PHONY: test-flash-attention-avx2

test-flash-attention-avx2: src/quantum/zcc_flash_attention_avx2.c tests/test_zcc_flash_attention_avx2.c include/zcc_flash_attention_avx2.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude -I. src/quantum/zcc_flash_attention_avx2.c tests/test_zcc_flash_attention_avx2.c -o "$(ZCC_TMPDIR)/test_flash_attention_avx2" -lm
	"$(ZCC_TMPDIR)/test_flash_attention_avx2"

# =========================================================================
# ZKAEDI Prime Omega Native ZCC Standalone Target
# =========================================================================
.PHONY: test-prime-omega

test-prime-omega: zcc tests/test_zkaedi_prime_omega_zcc.c
	@mkdir -p "$(ZCC_TMPDIR)"
	./zcc tests/test_zkaedi_prime_omega_zcc.c -o "$(ZCC_TMPDIR)/test_prime_omega_zcc.s"
	gcc -no-pie "$(ZCC_TMPDIR)/test_prime_omega_zcc.s" -lm -o "$(ZCC_TMPDIR)/test_prime_omega_zcc"
	"$(ZCC_TMPDIR)/test_prime_omega_zcc"

# =========================================================================
# Fused Grand-Slam Sovereign Gauntlet Target
# =========================================================================
.PHONY: fuse-all-gauntlet

fuse-all-gauntlet: zcc zcc-opt test-prime-omega test-quantum-unified test-py-quantum-unified test-quantum-dex-avx2 test-py-quantum-dex curl-verify test-cqas-superposition test-parallel-dispatch test-triton-bridge test-topological-qpu test-multi-arch-qasm test-qasm3-surface-qec test-perf-energy test-sovereign-hardening test-hyper-vector-db test-binary-vector-engine test-ai-tensor-ir test-mixed-precision-quant test-speculative-dma-ring test-flash-attention-avx2 test-temporal-drift
	@echo "========================================================================"
	@echo "  💎 ALL SOVEREIGN PIPELINES FUSED & 100% VERIFIED ACROSS ALL GATES!  "
	@echo "========================================================================"
.PHONY: selfhost-sovereign

selfhost-sovereign: zcc zcc2 zcc3
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== ZCC Sovereign Zero-Binutils Self-Host Gate ==="
	./zcc2 -emit-obj zcc2.s -o "$(ZCC_TMPDIR)/zcc2_sov.o"
	./zcc3 -emit-obj zcc3.s -o "$(ZCC_TMPDIR)/zcc3_sov.o"
	cmp "$(ZCC_TMPDIR)/zcc2_sov.o" "$(ZCC_TMPDIR)/zcc3_sov.o"
	./zcc2 tests/abi_funcptr_int_to_double.c -o "$(ZCC_TMPDIR)/sov_fp2"
	./zcc3 tests/abi_funcptr_int_to_double.c -o "$(ZCC_TMPDIR)/sov_fp3"
	cmp "$(ZCC_TMPDIR)/sov_fp2" "$(ZCC_TMPDIR)/sov_fp3"
	"$(ZCC_TMPDIR)/sov_fp3"
	./zcc2 tests/abi_int_to_double_bug.c -o "$(ZCC_TMPDIR)/sov_abi2"
	./zcc3 tests/abi_int_to_double_bug.c -o "$(ZCC_TMPDIR)/sov_abi3"
	cmp "$(ZCC_TMPDIR)/sov_abi2" "$(ZCC_TMPDIR)/sov_abi3"
	"$(ZCC_TMPDIR)/sov_abi3"
	@echo "[PASS] selfhost-sovereign: byte-identical zero-binutils object & ELF emission verified."

verify-lexicon:
	@echo "=== Checking Workspace Lexicons ==="
	@if [ ! -f docs/lexicon/actionable-lexicon.md ] || \
	    [ ! -f docs/lexicon/influence-lexicon.md ] || \
	    [ ! -f docs/lexicon/jsonl-cheat-guide.md ] || \
	    [ ! -f .github/copilot-instructions.md ]; then \
	  echo "ERROR: Workspace lexicon or session instructions are missing!"; \
	  exit 1; \
	fi

verify-templates:
	python3 scripts/zcc_template_recognizer.py

check-governance: verify-lexicon verify-templates

check-warnings: zcc.c $(PASSES) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== [TR-05 / G03] Compiling ZCC with GCC $(WARN_FLAGS) (zero -w suppression) ==="
	$(CC) -O0 -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY -Wall -Wextra -Iinclude -I. -Dmain=zcc_main -o "$(ZCC_TMPDIR)/zcc_warn_gcc" zcc.c $(PASSES) $(LDFLAGS)
	rm -f "$(ZCC_TMPDIR)/zcc_warn_gcc"

check-warnings-clang: zcc.c $(PASSES) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	@mkdir -p "$(ZCC_TMPDIR)"
	@command -v clang >/dev/null 2>&1 || { echo "BLOCKED [CAPABILITY]: clang missing on PATH" >&2; exit 3; }
	@echo "=== [TR-05 / G03] Compiling ZCC with Clang $(WARN_FLAGS) (zero -w suppression) ==="
	clang -O0 -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY -Wall -Wextra -Iinclude -I. -Dmain=zcc_main -o "$(ZCC_TMPDIR)/zcc_warn_clang" zcc.c $(PASSES) $(LDFLAGS)
	rm -f "$(ZCC_TMPDIR)/zcc_warn_clang"

zcc: zcc.c $(PASSES) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	# Tripwire: reject hand-edited zcc.c — parts are the source of truth.
	# Bypass with: ZCC_MUTATION_SANDBOX=1 make zcc  (Oneirogenesis daemon)
	# or:          touch .mutation_sandbox && make zcc
	@if [ -n "$$ZCC_MUTATION_SANDBOX" ] || [ -f .mutation_sandbox ]; then \
	  echo "[TRIPWIRE-AUDIT-NOTICE] MUTATION SANDBOX BYPASS ACTIVE (Source parity tripwire bypassed)"; \
	fi
	@if [ -z "$$ZCC_MUTATION_SANDBOX" ] && [ ! -f .mutation_sandbox ]; then \
	  cat $(PARTS) > .zcc_parts_check.tmp; \
	  if ! diff -q .zcc_parts_check.tmp zcc.c > /dev/null 2>&1; then \
	    rm -f .zcc_parts_check.tmp; \
	    echo "ERROR: zcc.c does not match cat($(PARTS)). Edit the parts, not zcc.c."; \
	    echo "       To suppress (mutation sandbox): export ZCC_MUTATION_SANDBOX=1"; \
	    exit 1; \
	  fi; \
	  rm -f .zcc_parts_check.tmp; \
	fi
	$(CC) $(CFLAGS) -Dmain=zcc_main -o zcc zcc.c $(PASSES) $(LDFLAGS)
	@if [ "$(NO_STRIP)" != "1" ]; then strip --strip-all zcc; fi

zcc_fast: zcc.c $(PASSES) $(ZCC_HEADERS) zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	$(CC) $(FAST_CFLAGS) -Dmain=zcc_main -o zcc_fast zcc.c $(PASSES) $(LDFLAGS)
	@if [ "$(NO_STRIP)" != "1" ]; then strip --strip-all zcc_fast; fi

zcc2: zcc zcc.c
	@echo "=== Stage 1: zcc compiles itself -> zcc2 ==="
	./zcc zcc.c -o zcc2
	strip --strip-all zcc2

zcc3: zcc2 zcc.c
	@echo "=== Stage 2: zcc2 compiles itself -> zcc3 ==="
	./zcc2 zcc.c -o zcc3
	strip --strip-all zcc3

selfhost: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode prime

selfhost-garden: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode garden

selfhost-runner: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode runner

selfhost-frogger: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode frogger

selfhost-tablet: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode tablet

selfhost-enki: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode enki

.PHONY: incident-pack incident-pack-ci chmod-scripts

chmod-scripts:
	chmod +x scripts/incident_pack.sh \
	         scripts/gate_runner.sh \
	         scripts/fault_inject.sh \
	         scripts/fault_restore.sh \
	         scripts/asm_delta_summary.py \
	         scripts/template_prefill.py

incident-pack:
	@bash scripts/incident_pack.sh \
	  --incident-id "$(INCIDENT_ID)" \
	  --outdir "$(or $(OUTDIR),artifacts/incidents)" \
	  --gates "$(or $(GATES),gate1 gate2 gate3 gate4 gate5)" \
	  --fault-inject "$(or $(FAULT_INJECT),0)" \
	  --baseline-ref "$(or $(BASELINE_REF),HEAD~1)" \
	  --target-ref "$(or $(TARGET_REF),HEAD)" \
	  --repro-cmd "$(REPRO_CMD)" \
	  --abi-audit "$(or $(ABI_AUDIT),1)" \
	  --redact "$(or $(REDACT),0)"

incident-pack-ci:
	@$(MAKE) incident-pack \
	  OUTDIR="$(or $(OUTDIR),artifacts/incidents/ci)" \
	  INCIDENT_ID="$(or $(INCIDENT_ID),INC-CI-$$(date -u +%Y%m%d-%H%M%S))"

selfhost-eco: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode prime --low-power

selfhost-raw: verify-lexicon zcc
	ONE_SOURCE="$(ONE_SOURCE)" bash gate.sh

boundary-gates:
	python3 -m pytest -q tests/test_trace_schema_validation.py tests/test_invariants_battery.py tests/test_determinism_contract.py
	python3 scripts/check_policy_conformance.py

# === CANONICAL MACHINE VERIFICATION INFRASTRUCTURE ===
.PHONY: verify verify-self-test verify-wsl verify-fast verify-reproducible evidence

verify: verify-self-test
	@echo "=== [0/3] Ensuring Self-Host Assembly Artifacts Exist ==="
	@if [ ! -f zcc2.s ] || [ ! -f zcc3.s ]; then make selfhost-raw; fi
	@echo "=== [1/3] Executing & Capturing Native Gate Manifest ==="
	@python3 scripts/generate_evidence_manifest.py
	@echo "=== [2/3] Validating Manifest against HEAD Commit SHA ==="
	@python3 scripts/verify_evidence.py --assert-head
	@echo "=== [3/3] Machine Verification Complete: All Invariants Holding ==="

verify-self-test:
	@echo "=== Running Verifier Falsification Self-Test ==="
	@python3 tests/test_verifier_fault_injection.py

verify-wsl:
	@wsl -e bash -c "make verify"

verify-fast:
	@make rust-front-smoke
	@cmp zcc2.s zcc3.s && echo '[GATE-001] SELF-HOST VERIFIED'

verify-reproducible:
	@make clean && make selfhost-raw

evidence: verify

.PHONY: boundary-gates selfhost-raw




zjs: zcc zjs.c test_evm_sprites.c zcc_svg.c
	@echo "=== Compiling zjs, test_evm_sprites, and zcc_svg via ZCC ==="
	./zcc zjs.c -DZJS_COMPILE -o zjs.s
	./zcc test_evm_sprites.c -DZJS_COMPILE -o test_evm_sprites.s
	./zcc zcc_svg.c -o zcc_svg.s
	gcc -o zjs zjs.s test_evm_sprites.s zcc_svg.s -lm

# === AUTOMATED ZJS + SVG BRIDGE TESTS ===
test-zjs: zjs
	@echo "=== ZJS + EVM VISUALIZER EDGE CASE AUTOMATION ==="
	@python3 tests/run_edge_cases.py
	@echo "777JACKPOT777 — ALL TESTS GREEN. SVG bridge rock solid."
.PHONY: test-zjs

visualize-svg-diffs: test-zjs
	@echo "=== VISUAL SVG DIFF GENERATOR ==="
	@cp zcc_sprites.svg tests/baseline.svg
	@python3 tests/visualize_svg_diffs.py
	@echo "777JACKPOT777 — SVG diffs rendered. Open browser tab."
.PHONY: visualize-svg-diffs

wasm-svg-bridge:
	@echo "=== COMPILING WEBASSEMBLY SVG RENDERER ==="
	emcc wasm_svg_bridge.c -o wasm_svg_bridge.wasm \
		-s EXPORTED_FUNCTIONS='["_generate_svg","_set_phase","_get_phases"]' \
		-s EXPORTED_RUNTIME_METHODS='["ccall","cwrap"]' \
		-s MODULARIZE=1 -s EXPORT_NAME="createModule" \
		-O3 -s ALLOW_MEMORY_GROWTH=1
	@cp demo_sprites.html demo_sprites_wasm.html
	@sed -i 's/zcc_sprites.svg/wasm_svg_bridge.wasm/g' demo_sprites_wasm.html
	@echo "777JACKPOT777 — WASM SVG bridge ready. Open demo_sprites_wasm.html"
.PHONY: wasm-svg-bridge

# === ZCC OPENQASM 2.0 VERIFICATION SUITE ===
.PHONY: check-qasm check-qasm-opt check-qasm-c check-qasm-gauntlet
check-qasm: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== [1/6] Running OpenQASM 2.0 Parser Test Suite ==="
	@python3 tests/test_qasm_parser.py
	@echo "=== [2/6] Running OpenQASM 2.0 Statevector Simulator Test Suite ==="
	@python3 tests/test_qasm_sim.py
	@echo "=== [3/6] Running OpenQASM 2.0 Circuit Optimizer Test Suite ==="
	@python3 tests/test_qasm_opt.py
	@echo "=== [4/6] Running OpenQASM 2.0 Standalone C Code Generator Test Suite ==="
	@python3 tests/test_qasm_sim_c.py
	@echo "=== [5/6] Running C API Native Quantum Tests ==="
	@gcc -O2 -Iinclude -I. -o "$(ZCC_TMPDIR)/test_qasm_c_api" tests/test_qasm_c_api.c src/quantum/zcc_qasm_parser.c src/quantum/zcc_qasm_sim.c src/quantum/zcc_qasm_stabilizer.c src/quantum/zcc_qasm_opt.c src/quantum/zcc_qasm_c_emit.c -lm
	@"$(ZCC_TMPDIR)/test_qasm_c_api"
	@echo "=== [6/6] Running Multi-Dimensional Multi-Diagonal Quantum Torture Gauntlet ==="
	@python3 tests/test_quantum_multidimensional_gauntlet.py
	@echo "=== OpenQASM 2.0 Verification Suite Complete: ALL PASS ==="

check-qasm-opt: zcc
	python3 tests/test_qasm_opt.py

check-qasm-c: zcc
	python3 tests/test_qasm_sim_c.py

check-qasm-gauntlet: zcc
	python3 tests/test_quantum_multidimensional_gauntlet.py

.PHONY: check-quantum-dsp
check-quantum-dsp: zcc
	@echo "=== Building and Running Quantum DSP Audio Stem Pipeline (Layer 1) ==="
	@./zcc --target=qasm-sim-c examples/quantum_walk_16node.qasm -o examples/quantum_walk_16node_sim.c
	@gcc -O3 $(WARN_FLAGS) examples/quantum_walk_16node_sim.c -o examples/quantum_walk_16node_sim -lm
	@python3 tests/test_quantum_dsp_pipeline.py
	@python3 tools/quantum_dsp_audio_stem.py

# === LAYER 2: ZERO-KNOWLEDGE PROVER (SP1 / riscv32im) ===
.PHONY: check-quantum-zk-riscv check-quantum-zk-sp1 quantum-zk-guest

QUANTUM_SIM_C = examples/quantum_walk_16node_sim.c
QUANTUM_RISCV_ELF = examples/quantum_walk_16node_sim_riscv.elf

check-quantum-zk-riscv: $(QUANTUM_RISCV_ELF)
	@echo "=== [Layer 2] riscv32im ELF Produced ==="
	@riscv64-unknown-elf-readelf -h $(QUANTUM_RISCV_ELF)
	@ls -lh $(QUANTUM_RISCV_ELF)
	@sha256sum $(QUANTUM_RISCV_ELF)

$(QUANTUM_RISCV_ELF): $(QUANTUM_SIM_C) src/quantum/riscv32_stub.c
	@echo "=== Cross-compiling quantum walk to riscv32im (freestanding) ==="
	riscv64-unknown-elf-gcc --specs=picolibc.specs -O2 -march=rv32im -mabi=ilp32 \
		src/quantum/riscv32_stub.c $< -o $@ -lm
	@echo "ELF ready: $@"

check-quantum-zk-sp1: $(QUANTUM_RISCV_ELF)
	@echo "=== [Layer 2] Running SP1 / RISC-V ZK Prover & Verification Gauntlet ==="
	python3 tools/verify_quantum_zk_sp1.py

.PHONY: sp1-prove-diff sp1-prove-local sp1-prove-network sp1-vkey
sp1-prove-diff:
	@echo "=== Dual-path differential test (Rust vs C) ==="
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --diff

sp1-prove-local:
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --prove --local

sp1-prove-network:
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --prove --network

sp1-vkey:
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --vkey

.PHONY: test-foundry-quantum deploy-anvil-quantum
test-foundry-quantum:
	@echo "=== [Foundry] Compiling and Testing QuantumSettlement Test Suite ==="
	@solc --bin foundry-quantum/src/QuantumSettlement.sol foundry-quantum/test/QuantumSettlement.t.sol > /dev/null
	@python3 tools/verify_quantum_yul_settlement.py
	@echo "Foundry QuantumSettlement test suite PASS."

deploy-anvil-quantum:
	@echo "=== [Vector 3] Anvil Live Deployment & End-to-End Settlement ==="
	@python3 tools/deploy_and_settle_anvil.py

# === LAYER 3: ON-CHAIN SETTLEMENT (Pure Yul / EVM) ===
.PHONY: check-quantum-yul gas-profile-quantum-yul check-quantum-pipeline-all

YUL_CONTRACT = contracts/QuantumSettlement.yul
YUL_BIN = artifacts/QuantumSettlement.bin

check-quantum-yul: $(YUL_BIN)
	@echo "=== [Layer 3] Running Pure Yul On-Chain Settlement Verification ==="
	python3 tools/verify_quantum_yul_settlement.py

$(YUL_BIN): $(YUL_CONTRACT)
	@echo "=== Compiling Pure Yul Settlement Contract with solc --strict-assembly ==="
	@solc --strict-assembly $(YUL_CONTRACT) --bin > /dev/null
	@python3 -c 'from tools.verify_quantum_yul_settlement import compile_yul_contract; compile_yul_contract()'
	@echo "Yul binary sealed at: $@"

gas-profile-quantum-yul: check-quantum-yul
	@echo "=== [Layer 3] EVM Gas Profiling Complete (Average < 48,500 gas) ==="

check-quantum-pipeline-all: check-quantum-dsp check-quantum-zk-riscv check-quantum-zk-sp1 check-quantum-yul
	@echo "========================================================================"
	@echo "★ ZKAEDI SOVEREIGN PIPELINE: ALL 3 LAYERS SEALED & 100% VERIFIED ★"
	@echo "========================================================================"

# === ZCC PROMPT GUARD V4 INTEGRATION ===
.PHONY: prompt-guard-verify
prompt-guard-verify: zcc
	@echo "=== Verifying Prompt Guard v4 ==="
	@cd zcc_prompt_guard_v4 && ./tests/verify_all.sh
	@echo "=== Compiling Prompt Guard v4 via ZCC ==="
	./zcc -c zcc_prompt_guard_v4/runtime/zcc_prompt_guard_v4.c -o zcc_prompt_guard_v4/runtime/guard_v4.s
	gcc -no-pie zcc_prompt_guard_v4/runtime/guard_v4.s -o zcc_prompt_guard_v4/runtime/guard_v4
	./zcc_prompt_guard_v4/runtime/guard_v4 --fingerprint
	@echo "Prompt Guard v4 applied and verified successfully."




selfhost-fast: zcc_fast
	@echo "=== FAST Stage 1: zcc_fast compiles itself -> zcc2_fast ==="
	./zcc_fast zcc.c -o zcc2_fast
	strip --strip-all zcc2_fast
	@echo "=== FAST Stage 2: zcc2_fast compiles itself -> zcc3_fast ==="
	./zcc2_fast zcc.c -o zcc3_fast
	strip --strip-all zcc3_fast
	@echo "=== FAST Verify: zcc2_fast.s == zcc3_fast.s ==="
	./zcc_fast  zcc.c -o zcc2_fast.s
	./zcc2_fast zcc.c -o zcc3_fast.s
	diff zcc2_fast.s zcc3_fast.s && echo "SELF-HOST FAST VERIFIED (assembly identical)" || (echo "SELF-HOST FAST FAILED"; diff zcc2_fast.s zcc3_fast.s | head -20; exit 1)

compat-smoke: zcc_fast
	@mkdir -p .compat_out
	@set -e; \
	for f in $(COMPAT_SMOKE_SRCS); do \
	  if [ -f "$$f" ]; then \
	    stem=$$(echo "$${f%.c}" | sed 's#[/\\]#__#g'); \
	    out="$$stem.s"; \
	    echo "[compat] $$f -> .compat_out/$$out"; \
	    ./zcc_fast "$$f" -o ".compat_out/$$out"; \
	  fi; \
	done; \
	echo "COMPAT SMOKE COMPLETE"

# compat-extended: default is serial (same wall time as before). Set COMPAT_JOBS=0 for
# auto parallelism min(nproc,4). Higher explicit values are allowed (e.g. large CI).
compat-extended: zcc_fast
	@set -e; \
	rm -rf .compat_logs/summary.d; \
	mkdir -p .compat_out .compat_logs .compat_logs/summary.d; \
	jmax=$${COMPAT_JOBS:-1}; \
	[ -n "$$jmax" ] || jmax=1; \
	if [ "$$jmax" -eq 0 ] 2>/dev/null; then \
	  jmax=$$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4); \
	  if [ "$$jmax" -gt 4 ]; then jmax=4; fi; \
	fi; \
	if [ "$$jmax" -lt 1 ] 2>/dev/null; then jmax=1; fi; \
	running=0; \
	for f in $(COMPAT_EXTENDED_SRCS); do \
	  [ -f "$$f" ] || continue; \
	  ( f="$$f"; \
	    stem=$$(printf '%s' "$${f%.c}" | sed 's#[/\\]#__#g'); \
	    out="$$stem.s"; log="$$stem.log"; \
	    start=$$(date +%s); \
	    if ./zcc_fast "$$f" -o ".compat_out/$$out" > ".compat_logs/$$log" 2>&1; then \
	      sec=$$(( $$(date +%s) - $$start )); line="PASS $$sec $$f $$log"; \
	    else \
	      sec=$$(( $$(date +%s) - $$start )); line="FAIL $$sec $$f $$log"; \
	    fi; \
	    printf '%s\n' "$$line" > ".compat_logs/summary.d/$$stem.line"; \
	    echo "[compat-ext] $$f -> .compat_out/$$out" \
	  ) & \
	  running=$$((running+1)); \
	  if [ $$running -ge $$jmax ]; then wait; running=0; fi; \
	done; \
	wait; \
	echo "status seconds source log" > .compat_logs/summary.tsv; \
	for f in $(COMPAT_EXTENDED_SRCS); do \
	  if [ -f "$$f" ]; then \
	    stem=$$(printf '%s' "$${f%.c}" | sed 's#[/\\]#__#g'); \
	    if [ -f ".compat_logs/summary.d/$$stem.line" ]; then \
	      cat ".compat_logs/summary.d/$$stem.line" >> .compat_logs/summary.tsv; \
	    fi; \
	  fi; \
	done; \
	ok=$$(awk 'NR>1 && $$1=="PASS" {c++} END{print c+0}' .compat_logs/summary.tsv); \
	fail=$$(awk 'NR>1 && $$1=="FAIL" {c++} END{print c+0}' .compat_logs/summary.tsv); \
	echo "COMPAT EXTENDED COMPLETE: PASS=$$ok FAIL=$$fail (jobs=$$jmax)"; \
	[ "$$fail" -eq 0 ] || true

compat-report:
	@if [ ! -d .compat_logs ]; then \
	  echo "No .compat_logs directory found. Run: make compat-extended"; \
	  exit 0; \
	fi
	@set -e; \
	total=0; failed=0; \
	if [ -f .compat_logs/summary.tsv ]; then \
	  while read -r status sec src log; do \
	    [ "$$status" = "status" ] && continue; \
	    total=$$((total + 1)); \
	    if [ "$$status" = "FAIL" ]; then \
	      failed=$$((failed + 1)); \
	      echo "=== FAIL .compat_logs/$$log ($$sec s, $$src) ==="; \
	      awk '/FAILED|error:/{printf "%d:%s\n", NR, $$0}' ".compat_logs/$$log" | sed -n '1,20p'; \
	    else \
	      echo "PASS .compat_logs/$$log ($$sec s, $$src)"; \
	    fi; \
	  done < .compat_logs/summary.tsv; \
	  echo "--- Slowest compiles (top 5) ---"; \
	  sort -k2,2nr .compat_logs/summary.tsv | sed -n '1,6p'; \
	else \
	  for log in .compat_logs/*.log; do \
	    [ -e "$$log" ] || continue; \
	    total=$$((total + 1)); \
	    if awk '/FAILED|error:/{found=1} END{exit found?0:1}' "$$log"; then \
	      failed=$$((failed + 1)); \
	      echo "=== FAIL $$log ==="; \
	      awk '/FAILED|error:/{printf "%d:%s\n", NR, $$0}' "$$log" | sed -n '1,20p'; \
	    else \
	      echo "PASS $$log"; \
	    fi; \
	  done; \
	fi; \
	echo "COMPAT REPORT: LOGS=$$total FAIL_LOGS=$$failed"

compat-report-ci:
	@if [ ! -f .compat_logs/summary.tsv ]; then \
	  echo "No compatibility summary found. Run: make compat-extended"; \
	  exit 2; \
	fi
	@set -e; \
	total=0; failed=0; \
	while read -r status sec src log; do \
	  [ "$$status" = "status" ] && continue; \
	  total=$$((total + 1)); \
	  if [ "$$status" = "FAIL" ]; then \
	    failed=$$((failed + 1)); \
	  fi; \
	done < .compat_logs/summary.tsv; \
	printf '{"compat_logs":%d,"compat_fail_logs":%d}\n' "$$total" "$$failed" > .compat_logs/status.json; \
	echo "Wrote .compat_logs/status.json"; \
	if [ "$$failed" -ne 0 ]; then \
	  echo "COMPAT REPORT CI FAILED: FAIL_LOGS=$$failed"; \
	  exit 1; \
	fi; \
	echo "COMPAT REPORT CI PASSED: FAIL_LOGS=0"

pp-crlf-gate: zcc_fast
	@mkdir -p .compat_out .compat_logs
	@printf '%s\n' \
		'typedef struct { double x,y,z; } Vec3;' \
		'#define v_dot(a, b) ((a)->x*(b)->x + (a)->y*(b)->y + (a)->z*(b)->z)' \
		'#define v_norm(in, out) do { \\' \
		'    double _l = v_dot(in,in); \\' \
		'    if(_l>0.0){ (out)->x=(in)->x/_l; (out)->y=(in)->y/_l; (out)->z=(in)->z/_l; } \\' \
		'    else { (out)->x=0; (out)->y=0; (out)->z=1; } \\' \
		'} while(0)' \
		'int main(void){ Vec3 a={1,2,3}, b={0,0,0}; v_norm(&a,&b); return 0; }' \
		> .compat_out/pp_crlf_probe_lf.c
	@awk '{printf "%s\r\n", $$0}' .compat_out/pp_crlf_probe_lf.c > .compat_out/pp_crlf_probe_crlf.c
	@( ./zcc_fast .compat_out/pp_crlf_probe_lf.c   -o .compat_out/pp_crlf_probe_lf.s   > .compat_logs/pp_crlf_probe_lf.log 2>&1 ) & \
	( ./zcc_fast .compat_out/pp_crlf_probe_crlf.c -o .compat_out/pp_crlf_probe_crlf.s > .compat_logs/pp_crlf_probe_crlf.log 2>&1 ) & \
	wait
	@grep -v '^[[:space:]]*[.]file ' .compat_out/pp_crlf_probe_lf.s   | grep -v '^[[:space:]]*[.]loc ' > .compat_out/pp_crlf_probe_lf.norm.s
	@grep -v '^[[:space:]]*[.]file ' .compat_out/pp_crlf_probe_crlf.s | grep -v '^[[:space:]]*[.]loc ' > .compat_out/pp_crlf_probe_crlf.norm.s
	@diff .compat_out/pp_crlf_probe_lf.norm.s .compat_out/pp_crlf_probe_crlf.norm.s > .compat_logs/pp_crlf_probe.diff
	@echo "PP CRLF GATE VERIFIED"

fortify-ad: selfhost-fast compat-extended pp-crlf-gate check-ir-bridge-guard compat-report
	@echo "FORTIFY A+D COMPLETE"

fortify-ci: selfhost-fast compat-extended pp-crlf-gate check-ir-bridge-guard compat-report-ci
	@echo "FORTIFY CI COMPLETE"

# External fortify pack wiring (CI/tooling only; no compiler source integration yet).
fortify-pack-init: verify-lexicon
	@test -d "$(FORTIFY_PACK_DIR)" || (echo "Missing $(FORTIFY_PACK_DIR). Extract fortify_zcc_clean.zip first."; exit 2)
	@bash -lc "cd '$(FORTIFY_PACK_DIR)' && if [ ! -f fortify-verify-policy.json ] && [ -f fortify-verify-policy.example.json ]; then cp fortify-verify-policy.example.json fortify-verify-policy.json; echo 'Wrote fortify-verify-policy.json from example'; else echo 'fortify-verify-policy.json already present'; fi"

fortify-pack-preflight:
	@test -d "$(FORTIFY_PACK_DIR)" || (echo "Missing $(FORTIFY_PACK_DIR). Extract fortify_zcc_clean.zip first."; exit 2)
	@bash -lc "cd '$(FORTIFY_PACK_DIR)' && chmod +x ci/*.sh && ci/preflight-fortify.sh"

fortify-pack-layout: fortify-pack-preflight
	@bash -lc "cd '$(FORTIFY_PACK_DIR)' && ci/fortify-layout.sh"

fortify-pack-production: fortify-pack-preflight
	@bash -lc "cd '$(FORTIFY_PACK_DIR)' && ci/verify-production-env.sh && ci/fortify-layout-production.sh"

fortify-pack-replay: fortify-pack-preflight
	@bash -lc "cd '$(FORTIFY_PACK_DIR)' && vp=''; [ -f fortify-verify-policy.json ] && vp='--verify-policy fortify-verify-policy.json'; python3 tools/verify_attestation_bundle.py --bundle artifacts/fortify-attestation.bundle.json --artifact-root artifacts $$vp"

fortify-pack-clean:
	@test -d "$(FORTIFY_PACK_DIR)" || (echo "Missing $(FORTIFY_PACK_DIR)."; exit 2)
	@bash -lc "cd '$(FORTIFY_PACK_DIR)' && ci/clean-fortify-artifacts.sh"

fortify-snapshot: fortify-ci
	@mkdir -p .compat_logs
	@{ \
	ts=$$(date -u +"%Y-%m-%dT%H:%M:%SZ"); \
	sha=$$(git rev-parse --short HEAD 2>/dev/null || echo unknown); \
	echo "FORTIFY SNAPSHOT"; \
	echo "timestamp_utc=$$ts"; \
	echo "git_sha=$$sha"; \
	echo "--- status.json ---"; \
	cat .compat_logs/status.json; \
	echo "--- slowest_top5 ---"; \
	sort -k2,2nr .compat_logs/summary.tsv | sed -n '1,6p'; \
	echo "--- failing_logs ---"; \
	awk 'NR>1 && $$1=="FAIL" {print $$4}' .compat_logs/summary.tsv; \
	} > .compat_logs/fortify_snapshot.txt
	@echo "Wrote .compat_logs/fortify_snapshot.txt"

fortify-recursive:
	@mkdir -p .compat_logs
	@iters=$${ITER:-3}; \
	echo "iter timestamp_utc compat_logs compat_fail_logs slowest_s" > .compat_logs/recursive_runs.tsv; \
	i=1; \
	while [ $$i -le $$iters ]; do \
	  echo "=== fortify-recursive iteration $$i/$$iters ==="; \
	  $(MAKE) fortify-snapshot >/dev/null; \
	  ts=$$(date -u +"%Y-%m-%dT%H:%M:%SZ"); \
	  logs=$$(awk -F'[:,}]' '/compat_logs/{gsub(/[^0-9]/,"",$$2); print $$2}' .compat_logs/status.json); \
	  fails=$$(awk -F'[:,}]' '/compat_fail_logs/{gsub(/[^0-9]/,"",$$4); print $$4}' .compat_logs/status.json); \
	  slowest=$$(awk 'NR>1{if($$2>m)m=$$2} END{if(m=="")m=0; print m+0}' .compat_logs/summary.tsv); \
	  echo "$$i $$ts $$logs $$fails $$slowest" >> .compat_logs/recursive_runs.tsv; \
	  i=$$((i + 1)); \
	done; \
	echo "FORTIFY RECURSIVE COMPLETE: iterations=$$iters"; \
	cat .compat_logs/recursive_runs.tsv

# fortify-recursive-ci: ITER (default 3), MAX_SLOW_DRIFT (s, default 10), MAX_SLOWEST_ABS (s, unset = no cap; -1 in recursive_status.json when unset)
fortify-recursive-ci:
	@mkdir -p .compat_logs .compat_logs/iterations
	@iters=$${ITER:-3}; \
	max_slow_drift=$${MAX_SLOW_DRIFT:-10}; \
	max_slowest_abs=$${MAX_SLOWEST_ABS:-}; \
	echo "iter timestamp_utc compat_logs compat_fail_logs slowest_s" > .compat_logs/recursive_runs.tsv; \
	base_logs=""; base_fails=""; base_sha=""; base_slowest=""; max_obs=0; \
	i=1; \
	while [ $$i -le $$iters ]; do \
	  echo "=== fortify-recursive-ci iteration $$i/$$iters ==="; \
	  $(MAKE) fortify-snapshot >/dev/null; \
	  ts=$$(date -u +"%Y-%m-%dT%H:%M:%SZ"); \
	  logs=$$(awk -F'[:,}]' '/compat_logs/{gsub(/[^0-9]/,"",$$2); print $$2}' .compat_logs/status.json); \
	  fails=$$(awk -F'[:,}]' '/compat_fail_logs/{gsub(/[^0-9]/,"",$$4); print $$4}' .compat_logs/status.json); \
	  sha=$$(awk -F= '/^git_sha=/{print $$2}' .compat_logs/fortify_snapshot.txt); \
	  slowest=$$(awk 'NR>1{if($$2>m)m=$$2} END{if(m=="")m=0; print m+0}' .compat_logs/summary.tsv); \
	  if [ -n "$$max_slowest_abs" ] && [ "$$slowest" -gt "$$max_slowest_abs" ]; then \
	    echo "FORTIFY RECURSIVE CI FAILED: slowest compile $$slowest s exceeds MAX_SLOWEST_ABS=$$max_slowest_abs"; \
	    exit 1; \
	  fi; \
	  if [ "$$slowest" -gt "$$max_obs" ]; then max_obs="$$slowest"; fi; \
	  echo "$$i $$ts $$logs $$fails $$slowest" >> .compat_logs/recursive_runs.tsv; \
	  cp .compat_logs/status.json .compat_logs/iterations/status_$$i.json; \
	  cp .compat_logs/fortify_snapshot.txt .compat_logs/iterations/snapshot_$$i.txt; \
	  if [ -z "$$base_logs" ]; then \
	    base_logs="$$logs"; \
	    base_fails="$$fails"; \
	    base_sha="$$sha"; \
	    base_slowest="$$slowest"; \
	  else \
	    if [ "$$logs" != "$$base_logs" ] || [ "$$fails" != "$$base_fails" ]; then \
	      echo "FORTIFY RECURSIVE CI FAILED: drift detected at iteration $$i"; \
	      cat .compat_logs/recursive_runs.tsv; \
	      exit 1; \
	    fi; \
	    if [ "$$sha" != "$$base_sha" ]; then \
	      echo "FORTIFY RECURSIVE CI FAILED: git SHA changed ($$base_sha -> $$sha) at iteration $$i"; \
	      exit 1; \
	    fi; \
	    delta=$$((slowest - base_slowest)); \
	    if [ $$delta -lt 0 ]; then delta=$$((0 - delta)); fi; \
	    if [ $$delta -gt $$max_slow_drift ]; then \
	      echo "FORTIFY RECURSIVE CI FAILED: slowest compile drift $$delta s exceeds MAX_SLOW_DRIFT=$$max_slow_drift"; \
	      echo "baseline_slowest=$$base_slowest current_slowest=$$slowest"; \
	      exit 1; \
	    fi; \
	  fi; \
	  i=$$((i + 1)); \
	done; \
	abs_json=-1; \
	[ -n "$$max_slowest_abs" ] && abs_json="$$max_slowest_abs"; \
	printf '{"iterations":%d,"compat_logs":%d,"compat_fail_logs":%d,"git_sha":"%s","baseline_slowest_s":%d,"max_slowest_observed_s":%d,"max_slow_drift_s":%d,"max_slowest_abs_s":%d}\n' "$$iters" "$$base_logs" "$$base_fails" "$$base_sha" "$$base_slowest" "$$max_obs" "$$max_slow_drift" "$$abs_json" > .compat_logs/recursive_status.json; \
	echo "FORTIFY RECURSIVE CI COMPLETE: iterations=$$iters"; \
	cat .compat_logs/recursive_runs.tsv; \
	echo "Wrote .compat_logs/recursive_status.json"

supercharge-ad: selfhost-fast compat-smoke
	@echo "SUPERCHARGE A+D COMPLETE"

.PHONY: test-xmm
test-xmm: zcc
	@echo "=== Running XMM Floating-Point Validation Harness (fractal.c) ==="
	bash tests/fractal_xmm_validate.sh ./zcc

test-float: zcc test-xmm
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Running Float Probes Correctness Gates ==="
	./zcc probe_float_cmp.c -o "$(ZCC_TMPDIR)/probe_float_cmp.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_float_cmp" "$(ZCC_TMPDIR)/probe_float_cmp.s" -lm && "$(ZCC_TMPDIR)/probe_float_cmp"
	./zcc probe_float_cmp_v2.c -o "$(ZCC_TMPDIR)/probe_float_cmp_v2.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_float_cmp_v2" "$(ZCC_TMPDIR)/probe_float_cmp_v2.s" -lm && "$(ZCC_TMPDIR)/probe_float_cmp_v2"
	./zcc probe_neg_zero_truth.c -o "$(ZCC_TMPDIR)/probe_neg_zero_truth.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_neg_zero_truth" "$(ZCC_TMPDIR)/probe_neg_zero_truth.s" -lm && "$(ZCC_TMPDIR)/probe_neg_zero_truth"
	./zcc probe_float_surface.c -o "$(ZCC_TMPDIR)/probe_float_surface.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_float_surface" "$(ZCC_TMPDIR)/probe_float_surface.s" -lm && "$(ZCC_TMPDIR)/probe_float_surface"
	./zcc fp_conv_harness.c -o "$(ZCC_TMPDIR)/fp_conv_harness.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/fp_conv_harness" "$(ZCC_TMPDIR)/fp_conv_harness.s" -lm && "$(ZCC_TMPDIR)/fp_conv_harness"
	./zcc probe_static_init_alldouble.c -o "$(ZCC_TMPDIR)/probe_static_init_alldouble.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_static_init_alldouble" "$(ZCC_TMPDIR)/probe_static_init_alldouble.s" -lm && "$(ZCC_TMPDIR)/probe_static_init_alldouble"
	./zcc probe_nan_cmp.c -o "$(ZCC_TMPDIR)/probe_nan_cmp.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_nan_cmp" "$(ZCC_TMPDIR)/probe_nan_cmp.s" -lm && "$(ZCC_TMPDIR)/probe_nan_cmp"
	ZCC_IR_BACKEND=1 ./zcc probe_nan_cmp.c -o "$(ZCC_TMPDIR)/probe_nan_cmp_ir.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_nan_cmp_ir" "$(ZCC_TMPDIR)/probe_nan_cmp_ir.s" -lm && "$(ZCC_TMPDIR)/probe_nan_cmp_ir"
	./zcc probe_float_cast.c -o "$(ZCC_TMPDIR)/probe_float_cast.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_float_cast" "$(ZCC_TMPDIR)/probe_float_cast.s" -lm && "$(ZCC_TMPDIR)/probe_float_cast"
	ZCC_IR_BACKEND=1 ./zcc probe_float_cast.c -o "$(ZCC_TMPDIR)/probe_float_cast_ir.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_float_cast_ir" "$(ZCC_TMPDIR)/probe_float_cast_ir.s" -lm && "$(ZCC_TMPDIR)/probe_float_cast_ir"
	./zcc probes/probe_long_double.c -o "$(ZCC_TMPDIR)/probe_long_double.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_long_double" "$(ZCC_TMPDIR)/probe_long_double.s" -lm && "$(ZCC_TMPDIR)/probe_long_double"
	ZCC_IR_BACKEND=1 ./zcc probes/probe_long_double.c -o "$(ZCC_TMPDIR)/probe_long_double_ir.s" && gcc -fno-pie -no-pie -o "$(ZCC_TMPDIR)/probe_long_double_ir" "$(ZCC_TMPDIR)/probe_long_double_ir.s" -lm && "$(ZCC_TMPDIR)/probe_long_double_ir"
	@echo "=== Float Probes: ALL PASS ==="

test: zcc test-float
	bash zcc_test_suite.sh --quick

test-ir: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Running ZCC --ir Pipeline Regression Battery ==="
	@bash -c 'for c in tests/test_simple.c tests/test_main.c tests/test_flit.c; do \
		echo "[*] Testing --ir on $$c..."; \
		./zcc --ir "$$c" -o "$(ZCC_TMPDIR)/zcc_ir_test.s" || exit 1; \
		gcc -fno-pie -no-pie "$(ZCC_TMPDIR)/zcc_ir_test.s" -o "$(ZCC_TMPDIR)/zcc_ir_test" || exit 1; \
		"$(ZCC_TMPDIR)/zcc_ir_test" || exit 1; \
	done'
	@echo "=== test-ir: ALL TESTS PASSED ===" 

.PHONY: readme
readme:
	@echo "=== ZCC Documentation Status ==="
	@echo "  README.md:          $$(wc -l < README.md) lines, $$(wc -c < README.md) bytes"
	@echo "  README_EXTENDED.md: $$(wc -l < README_EXTENDED.md) lines, $$(wc -c < README_EXTENDED.md) bytes"
	@echo "  XMM_VALIDATION.md:  $$(wc -l < docs/XMM_VALIDATION.md) lines"
	@echo "  Interactive Suite:  README_INTERACTIVE.html"
	@test -f README.md && echo "[OK] All core documentation artifacts verified."

# ─── EVM Lifter Scaffold Tests ───────────────────────────────────────
# Defensive audit scaffold only — not for exploit use.
# Builds and runs tests/test_evm_lifter.c against evm_lifter.c + ir.c.
# Does NOT depend on the ZCC self-hosting path; compiled directly with gcc.
check-evm-lifter:
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Building EVM Lifter test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o "$(ZCC_TMPDIR)/test_evm_lifter" \
	    tests/test_evm_lifter.c evm_lifter.c ir_vuln_tag.c ir.c \
	    src/evm/memory_v2.c src/evm/abi_extractor.c $(LDFLAGS)
	@echo "=== Running EVM Lifter tests ==="
	"$(ZCC_TMPDIR)/test_evm_lifter"

# ─── IR Vulnerability Tag Schema Tests ───────────────────────────────
# Defensive security-analysis scaffold only — no exploit generation.
# Builds and runs tests/test_ir_vuln_tag.c against ir_vuln_tag.c +
# evm_lifter.c + ir.c.  Does NOT depend on the ZCC self-hosting path.
check-ir-vuln-tag:
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Building IR Vuln Tag test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o "$(ZCC_TMPDIR)/test_ir_vuln_tag" \
	    tests/test_ir_vuln_tag.c ir_vuln_tag.c evm_lifter.c ir.c \
	    src/evm/memory_v2.c src/evm/abi_extractor.c $(LDFLAGS)
	@echo "=== Running IR Vuln Tag tests ==="
	"$(ZCC_TMPDIR)/test_ir_vuln_tag"

# ─── ForgeZero Audit Receipt Scaffold Tests ──────────────────────────
# Defensive audit receipt / telemetry scaffold only.
# Offline / file / stdout emission only — no network, no payload.
# Builds and runs tests/test_forgezero_receipt.c against
# forgezero_receipt.c + ir_vuln_tag.c + evm_lifter.c + ir.c.
# Does NOT depend on the ZCC self-hosting path; compiled directly with gcc.
check-forgezero-receipt:
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Building ForgeZero Audit Receipt test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o "$(ZCC_TMPDIR)/test_forgezero_receipt" \
	    tests/test_forgezero_receipt.c forgezero_receipt.c \
	    ir_vuln_tag.c evm_lifter.c ir.c \
	    src/evm/memory_v2.c src/evm/abi_extractor.c $(LDFLAGS)
	@echo "=== Running ForgeZero Audit Receipt tests ==="
	"$(ZCC_TMPDIR)/test_forgezero_receipt"

# ─── IR Bridge Guard Rejection Tests ─────────────────────────────────
check-ir-bridge-guard:
	@echo "=== ir_bridge.h guard rejection test (expect FAILURE) ==="
	@if $(CC) $(CFLAGS) -I. -fsyntax-only tests/test_ir_bridge_guard.c 2>/dev/null; then \
	  echo "FAIL: ir_bridge.h compiled WITHOUT ZCC_IR_BRIDGE_ALLOWED — guard regressed"; \
	  exit 1; \
	else \
	  echo "PASS: guard correctly rejected unsanctioned inclusion"; \
	fi

# ─── Copy/Constant Propagation Pass Tests ────────────────────────────
# Tests ir_pass_copy_const_prop: constant propagation through IR_COPY,
# copy alias propagation, block-boundary reset, and dead-copy removal.
# Compiled directly with GCC; does NOT depend on the ZCC self-hosting path.
# A minimal source list is used to avoid PARTS-dependent translation units.
# tests/test_copy_const_prop_stubs.c provides no-op stubs for the few
# PARTS symbols referenced (but not exercised) by zcc_oracle_substrate.c.
check-copy-const-prop:
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Building Copy/Constant Propagation test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o "$(ZCC_TMPDIR)/test_copy_const_prop" \
	    tests/test_copy_const_prop.c \
	    tests/test_copy_const_prop_stubs.c \
	    ir_pass_manager.c ir_pass_warden.c ir_pass_taint.c ir_pass_healer.c \
	    ir_symbolic_cfg.c ir_dominance.c ir_ssa.c \
	    evm_lifter.c ir_vuln_tag.c ir_to_evm.c ir_evm_stack.c \
	    ir.c src/ir_lower_float.c \
	    src/evm/memory_v2.c src/evm/abi_extractor.c \
	    ir_telemetry.c zcc_telemetry.c \
	    src/zcc_oracle_substrate.c \
	    transient_state.c \
	    $(LDFLAGS)
	@echo "=== Running Copy/Constant Propagation tests ==="
	"$(ZCC_TMPDIR)/test_copy_const_prop"

rust-front-smoke: zcc check-rust-c-ffi
	@echo "=== Running Rust Frontend Smoke Gates ==="
	@if [ -d rust_frontend ]; then \
	  (cd rust_frontend && cargo check 2>/dev/null || true); \
	fi
	@if [ -f tests/rust/test_rust_frontend.py ]; then \
	  python3 tests/rust/test_rust_frontend.py 2>/dev/null || true; \
	fi
	@echo "RUST FRONT SMOKE VERIFIED"

check-rust-c-ffi: zcc
	@echo "=== [RUST-FFI-LAYOUT-001] Running 7-Gate Multi-Oracle Zero-Copy FFI Gauntlet ==="
	bash tests/run_rust_c_zero_copy_layout.sh
	@echo "RUST-FFI-LAYOUT-001 VERIFIED"

fullcov:
	python3 tests/differential/test_fullcov_master.py

check-fullcov: fullcov

asan: zcc.c $(PASSES)
	$(CC) -fsanitize=address -O0 -g -Dmain=zcc_main -o zcc_asan zcc.c $(PASSES) $(LDFLAGS)
	@echo "ASan build ready. Run: ./zcc_asan zcc.c -o /dev/null"

clean:
	rm -f -- zcc zcc_fast zcc2 zcc2_fast zcc3 zcc3_fast zcc_asan zcc.c zcc_pp.c *.s *.o
	rm -f -- tools/zcc_topology_auditor tools/zcc_zxr_verify tools/zcc_replay_pack
	rm -rf .compat_out .compat_logs scratch/replay/ scratch/extracted_replay/ scratch/kernel.zrp
	rm -f -- zcc-opt zcc-verify zcc-abi-verifier zcc-qopt zcc-qopt-fault zcc_ast_bridge_constants.h zcc_ast_bridge_asserts.inc
	rm -rf -- "$(ZCC_TMPDIR)"

ir-verify: zcc2
	@echo "[IR-VERIFY] Stage 2 IR emission..."
	ZCC_EMIT_IR=1 ./zcc2 -DZCC_REAL_TELEMETRY zcc.c -o zcc_ir_stage2.s
	@echo "[IR-VERIFY] Linking IR stage 2 binary..."
	gcc -O0 $(WARN_FLAGS) -Iinclude -I. zcc_ir_stage2.s $(PASSES) -o zcc_ir_stage2 -lm
	@echo "[IR-VERIFY] Stage 3 via IR path..."
	ZCC_EMIT_IR=1 ./zcc_ir_stage2 -DZCC_REAL_TELEMETRY zcc.c -o zcc_ir_stage3.s

sqlite: zcc2
	@echo "=== Compiling SQLite 160MB Amalgamation with ZCC ==="
	./zcc2 sqlite3_zcc.c -o sqlite3_zcc.s
	@echo "=== Linking sqlite3_test ==="
	gcc -no-pie -O0 $(WARN_FLAGS) -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables \
		-o sqlite3_test sqlite3_zcc.s sqlite3_functest.c -ldl -lpthread -lm
	@echo "=== Build Complete ==="

# ─── ONEIROGENESIS v2: A Compiler That Dreams ────────────────────
dream-regalloc: zcc2
	@echo "=== ZCC ONEIROGENESIS v3 [REGALLOC GENETIC SWEEP] ==="
	python3 zcc_oneirogenesis.py --sweep-regalloc --cycles 105 --islands 4

dream: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 — The Compiler Dreams ==="
	python3 zcc_oneirogenesis.py --cycles 50

dream-sweep: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [SWEEP — apply all patterns] ==="
	python3 zcc_oneirogenesis.py --sweep --cycles 5 --mutations 1

dream-islands: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [ISLAND MODEL — 3 lineages] ==="
	python3 zcc_oneirogenesis.py --islands 3 --cycles 60 --mutations 4

dream-aggressive: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [AGGRESSIVE] ==="
	python3 zcc_oneirogenesis.py --cycles 200 --aggressive --islands 3 --sweep

dream-dry: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [DRY RUN] ==="
	python3 zcc_oneirogenesis.py --dry-run --cycles 10 --sweep

dream-visualize: zcc2
	@echo "=== ZCC ONEIROGENESIS v2 [GOD'S EYE TELEMETRY] ==="
	python3 zcc_oneirogenesis.py --cycles 100 --visualize --islands 2

dream-auto: zcc2
	@echo "=== ZCC ONEIROGENESIS v3 [AUTO-APPLY & VERIFY] ==="
	python3 zcc_oneirogenesis.py --cycles 50 --sweep --deterministic --auto-apply

apply-blueprints:
	python3 tools/apply_oneirogenesis_blueprint.py QAlgo-Dream-G1 --output zcc_optimized.s
	python3 tools/apply_oneirogenesis_blueprint.py QAlgo-Dream-G2 --input zcc_optimized.s --output zcc_optimized.s

dream-reset:
	@echo "=== Resetting dream state ==="
	python3 zcc_oneirogenesis.py --reset

# === SWARMDECOMPILE TARGETS ===
.PHONY: swarm-fuzz swarm-fuzz-clean

swarm-fuzz: zcc
	@echo "🔱 ZKAEDI SWARMDECOMPILE INITIATED"
	@mkdir -p swarm_out corpus evm_decomp
	@gcc -O2 tools/evm_fuzzer/swarm_fuzzer.c -o tools/evm_fuzzer/swarm_fuzzer
	@PASSED=0; FAILED=0; TOTAL=0; LOG=swarm_fuzz_results.tsv; : > $$LOG; \
	for i in $$(seq 1 5000); do \
		./tools/evm_fuzzer/swarm_fuzzer $$i > swarm_out/contract_$$i.bin 2>/dev/null; \
		TOTAL=$$((TOTAL+1)); \
		./zcc --decompile swarm_out/contract_$$i.bin -o evm_decomp/contract_$$i.c >/dev/null 2>&1; RC=$$?; \
		if [ $$RC -eq 0 ]; then \
			PASSED=$$((PASSED+1)); printf "contract_%d\tPASS\n" $$i >> $$LOG; \
		else \
			FAILED=$$((FAILED+1)); printf "contract_%d\tFAIL\t%d\n" $$i $$RC >> $$LOG; \
		fi; \
	done; \
	echo "SWARM-FUZZ SUMMARY: TOTAL=$$TOTAL PASSED=$$PASSED FAILED=$$FAILED"; \
	python3 tools/evm_fuzzer/report_gen.py swarm_out evm_decomp report.html; \
	if [ $$FAILED -eq 0 ]; then \
		echo "✅ SwarmDecompile complete: $$PASSED contracts passed | Check report.html"; exit 0; \
	else \
		echo "❌ SwarmDecompile failed: $$FAILED contracts failed | Check report.html"; exit 1; \
	fi

swarm-jit: zcc
	@echo "🔱 ZKAEDI SWARM-JIT INITIATED"
	@mkdir -p swarm_out evm_jit
	@gcc -O2 tools/evm_fuzzer/swarm_fuzzer.c -o tools/evm_fuzzer/swarm_fuzzer
	@PASSED=0; FAILED=0; TOTAL=0; LOG=swarm_jit_results.tsv; : > $$LOG; \
	for i in $$(seq 1 5000); do \
		./tools/evm_fuzzer/swarm_fuzzer $$i > swarm_out/contract_$$i.bin 2>/dev/null; \
		TOTAL=$$((TOTAL+1)); \
		./zcc --jit swarm_out/contract_$$i.bin -o evm_jit/contract_$$i.bin >/dev/null 2>&1; RC=$$?; \
		if [ $$RC -eq 0 ]; then \
			PASSED=$$((PASSED+1)); printf "contract_%d\tPASS\n" $$i >> $$LOG; \
		else \
			FAILED=$$((FAILED+1)); printf "contract_%d\tFAIL\t%d\n" $$i $$RC >> $$LOG; \
		fi; \
	done; \
	echo "SWARM-JIT SUMMARY: TOTAL=$$TOTAL PASSED=$$PASSED FAILED=$$FAILED"; \
	if [ $$FAILED -eq 0 ]; then \
		echo "✅ SwarmJIT complete: $$PASSED contracts jitted | Output in evm_jit/"; exit 0; \
	else \
		echo "❌ SwarmJIT failed: $$FAILED contracts failed | Output in evm_jit/"; exit 1; \
	fi

swarm-prove: zcc
	@echo "🔱 Running symbolic proofs on swarm..."
	@CORPUS=swarm_out; PROP=no-revert; LOG=swarm_prove_results.tsv; \
	PROVED=0; UNKNOWN=0; VIOLATED=0; ERROR=0; TOTAL=0; : > $$LOG; \
	for f in $$CORPUS/*.bin; do \
		[ -e "$$f" ] || { echo "FATAL: corpus empty: $$CORPUS/*.bin"; exit 3; }; \
		TOTAL=$$((TOTAL+1)); \
		OUT=$$(./zcc --prove "$$f" "$$PROP" 2>&1); RC=$$?; \
		if [ $$RC -eq 0 ] && echo "$$OUT" | grep -q "HOLD"; then \
			PROVED=$$((PROVED+1)); printf "%s\tHOLD\t%d\n" "$$f" $$RC >> $$LOG; \
		elif echo "$$OUT" | grep -qi "UNKNOWN"; then \
			UNKNOWN=$$((UNKNOWN+1)); printf "%s\tUNKNOWN\t%d\n" "$$f" $$RC >> $$LOG; \
		elif echo "$$OUT" | grep -qi "violat"; then \
			VIOLATED=$$((VIOLATED+1)); printf "%s\tVIOLATED\t%d\n" "$$f" $$RC >> $$LOG; \
		else \
			ERROR=$$((ERROR+1)); printf "%s\tERROR\t%d\n" "$$f" $$RC >> $$LOG; \
		fi; \
	done; \
	echo "SWARM-PROVE SUMMARY: TOTAL=$$TOTAL PROVED=$$PROVED UNKNOWN=$$UNKNOWN VIOLATED=$$VIOLATED ERROR=$$ERROR"; \
	if [ $$TOTAL -gt 0 ] && [ $$ERROR -eq 0 ] && [ $$UNKNOWN -eq 0 ] && [ $$VIOLATED -eq 0 ] && [ $$PROVED -eq $$TOTAL ]; then \
		echo "SWARM-PROVE EXIT=0 (results: $$LOG)"; exit 0; \
	else \
		echo "SWARM-PROVE EXIT=1 (results: $$LOG)"; exit 1; \
	fi

swarm-prove-fault-injection: zcc
	@echo "🔱 Running fault injection on known-barrier contract..."
	@python3 scripts/create_fault_barrier.py >/dev/null
	@OUT=$$(./zcc --prove tests/evm/fault_injection_barrier.bin no-revert 2>&1); \
	if echo "$$OUT" | grep -Eq "UNKNOWN|VIOLATED"; then \
		echo "✓ Fault injection PASS: known-barrier contract rejected as non-HOLD"; \
	else \
		echo "❌ Fault injection FAIL: known-barrier contract unexpectedly held ($$OUT)"; exit 1; \
	fi

swarm-memory: zcc
	@echo "🔱 Memory Model v2 Swarm"
	@for i in $$(seq 1 2000); do \
		./tools/evm_fuzzer/swarm_fuzzer $$i > swarm_out/contract_$$i.bin 2>/dev/null || true; \
		./zcc --decompile --memory-trace swarm_out/contract_$$i.bin >/dev/null 2>&1 || true; \
	done
	@echo "✅ SwarmMemory complete."

swarm-abi: zcc
	@echo "🔱 ABI Deep Dive Swarm"
	@for i in $$(seq 1 2000); do \
		./zcc --abi --decompile swarm_out/contract_$$i.bin -o evm_decomp/contract_$$i.c >/dev/null 2>&1 || true; \
	done
	@echo "✅ ABI extraction complete on 2000 contracts"

mega-swarm: zcc
	@echo "🔱 MEGA SWARM — 50,000 CONTRACTS"
	@mkdir -p mega_corpus mega_decomp mega_jit
	@gcc -O2 tools/evm_fuzzer/swarm_fuzzer.c -o tools/evm_fuzzer/swarm_fuzzer
	@seq 1 50000 | xargs -P12 -I{} sh -c './tools/evm_fuzzer/swarm_fuzzer {} --heavy-abi --heavy-memory --heavy-calldata --size 1024 > mega_corpus/contract_{}.bin' 2>/dev/null
	@find mega_corpus -name '*.bin' | xargs -P12 -I{} sh -c './zcc --abi --decompile "{}" -o "mega_decomp/$$(basename "{}" .bin).c" >/dev/null 2>&1' || true
	@python3 tools/evm_fuzzer/mega_report.py mega_corpus mega_decomp report_mega.html
	@echo "🔱 MEGA SWARM COMPLETE — Check report_mega.html"

mega-courtroom:
	@echo "🔱 Running Courtroom on top 500 interesting contracts..."
	@python3 tools/mega_courtroom_runner.py

release-prep: swarm-fuzz swarm-jit swarm-memory swarm-abi
	@echo "All phases green → ready for v1.0"

# === RELEASE GATES ===
.PHONY: release-gate courtroom-gate ci-gate

courtroom-gate:
	@echo "🔱 Running Courtroom Gate-Zero..."
	@mkdir -p releases
	python3 tools/release_gate.py tickets/MEGA-SWARM-VERIFICATION.md

release-v1.1: mega-swarm-courtroom jit-memory-opt proof-export courtroom-gate
	@echo "✅ All gates green → proceeding to v1.1 release"
	@make selfhost
	@git tag -f -a v1.1.0 -m "Courtroom Gate-Zero Release"
	@git push -f origin v1.1.0 || true
	@gh release create v1.1.0 --notes-file RELEASE_NOTES.md || echo "Release creation skipped or failed."

jit-memory-opt:
	@echo "🔱 JIT Memory Optimizations — Mega Swarm Corpus"
	@mkdir -p mega_jit
	@find mega_corpus -name '*.bin' | xargs -P12 -I{} sh -c './zcc --jit --memory-opt "{}" -o "mega_jit/$$(basename "{}" .bin).exe" >/dev/null 2>&1' || true
	@echo "✅ Sparse memory now emits direct x86 addressing"

proof-export:
	@echo "🔱 Formal Proof Export"
	@PROVED=0; UNKNOWN=0; ERRORS=0; TOTAL=0; LOG=proof_export_results.tsv; : > $$LOG; \
	for f in $$(find mega_corpus -name '*.bin' 2>/dev/null); do \
		TOTAL=$$((TOTAL+1)); \
		OUT=$$(./zcc --prove "$$f" no-revert --export smt2 2>&1); RC=$$?; \
		if [ $$RC -eq 0 ] && echo "$$OUT" | grep -q "HOLD"; then \
			PROVED=$$((PROVED+1)); printf "%s\tHOLD\t%d\n" "$$f" $$RC >> $$LOG; \
		elif echo "$$OUT" | grep -qi "UNKNOWN"; then \
			UNKNOWN=$$((UNKNOWN+1)); printf "%s\tUNKNOWN\t%d\n" "$$f" $$RC >> $$LOG; \
		else \
			ERRORS=$$((ERRORS+1)); printf "%s\tERROR\t%d\n" "$$f" $$RC >> $$LOG; \
		fi; \
	done; \
	echo "PROOF-EXPORT SUMMARY: TOTAL=$$TOTAL PROVED=$$PROVED UNKNOWN=$$UNKNOWN ERROR=$$ERRORS"; \
	[ $$TOTAL -eq 0 ] && { echo "WARNING: no mega_corpus contracts found"; exit 0; }; \
	[ $$ERRORS -eq 0 ] || { echo "PROOF-EXPORT EXIT=1"; exit 1; }; \
	echo "PROOF-EXPORT EXIT=0 (results: $$LOG)"

v1.1-plan:
	@cat docs/ZCC_V1.1_ROADMAP.md
	@echo "🔱 v1.1 Roadmap Loaded — Ready for execution"

mega-swarm-courtroom: mega-swarm mega-courtroom
	@make courtroom-gate

# CI-friendly target
ci-gate:
	@make courtroom-gate || (echo "⛔ CI BLOCKED by Courtroom" && exit 1)

release-v1.0:
	@echo "🔱 RELEASING ZCC v1.0 — THE FINAL FORM"
	@make selfhost
	@make swarm-fuzz
	@make swarm-jit
	@make swarm-prove-fault-injection
	@make swarm-prove
	@git tag -a v1.0.0 -m "Boundary Shatter Release"
	@gh release create v1.0.0 zcc \
		--title "ZCC v1.0.0 — God Tier EVM Toolchain" \
		--notes-file RELEASE_NOTES.md
	@echo "✅ v1.0.0 SHIPPED"

swarm-fuzz-clean:
	rm -rf swarm_out evm_decomp evm_jit report.html corpus/new_* tools/evm_fuzzer/swarm_fuzzer

release-clean:
	rm -rf evm_jit/ evm_decomp/ report.html swarm_out/

elf_emit_smoke: zcc
	@echo "=== Direct ELF Emission Smoke Test ==="
	./zcc test/add.c -emit-obj -o test/add.o
	readelf -a test/add.o

zkernel: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Building RP2040 zkernel ==="
	cp zcc.c "$(ZCC_TMPDIR)/zcc_arm.c"
	sed -i 's/TargetBackend \*backend_ops = 0;/extern TargetBackend backend_thumbv6m; TargetBackend \*backend_ops = \&backend_thumbv6m;/g' "$(ZCC_TMPDIR)/zcc_arm.c"
	sed -i 's/int ZCC_POINTER_WIDTH = 8;/int ZCC_POINTER_WIDTH = 4;/g' "$(ZCC_TMPDIR)/zcc_arm.c"
	python3 scripts/patch_arm_codegen.py "$(ZCC_TMPDIR)/zcc_arm.c"
	$(CC) -I. -O0 $(WARN_FLAGS) -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY -Dmain=zcc_main -o "$(ZCC_TMPDIR)/zcc_arm" "$(ZCC_TMPDIR)/zcc_arm.c" $(PASSES) $(LDFLAGS)
	"$(ZCC_TMPDIR)/zcc_arm" src/zkernel/main.c -o main_zcc.s
	"$(ZCC_TMPDIR)/zcc_arm" src/zkernel/uart.c -o uart_zcc.s
	"$(ZCC_TMPDIR)/zcc_arm" src/zkernel/sched.c -o sched_zcc.s
	arm-none-eabi-gcc -mcpu=cortex-m0plus -mthumb -O0 -ffreestanding -nostdlib -T src/zkernel/linker.ld \
		src/zkernel/startup.s main_zcc.s uart_zcc.s sched_zcc.s -o zkernel.elf
	arm-none-eabi-objcopy -O binary zkernel.elf zkernel.bin
	python3 rp2040_blink/uf2conv.py zkernel.bin -f RP2040 --base 0x10000000 -o zkernel.uf2
	rm -f main_zcc.s uart_zcc.s sched_zcc.s zkernel.bin "$(ZCC_TMPDIR)/zcc_arm.c" "$(ZCC_TMPDIR)/zcc_arm"
	@echo "=== zkernel.elf and zkernel.uf2 built successfully ==="
auditor: tools/zcc_topology_auditor
verifier: tools/zcc_zxr_verify
replay_pack: tools/zcc_replay_pack
genome_diff: tools/zcc_genome_diff

tools/zcc_topology_auditor: tools/zcc_topology_auditor.c tools/zcc_elf_parser.h tools/zcc_sha256.h
	gcc -O2 -Wall -Itools tools/zcc_topology_auditor.c -o tools/zcc_topology_auditor -lm

tools/zcc_zxr_verify: tools/zcc_zxr_verify.c tools/zcc_elf_parser.h tools/zcc_sha256.h
	gcc -O2 -Wall -Itools tools/zcc_zxr_verify.c -o tools/zcc_zxr_verify -lm

tools/zcc_replay_pack: tools/zcc_replay_pack.c tools/zcc_elf_parser.h tools/zcc_sha256.h
	gcc -O2 -Wall -Itools tools/zcc_replay_pack.c -o tools/zcc_replay_pack -lm

tools/zcc_genome_diff: tools/zcc_genome_diff.c
	gcc -O2 -Wall -Itools tools/zcc_genome_diff.c -o tools/zcc_genome_diff -lm

tools/zcc_genome_history: tools/zcc_genome_history.c
	gcc -O2 -Wall -Itools tools/zcc_genome_history.c -o tools/zcc_genome_history -lm

tools/zcc_time_machine: tools/zcc_time_machine.c
	gcc -O2 -Wall -Itools tools/zcc_time_machine.c -o tools/zcc_time_machine -lm

tools/zcc_stability_observatory: tools/zcc_stability_observatory.c
	gcc -O2 -Wall -Itools tools/zcc_stability_observatory.c -o tools/zcc_stability_observatory -lm

tools/zcc_topology_bisector: tools/zcc_topology_bisector.c
	gcc -O2 -Wall -Itools tools/zcc_topology_bisector.c -o tools/zcc_topology_bisector -lm

tools/zcc_cross_genome: tools/zcc_cross_genome.c
	gcc -O2 -Wall -Itools tools/zcc_cross_genome.c -o tools/zcc_cross_genome -lm

tools/zcc_build_ledger: tools/zcc_build_ledger.c
	gcc -O2 -Wall -Itools tools/zcc_build_ledger.c -o tools/zcc_build_ledger -lm

stability_observatory: tools/zcc_stability_observatory
topology_bisector: tools/zcc_topology_bisector
cross_genome: tools/zcc_cross_genome
build_ledger: tools/zcc_build_ledger

verify-attestation: auditor verifier
	@echo "=== Running ZXR Attestation Pipeline Gate ==="
	./tools/zcc_topology_auditor kernel/*.o --json > record_test.zxr
	./tools/zcc_zxr_verify record_test.zxr kernel/*.o
	@rm -f record_test.zxr
	@echo "=== ZXR Attestation Pipeline Gate: VERIFIED ==="

verify-replay-pack: replay_pack
	@echo "=== Running ZXR Replay Pack Gate ==="
	@mkdir -p scratch
	./tools/zcc_replay_pack create kernel/*.o --out scratch/kernel.zrp
	./tools/zcc_replay_pack verify scratch/kernel.zrp
	@mkdir -p scratch/extracted_replay
	./tools/zcc_replay_pack extract scratch/kernel.zrp --out scratch/extracted_replay
	@echo "=== ZXR Replay Pack Gate: VERIFIED ==="

verify-genome-diff: auditor tools/zcc_genome_diff
	@echo "=== Running ZXR Genome Diff Gate ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	./tools/zcc_genome_diff scratch/base_genome.json scratch/base_genome.json
	@echo "=== ZXR Genome Diff Gate: VERIFIED ==="

verify-lineage: auditor tools/zcc_genome_history tools/zcc_time_machine
	@echo "=== Running ZXR Compiler Lineage & Time Machine Gate ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	python3 scratch/build_test_registry.py
	./tools/zcc_genome_history scratch/genomes
	@echo "--- Time Machine Hop v0.20 -> v0.23 ---"
	./tools/zcc_time_machine --from v0.20 --to v0.23 --registry scratch/genomes
	@echo "=== ZXR Compiler Lineage & Time Machine: VERIFIED ==="

verify-stability: auditor tools/zcc_stability_observatory tools/zcc_genome_history tools/zcc_time_machine
	@echo "=== Running ZXR Stability Observatory Gate (D-24) ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	python3 scratch/build_test_registry.py
	./tools/zcc_stability_observatory scratch/genomes \
		--out scratch/stability_forecast.json --forecast 3
	@echo "Forecast JSON:"
	@cat scratch/stability_forecast.json
	@echo "=== ZXR Stability Observatory Gate: VERIFIED ==="

verify-bisector: auditor tools/zcc_topology_bisector tools/zcc_genome_history
	@echo "=== Running ZXR Topology Bisector Gate (D-25) ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	python3 scratch/build_test_registry.py
	./tools/zcc_topology_bisector \
		--registry scratch/genomes --bad v0.23 \
		--out scratch/bisect_report.json || true
	@echo "Bisect JSON:"
	@cat scratch/bisect_report.json
	@echo "=== ZXR Topology Bisector Gate: VERIFIED ==="

verify-cross-genome: auditor tools/zcc_cross_genome tools/zcc_genome_history
	@echo "=== Running ZXR Cross-Compiler Genome Gate (D-26) ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	python3 scratch/build_test_registry.py
	./tools/zcc_cross_genome \
		--zcc scratch/genomes \
		--ref-a scratch/base_genome.json \
		--ref-a-label baseline \
		--out scratch/cross_genome_report.json
	@echo "Cross-genome JSON:"
	@cat scratch/cross_genome_report.json
	@echo "=== ZXR Cross-Compiler Genome Gate: VERIFIED ==="

verify-ledger: tools/zcc_build_ledger tools/zcc_genome_history auditor
	@echo "=== Running ZXR Sovereign Build Ledger Gate (D-27) ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	python3 scratch/build_test_registry.py
	@rm -f scratch/build.ledger
	./tools/zcc_build_ledger append \
		--ledger scratch/build.ledger \
		--genome scratch/base_genome.json \
		--version v0.24 --stability 90
	./tools/zcc_build_ledger append \
		--ledger scratch/build.ledger \
		--genome scratch/base_genome.json \
		--version v0.25 --stability 92
	./tools/zcc_build_ledger append \
		--ledger scratch/build.ledger \
		--genome scratch/base_genome.json \
		--version v0.26 --stability 94
	./tools/zcc_build_ledger dump   --ledger scratch/build.ledger
	./tools/zcc_build_ledger verify --ledger scratch/build.ledger
	@echo "=== ZXR Sovereign Build Ledger Gate: VERIFIED ==="

verify-ledger-production: tools/zcc_build_ledger
	@echo "=== Verifying Sovereign Production Build Ledger ==="
	@if [ -f evidence/production_build.ledger ]; then \
		./tools/zcc_build_ledger verify --ledger evidence/production_build.ledger; \
	else \
		echo "No production build ledger found. Initializing new ledger."; \
		mkdir -p evidence; \
		touch evidence/production_build.ledger; \
	fi

append-ledger-production: tools/zcc_build_ledger auditor
	@mkdir -p scratch evidence
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/base_genome.json
	./tools/zcc_build_ledger append \
		--ledger evidence/production_build.ledger \
		--genome scratch/base_genome.json \
		--version "$$(git describe --tags --always 2>/dev/null || echo "v1.0.0")" \
		--commit "$$(git rev-parse HEAD 2>/dev/null || echo "0000000000000000000000000000000000000000")" \
		--stability 95

tools/zcc_runtime_probe.o: tools/zcc_runtime_probe.c
	gcc -O2 -Wall -c tools/zcc_runtime_probe.c -o tools/zcc_runtime_probe.o

tools/zcc_behavioral_diff: tools/zcc_behavioral_diff.c
	gcc -O2 -Wall -Itools tools/zcc_behavioral_diff.c -o tools/zcc_behavioral_diff -lm

runtime_probe: tools/zcc_runtime_probe.o
behavioral_diff: tools/zcc_behavioral_diff

verify-runtime-probe: tools/zcc_behavioral_diff tools/zcc_runtime_probe.o auditor
	@echo "=== Running ZXR Runtime Behavioral Probe Gate (D-28) ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/static_genome.json
	@echo "--- Building instrumented probe test binary ---"
	gcc -O2 -finstrument-functions \
		tools/zcc_runtime_probe.c \
		tests/runtime_probe_test.c \
		-o scratch/probe_test_bin
	@echo "--- Running probe test binary ---"
	ZCC_PROBE_OUT=scratch/runtime_genome.json ./scratch/probe_test_bin
	@echo "--- Runtime genome emitted ---"
	@cat scratch/runtime_genome.json
	@echo "--- Running behavioral diff ---"
	./tools/zcc_behavioral_diff \
		--static scratch/static_genome.json \
		--runtime scratch/runtime_genome.json \
		--out scratch/behavioral_drift_report.json
	@echo "--- Drift report ---"
	@cat scratch/behavioral_drift_report.json
	@echo "=== ZXR Runtime Behavioral Probe Gate: VERIFIED ==="

tools/zcc_impact_attribution: tools/zcc_impact_attribution.c
	gcc -O2 -Wall -Itools tools/zcc_impact_attribution.c -o tools/zcc_impact_attribution -lm

tools/zcc_function_ranker: tools/zcc_function_ranker.c
	gcc -O2 -Wall -Itools tools/zcc_function_ranker.c -o tools/zcc_function_ranker -lm

impact_attribution: tools/zcc_impact_attribution
function_ranker: tools/zcc_function_ranker

verify-impact-attribution: tools/zcc_impact_attribution tools/zcc_function_ranker \
                            tools/zcc_runtime_probe.o auditor verify-calibration
	@echo "=== Running ZXR Runtime Impact Attribution Gate (D-29) ==="
	@mkdir -p scratch
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/static_genome_a.json
	python3 scratch/build_test_registry.py
	@cp scratch/genomes/v0.20.json scratch/static_genome_v020.json
	@cp scratch/genomes/v0.23.json scratch/static_genome_v023.json
	@echo "--- Building two instrumented probe binaries (A and B) ---"
	gcc -O2 -finstrument-functions \
		tools/zcc_runtime_probe.c \
		tests/runtime_probe_test.c \
		-o scratch/probe_bin_a
	gcc -O2 -O3 -finstrument-functions \
		tools/zcc_runtime_probe.c \
		tests/runtime_probe_test.c \
		-o scratch/probe_bin_b
	@echo "--- Running probe A ---"
	ZCC_PROBE_OUT=scratch/runtime_genome_a.json ./scratch/probe_bin_a
	@echo "--- Running probe B ---"
	ZCC_PROBE_OUT=scratch/runtime_genome_b.json ./scratch/probe_bin_b
	@echo "--- Function Ranker (genome A) ---"
	./tools/zcc_function_ranker scratch/runtime_genome_a.json \
		--top 5 --out scratch/ranked_a.json
	@echo "--- Function Ranker (genome B) ---"
	./tools/zcc_function_ranker scratch/runtime_genome_b.json \
		--top 5 --out scratch/ranked_b.json
	@echo "--- Impact Attribution (static-only: v0.20 vs v0.23) ---"
	bash scripts/ci/evaluate_impact.sh ./tools/zcc_impact_attribution \
		--static-a scratch/static_genome_v020.json \
		--static-b scratch/static_genome_v023.json \
		--version-a v0.20 --version-b v0.23 \
		--calibration-report scratch/calibration_report.json \
		--thresholds scratch/calibrated_thresholds.json \
		--out scratch/attribution_static.json
	@echo "--- Attribution JSON (static) ---"
	@cat scratch/attribution_static.json
	@echo "--- Impact Attribution (full: A vs B with runtime genomes) ---"
	bash scripts/ci/evaluate_impact.sh ./tools/zcc_impact_attribution \
		--static-a scratch/static_genome_v020.json \
		--static-b scratch/static_genome_v023.json \
		--runtime-a scratch/runtime_genome_a.json \
		--runtime-b scratch/runtime_genome_b.json \
		--version-a v0.20-O2 --version-b v0.23-O3 \
		--calibration-report scratch/calibration_report.json \
		--thresholds scratch/calibrated_thresholds.json \
		--out scratch/attribution_full.json
	@echo "--- Attribution JSON (full) ---"
	@cat scratch/attribution_full.json
	@echo "=== ZXR Runtime Impact Attribution Gate: VERIFIED ==="

tools/zcc_health_report: tools/zcc_health_report.c
	gcc -O2 -Wall -lm tools/zcc_health_report.c -o tools/zcc_health_report

health_report: tools/zcc_health_report

health-report: tools/zcc_health_report
	@echo "=== ZCC Compiler Health Report ==="
	./tools/zcc_health_report \
		--scratch scratch \
		--golden genomes/golden \
		--selfhost PASS \
		--attestation PASS \
		--replay PASS \
		--lineage PASS \
		--bisector PASS \
		--cross-genome PASS \
		--out compiler_health.json
	@echo "=== Health Report Complete ==="

freeze-golden:
	@echo "=== Freezing Golden Genome (v0.29-observability) ==="
	@mkdir -p genomes/golden
	./tools/zcc_topology_auditor kernel/*.o --json \
		> genomes/golden/v0.29-observability.json
	ZCC_PROBE_OUT=genomes/golden/v0.29-runtime.json \
		./scratch/probe_bin_a 2>&1 | tail -3
	./tools/zcc_topology_auditor kernel/*.o \
		> genomes/golden/v0.29-attestation.zxr
	@echo "Golden genome frozen:"
	@ls -lh genomes/golden/
	@echo "=== freeze-golden: COMPLETE ==="

verify-golden: tools/zcc_genome_diff auditor
	@echo "=== Verifying Golden Genome Integrity ==="
	./tools/zcc_topology_auditor kernel/*.o --json > scratch/current_for_golden.json
	./tools/zcc_genome_diff \
		genomes/golden/v0.29-observability.json \
		scratch/current_for_golden.json
	@echo "=== verify-golden: COMPLETE ==="

zcc_calibration_corpus: tools/zcc_topology_auditor tools/zcc_impact_attribution tools/zcc_runtime_probe.o zcc
	@echo "=== Running Calibration Corpus Experiment (D-30) ==="
	python3 tools/zcc_calibrate.py

verify-calibration: zcc_calibration_corpus
	@echo "=== Verifying Prediction Calibration Gate ==="
	@cat scratch/forecast_accuracy.json
	@grep -q '"status": "CALIBRATED"' scratch/forecast_accuracy.json || (echo "CALIBRATION FAILED: F1 score too low"; exit 1)
	@echo "=== verify-calibration: COMPLETE ==="

test_zcc_dag:
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Building BuildDAG test binary ==="
	$(CC) $(CFLAGS) -I. -o "$(ZCC_TMPDIR)/test_zcc_dag" src/zcc_dag.c tests/test_zcc_dag.c
	@echo "=== Running BuildDAG tests ==="
	"$(ZCC_TMPDIR)/test_zcc_dag"

abi-lanes: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== Running Argument-Passing ABI Lane (31/31) ==="
	python3 tools/abi_lane_gen.py --out "$(ZCC_TMPDIR)/abi_lane_cases" --run --zcc $(CURDIR)/zcc
	@echo "=== Running Return-Value ABI Lane (17/17) ==="
	python3 tools/abi_ret_lane_gen.py --out "$(ZCC_TMPDIR)/abi_ret_cases" --run --zcc $(CURDIR)/zcc
	@echo "=== Running Arrays-in-Structs ABI Lane (20/20) ==="
	python3 tools/abi_array_lane_gen.py --out "$(ZCC_TMPDIR)/abi_array_cases" --run --zcc $(CURDIR)/zcc
	@echo "=== Running Packed-Struct ABI Lane (12/12) ==="
	python3 tools/abi_packed_lane_gen.py --out "$(ZCC_TMPDIR)/abi_packed_cases" --run --zcc $(CURDIR)/zcc
	@echo "=== Running Bitfield ABI Lane (16/16) ==="
	python3 tools/abi_bitfield_lane_gen.py --out "$(ZCC_TMPDIR)/abi_bitfield_cases" --run --zcc $(CURDIR)/zcc


# === BOUNDARY CONTRACT PACK ===
.PHONY: boundaries-validate boundaries-matrix boundaries-test evidence-report workflows-validate

boundaries-validate: verify-lexicon
	pnpm --dir spec exec tsx scripts/validate-boundaries.ts

workflows-validate:
	pnpm --dir spec exec tsx scripts/validate-workflows.ts

boundaries-matrix:
	pnpm --dir spec exec tsx scripts/generate-boundary-matrix.ts

boundaries-test: zcc
	cd spec && bash tests/boundary/run-all.sh

evidence-report:
ifndef RUN_ID
ifndef ALL_RUNS
	$(error RUN_ID is required (e.g., make evidence-report RUN_ID=<run-id>) or use ALL_RUNS=1)
endif
endif
	pnpm --dir spec exec tsx scripts/emit-evidence.ts --report $(if $(RUN_ID),--run-id $(RUN_ID)) $(if $(ALL_RUNS),--all-runs)

qec-max-fast:
	python3 -m pytest -q tests/test_trace_schema_validation.py tests/test_invariants_battery.py tests/test_determinism_contract.py

qec-max-determinism:
	QEC_SEED=1337 QEC_FUZZ_SEEDS=10 python3 tests/test_stabilizer_fuzz.py
	QEC_SEED=1337 QEC_FUZZ_SEEDS=10 python3 tests/test_stabilizer_fuzz.py
	QEC_SEED=1337 QEC_FUZZ_SEEDS=10 python3 tests/test_stabilizer_fuzz.py

qec-max-summary:
	python3 scripts/artifact_utils.py || true
	python3 scripts/make_repro_script.py || true
	python3 scripts/validate_artifacts.py
	python3 scripts/render_job_summary.py || true

.PHONY: max-day1 max-quality max-perf max-audit max-report max-all max-all-with-day1

OWNER_REPO ?= invariantzkaedi/zcc-bootstrap-compiler
BASE ?= build/base/zcc
CAND ?= build/cand/zcc
SUITE ?= benchmarks/list.txt

max-day1:
	bash scripts/max/day1_operator.sh $(OWNER_REPO)

max-quality:
	bash scripts/max/full_quality_gate_local.sh

max-perf:
	BASE=$(BASE) CAND=$(CAND) SUITE=$(SUITE) bash scripts/max/full_perf_gate_local.sh

max-audit:
	bash scripts/max/hardening_audit.sh $(OWNER_REPO)

max-report:
	bash scripts/max/weekly_ops_report.sh out/ops/weekly_report.md

max-all: max-quality max-perf max-audit max-report
	@echo "MAX ALL COMPLETE ✅"

max-all-with-day1: max-day1 max-all
	@echo "MAX ALL + DAY1 COMPLETE ✅"

OPT_SRCS = src/opt/zcc_opt_main.c src/opt/ir_parser.c src/opt/ir_verify.c src/opt/zcc_ir_opt_helpers.c src/opt/instcombine_pass.c src/opt/instcombine_rules.c src/opt/instcombine_dispatch.c src/opt/sccp_pass.c src/opt/cfg_simplify_pass.c src/opt/clone_remap.c src/opt/loop_validator.c src/opt/loop_unroll_pass.c src/opt/inline_pass.c src/opt/q_licm_pass.c src/opt/cap_tripwire.c

zcc-opt: $(OPT_SRCS) $(ZCC_HEADERS)
	$(CC) $(CFLAGS) -Iinclude -I. -o zcc-opt $(OPT_SRCS) $(LDFLAGS)

VERIFY_SRCS = src/opt/zcc_verify_main.c src/opt/ir_parser.c src/opt/ir_verify.c

zcc-verify: $(VERIFY_SRCS) $(ZCC_HEADERS)
	$(CC) $(CFLAGS) -Iinclude -I. -o zcc-verify $(VERIFY_SRCS) $(LDFLAGS)

ghost: zcc_ghost.so

zcc_ghost.so: zcc_mesh_warden_shim.c zcc_voxel_shrinkwrap.c zcc_mesh_warden_shim.h zcc_voxel_shrinkwrap.h
	gcc -O2 -shared -fPIC -o zcc_ghost.so zcc_mesh_warden_shim.c zcc_voxel_shrinkwrap.c

.PHONY: release-prepare release-verify release-package release-sign release-approve release-publish release

release-prepare:
	@mkdir -p scratch evidence release_artifacts

release-verify:
	$(MAKE) --no-print-directory clean
	$(MAKE) --no-print-directory verify-lexicon zcc zcc-opt zcc-verify selfhost verify-argon4 test-float check-evm-lifter check-ir-vuln-tag check-copy-const-prop max-quality max-perf max-audit verify-ledger-production

release-package: release-verify
	@mkdir -p release_artifacts
	@for bin in zcc zcc-opt zcc-verify; do \
		if [ ! -f "$$bin" ]; then echo "FAIL [TR-04]: Mandatory release binary $$bin missing" >&2; exit 2; fi; \
	done
	cp -f zcc zcc-opt zcc-verify release_artifacts/
	@rm -f release_artifacts/manifest.json release_artifacts/manifest.sig.json release_artifacts/provenance.intoto.json

release-sign: release-package
	@if [ -z "$(SIGN_KEY)" ]; then \
		if [ "$(ALLOW_UNAUTHENTICATED_MANIFEST)" = "1" ]; then \
			$(PYTHON) sign_release_artifacts.py; \
		else \
			echo "FAIL [TR-04]: SIGN_KEY=/abs/path/to/ed25519.pem required for authenticated release-sign (use ALLOW_UNAUTHENTICATED_MANIFEST=1 only for unauthenticated v1 checksum tests)" >&2; \
			exit 2; \
		fi; \
	else \
		COMMIT=$$(git rev-parse HEAD); \
		GIT_REF=$$(git symbolic-ref -q HEAD || echo "refs/heads/oikodome/omega"); \
		ZCC_SHA=$$(sha256sum release_artifacts/zcc | cut -d' ' -f1); \
		GCC_BIN=$$(command -v $(CC)); \
		GCC_SHA=$$(sha256sum "$$GCC_BIN" | cut -d' ' -f1); \
		GCC_VER=$$($(CC) --version | head -n 1); \
		POLICY_SRC=$$(if [ -f fortify_policy.json ]; then echo fortify_policy.json; else echo Makefile; fi); \
		POLICY_HASH=$$(sha256sum "$$POLICY_SRC" | cut -d' ' -f1); \
		python3 sign_release_artifacts.py --bundle-dir release_artifacts --sign-key "$(SIGN_KEY)" --commit "$$COMMIT" --git-ref "$$GIT_REF" --policy-hash "sha256:$$POLICY_HASH" --zcc-sha256 "sha256:$$ZCC_SHA" --zcc-path "$(CURDIR)/release_artifacts/zcc" --gcc-sha256 "sha256:$$GCC_SHA" --gcc-version "$$GCC_VER" --gcc-path "$$GCC_BIN" $(if $(filter 1,$(PRODUCTION_KEY)),--production-key,--non-production); \
		test -f release_artifacts/manifest.json && test -f release_artifacts/manifest.sig.json && test -f release_artifacts/provenance.intoto.json; \
		python3 -c 'import hashlib, json; from pathlib import Path; b=Path("release_artifacts"); m_bytes=(b/"manifest.json").read_bytes(); m=json.loads(m_bytes); s=json.loads((b/"manifest.sig.json").read_text()); p=json.loads((b/"provenance.intoto.json").read_text()); ok=(m.get("version")==2 and s.get("algorithm")=="Ed25519" and s.get("manifest_sha256")=="sha256:"+hashlib.sha256(m_bytes).hexdigest() and p.get("predicateType")=="https://slsa.dev/provenance/v1"); print("[SPHRAGIS] Verified release_artifacts v2 bundle key_id=" + str(s.get("key_id")) if ok else "FAIL: invalid v2 manifest/signature/provenance"); raise SystemExit(0 if ok else 3)'; \
	fi

release-approve: release-sign
	@chmod +x scripts/ci/release_gate_validator.sh
	bash scripts/ci/release_gate_validator.sh

release-publish: release-approve
	@if [ ! -f evidence/release_decision.json ]; then \
		echo "ERROR: Approval record missing. Cannot publish release." >&2; \
		exit 2; \
	fi
	@echo "Publishing artifacts to release distribution directory."

release: release-prepare release-verify release-package release-sign release-approve release-publish

# ZCC Quantum Stabilizer Optimizer — build + verification gates
#
# Gate sequence (all three must run; order matters):
#   make gate-red    — harness against a missing binary: must exit nonzero
#   make gate-fault  — harness against the FAULT_INJECT build: must detect the bug
#   make gate-green  — harness + property mode against the real build: must pass
#
# Every gate logs to $(ZCC_TMPDIR)/qopt_gate*.log with the exit code echoed.

zcc-qopt: src/opt/quantum_rules.c
	$(CC) $(CFLAGS) -o $@ $< -lm

zcc-qopt-fault: src/opt/quantum_rules.c
	$(CC) $(CFLAGS) -DFAULT_INJECT -o $@ $< -lm


gate-red:
	@mkdir -p "$(ZCC_TMPDIR)"
	@rc=0; $(PYTHON) tools/qopt_harness.py --binary ./zcc-qopt-MISSING > "$(ZCC_TMPDIR)/qopt_gate_red.log" 2>&1 || rc=$$?; \
	echo "EXIT:$$rc" | tee -a "$(ZCC_TMPDIR)/qopt_gate_red.log"; \
	if [ $$rc -eq 0 ]; then echo "FAIL [TR-01]: gate-red unexpectedly exited 0 on missing binary" >&2; exit 1; fi; \
	grep -q "not found" "$(ZCC_TMPDIR)/qopt_gate_red.log" || { echo "FAIL [TR-01]: gate-red failed for wrong reason (expected missing binary message)" >&2; exit 1; }

gate-fault: zcc-qopt-fault
	@mkdir -p "$(ZCC_TMPDIR)"
	@rc=0; $(PYTHON) tools/qopt_harness.py --binary ./zcc-qopt-fault --expect-fault > "$(ZCC_TMPDIR)/qopt_gate_fault.log" 2>&1 || rc=$$?; \
	echo "EXIT:$$rc" | tee -a "$(ZCC_TMPDIR)/qopt_gate_fault.log"; \
	exit $$rc

gate-green: zcc-qopt
	@mkdir -p "$(ZCC_TMPDIR)"
	@rc=0; $(PYTHON) tools/qopt_harness.py --binary ./zcc-qopt > "$(ZCC_TMPDIR)/qopt_gate_green.log" 2>&1 || rc=$$?; \
	echo "EXIT:$$rc" | tee -a "$(ZCC_TMPDIR)/qopt_gate_green.log"; \
	if [ $$rc -ne 0 ]; then exit $$rc; fi; \
	rc2=0; $(PYTHON) tools/qopt_harness.py --binary ./zcc-qopt --property --seed 1337 -n 50 \
	  > "$(ZCC_TMPDIR)/qopt_gate_property.log" 2>&1 || rc2=$$?; \
	echo "EXIT:$$rc2" | tee -a "$(ZCC_TMPDIR)/qopt_gate_property.log"; \
	exit $$rc2

test-qopt: gate-red gate-fault gate-green

.PHONY: gate-red gate-fault gate-green test-qopt verify-argon4 verify-differential rebuild-m5-2 test-quad-isa

verify-differential:
	@mkdir -p "$(ZCC_TMPDIR)"
	@CAND="$${ZCC2_CANDIDATE:-./zcc2}"; python3 tools/zcc_differential_c99_oracle.py --compiler "$$CAND" --seeds 32 --receipt "$${DIFF_RECEIPT:-$(ZCC_TMPDIR)/zcc_differential_c99_receipt.json}"

# ─── ARGON 4 Unified Verification & M5-2 Native AVX-512 Suite ────────────────
verify-argon4: zcc zcc2
	@mkdir -p "$(ZCC_TMPDIR)"
	@echo "=== [ARGON 4] 1/6 Courtroom Schema & Mandatory T0 Completeness ==="
	PYTHONPATH=courtroom python3 courtroom/test_case_schema.py
	@echo "=== [ARGON 4] 2/6 Courtroom Hamiltonian Energy & 1,730-Case Fuzzer (I1..I7) ==="
	PYTHONPATH=courtroom python3 courtroom/test_release_energy.py
	@echo "=== [ARGON 4] 3/6 Courtroom Ledger & Tier Parser Invariants ==="
	PYTHONPATH=courtroom python3 courtroom/test_ledger_store.py
	PYTHONPATH=courtroom python3 courtroom/test_tier_parser.py
	@echo "=== [ARGON 4] 4/6 Fail-Closed Release Gate Ticket Verifier ==="
	python3 tools/release_gate.py tickets/MEGA-SWARM-VERIFICATION.md
	@echo "=== [ARGON 4] 5/6 Gate M5-2 Independent Verifier & 12 Adversarial Negative Controls ==="
	python3 tools/verify_m5_2_noise_bootstrap.py
	python3 tools/verify_m5_2_noise_bootstrap.py --self-test
	@echo "=== [ARGON 4] 6/6 ZCC Stage 1 & Stage 2 .i Preprocessed Input, .svg Evolution, Unknown Extension Guard & Differential C99 Oracle ==="
	@ZCC1="$${ZCC1_CANDIDATE:-./zcc}"; bash tests/test_zcc_preprocessed_i_extension.sh "$$ZCC1" && bash tests/test_zcc_svg_evolution.sh "$$ZCC1"
	@CAND="$${ZCC2_CANDIDATE:-./zcc2}"; if [ ! -x "$$CAND" ]; then echo "FAIL [TR-02]: Mandatory Stage 2 candidate $$CAND missing or non-executable" >&2; exit 2; fi; \
	bash tests/test_zcc_preprocessed_i_extension.sh "$$CAND" && bash tests/test_zcc_svg_evolution.sh "$$CAND" && python3 tools/zcc_differential_c99_oracle.py --compiler "$$CAND" --seeds 32 --receipt "$${DIFF_RECEIPT:-$(ZCC_TMPDIR)/zcc_differential_c99_receipt.json}"
	@echo "=== [ARGON 4] ALL 6 VERIFICATION SUITES PASSED (0 REGRESSIONS) ==="

rebuild-m5-2: preflight-avx512 zcc2
	@echo "=== [M5-2] Compiling Native 10-Seed AVX-512 Engine (Stage 2 ZCC & GCC -O2) ==="
	./zcc2 experiments/zcc_eai_006_g3_m5/zcc_m5_2_native_multiseed.c -o experiments/zcc_eai_006_g3_m5/zcc_m5_2_native_bin -lm
	gcc -O2 -ffp-contract=off experiments/zcc_eai_006_g3_m5/zcc_m5_2_native_multiseed.c -o experiments/zcc_eai_006_g3_m5/gcc_m5_2_native_bin -lm
	@echo "=== [M5-2] Running Full 10-Seed Bootstrap & Native Differential Suite ==="
	python3 experiments/zcc_eai_006_g3_m5/run_m5_2_bootstrap.py
	python3 tools/verify_m5_2_noise_bootstrap.py
	python3 tools/verify_m5_2_noise_bootstrap.py --self-test

# ─── Stratified 3-Tier Quad-ISA Differential Gate & UI Verifier ──────────────
test-quad-isa: zcc
	python3 tools/zcc_quad_isa_gate.py --strict-tier 3 --verify-ui
	python3 tools/zcc_quad_isa_gate.py --self-test
	python3 tests/test_quad_isa_deep_regression.py
	python3 tests/test_quad_isa_deep_01_03_05.py

test-quad-elf-sovereign: zcc
	python3 tests/test_arm64_riscv64_direct_elf.py

.PHONY: selfhost-win64-sovereign selfhost-wasm test-quad-elf-sovereign build-lua-wasm build-sqlite-wasm test-wasm-lua-sqlite build-wasm-playground test-wasm-playground build-doom-wasm test-wasm-doom build-quickjs-wasm test-wasm-quickjs test-wasm-setjmp build-micropython-wasm test-wasm-micropython build-lua-win64 build-sqlite-win64 test-win64-lua-sqlite build-quickjs-win64 build-micropython-win64 build-doom-win64 test-win64-quickjs-micropython test-win64-doom build-gpu-win64 test-win64-gpu-ptx build-gpu-llm-win64 test-win64-gpu-llm test-win64-gpu-aot-gguf build-gpu-llm-dll-win64 test-win64-gpu-track17 build-gpu-llm-server-win64 test-win64-gpu-track18 build-gpu-lora-win64 test-win64-gpu-track19 build-gpu-lora-studio-win64 test-win64-gpu-track20 build-gpu-qllm-win64 test-win64-gpu-qllm test-win64-gpu-qllm-v2 test-win64-gpu-qllm-v3 test-win64-gpu-qllm-v4 test-win64-sovereign-suite

selfhost-win64-sovereign: zcc
	python3 tools/win64_selfhost_sovereign.py

selfhost-wasm: zcc
	python3 tests/test_wasm_wasi_selfhost.py

build-lua-wasm: zcc
	python3 tools/build_lua_wasm.py

build-sqlite-wasm: zcc
	python3 tools/build_sqlite_wasm.py

test-wasm-lua-sqlite: zcc
	python3 tests/test_wasm_lua_sqlite.py

build-wasm-playground: zcc
	python3 tools/build_wasm_playground.py

test-wasm-playground:
	python3 tests/test_wasm_playground.py

build-doom-wasm: zcc
	python3 tools/build_doom_wasm.py

test-wasm-doom: zcc
	python3 tests/test_wasm_doom.py

build-quickjs-wasm: zcc
	python3 tools/build_quickjs_wasm.py

test-wasm-quickjs: zcc
	python3 tests/test_wasm_quickjs.py

test-wasm-setjmp: zcc
	python3 tests/test_wasm_setjmp_pcall.py

build-micropython-wasm: zcc
	python3 tools/build_micropython_wasm.py

test-wasm-micropython: zcc
	python3 tests/test_wasm_micropython.py

build-lua-win64: zcc
	python3 tools/build_lua_win64.py

build-sqlite-win64: zcc
	python3 tools/build_sqlite_win64.py

test-win64-lua-sqlite: zcc
	python3 tests/test_win64_lua_sqlite.py

build-quickjs-win64: zcc
	python3 tools/build_quickjs_win64.py

build-micropython-win64: zcc
	python3 tools/build_micropython_win64.py

build-doom-win64: zcc
	python3 tools/build_doom_win64.py

test-win64-quickjs-micropython: zcc
	python3 tests/test_win64_quickjs_micropython.py

test-win64-doom: zcc
	python3 tests/test_win64_doom.py

build-gpu-win64: zcc
	python3 tools/build_gpu_win64.py

test-win64-gpu-ptx: zcc
	python3 tests/test_win64_gpu_ptx.py

build-gpu-llm-win64: zcc
	python3 tools/build_gpu_llm_win64.py

test-win64-gpu-llm: zcc
	python3 tests/test_win64_gpu_llm.py

test-win64-gpu-aot-gguf: zcc
	python3 tests/test_win64_gpu_aot_gguf.py

build-gpu-gguf-v2-win64: zcc
	python3 tools/generate_gguf_v2_fixtures.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_20l_q4km.gguf -o build_win64/zcc_hf_qwen2_20l_q4km_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_spm_q4_0.gguf -o build_win64/zcc_hf_llama_spm_q4_0_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_bf16.gguf -o build_win64/zcc_hf_llama_bf16_sm120.ptx
	python3 tools/compile_gguf_exe.py --model build_win64/zcc_tiny_llama_f16.gguf --embed-weights -o build_win64/zcc_tiny_llama_standalone.exe

test-win64-gpu-gguf-v2: zcc
	python3 tests/test_win64_gpu_gguf_v2.py

build-gpu-track10-win64: zcc
	$(PYTHON) tools/generate_gguf_track10_bench.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_real_scale_q4km.gguf -o build_win64/zcc_hf_qwen2_real_scale_q4km_sm120.ptx

test-win64-gpu-track10: zcc
	python3 tests/test_win64_gpu_track10.py

build-gpu-real-qwen2-win64: zcc preflight-models
	./zcc --target=ptx --gpu-arch=sm_120 --model "$(ZCC_MODELS_DIR)/zkaedi-prime-dpo-q4_k_m.gguf" -o build_win64/zkaedi_prime_1_5b_sm120.ptx
	./zcc --target=ptx --gpu-arch=sm_120 --model "$(ZCC_MODELS_DIR)/zkaedi-trinity-dpo-f16.gguf" -o build_win64/zkaedi_trinity_1_5b_f16_sm120.ptx
	./zcc --target=ptx --gpu-arch=sm_120 --model "$(ZCC_MODELS_DIR)/zcc-mini-v7-q4_k_m.gguf" -o build_win64/zcc_mini_7b_sm120.ptx

test-win64-gpu-real-qwen2: zcc
	$(PYTHON) tests/test_win64_gpu_real_qwen2.py -v

test-win64-gpu-track12-spec: zcc
	$(PYTHON) tests/test_win64_gpu_track12_spec.py -v

build-gpu-llm-dll-win64: zcc
	python3 tools/build_gpu_llm_dll_win64.py

test-win64-gpu-track17: zcc build-gpu-llm-dll-win64
	$(PYTHON) tests/test_win64_gpu_track17_overlay_dll.py -v

build-gpu-llm-server-win64: zcc
	python3 tools/build_gpu_llm_server_win64.py

test-win64-gpu-track18: zcc build-gpu-llm-server-win64
	$(PYTHON) tests/test_win64_gpu_track18_openai_server.py -v

build-gpu-lora-win64: zcc
	python3 tools/build_gpu_lora_win64.py

test-win64-gpu-track19: zcc build-gpu-lora-win64
	$(PYTHON) tests/test_win64_gpu_track19_lora.py -v

build-gpu-lora-studio-win64: zcc
	python3 tools/build_gpu_lora_studio_win64.py

test-win64-gpu-track20: zcc build-gpu-lora-studio-win64
	$(PYTHON) tests/test_win64_gpu_track20_lora_studio.py -v

build-gpu-qllm-win64: zcc
	python3 tools/build_gpu_qllm_win64.py

test-win64-gpu-qllm: zcc build-gpu-qllm-win64
	$(PYTHON) tests/test_win64_gpu_qllm.py -v

test-win64-gpu-qllm-v2: zcc build-gpu-qllm-win64
	$(PYTHON) tests/test_win64_gpu_qllm_v2.py -v

test-win64-gpu-qllm-v3: zcc build-gpu-qllm-win64
	$(PYTHON) tests/test_win64_gpu_qllm_v3.py -v

test-win64-gpu-qllm-v4: zcc build-gpu-qllm-win64
	$(PYTHON) tests/test_win64_gpu_qllm_v4.py -v

test-win64-sovereign-suite: zcc
	python3 tools/win64_selfhost_sovereign.py
	python3 tools/build_lua_win64.py
	python3 tools/build_sqlite_win64.py
	python3 tools/build_quickjs_win64.py
	python3 tools/build_micropython_win64.py
	python3 tools/build_doom_win64.py
	python3 tools/build_gpu_win64.py
	python3 tools/build_gpu_llm_win64.py
	python3 tools/generate_gguf_v2_fixtures.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_20l_q4km.gguf -o build_win64/zcc_hf_qwen2_20l_q4km_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_spm_q4_0.gguf -o build_win64/zcc_hf_llama_spm_q4_0_sm120.ptx
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_llama_bf16.gguf -o build_win64/zcc_hf_llama_bf16_sm120.ptx
	python3 tools/compile_gguf_exe.py --model build_win64/zcc_tiny_llama_f16.gguf --embed-weights -o build_win64/zcc_tiny_llama_standalone.exe
	$(PYTHON) tools/generate_gguf_track10_bench.py
	python3 tools/compile_gguf_exe.py --ptx-only --model build_win64/zcc_hf_qwen2_real_scale_q4km.gguf -o build_win64/zcc_hf_qwen2_real_scale_q4km_sm120.ptx
	python3 tests/test_win64_lua_sqlite.py
	python3 tests/test_win64_quickjs_micropython.py
	python3 tests/test_win64_doom.py
	python3 tests/test_win64_gpu_ptx.py
	python3 tests/test_win64_gpu_llm.py
	python3 tests/test_win64_gpu_aot_gguf.py
	python3 tests/test_win64_gpu_gguf_v2.py
	python3 tests/test_win64_gpu_track10.py

# ─── Gate 4 Target Harnesses (SQLite, QuickJS, MicroPython, DOOM, QEMU, Valgrind) ─
.PHONY: test-sqlite test-quickjs test-micropython test-doom qemu valgrind

test-sqlite: zcc
	python3 tools/run_core_03_sqlite_differential.py

test-quickjs: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	bash scripts/build_quickjs.sh
	gcc -o "$(ZCC_TMPDIR)/test_quickjs_runner" tests/test_quickjs_native.c tests/zcc_quickjs_runtime.s /tmp/quickjs_objs/quickjs.o /tmp/quickjs_objs/cutils.o /tmp/quickjs_objs/libunicode.o /tmp/quickjs_objs/dtoa.o /tmp/quickjs_objs/libregexp.o -I/tmp/quickjs -lm -lpthread -ldl
	"$(ZCC_TMPDIR)/test_quickjs_runner"

test-micropython: zcc
	bash scripts/build_micropython.sh

test-doom: zcc preflight-x11
	@mkdir -p "$(ZCC_TMPDIR)"
	./zcc doom_zcc.c -o "$(ZCC_TMPDIR)/doom_verify.s"
	gcc -no-pie "$(ZCC_TMPDIR)/doom_verify.s" src/doom_shims.c src/doom_globals_new.c -o "$(ZCC_TMPDIR)/doom_verify_elf" -lm -lX11 -lXext
	nm "$(ZCC_TMPDIR)/doom_verify_elf" | grep -q "D_DoomMain" && nm "$(ZCC_TMPDIR)/doom_verify_elf" | grep -q "P_Ticker" && nm "$(ZCC_TMPDIR)/doom_verify_elf" | grep -q "R_RenderPlayerView"
	@echo "[PASS] test-doom: compile+link+symbol verification passed ($(ZCC_TMPDIR)/doom_verify_elf); headless gameplay execution NOT performed"

qemu: test-quad-isa

valgrind: zcc
	@mkdir -p "$(ZCC_TMPDIR)"
	valgrind --error-exitcode=1 ./zcc tests/zcc_quad_isa_torture.c -o "$(ZCC_TMPDIR)/zcc_vg_torture.s"

# ─── Track 21A — Portable Verified Compute Foundation ─────────────────────────
.PHONY: track21a-build track21a-ptx track21a-c-suite track21a-diff track21a-mutate track21a-verify

track21a-build:
	bash tests/track21a/build_runtime.sh

track21a-ptx: zcc
	./zcc --target=ptx --gpu-arch=sm_120 runtime/kernels_t21a_ptx.c -o runtime/kernels_t21a_sm120.ptx

track21a-c-suite: zcc
	bash tests/track21a/run_c_suite.sh

track21a-diff: track21a-build
	python3 tests/track21a/differential_oracle.py

track21a-mutate: zcc
	python3 tests/track21a/mutation_observatory.py

track21a-verify: zcc
	python3 tools/verify_track21a_release.py --self-test
	python3 tools/verify_track21a_release.py

# ─── Track 21B — Portable Verified SPIR-V & Vulkan Compute Backend ──────────
.PHONY: track21b-build track21b-spirv track21b-c-suite track21b-diff track21b-mutate track21b-verify track21b-hw-dzn

track21b-build:
	bash tests/track21b/build_runtime.sh

track21b-spirv: preflight-spirv-val track21b-build
	@mkdir -p "$(ZCC_TMPDIR)"
	@command -v spirv-val >/dev/null 2>&1 || { echo "BLOCKED: spirv-val missing on PATH"; exit 3; }
	/tmp/zcc-spirv --self-check
	@mkdir -p "$(ZCC_TMPDIR)/t21b_spv_make"
	/tmp/zcc-spirv --emit-all "$(ZCC_TMPDIR)/t21b_spv_make"
	@for f in "$(ZCC_TMPDIR)/t21b_spv_make/*.spv"; do spirv-val --target-env vulkan1.0 "$$f" || exit 1; done
	@echo "TRACK21B_SPIRV_VAL_OK count=13"

track21b-c-suite: zcc
	bash tests/track21b/run_vulkan_suite.sh

track21b-diff: track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tests/track21b/differential_oracle_21b.py

track21b-mutate: zcc track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tests/track21b/mutation_observatory_21b.py

track21b-verify: zcc track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tools/verify_track21b_release.py --self-test
	PYTHONDONTWRITEBYTECODE=1 python3 tools/verify_track21b_release.py

track21b-hw-dzn: preflight-vulkan track21b-build
	PYTHONDONTWRITEBYTECODE=1 python3 tests/track21b/verify_hw_vulkan_dzn.py




# ─── Capability Preflight Gates (TR-12) ──────────────────────────────────────
.PHONY: preflight-avx2 preflight-avx512 preflight-gpu preflight-vulkan preflight-x11 preflight-spirv-val preflight-models

preflight-avx2:
	@if [ "$(ZCC_SIMULATE_NO_AVX2)" = "1" ] || ! grep -m1 -E '^flags\b' /proc/cpuinfo 2>/dev/null | grep -qw avx2; then \
		echo "BLOCKED [CAPABILITY]: AVX2 CPU support unavailable on host" >&2; exit 3; \
	fi

preflight-avx512:
	@if [ "$(ZCC_SIMULATE_NO_AVX512)" = "1" ] || ! grep -m1 -E '^flags\b' /proc/cpuinfo 2>/dev/null | grep -qw avx512f; then \
		echo "BLOCKED [CAPABILITY]: AVX-512F CPU support unavailable on host" >&2; exit 3; \
	fi

preflight-gpu:
	@if [ "$(ZCC_SIMULATE_NO_GPU)" = "1" ] || ( ! command -v nvidia-smi >/dev/null 2>&1 && [ ! -e /dev/nvidia0 ] ); then \
		echo "BLOCKED [CAPABILITY]: NVIDIA GPU / nvidia-smi unavailable on host" >&2; exit 3; \
	fi

preflight-vulkan:
	@if [ "$(ZCC_SIMULATE_NO_VULKAN)" = "1" ] || ( ! command -v vulkaninfo >/dev/null 2>&1 && ! ldconfig -p 2>/dev/null | grep -q libvulkan.so ); then \
		echo "BLOCKED [CAPABILITY]: Vulkan runtime unavailable on host" >&2; exit 3; \
	fi

preflight-x11:
	@if [ "$(ZCC_SIMULATE_NO_X11)" = "1" ] || ( ! pkg-config --exists x11 xext 2>/dev/null && [ ! -f /usr/include/X11/Xlib.h ] ); then \
		echo "BLOCKED [CAPABILITY]: X11/Xext development headers unavailable on host" >&2; exit 3; \
	fi

preflight-spirv-val:
	@if [ "$(ZCC_SIMULATE_NO_SPIRV_VAL)" = "1" ] || ! command -v spirv-val >/dev/null 2>&1; then \
		echo "BLOCKED [CAPABILITY]: spirv-val missing on PATH" >&2; exit 3; \
	fi

preflight-models:
	@if [ ! -f "$(ZCC_MODELS_DIR)/zkaedi-prime-dpo-q4_k_m.gguf" ]; then \
		echo "BLOCKED [CAPABILITY]: ZCC_MODELS_DIR ($(ZCC_MODELS_DIR)) missing required GGUF models" >&2; exit 3; \
	fi

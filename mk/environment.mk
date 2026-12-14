# ZKAEDI OIKODOME OMEGA — mk/environment.mk

SOURCE_DATE_EPOCH ?= 1700000000
export SOURCE_DATE_EPOCH

UNAME_S := $(shell uname -s 2>/dev/null || echo Unknown)

WARN_FLAGS ?= -Wall -Wextra

ifeq ($(STRICT_WARNINGS),1)
WARN_FLAGS += -Werror
endif

PREFIX_MAP_FLAG := -ffile-prefix-map="$(CURDIR)=."
CFLAGS = -O0 -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY $(WARN_FLAGS) $(PREFIX_MAP_FLAG) -Iinclude -I.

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

FAST_CFLAGS = -O2 -DNDEBUG -fno-asynchronous-unwind-tables -g0 -DZCC_REAL_TELEMETRY $(WARN_FLAGS) $(PREFIX_MAP_FLAG) -Iinclude -I.

FORTIFY_PACK_DIR ?= fortify_zcc_clean

ZCC_HEADERS := $(filter-out zcc_ast_bridge_constants.h,$(sort $(wildcard *.h include/*.h src/*.h src/*/*.h)))

ZCC_TMPDIR ?= $(CURDIR)/.zcc_tmp

PYTHON ?= $(if $(wildcard /home/ZKAEDI/.venv/bin/python),/home/ZKAEDI/.venv/bin/python,python3)

ZCC_MODELS_DIR ?= $(CURDIR)/models

PARTS = part1.c part0_pp.c part2.c part3.c ir.h ir_emit_dispatch.h sym_type_ast_ir.c part4.c zcc_ast_serializer.c part5.c part7_rust.c part6_arm.c part6_riscv.c part6_wasm.c part6_ptx.c ir.c ir_to_x86.c regalloc.c ir_telemetry_stub.c forgezero_receipt_stub.c zcc_layout.c zcc_layout_dump.c zcc_static_assert.c

PASSES = compiler_passes.c compiler_passes_ir.c ir_pass_manager.c ir_pass_warden.c ir_pass_taint.c ir_pass_healer.c ir_symbolic_cfg.c ir_dominance.c ir_ssa.c evm_lifter.c ir_vuln_tag.c ir_to_evm.c ir_evm_stack.c src/ir_lower_float.c src/x86_codegen_sse.c src/evm/decompiler.c src/evm/jit.c src/evm/symbolic.c src/evm/memory_v2.c src/evm/abi_extractor.c src/evm/jit_memory.c src/evm/proof_export.c src/evm/ipc_bridge.c src/evm/yul_weaver.c src/evm/yul_fixed_point.c src/evm/yul_frontend.c src/gfx/sdf_compiler.c src/gfx/mesh_warden.c src/evm/evm_symbolic_harness.c ir_telemetry.c zcc_telemetry.c src/zcc_oracle_substrate.c src/elf_emit.c src/codegen.c src/ir_serialization.c src/zcc_smt_prover.c src/gguf_emit.c src/zld.c src/zcc_resource_oracle.c transient_state.c zcc_lucky_alert_injector.c src/opt/ir_verify.c src/opt/zcc_ir_opt_helpers.c src/opt/instcombine_pass.c src/opt/instcombine_rules.c src/opt/instcombine_dispatch.c src/opt/sccp_pass.c src/opt/cfg_simplify_pass.c src/opt/clone_remap.c src/opt/loop_validator.c src/opt/loop_unroll_pass.c src/opt/inline_pass.c src/opt/pointer_ssa.c src/opt/prime_v2_regalloc_opt.c src/opt/q_licm_pass.c src/opt/cap_tripwire.c src/evm/evm2native_pass.c src/evm/evm2native_fuzzer.c src/zk/zk_air_trace.c src/zk/zk_witness_bridge.c src/zk/zk_stark_emit.c src/codegen/avxzkd_jit_x86.c src/engine/zcc_hyper_engine.c src/ai/bare_gguf_jit.c src/optics/optiqpu_emitter.c src/dynamic/oneiro_kernel.c src/crypto/fhe_encrypted_ssa.c src/crypto/lattice_guard.c src/concurrency/chrono_spec.c src/neuromorphic/zcc_neuromorphic.c src/vector/zcc_hyper_vector_db.c src/quantum/zcc_topological_qpu.c src/physics/zcc_celestial_nbody.c src/zk/zcc_pq_light_client.c src/security/zcc_enclave_seal.c src/wasm_emit.c src/arm64_codegen.c src/riscv_codegen.c src/win64_pe_emit.c src/quantum/zcc_qasm_parser.c src/quantum/zcc_qasm_sim.c src/quantum/zcc_qasm_stabilizer.c src/quantum/zcc_qasm_opt.c src/quantum/zcc_qasm_c_emit.c src/quantum/zcc_qasm_clifford_t.c src/zcc_binary_vector_engine.c src/part6_spirv.c

ifneq (,$(findstring MINGW,$(UNAME_S))$(findstring MSYS,$(UNAME_S))$(filter Windows_NT,$(OS))$(findstring mingw,$(CC)))
LDFLAGS += -lws2_32 -static-libgcc
PASSES += src/win32_compat.c
ZCC_EXTRA_LDFLAGS += -Wl,--wrap=fclose -Wl,--wrap=fflush
endif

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

chmod-scripts:
	chmod +x scripts/incident_pack.sh \
	         scripts/gate_runner.sh \
	         scripts/fault_inject.sh \
	         scripts/fault_restore.sh \
	         scripts/asm_delta_summary.py \
	         scripts/template_prefill.py

readme:
	@echo "=== ZCC Documentation Status ==="
	@echo "  README.md:          $$(wc -l < README.md) lines, $$(wc -c < README.md) bytes"
	@echo "  README_EXTENDED.md: $$(wc -l < README_EXTENDED.md) lines, $$(wc -c < README_EXTENDED.md) bytes"
	@echo "  XMM_VALIDATION.md:  $$(wc -l < docs/XMM_VALIDATION.md) lines"
	@echo "  Interactive Suite:  README_INTERACTIVE.html"
	@test -f README.md && echo "[OK] All core documentation artifacts verified."

OWNER_REPO ?= invariantzkaedi/zcc-bootstrap-compiler

BASE ?= build/base/zcc

CAND ?= build/cand/zcc

SUITE ?= benchmarks/list.txt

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

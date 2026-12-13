# ZKAEDI OIKODOMĒ Ω — Sovereign Modular Root Makefile
# Preserves 100% public target interface and .DEFAULT_GOAL := all

.DEFAULT_GOAL := all

.SECONDARY: zcc zcc2 zcc3

include mk/environment.mk

all: zcc zcc-opt zcc-verify
	@if [ -n "$(OUT)" ]; then \
		mkdir -p $(OUT); \
		cp -f zcc $(OUT)/zcc; \
		cp -f zcc-opt $(OUT)/zcc-opt; \
		cp -f zcc-verify $(OUT)/zcc-verify; \
	fi


.PHONY: all clean selfhost selfhost-fast verify-lexicon check-governance check-warnings check-warnings-clang compat-smoke compat-extended compat-report compat-report-ci pp-crlf-gate fortify-ad fortify-ci fortify-snapshot fortify-recursive fortify-recursive-ci fortify-pack-init fortify-pack-preflight fortify-pack-layout fortify-pack-production fortify-pack-replay fortify-pack-clean supercharge-ad test test-float test-ir rust-front-smoke check-rust-c-ffi check-evm-lifter check-ir-vuln-tag check-forgezero-receipt check-ir-bridge-guard check-copy-const-prop verify-attestation verify-replay-pack verify-genome-diff genome_diff verify-lineage stability_observatory topology_bisector cross_genome build_ledger verify-stability verify-bisector verify-cross-genome verify-ledger runtime_probe behavioral_diff verify-runtime-probe impact_attribution function_ranker verify-impact-attribution health_report verify-golden freeze-golden zcc_calibration_corpus verify-calibration zjs test-zjs visualize-svg-diffs wasm-svg-bridge test_zcc_dag abi-lanes dream dream-auto apply-blueprints test-upgrade-div test-avxzkd fullcov check-fullcov kernel kernel-stage2 kernel-stage3 kernel-verify test-quantum-dex-avx2 test-py-quantum-dex test-quantum-unified test-py-quantum-unified curl-verify test-cqas-superposition test-parallel-dispatch test-triton-bridge test-topological-qpu test-qasm-stabilizer test-temporal-drift pico-hil-verify wots-zk-verify blackwell-tensor-verify observatory-ws-verify test-multi-arch-qasm test-qasm3-surface-qec test-qec-decoder test-perf-energy test-sovereign-hardening benchmark-all competition-arena test-hyper-vector-db test-binary-vector-engine test-ai-tensor-ir test-mixed-precision-quant test-speculative-dma-ring test-flash-attention-avx2 test-prime-omega fuse-all-gauntlet selfhost-sovereign incident-pack incident-pack-ci chmod-scripts verify verify-self-test verify-wsl verify-fast verify-reproducible evidence boundary-gates selfhost-raw check-qasm check-qasm-opt check-qasm-c check-qasm-gauntlet check-quantum-dsp check-quantum-zk-riscv check-quantum-zk-sp1 quantum-zk-guest sp1-prove-diff sp1-prove-local sp1-prove-network sp1-vkey test-foundry-quantum deploy-anvil-quantum check-quantum-yul gas-profile-quantum-yul check-quantum-pipeline-all prompt-guard-verify test-xmm readme swarm-fuzz swarm-fuzz-clean release-gate courtroom-gate ci-gate boundaries-validate boundaries-matrix boundaries-test evidence-report workflows-validate max-day1 max-quality max-perf max-audit max-report max-all max-all-with-day1 release-prepare release-verify release-package release-sign release-approve release-publish release gate-red gate-fault gate-green test-qopt verify-argon4 verify-differential rebuild-m5-2 test-quad-isa selfhost-win64-sovereign selfhost-wasm test-quad-elf-sovereign build-lua-wasm build-sqlite-wasm test-wasm-lua-sqlite build-wasm-playground test-wasm-playground build-doom-wasm test-wasm-doom build-quickjs-wasm test-wasm-quickjs test-wasm-setjmp build-micropython-wasm test-wasm-micropython build-lua-win64 build-sqlite-win64 test-win64-lua-sqlite build-quickjs-win64 build-micropython-win64 build-doom-win64 test-win64-quickjs-micropython test-win64-doom build-gpu-win64 test-win64-gpu-ptx build-gpu-llm-win64 test-win64-gpu-llm test-win64-gpu-aot-gguf build-gpu-llm-dll-win64 test-win64-gpu-track17 build-gpu-llm-server-win64 test-win64-gpu-track18 build-gpu-lora-win64 test-win64-gpu-track19 build-gpu-lora-studio-win64 test-win64-gpu-track20 build-gpu-qllm-win64 test-win64-gpu-qllm test-win64-gpu-qllm-v2 test-win64-gpu-qllm-v3 test-win64-gpu-qllm-v4 test-win64-sovereign-suite test-sqlite test-quickjs test-micropython test-doom qemu valgrind track21a-build track21a-ptx track21a-c-suite track21a-diff track21a-mutate track21a-verify track21b-build track21b-spirv track21b-c-suite track21b-diff track21b-mutate track21b-verify track21b-hw-dzn preflight-avx2 preflight-avx512 preflight-gpu preflight-vulkan preflight-x11 preflight-spirv-val preflight-models

include mk/core.mk
include mk/bootstrap.mk
include mk/targets.mk
include mk/accelerators.mk
include mk/intelligence.mk
include mk/quantum.mk
include mk/workloads.mk
include mk/qualification.mk
include mk/release.mk

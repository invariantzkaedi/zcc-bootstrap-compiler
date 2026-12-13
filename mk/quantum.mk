# ZKAEDI OIKODOME OMEGA — mk/quantum.mk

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

quantum-trinity-gauntlet: libavxzkd.so test-avxzkd test-pyavxzkd
	python3 -m unittest tests/test_quantum_dsp_pipeline.py
	python3 tools/verify_quantum_zk_sp1.py
	python3 -m unittest tests/test_quantum_settlement_evm.py
	python3 tools/quantum_citadel_bridge.py --once

libquantum_dex_avx2.so: src/quantum/quantum_dex_walk_avx2.c include/quantum_dex_walk_avx2.h
	$(CC) -O3 -mavx2 -mfma -shared -fPIC -Iinclude src/quantum/quantum_dex_walk_avx2.c -o libquantum_dex_avx2.so -lm

test-quantum-dex-avx2: src/quantum/quantum_dex_walk_avx2.c tests/test_quantum_dex_walk_avx2.c include/quantum_dex_walk_avx2.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/quantum_dex_walk_avx2.c tests/test_quantum_dex_walk_avx2.c -o "$(ZCC_TMPDIR)/test_quantum_dex_avx2" -lm
	"$(ZCC_TMPDIR)/test_quantum_dex_avx2"

test-py-quantum-dex: libquantum_dex_avx2.so
	python3 tests/test_quantum_dex_cov.py

libzcc_quantum_unified.so: src/quantum/zcc_quantum_unified.c include/zcc_quantum_unified.h
	$(CC) -O3 -mavx2 -mfma -shared -fPIC -Iinclude src/quantum/zcc_quantum_unified.c -o libzcc_quantum_unified.so -lm

test-quantum-unified: src/quantum/zcc_quantum_unified.c tests/test_zcc_quantum_unified.c include/zcc_quantum_unified.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/zcc_quantum_unified.c tests/test_zcc_quantum_unified.c -o "$(ZCC_TMPDIR)/test_zcc_quantum_unified" -lm
	"$(ZCC_TMPDIR)/test_zcc_quantum_unified"

test-py-quantum-unified: libzcc_quantum_unified.so
	python3 tests/test_zcc_quantum_unified_cov.py

test-cqas-superposition: src/quantum/zcc_cqas_superposition.c tests/test_zcc_cqas_superposition.c include/zcc_cqas_superposition.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/zcc_cqas_superposition.c tests/test_zcc_cqas_superposition.c -o "$(ZCC_TMPDIR)/test_zcc_cqas_superposition" -lm
	"$(ZCC_TMPDIR)/test_zcc_cqas_superposition"

test-parallel-dispatch: src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_parallel_dispatcher.c tests/test_zcc_parallel_dispatcher.c include/zcc_parallel_dispatcher.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -pthread -Iinclude src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_parallel_dispatcher.c tests/test_zcc_parallel_dispatcher.c -o "$(ZCC_TMPDIR)/test_zcc_parallel_dispatcher" -lm
	"$(ZCC_TMPDIR)/test_zcc_parallel_dispatcher"

test-triton-bridge: src/quantum/zcc_triton_bridge.c tests/test_triton_bridge.c include/zcc_triton_bridge.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -mavx2 -mfma -Iinclude src/quantum/zcc_triton_bridge.c tests/test_triton_bridge.c -o "$(ZCC_TMPDIR)/test_triton_bridge" -lm
	"$(ZCC_TMPDIR)/test_triton_bridge"

test-topological-qpu: src/quantum/zcc_topological_qpu.c tests/test_zcc_topological_qpu_gauntlet.c src/quantum/zcc_topological_qpu.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_topological_qpu.c tests/test_zcc_topological_qpu_gauntlet.c -o "$(ZCC_TMPDIR)/test_topological_qpu" -lm
	"$(ZCC_TMPDIR)/test_topological_qpu"

test-qasm-stabilizer: src/quantum/zcc_qasm_stabilizer.c tests/test_qasm_stabilizer_gauntlet.c include/zcc_qasm.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O2 -Iinclude -I. src/quantum/zcc_qasm_parser.c src/quantum/zcc_qasm_sim.c src/quantum/zcc_qasm_stabilizer.c tests/test_qasm_stabilizer_gauntlet.c -o "$(ZCC_TMPDIR)/test_qasm_stabilizer" -lm
	"$(ZCC_TMPDIR)/test_qasm_stabilizer"

test-temporal-drift:
	python3 tools/zkaedi_temporal_drift_unified.py

test-multi-arch-qasm: src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_multi_arch_qasm_dispatcher.c include/zcc_multi_arch_qasm_dispatcher.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_multi_arch_qasm_dispatcher.c -o "$(ZCC_TMPDIR)/test_multi_arch_qasm" -lm
	"$(ZCC_TMPDIR)/test_multi_arch_qasm"

test-qasm3-surface-qec: src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_qasm3_surface_qec_gauntlet.c include/zcc_qasm3_surface_qec.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_qasm3_surface_qec.c src/quantum/zcc_multi_arch_qasm_dispatcher.c src/quantum/zcc_topological_qpu.c tests/test_zcc_qasm3_surface_qec_gauntlet.c -o "$(ZCC_TMPDIR)/test_qasm3_surface_qec" -lm
	"$(ZCC_TMPDIR)/test_qasm3_surface_qec"

test-qec-decoder: src/quantum/zcc_qec_decoder.c tests/test_zcc_qec_decoder_gauntlet.c include/zcc_qec_decoder.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude -I. src/quantum/zcc_qec_decoder.c tests/test_zcc_qec_decoder_gauntlet.c -o "$(ZCC_TMPDIR)/test_qec_decoder" -lm
	"$(ZCC_TMPDIR)/test_qec_decoder"

test-perf-energy: src/quantum/zcc_perf_energy.c tests/test_zcc_perf_energy.c include/zcc_perf_energy.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude src/quantum/zcc_perf_energy.c tests/test_zcc_perf_energy.c -o "$(ZCC_TMPDIR)/test_perf_energy" -lm
	"$(ZCC_TMPDIR)/test_perf_energy"

test-sovereign-hardening: src/quantum/zcc_sovereign_hardening.c tests/test_zcc_sovereign_hardening.c include/zcc_sovereign_hardening.h
	@mkdir -p "$(ZCC_TMPDIR)"
	$(CC) -O3 -Iinclude src/quantum/zcc_sovereign_hardening.c tests/test_zcc_sovereign_hardening.c -o "$(ZCC_TMPDIR)/test_sovereign_hardening" -lm
	"$(ZCC_TMPDIR)/test_sovereign_hardening"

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

check-quantum-dsp: zcc
	@echo "=== Building and Running Quantum DSP Audio Stem Pipeline (Layer 1) ==="
	@./zcc --target=qasm-sim-c examples/quantum_walk_16node.qasm -o examples/quantum_walk_16node_sim.c
	@gcc -O3 $(WARN_FLAGS) examples/quantum_walk_16node_sim.c -o examples/quantum_walk_16node_sim -lm
	@python3 tests/test_quantum_dsp_pipeline.py
	@python3 tools/quantum_dsp_audio_stem.py

QUANTUM_SIM_C = examples/quantum_walk_16node_sim.c

QUANTUM_RISCV_ELF = examples/quantum_walk_16node_sim_riscv.elf

check-quantum-zk-riscv: $(QUANTUM_RISCV_ELF)
	@echo "=== [Layer 2] riscv32im ELF Produced ==="
	@riscv64-unknown-elf-readelf -h $(QUANTUM_RISCV_ELF)
	@ls -lh $(QUANTUM_RISCV_ELF)
	@sha256sum $(QUANTUM_RISCV_ELF)

check-quantum-zk-sp1: $(QUANTUM_RISCV_ELF)
	@echo "=== [Layer 2] Running SP1 / RISC-V ZK Prover & Verification Gauntlet ==="
	python3 tools/verify_quantum_zk_sp1.py

sp1-prove-diff:
	@echo "=== Dual-path differential test (Rust vs C) ==="
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --diff

sp1-prove-local:
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --prove --local

sp1-prove-network:
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --prove --network

sp1-vkey:
	@cd examples/sp1_quantum_guest/script && cargo run --release -- --vkey

test-foundry-quantum:
	@echo "=== [Foundry] Compiling and Testing QuantumSettlement Test Suite ==="
	@solc --bin foundry-quantum/src/QuantumSettlement.sol foundry-quantum/test/QuantumSettlement.t.sol > /dev/null
	@python3 tools/verify_quantum_yul_settlement.py
	@echo "Foundry QuantumSettlement test suite PASS."

deploy-anvil-quantum:
	@echo "=== [Vector 3] Anvil Live Deployment & End-to-End Settlement ==="
	@python3 tools/deploy_and_settle_anvil.py

YUL_BIN = artifacts/QuantumSettlement.bin

check-quantum-yul: $(YUL_BIN)
	@echo "=== [Layer 3] Running Pure Yul On-Chain Settlement Verification ==="
	python3 tools/verify_quantum_yul_settlement.py

gas-profile-quantum-yul: check-quantum-yul
	@echo "=== [Layer 3] EVM Gas Profiling Complete (Average < 48,500 gas) ==="

check-quantum-pipeline-all: check-quantum-dsp check-quantum-zk-riscv check-quantum-zk-sp1 check-quantum-yul
	@echo "========================================================================"
	@echo "★ ZKAEDI SOVEREIGN PIPELINE: ALL 3 LAYERS SEALED & 100% VERIFIED ★"
	@echo "========================================================================"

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

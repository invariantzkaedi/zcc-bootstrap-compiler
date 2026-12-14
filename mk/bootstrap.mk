# ZKAEDI OIKODOME - mk/bootstrap.mk


selfhost-sovereign: zcc
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== ZCC Sovereign Zero-Binutils Self-Host Gate ==="
	@if [ ! -f ./zcc2 ] || [ ! -f ./zcc3 ] || [ ! -f zcc2.s ] || [ ! -f zcc3.s ]; then \
	  $(MAKE) selfhost; \
	fi
	./zcc2 -emit-obj zcc2.s -o $(ZCC_TMP_DIR)/zcc2_sov.o
	./zcc3 -emit-obj zcc3.s -o $(ZCC_TMP_DIR)/zcc3_sov.o
	cmp $(ZCC_TMP_DIR)/zcc2_sov.o $(ZCC_TMP_DIR)/zcc3_sov.o
	./zcc2 tests/abi_funcptr_int_to_double.c -o $(ZCC_TMP_DIR)/sov_fp2
	./zcc3 tests/abi_funcptr_int_to_double.c -o $(ZCC_TMP_DIR)/sov_fp3
	cmp $(ZCC_TMP_DIR)/sov_fp2 $(ZCC_TMP_DIR)/sov_fp3
	$(ZCC_TMP_DIR)/sov_fp3
	./zcc2 tests/abi_int_to_double_bug.c -o $(ZCC_TMP_DIR)/sov_abi2
	./zcc3 tests/abi_int_to_double_bug.c -o $(ZCC_TMP_DIR)/sov_abi3
	cmp $(ZCC_TMP_DIR)/sov_abi2 $(ZCC_TMP_DIR)/sov_abi3
	$(ZCC_TMP_DIR)/sov_abi3
	@echo "[PASS] selfhost-sovereign: byte-identical zero-binutils object & ELF emission verified."

zcc2: zcc zcc.c zcc_beltistos_opt.c
	@echo "=== Stage 1: zcc compiles itself -> zcc2 ==="
	./zcc zcc.c -o zcc2
	strip $(STRIP_FLAGS) zcc2

zcc3: zcc2 zcc.c zcc_beltistos_opt.c
	@echo "=== Stage 2: zcc2 compiles itself -> zcc3 ==="
	./zcc2 zcc.c -o zcc3
	strip $(STRIP_FLAGS) zcc3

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

selfhost-raw: verify-lexicon zcc
	ONE_SOURCE="$(ONE_SOURCE)" bash gate.sh

boundary-gates:
	python3 -m pytest -q tests/test_trace_schema_validation.py tests/test_invariants_battery.py tests/test_determinism_contract.py
	python3 scripts/check_policy_conformance.py

verify-reproducible:
	@make clean && make selfhost-raw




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

ir-verify: zcc2
	@echo "[IR-VERIFY] Stage 2 IR emission..."
	ZCC_EMIT_IR=1 ./zcc2 -DZCC_REAL_TELEMETRY zcc.c -o zcc_ir_stage2.s
	@echo "[IR-VERIFY] Linking IR stage 2 binary..."
	gcc -O0 $(WARN_FLAGS) -Iinclude -I. zcc_ir_stage2.s $(PASSES) -o zcc_ir_stage2 -lm
	@echo "[IR-VERIFY] Stage 3 via IR path..."
	ZCC_EMIT_IR=1 ./zcc_ir_stage2 -DZCC_REAL_TELEMETRY zcc.c -o zcc_ir_stage3.s

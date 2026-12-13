# ZKAEDI OIKODOME OMEGA — mk/bootstrap.mk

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

zcc2: zcc zcc.c
	@echo "=== Stage 1: zcc compiles itself -> zcc2 ==="
	./zcc zcc.c -o zcc2
	strip $(STRIP_FLAGS) zcc2

zcc3: zcc2 zcc.c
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

selfhost-eco: verify-lexicon zcc
	python3 zcc_quest.py --cmd "bash gate.sh" --mode prime --low-power

selfhost-raw: verify-lexicon zcc
	ONE_SOURCE="$(ONE_SOURCE)" bash gate.sh

selfhost-fast: zcc_fast
	@echo "=== FAST Stage 1: zcc_fast compiles itself -> zcc2_fast ==="
	./zcc_fast zcc.c -o zcc2_fast
	strip $(STRIP_FLAGS) zcc2_fast
	@echo "=== FAST Stage 2: zcc2_fast compiles itself -> zcc3_fast ==="
	./zcc2_fast zcc.c -o zcc3_fast
	strip $(STRIP_FLAGS) zcc3_fast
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

selfhost-win64-sovereign: zcc
	python3 tools/win64_selfhost_sovereign.py

selfhost-wasm: zcc
	python3 tests/test_wasm_wasi_selfhost.py

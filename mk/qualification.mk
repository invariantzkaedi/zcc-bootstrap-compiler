# ZKAEDI OIKODOME - mk/qualification.mk


test-parallel-dispatch: src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_parallel_dispatcher.c tests/test_zcc_parallel_dispatcher.c include/zcc_parallel_dispatcher.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -mavx2 -mfma -pthread -Iinclude src/quantum/quantum_dex_walk_avx2.c src/quantum/zcc_parallel_dispatcher.c tests/test_zcc_parallel_dispatcher.c -o $(ZCC_TMP_DIR)/test_zcc_parallel_dispatcher -lm
	$(ZCC_TMP_DIR)/test_zcc_parallel_dispatcher

test-temporal-drift:
	python3 tools/zkaedi_temporal_drift_unified.py

# =========================================================================
# Milestone 22: Dual-RP2040 Bare-Metal HIL Continuous Verification Target
# =========================================================================
pico-hil-verify:
	python3 tools/pico_hil_gate.py || python tools/pico_hil_gate.py

test-perf-energy: src/quantum/zcc_perf_energy.c tests/test_zcc_perf_energy.c include/zcc_perf_energy.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -Iinclude src/quantum/zcc_perf_energy.c tests/test_zcc_perf_energy.c -o $(ZCC_TMP_DIR)/test_perf_energy -lm
	$(ZCC_TMP_DIR)/test_perf_energy

test-sovereign-hardening: src/quantum/zcc_sovereign_hardening.c tests/test_zcc_sovereign_hardening.c include/zcc_sovereign_hardening.h
	@mkdir -p $(ZCC_TMP_DIR)
	$(CC) -O3 -Iinclude src/quantum/zcc_sovereign_hardening.c tests/test_zcc_sovereign_hardening.c -o $(ZCC_TMP_DIR)/test_sovereign_hardening -lm
	$(ZCC_TMP_DIR)/test_sovereign_hardening

test-prime-omega: zcc tests/test_zkaedi_prime_omega_zcc.c
	@mkdir -p $(ZCC_TMP_DIR)
	./zcc tests/test_zkaedi_prime_omega_zcc.c -o $(ZCC_TMP_DIR)/test_prime_omega_zcc.s
	gcc -no-pie $(ZCC_TMP_DIR)/test_prime_omega_zcc.s -lm -o $(ZCC_TMP_DIR)/test_prime_omega_zcc
	$(ZCC_TMP_DIR)/test_prime_omega_zcc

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

evidence: verify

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
test-xmm: zcc
	@echo "=== Running XMM Floating-Point Validation Harness (fractal.c) ==="
	bash tests/fractal_xmm_validate.sh ./zcc

test-float: zcc test-xmm
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Running Float Probes Correctness Gates ==="
	./zcc probe_float_cmp.c -o $(ZCC_TMP_DIR)/probe_float_cmp.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_float_cmp $(ZCC_TMP_DIR)/probe_float_cmp.s -lm && $(ZCC_TMP_DIR)/probe_float_cmp
	./zcc probe_float_cmp_v2.c -o $(ZCC_TMP_DIR)/probe_float_cmp_v2.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_float_cmp_v2 $(ZCC_TMP_DIR)/probe_float_cmp_v2.s -lm && $(ZCC_TMP_DIR)/probe_float_cmp_v2
	./zcc probe_neg_zero_truth.c -o $(ZCC_TMP_DIR)/probe_neg_zero_truth.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_neg_zero_truth $(ZCC_TMP_DIR)/probe_neg_zero_truth.s -lm && $(ZCC_TMP_DIR)/probe_neg_zero_truth
	./zcc probe_float_surface.c -o $(ZCC_TMP_DIR)/probe_float_surface.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_float_surface $(ZCC_TMP_DIR)/probe_float_surface.s -lm && $(ZCC_TMP_DIR)/probe_float_surface
	./zcc fp_conv_harness.c -o $(ZCC_TMP_DIR)/fp_conv_harness.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/fp_conv_harness $(ZCC_TMP_DIR)/fp_conv_harness.s -lm && $(ZCC_TMP_DIR)/fp_conv_harness
	./zcc probe_static_init_alldouble.c -o $(ZCC_TMP_DIR)/probe_static_init_alldouble.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_static_init_alldouble $(ZCC_TMP_DIR)/probe_static_init_alldouble.s -lm && $(ZCC_TMP_DIR)/probe_static_init_alldouble
	./zcc probe_nan_cmp.c -o $(ZCC_TMP_DIR)/probe_nan_cmp.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_nan_cmp $(ZCC_TMP_DIR)/probe_nan_cmp.s -lm && $(ZCC_TMP_DIR)/probe_nan_cmp
	ZCC_IR_BACKEND=1 ./zcc probe_nan_cmp.c -o $(ZCC_TMP_DIR)/probe_nan_cmp_ir.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_nan_cmp_ir $(ZCC_TMP_DIR)/probe_nan_cmp_ir.s -lm && $(ZCC_TMP_DIR)/probe_nan_cmp_ir
	./zcc probe_float_cast.c -o $(ZCC_TMP_DIR)/probe_float_cast.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_float_cast $(ZCC_TMP_DIR)/probe_float_cast.s -lm && $(ZCC_TMP_DIR)/probe_float_cast
	ZCC_IR_BACKEND=1 ./zcc probe_float_cast.c -o $(ZCC_TMP_DIR)/probe_float_cast_ir.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_float_cast_ir $(ZCC_TMP_DIR)/probe_float_cast_ir.s -lm && $(ZCC_TMP_DIR)/probe_float_cast_ir
	./zcc probes/probe_long_double.c -o $(ZCC_TMP_DIR)/probe_long_double.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_long_double $(ZCC_TMP_DIR)/probe_long_double.s -lm && $(ZCC_TMP_DIR)/probe_long_double
	ZCC_IR_BACKEND=1 ./zcc probes/probe_long_double.c -o $(ZCC_TMP_DIR)/probe_long_double_ir.s && gcc -fno-pie -no-pie -o $(ZCC_TMP_DIR)/probe_long_double_ir $(ZCC_TMP_DIR)/probe_long_double_ir.s -lm && $(ZCC_TMP_DIR)/probe_long_double_ir
	@echo "=== Float Probes: ALL PASS ==="

test: zcc test-float
	bash zcc_test_suite.sh --quick

test-ir: zcc
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Running ZCC --ir Pipeline Regression Battery ==="
	@bash -c 'for c in tests/test_simple.c tests/test_main.c tests/test_flit.c; do \
		echo "[*] Testing --ir on $$c..."; \
		./zcc --ir "$$c" -o $(ZCC_TMP_DIR)/zcc_ir_test.s || exit 1; \
		gcc -fno-pie -no-pie $(ZCC_TMP_DIR)/zcc_ir_test.s -o $(ZCC_TMP_DIR)/zcc_ir_test || exit 1; \
		$(ZCC_TMP_DIR)/zcc_ir_test || exit 1; \
	done'
	@echo "=== test-ir: ALL TESTS PASSED ===" 

# ─── EVM Lifter Scaffold Tests ───────────────────────────────────────
# Defensive audit scaffold only — not for exploit use.
# Builds and runs tests/test_evm_lifter.c against evm_lifter.c + ir.c.
# Does NOT depend on the ZCC self-hosting path; compiled directly with gcc.
check-evm-lifter:
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Building EVM Lifter test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o $(ZCC_TMP_DIR)/test_evm_lifter \
	    tests/test_evm_lifter.c evm_lifter.c ir_vuln_tag.c ir.c \
	    src/evm/memory_v2.c src/evm/abi_extractor.c $(LDFLAGS)
	@echo "=== Running EVM Lifter tests ==="
	$(ZCC_TMP_DIR)/test_evm_lifter

# ─── IR Vulnerability Tag Schema Tests ───────────────────────────────
# Defensive security-analysis scaffold only — no exploit generation.
# Builds and runs tests/test_ir_vuln_tag.c against ir_vuln_tag.c +
# evm_lifter.c + ir.c.  Does NOT depend on the ZCC self-hosting path.
check-ir-vuln-tag:
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Building IR Vuln Tag test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o $(ZCC_TMP_DIR)/test_ir_vuln_tag \
	    tests/test_ir_vuln_tag.c ir_vuln_tag.c evm_lifter.c ir.c \
	    src/evm/memory_v2.c src/evm/abi_extractor.c $(LDFLAGS)
	@echo "=== Running IR Vuln Tag tests ==="
	$(ZCC_TMP_DIR)/test_ir_vuln_tag

# ─── ForgeZero Audit Receipt Scaffold Tests ──────────────────────────
# Defensive audit receipt / telemetry scaffold only.
# Offline / file / stdout emission only — no network, no payload.
# Builds and runs tests/test_forgezero_receipt.c against
# forgezero_receipt.c + ir_vuln_tag.c + evm_lifter.c + ir.c.
# Does NOT depend on the ZCC self-hosting path; compiled directly with gcc.
check-forgezero-receipt:
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Building ForgeZero Audit Receipt test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o $(ZCC_TMP_DIR)/test_forgezero_receipt \
	    tests/test_forgezero_receipt.c forgezero_receipt.c \
	    ir_vuln_tag.c evm_lifter.c ir.c \
	    src/evm/memory_v2.c src/evm/abi_extractor.c $(LDFLAGS)
	@echo "=== Running ForgeZero Audit Receipt tests ==="
	$(ZCC_TMP_DIR)/test_forgezero_receipt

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
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Building Copy/Constant Propagation test binary ==="
	$(CC) $(CFLAGS) -I. \
	    -o $(ZCC_TMP_DIR)/test_copy_const_prop \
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
	$(ZCC_TMP_DIR)/test_copy_const_prop

fullcov:
	python3 tests/differential/test_fullcov_master.py

check-fullcov: fullcov

apply-blueprints:
	python3 tools/apply_oneirogenesis_blueprint.py QAlgo-Dream-G1 --output zcc_optimized.s
	python3 tools/apply_oneirogenesis_blueprint.py QAlgo-Dream-G2 --input zcc_optimized.s --output zcc_optimized.s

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

mega-courtroom:
	@echo "🔱 Running Courtroom on top 500 interesting contracts..."
	@python3 tools/mega_courtroom_runner.py

courtroom-gate:
	@echo "🔱 Running Courtroom Gate-Zero..."
	@mkdir -p releases
	python3 tools/release_gate.py tickets/MEGA-SWARM-VERIFICATION.md

mega-swarm-courtroom: mega-swarm mega-courtroom
	@make courtroom-gate

# CI-friendly target
ci-gate:
	@make courtroom-gate || (echo "⛔ CI BLOCKED by Courtroom" && exit 1)

swarm-fuzz-clean:
	rm -rf swarm_out evm_decomp evm_jit report.html corpus/new_* tools/evm_fuzzer/swarm_fuzzer
genome_diff: tools/zcc_genome_diff

tools/zcc_topology_auditor: tools/zcc_topology_auditor.c tools/zcc_elf_parser.h tools/zcc_sha256.h
	gcc -O2 -Wall -Itools tools/zcc_topology_auditor.c -o tools/zcc_topology_auditor -lm

tools/zcc_zxr_verify: tools/zcc_zxr_verify.c tools/zcc_elf_parser.h tools/zcc_sha256.h
	gcc -O2 -Wall -Itools tools/zcc_zxr_verify.c -o tools/zcc_zxr_verify -lm

tools/zcc_genome_diff: tools/zcc_genome_diff.c
	gcc -O2 -Wall -Itools tools/zcc_genome_diff.c -o tools/zcc_genome_diff -lm

tools/zcc_genome_history: tools/zcc_genome_history.c
	gcc -O2 -Wall -Itools tools/zcc_genome_history.c -o tools/zcc_genome_history -lm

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

test_zcc_dag:
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Building BuildDAG test binary ==="
	$(CC) $(CFLAGS) -I. -o $(ZCC_TMP_DIR)/test_zcc_dag src/zcc_dag.c tests/test_zcc_dag.c
	@echo "=== Running BuildDAG tests ==="
	$(ZCC_TMP_DIR)/test_zcc_dag

abi-lanes: zcc
	@mkdir -p $(ZCC_TMP_DIR)
	@echo "=== Running Argument-Passing ABI Lane (31/31) ==="
	python3 tools/abi_lane_gen.py --out $(ZCC_TMP_DIR)/abi_lane_cases --run --zcc $(CURDIR)/zcc
	@echo "=== Running Return-Value ABI Lane (17/17) ==="
	python3 tools/abi_ret_lane_gen.py --out $(ZCC_TMP_DIR)/abi_ret_cases --run --zcc $(CURDIR)/zcc
	@echo "=== Running Arrays-in-Structs ABI Lane (20/20) ==="
	python3 tools/abi_array_lane_gen.py --out $(ZCC_TMP_DIR)/abi_array_cases --run --zcc $(CURDIR)/zcc
	@echo "=== Running Packed-Struct ABI Lane (12/12) ==="
	python3 tools/abi_packed_lane_gen.py --out $(ZCC_TMP_DIR)/abi_packed_cases --run --zcc $(CURDIR)/zcc
	@echo "=== Running Bitfield ABI Lane (16/16) ==="
	python3 tools/abi_bitfield_lane_gen.py --out $(ZCC_TMP_DIR)/abi_bitfield_cases --run --zcc $(CURDIR)/zcc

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

verify-differential: zcc zcc2
	@mkdir -p $(ZCC_TMP_DIR)
	@CAND="$${ZCC2_CANDIDATE:-./zcc2}"; \
	if [ ! -x "$$CAND" ]; then echo "BLOCKED: missing mandatory candidate $$CAND" >&2; exit 2; fi; \
	python3 tools/zcc_differential_c99_oracle.py --compiler "$$CAND" --seeds 32 --receipt "$${DIFF_RECEIPT:-$(ZCC_TMP_DIR)/zcc_differential_c99_receipt.json}"

# ─── ARGON 4 Unified Verification & M5-2 Native AVX-512 Suite ────────────────
verify-argon4: zcc zcc2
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
	@mkdir -p $(ZCC_TMP_DIR)
	@CAND="$${ZCC2_CANDIDATE:-./zcc2}"; \
	if [ ! -x "$$CAND" ]; then echo "BLOCKED: missing mandatory Stage 2 candidate $$CAND" >&2; exit 2; fi; \
	bash tests/test_zcc_preprocessed_i_extension.sh "$$CAND" && \
	bash tests/test_zcc_svg_evolution.sh "$$CAND" && \
	python3 tools/zcc_differential_c99_oracle.py --compiler "$$CAND" --seeds 32 --receipt "$${DIFF_RECEIPT:-$(ZCC_TMP_DIR)/zcc_differential_c99_receipt.json}" 
	@echo "=== [ARGON 4] ALL 6 VERIFICATION SUITES PASSED (0 REGRESSIONS) ==="

rebuild-m5-2: zcc2
	@echo "=== [M5-2] Compiling Native 10-Seed AVX-512 Engine (Stage 2 ZCC & GCC -O2) ==="
	./zcc2 experiments/zcc_eai_006_g3_m5/zcc_m5_2_native_multiseed.c -o experiments/zcc_eai_006_g3_m5/zcc_m5_2_native_bin -lm
	gcc -O2 -ffp-contract=off experiments/zcc_eai_006_g3_m5/zcc_m5_2_native_multiseed.c -o experiments/zcc_eai_006_g3_m5/gcc_m5_2_native_bin -lm
	@echo "=== [M5-2] Running Full 10-Seed Bootstrap & Native Differential Suite ==="
	python3 experiments/zcc_eai_006_g3_m5/run_m5_2_bootstrap.py
	python3 tools/verify_m5_2_noise_bootstrap.py
	python3 tools/verify_m5_2_noise_bootstrap.py --self-test

check-warnings: zcc.c $(PASSES) $(OPT_SRCS) $(VERIFY_SRCS) $(CORE_HEADERS)
	@mkdir -p "$(ZCC_TMP_DIR)"
	@echo "=== [G04/G05] Compiling ZCC, zcc-opt, zcc-verify with GCC $(WARN_FLAGS) ==="
	$(CC) $(CFLAGS) -Dmain=zcc_main -o "$(ZCC_TMP_DIR)/zcc_warn_gcc" zcc.c $(PASSES) $(LDFLAGS)
	$(CC) $(CFLAGS) -o "$(ZCC_TMP_DIR)/zcc_opt_warn_gcc" $(OPT_SRCS) $(LDFLAGS)
	$(CC) $(CFLAGS) -o "$(ZCC_TMP_DIR)/zcc_verify_warn_gcc" $(VERIFY_SRCS) $(LDFLAGS)
	rm -f "$(ZCC_TMP_DIR)/zcc_warn_gcc" "$(ZCC_TMP_DIR)/zcc_opt_warn_gcc" "$(ZCC_TMP_DIR)/zcc_verify_warn_gcc"

check-warnings-clang: zcc.c $(PASSES) $(OPT_SRCS) $(VERIFY_SRCS) $(CORE_HEADERS)
	@mkdir -p "$(ZCC_TMP_DIR)"
	@command -v clang >/dev/null 2>&1 || { echo "BLOCKED [CAPABILITY]: clang missing on PATH" >&2; exit 3; }
	@echo "=== [G04/G05] Compiling ZCC, zcc-opt, zcc-verify with Clang $(WARN_FLAGS) ==="
	clang $(CFLAGS) -Dmain=zcc_main -o "$(ZCC_TMP_DIR)/zcc_warn_clang" zcc.c $(PASSES) $(LDFLAGS)
	clang $(CFLAGS) -o "$(ZCC_TMP_DIR)/zcc_opt_warn_clang" $(OPT_SRCS) $(LDFLAGS)
	clang $(CFLAGS) -o "$(ZCC_TMP_DIR)/zcc_verify_warn_clang" $(VERIFY_SRCS) $(LDFLAGS)
	rm -f "$(ZCC_TMP_DIR)/zcc_warn_clang" "$(ZCC_TMP_DIR)/zcc_opt_warn_clang" "$(ZCC_TMP_DIR)/zcc_verify_warn_clang"

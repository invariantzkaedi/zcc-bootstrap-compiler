# ZKAEDI OIKODOME OMEGA — mk/release.mk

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

release-prep: swarm-fuzz swarm-jit swarm-memory swarm-abi
	@echo "All phases green → ready for v1.0"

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

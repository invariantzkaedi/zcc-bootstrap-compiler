# ZKAEDI OIKODOME - mk/release.mk


release-prep: swarm-fuzz swarm-jit swarm-memory swarm-abi
	@echo "All phases green → ready for v1.0"

release-v1.1: mega-swarm-courtroom jit-memory-opt proof-export courtroom-gate
	@echo "✅ All gates green → proceeding to v1.1 release"
	@make selfhost
	@git tag -f -a v1.1.0 -m "Courtroom Gate-Zero Release"
	@git push -f origin v1.1.0 || true
	@gh release create v1.1.0 --notes-file RELEASE_NOTES.md || echo "Release creation skipped or failed."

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

release-clean:
	rm -rf evm_jit/ evm_decomp/ report.html swarm_out/

release-prepare:
	@mkdir -p $(ZCC_TMP_DIR)
	@mkdir -p scratch evidence release_artifacts $(ZCC_TMP_DIR)

release-verify: verify-docs zcc zcc2 zcc-opt zcc-verify selfhost verify-argon4 test-float check-evm-lifter check-ir-vuln-tag check-copy-const-prop max-quality max-perf max-audit verify-ledger-production

release-clean-verify:
	$(MAKE) clean
	$(MAKE) release-verify

release-package: release-prepare zcc zcc-opt zcc-verify
	@rm -rf release_artifacts && mkdir -p release_artifacts
	@for bin in zcc zcc-opt zcc-verify; do \
	  if [ ! -x "$$bin" ]; then \
	    echo "ERROR: Mandatory release binary '$$bin' missing or not executable." >&2; \
	    exit 2; \
	  fi; \
	  cp -f "$$bin" release_artifacts/"$$bin"; \
	done
	python3 sign_release_artifacts.py --bundle-dir release_artifacts || python3 sign_release_artifacts.py
	python3 verify_release_artifacts.py

release-sign: release-package
	@if [ -z "$${ZCC_RELEASE_SIGN_KEY:-}" ] || [ ! -f "$${ZCC_RELEASE_SIGN_KEY}" ]; then \
	  echo "ERROR: ZCC_RELEASE_SIGN_KEY must point to an external Ed25519 PKCS#8 PEM file outside repo and bundle." >&2; \
	  exit 2; \
	fi
	@COMMIT="$$(git rev-parse HEAD 2>/dev/null || echo '0000000000000000000000000000000000000000')"; \
	GIT_REF="$$(git symbolic-ref -q HEAD || echo DETACHED_HEAD)"; \
	WPROFILE="$${ZCC_WORKLOAD_PROFILE:-teleiotes_omega}"; \
	WCONTRACT="$${ZCC_WORKLOAD_CONTRACT:-zcc-teleiotes-omega-qualification-v1}"; \
	ECLASS="$${ZCC_EVIDENCE_CLASSIFICATION:-teleiotes_omega_local_qualification}"; \
	ZCC_SHA="sha256:$$(sha256sum release_artifacts/zcc | cut -d' ' -f1)"; \
	POLICY_SHA="$${ZCC_POLICY_HASH:-sha256:$$(sha256sum Makefile | cut -d' ' -f1)}"; \
	SIGN_MODE="$${ZCC_SIGN_MODE_FLAG:---non-production}"; \
	python3 sign_release_artifacts.py \
	  --bundle-dir release_artifacts \
	  --sign-key "$$ZCC_RELEASE_SIGN_KEY" \
	  --commit "$$COMMIT" \
	  --git-ref "$$GIT_REF" \
	  --workload-profile "$$WPROFILE" \
	  --workload-contract "$$WCONTRACT" \
	  --evidence-classification "$$ECLASS" \
	  --policy-hash "$$POLICY_SHA" \
	  --zcc-sha256 "$$ZCC_SHA" \
	  $$SIGN_MODE && \
	python3 verify_release_artifacts.py

release-approve: release-sign
	@chmod +x scripts/ci/release_gate_validator.sh
	bash scripts/ci/release_gate_validator.sh

release-publish: release-approve
	@if [ ! -f evidence/release_decision.json ]; then \
	  echo "ERROR: Approval record missing. Cannot publish release." >&2; \
	  exit 2; \
	fi
	@python3 -c 'import json,sys; d=json.load(open("evidence/release_decision.json")); sys.exit(0 if d.get("release_status")=="APPROVED" else 2)' || { \
	  echo "HOLD: Release decision is not APPROVED. External publication blocked." >&2; \
	  exit 2; \
	}
	@echo "Publishing approved release artifacts."

release: release-verify release-publish
	@mkdir -p $(ZCC_TMP_DIR)

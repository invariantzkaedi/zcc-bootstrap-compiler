# ZKAEDI OIKODOME - Modular Sovereign Build & Qualification Orchestrator
.DEFAULT_GOAL := all

include mk/environment.mk
include mk/core.mk
include mk/bootstrap.mk
include mk/targets.mk
include mk/accelerators.mk
include mk/intelligence.mk
include mk/quantum.mk
include mk/workloads.mk
include mk/qualification.mk
include mk/release.mk

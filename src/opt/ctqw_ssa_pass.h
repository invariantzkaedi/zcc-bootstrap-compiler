#ifndef ZCC_CTQW_SSA_PASS_H
#define ZCC_CTQW_SSA_PASS_H

#include <stdbool.h>
#include "zcc_ir.h"
#include "zcc_opt_metrics.h"

bool opt_ctqw_ssa_pass(Function *fn, OptMetricsSink *metrics);
bool opt_list_sched_ssa_pass(Function *fn, OptMetricsSink *metrics);

#endif

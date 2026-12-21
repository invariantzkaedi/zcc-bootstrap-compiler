#ifndef ZCC_OPT_DCE_PASS_H
#define ZCC_OPT_DCE_PASS_H

#include <stdbool.h>
#include "zcc_ir.h"
#include "zcc_opt_metrics.h"

bool opt_dce_pass(Function *fn, OptMetricsSink *metrics);

#endif /* ZCC_OPT_DCE_PASS_H */

(set-logic QF_LIA)
(declare-const created_susp Bool) (declare-const job_created Bool)
(declare-const limits_set Bool) (declare-const assigned Bool)
(declare-const faulted Bool) (declare-const resumed Bool) (declare-const terminated Bool)
; METRON VII fail-closed transition invariant
(assert (=> resumed (and created_susp job_created limits_set assigned (not faulted))))
(assert (=> faulted (and terminated (not resumed))))
; Negated goal: child executes while faulted OR unassigned OR without limits
(assert (and resumed (or faulted (not assigned) (not limits_set) (not job_created) (not created_susp))))
(check-sat)

(set-logic QF_LIA)
(declare-const ekind Int)
(declare-const eidx Int)
(declare-const nf Int) (declare-const nt Int) (declare-const nm Int) (declare-const ng Int)
(assert (and (>= nf 0) (>= nt 0) (>= nm 0) (>= ng 0) (>= eidx 0)))
; Guard enforced by ISOMORPHIA II & ANEXELEGKTOS
(assert (and (>= ekind 0) (<= ekind 3)))
(assert (=> (= ekind 0) (< eidx nf)))
(assert (=> (= ekind 1) (< eidx nt)))
(assert (=> (= ekind 2) (< eidx nm)))
(assert (=> (= ekind 3) (< eidx ng)))
; Negated goal: out-of-bounds index or unknown export kind passes guard
(assert (or
  (not (and (>= ekind 0) (<= ekind 3)))
  (and (= ekind 0) (>= eidx nf))
  (and (= ekind 1) (>= eidx nt))
  (and (= ekind 2) (>= eidx nm))
  (and (= ekind 3) (>= eidx ng))))
(check-sat)

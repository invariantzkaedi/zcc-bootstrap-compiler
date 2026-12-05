(set-logic QF_LIA)
(declare-const pad1 Int) (declare-const pad2 Int)
(assert (and (= pad1 0) (>= pad2 1) (<= pad2 15) (not (= pad1 pad2))))
(check-sat)

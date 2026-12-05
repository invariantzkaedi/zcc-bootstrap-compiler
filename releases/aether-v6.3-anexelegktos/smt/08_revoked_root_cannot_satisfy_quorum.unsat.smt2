(set-logic QF_LIA)
(declare-const s1 Int) (declare-const s2 Int) (declare-const s3 Int)
(declare-const act1 Bool) (declare-const act2 Bool) (declare-const act3 Bool)
(assert (and (or (= s1 0) (= s1 1)) (or (= s2 0) (= s2 1)) (or (= s3 0) (= s3 1))))
; Active status enforcement
(assert (=> (= s1 1) act1))
(assert (=> (= s2 1) act2))
(assert (=> (= s3 1) act3))
; Suppose root 3 is revoked/expired AND root 2 did not sign
(assert (not act3))
(assert (= s2 0))
; Negated safety goal: quorum >= 2 achieved using revoked root 3 or without 2 active roots
(assert (>= (+ s1 s2 s3) 2))
(check-sat)

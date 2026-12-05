(set-logic QF_LIA)
(declare-const s1 Int) (declare-const s2 Int) (declare-const s3 Int)
(declare-const es1 Int) (declare-const es2 Int) (declare-const es3 Int)
(declare-const ml1 Int) (declare-const ml2 Int) (declare-const ml3 Int)
(assert (and (or (= s1 0) (= s1 1)) (or (= s2 0) (= s2 1)) (or (= s3 0) (= s3 1))))
(assert (>= (+ s1 s2 s3) 2))
; SPHRAGIS VI distinct decoded key enforcement among signers
(assert (=> (and (= s1 1) (= s2 1)) (and (distinct es1 es2) (distinct ml1 ml2))))
(assert (=> (and (= s1 1) (= s3 1)) (and (distinct es1 es3) (distinct ml1 ml3))))
(assert (=> (and (= s2 1) (= s3 1)) (and (distinct es2 es3) (distinct ml2 ml3))))
; Negated safety goal: two active signers collide on decoded ES256 or ML-DSA-65 identity
(assert (or
  (and (= s1 1) (= s2 1) (or (= es1 es2) (= ml1 ml2)))
  (and (= s1 1) (= s3 1) (or (= es1 es3) (= ml1 ml3)))
  (and (= s2 1) (= s3 1) (or (= es2 es3) (= ml2 ml3)))))
(check-sat)

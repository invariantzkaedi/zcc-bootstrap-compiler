(set-logic QF_LIA)
(declare-const mod3 Int) (declare-const raw1 Int) (declare-const raw2 Int)
(declare-const pad1 Int) (declare-const pad2 Int)
(assert (or (= mod3 0) (= mod3 1) (= mod3 2)))
(assert (= raw1 raw2))
; Canonical Base64URL round-trip forces unused padding bits to zero
(assert (=> (= mod3 0) (and (= pad1 0) (= pad2 0))))
(assert (=> (= mod3 1) (and (= pad1 0) (= pad2 0))))
(assert (=> (= mod3 2) (and (= pad1 0) (= pad2 0))))
; Negated goal: malleable encodings with distinct trailing bits both accepted
(assert (not (= pad1 pad2)))
(check-sat)

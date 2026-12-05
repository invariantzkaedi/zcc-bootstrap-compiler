(set-logic QF_LIA)
(declare-const sec_start Int) (declare-const sec_pos Int) (declare-const sec_end Int) (declare-const trailing Int)
(assert (and (>= sec_start 0) (<= sec_start sec_pos) (<= sec_pos sec_end)))
(assert (= trailing (- sec_end sec_pos)))
; Guard invariant
(assert (= sec_pos sec_end))
; Negated safety goal: trailing unparsed bytes remain inside section
(assert (not (= trailing 0)))
(check-sat)

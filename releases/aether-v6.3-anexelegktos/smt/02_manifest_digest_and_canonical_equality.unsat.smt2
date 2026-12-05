(set-logic QF_UF)
(declare-sort Payload 0)
(declare-sort Digest 0)
(declare-fun H (Payload) Digest)
(declare-const z_man Payload)
(declare-const env_p Payload)
(declare-const sig_d Digest)
(assert (= (H env_p) (H z_man)))
; Finite collision-resistance assumption on modeled instance
(assert (=> (= (H env_p) (H z_man)) (= env_p z_man)))
(assert (= sig_d (H z_man)))
; Negated safety goal: manifest accepted while payload bytes differ from signed manifest
(assert (not (= env_p z_man)))
(check-sat)

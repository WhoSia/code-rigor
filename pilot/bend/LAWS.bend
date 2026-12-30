# The gate contract as laws. A human states these; PROOF.bend must prove them.
import Base
import ./gate.bend as Gate

# LAW: any error fails the gate, whatever the warnings and the strict flag.
law errors_fail:
  for e: Nat
  for w: Nat
  for s: Bool
  {Gate.gate_verdict(1n+e, w, s) == Gate.GateFail{} : Gate.GateVerdict}

# LAW: no errors and no warnings passes, strict or not.
law clean_pass:
  for s: Bool
  {Gate.gate_verdict(0n, 0n, s) == Gate.GatePass{} : Gate.GateVerdict}

# LAW: warnings alone do not fail the gate unless --strict is set.
law warnings_pass_unless_strict:
  for w: Nat
  {Gate.gate_verdict(0n, 1n+w, False{}) == Gate.GatePass{} : Gate.GateVerdict}

# LAW: with --strict, any warning fails the gate.
law strict_warning_fails:
  for w: Nat
  {Gate.gate_verdict(0n, 1n+w, True{}) == Gate.GateFail{} : Gate.GateVerdict}

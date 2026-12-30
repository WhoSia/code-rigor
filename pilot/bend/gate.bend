# code-rigor gate verdict kernel, written in Bend 2.
#
# The CLI contract of gates/code_rigor.py: any error fails the gate (exit 1),
# warnings fail only under --strict, a clean file passes (exit 0).
# LAWS.bend states that contract as laws; PROOF.bend proves them.

import Base

type GateVerdict is Data:
  GatePass{}
  GateFail{}

# errors > 0          -> GateFail
# errors = 0, warnings = 0 -> GatePass
# errors = 0, warnings > 0 -> GateFail under strict, GatePass otherwise
def gate_verdict(errors: Nat, warnings: Nat, strict: Bool) -> GateVerdict:
  match errors:
    case 0n:
      match warnings:
        case 0n:
          GatePass{}
        case 1n+p:
          match strict:
            case True{}:
              GateFail{}
            case False{}:
              GatePass{}
    case 1n+p:
      GateFail{}

# Runnable example: one warning, non-strict -> GatePass.
def main() -> GateVerdict:
  gate_verdict(0n, 1n, False{})

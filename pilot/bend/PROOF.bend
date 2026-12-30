# Proofs of LAWS.bend. Each def has the law's name and type.
# Every goal here is closed by computation: {==} proves both sides reduce to
# the same term once gate_verdict matches on its (successor) arguments.
import Base
import ./gate.bend as Gate
import ./LAWS.bend as Laws

def Laws.errors_fail(e, w, s):
  {==}

def Laws.clean_pass(s):
  {==}

def Laws.warnings_pass_unless_strict(w):
  {==}

def Laws.strict_warning_fails(w):
  {==}

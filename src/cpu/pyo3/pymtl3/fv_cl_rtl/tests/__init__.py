"""Test suite for the fv_cl_rtl formal verification tooling.

Covers (per §4.2 of the FV review):
  - Smoke: FVConfig loading, basic prover API surface
  - Schema: StateSchema matching, extra-RTL-state detection
  - Translator: CL→Z3 and RTL→Z3 translation on real models
  - Counterexample: counterexample test generation on a known mismatch

Run with:
    pytest fv_cl_rtl/tests/ -v
"""

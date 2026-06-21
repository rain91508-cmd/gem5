"""FV CL↔RTL automated formal equivalence verification package.

This package provides automated Z3-based formal equivalence checking between
PyMTL3 CL and RTL models.

Modules:
  rtl_to_z3   — Translate PyMTL3 RTL model to Z3 transition function
  cl_to_z3    — Translate fv-strict-compliant CL model to Z3 transition function
  prover      — Automated equivalence proof driver
  schema      — Shared type definitions (state schema, input schema)
"""

# Plan-Set — rv64uc-p-rvc Regression Fix (2026-08-08)

## Status
- **Phase 1 (Analyze): COMPLETE.** Analyzer dispatched per pyo3-debug workflow.
- **Grill gate: PASSED.** Consensus reached; fix mechanism approved (see below).
- **Phase 2 (Implement): COMPLETE.** Applied to canonical `dispatch_cl.py`.
  Verified: `rv64uc-p-rvc` PASS@1605 cyc (det=0) / PASS@1617 cyc (det=1) —
  matches the pre-regression baseline. Regression guard: rv64ua-p-* 18/19
  (lrsc known-slow TIMEOUT, unchanged), rv64um-p-* 13/13, rv64ui-p-* 50/50,
  block tests green (Dispatch 47/47, IEW 112/112, LQCore 116/116, LSQParent
  265/265, SQStore 117/117, FUPool 51/51, IQ 132/132).

## Problem
`rv64uc-p-rvc` passes at HEAD (commit `a476ba5675`, 1617 cyc) but TIMEOUTs
(20000 cyc, `exit=None`) at det=0 AND det=1 on the working tree, which
carries the uncommitted A-extension (Problem 10, rv64ua) changes. All other
suites are clean: rv64ui-p-* 50/50, rv64um-p-* 13/13, rv64ua-p-* 18/19
`lrsc` known-slow TIMEOUT), block unit tests 2214/2216
(2 pre-existing).

## Attribution (verified)
- HEAD worktree (`/tmp/rvc-head-check`): rvc **PASS** @1617 cyc.
- Working tree: rvc **TIMEOUT** @20000 cyc (exit=None), stall at PC
  `0x80002e00` in the C-store loop, `IEW:[D]` frozen, dispatch FSM_BLOCKED.
- A/B revert in isolated copy (`sa-rvc-bisect-pymtl3`): reverting
  `dispatch_cl.py` (+`decode_cl.py`) to HEAD → PASS @1605 cyc; reverting
  testbench only or decode only → still TIMEOUT. **`dispatch_cl.py` is the
  culprit file.**

## Root cause (mechanism)
The A-extension rewrite of `dispatch_cl.py` derives the per-instruction
memory classification by OR-ing the rename-carried flags with the pyisa
re-decoded object's class attributes:

    _is_load  = is_load  or bool(getattr(_inst, "IsLoad",  False))
    _is_store = is_store or bool(getattr(_inst, "IsStore", False))

and changed allocation from mutually-exclusive `if is_load / elif
is_store` to **independent** `if _is_store: …` / `if _is_load: …` blocks
(so an AMO can allocate paired LQ+SQ). The generated pyisa metadata
(`pyisa/out/riscv/isa_header.py`) marks **all compressed-store classes**
(`C_sw`, `C_sd`, `C_swsp`, `C_sdsp`) with `IsLoad=True AND IsStore=True`
(a latent metadata quirk). The OR therefore makes every C-store report
`_is_load=True`, allocating a **bogus paired LQ entry per C-store**. These
phantom LQ entries are never issued/completed; the 32-entry LQ drains in
the test's store loop, `lsq_insert_load.rdy()` goes false, dispatch blocks,
FTQ/ROB fill → deadlock.

## Fix mechanism (functional spec — validated in analyzer copy)
1. **Dispatch must select LQ/SQ allocation + IQ entry type strictly from the
   rename-carried memory classification**
   (`ri_inst_is_load` / `ri_inst_is_store` / `ri_inst_is_atomic`), which
   Decode populates correctly for AMO/LR/SC (opcode `0x2F`) and which is
   already correct (opclass-derived) for all normal and compressed
   loads/stores. Drop the `getattr(_inst, "IsLoad"/"IsStore")` OR.
2. **If the pyisa object must still be consulted for AMO/SC detection**
   (e.g. to choose AMO vs SC primary uop or the `sq_idx` pairing), gate that
   consultation to **AMO/LR/SC instructions only** (only when the carried
   `is_atomic` flag — opcode `0x2F` — is set), never for ordinary or
   compressed loads/stores.
3. Optional robustness (NOT required for correctness): fix the pyisa
   generator so compressed-store classes do not carry `IsLoad=True`.

Validation in analyzer copy: applying (1)+(2) to the full A-extension
working tree makes rvc **PASS @1617 cyc**, identical to HEAD, with all AMO
changes intact. Canonical source was not modified.

## Phase 2 (Implement, pending grill approval)
Translate the mechanism into `dispatch_cl.py` in the canonical tree,
then re-run: rv64uc-p-rvc (det 0/1), rv64ui 50, rv64um 13, rv64ua 19,
rv64uc 1, plus dispatch/block tests for touched files.

## Conflicts flagged
- None with other in-flight work (Problem 10 changes stay intact; this only
  corrects the dispatch branch-selection inputs).
- The latent `IsLoad=True` on compressed stores is intentional to check in
  Option B below — fixing it would require pyisa regen (Trap #1: set
  `PYMTL3_SCHED_SEED`? no — follow the repo regen pipeline used in Problem 8).
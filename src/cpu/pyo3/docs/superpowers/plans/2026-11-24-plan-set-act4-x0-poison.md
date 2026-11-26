# Plan-set: ACT4 cosim commit-178 divergence — dest-less load poisons phys reg 0

Date: 2026-11-24. Source: Phase 1 analyzer report (copy
`sa-act4-stale-src-pymtl3`, env-gated `ACT4DBG` diagnostics, diagnostic-only).
Status: AT GRILL GATE — no implementation until the user rules the decisions
below.

## Problem 1 — `ld x0` completion writes its data into phys reg 0 (x0)

### Root cause (proven, arithmetic + traced chain)

The ACT4 harness prologue for each test case loads the rs1 test value with
`ld zero, 0(gp)` at 0x80001000 — a load whose destination Decode discarded
(§3.7.3: x0 writes are discarded, x0 is never renamed). Rename correctly
allocates no dest for it. But:

- **Dispatch** (`dispatch_cl.py`, load-insert path) computes the LQ entry's
  `dest_phys_reg` as `phys_dest_reg[0] if list else 0`, under a recorded
  "Bug 5" comment asserting loads always have exactly 1 dest — false after
  the Decode x0-discard. The empty-list fallback `0` is x0's fixed phys reg.
- **LSQ / LQCore** completion sites fire `lsq_execute_resp(create_load(...))`
  and `sb_setReg(dest)` unconditionally; the LQ entry carries a bare scalar
  `dest_phys_reg` (default 0) with no valid/count.
- **WriteBack** converts the load resp with `dest_count=1` hard-coded
  ("1 for load/AMO/SC, 0 for store" per `LSQExecuteRespBundle`'s docstring)
  and writes `result_data[0]` to phys 0.

The discarded load's data (`0x7fe73e6fe8e9561d`, the mul's rs1 test value at
0x8000c140) lands in P0. The next case instruction, `mul t1, zero, t6` at
0x80001010, correctly reads x0 as phys 0 and multiplies the poison:
`0x7fe73e6fe8e9561d × 0x05558031f14a7e90 mod 2^64 = 0x91c42ca70d04b650` —
exactly the CL's wrong x6 in the cosim report (Spike: 0).

This refutes the landing note's "stale-source load-to-use" frame: the feeding
`ld t6` is innocent, there is no stale PRF read or bypass error. Every ACT4
case block shares the `ld zero` / `ld rs2` prologue, which is why I-add-00
and M-mul-00 diverge at the identical commit index 178.

Verified innocent: Decode (discard), Rename/RenameMap (x0 → flat 0, no
allocation), ReadOperand/FUPool (correct on the operands given), PRF.

### Proposed mechanism (functional spec)

Restore the invariant **"an instruction whose destination was discarded at
Decode has no register writeback anywhere in the machine; the fixed x0 phys
reg is never a write target"** by plumbing dest existence alongside dest
identity on the memory-completion path, mirroring the FUPool path's existing
counted-dest discipline:

1. Dispatch stamps each LQ/SQ entry with a dest-valid indication derived from
   the renamed dest list (non-empty ⇒ valid), next to `dest_phys_reg`; with
   no valid dest the phys field is don't-care, never a defaulted 0-as-target.
2. At every LSQ completion site (D-cache resp incl. split-merge sites,
   forwarding hits, AMO LQ completion, SC-result writeback in the parent),
   register side effects are conditional on dest-valid: suppress the
   `rf_write`-bearing execute_resp register payload (the resp still fires —
   ROB completion/fault/fu_real_complete unchanged; the load retires, can
   fault, wakes nothing) and suppress `sb_setReg` for the invalid dest.
3. WriteBack's load-resp conversion derives `dest_count` from that indication
   instead of the hard-coded 1-for-loads.

The load still executes fully (address, memory access, faults unchanged);
only its architectural writeback is discarded, as Decode §3.7.3 prescribes.

### Spec/ADR refs

Restores Decode_Block_Spec §3.7.3; FreeList_Block_Spec G1 note (x0 mapped to
a fixed phys reg at init, never a write target); RenameMap_Block_Spec reset
initial-mapping. Precedent: WriteBack_Block_Spec Phase C `dest_count`
discipline on the FUPool path. `LSQ_Block_Spec` §1 documents the bare scalar
`dest_phys_reg` with no dest-valid concept — the fix extends that interface
text with the mechanism (spec text updated with the fix, not a behavior gap).

### Validation set

Cosim M-mul-00 (primary) and I-add-00 (same prologue); functional ACT4
M-mul-00 + I-add-00 via run_all_arch_tests.sh; cosim D22 seed set
(rv64ui-p-add/-and, rv64uc-p-rvc, rv64uf-p-fmadd, rv64ua-p-lrsc — lrsc also
covers the SC sibling path); rv64ui-p ld-family + rv64um-p-mul neighbors;
LSQ/LQ, Dispatch, WriteBack block-test suites.

## Cross-fix conflicts

Single problem — no cross-fix file conflicts. Internal scope note: Dispatch,
LSQ (lq_core_cl / lsq_parent_cl) and WriteBack all change under ONE mechanism
and one implementer; no merge-order issue.

## Decisions for the grill

1. **Representation of dest existence** on the LSQ path: **RULED (a)
   2026-11-25 (user)** — a dest-valid bit per LQ/SQ entry, with WriteBack
   deriving `dest_count` from it. [(a) was the recommendation — mirrors the
   FUPool counted discipline; phys 0 stays a legitimate source value.
   Rejected: (b) a `dest_count` (0/1) field instead of a valid bit;
   (c) an invalid-phys sentinel value in `dest_phys_reg` — sentinel values
   in an index field invite exactly the class of collision that caused
   this bug. A `phys == 0` test at WriteBack is also explicitly NOT
   recommended (class-conflating; phys 0 is a legitimate source).]
2. **Sibling-site scope:** **RULED 2026-11-25 (user) — cover all three:**
   loads, SC-result writeback, and AMO. [The same `else 0` fallback +
   unconditional writeback shape exists for (i) SC-result writeback (SQ
   entry, Dispatch store-insert) — `sc` with rd=x0 would poison P0 with the
   0/1 result — and (ii) AMO (rides the LQ path) — `amo*` with rd=x0
   likewise. One invariant, one mechanism, as recommended.]
3. **Vector loads (MergeBuffer completion path):** **RULED 2026-11-25
   (user) — out of scope, no fix and no follow-up audit:** LSQ v1 does not
   fully support vector, so the vector completion path is not a supported
   surface for this invariant. [The path was NOT audited by the analyzer;
   this ruling closes the question on support grounds, not on an audit
   verdict.]

## Grill outcome

CONSENSUS 2026-11-25: mechanism as proposed, with (1) dest-valid bit
representation, (2) scope = loads + SC-result writeback + AMO, (3) vector
path out of scope. This doc is the Phase 2 implementer's authoritative
input.

## Repro

```
cd ~/workspace/gem5/src/cpu/pyo3
PYO3_PYMTL3_COPY=$PWD/sa-act4-stale-src-pymtl3 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=424242 \
python3 tools/cosim/run_cosim.py \
  --elf riscv-arch-test/work/pyo3-o3cl-rv64/elfs/rv64i/M/M-mul-00.elf \
  --test M-mul-00 --max-cycles 300000 --enable
# → RESULT M-mul-00: MISMATCH at commit 178 pc=0x80001010 field=x6
```
Mismatch report: ~/workspace/cosim_m_mul_00_mismatch.log

# Plan-Set — dhry2 dhrystone bare-metal cosim debug run (2026-11-17)

Session: pyo3-debug two-phase flow, main-agent orchestration. Phase 1 COMPLETE (2 analyzer
reports). This doc is the grill gate's authoritative input; Phase 2 implementers work ONLY
from the sections below after user consensus.

## Context

User task: debug-run Dhrystone on the O3CoreBareMetalTbCL bare-metal testbench, main loop
limited to 2 runs, Spike cosim enabled to discover mismatches. Build: `src/cpu/pyo3/dhry-dbg/`
dhry2.riscv (minimal crt.S + util_min.c + patched dhrystone_main.c: N=2, printf->debug_printf
stub, constant timers). riscv-tests submodule pristine. Cosim run
(`/tmp/cosim_dhry2_run1.log`): CL commits 0..33 match Spike exactly, then TWO mismatches.
Baseline facts: D22 seed-set bar is PRE-EXISTING RED on this tree (all five -p- tests mismatch
at commit 38, pc=0x800000e0 `csrwi mnstatus,8` — session_log.md already records F1 mtval /
F2 mnstatus-writeback-survives as spec-gap candidates; out of scope here). Smoke add passes.

## Cross-fix conflicts

- **P1** touches `pymtl3/o3/csr_file_cl.py` (+ FUPool 0x300 application path if the grill
  directs it) — model-side CSR semantics.
- **P2** touches `tools/cosim/cosim.py` + `pymtl3/o3_testbench/cosim_cl_readout.py` —
  observer/test-infra only (D13/D14 no-perturbation discipline preserved).
- File sets are DISJOINT: no merge-order constraint; parallel implementers allowed.
- The P1 harness doc-line ("read_committed_csrs compares raw storage => WARL must be
  storage-resident") is assigned to P2 (owner of cosim_cl_readout.py) as a comment-only line,
  so P1 never touches the observer file.

---

## P1 — mstatus (csr300) committed value diverges on `csrs mstatus, t0` (commit 34)

Analyzer: sa-mstatus-csrs-pymtl3 (report 2026-11-17, corrected hand-over decode).

- **Root cause** (model bug — partial WARL legalization at storage level — + harness
  raw-storage contract + one hard-decision reset value): the CL CSR file legalizes mstatus
  only partially in raw `_state_csr[0x300]`: write mask clears SD+XS, preserves UXL/SXL,
  never razes VS; SD is not derived into storage on write; reset seed hard-codes MPP=M.
  Spike (fork csrs.cc) stores a fully-legalized value: VS absent from write mask (no V ext),
  `adjust_sd` derives SD=1 into storage when FS==Dirty, reset MPP=PRV_U(0). Cosim M11
  compares RAW storage (`read_committed_csrs` → `_state_csr[tid]`), so the read-side
  `_derive_status_view` derivation is invisible to the compare.
- **Evidence** — real deltas at commit 34 (pc=0x80000068 `csrs mstatus,t0`, t0=0x1e600):
  `CL c300=0x0000000a00007e00 | SPK c300=0x8000000a00006000`.
  Deltas: SD(63) CL=0 vs 1; VS(10:9) CL=3 vs 0; MPP(12:11) CL=3 vs 0. XS matches (already
  razed). mstatus has NO MXL field (bit63 is SD; MXL lives in misa 0x301 — MISA_DEFAULT
  already correct).
- **Affected blocks/functions**: CSRFileCL `o3/csr_file_cl.py` — construct-local
  `_write_method` (0x300 + 0x100-fold branches), `_trap_write_method` (0x300 branch), reset
  seed dict (`0x300: 0xA00001800`, alias idx 2), plus the FUPool CSR-SFU return-from-trap
  `trap_updates {PRV, 0x300}` application path for consistency.
- **Proposed mechanism** (functional spec): invariant = raw stored `_state_csr[0x300]`
  equals Spike's stored `mstatus_csr_t::val` for this config (rv64gc, no V/custom ext):
  all WARL legalization is STORAGE-RESIDENT.
  1. 0x300 write legalization applied identically in `_write_method`, the 0x100 sstatus
     fold, `_trap_write_method`, and FUPool trap/return `trap_updates`: keep UXL/SXL
     preservation + SD/XS clear; RAZE VS (bits 10:9) when MISA lacks V (config-derived mask,
     Spike sstatus_write_mask analog); DERIVE SD into storage after masking (FS==3 → |=1<<63;
     VS/XS hard-0 makes the FS term sufficient); legalize written MPP through privilege
     support (Spike `legalize_privilege` analog). Read-side `_derive_status_view` stays
     (idempotent).
  2. Reset seed: mstatus = SXL=2 | UXL=2 | MPP=PRV_U(0); SD/FS/VS/XS=0; alias idx 2 updated.
     **HARD DECISION G1 (grill)**: MPP reset M→U changes architecture of an early `mret`
     before any trap.
     **HARD DECISION G2 (grill)**: SD stored-at-write (recommended; Spike parity, harness
     compares raw) vs read-side-only derivation.
  3. MXL: no change to mstatus (misa already carries MXL=2). Never derive "MXL" bits into
     mstatus — that corrupts the SD bit position.
- **Repro + validation**: repro = dhry2 cosim command (above); commit 34 must match
  (expected ≈ 0x8000000a00006000-shaped). Must stay green: rv64si-p-csr (sstatus UXL
  read-back), full rv64mi-*/rv64si-* sets (MPP-reset change could alter early-mret
  behavior), D22 seed set (only prior mstatus compare was the 0x74445073 trap-write with
  FS=0 on both sides ⇒ SD still 0 ⇒ still matches; fmadd FS writes don't touch 0x300).
- **Spec/ADR refs + flags**: SPEC GAP — FUPool_Block_Spec CSR section has no storage-level
  mstatus WARL row (VS/XS RAZ, SD derive-at-write, MPP legalize); add one mirroring Spike
  semantics (RISC-V priv §3.1.6.1/§4.1.1). Also: **ADR 0011** (Status: Implemented; its
  2026-08-12 grill amendment introduced the UXL/SXL write-side masking AND the reset seed
  `0xA00001800` now shown MPP-divergent — P1 amends ADR 0011's seed decision, needs the
  grill ruling); **MMU_Block_Spec §3.13** documents XS hard-0 + SD derived AT READ with the
  v-env boot (`MSTATUS_FS|XS|VS`) as rationale — read-side half matches the model; spec
  never mandates VS raze or storage-resident SD. **COVERAGE FLAG**: the D22 bar has never
  exercised a VS/XS-setting `csrs mstatus` (RVTEST_FP_ENABLE writes only FS; no -v- test in
  v1 cosim scope) — dhry2 is the FIRST cosim verification of this path. Value arithmetic
  reproduces the logged CL word bit-for-bit through the `_write_method` 0x300 path (reset
  0xA00001800 | 0x1e600 = 0xA0001FE00 → &~0x8000000000018000 → 0xa00007e00 ✓). Flags:
  spec-gap → grill; hard decisions G1/G2; HW-unfriendly: no.

---

## P2 — lost commit record: sn=189 (pc=0x80000080 `auipc tp,0x3`) missing from cosim stream (commit 39)

Analyzer: sa-lost-commit-pymtl3 (report 2026-11-17).

- **Root cause** (OBSERVER bug, core exonerated): commit is N-wide (commitWidth=8, plan-set
  2026-09-26 Rev 3): the failing tick retired TWO instructions (sn=188+189) as one batch and
  advanced `_last_committed_seqnum` to the batch tail (187→189). The cosim driver captures
  only the single pre-tick ROB HEAD per tick, so sn=189 was retired but never captured;
  Spike's sn=189 record then failed the D11 non-NOP absorb check. Core model conforms to
  Commit_Block_Spec §2.4/§3.2/§3.4 (batch retire; tail broadcasts `bc_done_seqnum`).
  Standalone commit_log.py on the copy shows seq=189 pc=0x80000080 exactly once, in order.
- **Evidence** — env-gated probe (`PYO3_DBG_LOSTCMT=1`, left default-off in the copy):
  `[LOSTCMT-CMT] count=2 tail_seq=189 tail_pc=0x80000080 prev_last_cmt=187` on the failing
  tick; batch members `sq=False can=True` (no squashed drain involved). Non-monotonic
  seqnums (34→119→…→187) are correct squash-refill behavior; the squashed-only drain does
  not advance `_last_committed_seqnum` (by design), so those entries correctly produce no
  commit records.
- **Affected blocks/functions**: `tools/cosim/cosim.py` `CosimDriver.run()/on_commit()`
  (one record per tick, head-only) + `pymtl3/o3_testbench/cosim_cl_readout.py`
  `capture_head()/read_committed_write_set()/last_committed_seqnum()` (single-head capture
  contract). Reference correct discipline already in-tree: `tools/diag/commit_log.py`
  (pre-tick snapshot of EVERY live ROB entry; its comment documents the identical
  historical head-only bug, task #53, mirrored at tools/run_o3_trace.py:306).
- **Proposed mechanism** (functional spec): invariant (ADR 0013 D1) = exactly one Spike
  retired step per CL commit record; every retired instruction appears exactly once, in
  program order.
  1. Readout: replace single-head capture with a pre-tick RETIRE-WINDOW SNAPSHOT — all live
     ROB entries keyed by seqnum (walk `(head_ptr+i) % max_entries, i < count`,
     commit_log.py pattern) carrying the same per-entry fields capture_head already copies
     (pc, inst_word/size, dests, PRE-TICK PRF values, priv, fflags, fault/trap_updates).
     Pre-tick mandatory for EVERY batch member (retire frees all batch dests same tick).
  2. Driver loop: after `sim_tick()`, with `cmt = last_committed_seqnum()`, emit records for
     EVERY snapshot with `prev_cmt < sn <= cmt` in increasing seqnum order, each built by
     `read_committed_write_set(entry_snapshot)` and fed individually through the existing
     `on_commit` pipeline (Spike steps once per record; D11/D12 absorb unchanged). count=1
     ticks degenerate to today's behavior.
  3. CSR attribution on multi-record ticks: entry-derived writes (entry_fflags, trap_updates)
     come from each entry's own snapshot (already per-entry). A non-spec CSR instruction is
     always a single-member batch; its `wb_write` spy fires before its own retire tick, so
     per-record windows stay well-defined. Add a diagnostic counter (not a failure) for
     multi-record ticks whose window holds spy events.
  4. `_last_committed_seqnum` semantics untouched (advance = batch tail, spec §3.4 step 5).
- **Repro + validation**: repro command as P1 (same ELF); mismatch #2 must vanish (CL
  sn=189 pairs with SPK pc=0x80000080); mismatch #1 (csr300) remains until P1 lands and
  still decides the verdict; D22 seed set stays green-as-baseline; commit_log.py dhry2
  stream unchanged.
- **Spec/ADR refs + flags**: Commit_Block_Spec §2.4/§3.2-§3.4 live, core conforms. ADR 0013
  (Status: Accepted 2026-09-11) D13 cites "the proven commit_log.py pattern" AS OF
  2026-09-11 — the pattern was later fixed for batch commit (task #53) but cosim never
  absorbed it. SPEC-GAP flag: `cosim_cl_readout.last_committed_seqnum()` docstring asserts
  "commit is 1 instruction/cycle on the retire path" — stale since plan-set 2026-09-26 Rev 3
  (HD-1..HD-8); Phase 2 updates the docstring + a one-line ADR-0013 D13 refresh note
  alongside the observer fix; plus the P1 raw-storage contract comment. HW-unfriendly: no
  (Python-side observer only; no model state/schedule/interface change).

---

## Out of scope (recorded, deferred)

- Pre-existing D22 bar red (mnstatus 0x744 illegal-trap findings F1 mtval / F2
  mnstatus-writeback-survives — already in session_log.md as spec-gap candidates for a
  future grill; F3 mstatus.FS Dirty / SD unimplemented — NOTE: P1's SD-derive-at-write
  covers the storage representation for FS, but F3's FS-Dirty-on-FP-use detection is a
  separate finding), F4 misaligned-lh no-trap.
- dhry2 performance measurement (timers are constant in this debug build by design).

## Grill questions (asked one at a time; recommended answers pre-filled)

- G1: MPP reset value M(3)→U(0)? — recommend YES (Spike parity, upstream-spec-silent, U ext
  present; risk = early-mret tests; mitigation = rerun full rv64mi-*/rv64si-* sets).
- G2: SD derive-at-WRITE into storage vs read-side-only? — recommend WRITE (harness compares
  raw storage; Spike stores at write; read-side view stays as idempotent belt).
- G3: P1 scope confirmation — also apply identical legalization in `_trap_write_method` +
  FUPool `trap_updates` application path in the SAME fix? — recommend YES (consistency;
  avoids a same-class mismatch on the first trap).
- G4: P2 observer fix approval (mechanism 1-4 as specified; docstring + ADR-0013 D13 refresh
  note + raw-storage contract comment ride along)? — recommend YES.
- G5: process — Phase 2 parallel implementers (disjoint files), canonical merge per skill
  merge flow, verification sub-agent re-runs dhry2 cosim (expect: mismatch #1 and #2 both
  resolved; run ends GREEN to the same end) + D22 seed set stays baseline-red + smoke/add
  green + rv64si/rv64mi sets green. Approve? — recommend YES.

---

## Grill rulings (2026-11-17, user-approved Q1-Q5 — plan-set is now the implementers- authoritative input)

- **G1 YES** — mstatus reset seed MPP: M(3) -> U(0), Spike parity. Implementation note: derive the new
  seed by clearing ONLY the MPP field bits of the existing seed (0xA00001800 -> 0xA00000000); every
  other bit unchanged; alias (idx 2) updated consistently. Risk gated by rv64mi-*/rv64si-* reruns.
- **G2 YES (option A)** — SD derive-at-WRITE into storage at all four legalization sites; read-side
  _derive_status_view stays as the idempotent view.
- **G3 YES** — _trap_write_method 0x300 branch + FUPool CSR-SFU trap/return trap_updates application
  paths are IN SCOPE of the single P1 fix.
- **G4 YES** — P2 observer mechanism (retire-window snapshot + per-record emit + CSR attribution +
  unchanged last_committed_seqnum semantics) plus docstring fix and raw-storage contract comment; the
  one-line ADR-0013 D13 refresh note is applied by the MAIN AGENT at merge (ADR file lives outside the
  working copies).
- **G5 YES** — parallel implementers (disjoint files), skill merge flow (fix-only cherry-pick, index =
  last-known-good), verification sub-agent gate: dhry2 cosim GREEN to the same end, D22 seed set stays
  baseline-red (mnstatus 0x744 pre-existing), rv64si-p-csr + rv64mi-* + smoke add green, commit_log.py
  dhry2 stream unchanged.

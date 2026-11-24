# ADR 0013: Strict-lockstep Spike co-simulation for the O3 CL

Status: Accepted (2026-09-11)

## Context

The CL model is validated today against Spike **offline and post-hoc**:
`tools/diag/commit_log.py` runs the CL and prints a Spike-shaped commit log,
`tools/diag/diff_spike.py` parses both text files and walks them in lockstep to
find the first divergence. That flow only compares **PC + integer register
write-backs** (it discards `c###_name` CSR fields and all `mem` fields, and never
sees FP), it correlates nothing to a CL cycle, and it can only ever report the
*first* divergence with no way to attribute it to pipeline state at that instant.

We want an **online checker**: as each instruction retires in the CL, step Spike
by exactly one retired instruction and compare the full architectural state delta
— integer + FP registers, architectural CSRs, memory stores, and PC/encoding.

Spike already collects almost all of this per-instruction, in memory, but throws
it away: `state_t::log_reg_write / log_mem_read / log_mem_write` are cleared at
the start of `execute_insn_logged()` and consumed by a `FILE*` printer. So the
binding is mostly re-plumbing an existing tap, not new ISA semantics.

Three properties of this specific model drive the design and make the easy answers
wrong: (1) it is a *microarchitecturally active* O3 model, so the golden model and
the DUT legitimately differ on architecturally-unspecified outcomes (SC pass/fail)
and on things the DUT elides (true-NOP elimination, ADR 0012); (2) it is
cycle-accurate while Spike is CPI=1, so any timing-derived state can never match;
and (3) the CL's memory is reached by the model's *own* Sv39 walker, so physical
addresses — not just data — are the thing under test.

## Decision

**D1 Strict lockstep, fail-fast.** One CL retirement drives exactly one Spike
retired-instruction step; the run aborts at the first architectural mismatch.
**D2 Self-checking** — the CL side of every compare is read from the CL's own
committed state (ROB entry + phys reg file + CSR file + store writeback stream);
Spike never back-doors values into the CL.
**D3 Two independent memories**, seeded from the same ELF; correctness is proven by
comparing **store write sets**, not memory images — so a store to the wrong PA,
wrong data, a duplicate store, or a lost store is caught *at the instruction that
made it*. A bad load's data is still caught, via its destination-register write.

### Comparison content (per retired instruction)
PC, instruction encoding, integer writes, FP writes, architectural CSR writes, and
memory-store writes.
- **D9 CSR scope**: compare architectural CSRs (trap + explicit CSR-instruction
  writes); **exclude `time`/`mcycle`/`minstret`/`cycle`/counters** — the CL is
  cycle-accurate, Spike is CPI=1, so those can never agree.
  **FP-CSR three-view reconciliation (P12, 2026-11-23):** `fflags`(0x001)/
  `frm`(0x002)/`fcsr`(0x003) are three views of ONE committed 8-bit register
  (RISC-V unpriv §11.5; ADR 0038 + D9 extension; ADR 0050 mapped access). The
  CL commits the composite once (D9 fflags write port); Spike logs per-view
  writes. The compare is representation-invariant: the driver derives the three
  view entries from the record's `entry_fflags` composite (`c&0x1F`, `(c>>5)&7`,
  `c&0xFF`) and feeds them into the CSR write-set compare as record-attributed
  CL entries, so Spike's view writes are two-sided compares; untouched views on
  view-writes settle via the resulting-state rule. The one-sided state source
  for these views is the ADR-0050 mapped read — NEVER the raw `_state_csr` dict
  (its key 0x002 is a legacy `MISCREG_STATUS` seed).
  **Alias-view extension (P19, 2026-11-24):** the same representation-invariance
  generalizes to the S-mode view families — `sie`(0x104)→`mie`(0x304),
  `sip`(0x144)→`mip`(0x344), `sstatus`(0x100)→`mstatus`(0x300): a composite write
  record derives record-attributed view entries (sie/sip = `v & 0x222`; sstatus =
  the CL read-view projection) so Spike's per-view logs are two-sided compares;
  and for any view whose storage key the CL never creates (the fold idiom), the
  M11 one-sided tiebreak uses the architectural folded read
  (`csr_file.read(tid,num)`), never the raw dict. (Spike double-logs `sie` at
  view+composite; the CL folds sie→mie by design — plan-set 2026-08-25 G-E.)
- **D10 FP**: compare the **raw 64-bit** FP register value (no NaN-boxing
  canonicalization on either side) and `fflags` as a **separate** architectural
  write, not folded into the FP value. A boxing disagreement is a CL finding, not a
  mask. Vector is out of scope for v1.

### Reconciling microarchitectural divergence
These are the crux — each is a place where "just compare" is wrong:
- **D11 True-NOP elimination (ADR 0012).** The CL *never commits* a true NOP
  (dropped at decode), but Spike retires and logs one per step. The driver absorbs
  extra Spike steps until the retired PC matches, **but only for instructions that
  function as a NOP** (empty write set AND `pc_next == pc + insn_size`). An
  absorbed step that is *not* NOP-like is itself a mismatch — this makes a *lost CL
  commit* impossible to launder as a dropped NOP.
- **D12 Serialized instructions.** `processor_t::step()` can retire zero
  instructions (`PC_SERIALIZE_BEFORE`, e.g. fence.i / serialize-after). So
  `step_one()` **returns the next genuinely-retired instruction**, absorbing
  serialize no-ops internally, keeping "one step = one retirement" true.
- **D19 SC pass/fail is a real reservation event, and we CHECK it (revised 2026-09-12).**
  The original "single-core → SC always-pass, injected from the TB" premise was
  **measured false**: `rv64ua-p-lrsc` deliberately executes an `sc.w` with no live
  reservation (TEST_CASE 2 asserts `a4==1`, i.e. the SC must FAIL); forcing pass makes
  Spike write memory and take the wrong branch, desyncing at commit ~88. Revised design —
  three verdict sources, **default = `spike`-natural**: let Spike's own reservation decide
  and **compare its SC `rd` against the CL's** (the strongest check — neither side is forced).
  The `INTERLEAVE=5000` periodic `yield_load_reservation()` that could spuriously fail an SC
  is structurally absent because D7 drives `processor_t::step(1)` directly (verified). Fallback
  sources: `cl` (back-annotate the CL's reservation-monitor verdict into Spike — the mode that
  runs lrsc clean for 6285 commits) and `tb` (a future multicore TB injects a remote-core snoop
  to force SC-fail — the original motivation, now generalized).
- **D8 Traps are a composite event**: the faulting instruction (PC+encoding, and
  *assert no* dest/memory writes), then the trap-CSR writes, then the PC redirect
  to `tvec`. This is where the model's historical bugs concentrate.
- **D17/D6 Sv39 stores are compared at physical address.** The CL's store record is
  a PA; Spike logs a VA. The fork's store log is extended to carry **both VA and
  PA**, so PA↔PA is compared (and a bad TLB fill / stale-after-sfence shows up as a
  PA mismatch on the same VA).

### Mechanism
- **D4/D18 pybind11 binding over a forked libriscv**, adding a `step_one() →
  StepRecord` API that reads Spike's existing per-step `log_*` buffers, plus a
  fast-path memory-logging fix (today the aligned+TLB-hit `store()`/`load()` bypass
  the log push). The `.so` reuses gem5's vendored pybind11.
- **D5 Fork at `rain91508-cmd/riscv-isa-sim`, branch off the gem5-pinned HEAD**
  (`90786228`), not fork-master (108 ahead) — keeps existing gold traces and the
  pinned submodule valid.
- **D6/D7 Bring-up = `sim_t` with DTB ON and `--pc=<ELF entry>`** (gives Sv39 via
  the DTS `riscv,sv39` → `set_max_vaddr_bits(39)`, and starts both at `0x80000000`
  with no boot ROM), but **step `processor_t::step(1)` directly** to avoid
  `sim_t::step()`'s `yield_load_reservation()` and device-tick side effects at the
  5000-insn interleave boundary.
- **D13/D14 External Python driver** wrapping `sim_tick()` (the proven
  `commit_log.py` pattern), reading the CL through ROB/PRF/CSR introspection. It is
  **not** a pymtl3 `@update_once` and **does not** modify CL model source, so it
  cannot perturb scheduling or reach RTL translation.
- **D15/D16 Store records come from the TB dcache writeback stream**, collected
  during the run and diffed against Spike's store stream within a **bounded skew
  window** — chosen because the writeback record carries no PC/seqnum and arrives
  1+ cycles after retirement.
- **M8 magic-cell amendment (P18, 2026-11-24):** the tohost exit is the **8-byte
  magic cell at `exit_pa`** (`tohost`, `.size 8`), written by riscv-tests as a
  TWO-store pair (`sw TESTNUM, tohost` + `sw zero, tohost+4`); the old
  "the store at exactly `exit_pa`" singular rule was wrong on both axes. (1)
  Symmetric lane normalization: any store lane with pa ∈ [exit_pa, exit_pa+8) is
  excluded from the ordered lane compare on BOTH sides (Spike fragments
  overlapping the cell; CL store events likewise), folding into the terminating
  magic-cell write — a magic-cell store younger than the halting store is
  structurally truncated on the CL side by termination and must not be compared.
  (2) The termination check compares only the bytes the CL exit event covers
  against the assembled Spike cell over that range (the `sw zero` tail half is
  NOT asserted — do not bake the test-suite convention into the checker).
  Stores outside the cell stay fully compared (D16 LOST-store check untouched).
- **D21 Default-off** (`PYO3_COSIM`), so the CL regression is byte-identical to
  today; **D22 v1 is a debug lens**, green required only on a named `-p-` seed set.

- **D13 refresh (2026-11-17, grill G4 — dhry2 lost-commit finding):** the "proven
  `commit_log.py` pattern" citation tracks the pattern AS OF 2026-09-11. The pattern was
  later fixed for N-wide batch commit (task #53: snapshot EVERY live ROB entry pre-tick,
  not just the head) after plan-set 2026-09-26 Rev 3 (HD-1..HD-8) made the normal retire
  path an up-to-commitWidth batch, but the cosim driver/readout never absorbed that fix —
  a batch tail member was retired by the core yet never captured (dhry2 sn=189
  `absorbed-record-not-NOP`). The driver now uses the same retire-window snapshot
  (`capture_retire_window`) and emits one compare record per batch member in seqnum order;
  per-record Spike stepping and D11/D12 absorb are unchanged. Decision records: plan-set
  `docs/superpowers/plans/2026-11-17-plan-set-dhry2-cosim.md` (P2, grill G4).


## Consequences

- Catches — per-instruction, with the exact mismatched field and both sides'
  values — wrong int/FP results, wrong/duplicate/lost stores, wrong store PA
  (translation bugs), and wrong trap-CSR updates: none of which the current
  offline text-diff sees at all.
- Because it aborts on the first mismatch and never injects except the TB→Spike SC
  verdict, a green run is strong evidence the architectural stream matches Spike
  through that instruction.
- It is **not** a cycle/timing checker (D9 excludes counters), **not** an
  atomicity checker on the SC *verdict* (D19 back-annotates it), and **not** a
  full-ISA checker in v1 (D20 excludes custom `Ziccid`; vector deferred).
- **D20 amendment (2026-11-19, grill Q1=B, plan-set
  `2026-11-18-plan-set-ci-run-44198909122-f1-f4-cosim.md`):** the cosim gold
  ISA string is `--isa=rv64gc_zicclsm` (was `rv64gc`). The model keeps the
  ADR-0005/0043 split-and-EXECUTE profile for misaligned scalar ld/st, so the
  gold must carry Zicclsm (misaligned ld/st supported) to match; under this
  gold, misaligned LR/SC/AMO trap as **access faults (mcause 5/7, mtval=EA)**
  — Zicclsm disables the misaligned-exception route but atomics still require
  alignment — and the CL raises exactly those (ADR 0043 C-9, FUPool §3.5
  C-9 row).
- **D20 gold-ISA extension notes:** (2026-11-20 C1 cluster ruling) the gold
  widened to the all-in superset `rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh` (one
  string for every family). **(P14, 2026-11-23):** extended again to
  `rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz` — the
  Zbkb/Zbkx/Zicond/Zicntr/Zicboz families (brev8/pack*/xperm*/czero.*/counter
  CSRs/cbo.zero) were missing and Spike illegal-instruction-trapped on them
  (`trapped: CL False | Spike True`) while the CL executed them. Use `zicboz`,
  not bare `zicbo` (Spike rejects the latter at startup). Superset-safe
  (z* extensions set no misa bits); same class as the C1 widen; Spike-config
  standing obligation, triaged as config.
- **D8/D12 fetch-trap record amendment (2026-11-20, grill Q2, plan-set
  `2026-11-20-plan-set-ci-run-44614833754-p6-p7.md` P7/M1+M2):** a trap raised
  on the instruction-FETCH side (instruction page/access fault, misaligned
  fetch — no instruction was ever fetched) produces a StepRecord with the
  FAULT's identity, not the previous instruction's: `pc = trap_epc`,
  `insn_bits = 0`, `insn_len = 0` (the explicit **no-encoding marker**),
  `priv` = privilege at the fault, and only the trap's own CSR writes (per-
  attempt log buffers cleared). The driver suppresses the encoding/len
  compare for the marker (both sides normalize to 0); pc/priv/trap-composite/
  CSR-write compares are unchanged, and traps are never NOP-absorbed (D11).
  Fork capture: riscv-isa-sim `cosim-pycpu` fbc21360. (Before this, the fork
  built fetch-trap records from the stale previous-instruction identity —
  the "SRET TRAPPED" false pairing at commit 1053, 2026-11-19 CI run
  44614833754.)
- **D8/D12 interrupt-trap record amendment (P26, 2026-11-24):** the no-encoding
  marker class covers ANY trap whose step attempt contains NO instruction
  attempt — a fetch-side fault OR an **interrupt taken at a step boundary**.
  Such a record is `pc = trap_epc`, `insn_bits = 0`, `insn_len = 0`, priv at the
  trap, `trapped = true`, cause = architectural interrupt mcause (bit-63 | irq),
  tval/tval2/tinst = 0, and the trap's own CSR writes only; the interrupted
  instruction carries NO record at the trap (for interrupts mepc = its PC and it
  re-executes after mret). A trap WITH an instruction attempt carries the
  trapped instruction's identity (the P20 trigger-trap rule). The CL readout
  re-shapes its fused interrupt record in place to this shape
  (`cosim_cl_readout._interrupt_trap_fields`; one record in → one record out).
- Spike config is a **standing obligation, not a one-time fix**: any divergence in
  paging / PMP / extension set between Spike and the CL presents as a mismatch and
  must be triaged as *config*, not model. D6 was chosen only after measuring that
  the `--disable-dtb` shortcut silently breaks every `-v-` test.
- The store-stream skew-window comparison must normalize split-store and CBO/AMO
  fragmentation on both sides or it false-mismatches on unaligned stores (a known
  implementation risk, not a decision).
- The binding + `.so` is a **shared artifact** across the sub-agent copy workflow
  (`make_pymtl3_copy.sh` copies only `pymtl3/`), so Spike-source work must be
  serialized while CL-side work runs in parallel.

## Alternatives considered

- **Free-run both, post-hoc diff** (today's `diff_spike.py`) — no CL coupling, but
  cannot correlate a divergence to a cycle, only finds the first, and the model has
  no way to see the CL's state at the moment Spike diverges. Rejected: it is what we
  already have, and strictly weaker.
- **Back-door Spike's values into the CL** (passive-CL cosim) — trivial to wire, but
  can detect neither a wrong ALU result nor a wrong store: it becomes a golden-model
  *driver*, not a checker. Rejected at D2.
- **Shared single memory via `simif_t`** — less code, but a CL store to the wrong PA
  corrupts Spike's image too and is invisible until a later load trips, losing the
  instruction that caused it. Rejected at D3 in favor of two images + write-set
  compare.
- **`--disable-dtb --pc` bring-up** — cleanest alignment and no boot ROM, but
  *measured* to break all `-v-` Sv39 tests (MMU never configured). Rejected at D6.
- **In-TB `@update_once` cosim component** — cycle-annotated, but couples the
  golden-model call into the pymtl3 schedule (constraint-graph risk) and makes CL
  source cosim-aware. Rejected at D13.
- **Fold `fflags` into the FP result / NaN-box canonicalization** — hides exactly the
  FP-representation bugs worth finding. Rejected at D10.
- **Force Spike's SC to match the CL's `rd`** — would make the SC-result compare
  tautological and lose real checking; the correct model is that the reservation
  verdict is a *TB-owned external event*, not a CL internal to compare. Rejected /
  reframed at D19.

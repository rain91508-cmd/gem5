# FTQ / Fetch — Spec + CL Independent Consolidated Review (2026-10-28)

**Scope:**
- Specs: `block_spec_cl/FTQ_Block_Spec.md`, `block_spec_cl/Fetch_Block_Spec.md`,
  `block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` (delta), with ADR-0052,
  ADR-0051 and ADR-0053 as decision context.
- CL: `pymtl3/o3/ftq_cl.py`, `pymtl3/o3/fetch_cl.py`,
  `pymtl3/o3/per_thread_fetch_cl.py`, with `pymtl3/o3/storage_manager_cl.py`
  checked where the FTQ/Fetch boundary matters.

**Review dimensions:** (1) spec consistency / clarity / self-containment /
logical coherence; (2) hardware friendliness (CAM use, logic-level balance
between stages, throughput and cycle latency) and functional correctness;
(3) CL-vs-spec fidelity and missing function statements.

**Severity:** HIGH = functional defect or spec law violated; MEDIUM =
contradiction, encoding gap, or live behaviour with no spec statement;
LOW = staleness, wording, or hygiene.

**Method and independence.** This review was assembled from four fresh,
parallel slices (spec quality; FTQ fidelity; Fetch fidelity; hardware /
functional correctness), each working spec-first in the order required by
`.trae/skills/pyo3-debug/IMPORTANT.md` (block spec, then ADR, then CL).
Each slice was instructed not to open anything under `docs/reviews/` and
to cite only the primary sources above. Consolidation cross-checked the
HIGH and principal MEDIUM claims against the spec and CL text before
including them, and corrected one slice claim in the process (see R-02:
the squash-flush record does have a consumer in the composed system,
via direct state access from BPU v2 CL — the spec statement is still
missing, but the record is not dead). This is a static read: no test was
run and no cycle-level trace was taken, so cycle-ordering claims are
marked as statically read, not run-proven.

**ADR status checked first.** ADR-0052 is ACCEPTED (user rulings
2026-10-10/11), ADR-0051 is ACCEPTED with C5/C7 marked VOID by its
2026-10-11 supersession notice, ADR-0053 is ACCEPTED. One staleness
note: ADR-0052's header still lists D6/D3/D4 items as open (I4) while
its own D13–D17 sections and the Fetch spec record those mechanisms as
landed; the header was not updated for D13–D17.

---

## 0. Executive summary

The core v2 / ADR-0052 design is coherent and, in the single-thread
core, largely implemented point for point: the assembly pointer in place
of an assembly PC, producer-stated terminals (`term_kind`/`term_slot`) in
place of address-derived boundaries, fill-is-the-only-pop, the
presentation handshake (allocate + request + consume in one cycle), the
three cursor seats, the two-slot case table, the fault seal, and the
D15 pairing counters. The hot paths are genuinely CAM-free, and the
throughput caps (1 FT/cycle from BAC, 1 request/cycle/thread,
1 fill/cycle, FTQ 8, PDB 8) are stated decisions, not accidents.

It is **not sign-off-ready**, for one HIGH reason and a set of MEDIUM
reasons that block using the spec set as a sole implementation source:

- **One HIGH functional defect (R-01):** the IALIGN misaligned-fetch
  fault path emits a fault DynInst without sealing the assembly and
  without `TrapPending`, re-opening exactly the wrong-path-exception
  class ADR-0052 D17 exists to forbid.
- **The spec set contradicts itself in normative places:** the delta
  still presents deleted mechanisms as live (R-03), a normative range
  table is explicitly OPEN against the exclusive-end law (R-04), a
  field encoding cannot represent its own sentinel (R-05), pseudo-code
  contradicts the prose law it illustrates in two places (R-06, R-07),
  and a normative `is_exit` formula contradicts the positional
  ownership law (R-08).
- **The CL diverges from the spec in a concentrated set of places:**
  a permanent top-slot leak on one squash path (R-02), a fully
  specified drain-stall mechanism the CL deleted (R-10), sequence
  numbers assigned at the wrong point with the wrong reset value, a
  never-populated fetch-tick field, unimplemented SMT policies and an
  unimplemented data gate, and a narrower `isDrained()` than specified.
- **SMT is not a supported claim yet:** response broadcast by
  per-thread index, a single-slot FTQ pop buffer, and global-vs-
  per-thread FTQ-full gating are all safe only at the default
  `MaxThreads = 1`. They must be ruled (SMT supported vs
  single-thread-only) before any SMT claim is made.

---

## 1. Findings — HIGH

### R-01 [HIGH] IALIGN misaligned-fetch fault does not seal the assembly (D17 law violated)
- Spec: Fetch §3.9 / ADR-0052 D17 — the cycle that surfaces a fault
  DynInst seals the thread, assembly does not run while sealed, and
  only a squash un-seals, precisely so the walk cannot "emit a fresh
  fault DynInst per window per cycle".
- CL: `per_thread_fetch_cl.py:_fetch`, IALIGN arm (`(current_pc & 3) == 2
  and pt_misa_c == 0`, ~1526): calls `build_inst(fault=MISALIGNED_FETCH)`,
  advances the pointer by 4 bytes, and breaks — with no
  `_pending_assembly_sealed = True` and no `TrapPending` status.
  Verified in consolidation: the neighbouring surfaced-fault arm
  (~1574) and the deferred-delivery arm (~1429) both set the seal;
  the IALIGN arm sets neither.
- Failure mode: a 2-mod-4 PC advanced by 4 lands on another 2-mod-4 PC,
  so absent a squash the walk emits one synchronous fault DynInst per
  cycle until Commit redirects — wrong-path exceptions younger than
  the parked fault, the exact class D17 forbids.
- Spec side: Fetch §3.3's IALIGN pseudo-code likewise omits the seal
  and does not state the advance amount, so §3.3 contradicts §3.9.
  Fix: seal (and set `TrapPending`) in the CL, and state the seal and
  the advance amount in §3.3.

## 2. Findings — MEDIUM

### R-02 [MEDIUM] `abandon_unsent_icache_entry` off-by-one leaks the top ledger slot
- Spec: Fetch §1.5 (#129) — a squash of the holding thread must free
  the entry the never-sent request allocated, because "no response
  will ever drain it, so leaving it Discarded would leak the slot".
- CL: `per_thread_fetch_cl.py:abandon_unsent_icache_entry` (~2959)
  guards `if idx <= 0 or idx >= s._cfg_num_icache_entries: return`,
  while valid indices are `1.._cfg_num_icache_entries` (free-list
  chain `1→…→entries→0`; `_icache_buf_write_response` correctly uses
  `>`). Verified in consolidation.
- Failure mode: a held request at the top slot (8, with
  `FetchPdbEntries = 256 // 32 = 8`), squashed before send, is never
  freed — PDB capacity drops 8→7 until a full `reset_stage`. Bounded
  exposure (needs a refusing I-cache port plus a squash holding a
  request at exactly the top slot), but a real violation of the
  stated law. Fix: `>` not `>=`, plus a pin for the top-slot case.

### R-03 [MEDIUM] Delta still presents deleted mechanisms as normative
- Delta §1.3 presents v2 `clear_head_history` as a live, load-bearing
  behaviour change ("clears only `bpu_history_valid`"), delta §1.4
  states a normative head re-push rule ("pushes its head whenever it
  has a valid head"), and delta §4 timing still says "head register
  updated" / "read head".
- FTQ §4.5 says the clear, its bit and its pop branch "are gone",
  FTQ §1.2 / Fetch §1.1 say head delivery and the re-push were
  deleted by ADR-0052 D13, and the CL follows the FTQ spec (no
  `clear_head_history`, no `bpu_history_valid`, no head push).
  Verified in consolidation against both spec texts.
- Consequence: an implementer following the delta builds two deleted
  protocols. Delta §1.5 compounds it: it leaves one live post-insert
  mutation ("except the two/one clear_head_history targets") whose
  mechanism is itself deleted, against FTQ §1.1/§3.1's immutable entry.
  Retire the delta sections, or mark them DELETED the way `FtqWait` is.

### R-04 [MEDIUM] FTQ §3.1 computed-properties table contradicts the exclusive-end law, parked as OPEN
- The table defines `inRange(addr) = startAddr ≤ addr ≤ endAddr`
  (both bounds inclusive) and `isExitInst` at `endAddress()`, while
  FTQ §4.8a, the Fetch stage test, delta §1.1 and ADR-0052 D9.3c/D14
  use `start_pc <= pc < end_pc`. The spec's own OPEN note admits the
  table is v1-era and asks whether it should be re-cut.
- The CL has no `inRange`/`isExitInst`/`hasExceeded` counterpart, so a
  consumer implementing the table literally disagrees with
  `bb_idx_covering_pc`. Delete the table or re-cut it; an OPEN
  question parked in a normative table is a coherence defect.

### R-05 [MEDIUM] `term_slot` 4-bit field with a `-1` sentinel is not expressible on a wire
- FTQ §1.1 and delta §1.1 declare `ftq_term_slot` as 4 bits with
  "`-1` = no boundary", and give `(end_pc - window_base)/2 - 1`.
  A 4-bit field holds only 0–15, and that formula yields 0–15 for
  both end-of-FT laws (taken exit at `key + 2`, terminal-less FT at
  the window edge) — never −1 — so −1 collides with slot 15 and has
  no producer-defined meaning. FTQ §3.1 itself applies the same
  collision reasoning to `bb_idx` but never resolves it here.
- CL carries `term_slot: int = -1` out-of-band as a Python int and
  guards on `term_slot >= 0` in `build_inst`, so the sentinel is live
  in the model but not expressible in the stated width. Fix: widen
  to 5 bits, or retire `-1` entirely (`term_kind=NO_TERMINAL` with an
  inert slot already carries terminal-ness; `is_exit` already gates
  on `term_kind`/slot together).

### R-06 [MEDIUM] Fetch §3.5 `buildInst` pseudo-code contradicts its own prose (prediction pair law)
- Prose (Fetch §1.4/§3.5, delta §2.1): `{pred_taken, pred_pc}` is ONE
  pair — a predicted-taken exit carries `pred_target`, anything else
  carries the sequential fall-through, exit-scoped by
  `key_slot >= term_slot`.
- The §3.5 pseudo-code writes only `inst.predPC = next_pc`, with no
  exit test, no `pred_taken`, and no `bb_idx`/`slot`/`is_member`
  attach — and §3.3's caller passes `next_pc = addr + instSize`
  (fall-through). Following the pseudo-code gives a taken exit the
  fall-through target, the exact defect the prose forbids.
- The CL implements the prose correctly (`build_inst`:
  `pred_pc = stamp_pred_target` iff `pred_taken`, `is_exit` from the
  slot test). Rewrite the pseudo-code to the pair law and the v2
  attach facts.

### R-07 [MEDIUM] Fetch §3.3 IALIGN pseudo-code vs §3.9 (see R-01) and §3.9's own advance gap
- Covered in R-01 for the seal. Separately, §3.9's pseudo-code never
  states the pointer advance §3.3 claims, so pointer motion after a
  fault is contradictory, not merely terse. State one advance rule
  in both places.

### R-08 [MEDIUM] Delta §5.2 `is_exit` in addresses vs delta §2.1 `is_exit` in positions
- Delta §5.2 gives as normative form
  `is_exit = (pc + inst_size >= end_pc)` and says it covers the
  crossing shape. Delta §2.1 defines `is_exit` positionally as
  key slot `>= term_slot`, states a crossing instruction belongs to
  the next FT, and notes a member-free FT legitimately selects no
  ending instruction — and §5.2 itself says the crossing attribution
  was superseded.
- The retained address form still selects the crossing instruction
  as this FT's exit, contradicting the ownership law it claims to
  preserve. The CL follows the positional form. Rewrite §5.2 to the
  positional form.

### R-09 [MEDIUM] FTQ squash-flush record has no function statement (consumer exists, interface does not)
- CL: `ftq_cl.py:up_ftq_sm` Phase 2 (~880–902) — on squash only (not
  reset), before `sm_clear`, walks the committed chain and records
  the distinct `bb_idx` bitmask (`1 << bb_idx`, unbounded Python
  int) plus a per-tid sequence increment.
- Spec: FTQ §4.8a refers to it only obliquely ("the covering row and
  the flush set cannot disagree"). No section defines the flush set,
  the bitmask width, the sequence pairing, or the consumer.
- Consolidation correction: the record is not dead — BPU v2 CL reads
  `ftq._state_sq_flush_bits/_seq` directly
  (`bpred_unit_v2_cl.py:4798–4827`) to pair a flush with history
  truncation. That direct state access, with no CalleeIfcCL getter
  and no spec statement, is itself the gap: add the function
  statement (trigger, payload, width, consumer, `bb_idx is None`
  skip rule) and a proper interface, or document the direct access
  as the intended interface.

### R-10 [MEDIUM] Drain stall fully specified but absent from the CL
- Fetch §3.13 (whole section), §3.8 Priority 5, §1.10
  (`stalls_drain`), §2.1, §6.5 all describe a live drain-stall
  mechanism. The CL removed it 2026-10-01: `StallFlags` carries only
  `decode`, and the priority chain notes the drain gate was removed
  as "always False". The tick request has no drain field.
- Mark §3.13 and its satellites DELETED the way `FtqWait` is, or
  restore the mechanism. Today the spec over-specifies by a whole
  function. Related: `is_drained()` in the CL checks only fetch-queue
  emptiness plus `fault_pending_valid`, against §3.13's checklist
  (all threads Idle, no `interruptPending`, `icacheLinkedBuf` all
  Free) — so it can report drained while ledger entries are
  outstanding (see R-13).

### R-11 [MEDIUM] FTQ has two insert ports; the spec documents one, and a bypassed insert drops silently
- Spec: FTQ §4.1 says 1 entry/cycle, §1.1 documents only
  `bac_to_ftq`, §3.2 says 1 write port, delta §1.5 says a single
  pending slot.
- CL: `bac_to_ftq_method` and `insert_method` are separate pending
  slots, both consumed in one `up_ftq_sm` pass, and the SM is
  configured `cfg_max_write_entries_per_cycle=2`. Each port's `rdy`
  blocks when either pending is set, so a disciplined caller cannot
  set both — but `up_ftq_sm` consumes a pending insert even when
  `sm_push_back` returns INVALID (SM default 1 alloc/cycle, not
  overridden by FTQCL), with no counter, error, or status change.
  Failure mode for any caller that ignores `rdy` (or any SRAM-full
  race) is accept-then-drop, which the spec's precondition model
  does not describe.
- Also: `bac_to_ftq_rdy`/`insert_rdy` gate on global SM free-list
  exhaustion, not the spec's per-thread `is_full`. Equivalent only
  when depth == FTQSize and `MaxThreads = 1` (the default). Document
  the second port and its arbiter, and state the refused-insert
  behaviour.

### R-12 [MEDIUM] SMT hazards: response broadcast, single-slot pop buffer, global FTQ-full (all latent at MaxThreads = 1)
- **Broadcast:** `fetch_cl.py:icache_resp_method` copies one response
  into every thread's pending buffer, and Step 3b delivers it to
  every thread's ledger, matched by `txn_id` which in the CL is the
  per-thread ledger index. A foreign response can match a
  same-numbered local entry once `MaxThreads > 1`, staging foreign
  bytes/fault under the local stamp. Partly interface-forced: the
  response interface carries no tid field, and Fetch §2.2 itself
  notes the multi-thread generalisation is a global `nextTxnId`
  counter while "the single-thread CL model encodes txn_id as the
  allocated index".
- **Pop buffer:** `_load_stage_at` raises `pt_ftq_pop_req` per
  thread; `up_dispatch` Step 7 dispatches pops in a loop against
  FTQ's one-slot pop buffer, and Step 1 of the next `up_dispatch`
  unconditionally clears `_pending_ftq_pop_req`. If two threads
  fill in one cycle, the second pop fails `rdy()` and is then
  cleared without a counter — a silently lost FTQ pop (statically
  read; cycle-level confirmation not run).
- **FTQ-full:** see R-11. Under SMT the per-thread quotas sum past
  the shared depth, so `ftq_full` alone is not a sufficient BAC gate
  — the `rdy()` signal is.
- Ruling needed: SMT supported (then guard by response tid, add
  per-thread pop buffering or explicit pop arbitration, and state
  the shared-depth quota) vs single-thread-only (then say so in
  the spec, which currently reads SMT-ready).

### R-13 [MEDIUM] Spec-mandated behaviour missing from the CL (functional-statement gaps)
- **`hasEnoughData` / `selectThread` data gating** (Fetch §3.3/§4.1):
  the CL has neither — `get_fetching_thread` selects on status
  alone ("Thread selection and data availability are separate
  concerns"), and the walk self-guards via `_ensure_ab0`/predecode/
  straddle. Correctness holds narrowly (remaining is always ≥2 for a
  pointer inside a stage; the misa.C=0 2-byte remainder is caught by
  the IALIGN arm), but the misa.C-dependent `minInstSize`
  remaining-bytes test has no counterpart. Note the spec contradicts
  itself here: §3.11's eligibility list has no data condition, so
  the CL follows §3.11, not §3.3/§4.1. Either simplify the spec to
  the two-phase reality or add the gate.
- **IQCount / LSQCount SMT policies** (Fetch §2.4): only RoundRobin
  exists (class docstring: "RoundRobin SMT policy only"). Mark the
  others unimplemented. Related fairness note: the RoundRobin
  priority pointer resets to 0 on every selection, so it is
  fixed-order budget allocation, not a rotating pointer — though
  `up_dispatch` ticks every eligible thread each cycle, so this is
  fairness wording, not starvation.
- **Sequence numbers** (Fetch §3.5/§6.5): the spec assigns
  `seq = instSeqNum++` at `buildInst` and resets `instSeqNum` to 0;
  the CL assigns at drain to Decode (`_drain_fetch_queues`) with the
  counter starting at 1 ("starts at 1 per spec", contradicting
  §6.5). FIFO order per thread is preserved, but cross-thread
  numbering follows drain order, not creation order, and the first
  sequence number is off by one against the spec table.
- **`fd_inst_fetch_tick`** (Fetch §1.4 "Set by Fetch", §3.5):
  built as `0` and never assigned anywhere in either Fetch file —
  a dead field vs a spec-populated one.
- **`isDrained()`** (Fetch §3.13): see R-10. The CL checks only
  fetch-queue emptiness plus fault-pending, omitting thread status,
  interrupt, and ledger conditions.
- **Mid-window straddle successor** (Fetch §3.3): the spec's straddle
  rule requires only "AB1 valid and AB1's first granule IS this
  instruction's key"; the CL's `_complete_straddle` additionally
  requires a window-aligned successor and reads the tail always from
  AB1 offset 0, so a mid-window successor is refused (waited) with
  no exit except squash. The spec states no rule for this shape,
  and its reachability (whether BAC can present one) could not be
  determined from the Fetch slice alone — the spec must either rule
  the shape out or define the offset read and seat it requires.

### R-14 [MEDIUM] Hardware staging and throughput budgeting gaps (not functional bugs in the CL)
- **Request path critical path:** FTQ §9.1 names it honestly
  (chain read → stamp build → allocate → raise, all in one cycle,
  D15), and the end-of-cycle fill simultaneously does a ledger read
  + free + an FTQ pop request. The spec gives no HW realisation
  expectation: the peek is "0-cycle from committed SM state" (an
  SRAM read inside the same cycle as allocation and request
  formation). For RTL this path needs a registered peek read or a
  replicated head register in the SM (not a cached head view in
  Fetch — that is the D13 prohibition) with a matching one-cycle
  credit in the handshake, or a stated accepted frequency cost.
  Everything else is well staged: F0/F1 walk, F2 slot motion, one
  request slot, one fill.
- **FIFO-head-only fill vs miss latency:** bytes reach a stage only
  by the fill of the ledger's FIFO head; PDB depth is 8, fill is
  1/cycle, and I-cache miss latency is stated as variable 10–40+
  cycles. Out-of-order responses are buffered but cannot fill until
  every older entry has filled, so one slow head stalls stage fills
  once AB0/AB1 are exhausted. Not deadlock (the head's response
  eventually arrives, or a squash discards the chain), but no
  latency×throughput budget appears in the specs, so the cost is
  unbudgeted rather than decided.
- **Anchor walks have no stated cycle cost:** FTQ §3.2 states
  `get_oldest_bpu_anchor` "is not O(1): it walks the chain (up to
  `count[tid]` reads)"; §4.8a states no timing for
  `bb_idx_covering_pc`. The CL loops up to FTQEntries = 8 per walk,
  and `up_ftq_sm` Phase 2 does the same walk for the squash-flush
  bitmask. In RTL this is a multi-cycle sequential walk (squash/
  redirect latency unstated) or 8 parallel comparators (area
  unstated). Neither walk is on the per-cycle throughput path, so
  this is a latency/area specification gap, not a throughput defect.

### R-15 [MEDIUM] Spec internal contradictions and stale parameters (grouped)
- **Numbering:** FTQ has two §2.3 sections and jumps §4.5 → §4.8
  (no §4.6/§4.7, with a non-sequential §4.8a); Fetch jumps
  §1.5 → §1.7 and §1.8 → §1.10 with no DELETED placeholder for
  §1.6/§1.9, unlike its other deleted sections; the delta has two
  §1.5 sections and a §5.2 with no §5.1. Cross-references of the
  form "§2.3"/"§1.5"/"§4.8" are actively ambiguous. Renumber.
- **Stale rows:** FTQ §5.4 still lists `readHead()` as live although
  §4.2 deletes it; FTQ §2.1's diagram still lists `taken` although it
  was folded into `term_kind`; FTQ §6 and Fetch §7 still list
  `maxFTPerCycle = 4` while the v2 BAC bound is 1 (so the FTQ sizing
  formula `FTQSize >= BPU_latency * maxFTPerCycle` is 4× the v2 bound
  if read literally); Fetch §7 still lists `fetchToBacDelay` for the
  deleted leg, `maxOutstandingIcacheReqs = 4` against an 8-deep PDB,
  and `instSeqNum` reset to 0 against the CL's 1.
- **ADR-0052 D9.3 vs FTQ §2.3:** D9.3 claims "memory latency does not
  propagate into FTQ occupancy"; FTQ §2.3 claims it does, FTQ §9.2
  repeats the fill→pop route by which it does, and Fetch §2.6 states
  an entry that can never be filled can never be freed. The spec
  side matches the later D13/D14 fill-pop law; the D9.3 sentence is
  the outlier and must be corrected there.
- **Oldest-anchor definition:** FTQ §1.6 defines `ftq_anchor_idx`
  as the `bb_idx` of the OLDEST queued entry, while §4.8 returns the
  head's row if it has one and otherwise the first row found walking
  forward. If the oldest entry's `bb_idx` is `None`, §1.6 implies
  absent/INVALID and §4.8 returns a later row. §1.6 also presents
  the signal as live status while §1.5/§4.8 say it has no consumer.
- **BAC resteer input existence:** Fetch §3.4 says "BAC's input for
  one still exists and waits for its own deletion (task #116)" and
  §4.4 retains Fetch→BAC latency "only because BAC's input port
  still exists", while §1.7, §3.7 and delta §2.3 say #116 deleted
  the leg end to end on 2026-10-22. Fetch's own behaviour (sends
  nothing) is agreed; the BAC-side input's existence is not.
- **State after `clearStates`:** Fetch §6.5's reset table gives
  `fetchStatus = Idle`, its activation paragraph says `clearStates`
  "sets `fetchStatus[tid] = Running`", and the §6.1 diagram shows
  Initial → Running via `clearStates`. A reader cannot tell whether
  reset, activation, or both are meant, or in what order.
- **`txn_id` model:** Fetch §2.2 describes `nextTxnId` as a globally
  unique counter, while §1.5/§2.6 state the allocated entry index IS
  the `txn_id` (which recycles through the free list), and §6.5
  resets `nextTxnId` to 0. The spec never states which model is
  normative, nor how a global counter and a per-thread index coexist
  under SMT (see R-12).
- **`bb_idx` width:** Fetch types `fd_inst_bb_idx` as
  "`log2(ftq_entries)` bits" while FTQ types the same row as
  `BasicBlockIdxWidth` (8 bits); `ftq_entries` is never defined in
  the Fetch spec, and if it is FTQSize (8), 3 bits cannot hold an
  8-bit row.
- **Cache-line widths survive the line deletion:** Fetch §1.5 states
  the line is not a front-end concept and the request is an `FT_SIZE`
  window, yet `icache_resp_data` is typed `CacheLineWidth` and §2.5's
  decoder interface still takes `dec_bytes_in` at
  `CacheLineWidth × 8` plus a `dec_pc` input, neither reconciled
  with the pointer law that an address is never a decision input.
- **Walk selection vs tick eligibility:** Fetch §3.3's
  `selectThread()` requires `Running && hasEnoughData`, while
  §3.11's eligibility list also includes `Idle`, `Squashing`,
  `TrapPending` and `IcacheAccessComplete`. The spec never
  distinguishes tick eligibility from walk selection.

## 3. Findings — LOW

- **R-16 [LOW] A-3 sentinel undefined and redundant.** FTQ §1.1,
  delta §1.1 and delta §2.2 invoke the "A-3 sentinel"
  (`pred_target != 0` means "has a terminal"), but none of the three
  specs defines A-3. `term_kind` already states terminal-ness, and
  no section in this slice states that PC 0 can never be a taken
  target, so the sentinel alone cannot distinguish "no terminal"
  from "taken to address 0".
- **R-17 [LOW] Deferred-fault attribution underspecified.** Fetch
  §3.9 prose says a deferred fault DynInst carries "no terminal-ness"
  (`term_kind` inert, `term_slot` naming no position), but both fault
  pseudo-code arms build it with "attribution = this stage's stamp"
  / "attribution = AB0's own stamp", and a stamp carries
  `term_kind`/`term_slot`. Worse, §3.9 marks the stage used when
  parking, so the end-of-cycle fill may replace AB0 before delivery
  — the spec never says whether "AB0's stamp" at delivery means the
  parked fault's stage or the then-current AB0. Related: the spec
  says nothing about a *surfaced* fault DynInst's prediction attach,
  and the CL passes the full stamp for surfaced and IALIGN faults,
  so a fault DynInst on a taken-exit instruction can carry
  `pred_taken=True` with `pred_target`; whether Decode exempts fault
  DynInsts from its control-miss check was not checked (Decode is
  outside this slice).
- **R-18 [LOW] `NoGoodAddr` has no entry condition.** Fetch §6.2/§6.3
  define the state and its squash exit, but nothing in the three
  specs states what enters it, and no writer was found in either
  Fetch file (`_is_valid_paddr` always returns True and is never
  called; the enum value exists only). Unlike `FtqWait`, it is
  neither stated as live nor marked deleted. State its provenance
  or retire it.
- **R-19 [LOW] FTQ pop in Invalid state.** FTQ §5.4 says
  `popHead()` in Invalid is Blocked and §5.2 T5 says an Invalid pop
  is counted dropped, while §4.3 makes a head an assertion, not a
  refusal. The CL has no status gate on the pop branch, so a pop
  against an Invalid thread holding entries would free the head
  and decrement the count. The spec itself says Invalid is reachable
  only through a test fixture, capping live impact, but fixture
  behaviour then differs from the spec table.
- **R-20 [LOW] Two-slot E|V row precedence unstated.** Fetch §2.6
  pseudo-code computes shift/fillAB0/fillAB1 as independent ifs and
  asserts only `not (fillAB0 and fillAB1)`; in the AB0=E, AB1=V row
  both shift and fillAB0 fire, which would overwrite the just-shifted
  target. The CL resolves this with `if fill_ab0: shift = False`,
  commenting the row unreachable (every clear forces both stages E).
  The spec should state the precedence rather than leaving a
  double-write in its pseudo-code.
- **R-21 [LOW] Requester arm ordering unstated.** Fetch §3.10
  pseudo-code orders same-cycle squash re-arm → standing re-arm →
  presentation → status vetoes → free slot, with no blocked-port
  arm. The CL puts `pt_icache_req_blocked` first and returns without
  consuming the re-arm, so a blocked cycle loses nothing. The CL
  order is the safer one; the spec should state it.
- **R-22 [LOW] Dead controls and extra surface.** `_pending_predicted_branch`
  is never set to True anywhere in `pymtl3/` (its setter has no
  caller), so the `_fetch` break on it is dead; taken-terminal
  termination is actually achieved by the next iteration's
  `granule > term_slot` bound test. `_request_next_ft`'s
  `pt_icache_req_valid` veto is vacuous (the per-thread response is
  written only by that requester); the real single-port guard is
  `pt_icache_req_blocked` plus the assert in
  `_process_per_thread_resp`. StorageManager exposes a v1 anchor
  helper (`find_oldest_bpu_anchor`) FTQ does not wire, with a comment
  repeating the deleted "non-branch entries inherit the most recent
  branch entry's `bb_idx`" rule — a trap for a future caller.
- **R-23 [LOW] FTQ query timing wording.** FTQ §4.9 says queries are
  "all combinational (0-cycle latency)", but the CL reads committed
  `_state_*`, which `up_ftq` commits one cycle after `up_ftq_sm`
  computes `_next_*`, while pop/peek read the live SM chain. FTQ
  §9.2 tolerates a one-cycle delay for `ftq_full` visibility after a
  fill, so this may be intended CL discipline rather than a
  functional gap, but it does not match §4.9's wording.
- **R-24 [LOW] Small spec-missing / hygiene items.** (a) Pop-name
  mismatch counts only if `pop_name != 0` in the CL; the zero guard
  is unstated in FTQ §1.3. (b) FTQ §5.3's priority table covers
  squash/pop/insert but not pop + peek-advance in the same cycle
  (the CL suppresses the advance when the pop already re-seated the
  cursor) or regular-insert vs `bac_to_ftq`-insert order (the CL
  processes regular first). (c) A pending FTQ `invalidate` is applied
  only when the squash/reset bit is clear and is not cleared in that
  case, so it applies on the next cycle — after the squash has
  restored Valid — flipping the thread back to Invalid; `invalidate`
  has no live caller, so this is fixture-only. (d) Global reset does
  not reset `ftq_term_taken_no_target` (diagnostic counter only;
  the pairing residual is unaffected). (e) FTQCL comments still say
  "HW encoding: Invalid=0, Valid=1, Locked=2" (Locked is deleted)
  and refer to a head register that does not exist; the
  `get_oldest_bpu_anchor` method docstring still asserts the retired
  type-0 resteer squash-anchor law against FTQ §4.8 / delta §1.2
  (the function itself matches §4.8; the file header correctly says
  the role is retired). (f) Drain status is computed but not
  transmitted when Decode selects no thread (`_drain_fetch_queues`
  returns without sending a beat); Decode also has the
  `get_fd_tid_not_empty` query interface, limiting impact.
  (g) Fetch §3.8 live priorities run 1, 2, 3, 3a, 4, 5, 6, 8 with 7
  struck through; the deletion is documented but live priorities
  were not renumbered. (h) Peek port naming/types differ across
  specs (`ftq_peek_entry`/`FetchTarget` vs
  `ftq_peek_peek`/`FTQHeadEntry`) with no stated equivalence.
  (i) Fetch §3.13's `isDrained` parenthetical "(or in a drain stall
  with drain set)" is redundant since §3.13 itself sets
  drain-stalled threads to `Idle`, and it requires
  `icacheLinkedBuf` all Free although Discarded entries legitimately
  wait for responses; who calls `isDrained()` is unstated.
  (j) A faulted head response does not set `IcacheAccessComplete`
  in the CL (the fault path returns before the head check), against
  §3.2's no-fault-exception pseudo-code; no walk impact was found,
  so this is a status-reporting divergence. (k) Deferred-fault
  delivery sets the seal but not `TrapPending` in the CL, against
  §3.9's pseudo-code; the seal alone blocks further assembly and
  the fault DynInst still flows to Commit, so no failure mode was
  identified — reconcile the divergence. (l) The delta header claims
  self-containment for its changes, yet `term_kind`/`term_slot`
  semantics rest on ADR-0052 D16, the demote law on BPU v2 §1.8 step
  4b, member ownership on BAC §0.2, and several laws on CONTEXT.md
  entries; the delta §1.1 `slot_size` row even cites bare
  "§0.2(1)/(2)" with no file qualifier, although the delta itself
  has no §0.2. (m) FTQ §5.4 cursor in Invalid is listed as "n/a"
  while §3.4/§5.1 allow entries to exist in Invalid awaiting squash;
  cursor behaviour in Invalid is never stated. (n) Delta §1.1's
  claim that `window_base` is carried "so Fetch needs no `FT_SIZE`"
  is overstated: Fetch still aligns to, requests, and sizes by
  `FT_SIZE`. (o) Fetch §2.6's "Squash is the ONLY path that destroys
  these entries" overstates the ledger law, since the fill's pair
  pop frees the ledger head every cycle, unless "destroys" means
  whole-chain invalidation — a distinction the spec never defines.

---

## 4. CL-vs-spec fidelity verdict (per mechanism)

### FTQ

| Mechanism (spec cite) | CL | Verdict |
|---|---|---|
| Insert verbatim + immutable entry (FTQ §4.1, delta §1.4/§1.5) | `_make_ftq_entry`, `sm_write_entry` | match (2-port caveat R-11) |
| Positional unconditional pop, name reporter only (FTQ §4.3) | `pop_head` + `pop_name_mismatch` (`pop_name != 0` guard unstated) | match |
| Pop suppression on same-cycle squash (FTQ §5.2 T4) | `ftq_pops_suppressed` | match |
| Squash/reset whole-thread + cursor re-seat (FTQ §4.4/§4.10) | `up_ftq_sm` Phase 2 + `sm_peek_reset` | match |
| Three cursor seat states incl. PARKED (FTQ §1.2/§3.3) | `storage_manager_cl.py` `_state_peek_parked` + append re-seat + pop-move rule | match |
| Oldest / covering anchor walks (FTQ §4.8/§4.8a) | `get_oldest_bpu_anchor`, `bb_idx_covering_pc` (exclusive end, None never coerced) | match in function; docstring stale (R-24e) |
| By-`bb_idx` lookup deleted (FTQ §2.2/§4.9, delta §1.2) | `get_by_bb_idx_ifc` raises | match |
| Pairing counters / residuals (FTQ §2.3/§4.3/§7) | `get_perf`; `ftq_pairing_residual = inserts − pops − cleared − live` exactly | partial — `fill_pop_residual` needs Fetch's `ab_fills` and its owning block is not named in the FTQ spec |
| Squash-flush record (FTQ §4.8a oblique clause) | `up_ftq_sm` Phase 2 bitmask + sequence; read by BPU v2 CL | spec missing (R-09) |
| Deleted: `read_head`, `clear_head_history`, `bpu_history_valid`, head register, pop response, `read_stall` | absent from FTQCL | match to FTQ spec; contradicted by delta text (R-03) and FTQ §5.4's own `readHead()` row (R-15) |
| Computed properties `inRange/isExitInst/hasExceeded` (FTQ §3.1) | none | spec-wrong, no CL counterpart (R-04) |
| Queries `isFull/isEmpty/isReady/isHeadReady/numFree/size` (FTQ §4.9) | committed-state reads | match on formulas; timing wording partial (R-23) |

### Fetch

| Mechanism (spec cite) | CL | Verdict |
|---|---|---|
| Presentation handshake, allocate+request+consume in one cycle (Fetch §3.10, ADR D15) | `_request_next_ft`, `_peek_ft_stamp` | match |
| Held/refused icache request, persistent slot, `pt_icache_req_blocked` veto (Fetch §1.5 #129, §3.10) | `up_dispatch` Step 7, `_clear_held_icache_req` | match (rearm ordering unstated, R-21) |
| Ledger 2-phase, `txn_id` = index, response marks own entry (Fetch §2.6, ADR D9/D9.1) | `_icache_buf_allocate`, `_icache_buf_write_response`, `_process_cache_completion` | match (single-thread; SMT caveat R-12) |
| Fill is the only pop; pair pop at fill (Fetch §2.6, ADR D13r3/D14r3) | `_load_stage_at` → `_release_head` | match |
| Two-slot case table, at most one fill (Fetch §2.6, ADR D14) | `_service_stages`, `_copy_stage` | partial — E\|V precedence unstated (R-20) |
| Assembly pointer / seating / translate (Fetch §2.1/§3.1/§3.3, ADR D16) | `_ensure_ab0`, `_start_slot`, shift translate, `do_squash` un-seat | match |
| Straddle from AB1, successor's facts (Fetch §3.3, delta §2.1) | `_fetch` straddle arm, `_complete_straddle` | partial — mid-window successor refused, no spec law (R-13) |
| Exit-scoped prediction pair (Fetch §3.5 prose, delta §2.1) | `build_inst` pair law + attach facts | match in code; spec pseudo-code stale (R-06) |
| Fault seal, surfacing + deferred delivery (Fetch §3.9, ADR D17) | `_ensure_ab0` seal check + counter, `do_squash` clears | match, except IALIGN path (R-01) |
| Squash: both stages E, pointer un-seated, seal cleared, queue flushed, ledger Discarded + re-arm (Fetch §3.8, §2.6) | `do_squash`, `_icache_buf_squash`, `up_dispatch` | match |
| Held-request abandonment (Fetch §1.5) | `_clear_held_icache_req`, `abandon_unsent_icache_entry` | partial — top-slot off-by-one (R-02) |
| Drain stall (Fetch §3.13) | absent (deleted 2026-10-01) | spec stale (R-10) |
| `isDrained()` (Fetch §3.13) | `fetch_cl.is_drained`, `per_thread.is_drained` | partial — queue + fault only (R-10/R-13) |
| Thread selection / SMT (Fetch §3.11, §2.4) | `get_fetching_thread` | partial — RoundRobin only, no data gate (R-13) |
| Sequence numbers / fetch tick (Fetch §1.4/§3.5/§6.5) | drain-time assignment, tick always 0 | partial / missing (R-13) |
| FetchQueue drain to Decode, pull model (Fetch §3.6) | `_drain_fetch_queues`, `decode_drain_sel` | match, except status beat not sent when no thread selected (R-24f) |
| Deleted Fetch→BAC resteer, cached head, FtqWait, Blocked, merge/carry | no producer / no head fields / no such states | match |
| Interrupt handling (Fetch §3.12) | `up_dispatch` Step 3, interrupt→TrapPending arm | partial — stalls via repeated TrapPending, no explicit clearInterrupt gate in the Priority-3a release (not verified against a trace) |

---

## 5. Hardware friendliness and functional correctness — verdicts

**Hardware friendliness — good on structure, weak on staging.**
- CAM use is genuinely minimal: FTQ lookups are positional (chain
  head, cursor seat, FIFO head); `get_by_bb_idx` raises; `bb_idx` is
  never a key. Ledger response matching is a bounded linear scan
  over ≤8 entries in `_icache_buf_find_by_txn_id`, and since `txn_id`
  is the entry index it could be a direct index — the scan is
  wasteful, not associative. The O(count) anchor walks are correctly
  documented as walks and are off the throughput path.
- No double-pop / double-spend in the single-thread core:
  `_service_stages` asserts fill exclusivity; `_copy_stage` empties
  its source, so one target never sits in two slots; a same-cycle
  squash suppresses the pop; the requester allocates, requests, and
  consumes the presentation atomically or not at all (ADR D15).
- Squash and discard are the designed escapes: `_icache_buf_squash`
  frees `DataValid` entries immediately and marks `Allocated` ones
  `Discarded` to drain on their responses; the PARKED cursor state
  prevents re-claiming a target the ledger already backs; the
  deferred-fault arm runs while sealed, so a held fault can still
  leave. Straddle discipline is wait-not-guess: `_complete_straddle`
  refuses unless AB1's stamp and base match the key exactly, and
  emits nothing half-formed when there is no queue room.
- Weaknesses are staging and budgeting, not structure: see R-14
  (request-path critical path with no registered/pipelined
  alternative, FIFO-head-only fill unbudgeted against 10–40+ cycle
  miss latency, anchor walks with no cycle/area statement), plus
  the 4-bit `term_slot` sentinel (R-05), which is the one encoding
  defect that would break a wire-level implementation as written,
  and SMT arbitration through single slots with no stated arbiter
  (R-12).

**Functional correctness — sound in the single-thread core, with one HIGH hole and SMT-only hazards.**
- The single-thread invariants checked hold: positional pop at fill
  only, pair-pop pairing, PARKED/seated cursor discipline,
  Discarded-drain, squash-suppressed pops, and the fault seal's
  delivery arm.
- The exceptions are R-01 (IALIGN fault re-emission, the one
  unconditional correctness violation found), R-02 (permanent
  top-slot leak under a narrow but real condition), and the
  SMT-conditional R-12, which is not live at the default
  `MaxThreads = 1` but is real if SMT is enabled. The LOW items are
  spec staleness and predicate narrowness, not live single-thread
  failures.
- Overall: not sign-off-ready until R-01 is fixed and R-02 is fixed
  or bounded; the SMT items must be ruled before any SMT claim.

---

## 6. Recommended actions (priority order)

1. **R-01** — seal + `TrapPending` on the IALIGN fault DynInst in
   `per_thread_fetch_cl.py::_fetch`; state the seal (and the advance
   amount) in Fetch §3.3's pseudo-code so §3.3 and §3.9 agree.
2. **R-02** — `abandon_unsent_icache_entry`: `>=` → `>`; add a pin
   for the top-slot squash case.
3. **R-03/R-04/R-08** — retire or mark DELETED the delta's
   `clear_head_history` / head re-push / head-timing text; delete or
   re-cut FTQ §3.1's computed-properties table; rewrite delta §5.2
   to the positional `is_exit` form.
4. **R-06** — rewrite Fetch §3.5's `buildInst` pseudo-code to the
   pair law and the v2 attach facts.
5. **R-05** — resolve the `term_slot` `-1`/4-bit contradiction
   (prefer deleting the sentinel).
6. **R-10** — mark the drain-stall mechanism DELETED in the Fetch
   spec (or restore it); reconcile `isDrained()` to the §3.13
   checklist or narrow the checklist to what the CL implements.
7. **R-09/R-11** — add the FTQ squash-flush record function
   statement and a proper interface; document the second FTQ insert
   port, its arbiter, and the refused-insert behaviour; state
   whether FTQ-full gating is per-thread or global (and that
   `rdy()` is the gate under SMT).
8. **R-12** — rule SMT: supported (guard responses by tid, add
   per-thread pop buffering or explicit pop arbitration, state the
   shared-depth quota) or single-thread-only (state it in the spec).
9. **R-13** — mark unimplemented SMT policies and the data gate, or
   implement them; fix seqnum assignment point + reset value and
   populate `fd_inst_fetch_tick`; rule the mid-window straddle
   shape in or out.
10. **R-14/R-15/R-24** — record the RTL staging expectation for the
    request path and the cycle/area statement for anchor walks;
    renumber sections; correct ADR-0052 D9.3 and the ADR-0052 header;
    sweep the stale parameter tables (FTQ §6, Fetch §7) and the
    stale docstrings/comments, including the `get_oldest_bpu_anchor`
    docstring.

## 7. What could NOT be verified (static read only)

- Cycle-level behaviour of the SMT pop-loss claim (R-12), the
  priority-order edge cases in `_check_signals_and_update` (R1/R1-EXT
  deferrals reordering spec §3.8's table in same-cycle squash+trap
  combinations), the fault-head `IcacheAccessComplete` gap, and the
  drain-status gap: judged by code reading, not by a run.
- Reachability of the mid-window straddle successor (R-13): whether
  BAC's FT generation can present one — BAC FT formation is outside
  this slice.
- Downstream effect of a surfaced fault carrying `pred_taken`
  (R-17): whether Decode's Case 1 control-miss check exempts fault
  DynInsts — Decode is outside this slice.
- Whether any consumer depends on the full Fetch §3.13
  `isDrained()` checklist, on Fetch's `TrapPending` status after
  deferred delivery, or on `is_drained()` at all: consumers are
  outside this slice.
- Whether both FTQ insert pending slots can be occupied in the same
  cycle under pymtl scheduling (R-11): the code path allows it,
  execution was not proven.
- Whether any test pins the behaviours in R-02, R-13 (seqnum/tick),
  or R-24: test files were not in this slice.
- Whether citations to BAC §0.2, BPU v2 §1.8 step 4b / §2.1,
  CONTEXT.md, Frontend §2.2 and BAC A-1 are accurate, since those
  files were outside this slice's source list and their laws are not
  restated in the FTQ/Fetch specs.
- Any throughput claim under real memory-system behaviour: no
  simulation was run, so R-14's miss-latency analysis is analytic
  (depth 8 vs latency 10–40+ at 1 fill/cycle), and the I-cache's
  outstanding capacity — which Fetch §2.6 says the PDB depth
  "matches" — was not in the primary sources for this slice.
- Liveness under a memory system that drops a response or never
  asserts `icache_req_ready`: the specs assume responses arrive and
  held requests are eventually accepted; no timeout or re-request
  exists, so a dropped response would stall the FIFO head
  permanently. That assumption is unstated, not disproven.
- ADR-0052 I4/I5/I6 open items: the ADR header lists them as open,
  but the later D13–D17 decisions appear to land much of that work;
  which, if any, items remain genuinely open could not be reconciled
  from the header alone.

*Review performed from spec, ADR and CL sources only, as described in
Method above; no other review report under `docs/reviews/` was opened
by the slice reviewers for this review.*

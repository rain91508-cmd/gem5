# FTQ / Fetch — Spec + CL Consolidated Review (2026-10-28)

**Scope (one consolidated, independent review — no other reviewer's report was read):**
- Specs: `block_spec_cl/FTQ_Block_Spec.md`, `block_spec_cl/Fetch_Block_Spec.md`,
  `block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` (delta), with ADR-0052 (D1–D17),
  ADR-0051 and ADR-0053 read as decision context.
- CL: `pymtl3/o3/ftq_cl.py`, `pymtl3/o3/fetch_cl.py`, `pymtl3/o3/per_thread_fetch_cl.py`,
  with `storage_manager_cl.py` (cursor seat states) and `params.py` checked where the
  boundary matters.

**Review dimensions:** (1) spec consistency / clarity / self-containment / coherence;
(2) hardware friendliness (CAM use, logic-level balance, throughput & cycle latency)
and functional correctness; (3) CL-vs-spec fidelity and missing function statements.

**Severity:** HIGH = functional defect or spec law violated; MEDIUM = contradiction,
encoding gap, or live behavior with no spec statement; LOW = staleness/cleanup.

---

## 0. Executive summary

The core v2/ADR-0052 design — fill-is-the-only-pop, the presentation handshake,
the three cursor seat states, the assembly-pointer seating law, the two-slot case
table, the fault seal, and the D15 pairing counters — is implemented in the CL
**point for point** and is internally coherent. The design is deliberately
CAM-free on every hot path and its throughput caps are measured, stated decisions.

One **HIGH** functional defect was found: the IALIGN misaligned-fetch fault path
emits a synchronous fault DynInst **without sealing the assembly** (and without
`TrapPending`), re-opening exactly the wrong-path-exception class ADR-0052 D17
exists to forbid. One **MEDIUM** off-by-one leaks a ledger slot in the #129
squash-while-holding path. The rest of the findings are contradictions and
staleness: duplicate section numbers, a `term_slot` width/sentinel encoding gap,
a v1-era `buildInst` pseudo-code that contradicts its own section prose, a
fully-specified drain-stall mechanism the CL deleted, and stale docstrings in
`ftq_cl.py` that contradict both the spec and the verified BAC behavior.

---

## 1. Spec quality — consistency, clarity, self-containment, coherence

### S1 [MEDIUM] Duplicate and missing section numbers
- `FTQ_Block_Spec.md` has **two §2.3** ("Squash Recovery Flow" and "Back-Pressure
  Flow"); the delta has **two §1.5** ("Insert-path additions" / "What is NOT
  changed"); FTQ §4.5 jumps to §4.8 (no §4.6/§4.7). Cross-references of the form
  "§2.3"/"§4.8" are used throughout all three specs and the CL docstrings, so the
  collisions are actively ambiguous. Renumber.

### S2 [MEDIUM] `term_slot` width vs `-1` sentinel — encoding contradiction
- FTQ §1.1 and delta §1.1 declare `ftq_term_slot` as **4 bits** with "`-1` = no
  boundary". A 4-bit field has 16 values (0..15 = the window's 2B slots); `-1`
  collides with slot 15 on the wire. The CL carries `term_slot: int = -1` as an
  out-of-band default (`ftq_cl.py` FTQEntry; `per_thread_fetch_cl.py`
  `FetchTargetStamp`) and `build_inst` special-cases it
  (`is_exit = stamp_term_slot >= 0 and ...`), so the sentinel is live in the model
  but not expressible in the stated width.
- Deeper coherence point: delta §1.1 itself says both end-of-FT laws land the last
  granule in `[0,15]`, so every producer-made FT has a real slot and `-1` is
  reachable only from fixture/deferred-fault paths (which per Fetch §3.9
  deliberately carry "no terminal"). Either widen to 5 bits, or retire `-1`
  entirely (a deferred fault can carry `term_kind=NO_TERMINAL` with an inert slot,
  and `is_exit` already gates on `term_kind`/slot together). See H2.

### S3 [MEDIUM] FTQ §3.1 computed-properties table is v1-era, self-flagged OPEN, and dead
- `inRange(addr) = startAddr ≤ addr ≤ endAddr` (inclusive), `isExitInst(addr)`,
  `hasExceeded(addr)` contradict the exclusive-end convention frozen everywhere
  else (`start_pc <= pc < end_pc`, FTQ §4.8a / D9.3c / D14) — the spec's own
  **OPEN** note admits this. Under ADR-0052 D16 the whole table is also **dead**:
  the assembly never tests an address against a range (positions only). Delete the
  table or re-cut it; an OPEN question parked in a normative table is a coherence
  defect, not a placeholder.

### S4 [MEDIUM] Fetch §3.5 `buildInst` pseudo-code contradicts its own prose
- The prose (and delta §2.1 / D16) states the prediction-record law: `{pred_taken,
  pred_pc}` is ONE pair — a predicted-taken exit carries `pred_target`, anything
  else carries the sequential fall-through, and the prediction is exit-scoped
  (`key_slot >= term_slot`). The pseudo-code in the same section still writes
  `inst.predPC = next_pc` unconditionally, omits the exit test, and omits the v2
  attach facts (`slot`, `is_member`). The CL implements the **prose** correctly
  (`per_thread_fetch_cl.py` `build_inst`: `pred_pc = stamp_pred_target` iff
  `pred_taken`, `is_exit = slot >= stamp_term_slot`). A reader implementing the
  pseudo-code reproduces exactly the "taken prediction with fall-through target"
  defect the plan-set ruling removed. This is the staleness class `IMPORTANT.md`
  calls out as the spec-first rule's raison d'être — fix the pseudo-code.

### S5 [MEDIUM] Stale live-looking statements inside updated specs
- FTQ §5.4 "State-Dependent Behavior" still lists a working `readHead()` row
  ("returns the chain front…") although §4.2 records ReadHead as **DELETED**
  (task #109).
- FTQ §2.1's BAC→FTQ flow diagram still lists `taken` among the carried fields;
  `branch_taken` was folded into `term_kind` (D16).
- FTQ §5.3's `ftq_squash + peek_reset` row mixes the FTQ's immediate
  `sm_peek_reset` (§4.4 pseudo-code, `ftq_cl.py` up_ftq_sm Phase 2) with Fetch's
  **standing** re-arm (`_state_peek_rearm`); the interaction is covered only by one
  sentence in Fetch §3.10 ("re-seat is idempotent per thread"). Add a pointer.

### S6 [MEDIUM] Fetch §3.13 drain stall fully specified but nonexistent in the CL
- §1.10 (`stalls_drain`), §3.13 (whole section), §3.8 priority 5, §6.3's
  `Running → Idle (drain stall)` arm and §3.13's `isDrained()` checklist all
  describe a live drain-stall mechanism. The CL removed it 2026-10-01:
  `StallFlags` carries only `decode` with the removal note, and the priority chain
  has "(pt_stalls_drain gate removed — flag was always False)". Mark §3.13 and its
  satellites DELETED the way `FtqWait` is, or restore the mechanism. Today the
  spec over-specifies by a whole function.

### S7 [MEDIUM] Missing function statement: the FTQ squash-flush record (F-72.1)
- `ftq_cl.py` maintains `_state_sq_flush_bits/_sq_flush_seq` (up_ftq_sm Phase 2):
  on `ftq_squash`, the FTQ walks the chain and records the **distinct `bb_idx`
  bitmask** of every discarded entry plus a per-tid event sequence, so the BPU can
  pair this flush with the history truncation of the same squash. FTQ §4.8a refers
  to it obliquely ("the covering row and **the flush set** cannot disagree") but
  **no section of the FTQ spec defines the flush set, the bitmask, or the sequence
  pairing**. Add the function statement (trigger, payload, consumer, and the
  `bb_idx is None` skip rule).

### S8 [LOW] Self-containment nits
- "the **A-3 sentinel**" (FTQ §1.1) is never defined in these three specs (it is a
  BAC/BPU-v2 construct). Define or link.
- The delta claims it is "self-contained for those changes" but `term_kind`/
  `term_slot` semantics rest on ADR-0052 D16 and the demote law on BPU v2 §1.8
  step 4b. Acceptable under the project's spec+ADR convention, but the delta
  should restate the two-field terminal law where it introduces the fields.

### S9 [LOW] Parameter / reset-table staleness
- FTQ §6 `maxFTPerCycle = 4` — the v2 bound is 1 (BAC v2 emits ≤1 FT/cycle); only a
  parenthetical says so. Fetch §7 still lists `fetchToBacDelay` (the leg is
  deleted, §1.7). Fetch §6.5 resets `instSeqNum` to **0** while the CL resets the
  counter to **1** ("starts at 1 per spec") — the spec says 0; pick one.
- FTQ §1.5b says `reset_state` is "Processed in @update_ff via
  `_pending_reset_state`"; the CL consumes it in `up_ftq_sm` (@update_once).

### S10 [LOW] `NoGoodAddr` has no stated entry condition
- Fetch §6.2/6.3 define the state and its exit (squash) but nothing in either spec
  or the CL ever enters it (no writer found). Unlike `FtqWait`, it is not marked
  deleted/reachable-only-by-fixture. State its provenance or retire it.

### S11 [LOW] ADR-0052 D9.3 vs FTQ §2.3 on memory latency
- ADR-0052 D9.3 claims "memory latency does **not** propagate into FTQ
  occupancy"; FTQ §2.3 claims it **does** (an entry whose bytes never land never
  frees). The FTQ spec's statement matches the CL and D13/D14 ("under fill-pop, an
  entry that can never be filled can never be freed"; `_load_stage_at` refuses
  non-`DataValid` heads) — the ADR sentence is the outlier and should be corrected
  there so the record stops disagreeing with the spec.

---

## 2. Hardware friendliness and functional correctness

### Positives (verified, not assumed)
- **CAM-free hot paths.** Response matching is `txn_id = ledger index` (direct
  index; the CL's `_icache_buf_find_by_txn_id` is an N-way compare, N ≤ 8);
  D15 deleted the only by-name lookup (`_icache_buf_names_ft`); `bb_idx` is never
  a key (`get_by_bb_idx_ifc` raises); pops and cursor moves are positional. No
  associative structure on the request, delivery, fill or release paths.
- **The D14 case table is implemented exactly** (`_service_stages`), including
  the exclusivity assert, the documented `E|V` precedence for the unreachable
  entry state, `C` as a combinational per-cycle flag, and `_copy_stage` emptying
  its source (one target in two slots would double-spend a paid pop).
- **Seating law (D16) verified line-by-line**: fill of `AB0` seats at
  `_start_slot(ft)` with the window-base equality assert; straddle seats at the
  successor's second granule and the shift **translates** (never re-seats) an
  entered position; squash/reset un-seat.
- **Pairing is counted, not inferred (D15)**: FTQ `get_perf()` and Fetch
  `get_perf()` expose `ftq_pairing_residual`, `pdb_pairing_residual`,
  `fill_pop_residual` (parent), `peek_consumes == pdb_allocs == icache_requests`,
  `ftq_pops_dropped`, `ftq_term_taken_no_target` (want-0), `stage_unstamped`,
  `pair_pop_undelivered` — the spec's functional laws are falsifiable at runtime.
- **Throughput caps are stated decisions** (D5: 1 FT/cycle consumption;
  1 request/cycle/thread; 1 fill/cycle; FTQSize=8 from the sizing formula; PDB
  depth derived from `FetchLookaheadBytes/FtSize`), and the straddle's ≥1-cycle
  cost is classified and filed (#124/#127) rather than hidden.
- **#129 persistent request hold** matches Fetch §1.5's blockquote including
  `pt_icache_req_blocked`, the per-thread clear, and
  `abandon_unsent_icache_entry` (but see H3).

### H1 [HIGH] IALIGN misaligned-fetch fault does not seal the assembly (D17 law violated)
- `per_thread_fetch_cl.py` `_fetch`, the IALIGN block (`(current_pc & 3) == 2 and
  pt_misa_c == 0`): builds the fault DynInst, advances the pointer by **4 bytes**,
  breaks — with **no `_pending_assembly_sealed = True` and no `TrapPending`**.
  Compare `_surface_faulted_line("surfaced")`, which sets both.
- Fetch §3.9 states the law absolutely: "the cycle that **surfaces** a fault
  DynInst … **seals the thread** … only a squash un-seals", precisely so the walk
  cannot "emit a fresh fault DynInst per window per cycle — wrong-path exceptions
  younger than the parked fault". The IALIGN path re-opens exactly that class: a
  2-mod-4 PC advanced by 4 lands on another 2-mod-4 PC, so absent a squash the
  walk emits one synchronous fault DynInst **per cycle** until Commit redirects.
  Reachability is transient (the FUPool branch-target fault squashes soon) but the
  law is absolute and this is the pre-D17 behavior class.
- Spec side: Fetch §3.3's pseudo-code for this case also omits the seal and does
  not say how far "advance the pointer past it" advances — **internal spec
  inconsistency** (§3.3 vs §3.9). Fix: seal (and set `TrapPending`) in the CL, and
  state the seal in §3.3's snippet.

### H2 [MEDIUM] `term_slot` HW encoding (see S2)
- A 4-bit wire cannot express the documented `-1`. For RTL either widen, or delete
  the sentinel (`term_kind` already carries terminal-ness; `NO_TERMINAL` implies
  the window-edge slot by the end-of-FT laws) and drop the
  `stamp_term_slot >= 0` guard in `build_inst`.

### H3 [MEDIUM] `abandon_unsent_icache_entry` off-by-one — permanent slot leak
- `per_thread_fetch_cl.py`: the guard is `if idx <= 0 or idx >=
  s._cfg_num_icache_entries: return`. Valid ledger indices are
  `1.._cfg_num_icache_entries` (free list chain `1→2→…→entries→0`), so the **top
  slot is rejected** and never freed. The entry was never sent, so no response
  will ever drain it → it leaks until `reset_stage`. This is precisely the leak
  the function exists to prevent (Fetch §1.5: "no response will ever drain it, so
  leaving it `Discarded` would leak the slot"). Compare `_icache_buf_write_response`,
  which correctly uses `idx > s._cfg_num_icache_entries`. Fix: `>` not `>=`.
  Bounded exposure (needs a refusing I-cache port + a squash holding a request at
  the top slot), but it is a real violation of the stated law.

### H4 [MEDIUM] Logic-level balance: the one-cycle request path has no staging plan
- FTQ §9.1 names the critical path honestly (chain read → stamp build → allocate →
  raise, all in one cycle, D15), and the end-of-cycle fill simultaneously does a
  ledger read + free + an FTQ pop request. As a protocol this is clean, but the
  spec gives **no HW realization expectation**: the peek is "0-cycle from
  committed SM state" (an SRAM read inside the same cycle as allocation and
  request formation). For RTL this path will need a registered peek read or a
  replicated head register *in the SM* (not a cached head view in Fetch — that is
  the D13 prohibition) with a matching one-cycle credit in the handshake. State
  the expected pipelining, or state the accepted frequency cost. Everything else
  is well staged: F0/F1 walk, F2 slot motion, one request slot, one fill.
- The O(count) combinational walks (`get_oldest_bpu_anchor`,
  `bb_idx_covering_pc`, the squash-flush walk) are correctly documented as walks
  and are off the throughput path (BAC's decode-anchor rung-2 and squash only);
  note in the spec that RTL realizes them multi-cycle or with comparator trees.

### H5 [LOW–MEDIUM] Latent multi-thread hazard in response delivery (documented single-thread)
- `fetch_cl.py` `icache_resp_method` copies **one response into every thread's**
  pending buffer, and Step 3b delivers it to every thread's ledger
  (`_process_cache_completion`). With `txn_id = per-thread entry index`, a foreign
  response can match a same-numbered local entry once MaxThreads > 1. The CL is
  documented single-thread (`nextTxnId` note; `MaxThreads = 1`) and the spec's
  per-thread interface tables read as SMT-ready — the broadcast should be guarded
  by `icache_req_tid`/`resp` tid before this is ever run SMT.

### H6 [MEDIUM] Spec-mandated behavior missing from the CL (functional-statement gaps)
- **`hasEnoughData` / `selectThread` data gating** (Fetch §3.3): the CL has
  neither — `get_fetching_thread` selects on status alone ("Thread selection and
  data availability are separate concerns"), and the walk self-guards via
  `_ensure_ab0`/predecode/straddle. Correctness holds (the walk never emits past
  the window without the straddle), but the spec's `selectThread()` contract
  ("return INVALID if no thread has enough data") and the misa.C-dependent
  `minInstSize` remaining-bytes test have no counterpart. Either simplify the
  spec to the two-phase reality or add the gate.
- **IQCount / LSQCount SMT policies** (Fetch §2.4): only RoundRobin exists
  (`fetch_cl.py` class docstring: "RoundRobin SMT policy only"). Mark the others
  unimplemented.
- **`isDrained()`** (§3.13) requires all threads Idle, no `interruptPending`, and
  `icacheLinkedBuf` all-Free; the CL checks only fetchQueue emptiness +
  `fault_pending_valid`.
- **`fd_inst_fetch_tick`** (§1.4 "Set by Fetch") is built as `0` and never
  assigned anywhere — a dead field vs a spec-populated one.
- **Sequence numbers** (§3.5): the spec assigns `seq = instSeqNum++` at
  `buildInst`; the CL assigns at **drain to Decode** (`_drain_fetch_queues`). FIFO
  order per thread is preserved, but cross-thread numbering follows drain order,
  not creation order.

### H7 [LOW] FTQ insert: two ports, up to 2/cycle, vs "1 entry/cycle"
- FTQ §4.1 Timing says 1 entry/cycle and §1.1 documents only `bac_to_ftq`; the CL
  exposes an additional `insert` CalleeIfcCL and processes **both**
  `_pending_insert` and `_pending_bac_insert` in one `up_ftq_sm` pass
  (`cfg_max_write_entries_per_cycle=2`). With BAC v2 ≤1 FT/cycle only one is live,
  but the spec should document the second port (or the CL drop it) and the
  arbiter between the two pending slots.

### H8 [LOW] Misc code-comment staleness (documentation-only, but misleading)
- `ftq_cl.py` `get_oldest_bpu_anchor` docstring: "2026-09-23 (user ruling / F-73):
  **this IS the type-0 resteer's squash anchor** … falls back to
  `get_oldest_bpu_anchor`" — contradicts FTQ §4.8 ("MECHANISM KEPT, NO CONSUMER",
  "on absence it **fails** in `_anchor_or_fail`") and delta §1.2. Verified against
  `bac_v2_cl.py`: `bb_idx_covering_pc` is wired (`ftq_bb_idx_covering`),
  `_anchor_or_fail` **fails** (no oldest-row fallback), and `get_oldest_bpu_anchor`
  has **no model-side caller** (tests only). The **spec is right; the docstrings
  are stale** — and stale docstrings in a spec-first project are the exact trap
  `IMPORTANT.md` warns about. Same file: "HW encoding: Invalid=0, Valid=1,
  **Locked=2**" (Locked is deleted, FTQ §3.4).
- `fetch_cl.py` up_dispatch Step 7: "Pop FTQ head entry **after consuming its
  fetch target range**" — the pop is at the fill now (D13 ruling 3).

---

## 3. CL-vs-spec fidelity verdict (per mechanism)

| Mechanism (spec cite) | CL | Verdict |
|---|---|---|
| Insert verbatim + immutable entry (FTQ §4.1, delta §1.4/§1.5) | `_make_ftq_entry`, `sm_write_entry` | match (2-port caveat H7) |
| Positional unconditional pop, name reporter only (FTQ §4.3) | `pop_head` + `pop_name_mismatch` (`pop_name != 0` guard unstated in spec) | match |
| Pop suppression on same-cycle squash (FTQ §5.2 T4) | `ftq_pops_suppressed` | match |
| Squash/reset whole-thread + cursor re-seat (FTQ §4.4/§4.10) | up_ftq_sm Phase 2 + `sm_peek_reset` | match |
| Three cursor seat states incl. PARKED (FTQ §1.2/§3.3) | `storage_manager_cl.py` `_state_peek_parked` + append re-seat + pop-move rule | match |
| Presentation handshake D15 (Fetch §3.10) | `_request_next_ft`: blocked-first veto, re-arm standing request, allocate+request+consume atomic | match (arm-order nuance vs spec pseudo-code: the code's `pt_icache_req_blocked` return precedes the re-arm arms; spec's list has it later — benign because the re-arm stands, but state one order) |
| Ledger 2-phase, txn_id = index, response marks own entry (Fetch §2.6) | `_icache_buf_allocate` / `_icache_buf_write_response` | match |
| Fill is the only pop; both slots pop (Fetch §2.6, D14 rule 3) | `_load_stage_at` → `_release_head` + `pt_ftq_pop_req` | match |
| Two-slot case table (D14 rule 3) | `_service_stages` | match exactly |
| Assembly pointer / seating / translate (D16) | `_pending_ptr`, `_ensure_ab0`, `_start_slot`, shift translate | match |
| Straddle from `AB1`, successor's facts, positional trigger (delta §2.1) | `_complete_straddle` incl. #128 base check | match |
| Exit-scoped prediction pair (Fetch §3.5 prose, delta §2.1) | `build_inst` `is_exit`/`pred_taken`/`pred_pc` | match (spec pseudo-code stale, S4) |
| Fault seal (Fetch §3.9, D17) | window-fault surfacing + deferred delivery seal | **partial — IALIGN path missing (H1)** |
| #129 held request + abandon (Fetch §1.5) | persistent slot, `pt_icache_req_blocked`, `abandon_unsent_icache_entry` | match except off-by-one (H3) |
| D15 pairing counters/residuals | `FTQCL.get_perf`, `FetchCL.get_perf` | match |
| Drain stall (Fetch §3.13) | absent (deleted 2026-10-01) | **spec stale (S6)** |
| Squash-flush record (F-72.1) | `_state_sq_flush_bits/_seq` | **spec missing (S7)** |

---

## 4. Recommended actions (priority order)

1. **H1** — seal + `TrapPending` on the IALIGN fault DynInst in
   `per_thread_fetch_cl.py::_fetch`; state the seal (and the advance amount) in
   Fetch §3.3's pseudo-code so §3.3 and §3.9 agree.
2. **H3** — `abandon_unsent_icache_entry`: `>=` → `>`; add a pin for the
   top-slot squash case.
3. **S4** — rewrite Fetch §3.5's `buildInst` pseudo-code to the pair law and the
   v2 attach facts.
4. **S2/H2** — resolve the `term_slot` `-1`/4-bit contradiction (prefer deleting
   the sentinel).
5. **S6/S10** — mark the drain-stall mechanism and `NoGoodAddr` provenance in the
   Fetch spec; **S7** — add the FTQ squash-flush record function statement.
6. **H8** — refresh the stale `ftq_cl.py` docstrings to match FTQ §4.8 /
   delta §1.2 (the spec is authoritative); **S5** — purge the stale `readHead()`
   row, `taken` diagram field, and renumber sections (**S1**).
7. **H4/H5/H6/H7** — record the RTL staging expectation for the request path, the
   SMT response-tid guard, the unimplemented SMT policies / `hasEnoughData`
   divergence, the seqnum/tick field drift, and the second FTQ insert port.
8. **S11** — correct ADR-0052 D9.3's "memory latency does not propagate into FTQ
   occupancy" sentence to match D13/D14 and FTQ §2.3.

*Review performed entirely in the main agent; no other review report under
`docs/reviews/` was opened.*

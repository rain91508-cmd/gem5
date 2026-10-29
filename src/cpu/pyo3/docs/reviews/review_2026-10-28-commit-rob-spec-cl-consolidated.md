# Commit / ROB — Spec + CL Implementation Consolidated Review (2026-10-28)

**Scope:** `block_spec_cl/Commit_Block_Spec.md`, `block_spec_cl/ROB_Block_Spec.md`,
`pymtl3/o3/commit_cl.py`, `pymtl3/o3/rob_cl.py`, adjudicated against
`superpowers/o3_control/adr/0001–0010`, `superpowers/o3_control/CONTEXT.md`, and the
cross-area ADRs the specs cite (0034/0040/0042/0043/0046, ADR-0048 as referenced).

**Method:** one independent reviewer (main agent), full read of both specs and both CL
files (rob_cl.py 3181 lines, commit_cl.py 3926 lines). No other review report in
`docs/reviews/` was read. Four axes: (A) spec consistency/clarity/self-containment/
coherence, (B) hardware friendliness, (C) functional correctness, (D) spec↔CL match and
missing function statements.

**Verdict in one line:** the *mechanisms* are largely sound and well-argued (SRE cancel
test, FIP conservation, free-on-complete reclaim, position keys), but the two block specs
have drifted badly from the implementation and from each other: two sections contain
self-contradicting pseudocode, the entire multi-commit batch algorithm and the entire
G-38 `vsq_snap`/`lq_snap` emission are described nowhere / implemented nowhere
respectively, and there is at least one real resource-leak path (trap/interrupt head
retire). The specs are not currently a safe single source of truth.

Severity: **H** = correctness or spec-truth hazard, **M** = real gap, **L** = hygiene.

---

## 1. Spec quality — consistency, clarity, self-containment, coherence

### 1.1 Internal contradictions (H)

| # | Finding | Evidence |
|---|---------|----------|
| A1 | **ROB §3.6.1 Phase-2 pseudocode contradicts its own P7 amendment.** The pseudocode starts at `replay_walk_ptr[tid] = ckpt_slot_index[tid]` over `ckpt_seqNum < seqNum <= SQ`; the P7 (ADR 0010) amendment bullet in the *same section* says replay starts at the **oldest live entry (ROB head)** and explicitly forbids bounding the start by `_state_ckpt_alloc_no` (defect B2 — zero Phase-2 beats → `PHYS_REG_INVARIANT DOUBLE-ALLOC`). The CL implements the head start (`rob_cl.py:1273`). A reader following the pseudocode re-introduces B2. | ROB spec §3.6.1 vs its P7 bullet; `rob_cl.py:1252-1278` |
| A2 | **ROB §3.6.2 Phase-3 pseudocode contradicts the narrative and the CL.** The retained pseudocode stops at `entry.seqnum <= SQ` and marks every entry; the narrative (ADR 0046 SRE union + R5 + free-on-complete) and the CL (`rob_cl.py:1315-1509`, `1622-1713`) use a `reclaimed`-gated scan and *explicitly reject* the `<= SQ` stop test (CL comment: it "can spuriously report done … ring wrap, which strands the squashed entries"). Two mutually exclusive algorithms sit in one section. | ROB spec §3.6.2 bottom block |
| A3 | **Commit §3.10 FIP drain mandate contradicts ADR 0002 and the CL.** Spec: "A minimum reservation of `MaxDestRegs` ports per cycle is guaranteed for FIP drain when `fip_fifo[tid]` is non-empty." ADR 0002 decided strict priority with **no** reservation (CONTEXT.md says the imperative was "downgraded to advisory"), and the CL implements strict priority only (`commit_cl.py:2998-3065`). The spec text was never edited per ADR 0002's "Spec Changes Required". | Commit §3.10 vs ADR 0002 / `commit_cl.py:2998` |
| A4 | **Commit §2.4 "model limitation" is stale.** Spec says "the current CL model retires one entry per cycle (`commitWidth` is structurally 1)". The N-wide batch commit (plan-set 2026-09-26 Rev 3, HD-1…HD-8) is implemented (`commit_cl.py:2450-2866`; ROB head-batch export `rob_cl.py:859-875`). The note is now false and misleading. | Commit §2.4, §7; CONTEXT Known Gap #5 |
| A5 | **Commit §3.5 "clear canCommit on ROB head" is stale.** The CL deliberately removed the clear (`rob_clear_can_commit` unused in the live non-spec path; `commit_cl.py:2183-2189` "Fix 11": clearing prevents the WB re-assert and deadlocks). The spec pseudocode still mandates the clear. | Commit §3.5 vs `commit_cl.py:2183` |
| A6 | **Commit §3.11 interrupt semantics diverge with no ADR.** Spec gate = `all_threads_rob_empty_guard` (ROB+IQ+LSQ+skid empty; deviation alternative offered) and the pseudocode never retires anything. CL gate = only `rob_retire_count==0 && !iew_has_stores && !committed_stores` on the selected thread (`commit_cl.py:1964-1970`) and the CL **retires the interrupted head** (`commit_cl.py:2029-2037`) — a mechanism absent from the spec. | Commit §3.11 |
| A7 | **Commit §1.9 interrupt interface is a dead design.** Spec shows `int_controller_pending/get/clear` + `int_process` (FaultWidth objects). The impl redesigned this (plan-set 2026-08-25 G-A): `interrupt_in` carries a bare per-thread request bit and eligibility/cause-pick is computed core-side via `csr_read` (`commit_cl.py:506-537`, `3302-3353`). Spec not updated. | Commit §1.9 |
| A8 | **Commit §3.4 step 2 (`updateMiscRegs` at commit) vs impl policy.** CL comment (`commit_cl.py:2775-2782`) states CSR writes happen at writeback, not commit ("NOT needed at commit time in the CL architecture"). The spec still makes commit-time MiscReg update a functional step; CONTEXT Known Gap #6 calls it merely "not implemented". Either way spec and code disagree on *ownership*. | Commit §3.4 |
| A9 | **Trap-latency bookkeeping off-by-one vs §4.2's "authoritative" table.** Spec: cycle N+`trapLatency` sets `trapSquash`, N+`trapLatency`+1 drives the bus. CL: with `trapLatency>1` the countdown fires `trapSquash` at N+`trapLatency`+1 and the bus at N+`trapLatency`+2 (`commit_cl.py:981-989`); with the live default `trapLatency=1` (`params.py:296`) the fast path drives the bus at N+1. The spec never defines the decrement-boundary convention. | Commit §3.6/§4.2 |

### 1.2 Clarity / self-containment (M/L)

| # | Finding |
|---|---------|
| A10 (**M**) | **Not self-contained.** Load-bearing semantics live in cross-area records: the SRE cancel-test soundness argument ("zero margin, asserted") is deferred to ADR 0042; the squash emission contract to ADR 0043 §20 G-38/G-44/G-59/G-63; the resolve join to ADR-0048 §5/§6 + its 2026-09-29 amendment; SRE lifecycle to ADR 0034/0046. A reader with only the two block specs cannot verify §3.7 or the recovery walk. The specs should at least *summarize* the invariants they depend on. |
| A11 (**M**) | **Historical layers baked into live text.** ROB §3.6.2 keeps the entire deleted ledger record (R1–R7 disposition table, ~50 lines) and Commit keeps struck/superseded rows with *nested* SUPERSEDED annotations (§1.6 `nc_head_auth`, §2.1 notes). Traceable, but a fresh implementer must mentally delete half of §3.6.2 and parts of §1.6. Recommend moving superseded material to the ADRs and leaving one-line tombstones. |
| A12 (**L**) | **Stale code cross-refs.** Commit §3.2 cites `rob_cl.py:602, 1715` for the `squashed_only` guard (live: 998 / 2746); §1.2 cites `commit_rob_ifc.py:43, 237` (live: 44, 304). |
| A13 (**L**) | **CONTEXT.md staleness** (feeds the same drift): "Commit throughput: 1 instruction per cycle"; Known Gaps #2 (interrupt "idle"), #5 (multi-commit), #8 (PC hardcoded +4 — now `pc+inst_size`) all contradicted by the code; "Commit Arbitration Policies" still lists `OldestReady` (deleted per ADR 0008); the squash-priority list still contains `tcSquash`. |
| A14 (**L**) | Minor terminology drift: `noSquashFromTC` is "not a TC-squash suppressor" (spec §2.1) but the CL comment says "prevent TC squash during trap critical section" (`commit_cl.py:2285`); harmless since TC squash is out of scope, but it muddies the field's stated purpose. |

---

## 2. Hardware friendliness

| # | Severity | Finding |
|---|----------|---------|
| B1 | **M** | **`free_done` is a full-ROB combinational reduction on the recovery path.** Every walk cycle computes "no in-range ∧ ¬reclaimed entry anywhere" by scanning the whole live window (`rob_cl.py:1475-1509`, `1689-1713`), with per-entry `_alloc_no_of` (wrap-aware position derive) and `_in_sre_union` (up to `cfg_num_sres=4` position compares). In RTL that is `ROBSize × SREs` comparators + `ROBSize` modular subtracts in one cycle. The CL abandoned the cheap pointer-stop test because of ring-wrap spuriousness (see A2), but the spec never discusses the HW cost or offers alternatives (population counter of unreclaimed in-range entries, incremental walk with watermark, multi-cycle scan FSM). |
| B2 | **M** | **Bulk RenameMap commit = 16-deep intra-call forwarding ripple in one cycle.** Spec §1.3 documents "entry `i`'s `old_phys` includes intra-call forwarding across entries `0..i-1`" over `N_commit = commitWidth × MaxDestRegs = 16` slots — a 16-step read-modify-write chain inside `up_commit`'s single combinational phase, then its outputs feed the FreeList frees in the same cycle. This is the deepest logic cone in the commit stage; nothing in §4 discusses balancing it (staged old_phys return, narrower `commitWidth`, or registering the free list). |
| B3 | **M** | **Throughput caps are real but undocumented.** (a) The batch never spans a fetch-BB boundary (HD-4, `commit_cl.py:2543-2553`) so commit bandwidth ≤ BB length per cycle; (b) all head-time actions (fault trap, MCE, interrupt, non-spec release, squashed drain) serialize to one per cycle; (c) trap entry costs ≥2 cycles. These are sensible trade-offs but §4 gives no throughput model and §2.4's only "analysis" is the now-false 1-commit/cycle claim (A4). |
| B4 | **L→M** | **CAM story is better than the spec says, but the spec says the wrong thing.** `rob_find`, WB-update matching and reclaim-stamp application are all keyed on `rob_idx` in the CL (P1) — and `rob_idx` **is** the slot index, so each is a direct-index decode in HW, not a CAM. But ROB §3.3/§3.7 still specify seqnum CAMs ("0-cycle CAM latency", "direct index computation or CAM lookup"), and the identity-key property (why wrap-recycled slots read NOT-FOUND) is nowhere in the spec. The wide structures that *do* cost are B1's scans and the per-thread head_ready/valid OR reductions (small). Fixing the spec to state the direct-index contract would let RTL avoid CAMs entirely. |
| B5 | **OK** | Good HW instincts elsewhere: WB→commit = 1 cycle consciously chosen (ADR 0004); FIP is a small `2×SquashWidth×MaxDestRegs` ring + back-pressure (ADR 0002) instead of a `ROBSize×MaxDestRegs` buffer; `commit_stores`/`commit_loads` fire once per cycle with the batch tail's position (`commit_cl.py:2789-2818`); RR arbitration is O(MaxThreads); the seqnum-range compares were replaced by narrow `(gen, idx)` positions (P7/P8) with explicit half-range asserts (F1/F2). |
| B6 | **L** | Logic-level note for RTL derivation: `up_commit` chains head read → batch stop classification → bulk rmap call → FL frees → bc bus in one CL cycle ("Combinational cascade within cycle", §4.1). At `commitWidth=8` a realistic RTL needs a pipeline stage between head export and the rmap/FL write; the spec asserts simultaneity without a staging contract. |

---

## 3. Functional correctness

| # | Severity | Finding |
|---|----------|---------|
| C1 | **H** | **Trap/interrupt head retire leaks destination physical registers (and can orphan a store SQ entry).** The faulting head (`commit_cl.py:2416-2435`), the MCE head (`2143-2151`) and the interrupted head (`2029-2037`) are retired with `count=1` and **no** RenameMap update and **no** FreeList push. The trap squash boundary excludes the head (`sq_seqnum = head_sn − 1`, `prev=True` ⇒ `boundary_pos = pos(head)`), so the Phase-3 free walk never reclaims its `newPhysReg` either. One Int/FP phys reg is lost per taken trap whose head has a destination (e.g. faulting loads in rv64mi `ma_*`) — free-list depletion on trap-heavy runs. Additionally, retiring an **un-executed** store at the interrupt-take leaves its SQ entry alive but never committed and never squashed. Neither behavior is spec'd (Commit §3.6 says only "Mark head completed … return false"). |
| C2 | **H/M** | **ADR 0043 §20 G-49 trap-entry destination commit is not implemented.** Commit §3.6 carries the ruling (faulting dest commits its partial via the RenameMap arch update before the trap squash, so resume's `old_vd` reads it). The CL retires the faulting head with no `commit_set_req` at all (`commit_cl.py:2416-2435`). As spec'd, the vector-resume guarantee cannot hold. (C1's leak is the same root: the head's dest accounting is simply absent.) |
| C3 | **M** | **SMT>1: only one `rob_squash` request is dispatched per cycle.** The squash dispatch loop `break`s after the first squash-active thread (`commit_cl.py:1730-1799`); `ROBSquashReq` is single-`tid`. Two threads squashing the same cycle ⇒ the second's request is silently dropped while its `bc_*` are still driven ⇒ its ROB never walks ⇒ permanent `ROBSquashing`. Masked by `MaxThreads=1` (`params.py:30`), like the unimplemented Dynamic-policy insert arbitration (CONTEXT item 1). The spec's per-thread interface tables imply per-thread squash capability; the single-request serialization is nowhere stated. |
| C4 | **M/L** | **`up_rob` mirror-loop indentation bug** (`rob_cl.py:1882-1908`): the per-thread `_next_*` mirrors (`done_squashing`, `squash_it`, walk ptrs/in-progress, `ckpt_*`, `ckpt_gen`, `entries_changed`) are inside `for _cs in range(P.MaxCheckpoints)` and write `[_tid]` with the *leaked* loop variable (last thread), `MaxCheckpoints` times. Threads `0..N-2` never get their mirrors. Benign today (ROBCL is Pure Pending-Process — `up_rob_ff` mutates `_state_*` directly and reads none of these `_next_*`), but it violates the R17 mirror discipline and is a landmine for any Next-State refactor or SMT enablement. |
| C5 | **L** | **`_pending_free_walk` tuple-shape drift** (`rob_cl.py:1757-1766`): the idle path writes 8 elements while every other path writes 9 (index 8 = `SQ_pos`); the early-out path (`1175-1176`) writes 5. `up_rob_ff` reads only `[0..2]` of the free walk today, so nothing breaks — fragile. |
| C6 | **L** | **Batch debug arrays rebuilt per iteration** (`commit_cl.py:2580-2582`): `_rmap_seq/_rmap_pc` are re-allocated inside the batch loop, so only the last entry's seq/pc survive to the env-gated free prints (`2654-2655`). Diagnostic-only. |
| C7 | **L** | **Preview/actual retire duplication.** `_rob_retire_method` computes `count_actual` combinationally on pre-update state; `up_rob_ff` step 7 re-runs the same loop after steps 1.5 (reclaim stamps) and 5 (WB updates). The two can diverge in-edge cases (e.g. a stamp applied at 1.5 lets the ff drain an entry the preview counted as blocked). Harmless for the squashed-only drain (no accounting) but two copies of a load-bearing loop is a maintenance hazard; and per A9 the multi-cycle trap path is lightly tested (`trapLatency=1` is the shipped default). |
| C8 | **OK** | **SRE cancel test is exactly as spec'd** (`commit_cl.py:1325-1412`): `sre_id` mandatory (hard error, no seqnum fallback), single indexed 4:1 lookup, `state==SQUASHING ∧ req_pos > boundary_pos` reject, and the retired seqnum verdict kept as an always-on raising checker that `RuntimeError`s on disagreement. Matches Commit §3.7 and ADR 0042. |
| C9 | **OK** | **Squashed-head bulk drain guard** (never consume a non-squashed entry; intra-`@update_ff` WB race called out) implemented in both the preview and the ff (`rob_cl.py:994-1011`, `2740-2757`) — matches §3.2 step 6. The `reclaimed` gate (6j) layered on top is correct (see D-8 for the spec gap). |
| C10 | **OK** | **FIP conservation** asserted exactly at the two real discard sites (write-port cap `commit_cl.py:3017-3025`, drain cap `3041-3056`, push overflow `3104-3121`) and the ring is carried (never cleared) across superseding squashes — matches §3.10 M-C. |
| C11 | **OK** | RR + inline backfill matches ADR 0008 (no age compare, no seqnum read; pointer advances past every examined Running thread; fallback keeps head-time actions alive). IEW-batch truncation via `iew_batch_stop_seqnum` prevents committing past a same-cycle squash boundary (`commit_cl.py:2483-2514`) — a real hazard, correctly handled (but spec-missing, D-1). |

---

## 4. Spec ↔ CL match — missing function statements

### 4.1 Implemented in CL, missing from spec (spec must gain text)

| # | Severity | What |
|---|----------|------|
| D-1 | **H** | **The entire multi-normal-commit batch algorithm.** ROB N-wide head export (`head_batch_insts/valid`, `rob_cl.py:859-875`), batch walk with stop conditions HD-1…HD-8 (squashed / faulted / MCE / un-executed / ¬can_commit / no-BB-span / SerializeAfter-as-tail / IEW-squash truncation — `commit_cl.py:2450-2627`), one bulk `cmt_map_set_req` per cycle, batch-tail aggregation of `bc_done_seqnum`/PC/`committedStores`/`commit_stores`/`commit_loads`, the "every commit carries a `bb_idx`" precondition. None of this is in Commit §3.2/§3.4 or ROB §1.7. This is the single biggest spec hole. |
| D-2 | **H** | **`vsq_snap`/`lq_snap` + `rob_read_entry_*` are spec'd but NOT implemented.** Commit §1.2/§1.6/§2.1/§3.7 and ROB §1.6/§1.7/§2.2 make the G-38 squash-range emission (boundary entry's dispatch-time VSQ/LQ frontiers, `≥`/`>` selection via `ic_include_squash_inst`) load-bearing for the LSQ fan-out. Grep of `pymtl3/o3/`: zero occurrences of `vsq_snap`, `lq_snap`, `rob_read_entry`. Either the specs describe a mechanism the CL lacks (and the LSQ contract is unimplementable through the current interfaces), or the emission was routed elsewhere — nothing in the Commit/ROB CL says so. **Needs design clarification (grill).** |
| D-3 | **M** | **SRE-exhaustion insert stall** (`ack=False` when no IDLE SRE — `rob_cl.py:722-748`, ADR 0034). ROB §1.1 states only "de-asserted if the slot is not requested or the ROB is full". |
| D-4 | **M** | **Response/transport fields absent from ROB §1.2/§1.5/§1.7:** insert resp `sre_id`, `rob_idx`, `rob_alloc_no`; head resp `alloc_ptr/gen/alloc_count/max_entries/last_retired_alloc_no`, `done_squashing_per_thread`, `head_batch_*`; ckpt save req `rob_idx`/`alloc_no`/`ckpt_id`; ckpt restore req `rob_idx`/`rob_idx_prev`/`restore_ckpt_id` (ADR 0010 `(slot, prev)` boundary transport). Also the restore-time recompute of `ckpt_slot_index` (`rob_cl.py:2213-2257`) vs §2.1's "Set at checkpoint save time". |
| D-5 | **M** | **Shared per-thread fault slot (ADR 0040 §4 Mechanism 2)** — `_state_fault_info` (`rob_cl.py:384-434`, release at retire/squash `2463-2475`/`2763-2778`, head-read substitution `3039-3045`) changes `rob_head_inst.fault` semantics (head's fault = the oldest non-squashed faulted entry's when matched) and implements "younger fault never overwrites older". ROB §2/§3 know only a per-entry `fault` field. |
| D-6 | **M** | **Commit-side machinery with no spec text:** head-time trap dict generator `_build_head_trap_dict` (mcause/mepc/mtval/mtval2/mtinst, mstatus MPP/MPIE/MIE RMW, medeleg/mideleg delegation, vectored mtvec/stvec `_redirect`) and `_compute_eligible_interrupt` (mip&mie&delegation gating, cause priority); ports `csr_read`, `trap_write`, `nonSpecInstReady`, `commit_stores`, `commit_loads`, `violation_ack`, `rob_peek`, `rob_sre_query`; state `trap_pc`, `cmt_simple_bb_idx`, `trap_retire_sent`, `rr_ptr`/`selected_thread`. Commit §3.6 says only "`cpu_trap(tid, fault)` to update ISA state" and §2.1 has no `trap_pc` row. |
| D-7 | **M/L** | **Resolve-join / stale-drop (ADR-0048 §5/§6 + amendment):** §3.7.1 narrates the classification, but the `rob_peek` port (ROB §1.6/§1.7 absent), the `bc_resolve` output slot, `bc_bb_idx`/`bc_commit_bb_idx`, `bc_trap_squash`, `bc_rename_squash_rob_idx/instr_rob_idx/boundary_prev/pos/tail_pos`, `bc_rob_alloc_count/max_entries/alloc_ptr/gen/last_retired` (P7/P8 window exports) are all missing from Commit §1.6's bus tables. |
| D-8 | **L/M** | Smaller un-spec'd mechanisms: the `reclaimed` gate on the squashed-only drain (6j, `rob_cl.py:1006-1011`); Phase-2 skip of already-squashed entries (`rob_cl.py:1341-1349`); `bc_thread_exiting` riding `ROBSquashReq` instead of the standalone ROB §1.6 input row; `rob_squash_rob_idx`/`boundary_prev` on `ROBSquashReq` (spec §1.6 lists only `rob_squash_seqnum`); perf counters (`perf_loads/lr/stores/sc`, `perf_squashes`). |

### 4.2 Spec'd but not implemented / stale in CL direction

| # | Severity | What |
|---|----------|------|
| D-9 | **H** | The G-38 emission (D-2 above) — spec's biggest "implemented" claim with no code. |
| D-10 | **M** | `bc_serialize_after_active` — spec §3.2 step 5 says assert it; CL never drives it (`_next_bc_serialize_after_active` stays False; the live signal is the undocumented `bc_serialize_after_squash` level). CONTEXT Known Gap #10 records this, but the spec still reads as functional. |
| D-11 | **M** | `bc_strictly_ordered_load[MaxThreads]` (spec §1.6) — not populated anywhere in the CL (CONTEXT Known Gap #26). `bc_strictly_ordered` is driven, the load-replay payload is not. |
| D-12 | **M** | §3.4 step 7 `canHandleInterrupts = !isDelayedCommit()` — CL hardcodes `True` (`commit_cl.py:2773`). Step 8 `advancePC` — CL uses `pc + inst_size` (better than the old +4, still not a spec'd `advancePC`). `avoidQuiesceLiveLock` logic (§3.4 step 9 bullet 3) — state exists, never set, no logic (and it's not even in CONTEXT's gap list). `syscallRetryLatency` (§3.6) — single `trapLatency` only. Drain (§3.12) — `cpu_drain_req/resume` interface absent (CONTEXT #3). `startupStage()` broadcast (§8) — CL relies on per-cycle safe defaults instead (`bc_used_rob=0` vs spec's startup `=1`). |
| D-13 | **L** | Lookup keys: ROB §3.3/§3.7 specify seqnum-keyed WB-update matching and find; CL matches `(tid, rob_idx)` (P1). Commit §1.6 `bc_non_spec_seqnum` says "IQ uses it to look up `nonSpecInsts[seqnum]"`; CL puts `rob_idx` in the field (`commit_cl.py:2220-2236`, accessor note at 3897). Spec text needs the P1/P2 re-key. |
| D-14 | **L** | `bc_squash_inst` payload: spec §3.7 " `= rob_find_inst(tid, squashed_inst)` — set for every IEW squash" (a full `SquashInfoWidth` instruction); CL builds a thin `{seqnum, tid}` object and calls `rob_find` only for the bb_idx recovery on mispredict/violation paths (`commit_cl.py:1481-1484`). Payload shape differs. |

---

## 5. What is in good shape (for balance)

- **SRE cancel test** (Commit §3.7 ↔ `commit_cl.py:1325-1412`) — spec and code agree precisely, including the hard error on missing `sre_id` and the raising seqnum checker. The soundness argument is at least *cited* (ADR 0042).
- **Position-key migration (P7/P8/ADR 0010)** is coherently implemented across ROB (alloc counter, `_alloc_no_of`, boundary `(slot, prev)` derive, F1/F2 asserts) and Commit (`_p7_boundary_pos`, bc window exports), with the B2 defect documented in-code at the exact site.
- **FIP lifecycle** (small ring, strict priority, carry-across-squash, conservation asserts at the true discard sites) — matches §3.10's M-C revision and ADR 0002 (modulo A3's stale reservation sentence).
- **Squashed-head bulk drain** with the non-squashed-entry guard and the 6j `reclaimed` gate.
- **RR + inline backfill** arbitration per ADR 0008.
- **Empty-ROB fast path, walk abort/re-init, `cmt_fip_full` back-pressure** all present and consistent with ROB §3.6.

---

## 6. Recommended actions (priority order)

1. **Grill (design):** D-2 — is the G-38 `vsq_snap`/`lq_snap` emission still required (implement the ROB fields + `rob_read_entry_*` + Commit emission), or was it superseded outside these specs? Until answered, the Commit/ROB ↔ LSQ squash contract is unimplementable as written. Also C1/C2 — define the trap/interrupt head's register accounting (free the `newPhysReg` in the trap squash range, or commit the partial per G-49) and re-derive the interrupt-take guard (A6).
2. **Spec rewrite of §3.6.1/§3.6.2 pseudocode** to match the surviving narrative (head-start Phase 2; SRE-union + R5 + `reclaimed`-gated free-on-complete with the scan-based `free_done`) — A1/A2 are re-introduce-B2/stranding traps for the next implementer.
3. **Spec update for multi-commit** (D-1): add the batch algorithm to Commit §3.2/§3.4 and the head-batch export to ROB §1.7; delete the §2.4 "commitWidth is structurally 1" note (A4) and fix CONTEXT Known Gap #5.
4. **Edit pass for ADR-0002/0008 alignment:** FIP reservation sentence (A3), `clear canCommit` (A5), §1.9 interrupt interface (A7), §3.4 CSR ownership (A8), trap-latency convention (A9).
5. **Interface-table refresh** (D-4, D-7, D-13, D-14): add the P1/P7/P8/ADR-0034/0048 transport fields to ROB §1.2/§1.5/§1.6/§1.7 and Commit §1.6; add the fault slot (D-5) to ROB §2/§3.
6. **Code hygiene:** fix the `up_rob` mirror-loop indentation (C4), the `_pending_free_walk` tuple shapes (C5), the per-iteration `_rmap_seq` reset (C6); consider unifying the retire preview/ff loops (C7).
7. **HW notes for RTL derivation:** document the `free_done` reduction cost and options (B1), the bulk-rmap forwarding chain (B2), the one-BB-per-batch commit cap (B3), and state the `rob_idx`-is-slot direct-index contract to eliminate CAMs from the spec (B4).

*End of review.*

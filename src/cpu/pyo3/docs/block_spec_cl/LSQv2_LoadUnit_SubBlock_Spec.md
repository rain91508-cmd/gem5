# LSQv2_LoadUnit — the s0–s3 load pipeline — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (ports/sizes), §3.3–§3.4 (E2/E3 memoryType), §5 (memoryType authority), §3.5 (vector uop), §3.6 (TLBI)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W2/W3/W5/W6/W8/W11/W16
> **Consumes:** VLQ (`mark_committed`), RAR (`alloc_and_query`/`revoke`), RAW (`register`/`revoke`), LRQ (`enqueue`/`reissue_out`), PSQ (`forward_query` + frontiers), StoreSet (dependency mark, dispatch-time), MergeBuffer (vector flow data sink)
> **Behavioral reference:** XS `NewLoadUnit.scala` (XS spec §5.1–§5.4, §8.3)
> **v1 reference:** `LQCoreCL_SubBlock_Spec.md` §3.3 (the execution path this replaces)
> **Implementation:** `pymtl3/o3/lsq_v2/load_unit_cl.py`
> **ADRs carried:** ADR 0005 (two-fragment split), ADR 0015 (VIPT probe — consumed, not owned), ADR 0020/GAP-4B (strictly-ordered re-execution → `C_SO`/`C_ST`), ADR 0022 (req tag), ADR 0033 §10/§12 + Q13 (completion signals), ADR 0039 (FaultInfo), E2/E3 (memoryType slices)

The LoadUnit is the load execution pipeline: `LoadPorts` independent scalar instances (Block §2.3) plus the vector-flow path (`VLoadPorts`, flows issued by VectorLSQ at `FlowIssueRate`). Every pass runs four stages — arbitrate at **s0**, translate at **s1**, query at **s2**, decide at **s3** — and is *stateless per pass*: the v1 per-entry load FSM is gone; everything a pass needs rides its stage latches, and everything it decides lands exactly once in an external structure (writeback, LRQ, or a violation signal).

## 0. Inherited Frozen Decisions (no re-litigation)

- **Stage-map adjudication (normative):** RAR `alloc_and_query`, RAW `register`, and PSQ `forward_query` are **s2** calls; their responses are registered and consumed at **s3** (parent W3; PSQ §1.2/§4; RAR §1.2/§4). This supersedes the looser "s1 … + forward query" wording of spec-set card 9 and Block §6's scalar-load walk (editorial alignment is a cutover-gate item; the behavior is as stated here). Rationale: v2 forwarding is single-stage **PA-based** (PSQ §3.3) — no PA exists before the s1 translate result — and the s2→s3 pairing aligns the forward response with RAR's 2-cycle detect.
- **ADR 0005 (misaligned split):** two fragments, per-fragment translate, **one** VLQ entry per access (the fragments share `lq_idx`; the `is_frag1` tag distinguishes D-Cache responses, ADR 0022). The tail re-enters s0 at the **highest** priority (XS `unalignTail` — deadlock avoidance is load-bearing).
- **ADR 0015 (VIPT probe):** the probe channel and its mechanics belong to DTLBProbeCL (E2 addendum; plan-set R9). LoadUnit owns exactly two slices (Block §5.3): the **probe-skip decision** (`isCacheable == false` ⇒ zero `VAProbeReq`, the I3 check) and the `l1_hit` consumer for ADR 0033 §12 speculation.
- **ADR 0020 / GAP-4B:** strictly-ordered re-execution stays LSQ-owned; in v2 it is causes `C_SO` (wait ROB head) and `C_ST` (wait older-store drain), evaluated at the s2 ordering gate (§3.3). **The mark is uop-carried** (dispatch-time, v1 semantics); it is never derived from memoryType.
- **I11 (no Uncache queue) — adjudication:** NC/MMIO/device loads take the normal pipeline with probe-skip and replay through the LRQ on ordinary causes; **no MMIO ROB-head ordering, no bus side-effect modelling** (R9/I11, frozen). `C_SO`/`C_ST` therefore never gate a memoryType-classified access; they gate only uop-marked strictly-ordered / `aq`-class loads. This explicitly rejects the earlier "memoryType bit1 ⇒ C_SO→C_ST" sketch.
- **ADR 0022:** request tag `[is_sq:1][is_frag1:1][idx:N]`; D-Cache responses route by tag (W11).
- **ADR 0033 §10/§12 + Q13:** the LSQ owns the LDA completion/wakeup signals directly (§3.8).
- **ADR 0039:** faults are `FaultInfo` descriptors end-to-end.
- **E2/E3:** `memory_type` arrives on `translate_result` (E2); it rides `LoadToDCacheReq` (E3); Block §5 is the encoding authority.
- **I1 / V10:** vector flows are per-flow VLQ allocations and per-flow passes (§3.7); `VLoadPorts`/`FlowIssueRate` are Block §2 parameters.
- **LR/SC:** reservation registers live in StoreUnit; an LR completing with data calls `set_reservation` (§3.9) — ADR 0002 partitioning.
- **I5/I6:** ≤ 1 call per interface per cycle per pipeline instance; det=1.

## 1. Interfaces

Widths per Block §2 (`LQIdxW`, `SQIdxW`, `ReqTagW`, address widths). All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in the LoadUnit's `@update_once`; per-instance per-cycle call bounds are I5.

### 1.0 Stage contract (normative)

| Stage | Function (one pipeline instance, one pass) |
|---|---|
| **s0** | Source arbitration (table below); vaddr + byte-mask computation; alignment three-way (aligned / misaligned-head); `translate_req` issue (ADR 0022 tag); misaligned head marks tail-pending. |
| **s1** | `translate_result` (3-way: hit(`paddr, memory_type, l1_hit`) / fault(`FaultInfo`) / miss(`tlb_hint_id`) — the encoding is DTLBProbeCL's); classification consumed (Block §5); probe-skip asserted for `¬isCacheable`; fault latched (skips s2); `C_TM` latched on miss; tail (frag1) injected to s0 for a misaligned head whose s1 did not fault; TLBI-stale re-translate (§3.10). |
| **s2** | Ordering gate (`C_SO`/`C_ST`/`C_MA`, §3.3); gate-passed passes issue the query bundle — RAR `alloc_and_query`, RAW `register`, PSQ `forward_query` — and the D-Cache PA read; park-loop re-entry (§3.5). |
| **s3** | Responses: `forward_resp` (PSQ), RAR `resp`, tag-matched `LoadDCacheResp` (W11); the §3.4 decision table → exactly one fate: complete / park / replay-enqueue (W6); misaligned splice against the frag0 hold; ADR 0033 signals; VLQ `mark_committed` (W5). |

**s0 source arbitration (fixed priority, high → low; XS §5.2 reduced to the v2 source set):**

| Priority | Source | Interface |
|---|---|---|
| 1 | Misaligned tail (frag1) of this instance's in-flight head | internal (deadlock avoidance, ADR 0005) |
| 2 | LRQ re-issue | LRQ `reissue_out` (LRQ §1) |
| 3 | Vector flow issue | VectorLSQ flow bundle (VectorLSQ §1; `FlowIssueRate`) |
| 4 | New scalar load | `execute_load` (W2) |

Losing sources stay pending (never dropped); priority 1 is normative — a stalled tail with a holding head would deadlock the instance (XS rationale verbatim).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Bound | Semantics |
|---|---|---|---|---|
| `execute_load` | Issue router (W2) | load uop: `(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{valid, sq_idx, strict}, cluster_id, iq_local_id)` | 1 call / instance | New scalar load into s0 (row 4). `lq_idx`/`sq_snap` are the dispatch reservations (VLQ/VSQ §1). `ss_dep` = the StoreSet predicted dependency (dispatch `check_inst`, W1). |
| `vec_flow` | VectorLSQ (VectorLSQ §1) | the uop fields above + `vec_replay{elem_idx, mb_index, elem_idx_inside_vd, vec_active, mask}` (the `whole_chunk` bit is retired — Q-10 §8.4) | 1 call / instance | One vector flow into s0 (row 3). Per-flow `lq_idx` (I1). |
| `lrq_reissue` | LRQ `reissue_out` (LRQ §1) | the LRQ entry's uop + cause echo | 1 call / instance | Re-executing load into s0 (row 2). The cause echo is informational; the pass re-derives everything. |
| `tlbi_inv` | TLBI router (W16) | `(tid)` | 1 call | Mark in-flight passes stale (§3.10). |
| (redirect kill filter) | global redirect (W13 context) | flushed `rob_idx` set | — | Not a call: the kill filter reads the committed redirect register every pass (§3.4 row 1). |

### 1.2 CallerIfcCL outputs

| Port | Consumer (row) | Payload | Fired |
|---|---|---|---|
| `translate_req` | DTLBProbeCL (shared, v1 path) | `(tag=ADR 0022, vaddr, tid)` | s0; s1-stale re-issue (§3.10) |
| probe-skip decision | DTLBProbeCL (E3 / Block §5.3) | `(tag, skip)` | s1, with the classification — `skip = ¬isCacheable`; zero `VAProbeReq` observable for skipped accesses (I3 check) |
| `dcache_load_pa_req` | D-Cache (TB) | `LoadToDCacheReq(paddr, size, idx, is_frag1, memory_type)` (E3) | s2 issue; park-loop re-issue (§3.5) |
| RAR `alloc_and_query` / `revoke` | RAR (W3) | RAR §1 payloads | s2 / s3 |
| RAW `register` / `revoke` | RAW (W3) | RAW §1 payloads (no `data_valid` field — RAW §3.1 #3) | s2 / s3 |
| PSQ `forward_query` | PSQ (W3) | PSQ §1 payload | s2 (and park loops) |
| LRQ `enqueue` | LRQ (W6) | `(uop, cause, block_ref, tlb_hint_id, vec_replay)` | s3 — **exactly once per replaying pass** (§3.4, hard assert) |
| VLQ `mark_committed` | VLQ (W5) | `(tid, lq_idx, rob_idx)` | s3 of a completing **scalar** pass (once per `lq_idx` — the misaligned pair marks once, §3.6; vector flows never mark here, §3.7) |
| `violation_req` | parent (W8) | `(kind='rar_flush_after', payload=rob_idx+sre_id, target=own pc)` | s3, sticky until ack-or-kill (W9) |
| `lsq_execute_resp` | WriteBack | scalar `ldout` bundle (v1 surface, incl. `FaultInfo` on fault) | s3 completing scalar pass |
| vector `flow_data` | MergeBuffer (MergeBuffer §1.1) | `(mb_index, rob_idx, elem_idx_inside_vd, mask, data)` | s3 completing vector flow |
| vector `flow_fault` | MergeBuffer (MergeBuffer §1.1) | `(mb_index, rob_idx, elem_idx_inside_vd, fault_info)` | s3 faulting vector flow (V16) |
| `fu_early_complete` / `fu_real_complete` / `fu_nack` / `sb_setReg` | IQ / scoreboard (ADR 0033) | v1 payloads | §3.8 |
| `set_reservation` | StoreUnit | `(tid, paddr, size)` | s3 of an LR completing with data (§3.9) |
| `has_stale` | parent (W16) | bool per `tid` | combinational, every cycle (§3.10) |

### 1.3 Combinational reads (committed child state, via parent)

`rob_head` (C_SO gate), `sq_drain_ptr` (C_ST gate), `st_addr_ready_ptr` / `st_addr_ready_vec` (C_MA gate), `forward_resp.block_ref` echo (LRQ `block_ref` for `C_FF`/`C_SMF`), the committed redirect register (kill filter). Layer-1-legal reads only (committed state).

**Latency rationale:** s0→s1→s2→s3 are edge-separated (four stage registers) because each stage's outputs are full-structure reads (TLB result, CAM registrations, forward scan) whose consumers are next-stage decisions; the s2→s3 query/response pairing is the PSQ/RAR registered-response discipline (their §4s); the s3 decision is combinational over latched state + this cycle's responses so every external effect fires exactly once in one cycle.

## 2. Internal State

Per-thread per-pipeline-instance: `state_pipe[tid][inst] = { s0_l, s1_l, s2_l, s3_l, hold }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `s0_l` | invalid | s0 accept | uop + `vaddr` + `byte_mask` + misalign-head flag + tail-pending |
| `s1_l` | invalid | edge s0→s1 | + translate outcome `{kind: hit/fault/miss, paddr, memory_type, l1_hit, fault_info, tlb_hint_id}` + probe-skipped flag + `stale` (§3.10) |
| `s2_l` | invalid | edge s1→s2 | + ordering-gate verdicts `{c_so, c_st, c_ma}` + query bookkeeping `{rar_alloc_id, raw_alloc_id}` (None on Nack/skip) |
| `s3_l` | invalid | edge s2→s3 | + everything the decision table needs (§3.4 inputs) |
| `hold.frag0` | invalid | s3 of a completed misaligned head | `{data}` waiting for the tail's splice (XS s4 analog) |
| `hold.park` | invalid | s3 deciding park (§3.5) | the parked pass's full context incl. held `{rar_alloc_id, raw_alloc_id}` (it re-executes s2 internally; s1/s0 are not re-executed) |
| `early_fired` | False | s1 sets on `fu_early_complete`; s3 clears on `fu_nack`/real | ADR 0033 §12 bookkeeping — the Q13 compensation key |
| `stale` | False | `tlbi_inv` while translated-but-unresponded | §3.10 |

**Mutation discipline:** stage latches are written only by their producing stage at the pass edge; `hold.*` only by s3; no per-entry FSM exists (the v1 `state_lq` FSM is retired — LRQ §7): a pass carries everything it needs (the stateless-per-pass invariant).

## 3. Functionalities

### 3.1 s0 — arbitration, address, alignment, translate issue

1. Arbitrate per §1.0. On accept: compute `vaddr` from the uop's address operands (the AGU role, v1 parity), the byte mask from `size`, and the alignment three-way: aligned (single fragment) / misaligned head (crosses the 8 B bank — the ADR 0005 two-fragment split; covers page-crossing).
2. Issue `translate_req(tag, vaddr)` with the ADR 0022 tag (`is_sq=0`, `is_frag1` per fragment, `idx=lq_idx`).
3. Misaligned head: set tail-pending; the tail (frag1: next-bank vaddr, remaining mask) is injected at this instance's s0 the next cycle at priority 1 and re-translates independently (page-crossing correctness, ADR 0005).
4. Vector flow: same mechanics — every vector flow is an ordinary ≤ 8 B access under the Q-10 unified ≤64-bit-flow rule; a whole-chunk uop issues `VLENB/8` slice flows (VectorLSQ §3.4), each treated exactly like a scalar access (§3.7).

### 3.2 s1 — translate result, classify, probe-skip, fault/miss latch

1. `translate_result` arrives (3-way, E2): **hit** `(paddr, memory_type, l1_hit)` / **fault** `(FaultInfo, ADR 0039)` / **miss** `(tlb_hint_id)`.
2. Probe-skip: assert `skip = ¬isCacheable(memory_type)` to DTLBProbeCL (Block §5.3 slice; observable zero `VAProbeReq`, I3). `l1_hit` feeds §3.8 speculation only when not skipped.
3. Fault: latch; the pass skips all s2 work (no valid PA) and completes-with-exception at s3 (§3.4 row 2). A misaligned head's fault suppresses the tail injection (§3.6).
4. Miss: latch `C_TM` + `tlb_hint_id` (LRQ polls the walk id — LRQ §3.2); the pass skips s2 work and enqueues at s3.
5. TLBI-stale re-translate: §3.10.

### 3.3 s2 — the ordering gate and the query bundle

1. **Ordering gate (ADR 0020/GAP-4B; uop-marked only — never memoryType-derived, §0/I11):**
   - `strictly_ordered ∧ rob_idx ≠ rob_head` → verdict `C_SO` (v1 head-poll: the access must not touch memory until it is the oldest instruction);
   - else `aq_class ∧ ¬is_not_before(sq_drain_ptr, sq_snap)` → verdict `C_ST` (older stores not yet drained past this load's dispatch frontier);
   - else `ss_dep.valid` (StoreSet-predicted dependency) → verdict `C_MA` when the wait condition holds: **non-strict** — `¬(is_after(st_addr_ready_ptr, ss_dep.sq_idx) ∨ st_addr_ready_vec[ss_dep.sq_idx])` (the predicted store's address is not yet visible, so neither forwarding nor RAW could see it); **strict** (`ss_dep.strict`, StoreSetCL §3.5) — `¬is_not_before(st_addr_ready_ptr, sq_snap)` (wait for ALL older stores' addresses: the frontier must cover this load's whole dispatch snapshot). W14's `mdp_wakeup` event and the frontier polls wake either form (LRQ §3.2).
   A gate-hit pass issues **no** PA read and **skips the query bundle entirely** — no registrations, nothing to revoke: it never reads data this pass, so no violation can concern it; the re-execution re-registers (RAW §3.1/§4).
2. **Query bundle (gate-passed passes):** RAR `alloc_and_query`, RAW `register` (condition per RAW §3.1 #1), PSQ `forward_query` — one call each (I5), all keyed by the s1 PA. Nacks latch (`C_RAR` / `C_RAW`).
3. **PA read:** `dcache_load_pa_req` issued when the gate passes (cacheable or not — I11: the PA channel is the only data path for probe-skipped accesses; no ordering gate applies to them).
4. Park-loop: §3.5 (a parked pass re-executes s2 each cycle with a fresh forward query + PA-read attempt; registrations are **not** repeated).

### 3.4 s3 — the decision table (exactly one fate per pass)

Evaluated in priority order; the first matching row wins. Inputs: latched stage state + this cycle's `forward_resp` / RAR `resp` / tag-matched `LoadDCacheResp` (W11, ADR 0022).

| # | Condition | Fate |
|---|---|---|
| 1 | uop flushed by the committed redirect (kill filter) | **Drop silently**: no marks, no signals, no enqueues. Guarantees VLQ §3.2's "kills precede s3"; a same-cycle redirect loses to nothing. |
| 2 | latched fault (s1; incl. the frag-OR of §3.6) | **Complete with exception**: `lsq_execute_resp` with `fault_info`; `fu_real_complete` + `sb_setReg` (v1's translation-fault completion site, ADR 0033); VLQ `mark_committed`; no LRQ, no violation. Any RAR `resp` this cycle is dropped (no read happened). A **vector flow** fault instead delivers `flow_fault(mb_index, rob_idx, elem_idx_inside_vd, fault_info)` to the MergeBuffer (§3.7, V16) and nothing else (no `lsq_execute_resp`, no `mark_committed`, no LRQ). |
| 3 | any latched replay cause: `C_TM` (s1); `C_SO`/`C_ST`/`C_MA`/`C_RAR`/`C_RAW` (s2); `C_FF`/`C_SMF` from this cycle's `forward_resp` (`data_invalid → C_FF`; `incomplete ∨ cbo_blocked → C_SMF`, PSQ §3.3) | **Replay**: LRQ `enqueue` **exactly once** (arbitration below; `block_ref` from `forward_resp.block_ref` for `C_FF`/`C_SMF`); revoke this pass's RAR/RAW entries (incl. held park entries, §3.5); `fu_nack` iff `early_fired`; no marks. Any RAR `resp` this cycle is dropped (the re-execution re-queries). |
| 4 | RAR `resp.violation` (this cycle's response; pass reached s3 without rows 1–3) | **Fire + continue**: assert `violation_req(rar_flush_after, payload=rob_idx+sre_id, target=own pc)` sticky until parent ack-or-kill (W8/W9); the RAR entry is NOT revoked (frees by `deq_not_block`, RAR §3.3). Then, independently: data available → complete per row 6 (the older load's result is architecturally newer-and-correct — RAR §3.4); not available → park per row 5 (the fire already happened; it is not re-fired on exit). |
| 5 | data needed from the D-Cache not yet arrived (forward `miss`; PA read issued or retried; no tag-matched resp this cycle) | **Park** (§3.5): hold at s3; `fu_nack` iff `early_fired`. Not an LRQ cause. |
| 6 | data available | **Complete**: source select `forward hit data > cbo_zero (zeros) > D-Cache resp data` (v2's reduced XS §5.3 source list); splice if misaligned (§3.6); scalar → `lsq_execute_resp` / vector flow bytes → MergeBuffer channel (§3.7); scalar `mark_committed`; `fu_real_complete` + `sb_setReg`; LR ⇒ `set_reservation` (§3.9). |

**Cause arbitration (row 3, when several latch):** `C_TM > C_SO > C_ST > C_MA > C_RAW > C_RAR > C_FF > C_SMF`. Earlier-stage and ordering causes first (the later conditions may vanish once ordering passes — re-execution re-evaluates everything); data-class causes last (most specific). Exactly one enqueue per replaying pass is a hard assert (a double-enqueue is a protocol bug).

**What is NOT here:** the RAW nuke — store-driven, asynchronous, naming an already-completed load via W7; a nuke landing on a pass still in this pipeline arrives through the redirect register and row 1. Same-cycle RAW-winner/RAR-loser at the parent is W9's arbitration; this block's `violation_req` simply stays sticky until ack-or-kill.

### 3.5 Park at s3 (the D-Cache wait — deliberate divergence)

A row-5 pass holds at s3 and re-executes **s2 only** each cycle: a fresh `forward_query` (a store that lands during the park can still forward — the fresh hit completes the load) and a fresh PA-read attempt until the TB accepts, then waiting for the tag-matched response. Registrations persist (NOT re-registered): the RAW entry must live across the whole park so that a landing older store nukes this stale-forwarded pass (RAW §3.1 #3); the RAR entry persists likewise. During a park the fresh `forward_resp` re-evaluates: `hit` → row 6; `miss` → keep parking; `data_invalid`/`incomplete`/`cbo_blocked` → leave park into row 3 (`C_FF`/`C_SMF`), revoking the held registrations. A landing RAW nuke arrives via the redirect (row 1). Structural cost: the parked instance blocks its s2→s3 handoff, so its s0/s1 stall behind it (one instance only; the other instances proceed).

Rationale (normative): (i) v1 waited in-entry for the D-Cache — park is the v1 wait semantic with the entry replaced by the stage hold; (ii) the 8-cause set has no D-Cache cause by design (LRQ §5); (iii) TB D-Cache latency is short and bounded, so the pipe-stall cost is small. **Fallback (recorded, not implemented):** a 9th cause `C_DM` + LRQ retry, converting park into replay — take it if parity work shows the stall dominating.

### 3.6 Misaligned two-fragment path (ADR 0005)

1. The head (frag0) passes s0–s3 normally; its tail is injected at s0 priority 1 the cycle after the head's s1 (§3.1) — the pair overlaps in the pipe one stage apart, re-translating independently (page-crossing).
2. The head's completing s3 latches `hold.frag0 = {data}` (the XS s4 analog) instead of writing back; if the head parks, the tail continues and holds at its own s3 stage register behind it (deterministic stall; no second hold slot).
3. The tail's s3 with `hold.frag0` valid: splice (shift-merge the two 8 B pieces per the bank offset — the ADR 0005 mechanics) → **one** completion for the shared `lq_idx`: single `mark_committed`, single writeback, single ADR 0033 set.
4. Fault merge (XS 异常取或): a head fault **or any s1-latched replay cause (`C_TM`)** at s1 suppresses the tail injection; a head fault completes with the head's FaultInfo. A tail fault with `hold.frag0` valid completes with the tail's FaultInfo (head data discarded).
5. Replay: the first-failing fragment's cause is enqueued (once, for the shared `lq_idx`); the whole pair re-executes on re-issue. (XS merges per-bit replay vectors; the single-cause reduction is §5.)
6. RAR/RAW: each fragment registers its own keys (the head+tail entry pair of RAR §3.5); revokes name both.
7. **Head replays after the tail was injected** (any row-3 cause decided at s3 — `C_SO`/`C_ST`/`C_MA`/`C_FF`/`C_SMF`): the tail pass is **dropped at its next stage boundary** — no enqueue, no marks, no signals (a tail hit would splice against no `hold.frag0`, and a tail replay would double-enqueue the shared `lq_idx`); the whole pair re-executes on re-issue (#5). The drop is an instance-internal signal from the head's s3 decision to the tail pass.

### 3.7 Vector flow pass (I1/V10)

One flow = one ordinary pass through §3.1–§3.5 with the `vec_flow` payload: per-flow `lq_idx` (its own VLQ entry, RAR registration, and — on replay — LRQ entry carrying `vec_replay`, LRQ §2). Completing flow bytes go to the MergeBuffer `flow_data` channel keyed by `(mb_index, rob_idx, elem_idx_inside_vd, mask)` — **not** to `lsq_execute_resp`; a faulting flow delivers `flow_fault` on the same keys (MergeBuffer §3.4, V16) and sets no completion marks anywhere. A vector flow's s3 does **not** call `mark_committed`: the per-entry VLQ completion mark for the whole uop's range is the MergeBuffer's `mark_range_committed` at whole-uop completion (W5, MergeBuffer §3 — per-uop atomicity, VLQ §3.2). The former `whole_chunk` special case is retired (Q-10 ruling, response §8.4): a whole-chunk uop is `VLENB/8` ordinary ≤ 8 B slice flows — no VLENB-sized access exists, and the §3.6 two-fragment machinery applies only to misaligned/page-crossing accesses as everywhere else. A **misaligned vector flow** (indexed modes) splits into two fragment passes exactly as the scalar path; its fragments merge per §3.6 — first-failing cause, one `flow_fault` **or** one spliced `flow_data` delivery per `(mb_index, rob_idx, elem_idx_inside_vd)` key, never two (F-61, response §8.5). `FlowIssueRate = 1` serializes a uop's flows at s0.

### 3.8 ADR 0033 §10/§12 signal discipline

- `fu_early_complete(cluster_id, iq_local_id, seqnum=0)`: fired at **s1** when the probe reports `l1_hit` (not skipped). Speculative wakeup; consumers issue against the predicted data arrival.
- `fu_nack`: fired at **s3** iff `early_fired` and the pass does NOT complete with data this cycle (park or replay). Undoes the speculation; never fired for probe-skipped passes (no early was fired — I11 accesses never speculate).
- `fu_real_complete` + `sb_setReg`: fired at **s3** of every final completion — data (row 6), forward hit, splice, and **fault** (row 2, v1's translation-fault completion site) — but NOT on replay (the operation is not complete; the IQ entry must survive to the re-execution's completion) and NOT on park (not final).
- **Q13 compensation:** a pass killed (row 1) with `early_fired ∧ ¬real_fired` fires a compensating `fu_real_complete` (no `sb_setReg` — no dest write on the squashed fast path) — exactly the v1 Q13 narrowing.

### 3.9 LR / AMO notes

- **LR** (`is_lr`): an ordinary pass; on a row-6 completion it additionally calls StoreUnit `set_reservation(tid, paddr, size)` (the reservation registers live there — §0). Replay/fault/park: no call. (SC is entirely store-side — StoreUnit spec.)
- **AMO load half** (`is_amo_half`): an ordinary pass, no special-casing here; the LQ+SQ pairing (ADR 0024 D3) is dispatch/StoreUnit machinery.
- Strictly-ordered / `aq` marks arrive on the uop (dispatch, v1 ADR 0020 classes); this block only consumes them (§3.3).

### 3.10 TLBI (W16; v1 ADR 0013/0020 re-homed)

On `tlbi_inv(tid)`: every in-flight pass of `tid` that already consumed a translate result (s1-latched and beyond) is marked `stale`; a stale pass re-issues `translate_req` from its current stage and waits for the fresh result before any further effect (eager re-translation; a stale PA is untrusted — the RAW TLB-miss analog). Passes not yet translated (s0) simply translate after the invalidation. A stale pass may not complete, enqueue, fire violations, or register. The fresh result clears the mark. `has_stale(tid)` = combinational OR over in-flight stale marks, exported to the parent's `tlbi_sync_comp` aggregation (W16).

## 4. Timing

| Operation | Latency |
|---|---|
| s0 accept → s1 (stage edge) | 1 cycle |
| `translate_req` (s0) → `translate_result` (s1) | 1 cycle (registered; v1's same-cycle surface is retired — §7) |
| s1 → s2 → s3 | 1 cycle each |
| RAR/RAW/PSQ s2 calls → registered responses | consumed at s3 (their §4s) |
| D-Cache: `dcache_load_pa_req` accept (s2 or park loop) → `LoadDCacheResp` | TB-bounded; consumed at the s3 that finds the tag match (W11) |
| s3 completing pass → `mark_committed` visible / writeback bundle | edge of the s3 cycle / same cycle |
| s3 replaying pass → LRQ entry live | edge of the s3 cycle (W6) |
| `violation_req` assert → parent ack | ≥ 1 cycle, sticky (W8/W9) |
| LRQ `reissue_out` → s0 re-entry | next cycle (arbitration row 2) |

**Minimum first-pass latency:** accept→complete = 4 cycles (s0…s3) when the D-Cache responds in the pass's first s3. **Intra-instance order (det=1):** the s3 decision evaluates rows 1→6 in order against latched state + this cycle's responses; external calls fire in the order: revokes (RAR/RAW) → LRQ enqueue → `violation_req` → `mark_committed`/writeback/ADR 0033 signals. The instance's `@update_once` reads only committed child state + its own pending buffers (Layer 1); stage edges commit at `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **No fast-replay loop** (XS §9.3): every retry goes through the LRQ — one path, deterministic (LRQ §5); the s3 stage never re-enters s0 directly except the misaligned tail.
- **No `MisalignBuffer`** (XS v3 parity): in-pipe two-fragment split with the s3 hold.
- **Misaligned replay-cause merge reduced:** first-failing fragment's cause (XS merges 13-bit vectors; the observable difference is which cause a double-failure reports — performance-only).
- **No data-source merge beyond §3.4 row 6** (XS §5.3's SQ > Uncache-bypass > Sbuffer > MSHR > TL-D > DCache reduces to forward > cbo_zero > D-Cache; I10/I11 remove the rest).
- **No MMIO ordering / side-effect modelling** (I11): device accesses never see `C_SO`/`C_ST`; the §3.3 gate reads uop marks only.
- **Park instead of a D-Cache replay cause** (§3.5 — recorded divergence with the `C_DM` fallback).
- **Park-window RAR staleness (accepted, recorded):** the RAR violation query runs at the first s2; a release+younger-load sequence landing entirely inside a park window is not re-queried (the TB injector is the only release producer in v2 — RAR §5; tests pin the accepted window). Fallback: re-query on park exit.
- **No bank/MSHR/WPU/prefetch modeling** (XS s0 sources 5/8 are closed in v2).
- **Probe mechanics out of scope** (DTLBProbeCL addendum): only the skip decision and `l1_hit` consumption live here.
- Out of scope: RAW nuke production (RAW §3.3), StoreSet prediction/training (StoreSetCL), LRQ scheduling (LRQ), vector flow generation (VectorLSQ), merge/uop completion (MergeBuffer), SC/reservation storage (StoreUnit).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LoadUnit/`

| File | Obligation |
|---|---|
| `test_stage_contract.py` | Accept→complete = 4 cycles on immediate D-Cache response; each stage's latch contents; I5 per-instance call bounds; det=1 repeatability. |
| `test_s0_arbitration.py` | Priority order tail > LRQ > vector > scalar (all pair orderings); losers persist; tail starvation impossible (head holding + tail injected same cycle → tail wins). |
| `test_decision_table.py` | Every §3.4 row driven to its fate; row-1 kill suppresses all effects (VLQ same-cycle-cancel); row priority on multi-condition passes (fault+violation → fault; C_FF+violation → replay). |
| `test_replay_causes.py` | Each of the 8 causes: latched at the right stage, exactly one LRQ enqueue (double-enqueue assert), arbitration order on pairs, registrations revoked, `fu_nack` iff early fired. |
| `test_forward_outcomes.py` | The PSQ §3.3 rule table mapped to fates: hit→complete (forwarded data), miss→D-Cache, data_invalid→C_FF, incomplete/cbo_blocked→C_SMF, cbo_zero→zeros, sc_failed not visible (PSQ §3.3). |
| `test_violation_rar.py` | Row 4: fire-then-complete (result preserved) and fire-then-park (no re-fire on exit); sticky req until ack; kill-drops-req; entry not revoked; scalar `mark_committed` fires. |
| `test_park.py` | Park entry/exit on a late response; s2 re-execution (a fresh forward query completes a store-landing-during-park); `data_invalid` during park → C_FF leave; RAW registration persists and a landing store nukes the parked pass (with RAW); instance blocking (s0 stalls) while the other instance proceeds. |
| `test_misaligned.py` | Two-fragment split: independent translates (a page-crossing pair), tail priority, splice correctness across bank offsets, head/tail fault merges, first-failing-cause replay, single `mark_committed`, head+tail RAR pair; head `C_TM` ⇒ tail injection suppressed (§3.6 #4); head s2-class replay ⇒ tail dropped at the next stage boundary with zero side-effects (§3.6 #7); head/tail D-Cache resp same-cycle routing (park-retry scenario). |
| `test_vector_flow.py` | Per-flow pass with `vec_replay` identity; bytes to the MergeBuffer channel (not `ldout`); NO flow-side `mark_committed`; whole-chunk uop = `VLENB/8` ordinary slice flows, no splice (Q-10 §8.4); misaligned indexed-element flow's two fragments merge per §3.7 (F-61); `FlowIssueRate` serialization. |
| `test_adr0033_signals.py` | early/nack/real/sb_setReg truth table across the §3.4 fates; probe-skipped passes never early/nack; Q13 compensation on kill-after-early (real without sb_setReg). |
| `test_probe_skip.py` | `¬isCacheable` ⇒ zero `VAProbeReq` on the probe channel + `memory_type` present on `LoadToDCacheReq` (I3/E3, with the TB responder). |
| `test_ordering_gate.py` | uop-marked strictly-ordered: no PA read before ROB head (the C_SO replay loop, then proceed); `aq_class`: C_ST until drain; `ss_dep`: C_MA until the predicted store is addr-ready; **memoryType-classified (device) accesses take NO gate** (the I11 pin). |
| `test_tlbi.py` | Stale marking of translated-unresponded passes, eager re-translate, effect suppression while stale, `has_stale` truth, s0 passes unaffected. |
| `test_lr_amo.py` | LR completion calls `set_reservation` once (and not on replay/park/fault); an AMO half passes normally. |

## 7. v1 Delta (what this retires)

- **Replaces `LQCoreCL_SubBlock_Spec.md` §3.3's whole execution path:** the per-entry FSM (`state_lq` valid/fsm/completed/stalled/`pending_producers`/`stalling_store_seq`) is gone; execution is four stage registers per pipeline instance, and every wait became either an LRQ cause (long waits: TLB, ordering, forward-data, queue space) or the s3 park (the short D-Cache wait, §3.5).
- **v1 `violation_check` full-LQ scan at store translate → RAW registration/CAM** (RAW §7); the load-side `older_stores_scanned` materialization is gone (RAW §7; VLQ §3.5 migration note).
- **v1 in-entry D-Cache retry + `fu_nack` re-issue loop → LRQ** (LRQ §7); the ADR 0033 signals are retained with the same fire sites (§3.8).
- **Translate staging:** v1's same-cycle translate request/response surface becomes s0-request / s1-registered-result (stage cleanliness; one extra cycle vs v1 on the first pass — recorded for parity).
- **Retired v1 load-entry state:** the LQ data-path entry itself (address/data/fault live per-pass in stage latches); `possible_load_violation` (RAW §7); snoop re-issue bookkeeping (RAR §7).
- **New:** the RAR/RAW register+revoke discipline, the ordering gate's LRQ causes, vector flow passes, park, the fire-then-complete/park RAR fate (v1 had no RAR).

## 8. Open Items

None.

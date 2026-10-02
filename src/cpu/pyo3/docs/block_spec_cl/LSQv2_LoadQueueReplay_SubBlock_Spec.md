# LSQv2_LoadQueueReplay (LRQ) — the retry scheduler — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3 (call discipline)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W6/W13/W14
> **Support library:** [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md) §1.1 (FreeList prealloc)
> **Behavioral reference:** XS `LoadQueueReplay.scala` (XS spec §7.4, §9.1–§9.2)
> **gem5 reference:** none (gem5 re-issues from the IQ; the dedicated retry queue is XiangShan's)
> **Implementation:** `pymtl3/o3/lsq_v2/load_queue_replay_cl.py`
> **ADRs carried:** ADR 0020 (LSQ-owns-re-execution — the strictly-ordered head-poll becomes cause `C_SO` here), GAP-4B

Loads fail for many reasons: the TLB missed, the forward source has no data yet, StoreSet said wait, the RAR/RAW table is full, a strictly-ordered access must wait for the head, the youngest covering store cannot fully cover. Retrying in-place inside the pipeline would either jam it or livelock. The LRQ is the **shelter + scheduler**: every load that cannot complete this pass enqueues (never back-pressured — I12), records **why** it is blocked and **what** it waits for, unblocks when the condition clears, and re-issues by priority — **data-class causes first, then the oldest**. One sentence: **record what each failed load waits for; when it clears, send the most valuable — data-ready, oldest — loads back through the pipeline.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **I12:** `enq.ready` is **always True**; overflow is an assertion error; `LRQSize == VLQSize` (Block §2.6) is the capacity argument (§3.6).
- **I11 / plan §0.2.3:** **no `C_UNCACHE`** — there is no Uncache queue in v2; NC/device loads complete through the normal PA path with probe-skip (Block §5).
- **V13 / I2:** `LRQSize = 120` parity (= `VLQSize`), 24 scaled (Block §2.2/§2.4); no local constants.
- **Cause set (locked, extends spec-set card 8 with the two causes other cards require):** `C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4, C_SO=5, C_RAR=6, C_RAW=7` (3 bits, one cause per entry — the LoadUnit arbitrates multi-cause at s3, XS `hasHigherPriorityCauses` role). `C_RAR` is required by RAR §3.5 (full Nack); `C_SMF` by PSQ §3 (incomplete forward coverage). D-Cache micro causes (`C_DM/C_DR/C_BC/C_NK/C_WF/C_MF`) do not exist in v2 — the TB-served D-Cache has no MSHR/bank/way microstructure (I10); the in-flight same-cycle nuke case is covered by RAW's window (RAW §5).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **Parent W6:** LoadUnit s3 → LRQ `enqueue`, always ready. **W13 (order 5):** squash frees flushed entries. **W14:** StoreSet LFST wakeup reaches `C_MA` waiters.
- **Vector (V7/V15):** `vecReplay` identity survives a replay and returns to the **same** merge-buffer slot.

## 1. Interfaces

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `enqueue` | LoadUnit s3 (W6) | `(tid, reqs: [(uop, cause, block_ref, tlb_hint_id?, vec_replay?)] ≤ LoadPorts)` | 1 call, **`rdy()` always True** | Three arrival kinds (§3.1): new load (allocate), replay-return-still-failing (reuse the same entry), replay-return-success (free it). |
| `squash_cancel` | Squash fan-out (W13, order 5) | `(tid, flushed_rob_idx_set)` | 1 call | Free flushed entries. |
| `mdp_wakeup` | StoreSetCL (W14) | `(tid, sq_idxs ≤ DependentBroadcastWidth)` | 1 call | Event wake for `C_MA` waiters on the named store positions (the XS `wakeupToLRQ` analog — §3.2's `C_MA` row). Spurious-benign by the §1.2 principle; the frontier poll remains the normative backstop. |

### 1.2 Status reads (polled every cycle; the blocking evaluation inputs)

| Read | Source | Consumed by cause |
|---|---|---|
| `st_addr_ready_ptr` | PSQ | `C_MA` (frontier passed the predicted store), `C_RAW` (second disjunct) |
| `st_data_ready_ptr` / `st_data_ready_vec` | PSQ | `C_FF` |
| `sq_drain_ptr` | PSQ | `C_SMF` (blocking store drained), `C_ST` (all older stores drained) |
| `rob_head` | Commit-side status (parent) | `C_SO` (the load is the oldest instruction) |
| `rar_full`, `ld_wb_ptr` | RAR / VLQ | `C_RAR` |
| `raw_full`, `st_addr_ready_ptr` | RAW / PSQ | `C_RAW` |
| `tlb_walk_done: id set` | DTLB-side status (parent-routed) | `C_TM` |

**Design principle (normative): every wake may be spurious.** A spurious wake costs exactly one re-issue round-trip (the load re-executes, fails again, re-enqueues with a fresh entry reuse) — never correctness. This is why the reads are simple statuses (no pulse-loss races, no wakeup-cancel scoreboard): a canceled store never advanced a committed frontier, and a stale `tlb_walk_done` bit at worst wakes one re-issue early.

### 1.3 Output (free internal interface, Block §3.6)

| Output | Payload | Per-cycle bound | Semantics |
|---|---|---|---|
| `reissue_out` | `(uop payload incl. `vec_replay`, `sched_index`)` | **1/cycle** (assumed decision, §5) | The selected candidate goes back to the issue router's load entry (W2 path) at LoadUnit s0. |

### 1.4 CallerIfcCL Outputs

None (the re-issue is internal; the LSQ's external completion ports are fired by LoadUnit/MergeBuffer, not here).

**Latency rationale:** enqueue is unconditionally ready because the alternative (back-pressure into s3) would stall a pipeline that by construction cannot wait (I12); the re-issue is a same-cycle output of the selection pass so the re-issued load enters LoadUnit s0 next cycle; blocking evaluation is a poll (reads of committed frontiers) so no wake event can be lost between cycles.

## 2. Internal State

Per-thread: `state_lrq[tid] = { entries, free_list }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | enqueue (new/reuse), squash, success-return | Entry occupied. |
| `entries[i].scheduled` | `False` | selection sets; replay-return clears | Selected and in flight — excluded from selection until it returns. |
| `entries[i].uop` | — | enqueue | The full re-issue payload: `rob_idx, lq_idx, sq_snap, pc, size, vaddr, byte_mask, tid, isvec`. |
| `entries[i].cause` | — | enqueue (rewritten on reuse) | One of the 8 causes (§0). Asserted one-hot at free (XS parity). |
| `entries[i].blocking` | per-cause initial (§3.2) | enqueue sets; the poll/event evaluation clears | Blocked entries are not selectable. **Set-only at enqueue, clear-only by wake** — no re-block (a canceled wake source never advanced a committed frontier, so there is nothing to re-block on). |
| `entries[i].block_ref` | — | enqueue | What it waits on: the store position (`C_FF/C_MA/C_SMF/C_ST`; `C_MA`-strict uses own `sq_snap`), nothing (`C_SO/C_TM` — self/rob-head), own `lq_idx` (`C_RAR`), own `sq_snap` (`C_RAW`). |
| `entries[i].tlb_hint_id` | — | enqueue (C_TM only) | The walk id to poll. |
| `entries[i].vec_replay` | — | enqueue | `{elem_idx, mb_index, elem_idx_inside_vd, vec_active, mask}` — the vector identity that must survive round-trips and return to the **same** merge-buffer slot (MergeBuffer §1). |
| `free_list` | full | LQSupport §1.1 (**prealloc**) | Slot allocator. |

**Mutation discipline:** `uop`/`cause`/`block_ref`/`vec_replay` are rewritten only on (re)enqueue; `blocking` transitions set→clear only; `scheduled` toggles selection↔return. One entry per load at all times (reuse, never a second slot — the no-double-enqueue assert).

## 3. Functionalities

### 3.1 Enqueue (LoadUnit s3; three arrival kinds)

1. **New load** (`need_rep`, no `sched_index`): allocate a FreeList slot, write all fields, `blocking` = the per-cause initial value (§3.2), `scheduled=False`. FreeList empty → **hard raise** (the I12 capacity argument says impossible, §3.6).
2. **Replay-return still failing** (`is_replay ∧ need_rep`): **reuse** `sched_index` — rewrite `uop/cause/block_ref/vec_replay`, re-evaluate `blocking` (fresh initial value against current statuses), clear `scheduled`. No second slot.
3. **Replay-return success** (`is_replay ∧ ¬need_rep`): free `sched_index`.

### 3.2 Blocking initial values and wake conditions (per cause; poll every cycle)

| Cause | Waits for | `blocking` initial | Wake (clear `blocking`) |
|---|---|---|---|
| `C_FF` | the youngest covering store's **data** | `True` unless `st_data_ready` already covers `block_ref` at enqueue | `is_after(st_data_ready_ptr, block_ref) ∨ st_data_ready_vec[block_ref] ∨ sq_empty` |
| `C_TM` | the DTLB walk | `True` unless `tlb_walk_done` already contains the id | `tlb_hint_id ∈ tlb_walk_done` |
| `C_MA` | the StoreSet-predicted store's **address** (W14); `block_ref` = that store's sq position (**strict** entries: the load's own `sq_snap`) | `True` unless the wake condition already holds | `is_after(st_addr_ready_ptr, block_ref) ∨ (¬strict ∨ st_addr_ready_vec[block_ref]) ∨ mdp_wakeup-hit ∨ sq_empty` — a **strict** entry (StoreSetCL §3.5) waits the whole older-store frontier; the event wake may be spurious (§1.2 principle) |
| `C_ST` | **all older stores drained** (memory ordering / `aq`-class) | `True` | `is_not_before(sq_drain_ptr, uop.sq_snap) ∨ sq_empty` |
| `C_SMF` | the blocking (un-fully-covering) store **drained** — PSQ §3 incomplete coverage; no multi-store merge in v2 | `True` | `is_not_before(sq_drain_ptr, block_ref)` |
| `C_SO` | strictly-ordered: the load is the **oldest instruction** (ADR 0020 head-wait) | `True` | `uop.rob_idx == rob_head` |
| `C_RAR` | RAR space, or become-oldest (RAR §3.5) | `True` | `¬rar_full ∨ ¬is_after(uop.lq_idx, ld_wb_ptr)` |
| `C_RAW` | RAW space, or blocking store addr-ready (RAW §3.4) | `True` | `¬raw_full ∨ is_not_before(st_addr_ready_ptr, uop.sq_snap)` |

The frontier comparisons are cyclic half-range (ADR 0042 discipline) over the SQ/VLQ monotone counters. `sq_empty` disjuncts: with no live store at all, nothing can be waited for.

### 3.3 Selection and re-issue (the two-level rule)

Candidates = `allocated ∧ ¬scheduled ∧ ¬blocking`. **Level 1 — cause class:** if any **data-class** candidate exists (`C_FF ∨ C_TM` — the re-issue is likely terminal: the data/translation is now available), only data-class candidates are eligible this cycle; otherwise all. **Level 2 — oldest:** within the eligible set, the smallest `lq_idx` in cyclic half-range order against `ld_wb_ptr` (program-order oldest — XS's `ldWbPtr` window then `AgeDetector`; the CL model is a single deterministic oldest-scan, det=1). The winner sets `scheduled` and appears on `reissue_out` this cycle; LoadUnit s0 accepts it next cycle. **Re-issue rate: 1/cycle** (assumed decision, architect-reversible — XS re-issues one per load pipeline, `LoadPorts`/cycle; raising the rate is a selection-loop knob, not a redesign; recorded in §5).

### 3.4 Return path

Every re-issued load terminates at LoadUnit s3 as exactly one of: **complete** (→ VLQ mark, LRQ free via kind 3), **fail-new-cause** (→ reuse via kind 2 — the cause may change, e.g. `C_FF` re-executed now fails `C_SMF`), or **squashed** (→ W13 frees). The `vec_replay` identity travels out on `reissue_out` and back on the next enqueue unchanged — the merge-buffer slot keyed by `mb_index` is only released by whole-uop completion (MergeBuffer §1), so a round-tripping flow always finds its slot.

### 3.5 Squash

W13 order 5: free entries whose `uop.rob_idx` is flushed. In-flight (`scheduled`) re-issues of squashed loads are killed at the LoadUnit (its pipeline flush discipline); a return from a squashed load is dropped at the enqueue (kind 2/3 with a flushed `rob_idx` → free, no rewrite).

### 3.6 Capacity and liveness (I12 — why always-ready is sound)

**Capacity:** every live LRQ entry maps to a distinct live VLQ entry (the load has not completed, so its VLQ reservation stands — VLQ §3.2/§3.3), and one LRQ entry per load at all times (§2 discipline). Hence `live(LRQ) ≤ live(VLQ) ≤ VLQSize == LRQSize`. Overflow ⇒ a protocol bug upstream ⇒ hard raise, never a NACK.

**Liveness (why no 2048-cycle special mode is needed — normative argument, per plan §0.2.3):** a livelock requires a cycle of waiting; every cause's wake is produced by an event **outside** the LRQ whose progress the LRQ cannot block: `C_FF/C_MA` by the older store's STA/STD execution (stores never wait on loads to execute); `C_ST/C_SMF` by post-commit drain (Commit retires stores independent of any younger load's replay state); `C_TM` by the DTLB walk (TB-served, unconditionally completes); `C_SO` by ROB-head advance (older instructions complete by induction — the head-of-ROB load is trivially unblocked); `C_RAR/C_RAW` by frontier advances plus the become-oldest disjunct (even at permanent fullness, the oldest waiter unblocks). No cause's producer waits on this queue, and selection is oldest-wins (no starvation among unblocked candidates), so every enqueued load eventually re-issues and eventually completes. XS's `specialMode` exists for hardware port-starvation paths (MSHR pressure, bank arbitration) that the CL model does not have.

## 4. Timing

| Operation | Latency |
|---|---|
| `enqueue` → selectable | next cycle (edge commit; the same-cycle initial-value check covers already-satisfied wakes) |
| wake (status change) → selectable | next cycle (poll in the next `@update_once`) |
| selection → `reissue_out` | same cycle; LoadUnit s0 accept at N+1 |
| replay round-trip (s0→s3 return) | LoadUnit pipeline latency (LoadUnit §4) |

**Intra-pass order (`@update_once`, det=1):** (1) `pending_squash_cancel` frees; (2) enqueue kinds 2/3 (returns) free/reuse; (3) blocking evaluation (poll §3.2's reads of committed frontiers); (4) selection → `reissue_out`, set `scheduled`; (5) enqueue kind 1 (new loads — after selection so a same-cycle new arrival cannot jump the queue); (6) `@update_ff`.

**Layer mapping:** intake Layer 1; evaluation/selection Layers 2–4; state Layer 5.

## 5. Simplifications and Explicitly Out of Scope

- **No cooldown/throttle** (XS `ColdDownCycles=16`, threshold 12): a hardware port-monopoly guard; the CL model has one re-issue port and oldest-wins fairness, so the guard has no object.
- **No `specialMode`** (XS 2048-cycle ROB-head anti-livelock): replaced by the §3.6 liveness argument.
- **No wakeup-cancel scoreboard** (XS `storeIssueScoreBoard` + `og0/og1/s0/s1Cancel` compare): v2 wakes poll **committed** frontiers — a canceled store never advanced one, so a false wake cannot happen by construction; residual spurious wakes are benign (§1.2 principle).
- **No banked organization** (XS banks entries `i % LoadPipelineWidth == port` per pipeline): the CL model is a single table with a deterministic oldest-scan; the 1/cycle re-issue rate is the conservative stand-in (assumed decision, §3.3).
- **No `C_UNCACHE/C_DM/C_DR/C_BC/C_NK/C_WF/C_MF`** (I11/I10 + RAW §5 coverage).
- **No fast-replay loop** (XS §9.3 s2-decided s3-fired pipeline preemption): all retries go through the LRQ — one path, deterministic, at a small latency cost that parity testing must note.
- Out of scope: cause arbitration among simultaneous failures (LoadUnit s3 owns it), the merge buffer (its spec), StoreSet wakeup production (StoreSetCL spec).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LoadQueueReplay/`

| File | Obligation |
|---|---|
| `test_enqueue_kinds.py` | New/reuse/free paths; **`rdy()` always True asserted under every stress**; reuse never allocates a second slot (no-double-enqueue); one-hot cause at free. |
| `test_cause_wake_matrix.py` | One case per cause: enqueue blocked → produce the wake (frontier advance / hint set / drain / head advance / space free) → selectable → re-issue; the become-oldest disjuncts (`C_RAR/C_RAW`) at permanent fullness; `sq_empty` disjuncts. |
| `test_priority.py` | Simultaneous unblocked data-class and non-data candidates → data-class wins; within a class, oldest `lq_idx` wins (cyclic order); a blocked-oldest does not block a younger unblocked (candidates only). |
| `test_vec_replay_identity.py` | A vector flow replaying twice: `vec_replay` fields bit-identical across round-trips; completion lands in the **same** `mb_index` slot (assert against MergeBuffer); `elem_idx_inside_vd` survives. |
| `test_spurious_wake.py` | A stale `tlb_walk_done` bit wakes a `C_TM` entry early → the re-issue fails → re-enqueue (reuse) with no state corruption; counter of spurious rounds. |
| `test_liveness_stress.py` | The adversarial mixes: every cause represented, oldest waiter of each class unblocks in finite cycles (bounded-cycle assert, no special mode); overflow never fires (fill to `LRQSize`, rely on I12 mapping). |
| `test_squash.py` | W13 order 5; in-flight `scheduled` re-issues of squashed loads never write back (LoadUnit kill); return-of-squashed frees without rewrite. |

## 7. v1 Delta (what this retires)

- **Replaces v1's in-entry polling + `fu_nack` retry path:** v1 kept failing loads resident in the LQ entry FSM (`stalled`, `pending_producers`, `stalling_store_seq` — LQCoreCL §2) and re-executed from the entry; v2 moves every retry into this queue with an explicit cause taxonomy, and the LQ data-path entry (v1 `state_lq` FSM) no longer exists (LoadUnit pipelines are stateless per pass).
- **ADR 0020 / GAP-4B (strictly-ordered head-poll)** becomes cause `C_SO` with the ROB-head wake — same semantics (LSQ-owns-re-execution), new home.
- **Retires v1's `reschedule_to_iq` remnants and IQ-coupled retry** (already removed in v1; recorded here so nothing resurrects it).
- **New:** the StoreSet LFST→`C_MA` coupling (W14) is first-class; the vector replay identity (v1 has no vector memory).

## 8. Open Items

None.

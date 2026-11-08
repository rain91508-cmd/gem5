# Comprehensive Independent Review of the LSQv2 Block & Sub-Block Specifications

- **Date:** 2026-11-06
- **Scope:** All 15 `LSQv2` specification files under `src/cpu/pyo3/docs/block_spec_cl/`:
  1. `LSQv2_Block_Spec.md` (747 lines)
  2. `LSQv2_LSQParentCL_SubBlock_Spec.md` (280 lines)
  3. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (296 lines)
  4. `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (279 lines)
  5. `LSQv2_StoreUnit_SubBlock_Spec.md` (230 lines)
  6. `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (201 lines)
  7. `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (219 lines)
  8. `LSQv2_LoadUnit_SubBlock_Spec.md` (234 lines)
  9. `LSQv2_MergeBuffer_SubBlock_Spec.md` (206 lines)
  10. `LSQv2_VectorLSQ_SubBlock_Spec.md` (267 lines)
  11. `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (144 lines)
  12. `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (161 lines)
  13. `LSQv2_StoreSetCL_SubBlock_Spec.md` (167 lines)
  14. `LSQv2_LQSupport_SubBlock_Spec.md` (153 lines)
  15. `LSQv2_TestbenchInjection_Spec.md` (113 lines)

---

## 1. Executive Summary & Overall Evaluation

The LSQv2 specification suite defines a highly ambitious, decoupled, SMT-capable (`NumThreads = 1..4`) out-of-order Load/Store Queue supporting RV64GC, RVV 1.0 vector memory operations, Zacas (`amocas.q`), Zalrsc (`lr`/`sc`), CMO/CBO, and TSO/RVWMO memory consistency. It replaces a unified store/load queue with:
- a virtual/physical store split (`VirtualStoreQueue` + free-list-backed `PhysicalStoreQueue` + `NonSpeculativeQueue` overbooking/promotion),
- a virtual/replay load split (`VirtualLoadQueue` + `LoadQueueReplay` + shared `LqPAddrModule` / `LqMaskModule` + `MergeBuffer`), and
- decoupled `LoadQueueRAR`, `LoadQueueRAW`, and `StoreSetCL` violation engines orchestrated by `LSQParentCL` across a 48-row write (`W`) table and a 12-row read (`R`) mesh.

### Evaluation Scorecard

| Dimension | Rating | Summary Assessment |
| :--- | :--- | :--- |
| **1. Functional Correctness** | **Needs Major Fixes (Critical Bugs Present)** | Several late-stage architectural amendments (`Q6(c)`/`Q6(d)` ORB elimination via NSQ replay, `F05(d)` accept-release with `resp_pending` hold, `§20 G-35` VRF direct write, `§20 G-26` out-of-order drain pop, and scalar/vector shift-register `fu_early_complete`) introduce **deadlocks, livelocks, lost deallocations, silent state corruption, and premature squash of older unsquashed uops**. |
| **2. Logical Coherence** | **Needs Major Fixes** | Multiple subsystems contain self-contradictory rules within the same file or even the same paragraph (e.g., `PSQ:189` simultaneously requiring an STA-side wait and prohibiting any STA-side re-presentation rule; `MergeBuffer:90` & `VectorLSQ:140` packing narrowing loads while `MergeBuffer:168,193` hard-raises on `EEW > SEW`). |
| **3. Cross-File Consistency** | **Moderate / Needs Cleanup** | While the 48-row `W`-table and `applied_form_census.py` were mechanically aligned across files, substantive semantic drift remains: `VectorLSQ:112` and `VSQ:114` retain the pre-`Q6(c)` store admission formula; `W1f` port arity (`<= 2`) conflicts with `StoreInsertPorts = 4`; SMT `tid` signatures are inconsistent across merged parent calls; and `W6a`/`W19` duplicate `W35`/`W24`. |
| **4. Self-Containment** | **Needs Cleanup** | Both `LSQv2_Block_Spec.md:9` and `LSQv2_LSQParentCL_SubBlock_Spec.md:7` link to a non-existent file `../superpowers/o3_execute/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md` (which also collides in ADR numbering with `0044-adopt-lsqv2-31-dcache-request-census.md`). Several cross-block contracts (`chain-fully-arrived`, `resp_pending` cross-block mutation, `replay_kill` parent routing, `VSQ` async cancel-free trigger) are referenced in prose without port/mesh definitions. |
| **5. Clarity & Readability** | **Poor (Severely Degraded by Edit Archaeology)** | Up to 15 layers of inline struck-through text (`~~...~~`), inline audit logs (`F01`–`F20`, `R-NEW-*`, `Q1`–`Q6`, `§20 G-*`), and multi-thousand-character single-line paragraphs make it exceedingly difficult for an implementer to determine the active normative specification without mentally executing a diff history. |
| **6. Hardware Implementation Friendliness** | **Challenging (Multiple RTL Timing Hazards)** | While specific modules (`StoreSetCL`, `LqPAddrModule`, `LqMaskModule`) are well-factored, several single-cycle combinational constructs will not close timing at realistic clock frequencies: 1-cycle 64-flow vector coalescing in `StoreUnit s0`, 1-cycle 7-frontier prefix scans over `128..512` VSQ entries coupled to `64..256` free-list PSQ slots, intra-cycle multi-lane serialized victim search + linked-list walk in `PSQ`, 1-cycle `120..480`-entry VLQ head dequeue scan, and 4-wide 56-entry CAM + oldest-reduction in `RAW P1`. |

---

## 2. Critical Functional & Logical Correctness Bugs (`P0` / `P1`)

### Bug 1 [`P0` — Correctness / Deadlock]: `Q6(d)` AMO Load-Half Fresh `lq_idx` Allocation Breaks VLQ Program Order, Causing Younger Branch Squashes to Kill Older Unsquashed AMOs

- **Locations:**
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:18, 25, 37, 42, 103, 125, 165`
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:68, 248, 270`
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md:48, 179–181`
- **Mechanism Specified:**
  Under `Q6(d)`, when an AMO uop (`is_amo`, `is_amocas_q`) enters the `NSQ` at dispatch, it is also allocated a `VLQ` entry at dispatch (`VLQ:18`). Later, if a younger store overbooks the `PSQ` and triggers a `psq_resv_ptr` retreat or NSQ replay that forces the AMO to re-promote from the `NSQ`, `Parent:248` and `VLQ:18, 25, 37` specify:
  1. Fire `replay_kill(tid, old_lq_idx)` on the AMO's existing `VLQ` and `LRQ` entries (setting `allocated[old_lq_idx] = False`, `squashed[old_lq_idx] = True`).
  2. Call `enq_alloc(tid, uop)` (`W1a`, `Parent:68`) to allocate a **fresh** `new_lq_idx` at the current `VLQ.state_enq_ptr[tid]` (`VLQ:18, 25`).
- **Why It Breaks Functional Correctness:**
  1. **Younger Branch Squash Kills the Older Unsquashed AMO:**
     The `VLQ` is a circular FIFO ring ordered by dispatch program order (`state_deq_ptr` to `state_enq_ptr`). Between the cycle the AMO was originally dispatched (receiving `old_lq_idx = 5`) and the cycle it re-promotes from the `NSQ`, younger instructions — including younger branches $B$ (`rob_idx(B) > rob_idx(AMO)`) and younger loads $L_1, L_2$ — have already been dispatched, advancing `state_enq_ptr` to e.g. `12` and recording $B$'s load-queue checkpoint `lq_snap(B) = 8`.
     When the older AMO re-promotes and allocates `new_lq_idx = 12` at `state_enq_ptr`:
     - If younger branch $B$ subsequently mispredicts and squashes (`redirect_rob_idx = rob_idx(B)`), `VLQ.squash` (`VLQ:127`) walks backward from `state_enq_ptr` down to `lq_snap(B) = 8` (or checks `rob_idx > redirect_rob_idx`).Wait: in `VLQ:127–133`, `state_enq_ptr` is rewound to the oldest squashed entry! Because younger loads at `lq_idx = 8..11` have `rob_idx > rob_idx(B)` while `lq_idx = 12` (the older AMO) has `rob_idx < rob_idx(B)`:
       - Either `state_enq_ptr` rewinds to `8`, **orphaning/overwriting** the older unsquashed AMO at `lq_idx = 12` when post-redirect loads dispatch at `lq_idx = 8, 9, 10, 11, 12`, **or**
       - The backward walk from `state_enq_ptr - 1` stops at `lq_idx = 12` because `rob_idx(AMO) < rob_idx(B)`, **failing to squash the younger squashed loads at `lq_idx = 8..11`!**
  2. **Inverted Age Order in `LoadQueueRAR`, `LoadQueueRAW`, and `LoadQueueReplay`:**
     `LoadQueueRAR` (`RAR:62`) and `LoadQueueReplay` (`LRQ:102`) compare load-to-load age using circular `lq_idx` distance from `VLQ.state_deq_ptr[tid]`. Giving an older AMO a `new_lq_idx` after younger loads makes the older AMO appear **younger** than loads that follow it in program order.
  3. **VLQ Head Dequeue Blocking:**
     At `new_lq_idx = 12`, the older AMO sits *behind* younger loads `8..11` in the `VLQ` ring. If younger loads `8..11` depend on the older AMO or on the ROB head (which is blocked by the older AMO), `VLQ.state_deq_ptr` cannot advance past `8..11` to free `12`.
  4. **Four Broken Corners in `replay_kill(tid, old_lq_idx)`:**
     - **No `W`-table row:** `replay_kill` is not listed anywhere in `LSQParentCL` §1.2b (`W1`–`W37`, `Parent:68–118`).
     - **Does not kill an in-flight `LoadUnit` pass:** If the AMO's load-half is currently in flight in `LoadUnit` stages `s0..s3`, `LoadUnit` row 1 (`LoadUnit:89`) only kills on `rob_idx > state_redirect_rob_idx`. `replay_kill` is not routed to `LoadUnit`, so the old pass completes, writes `VLQ[old_lq_idx]` / `LRQ`, or fires `fu_complete` with `old_lq_idx`.
     - **Does not cancel an unissued IQ entry:** If the AMO's initial load-half was still waiting in the Issue Queue, nothing cancels it in the IQ, resulting in duplicate load execution.
     - **`old_lq_idx` wedges `VLQ.state_deq_ptr` if no `LRQ` entry was allocated yet:** `VLQ:42` sets `allocated[old_lq_idx] = False, squashed[old_lq_idx] = True` immediately upon `replay_kill`, whereas `VLQ:165` says `old_lq_idx` stays `allocated = True, squashed = True` until `lq_free_edge` from `LRQ` (`W10`). If the AMO had not yet reached `LoadUnit s3` (`LRQ.enqueue`), `LRQ` has no entry for `old_lq_idx`, so `lq_free_edge` never fires under `VLQ:165`! Conversely, under `VLQ:42`, setting `allocated = False` at `old_lq_idx` creates an unallocated hole in the middle of the VLQ ring before `state_deq_ptr` reaches `old_lq_idx`, while `VLQ:103` only advances `state_deq_ptr` while `allocated && completed` or `allocated && squashed` (stopping on `allocated == False`!).
- **Fix Direction:**
  **Never allocate a fresh `lq_idx` for a re-promoted AMO.** Keep the AMO's original `lq_idx`allocated in-place in `VLQ` (preserving exact ROB/VLQ ring order), reset its `completed` bit to `False` and `outstanding_flows` to `flowNum`, and if its load-half had already issued, reset/invalidate only its `LRQ` cflow slot(s) while retaining the same `lq_idx`.

---

### Bug 2 [`P0` — Deadlock & Off-By-One]: `psq_resv_ptr` Inclusive vs. Exclusive Semantics, Reset Off-By-One, and Dispatch-Admitted Store Deadlock

- **Locations:**
  - `LSQv2_Block_Spec.md:57`
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:131, 147, 248`
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:121, 181, 189, 197`
- **Mechanism Specified:**
  1. `PSQ:121` initializes `psq_resv_ptr[tid] = 0` and `psq_cmt_ptr[tid] = 0` at reset.
  2. `Block:57`, `Parent:147`, and `PSQ:181` define the reservation watermark check as **inclusive**: `is_not_before(psq_resv_ptr[tid], vsq_id)` (i.e., `vsq_id <= psq_resv_ptr[tid]` in circular VSQ order), and `PSQ:189` / `Parent:248` define the retreat window as half-open `(W, psq_resv_ptr[tid]]`.
  3. `Parent:147` and `PSQ:181` state: *"Advances monotonically at promotion grant (`psq_resv_ptr[tid] ← promoted_vsq_id + 1` in `vsq_id` ring order)"*.
  4. `Parent:131` defines the NSQ promotion head as *"the oldest `parked` entry in `vsq_id` ring order"*, and `Parent:182` (`Order 5`) fires promotion grants only for `parked` entries.
- **Why It Breaks Functional Correctness:**
  1. **Deadlock of All Dispatch-Admitted Stores (`vsq_id >= 1`):**
     At reset (or when the machine is empty), `free_credits = PSQSize` (e.g. `64`). When stores `vsq_id = 0, 1, 2, ...` are dispatched, `free_credits >= nsLsElem` holds (`Parent:232`), so every store is enqueued into `NSQ` with `state = admitted` (`Parent:229–232`). Because **none** of these stores are `parked`, the `NSQ` promotion scan (`Order 5`, `Parent:131, 182`) finds no `parked` entry and **never fires a promotion grant**. Consequently, `psq_resv_ptr[tid]` stays at `0` forever!
     Because `Parent:147` gates store IQ issue on `is_not_before(psq_resv_ptr[tid], vsq_id)` (`vsq_id <= psq_resv_ptr[tid]`), stores with `vsq_id = 1, 2, 3, ...` are permanently blocked from issuing in the IQ even though they are `admitted` and hold reserved credits.
  2. **Inclusive vs. Exclusive (`+1`) Contradiction:**
     - If `psq_resv_ptr` is tested **inclusively** (`vsq_id <= psq_resv_ptr`, window `(W, psq_resv_ptr]`), then advancing `psq_resv_ptr <- promoted_vsq_id + 1` upon promoting `promoted_vsq_id` also includes `promoted_vsq_id + 1` (which is still `parked` and has NOT been promoted!). And at reset (`psq_resv_ptr = 0`), `vsq_id = 0` already satisfies `0 <= 0` even if `vsq_id = 0` was `parked` at dispatch.
     - Conversely, at `PSQ:189`, retreat sets `psq_resv_ptr[tid] <- max_ring(W, psq_cmt_ptr[tid])`. As `PSQ:197` itself admits: when `W == psq_cmt_ptr[tid]` (the common case when the oldest uncommitted store $W$ fails `write_addr`), the half-open window `(W, psq_resv_ptr[tid]]` required to retreat to `W` makes $W$ itself still inside `<= psq_resv_ptr[tid]`! `PSQ:197` tries to patch this with a conflicting prose override (*"the half-open window ... is extended to `[W, psq_resv_ptr_old]` when `W == psq_cmt_ptr`"*), which cannot be encoded in `psq_resv_ptr` alone because `psq_resv_ptr` cannot Move below `psq_cmt_ptr` (`PSQ:181` floor invariant).
- **Fix Direction:**
  1. Define `psq_resv_ptr[tid]` consistently as an **exclusive** upper bound (the first `vsq_id` *not* holding active credit reservation), initialized to `0` at reset (`vsq_id < psq_resv_ptr[tid]` in circular ring distance from `vsq_deq_ptr[tid]`).
  2. Advance `psq_resv_ptr[tid] <- vsq_id + 1` **both** on dispatch-time credit admission (`state = admitted`) **and** on NSQ promotion grant (`parked -> admitted`).
  3. On self-replay of $W$, retreat the exclusive pointer to `W` (`psq_resv_ptr[tid] <- W`), which cleanly satisfies `psq_cmt_ptr[tid] <= W` without violating the committed floor and excludes `W` (`W < W` is false) until $W$ is re-promoted (`psq_resv_ptr[tid] <- W + 1`).

---

### Bug 3 [`P0` — Correctness / Credit Leak / Race]: `psq_resv_ptr` Retreat vs. Unissued `admitted` Stores & In-Flight `STA` Passes

- **Locations:**
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:187, 248`
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:55, 175, 189`
- **Mechanism Specified:**
  When an older store $W$ fails `write_addr` at `STA s1` and triggers a victim search that picks $V$ (or self-replays $W$), `psq_resv_ptr[tid]` retreats from `psq_resv_ptr_old` down to $V$ (or $W$). For intermediate stores $U \in (V, \text{psq\_resv\_ptr\_old}]$, `Parent:248` states:
  - *"Every entry $U$ with `vsq_id` in `(V, psq_resv_ptr_old]` whose `link_head` was non-null has its chain freed as part of the retreat sweep and flips `admitted → parked` + clears `promoted` (`credit_return` via mutator (5), returning `sum(chain_len(U))` to `free_credits`); entries in that window whose `link_head == null` (never reached `STA s1`) remain un-allocated in the PSQ — their `admitted → parked` flip returns their dispatch-time credit via the existing keyed cancel-return (`psLsElem_latched == 0`) path and their IQ entries are removed before issue."*
- **Why It Breaks Functional Correctness:**
  1. **Credit Leak for Unissued `admitted` Stores (`link_head == null`):**
     The "existing keyed cancel-return (`psLsElem_latched == 0`) path" is mutator 4 (`cancel_return`, `PSQ:55`, `Parent:187` Order 8c), which is invoked **only on `VSQ FREE/DEALLOC`** (when a store is squashed/deallocated) and is additionally gated on `credit_reserved[vsq_id] && psLsElem_latched[vsq_id] == 0`. A live store $U$ in `(V, psq_resv_ptr_old]` that flips `admitted -> parked` on a retreat is **not** deallocating from the `VSQ`! No `W`-table row or mutator exists to return $U$'s `nsLsElem[U]` credits on an `admitted -> parked` retreat when `link_head == null`. Worse, if `cancel_return` *were* called, it clears `credit_reserved[U]`, or if not called, when $U$ is later re-promoted in `NSQ`, `reserve_credits` (`W1f`) will either fail or double-count `credit_reserved[U]`.
  2. **Race Against an In-Flight `STA` Pass at `s0`:**
     Suppose store $U \in (V, \text{psq\_resv\_ptr\_old}]$ already issued from the IQ in cycle $t$ (`STA s0`), while older store $W$ is in `STA s1` in cycle $t$ and triggers a victim search that picks $V < U$.
     In cycle $t$, $U$ is only in `STA s0`, so $U$ has **not yet reached `STA s1`** — its `link_head[U]` is still `null`!
     - Because `link_head[U] == null` in cycle $t$, the retreat sweep in cycle $t$ treats $U$ as un-allocated.
     - Because $U$ already left the IQ in cycle $t$, "their IQ entries are removed before issue" misses $U$.
     - And `Parent:248` explicitly says: *"an already-issued STA pass in flight is NOT killed by the retreat — if it reaches `STA s1`, the victim-search / self-replay path handles it."*
     - In cycle $t+1$, $U$ reaches `STA s1` and calls `write_addr` (`W18`) **even though $U$'s state was flipped to `parked` and $U > \text{psq\_resv\_ptr}$!** $U$ then either steals the PSQ slot just freed for $W$, or triggers another spurious victim search on an entry whose credits were supposedly returned!
  3. **Missing IQ Removal Port:**
     Neither `LSQv2_Block_Spec.md` (§3 External Interface) nor `LSQv2_LSQParentCL_SubBlock_Spec.md` defines any port from LSQv2 to the external Issue Queue to remove or un-ready unissued IQ store entries in `(V, psq_resv_ptr_old]`.
- **Fix Direction:**
  - Add an explicit credit-mutator path (or extend mutator 5 `replay_free_return`) that returns `nsLsElem[U]` for every `admitted` store $U \in (V, \text{psq\_resv\_ptr\_old}]$ with `link_head[U] == null` and clears `credit_reserved[U]`.
  - Gate `StoreUnit` `s0 -> s1` progression (or `STA s1` `write_addr`) on `is_not_before(psq_resv_ptr[tid], vsq_id)` (or `NSQ.state[vsq_id] == admitted`), squashing any in-flight `STA s0` pass whose `vsq_id` was retreated past `psq_resv_ptr[tid]` and signaling `store_replay_nack` to the IQ so the IQ retains/re-issues $U$ only after $U$ is re-promoted.

---

### Bug 4 [`P0` — Livelock & Self-Contradiction]: Self-Replay & Victim-Found Wait Contradictions, `FL-2` Free-List Drain Lag, and `eorn` Threshold Ambiguity

- **Locations:**
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:179, 189, 197`
  - `LSQv2_StoreUnit_SubBlock_Spec.md:154`
  - `LSQv2_LQSupport_SubBlock_Spec.md:37, 46, 133`
- **Mechanism Specified:**
  1. **Direct Self-Contradiction in `PSQ:189`:**
     When store $W$ fails `write_addr` on one of its cflows (`psq_free_list` empty) and no younger allocated victim exists ($V = \text{none}$), $W$ self-replays: its partially allocated `k` cflows are freed (`replay_free_return`), and $W$ flips `admitted -> parked` in the `NSQ`.
     Then `PSQ:189` states two mutually exclusive rules in consecutive sentences:
     - Sentence A: *"On subsequent re-issue, the StoreUnit awaits `psq_free_list.free_count >= run_len(W)` before re-presenting the whole coalesced run (STA-side wait for whole-run fit; no permanent split)."*
     - Sentence B (immediately following): *"Because $W$'s `psq_resv_ptr` retreat pulls $W$ back into the NSQ (`admitted -> parked`) ... the StoreUnit needs no STA-side re-presentation rule — the store re-enters via the NSQ and re-issues cleanly once `free_credits` and `psq_free_list` have drained enough slots to satisfy `head.nsLsElem`. That is, the NSQ promotion gate (`avail >= head.nsLsElem`) is the single wait point; no StoreUnit-local retry latch is needed."*
  2. **Livelock Between Immediate Credit Return (`avail >= head.nsLsElem`) and Delayed Free-List Drain (`FL-2`, `<= 4`/cycle):**
     Sentence B claims that the NSQ promotion gate `avail >= head.nsLsElem` guarantees that `psq_free_list` has drained enough slots. **This is false:**
     - `avail` is computed from `free_credits` (`PSQ:57`, `Parent:182`).
     - When $W$ self-replays (or when a victim $V$'s chain is freed, or when an older store drains), `free_credits` increments **in the very same cycle** (`mutator 3` / `mutator 5`, `PSQ:53–57`).
     - However, `psq_free_list` is an instance of the shared `FreeList` (`LQSupport:37, 46, 133`), which sets bits in `state_free_mask` and drains them back into the circular free list at **`<= 4` slots per cycle (`free_width = 4`)**, making freed slots reusable only in subsequent cycles (`t + 1` or later)!
     - Even worse, $W$ failed `write_addr` in the first place **while it was already `admitted` (i.e. while `free_credits` had already accommodated $W$'s `nsLsElem`)** because other stores overbooked physical slots (`psLsElem > nsLsElem`) or because freed slots were still sitting in `state_free_mask`!
     - Therefore, as soon as $W$ flips `admitted -> parked` and returns its `k` credits, `avail >= W.nsLsElem` is **immediately true again** (or becomes true 1–2 cycles before `state_free_mask` finishes draining into `psq_free_list`), so the NSQ immediately re-promotes $W$, $W$ re-issues, and `psq_free_list` is **still empty** — causing an infinite self-replay livelock!
  3. **Missing Hold/Retry Mechanism When a Victim $V$ IS Found:**
     When $W$'s `write_addr` fails because `psq_free_list` is empty and the victim search **does** find a younger store $V$, `PSQ:189` frees $V$'s chain into `psq_free_list.state_free_mask`. Because `FreeList` (`LQSupport:46`) does not expose freed indices until at least `t + 1` (and only `<= 4`/cycle), $W$'s `write_addr` in cycle `t` **still cannot allocate a `ps_idx` in cycle `t`!** Neither `PSQ:189` nor `StoreUnit:154` specifies whether $W$ also replays when a victim $V$ is found, or whether `StoreUnit s1` stalls, or how $W$ gets the slot in `t + 1`.
  4. **Underspecified `eorn` Threshold (`PSQ:179`):**
     `PSQ:179` states: *"Credit reservation at dispatch requires `free_credits > IORN - eorn` where `IORN = PSQSize`."*
     - Because `IORN == PSQSize`, `IORN - eorn = PSQSize - eorn`. If `eorn = 8` and `PSQSize = 64`, `IORN - eorn = 56`, so `free_credits > 56` would allow only **8 credits out of 64** to ever be used before blocking dispatch admission! Clearly the intended reserve floor is `free_credits - nsLsElem >= eorn` (or `used_credits < IORN - eorn`), not `free_credits > IORN - eorn`.
     - Furthermore, `Parent:232` uses `free_credits >= nsLsElem` without `eorn` at all, contradicting `PSQ:179`.
- **Fix Direction:**
  1. Fix the `eorn` formula in `PSQ:179` and `Parent:232` to `free_credits - nsLsElem >= eorn` (leaving `eorn` emergency credits for overbooking), or unify it cleanly.
  2. Gate NSQ promotion (and/or `StoreUnit` issue) on **both** `avail_credits >= head.nsLsElem` **and** `psq_free_list.free_count >= head.max_cflows` (or `head.nsLsElem`), so a store is never promoted while `psq_free_list` is still draining `state_free_mask`.
  3. Specify explicitly that when `write_addr` fails at `STA s1` — whether a younger victim $V$ was found or $W$ self-replayed — $W$'s current `STA` pass is NACKed/replayed (`store_replay_nack`) after freeing $V$ (and any partial cflows of $W$), so $W$ re-allocates cleanly once `psq_free_list` has drained the freed slots.

---

### Bug 5 [`P0` — Lost Deallocation / State Corruption]: `F05(d)` Accept-Release vs. `uop_drained` Pulse Loses VSQ Deallocation, `resp_pending` Race on Multi-Cflow Uops, and `§20 G-26` Out-of-Order Node Pop Corrupts `link_next`

- **Locations:**
  - `LSQv2_Block_Spec.md:596`
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:54, 100, 122–123, 245`
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:241, 258, 260, 262`
- **Mechanism Specified:**
  1. **Lost `uop_drained` Pulse (`VSQ:100, 122–123, 245`, `PSQ:258, 260`):**
     Under `F05(d)`:
     - When the last cflow of a store uop is **accepted** by the D-cache (`StoreDCacheReq` handshake), `PSQ` immediately pops the node, returns the `ps_idx` to `psq_free_list`, sets `VSQ[vsq_id].resp_pending = True`, and fires the 1-cycle event `uop_drained(tid, vsq_id)` (`W30`, `Block:596`, `VSQ:100`, `PSQ:260`).
     - Meanwhile, `VSQ:122–123` specifies that a VSQ entry is freed **only when `resp_pending == False`**:
       *"For normal drain via trigger (a), `resp_pending` MUST be `False` (i.e. all `StoreDCacheResp` completions for the uop have landed) before the VSQ entry actually frees; `uop_drained` arriving while `resp_pending == True` is held until the final `StoreDCacheResp` clears `resp_pending`."*
     - **The Bug:** At the cycle `uop_drained(tid, vsq_id)` fires (at D-cache **request accept**), `resp_pending` was just set to `True` in that very cycle (`PSQ:260`), and `StoreDCacheResp` will not arrive from the D-cache / MSHR for 1 to 100+ cycles! Yet `VSQ` §2 State (`VSQ:245`) has **no `drained` / `uop_drained_latched` bit** in the per-entry state schema (`state_entries[tid][vsq_id]`), nor does `VSQ:122` specify a trigger when `StoreDCacheResp` clears `resp_pending`! Once the 1-cycle `uop_drained` pulse passes while `resp_pending == True`, the fact that `uop_drained` occurred is lost forever, **permanently leaking the VSQ entry and deadlocking the VSQ ring**.
  2. **No-Op Pop (`has_exception` / `sc_failed`) Never Receives `StoreDCacheResp`:**
     `PSQ:258` says no-op pops (`has_exception` or `sc_failed`) fire `uop_drained(tid, vsq_id)` without emitting a `StoreDCacheReq`. Because no `StoreDCacheReq` was sent, no `StoreDCacheResp` ever returns; if `resp_pending` is set or mis-tracked, it never clears.
  3. **Premature `resp_pending` Clear on Multi-Cflow Uops & Missing Cross-Block Port:**
     - `PSQ:260, 262` mutates `VSQ[vsq_id].resp_pending` directly from `PSQ` without any `W`-table row or `VSQ` method port in `LSQParentCL` §1.2b.
     - Worse, `PSQ:260` tracks `resp_pending` as a **single boolean bit** per `vsq_id` (*"Set to `True` when the PSQ drain state machine pops a node and emits a `StoreDCacheReq` ... cleared to `False` when the matching `StoreDCacheResp` returns for all beats of that `vsq_id`"*). Because `ps_idx` is already freed at `StoreDCacheReq` accept (`F05(d)`), the `PSQ` no longer holds the popped node when `StoreDCacheResp` arrives! If a 2-cflow store has beat 0 accepted at cycle $t$, `StoreDCacheResp` for beat 0 arrives at $t+1$, and beat 1 is not accepted until $t+2$ (or vice versa: both beats are in flight and beat 0's response returns while beat 1 is still in flight), how does `VSQ` or `PSQ` know whether *"all beats of that `vsq_id`"* have received their `StoreDCacheResp` without a per-`vsq_id` **outstanding response counter (`resp_pending_cnt`)**?
  4. **`§20 G-26` Out-of-Order Node Pop Corrupts the Singly-Linked `link_head` / `link_next` Chain (`PSQ:241`):**
     `PSQ:241` specifies: *"Every cycle, the drain controller walks the chain starting at `link_head[tid][psq_cmt_ptr[tid]]`, selects the first node in chain order whose `committed && !drained && dataValid && !stale`, and emits its `StoreDCacheReq` ... Non-head ready nodes therefore pop ahead of an unready head (`§20 G-26`)."*
     And under `F05(d)` (`PSQ:260`), **as soon as that node's `StoreDCacheReq` is accepted, its `ps_idx` is immediately freed back to `psq_free_list`!**
     In a singly-linked list (`link_head -> node_0 -> node_1 -> node_2`), if `node_0` is temporarily unready (or waiting on something) and `node_1` is popped ahead of `node_0` and its `ps_idx` is recycled to a newly issuing store, then unless `node_0.link_next` is spliced around `node_1` (`node_0.link_next <- node_1.link_next`) at the moment `node_1` pops, walking from `link_head` (`node_0`) on the next cycle follows `node_0.link_next` straight into the recycled `node_1` (now belonging to a completely different store uop)! `PSQ:241` only describes advancing `link_head`, not splicing interior `link_next` pointers.
- **Fix Direction:**
  1. Replace the boolean `resp_pending` on `VSQ` with:
     - a latched boolean `all_beats_accepted: bool` (set by `W30 uop_drained(tid, vsq_id)` when the last cflow of `vsq_id` is popped/accepted), and
     - a small counter `inflight_dcache_resps: uint5` on the `VSQ` entry, incremented via a dedicated `W`-row on each `StoreDCacheReq` accept for `vsq_id` and decremented via a dedicated `W`-row on each `StoreDCacheResp` for `vsq_id`.
     - Free the `VSQ` entry whenever `all_beats_accepted && (inflight_dcache_resps == 0)`.
  2. Either restrict PSQ drain to strict `link_head` order (which is already guaranteed to be ready for committed stores because ROB retirement requires all store data to be ready before `commit_store` advances!), or explicitly splice `prev.link_next <- curr.link_next` on interior pops.

---

### Bug 6 [`P0` — Data Corruption]: Data-Only Park Reuse Overwrites `vs_value` with `elem_to_cflow`, Misaligns Byte Banks, Fails on 2-Cflow Cross-Line Stores, and References Undeclared `chain-fully-arrived` Signal

- **Locations:**
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:136, 185, 197`
  - `LSQv2_StoreUnit_SubBlock_Spec.md:95, 170, 197`
- **Mechanism Specified:**
  When `STD` / `VStd` arrives before `STA` (`link_head[tid][vsq_id] == null`), `PSQ` allocates a "data-only park" slot in `PSQ` (`is_data_park = True`) and stores the raw register value `vs_value` in its 16B `data` buffer (`PSQ:197`, `StoreUnit:95`). Later, when `STA s1` calls `write_addr` (`W18`), `PSQ:197` states:
  *"A future `write_addr` for the same `(tid, vsq_id)` reuses the parked slot in-place (setting `addr_valid ← True`, clearing `is_data_park ← False`, and splicing the slot into the chain at its `cflow_idx` position); its bytes are already in the slot's buffer so `dataValid` transitions to `True` on reuse without a second `write_data` call."*
- **Why It Breaks Functional Correctness:**
  1. **Two-Tenant `data` Buffer Collision Overwrites `vs_value` with `elem_to_cflow`:**
     `PSQ:136` and `PSQ:185` specify that a PSQ slot's 16B `data` field is a **two-tenant union**: between `write_addr` and `write_data` (`dataValid == False`), `data` holds the per-byte element mapping `elem_to_cflow[0..15]` written by `write_addr` (`PSQ:185`), and `write_data` reads `elem_to_cflow` from `data` before overwriting `data` with the scattered payload bytes!
     If `STD` arrived first and parked `vs_value` in `slot.data`, and then `write_addr` reuses `slot` in-place:
     - Either `write_addr` writes `elem_to_cflow` into `slot.data` (`PSQ:185`), **destroying the parked `vs_value` bytes**, or
     - `write_addr` skips writing `elem_to_cflow` and leaves `vs_value` in `slot.data`, in which case **nobody ever performs the byte-lane scatter/alignment from register lane `e` to cacheline byte bank `(paddr + offset) % 16` (`PSQ:186` bank-alignment invariant: `byte n <-> bank n`)!**
     For example, a 4-byte scalar `sw` to address `0x1004` has its register value in bytes `[3:0]` of `vs_value`, whereas `PSQ` forwarding and D-cache drain require those 4 bytes to sit in banks `[7:4]` of `slot.data`! At the moment `STD` parked `vs_value`, `STA` had not run yet, so `paddr[3:0]` was **unknown** and `STD` could not align `vs_value` into banks `[7:4]`.
  2. **2-Cflow Cross-Line Unaligned Store Loses Second Cflow's Data:**
     Suppose a scalar `sd` (1 uop, 1 `STD` pass) straddles a 16B boundary (`0x100C..0x1013`), so `STA s1` decomposes it into **2 cflows** (`cflow_idx = 0` for `0x1000..0x100F` and `cflow_idx = 1` for `0x1010..0x101F`).
     If `STD` arrives before `STA`, `link_head == null`, so `STD` allocates **one** data-only park slot (`PSQ:197`). When `STA s1` later arrives with 2 cflows:
     - `cflow 0` reuses the single data-only park slot (`is_data_park <- False`).
     - `cflow 1` finds no remaining data-only park slot and allocates a fresh slot with `dataValid = False`. Because `STD` already ran and finished, **no second `write_data` ever arrives for `cflow 1`**, deadlocking the store at commit/drain!
  3. **Partial-Chain Park (`StoreUnit:95, 170`) Relies on an Undeclared Combinational Signal (`chain-fully-arrived`):**
     `StoreUnit:95` and `StoreUnit:170` state that if `link_head != null` but the chain is only partially allocated (`chain-fully-arrived == False`), `STD` is redirected to the `StoreUnit` partial-chain park (`state_std_park`). Yet:
     - `chain-fully-arrived` is not declared in `LSQParentCL` §1.2a read mesh (`R1`–`R9`) or §3.4 publication table.
     - `StoreUnit:170` claims `chain-fully-arrived` is *"published by the parent after `STA s1` updates apply"* and therefore *"already includes the same-pass `STA s1` allocation"*, which would create a combinational dependency from `StoreUnit STA s1 -> Parent -> PSQ write_addr -> Parent -> StoreUnit STD s1` in the same cycle, contradicting `Parent:210` (*"reads see pre-cycle state"*).
- **Fix Direction:**
  **Eliminate the PSQ "data-only park" (`is_data_park`) entirely and unify all pre-STA / partial-STA `STD`/`VStd` arrivals in `StoreUnit.state_std_park` (or a small dedicated STD payload buffer indexed by `vsq_id` / `elem_group`).**
  Holding early `STD`/`VStd` register values in `StoreUnit.state_std_park` until all `STA s1` cflows of the uop have allocated their `PSQ` nodes (`chain_allocated[vsq_id] == True`) completely avoids:
  - the two-tenant `elem_to_cflow` vs. `vs_value` buffer collision,
  - unknown `paddr[3:0]` bank-alignment before `STA`,
  - 1-park vs. 2-cflow cross-line unaligned stores, and
  - same-cycle `STA s1` -> `STD s1` combinational read-after-write hazards.

---

### Bug 7 [`P0` — Credit Accounting Corruption & Undeclared Trigger]: Order 8c `cancel_return` Fires Unconditionally on Normal VSQ Dealloc, and VSQ Async Cancel-Free (`Landing (c)`) Has No Trigger Signal

- **Locations:**
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:187`
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:55, 58, 276`
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:122, 125, 172`
- **Mechanism Specified:**
  1. **`cancel_return` Invoked on Every `VSQ FREE/DEALLOC` (`Parent:187`, `PSQ:55, 58`):**
     `Parent:187` (`Order 8c`) states:
     *"For every `vsq_id` whose `VSQ FREE/DEALLOC` fires this cycle (any of the three landings in `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §1.4), invoke `psq.cancel_return(tid, vsq_id)` (`W36`)."*
     And `PSQ:58` states:
     - When `psLsElem_latched[vsq_id] == 0` (pre-STA): return `+nsLsElem[vsq_id]`.
     - When `psLsElem_latched[vsq_id] > 0` (post-STA): *"frees the chain (`link_head[tid][vsq_id] ← null`, returning each node to `psq_free_list`) and increments `free_credits[tid]` by `+psLsElem_latched[tid][vsq_id]`."*
  2. **Why This Double-Returns Credits on Every Normal Store:**
     Landing (a) of `VSQ FREE/DEALLOC` (`VSQ:122`) is **normal store drain + retirement**!
     For a normal store that issued `STA` (`psLsElem_latched > 0`, `credit_reserved = True`), committed, and drained to the D-cache:
     - Mutator 3 (`drain_return`, `PSQ:53`) **already** incremented `free_credits[tid]` by `+1` as each cflow drained (totaling `+psLsElem_latched`), and **never cleared `credit_reserved[vsq_id]` or `psLsElem_latched[vsq_id]`** (`PSQ:53` only pops the node and increments `free_credits` by `+1`).
     - Then, when `VSQ FREE/DEALLOC` fires via Landing (a), `Parent:187` invokes `psq.cancel_return(tid, vsq_id)` (`W36`), which sees `credit_reserved == True` and `psLsElem_latched > 0`, and **increments `free_credits[tid]` a second time by `+psLsElem_latched[tid][vsq_id]`!**
     `cancel_return` (`W36`) MUST only fire on **Landing (c) (squash/cancel deallocation of a `marked` entry)**, and even then, if some beats of a partially-drained store (or an entry whose chain was already freed by `squash`) were already returned, it must only return the **undrained** nodes remaining in the chain!
     Furthermore, `PSQ:199` says `PSQ.squash` (`Order 8b`) *already* frees all non-committed chains and updates `free_credits` — if both `PSQ.squash` (`Order 8b`) and `PSQ.cancel_return` (`Order 8c`) return `+psLsElem_latched`, credits are double-returned on squashes too!
  3. **VSQ Landing (c) ("Echo-Drop-Paced Async Cancel-Mark") Has No Trigger Condition (`VSQ:122, 125, 172`):**
     `VSQ:125` specifies that on a squash (`W12`), squashed VSQ entries are only *marked* (`state_cancel_marked[tid][vsq_id] = True`) and `state_enq_ptr` is NOT rewound until Landing (c) fires asynchronously:
     *"(c) Async cancel-mark (`state_cancel_marked[tid][vsq_id]` set by `squash`, `W12`) — the entry is marked in the squash cycle and physically freed on a later cycle (echo-drop-paced, mirroring the VLQ's `lq_free_edge`-paced cancel)."*
     Wait: in the `VLQ`, `lq_free_edge` is a concrete port driven by `LRQ` (`W10`). In the `VSQ`, **there is no `sq_free_edge` port, no input signal, and no timer or condition specified anywhere in `VSQ` or `LSQParentCL`** for when a `state_cancel_marked` VSQ entry transitions from "marked" to "physically freed"! And if `state_enq_ptr` is not rewound on the squash cycle (`VSQ:125`: *"the physical free (clearing `allocated`, rewinding `state_enq_ptr[tid]`, and returning the VSQ slot) happens on the subsequent async cancel-free cycle"*), then any new stores dispatched on the cycle after redirect will allocate at the **un-rewound** `state_enq_ptr`, leaving the `cancel_marked` slots trapped below `state_enq_ptr` forever!
- **Fix Direction:**
  1. Rewind `VSQ.state_enq_ptr[tid]` and free squashed `VSQ` entries **synchronously in the squash cycle (`Order 8b/8c`)** — unlike `VLQ` (which only exists because `LRQ` holds a separate physical table indexed by `lq_idx`), `PSQ` chains are indexed by `vsq_id` and are freed synchronously in `PSQ.squash` (`PSQ:199`). There is no structural reason to delay `VSQ` squash deallocation.
  2. Unify `PSQ.squash` and `cancel_return` so that each squashed `vsq_id` returns its credits **exactly once**: `+nsLsElem[vsq_id]` if `psLsElem_latched == 0`, or `+(remaining_allocated_nodes_in_chain)` if `psLsElem_latched > 0`.

---

### Bug 8 [`P0` — Silent Wrong Data / Protocol Contradictions]: Vector Load Shift-Register Early-Complete Drops NACK on Earlier Cflow Replay, Double-Counts Pipeline Latency, and Contradicts `MergeBuffer` on `SEW != EEW` & `vstart`

- **Locations:**
  - `LSQv2_LoadUnit_SubBlock_Spec.md:127, 130, 217–218`
  - `LSQv2_MergeBuffer_SubBlock_Spec.md:43, 62, 90, 97, 107, 148, 168, 186, 193`
  - `LSQv2_VectorLSQ_SubBlock_Spec.md:140`
  - `LSQv2_Block_Spec.md:76`
- **Why It Breaks Functional Correctness:**
  1. **Vector Shift-Register Early-Complete Fails to Cancel/NACK When an Earlier Cflow Replays (`LoadUnit:217`):**
     For a multi-cflow vector load uop $U$ with cflows $C_0, C_1, \dots, C_{k-1}$, `LoadUnit:217` specifies:
     - The shift register (`state_vec_early_sr`) is seeded **only when the last cflow $C_{k-1}$ enters `s0b`**, firing `fu_early_complete` at cycle $E = s3(C_{k-1}) - \text{ISS\_LAT}$.
     - At `s3`, `LoadUnit:217` states: *"At `s3` of the last cflow, if any cflow of $U$ has taken an `s3` replay/park or D-cache miss **on or after $E$**, emit `fu_nack(uop_uid, lq_idx)` (`W11b`)."*
     - **The Bug:** What if an earlier cflow $C_0$ took an `s3` replay/park (e.g., `C_TLB_MISS`, `C_ADDR_MISS`, `C_FORWARD_FAIL`) **before** $C_{k-1}$ entered `s0b` (or before cycle $E$)?
       Because `LoadUnit:217` unconditionally seeds `state_vec_early_sr` when $C_{k-1}$ enters `s0b` (without checking whether $C_0 \dots C_{k-2}$ already failed in `s3`!) and only emits `fu_nack` if a cflow fails **on or after $E$**, the shift register still pops at cycle $E$ and fires `fu_early_complete` to wake dependent vector instructions in the IQ, and then when $C_{k-1}$ hits in `s3`, **no `fu_nack` is emitted** even though $C_0$ missed and is sitting in `LRQ`! Dependent vector instructions then execute with stale VRF data for $C_0$'s lanes!
  2. **2-Cycle Latency Math Error in `expected_data` (`LoadUnit:217–218`):**
     `LoadUnit:217` writes:
     `expected_data = s2_cycle + L1_HIT_LAT` (where `s2_cycle = s0b_entry_cycle + 2`), and sets `sr_depth = max(0, (2 + L1_HIT_LAT) - ISS_LAT)`.
     In the `LoadUnit` pipeline (`LoadUnit:55–85`), `s1` sends `LoadDCacheReq` (`W11`) and `s3` (`s0b + 3`) receives synchronous L1 hit data (`L1_HIT_LAT` covers the D-cache SRAM access from request to response). Adding `s2_cycle + L1_HIT_LAT` treats the D-cache access as starting at `s2` on top of `L1_HIT_LAT`, shifting `fu_early_complete` and the `s3` NACK check out of phase unless `L1_HIT_LAT == 1` is specifically defined relative to `s2`.
  3. **Direct Contradiction on `SEW != EEW` (Narrowing vs. Widening Loads) (`MergeBuffer:90, 107, 168, 193` vs. `VectorLSQ:140`):**
     - `MergeBuffer:90` and `VectorLSQ:140` explicitly specify packing multiple memory elements into one `SEW` element when `EEW < SEW` or `SEW != EEW`:
       `MergeBuffer:90`: *"When `SEW ≠ EEW`, one `SEW`-wide element in `dest_vec_reg` packs `SEW / EEW` consecutive memory elements; the arriving memory element $e$ writes its `EEW`-wide sub-slice at byte offset `(e · EEW/8) mod (SEW/8)` within `SEW`-element `⌊e · EEW / SEW⌋`."*
       `VectorLSQ:140`: *"Widening / narrowing loads (`EEW ≠ SEW`): ... For narrowing loads (`EEW = 2·SEW`, e.g., `EEW=32, SEW=16`), each uop carries `VLEN/(2·SEW)` elements = `VLEN/EEW` memory elements per destination register."*
     - **Directly contradicting this**, `MergeBuffer:107, 168, 193` states:
       - `MergeBuffer:168`: *"Wait — in RVV 1.0, vector loads place memory element $e$ (of width `EEW`) into register element $e$ (also of width `EEW` in the destination register group, where `EMUL = (EEW/SEW)·LMUL`); there is no hardware conversion between `EEW` and `SEW` inside a load uop!"*
       - `MergeBuffer:107`: `sext(raw_eew_bits, SEW)` sign/zero-extends `EEW` to `SEW`!
       - `MergeBuffer:193`: *"Wait — if `EEW > SEW` for a load, that is an illegal configuration under the flat single-register `VReg` model unless split into multiple uops; the model raises `ValueError` if `EEW > SEW` is encountered on a single uop without uop-splitting."*
     - Furthermore, in RVV 1.0 (Section 7.3), **all vector loads move elements of width `EEW` directly into destination register elements of width `EEW`** (`EMUL = (EEW/SEW) * LMUL`); RVV 1.0 has **no** sign/zero-extension from `EEW` to `SEW` during a vector load! Sign/zero-extension `sext(raw_eew_bits, SEW)` in `MergeBuffer:107, 168` corrupts standard RVV 1.0 vector loads whenever the architectural `vtype.vsew` happens to differ from the instruction's encoded `EEW`!
  4. **Cross-Uop `dest_vec_reg` VRF Initialisation Contradiction (`Block:76`, `LoadUnit:127, 130` vs. `MergeBuffer:148`):**
     - `Block:76` and `LoadUnit:127, 130` claim that for a multi-uop `LMUL > 1` instruction where `vstart > 0` skips uops entirely below `vstart`, *"the straddling uop's first arrival in the `MergeBuffer` initialises the whole destination register (`old_vd` for `< vstart`, `0` for `≥ vstart`) under `§20 G-35`, so skipped uops need no separate VRF write."*
     - **Why this is impossible:** Each split uop $u_0, u_1, \dots$ of an `LMUL > 1` vector load is renamed to its own **distinct physical vector register** `dest_vec_reg(u_k)`! The straddling uop $u_1$ only knows its own `dest_vec_reg(u_1)` and `old_vd(u_1)`; it does **not** have the physical register indices or `old_vd` values of skipped sibling uops $u_0$, nor does `MergeBuffer` have write ports to initialize multiple physical VRF registers in one arrival. Indeed, `MergeBuffer:148` states the exact opposite: *"Wait — if a uop has zero active cflows (`uop_flow_num == 0`), no cflow ever arrives at the `MergeBuffer` to trigger the first-arrival initialisation! ... For `vstart_resume` (mid-execution trap resume with `vstart >= vl` or `uop` entirely below `vstart` on a resumed instruction), the register already holds the architectural pre-trap value in `old_vd`, so dispatch/LoadUnit copies `old_vd` to `dest_vec_reg` directly at zero-flow completion."*
  5. **Indistinguishable `vstart_resume` vs. First-Execution Zero-Participation Contradiction (`MergeBuffer:148` vs. `MergeBuffer:186`):**
     - `MergeBuffer:186` says: on a `vstart_resume` (`vstart > 0` skip), the uop sets `allocated[lq_idx] = True, completed[lq_idx] = True, squashed[lq_idx] = False`; whereas on a first-execution zero-participation uop (`vl == 0` or all-masked), it sets `squashed[lq_idx] = True`.
     - Yet `MergeBuffer:186` (`§20 G-40`) immediately says: *"Both paths follow the identical observable completion sequence (`allocated → completed → head-dequeue → fu_complete`), so the DUT does not need to distinguish why `uop_flow_num == 0` occurred."*
     - If the DUT does not distinguish why `uop_flow_num == 0` occurred, it cannot simultaneously set `squashed = False` for one and `squashed = True` for the other, nor can it know whether to copy `old_vd` (`vstart_resume`) vs. `0`/tail-policy (`vl == 0`) (`MergeBuffer:148`)!
- **Fix Direction:**
  1. In `LoadUnit:217`, track a per-uop sticky flag `uop_any_cflow_replayed[tid][lq_idx]` across cflows $C_0 \dots C_{k-1}$: do not seed `state_vec_early_sr` if any earlier cflow already missed/replayed, and if `fu_early_complete` was already emitted, emit `fu_nack` at `s3` of $C_{k-1}$ if **any** cflow $C_0 \dots C_{k-1}$ missed/replayed (regardless of whether it failed before or after cycle $E$).
  2. Align RVV 1.0 `EEW` semantics across `MergeBuffer` and `VectorLSQ`: each split uop targets one `VLEN`-bit physical register holding `VLEN / EEW` elements of width `EEW` (no `sext(raw_eew_bits, SEW)` inside loads).
  3. For any zero-cflow uop (`uop_flow_num == 0`), have `LoadUnit` write the preserved `old_vd` / tail policy directly via its completion path and use a single uniform `VLQ` state (`completed = True, squashed = False`).

---

## 3. Cross-File Inconsistencies, Interface Mismatches & Self-Containment Gaps (`P1` / `P2`)

### 3.1 Broken ADR Links & Duplicate ADR Numbering (`Self-Containment`)
- **Locations:** `LSQv2_Block_Spec.md:9, 736`, `LSQv2_LSQParentCL_SubBlock_Spec.md:7`
- **Issue:**
  1. Both `LSQv2_Block_Spec.md:9` and `LSQv2_LSQParentCL_SubBlock_Spec.md:7` link to:
     `[ADR-0044](../superpowers/o3_execute/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md)`
     This file **does not exist** anywhere in the repository (`src/cpu/pyo3/docs/superpowers/o3_execute/adr/` only contains `0041`, `0042`, `0043`, `0044-adopt-lsqv2-31-dcache-request-census.md`, and `0045`).
  2. Worse, `0044` is already assigned to `0044-adopt-lsqv2-31-dcache-request-census.md` (which `LSQv2_Block_Spec.md:7` *also* links as `[ADR-0044]`), creating a duplicate ADR number (`0044`) in the same header paragraph!
  3. This directly violates `LSQv2_Block_Spec.md:736` sweep `(g)` (*"all relative file paths resolve to existing files in the repository"*).

### 3.2 Stale Pre-`Q6(c)` Store Admission Formula in `VectorLSQ` and `VSQ` (`Consistency`)
- **Locations:**
  - `LSQv2_VectorLSQ_SubBlock_Spec.md:112`
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:114`
  - vs. `LSQv2_Block_Spec.md:54, 152, 232`, `LSQv2_LSQParentCL_SubBlock_Spec.md:229–232`
- **Issue:**
  - `Block:54, 152, 232` and `Parent:229–232` (`Q6(c)`) establish that **every** store (scalar, vector, AMO, CMO) enters the `NSQ` at dispatch, so store dispatch admission is gated **solely** on `VSQ-slot-free && NSQ-slot-free` (`avail >= nsLsElem` determines `admitted` vs. `parked` inside the NSQ, never stalling dispatch unless the NSQ is full).
  - However, `VectorLSQ:112` still specifies the superseded pre-`Q6(c)` admission formula:
    `(NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)`!
  - And `VSQ:114` still states: *"Scalar/AMO/CMO stores have `nsLsElem = 1`; vector stores have `nsLsElem = uop_flow_num` and park in the NSQ on credit shortfall"*, implying scalar/AMO/CMO stores do not park in the NSQ.

### 3.3 `W1f` `reserve_credits` Port Arity (`<= 2`) vs. `StoreInsertPorts = 4` + 1 Promotion (`Consistency`)
- **Locations:**
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:72, 179, 182`
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:47, 51`
  - vs. `LSQv2_Block_Spec.md:254, 299`
- **Issue:**
  - `Block:254` and `Block:299` parameterize `StoreInsertPorts = 4` (default `2`, range `1..4`).
  - In a single cycle, up to `StoreInsertPorts` (`4`) dispatched stores can be admitted at `Order 4` (`Parent:179`) **plus** `1` NSQ promotion grant at `Order 5` (`Parent:182`), requiring up to `5` `(vsq_id, nsLsElem)` pairs in `reserve_credits` (`W1f`).
  - Yet `Parent:72` (`W1f`) and `PSQ:47, 51` hard-cap `reserve_credits` at **`<= 2` pairs** (`list[(vsq_id, nsLsElem)] (<=2)`). When `StoreInsertPorts = 4` (or `StoreInsertPorts = 2` with 2 dispatch admissions + 1 NSQ promotion in the same cycle), `W1f` overflows its `<= 2` arity cap.

### 3.4 SMT `tid` Signature Mismatches on Shared Pipeline Units and `StoreSetCL` (`Consistency / Correctness`)
- **Locations:**
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:71, 79, 80, 81, 82, 83, 94, 96, 114, 117`
  - `LSQv2_StoreSetCL_SubBlock_Spec.md:51, 82, 108`
  - `LSQv2_LoadQueueRAR_SubBlock_Spec.md:40`
  - `LSQv2_LoadQueueRAW_SubBlock_Spec.md:40, 41`
  - `LSQv2_LQSupport_SubBlock_Spec.md:39, 41`
- **Issue:**
  1. **`StoreSetCL.violation(store_vsq_id, load_pc)` Missing `tid` (`StoreSetCL:51`, `Parent:81` `W8`):**
     - `StoreSetCL` partitions `storeList[tid][vsq_id]` per thread (`StoreSetCL:69`) and hashes `SSIT` with `xor_fold_hash(pc, tid)` (`StoreSetCL:82`).
     - Yet `W8` (`Parent:81`) and `StoreSetCL:51, 108` define the violation method signature as `violation(store_vsq_id, load_pc)` — **without `tid`!** Without `tid`, `StoreSetCL.violation` cannot index `state_store_list[tid][store_vsq_id]` or compute `xor_fold_hash(load_pc, tid)` when `NumThreads > 1`.
  2. **Merged Calls From Shared `LoadUnit` / `StoreUnit` Pipelines Carry Only a Single Outer `tid`:**
     - `LoadUnit` (`3` lanes) and `StoreUnit` (`2` STA lanes, `2` STD lanes) are **shared** across SMT threads (`Block:148`). In any given cycle, Lane 0 can process a cflow from `tid = 0` while Lane 1 processes a cflow from `tid = 1`.
     - Yet `Parent:160` merges all per-lane emissions into a **single call per target sub-block with a single outer `tid` parameter**:
       - `W1e`: `lrq.generation_alloc(tid, lq_indices)` (`Parent:71`)
       - `W6`: `lrq.enqueue(tid, entries)` (`Parent:79`)
       - `W7`: `rar.alloc_and_query(tid, reqs)` (`Parent:80`)
       - `W9`: `raw.register(tid, loads)` (`Parent:82`)
       - `W23`: `psq.forward_query(tid, queries)` (`Parent:94`)
       - `W25`: `raw.revoke(tid, stores)` (`Parent:96`)
       - `W35`: `vlq.write_resolved_addr(tid, updates)` (`Parent:114`)
     - If Lane 0 (`tid = 0`) and Lane 1 (`tid = 1`) both reach `LoadUnit s2` or `s3` in the same cycle, a single outer `tid` cannot represent both lanes! Either `tid` must be carried inside each element of the `entries`/`reqs`/`queries`/`updates` tuple, or the parent must invoke the method once per active `tid`.

### 3.5 Duplicate & Conflicting Rows in `LSQParentCL` §1.2b `W`-Table (`Consistency`)
- **Locations:** `LSQv2_LSQParentCL_SubBlock_Spec.md:79, 95, 100, 114`
- **Issue:**
  1. **`W6a` vs. `W35` (`write_resolved_addr`):**
     - `W6a` (`Parent:79`) defines `LoadUnit (s2/s3) | VLQ | write_resolved_addr(tid, lq_idx, paddr, byte_mask) | <= 3/cy`.
     - `W35` (`Parent:114`) *also* defines `LoadUnit (s1/s2) | VLQ | write_resolved_addr(tid, updates: list[(lq_idx, paddr, mask, elem_idx)]) | 1 merged call (<=3 updates)/cy`.
     - Not only is the same method listed twice under two different `W`-IDs (`W6a` and `W35`), their signatures (`3`-arg scalar vs. `4`-tuple list including `elem_idx`) and source pipeline stages (`s2/s3` vs. `s1/s2`) differ!
  2. **`W19` vs. `W24` (`PSQ.write_data`):**
     - `W19` (`Parent:95`) defines `StoreUnit (STD s1 / VStd) | PSQ | write_data(tid, vsq_id, cflow_idx, data, mask)`.
     - `W24` (`Parent:100`) defines `StoreUnit (STD s1 / VStd) | PSQ | write_data(tid, vsq_id, elem_group, vs_value, be_mask)` and says `(replaces legacy W19)`.
     - Retaining `W19` as an active row in the 48-row table while `W24` says `(replaces legacy W19)` leaves two incompatible signatures for `PSQ.write_data` in the normative table.

### 3.6 `MergeBuffer` vs. `VLQ` Flow Decrement & `fof` Truncation Mismatch (`Consistency`)
- **Locations:**
  - `LSQv2_MergeBuffer_SubBlock_Spec.md:62, 102, 148`
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:72, 91, 95`
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:88` (`W15`)
- **Issue:**
  - `W15` (`Parent:88`) and `VLQ:72, 91` define `vlq.flow_complete(tid, lq_idx, exc)` (`<= 2/cy`), which decrements `VLQ.outstanding_flows` by `1` on each call (`VLQ:91`).
  - However, `MergeBuffer:62` says `MergeBuffer` tracks its own `state_uop_flows_rem[tid][lq_idx]` and *"emits a completion entry onto `state_completion_q` (`W15`, `<= 2` per cycle) when `state_uop_flows_rem[tid][lq_idx]` reaches `0`"*.
  - If `MergeBuffer` only emits `W15` **once** when `state_uop_flows_rem` reaches `0` (for a uop with `uop_flow_num = 4`), and `VLQ.flow_complete` (`VLQ:91`) decrements `VLQ.outstanding_flows` (initialized to `4`) by `1` per `W15` call, then `VLQ.outstanding_flows` only decrements from `4` to `3` and **never reaches `0`**!
  - Similarly, on a fault-only-first (`fof`) secondary-element exception (`elem_idx > 0`), `MergeBuffer:148` truncates `state_uop_flows_rem` to `0` and emits a single `W15` call, whereas `VLQ:95` only sets `outstanding_flows <- 0` if `exc.valid` is true on `flow_complete`, while `MergeBuffer:148` suppresses `exc` on `elem_idx > 0` (`vl` truncation, no architectural trap)! Thus `VLQ` sees `exc.valid == False` on `W15` and only decrements `outstanding_flows` by `1` instead of zeroing it.

### 3.7 `TestbenchInjection` vs. `Block_Spec` / `Parent` Discrepancies (`Consistency`)
- **Locations:**
  - `LSQv2_TestbenchInjection_Spec.md:19, 36, 48, 88`
  - `LSQv2_Block_Spec.md:455, 672`
- **Issue:**
  1. `TestbenchInjection:19` refers to *"11 sub-block specs (`VSQ`, `PSQ`, `StoreUnit`, `VLQ`, `LRQ`, `LoadUnit`, `MergeBuffer`, `VectorLSQ`, `RAR`, `RAW`, `StoreSetCL`)"*, omitting `LSQParentCL` and `LQSupport` (there are 13 sub-block specs + `Block_Spec` + `TestbenchInjection` = 15 files).
  2. `TestbenchInjection:88` references `commit_store(tid, rob_idx)` in the testbench narrative, whereas the actual port (`TestbenchInjection:36`, `Block:455`) is `commit_store(tid, count)`.

---

## 4. Hardware Implementation Friendliness & Microarchitectural Feasibility

### 4.1 Single-Cycle Whole-Set Vector Coalescing in `StoreUnit s0` (`Critical Timing Hazard`)
- **Location:** `LSQv2_StoreUnit_SubBlock_Spec.md:62, 135–138`
- **What Is Specified:**
  In `StoreUnit s0` (a single cycle), a vector store uop (`vlsu_sta_in`) presents its entire set of up to `MaxElemFlows = 64` (default `16`) element flows (`flow_num <= 64`, `elem_idx`, `vaddr`, `size`, `active`), and `StoreUnit s0` combinationally:
  1. Translates/checks page alignment,
  2. Groups all up to 64 element flows by 16B cacheline (`vaddr >> 4`) into `cflow` records with a 16-entry `elem_to_cflow[0..15]` byte-to-element table per cflow, and
  3. Compresses non-empty cflows into a dense list of up to 16 cflows to advance to `s1` (`<= 2` per cycle).
- **Hardware Impact:**
  Comparing `64` arbitrary 64-bit virtual addresses (`vaddr[63:4]`) pairwise (or even sorting/reducing `16` addresses for `VLEN=128, SEW=8` indexed/strided scatter) in a single cycle alongside TLB lookup is a massive $O(N^2)$ crossbar/comparator tree (`16` to `64` 60-bit comparators + priority encoders + 16x16 muxes).
- **Hardware-Friendly Recommendation:**
  - For **unit-stride** vector stores, cacheline grouping is a simple shift/mask of the base address `base_vaddr[3:0]` (at most `VLEN/128 + 1` consecutive 16B lines per register), which requires zero pairwise address comparators.
  - For **strided and indexed (scatter)** vector stores, decompose elements across multiple cycles in `VectorLSQ` / `StoreUnit s0a` (e.g. `2` or `4` elements per cycle, matching `LoadUnit s0a` which processes at most `<= 4` flows/cycle before `s0b` coalescing in `LoadUnit:55–65`), rather than coalescing all 16–64 element flows in a single `s0` cycle.

### 4.2 Single-Cycle 7-Frontier Prefix Scans Over `VSQSize = 128..512` Coupled to `PSQSize = 64..256` Free-List Nodes (`Critical Timing Hazard`)
- **Locations:**
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:125–155, 212–225`
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:266–285`
- **What Is Specified:**
  Every cycle, `LSQv2` combinationally computes 7 frontier pointers across the `VSQ` (`VSQSize = 128`, up to `512`) and `PSQ` (`PSQSize = 64`, up to `256`):
  1. `visibility_frontier[tid]`: oldest uncommitted `vsq_id` that is NOT (`addr_ready && data_ready && !stale`).
  2. `fwd_ready_frontier[tid]`: oldest uncommitted `vsq_id` that is NOT `addr_ready`.
  3. `raw_safe_frontier[tid]`: oldest `vsq_id` that is NOT (`addr_ready && raw_check_settled`).
  4. `store_drain_frontier[tid]`: oldest committed undrained `vsq_id` with an ready cflow.
  5. `nsq_promo_frontier[tid]`: oldest `parked` NSQ entry.
  6. `psq_resv_ptr[tid]`: credit reservation watermark.
  7. `spec_promotion_frontier[tid]`: oldest uncommitted `vsq_id` blocking speculative promotion.
  Crucially, `PSQ` is **free-list indexed (`ps_idx`), not `vsq_id`-indexed**, and `PSQ` §2 (`PSQ:118–150`) only maintains a per-`vsq_id` counter for `addr_valid_cnt[tid][vsq_id]`. It does **not** maintain per-`vsq_id` counters for `dataValid`, `stale`, or `raw_check_settled`!
- **Hardware Impact:**
  To evaluate `data_ready(vsq_id)` (`all cflows of vsq_id have dataValid && !stale`) for `visibility_frontier` in 1 cycle without per-`vsq_id` counters, hardware would either have to walk the singly-linked list `link_head[vsq_id] -> link_next` for all 128 VSQ entries in parallel (impossible in 1 cycle) or broadcast `PSQSize = 64..256` tags (`vsq_id`) against `VSQSize = 128..512` entries ($256 \times 512$ matrix) followed by a 512-bit circular priority prefix-AND tree!
- **Hardware-Friendly Recommendation:**
  Maintain explicit per-`vsq_id` status bitvectors/counters in `VSQ` (or `PSQ`'s `vsq_id`-indexed side table):
  - `data_valid_cnt[tid][vsq_id]` (incremented on `write_data`),
  - `raw_settled_cnt[tid][vsq_id]` (incremented one cycle after `write_addr`),
  - `any_stale_mask[tid]` (set on `squash` / `retreat`).
  With those 1-bit per-`vsq_id` summary flags (`uop_addr_ready[vsq_id]`, `uop_data_ready[vsq_id]`, `uop_raw_settled[vsq_id]`) registered directly in `VSQSize`-bit vectors, all frontier computations reduce to fast circular thermometer/priority-encoder masks over a single `VSQSize`-bit vector with zero pointer-chasing into `PSQ`.

### 4.3 Intra-Pass Multi-Lane Serialized Victim Search + Chain Walk in `PSQ` (`Critical Timing Hazard`)
- **Location:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:189`
- **What Is Specified:**
  Up to 2 `STA s1` lanes (`W18`) can call `write_addr` in the same cycle. When `psq_free_list` is empty, `PSQ:189` requires:
  1. Scanning the `VSQ` ring from `psq_resv_ptr[tid]` down to `vsq_id + 1` to find the youngest store $V$ with `link_head[V] != null`,
  2. Walking $V$'s singly-linked `link_head[V] -> link_next` chain of up to 16 cflows to free every node in `psq_free_list` and clear `PSQ` entries,
  3. Sweeping all intermediate stores $U \in (V, \text{psq\_resv\_ptr}]$ to free their chains as well, and
  4. Doing this **serially across Lane 0 and Lane 1 within the same cycle** (*"Lane 1 sees the post-Lane-0 `psq_resv_ptr[tid]` and `link_head` table"*).
- **Hardware Impact:**
  Walking a singly-linked list of up to 16 nodes (`link_next`) takes 16 sequential SRAM/mux hops — doing that for multiple stores $U \in (V, \text{psq\_resv\_ptr}]$ and then repeating it for Lane 1 in a single clock cycle is completely unimplementable in synthesizable RTL without storing a `PSQSize`-bit ownership mask per `vsq_id` (or tagging each `PSQ` slot with `vsq_id` and CAM-invalidating all `PSQ` slots with `vsq_id in (V, psq_resv_ptr]` in parallel).
- **Hardware-Friendly Recommendation:**
  Since each `PSQ` entry already stores `.vsq_id` and `.tid` (`PSQ:136`), replace the linked-list walk on victim/retreat/squash with a **parallel age-range comparator across all `PSQSize` slots** (`slot.allocated && slot.tid == tid && is_ strictly_younger(slot.vsq_id, V)`), which produces the `PSQSize`-bit free mask in 1 comparator delay (`O(1)` depth) and ORs it directly into `psq_free_list.state_free_mask`.

### 4.4 Single-Cycle Full-Ring `VLQ` Head Dequeue (`VLQSize = 120..480`) and `state_pending_lq` Associative Lookup
- **Locations:**
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:103`
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:270–274`
- **What Is Specified:**
  - `VLQ:103` states: *"There is no numerical per-cycle cap on the head advance — all contiguously eligible head entries drain in one cycle (`F14`, `R-NEW-8`)."* For `VLQSize = 120` (up to `480`), this requires a 120-to-480-stage priority prefix scan and clearing up to 480 entries in 1 cycle.
  - `Parent:270` (`§3.7 Q-5′`) defines `state_pending_lq[tid]` as a **`VLQSize`-entry** table per thread that performs an associative lookup by `uop_uid` on up to `LoadInsertPorts = 4` loads + `StoreInsertPorts = 4` AMOs per cycle (`8` parallel 64-bit `uop_uid` CAM lookups across `120..480` entries!).
- **Hardware-Friendly Recommendation:**
  - Cap `VLQ` head dequeue at a small power-of-two width per cycle (e.g., `DeqWidth = 4` or `8` entries/cycle, matching dispatch/commit width `4..8`), which cannot become a throughput bottleneck when average dispatch rate is `<= 4` loads/cycle.
  - Index `state_pending_lq` directly by `rob_idx` (or pass `lq_idx` directly with the uop from Dispatch to IQ!) instead of doing an 8-port 64-bit `uop_uid` CAM search across `VLQSize` entries. In fact, in standard O3 pipelines, Dispatch allocates `lq_idx` in the same stage it inserts the uop into the IQ (`Parent:177` Order 3 runs in the dispatch cycle!), so `lq_idx` can be passed directly on the internal Dispatch->IQ bundle without any `state_pending_lq` CAM table at all!

### 4.5 4-Wide Parallel 56-Entry CAM + Oldest-Select in `LoadQueueRAW P1` (`Timing & Area`)
- **Location:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:88–100`
- **What Is Specified:**
  `RAW P1` processes up to `4` store cflows in parallel (`state_p0_buf`, length `<= 4`), each performing a full CAM compare (`paddr[63:4]`, `16-bit byte_mask`, `visibility_frontier <= load.st_vis_snap`, `vsq_id < load.st_ord_snap`, and `rob_idx` age) across `RAWSize = 56` (up to `224`) entries, plus a 4-way youngest-load / oldest-violation reduction.
- **Hardware-Friendly Recommendation:**
  Since `StoreUnit` only has `2` `STA` lanes (`<= 2` scalar cflows/cycle in the common case, and coalesced vector cflows from the same store share the same `vsq_id` and `rob_idx`), sizing `RAW P1` to `2` store cflow ports per cycle (with a 2-entry `P0` buffer or 2-cycle drain when two 2-cflow cross-line stores coincide) cuts the `RAW` CAM read/compare hardware and oldest-select tree in half with negligible IPC impact.

### 4.6 Unarbitrated Multi-Beat Direct VRF Partial Writes in `MergeBuffer` (`Port Contention`)
- **Location:** `LSQv2_MergeBuffer_SubBlock_Spec.md:97, 102`
- **What Is Specified:**
  Under `§20 G-35`, `MergeBuffer` has no payload storage (`state_merge_buf` is eliminated) and writes directly into `VRF[dest_vec_reg]` on every arriving vector load cflow (`<= 3` from `LoadUnit s3` via `W14` + `<= 2` from `LoadDCacheResp` via `W17` = up to **5 cflow arrivals in the same cycle**!).
  Furthermore, on the first arriving cflow of a uop, `MergeBuffer:97` requires writing the **entire** `VLEN`-bit register (`old_vd` + `0`/agnostic fill + arriving elements), while subsequent cflows perform read-modify-write / byte-masked writes to `dest_vec_reg`.
- **Hardware Impact:**
  A physical Vector Register File (`VRF`) in RTL does not have 5 independent arbitrary byte-masked write ports dedicated solely to vector loads (on top of VALU writeback ports). If `LoadUnit s3` delivers 3 hits (`W14`) and `LoadDCacheResp` delivers 2 refills (`W17`) in the same cycle targeting different `dest_vec_reg`s — and `MergeBuffer` has **zero payload storage** (`MergeBuffer:43, 62`) — excess arrivals cannot be buffered!
- **Hardware-Friendly Recommendation:**
  Either:
  1. Arbitrate/cap `LoadUnit s3` vector hit completions + `LoadDCacheResp` vector refills to the physical VRF write-port budget (e.g., `<= 2` VRF writes/cycle, stalling/backpressuring `LoadDCacheResp.ready` or `LRQ` issue when both ports are busy), or
  2. Retain a small staging FIFO (e.g. 4–8 x 16B beats) in `MergeBuffer` to absorb same-cycle `s3` + refill bursts and serialize them onto 1–2 VRF write ports.

---

## 5. Document Clarity, Maintainability & Diagnostic Gate Audit

### 5.1 Inline Strikethrough Archaeology (`Clarity`)
Across the 15 specification files, there are **hundreds of inline `~~struck-through~~` passages** layered on top of each other from waves `F01–F20`, `R-NEW-1..14`, `Q1–Q6(d)`, and `§20 G-26..G-51`, alongside conversational self-corrections embedded directly in normative rules (e.g., `"Wait — in RVV 1.0..."` at `MergeBuffer:168`, `"Wait — if a uop has zero active cflows..."` at `MergeBuffer:148`, `"Wait — if EEW > SEW..."` at `MergeBuffer:193`).
- Several paragraphs exceed **3,000–6,000 characters on a single line** (e.g., `PSQ:189`, `PSQ:197`, `Parent:248`, `MergeBuffer:97`, `MergeBuffer:148`), mixing active rules, struck-through superseded rules, and rationale for why previous rules were wrong.
- As demonstrated in Section 2 (Bugs 1–8), this edit style caused authors to append contradicting rules at the end of a paragraph without updating the beginning of the same paragraph (e.g., `PSQ:189` and `MergeBuffer:90` vs `168`).
- **Recommendation:** Strip all `~~...~~` struck-through text and `"Wait — ..."` conversational fragments from the normative body of all 15 files, moving historical rationale into ADR documents or a dedicated `Appendix: Revision History`.

### 5.2 Verification of the Three Diagnostic Gate Scripts (`Consistency`)
Running the three diagnostic scripts referenced in `LSQv2_Block_Spec.md` §7.2 (`Block:688–725`) against the current workspace yields:

| Gate Script | Actual Script Output | What `LSQv2_Block_Spec.md` Claims | Status Discrepancy |
| :--- | :--- | :--- | :--- |
| **Gate 1 (`open_flag_census.py`)** | `FAIL`: `live=16 suppressed=341 unregistered=16` (16 unregistered live flag tokens in neighbor specs `MemDepPredictor`, `UnifiedQueue`, `Rob`, `Sbuffer`, `Dcache`, `Backend` referencing `LSQv2`) | `Block:691` claims: *"Zero-open-flag invariant holds on the current tree (`live=0 unregistered=0`, `suppressed=272`)."* | **Stale Claim in `Block:691`:** Gate 1 currently **FAILS** (`exit code 2`) because 16 `LSQv2` cross-references added to neighbor specs were not registered/resolved in `open_flag_census.py`. |
| **Gate 2 (`wrow_census.py`)** | `PASS`: `rows=48 ok=48 mismatch=0 unresolved=0` | `Block:34` banner claims: *"Gate 2 (`wrow_census.py`) currently reports 14 mismatch + 6 unresolved across the 38-row W-table"* and `Block:692` claims *"38 rows ... 14 mismatch + 6 unresolved"*. | **Stale Banner in `Block:34` & `Block:692`:** Gate 2 actually **PASSES** (`48/48 OK`), but the top-of-file warning banner in `LSQv2_Block_Spec.md:34` and note in `Block:692` were never updated after the W-table reconciliation! |
| **Gate 3 (`applied_form_census.py`)** | `PASS`: `rules=14 pass=14 fail=0` | `Block:693` claims `PASS`. | **Consistent.** |

---

## 6. Per-File Review Summary Across All 15 Specification Files

| # | File | Key Findings & File-Specific Issues |
| :--- | :--- | :--- |
| 1 | `LSQv2_Block_Spec.md` | - Broken link to `../superpowers/o3_execute/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md` and duplicate `[ADR-0044]` numbering (`line 9`).<br>- Stale Gate 1 / Gate 2 status claims in banner (`line 34`) and §7.2 (`lines 691–692`).<br>- `psq_resv_ptr` inclusive check (`line 57`) conflicts with reset `= 0` and `+1` advance.<br>- Cross-uop `dest_vec_reg` VRF initialisation claim (`line 76`) conflicts with per-uop register renaming and `MergeBuffer:148`.<br>- `W30 uop_drained` defined at accept (`line 596`), causing lost deallocation with `F05(d)` `resp_pending` (`VSQ:122`). |
| 2 | `LSQv2_LSQParentCL_SubBlock_Spec.md` | - Broken link to `0044-lsqv2-orb-elimination-by-nsq-replay.md` (`line 7`).<br>- `W1f` `reserve_credits` capped at `<= 2` (`line 72`) vs `StoreInsertPorts = 4` + 1 promotion.<br>- Duplicate rows `W6a`/`W35` (`write_resolved_addr`, `lines 79, 114`) and `W19`/`W24` (`write_data`, `lines 95, 100`).<br>- Single outer `tid` on merged calls from shared units (`lines 71, 79–83, 94, 96, 114`); missing `tid` on `W8 StoreSetCL.violation` (`line 81`).<br>- Missing `W`-rows for `replay_kill`, `resp_pending` set/clear, and IQ entry cancel.<br>- `Order 5` (`line 131, 182`) only promotes `parked` entries, never advancing `psq_resv_ptr` for dispatch-`admitted` stores.<br>- `Order 8c` (`line 187`) fires `cancel_return` on all 3 VSQ landings (including normal drain!).<br>- `§3.7 Q-5′` (`line 270`) requires an 8-port 64-bit `uop_uid` CAM across `VLQSize = 120..480` entries. |
| 3 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | - `cancel_return` (`lines 55, 58`) double-returns credits on normal drain (`Landing (a)`) and overlaps `PSQ.squash` (`line 199`).<br>- `psq_resv_ptr` reset `= 0` (`line 121`) + inclusive check (`line 181`) + vacuous retreat when `W == psq_cmt_ptr` (`lines 189, 197`).<br>- `eorn` threshold `free_credits > IORN - eorn` (`line 179`) has inverted algebra (`IORN = PSQSize`).<br>- Self-contradictory STA wait vs NSQ-only wait in `line 189`, and livelock between immediate credit return and `FL-2` (`<= 4`/cy) `psq_free_list` drain.<br>- Data-only park reuse (`line 197`) collides with `elem_to_cflow` in two-tenant `data` (`lines 136, 185`), lacks bank alignment, and fails on 2-cflow cross-line stores.<br>- `§20 G-26` out-of-order drain pop (`line 241`) + immediate `F05(d)` slot recycle (`line 260`) corrupts `link_next` pointers.<br>- Single-bit `resp_pending` mutation (`lines 260, 262`) lacks a port and races on multi-beat uops. |
| 4 | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | - `uop_drained` 1-cycle pulse at accept (`line 100`) is dropped when `resp_pending == True` (`lines 122–123`) because `state_entries` (`line 245`) has no latched `drained` bit.<br>- Stale pre-`Q6(c)` text at `line 114` implying only vector stores park in NSQ.<br>- Landing (c) async cancel-mark (`lines 122, 125, 172`) has no trigger signal to free marked entries and fails to rewind `state_enq_ptr` before post-redirect dispatches. |
| 5 | `LSQv2_StoreUnit_SubBlock_Spec.md` | - 1-cycle whole-set vector coalescing across up to 64 flows in `s0` (`lines 62, 135`) is a severe RTL timing bottleneck.<br>- `chain-fully-arrived` (`lines 95, 170`) is undeclared in `LSQParentCL` and claims same-cycle `STA s1 -> STD s1` visibility.<br>- No hold/retry mechanism specified in `line 154` when `write_addr` triggers a victim search whose freed slots take 1+ cycles (`FL-2`) to enter `psq_free_list`. |
| 6 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | - `Q6(d)` fresh `enq_alloc` for re-promoted AMO (`lines 18, 25, 37`) breaks `VLQ` ring program order, causing younger branch squashes to kill older unsquashed AMOs.<br>- `replay_kill` (`lines 42, 125, 165`) contradicts itself on `allocated = False` (line 42) vs `allocated = True` waiting for `lq_free_edge` (line 165), creating either a ring hole that stops `state_deq_ptr` or an infinite wait when no `LRQ` entry exists.<br>- Uncapped full-ring dequeue scan (`line 103`) over `120..480` entries in 1 cycle. |
| 7 | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | - `replay_kill` (`lines 48, 181`) has no `W`-table row in `LSQParentCL`.<br>- Single outer `tid` on `generation_alloc(tid, lq_indices)` (`line 36`) and `enqueue(tid, entries)` (`line 38`) breaks when shared `LoadUnit` lanes carry different SMT threads in the same cycle. |
| 8 | `LSQv2_LoadUnit_SubBlock_Spec.md` | - Vector shift-register early-complete (`line 217`) fails to cancel or emit `fu_nack` when an earlier cflow $C_0$ replays before $C_{k-1}$ enters `s0b` (or before cycle $E$).<br>- `expected_data = s2_cycle + L1_HIT_LAT` (`lines 217–218`) double-counts pipeline stages.<br>- Cross-uop `dest_vec_reg` VRF initialisation claim (`lines 127, 130`) contradicts per-uop physical register renaming.<br>- `replay_kill` (`Q6(d)`) does not kill an in-flight `LoadUnit` pass (`line 89`). |
| 9 | `LSQv2_MergeBuffer_SubBlock_Spec.md` | - Direct contradiction on `SEW != EEW`: `line 90` packs `SEW/EEW` memory elements into one `SEW` element, while `lines 107, 168, 193` apply `sext(raw_eew_bits, SEW)` and raise `ValueError` on `EEW > SEW` (and both misstate RVV 1.0 Section 7.3 load `EEW` semantics).<br>- Unarbitrated direct VRF writes (`lines 97, 102`) for up to 5 arriving beats/cycle (`3` from `W14` + `2` from `W17`) with zero payload buffer.<br>- Emitting `W15` only once when `state_uop_flows_rem == 0` (`line 62`) vs `VLQ.flow_complete` decrementing `outstanding_flows` by `1` per call (`VLQ:91`).<br>- Contradiction between `line 148` and `line 186` on `vstart_resume` vs `vl == 0` zero-cflow completion (`squashed = False` vs `True` while claiming the DUT need not distinguish them). |
| 10 | `LSQv2_VectorLSQ_SubBlock_Spec.md` | - Stale pre-`Q6(c)` store admission formula at `line 112` (`(NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ ...`).<br>- Narrowing load description (`EEW > SEW`, `line 140`) directly contradicts `MergeBuffer:193` (`ValueError` on `EEW > SEW`). |
| 11 | `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | - Single outer `tid` on `alloc_and_query(tid, reqs)` (`line 40`) breaks when shared `LoadUnit s2` lanes belong to different SMT threads.<br>- Relies on `lq_idx` circular age order (`line 62`), which is broken by `Q6(d)` fresh `lq_idx` allocation for re-promoted AMOs. |
| 12 | `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | - Single outer `tid` on `register(tid, loads)` (`line 40`) and `revoke(tid, stores)` (`line 41`).<br>- 4-wide parallel 56-to-224-entry CAM + oldest-select in `P1` (`line 88`) is a heavy timing/area hotspot. |
| 13 | `LSQv2_StoreSetCL_SubBlock_Spec.md` | - `violation(store_vsq_id, load_pc)` (`lines 51, 108`) omits `tid`, making it impossible to index `state_store_list[tid][store_vsq_id]` (`line 69`) or compute `xor_fold_hash(pc, tid)` (`line 82`) when `NumThreads > 1`. |
| 14 | `LSQv2_LQSupport_SubBlock_Spec.md` | - `FreeList` `FL-2` rule (`line 46`, draining `state_free_mask` at `<= 4` indices/cycle usable at `t + 1`) interacts fatally with `PSQ` self-replay and victim search (`PSQ:189`), which assume freed PSQ slots are immediately available when `free_credits` updates. |
| 15 | `LSQv2_TestbenchInjection_Spec.md` | - Counts "11 sub-block specs" instead of 13 (`line 19`).<br>- Uses `commit_store(tid, rob_idx)` in prose (`line 88`) instead of `commit_store(tid, count)` (`line 36`). |

---

## 7. Prioritized Actionable Recommendations

1. **[P0 — Fix `Q6(d)` AMO Re-Promotion in `VLQ` / `Parent` / `LRQ`]:**
   Do **not** allocate a fresh `lq_idx` when an older AMO re-promotes from the `NSQ`. Retain its original dispatch-assigned `lq_idx` in `VLQ` (preserving `VLQ` ring order and branch `lq_snap` checkpoints), reset its `completed` / `outstanding_flows` fields in place, invalidate any `LRQ` cflows matching `(tid, lq_idx)`, and kill any in-flight `LoadUnit` pass matching `(tid, lq_idx)`.
2. **[P0 — Fix `psq_resv_ptr`, Retreat Credits, and `eorn` in `PSQ` / `Parent`]:**
   - Make `psq_resv_ptr[tid]` an **exclusive** upper bound (`vsq_id < psq_resv_ptr[tid]`), advancing `psq_resv_ptr[tid] <- vsq_id + 1` on **both** dispatch-time credit admission (`admitted`) and NSQ promotion grant (`parked -> admitted`).
   - Fix `eorn` admission check to `free_credits - nsLsElem >= eorn` consistently in `PSQ:179` and `Parent:232`.
   - Gate NSQ promotion on both `avail_credits >= head.nsLsElem` **and** `psq_free_list.free_count >= head.nsLsElem` so `FL-2`'s `<= 4`/cycle free-list drain never causes immediate re-issue into an empty `psq_free_list`.
   - On `psq_resv_ptr` retreat, explicitly return `nsLsElem[U]` for un-allocated (`link_head == null`) `admitted` stores in the retreat window, and squash/NACK any in-flight `STA s0` pass whose `vsq_id` was retreated past `psq_resv_ptr[tid]`.
3. **[P0 — Fix `F05(d)` `uop_drained` / `resp_pending`, `cancel_return`, and `§20 G-26` in `VSQ` / `PSQ` / `Parent`]:**
   - Add a latched `all_beats_accepted: bool` bit and an `inflight_dcache_resps: uint5` counter to each `VSQ` entry (with explicit `W`-table rows), and free the `VSQ` entry when `all_beats_accepted && inflight_dcache_resps == 0`.
   - Gate `Order 8c` (`psq.cancel_return`, `W36`) strictly on **squash/cancel deallocation** (never on normal drain `Landing (a)`!), and perform `VSQ` squash deallocation and `state_enq_ptr` rewind synchronously in `Order 8b/8c`.
   - Either drain committed `PSQ` nodes strictly from `link_head` or splice `prev.link_next <- curr.link_next` when popping an interior node under `§20 G-26`.
4. **[P0 — Replace PSQ Data-Only Park with `StoreUnit.state_std_park`]:**
   Buffer all pre-STA and partial-STA `STD`/`VStd` payloads in `StoreUnit.state_std_park` until all `STA s1` cflows of `vsq_id` have allocated their `PSQ` slots (`addr_valid_cnt[vsq_id] == psLsElem_latched[vsq_id]`). This eliminates the two-tenant `elem_to_cflow` / `vs_value` overwrite bug, unaligned bank-mapping bug, and 2-cflow cross-line data loss.
5. **[P0 — Fix Vector Load Early-Complete & RVV 1.0 `EEW` Semantics in `LoadUnit` / `MergeBuffer` / `VectorLSQ`]:**
   - Track a per-uop sticky replay flag across cflows $C_0 \dots C_{k-1}$ so an earlier cflow miss suppresses `state_vec_early_sr` seeding or triggers `fu_nack` at $C_{k-1}$'s `s3`.
   - Remove the contradictory `SEW != EEW` packing / `sext(raw_eew_bits, SEW)` prose from `MergeBuffer` and `VectorLSQ`, aligning with RVV 1.0 Section 7.3 (`EEW`-wide memory elements land directly in `EEW`-wide destination register elements).
   - Align `MergeBuffer` `W15` emission with `VLQ.flow_complete` (either emit `W15` per completed cflow or pass `completed_flows` count to zero `VLQ.outstanding_flows`).
6. **[P1 — Reconcile Cross-File Signatures, Links, and Gate Scripts]:**
   - Include `tid` in `StoreSetCL.violation(tid, store_vsq_id, load_pc)` (`W8`), and carry per-item `tid` inside merged list calls from shared `LoadUnit`/`StoreUnit` lanes (`W1e, W6, W7, W9, W23, W25, W35`).
   - Increase `W1f` `reserve_credits` arity to `<= StoreInsertPorts + 1` (`<= 5`).
   - Remove duplicate rows `W6a` and `W19` from `LSQParentCL` §1.2b.
   - Fix the broken `0044-lsqv2-orb-elimination-by-nsq-replay.md` links in `Block:9` and `Parent:7`, update `VectorLSQ:112` and `VSQ:114` to the `Q6(c)` admission rule, update the stale Gate 1/2 claims in `Block:34, 691–692`, and resolve the 16 unregistered neighbor-spec flags reported by `open_flag_census.py`.
7. **[P2 — Improve RTL Timing & Clean Up Inline Strikethrough History]:**
   - Decompose strided/indexed vector store coalescing across `s0a -> s0b` (`<= 4` flows/cycle), add per-`vsq_id` summary bits (`uop_data_ready`, `uop_raw_settled`) to avoid pointer-chasing in the 7 frontier scans, replace linked-list victim/retreat freeing with a parallel `vsq_id` age-range clear across `PSQSize` slots, and cap `VLQ` head dequeue to `4..8` entries/cycle.
   - Strip all `~~...~~` struck-through history and conversational fragments from the 15 specification files so only the active normative specification remains.

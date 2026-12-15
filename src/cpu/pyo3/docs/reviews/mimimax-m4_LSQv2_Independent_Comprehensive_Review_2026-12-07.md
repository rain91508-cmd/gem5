# LSQv2 Specification Set — Independent Comprehensive Review

**Date:** 2026-12-07
**Scope:** `block_spec_cl_ste100/LSQv2*` — 15 files, 4,193 lines, ~975 KB
**Reviewer:** independent; single-agent, no sub-agents
**Independence statement:** This review read only the 15 `LSQv2*` files in `block_spec_cl_ste100/`. It did **not** read `block_spec_cl/LSQv2*` (the original copy), did **not** read `COVERAGE_LEDGER.md`, and did **not** read any other reviewer's report under `reviews/`. Every finding below is derived from the 15 files alone.

---

## 0. Method

1. Read all 15 files end-to-end (no sampling, no skimming).
2. Built a cross-reference graph of every named interface, invariant, width, frontier, and per-cycle bound.
3. Checked each cross-reference for: existence of the cited target, agreement of the cited rule, agreement of the width/bound, and agreement of the intra-pass ordering.
4. Re-derived the load-bearing correctness arguments (RAW matched-delay pair, `sta_done` vacuity, I19 no-alias, cflow bound, credit conservation, TLBI structural freshness, RAR born-released fold, early-complete NACK timing) from first principles rather than accepting the spec's own proof.
5. Estimated state bits and per-cycle comparator counts for the dominant structures to ground the hardware-friendliness verdict.

**Files read (line counts):** Block 764 · Parent 342 · PSQ 384 · LoadUnit 305 · StoreUnit 285 · LRQ 277 · VSQ 265 · VLQ 223 · VectorLSQ 208 · TestbenchInjection 203 · MergeBuffer 198 · RAW 192 · StoreSetCL 192 · RAR 187 · LQSupport 168.

---

## 1. Verdict

**The architecture is sound and unusually well-reasoned. It is not yet implementable as written.**

The conceptual core is strong: the cflow abstraction, the `sta_done` vacuity fix, the sign-of-subtraction age predicate with a single definition home, the liveness gate on stale targets, the structural (epoch-free) TLBI freshness scheme, and the RAW matched-delay pair are all correct and several are genuinely subtle. The `uop_id` / architectural-pair split, the I19 span-vs-holding distinction, and the three-branch cancel-return are the kind of reasoning that usually only appears after a first implementation fails.

Against that, the review found **8 high-severity defects**, of which **5 are functional-correctness or unformable-mechanism problems** and **3 are mechanism/state gaps that make a stated feature unimplementable**. A further **38 medium findings** cover cross-spec contradictions, I5 violations, under-specified state, and sizing errors. **18 editorial findings** cover numbering gaps, dead fields, and naming.

The defects cluster in three places:

- **The store data/address hand-off** (H2, H3, H4, H5): `elem_set` tenancy, the park-first predicate, park evictability, and partial-run victims. Four independent problems in the same 200 lines of PSQ/StoreUnit.
- **The retire/commit gate** (H1): `psq_cmt_ptr` omits the RAW-check conjunct, so Commit can advance `rob_head` past a store the rob-keyed retire walk can then never retire. This is a deadlock.
- **The vector first-fault path** (H6, H7): the truncation squash is unformable (missing ROB frontiers) and multi-sibling faults have no re-truncation.

**Hardware-friendliness verdict: interfaces yes, arithmetic no.** The interface discipline (single call per interface per cycle, vec payloads, one width home, symbolic widths, explicit per-cycle bounds, no `id()`-keyed scheduling) is good and will translate cleanly. The state is modest (~100 Kbits estimated). But three things will not survive RTL: the **seven single-cycle prefix folds over 128 VSQ entries** whose per-entry facts require PSQ-array reductions, the **64-bit byte-present mask CAM instantiated twice**, and **`DTLBPorts = 7` with "no arbitration exists"**. The first is the single largest RTL risk in the set.

**Recommendation:** the 5 functional defects (H1–H5, H7) must be fixed before implementation. H6 and H8 are cheap. Of the 16 improvement proposals, **P6 (elem_set → elem_mask + min_elem) is the highest-value single change**: it fixes H2 and removes area at the same time. **P1 and P2 are zero-area performance wins** and should be adopted immediately.

### Finding counts

| Severity | Count | Meaning |
|---|---|---|
| **High** | 8 | Functional-correctness defect, deadlock, or a mechanism that cannot be formed as specified |
| **Medium** | 38 | Cross-spec contradiction, I5 violation, under-specified state, sizing error, or a real avoidable cost |
| **Low** | 18 | Numbering gaps, dead fields, naming, missing machine-checkable constraints |
| **Proposals** | 16 | Concrete performance / area changes with estimated effect |

---

## 2. High-severity findings

### H1 — `psq_cmt_ptr` commit gate lets `rob_head` pass an unretired store; the rob-keyed retire walk can then never retire it (deadlock)

**Where:** Parent §3.4 (`psq_cmt_ptr` row, "ROB commit is gated past `psq_cmt_ptr`"), VSQ §3.2 #1b, PSQ §3.8, VSQ §2.

**The chain:**

1. Parent §3.4 publishes `psq_cmt_ptr` and states: "The consumers are the ROB commit gate (Commit §3.2) and NSQ-holder release (§3.6)."
2. PSQ §3.8 defines `psq_cmt_ptr` as the full-residency fold: "It advances only over entries with `sta_done` set whose cflows are all currently PSQ-resident, or `drained`." VSQ §2 confirms: "**Unlike `retire_ready`, `psq_cmt_ptr` does not wait on RAW check completion.**"
3. VSQ §3.2 #1b keys the retire walk on `rob_head`: "Walks from `state_retire_ptr` **while `rob_idx` matches the retiring head instruction** (keyed by `rob_head` via Parent §1.2a)."
4. `retire_ready` *does* include `raw_check_complete`, which settles ≥ 3 cycles after the cflow's fire (RAW P0–P3, PSQ §4).

**The failure:** a store whose cflows are PSQ-resident but whose RAW check is still in P0–P3 satisfies `psq_cmt_ptr` and fails `retire_ready`. Commit therefore advances `rob_head` past it. The next `retire_walk` starts at `state_retire_ptr` (that store), finds `entries[i].rob_idx ≠ rob_head`, and stops — "Stops at the first entry failing conjuncts 1–3 **or outside the retiring instruction**". The store is never retired, `set_can_wb` never fires for it, its cflows never drain, and the ROB head is stuck at a younger instruction while an older store is unretired. The 3-cycle RAW window is exactly the width of the hole.

**Why it is not caught by the walk's asserts:** VSQ §3.2 #5 raises on "an unallocated entry (hole) or an already-`retired` entry at the walk head" — neither applies. The entry is allocated and unretired; the walk simply declines to evaluate it.

**Fix (two options, either works):**

- **(a) Publish the right gate.** Add a `store_retire_ready` publication that is `retire_ready ∧ executed` for the head instruction, and gate ROB commit on that. `psq_cmt_ptr` keeps its legitimate consumer (NSQ-holder release, Parent §3.6 rule 6).
- **(b) Make the walk key tolerant.** Walk while `is_not_before(entries[state_retire_ptr].rob_idx, rob_head)` (at-or-older), not `==`. An older store then retires late but correctly. Cheaper, but it makes the walk's semantics "catch up", which interacts with `commitWidth > 1`.

**Recommendation:** (a). The commit gate should name the same predicate the walk consumes; two near-identical folds with different conjuncts is the root cause.

---

### H2 — `elem_set` is transient, but the ordered-uop drain reads it (the `ordered` store path is unimplementable)

**Where:** PSQ §3.5 (ordered-uop carve-out) vs PSQ §2 (`data` row).

**PSQ §3.5:** "**The ordered-uop carve-out:** an ordered uop defers while a resident sibling has a lower minimum element index. **A sibling's minimum element index is the first slot of its `elem_set`.**"

**PSQ §2, `data` row:** "**Two-tenant buffer:** between `write_addr` and `write_data`, a fresh entry holds its `elem_set`... The STD routing loop reads `elem_set` before any same-cycle `write_data` overwrites the buffer (read-before-write). **No reader except STD routing touches the buffer while `dataValid = False`.**"

**The conflict:** drain eligibility is `allocated ∧ drain-marked ∧ (allValid ∨ has_exception ∨ sc_failed ∨ nc_sc_ready)` where `allValid := addrValid ∧ dataValid`. So at drain time `dataValid = True`, the buffer holds store bytes, and `elem_set` is gone. PSQ §2 explicitly forbids any reader other than STD routing. The ordered-uop deferral has **no data source**, and no per-entry `min_elem` field exists in PSQ §2's field list.

This makes the `ordered` store path (RVV indexed-ordered, `vsoxei`/`vsuxei` with the shape's `ordered` bit set — VectorLSQ §4.1 #6, StoreUnit §3.1a's `ordered` shape field) unimplementable as written. VectorLSQ §4.1 #6 also says "An ordered uop drains at most one beat in each cycle", which depends on the same missing datum.

**Fix:** add a persistent per-entry `min_elem` (`ElemIdxW` bits) to PSQ §2's `ctrl` record, written at `write_addr`, and point §3.5's carve-out at it. Better: adopt **P6** (replace `elem_set` with `elem_mask` + `min_elem`), which fixes this and removes area.

---

### H3 — Park-first predicate uses `cflow-resident`, which is false for a fully-arrived chain containing a stale/Nacked cflow; the park is never consumed and the data is stranded

**Where:** StoreUnit §3.3 #1 (scalar), StoreUnit §3.5 #2 (vector), PSQ §1.2, PSQ §3.2 (a).

**StoreUnit §3.3 #1:** "**Park-first (scalar arm):** before iterating, read parent-published `cflow-resident` for `(tid, vsq_id)`... **If the chain is null or partial, take one PSQ data-only park** holding the whole value instead of iterating."

**PSQ §1.2:** "`cflow-resident` = `sta_done[(tid, vsq_id)]` ∧ `addr_arrived_cnt[(tid, vsq_id)] == psLsElem_latched[(tid, vsq_id)]` ∧ **every cflow of the uop has a real PSQ entry, none stale or Nacked**."

**The conflict:** the predicate the code reads (`cflow-resident`) is not the predicate the prose acts on ("chain null or partial"). A chain that is fully arrived but has one stale or Nacked cflow reads `cflow-resident = false` and takes the park branch. But the park is consumed only by PSQ §3.2 (a): "**STA-consumed** — the uop's STA lands, and the parked data is consumed into the real entries." The STA already landed. No edge consumes the park.

**Consequence:** the Nacked/stale cflow never receives `write_data`, so `dataValid` never sets on it. `allValid` stays false → `data_ready` never advances (every `C_FF` waiter behind it stalls indefinitely) and the entry is never drain-eligible. The park entry itself leaks until a cancel-mark, retreat removal, or replay-free victim — and parks are excluded from victim selection (see H4).

**Fix (either):**

- **(a)** Change the park-first predicate to the arrival-count term: `addr_arrived_cnt == psLsElem_latched`. That is the actual "chain null or partial" test and is unaffected by staleness.
- **(b)** Add a park-consumption edge on PSQ §3.9's fresh-result handler, so a park taken for a Nacked cflow is consumed when the cflow re-translates.

**Recommendation:** (a). It is a one-line predicate change and matches the prose.

---

### H4 — Data-only parks are un-evictable and break the `free_credits` / `psq_free_list` correspondence; a park-heavy PSQ wedges

**Where:** PSQ §3.1 (victim selection), PSQ §3.2 (park Nack + four release events), PSQ §2 (`psq_free_list` row), PSQ §3.0 (single owner).

**Three interlocking problems:**

1. **Parks are excluded from victim selection.** PSQ §3.1: "Eligible victims include stale, Nacked, SC, CBO, device, and NC entries, but **never data-only entries** (§2)."
2. **A park takes a slot with no credit.** PSQ §3.0: "The park allocates a slot without a reservation, and its releases return slots to the free list only." PSQ §3.2: "**None of the four moves `free_credits`**."
3. **The stated invariant is therefore false.** PSQ §2's `psq_free_list` row: "Empty exactly when `free_credits` stands at the over-reserve floor." With parks, `free_credits` can sit at its maximum (all 80 free) while the free list holds 0 slots.

**The wedge:** a park Nack triggers the replay search with the parking uop as `W` (PSQ §3.2). The search cannot evict parks. "An empty search result cancels the park... The uop takes a fresh re-promotion through the NSQ." The re-promoted uop re-delivers STD, parks again, Nacks again, cancels again — a livelock, with `eorn` debited on every pass (saturating at 0, which then tightens admission to `free_credits ≥ IORN`).

Worst case: 64 parks occupy every slot; a 65th uop's STA needs a slot; the search finds no victim; the store self-replays. The parked uops can only release their parks by STA-ing, and a **cross-line** parked uop needs one slot *beyond* its park ("A partial-chain consumption reuses the entry for the arrived prefix"), so a cross-line store in a park-full PSQ has no path forward.

**Fix (any of):**

- **(a) Make parks evictable.** A park holds only data and no address; evicting it means the uop must re-deliver STD, which is exactly what the NSQ re-promotion does. This is the cleanest fix and removes the livelock.
- **(b) Cap park occupancy.** `park_count ≤ PSQSize/4`, Nack beyond it, and reserve the cap outside the credit pool.
- **(c) Reserve park slots.** `park_slots = PSQSize/8` held outside both the credit pool and the `write_addr` free list, and state the `free_credits`/`free_list` invariant against the reduced pool.

**Recommendation:** (a), plus correcting the §2 `psq_free_list` invariant to state the park term explicitly.

---

### H5 — Partial-run STA victims and mid-run PSQ-full are unhandled; the only stated behaviour is a hard raise

**Where:** PSQ §3.1 (victim selection, replay-free, asserts), StoreUnit §3.2 #1a, PSQ §3.1 (window cancel).

**PSQ §3.1 victim selection:** "The victim is the youngest VSQ id in `(W, psq_resv_ptr]` with `canWB` clear and a non-null `link_head`. **Partial runs and chains with unarrived holes are eligible.**"

**PSQ §3.1 asserts:** "the release, the latch, and the `sta_done` set each fire exactly once per uop. **A second STA presentation of the same uop after its release is a protocol bug and raises.**"

**The conflict:** a partial run means the uop still holds its STA pipeline — "A uop therefore holds its STA pipeline for `psLsElem` cycles, one cycle per cflow" (PSQ §3.1). So `write_addr` calls are still in flight in the StoreUnit when the replay-free fires. Those calls land after the free, allocate fresh entries, prepend to `link_head`, and re-present a uop whose release already fired — which the spec declares a hard raise. The state left behind is worse than a raise: `sta_done` was cleared at replay-free, so the resurrected chain has `sta_done = 0` with a non-empty link list, which no fold can advance.

The **window-cancel** arm has the same hole: "Window cancel: retreat cancels every non-draining granted entry in `(target, old psq_resv_ptr]`, even on a vacuous retreat." A cancelled entry may have an in-flight STA pass.

The **self-replay** arm has it too: "On an empty result, this store self-replays and waits STA-side until drain frees room for its run" (StoreUnit §3.2 #1a). If the uop's first `write_addr` already landed, the release already fired and the re-STA raises.

Note that PSQ §3.7's three-branch cancel-return *does* handle the partial-run credit arithmetic correctly ("`nsLsElem_resv − k` before the release fires"), so the credit side is fine — it is the STA-pass side that is missing.

**Fix (either):**

- **(a)** Require `addr_arrived_cnt == psLsElem_latched` for victim eligibility. A uop whose STA run is complete has no in-flight `write_addr` and is safely evictable. This narrows the victim pool but removes the hole.
- **(b)** Add a per-uop `replay_freed` kill mark that the StoreUnit's STA pass reads (the same shape as the redirect kill filter, StoreUnit §3.9) and that PSQ `write_addr` drops on. PSQ §3.1 already has the analogous rule for cancel marks: "A `write_addr` call that names a slot already cancel-marked by `redirect_clean` drops the write."

**Recommendation:** (b) for completeness, (a) as the minimum. If only one is affordable, (a).

---

### H6 — The MergeBuffer's truncation squash cannot be formed (missing ROB frontiers) and inverts the W13 role

**Where:** MergeBuffer §3.3 (truncation squash source), MergeBuffer §3.4 #3, Parent §3.2, Block §6.6.

**MergeBuffer §3.3:** "**Truncation squash source:** on §3.4 #3 first-fault truncation with `vta = 0`, MergeBuffer emits `(tid, boundary_rob_idx, include_inst=False)` onto Parent §1.2b W13 (squashing strictly younger instructions with no trap)."

**Parent §3.2:** "Commit emits one squash emission. The parent writes the mark to every child in the same pass. **The canonical emission spelling is `(boundary_rob_idx, vsq_snap, lq_snap, include_inst)`.**" And the range rows (orders 1–3) require those frontiers: "The VLQ takes the `lq_snap` range directly"; "The VSQ takes the `vsq_snap` range."

**Block §6.6:** the frontiers are ROB-entry fields: "Commit reads the frontiers off the boundary ROB entry and drives the signals at Commit §3.7". They are not derivable from `rob_idx` alone.

**Three problems:**

1. **The emission is unformable.** The MergeBuffer holds `rob_idx` but no ROB entry and no `vsq_snap`/`lq_snap`. It cannot supply the range starts the fan-out needs. With `include_inst = False` the start is "the anchor's own stored frontier" (Block §0 `sq_snap` row) — a ROB field.
2. **Role inversion.** W13 is defined as "Parent → every child". A child producing on the parent's fan-out row is a role inversion.
3. **I5.** Two calls per interface per cycle is forbidden, and Commit's own squash emission may coincide with the truncation squash.

**Fix:** MergeBuffer emits a truncation *request* to the parent on a new row (e.g. W13b) carrying `(tid, rob_idx)`. The parent reads the boundary ROB entry's `vsq_snap`/`lq_snap` (or its own pending table) and emits the canonical squash. MergeBuffer §1.2 already calls it a "Truncation squash request" — the fix makes §3.3 match.

---

### H7 — Multiple sibling faults in one `fof` instruction have no re-truncation path; "exactly one `vl_new` carrier" is unenforced

**Where:** MergeBuffer §3.4 #2, #3, #6a; Block §3.5(b).

**MergeBuffer §3.4 #6a:** "**Exactly one completion of an instruction carries non-`None` `vl_new`.** It must take #3's partial-success path and match `fault_elem == instr_fault_state[fs_idx].vl_new` at fire time. Every other sibling (clean, trapping, or overridden by a lower sibling fault) emits `vl_new = None`. If two siblings fault **in one cycle**, #1's merged latch sets the minimum in that cycle so only the minimum-holder carries `vl_new`."

**The gap:** the rule is enforced only for the same-cycle case. The finality gate (§3.4 #2) requires "every `ctx_arrived` bit below this uop's `chunk_idx` is set" — that is, the lower chunks' **contexts** have arrived, not that their **faults** are known. `ctx_arrived` is set by `vec_exec_context` at issue (MergeBuffer §1.1), which precedes the memory access by many cycles. So a lower chunk's cflow can fault long after a higher chunk already fired with `vl_new = e_hi`.

Sequence: sibling A (chunk 2) faults at element 10, `e_first = 0`, so §3.4 #3 partial success, `vl_new = 10`, fires, Commit sets `vl = 10`. Later sibling B (chunk 0) faults at element 3. `fault_elem = 3 > e_first = 0` → §3.4 #3 again, `vl_new = min(10, 3) = 3`. B fires with `vl_new = 3`. Now **two** completions carried `vl_new`, and Commit has already committed `vl = 10` and already renamed the tail uops' destinations (Block §3.5(b): "The ROB does not commit the rename map for the tail uops' destinations"). No re-truncation path exists.

**Fix (both):**

- Add `vl_new_emitted` to `instr_fault_state` and gate the carrier on it, making "exactly one" structural rather than a fire-time equality test.
- Define the re-truncation: a second truncation squash with `vl = e_lo`, or forbid the case by holding the truncating uop's fire until every lower chunk's cflows have settled (a `fault_settled[chunk]` bit per chunk, set when a chunk's last cflow takes a fate).

**Recommendation:** the second is safer. The first alone leaves `vl = 10` committed with a later fault at 3.

---

### H8 — The page-crossing NC load's two beats break the LRQ's one-echo-per-entry invariant

**Where:** LoadUnit §3.3 #3, LRQ §2 (`echo_pending`), LRQ §3.5 (free rule).

**LoadUnit §3.3 #3:** "**Page-crossing NC (§3.2 #7):** if `tail_paddr == line_paddr + head_bytes` (physically contiguous), issues one full-size beat. **Otherwise it issues two beats (head and tail `bank_map` slices, same `cflow_hint`), merged by address range when both land.** Non-accept on either beat latches `C_DM` and replays both."

**LRQ §2:** "`entries[i].echo_pending` | ... | **At most one D-Cache echo can be in flight per entry.**"

**LRQ §3.5:** "A marked entry enters the FreeList mask only when `marked ∧ ¬echo_pending ∧ ¬tlb_echo_pending`."

**The conflict:** one bit, two beats, one `cflow_hint`. The first landing clears `echo_pending`; if a squash is pending, the entry becomes free-eligible while the second beat is outstanding. The second response then matches a recycled `lrq_idx` — exactly the aliasing the echo hold exists to prevent (LRQ §3.5: "Late `translate_result` and `LoadDCacheResp` echoes then match and drop against the held `lrq_idx` without aliasing").

This is reachable: `tlbi_inv` or a redirect during a non-contiguous page-crossing NC load. It is rare, which is why it will not show up in a directed test.

**Fix:** a 2-bit `echo_pending` (or a per-entry `beats_outstanding` counter) for the page-crossing NC case, and a `beats_expected` field written by `write_resolved_addr` so the free rule can require `beats_outstanding == 0`.

---

## 3. Medium findings

### 3.1 Cross-spec contradictions

**M1 — `age_matrix`: four specs say the PSQ consumes it, the PSQ says it holds none.**
Block §0 (VSQ-id row): "store-to-load youngest-match uses a **pre-computed age matrix** over VSQ ids." VSQ §1.3: "`age_matrix(a, b)` | PSQ forwarding/RAW, frontier arithmetic | Pre-computed age relation... Owned and exported here, **read by PSQ (PSQ §2, §3.3)**." VSQ §3.4 exports it. Parent §1.2a row 14: "The PSQ consumes the matrix for the youngest match." LQSupport §3.5: "The matrix's consumers are the PSQ's forwarding youngest-match (PSQ §3.3) and the frontier predicate."
**PSQ §2: "This structure holds no PSQ-side age matrix. Age is VSQ-id order alone, compared on the shared ID ring under the Block §0 interval test."**
The ring compare is the right mechanism and the cheap one (64 × 9-bit subtractors vs a 128×128 = 16 Kbit stored matrix). **Recommend deleting the `age_matrix` export from VSQ §1.3/§3.4, Parent §1.2a row 14, LQSupport §3.5, and Block §0.**

**M2 — `vsq_id_of(rob_idx, uop_idx)` has no consumer.**
Block §0 and §3.5(a) #3 name it the store-side identity bridge; VSQ §1.3 and §3.4 export it. **No rule in any of the 15 files reads it.** Every store-side consumer already receives `vsq_id` on its port (`execute_store_addr`, `execute_vec_store`, `write_addr`, `write_data`, `store_addr_writeback`, `set_executed`). It would cost a 128-entry `rob_idx`+`uop_idx` CAM. **Recommend deleting.**

**M3 — `async_fault_record` is defined but unwired.**
Block §3.8 defines it as a core→platform output with emission sites at PSQ §3.5 (`nc_store_comp`), LoadUnit §3.4 row 6 (`nc_lr_unsupported`, `device_load`), and PL2 §3.9 (`store_writeback`, `store_merge_fill`). **Parent §1.3's external-output list and Parent §1.2b's wiring table contain no row for it.** Two children emit an output the parent does not route. Needs a W-row and a Parent §1.3 entry. (The spec's own note — "The output carries no W-row: its callee is the platform, outside this set" — explains the omission but does not fix it: the *parent* still has to route the children's emissions to the platform.)

**M4 — `uop_id := (entry_id, uop_idx)` is over-keyed.**
Block §0 I1: "One VSQ entry for each store uop and one VLQ entry for each load uop at dispatch, in order." So `entry_id` alone is uop-unique and `uop_idx` adds nothing to the key. Yet `uop_idx` is carried in `vstd[(tid, vsq_id, uop_idx)]`, `state_coalesce[(tid, entry_id, uop_idx)]`, `set_executed(tid, uop_id, fault)`, `set_store_delivery_done(tid, uop_id)`, and the RAW/RAR/MergeBuffer tie-breaks — and MergeBuffer §3.2 #6 already says "Ascending `entry_id` orders siblings", so the tie-break does not need it either.
The architectural pair `(rob_idx, uopIdx)` genuinely needs `uop_idx` (siblings share `rob_idx`). The record key does not.
**Recommend `uop_id := entry_id`**, keeping `uop_idx` only as the execute-port selector and a diagnostic. Saves 3 bits per key and one comparator per lookup.

**M5 — `data_ready` "persists through TLBI staleness" is false as written.**
PSQ §3.8's `data_ready` bullet: "**Persists through TLBI staleness:** `mark_stale` clears neither `addr_arrived_cnt` nor `dataValid`, so the strengthened data-arrival fact stays true through a §3.9 stale mark."
But the fold is `sta_done ∧ addr_arrived_cnt == psLsElem_latched ∧ allValid`, PSQ §2's `addrValid` row says "Cleared at allocation, **`mark_stale`**, `redirect_clean` (§3.7), and drain pop", and `allValid := addrValid ∧ dataValid`. So `allValid` goes false on a stale mark and `data_ready` does **not** persist.
Correctness is unaffected (the RAW deferred fire backstops), but the `C_FF` latency claim is wrong. **Fix:** fold `dataValid` alone for `data_ready`, or define a separate `data_arrived_all` fact that excludes `addrValid`.

**M12 — `raw_full` / FreeList `empty` are two different signals under one name.**
LQSupport §1.1: "`empty` / `valid_count` | combinational read | `free_slot_cnt == 0` / `size − free_slot_cnt`" (exact). RAW §1.4 and Parent §1.2a row 16: "`raw_full` | FreeList `empty` (**prealloc: registered judgment, one cycle conservative**)".
**Fix:** add a distinct `prealloc_full` output, or have RAW read `can_allocate`. See also **P11** (delete the prealloc mode entirely).

**M13 — The `bc_free_sq_entries` contract is violated at `free_credits == 1`.**
Block §3.1 and Parent §3.4 publish `min(VSQ_free[tid], free_credits_global)`; Parent §3.4 explicitly calls it "the looser minimum" (the tight form is `⌊free_credits_global/2⌋`). TestbenchInjection §4 #10 asserts the contract `publish == 0 ⟺ rdy()` refuses one more scalar store. A scalar store takes `nsLsElem = 2`, so at `free_credits == 1` the publish is 1 but `rdy()` refuses.
**Fix:** publish `min(VSQ_free[tid], ⌊free_credits_global/2⌋)`, or restate the TB contract as an implication in the safe direction.

**M23 — "visibility = retire_ready ∧ ¬drained ... coincide in value on every entry" is false at barrier entries.**
Parent §3.4's `retire_ready_frontier` row. `visibility` carries the barrier clause (Block §0 I18, PSQ §3.8); `retire_ready` does not. Fix the sentence.

**M18 — Block §0 I19's span assert omits the per-thread division, and §2.2 uses the strict form.**
Block §0 I19: "`surviving-reference span ≤ VSQSize`". VSQ §3.3b: "`≤ VSQSize / NumEnabledThreads`". The age key is per-thread (`VSQIdW = IdxW(VSQSize/N)+2`), so the per-thread form is correct; at N=1 they coincide, at N=2/4/8 they differ. Block §2.2's VSQSize row uses the strict form (`VSQSize > (max surviving dispatch-to-dealloc span)`) where I19 and VSQ §3.3b use the non-strict form. **Fix both.**

**M22 — Block §3.1's `stale_count[tid]` status read cites only LRQ §1.3.** Block §6.7 and Parent §3.4 aggregate LRQ + PSQ. The status read's definition should be the aggregate.

**M31 — `ic_squash`'s `squashed_num` must carry the extended `ROBIdxW+2` form, an unacknowledged port-width change.**
Block §3.1: "The port is unchanged and gains no source field." Parent §3.2: "The value `ic_squash_rob_idx` is in the extended form `m = ROBIdxW + 2`." LQSupport §3.6 requires the extended form for the squash-mark compare. **Fix:** state the width change in Block §3.1.

### 3.2 I5 (one call per interface per cycle) violations and per-cycle bound contradictions

**M7 — `set_can_wb` contradicts itself and violates I5 at `commitWidth > 1`.**
VSQ §1.2: "1 vec call per `retire_walk` firing (**up to commit width per cycle**)". Parent W12: "`set_can_wb` is **one vector call per cycle**." Block §0 I5 forbids multi-call. Block §2 says `commitWidth` is configurable and "the current CL model's 1 is one instantiation, not the architecture's bound."
**Fix:** widen `set_can_wb` to one call carrying all retiring head instructions' uops, or add an explicit I5 carve-out with `commitWidth` port instances.

**M8 — `reserve_credits` contradicts itself and violates I5.**
PSQ §1.1: "**One vec call per cycle**, up to `StoreInsertPorts` pairs". PSQ §3.0: "**Two-call credit decrement:** the dispatch admission edge and the NSQ promotion edge", ordered dispatch-first. Parent §3.1 #2 confirms both edges draw from the one running `avail`.
**Fix:** one call carrying both bundles in order, or two port instances.

**M9 — `store_addr_writeback` has two callers on one port with no merge point.**
StoreUnit W4 (up to `storeAddrPorts + VStoreAddrPorts` = 3 slots) and PSQ W4b (up to `DeferredFirePorts` = 1 slot) both call RAW's `store_addr_writeback`. W4b says "Sites 1 and 3 share the call" but names no merge point, and the two callers are separate blocks.
**Fix:** a parent-side merge into one `P0Slots`-wide call, or split into two RAW ports feeding a shared P0.

**M10 — `mark_store_addr_ready` is 4 calls/cycle on a single-pair payload.**
StoreSetCL §1.1: "Per-cycle bound: at most `(storeAddrPorts + VStoreAddrPorts) + DeferredFirePorts` **calls per cycle**", payload `(tid, vsq_id)`. §0 admits the I5 exception ("except `mark_store_addr_ready`"). But I5's own resolution rule is "one call with a multi-entry payload, or multiple interfaces" — a 4-call carve-out on a single-pair payload is neither.
**Fix:** make the payload `(tid, [vsq_id] ≤ 4)` and keep one call. This also lets §0 drop the exception.

**M11 — `replay_search` is 1/cycle but up to 4 searchers can fire in one cycle.**
PSQ §1.1: "1 search/cycle (**single searcher, no arbiter, no busy flag**)". PSQ §3.1: "When multiple STA lanes trigger searches in one cycle, **they serialize in pass order** so later searches see earlier frees." StoreUnit §3.2 #1a issues the search "in the same pass" per lane, and the early-form park Nack (PSQ §3.2) is a fourth searcher in the same cycle.
**Fix:** `storeAddrPorts + VStoreAddrPorts + 1` = 4 search ports, or serialize across cycles and restate the "same pass" latency claim.

**M27 — `set_executed` "≤ 5/cycle per thread partition (5-wide vector port)" is ambiguous about port count.**
StoreUnit §1.2 and Block §6.3's proof are per-thread. At `NumEnabledThreads = 2` this is either 2 calls/cycle (2 ports) or 1 call with 10 entries. **Fix:** state one call with `5 × NumEnabledThreads` entries, or `NumEnabledThreads` ports.

**M26 — `generation_alloc` payload is sized at `MaxFlowNum` (16) but the pacer bounds it at 4 events.**
Block §2.3's `FlowIssueRate` row: "A cycle's call carries at most `LoadPorts + 1` generation events under the pacer: at most 7 cflows when every scalar accept is a cross-line split." LRQ §1.1 and LQSupport §1.1 size the call at `MaxFlowNum`.
**Fix:** size the element count at `LoadPorts + 1` = 4. Saves ~12 element slots of bus width.

**M36 — `kill_cflow` is a 120-element six-field tuple list where a mask would do.**
LRQ §1.4: `(tid, kills: [(tid, lrq_idx, lq_idx, uop_idx, isvec, cluster_id, iq_local_id)] ≤ LRQSize)`, one call per cycle. The information content is a 120-bit one-hot mask over `lrq_idx` plus fields the LRQ already stores.
**Fix:** send a `LRQSize`-bit mask plus a per-entry `{lq_idx, uop_idx}` (both LRQ-held), and let LoadUnit read `{cluster_id, iq_local_id}` from the LRQ entry. Saves ~120 × 40 bits of bus.

### 3.3 Under-specified state and mechanism

**M28 — VectorLSQ's iq-idx latch has an unspecified storage structure and a redundant purpose.**
VectorLSQ §2: "iq-idx latch — the per-uop tracking entry | FF entry per accepted uop `{cluster_id, iq_local_id, rob_idx, tid}`, **keyed by the uop's own id**... Live entries ≤ `VLQSize + VSQSize`". The key, the pool structure, and the lookup mechanism are unspecified. Its only real consumer is the store-side `uop_id → iq_idx` resolution for `set_store_delivery_done` — and `execute_vec_store` already carries `cluster_id`/`iq_local_id` on its payload (§1.1), and §3.3 #3 re-latches it at re-issue.
**Fix:** add the iq-idx pair to the `vstd` record (StoreUnit §2) and to `set_store_delivery_done`'s payload, and delete the latch (~248 entries × ~15 bits ≈ 3.7 Kbits). See also **P14**.

**M29 — `LRQ §2`'s `entries[i].cflow` has no field list.** "Cflow descriptor housed by this entry." Yet `generation_alloc`, `enqueue`, and `reissue_out` all carry it, and `reissue_out`'s payload is "cflow payload with resolved_addr and uop.force_virt". Under-specified.

**M35 — The PSQ "translated set complete" test for `mark_store_addr_ready` has no state.**
PSQ §3.9: "**The StoreSet addr-ready mark lands on the same edge** when the fire completes the uop's translated set." PSQ §2 has `addr_arrived_cnt` (cflows *written*) and `psLsElem_latched`, but no count of *translated* cflows. `cflow-resident` is a per-entry scan, not a count.
**Fix:** add `translated_cnt[(tid, vsq_id)]`, or state that the mark fires on `addr_arrived_cnt == psLsElem_latched ∧ all addrValid`.

**M24 — The streaming-mode vector early-complete prediction lacks `s2_cycle` for the last cflow.**
LoadUnit §3.8 form (b): "Streaming modes push at generation-complete (last s0b) using `predicted_fill = max(expected_data)` and depth `(predicted_fill + 1) − WAKE_LEAD − now`." But `expected_data = s2_cycle + LAT_class`, and the last cflow's s2 has not happened at generation-complete. Under-specified.
**Fix:** state the assumption (e.g. `s2_cycle_last := generation_complete + 2`).

**M25 — The generation union's ordering key ties for a split pair.**
LRQ §3.1: "One combined call per cycle carries the union of all generation events **ordered by ascending `(lq_idx, tid)`**." A cacheable line-crossing load's head and frag1 share `(lq_idx, tid)`. The tie-break decides which half gets the last free slot, and PSQ §3.1's partial-accept semantics ("the accepted half proceeds and the refused half stays with its source") make the choice observable.
**Fix:** order by `(lq_idx, tid, is_frag1)`.

**M30 — `state_redirect_rob_idx` is one cycle behind the fan-out mark; the interaction is undocumented.**
Parent §1.2a row 2: "The parent latches the register at the `ic_squash` edge in `@update_ff`." LoadUnit §3.4 row 1 reads the *committed* register. So a pass can complete in the mark cycle before the kill filter sees it. This is benign — the IQ squashes its own entries, and MergeBuffer drop naming / `kill_cflow` settle the vector side — but the spec never says why. **Fix:** add the sentence.

**M21 — `has_stores_to_wb` depends on `sbuf_empty` from L1DCache §1.17, which does not exist in the TB-served configuration.**
Parent §3.4: "`bc_iew_has_stores_to_wb` is the aggregate of `state_stores_to_wb > 0 ∨ ¬sbuf_empty`. The signal `sbuf_empty` is L1DCache §1.17's combinational status output." Block §0 I10 says the three memory interfaces stay TB-served and no Sbuffer exists. TestbenchInjection declares no driver for `sbuf_empty`. **Fix:** add a TB driver row.

**M34 — `state_vrf_write_q` is `state_*` but never holds across cycles, and the pending-vacuous-fill flag is missing from §2.**
MergeBuffer §2: "`state_vrf_write_q` | ... | Within-pass FIFO staging buffer of depth `LoadPorts` (3). Preserves per-slot write order... **with zero cross-cycle backlog**." Block §9: "`state_*` is mutated only in `@update_ff`". A within-pass structure should be a local, not state. Separately, §3.2 #1's per-slot pending-vacuous-fill flag ("the slot holds the pending fill without occupying `state_vrf_write_q`") is not in §2's field table. **Fix both.**

### 3.4 Sizing and width errors

**M16 — `ResponseBufferDepth = 3` is not sized against the outstanding-request bound.**
Block §3.1's response rows say "one response for each outstanding request", but §2.3 sets `ResponseBufferDepth = 3` and §2.6's only constraint is `≥ 1`. With `DcacheReadPorts = 3` and any D-Cache latency > 1 cycle, outstanding PA reads exceed 3. Fine for the 1-cycle TB responder; wrong for a real L1D.
**Fix:** `ResponseBufferDepth ≥ DcacheReadPorts × max_dcache_latency`, and add the assert to §2.6.

**M17 — `TlbHintW` is two widths for one shared field.**
Block §2: "load side `IdxW(LRQSize)` [7], store side `TLBTxnN` [4]". `tlb_hint` is one field on `translate_req` and `translate_result`. **Fix:** `TlbHintW := max(IdxW(LRQSize), TLBTxnN)`.

**M32 — MergeBuffer §2's storage table contains bare literals, violating I2, and several widths are VLEN=128-specific.**
Block §0 I2: "No spec and no code contains a bare numeric capacity. The only numeric literals are in §2 tables and the minimal configuration." MergeBuffer §2 hard-codes `dest_vec_reg` (7), `uop_idx`/`field_idx`/`chunk_idx` (3), `fault_elem` (7), `e_first`/`vl_new`/`ctx_arrived` (8), `nsLsElem` (5), and the 25/20/18/151/338/334-bit totals. **`dest_vec_reg`'s width has no Block §2 row at all.**
Additionally: `fault_elem` (7) and `e_first` (8) are the same kind of quantity at different widths, and **both are short at VLEN=512** — VLMAX = LMUL × VLEN/SEW = 8 × 512/8 = 512 needs 10 bits, but §2.2 claims VLEN tiers up to 512. `nsLsElem` at 5 bits is `NsLsElemW` at VLEN=128; at VLEN=512 it is 7.
**Fix:** add `PhysVecRegW` and `VlmaxW` rows to Block §2, and derive every MergeBuffer field from them. This is a real VLEN-tier bug, not just a style issue.

**M33 — MergeBuffer §3.4 #5 hard-codes `T = 2`.**
"The count `k` numbers the older same-tid faulted slots (`k ≤ MergeBufferSize − 1`), and `T` is the thread count (**`T = 2`, Block §2.4a**)." §2.4a makes `NumEnabledThreads` parametric (1 at parity). **Fix:** `T := NumEnabledThreads`.

**M19 — The `eorn` reset condition is ambiguous (global vs per-thread).**
PSQ §3.0: "An empty-queue reset (`sq_empty`, where `outstanding = 0`) restores `eorn` to `IORN`." `sq_empty[tid]` is published per thread (Parent §3.4) and `outstanding` is global (Block §0 `PSQCredits` row). Which `sq_empty` triggers the reset?
**Fix:** state `outstanding == 0` as the reset condition and note it is global, not a per-thread `sq_empty`.

**M20 — §2.6's dispatch-bundle bound is not tier-invariant under the `eorn` threshold.**
§2.6: "`PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)`... `MinimalLsqV2Config` satisfies the bound by the over-reserve override: `ORBSize := PSQSize/2 = 8`, pool 24 ≥ 22." With `eorn = 0` (after one PSQ-full retreat) admission requires `free_credits ≥ IORN`, so the effective pool is `PSQSize` = 16 < 22. The bundle is refused (no assert trips), so this is a documentation gap, not a bug — but the bound is stated as a config-sweep liveness constraint.
**Fix:** restate the bound against the threshold form, or floor `eorn` at `IORN − (bundle − PSQSize)`.

**M15 — The PSQ drain cursor's "defer, never stall" skip set is unreachable, and reads as a store-store ordering relaxation.**
PSQ §3.5: "The cursor **defers, and never stalls on,** a stale node, a Nacked node, a limbo node, or an empty resident set. **It skips each and considers the next uop.**"
But `retire_ready` is a prefix fold that includes `cflow-resident` ("none stale or Nacked"), `mark_stale` excepts `canWB` entries (§3.9: "an entry whose VSQ entry holds `canWB` is not marked"), and replay-free requires `¬canWB` (§3.1). So a stale/Nacked/limbo uop can never hold `canWB`, and a `canWB` uop's nodes can never be stale. **The skip set is dead** — but as written it permits a younger store's beat to issue before an older store's beat, which would invert store-store order for overlapping addresses.
The related "Follow validation and deferred-node revisit" (restart from `link_head` after end-of-list) is *not* dead — it is needed for the ordered-uop carve-out — but the spec does not distinguish the two.
**Fix:** delete the stale/Nacked/limbo terms (keep "empty resident set" for a drained uop, and add the `has_exception`/`sc_failed` no-op pops), and state that the `retire_ready` prefix fold is what enforces drain order.

### 3.5 Dead fields and vestigial exports

**M37 — `store_addr_writeback` carries a dead `rob_idx` per slot.**
RAW §1.1: "`rob_idx` stays in the tuple but **is unread on this port** (§3.4)." W4b: "On a site-3 slot the `rob_idx` position carries **no usable value**. No consumer may read that position." Remove it (9 bits × 4 slots).

**M38 — Dead fields across the frozen interface (~8 Kbits of flops and several bus bits).**

| Field | Where | Why dead |
|---|---|---|
| `translate_result.l1_data` | Block §3.1 | "reserved... carried in the 7-field tuple with no LSQv2 consumer" |
| `LRQ.entries[i].uop.pc` | LRQ §2 | 39 bits × 120 = **4.7 Kbits**; no LRQ rule reads it (`reissue_out` carries no PC; RAW holds the nuke PC) |
| `LoadDCacheResp.idx`, `.is_frag1` | Block §3.1 | Attribution is by `cflow_hint`; "the tag routes only" |
| `VAProbeReq.memory_type` | Block §3.1 | "The VA leg's `memory_type` position is do-not-care" |
| `insert_load`'s `is_data_prefetch`, `is_signed`, `alloc_no`, `dispatch_slot`; `insert_store`'s `is_fence_store` | Block §3.1 | "carried, not read in this set" |
| `ic_squash`'s `boundary_pos` | Block §3.1 | "vestigial: v1 caller compatibility, always `None` in v2" |
| `commit_*`'s `youngest_seqnum`; `fu_early_complete`/`fu_nack`'s `seqnum`; `insert_*`'s `seqnum` | Block §3.1 | "diagnostic-only, never a functional match key" |
| `StoreSetCL.state_storeList.addr_ready` | StoreSetCL §2 | 1 bit × 128; "definitional-only (no operational reader)" |

Each is individually defensible as a frozen-compatibility carry. The aggregate is not. **Recommend a dead-field ledger with one retention reason per field**, and deleting the ones with no compatibility claim (starting with `LRQ.uop.pc`).

### 3.6 Wiring-table gaps

**M6 — Parent §1.2b's row count is wrong and two row numbers are missing.**
§1.2b claims "The table holds **60 rows**" but contains **58**: W1a–W1g (7), W2, W2a, W3, W4, W4a, W4b, W5, W6a, W6b, W7–W29 (23), W31–W48 (18). **W30 is absent and is cited nowhere in the 15 files.** Parent §1.2a's mesh table numbers rows 1, 2, 4–19; **row 3 is absent and is cited nowhere.**
Two deleted rows with no residual references. Verify nothing was lost — the `reader_guard` deletion is a plausible explanation for one of them, but the spec set should say so.

---

## 4. Low / editorial findings

| # | Finding |
|---|---|
| **L1** | Block §0's invariant numbering skips **I7** (I1–I6, I8–I20). No explanation. |
| **L2** | Block §0's `data_ready` row says "The frontier carries no barrier clause" and `retire_ready` says "The entry must also not be settled"; Parent §3.4's `retire_ready_frontier` row says "The row holds at a barrier entry until `barrier_processed`. The exclusion subsumes the hold." Two descriptions of the same thing. |
| **L3** | Block §1's replay-cause gloss: "The cause set is locked: 4 bits... `C_KILLED` = 8 is the 8th value and `C_DM` = 9 is the 9th replay cause." LRQ §0: "Cause set (10 values, 4 bits)". 4 bits holds 16, so 10 fits, but "locked: 4 bits" plus "the 8th/9th value" reads as if the encoding were 3 bits plus an extension. Clarify. |
| **L4** | Block §2.3's `FlowIssueRate` row: "Three sites move together: this pacer, the LRQ FreeList `alloc_width = MaxFlowNum`, and LQSupport's `alloc_width = MaxFlowNum`." The LRQ FreeList **is** LQSupport's FreeList — one site, not two. |
| **L5** | LRQ §1.1 lists `generation_hold` in the CalleeIfcCL table, but its own Semantics column says "Not a call and not a pre-poll gate". Move it to §1.2. |
| **L6** | LRQ §3.8: "Because one shared coalesce stage is the sole `generation_alloc` caller" — the union also carries scalar s0 accepts and frag1 injections. Say "the sole `generation_alloc` **call site**". |
| **L7** | Block §5.1's `isMMIO = bit1` is true for `memoryPbmtIo` and `deviceIo` but false for `devicePbmtNc`. The name suggests device-ness; the predicate is really "I/O-ordered". Rename to `isIoOrdered` or document. |
| **L8** | MergeBuffer §3.1 #2 says "applying `sext` EEW→SEW extension"; Block §3.5(a) says `sext` is "moot when EEW == SEW". For narrowing (EEW > SEW) `sext` is undefined. Add "moot when EEW ≥ SEW". |
| **L9** | LQSupport §1.1's `allocate_slot(offset)` = `free_list[headPtr + offset]` omits the `prior_confirmed_this_cycle` term that `can_allocate(offset)` includes. Harmless today (`do_allocate` is 1/cycle) but the two formulas should agree. RAW §2's P0 bypass mask is indexed by `allocate_slot(offset)`. |
| **L10** | Block §2.6 does not include machine-checkable constraints for: `ReissuePreemptBound ≥ 2` (Block §2.3 says "must exceed 1"), `LRSCReservationSetSizeExp ∈ [3,6]`, `StoreSetClearThreshold < 2^32`, `strictResetPeriod < 2^32`, `ResponseBufferDepth ≥ DcacheReadPorts × latency`, `TlbHintW`. Add them. |
| **L11** | Block §0 I8 says "Every file in `o3-block-tests/LSQv2_<Block>/` is named by an obligation row" but also "The on-disk home is `pymtl3/o3-block-tests/LSQv2/`". Reconcile the path. (I8's honesty about the pass condition being unmet is good and should be preserved.) |
| **L12** | Block §9's "Assumptions register" is good practice. MergeBuffer §3.2 #1's "bounded by the finite `LRQSize` cflow pool" is an unlisted assumption (the vacuous-fill presentation bound depends on `LoadPorts` slack appearing). Add it. |
| **L13** | PSQ §4's "Selection budget": "The candidate count is at most `PSQSize`: 64 at parity, 16 at the minimal tier." But the search window is `(W, psq_resv_ptr]`, bounded by `VSQSize` (128), not `PSQSize` (64). The candidate count is the number of VSQ ids in the window. Fix the bound. |
| **L14** | LRQ §3.9 class-2 victim selection can pick a `C_SO` (strictly-ordered, waiting for the ROB head) load and squash from it inclusive — i.e. squash the ROB head. Safe but expensive. Worth an explicit note in §3.9. |
| **L15** | Block §3.1's `bc_contribution` row calls `bc_free_sq_entries` "an upper bound on the count of further scalar stores admissible"; Parent §3.4 calls it "the looser minimum". Align. |
| **L16** | VSQ §3.3b's "(128 at parity, with `2^(m−1) = 256` giving **2x margin**)" — the 2× margin holds only at `N = 1`; at `N = 8` it is 1× (16 vs 32). State it as "≥ 1× at every legal N, 2× at N = 1". |
| **L17** | `NSQSize = VSQSize` appears in three homes (Block §2.2, Block §2.4a, Parent §3.6 rule 4). Consistent — a good example of a single identity with cited homes. Keep. |
| **L18** | Parent §3.7 point 2: "The field `uop_idx` comes from the W31 `alloc_slot` call's `uop_idx` parameter. The field `mb_index` comes from that call's combinational return." But W31 is Dispatch → MergeBuffer, not Dispatch → Parent. The parent cannot read a call it does not make. Minor wiring ambiguity. |

---

## 5. What is right (preserve these)

The review re-derived each load-bearing argument rather than accepting the spec's own proof. These held up:

1. **The RAW matched-delay pair is exactly tight, and the derivation is correct.** Forward-CAM visibility is `write_addr + 1` (PSQ §4); RAW CAM visibility is `register + num_w_delay = register + 2` (LQSupport §3.4). Both are triggered by the same `write_addr` edge. For a load whose s2 is at cycle `L` and a store whose `write_addr` is at cycle `W`: forwarding sees the store iff `L ≥ W+1`; RAW's P1 sees the registration iff `L+2 ≤ W+1`, i.e. `L ≤ W−1`. The only uncovered case is `L == W`, and the P0 same-pass bypass closes exactly that. RAW §4's "matched-delay pair" argument and §5's "N−1 case" argument are both correct. This is the strongest single piece of reasoning in the set.

2. **The `sta_done` vacuity fix is correct and subtle.** The pre-STA empty-set-universal problem is real: a store with zero cflows makes `cflow-resident` and `raw-check-complete` read vacuously true, so `visibility` passes an untranslated store and a younger load retires against it. Setting `sta_done` at the `write_addr` edge and clearing it at the admission edge (so a recycled id is born clean, whatever free path its previous occupant took) is the right fix. Block §0's `sta_done` row is the best-argued paragraph in the set.

3. **I20's clear-at-admission doctrine is the right generalization.** "No per-occupancy field is left to an exit path" removes the class of bug where an enumerated set of exit paths fails to reach a clearer. The `Set / cleared by` column-head convention is a good structural enforcement.

4. **The cflow abstraction is well chosen.** Line-membership coalescing (not contiguity), bank-conflict splitting, one beat per cflow, and the natural-alignment invariant that makes `psLsElem ≤ nsLsElem` hold (VectorLSQ §2, MergeBuffer §0) give: a true upper bound on the reservation, a uniform forwarding key, and cross-line scalar accesses as two ordinary entries with no UnalignQueue. The `UNIT_STRIDE_WHOLE` `EEW = 64` domain clause is exactly the right guard.

5. **The sign-of-subtraction age predicate with one definition home and the liveness gate are correct.** `MSB((a − b) mod 2^m)` with a single operand-order convention, plus "never compare a stale target; read its `allocated` bit first", is the right way to handle wrap-around. The 2-extra-bit key + liveness gate + non-strict span assert is a correct three-part argument.

6. **I19's span-vs-holding distinction is correct.** "An entry holds its slot and its VSQ-id age key from enqueue to fully-drained" is necessary but not sufficient — a store can commit and drain while a younger load still holds its `sq_snap`, and a newly dispatched store then retargets the in-flight load's comparisons. The sufficient condition is the ring-distance bound. This is a subtle point that is usually missed.

7. **The zero-participation carve-out is handled consistently.** The settled `psLsElem > 0` reading of "(with store bytes)" is applied to `retire_ready`, `st_addr_ready`, and `data_ready`; `drained` gets the placeholder carve-out; and the pre-STA case is explicitly distinguished from the settled case. Parent §3.4's single declared home for the rule is good.

8. **TLBI freshness is structural, not epoch-based, and the argument holds.** Store side: the `invalidated` slot flag, born clear, set by the mark, and a flagged slot's response is matched-and-dropped. Load side: per-entry serialization (`¬tlb_echo_pending` gates re-issue) means the response that lands against the standing mark is the pre-invalidation one by construction. "The mark is the whole carrier" — no epoch, no level, no stamp. §6.7's proof is sound.

9. **The three-branch cancel-return conserves credits exactly, including the partial-run residual.** PSQ §3.7's `(a) nsLsElem_resv`, `(b) per-entry + (nsLsElem_resv − k)`, `(c) per-entry + (psLsElem_latched − k)` with the branch key `sta_nsLsElem` written is correct, and Block §2.6's derivation of why returning `nsLsElem − psLsElem` again would over-return is right.

10. **The IO/device commit gate (I11) is elegant.** No new port, no new flip-flop: the s1 diversion is the retire-ready report, the commit walk sets `committed`, and the LRQ releases the read. `squash ∩ canWB = ∅` and the negative invariant on `excl_in_flight` (Parent §3.2 order 7d) are correct.

11. **RAR's born-released fold correctly closes the `num_w_delay = 1` birth window**, and §4's two-arm same-cycle closure (parked arm re-queries; non-parked arm reads the same cycle-N L1 line view so no inversion occurs) is right.

12. **The early-complete NACK timing is sound, though subtle.** The pop is at `s2_cycle + L1_HIT_LAT − 2`; the consumer reads at `pop + ISS_LAT + 1 = s2_cycle + L1_HIT_LAT + 1`; the data lands at `s2_cycle + L1_HIT_LAT`. So a 1-cycle slip is absorbed and a ≥ 2-cycle slip fires `fu_nack` at `pop + ISS_LAT`, which is before the read. The mechanism works, but the spec should state the obligation "the NACK fires at exactly `E + ISS_LAT` whenever the data is not present, regardless of when the slip is detected" more crisply.

13. **TestbenchInjection's two-configuration discipline is a good testing contract.** The per-block bypass form (legitimate exactly because the Parent is not in the DUT) vs the integration form (boundary-only, no stub fires an inter-block call) is the right way to keep per-block tests from becoming integration tests. The `stale_drop_count` and `tlb_hint` echo assertions make the structural-freshness claim decidable.

14. **Block §9's assumptions register and the "one width home" discipline are good.** Ten external dependencies listed with owners, symbolic widths with a single table, and no local `XIdxW = ceil(log2(...))` in any sub-block spec.

---

## 6. Hardware-implementation friendliness

### 6.1 Verdict

**Interfaces: yes. Arithmetic: no.** The interface discipline will translate cleanly. Three things will not survive RTL.

### 6.2 What translates cleanly

- **One call per interface per cycle with vec payloads** (Block §0 I5) — except the five violations in §3.2, which are cheap to fix.
- **One width home** (Block §2) with `IdxW(N) := ceil(log2(N))` and no local constants — except MergeBuffer §2 (M32).
- **Explicit per-cycle bounds on every port row** — the port tables are the best-structured part of the set.
- **Modest state.** Estimated totals at parity (VLEN=128, `MaxThreads = 1`):

| Structure | Per-entry bits (est.) | Depth | Total |
|---|---|---|---|
| PSQ entry (data 128 + bank_map 32 + byte_present 64 + vaddr/paddr ~100 + vsq_id 9 + link_next 6 + flags ~20) | ~360 | 64 | ~23 Kbit |
| PSQ per-key records (`nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `sta_done`) | ~21 | 128 | ~2.7 Kbit |
| LRQ entry (uop ~80 + cflow ~40 + iq pair 12 + resolved_addr 182 + memory_type 3 + mb_link 36 + cause/blocking/block_ref/hints/flags ~30) | ~340 | 120 | ~41 Kbit |
| RAR entry (tid + rob_idx 9 + uop_idx 3 + lq_idx 9 + released 1 + is_nc 1 + 16-bit key) | ~40 | 96 | ~3.8 Kbit |
| RAW entry (tid + rob_idx 9 + uop_idx 3 + lq_idx 9 + sq_snap 9 + lrq_idx 7 + vsq_ref 9 + sre_id + pc 39 + 22-bit key + 64-bit mask + datavalid) | ~180 | 56 | ~10 Kbit |
| MergeBuffer (per §2's own table) | 338 | 16 | 5.4 Kbit |
| MergeBuffer `instr_fault_state` + `state_completion_q` + write staging | — | 120/120/3 | 5.9 Kbit |
| VSQ entry (~60) + per-thread pointers | ~60 | 128 | ~7.7 Kbit |
| VLQ entry (~35) + per-thread pointers | ~35 | 120 | ~4.2 Kbit |
| LoadUnit persistent records (`state_early_fired` 2b, `state_split_dest` 8b, `state_split_done` 2b, `state_coalesce` ~400b) | — | 120 | ~50 Kbit |
| Parent pending table (~90) + NSQ holders (~30) | — | 120 / 128 | ~15 Kbit |
| StoreSet SSIT (1024 × ~9) + LFST (64 × 2 × ~11) + storeList (128 × ~60) + recency (64 × 6) | — | — | ~20 Kbit |
| **Total (estimate)** | | | **~190 Kbit** |

~190 Kbit is modest for a 128-entry LQ / 128-entry SQ design. The dominant term is LoadUnit's `state_coalesce` (~48 Kbit), which **P8** reduces to ~6 Kbit.

### 6.3 What will not survive RTL

**(a) The seven single-cycle prefix folds over `VSQSize` = 128 entries — the largest RTL risk.**
Block §0: "`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, and `resp_frontier` are VSQ-id prefix pointers for each thread... Each frontier is a combinational prefix fold over the PSQ entry set (PSQ §3.8). The fold recomputes in one cycle. So a frontier advances by at most `VSQSize` entries in each cycle. **The timing and area budget of the combinational fold is a separate derivation, not stated here.**"
PSQ §3.8: "The facts are computed once per entry per cycle, into a shared ready mask. **Seven folds read the mask's bit-planes**: the six frontiers and the commit pointer."
The 128-input prefix AND is log-depth (7 levels) and fine. **The expensive part is the per-entry fact computation.** `cflow-resident` requires "every cflow of the uop has a real PSQ entry, none stale or Nacked" — as written, that is a reduction over the 64-entry PSQ array grouped by `vsq_id`, i.e. ~64 × 128 = 8192 comparisons per cycle, *before* the seven folds. `drained` = `sta_done ∧ link list empty` requires a link-list traversal or a maintained count.
**This must be re-expressed as incrementally-maintained per-`vsq_id` summary bits** (`any_stale`, `all_resident`, `list_empty`) in the PSQ's existing per-key records, so the folds read 128 stored bits instead of 8192 computed ones. The per-key records already exist (`addr_arrived_cnt`, `psLsElem_latched`, `sta_done`); the summary bits are the missing piece. **This should be stated in PSQ §2 and §3.8, not deferred.**

**(b) The 64-bit byte-present mask CAM is instantiated twice.**
- PSQ forwarding: 64 entries × 3 queries × (44-bit line PA + 64-bit bitmap + 9-bit age) ≈ **22 Kbit-compares/cycle**, plus a 64-input youngest-match priority select on VSQ id.
- RAW `LqMaskModule`: 56 entries × 4 P0 slots × 64-bit overlap ≈ **14 Kbit-compares/cycle**, plus a 56-input oldest-wins select on `rob_idx`.
The `byte_present` storage alone is 64 × 64 = 4096 bits (PSQ) + 56 × 64 = 3584 bits (RAW). **P5** (two-stage: line CAM first, mask overlap only on line-matched entries) cuts the mask cost by ~10× in the common case, since most cycles have 0–2 line matches. The observable behaviour is identical.

**(c) `DTLBPorts = 7` with "no arbitration exists" is a modelling convenience.**
Block §2.3: "`DTLBPorts` = `LoadPorts + storeAddrPorts + VStoreAddrPorts + 1` = 7... **No serialization exists: each of the 7 edges has a dedicated port, so no arbitration order exists.** A legal cycle presents at most one request on each edge."
Seven request/response port pairs to the DTLB is not a realistic interface. RTL will need an arbiter (or 2–3 ports with a documented priority), and the "no arbitration exists" claim will not survive. **Recommend stating the intended RTL form now** (e.g. "7 logical lanes; RTL arbitrates to `DTLBServicePorts = 3` with a documented priority, and the census is a bound on the request rate, not a port count").

### 6.4 Smaller hardware notes

- **`ResponseBufferDepth = 3`** (M16) — fine for the 1-cycle TB responder, wrong for a real L1D.
- **`TlbHintW` split** (M17) — one field, two widths.
- **The 120-element `kill_cflow` bus** (M36) — a mask would do.
- **The 16-element `generation_alloc` bus** (M26) — the pacer bounds it at 4.
- **PSQ's `do_allocate` declared at `MaxFlowNum`** — the count is ≤ 3.
- **`replay_search` needs 4 ports, not 1** (M11).
- **RAW's prealloc window** (`state_alloc_window[2·alloc_width]`) buys one cycle of conservatism on a path that already costs a full LRQ replay round trip — **P11** deletes it.
- **`PSQ.outstanding_beats` at `PSQSize` = 64 records** — with `DcacheWritePorts = 1` and any sane latency, occupancy is single-digit. Size it at `DcacheWritePorts × max_latency`.
- **The `elem_set` STD routing crossbar is O(MaxFlowNum × VLENB)** — 256 byte-muxes at VLEN=128, **4096 at VLEN=512**. **P6** removes it entirely.
- **INDEXED addressing needs 16 parallel 64-bit adders** in the coalesce stage (`idx_eew` up to 64). At `FlowIssueRate = 1` a single adder would do; if `FlowIssueRate` is raised (P4), this becomes 2–4 adders.

---

## 7. Performance and hardware-cost improvement proposals

### 7.1 Zero-area performance wins (adopt immediately)

**P1 — Widen `ORBSize` to `PSQSize/2` at parity (16 → 32).**
`ORBSize` sizes the dispatch→STA over-reserve window and is **only a counter initial value** — "No ORB array exists" (Block §0 `PSQCredits` row, PSQ §3.6, LQSupport §1.1a). At parity `ORBSize = 16` = 8 scalar stores of window (2 credits each). Widening to 32 doubles it to 16 stores. The minimal tier already takes this override (§2.2, §2.4). Trade-off: more over-reserve raises PSQ-full replay probability, but the `eorn` debit already throttles after a PSQ-full event, so the downside is bounded. **Adopt `ORBSize = PSQSize/2` at every tier and delete the tier override** — this also removes one §2.6 special case.

**P2 — Promote up to `StoreInsertPorts` NSQ heads per cycle instead of exactly one.**
Parent §3.6 rule 2: "**One grant exists per cycle. The arbiter grants a single promotion head per cycle.**" With `DcacheWritePorts = 1` freeing 1 credit/cycle and a head needing up to `MaxFlowNum` = 16, the convoy is 16 cycles per head, and the global park (rule 6) blocks *all* store dispatch meanwhile. Granting every head that `avail` covers costs one comparator per head (already computed for the round-robin) and removes the convoy. **Grant `min(heads_ready, StoreInsertPorts)` per cycle, round-robin across threads for the remainder.**

**P13 — Support two-store forwarding merge.**
PSQ §3.3 rule (d): "Youngest match is a supplier covering only part of the byte set → `incomplete` (LRQ `C_SMF`)... **Same-uop cflows never merge across entries.**" Block §1: "`C_SMF`: incomplete forward coverage (blocking store covers only part of the request, **with no multi-store merge**)."
A load spanning two older stores (e.g. two 4-byte stores covering an 8-byte load) always waits for `drain ∨ visibility`. A 2-store merge (youngest-two matching entries, union of bitmaps, both `dataValid`) is a standard, cheap extension: one extra youngest-select and one 64-bit OR. It removes the most common `C_SMF` case. **Allow a 2-entry merge; keep `C_SMF` for ≥ 3.**

**P16 — Add a single-cflow fast path (optional).**
The common vector case is a unit-stride 128-bit access that coalesces to 1 cflow. Today it pays: 1 dispatch accept + 1 cflow generation + `psLsElem` = 1 STA cycle + 1 VStd cycle + 1 drain cycle, all serialized at 1/cycle. Letting the STA allocate and the drain issue in the same cycle when `psLsElem == 1` cuts 1–2 cycles from the common vector store. Free.

### 7.2 Area reductions

**P6 — Replace `elem_set` (index list) with `elem_mask` (bitmap) + `min_elem`. Highest-value single change.**
`elem_set` is `MaxFlowNum` slots × `ElemIdxW` bits = 16 × 4 = **64 bits at VLEN=128**, 64 × 6 = **384 bits at VLEN=512**, stored in the entry's `data` buffer. A bitmap of `MaxFlowNum` bits (16 / 64) plus `min_elem` (`ElemIdxW` bits) is **20 / 70 bits** — a 69% / 82% reduction. It also:
- removes the O(MaxFlowNum × VLENB) STD routing crossbar (routing becomes a mask-AND per output byte — 256 → 16 mux-bits at VLEN=128, 4096 → 64 at VLEN=512);
- **fixes H2** (the ordered-uop drain gets a persistent `min_elem` in `ctrl`);
- makes the PSQ §2 two-tenant buffer trick unnecessary for the map, so `data` is single-tenant again.
**This is the one change that fixes a functional defect and removes area simultaneously.**

**P5 — Two-stage forwarding match: line-PA CAM first, mask overlap only on line-matched entries.**
PSQ §3.3: 64 entries × 3 queries × (44 + 64 + 9) ≈ 22 Kbit-compares/cycle. Split into a 44-bit line CAM (64 × 3 × 44 = 8.4 Kbit-compares) plus a mask overlap on the matched subset (≤ 4 entries × 3 queries × 64 = 768). **~10× reduction on the mask CAM.** Same trick on RAW's P1: `violation_match` (line key `[23:2]`) already produces a one-hot; gate `overlap_match` on it. Observable behaviour identical. **State the two-stage form in PSQ §3.3 and RAW §3.3 P1.**

**P7 — Shrink MergeBuffer's `instr_fault_state` and `state_completion_q` from `VLQSize` to `MergeBufferSize`.**
MergeBuffer §2 sizes `instr_fault_state` at `VLQSize` = 120 (3000 bits) and `state_completion_q` at ≤ `VLQSize` = 120 (2400 bits). But every in-flight vector load uop holds a MergeBuffer slot, so in-flight vector load *instructions* ≤ `MergeBufferSize` = 16, and clean-completion records ≤ 16. Depth 16 gives 400 + 320 = 720 bits, **saving ~4.7 Kbit**. State the invariant "in-flight vector load instructions ≤ `MergeBufferSize`".

**P8 — Split `state_coalesce` into a short-lived operand record and a long-lived `{cluster_id, iq_local_id, uop_early_fired}` record.**
LoadUnit §2: `state_coalesce[(tid, entry_id, uop_idx)]` holds "Active vector uop's operands, coalesce cursor, computed cflow set, `{cluster_id, iq_local_id}`, and 1-bit `uop_early_fired`", "Bounded by per-thread VLQ partition depth with no accept stall" (120 at parity). The operands (`base_vaddr` ~50, `stride` ~50, `idx_operand[VLEN]` 128, `vma_mask[VLEN]` 128) are needed only from `execute_vec_load` accept to generation-complete (≤ `MaxFlowNum` = 16 cycles at `FlowIssueRate = 1`). Only `{cluster_id, iq_local_id, uop_early_fired}` must survive to early-pair settlement. **Freeing the operand half at generation-complete saves ~356 bits × 120 = ~42.7 Kbit — the largest single area win in the set.** Also, `vma_mask` is duplicated in the MergeBuffer slot's `mask[VLEN]`; drop one copy.

**P9 — Remove dead fields (~8 Kbit).** See M38. Start with `LRQ.entries[i].uop.pc` (4.7 Kbit, no reader), `translate_result.l1_data`, `store_addr_writeback`'s `rob_idx`, `LoadDCacheResp.idx`/`is_frag1`, `VAProbeReq.memory_type`, `StoreSetCL.state_storeList.addr_ready`.

**P11 — Make `raw_full` exact and delete the prealloc window.**
RAW's prealloc FreeList buys a registered (one-cycle-conservative) `can_allocate` at the cost of a `state_alloc_window[2·alloc_width]` snapshot and a headroom of one `alloc_width`. RAW's Nack already costs a full LRQ replay round trip, so the extra cycle of conservatism buys nothing. Using the exact non-prealloc form (as RAR and LRQ do) removes the window, removes the headroom, and **resolves M12**. **Delete the prealloc mode from LQSupport §1.1.**

**P10 — Right-size the vec-call payloads to the pacer's actual bound.** See M26, M36, M11.

### 7.3 Throughput changes with a cost

**P3 — Raise `DcacheWritePorts` from 1 to 2.**
Block §2.3: "`K = DcacheWritePorts` is the per-cycle issue width for one VSQ entry: one beat in each cycle... At the parity tier, `MaxFlowNum` = 16 cflows for each uop. One uop's drain takes 16 cycles at 1 beat in each cycle. **That cost is accepted.**"
A global 1-beat/cycle store drain caps store bandwidth at `VLENB` = 16 B/cycle — the tightest store-side limit in the design. A full PSQ (64 entries) takes 64 cycles to drain. Widening to 2 doubles store drain bandwidth. Cost: 2 D-Cache write ports and a 2-wide `outstanding_beats` issue. **Recommend `DcacheWritePorts = 2` at parity.** (Interacts with P2: the NSQ convoy shortens too.)

**P4 — Raise `VLoadPorts` from 1 to 2 and split the vector load/store dispatch budgets.**
Block §2.3: "`VLoadPorts` is the single home of the `accept_vec_uop` accept bound... **The parameter is the one accept-port budget both vector directions share.**" A single shared 1-uop/cycle vector dispatch budget means a vector load instruction and a vector store instruction serialize at dispatch. Splitting into `VLoadPorts = 2` (loads) and a separate `VStoreDispatchPorts = 1` removes the cross-direction contention and doubles vector dispatch. Cost: 1–2 more vector dispatch slots and the associated VLQ/VSQ/MergeBuffer admission width.
Note: raising `FlowIssueRate` above 1 requires re-deriving I12's no-cycle argument ("The pacer is not a tuning knob without a new ruling. The pacer is the value the no-cycle argument is written against" — Block §2.3). `VLoadPorts` is independent of that.

**P12 — Widen the PSQ entry-driven re-translation lane from 1 to 2.**
Block §2.3: "The seventh edge is the entry-driven re-translation: a Nacked or TLBI-staled cflow's own retry, driven by the PSQ entry on the same wire." One lane means a mass TLBI over up to `PSQSize` = 64 marked entries takes ≥ 64 cycles to re-translate, then ≥ 64 cycles of `DeferredFirePorts = 1` RAW re-checks. Widening both to 2 halves it. Cost: 1 more DTLB port (`DTLBPorts = 8`) and 1 more deferred-fire slot (`P0Slots = 5`, `DeferredFirePorts = 2`, `DependentBroadcastWidth = 5`). **Recommend if TLBI-heavy workloads matter.**

### 7.4 Structural

**P14 — Fold VectorLSQ into the Parent.**
VectorLSQ holds no LSQ-semantic state. Its §2 is an iq-idx latch (M28, deletable) and a per-thread `fs_idx` latch. Its functions are `VecLSQUop` assertion-checking, admission-conjunction evaluation (Parent §3.1 #2's home), and the `alloc_slot` request. The Parent already owns dispatch routing, the pending table, and the admission conjunction. **Merge VectorLSQ into the Parent and delete the spec**, or reduce it to a pure assertion-checker with no state and no ports of its own.

**P15 — Delete the `psq_cmt_ptr` commit gate (see H1).**
`psq_cmt_ptr` is a superset of nothing the retire walk needs and a subset of what it does need. Its legitimate consumer is NSQ-holder release (Parent §3.6 rule 6). **Keep `psq_cmt_ptr` for NSQ release only; gate ROB commit on a new `store_retire_ready` publication that is `retire_ready ∧ executed` for the head instruction.**

**P6 + P8 + P9 + P11 combined: ~56 Kbit of the estimated ~190 Kbit (≈ 30%), plus the two dominant CAMs cut by ~10× (P5).**

---

## 8. Per-file assessment

| File | Lines | Verdict | Notes |
|---|---|---|---|
| **Block** | 764 | Strong, with stale cross-refs | §0's `sta_done`, I18, I19, and the predicate row are excellent. Stale: `age_matrix` (M1), `vsq_id_of` (M2), I19's span form (M18), I7 gap (L1), §2.6's missing asserts (L10), `stale_count` definition (M22). §3.8's `async_fault_record` is unwired (M3). |
| **Parent** | 342 | Good, with 2 gaps | §3.2's fan-out table and §3.4's publication table are the set's best-organized sections. Gaps: 58 rows claimed as 60, W30 and mesh row 3 missing (M6); `psq_cmt_ptr` commit gate (H1); `async_fault_record` absent from §1.3 (M3); 3-way violation arbitration incomplete (M14). |
| **PSQ** | 384 | The weakest file | Four of the eight high findings (H2, H3, H4, H5) and five mediums (M5, M15, M35, M19, M20) land here. §3.7's cancel-return and §3.8's frontier definitions are correct; §3.5's cursor skip set (M15), §3.2's park lifecycle (H3, H4), and §3.1's victim/replay interaction (H5) are not. |
| **LoadUnit** | 305 | Strong | §3.4's decision table, §3.2 #7's page-crossing NC handling, §3.10's TLBI annulment, and §3.8's early-complete discipline are the most carefully specified mechanisms in the set. Issues: H8 (two beats vs one echo bit), M24 (streaming early-complete `s2_cycle`), M30 (kill-filter latency). |
| **StoreUnit** | 285 | Good | §3.1a's staging fork, §3.3 #3's AMO package, §3.4's SC verdict, and §3.6's cross-line form are well specified. Issues: H3 (park-first predicate), H5 (partial-run STA), and the 4-way `mark_store_addr_ready` (M10). |
| **LRQ** | 277 | Strong | §3.3's banked selection with bounded stale drain, §3.5's echo hold and exactly-once free guard, §3.6's condemnation, and §3.9's squash-breaker are all well argued. Issues: H8 (echo bit), M29 (`cflow` field list), M25 (union tie-break), M36 (kill bus), M38 (`uop.pc` dead). |
| **VSQ** | 265 | Strong | §3.2's four-conjunct retire gate with the carve-outs, §3.3b's no-alias analysis, and §3.6's six placeholder rules are correct. Issues: H1 (rob-keyed walk vs `psq_cmt_ptr`), M1/M2 (stale exports), M7 (`set_can_wb` bound). |
| **VLQ** | 223 | Strong | §3.3's three-class dequeue walk with the echo hold, §3.4's range derivation, and §3.5's four exemptions are careful. Issues: L11 (path), and `retired`/`debug_paddr` are record-only fields worth a ledger entry. |
| **VectorLSQ** | 208 | Weak — mostly a shim | §3.4's addressing-mode table is the set's normative home for the mode formulas and is good. But §2's state is a deletable latch (M28) plus a one-entry `fs_idx` latch, and the file is 208 lines for a block that "computes no cflows". See **P14**. Also: the `INDEXED` row omits the signed/unsigned index distinction (see §9). |
| **TestbenchInjection** | 203 | Strong | The two-configuration discipline, the ROB-stub frontier counters, and the `stale_drop_count`/`tlb_hint`-echo assertions are exactly right. Issues: M13 (`bc_free_sq_entries` contract), M21 (no `sbuf_empty` driver). |
| **MergeBuffer** | 198 | Mixed | §3.4's first-fault logic and §3.1 #2's first-arrival initialization are well specified, and §2's storage table is a good practice. But H6 (unformable truncation squash), H7 (multi-sibling faults), M32 (bare literals, VLEN-tier width bugs), M33 (`T = 2`), M34 (`state_vrf_write_q`), and P7's over-sizing all land here. |
| **RAW** | 192 | Strong | §4's matched-delay pair is the best-reasoned paragraph in the set. §3.3's P0–P3 pipeline with the same-pass bypass and the per-thread `deferred` register is correct. Issues: M12 (`raw_full`), M37 (dead `rob_idx`), M1 (age-matrix cross-ref). |
| **StoreSetCL** | 192 | Good | §3.2's training rules, §3.3's guarded resurrect, and §3.4's pointer-repair rule are careful. Issues: M10 (4 calls on a pair payload), and `addr_ready` has no operational reader (M38). |
| **RAR** | 187 | Strong | §3.1 #3's born-released fold, §3.3's four-arm free law with the liveness gate as a deallocate arm, and §4's visibility matrix are all correct. §1.1's `release` producer contract ("exactly once, and RAR cannot detect a drop") is honest. No high findings. |
| **LQSupport** | 168 | Good | §1.1's wrap discipline, FL-1/FL-2, §3.3's three match kinds with the fail-safe direction, and §3.6's shared squash-mark rule are clean. Issues: M1 (age matrix), L9 (`allocate_slot` vs `can_allocate`), P11 (delete prealloc). |

---

## 9. Additional functional gap: RVV signed indexed addressing

Not a defect in the spec's own terms, but a functional gap that will surface at decode integration.

RVV indexed addressing has **two** forms: `vluxei`/`vsuxei` (unsigned index) and `vloxei`/`vsoxei` (signed index). VectorLSQ §3.4's `INDEXED` row gives `base + index_operand[e]` with no sign handling, and Block §3.5(a)'s `VecLSQUop` has no `idx_signed` field (it has `idx_eew`, `sext`, `ordered`, but no index-signedness). The index must also be sign- or zero-extended from `idx_eew` to the address width, which is unspecified.

**Consequence:** signed indexed loads and stores (`vloxei*` / `vsoxei*`) are unimplementable. For a negative index, the address must wrap below `base`, which the current formula cannot express.

**Fix:** add `idx_signed: bool` to `VecLSQUop` and to both vector execute ports, and state the extension rule (`sext`/`zext` from `idx_eew` to the address width before the add). VectorLSQ §3.4's `INDEXED` and `SEGMENT_INDEXED` rows then carry the sign.

**Hardware note:** with `idx_eew` up to 64, the coalesce stage needs `MaxFlowNum` parallel 64-bit adders (16 at VLEN=128). At `FlowIssueRate = 1` a single adder suffices; raising the pacer (P4) makes this 2–4 adders.

---

## 10. Prioritized action list

### Must fix before implementation (functional)

1. **H1** — Replace the `psq_cmt_ptr` commit gate with a `store_retire_ready` (`retire_ready ∧ executed`) publication. *Deadlock.*
2. **H3** — Change the park-first predicate from `cflow-resident` to `addr_arrived_cnt == psLsElem_latched`. *One-line; unstrands data.*
3. **H4** — Make data-only parks replay-search victims, and correct the §2 `psq_free_list` invariant. *Removes a livelock and a wedge.*
4. **H5** — Either require `addr_arrived_cnt == psLsElem_latched` for victim eligibility, or add a `replay_freed` kill mark that the STA pass reads. *Removes a hard raise on a reachable path.*
5. **H2** — Add a persistent per-entry `min_elem`, or adopt **P6**. *Makes `ordered` stores implementable.*
6. **H7** — Add `vl_new_emitted` to `instr_fault_state` **and** define the re-truncation (or hold the truncating fire until lower chunks settle). *Two `vl_new` carriers and a stale committed `vl`.*
7. **H6** — Route the truncation squash through the parent on a new W-row so the parent can supply `vsq_snap`/`lq_snap`. *Unformable emission.*
8. **H8** — Widen `echo_pending` to a beat count for the page-crossing NC two-beat case. *Aliasing on a rare path.*

### Should fix before implementation (consistency / cost)

9. **M1, M2** — Delete the `age_matrix` and `vsq_id_of` exports from all five citing sites. *Removes a 16 Kbit matrix and a 128-entry CAM from the design.*
10. **M3** — Add a W-row and a Parent §1.3 entry for `async_fault_record`.
11. **M6** — Reconcile Parent §1.2b's row count (58 vs 60) and the W30 / mesh-row-3 gaps.
12. **M4** — Reduce `uop_id` to `entry_id`.
13. **M7–M11** — Fix the five I5 violations (`set_can_wb`, `reserve_credits`, `store_addr_writeback`, `mark_store_addr_ready`, `replay_search`).
14. **M32** — Add `PhysVecRegW` and `VlmaxW` to Block §2 and derive MergeBuffer §2's fields; fix the VLEN=512 overflow.
15. **M16, M17** — Size `ResponseBufferDepth` against the outstanding bound; unify `TlbHintW`.
16. **M15** — Delete the PSQ cursor's stale/Nacked/limbo skip terms and state that the prefix fold enforces drain order.
17. **M5** — Reconcile `data_ready`'s "persists through TLBI" claim with `mark_stale` clearing `addrValid`.
18. **§9 (signed indexed)** — Add `idx_signed` to `VecLSQUop` and the execute ports.
19. **§6.3(a)** — State that the seven frontier folds read incrementally-maintained per-`vsq_id` summary bits, not PSQ-array reductions. *Largest RTL risk.*
20. **§6.3(c)** — State the intended RTL form of `DTLBPorts = 7` (logical lanes vs arbitrated service ports).

### Adopt for performance / area

21. **P6** — `elem_set` → `elem_mask` + `min_elem`. *Fixes H2 and removes ~30–80% of the map plus the routing crossbar.*
22. **P1** — `ORBSize = PSQSize/2` at every tier. *Zero area.*
23. **P2** — Multi-head NSQ promotion. *Zero area, removes a convoy.*
24. **P5** — Two-stage forwarding/RAW match. *~10× on the dominant CAM.*
25. **P8** — Split `state_coalesce`. *~42.7 Kbit — the largest area win.*
26. **P7** — Shrink `instr_fault_state` / `state_completion_q` to `MergeBufferSize`. *~4.7 Kbit.*
27. **P3** — `DcacheWritePorts = 2`. *Doubles store drain bandwidth.*
28. **P4** — `VLoadPorts = 2` with a separate store-dispatch budget. *Doubles vector dispatch.*
29. **P13** — Two-store forwarding merge. *Removes the most common `C_SMF`.*
30. **P11** — Delete RAW's prealloc mode. *Removes the window and resolves M12.*
31. **P9, P10, P12, P14, P15, P16** — as described in §7.

---

## 11. Closing assessment

This is a specification set written by someone who has clearly thought hard about the failure modes that only appear after a first implementation: the pre-STA vacuity, the replay-limbo store, the recycled-id alias, the `visibility`-vs-`st_addr_ready` divergence, the matched-delay pair, the epoch-free TLBI, the structural freshness of the re-issue. The **reasoning is the asset**. Eight of the fifteen files (Block, LoadUnit, LRQ, VSQ, VLQ, RAW, RAR, LQSupport, TestbenchInjection) are close to implementation-ready, and the RAW matched-delay derivation and the `sta_done` argument are better than most published LSQ specifications.

The defects are concentrated, not diffuse. **PSQ and MergeBuffer account for six of the eight high findings.** PSQ's problems are all in the store data/address hand-off — the park lifecycle, the partial-run victim, and the transient `elem_set` — which is exactly the region where the "two-tenant buffer" and "park-first" optimizations interact with the credit accounting. MergeBuffer's problems are in the multi-sibling first-fault path, which is the least-exercised corner of RVV. Neither is a conceptual error; both are places where a clever mechanism was specified without its full lifecycle.

The single most valuable structural change is **P6**: replacing the `elem_set` index list with an `elem_mask` bitmap plus `min_elem`. It fixes H2, removes 69–82% of the map storage, eliminates a quadratic STD routing crossbar, and makes the two-tenant buffer trick unnecessary. If only one change is made beyond the eight high fixes, make it that one.

The single most valuable performance change is **P3 + P4 + P1 + P2** together: `DcacheWritePorts = 2`, `VLoadPorts = 2`, `ORBSize = PSQSize/2`, and multi-head NSQ promotion. The first two cost ports; the last two are free. All four attack the same bottleneck — the 1-per-cycle serialization that Block §2.3's "Costing" paragraph accepts at four independent sites.

Finally, the three RTL risks in §6.3 should be resolved in the spec, not deferred: the seven frontier folds need incrementally-maintained per-`vsq_id` summary bits; the 64-bit mask CAM needs a two-stage form; and `DTLBPorts = 7` needs an honest statement of its RTL realization. Block §0's own note — "The timing and area budget of the combinational fold is a separate derivation, not stated here" — is the right place to start, and the derivation should be written before implementation, not after.

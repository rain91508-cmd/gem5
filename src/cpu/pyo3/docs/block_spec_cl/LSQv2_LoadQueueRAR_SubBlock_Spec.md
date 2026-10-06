# LSQv2_LoadQueueRAR (RAR) — keep the older load, flush after it — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3.2 (E1), §5 (memoryType slices)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W3/W8/W9/W13
> **Support library:** [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md) (FreeList non-prealloc, 16-bit hash, match kinds, `num_w_delay=1`)
> **Behavioral reference:** XS `LoadQueueRAR.scala` (XS spec §7.2)
> **gem5 reference:** none (gem5 has no RAR — v1 had no RAR either; this is XiangShan's structure)
> **Implementation:** `pymtl3/o3/lsq_v2/load_queue_rar_cl.py`
> **ADRs carried:** ADR 0016 **superseded** by E1 (Block §3.2); I13/I14 (violation anchor + flavors); [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §6a/§11 (per-cflow registration rides the LRQ entry; RAR is a throughput knob; `flushAfter` payload via the class-pending arbiter)

RAR defends the multi-core invariant *the older load must not read newer data than a younger load*. A younger load may execute first and read an old value; the line then leaves L1 (external snoop or own eviction — **the same signal**, E1); the older load executes later and reads the refilled, newer value. RAR detects this: younger loads **register** the lines they read — **per cflow, riding the LRQ entry** (ADR 0043 §6a: every load cflow — scalar or vector — allocates ONE LRQ entry at generation, and RAR registration rides that entry; a cflow is a line access, so the registration key is **line-granular**); releases **mark** those registrations; an older load's query asks *"is there a younger registered-and-released entry matching my address?"* — if yes, the older load's own result is **correct and preserved**, and everything strictly younger is squashed and re-executed (`flushAfter`, I14). One sentence: **record what younger load cflows read; mark the lines that left; flush after the older load when its query hits.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **E1 (Block §3.2):** `snoop_inv` keeps the v1 call surface, semantics replaced by **RAR release marking**; the TB release injector (TestbenchInjection §1) is the producer until PL2 exists. The repair is `violation_signal(..., kind='rar_flush_after')` — **flushAfter from the older (violating) load's own PC; the older load's result is preserved** (I14). `kind` default `'raw_nuke'` is RAW's.
- **ADR 0043 §6a (per-cflow registration):** RAR registration **rides the LRQ entry** — every load cflow (scalar = 1 flow = 1 cflow = 1 LRQ entry) registers ONE line-granular entry at its `alloc_and_query`; a cflow is a line access (a 64 B line never crosses a 4 K page — Block §0), so **the head+tail fragment-pair notion is SUPERSEDED for loads**: one entry per cflow, no fragment pairs, ever (an in-line misaligned scalar load is one bank-mapped cflow; a line-crossing scalar load is one entry + its high-side completion — the LRQ/LoadUnit splice, not a second RAR registration).
- **C1-5 (ONE registration per cflow — the univocal law; this file is the authority for it):** a **line-crossing scalar load makes exactly ONE RAR registration** (one cflow = one line = one entry), and a **vector uop with N cflows makes N registrations, one per cflow** — never a "head+tail pair across two passes". The LoadUnit's §3.6 #7 / `test_misaligned.py` pair wording is the side being aligned to this law (the LoadUnit agent's fix); §6's `test_per_cflow_registration.py` pins it. RAR §3.5's margin arithmetic ("a line-crossing cflow pair") is retained **only** as an occupancy rationale for the cflow-pair case — it does **not** license a second registration for one line-crossing load (a line-crossing load's two lines are one cflow's low side + its high-side completion, and its high side is a *completion splice*, not a registration).
- **g-P3 (age matrix — not RAR's):** RAR's only age key is the registered entry's `rob_idx` (cyclic half-range compare, §3.4) plus the VLQ's `ld_wb_ptr` filter (§3.3). The **pre-computed VSQ-id age matrix is the VSQ's** (VSQ §3.4/§1.2 `age_matrix`; consumers: PSQ forwarding, the VSQ-id frontier arithmetic I17) — **this spec cross-references it and owns no part of it** (M6 home: VSQ).
- **ADR 0043 §14 G-4 (RAR owns the registration LIFETIME — normative):** a RAR registration is **born `None` at the LRQ's `generation_alloc` (the birth edge)**, **written at the LoadUnit s2 `alloc_and_query` response** (the `alloc_id` returned at s3 becomes the live back-reference), and **freed only by RAR's own law** (§3.3: `deq_not_block` = `¬is_before(ld_wb_ptr, lq_idx)`, or squash, or revoke) — **never by the LRQ entry's free**. The LRQ's `rar_reg` field is a **back-reference** (LRQ §2/§3.1), not an owner: the LRQ frees its slot/handle on its own schedule (completion, replay reuse, flush) and asserts nothing about `released`. **Why this matters:** RAR's release law requires the registration to **outlive the registrant's completion** while any older load is unfinished (`deq_not_block` is keyed on `ld_wb_ptr`, not on completion) — a "dies with the LRQ entry" lifetime destroys the detection window and silently misses `flushAfter` (R3 F-06/F1-2). **The "dies with it" phrasing is STRUCK set-wide** (LRQ :36/:86/:101; this spec carries none of it).
- **ADR 0043 §11 (throughput knob):** `RARSize` is a throughput knob (occupancy ≤ `LRQSize` by construction; hard floor ≥ 2 — Block §2.6), NOT a correctness bound; the §3.5 margin's rationale is **two distinct cflows in one allocation window** (a multi-cflow uop, or two loads of the pass) — **never** a two-registration-per-line-crossing-load rule (C1-5).
- **ADR 0043 §11 (violation register):** the `flushAfter` payload surfaces through the parent's **class-pending arbiter** (LSQParentCL §3.5, Q31) — RAR's detection is never dropped at the source; the same-class retry window rule is the parent's.
- **I13 (anchor law):** the violation payload names the anchor load per the ADR-0042 discipline (`rob_idx` + `sre_id`) — carried in the LoadUnit-constructed payload (W8), not invented here.
- **V13 / I2:** `RARSize = 96` parity / 24 scaled (Block §2.2/§2.4); no local constants.
- **LQSupport:** FreeList **non-prealloc** (exact combinational `can_allocate`), the 16-bit `gen_partial_paddr_rar` hash (LQSupport §3.1), match kinds (LQSupport §3.3), `num_w_delay = 1` (LQSupport §3.4 — **behavior-load-bearing**, §3.2/§4 here).
- **I3:** NC/device exemption is RAR's memoryType slice — the 5-value encoding and `classify` live in Block §5; this spec consumes the classification result only. **Unchanged: preset `released`** (ADR 0043 keeps the NC exemption; the F-39 wording fix applies — §3.1 #2).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1; CAM iteration by entry index.
- **Parent W13 (order 4):** squash frees entries whose `rob_idx` flushes.
- **XS §7.2 fidelity:** hash, match semantics, the release-fold initial value, the conservative full threshold, and the 2-cycle detection are reproduced exactly; §5 lists what is intentionally not modelled.

## 1. Interfaces

Widths: **no local `...IdxW = ceil(log2(...))` definition here** (Block §2's one-width-home rule; this file previously carried `RarIdxW = ceil(log2(RARSize))`). `RarIdxW` is `IdxW(RARSize)` by the Block §2 formula — **its row is not yet in Block §2's width table (the `RarIdxW`/`RawIdxW` rows are the outstanding Block-side registration; flagged, not invented here)**. Hash key 16 bit (LQSupport §3.1); `rob_idx`/`lq_idx` per core widths. All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in RAR's `@update_once`.

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `alloc_and_query` | LoadUnit s2 (W3) | `(tid, reqs: [(slot, lq_idx, lrq_idx, rob_idx, paddr(line), is_nc_or_device, data_valid)] ≤ LoadPorts)` | 1 call | **Allocation + violation query in one call** (XS: the s2 `query.req` drives both). Per req = per **load cflow** (one per LRQ entry — ADR 0043 §6a); `lrq_idx` names the housing entry the registration rides. Per req: allocation decided by §3.1; the query is evaluated regardless of allocation. |
| `release` | Parent, E1 route (Block §3.2) | `(pa)` | 1 call | A line left L1 (involuntary snoop or voluntary eviction — indistinguishable by design). Marks matching entries (§3.2). This is the **entire** v2 consumer of the frozen `snoop_inv` port. |
| `revoke` | LoadUnit s3 (W3 return path) | `(tid, entry_ids ≤ LoadPorts)` | 1 call | Free entries whose registration turned out unnecessary (the load must replay / raised an exception). Entry ids come from the query response (§1.2), replacing XS's age-windowed `revokeLastCycle/LastLastCycle` (§5). |
| `squash_cancel` | Squash fan-out (W13, order 4) | `(tid, flushed_rob_idx_set)` | 1 call | Free entries whose `rob_idx` is flushed by the redirect. |

### 1.2 Response (registered; read by LoadUnit at s3)

`resp[slot] = (alloc_id: RarIdxW or None, violation: bool)` — one slot per `alloc_and_query` request, valid the cycle after the call (s2 → s3, §4). `alloc_id` = the entry allocated for this load (None if not registered / Nacked) — the LoadUnit echoes it back on `revoke`. `violation` = the §3.4 match result for this load's query.

### 1.3 Combinational reads

| Read | Consumer | Value |
|---|---|---|
| `rar_full` | LoadUnit s2 (Nack → `C_RAR`), status (W17) | `free_count < 2 × LoadPorts` — **deliberately conservative** (§3.5). |
| `free_count` | status | FreeList free count (LQSupport §1.1). |
| `ld_wb_ptr` | (from VLQ, via parent) | Input to §3.1/§3.3/§3.5 — RAR reads it, never owns it. |

### 1.4 CallerIfcCL Outputs

None directly — the violation surfaces through the LoadUnit s3 consumer (W8: parent fires `violation_signal(kind='rar_flush_after', payload=…)`; the payload's `rob_idx`+`sre_id` per I13, target PC = the **querying load's own PC**, from the LoadUnit's uop). RAR's job ends at `resp[slot].violation`.

**Latency rationale:** allocation must check FreeList combinationally at s2 (a Nack must be known at s2 so the load goes to LRQ with `C_RAR`, not to s3); the query response is registered (s3 consume) because the match reads the full CAM — XS's 2-cycle detect is preserved; `release` marking is registered (visible next cycle) because the marking port is a CAM scan, and the allocation-side fold (§3.1) exists precisely to cover the visibility hole this creates.

## 2. Internal State

Per-thread (v1 partitioning): `state_rar[tid] = { entries, free_list, last_release, resp_buf, alloc_ret }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | alloc sets; free/release-of-entry/squash/revoke clears | Entry occupied. |
| `entries[i].rob_idx` | — | alloc (only) | Age key for the younger-than filter (§3.4) and squash. |
| `entries[i].lq_idx` | — | alloc (only) | Release key against VLQ `ld_wb_ptr` (§3.3). |
| `entries[i].released` | `False` | born-released fold (§3.1) or release marking (§3.2); **set-only** until the entry frees | The line this load read has left L1. |
| CAM key | — | alloc (only), via `gen_partial_paddr_rar` | 16-bit hashed partial PA in the LqPAddrModule instance (`num_w_delay=1`: written at edge N, query-visible from N+1 — LQSupport §3.4). |
| `free_list` | full | LQSupport §1.1 (non-prealloc) | Slot allocator. |
| `last_release` | None | `release` port (each call overwrites) | The previous cycle's release (fold input, §3.1). |
| `resp_buf[slot]` | invalid | the `@update_once` computing §3.4 | The s2→s3 response register (§1.2). |

**Mutation discipline:** `released` has exactly two setters (fold at alloc, runtime marking) and no clearer; entries never migrate between slots; the CAM key is write-once-per-occupancy.

## 3. Functionalities

### 3.1 Allocation (Load s2, inside `alloc_and_query`)

1. **Registration condition (XS verbatim):** `need_enqueue = req.valid ∧ is_after(req.lq_idx, ld_wb_ptr) ∧ ¬same-cycle-cancel` — register **only if older un-finished loads exist** (if every older load has completed, no future query can concern this load; VLQ §3.3 defines `ld_wb_ptr` as exactly that frontier). `is_after(lq, ptr)` = the entry's VLQ position is younger than the frontier position. **Per cflow (ADR 0043 §6a; C1-5):** each load cflow of the pass registers its OWN line-granular entry (a vector uop with N cflows makes up to N registrations, one per cflow, all riding their LRQ entries); scalar = 1 cflow = **1 registration — a line-crossing scalar load registers exactly ONE entry** (its low side is the cflow; its high side is a completion splice, never a second registration).
2. **NC/device exemption (the I3 slice):** `is_nc_or_device` loads do not participate in coherence release tracking — they can never violate, so they register with **`released` preset True** (the entry is born "already released"). An exact-key older load to the same NC address can still match it ⇒ a **conservative benign `flushAfter`** (F-39 wording: the exemption is safe because the preset makes the entry matchable by an older same-key query — correctness-preserving, performance-only). XS folds `nc` into the initial value the same way.
3. **Born-released fold (XS verbatim formula):** `released₀ = is_nc_or_device ∨ (data_valid ∧ (release line-matches this cycle ∨ last cycle))`. The fold compensates the CAM write hole: an entry allocated at N is release-markable only from N+1, so releases at N−1/N must be folded into the initial value. `data_valid` is required in the fold (a cflow that has not read yet will read post-refill data — no violation possible from pre-read releases), while the **runtime** marking (§3.2) deliberately does **not** require it (the read request may already be in flight; XS source comment requires this asymmetry — reproduce it).
4. **Nack:** if `need_enqueue ∧ ¬free_list.can_allocate(offset)` → the request Nacks (`alloc_id = None`), the LoadUnit sends the cflow to LRQ replay with cause **`C_RAR`** (§3.5), and the query for this cflow is still answered (against existing entries — a Nack does not suppress the violation check already due).
5. **Asserts (hard raise):** the folded release match uses the exact 16-bit key equality (LQSupport §3.3 `release_match` semantics on the fold inputs); a double-allocate of one FreeList slot; an `alloc_and_query` arriving while recovering (parent NACKs dispatch, not execute — execute continues; this assert is a backstop).

### 3.2 Release marking (the E1 consumer)

On `release(pa)` at cycle N: compute the exact-match mask `release_mmask[i] = allocated[i] ∧ key_match(gen_partial_paddr_rar(pa), cam[i])` over all entries (CAM-visible ones — an entry allocated this same cycle is **not** markable, its coverage is the fold); **set** `released[i]` for the mask (never clear). The mark is registered: visible to queries from N+1. No `data_valid` requirement (§3.1 #3 asymmetry — intentional). One release per cycle (v1 `snoop_inv` surface, single Valid).

### 3.3 Entry freeing

An entry frees when **any** holds (checked every cycle, freeing returns the slot to the FreeList at the next edge — FL-2):

1. **`deq_not_block`:** `¬is_before(ld_wb_ptr, entries[i].lq_idx)` — VLQ's dequeue frontier passed the registrant's VLQ position: every older load has completed and dequeued; no future query can name this entry. **This is RAR's OWN free law and the ONLY lifetime end for a registration on the normal path (ADR §14 G-4):** the registration **outlives its registrant's completion** by construction (the key is `ld_wb_ptr`, not the completion event) and is **not** freed by the LRQ entry's free. The LRQ's `rar_reg` is a back-reference (LRQ §2/§3.1); RAR never learns of an LRQ free and never needs to.
2. **Squash:** the entry's `rob_idx` is flushed (W13 order 4).
3. **Revoke:** the LoadUnit s3 learned the registration was unnecessary (replay / exception) and named the entry via `resp[slot].alloc_id`.

A freed entry's `released`/keys are stale garbage until re-allocation (readers check `allocated` first).

### 3.4 Violation query (Load s2 asks, s3 answers)

For query load Q (at slot s, cycle N): `match_mask[i] = allocated[i] ∧ exact_key_match(cam[i], hash(Q.paddr)) ∧ is_after(entries[i].rob_idx, Q.rob_idx) ∧ released[i]` — i.e. **a registered entry that (a) hashes to the same 16-bit key, (b) is younger than Q, (c) has been released**. `resp[s].violation = OR(match_mask)`, registered — readable at N+1 (s3). XS `ldld_vio_check_enable` is a config flag (default **True**); when False the LoadUnit consumes the response but raises nothing (performance experiment knob, not a correctness knob).

The consumer action (LoadUnit s3, W8): `violation_signal(kind='rar_flush_after', payload=Q's rob_idx+sre_id, target=Q's own PC)` — **flushAfter**: Q's own result (the newer data — architecturally correct) is preserved; every instruction strictly younger than Q is squashed and refetched, including the young load that read the stale value. Same-cycle RAW+RAR collisions arbitrate RAW > RAR at the parent (W9; the loser is sticky, never dropped).

### 3.5 Full, Nack and the `C_RAR` wake

`rar_full = free_count < 2 × LoadPorts` — the margin is load-bearing, not paranoia. **Re-scoped for the per-cflow/per-call port (M15):** the port is per-**cflow** and each cflow is its own s2 pass, so the atomicity the XS margin protected (the deleted unaligned head+tail **pair registering within one pass's window**) **no longer exists**. What the margin still covers is the **narrow race within one cycle**: a cycle carrying a maximal multi-cflow allocation (a vector uop whose cflows reach s2 in the same pass — up to `LoadPorts` registrations in one call) must be admitted whole or Nacked whole; with fewer than `LoadPorts` slots free, a first cflow would allocate and the rest Nack, spinning. The `2 ×` factor is the retained XS constant, but its **rationale is now "one call's whole multi-cflow payload plus headroom"**, not "two sides of one line-crossing load". **It is NOT a two-registration-per-line-crossing-load rule** (C1-5: a line-crossing scalar load is ONE cflow ⇒ ONE registration, §0/§3.1 #1). A Nack at s2 → LRQ replay `C_RAR` for that **cflow** with **wake condition `¬rar_full ∨ ¬is_after(lq_idx, ld_wb_ptr)`** (space appeared, or the load became the oldest — in which case §3.1 #1 no longer registers it at all). The wake evaluation is LRQ-side (LRQ §3); RAR exports the two inputs. **`RARSize` is a throughput knob** (ADR 0043 §11): occupancy ≤ `LRQSize` by construction, hard floor ≥ 2, Nack replay is the liveness backstop — no correctness bound exists.

## 4. Timing

| Operation | Latency |
|---|---|
| `alloc_and_query` (cycle N) → entries written / `resp_buf` valid | edge N; response readable N+1 (s3) |
| release at N → `released` visible to queries | N+1 (registered marking) |
| entry allocated at N → visible to queries / markable by releases | N+1 (`num_w_delay = 1`, LQSupport §3.4) |
| violation detect (s2 query) → `violation_signal` asserted | s3 = N+1 (LoadUnit fires same cycle it reads the response) |
| entry free (any source) → slot re-allocatable | next edge (FL-2) |

**Intra-pass order (`@update_once`, det=1):** (1) apply `pending_squash_cancel`; (2) evaluate release marking (this cycle's `pending_release`) into next-state `released`; (3) evaluate `alloc_and_query` — allocation decision reads FreeList + `ld_wb_ptr` (committed VLQ state) + fold inputs (`pending_release`, `state_last_release`); the query reads **committed** CAM/released state (this cycle's release marking excluded — matches the registered-marking visibility); (4) frees (`deq_not_block` on committed `ld_wb_ptr`; revoke ids); (5) `@update_ff` commits entries/FreeList/`resp_buf`/`last_release`.

**Visibility matrix (normative, the two load-bearing delays):** an entry E allocated at N and a release R at cycle C: E is markable by R iff C ≥ N+1; if C ∈ {N−1, N} E's coverage is the fold (§3.1 #3, requiring `data_valid`); a query at Q sees a release at C iff Q ≥ C+1; a query at Q sees E iff Q ≥ N+1. **Query-vs-allocation same-cycle:** a load registered at N is invisible to a query at N — the intended scenario cannot hit this (the older load executes later than the younger's registration by construction), and the residual window is XS behavior, reproduced (§5).

## 5. Simplifications and Explicitly Out of Scope

- **No cache-line-granularity check:** the hash intentionally drops `paddr[5:0]` (LQSupport §3.1) and 16-bit keys collide across lines. A collision can mark a non-related entry released → a **spurious (benign) flushAfter** — correctness-preserving (only performance), XS behavior, kept and asserted-for in tests. (Line-granularity keys are the ADR 0043 §6a rule — a cflow IS a line access; no finer key is wanted.)
- **One release per cycle** (v1 `snoop_inv` is single-Valid); XS's 3 CAM read ports reduce to the CL's one full scan per cycle — same observable marking.
- **Scalar misaligned loads: ONE registration, always (C1-5 — live text, not only a strike).** A line-crossing scalar load = **one** RAR registration; its high side is a completion splice, never a second entry. Stated as live text because a reader implementing `test_misaligned.py` must know the count is **1, not 2** (the struck bullet below records only that the pair *notion* is gone).
- **Index-based `revoke`** replaces XS's per-pipeline `revokeLastCycle`/`revokeLastLastCycle` age-window registers: the response carries `alloc_id` back, so the freed set is identical without the window bookkeeping.
- **~~The head+tail fragment-pair notion~~** — **SUPERSEDED (ADR 0043 §6a):** a load cflow is line-granular; an in-line misaligned scalar load is ONE bank-mapped cflow (one registration); a line-crossing scalar load is one cflow + its high-side completion splice (LoadUnit §3.6's line-granular splice) — never two RAR registrations. The misaligned head+tail pair language is struck wherever it appeared.
- **No release-source modelling** beyond the E1 port: involuntary snoop and voluntary eviction arrive indistinguishable (E1 design); the TB injector (TestbenchInjection §1) is the only producer in v2 (Block §3.7(iii) records the real-snoop future).
- **`ldld_vio_check_enable`** is a construction-time config flag (default True); XS gates it through a CSR (F-40 — v2's choice recorded, XS described accurately).
- **v1's snoop-side LL/SC reservation clear is not carried over** (see §7) — reservation lifetime is the LoadUnit/StoreUnit LR/SC concern; a real snoop producer that needs it is a Block §3.7(iii) future consequence.
- Out of scope: the flush machinery itself (IEW), the violation-arbitration policy (parent §3.5's class-pending arbiter — RAR only detects), anything VLQ (ledger) or LRQ (retry + the housing entry).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LoadQueueRAR/`

**Hard rule (spec-set §4 rule 3):** these tests are invalid without the TestbenchInjection §1 release injector — every release-driven case uses it, never a direct poke of `released`.

| File | Obligation |
|---|---|
| `test_release_marking.py` | Injector `release(pa)` marks exactly the hash-matching allocated entries (golden hash vectors from LQSupport §6); set-only (double release idempotent); freed entries unmarked; one-per-cycle bound. |
| `test_registration_condition.py` | `ld_wb_ptr` at/before the load's position → no registration (`alloc_id=None`, no FreeList consumption); after → registration; same-cycle-cancel suppressed. |
| `test_per_cflow_registration.py` | **NEW**: a vector uop with N cflows registers N line-granular entries (one per LRQ entry, each keyed by its cflow's line); scalar = 1; masked-off flows generate no cflow and no registration; **a line-crossing scalar load registers EXACTLY ONE entry (C1-5 — the one-registration law; assert the FreeList delta is 1 and the entry is keyed on the LOW line, the high side being a completion splice)**; a two-cflow vector uop registers 2 (distinct cflows, the §3.5 margin case — NOT a line-crossing load). |
| `test_born_released_fold.py` | Release at alloc-cycle and alloc-cycle−1 with `data_valid=True` → born released (violation fires on the matching older query); `data_valid=False` → not born released; release at alloc+1 → normal marking path; NC/device → always born released (F-39: the preset is matchable by an older same-key query — conservative benign). |
| `test_violation_query.py` | Younger+released+same-key → `resp.violation`, LoadUnit fires `rar_flush_after` at the querying load's PC; older load's result untouched; **younger-but-not-released** and **released-but-older** both quiet; 2-cycle detect timing; `ldld_vio_check_enable=False` suppresses the fire but not the response. |
| `test_nack_and_wake.py` | Fill to `2×LoadPorts−1` → `rar_full`, alloc Nacks → `C_RAR` lands in LRQ; injector stops, entries drain via `deq_not_block` → `rar_full` deasserts → wake; the **one-call multi-cflow occupancy** scenario (fill to margin, replay a vector uop whose cflows reach s2 together) makes progress (M15's re-scoped rationale — **not** two sides of one line-crossing load). |
| `test_registration_lifetime.py` | **NEW (G-4):** a registration **survives its registrant's completion** — the load completes (LRQ frees its entry) and a later-matching older query still hits it while `is_after(lq_idx, ld_wb_ptr)` holds; the entry frees **only** on `deq_not_block` (or squash/revoke); **assert the LRQ's free of `rar_reg` does NOT free the RAR entry** (the back-reference is write-only in the free path); assert the missed-`flushAfter` case cannot occur (a release landing between the registrant's completion and `deq_not_block` still marks it). |
| `test_free_and_revoke.py` | `deq_not_block` frees on `ld_wb_ptr` advance; revoke frees exactly the response-named entry; freed slot re-allocatable next edge; no double-free. |
| `test_redirect_and_squash.py` | W13 order-4 frees flushed `rob_idx`; in-flight queries of squashed cflows drop their responses (LoadUnit suppresses); no state corruption across recovery. |
| `test_hash_false_positive.py` | Two distinct lines colliding in the 16-bit hash: a release of one marks the other's entry — the resulting flushAfter is **accepted behavior** (assert it happens, assert architectural state stays correct). |

## 7. v1 Delta (what this retires)

- **New structure** — v1 has no RAR; the whole block is XiangShan-derived. What it *replaces* in v1:
- **v1 `snoop_inv` semantics (LSQ_Block_Spec §1.7) — retired wholesale, ADR 0016 superseded (Block §3.2):** v1 scanned in-flight LQ entries, cleared `completed`, re-issued `dcache_load_pa_req` with the cached PA, set `possible_load_violation`, and TSO-force-squashed younger same-tid loads. v2 replaces all of it with **release marking + query-driven flushAfter**; the port surface (`snoop_inv(addr, is_resp)`, same-cycle `snoop_resp` ack) is unchanged. `is_resp` remains informational (v1 parity).
- **v1 snoop-side LL/SC reservation clear — retired** with the v1 snoop path (single-hart TB rationale, §5; real-snoop future consequence recorded at Block §3.7(iii)).
- **v1 `possible_load_violation`-style blanket re-exec — retired**: the E1 repair is selective (only the violating window flushes), which is the point of adopting the XiangShan protocol.
- **Gate 2 (ADR 0043 §6a/§11):** registration re-keyed per cflow (rides the LRQ entry); the fragment-pair notion struck; RAR sizing re-classed as a throughput knob; the F-39 NC-exemption wording corrected; the violation payload routes through the parent's class-pending arbiter.
- **Gate-A/B/C fix pass (this wave):** the **C1-5 one-registration law is stated as live normative text** (§0 new bullet, §3.1 #1, §3.5, §5, §6) so no reader can derive a two-entry line-crossing pair from this file — a line-crossing scalar load = ONE registration; the §3.5 margin is re-worded to the **one-call multi-cflow** case (it previously said "two entries across two passes", which was the last live residue of the struck model; **M15 re-scoped it again** from "two cflows of one uop in one pass's window" — the per-cflow/per-call port made that atomicity stale too, §3.5); **g-P3**: the VSQ-id age matrix is explicitly **the VSQ's** (this spec cross-references, owns none of it). **Closure-review pass (ADR 0043 §14):** **G-4** — RAR **owns the registration lifetime** (born `None` at generation, written at the s2 response, freed only by §3.3's law, never by the LRQ free; the "dies with it" phrasing struck set-wide) — stated at §0 and §3.3 #1 with its own test (`test_registration_lifetime.py`); the **no-local-width** rule applied to §1 (the `RarIdxW` line is now a reference to Block §2's formula, its Block-side row flagged).

## 8. Open Items

None.

# LSQv2_LQSupport — shared parts: FreeList + partial-PA hash CAM + mask CAM — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §4
> **Reference (logic relocated from):** XS `LoadQueueData.scala` / `FreeList.scala` (XS spec §7.6); consumed by [LSQv2_LoadQueueRAR](LSQv2_LoadQueueRAR_SubBlock_Spec.md), [LSQv2_LoadQueueRAW](LSQv2_LoadQueueRAW_SubBlock_Spec.md), [LSQv2_LoadQueueReplay](LSQv2_LoadQueueReplay_SubBlock_Spec.md), [LSQv2_PhysicalStoreQueue](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) (the PSQ free list + the ORB free list — ADR 0043 §2/§5)
> **gem5 reference:** none (gem5 LSQ has linear scans — this structure set is XiangShan-specific)
> **Implementation:** `pymtl3/o3/lsq_v2/lq_support_cl.py`
> **ADRs carried:** [0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §2/§5 (the PSQ/ORB free lists consume the FreeList primitive; **`PSQCredits` is the PSQ's own counter — the PSQ owns `free_credits` and the parent reads it combinationally**, ADR §12 R2 — the boundary is stated in §1.1a); I5 (call bounds) applies

LQSupport is the parts library RAR, RAW, LRQ, **and the PSQ/ORB free lists (ADR 0043 §2/§5)** share: the **FreeList** (decouples physical entry numbers from program order), the **`LqPAddrModule`** hashed partial-PA CAM (the match key store for release/violation matching), and the **`LqMaskModule`** (byte-overlap matching). Without one shared spec the hash and the three match kinds would be re-derived three times. It specifies three reusable components; it is not itself a queue and holds no LSQ semantics beyond the match definitions. **Bit-identical match semantics to XS is the hard requirement** (§5 relaxes only the micro-architecture).

## 0. Inherited Frozen Decisions (no re-litigation)

- **D2-R2/R2:** registration-based RAW and FreeList-based RAR — both consume this library; one implementer in Batch R.
- **I2:** sizes reference Block §2 (`RARSize`, `RAWSize`, `LRQSize`, `PSQSize`, `ORBSize`); no local constants.
- **I5:** ≤ 1 call per interface per cycle; multi-entry via one-hot masks / offset arrays.
- **I6:** det=1; the CAM is a deterministic scan (no dict-order dependence — iteration is by entry index).
- **XS §7.6 fidelity:** hash formulas, match kinds, write-delay values and the freed-slot-next-cycle rule are reproduced exactly; only the banked write ports are dropped (§5).
- **ADR 0043 §2/§5/§12 R2:** the PSQ is free-list managed and the ORB is free-list + linked-list managed per-thread — **both consume this FreeList primitive**. The **`PSQCredits` counter is the PSQ's own** (`free_credits`, PSQ §2; init `PSQSize + ORBSize`; `nsLsElem` decrement at admission, STA-time release, drain frees) — **the PSQ owns it and the parent reads it combinationally** (ADR 0043 §12 R2: the parent holds **no** credit FF — LSQParentCL §2). The support lib provides only the slot-id allocation primitive for the PSQ's STA-time per-cflow allocation and the ORB's entry management. Boundary stated in §1.1a.

## 1. Interfaces

### 1.1 FreeList (instantiated by RAR [non-prealloc], RAW [prealloc], LRQ [non-prealloc, its generation-edge exact judgment], PSQ [STA-time per-cflow allocation], ORB [entry management])

| Method | Kind | Signature | Per-cycle bound |
|---|---|---|---|
| `can_allocate` | combinational read | `(offset) → bool` — `headPtr + prior_confirmed_this_cycle + offset < tailPtr` (exact, non-prealloc) **or** the registered window form (prealloc, below) | any (pure query) |
| `allocate_slot` | combinational read | `(offset) → entry_id` = `free_list[headPtr + offset]` | any |
| `do_allocate` | CalleeIfcCL | `(count)` — confirm; `headPtr += count` at `@update_ff` | 1/cycle, `count ≤ alloc_width` |
| `free` | CalleeIfcCL | `(one_hot_mask: size bits)` — free entries; freed slots become allocatable **next cycle** (1-cycle free pipeline) | 1/cycle, popcount ≤ free_width |
| `empty` / `valid_count` | combinational read | `free_slot_cnt == 0` / `size − free_slot_cnt` | any |

- **Alloc width** per consumer: RAR = `LoadPorts`, RAW = `LoadPorts`; LRQ = **`MaxFlowNum`** (LOD-1 RECONCILED, and **the width is now RULED, not reconciled — ADR §16 `g-1`/`g-P6`**, see below; **the birth edge is at GENERATION, not s2/s3** — ADR 0043 §12 R3; the generation site issues one **atomic combined** `do_allocate(k)` gated by `free_count ≥ k`, k = the cflows generated this cycle; its port therefore needs the **non-prealloc (exact combinational)** form — the prealloc registered-window form applies to **RAW only**, see below); PSQ = **`MaxFlowNum`-derived** (STA-time cflow allocation: one `write_addr` call carries **one uop's whole cflow set**, `psLsElem ≤ MaxFlowNum` — PSQ §3.1's slot bound, the H10/C1-9 form; **not** `storeAddrPorts`-derived: `do_allocate(count ≤ alloc_width)` must be able to take a maximal uop's ≤ `MaxFlowNum` slots in one call, PSQ §1.1); **free width** = 4 (XS).
- **THE PACING PAIR — RULED: the LRQ's `alloc_width` is `MaxFlowNum` (ADR §16 `g-1`/`g-P6`).** This row was previously an *interim reconciliation* of two live readings of `k`, flagged `[g-P6]` for ratification; **ADR §16 has since ruled the pair and this file is one of its two normative sites** (the other is Block §2.3's `FlowIssueRate` row). The ruling, in full: (i) **cflow generation is paced at 1 cflow/cycle per pipeline** — Block §2.3's `FlowIssueRate = 1` stays and is **RATIFIED as the generation pacer**; and (ii) the **LRQ FreeList's `alloc_width = MaxFlowNum`**, so the one atomic combined `do_allocate(k)` can take a maximal uop's whole cflow set (the coalesce stage emits one uop's set per pass — LoadUnit §3.1a #2, worst case = the flow count ≤ `MaxFlowNum` = 16 at parity). **Read against that bound, `k ≤ MaxFlowNum` and the exact-judgment `do_allocate(k)` never sees an over-width call** — the same argument as the PSQ's instance taking `psLsElem ≤ MaxFlowNum` in one `write_addr` call (§3.5). The former "`k ≤ LoadPorts`" wording that ADR §12 R3 / LRQ §1.1 / the parent's W6a carried is therefore **the `LoadPorts`-scalar-instance case only** (`LoadPorts` scalar s0 accepts per cycle, each a 1-flow cflow) and is **superseded as the binding bound**; `k > MaxFlowNum` is unreachable by construction (a uop's cflow count ≤ its flow count) and is a hard raise. **The ruling's direction is the safe one by design** — it is the wider width, so no legal generation edge can hard-raise whether or not a generator is additionally paced. Witness rows (read them before changing any width): this §1.1 row, §3.5's consumer-stage bound, and Block §2.3's `FlowIssueRate` row.
- **Pre-alloc mode** (`enable_pre_alloc=True` for RAW **only**; LRQ uses the non-prealloc form at its generation edge — its atomic combined `do_allocate(k)` must judge fullness exactly, ADR §12 R3): `can_allocate` is the **registered** form — it reflects last cycle's occupancy, so a prealloc consumer must leave headroom rather than judge fullness exactly (RAR uses the exact combinational form).
- **`can_allocate` wrap discipline (F-48, normative):** head/tail/count are **monotone extended counters, never wrapped** (the VLQ's own §1 discipline — "monotone extended counters, never wrapped" — is the pattern; RAR/RAW/LRQ/PSQ/ORB all inherit it through this primitive). A bare modular `<` on wrapped pointers is wrong across a wrap; the comparison is on the extended (never-wrapping) count space. *Check:* a wrap-crossing alloc sequence in `test_freelist.py`.
- **Invariant FL-1 (never double-alloc):** an entry id between `headPtr` and `tailPtr` is handed out at most once per generation; `free` of an already-free id is a hard raise. *Check:* block test asserts ids are unique across alloc/free/wrap sequences.
- **Invariant FL-2 (freed-slot delay):** a slot freed at cycle N is allocatable at N+1, never N. *Check:* same-cycle free-then-alloc test must fail to see the slot.

### 1.1a The PSQ/ORB boundary (ADR 0043 §2/§5/§12 R2 — scope statement)

The FreeList primitive serves the **PSQ free list** (STA-time per-cflow entry allocation; frees at drain) and the **ORB free list** (per-thread, linked-list managed with age order — **the ORB POLICY is PSQ §3.6's, the ORB's normative home** (ADR 0043 §5: "a smart extension of the PSQ"); this lib supplies only the slot-id **PRIMITIVE** — alloc/free, the prealloc judgment — so the boundary is **free-list primitive here vs. ORB policy in PSQ §3.6**, closed at §1.1a/§8 `[g-P1]`). The **`PSQCredits` free counter** (init = `PSQSize + ORBSize`, `nsLsElem`-granular) is NOT a FreeList instance — it is **the PSQ's counter** (`free_credits`, PSQ §2), **owned by the PSQ and read by the parent** combinationally for its admission and NSQ-promotion tests (ADR 0043 §12 R2: the parent holds no credit FF — LSQParentCL §2). The FreeList meters actual entry ids at STA. The two never disagree on capacity, but the relation must be stated against **BOTH** instances: **`credits ≤ psq_free_list.size + orb_free_list.size`** (H25/PT-H25 FIX — the earlier wording `credits ≤ free_list.size` was **false at reset for either single instance**: init is `PSQCredits = PSQSize + ORBSize` (`:18`) while the PSQ's own FreeList has `size = PSQSize` and the ORB's `size = ORBSize`, so `PSQSize + ORBSize > PSQSize` — asserted against the PSQ instance alone the invariant fails on the first cycle, and §6's test wrote it that way). Plus `psLsElem ≤ nsLsElem` by construction (and `nsLsElem ≤ MaxFlowNum`, Block §2.6). The two answer different questions (may I reserve vs. which slot do I take). **[g-P1 (F-32-adjacent boundary — ORB linked-list primitive) — CLOSED by the ADR §20 register sweep, as a FACTORING statement (no new ruling needed; §20 closes it on these terms because the flag was absent from every grill batch, §§16–§19, and carried no closure record anywhere):** the boundary is the **free-list PRIMITIVE here vs. the ORB POLICY in PSQ §3.6** — ADR 0043 **§5** makes the ORB "a smart extension of the PSQ", and **PSQ §3.6 is the ORB's normative home** (its own heading: "ORB — the over-reserve buffer (the PSQ's smart extension; ADR 0043 §5)"; the Wave-1 audit placed it there). The ORB's linked-list age-order insertion is therefore **PSQ-internal**, and **this lib's obligation is only the free-list primitive** — alloc/free, the prealloc judgment (§1.1's pre-alloc mode), the slot-id mechanism the PSQ's STA-time per-cflow allocation and the ORB's entry management consume. The flag's question is **answered by those existing homes**, so nothing is newly ruled; if the implementer factors an ORB list primitive out of the PSQ it moves here without an ADR (Block §3.6 free-interface rule). §8 states the closure in the same terms.]

### 1.2 `LqPAddrModule` (instantiated by RAR and RAW with different key widths)

| Method | Kind | Signature | Bound |
|---|---|---|---|
| `write` | CalleeIfcCL | `(entry_id, key)` — key becomes CAM-visible after `num_w_delay` cycles (RAR 1, RAW 2 — the delayed-write model) | 1/cycle, ≤ `num_write` keys |
| `read` | combinational read | `(entry_id) → key` (1-cycle RegEnable semantics: reads the *committed* key) | any |
| `violation_match` | combinational read | `(query_key, whole_line=False) → one-hot mask` — match kind 1 (§4) | 1/cycle |
| `release_violation_match` | combinational read | `(query_key) → one-hot mask` — match kind 2 (§4) | 1/cycle |
| `release_match` | combinational read | `(line_key) → one-hot mask` — match kind 3 (§4) | 1/cycle |

`num_read`/`num_write` = 3 (XS `LoadQueueNWriteBanks` port counts); the CL model scans the whole array per query — the port numbers are recorded because the write-delay and the RAR initial-value fold depend on the timing, not because of arbitration.

### 1.3 `LqMaskModule` (instantiated by RAW)

| Method | Kind | Signature | Bound |
|---|---|---|---|
| `write` / `read` | as 1.2 | key = **`BytePresentW`**-bit byte-present bitmap (H11/F3-1: Block §2.1 struck `ByteMaskW` — the live key space is the uniform forwarding key's 64-bit bitmap, Block §0/§2.1; RAW §2's entry stores it. `ByteMaskW` has **no live normative use anywhere in the set** — every surviving occurrence is a strike note or the §7 sweep entry that records its retirement; the earlier "no occurrence survives" claim was unsatisfiable and is corrected at §6) | 1/cycle |
| `overlap_match` | combinational read | `(query_mask) → one-hot mask` where entry matches iff `(query_mask & entry_mask) != 0` | 1/cycle |

### 1.4 CallerIfcCL Outputs

**None** — LQSupport is purely reactive (queried by consumers via CalleeIfcCL/combinational reads).

## 2. Internal State

| Variable | Type | Description |
|---|---|---|
| `state_free_list[size]` | FF list[int] | idle entry ids; reset `0..size−1` |
| `state_fl_head` / `state_fl_tail` | FF int (monotone extended) | alloc / recycle counters (**never wrapped** — §1.1 F-48 discipline; the VLQ's own pattern; per-uop VLQ allocation and the PSQ/ORB free lists consume the same primitive, so the discipline now covers every queue in the set) |
| `state_fl_count` | FF int | free slot count |
| `state_cam_key[consumer][size]` | FF int | committed keys (hashed PA / mask) |
| `state_cam_pending[(entry_id, key, visible_at)]` | FF list | in-flight delayed writes (the `num_w_delay` model) |
| `state_alloc_window[2·alloc_width]` | FF (prealloc only) | the registered allocate window snapshot |

**State mutation discipline:** all `state_*` mutated only in `@update_ff`; `write`/`free`/`do_allocate` buffer into pending lists (Layer 1); queries read committed state combinationally.

## 3. Functionalities

### 3.1 The RAR hash — `gen_partial_paddr_rar(paddr) → 16 bits`

The low 6 bits (64 B line offset) are dropped; bit *i* of each field is an XOR fold (XS §7.2):

```text
low[i]  = paddr[6+i] ^ paddr[49−i]           for i = 0..4      # paddr[6..10] ⊕ paddr[49..45]
high[i] = paddr[6+i] ^ paddr[17+i] ^ paddr[28+i] ^ paddr[39+i]  for i = 0..10     # covers paddr[6..49] once each
result  = (high << 5) | low
```

### 3.2 The RAW key — `gen_partial_paddr_raw(paddr) → 24 bits`

Key = `paddr[27:4]` (drops the 4 sub-16 B-word bits below `DCacheVWordOffset`); the cache-line check (§4 kind 1) further compares the high 22 bits `paddr[27:6]` exactly.

### 3.3 The three match kinds (bit-identical to XS `LqPAddrModule`)

| Kind | Semantics |
|---|---|
| **1. `violation_match`** (RAW store-side query) | entry matches iff `entry_key[23:2] == query[23:2]` (line number) **and** (`whole_line` **or** `entry_key[1:0] == query[1:0]`) — the optional cache-line granularity check; `whole_line` is set for a CBO-zero-style whole-line write |
| **2. `release_violation_match`** (RAR query) | exact equality `entry_key == query_key` (16-bit hashed) |
| **3. `release_match`** (RAR release marking) | exact equality against the hashed release line address |

All three return a one-hot mask over entries; the consumer applies its own `allocated`/age/flag filters on top.

### 3.4 Delayed-write visibility

A `write` at cycle N makes the key visible to the three match queries at cycle `N + num_w_delay` (`visible_at` list). Reads via `read` present committed keys (RegEnable semantics). Same-cycle same-entry double-write is a hard raise. **This delay is behaviorally load-bearing:** RAR folds the release window into the entry's initial `released` value precisely because a just-written key is not yet matchable (LoadQueueRAR §3.1).

### 3.5 FreeList two-phase allocation + 1-cycle free pipeline

Per §1.1: speculative `can_allocate(offset)`/`allocate_slot(offset)` previews, `do_allocate(count)` confirms (head advance at the edge), `free(mask)` recycles through the 1-cycle pipeline (FL-2). Wrap uses **monotone extended counters** (§1.1 wrap discipline, F-48) — never modular pointer arithmetic on wrapped values. **Consumer stages (ADR §12 R3, C1-9):** the **LRQ** allocates at the **generation** edge in one atomic combined `do_allocate(k)` (k = the cflows generated this cycle; **the declared bound is `≤ MaxFlowNum`** — ADR §16 `g-1`/`g-P6` (the ruled generation width; §1.1's pacing-pair bullet): the generator emits one uop's whole cflow set in one pass, so `≤ LoadPorts` is the scalar-instance form only) gated by `free_count ≥ k` — **not** per pipeline pass at s2/s3; the **PSQ** allocates a uop's whole cflow set (`psLsElem ≤ MaxFlowNum`) in one `write_addr` call, so its alloc width is `MaxFlowNum`-derived (§1.1).

**Out of scope here — the VSQ-id age matrix (ADR 0043 §3):** the pre-computed age matrix over VSQ ids is **the VSQ's** (M6 — **the VSQ spec owns and exports it**: VSQ §3.4/§1.2 `age_matrix(a, b)`, built at VSQ enqueue; the VSQ-id space is the VSQ's own, and this library never sees a VSQ id). Its consumers are the PSQ's forwarding youngest-match (PSQ §3.3) and the frontier arithmetic `is_not_before(frontier, sq_snap)` (I17) — consumers do not make it PSQ state or parent state (the parent only cross-references it, LSQParentCL §2). **Correction (M6):** the earlier note assigned it to "the PSQ spec's" state; the PSQ §2 state list holds no `age_matrix` — the VSQ is the owner. It is not a support-lib primitive: it keys on VSQ ids (a store-side space this library never sees) and its build site is VSQ enqueue. Cross-referenced here so the shared-infra inventory is complete.

## 4. Timing

| Operation | Latency |
|---|---|
| `can_allocate` / `allocate_slot` / match queries / `read` | combinational (same cycle) |
| `do_allocate` / `free` commit | 1 edge |
| freed slot re-allocatable | next cycle (FL-2) |
| written key matchable | `num_w_delay` cycles (RAR 1, RAW 2) |

Phase ordering: queries in `@update_once` see committed keys only — a key written this cycle is invisible regardless of the delay model (delay ≥ 1 by construction).

## 5. Simplifications and Explicitly Out of Scope

- **No banked write ports:** the CL CAM is a list scan; `numWBank=8` banking is a hardware floorplanning concern — only the **delay** and **match semantics** are modeled (they are behavioral).
- `LqVAddrModule` (virtual-address CAM) is **not built** — XS marks it "no users".
- No age selection here: oldest/youngest-wins lives in the consumers (RAW §3, RAR §3) — and the **VSQ-id age matrix is the VSQ's** (§3.5 cross-ref, M6), not a support-lib primitive and not PSQ state.
- No multi-port arbitration: one query of each kind per cycle suffices for the CL consumers (I5).
- `LqRawDataModule` as a separate generic base is collapsed into the two concrete modules.
- **The `PSQCredits` counter is not here** (§1.1a): credit arithmetic lives with the counter's owner, the **PSQ** (`free_credits`, PSQ §2), with the parent reading it for admission (ADR 0043 §12 R2) — **including the cancel-path return: the PSQ computes `credit_return` from its own `nsLsElem`/`psLsElem` records (ADR §15 R1; `redirect_clean`'s payload carries no `credit_return` field, §1.1a's boundary)**; this lib provides the slot-id primitive only. The ORB's linked-list age-order management is the PSQ spec's (§3.6 home, Wave-1 audit); the **VSQ-id age matrix is the VSQ's** (M6, §3.5).
- **RAR/RAW keys stay fragment-free:** ADR 0043 §4 rules RAW at line granularity (one payload slot per cflow) — the 24-bit key + mask CAM serve that granularity; the per-fragment payload slots (F-59/F-60) are superseded and no key/mask variant is added for them.

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LQSupport/`

| File | Red test |
|---|---|
| `test_rar_hash_golden.py` | golden vectors: hand-computed 16-bit hashes for a sweep of paddrs (both XOR folds, boundary bits 6/10/17/28/39/45/49) |
| `test_raw_key_golden.py` | `paddr[27:4]` extraction; line-check decomposition `[23:2]`/`[1:0]` |
| `test_match_kinds.py` | truth table per kind: kind-1 with/without `whole_line`; kind-2/3 exact-equal + near-miss (1-bit-off key must NOT match) |
| `test_delayed_write.py` | key written at N not matchable at N (and N < N+delay); matchable at N+delay; same-entry double-write raises |
| `test_freelist.py` | alloc/free/wrap over 2×size operations; FL-1 uniqueness; FL-2 next-cycle rule; **monotone-extended-counter comparison across a wrap (F-48)**; prealloc registered-window lag vs exact mode; `free` of a free id raises |
| `test_psq_orb_freelist.py` | **NEW**: a FreeList instance at PSQ size + one at ORB size behave identically to the RAR instance (same primitive, different `size`); STA-time **whole-uop multi-alloc up to `MaxFlowNum`** in one `write_addr` call (the H10/C1-9 bound — **not** `storeAddrPorts`) + drain frees; the credit counter (PSQ-owned, read by the parent — R2) and the free lists never disagree on capacity — **assert `credits ≤ psq_free_list.free_entries + orb_free_list.free_entries` after every event (H25: the assertion must ACCUMULATE both instances; read against either one alone it fails at reset, since `PSQSize + ORBSize > PSQSize`)** |
| `test_mask_key_width.py` | **NEW (H11/F3-1 guard):** the `LqMaskModule` key type is `BytePresentW` (64) — the RAW entry's byte-present bitmap width. **The assertion is that `ByteMaskW` has no *live normative* use**: it may appear only inside strike notes / the §7 sweep list that record its retirement (Block §2.1's struck row; §1.3's note; §5's note; §7's note). The earlier wording ("no `ByteMaskW` occurrence survives anywhere in the set") was **unsatisfiable as written** — the guard text itself contains the token, so a literal grep can never return zero (Review R3 F-45: 4 prose occurrences in this file alone). The test asserts the **live-use** property, not token absence from the corpus. |

## 7. v1 Delta

Entirely new — v1 has no FreeList/CAM library (v1 `violation_check` is a full linear scan over `state_lq`/`state_sq`; v1 SQ forwarding is a combinational read of `state_sq` with no hashed keys). This spec is the shared substrate that makes the registration-based RAW (D2-R2) and FreeList-based RAR possible; it retires nothing by itself (the v1 scans are retired by the RAW/RAR/PSQ specs). **Gate 2 (ADR 0043):** the consumer set grows by the PSQ free list + ORB free list (§1.1a); the wrap discipline is corrected from modular arithmetic to monotone extended counters (F-48). **Gate-A/B/C fix pass:** the `LqMaskModule` key is **`BytePresentW`** (H11/F3-1 — `ByteMaskW` was a live struck term here, the only one in the set; Block §2.1 struck it under ADR 0043 §4, which re-keyed the CAM to the uniform line+bitmap key); §1.1a's credit boundary re-worded to **"the PSQ's counter, read by the parent"** (ADR 0043 §12 R2 — the parent's `state_psq_credits` FF is deleted); the **VSQ-id age-matrix home corrected to the VSQ** (M6 — the previous note assigned it to PSQ state, which the PSQ §2 list never held); the **ORB linked-list primitive boundary closed as a factoring statement** (§1.1a/§8, g-P1 — free-list **primitive** here vs. ORB **policy** in PSQ §3.6, per ADR §5 + §20; no mechanism invented, no new ruling). **Wave-2 review pass (ADR §15 + the P-family review):** **H25/PT-H25** — the credit/free-list capacity relation restated against **both** instances (`credits ≤ psq_free_list.size + orb_free_list.size`; the single-instance form was false at reset) at §1.1a and §6; **LOD-1** — the LRQ's `alloc_width` reconciled to **`MaxFlowNum`-derived** (§1.1's reconciliation bullet + §3.5), with the `≤ LoadPorts` phrasing recorded as the scalar-instance form — **since RULED by ADR §16 `g-1`/`g-P6` (the pacing pair: `FlowIssueRate = 1` ratified as the generation pacer, `alloc_width = MaxFlowNum`), so the reconciliation is now the rule rather than an interim**; **ADR §15 R1** — §5's credit-ownership row now states that the **PSQ** computes the cancel return (including `credit_return`), aligning this library's boundary statement with `redirect_clean`'s two-argument payload.

## 8. Open Items

- ~~**[g-P6] the cflow-generation pacing question (the LRQ's `alloc_width`)**~~ — **RULED by ADR §16 (`g-1`/`g-P6`). TOMBSTONED.** The former interim — `alloc_width = MaxFlowNum` adopted so no legal cycle could hard-raise on the exact-judgment `do_allocate(k)`, with the `≤ LoadPorts` phrasing recorded as the scalar-instance form — **is now the ruling**: generation is paced at **1 cflow/cycle per pipeline** (Block §2.3's `FlowIssueRate = 1`, ratified), and the LRQ instance is declared **`alloc_width = MaxFlowNum`**. The "may shrink back if the architect paces to `≤ LoadPorts`" alternative is **closed**, and the ADR/LRQ/parent wording widens to `MaxFlowNum` (§1.1's pacing-pair bullet; §3.5; LRQ §1.1/§3.8; LoadUnit §3.1a #3). Same subject as Block §2.3 `[g-1]` — both sides now carry the ruling.

- ~~**[g-1 / Block §2.3's `[GAP g-1]` — cross-ref]**~~ — **RULED by ADR §16 (`g-1`/`g-P6`). TOMBSTONED.** This library's half is `[g-P6]`'s (above); the Block-side half is `FlowIssueRate`'s row. §1.1's former `[GAP g-1]` citation is **removed by this pass** (the row now carries the ruling as the pacing pair) — this entry exists so the historical flag id is traceable and is not re-registered as open.

- **[g-P1 (ORB linked-list primitive boundary) — CLOSED by ADR §20's register sweep, on the §1.1a terms (a factoring statement, not a new ruling):** the boundary is the **free-list PRIMITIVE here vs. the ORB POLICY in PSQ §3.6**. ADR 0043 **§5** describes the ORB as PSQ-internal ("a smart extension of the PSQ") and **PSQ §3.6 is the ORB's normative home** (its §5 owns the smart-management policy), so this lib's obligation is only the free-list primitive — alloc/free, the prealloc judgment; the ORB's linked-list age-order insertion is PSQ-internal. Stated identically at §1.1a. **Closure record:** this was **the one flag with no closure record anywhere** — absent from every ADR grill batch (**§§16–§19**) and from the register's closure list, while its substance was already settled by the existing homes. **§20** closes it on exactly those terms, and §19's "zero open flags" correction names it (`[g-P1]`, with `[g-14]`) as one of the two the specs still presented open. **No mechanism invented, no ADR needed** — if the implementer factors an ORB list primitive out of the PSQ, it moves here without an ADR (Block §3.6 free-interface rule). Tombstoned so it is not re-registered as open.]

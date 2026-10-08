# LSQv2_LQSupport — shared parts: FreeList + partial-PA hash CAM + mask CAM — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (**§0 concepts and invariants — part of this spec by inclusion**; §2 sizes, §4 sub-block map)
> **Reference (logic relocated from):** XS `LoadQueueData.scala` / `FreeList.scala` (XS spec §7.6); consumed by [LSQv2_LoadQueueRAR](LSQv2_LoadQueueRAR_SubBlock_Spec.md), [LSQv2_LoadQueueRAW](LSQv2_LoadQueueRAW_SubBlock_Spec.md), [LSQv2_LoadQueueReplay](LSQv2_LoadQueueReplay_SubBlock_Spec.md), [LSQv2_PhysicalStoreQueue](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) (the PSQ free list + the ORB free list — ADR 0043 §2/§5)
> **gem5 reference:** none (gem5 LSQ has linear scans — this structure set is XiangShan-specific)
> **Implementation:** `pymtl3/o3/lsq_v2/lq_support_cl.py`
> **ADRs carried:** [0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §2/§5 (the PSQ/ORB free lists consume the FreeList primitive; **`PSQCredits` is the PSQ's own counter — the PSQ owns `free_credits` and the parent reads it combinationally**, ADR §12 R2 — the boundary is stated in §1.1a); I5 (call bounds) applies

LQSupport is the parts library RAR, RAW, LRQ, **and the PSQ/ORB free lists (ADR 0043 §2/§5)** share: the **FreeList** (decouples physical entry numbers from program order), the **`LqPAddrModule`** hashed partial-PA CAM (the match key store for release/violation matching), and the **`LqMaskModule`** (byte-overlap matching). Without one shared spec the hash and the three match kinds would be re-derived three times. It specifies three reusable components; it is not itself a queue and holds no LSQ semantics beyond the match definitions. **Bit-identical match semantics to XS is the hard requirement** (§5 relaxes only the micro-architecture).

**Shared vocabulary — first use (this file makes NO self-containment claim; it is a parts library, and its boundary against the structures that consume it is stated once in §1.1a).** The terms below are used here as the set's common vocabulary and are **Block §0's** (concepts and invariants, part of this spec by inclusion): **`cflow`** = the vector-STA/LDU output unit (all active element bytes of one uop in ONE 64 B line; one dcache beat) — the unit this library's FreeList meters at the PSQ's STA-time allocation; **`flow`** = one element access inside one vector uop (the static reservation unit behind `nsLsElem`); **`nsLsElem`** = the uop's static worst-case PSQ-entry reservation, **`psLsElem`** = its cflow count, known at STA (`psLsElem ≤ nsLsElem`); the **ORB** = the PSQ's over-reserve buffer (Block §0; its policy home is PSQ §3.6 — this library supplies only the free-list primitive, §1.1a); the **VSQ id** (≡ `sq_phys_idx`) = the per-uop store age key of the VSQ-id space (**this library never sees one** — the age matrix is the VSQ's, §3.5). **The credit counter's owner is the PSQ** (`free_credits`, read by the parent — §1.1a).

## 0. Inherited Frozen Decisions (no re-litigation)

- **D2-R2/R2:** registration-based RAW and FreeList-based RAR — both consume this library; one implementer in Batch R.
- **I2:** sizes reference Block §2 (`RARSize`, `RAWSize`, `LRQSize`, `PSQSize`, `ORBSize`); no local constants.
- **I5:** ≤ 1 call per interface per cycle; multi-entry via one-hot masks / offset arrays.
- **I6:** det=1; the CAM is a deterministic scan (no dict-order dependence — iteration is by entry index).
- **XS §7.6 fidelity:** hash formulas, match kinds, write-delay values and the **pending-free mask + `freeWidth` drain** (ADR §20 G-14 — including `require(size % freeWidth == 0)`) are reproduced exactly; only the banked write ports are dropped (§5).
- **ADR 0043 §2/§5/§12 R2:** the PSQ is free-list managed and the ORB is free-list + linked-list managed per-thread — **both consume this FreeList primitive**. The **`PSQCredits` counter is the PSQ's own** (`free_credits`, PSQ §2; init `PSQSize + ORBSize`; `nsLsElem` decrement at admission, STA-time release, drain frees) — **the PSQ owns it and the parent reads it combinationally** (ADR 0043 §12 R2: the parent holds **no** credit FF — LSQParentCL §2). The support lib provides only the slot-id allocation primitive for the PSQ's STA-time per-cflow allocation and the ORB's entry management. Boundary stated in §1.1a.

## 1. Interfaces

### 1.1 FreeList (instantiated by RAR [non-prealloc], RAW [prealloc], LRQ [non-prealloc, its generation-edge exact judgment], PSQ [STA-time per-cflow allocation], ORB [entry management])

| Method | Kind | Signature | Per-cycle bound |
|---|---|---|---|
| `can_allocate` | combinational read | `(offset) → bool` — `headPtr + prior_confirmed_this_cycle + offset < tailPtr` (exact, non-prealloc) **or** the registered window form (prealloc, below) | any (pure query) |
| `allocate_slot` | combinational read | `(offset) → entry_id` = `free_list[headPtr + offset]` | any |
| `do_allocate` | CalleeIfcCL | `(count)` — confirm; `headPtr += count` at `@update_ff` | 1/cycle, `count ≤ alloc_width` |
| `free` | CalleeIfcCL | `(one_hot_mask: size bits)` — **ACCEPT the whole mask at FULL width in one call** (≤ `size` bits; a squash's frees land in **one** intra-pass step — **but only the entries it frees NOW: under ADR §20 G-16 an entry whose TLB response is still in flight is *marked*, not freed, and enters the mask on a later step, so a one-call return covers `LRQSize` only when nothing is held**, §3). The accepted bits go into §2's **`state_free_mask`** pending set; **`free_width` is the DRAIN RATE over that mask, not an accept bound** — the drain pops **≤ `free_width` entries per cycle** until the mask is empty (§3), so a slot becomes allocatable on **the drain step that pops it**, never on the burst's own edge (FL-2 restated per drained slot). XS `mem/lsqueue/FreeList.scala`: `io.free = UInt(size.W)`, a `freeMask` pending set, `tailPtr += PopCount(freeReq)` bounded by `freeWidth`, `require(size % freeWidth == 0)`. | 1 call/cycle carrying a `size`-bit mask; **drain ≤ `free_width`/cycle** |
| `empty` / `valid_count` | combinational read | `free_slot_cnt == 0` / `size − free_slot_cnt` | any |

- **Alloc width** per consumer: RAR = `LoadPorts`, RAW = `LoadPorts`; LRQ = **`MaxFlowNum`** (the width is **RULED — ADR §16 `g-1`/`g-P6`**, see below; **the birth edge is at GENERATION, not s2/s3** — ADR 0043 §12 R3; the generation site issues one **atomic combined** `do_allocate(k)` gated by `free_count ≥ k`, k = the cflows generated this cycle; its port therefore needs the **non-prealloc (exact combinational)** form — the prealloc registered-window form applies to **RAW only**, see below); PSQ = **`MaxFlowNum`-derived** — the **DECLARED width, retained as an over-wide safe bound; the justification that derived it is STRUCK (ADR §20 M6)**: `write_addr` is now a **per-cflow** call carrying **one slot per call** (≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle), so the PSQ instance's `do_allocate` sees **`count = 1`** on every call and `psLsElem` is the **number of calls**, not a payload length. Post-M6 no `MaxFlowNum`-sized call ever reaches this instance; `1 ≤ MaxFlowNum` admits every legal call, so the width stays and needs no re-derivation (PSQ §1.1/§3.1); **`free_width`** = 4 (XS) — the **drain rate** over §2's `state_free_mask` and §3's drain step, not a per-call accept cap: an accept call carries the whole `size`-bit mask (§1.1's `free` row).
- **THE PACING PAIR — RULED: the LRQ's `alloc_width` is `MaxFlowNum` (ADR §16 `g-1`/`g-P6`).** This file is one of the ruling's two normative sites (the other is Block §2.3's `FlowIssueRate` row). The ruling, in full: (i) **cflow generation is paced at 1 cflow/cycle per pipeline** — Block §2.3's `FlowIssueRate = 1` stays and is **RATIFIED as the generation pacer**; and (ii) the **LRQ FreeList's `alloc_width = MaxFlowNum`**, so the one atomic combined `do_allocate(k)` can take a maximal uop's whole cflow set (the coalesce stage emits one uop's set per pass — LoadUnit §3.1a #2, worst case = the flow count ≤ `MaxFlowNum` = 16 at parity). **Read against that bound, `k ≤ MaxFlowNum` and the exact-judgment `do_allocate(k)` never sees an over-width call.** (The PSQ's instance does **not** share this argument any more: since ADR §20 M6 one `write_addr` call carries **one** cflow, so its `do_allocate` sees `count = 1` — see §1.1's PSQ clause.) The superseded "`k ≤ LoadPorts`" wording that ADR §12 R3 / LRQ §1.1 / the parent's W6a carry is **the `LoadPorts`-scalar-instance case only** (`LoadPorts` scalar s0 accepts per cycle, each a 1-flow cflow) and is **superseded as the binding bound**; `k > MaxFlowNum` is unreachable by construction (a uop's cflow count ≤ its flow count) and is a hard raise. **The ruling's direction is the safe one by design** — it is the wider width, so no legal generation edge can hard-raise whether or not a generator is additionally paced. Witness rows (read them before changing any width): this §1.1 row, §3.5's consumer-stage bound, and Block §2.3's `FlowIssueRate` row.
- **Pre-alloc mode** (`enable_pre_alloc=True` for RAW **only**; LRQ uses the non-prealloc form at its generation edge — its atomic combined `do_allocate(k)` must judge fullness exactly, ADR §12 R3): `can_allocate` is the **registered** form — it reflects last cycle's occupancy, so a prealloc consumer must leave headroom rather than judge fullness exactly (RAR uses the exact combinational form).
- **`can_allocate` wrap discipline (F-48, normative):** head/tail/count are **monotone extended counters, never wrapped** (the VLQ's own §1 discipline — "monotone extended counters, never wrapped" — is the pattern; RAR/RAW/LRQ/PSQ/ORB all inherit it through this primitive). A bare modular `<` on wrapped pointers is wrong across a wrap; the comparison is on the extended (never-wrapping) count space. *Check:* a wrap-crossing alloc sequence in `test_freelist.py`.
- **Invariant FL-1 (never double-alloc):** an entry id between `headPtr` and `tailPtr` is handed out at most once per generation; `free` of an already-free id is a hard raise. *Check:* block test asserts ids are unique across alloc/free/wrap sequences.
- **Invariant FL-2 (freed-slot delay — PER DRAINED SLOT, not per burst):** a slot **accepted** at cycle N is allocatable at N+1 **at the earliest, and only once the drain has popped it**. A burst of `k` freed entries becomes allocatable over `⌈k / free_width⌉` cycles, one drain step at a time — never all at once, never in the accept's own cycle. *Check:* same-cycle free-then-alloc test must fail to see the slot, and a `k`-entry burst never yields more than `free_width` allocatable slots in any single cycle.

### 1.1a The PSQ/ORB boundary (ADR 0043 §2/§5/§12 R2 — scope statement)

The FreeList primitive serves the **PSQ free list** (STA-time per-cflow entry allocation; frees at drain) and the **ORB free list** (per-thread, linked-list managed with age order — **the ORB POLICY is PSQ §3.6's, the ORB's normative home** (ADR 0043 §5: "a smart extension of the PSQ"); this lib supplies only the slot-id **PRIMITIVE** — alloc/free, the prealloc judgment — so the boundary is **free-list primitive here vs. ORB policy in PSQ §3.6**, closed at §1.1a/§8 `[g-P1]` by **ADR §20's register sweep** — a factoring statement, not a new ruling). The **`PSQCredits` free counter** (init = `PSQSize + ORBSize`, `nsLsElem`-granular) is NOT a FreeList instance — it is **the PSQ's counter** (`free_credits`, PSQ §2), **owned by the PSQ and read by the parent** combinationally for its admission and NSQ-promotion tests (ADR 0043 §12 R2: the parent holds no credit FF — LSQParentCL §2). The FreeList meters actual entry ids at STA. **ONE INVARIANT, ONE SPELLING (H25/PT-H25 FIX; R3 `F-36` CLOSED — §1.1a, §6 and §7 carry the SAME form):** the credit counter and the free lists are related by the **dynamic conservation form**, asserted **after every event** (admission reserve, STA release, entry alloc, drain free, cancel return):

> **`credits == psq_free_list.free_entries + orb_free_list.free_entries`**

**Why the dynamic form is the binding one, and the capacity form is not a second invariant:** `free_entries ≤ size` holds by the FreeList's own definition, so the capacity spelling **`credits ≤ psq_free_list.size + orb_free_list.size`** is implied by the dynamic form and is **satisfied by every under-count — i.e. by the whole leak direction**, which is exactly the defect class the cancel-return arithmetic exists to police (R1/G-10's conserving composition, §5). **A test asserting only the capacity form therefore cannot fail on that class**; it is a corollary of the conservation law, never a substitute for it. (The superseded `credits ≤ free_list.size` was worse still — false at **reset** against **either single instance**: init is `PSQCredits = PSQSize + ORBSize` (`:18`) while the PSQ's own FreeList has `size = PSQSize` and the ORB's has `size = ORBSize`, so `PSQSize + ORBSize > PSQSize`.) Plus `psLsElem ≤ nsLsElem` by construction (and `nsLsElem ≤ MaxFlowNum`, Block §2.6). The two answer different questions (may I reserve vs. which slot do I take). **[g-P1 (F-32-adjacent boundary — ORB linked-list primitive) — CLOSED by ADR §20, as a FACTORING statement (no new ruling needed):** the boundary is the **free-list PRIMITIVE here vs. the ORB POLICY in PSQ §3.6** — ADR 0043 **§5** makes the ORB "a smart extension of the PSQ", and **PSQ §3.6 is the ORB's normative home** (its own heading: "ORB — the over-reserve buffer (the PSQ's smart extension; ADR 0043 §5)"). The ORB's linked-list age-order insertion is therefore **PSQ-internal**, and **this lib's obligation is only the free-list primitive** — alloc/free, the prealloc judgment (§1.1's pre-alloc mode), the slot-id mechanism the PSQ's STA-time per-cflow allocation and the ORB's entry management consume. Those existing homes answer the flag's question, so nothing is newly ruled; if the implementer factors an ORB list primitive out of the PSQ it moves here without an ADR (Block §3.6 free-interface rule). §8 states the closure in the same terms.]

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
| `write` / `read` | as 1.2 | key = **`BytePresentW`**-bit byte-present bitmap (H11/F3-1: Block §2.1 struck `ByteMaskW` — the live key space is the uniform forwarding key's 64-bit bitmap, Block §0/§2.1; RAW §2's entry stores it. `ByteMaskW` has **no live normative use anywhere in the set** — every surviving occurrence is a strike note or the §7 sweep entry that records its retirement; a "no occurrence survives" claim would be unsatisfiable (§6)) | 1/cycle |
| `overlap_match` | combinational read | `(query_mask) → one-hot mask` where entry matches iff `(query_mask & entry_mask) != 0` | 1/cycle |

### 1.4 CallerIfcCL Outputs

**None** — LQSupport is purely reactive (queried by consumers via CalleeIfcCL/combinational reads).

## 2. Internal State

| Variable | Type | Description |
|---|---|---|
| `state_free_list[size]` | FF list[int] | idle entry ids; reset `0..size−1` |
| `state_fl_head` / `state_fl_tail` | FF int (monotone extended) | alloc / recycle counters (**never wrapped** — §1.1 F-48 discipline; the VLQ's own pattern; per-uop VLQ allocation and the PSQ/ORB free lists consume the same primitive, so the discipline now covers every queue in the set) |
| `state_fl_count` | FF int | free slot count |
| `state_free_mask[size]` | FF bitset | **the pending-free set (ADR §20 G-14).** `free(mask)` writes the accepted bits here at **full width** (≤ `size` in one call — no accept-side cap, no back-pressure queue); §3's drain pops **≤ `free_width` per cycle**, in ascending entry-index order (det=1, I6), clearing them. Until its own drain step pops a bit, that slot is **not** allocatable — the mask, not the `free` call, gates reuse. |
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

### 3.5 FreeList two-phase allocation + the pending-free drain

Per §1.1: speculative `can_allocate(offset)`/`allocate_slot(offset)` previews, `do_allocate(count)` confirms (head advance at the edge), `free(mask)` **accepts at full width into `state_free_mask` (§2)** and recycles through the **drain** — ≤ `free_width` per cycle (FL-2, per drained slot; the drain step is stated below). Wrap uses **monotone extended counters** (§1.1 wrap discipline, F-48) — never modular pointer arithmetic on wrapped values. **Free drain (ADR §20 G-14 — the second phase of the free pipeline).** `free(mask)` **accepts `mask` at full width** into `state_free_mask` (§2) in a single call, with no accept-side width and no back-pressure queue; the **drain pops ≤ `free_width` entries per cycle** — the lowest set bits, in ascending entry-index order (det=1, I6) — clearing them from the mask and making each popped slot allocatable from the following edge. The drain runs every cycle until `state_free_mask == 0`. **This is what `free_width` *is*: a drain rate, not a per-call accept cap** (§1.1's `free` row; XS `mem/lsqueue/FreeList.scala` `require(size % freeWidth == 0)`). The only consequence of a burst of `k` frees is that reuse lags by `⌈k / free_width⌉` cycles; **FL-2 holds per drained slot**, and nothing outside this primitive observes the drain (LRQ §3.5's cross-ref states why no caller-visible back-pressure appears). **Consumer stages (ADR §12 R3, C1-9):** the **LRQ** allocates at the **generation** edge in one atomic combined `do_allocate(k)` (k = the cflows generated this cycle; **the declared bound is `≤ MaxFlowNum`** — ADR §16 `g-1`/`g-P6` (the ruled generation width; §1.1's pacing-pair bullet): the generator emits one uop's whole cflow set in one pass, so `≤ LoadPorts` is the scalar-instance form only) gated by `free_count ≥ k` — **not** per pipeline pass at s2/s3; the **PSQ** allocates **one cflow per `write_addr` call** (`count = 1`; ADR §20 M6 — `psLsElem` is the *number of calls* that constitute a uop's allocation), so its declared `alloc_width = MaxFlowNum` is an **over-wide safe bound, not a required call width** (§1.1).

**Out of scope here — the VSQ-id age matrix (ADR 0043 §3):** the pre-computed age matrix over VSQ ids is **the VSQ's** (M6 — **the VSQ spec owns and exports it**: VSQ §3.4/§1.2 `age_matrix(a, b)`, built at VSQ enqueue; the VSQ-id space is the VSQ's own, and this library never sees a VSQ id). Its consumers are the PSQ's forwarding youngest-match (PSQ §3.3) and the frontier arithmetic `is_not_before(frontier, sq_snap) (Block §0's predicate row)` (I17) — consumers do not make it PSQ state or parent state (the parent only cross-references it, LSQParentCL §2). **M6:** the PSQ §2 state list holds no `age_matrix` — the VSQ is the owner. It is not a support-lib primitive: it keys on VSQ ids (a store-side space this library never sees) and its build site is VSQ enqueue. Cross-referenced here so the shared-infra inventory is complete.

## 4. Timing

| Operation | Latency |
|---|---|
| `can_allocate` / `allocate_slot` / match queries / `read` | combinational (same cycle) |
| `do_allocate` / `free` commit | 1 edge |
| freed slot re-allocatable | the edge after **its own drain step** (FL-2, **per drained slot** — ≤ `free_width` slots per cycle, §3; a `k`-entry burst takes `⌈k / free_width⌉` cycles) |
| written key matchable | `num_w_delay` cycles (RAR 1, RAW 2) |

Phase ordering: queries in `@update_once` see committed keys only — a key written this cycle is invisible regardless of the delay model (delay ≥ 1 by construction).

## 5. Simplifications and Explicitly Out of Scope

- **No banked write ports:** the CL CAM is a list scan; `numWBank=8` banking is a hardware floorplanning concern — only the **delay** and **match semantics** are modeled (they are behavioral).
- `LqVAddrModule` (virtual-address CAM) is **not built** — XS marks it "no users".
- No age selection here: oldest/youngest-wins lives in the consumers (RAW §3, RAR §3) — and the **VSQ-id age matrix is the VSQ's** (§3.5 cross-ref, M6), not a support-lib primitive and not PSQ state.
- No multi-port arbitration: one query of each kind per cycle suffices for the CL consumers (I5).
- `LqRawDataModule` as a separate generic base is collapsed into the two concrete modules.
- **The `PSQCredits` counter is not here** (§1.1a): credit arithmetic lives with the counter's owner, the **PSQ** (`free_credits`, PSQ §2), with the parent reading it for admission (ADR 0043 §12 R2) — **including the cancel-path return: the PSQ computes `credit_return` from its own `nsLsElem`/`psLsElem` records (ADR §15 R1; `redirect_clean`'s payload carries no `credit_return` field, §1.1a's boundary)**; this lib provides the slot-id primitive only. The ORB's linked-list age-order management is the PSQ spec's (§3.6 home); the **VSQ-id age matrix is the VSQ's** (M6, §3.5).
- **RAR/RAW keys stay fragment-free:** ADR 0043 §4 rules RAW at line granularity (one payload slot per cflow) — the 24-bit key + mask CAM serve that granularity; the per-fragment payload slots (F-59/F-60) are superseded and no key/mask variant is added for them.

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LQSupport/`

| File | Red test |
|---|---|
| `test_rar_hash_golden.py` | golden vectors: hand-computed 16-bit hashes for a sweep of paddrs (both XOR folds, boundary bits 6/10/17/28/39/45/49) |
| `test_raw_key_golden.py` | `paddr[27:4]` extraction; line-check decomposition `[23:2]`/`[1:0]` |
| `test_match_kinds.py` | truth table per kind: kind-1 with/without `whole_line`; kind-2/3 exact-equal + near-miss (1-bit-off key must NOT match) |
| `test_delayed_write.py` | key written at N not matchable at N (and N < N+delay); matchable at N+delay; same-entry double-write raises |
| `test_freelist.py` | alloc/free/wrap over 2×size operations; FL-1 uniqueness; FL-2 per-drained-slot rule (a `k`-entry burst yields ≤ `free_width` allocatable slots/cycle); **monotone-extended-counter comparison across a wrap (F-48)**; prealloc registered-window lag vs exact mode; `free` of a free id raises |
| `test_free_burst_drain.py` | **(new, ADR §20 G-14; scoped by ADR §20 G-16)** a `squash_cancel` returning `LRQSize` entries — **the nothing-held case** — is accepted in **ONE** `free` call at full width (no accept-side reject, no back-pressure queue) and then drains over **exactly `⌈LRQSize / free_width⌉`** cycles (30 cycles at parity: `LRQSize = 120`, `free_width = 4`); **G-16 scoping: the one-call full-width acceptance is asserted for what the squash actually frees NOW** — under G-16 a held entry (its TLB response still in flight) is *marked*, not freed, and its bits arrive in a **later** `free` call — so the row must not encode an unconditional "every squash returns `LRQSize` in one call" rule; assert ≤ `free_width` slots become allocatable in any one cycle of the drain, that `state_free_mask` is empty exactly at the end, that the mask is the only thing gating reuse, and that FL-2 holds **per drained slot** (no slot allocatable in the cycle its `free` call landed) |
| `test_psq_orb_freelist.py` | a FreeList instance at PSQ size + one at ORB size behave identically to the RAR instance (same primitive, different `size`); STA-time **per-cflow** allocation — one `do_allocate(1)` per `write_addr` call, `psLsElem` calls per uop (ADR §20 M6; the former "whole-uop multi-alloc up to `MaxFlowNum` in one `write_addr` call" premise is **struck and can never fire**), with `alloc_width = MaxFlowNum` still the declared over-wide bound + drain frees; the credit counter (PSQ-owned, read by the parent — R2) and the free lists never disagree — **assert the ONE dynamic conservation invariant, in §1.1a's spelling and in no other: `credits == psq_free_list.free_entries + orb_free_list.free_entries`, after every event (H25; the assertion must ACCUMULATE both instances — read against either one alone it fails at reset, since `PSQSize + ORBSize > PSQSize`). The capacity form `credits ≤ psq_free_list.size + orb_free_list.size` may be asserted alongside it as a bound check, but it is a COROLLARY: on its own it is satisfied by every under-count and cannot fail on the leak it is meant to catch (R3 `F-36`)** |
| `test_mask_key_width.py` | **H11/F3-1 guard:** the `LqMaskModule` key type is `BytePresentW` (64) — the RAW entry's byte-present bitmap width. **The assertion is that `ByteMaskW` has no *live normative* use**: it may appear only inside strike notes that record its retirement (Block §2.1's struck row; §1.3's note; §5's note; §7's note). The superseded wording ("no `ByteMaskW` occurrence survives anywhere in the set") was **unsatisfiable as written** — the guard text itself contains the token, so no literal search can return zero. The test asserts the **live-use** property, not token absence from the corpus. |

## 7. v1 Delta

Entirely new — v1 has no FreeList/CAM library (v1 `violation_check` is a full linear scan over `state_lq`/`state_sq`; v1 SQ forwarding is a combinational read of `state_sq` with no hashed keys). This spec is the shared substrate that makes the registration-based RAW (D2-R2) and FreeList-based RAR possible; it retires nothing by itself (the v1 scans are retired by the RAW/RAR/PSQ specs). **ADR 0043:** the consumer set includes the PSQ free list + ORB free list (§1.1a); the wrap discipline is **monotone extended counters** (F-48), not modular arithmetic. The `LqMaskModule` key is **`BytePresentW`** (H11/F3-1 — `ByteMaskW` is struck set-wide; Block §2.1 struck it under ADR 0043 §4, which re-keyed the CAM to the uniform line+bitmap key); the credit boundary is **"the PSQ's counter, read by the parent"** (ADR 0043 §12 R2 — no parent `state_psq_credits` FF exists); the **VSQ-id age-matrix home is the VSQ** (M6 — the PSQ §2 list holds no `age_matrix`); the **ORB linked-list primitive boundary is a factoring statement** (§1.1a/§8, g-P1 — free-list **primitive** here vs. ORB **policy** in PSQ §3.6, per ADR §5 + §20's closure). **ADR §15 + ADR §16:** **H25/PT-H25** — the credit/free-list relation is **ONE invariant in ONE spelling, the dynamic conservation form `credits == psq_free_list.free_entries + orb_free_list.free_entries`, asserted after every event against BOTH instances**, at §1.1a, §6 and this line (R3 `F-36` — the capacity form `credits ≤ psq_free_list.size + orb_free_list.size` is its corollary, satisfied by every under-count; the superseded single-instance form is false at reset); **LOD-1 / `g-1` / `g-P6`** — the LRQ's `alloc_width` is **`MaxFlowNum`** (§1.1's pacing-pair bullet + §3.5), with the `≤ LoadPorts` phrasing the scalar-instance form; **ADR §15 R1** — §5's credit-ownership row states that the **PSQ** computes the cancel return (including `credit_return`), aligning this library's boundary statement with `redirect_clean`'s two-argument payload.

## 8. Open Items

- ~~**[g-P6] the cflow-generation pacing question (the LRQ's `alloc_width`)**~~ — **RULED by ADR §16 (`g-1`/`g-P6`). TOMBSTONED.** The interim — `alloc_width = MaxFlowNum`, so no legal cycle can hard-raise on the exact-judgment `do_allocate(k)`, with the `≤ LoadPorts` phrasing recorded as the scalar-instance form — **is the ruling**: generation is paced at **1 cflow/cycle per pipeline** (Block §2.3's `FlowIssueRate = 1`, ratified), and the LRQ instance is declared **`alloc_width = MaxFlowNum`**. The "may shrink back if the architect paces to `≤ LoadPorts`" alternative is **closed**, and the ADR/LRQ/parent wording widens to `MaxFlowNum` (§1.1's pacing-pair bullet; §3.5; LRQ §1.1/§3.8; LoadUnit §3.1a #3). Same subject as Block §2.3 `[g-1]` — both sides now carry the ruling.

- ~~**[g-1 / Block §2.3's `[GAP g-1]` — cross-ref]**~~ — **RULED by ADR §16 (`g-1`/`g-P6`). TOMBSTONED.** This library's half is `[g-P6]`'s (above); the Block-side half is `FlowIssueRate`'s row. §1.1 carries the ruling as the pacing pair, not the `[GAP g-1]` citation; this entry exists so the historical flag id is traceable and is not re-registered as open.

- **[g-P1 (ORB linked-list primitive boundary) — CLOSED by ADR §20's register sweep, on the §1.1a terms (a factoring statement, not a new ruling):** the boundary is the **free-list PRIMITIVE here vs. the ORB POLICY in PSQ §3.6**. ADR 0043 **§5** describes the ORB as PSQ-internal ("a smart extension of the PSQ") and **PSQ §3.6 is the ORB's normative home** (its §5 owns the smart-management policy), so this lib's obligation is only the free-list primitive — alloc/free, the prealloc judgment; the ORB's linked-list age-order insertion is PSQ-internal. Stated identically at §1.1a. **Closure record:** its substance was already settled by the existing homes, so **§20** closes it on exactly those terms. **No mechanism invented, no ADR needed** — if the implementer factors an ORB list primitive out of the PSQ, it moves here without an ADR (Block §3.6 free-interface rule). Tombstoned so it is not re-registered as open.]

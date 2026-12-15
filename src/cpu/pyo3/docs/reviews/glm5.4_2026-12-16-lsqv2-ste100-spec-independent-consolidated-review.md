# LSQv2 Spec Set (`block_spec_cl_ste100/LSQv2*`) — Independent Consolidated Review

- **Reviewer:** GLM-5.4 (main agent, single reviewer, no sub-agents)
- **Date:** 2026-12-16
- **Scope:** all 15 files matching `block_spec_cl_ste100/LSQv2*` (Block, Parent, LQSupport, VLQ, RAR, RAW, LRQ, VSQ, PSQ, LoadUnit, StoreUnit, VectorLSQ, MergeBuffer, StoreSetCL, TestbenchInjection), ~1.0 MB / 4,213 lines.
- **Independence:** no other reviewer's report was opened; the original copy under `block_spec_cl/LSQv2*` was not opened; `COVERAGE_LEDGER.md`, `status.md`, `session_log.md`, `REQUIREMENTS.md` and `PROJECT_DICTIONARY.md` were not opened. Every finding below is derived from the 15 files only.

---

## 1. Executive summary

**Verdict: the architecture is sound in its core, but the spec is not yet ready to sign off for RTL.** The memory-ordering model (speculative out-of-order loads, registration-based RAW with nuke-from-load, store retire gate plus ROB-head commit hold, post-commit in-order drain, credit-reserved PSQ with replay search) is coherent, and the spec gives explicit liveness and credit-conservation arguments for it. The problems are concentrated in four places:

| Dimension | Assessment | Key reason |
|---|---|---|
| Consistency | **Fair** — ~16 cross-file contradictions or ambiguities | 2 touch function (LQ age key, `psq_cmt_ptr` check-pending hold), the rest are drift between restatements |
| Clarity | **Weak** | 1.0 MB for one block; the same rule and its rationale are restated 5–10 times with slightly different wording; no entry-lifecycle or cross-block cycle model |
| Self-containment | **Good for the LSQ interior** | "No v1 spec needed" holds; 10 neighbor dependencies are honestly listed; harness spec is included |
| Logical coherence | **Strong on liveness, with two gaps** | FOF tail-agnostic truncation and widening-load byte mapping break otherwise tight arguments |
| Functional correctness | **Conditional** | 4 items must be fixed or resolved before implementation (F-1 … F-4) |
| HW implementation friendliness | **Fair** | Port/call budgets and ownership are excellent; there is no cycle-time budget for the wake/commit loops and several CL artifacts would not map to RTL as written |

**Finding count:** 16 consistency items (X-1 … X-16), 9 functional findings (F-1 … F-9), 11 hardware items (H-1 … H-11), 15 performance suggestions (P-1 … P-15), 8 cost suggestions (C-1 … C-8). Several X items are the documentation side of an F item.

**Top items**

1. **F-1 (High, functional):** the VLQ age key / slot mapping is specified two incompatible ways, and the VLQ/LQSupport form is broken for the non-power-of-two depth 120.
2. **F-2 (High, functional):** fault-only-first truncation with tail-agnostic policy changes `vl` but deliberately squashes nothing; younger instructions already hold the old `vl` snapshot.
3. **F-3 (High, functional):** the widening-load (EEW < SEW) flow-to-element mapping packs memory elements instead of extending them, contradicting RVV and the MergeBuffer's own `sext` rule.
4. **F-4 (Medium-High, consistency with functional impact):** `psq_cmt_ptr` is said to wait for the RAW check in PSQ/Parent and not to wait in Block/VSQ; the "a younger load never commits before the nuke" argument needs the wait.

---

## 2. What the spec does well

These are real strengths and should be preserved through any revision:

- **One width/size home.** Block §2 is the only place sizes and widths are defined; sub-blocks cite rows. The `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` bundle bound, the `LRQSize ≥ MaxFlowNum` bound and the `LFSTEntries == 2^SSIDW` coupling are all machine-checkable.
- **Explicit per-cycle call budgets on every port** (`≤ storeAddrPorts + VStoreAddrPorts` for `write_addr`, `P0Slots = 4`, `DependentBroadcastWidth`, etc.) with proof sketches where the bound is non-obvious (Block §6.3 on AMO/SC `set_executed` never coinciding).
- **Liveness is argued, not asserted:** PSQ §3.6 (PSQ-full), Parent §3.6 rule 6 (NSQ), LRQ §3.8/§3.9 (LRQ-full breaker), RAW §4 "matched-delay pair", VSQ §3.3b no-alias bound.
- **Clear-at-admission doctrine (I20)** removes a whole class of stale-state bugs; every state table has a Set/cleared-by column.
- **Credit conservation is single-owner** (`free_credits` in PSQ, five mutators, cancel return computed by the PSQ from its own records).
- **Squash is a one-cycle, instruction-granular mark pass** with asynchronous physical frees; `squash ∩ canWB = ∅` is maintained everywhere.
- **The harness spec makes untestable behaviours testable** (RAR release injector, PMA table, vector uop stub, responder obligations, six frontier samplers).

---

## 3. Consistency, clarity, self-containment, coherence

### 3.1 Cross-file contradictions and ambiguities

| ID | Sev | Where | Problem | Suggested resolution |
|---|---|---|---|---|
| X-1 | High | Block §2 `LQIdW` row vs VLQ §1, §2 (`state_enq_ptr`) vs LQSupport §1.1/§3.5 | See F-1. Three different constructions of the same key. | Power-of-two VLQ/LRQ/RAR sizes, or one definition (per-ring pointer + extended sequence). |
| X-2 | Med-High | Block §0 "Reservation pointers" row, VSQ §2 vs PSQ §3.8, Parent §3.4 `psq_cmt_ptr` row | Block/VSQ say the commit pointer does not wait on the RAW check; PSQ/Parent list "check-pending" as one of five holding classes. | See F-4. Keep the hold; delete the two sentences that deny it. |
| X-3 | Medium | PSQ §2 (`tlb_txn` free condition) vs StoreUnit §3.2 #3 | PSQ: a slot frees when its `translate_result` lands and is consumed. StoreUnit: on a store TLB miss "keep the `tlb_txn` slot held until its walk response lands", while PSQ §3.9 issues the retry on a separate slot. It is unclear whether a Nack consumes the slot and whether a second (walk-complete) response exists for the original request. | State that a Nack frees the original slot immediately and that only the entry-driven retry carries the walk; or define the second response. |
| X-4 | Medium | StoreUnit §3.2 #4 (fault arm) | "If the faulting cflow's element mask is non-empty, its slot carries `has_exception:0` … and counts as a Hit landing", versus the "degenerate empty-mask case" writing `has_exception=True`. What `line_paddr`/`memory_type` a non-empty-mask fault slot holds is undefined. | A faulting cflow should always take `has_exception=True`; state which element-mask case (if any) is meant to be a hit. |
| X-5 | Medium | StoreUnit §1.0 vs §3.6, §4 | §1.0: cross-line scalar "issues two cflows in one pass"; §3.6/§4: two `translate_req` across two s0 cycles. | Delete the "one pass" sentence. |
| X-6 | Medium | RAR §4 "visibility matrix" vs LoadUnit §3.3 #2 | RAR cites LoadUnit §3.3 #2 for "both reads issue at s2 in cycle N and read the same cycle-N L1DCache line view"; LoadUnit §3.3 #2 does not say this. The non-parked arm's closure rests on a D-Cache property stated nowhere. | Add the property to LoadUnit §3.3 and to TestbenchInjection §4 #9 (release at cycle C is ordered after all cycle-C reads). |
| X-7 | Low-Med | Block §1/§3.7 vs Parent §3.4, TestbenchInjection §4 #9 | Block says Sbuffer-empty visibility is a future consequence "not built"; Parent already ORs `¬sbuf_empty` into `has_stores_to_wb`; the TB ties it to 1. | Mark the OR gate as built-but-inert in Block §3.7. |
| X-8 | Low | Block §0 `retire_ready` row vs Parent §3.4 `retire_ready_frontier` row | Parent says the row "holds at a barrier entry until `barrier_processed`" and then that "the exclusion subsumes the hold"; Block says no barrier clause. Parent's `visibility` row omits the barrier clause that Block/PSQ carry. | Align both rows with PSQ §3.8 (the stated home). |
| X-9 | Low | PSQ §2 `sta_done` row vs PSQ §3.4 | §2: set at the `write_addr` edge; §3.4: for a Nacked uop "`sta_done` waits for its re-issue to land". | Pick one and state the Nacked arm in the §2 row. |
| X-10 | Low | RAW §5 vs RAW §3.3 P1 | §5: a same-line non-overlapping pair is a false positive; P1 uses `overlap_match` on 64-bit bitmaps, so it should not match. | Remove the sentence or state which match kind is coarse. |
| X-11 | Low | Block §0 I15, RAW §0, RAR §0 | "RAR/RAW occupancy is at most `LRQSize`" is trivially true (96/56 < 120) and hides that `C_RAR`/`C_RAW` replays exist. | Say "occupancy ≤ RARSize/RAWSize; overflow replays". |
| X-12 | Low | VSQ §1 (`n = log2(VSQSize)`), VSQ header wiring rows (W1, W3), PSQ header wiring rows (W1, W3, W13, W16, W17) vs Block §2 (`IdxW(VSQSize / NumEnabledThreads)`) and Parent §1.2b (W1a…, W4…) | Stale references. | Update. |
| X-13 | Low | Numbering | Block has §6 then §9; invariants skip I7; Parent §3.7 skips item 6; W30 is absent; the W-table is not in numeric order. | Renumber or state the gaps are retired ids. |
| X-14 | Low | VSQ §4.1 step 3, §3.2 #1a | VSQ mentions "FreeList drains at ≤ `free_width`/cycle" although the VSQ is a ring, not a FreeList consumer. | Delete. |
| X-15 | Low | Block §0 I18 / LRQ §3.2a ("no load park exists") vs LoadUnit §3.3 #1, §3.5 | There are three mid-pipeline holds (s3 `hold.park`, s2 `excl_in_flight` hold, s1 page-crossing hold). The claim is true only for the visibility condition. | Qualify the sentence ("no park on visibility"). |
| X-16 | Low | Block §0 "Merge-buffer slot" row and RAR §0 ("registration rides the LRQ entry") vs RAR §0/§2 ("no association field exists on either side") | The registration does not ride the LRQ entry; its lifetime is independent. | Drop the "rides the LRQ entry" wording. |

### 3.2 Clarity

- **Volume and repetition.** The `sta_done` / empty-set-vacuity argument appears at least nine times in the Block spec alone (§0 `sta_done`, `cflow-resident`, frontiers, `drained`, `retire_ready` rows; I4; I17; I18; §3.6 bullets; §6.2 step 4; §6.4a step 5) and again in PSQ §1.2, §3.4, §3.8 and VSQ §3.2. Each restatement drifts a little (X-2, X-8, X-9 are direct consequences). The set would be roughly 40–50 % shorter with a single statement per rule and references elsewhere.
- **Negative-space prose.** A large share of the text says what does *not* exist ("No `uq`", "No `xhold`", "does not stand", "is rejected", "A reader must not …"). This is useful history but not requirement; it should move to an appendix of rejected alternatives or a change log.
- **Missing models.** There is no per-entry lifecycle diagram (VSQ entry: alloc → STA → executed → retired → drained → freed; LRQ entry: born → scheduled/pass_in_flight → replay/complete/killed-held → free), no table of the six frontiers × their conjuncts × their consumers in one place (the information is spread over Block §0, §3.6, Parent §3.4, PSQ §3.8, LRQ §1.2), and no cross-block same-cycle ordering beyond Parent §4.3's two-line statement.
- **Identifier overload.** `sq_idx`, `vsq_id`, `sq_phys_idx` (one key), `lq_idx` (slot index *and* age key), `uopIdx`/`uop_idx`/`uop_id`, `VsIdxW` (deprecated alias), `boundary_pos` (vestigial on `ic_squash`, live on VLQ `cancel_after`). The spec acknowledges each alias but keeps using all of them in normative text.
- **Undefined or dictionary-only terms.** "settled", "settling event", "park-reused entry", "accept-completion", "landing", "carrier" are used with precise meaning but defined only by usage.

### 3.3 Self-containment

- The claim "a reader needs no v1 spec" holds for the LSQ interior. The frozen v1 port rows and their v2 replacements are both given.
- The set depends on neighbour behaviour for correctness in places that are not just interfaces: Commit's ROB-head gate past `psq_cmt_ptr` (Parent §3.4), WriteBack `isSquashed` filtering and signal-only `create_vec_load` (Block §3.5(b)), PhysRegFile byte-masked vector write ports (Block §2.2), Commit's `vl_new` handling (MergeBuffer §3.4), trap-time commit of a partial vector destination (Block §3.5(b)). These are listed (Block §9) but not specified; several of the functional findings below (F-2) live exactly at that boundary.
- I8 (red tests first) is honestly declared unmet: only `test_w0_frozen_ports.py` and `test_wrow_census.py` exist.

### 3.4 Logical coherence

Strong points are listed in §2. The gaps are F-2, F-3 (semantic), F-4 (argument depends on a contested hold), and one unstated premise (X-6). The liveness arguments for the NSQ/PSQ/RAW triad (replay search window `(W, psq_resv_ptr]`, head grant, commit gate) are consistent across PSQ §3.1/§3.6, Parent §3.4/§3.6 and VSQ §3.2.

---

## 4. Functional correctness findings

### F-1 (High) — VLQ age key and slot mapping are inconsistent and broken for depth 120

**Where:** Block §0 (predicate row, Space row), Block §2 (`LQIdxW`, `LQIdW` rows), Block §2.4a, VLQ §1, VLQ §2 (`state_enq_ptr`, `state_deq_ptr`), LQSupport §1.1 (wrap discipline) and §3.5 (drain formulas).

**What the spec says:**
- Block §2: "`LQIdW = IdxW(VLQSize / NumEnabledThreads) + 2` … The entry bits are extended with `e = 2` extra high bits. The bits increment when the ring's allocation pointer wraps. The slot index is the position `mod (VLQSize / NumEnabledThreads)`." → key = `{wrap[1:0], idx[6:0]}`.
- VLQ §1/§2: "An age key is a modulo-`2^m` sequence … the slot is `ptr mod (VLQSize / NumEnabledThreads)`. The monotone counter is the wrap-aware sequence number above the slot." → key = free-running counter mod 512, slot = counter mod 120.
- Both claim the sign-of-subtraction predicate is exact up to `2^(m−1) = 256`.

**Why it matters:**
1. The two constructions are different functions. Under the Block form the key is not a contiguous serial number across a wrap (the step from idx 119 to idx 0 of the next wrap is 9, not 1), so "safe distance 256" is not the right statement; under the VLQ form it is a serial number but the slot mapping is wrong.
2. Under the VLQ/LQSupport form, a 9-bit counter wrapping at 512 with `slot = counter mod 120` does not produce a ring: keys 480…511 map to slots 0…31, then the counter wraps to 0, which maps to slot 0 again only 32 allocations after key 480 did. Slot 0 is re-allocated while its previous occupant may still be live, and the `[deq_ptr, enq_ptr)` window arithmetic stops being meaningful. The same index rule ("extended counter modulo `size`") is used by the LRQ FreeList (`LRQSize = 120`) and RAR (96) in LQSupport §3.5.
3. VLQ §3.5 and RAR §3.3 nevertheless rely on "the half-range is 256 at the current sizing".

**Suggestion:** make every ring/free-list structure a power of two (`VLQSize = 128`, `LRQSize = 128`, `RARSize = 128`; the cost is 8 + 8 + 32 entries) and keep `m = n + 2`. If 120 must stay, define the key as `{wrap, idx}` *and* state that the exact-compare bound is the depth (120), not 256, and index slots by a separate pointer that wraps at 120.

### F-2 (High) — FOF truncation with tail-agnostic policy changes `vl` without squashing younger instructions

**Where:** Block §3.5(a) (`vl`, `vstart` are "the INSTRUCTION's decode-time CSR snapshot"), Block §3.5(b), MergeBuffer §3.4 #3 and #6a.

**What the spec says:** on a fault-only-first load with partial success, exactly one uop carries `vl_new = fault_elem` (#6a) and Commit sets `vl`. With `vta = 0` MergeBuffer emits a truncation squash of all strictly younger instructions. With `vta = 1` "no squash or non-commit occurs".

**Why it matters:** every younger instruction already in the ROB carries the old `vl`. After `vl` shrinks, those instructions must operate on fewer elements. With tail-undisturbed policy on a younger instruction (e.g. `vadd` with `vta = 0`), re-execution with the correct `vl` must leave the old values in the tail; with the stale `vl` it has already overwritten them. Scalar code that reads `vl` (loop epilogue) also sees the new value at commit while vector work was done with the old one. The squash is therefore required in both arms; the `vta` bit only changes what is written into the faulting instruction's own tail elements.

**Suggestion:** emit the truncation squash in both arms, or, if the intent is that `vl` is not updated in the agnostic case, say so and stop carrying `vl_new`. Please confirm against the RVV v1.0 clause for fault-only-first loads (the reviewer's reading is that `vl` is reduced in the agnostic case as well).

### F-3 (High) — Widening loads: flow-to-element mapping packs instead of extending

**Where:** VectorLSQ §3.4 "`SEW ≠ EEW` composition", VectorLSQ §2 `flowNum` table, MergeBuffer §2 "Widening and narrowing", MergeBuffer §3.1 #2 (`sext`).

**What the spec says:** "Under widening (`EEW < SEW`), flow `e` maps to SEW element `⌊e·EEW/SEW⌋` at byte `(e mod (SEW/EEW))·(EEW/8)`." That places `SEW/EEW` memory elements inside one SEW element. MergeBuffer §3.1 #2 then routes each byte "applying `sext` EEW→SEW extension".

**Why it matters:** an RVV load with `EEW < SEW` (for example `vle16` with `SEW = 64`) takes each `EEW`-bit memory element, zero- or sign-extends it, and writes one SEW element; the destination occupies `EMUL = LMUL·EEW/SEW` registers and `vlmax = EMUL·VLEN/SEW`. Packing several memory words into one element is not an RVV load. The two statements in the spec cannot both be true, and the participation window `[u·(VLEN/SEW), (u+1)·(VLEN/SEW))` only holds under the extension rule.

**Suggestion:** replace the widening branch by "flow `e` → SEW element `e` (extended per `sext`)"; keep `flowNum = VLEN/EEW` as a reservation upper bound if desired, but state that a widening uop participates with at most `VLEN/SEW` flows.

### F-4 (Medium-High) — `psq_cmt_ptr`: does the commit gate wait for the RAW check?

**Where:** Block §0 "Reservation pointers" row and VSQ §2 on one side; PSQ §3.8 "The commit pointer", Parent §3.4 `psq_cmt_ptr` row and the paragraph before the publication table on the other.

**Why it matters:** Parent §3.4 argues "a store does not commit until its RAW check settles … a violation fires on the same edge as its settle … the younger load never commits". That argument requires the commit gate to hold on a check-pending store. VSQ §2 says the opposite ("`psq_cmt_ptr` does not wait on RAW check completion"), and the Block row lists only residency. If the VSQ sentence is the intended behaviour, a younger load can commit inside the P0–P3 window and a later nuke cannot repair it.

**Suggestion:** delete the VSQ §2 sentence and add "check-complete" to the Block §0 row.

### F-5 (Medium) — Store TLB-miss transaction-slot lifetime

See X-3. In addition, with `TLBTxnN = 4` (16 slots) and three store translate issuers per cycle, holding a slot across a page walk stalls STA s0 under a TLB-miss burst; the spec calls 16 "an accepted ceiling, not a derivation". Please state the occupancy model and size the table from `DTLBPorts × walk latency` or free the slot at the Nack.

### F-6 (Medium) — RAR same-cycle release-versus-query ordering is an unstated premise

See X-6. A release at cycle C is invisible to a query at cycle C. Correctness then needs: a D-Cache read issued at cycle C observes the pre-release line, and the data returned to that read is the pre-release value even if it arrives after the refill. The spec should state this as a D-Cache/TB obligation.

### F-7 (Medium) — Store fault arm for vector cflows

See X-4. As written a faulting vector cflow with a non-empty element mask is recorded as a normal address-bearing entry while the trap is raised elsewhere; it is undefined which address it forwards and RAW-checks with.

### F-8 (Low-Medium) — AMO is not atomic with respect to external agents

The AMO reads at its `C_ST` pass and writes at post-commit drain; E1 snoops reach only RAR and the LR reservation. This is fine for the single-hart, testbench-served memory and is the standard "drain older stores, then read" design, but the write is not performed as part of the read transaction. Add this to Block §3.7's list of PL2-integration consequences.

### F-9 (Low) — Vector instruction partial squash is not supported

RAR's intra-instruction arm and every vector trap flush or restart the whole instruction (`vstart` at chunk granularity). This is a legal choice; the cost is recorded here only so that it is a decision rather than an accident.

### Items checked and found coherent

- Credit conservation (reserve / STA release / accept-pop / cancel return / replay-free) closes in every path the spec enumerates, including the partial-run cancel (`psLsElem_latched − k`).
- The PSQ-full replay search window `(W, psq_resv_ptr]` with the floor at `psq_cmt_ptr`, the head grant and the ROB-head commit gate together give a plausible liveness proof (PSQ §3.6, VSQ §3.2 head grant).
- RAW register/release versus the P0–P3 pipeline and `num_w_delay = 2` is closed for the N, N+1 and same-cycle cases.
- LRQ echo-hold (`echo_pending`, `tlb_echo_pending`) prevents late-response aliasing after a kill.
- TLBI freshness without an epoch is structurally sound for stores (slot `invalidated` flag) and loads (`req_condemned`, one outstanding request per entry).
- FENCE / aq-anchor placeholders, zero-participation stores and `has_exception` stores are excluded from the right frontiers and freed by the right triggers.
- `sq_snap` taken pre-own-reserve removes the AMO self-dependency cycle (Block §6.3).

---

## 5. Hardware implementation friendliness

| ID | Sev | Finding | Suggestion |
|---|---|---|---|
| H-1 | High | **No cycle-time budget.** Seven combinational prefix folds per thread per cycle (six frontiers + `psq_cmt_ptr`), each depending on per-VSQ-entry facts that need the PSQ link walk (PSQ §3.8); LRQ entries poll four frontiers every cycle; `retire_ready` is registered one cycle late (PSQ §4). Block §0 says the "timing and area budget of the combinational fold is a separate derivation, not stated here". | Add a timing section: stage count for fact → fold → publish → wake → select → s0, and which comparisons are registered. Expect to pipeline the folds and accept a 1–2 cycle wake latency; state it now so LRQ wake semantics are written against it. |
| H-2 | Medium | **Extended-counter indexing for non-power-of-two sizes** (F-1) is an RTL defect, not just a documentation one. | Power-of-two sizes. |
| H-3 | Medium | **Two mechanisms for one relation.** VSQ §1.3/§3.4 specify a pre-computed 128×128 age matrix *and* Block §0 specifies the sign-of-subtraction comparator; PSQ forwarding is said to consume the matrix. | Keep the comparator; delete the matrix (saves ~16 Kb and a maintenance hazard). |
| H-4 | Medium | **Non-power-of-two ring plus FreeList in LRQ** (120 entries, `alloc_width = MaxFlowNum`, pending-free mask drained at 4/cycle). | `LRQSize = 128`; see P-8 for the drain rate. |
| H-5 | Medium | **Per-(tid, vsq_id) records owned by the PSQ** (`nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `replay_freed`, `sta_done`) are VSQ-entry fields in any RTL implementation. The ownership split forces a second keyed array. | Move them into the VSQ entry; keep the PSQ as the only *writer*. |
| H-6 | Medium | **Two-tenant data buffer.** `elem_set` is written into the PSQ `data` buffer at STA and overwritten by `write_data` (PSQ §2 `data` row), with a park-reuse inversion and a "read before same-cycle overwrite" rule. | Store `elem_set` (16 × 4 b) as a separate field; the area cost is small and the STD/STA same-cycle rule disappears. |
| H-7 | Medium | **Flop-based storage assumed everywhere.** Rough parity estimate from the field tables: PSQ ≈ 22 Kb, LRQ ≈ 30 Kb, VSQ ≈ 15 Kb, NSQ ≈ 5 Kb, MergeBuffer 11 Kb (given), `storeList` ≈ 11 Kb, SSIT ≈ 10 Kb, RAR/RAW ≈ 11 Kb, VLQ ≈ 4 Kb; total ≈ 120 Kb. | State which arrays are SRAM (PSQ data, LRQ entries, MergeBuffer `old_vd`, SSIT) and which must be flops (frontier facts, `canWB`, link heads). |
| H-8 | Low-Med | **Early-complete speculation** (LoadUnit §3.8): per-cflow L1/L2 shift registers, `state_early_fired`, split-load re-basing, vector per-uop countdown with re-push, `fu_nack` timing, kill compensation through a `fu_real_complete` mask. | Worth keeping, but give the expected latency benefit (≈ `L1_HIT_LAT − ISS_LAT` cycles on a dependent chain) against the state so the trade is explicit. |
| H-9 | Low-Med | **`iq_dispatch_echo`, `state_coalesce`, the VectorLSQ iq-idx latch (≤ 248 entries) and the parent pending table (VLQ-sized)** are four carriers for per-uop dispatch→issue state, while the spec repeatedly states that "no per-uop record exists". | Name them as records and consolidate (pending table + iq-idx latch can be one VLQ-indexed table). |
| H-10 | Low | **Combinational mesh reads with no registered boundary**: LoadUnit s0/s2 read `rob_head`, three frontiers, `excl_in_flight`, the pending table, `rar_full`/`raw_full`, the redirect register and LRQ `free_count` in one pass. | List which reads are same-cycle and which are registered in a "read mesh" table (Parent §1.2a is a start; add a latency column). |
| H-11 | Low | **Vestigial/dead state**: store-side `is_frag1`, `translate_result.l1_data`, `storeList.addr_ready` ("no operational reader"), RAW `datavalid` ("always True"), `ic_squash.boundary_pos`, `VsIdxW`. | Remove or mark as reserved in one list. |

---

## 6. Performance suggestions

| ID | Impact | Finding | Suggestion |
|---|---|---|---|
| P-1 | High for scalar code | **Scalar stores reserve 2 credits always** (Block §0 I15, PSQ §0). `PSQCredits = 80` admits 40 scalar stores pre-STA while `VSQSize = 128`; the NSQ convoy (Parent §3.6 rule 0, one promotion per cycle) becomes the common case. | Reserve 1 credit for scalar stores and let the rare line-crossing case use the existing PSQ-full search / self-replay (PSQ §3.1) for its second cflow, or keep a 2-entry crossing loan. Alternatively compute `nsLsElem` from `vl`/`vstart` for vector stores (I15 currently forbids this), which removes up to 15 wasted credits per short or masked uop. |
| P-2 | High for store→load chains | **No multi-store forwarding** (PSQ §3.3 rule 2(d)): a load whose bytes come from two older stores in the same line waits (`C_SMF`) until the older store *drains*, which is post-commit. Adjacent-byte or half-word stores followed by a word load are common (struct initialisation, memcpy tails). | Forward from the two youngest covering entries (a second CAM match and a byte mux), or let the younger supplier forward and fill the remainder from the D-Cache once the older store is visible. |
| P-3 | Medium | **Drain width 1, post-commit only** (`DcacheWritePorts = 1`, "16 cycles per maximal uop, accepted cost"). | `DcacheWritePorts = 2` costs one more beat port on the D-Cache/Sbuffer and doubles store-drain-limited cases (scatter stores, store bursts). |
| P-4 | Medium | **Vector issue rate 1** (`VLoadPorts = 1` shared by loads and stores, `FlowIssueRate = 1`). A 16-element gather is 16 translate + 16 D-Cache beats; an LMUL=8 byte store holds its STA lane for up to 8×16 cycles. | Two cflows per cycle per pipeline (two `translate_req` lanes, two `LoadPorts`-side accepts) is the natural next step; the `DTLBPorts` census and LRQ `alloc_width` already have the form to absorb it. |
| P-5 | Medium | **Vector-store LFST is off by default** (`VEC_LFST_ENABLE = 0`, Block §2.3). With it off, vector stores never enter `storeList`, so RAW training for a vector-store→load pair is dropped (StoreSetCL §3.2 #0) and the pair re-nukes on every dynamic instance. | Default the bit on, or train at instruction granularity with a per-instruction LFST entry (one `vsq_id` per instruction, the first uop) so that the common case is predicted. |
| P-6 | Medium | **AMO holds its VLQ entry and `ld_wb_ptr` until the store half drains post-commit** (VLQ §3.3 `amo_hold`). Every younger load's RAR registration stays pinned (`deq_not_block` cannot release), so RAR fills and loads take `C_RAR` replays after each AMO. | Release the VLQ entry at completion and keep the `lq_idx` in a small AMO-pair record for the replay case (the parent pending table already exists for this). |
| P-7 | Medium | **s3 park occupies a whole `LoadPorts` instance** while the D-Cache has not accepted the request (LoadUnit §3.5): one long MSHR wait blocks a third of load throughput. | Treat cacheable non-accept like `C_DM` (return the entry to the LRQ and re-issue when `rdy()`), so the pipeline instance is released. |
| P-8 | Medium | **Squash recovery is throttled by `free_width = 4`** (LQSupport §3.5): after a redirect that kills ~100 LRQ entries, capacity returns at 4 entries/cycle, so the LRQ is half-empty for ~25 cycles right when refetched loads need it. | Free non-echo-held entries in the squash pass itself (they are exactly the ones with nothing in flight) and keep the paced drain only for echo-held slots. |
| P-9 | Low-Med | **LRQ banked selection is not work-conserving** across banks (`lrq_idx mod LoadPorts`, "cross-bank age is not compared", LRQ §3.3). | Allocate `lrq_idx` from a bank that is currently idle, or allow a bank with no candidate to serve another bank's winner. |
| P-10 | Low-Med | **LRQ-full squash-breaker** (LRQ §3.9) resolves a full queue by flushing from a victim load. Each firing is a pipeline flush. | Reserve `MaxFlowNum` LRQ entries for the thread's oldest ungenerated uop (allocation is already oldest-first within a call); the head then always progresses and the breaker, its `breaker_pending` latch and the `kind = breaker` violation class can be removed. |
| P-11 | Low-Med | **SC resolves only at the ROB head** (StoreUnit §3.4 #2), so a dependent branch waits for the SC to reach the head. Standard and correct; noted as a known cost. | A younger-generation check (an intervening store to the reservation set from this hart) would allow speculative resolution; not recommended for a first implementation. |
| P-12 | Low | **`bc_free_sq_entries` is deliberately loose by 2×** for scalar stores (Parent §2). | Publish `⌊free_credits / 2⌋` for the scalar count so dispatch back-pressure is accurate. |
| P-13 | Low | **Vector unaligned accesses trap** (s0 raise). Legal, but the trap handler cost is two orders of magnitude above a hardware split. | Medium-term: split vector flows on the 64 B line like scalar loads already do (the two-cflow cross-line mechanism exists). |
| P-14 | Low | **`C_ST` for every AMO/LR waits for all older stores to drain**, and every following store waits behind the AMO's frontiers. Standard; noted. | — |
| P-15 | Low | **RAR release port is one event per cycle** (E1 is single-Valid). With 3 load ports evicting lines, releases can be dropped by a future real producer; the spec makes this a producer contract. | Plan a small release queue in the L1 model. |

---

## 7. Hardware cost reduction suggestions

| ID | Saving | Finding | Suggestion |
|---|---|---|---|
| C-1 | ~5 Kb + a queue and its arbiter | **NSQ is a second 128-entry queue with a 1:1 holder for every VSQ entry** (Parent §3.6, `NSQSize = VSQSize`), holding only ids plus `nsLsElem`; promotion is one grant per cycle with a global park. | Keep a parked store in its IQ entry and add a "credit available" wake (broadcast when `free_credits` crosses the waiting `nsLsElem`, the same mechanism `mdp_wakeup` already uses). The VSQ entry already exists and is pre-STA, so nothing else is needed. |
| C-2 | ~16 Kb + logic | **Age matrix** (H-3). | Delete. |
| C-3 | Small | **`eorn` duplicates `free_credits`**: `outstanding ≤ PSQSize + eorn` is the same fact as `free_credits ≥ IORN − eorn` (PSQ §3.0). | Store `outstanding` once, or drop `eorn` and derive the threshold from `free_credits`. |
| C-4 | One keyed array | **Per-(tid, vsq_id) PSQ records** (H-5). | Fold into VSQ entries. |
| C-5 | One table | **Pending table + VectorLSQ iq-idx latch + `fs_idx` latch** (H-9). | One VLQ-indexed per-uop table. |
| C-6 | Rule simplification | **STD-before-STA data-only parks** consume PSQ slots with no credit accounting, which forces the park-Nack → replay-search path and the park-reuse tenancy inversion (PSQ §3.2, StoreUnit §3.3/§3.5). | Hold scalar STD data in the VSQ entry (8 B) and vector STD data in `vstd` until STA, or let STD back-pressure the ReadOperand path; both remove the data-only entry class. |
| C-7 | Dead state | H-11 items, plus `state_free_lq/sq` latched snapshots that duplicate combinational counts. | Remove. |
| C-8 | Rules | **Three frontiers carry near-identical folds** (`visibility`, `retire_ready`, `psq_cmt_ptr` differ by one conjunct each) and the spec forbids deduplicating them. | One per-entry fact vector with three *registered* pointer variants is the RTL shape; state it so the "must not be merged" rule is read as a consumer-identity statement, not an area statement. |

---

## 8. Documentation improvements

- D-1 Separate **requirement** from **rationale**: move every "why the fact exists", "rejected alternative" and "does not stand" paragraph to a per-file "Design notes" appendix; keep one normative statement per rule at its named home.
- D-2 Add a **VSQ-entry and LRQ-entry lifecycle** section (states, events, the two or three free triggers each) with a diagram; the same for the six frontiers (one table: conjuncts, barrier clause, settled escape, consumers, latency).
- D-3 Add a **cross-block same-cycle ordering** table: RAW settle pulse vs PSQ `raw_check_settled`; PSQ replay-free vs LRQ reader steps (LRQ §4 mentions it); Parent fan-out order vs each child's intra-pass order; `retire_ready` registration vs `set_can_wb`.
- D-4 Add a **timing budget** section (H-1) and a **storage table** for the whole set (MergeBuffer §2 is the model to copy).
- D-5 Replace alias spellings in normative text by the canonical ones (`vsq_id`, `lq_idx` for the slot and `LQIdW` key only where the age key is meant); retire `sq_phys_idx`, `sq_idx`, `VsIdxW`.
- D-6 Record the **ISA-semantic decisions** (FOF truncation, widening/narrowing loads, vector unaligned trap, partial first-fault commit with `vstart`) in one place with the RVV clause each one implements, so that F-2 and F-3 can be checked against the ISA text rather than inferred.
- D-7 State the **test status** per obligation (I8 is unmet); once tests exist, map each finding ID above to the test that covers it.

---

## 9. Prioritised action list

| Priority | Item | Type |
|---|---|---|
| 1 | F-1 VLQ/LRQ/RAR size or key construction | Functional / RTL |
| 1 | F-2 FOF tail-agnostic truncation squash (or no `vl` update) | Functional |
| 1 | F-3 widening-load mapping | Functional |
| 1 | F-4 `psq_cmt_ptr` check-pending hold; align Block §0 and VSQ §2 | Functional / consistency |
| 2 | X-3/F-5 store TLB-miss slot lifetime; size the `tlb_txn` table | Clarity / perf |
| 2 | X-4/F-7 store fault arm | Clarity / functional |
| 2 | X-6/F-6 RAR same-cycle release premise in LoadUnit/TB | Functional premise |
| 2 | H-1 timing budget for folds, wake and commit paths | HW friendliness |
| 3 | P-1 scalar credit = 1; P-2 two-store forwarding; P-5 vector LFST default | Performance |
| 3 | C-1 remove NSQ; H-3/C-2 remove age matrix; H-5/C-4 fold PSQ per-key records into VSQ | Cost |
| 3 | P-6 AMO VLQ hold; P-7 s3 park → LRQ; P-8 squash free rate; P-10 breaker → headroom | Performance / cost |
| 4 | X-5, X-7 … X-16; D-1 … D-7; H-11 dead state | Documentation |

---

## 10. Review method and limits

- All 15 files were read end to end in the main agent; findings were recorded per file and then cross-checked against the homes each file cites (Block §0/§2/§3.6, Parent §3.4, PSQ §3.8).
- The reviewer did not run the CL model (no code was in scope) and did not open neighbour specs (Commit, ROB, IQ, WriteBack, PhysRegFile, DTLBProbeCL); where a finding depends on a neighbour (F-2's `vl` update, X-6's D-Cache ordering) this is stated.
- Line references are to the files as they exist in `block_spec_cl_ste100` on 2026-12-16.

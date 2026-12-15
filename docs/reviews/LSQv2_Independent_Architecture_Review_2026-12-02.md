# LSQv2 Independent Architecture Review

**Review date:** 2026-12-02  
**Repository commit:** `bf94513c6569a9aef9f6a14d390007a9a126a158`  
**Scope:** LSQv2 Block specification and all supplied LSQv2 sub-block/injection specifications, cross-checked against the repository paths and tests needed to establish implementation traceability.  
**Review method:** document and repository-contract review only. No files under `docs/reviews` were read or used.

## Executive verdict

**Verdict: the LSQv2 specification set is architecturally promising but not yet a consistent, self-contained, implementation-ready contract at the reviewed commit.** It contains many strong hardware-facing decisions—explicit age-key spaces, cflow granularity, per-uop identity, PSQ credit ownership, TLBI response attribution, replay/kill lifetimes, vector participation rules, and broad negative-test obligations. Those strengths make it a useful design baseline.

However, the set still contains several **confirmed live contradictions** at interfaces that determine queue occupancy, response attribution, retirement, replay, and recovery. The most consequential are:

1. scalar line-crossing load cflow semantics disagree across the Block specification and its flow description;
2. VLQ retirement-watermark meaning conflicts with the Block/Parent contract;
3. VectorLSQ and TestbenchInjection retain contradictory squash and lifetime rules;
4. PSQ cancel-free ownership is circular, and same-cycle redirect/retire/TLBI ordering is incomplete;
5. StoreSet v2's required implementation/API is materially different from the checked-in implementation;
6. several child contracts name state or transport that has no complete owner or wire-level definition; and
7. the advertised `pymtl3/o3/lsq_v2/` implementation and most named behavioral tests are absent at this commit.

Accordingly, this report recommends treating the current set as a **pre-implementation architecture specification**. It should not yet be used as the sole sign-off contract for hardware or a claim of functional closure. The first release gate should be a semantic cleanup pass that establishes one authoritative rule per interface, followed by a machine-checkable interface model and focused behavioral tests before any timing/area conclusions are accepted.

## Confidence, limits, and evidence status

Confidence is **high for the cited specification contradictions and repository-presence findings**, because the review uses the supplied section findings plus direct inspection of the pinned checkout and representative specification/test files. Confidence is **moderate for cross-spec interpretation findings** where the documents use amendment/history prose and delegated ownership rather than one concise normative equation.

This is **not functional proof**. The repository contains no `src/cpu/pyo3/pymtl3/o3/lsq_v2/` implementation directory at the pinned commit. The only files under `src/cpu/pyo3/pymtl3/o3-block-tests/LSQv2/` are `conftest.py`, `pytest.ini`, `test_w0_frozen_ports.py`, and `test_wrow_census.py`; the latter explicitly says it is a spec-text test with “no DUT, no PyMTL3, no simulation” (`src/cpu/pyo3/pymtl3/o3-block-tests/LSQv2/test_wrow_census.py:31-35`). No build, pytest, RTL, or PyMTL behavioral result is claimed here. The Block itself labels I8 pending at `src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:34`, despite also describing several proofs as discharged at `:13`.

The review covered the full supplied document set: `LSQv2_Block_Spec.md`, `LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md`, `LSQv2_LoadUnit_SubBlock_Spec.md`, `LSQv2_MergeBuffer_SubBlock_Spec.md`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, `LSQv2_StoreSetCL_SubBlock_Spec.md`, `LSQv2_StoreUnit_SubBlock_Spec.md`, `LSQv2_TestbenchInjection_Spec.md`, `LSQv2_VectorLSQ_SubBlock_Spec.md`, `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`, and `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`.

## Severity-ranked findings

Severity labels distinguish **confirmed defect/contradiction** from **ambiguity**, **missing contract**, and **optional optimization**. Line references are repository-relative.

### Critical / release-blocking

#### C1. StoreSet v2 contract and repository implementation are different architectures — confirmed repository mismatch

**Evidence:** The v2 specification requires `pymtl3/o3/lsq_v2/store_set_cl.py`, a five-field `check_inst(tid, pc)` result, bundled `alloc_store`, `mark_store_addr_ready`, `free_store`, `replay_free`, two LFST slots, strict/vector gating, and `mdp_wakeup` (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md:35-66, 73-79, 104-130`). At the reviewed commit, the available implementation is the older `src/cpu/pyo3/pymtl3/o3/store_set_cl.py`, whose module/API is the scalar, no-output form (`:1-19, :57-67, :268-361`) and whose state has one LFST value/valid bit per SSID (`:132-137`). The v2 implementation path is absent.

**Impact:** This is not ordinary interface drift. The required state lifetime, replay restoration, vector gating, wakeup behavior, and API cannot be instantiated from the checked-in module. Existing tests can pass while the reviewed architecture is entirely unimplemented.

**Action:** Make the cutover explicit and atomic. Either land the v2 implementation and parent imports at the declared path, or mark the v2 specification as future/pre-cutover and provide a compatibility boundary. Add an elaboration test that checks every v2 port and state owner, and a negative test that fails if the retired one-slot API remains.

#### C2. PSQ asynchronous cancel-free protocol is circular — confirmed interface/liveness defect

**Evidence:** PSQ defines `cancel_return` as a listener on every VSQ FREE/DEALLOC edge (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:56-59`), but its redirect rule also describes `cancel_return` as the event that triggers asynchronous physical free (`:316`). VSQ describes the cancel-free landing as a further FREE/DEALLOC event (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md:23`). No PSQ-owned pending record, service rule, acknowledgment, or bounded completion path is defined.

**Impact:** VSQ can wait for a cancel-free landing that PSQ cannot initiate without first observing that same landing. The resulting credit payment and deallocation progress are not uniquely implementable, so liveness and conservation are unproven.

**Action:** Define a directional state machine: redirect marks the VSQ/PSQ ownership; PSQ records `cancel_pending`; PSQ waits for specified response/drop conditions; PSQ invalidates the physical slot and pays the exact outstanding credit; then PSQ emits one typed cancel-return event consumed by VSQ. State all same-cycle priorities and reset/late-response behavior.

### High severity

#### H1. Scalar line-crossing load semantics conflict across the Block contract — confirmed contradiction

**Evidence:** The Block concept states a scalar line-crossing load is two cflows (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:40`). The supplied Block review identifies other live text in the same document (§1, lines 112-114) that says cacheable crossings split but NC/device crossings remain one cflow/one transaction, while §6.4 lines 681-683 describes every load cflow as independently translated/coalesced. The Block also says NC/device loads use the normal LRQ path (`:23`).

**Impact:** LoadUnit, DTLB, LRQ, and response routing can choose different numbers of entries, translations, PA requests, completion events, and attribution records for the same NC/device crossing. Memory type is known only after translation, so the exception cannot safely be decided at dispatch without a special two-part representation.

**Action:** Choose one model and state it once in Block Concept, LoadUnit, LRQ, and end-to-end flow. If NC/device is one transaction, define both page/line translations, fault precision, response attribution, beat assembly, side-effect count, and LRQ occupancy. Otherwise require two ordinary cflows for every line crossing.

#### H2. VLQ uses `retire_pos` functionally while Block/Parent call it advisory — confirmed cross-spec contradiction

**Evidence:** VLQ says `pop_by_retire_pos` stores `retire_pos`, walks the interval `(old watermark, retire_pos]`, sets entries retired, and asserts dequeue behavior (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md:129-140`). Block and Parent instead state that `retire_pos` is advisory and never a functional key, with the functional walk keyed by ROB position (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:376`; `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:205-207`).

**Impact:** Implementations cannot both ignore and use `retire_pos`. A ROB-derived value that is not exactly a VLQ allocation frontier can retire the wrong entries, miss entries, or trigger a false hard assertion, particularly where several vector uops share one ROB entry.

**Action:** Select one authority. Either guarantee and document `retire_pos` as a VLQ frontier key and amend Block/Parent, or change VLQ to consume a defined ROB-keyed/derived retirement result. Add tests for no-load retire batches, mixed scalar/vector batches, and multiple VLQ uops sharing one ROB instruction.

#### H3. VectorLSQ has contradictory squash granularity and IQ lifetime rules — confirmed contradiction

**Evidence:** TestbenchInjection says squash is uop-granular in its conceptual description, but its live interface is `(tid, boundary_rob_idx, include_inst)` with no `uop_idx` (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_TestbenchInjection_Spec.md:21, 34, 46, 55, 152-156, 219-220`). Parent independently defines the same instruction-range W13 payload (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:17-18, 42, 74`). VectorLSQ also states both per-uop IQ lifetime and “free on instruction’s last sibling” (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:34, 83, 117, 125, 131, 170-172, 214-217, 245, 274-278, 284`).

**Impact:** A literal implementation can either kill the wrong granularity or hold/release IQ state at the wrong time. This affects sibling completion, replay-after-free, redirect safety, and late notification filtering.

**Action:** Make instruction-range squash the sole live rule at the external boundary and explicitly state how every matching uop latch is dropped. Make the SQ-Q19 per-uop lifetime the sole live IQ rule, then mechanically remove or tombstone all “last sibling” and `dispatch → last-uop-accept` prose in VectorLSQ, Block, Parent, and tests.

#### H4. RAR squash/deferred-free state is not implementable from the declared state — confirmed missing contract

**Evidence:** RAR says a squash is a logical death sentence immediately while physical FreeList return is delayed, and says CAM queries cannot match the dead entry (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md:103-110`). Its state/mutation tables do not define a `squash_marked`, live, pending-free, or equivalent predicate, nor a precise transition for `allocated` during the drain delay.

**Impact:** Retaining `allocated` permits stale matching; clearing it immediately requires an unspecified occupancy/pending-free state. Reallocation, release marking, query matching, and redirect behavior can diverge across implementations.

**Action:** Define the two-phase state explicitly: logical-live/marked-dead, physical occupancy, pending-free ownership, and drain landing. State which predicates exclude a marked entry, when it becomes reusable, and how simultaneous squash, release, revoke, query, and allocation compose. Add a multi-cycle held-squash test.

#### H5. PSQ same-cycle redirect/retire/TLBI ordering can violate stated invariants — confirmed missing ordering contract

**Evidence:** PSQ requires `squash ∩ canWB = ∅`, but its intra-pass order performs `redirect_clean` before `set_can_wb` and does not state whether the latter is filtered against same-pass redirect (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:316, 386`). Similarly, `mark_stale` precedes `set_can_wb`, while the stale rule excludes `canWB` entries (`:347, :386`).

**Impact:** A store may become drainable after being killed, or be marked stale immediately before retirement. That changes frontier values, response accounting, credit release, and drain eligibility.

**Action:** Define a pre-state/next-state snapshot rule or an explicit priority table. Recommended baseline: redirect dominates retirement and stale marking for the same entry; same-pass `canWB` targets are excluded from stale marking; all derived counters and frontiers use one specified next-state function.

#### H6. StoreUnit cross-line drain order is not guaranteed by response/allocation order — confirmed functional contradiction

**Evidence:** StoreUnit states that low and high line requests issue in successive cycles, but also allows independent response timing and claims the later-arriving cflow becomes the link head so the higher line drains first (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md:128, 212, 218, 256, 295`).

**Impact:** If high returns before low, arrival-order insertion does not guarantee the claimed fixed line order. Nack/fault of one half makes the ordering still less defined, affecting forwarding, RAW timing, and drain consumers.

**Action:** Either carry explicit low/high ordinal metadata and insert in fixed order, or define response/allocation order as architectural and remove higher-line-first claims/tests. Specify mixed hit/Nack/fault cases.

#### H7. Generation arbitration uses per-thread `lq_idx` as a global age key — confirmed ambiguity with functional consequence

**Evidence:** LRQ orders the combined generation union by ascending `lq_idx`, while also stating `lq_idx` is per-thread and cross-thread comparisons are never formed (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md:44, 94, 134, 179, 221`; Parent W6a repeats global ascending order at `LSQv2_LSQParentCL_SubBlock_Spec.md:79`).

**Impact:** Cross-thread requests can be incomparable or equal. Last-slot acceptance can become iteration-order dependent, violating the claimed oldest-prefix policy.

**Action:** Define a global sequence/allocation key and tie-break, or replace “global oldest” with an explicit per-thread arbitration policy and fairness state. Align LRQ and Parent W6a.

#### H8. Page-crossing NC tail PA has no complete LRQ field or transport contract — confirmed missing state contract

**Evidence:** LRQ prose describes `tail_paddr` for a page-crossing NC cflow, but the state table has no such field and the generation, `write_resolved_addr`, and reissue payloads describe only one resolved-address tuple (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md:44-46, 82, 107`). LoadUnit independently requires both PAs for page-crossing NC accesses (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md:46-48, 107-109`).

**Impact:** Tail translation association, partial response, replay, stale marking, kill-before-tail-response, and slot reuse are underdefined.

**Action:** Add `tail_paddr` and validity/association fields, precise head/tail translation payloads, response keys, kill/free clearing, and tests for delayed, Nacked, faulted, and out-of-order page responses.

#### H9. StoreSet translation-clear semantics contradict its replay contract — confirmed implementation/spec mismatch

**Evidence:** The v2 StoreSet contract requires translation to preserve the storeList record while clearing only the LFST state, so replay-free can find the surviving `(tid, vsq_id)` record (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md:75, 86, 126-130, 143`). The checked-in legacy implementation instead invalidates the storeList entry during `clear_lfst` (`src/cpu/pyo3/pymtl3/o3/store_set_cl.py:485-493`) and has no v2 replay-free/addr-ready state.

**Impact:** The required replay restoration and VSQ-id uniqueness guard cannot work against the current implementation; recycled IDs can be mis-associated.

**Action:** Separate translation-clear, squash/free, and replay-free state transitions in the v2 implementation and assert that translation alone never removes the storeList record.

### Medium severity

#### M1. Top-level reset and initial-frontier contract is not self-contained — missing contract

The Block claims qualified self-containment and delegates ten external dependencies (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:13`), but does not provide a single reset contract for six frontiers, VSQ/VLQ pointers, PSQ credits/free list, NSQ heads, TLB tables, LRQ/RAR/RAW validity, recovery state, or pending responses. Child reset prose is scattered and inconsistent in granularity.

**Action:** Add one normative reset section: reset priority/duration, input acceptance, all pointer/counter/valid initial values, first post-reset outputs, response poisoning/drop rules, and reset-to-normal cycle. Every child reset table should reference it.

#### M2. Scaled/multi-thread configurations are advertised but not executable — missing validation contract

Block §2.4 says scaled and multi-thread forms are not implemented/tested, while formulas and global/per-thread pools remain normative (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:286-321`). The same issue affects VSQ width rules and shared credit/TLB arbitration.

**Action:** Scope the current contract to the parity configuration until coverage exists, or add parameterized tests for cross-thread credits, ring wrap, global TLB-slot reuse, owner-qualified comparisons, and promotion fairness. State which configurations are contractual targets.

#### M3. LQSupport FreeList has no finite extended-counter representation or rollover policy

The support spec requires monotone never-wrapping counters but indexes storage modulo size (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md:46, 89-92, 135`). No width, epoch, lifetime bound, saturation, or comparison implementation is defined.

**Action:** Specify finite counter width and proof bound, or an exact modulo-distance comparator and legal lifetime bound, including overflow/reset behavior. Also define ownership/live-state checking for duplicate-free assertions.

#### M4. LQSupport same-cycle call, drain, and write-port contracts are ambiguous

`can_allocate(offset)` refers to prior same-cycle confirmations although `do_allocate` is bounded to one call, while `allocate_slot` has no corresponding base rule (`LSQv2_LQSupport_SubBlock_Spec.md:23, 32-40, 135`). The CAM `write` signature is one key per call while `num_write=3` is described as a physical bank count (`:64-72`). Drain/free visibility and old-state versus next-state query semantics are also unspecified (`:135-156`).

**Action:** Choose one-call or multi-call semantics, define offset bases, separate logical API rate from physical banks, and add truth tables for free/drain/allocate/query collisions.

#### M5. RAW settle pulses and W4/W4b shared packing bypass an exhaustive wiring contract

RAW declares `settle_sta_pulse` and `settle_deferred_pulse` direct to PSQ with no W row, while Parent claims exhaustive parent-owned wiring (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md:62-63`; `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:35-44, 63-77`). The parent also does not specify how STA W4 and deferred W4b producers merge into RAW's one-call, multi-slot interface.

**Action:** Declare direct sibling wires as an explicit exception with reset and pulse-loss rules, or add W rows and parent routing. Define packing ownership, ordering, combined capacity, and channel identity.

#### M6. LoadUnit response transport is underspecified for multiple and two-beat returns

LoadUnit consumes responses by `cflow_hint` but defines no valid/ready, FIFO depth, maximum return rate, or assembly state for two NC page beats (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md:83, 178, 183, 255, 268`).

**Action:** Specify response ownership, buffering, beat index/count, late kill/TLBI behavior, and per-instance arbitration.

#### M7. Vector mask width/packing is not wire-precise

MergeBuffer and Parent use `vma_mask[VLEN]` while saying the producer sends a chunk-local slice (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:55, 86`; `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:75`).

**Action:** Use an explicit chunk width plus shape metadata, or define exact padding, extraction, and assertions for all SEW values.

#### M8. MergeBuffer write-grant/PhysRegFile commit timing is not closed

MergeBuffer says writes are granted without cross-cycle backlog while PhysRegFile buffers writes until the next edge and exposes them later (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:35, 66, 96, 318`; `src/cpu/pyo3/docs/block_spec_cl/PhysRegFile_Block_Spec.md:21, 49-59`).

**Action:** Distinguish queue grant, PhysRegFile acceptance, edge commit, scoreboard-ready, and consumer-read timing. Add a next-cycle visibility test.

#### M9. VStd records and vector coalescer-to-STA handoff lack cancellation/backpressure state

StoreUnit has a pooled `(tid, vsq_id, uop_idx)` VStd record but no redirect reclamation/occupancy lifecycle (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md:104-117, 199-205, 239`). Its s0a enumerator emits one cflow/cycle without a valid/ready or bounded queue to occupied STA latches (`:133-137, 224, 285`).

**Action:** Define allocate/cancel/free and same-cycle kill/accept priority for VStd; define s0a ready/queue behavior and `is_last` preservation under stalls.

#### M10. VectorLSQ atomic admission across VLQ/VSQ/MergeBuffer/PSQ/IQ is incomplete

`accept_vec_uop` returns an `ok` result while requiring multiple child reservations, but no rollback or complete same-pass priority table is defined (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:42-46, 116`; Parent W1/W2/W19b at `LSQv2_LSQParentCL_SubBlock_Spec.md:67-75`).

**Action:** Define the source of `ok`, all child readiness terms, atomicity/rollback, and reset > squash > accept/free ordering (or the chosen policy).

#### M11. TestbenchInjection commit and response protocols conflict with frozen interfaces

Injection allows up to `commitWidth` `commit_stores` calls and even specifies a two-call test, while Commit requires one batch-tail call per cycle and Block freezes one call per thread (`src/cpu/pyo3/docs/block_spec_cl/LSQv2_TestbenchInjection_Spec.md:136-138, 214`; `src/cpu/pyo3/docs/block_spec_cl/Commit_Block_Spec.md:348-358`; `src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:376`). Its independent response controls also lack same-request conflict priority, terminal-state legality, and a store-buffer absorb handshake (`LSQv2_TestbenchInjection_Spec.md:174-183`).

**Action:** Align the injector to the integrated batch-tail event shape and define a per-request response lifecycle and absorb-completion protocol.

### Low severity / clarity and optimization

#### L1. Amendment/history prose remains intermixed with normative rules

The set repeatedly embeds struck or superseded text in live tables, including the Block ruling table and LQSupport sections (`LSQv2_Block_Spec.md:72, 162, 949`; `LSQv2_LQSupport_SubBlock_Spec.md:52-60, 129-135, 182-196`). The Block simultaneously says no open obligation remains while identifying an open test obligation (`LSQv2_Block_Spec.md:13, 34`). LRQ similarly retains a final delta statement mentioning an LRQ `early_fired` bit after assigning ownership to LoadUnit (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:13, 35, 50, 84, 116, 136, 213-215, 306`).

**Action:** Move history into a non-normative appendix/change log. Keep one final rule at each normative home, and distinguish “decision closed” from “verification artifact absent.”

#### L2. Several same-cycle and post-kill field lifetimes are prose-only

LRQ kill holds identity for late echoes but does not provide a field-by-field retained/cleared/invalid matrix (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:47, 98-120, 193-203`). StoreSet lacks a reset-dominates-pending-input rule (`LSQv2_StoreSetCL_SubBlock_Spec.md:35, 70-79`). MergeBuffer lacks a complete physical-free state machine (`LSQv2_MergeBuffer_SubBlock_Spec.md:58, 68-72, 78, 230-235`).

**Action:** Add compact state-lifetime matrices rather than more narrative amendments.

#### L3. Hardware cost and timing budgets are not sufficiently actionable — optional optimization / missing acceptance criterion

The architecture requires six full VSQ frontier folds, running dispatch-plus-promotion credit arbitration, VLQ full-window scan/prefix logic, shared TLBI/stale scans, RAW `P0Slots × RAWSize` comparisons, and broad LoadUnit fan-in. Examples: `LSQv2_Block_Spec.md:57-64`; `LSQv2_LSQParentCL_SubBlock_Spec.md:159-160, 263-265, 304-332`; `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:103-111, 183-186`; `LSQv2_LoadQueueRAW_SubBlock_Spec.md:123, 151, 178`; `LSQv2_LoadUnit_SubBlock_Spec.md:11, 102, 126, 177-178, 255`.

**Impact:** A literal CL model can conceal timing and area problems. Pipelining or serialization would change ready/accept semantics unless explicitly permitted.

**Action:** Add synthesis-facing bounds: maximum sizes, scan/fold depth, fanout, comparator replication, response slots, and allowed pipeline latency. If same-cycle semantics are architectural, document the intended prefix-tree/CAM organization and acceptance budget. If not, define the backpressure protocol for a longer implementation.

## Cross-spec strengths worth preserving

The following aspects are unusually strong and should survive the cleanup:

- The Block gives repository-relative homes for most concepts, widths, ports, W-rows, and ownership boundaries (`LSQv2_Block_Spec.md:38-65`; Parent W-row census at `LSQv2_LSQParentCL_SubBlock_Spec.md:61-77`).
- The age model distinguishes slot identity from age identity, uses explicit wrap-aware subtraction laws, and documents safe-distance assumptions (`LSQv2_Block_Spec.md:48, 56-58`).
- PSQ owns the global credit counter; dispatch reserves static credits while STA releases over-reservation and drain/cancel/replay-free return actual credits (`LSQv2_Block_Spec.md:45-47`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:176-202`).
- The set consistently attempts to separate per-uop, per-cflow, per-thread, and instruction/ROB identities, especially in LRQ, RAR/RAW, MergeBuffer, and VectorLSQ.
- TLBI freshness is intentionally separated from transaction identity, and the parent routing rule uses `tlb_hint` rather than ambiguous address/tag fields (`LSQv2_LSQParentCL_SubBlock_Spec.md:48-49`).
- Difficult corner cases are not hidden: pre-STA vacuity, placeholders, zero participation, stale/Nacked translations, response lifetime, RAW/RAR priority, vector first-fault/vstart, AMO pairing, and credit conservation all have explicit intent and test obligations.
- The test obligations include useful negative controls—wrong squash keys, stale aliases, duplicate credit returns, wrong TLBI routing, and invalid free-list behavior—even though most are not yet landed.

## Prioritized architectural recommendations

### P0 — establish one semantic baseline before implementation

1. Remove or quarantine all struck/history prose from normative tables.
2. Create a one-page “authoritative contracts” appendix covering: cflow counts for every scalar/vector/memory-type case; squash granularity; per-uop lifetime; retirement key; TLBI carrier and epoch removal; response valid/ready; reset; and event priority.
3. Resolve C1/C2 and H1–H3 first. These change queue occupancy and identity and therefore invalidate downstream tests if left open.
4. Freeze the v2 package/API map. Every named implementation and test path should be either present or explicitly marked planned; no v1 module should be mistaken for v2 evidence.

### P1 — make ownership and same-cycle behavior executable

5. Add state-lifetime tables for RAR, LRQ, PSQ, VSQ/VLQ, VStd, MergeBuffer, StoreSet, and TLB/response tables.
6. Add a single next-state/event-priority matrix for reset, squash, redirect, retire/canWB, TLBI mark, response, free, replay-free, and reissue.
7. Define all cross-child event wires not represented by W rows, especially `lq_free_edge`, PSQ↔VSQ link-head/free events, RAW settle pulses, and W4/W4b packing.
8. Define finite widths and overflow/lifetime proofs for every “never wrap” counter and every ring-distance comparator.

### P2 — make parameterization and hardware cost contractual

9. State the supported configuration set. If only parity (`MaxThreads=1`, `VLEN=128`) is intended for the first implementation, say so explicitly.
10. For advertised scaling, add multi-thread and VLEN-parameterized tests for widths, owner isolation, credit draws, TLB slot reuse, frontier folds, and fairness.
11. Add area/timing budgets and permitted implementation alternatives for frontier folds, VLQ scans, RAW scans, LoadUnit fan-in, TLBI scans, and vector coalescing.

## Concise validation and cutover plan

1. **Static contract lint:** parse every W-row, port, width, identity key, reset row, and implementation/test path. Fail on duplicate or conflicting live statements, references to deleted fields (`state_tlb_walk_epoch`, LRQ `early_fired`), and struck prose outside the history appendix.
2. **API/elaboration gate:** land each declared v2 module and instantiate the twelve-child map from `LSQv2_LSQParentCL_SubBlock_Spec.md:9`. Verify all port widths, call-rate bounds, and direct-sibling exceptions.
3. **Directed state-machine tests:** reset/first-active-cycle; reset with pending inputs; scalar cacheable and NC/device line crossings; out-of-order two-half responses; Nack/fault/data conflicts; RAR squash-held entries; PSQ cancel-free; redirect plus canWB; TLBI mark plus response; replay-free plus re-STA; and response-slot reuse.
4. **Identity and ordering tests:** cross-thread LRQ generation contention; shared ROB entry with multiple vector uops; VSQ/VLQ wrap and partition widths; `tlb_hint`/`cflow_hint` attribution; wrong-key negative tests; and fixed cross-line drain order.
5. **Credit/conservation tests:** reserve, over-reservation release, zero participation, NSQ park/promotion, cancel, replay-free, drain, and reset, with assertions that every effective event changes the single PSQ counter exactly once.
6. **Vector and MergeBuffer tests:** mask packing for all SEW values, first-fault/vstart, VStd cancellation/reuse, partial writes, fault-first initialization, clean/fault completion lifetime, PhysRegFile next-cycle visibility, and no stale write after slot reuse.
7. **Integration injection tests:** one authoritative commit batch-tail event; deterministic response-control conflict rejection; explicit store-buffer absorb handshake; six-frontier sampling at the defined phase.
8. **Parameterized and structural timing checks:** parity plus at least one multi-thread and one wider-VLEN configuration; report scan depth, comparator count, fanout, and critical-path assumptions. Only after these pass should I8 or end-to-end closure be claimed.

## Final assessment

The LSQv2 design has a substantial and valuable architectural core, but the current document set is not yet sufficiently consistent, clear, self-contained, or executable to define a functionally trustworthy and hardware-implementation-friendly LSQ. The highest-risk work is semantic, not editorial: settle cflow/retire/squash/free/response identity and ownership first. The absence of the v2 implementation and behavioral tests means this review cannot—and does not—claim functional correctness. Once the contradictions and missing contracts above are resolved and backed by the cutover tests, the set should be in a strong position for implementation and quantitative timing/area review.

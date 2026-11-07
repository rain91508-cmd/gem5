# LSQv2 Independent Architecture Review

**Date:** 2026-11-06  
**Reviewer:** Main agent, independent review  
**Sources reviewed:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2*.md` only  
**Independence:** No other reviewer reports were read. No sub-agents were used.

## 1. Scope and review status

This report records the findings available when the review was stopped. It is **not represented as a completed comprehensive review**.

Twelve of the 15 LSQv2 documents were read in full: the Block, Parent, LQSupport, RAR, RAW, LRQ, LoadUnit, StoreUnit, MergeBuffer, VectorLSQ, PSQ, and VLQ specifications. `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` was reviewed through line 150. `LSQv2_StoreSetCL_SubBlock_Spec.md` and `LSQv2_TestbenchInjection_Spec.md` were not reviewed. No findings are asserted about those two documents or about the unreviewed remainder of VSQ.

All citations below use repository-relative paths and original source line numbers. Abbreviations:

- **Block:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md`
- **Parent:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md`
- **PSQ:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`
- **RAW:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md`
- **RAR:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md`
- **LRQ:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md`
- **LoadUnit:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md`
- **StoreUnit:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md`
- **MB:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md`
- **VectorLSQ:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md`
- **LQSupport:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md`
- **VLQ:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md`
- **VSQ:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

## 2. Executive verdict

**The reviewed architecture is not ready for implementation or functional signoff.** The specification set is not internally consistent, is not self-contained as claimed, and contains multiple confirmed mechanisms that can produce stale loads, dropped stores, speculative device side effects, missing vector accesses, and recovery deadlocks. Several properties are also not hardware-realizable as written, including never-wrapping counters, unresolved interface widths, and very large single-cycle combinational searches.

The strongest parts of the design are the explicit per-cflow identities, transaction-lifetime holds, split accept/response accounting, and the RAW same-pass registration bypass. These are useful foundations, but they do not compensate for the correctness failures below.

## 3. Confirmed critical functional defects

### F01 — IO/device loads bypass the ROB-head gate on their initial pass

**Severity: Critical — speculative side effects are possible before the instruction is oldest.**

The initial scalar load path goes directly through LoadUnit s0–s2 and issues its PA read without consulting LRQ selection (LoadUnit:43–49, 139–162). The IO/device gate exists only in LRQ’s candidate predicate (LRQ:163). A newly generated entry has `scheduled = 1`, so it is not selected by that predicate, and LoadUnit explicitly applies no memory-type gate at s2 (LoadUnit:162, 199).

Consequently, the statement that “first selection is gated too” does not cover the first access. A side-effecting load can issue before it reaches the ROB head. The stale re-translation class also ignores `head_gated` (LRQ:163, 189), creating another path back into the same ungated pipeline.

**Required fix:** intercept IO/device passes before the first PA access and hold them in LRQ until `rob_idx == rob_head`. Add an end-to-end first-issue test, not only a selection-candidate test. The existing test at LRQ:262 checks only the selection predicate and misses this path.

### F02 — Cross-line scalar loads have no RAW/RAR key for the high line

**Severity: Critical — stale data on the second line is not reliably detected.**

A line-crossing load receives two independent translations and two D-cache beats, but only the low side creates the sole RAR/RAW registration (LoadUnit:203, 208; RAR:20–22, 153, 169, 195). The high side is explicitly just a completion splice with no registration key.

For an 8-byte load at offset 60, the low and high four bytes have different line addresses and may be on different pages. An older, initially invisible store to the high line cannot match the low-line registration. A later write to that line therefore has no guaranteed RAW nuke, and release/RAR handling has no high-line key either. This is a real stale-read scenario, not a terminology issue.

**Required fix:** represent both line keys in violation tracking, or allocate a second ordinary cflow with its own LRQ/RAW/RAR identity while retaining one architectural completion. Test RAW and RAR independently on the high line, including a cross-page store/load pair and a snoop on the high line.

### F03 — NC store behavior is contradictory and can lose both data and ordering

**Severity: Critical — an NC store may be dropped, and a younger NC load may retire stale.**

PSQ:249 requires normal/NC/device stores to issue real D-cache writes. In contrast, PSQ:231, 319, 365, and 380, StoreUnit:162 and 276, and RAW:25 and 167 group NC with `has_exception`, skip RAW, and describe a no-op pop. Those are incompatible behaviors.

The RAW carve-out is unsafe even if the write still drains. Plain NC loads are not head-gated (Parent:310; LRQ:163) and continue to register for RAW detection. If the older NC store skips its check as “vacuously complete,” a younger speculative NC load can read old data and retire without a later violation repair. If the no-op interpretation wins, the older store disappears entirely.

**Required fix:** separate `has_exception` from memory type. NC/device stores must perform their architected writes and participate in RAW ordering unless a precise proof establishes another mechanism. Define behavior independently for cacheable, plain NC, and IO/device classes; do not use NC as a synonym for fault or no-op.

### F04 — SEGMENT participation drops field accesses

**Severity: Critical — segment loads/stores can silently lose elements.**

LoadUnit:127, StoreUnit:133, and MB:24, 88 compute participation using disjoint ranges:

`[uop_idx·(VLEN/SEW), (uop_idx+1)·(VLEN/SEW))`.

VectorLSQ:138 defines a SEGMENT uop’s local element `e` as belonging to `field_idx`, with address `base + (e·(nf+1) + field_idx)·(EEW/8)`. Sibling field uops reuse the same element indices for different fields. The participation formula ignores `field_idx` and `chunk_idx`.

For a two-field segment, field 0 and field 1 both access element 0. If field 1 is uop 1, the formula assigns it a later element range and can exclude all of its local flows. This error affects generation, completion bitmaps, zero-participation detection, first-fault handling, and vacuous retirement.

**Required fix:** derive the participation range from the decomposition mode. For field-decomposed segments, use the field-independent element range and include `field_idx` in the memory/register mapping, not as an element-range shift. Add multi-field, multi-uop tests that check every field of every element, not just addresses and flow counts.

### F05 — VLQ cancel holes cannot advance after the echo hold clears

**Severity: Critical — redirect recovery can permanently wedge the load queue.**

VLQ’s dequeue scan advances only over `allocated ∧ committed` entries (VLQ:103). `cancel_after` and `replay_kill` clear `allocated` (VLQ:41, 45, 117), and killed entries do not later receive a completion mark. Once their D-cache echoes land, the scan still has no predicate that lets the canceled hole advance.

The text says a marked hole passes when its §20 G-48 hold clears (VLQ:105, 153), but no such transition exists in the state definition. Younger committed entries remain blocked, allocation eventually fills, and `ld_wb_ptr` stops permanently. VSQ’s explicit `marked` bit (VSQ:88) illustrates the missing state distinction: VSQ retains `allocated` until physical free, whereas VLQ clears it at the mark.

**Required fix:** retain an allocated/dead state or add a separate killed marker, and advance the physical dequeue over `committed ∨ killed` once the echo hold clears. Add a test that cancels an uncommitted load with an outstanding response, drops the response, and verifies both the hole and younger entries dequeue.

### F06 — `data_ready` has the wrong pre-STA polarity

**Severity: High — the frontier can skip unresolved stores and wake `C_FF` early.**

PSQ:294 and Block:468 define the oldest entry **whose `sta_done` holds** and which is not fully `dataValid`. A pre-STA entry has `sta_done = 0`, so it is excluded, although PSQ:281 and the M1 invariant require pre-STA entries to hold all cflow-universe frontiers.

The intended candidate is an entry with store bytes that is not (`sta_done` and fully data-valid), with the settled-empty and settled-drained exceptions. The current formula can advance past a pre-STA store, contrary to the stated ordering rule.

**Required fix:** rewrite the fold explicitly as `with_store_bytes ∧ ¬(sta_done ∧ all_data_valid)`, then prove pre-STA, partial-STA, zero-participation, exception, and drained cases.

### F07 — IO/device interrupt completion rules contradict each other

**Severity: High — one version can skip the load’s architectural result.**

Block:97 says an interrupt during a one-shot head IO/device load redirects immediately, the load **is not retired**, and the resume address is after the load. LoadUnit:185 and Block:688(c) say the load is outside the marked range and **commits**. These cannot both be true.

The first version risks losing the destination update while resuming after the load. The second can be made coherent only if Commit lets the older load finish before taking the interrupt. Trap state is also described as being applied speculatively at redirect, which needs reconciliation with commit-owned architectural state.

**Required fix:** choose one interrupt sequence and specify it cycle by cycle: response acceptance, load writeback, ROB retirement, redirect range, trap-state update, and resume PC. Remove the alternate text.

## 4. Other high-severity findings

### F08 — TLBI stale detection uses a VA-valid test that is true before translation

LRQ:49 and 187 mark entries stale when `resolved_addr` VA is valid, but birth always writes VA + bank_map before translation (LRQ:99, 120). Thus un-translated entries are marked contrary to the stated rule. After an initial TLB miss clears `scheduled`, stale selection can issue another translate under the same `lrq_idx` while the original is outstanding; the DTLB’s identity is `(is_sq, tlb_hint)`, so request state can be overwritten or aliased.

**Fix:** add an explicit translation-valid state and prevent duplicate in-flight identities.

### F09 — Replay/search liveness is explicitly unproven

PSQ:27, 189, 243, and 270 state that the ORB-replacement liveness proof is undischarged. PSQ:179 also leaves the `eorn` “outstanding reservations” definition and proofs owed. The commit gate and replay mechanism rely on this progress argument.

**Fix:** provide a constructive progress proof with a monotone measure covering victim selection, self-replay, pointer floor, data-only entries, global credit contention, and both threads. A collection of waiting rules is not a proof.

### F10 — Deferred RAW fire payload is unformable

RAW:48 and Parent W4/W4b require `(tid, rob_idx, vsq_id, paddr, bitmap, whole_line)` per store slot. PSQ:319 says the deferred producer has no `rob_idx` and no consumer may read one. RAW:142 nevertheless retains the field in the tuple.

**Fix:** remove or make optional the store-side `rob_idx`, or supply it from VSQ. Keep the already-selected `vsq_id` as the sole age key.

### F11 — `reserve_credits` transport cannot cover legal call patterns

PSQ:47 allows one vector call per cycle with at most two reservation pairs. Dispatch and NSQ promotion can both need the interface in the same cycle (PSQ:171; Parent:147), violating the one-call rule unless they are merged. `StoreInsertPorts = 4` also exceeds the two-pair payload, and the number of independent interfaces is not specified.

**Fix:** define a merged reservation interface and its cycle-wide payload bound, or separate producer-dedicated ports as used for `write_addr`.

### F12 — The set is not self-contained

Block:352 leaves `fu_real_complete` width TBD. Parent:112 and 367 leave W33’s IQ replay notification without a callee mirror, and the Commit gate is parked. Block:296 leaves the ROB-size share unstated. Block:907–908 lists unvalued L1/L2 latencies, assumed cflow return/fault bounds, and an assumed LRQ reissue rate. These contradict Block:13’s self-containment claim.

**Fix:** close every external port and parameter required for implementation, especially IQ replay, Commit gating, DTLB/MMU response behavior, completion widths, and timing bounds.

### F13 — “Never wrapping” counters are not finite-hardware specifications

Block:165 requires a finite `EpochW` but says the epoch never wraps and gives no value or safe reuse rule. LQSupport:44, 88, 136 and VLQ:31–32 use monotone extended counters with the same assumption. A finite register necessarily wraps.

**Fix:** define finite-width wrap behavior and prove alias safety over maximum live lifetimes, or add generation/epoch recycling with explicit quarantine. Unbounded CL integers are not an RTL contract.

### F14 — Early-STD buffer reuse lacks a required write-order proof

PSQ:136 and 185 require `write_addr` to place the element set in the same data buffer that PSQ:197 and StoreUnit:197 say must retain early STD bytes for routing. The text requires both early data and map contents to survive, but does not define a layout or read-before-overwrite ordering.

**Fix:** specify the exact sequence and prove it for reused parks and partial chains, or separate map storage from data storage. This is an ambiguity requiring correction, not a proven implementation bug.

### F15 — Translation response routing rules conflict

Parent:43 retains tag+epoch response attribution, while Parent:48, 98, 120, and 219 require `tlb_hint` and say never tag. Same-uop cflows make the tag ambiguous.

**Fix:** delete the tag+epoch routing text and make `tlb_hint` the only response identity. The outstanding-transaction hold is still needed for epoch checking.

### F16 — Capacity derivation repeats a known category error

Block:190–191 and 215–217 derive `VStdEntries` and the MergeBuffer floor from `uopNum_max`, a per-instruction count, although the structures hold in-flight uops across instructions. Block:871 explicitly rejects that same reasoning for the deleted `VecUopEntries`. Backpressure prevents simple overwrite, but the claimed exact bound and liveness rationale are invalid.

**Fix:** size from actual independent in-flight bounds and prove admission/backpressure behavior. Do not call a per-instruction maximum an aggregate capacity proof.

### F17 — Hardware timing and area are not addressed adequately

PSQ:189 performs a single-cycle replay search with serialized multi-lane follow-on frees. PSQ:287 adds seven prefix reductions over VSQ-sized masks. RAW:88 and 119 evaluate all contributors in parallel over the RAW table. Parent:184 clears the full pending table in one pass. These grow to hundreds of entries at scaled tiers and form long combinational paths.

**Fix:** provide a pipelined implementation, port map, and cycle budget. CL “single pass” is not evidence of hardware feasibility.

### F18 — `C_SMF` wake rules disagree

PSQ:213 says incomplete forwarding wakes on drain. Block:103 and Parent:211 require `drain ∨ visibility`. The latter is needed for replay re-STA visibility.

**Fix:** use the shared two-frontier rule everywhere and test both wake causes.

### F19 — Backward-bus publication contract is inconsistent

Parent:129 and 197 correctly call `min(VSQ_free, free_credits)` a loose upper bound, but Parent:322 and 341 also assert `publish == 0` exactly when one more scalar store is refused. NSQ-full and head-priority can refuse with a nonzero publication, and each scalar store costs two credits.

**Fix:** either publish the tight scalar count `min(VSQ_free, floor(credits/2))` with other admission terms, or define it as an early indication only and remove the equivalence assertion.

### F20 — Several interface and ownership texts are stale

Parent W19b:96 says `set_store_delivery_done` targets the deleted VectorLSQ record as its sole consumer. VectorLSQ later defines the consumer as IQ-entry lifetime resolution, so a consumer exists, but the parent wording is wrong. Parent:337 also calls ADR 0044 proposed and other files pending after those files landed changes.

**Fix:** update ownership and status text instead of leaving implementers to infer which amendment wins.

### F21 — RAW completion timing is duplicated rather than interfaced

PSQ:159, 226, and 339 duplicate RAW’s P0–P3 delay in `raw_check_settled` with no RAW completion export. RAW:136 currently confirms N+3, so the value matches today, but the coupling is brittle and explicitly marked for overrule.

**Fix:** export the actual check-settle event from RAW or make the countdown a single shared timing contract with a checked assertion.

### F22 — Physical-slot and credit invariants are not uniform

PSQ:179 acknowledges that `free_credits` does not conserve against data-only occupancy, while other text says a credit exists iff a slot is free. Data-only entries consume a physical slot without a matching credit decrement.

**Fix:** state separate invariants for physical slots, reservation credits, and outstanding reservations, then prove them for every allocation/free/replay path.

### F23 — Documentation and test obligations contradict live mechanisms

Examples include Parent:324 saying NSQ-full with sufficient credits admits while the normative rule stalls; PSQ:365 asserting a younger load cannot complete on stale memory although the architecture intentionally completes then nukes; repeated NC no-op assertions; RAR’s low-line-only test; and live ORB obligations after ORB deletion. These are not just editorial issues because they direct implementation and validation.

**Fix:** remove superseded obligations and make the tests executable proofs of the chosen behavior, not historical amendments.

### F24 — Authority and amendment history obscure the live design

The documents contain dense strike-through text, proposed-versus-landed status conflicts, references to deleted sections, and multiple versions of the same rule. The Block claims a single authority order, but contradictions such as NC handling, interrupt retirement, response routing, and `data_ready` show that it does not reliably determine implementation behavior.

**Fix:** produce a clean normative specification with only current rules. Move amendment history to ADRs/session logs and delete live references to deleted machinery.

## 5. Positive mechanisms worth retaining

- The RAW same-pass bypass (RAW:117, 126, 153) closes the CAM write-latency race directly and is a sound hardware pattern.
- `tlb_hint` transaction attribution, combined with holding slots until late responses are matched and dropped, addresses response aliasing across cflows.
- PSQ’s outstanding-beat table separates slot recycling at D-cache accept from response attribution (PSQ:123, 258, 262). VSQ sets `resp_pending` at accept and clears it at the last response (VSQ:100), which is the right lifetime split for response-based fences.
- Zero-participation load/store completion is explicitly handled instead of waiting for an impossible arrival (MB:106; StoreUnit:137).
- First-fault min-element selection, late-fault restoration, and truncating-uop-only `vl_new` are coherent within MergeBuffer (MB:132–138, 169), subject to fixing the participation range.
- The VSQ’s explicit `marked` state and clear-at-admission discipline provide a better recovery pattern than VLQ’s current state machine.

## 6. Required remediation order

1. **Stop correctness escapes:** F01, F02, F03, F04, F05, F06, and the interrupt contradiction F07. Add directed reproducers for each before making any performance claims.
2. **Make resource and lifetime rules closed:** repair stale translation filtering, response payload shapes, reserve-call transport, and all slot/credit invariants.
3. **Close the architecture:** define the IQ replay and Commit interfaces, completion widths, timing parameters, finite-counter wrap rules, and capacity bounds.
4. **Prove progress:** supply replay/search liveness, frontier monotonicity, and cancel/recovery proofs with executable tests.
5. **Clean the specification:** remove contradictory historical text and test obligations, then run the spec’s own Gate 2 and applied-form checks to green.
6. **Demonstrate hardware feasibility:** pipeline CAM/prefix/replay searches, specify VRF write-port behavior, and document area/timing tradeoffs at maximum VLEN and queue sizes.

## 7. Validation status

No dynamic validation was performed for this review. The Block’s own census says only **1 of 251** named tests exists (Block:649), I8 is pending, the six-frontier monotonicity proof is unmet (Block:706), and Gate 2 is not green (Block:692). Therefore the architecture also lacks the validation evidence its own cutover criteria require.

## 8. Bottom line

The design contains useful queue and transaction-lifetime machinery, but the reviewed specification is **not consistent, clear, self-contained, or logically coherent enough to implement safely**. The initial IO/device access, cross-line load coverage, NC handling, segment participation, VLQ cancellation, and `data_ready` defects are functional correctness blockers. Hardware implementation should not begin until those are fixed and the external interfaces, liveness proofs, and finite-state rules are closed.

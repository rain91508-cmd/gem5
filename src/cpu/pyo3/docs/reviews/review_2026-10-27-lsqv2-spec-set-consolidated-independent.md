# LSQv2 Spec Set — Consolidated Independent Review (2026-10-27)

**Scope:** the 15 LSQv2 specification documents in `src/cpu/pyo3/docs/block_spec_cl/`:

`LSQv2_Block_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`,
`LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`,
`LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`,
`LSQv2_LoadQueueReplay_SubBlock_Spec.md`, `LSQv2_LoadUnit_SubBlock_Spec.md`,
`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`,
`LSQv2_StoreUnit_SubBlock_Spec.md`, `LSQv2_MergeBuffer_SubBlock_Spec.md`,
`LSQv2_StoreSetCL_SubBlock_Spec.md`, `LSQv2_VectorLSQ_SubBlock_Spec.md`,
`LSQv2_TestbenchInjection_Spec.md`.

**Dimensions:** internal consistency (within and across documents); clarity;
self-containedness; logical coherence; duplicated or redundant specification /
functionality.

**Independence:** no file under `docs/reviews/` was read. The only external inputs
were `docs/superpowers/o3_execute/CONTEXT.md` (glossary) and ADR 0043's outline and
Status line. Every finding below is grounded in the 15 spec files themselves.

**Method:** all 15 documents were read end-to-end (not sampled). Findings are
graded **H** (blocks or endangers implementability/correctness of the *specified*
behavior), **M** (material ambiguity, stale copy, or maintenance hazard), **L**
(editorial/clarity). Line numbers are omitted deliberately (the documents are
edited frequently); section references are exact.

---

## 1. Executive summary

The LSQv2 set describes a coherent and unusually detailed architecture. The cflow
model, the VSQ-id age space and five ordering frontiers, the PSQ free list + ORB +
NSQ, the load-side LRQ, RAW/RAR registration, and the vector merge buffer form a
consistent mechanism set. The core end-to-end flows (scalar load, scalar store,
vector load uop, vector store uop, LRQ replay, TLBI, squash) trace cleanly through
the documents, and the liveness arguments (generation-side LRQ stall, ORB
promote-oldest/evict-youngest, zero-participation vacuous completion) are explicit
and, as far as this review can check, sound.

The dominant problem is **specification-process debt, not design error**. The set is
written as an amendment log: normative text is interleaved with strikethroughs,
superseding notes, review identifiers (C-E07, F1-A, PT-H20, PAR-23, SQ-Q31, MC-13,
LOD-2, …), and "single home" claims that are then restated in four or five places.
That practice has produced a measurable number of **stale copies** — a rule updated
in one file and left in its old form in another. Six of them are correctness- or
implementability-grade (H1–H6 below). The most consequential concern the
record/`ls_insts`/IQ-entry story, StoreSet's partitioning, the vector-VRF writer,
the `st_addr_ready` consumer split, and the not-yet-authored DTLBProbeCL addendum
on which the whole load-side translate path depends.

A second structural problem is **self-containedness**. The Block spec claims every
rule is stated in the 15 files, but normative content is routinely delegated to
ADR 0043 (a 302 KB ruling log) and to the DTLBProbeCL E2 addendum, which
TestbenchInjection §8 itself calls "not-yet-authored". An implementer holding only
the 15 files cannot implement the load-side miss/epoch/hint path to contract.

A third problem is **overlap without a single owner**. Four carriers hold
overlapping per-uop dispatch→issue state (IQ entry, parent Q-5′ pending table,
LoadUnit `state_coalesce`, MergeBuffer slot), and the set spends pages explaining
which field is born where; the SQ-Q19 elimination removed one record but left the
others and the stale references. Near-duplicate rule families (the five frontiers,
the three record lifetimes, the four credit mutators, the CBO/barrier/placeholder
special cases) are repeated rather than factored.

**Verdict:** the architecture is review-ready; the *documents* are not. The
recommended next step is a clean normative edition (Section 6) preceded by
resolution of H1–H6.

---

## 2. High-severity findings (H)

### H1. The instruction-record story has four incompatible forms; the surviving per-uop latch is unbounded and has no home

The set simultaneously states four different things about the record introduced and
then "eliminated" by SQ-Q19:

1. **No LSQ record at all — the IQ entry is the record.** Block §2.2 ("SQ shared-queue
   restatement": `ls_insts` is ELIMINATED; `uopNum` lives on the IQ side) and Parent
   §3.1 #2 ("no `ls_insts` term exists").
2. **A live VectorLSQ per-uop "iq-idx latch".** VectorLSQ §2 defines an FF entry per
   accepted uop `{cluster_id, iq_local_id, rob_idx, tid}` — "the only per-uop state
   this block holds after SQ-Q19" — and §3.1 #3/§3.5 #1 rely on it. This table has
   **no capacity parameter and no Block §2 row**; `VecUopEntries` was deleted, and
   the text says its bound is "the IQ's own depth by construction", but the latch is
   keyed per accepted uop and is not the IQ entry.
3. **A live `ls_insts[]` record.** LoadUnit §1.1/§1.2/§2/§3.1a #4/§3.7/§6,
   StoreUnit §0/§1.1/§1.2/§3.5 #3/§6, and TestbenchInjection §0/§3/§6 still describe
   the `ls_insts[]` record as a live object with a "last sibling's accept" free edge
   and assert its release. VectorLSQ §2 says that record is eliminated.
4. **An admission term for it.** VLQ §3.1 #1 explicitly adds `ls_insts_free` to the
   load admission conjunction "Block §0 I1/§2.2"; Parent §3.1 #2 says the term does
   not exist.

Additionally, Block §8's §16/§17 sizing row still describes an `LsInstEntries =
ceil((VectorLsIqSize + NSQSize)/2)` depth that §2.2 no longer contains; Block §4
row 13 keeps VectorLSQ as a block while its record is "eliminated"; and Parent §3.2
order 7's bullet describes "one record for the whole instruction, so a range match
frees exactly one record (VectorLSQ §1.1/§3.5 #1)" while the same section's table
row 7 says the record is eliminated and the range match is vacuous.

**Impact:** dispatch capacity accounting, the squash path (Parent §3.2 order 7), the
load/vector free edges, and the VectorLSQ contents are all ambiguous. An implementer
cannot tell whether a record exists, who sizes it, who frees it, or whether dispatch
must gate on it. H.

**Recommendation:** choose one model and propagate it to all 15 files. If the
VectorLSQ latch is intended (it is the only text that explains how the last-sibling
free edge resolves), give it a Block §2 capacity row, an admission rule, and a
conflict-free definition of "the uop's own id"; otherwise delete it and move the
free-edge resolution wholly to the IQ entry. In either case delete the `ls_insts`
references in LoadUnit/StoreUnit/TestbenchInjection/VLQ, and remove the Block §8
depth row.

### H2. The last-sibling test reads `uopNum` through the IQ with no specified interface, and races the IQ entry's own lifetime

VectorLSQ §2, §3.2 #4, §3.3 #3 and §4 all state that the last-uop test is
`uop_idx == uopNum − 1`, with `uopNum` "read through the iq idx (`cluster_id`,
`iq_local_id`)". No interface exists for that read:

- Block §3.1's `iq_dispatch_echo` is a **write** of `{entry_id, mb_index,
  dest_vec_reg}` from the LSQ to the IQ.
- Parent §1.2a/§1.2b has no row for an LSQ→IQ read of `uopNum` (or any IQ-entry
  field), and §1.2a's mesh is declared the only cross-child read surface.
- The IQ's lifetime is "dispatch → last uop issued/accepted" (VectorLSQ §2), i.e.
  exactly when the last-sibling test needs to read `uopNum`; the ordering of "read
  `uopNum`, then end residence" versus the IQ's own deallocation at last issue is
  not specified.

**Impact:** the free edge that ends the instruction's IQ residence and drops the
VectorLSQ latch has an unproduced operand and an unspecified read/free race. H
(self-containedness + logical coherence).

**Recommendation:** either (a) add the read as a declared interface (parent mesh
row + IQ callee, with a lifetime rule that the IQ entry is held until the LSQ's
last-sibling test), or (b) carry `uopNum` (or a precomputed `is_last_uop` bit) on
the execute/accept payloads so no read is needed. Option (b) also removes the
latch's dependency on IQ-side state.

### H3. StoreSet's `storeList` is specified as per-thread, addressed by a tid-less call, under a shared StoreUnit

- StoreSetCL §2's `state_storeList` row says the array is per-thread and quotes
  Parent §5: "Per-thread partitioning of all structures follows the v1 model".
  Parent §5 now says the opposite: PSQ/ORB/LRQ/RAR/RAW/NSQ/MergeBuffer and the unit
  pipelines are **shared single instances**; "This replaces the former v1-model
  sentence".
- StoreSetCL §1.1/§3.3 says `mark_store_addr_ready(vsq_id)` carries **no tid** and
  "its CAM lookup is within the caller's per-thread `storeList` instance". The caller
  is the **shared StoreUnit** (Parent §5), and `vsq_id` is a per-thread value. A
  shared callee cannot select "the caller's instance" without a tid, and two threads
  can present the same `vsq_id`.
- Within the same block, `state_ssit` is "ONE shared table" (tid folded into the
  hash), `state_lfst` carries an owner-tid field, and `state_storeList` claims to be
  per-thread — three partitioning models in one block.

**Impact:** `mark_store_addr_ready` can address the wrong entry; the uniqueness
invariant and the `free_store` removal edge are keyed on an ambiguous pair;
`violation(store_vsq_id, load_pc)`'s resolver has the same ambiguity. H.

**Recommendation:** pick one model and make the key explicit everywhere. If the
block is shared (consistent with the SQ ruling), add tid to `mark_store_addr_ready`
and to the storeList key; if it is per-thread, carry tid on every caller. Update the
Parent §5 citation.

### H4. The vector destination writer is assigned to two different blocks

- LoadUnit §3.1a #4 (post-C-F03) says: the beat is "routed to the MergeBuffer, which
  applies it as the partial write … **This block performs no VRF write itself** — the
  architect's C-F03 option-(a) ruling names the MergeBuffer the single writer".
- MergeBuffer §3.1 #2 confirms: "SOLE WRITER (C-F03): this block is the SOLE writer
  of the VRF partial beats … the LoadUnit routes the beat to the MergeBuffer — it
  performs no VRF write itself."
- But LoadUnit §3.4 row 6, §3.7 and §1.2's vector return-beat row say the opposite
  actor: "vector → **the direct partial write into the renamed destination** … this
  block contributes only the partial write for a vector cflow". VectorLSQ §3.2 #2
  repeats "the return beat scatters into the MergeBuffer slot", which is the
  pre-G-35 gather form.

**Impact:** whether LoadUnit or MergeBuffer holds the VRF write port, the partial-
write state, and the first-arrival initialisation is load-bearing (write-port count,
initialisation vs merge ordering, `old_vd` path). The set says both. H.

**Recommendation:** name MergeBuffer as the sole writer (per C-F03) and rewrite
LoadUnit §3.4 row 6/§3.7/§1.2 and VectorLSQ §3.2 #2 to "routes the beat; the
MergeBuffer applies the partial write". Remove "direct partial write" from
LoadUnit-owned sentences or make it explicitly "the beat *is* the partial write the
MB applies".

### H5. `st_addr_ready`'s consumer set is contradicted between Block and Parent

- Block §3.6's per-frontier consumer list says `st_addr_ready` → `C_MA`
  "**and `C_ST`'s residual address-visible half**".
- Parent §3.4's `st_addr_ready` row explicitly strikes that: "those gates do NOT
  wait on this frontier — `C_ST` and the AMO-DRAIN gate wait on `drain`, and
  `C_SMF` waits on `drain ∨ visibility`; this frontier's gate consumer is `C_MA`
  alone". Block §0 I17 (BLK-01) agrees with Parent.

**Impact:** wiring `C_ST` off `st_addr_ready` clears the wait up to 3 cycles early —
the exact BLK-01 defect the split was created to remove. H.

**Recommendation:** delete "and `C_ST`'s residual address-visible half" from Block
§3.6.

### H6. The set's self-containedness claim is false for the load-side translation path (not-yet-authored DTLBProbeCL addendum)

Block §1 says "every rule needed to implement this block is stated here or in one of
the 14 sub-block / injection specs". In fact:

- LoadUnit §1.0/§3.2/§3.3 and LRQ §3.2 depend on DTLBProbeCL's **miss arm**
  (`miss(tlb_hint_id)`), the VA probe mechanics, and the `tlb_hint`/epoch echo
  rules.
- TestbenchInjection §8 `[g-P4]` states the DTLBProbeCL E2 addendum is "a
  separately-flagged, **not-yet-authored** artifact".
- Block §5.3 delegates the classifier's DTLB-side mechanics and the `atom_w`
  command-class slice to that same addendum.

**Impact:** an implementer of the 15-file set cannot implement s0/s1/miss handling
to contract; the miss arm's encoding, the probe response shape, and the exact echo
sites are outside the set and not authored. H (self-containedness).

**Recommendation:** author the addendum, or absorb its normative content into Block
§3/§5 and the LoadUnit/StoreUnit specs; if it stays external, narrow Block §1's
claim and list the external contract explicitly.

---

## 3. Medium-severity findings (M)

### M1. The "single home" doctrine is contradicted by pervasive restatement, and the copies have drifted

The following rule families are fully restated (not cited) in four to eight places,
and at least two copies have already drifted:

- `sta_done`: Block §0 row, I4, I17, I18, §2.6, §3.6 (three bullets), §6.2 step 4,
  §6.4a step 5, Parent §3.4, PSQ §1.2/§2/§3.4/§3.8.
- `data_ready`: Block §0, Block §3.6 (full row), Parent §3.4 (full row), LRQ §1.2,
  TestbenchInjection §4; the definition is repeated rather than cited from PSQ §3.8.
- The record story: H1. The C20 credit-conservation strike: LQSupport §1.1a, §6,
  §7, §8 (four full copies despite each saying "single home: §1.1a").
- The ORBSize reconciliation: Block §2.2 (two rows), §2.2 tier note, §2.4, §2.6
  (two bullets), §8 (two rows) — six copies. One of those copies (Block §8's
  §16/§17 sizing row) still cites a deleted `LsInstEntries` depth (H1).
- `reserve_credits` keying: Block §0, §2.6, Parent W1f, VSQ §1.1/§2, PSQ §1.1/§2/§3.0,
  TestbenchInjection §4 — and PSQ §3.0's copy still says the payload bound is
  `≤ StoreInsertPorts` while PSQ §1.1 and Parent W1f say `≤ 2` (see M2).

**Impact:** every future edit must find all copies; the set's own history shows this
fails. M.

**Recommendation:** one normative home per rule plus citations; see Section 6.

### M2. Quantitative / interface drift found in otherwise consistent rules

- **`reserve_credits` bound:** PSQ §3.0 says `(tid, [(vsq_id, nsLsElem)] ≤
  StoreInsertPorts)`; PSQ §1.1, Parent W1f and VSQ §1.1 say `≤ 2` (ADR §20 G-55).
  The stale `StoreInsertPorts` copy is a direct interface inconsistency.
- **Retire-walk age key:** VSQ §1.1 (`retire_walk`) says "the authoritative key is
  `youngest_seqnum` (semantically youngest `rob_idx`)"; §3.2 #1b says "rob-keyed,
  per `youngest_seqnum`". Block §3.1 and Parent §3.3 explicitly ban seqnum as a
  functional key and define `youngest_seqnum` as a frozen pass-through echo. The
  VSQ copies are stale and, read literally, violate the ban.
- **`vstart` formula:** VSQ §3.2 #3 and §8 were corrected by C-D08 to
  `uop_idx·(VLEN/SEW) + elem`, but VSQ §6's `test_r2_r3.py` row still specifies
  `uop_idx·(VLEN/EEW) + elem` (the pre-correction form).
- **`{1,2,4,8}` clamp:** VSQ §3.2 #1b's per-cycle bound cites "Block §2.1's
  `{1,2,4,8}` clamp"; Block §2.1 withdrew the clamp language (BLK-11: reject at
  decode, not clamp). The citation is stale.
- **`st_addr_ready`/`C_ST`:** H5.

**Impact:** each is a small but concrete contradiction on an interface or key; M.

### M3. `entry_id` is overloaded across at least four key spaces and is never defined set-wide

- `uop_id := (entry_id, uop_idx)` (Block §0), where `entry_id` is "the uop's own
  queue entry id" — store side `vsq_id`, load side `lq_idx`.
- MergeBuffer beats carry `entry_id` = the VLQ `lq_idx`.
- `write_data` carries `(tid, entry_id, byte_lanes, data)` with no stated namespace;
  PSQ entry ids are `ps_idx`/`orb_idx`, VSQ ids are `vsq_id`, and Block explicitly
  says no functional path may read `sq_phys_idx` as a PSQ slot.
- The Q-5′ pending table's `mb_index`, VectorLSQ's latch key, and the MB slot's
  `entry_id` are sometimes the same value (`lq_idx`) and sometimes not.

**Impact:** interface mismatch risk at every cross-block payload; an implementer
must infer the namespace from context. M.

**Recommendation:** a set-wide glossary entry per key, and rename the payload field
where ambiguity is structural (e.g. `write_data(tid, ps_entry_id, …)`).

### M4. The vector-destination initialisation has three overlapping descriptions and two owners of `dst_initialised`

- MergeBuffer §3.1 #2 says it performs the first-arrival initialisation and is the
  sole VRF partial-write writer; LoadUnit §3.4 row 6/§3.7 say the LoadUnit performs
  the partial write (H4).
- `dst_initialised` is owned/consumed by the MergeBuffer (C-F06), while the VLQ also
  stores and clears/sets its own copy, and TestbenchInjection asserts it. The VLQ
  copy is explicitly "record-only, no functional reader".
- `old_vd` resume semantics (G-49) are restated in Block §0/§3.5(b), LoadUnit §3.1a
  #1/#4, MergeBuffer §3.2/§3.4/§3.5, VLQ §2/§3.2, TestbenchInjection §3.

**Impact:** ambiguous ownership of the initialisation edge and the flag; M.

### M5. MergeBuffer's `create_vec_load` data semantics are self-contradictory

- Block §3.5(b) and MergeBuffer §1.2/§3.2's 2026-10-26 "signal-only" note say
  `data` is don't-care and WriteBack performs no vector `rf_write` from this call.
- MergeBuffer §3.2 #3's **C-F04 paragraph** still says "`create_vec_load.data` is
  the MergeBuffer → WriteBack handoff of the assembled destination value … WriteBack
  commits it as `rf_write_data[VecReg][p]` at N+1", and the note immediately below
  it says that paragraph is qualified/retired.

**Impact:** the WriteBack vector write path (outside this set, but a frozen
interface) is described in two incompatible ways in one document. M; the stale
C-F04 paragraph should be struck or rewritten to the signal-only form.

### M6. The zero-cflow placeholder's treatment is stated as "vacuously true" and as "excluded", across the producer/consumer boundary

- Block §0's `canWB` row says "for SC/fence placeholders 'executed' =
  `barrier_processed`, and both added conjuncts are vacuous".
- Block §3.6 / Parent §3.4 / PSQ §3.8 say a zero-cflow placeholder is **excluded
  from the `retire_ready` candidate set** (BLK-1) and must not be granted
  `sta_done`; VSQ §3.2 #1b says "conjuncts 2 and 3 are **vacuously true** for it".
- The pointer semantics differ: "the conjuncts are true, so the pointer covers it"
  versus "it is not a candidate, so the pointer passes it". Both can produce the
  intended retire behavior (the walk's `executed = barrier_processed` gates it), but
  the *fold* is specified two ways.

**Impact:** a literal implementation of "vacuous true" could let an unprocessed
placeholder pass `visibility`/`retire_ready` if the barrier clause is missed; the
producer/consumer contract is ambiguous. M.

**Recommendation:** state one rule — "a zero-cflow entry is excluded from the
candidate set; the pointer passes it by exclusion" — at PSQ §3.8 and cite it
everywhere; strike the "vacuously true" phrasing in Block §0 and VSQ §3.2 #1b.

### M7. Two payload bounds in MergeBuffer are explicitly "assumed — architect to confirm"

MergeBuffer §1.1's `cflow_return_beat` and `cflow_return_fault` rows state
`≤ LoadPorts` vector cflows and annotate it "(assumed — no in-set derivation located
for this bound; architect to confirm/derive)". The file's §8 otherwise presents the
set as closed.

**Impact:** an open assumption on the vector return path's per-cycle rate; M
(self-containedness/validation).

### M8. Test obligations duplicate each other and are not centralized

- `test_visibility_gate.py` appears in LoadUnit §6 and LRQ §6 with overlapping
  content; `test_early_fired_write_edges.py` in LRQ §6 and LoadUnit §6;
  `test_redirect_key.py` (Block §7), `test_redirect_and_squash.py` (RAR/RAW),
  `test_squash.py` (LRQ, VectorLSQ) and `test_squash_fanout.py` (Parent) all assert
  the same §20 G-38/G-42 boundary properties.
- `test_nuke_payload_and_mdp.py`, `test_violation_training.py`,
  `test_violation_arbitration.py` overlap on StoreSet training.
- `test_retire_ready_sampler.py` (TB), `test_frontiers.py` (PSQ), and
  `test_status_aggregation.py` (Parent) overlap on frontier publication.

**Impact:** duplicated maintenance and drift risk. M.

### M9. Block §3.5's subsection order is (a), (d), (b), (c)

A reader following the lettering reaches the dispatch echo before the `vldout` and
VStd channels; the "E4" grouping is not navigable as a contract. M (clarity, but a
large amount of normative text is affected).

### M10. The authority chain makes the spec set subordinate to a plan-set and a 302 KB ADR that are not part of the reviewed corpus

Block §3 and §3.7: "plan-set R9 > spec-set S3 > this block spec > sub-block specs;
ADR 0043 … wins over any lower text it conflicts with." The specs repeatedly defer
mechanism authority to ADR 0043. An implementer holding the 15 files is therefore
not holding the full normative surface; conflicts are resolved by a document
outside the set. M (self-containedness).

### M11. Two new holding structures have no capacity parameter and one claims an unestablished bound

- MergeBuffer §2's `state_completion_q` (SQ-Q24, 2026-10-22) is a pending-completion
  queue introduced after the slot-release change. Its row says: "Depth: no new
  parameter value is stated — the queue is bounded by the number of
  released-but-unfired completions, which is bounded by the in-flight vector load
  uops." That bound is not sound as written: a clean completion **releases its slot
  before its record fires**, so a reallocated slot can complete again while earlier
  records still wait; with `VLoadPorts = 1` and up to `MergeBufferSize` completions
  per cycle, the queue can grow without a stated bound. No Block §2 parameter sizes
  it and no admission/backpressure rule drains it beyond the fire port.
- VectorLSQ §2's per-uop iq-idx latch (the SQ-Q19 survivor) is likewise an FF table
  with no Block §2 capacity row; its text relies on "the IQ's own depth by
  construction", but no admission term or explicit `VectorLsIqSize` bound is tied to
  the latch (H1/H2).

**Impact:** two structures whose occupancy is part of correctness/liveness are
unsized, contradicting Block §2's "single source of every constant" rule and the
files' own "no open item" claims. M.

### M12. MergeBuffer's close-out says "no open item remains" while its own interface bounds are explicitly assumed

MergeBuffer §8's preamble says "No `[g-*]` flag remains open in this file, and no
open item remains either", yet §1.1's `cflow_return_beat` and `cflow_return_fault`
rows state `≤ LoadPorts` "(assumed — no in-set derivation located for this bound;
architect to confirm/derive)". The assumption is an open item in substance even if
it is not flagged as `[g-*]`.

**Impact:** a reader cannot tell whether the vector return path is closed; M.

### M13. MergeBuffer §8 item 10 contains its own supersession inside a tombstone

Item 10's "RULED (ADR §20)" text ends with "the slot IS the holding state; no
pending-fire queue is introduced", followed immediately by "**Superseded for clean
completions by SQ-Q24 (2026-10-22): the loser's carrier is now the
pending-completion queue record**". A normative ruling and its reversal are in the
same tombstone cell, with the reversal not propagated to the "no open item" summary
and the queue's sizing (M11). This is the same amendment-log pattern as L1 and is a
clarity/maintenance hazard.

---

## 4. Low-severity findings and duplication inventory (L)

### L1. Amendment-log style dominates

Nearly every section carries `~~struck~~`, "SUPERSEDED", "RULED", review IDs, and
"do not re-introduce" notes. Block §0, Parent §1.2b, RAR §0/§3.4, RAW §3.2 #4,
VSQ §1.1/§3.2/§3.3b, PSQ §1.3/§3.7/§3.9, StoreUnit §3.6, MergeBuffer §3.1 #3,
StoreSetCL §2/§7 and TestbenchInjection §0/§4 are the clearest examples. A clean
normative text plus a changelog appendix would remove most of L1–L4.

### L2. Undefined review/process identifiers

`C-E07`, `C-I01`, `F1-A`, `PT-H20`, `PAR-23`, `SQ-Q31`, `MC-13`, `LOD-2`, `F-32`,
`F-46`, `H12`, `F2/F3/F5/F6/F7/F10/F17/F22…F30`, etc. are used as citations but are
not defined in the 15 files. Resolving them requires `docs/reviews/`, which the
specs otherwise treat as non-authoritative.

### L3. Dead or unstated payload fields

- `insert_load`: `alloc_no`, `dispatch_slot`, `is_data_prefetch`, `is_signed`,
  `dest_phys_reg` are present but no consumer/semantics is stated (some are v1-frozen,
  but the v2 contract does not say what they mean now).
- `insert_store`: `alloc_no`, `dispatch_slot`, `dest_phys_reg` likewise.
- `alloc_and_query`: `uop_idx` is carried and stored, but both RAR and RAW say no
  squash test reads it — it is a birth-write pass-through.
- `rar_full`'s consumer list in RAR §1.3 names only status (W17), while Parent §1.2a
  names LoadUnit s2 and the LRQ `C_RAR` wake.
- StoreUnit §3.1 #3's `translate_req` list omits `tid` and `force_virt` (both are in
  §1.2's row), and the text later says the entry's `force_virt` rides the request.

### L4. Naming drift that survived the sweeps

- `sq_snap` vs `vsq_snap` (declared equivalent; both used).
- `st_data_ready_ptr`/`st_data_ready_vec` in strike notes and test text.
- `LQIdxW` (slot) vs `LQIdW` (age key): correct in Block §2 but repeated at high
  density in every load-side spec.
- `uopIdx` vs `uop_idx` vs `uop_id` (Block §0 reconciles; sub-specs still mix).
- `boundary_pos` is two different quantities (Block §3.1's vestigial frozen arg and
  VLQ's live range bound), documented as a collision but still a trap.
- `is_frag1` has four roles in history (load splice, store UQ high side, store line
  index, dead class bit); the live role is load-only. The correct statement is
  repeated in Block §2.1, §3.4, §6.2, §8, StoreUnit §0/§1.2/§3.1/§3.6/§5/§7/§8,
  PSQ §0/§1.3/§3.9/§5/§7/§8, TestbenchInjection §0/§4/§7/§8, RAW/RAR/VSQ/LoadUnit —
  dozens of paragraphs for one dead bit.
- `dataValid` (PSQ field) vs `data_ready` (frontier) — near-miss documented.
- `mark_store_addr_ready` vs `updateLFST` vs `set_can_wb` vs `set_canWB` — renamed
  successfully, but every site carries the strike.
- `accept_vec_uop` vs the parent's `enq_alloc(uop)` — names kept by ruling; the
  rationale is repeated three times.
- `VectorLSQ` vs `vector_lsq` vs "uop record" vs "iq-idx latch" vs "instruction
  record" — the same block's state is named four ways (H1).

### L5. Repeated rationales for the same rejected alternative

- "The generation tag on `sq_snap` was considered and rejected": Block §0 I19, §6.2
  step 6, §8, VSQ §3.3b, LRQ §2/§3.5, StoreSetCL §3.4 #5.
- "The load-side NSQ/ORB was withdrawn": Block §0/I12, Parent §5, LRQ §0/§5,
  TestbenchInjection §0.
- "`uop_drained` is not overloaded": Block §6.2, Parent W20, VSQ §3.2 #1a/§3.6 #4,
  PSQ §3.5, TestbenchInjection §0.
- "The `staNukeQueryReq` broadcast is not modelled": RAW §3.3/§5/§7, StoreUnit §5.

### L6. Redundant/overlapping functionality that is a candidate for merging

These are design-level observations, not defects; each is a candidate for
simplification or for a single comparison section:

1. **`visibility` vs `retire_ready` frontiers** — they share three of four conjuncts
   and are explicitly "not to be deduplicated" (Block §3.6, Parent §3.4). They differ
   only by the drain conjunct/escape and the consumer. A single store-retire
   visibility record with two projections would remove a maintained near-duplicate.
2. **`st_addr_ready` vs `visibility`** — `visibility` is strictly stronger. If
   `C_MA`'s operand were re-based to `visibility` (with an explicit strict-mode
   exception if needed), one frontier could be removed.
3. **Per-uop state carriers** — IQ entry (`entry_id`, `mb_index`, `dest_vec_reg`),
   parent Q-5′ pending table (`sq_snap`, `ss_dep`, `aq_class`, `strictly_ordered`,
   `pc`, `mb_index`, `rob_idx`, `uop_idx`), LoadUnit `state_coalesce` (`uop`, cursor,
   cflow set, `uop_early_fired`), MergeBuffer slot (mask, bitmap, `entry_id`), and
   VectorLSQ's new iq-idx latch. Five carriers hold overlapping per-uop state; the
   set spends pages defining which field is born where. SQ-Q19 moved one record's
   state into the IQ entry but left the others and the stale references (H1/H2).
4. **RAR and RAW registration/release plumbing** — both are "register at s2, revoke
   at s3, squash-mark, FreeList, Nack to LRQ", with nearly identical response-buffer
   and staging structures (`rar_p0` vs RAW's `nuke_pipe.p0`). LQSupport covers the
   CAM/FreeList but not the registration bookkeeping. A shared "registration table"
   would remove a class of drift (and the RAR/RAW test duplication).
5. **Two early-complete records** — scalar `state_early_fired[lrq_idx]` and vector
   `uop_early_fired` are deliberately split; both live in LoadUnit and are cleared by
   the same settlement edges. A single record type with a key selector may be
   simpler; the set's own §2 note says the split is retained for a later refactor.
6. **`drain`/`data_ready`** — related but distinct; not a merge candidate.

### L7. Broken/dangling cross-references and status disclosures

- Block §7's §20 G-47 Gate 2 note says the tool is "not yet green" and `W19b` is
  UNRESOLVED; Block §7's I8 says no test directories exist and the invariant is
  PENDING. These are honest disclosures, but they mean the set's own acceptance
  gates are red.
- Block §2.2's `VectorLsIqSize` row cites IQ §9; Block §3.6 cites `[g-P10]` and the
  Parent repeats the same note; PSQ §3.9's `[g-19-carry]` and §8's `[g-21]` record
  double-booked IDs. These are pointers to external or historical texts.
- StoreUnit §1.2's `set_executed` row says the consumer of `set_store_delivery_done`
  is "VectorLSQ's store-record free condition", while Block §3.6 says the consumer
  is the IQ-entry lifetime and PSQ declares no port. This is H1 in a single row.
- MergeBuffer §1.1's beat/fault bounds are explicitly assumed (M7).

### L8. Tier vocabulary collision: "scaled" means two different things

Block §2.2's table has a "Scaled-down (§2.4)" column = `MinimalLsqV2Config`; Block
§2.6 says "`ORBSize = PSQSize/4` at the parity and scaled tiers" and then says the
minimal config takes the `/2` override. Since the "scaled" column *is* the minimal
config, "parity and scaled" versus "minimal" is contradictory unless one knows which
usage is intended. Pick three names ("parity / minimal / other tiers") and use them
consistently.

### L9. Defensive "delegation notes" replace missing sections

Block §4 and §6 spend a page explaining why there is no Timing section and no
Control FSM section. The content is useful, but the "a reader looking for X will not
find one, and must not infer …" tone is a symptom of the review-driven accretion; a
short "Timing: see Parent §4 and each sub-block §4" would suffice.

### L10. `fu_real_complete`'s one-per-early invariant is stated three ways

Block §3.1, LoadUnit §3.8 and LRQ §3.7/§6 each state the rate/queueing and dedupe.
They agree semantically (LoadUnit-owned kill, one per early, IQ-port-width drain,
remainder queued), but the actor names ("this structure" vs "the LoadUnit") are easy
to misread because the LRQ row still contains the struck LRQ-owned text immediately
above the live text.

---

## 5. Per-document notes

- **LSQv2_Block_Spec.md** — architecturally the strongest document (invariants are
  explicit and testable), but the amendment log makes §0 nearly unreadable. The
  `sta_done`/frontier material is correct and repeated. Normative defects found:
  H1 (record/LsInstEntries residue in §8), H5 (`st_addr_ready`/`C_ST`), M1 (frontier
  restatements), M2 (PSQCredits/tier wording), L8 (tier vocabulary). §3.5's
  lettering order is (a),(d),(b),(c).
- **LSQv2_LSQParentCL_SubBlock_Spec.md** — the W-row mechanism is sound; the
  admission/NSQ rules are coherent. Order 7's VectorLSQ record description
  contradicts the same section's table row (H1/H2). `sq_empty`'s barrier conjunct is
  a good catch and is coherent. The 45-row census and the W-row table agree.
- **LSQv2_LQSupport_SubBlock_Spec.md** — clean parts-library boundary; the C20
  strike is duplicated four times (M1). The capacity bound is correctly stated as a
  bound, not an equality. `free_width` drain semantics are consistent with Block
  §2.6.
- **LSQv2_StoreSetCL_SubBlock_Spec.md** — strong mechanism, but the partitioning
  contradiction (H3) and the per-thread `storeList` claim are H. The
  `[g-store-pc-carrier]` resolver is coherent. The `violation` signature
  ("meaning vs transport") is a model of how to document a re-key.
- **LSQv2_TestbenchInjection_Spec.md** — comprehensive harness, but the
  `(idx, is_frag1)` contradiction in `test_scalar_stub.py` (two distinguishable
  translations vs C-C23's both-0) is stale; the live `ls_insts` references are H1;
  `emit_barrier(kind ∈ {fence, aq_anchor, rl_anchor})` includes an `rl_anchor` kind
  that the same row says is a real store, not a placeholder (internal
  inconsistency); `test_empty_participation_uop.py`/`test_empty_participation_store.py`
  depend on the record story (H1).
- **LSQv2_VirtualLoadQueue_SubBlock_Spec.md** — the per-uop ledger is clear; the
  `ls_insts_free` admission term is a stale copy (H1); `dst_initialised` is
  record-only (C-F06) yet the file also says the MB reads its own copy (M4).
- **LSQv2_LoadQueueRAR_SubBlock_Spec.md** — the registration lifetime (§14 G-4) is
  the clearest statement in the set. The `data_valid=False` fold term is retained
  though unreachable (declared); `rar_full`'s consumer list is partial (L3).
- **LSQv2_LoadQueueRAW_SubBlock_Spec.md** — the three fire sites, the same-pass
  bypass, and the P0 staging are coherent. The oldest-select uses `rob_idx` (M2)
  with an unspecified sibling tie-break; §3.3 #5's prose ("both loads are younger
  than the winning store") is garbled.
- **LSQv2_LoadQueueReplay_SubBlock_Spec.md** — the change from "selection sets
  `scheduled`" to "birth sets, fate clears, `pass_in_flight` covers re-issues" is
  well argued; the duplication of the struck text around it is heavy. The `C_MA`
  wake includes an `mdp_wakeup-hit` and `sq_empty` disjunct not listed in Block
  I17's `C_MA` row (Block lists only `st_addr_ready`); LRQ and Parent agree with
  each other, so Block I17 is the stale one (M-level).
- **LSQv2_LoadUnit_SubBlock_Spec.md** — the four/five-stage contract is clear; the
  VRF writer contradiction is H4; the `ls_insts` references are H1/H2. The
  `state_coalesce` lifetime is well argued. `execute_load`'s v2 payload is marked
  as an E4a-class extension whose Block §3.1 row "must be re-declared in the same
  batch" — an open editing debt.
- **LSQv2_VirtualStoreQueue_SubBlock_Spec.md** — the two-event retire/free model is
  the cleanest in the set. Defects: the `youngest_seqnum` age-key text contradicts
  the seqnum ban (M2); §6's R2/R3 test still uses `VLEN/EEW` (M2); §3.2 #1b's
  `{1,2,4,8}` clamp citation is stale (M2); the ring-distance assert mixes the VSQ
  and VLQ spaces when it includes the RAR carrier (the live window for a VLQ-space
  reference is `VLQSize`, not `VSQSize`) (M-level).
- **LSQv2_PhysicalStoreQueue_SubBlock_Spec.md** — the credit arithmetic and the
  frontier fact production are the deepest material and are internally consistent.
  Defects: `reserve_credits`' `≤ StoreInsertPorts` bound (M2); the
  "placeholder conjuncts are vacuously true" vs "excluded from the candidate set"
  wording (M6); the `retire_ready` bullet quotes VSQ §3.2 #1b's "vacuously true"
  while itself requiring exclusion (M6). The `is_frag1` history in §5 is a nested
  strike forest that is very hard to read (L1/L4).
- **LSQv2_StoreUnit_SubBlock_Spec.md** — the STA/STD split, the per-slot mixed
  hit/Nack rule, and the AMO two-write package are coherent. Defects: the
  `ls_insts` references (H1); the `translate_req` payload list in §3.1 #3 omits
  `tid`/`force_virt` (L3); the `set_executed` row's W19b consumer description is
  the stale record story (L7). The two-placed fault clip (G-32) is well specified.
- **LSQv2_MergeBuffer_SubBlock_Spec.md** — the per-uop bitmap/slot-lifecycle and the
  zero-participation/below-`vstart` unification are coherent. Defects: the C-F04
  data-vs-signal-only contradiction (M5); the assumed beat/fault bounds (M7); the
  unsized `state_completion_q` introduced by SQ-Q24 and its unestablished "bounded
  by in-flight uops" claim (M11); the "no open item" summary versus those assumptions
  (M12); the ruling-and-its-reversal in one tombstone (M13); the stale
  VectorLSQ/`ls_insts` references (H1/H2); the "direct partial write" wording vs
  LoadUnit (H4). The `dst_initialised` consumer/writer split is clear.
- **LSQv2_VectorLSQ_SubBlock_Spec.md** — after SQ-Q19 the block is mostly a contract
  checker and reservation requester; the `nf`/VEC-1 reasoning is excellent. Defects:
  the unbounded per-uop iq-idx latch (H1); the `uopNum` read with no interface
  (H2); the stale "scatter into the MergeBuffer slot" in §3.2 #2 (H4/M4); the
  "drop drains asynchronously" for a latch table (minor).

---

## 6. Recommended consolidation plan

1. **Resolve H1/H2 first.** Decide whether the surviving per-uop state is (a) the IQ
   entry only, or (b) the IQ entry plus a VectorLSQ latch. If (b), give the latch a
   Block §2 capacity row, an admission rule, and an interface for the `uopNum` read
   (or carry `uopNum`/`is_last_uop` on the payloads). Apply the decision to Block
   §2.2/§8, Parent §3.2, VectorLSQ, VLQ §3.1, LoadUnit §1.1/§2/§3.1a, StoreUnit
   §1.2/§3.5, MergeBuffer §3.2, and TestbenchInjection §0/§3/§6. Delete every
   `ls_insts`/`LsInstEntries` reference that is not a tombstone.
2. **Resolve H3** by choosing one StoreSet partitioning and keying model, and add
   the missing owner conjunct (or tid field) to `mark_store_addr_ready` and the
   storeList key.
3. **Resolve H4** by naming MergeBuffer the sole VRF writer and rewriting LoadUnit
   §3.4 row 6/§3.7/§1.2 and VectorLSQ §3.2 #2 accordingly.
4. **Fix H5** by deleting the stale `C_ST` clause from Block §3.6.
5. **Author or absorb the DTLBProbeCL addendum** (H6). If it stays external, narrow
   Block §1's self-containedness claim and list the external contract.
6. **Produce a clean normative edition.** Split each document into normative text
   (no strikethroughs/history) and a change-history appendix that keeps the ruling
   IDs and superseded text. This alone removes most of L1/L2/M1.
7. **Introduce a set-wide glossary** for `entry_id`, `uop_id`, `lq_idx`, `vsq_id`,
   `ps_idx`, `orb_idx`, `lrq_idx`, `mb_index`, and the three "epoch" meanings (SRE,
   TLB walk, response). M3/M4 vanish.
8. **Deduplicate frontiers and record lifetimes.** Keep one normative definition per
   frontier (PSQ §3.8) and replace the Block/Parent/LRQ/TestbenchInjection
   restatements with citations. Evaluate the `visibility`/`retire_ready` merge; if it
   is rejected, state the "why not" once.
9. **Normalize the tier vocabulary** ("parity", "minimal", other tiers) in
   Block §2.2/§2.4/§2.6 (L8).
10. **Consolidate test obligations** into the deferred test-plan and remove
    cross-file duplicates; name one owner per obligation and cross-reference the
    others (M8).

---

## 7. Review limitations

- ADR 0043 (302 KB) was not read in full; only its outline/status and the rulings
  the specs quote were used. Findings about ADR references (H6, M10) are therefore
  about the *spec set's* dependence on it, not about the ADR's internal consistency.
- The implementation (`pymtl3/o3/lsq_v2/`) and the v1 DTLBProbeCL addendum were not
  read; this review is of the 15 specification documents only.
- No test was run. Findings about test obligations concern their specification, not
  their current pass/fail state.

---

*End of consolidated review.*

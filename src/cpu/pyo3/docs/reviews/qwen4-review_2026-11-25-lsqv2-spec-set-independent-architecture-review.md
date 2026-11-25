# LSQv2 Spec Set — Independent Architecture Review (2026-11-25)

**Scope.** All 15 files matching `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` at HEAD `3c6e7dfbab`:
`LSQv2_Block_Spec.md` plus 13 sub-block specs and `LSQv2_TestbenchInjection_Spec.md`.
2,978,619 characters / 5,293 lines.

**Independence.** This review was produced without reading any other reviewer's report.
The `docs/reviews/` directory was listed only to avoid a filename collision. No prior review,
consolidation, response or fixlog was opened. Every claim below was derived from the spec
text itself.

**Method.** (1) Full read of the Block spec's normative core (§§0–6, 9) and of the
mechanism-bearing sections of every sub-block (interfaces, internal state, functionalities,
timing). (2) Scripted cross-file audits run inside WSL over the raw files — parameter-value
agreement, internal section-reference resolution, cause-set vocabulary, aggregation-state
census, port-ownership census. (3) Each suspected defect was re-checked against the raw text
before being recorded; two initial candidates were **withdrawn** as a result (see §9).

**Verdict.** This is an unusually rigorous specification. The ordering model is coherent, the
hard cases (pre-STA vacuity, zero-participation uops, placeholder wedges, trap/interrupt
composition, squash mark-vs-free, credit conservation) are each identified, ruled and argued,
and several have explicit proofs. The single-source-of-constants discipline is real, not
aspirational — it survives an automated audit. **The architecture is functionally sound at the
stated parity configuration.** The issues found are: two configuration-dependent call-bound
inconsistencies, one genuine specification gap with hardware consequences, a set of
integration debts the spec honestly declares, and a group of performance/cost decisions that
are individually defensible but collectively leave significant throughput on the table.

The largest single lever is not a bug: it is the **cflow bank geometry** (§8, P8), which
propagates a worst-case assumption into every capacity in §2.

---

## 1. What is sound (verified, not assumed)

These are stated first because they constrain how the findings below should be read.

**1.1 Constants have one home, and it holds.** An automated sweep for `<param> = <number>`
assignments outside `LSQv2_Block_Spec.md` across all 14 other files returned exactly one hit
(`DTLBPorts = 7` in TestbenchInjection §4), and it agrees with Block §2.3. I2 is satisfied in
practice. Derived widths (`VSQIdW`, `LQIdW`, `PsIdxW`, `NsLsElemW`, `ReqTagW`, `TlbHintW`) are
consistently cited rather than redefined.

**1.2 Cross-references resolve.** A sweep for internal `§n.m` references that do not exist in
the containing file produced only false positives on inspection: they were cross-file cites
(`LoadUnit §3.10` from LRQ, `XS §11.1` from StoreSetCL) or substrings (`VEC_LFST_ENABLE`
matching `C_LFST`, `PYMTL3_DETERMINISTIC_SCHED` matching `C_SCHED`). No dangling internal
section reference was found. The C-I06 phantom-reference cleanup appears complete.

**1.3 The age law is single-homed and correct.** Block §0's `is_before`/`is_not_before`/
`is_after` row defines one sign-of-subtraction law over one key width, states the operand
order explicitly, and records that the mod-4 quadrant "equivalent" was struck because it
inverts ~50% of reachable pairs. The liveness gate (never compare a dead target) and the
`sq_snap` exemption are stated once and cited everywhere. This is the correct discipline for
a modular age space and it is applied consistently at RAR §3.4, RAW §3.3, LRQ §3.2,
PSQ §3.3/§3.8 and StoreSet §3.4.

**1.4 The pre-STA vacuity fix is real and correctly scoped.** ADR §20 M1's `sta_done` conjunct
closes a genuine correctness hole: `cflow-resident` and `raw-check-complete` are empty-set
universals, so a store that has not reached STA would read *visible*, release a younger load's
RAW registration, and leave nothing in flight to nuke when its translation landed. The fix is
paired with the admission-edge clear (§20 G-3) so a recycled VSQ id is born `sta_done = 0`, and
with the explicit warning that **pre-STA HOLDS** while **drained LEAVES** — two opposite
conditions that a naive implementation would conflate. The same reasoning is correctly carried
into the zero-cflow placeholder carve-out (BLK-1), the `drained` carve-out (§20 G-2) and the
zero-participation store (§20 G-12/G-21).

**1.5 Credit conservation is proved, not asserted.** PSQ §3.0's PT01 gives the invariant
`outstanding + free_credits = PSQCredits` and an induction over an explicitly exhaustive
five-mutator list, including the awkward cases: the partial-run residual (`psLsElem_latched − k`),
the zero-participation release edge, and the data-only park that moves slots but no credit.
The three-branch cancel return is the right shape and the argument for why the naive
`nsLsElem − psLsElem` return over-credits is correct.

**1.6 Post-ORB liveness is argued with a measure.** PSQ §3.6 L1–L5 gives victim order,
eligibility, a lexicographic monotone measure, and an enumeration of the four holder cases.
The head grant (U-001) is a genuine mechanism for the one case waiting could not dissolve
(a uop blocked behind its own instruction's finished siblings). This is a better answer than
the ORB exchange it replaced.

**1.7 AMO self-deadlock is broken structurally.** `sq_snap` sampled *before* the instruction's
own SQ/LQ halves reserve makes the AMO's forward window provably empty and its `C_ST` drain
wait strictly-older-only. The proof in Block §6.3 is correct and needs no self-skip field.

**1.8 The `set_executed` AMO/SC exclusion proof is sound *per thread*.** Block §6.3's
case analysis (older AMO retires only after its fire; younger AMO's `C_ST` gate is closed
while the SC is undrained at the head) is valid. See C1 for its scope limit.

---

## 2. Correctness and logical coherence

### C1 — `set_executed`'s ≤5/cycle bound is proved per thread but the port is per instance
**Severity: Medium (latent; not live at parity `MaxThreads = 1`).**

`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §1.1 (line 48) bounds `set_executed` at **≤5/cycle**.
Block §6.3 supplies the proof, and is explicit about its scope: *"the port and its bound are
per VSQ instance, and every premise below is per thread … The reading under which the two
threads' legs could sum against one instance's bound (worst case 6) is the one Q-38 (A) did
not adopt."*

Since the 2026-11-24 static-partition ruling, the VSQ is **one array** statically partitioned
among enabled threads (Block §2.2), not one instance per thread. A single callee on that array
therefore receives both threads' fires. At `NumEnabledThreads = 2` the five fire paths can
present up to ten calls in a cycle, and the exclusion proof does not reach across threads by
its own statement.

Declining to adopt a reading is not the same as refuting it. Either the bound must be restated
as `≤ 5 × NumEnabledThreads` per instance, or the port must be per-partition, or a cross-thread
arbitration term must be added.

**Recommendation:** restate the bound as per-instance with the thread factor, and add the
two-thread case to `test_retire_walk_r1.py`'s five-fire cycle row.

### C2 — `retire_walk` at commit width contradicts `set_can_wb`'s one-vec-call bound
**Severity: Medium (config-dependent; live for any `commitWidth > 1`).**

Three statements in the same file cannot all hold:

| Site | Statement |
|---|---|
| VSQ §1.1 line 43 | `retire_walk` bound: *"≤ commit width per cycle, one per retiring head instruction"* (U-030 (a)) |
| VSQ §3.2 line 151 | *"each firing driving one `retire_walk` call for that head instruction's uops"* |
| VSQ §3.2 line 161 | *"Normal retire: fire **one `set_can_wb` vec call** carrying every retired entry's `vsq_id`"* |
| VSQ §1.1 line 56 | `set_can_wb` bound: *"**ONE VEC CALL per cycle**"* |

At `commitWidth = 2`, two `retire_walk` calls in one cycle each fire one `set_can_wb` call ⇒
two calls on an interface bounded at one. That violates I5 and F6-4 (*"multi-call is FORBIDDEN…
resolved by consolidating into one call OR by using multiple interfaces"*). The same shape
applies to `set_barrier_processed` (VSQ §1.1 line 45, ≤1/cycle) when two head instructions each
retire a placeholder.

Block §2 explicitly makes this reachable: *"`commitWidth` is configurable (ADR §20 G-57) …
the current CL model's 1 is one instantiation, not the architecture's bound."*

Note that `set_can_wb`'s own payload sizing (*"vec of `vsq_id`s, ≥ store retire number per
cycle"*) already anticipates a merged call — so the intent is consolidation and §3.2's
per-walk wording is the defect.

**Recommendation:** state that the parent accumulates the cycle's retired `vsq_id`s across all
`retire_walk` calls and fires **one** `set_can_wb` vec call at the end of the pass (the F6-4
CONSOLIDATE resolution), and likewise one `set_barrier_processed` batch. Add a `commitWidth = 2`
case to the W-row census.

### C3 — The per-uop frontier universals have no single-cycle aggregation mechanism
**Severity: High (specification gap; blocks a hardware implementation of the frontier fold).**

PSQ §2 (line 93) introduces `addr_arrived_cnt` and is explicit about why:

> *"The count is MAINTAINED per call, never derived: no reader computes it by walking the
> `link_next` chain — **a traversal is not single-cycle hardware**, and the chain is a
> drain/forwarding structure, not a counting one."*

That reasoning is correct. But the three sibling terms of the same facts are left as exactly
such traversals:

- `cflow-resident` (PSQ §1.2 line 66, §3.4 line 249): `sta_done ∧ addr_arrived_cnt == psLsElem_latched ∧`
  **"every cflow linked to the VSQ entry holds a real PSQ entry … false while any is stale/Nacked …
  false while any is replay-freed"**.
- `raw_check_complete` (§3.4): **"every one of its cflow slots has been presented to RAW … and the
  P0→P3 window has elapsed"** — a universal over the per-cflow `raw_check_settled[i]` bits.
- `data_ready` (§3.8): `allValid` quantified over the run's cflows.

The cflows of one uop are scattered across the free-list-managed PSQ array and reachable only
through `link_next`. A census for any per-uop aggregation state (`resident_cnt`, `stale_cnt`,
`settled_cnt`, `dataValid_cnt`, or an equivalent maintained bit) across all 15 files returned
**nothing**. So the spec forbids the traversal for one term and silently requires it for three
others, while §3.8 simultaneously asserts the whole fold is *"one fact-vector evaluation per
entry per cycle plus seven prefix reductions"*.

This is not a corner case: it is the mechanism of the six published frontiers, which gate
RAW registration, the retire walk, `C_FF`/`C_MA`/`C_ST`/`C_SMF` wakes and the commit pointer.

**Recommendation (cheap and structural):** add three incremental per-uop counters beside
`addr_arrived_cnt`, each maintained at the cflow edge that changes it and each a member of the
I20 clear-at-admission set:

| Counter | Increment | Decrement |
|---|---|---|
| `cflow_nonresident_cnt` | stale/Nack mark (§3.9), replay-free (§3.1) | fresh-result clear, re-STA allocation |
| `cflow_unsettled_cnt` | RAW fire (re-arms the slot) | `raw_check_settled` set |
| `cflow_notdata_cnt` | allocation | `dataValid` set |

Then `cflow-resident = sta_done ∧ arrived == latched ∧ nonresident == 0`, and likewise for the
other two. Cost ≈ `3 × NsLsElemW × VSQSize` bits (1,920 b at parity). This also removes the
last reason a frontier fact could depend on chain shape.

### C4 — The G-32 ordering guarantee names a mechanism the trap grant bypasses
**Severity: Medium (coherence; probably not a live defect).**

VSQ §3.2 #3 states the ADR §20 G-32 guarantee as:

> *"no cflow of a uop drains until every cflow's translation outcome is SETTLED — a Nacked or
> stale cflow makes `cflow-resident` FALSE for the whole uop, **which withholds `set_can_wb`**."*

But the trap-step fault-edge grant (U-001 (b)) fires the same `set_can_wb` call **"without the
four conjuncts"** (PSQ §3.4), i.e. without `cflow-resident`. On the trap path the guarantee's
stated mechanism does not operate.

The design is probably still safe: PSQ §3.4 says a node of a marked uop issues only when the
node itself is `PSQ-resident ∧ ¬stale/Nacked`, so an untranslated node cannot issue, and order
within a uop is free (§20 G-26). But the guarantee as written is no longer produced by the
mechanism it names, and a reader implementing to the sentence rather than to the cursor will
get it wrong.

**Recommendation:** restate G-32 in terms of the drain cursor's per-node test, and note
explicitly that the two grants bypass the uop-level conjunct and rely on the node-level one.

### C5 — The head grant's interrupt safety rests on a neighbour gate declared parked
**Severity: Medium (integration risk).**

The head grant (VSQ §3.2, U-001, RULED 2026-11-24) drops the `commits` conjunct, so a store's
bytes become globally visible **before its instruction commits**. The safety argument is
correct in shape — the instruction is the thread's oldest uncommitted store instruction, so it
can only exit by its own trap (handled by `vstart` past the granted prefix) or by an interrupt.
But the interrupt arm is discharged by citing Commit:

> *"While any granted uop is retired-but-undrained, the take gate's `!iew_has_stores_to_wb[tid]`
> term bars the take at the mechanism level … **The Commit take gate's own mechanism is a parked
> neighbor item and is neither stated nor amended here.**"*

A new LSQ mechanism that makes stores visible early is therefore only as safe as an
unimplemented gate in another block. This is the same class as S3.

**Recommendation:** record this as an explicit cross-block obligation in Block §9's external
dependency list (it is currently not one of the seven), with the Commit-side term named, so it
cannot be lost when the head grant is implemented.

### C6 — Age-key "contiguous sequence" / "2 × depth" language is inexact for the load side
**Severity: Low (clarity; the sign test remains safe).**

Block §2's `SQIdxW` row says the slot index is the low `n` bits of the age key and notes
*"the per-thread depth is a power of two at the stated tiers (128), so the modulo lines up"*.
The `LQIdxW`/`LQIdW` rows state the same low-bits rule for the VLQ — but `VLQSize = 120`
(parity) and `24` (minimal) are **not** powers of two.

The construction still works, because the key is a *concatenation* (2-bit wrap counter in the
high bits ‖ `n`-bit slot index), so the low bits are the slot index by construction. But then:

- the key sequence is **not contiguous** — values 120…127, 248…255, … are never used — so
  Block §2's *"the sequence stays contiguous by the forward-only rule"* is false for the VLQ;
- the safe distance is `2^(m−1) = 256`, not `2 × VLQSize = 240`. The spec says this explicitly
  in the `LQIdW` row and in RAR §3.4, which is good; the residual risk is that a reader takes
  the "2 × depth" shorthand elsewhere.

The span bound still holds (a ≤120-entry live window spans ≤128 key values < 256), so this is
not a correctness defect.

**Recommendation:** state the concatenation form once in Block §0's predicate row, note that
non-power-of-two depths leave unused key values, and delete the "contiguous" claim.

### C7 — C-8 faults every non-cacheable AMO, including PBMT=NC main memory
**Severity: Question — worth confirming against the architecture, not asserted as a defect.**

Block §5.3 and I11 rule: `¬isCacheable(memory_type) ∧ is_amo_half` ⇒ access fault. Since
`isCacheable := (code == b000)`, this faults AMOs on `memoryPbmtNc` (b001) — a **main-memory**
page mapped non-cacheable via Svpbmt, not an I/O region.

Faulting AMOs on I/O regions is clearly reasonable. Faulting them on NC *main memory* may be
stricter than the architecture requires. The spec gives no rationale for including b001 in the
fault predicate, and the `classify()` table makes b001 a Memory-region code.

**Recommendation:** confirm against the Svpbmt text and state the rationale, or narrow the
predicate to `isDeviceRegion ∨ isMMIO` (the same fold §20 G-62 already uses for the IO head-hold).
If the strict form is intentional, say why in §5.3 so it is not "fixed" later.

### C8 — Vector destination write ownership is worded three ways
**Severity: Low (wording).**

The actual port owner is unambiguous: MergeBuffer §1.2 declares `vrf_partial_write → PhysRegFile`,
and LoadUnit §3.1a #4 says the beat is *"routed to the MergeBuffer, which applies it"*. But:

- LoadUnit §3.4 row 6 reads *"vector → **the direct partial write** into the renamed destination"*,
- Block §4 row 14 attributes the write to the MergeBuffer's return-beat path,
- Parent W32 describes the beat itself as *"a direct partial write into the renamed destination"*.

A reader of row 6 alone would implement a LoadUnit→VRF port that does not exist.

**Recommendation:** in LoadUnit §3.4 row 6 and Parent W32, say "routes the beat to the
MergeBuffer, which performs the partial write" — the mechanism is right, the sentence is not.

---

## 3. Consistency and self-containment

### S1 — Self-containment is set-level, and the set says so honestly
The Block preamble claims *"Self-contained (qualified)"* and enumerates the qualification.
That is accurate. Within the set, every rule I traced resolved to a home. The cost is
indirection depth: a single retire-gate rule requires Block §0 (vocabulary) → PSQ §3.8
(fold definition) → VSQ §3.2 #1b (consumer gate), with Block §3.6 restating the publication.
The homes are declared and agree; a reader still needs three files open.

**This is acceptable for a 15-file set** and is the right trade against duplication. It is
recorded here only so the qualification is not read as a defect.

### S2 — Seven external dependencies, one of them OPEN in its owner
Block §9 (line 939) lists seven parked/owed external items. Item (7) is materially different
from the other six:

> *"the IQ dispatch echo (the W1 family … required at Block §0/§3.5(d) and VectorLSQ §1.1 —
> ADR 0043 §20 G-5 / G-39; **IQ §3.9, OPEN in CL: implement or re-rule before LSQv2 admission**)."*

The LSQv2 design *requires* an LSQ→IQ write edge carrying `{entry_id, mb_index, dest_vec_reg}`
into the IQ entry, because SQ-Q19 eliminated the VectorLSQ record and parked that state on the
IQ entry. If the IQ does not implement it, the vector path has no home for its per-uop
dispatch→issue state. This is a hard prerequisite, not a convenience.

**Recommendation:** promote item (7) from "parked/owed" to a blocking admission prerequisite in
the cutover gate (§7), and add C5's Commit take-gate term as item (8).

### S3 — The set is not timing-complete
Block §9's assumptions register (line 940) declares three owed items: the six frontier samplers,
**`L1_HIT_LAT` / `L2_HIT_LAT` as unvalued parameters**, and the LRQ re-issue rate (1/cycle,
assumed). LoadUnit §3.8 gives only envelopes (`L1_HIT_LAT ∈ [1,3]`, `L2_HIT_LAT ∈ [4,20]`).

Consequence: no end-to-end latency claim in the set is checkable, and the `ResponseBufferDepth = 3`
FIFO cannot be validated against a response rate. This is honestly declared, but it means the
spec is functionally complete and **not** timing-complete.

**Recommendation:** value the two latency parameters (or state that they are TB-driven and
therefore out of scope), and derive `ResponseBufferDepth` from them.

### S4 — The 2026-11-24 static-partition restatement needs a call-bound sweep
The ruling changed VLQ/VSQ from per-thread arrays to **one statically partitioned array**.
Several per-cycle call bounds were derived under the older per-instance reading. C1 and C2 are
two instances found by inspection; there may be others (`set_barrier_processed`, the
`uop_drained` vec bound, the per-tid cursor bounds).

**Recommendation:** a one-pass sweep of every `≤ N/cycle` bound in the set against the question
"is this port per instance or per partition, and does N carry the thread factor?". This is
exactly the class of drift the set's own home-discipline is designed to catch.

### S5 — I8 is explicitly PENDING, and the spec says so
Block §0 I8 states that only `test_w0_frozen_ports.py` and `test_wrow_census.py` exist on disk,
and that the pass condition *"cannot be satisfied today and must not be read as satisfied"*.
This is the right way to carry an unmet invariant. Recorded as a readiness fact, not a defect:
**the spec set is authored, not yet test-backed.**

### S6 — `ORBSize` / `IORN` / `eorn` naming debt
ADR 0058 deleted the ORB array but kept `ORBSize` as the over-reserve depth parameter, and
`PSQCredits init = PSQSize + ORBSize` still reads as if a buffer existed. The set counts 88
occurrences and declares them legitimate. They are — but the name now actively misleads:
a new implementer will look for the array.

**Recommendation:** rename to `OverReserveDepth` (and `IORN`/`eorn` to match) at cutover, with
a one-line tombstone. This is a mechanical rename, not a design change.

---

## 4. Clarity and maintainability

### D1 — Normative text is interleaved with superseded history (the largest readability cost)
**Severity: High for usability, not for correctness.**

Block §0 is 83,438 characters of vocabulary table. Many rows carry nested strikethrough inside
struck blocks, plus inline amendment banners, plus ruling ids. The `NSQ` row, the `~~ORB~~` row
and I18 each contain three or more superseded clauses inline. Extracting the live rule requires
parsing amendment archaeology rather than reading a specification.

Concretely, a reader trying to answer "what is the store admission conjunction?" must traverse:
Block §0 I1 → its C-E05/C-I01 amendment notes → §0's NSQ row (which contains a struck
`NSQSize = MaxFlowNum` derivation) → Parent §3.1 #2 → Parent §3.6 rule 0 → the U-002 and U-031
amendments. The final rule is five conjuncts. It is stated correctly; it is simply hard to find.

**Recommendation (highest-value editorial change):** split each section into a **live rule**
block and a **history** block. Keep every strike and every ruling id — they are valuable
provenance — but move them out of the sentence that states the rule. A reader implementing the
block should be able to read only the live blocks and be correct. This is a mechanical
restructuring, and it would cut the effective reading length of the set by roughly half.

### D2 — One fact, three spellings
`raw-check-complete` / `raw_check_complete` / `check_complete`; `vsq_id` / `sq_idx` /
`sq_phys_idx`; `ldWbPtr` / `ld_wb_ptr`; `SQIdxW` / `VsIdxW`. Each is acknowledged and homed, and
the canonical spelling is named. The tax is real but bounded, and the alternative (a rename
pass across 15 files) has its own risk.

**Recommendation:** do the rename at cutover, together with S6, as one mechanical pass with a
grep-verified sweep. Do not do it now.

### D3 — Dead and reserved fields on wide ports
`translate_result.l1_data` (RESERVED, no LSQv2 consumer), store-side `is_frag1` (always 0, kept
for encoding stability), `create_vec_load.data` (VLEN bits, don't-care on the vector path),
and the frozen pass-throughs `squashed` / `predicated` / `boundary_pos` / `youngest_seqnum` /
`retire_pos`. Each is individually justified — mostly by v1 caller compatibility.

**Recommendation:** the v1-compatibility rationale expires when v1 is deleted at Batch 8. Add a
cutover task to drop the fields whose only justification is caller compatibility, and keep
only those with a stated forward need (`is_frag1` on the load side).

---

## 5. Hardware implementation friendliness

The set is written as a CL (cycle-level) model spec, and it is explicit that some single-pass
shapes are modelling conveniences. That is the right framing. The following are the places
where the model shape does not yet have a stated hardware form.

### H1 — Seven combinational prefix folds per cycle, budget explicitly owed
Block §0 (line 58): *"each frontier is a combinational prefix fold over the PSQ entry set …
recomputed in one cycle … **the timing/area budget of the combinational fold is a separate owed
derivation**."* PSQ §3.8 improves this to one shared ready mask plus seven prefix reductions
(W3-F07), which is the right structure.

But at the scaled tier `VSQSize = 512`, the per-entry fact evaluation plus seven 512-wide prefix
reductions in one cycle is a substantial critical path, and the per-entry fact itself needs the
per-uop aggregation of C3. The set acknowledges the debt but does not carry a pipelining plan.

**Recommendation:** state the intended hardware form — a pipelined prefix advance with the
pointer as resume state (the spec already says XS's ≤4-step advance is a hardware artifact and
that a real implementation pipelines it). Make that normative rather than parenthetical, and
bound the per-cycle advance so the frontier's monotonicity argument still holds with a
multi-cycle fold. Note that a pipelined fold interacts with C3: the counters must be readable
at the fold's input stage.

### H2 — `raw_check_settled` duplicates RAW's pipeline depth as a definitional timer
**Severity: High (fragile cross-block timing contract).**

PSQ §2 (line 161) and §4 (line 374):

> *"The bit stays definitional — it is computed from the +3 rule, **with no RAW-derived producer
> signal** … a RAW pipeline change updates the cited depth, not a PSQ countdown."*

So the PSQ must implement a per-slot countdown (64 slots at parity) that reproduces RAW's
P0→P3 depth, and the retire gate's correctness depends on that number staying in sync across
two files. The spec flags it *"for the user's overrule"* — this review recommends overruling it.

The cost of the alternative is small: RAW already holds the payload slot identity at P1, so a
`raw_check_done(ps_idx)` return edge is one wire plus a decoder. It removes 64 countdown timers,
removes the implicit timing contract, and — importantly — **unblocks H4**.

### H3 — `EpochW` is specified as an unbounded counter
Block §2 (line 165): *"the counter is **monotone and never wraps** … the CL model's counter is an
unbounded `int`, and an RTL instantiation picks `n` large enough for its own TLBI rate."*

That is not implementable as stated: no finite `n` is "large enough" for an unbounded rate.
The epoch's job is to make a pre-invalidation response unconsumable, which needs only that the
counter not alias **while a response is in flight**.

**Recommendation:** specify a bounded epoch with an explicit wrap rule — e.g. on wrap, quiesce
new translate issue until all outstanding responses have landed, then reset. Bound the wrap
period by the maximum in-flight translate lifetime, which is already bounded by `TLBTxnN` and
`LRQSize`. This turns an unimplementable clause into a cheap, checkable one.

### H4 — RAW's four parallel full-table match pipelines, and RAR's four read ports
RAW §3.3: `P0Slots = 4` parallel match+select pipelines over `RAWSize = 56` entries, each doing
a 24-bit line compare + 64-bit byte-overlap + age compare + oldest-select. That is ~224 wide
comparators per cycle. RAR §3.4: a 96-entry 16-bit CAM with `LoadPorts + 1 = 4` read ports plus
up to 3 write ports.

**Note the coupling.** Parallel-P1 with no staging was chosen by Q3 ruling (b) *precisely so*
every contributor fires at N+3 exactly — which is what makes H2's definitional +3 timer exact.
The two decisions are load-bearing for each other.

**Recommendation:** decide them together. Add the explicit settle edge (H2), then RAW may stage
P1 at 1–2 wide with a small staging array (the design RAR originally mirrored and then dropped),
saving most of the comparator area at the cost of a variable settle latency that the return
edge now carries explicitly.

### H5 — The register-file masked-write port requirement is never stated as an obligation
MergeBuffer §2 (line 93) declares `state_vrf_write_q` with grants **≤ `LoadPorts`/cycle = 3**,
feeding `vrf_partial_write → PhysRegFile`. LoadUnit §1.2 declares `rf_partial_write → PhysRegFile`
for split scalar loads. WriteBack retains its ordinary write ports.

So the LSQv2 set imposes on its neighbour: up to 3 byte-masked VLEN-wide vector write ports
**plus** scalar masked write ports **plus** the normal writeback ports. The set states interface
obligations for the IQ (`VectorLsIqSize`, the dispatch echo) but not this one.

**Recommendation:** add a PhysRegFile write-port obligation row to Block §2.2 (the same
"required of a neighbour, not an LSQ constant" form as `VectorLsIqSize`), and state the total
masked-write bandwidth. This is a real area item that should not be discovered at integration.

### H6 — The PSQ data buffer's two-tenant window needs a read-before-write rule
PSQ §2's `data` row: the VLEN-sized buffer holds the cflow's `elem_set` during the
address-ready→data-ready window, then *"becomes the data"*. At VLEN=128 the set occupies 8 B of
the 16 B buffer; the STD router reads it and writes data bytes into the **same** buffer, at
bank-mapped positions that overlap the set's bytes.

This is sound only if the whole element set is read before any data byte is written in that
cycle. The spec says *"no reader may touch the buffer in that window except the STD router"*,
which is close but does not state the intra-cycle ordering.

**Recommendation:** state it explicitly: the routing loop reads the full `elem_set`
combinationally, then writes; an incremental read-modify-write per element is incorrect.

### H7 — "Pre-computed age matrix" language invites an expensive implementation
Block §0, LQSupport §3.5 and PSQ §2 all call `age_matrix(a, b)` a *pre-computed age matrix*.
VSQ §1.3 permits *"a built table **or** a combinational compare over the enqueue/dequeue
positions"*. Given §0's own law, the combinational form is a 9-bit subtract-and-sign — strictly
better than a 128×128-bit table (16 Kb) maintained on every enqueue and dequeue.

**Recommendation:** pin the combinational form and drop "pre-computed matrix" from the three
sites. Keep the export name.

### H8 — PSQ-full search/replay is a lot of control for a corner case
ADR 0058 replaced the ORB with: a victim search over `(W, psq_resv_ptr]`, eligibility
conjunctions, youngest-first select, whole-run replay-free, window cancel, pointer retreat with
a commit-pointer floor, a three-branch credit residual, and an `eorn` debit. PSQ §3.6 L4(v)
explicitly admits a **bounded spin**: a store re-takes credits on slack, fails at the allocation
edge, retreats, debits `eorn`, re-promotes — up to ~`IORN` loops before it settles into a quiet
wait. Each loop costs a replay-free, a re-promotion, a re-STA, a re-translate and a RAW re-fire.

The over-reserve is structural, not accidental: `PSQCredits = 80 > PSQSize = 64`, so five
maximal vector store uops (5 × 16 = 80 cflows) or forty cross-line scalar stores overflow the
64 physical slots.

**Recommendation:** evaluate plain STA back-pressure against this machinery. The NSQ already
parks stores; holding the promotion head until `free_slots ≥ nsLsElem` (rather than
`free_credits ≥ nsLsElem`) removes the over-reserve, the search, the retreat, the window cancel
and the spin at a stroke. The cost is earlier dispatch-side conservatism — which is exactly
what the NSQ exists to absorb. This is a trade, not a defect; but the current design pays a
large control-area and replay-traffic price for a window that could be closed by a gate.

---

## 6. Performance and cost proposals, ranked

Each is stated with its mechanism, its expected benefit and its cost. P1–P5 are recommended;
P6–P8 are structural and deserve an explicit ruling; P9–P13 are smaller.

### P1 — Bank the LRQ per load pipeline (recommended; performance **and** area win)
**Evidence.** LRQ §5 (line 252): *"**No banked organization** (XS banks entries
`i % LoadPipelineWidth == port` per pipeline): the CL model is a single table with a
deterministic oldest-scan; **the 1/cycle re-issue rate is the conservative stand-in** (assumed
decision)."* LRQ §3.3 (line 172): one `reissue_out` per cycle for the whole shared table,
round-robin across threads.

**Problem.** `LoadPorts = 3` and `DcacheReadPorts = 3`, but replay throughput is **1/cycle**.
Every TLB miss, forward miss, MDP wait, RAR/RAW-full Nack and NC non-accept funnels through one
port serving 120 entries (512 at the VLEN=512 tier). Under any replay-heavy workload the LRQ,
not the cache, is the bottleneck.

**Proposal.** Adopt XS's banking: entry `i` → bank `i % LoadPorts`, per-bank oldest scan,
per-bank re-issue port into that LoadUnit instance.

**Benefit.** 3× replay bandwidth. **And it is cheaper**: three 40-entry priority encoders are
shallower and smaller than one 120-entry encoder, and the per-bank scan is a shorter critical
path. The `ReissuePreemptBound` arbiter already exists per instance and is unchanged.

**Cost.** Cross-bank age ordering is lost (a younger load in bank 0 may re-issue before an older
one in bank 1). That is already true of XS and is harmless: replay order is a throughput
question, not a correctness one — ordering is enforced by the frontiers and the RAW/RAR checks,
not by re-issue order. The spec's own §3.3 already removed cause-class priority on exactly this
reasoning.

**Note.** Block §9 already declares this rate "assumed, architect-reversible" and owed a
derivation. This is that derivation.

### P2 — Widen the store drain (recommended)
**Evidence.** `DcacheWritePorts = 1` (Block §2.3), no Sbuffer (I10). PSQ §3.5 issues at most one
beat per cycle globally. Block §2.3 records the accepted cost: *"one uop's drain takes 16 cycles
at 1 beat/cycle"*.

**Problem.** STA can create 3 cflows/cycle (2 scalar + 1 vector); drain retires 1/cycle. Sustained
store throughput is capped at 1 beat/cycle, the PSQ fills, and the fill turns into the H8 replay
path. The drain rate is also the credit-return rate that the NSQ promotion gate waits on, so it
throttles dispatch too.

**Proposal.** `DcacheWritePorts = 2` (matching `storeAddrPorts`), or a small line-merging write
buffer at the drain interface. The latter is currently out of scope (PL2's Sbuffer), so the
port widening is the in-scope lever.

**Cost.** One more D-cache write port and one more tag-pool record per cycle. The
`outstanding_beats` table is already `PSQSize` records, so no resizing is needed.

### P3 — Exact-address keys in RAR and RAW (recommended; very cheap, removes a flush class)
**Evidence.** LQSupport §3.1: RAR key is a 16-bit XOR fold of `paddr[6..49]`. §3.2 (line 113):
the RAW key's remaining collisions include *"address pairs differing in BOTH bit j and bit j+22
cancel in the XOR — **a deterministic aliasing, not a rare-random one**"*. §3.3 states the
fail-safe direction: false positives only.

**Problem.** A RAR false positive raises a spurious `rar_flush_after` (squash everything younger
than the query). A RAW false positive raises a spurious **nuke** — squash and refetch from the
violating load inclusive. Both are correctness-safe and both are expensive. The RAW alias is
deterministic, so a stride-pattern workload can hit it repeatedly, and each hit is a full
pipeline flush plus an MDP training event on a non-dependency (which then mis-predicts).

**Proposal.** Store the full line address (~44 bits) in each RAR and RAW entry and compare
exactly. Keep the hash as an optional pre-filter if the CAM timing needs it.

**Cost.** `(44−16) × 96 + (44−22) × 56 ≈ 3,920 bits` ≈ 0.5 KB. Against a single avoided nuke
(tens of cycles plus refetch), this pays for itself immediately.

**Also:** RAW key bits `[1:0]` (`paddr[5:4]`) are carried but never compared by kind-1 — drop them.

### P4 — Explicit RAW→PSQ settle edge (recommended; enables H4's area saving)
See H2. Replace the definitional +3 with `raw_check_done(ps_idx)`. Removes 64 countdown timers
and a cross-file timing contract; unblocks staging RAW's P1 at 1–2 wide instead of 4.

### P5 — Per-uop aggregation counters (recommended; fixes C3)
See C3. Three counters per VSQ entry, ~1,920 bits at parity. Makes the frontier fold
implementable in one cycle without a chain traversal, and brings the three remaining universals
under the same I20 clear-at-admission discipline that already caught three vacuity bugs.

### P6 — Fold the NSQ into the VSQ entry (structural; removes a 128-entry shadow structure)
**Evidence.** Parent §3.6 rule 4 (line 264) derives `NSQSize = VSQSize` from the fact that
*"dispatch creates one VSQ entry and one NSQ holder together; the holder drops when the
commit-pointer fold passes the entry, and the VSQ slot lives at least until then … so no holder
outlives its VSQ entry."*

That derivation is exactly the argument that the two structures are **co-extensive in lifetime
and identical in order**. The NSQ is a shadow of the VSQ: same size, same per-tid FIFO order,
same allocation edge, a strictly shorter lifetime. Its only extra content is the Instruction
reference for replay — which is ids, not values, and which the VSQ entry could carry.

**Proposal.** Delete the NSQ array. Carry on the VSQ entry: a 2-bit scheduling state
(`parked / admitted / promoted / released`) and the pre-decoded `nsLsElem` (already latched in
the PSQ as `nsLsElem_resv`). The per-tid promotion head becomes a prefix scan over the VSQ's
parked bits — the same walk shape the file already uses three times.

**Benefit.** Removes 128 entries of duplicate state, one allocation edge, one free edge, one
squash fan-out row (order 7b), and the `NSQSize` parameter and its derivation. Removes a whole
class of "holder exists ⟺ in-window" lemmas (ADR 0058 Q12(a)) because there is no second
structure to keep in sync.

**Cost.** The VSQ entry grows by a few bits and the promotion scan reads VSQ entries instead of
NSQ entries. The `own-head-empty` test becomes "no parked bit older than me in my partition",
which is a prefix-OR — cheaper than a separate FIFO head pointer.

### P7 — Decouple vector completion-fire width from dispatch accept; drop the completion queue
**Evidence.** MergeBuffer §3.2 #6: `≤ VLoadPorts` `create_vec_load` per cycle, with
`VLoadPorts = 1`. Block §2.3: *"ONE bound value, applied INDEPENDENTLY at dispatch-accept and at
completion-fire"*. §2's `state_completion_q` is VLQ-sized (120 records).

**Problem.** Vector load completion throughput is 1 uop/cycle regardless of how fast cflows
return. The fire is a **pure signal** — `create_vec_load` is signal-only, no data. Tying its
width to the dispatch-accept budget couples two unrelated rates.

**Proposal (a).** Give the completion fire its own parameter (2–4). Cost: a slightly wider
scoreboard set and `fu_real_complete` mask — both already exist and are already wide.

**Proposal (b).** Replace `state_completion_q` with a prefix walk over the VLQ's per-uop
completion bits. The arbitration key is `(rob_idx, entry_id)` — which **is** program order — and
the VLQ entry is still live while its record is queued (it frees at the fire). The VLQ already
runs exactly this scan (§3.3's completion-driven in-order dequeue). A 120-entry lexicographic
priority structure for a 1-fire/cycle port is over-built.

### P8 — Re-examine the cflow bank geometry (structural; the largest single lever)
**Evidence.** Block §0's Cflow row and §2.1: *"Banks = `VLENB` always (16/32/64 at
VLEN=128/256/512) … up to one byte per dcache bank per beat … A bank conflict within a line
(two active bytes, same bank, different `bankaddr`) SPLITS into a new cflow … worst-case cflows
per uop = the flow count."*

**Problem.** Three consequences propagate through the whole spec:

1. The D-cache's **physical bank count is tied to VLEN**, not to the cache design. At VLEN=512
   this is 64 separately-addressed byte-wide banks per 64 B line — an unusual and expensive
   organization.
2. Worst-case cflows per uop = `MaxFlowNum = VLEN/8` (16/32/64). That single number drives
   `PSQSize = 4·MaxFlowNum`, `LRQSize = 8·MaxFlowNum`, `PSQCredits`, `NsLsElemW`, `ElemIdxW`,
   the `elem_to_cflow` map sizing, and the entire credit-conservation machinery.
3. Real bandwidth loss: a 16 B unit-stride vector store at line offset 8 touches banks 8..15
   (bankaddr 0) and 0..7 (bankaddr 1) ⇒ **2 cflows ⇒ 8 B/cycle** effective store bandwidth.

**Question.** The D-cache data array must already be byte-enabled to serve 1/2/4/8 B scalar
stores. If it is byte-enabled per line, one cflow could carry **all** active bytes of a line in
one beat, and cflows-per-uop would be *lines touched* (≤2 at VLEN=128, ≤8 at VLEN=512
unit-stride) rather than `MaxFlowNum`. Bank-conflict splits — and most of the replay traffic
they cause — would disappear.

**Framing.** This is ADR 0043 §1's ruled geometry and is XS-derived, so it may be faithful to
the reference and deliberate. But the set never states **why** the cache must be
one-byte-per-bank, and the cost of that choice is paid by every capacity in §2. This deserves
an explicit ruling with the rationale recorded, not a silent inheritance.

**If the geometry stands**, the fallback is P1 + P2 + P6, which recover most of the throughput
without touching it.

### P9 — Relax the global park and the head-priority convoy
**Evidence.** Parent §3.6 rule 0 (line 260): *"priority **does** become a convoy while the head
waits, and that is the ruled cost: younger stores promote **one per cycle** (the grant rate)
instead of direct multi-port admission until the head promotes."* Rule 6 (line 266, U-031 (d)):
*"when any thread's NSQ head is parked waiting for credits … **ALL following store dispatches
park too (all threads)**."*

**Problem.** With `StoreInsertPorts = 4`, store admission collapses to 1/cycle whenever any
head is parked — and the global park extends that across threads. The convoy is acknowledged
but not quantified. The global park was added to discharge Q-23(a)'s cross-thread starvation,
which is a real problem; but it solves it by stopping everything.

**Proposal.** A small per-thread credit reserve (which would amend SQ-Q10(a)) gives each
thread's head a guaranteed funding path without blocking the other thread's admissions. Cost:
one counter per thread and a partitioned init. Alternatively, allow a bounded number of
younger admissions past a parked head (the same shape as `ReissuePreemptBound`) — the head's
claim stays exclusive over a bounded window rather than indefinitely.

**Note:** latent at parity `MaxThreads = 1` for the cross-thread half; the single-thread convoy
is live today.

### P10 — AMO ordering point instead of full drain
Block §6.3: an atomic's load half waits for `is_not_before(drain, sq_snap)` — **all** strictly
older stores drained. With `DcacheWritePorts = 1` and up to 64 resident cflows, that is a 64+
cycle stall per atomic. The set records the per-atomic full-drain cost as accepted (XS's
blanket NoSpec+BlockBack was rejected in favour of it).

**Proposal:** release the AMO when older stores are *committed and drain-ordered* rather than
fully drained, with the AMO's own access ordered behind them at the memory interface. This
needs an ordering point at the drain interface, which the current one-beat-at-a-time cursor
already provides. Worth a ruling; the correctness argument is the same one the head grant uses.

### P11 — Bounded data-class priority in LRQ selection
U-035 (d) removed the `C_FF ∨ C_TM` priority outright because strict priority left the rest of
the partition with no bounded turn. The consequence is that a re-issue whose data has just
arrived — likely terminal — waits behind older entries blocked on unrelated causes.

**Proposal:** a *bounded* priority rather than none: promote a data-class candidate above the
age order for at most N consecutive selections, then revert. This is exactly the
`ReissuePreemptBound` shape already ruled for the LoadUnit s0 arbiter, so it introduces no new
mechanism class.

### P12 — Aged SSIT invalidation instead of a wholesale clear
`StoreSetClearThreshold = 250000` (Block §2.2, gem5-adopted; XS has no global clear) invalidates
the **whole** SSIT periodically. Every 250k stores, all memory-dependence predictions are lost
at once and must be re-learned, causing a burst of mis-speculation.

**Proposal:** invalidate a slice per period (e.g. 1/16 of the SSIT every 15,625 stores), or age
entries by a per-entry counter. Same bound on stale-set lifetime, no periodic cliff. Cost: a
slice pointer, or a few bits per SSIT entry.

### P13 — Store-side translate concurrency
`TLBTxnN = 4` ⇒ **16 global** store translate slots (PSQ §2), against 3 store-side requesters
per cycle (`storeAddrPorts 2 + VStoreAddrPorts 1`). Sixteen slots cover ~5 cycles of issue; a
page walk exhausts them and forces the Full⇒RETRY path. The load side has 120 hints (`lrq_idx`).

**Proposal:** size the store table from the expected miss latency rather than a fixed `n = 4`,
or make it tier-scaled like the queues. The table is small (16 records of a location field);
doubling it is cheap relative to a stalled STA pipeline.

---

## 7. Prioritized action list

**Before implementation (correctness / implementability):**
1. **C3 / P5** — add the three per-uop aggregation counters. The frontier fold is not
   implementable as written.
2. **C2** — consolidate `set_can_wb` / `set_barrier_processed` to one call per cycle, or bound
   `retire_walk` to 1/cycle. Live for any `commitWidth > 1`.
3. **C1 / S4** — restate per-instance call bounds with the thread factor; sweep the set for
   others left over from the static-partition restatement.
4. **H3** — give `EpochW` a bounded wrap rule.
5. **H6** — state the PSQ buffer's read-before-write rule.

**Before cutover (integration):**
6. **S2 / C5** — promote the IQ dispatch echo to a blocking prerequisite; add the Commit
   take-gate term as an eighth external dependency.
7. **H5** — state the PhysRegFile masked-write-port obligation.
8. **C4 / C8 / C7** — restate G-32, fix the partial-write wording, confirm the C-8 predicate.

**Recommended design changes (performance / cost, in order of value per unit risk):**
9. **P1** — bank the LRQ (performance **and** area win; already declared reversible).
10. **P3** — exact-address CAM keys (~0.5 KB, removes a deterministic flush class).
11. **P4 / H2 / H4** — explicit settle edge, then stage RAW P1.
12. **P2** — `DcacheWritePorts = 2`.
13. **P6** — fold the NSQ into the VSQ entry.
14. **P7** — decouple the completion-fire width; drop the completion queue.

**Deserve an explicit ruling (structural):**
15. **P8** — the cflow bank geometry. Record why the cache is one-byte-per-bank, or change it.
16. **H8** — PSQ-full back-pressure versus search/replay.
17. **P9** — global park / convoy versus a per-thread reserve.
18. **P10** — AMO ordering point versus full drain.

**Editorial (do as one mechanical pass at cutover):**
19. **D1** — separate live rules from struck history. Highest-value readability change.
20. **S6 / D2 / D3** — rename `ORBSize`, unify spellings, drop v1-compatibility-only fields.
21. **H7 / C6** — pin the combinational age compare; fix the "contiguous sequence" claim.

---

## 8. Assessment against the four questions asked

**Is the spec consistent?** Mostly yes, and measurably so: the constants audit and the
reference audit both came back clean (§1.1, §1.2). The exceptions are two call-bound
inconsistencies that are configuration-dependent (C1, C2) and one wording-level ownership
ambiguity (C8). No numeric contradiction was found anywhere in the set.

**Is it clear?** The *rules* are precise. The *document* is not easy to read: normative text is
interleaved with superseded history to a degree that materially raises the cost of
implementation (D1). This is the single largest improvement available that does not change the
design.

**Is it self-contained?** At set level, yes, with seven declared external dependencies — one of
which (the IQ dispatch echo) is a hard prerequisite that is OPEN in its owner (S2). It is not
timing-complete (S3). Both facts are honestly declared in the spec, which is to its credit.

**Is it logically coherent?** Yes. The ordering model hangs together: one age law, six
frontiers with declared producers and consumers, a retire gate whose vacuity holes were found
and closed, a credit model with a conservation proof, and a liveness argument with a measure.
The coherence gaps found are C3 (a mechanism gap, not a logic gap), C4 (a guarantee whose stated
mechanism was superseded) and C5 (a safety argument that leans on an unimplemented neighbour).

**Is the architecture functionally correct?** At the stated parity configuration, I found no
correctness defect. The hard cases are handled: pre-STA stores hold the frontiers; placeholders
and zero-participation uops retire vacuously instead of wedging; AMOs cannot self-deadlock;
squash marks are logically instantaneous while physical frees are echo-paced; the trap and
interrupt compositions are argued. C7 is a question about architectural strictness, not a
demonstrated bug.

**Is it hardware-implementation friendly?** Partially. The CL shapes are declared as modelling
conveniences, which is right, but four places have no stated hardware form: the frontier fold's
per-uop aggregation (C3/H1), the definitional RAW timer (H2), the unbounded epoch (H3), and the
register-file write-port requirement (H5). The RAW/RAR CAM port counts (H4) and the PSQ-full
replay control (H8) are implementable but expensive.

**Performance and cost.** The design is conservative in ways that compound: a 1/cycle replay
port against 3 load pipes (P1), a 1/cycle store drain against 3 STA lanes (P2), a 1/cycle vector
completion fire (P7), a convoy plus global park on store admission (P9), lossy CAM keys that
cause deterministic full flushes (P3), and a bank geometry that inflates every capacity (P8).
None of these is individually unreasonable; together they leave substantial throughput
unclaimed. P1, P3 and P4 are cheap and strictly beneficial. P6 and P8 remove state rather than
add it.

---

## 9. Appendix — audits run, and candidates withdrawn

**Audits (all executed inside WSL against the raw files, not over the UNC mount):**

| Audit | Result |
|---|---|
| Per-section character census, all 15 files | 2,978,619 chars; used to plan the read |
| `<param> = <number>` outside Block §2, 34 parameters | 1 hit, agreeing. No disagreement |
| Internal `§n.m` refs vs the file's own heading set | All suspects resolved as cross-file cites or substrings |
| Replay-cause vocabulary across files | Consistent; apparent extras were substrings |
| Per-uop aggregation-state census (`*resident_cnt`, `*stale_cnt`, `*settled_cnt`, …) | **Zero hits** → C3 |
| `age_matrix` ownership and form | VSQ owns it; combinational form permitted → H7 |
| `rf_partial_write` / `vrf_partial_write` ownership | MergeBuffer owns the VRF port; consistent → C8 (wording only) |
| LRQ re-issue width and banking | 1/cycle, explicitly unbanked → P1 |
| `set_executed` / `set_can_wb` / `retire_walk` call bounds | → C1, C2 |

**Candidates withdrawn after checking the raw text** (recorded so they are not re-raised):

- **PSQ data-buffer capacity conflict.** Initially suspected: the `elem_to_cflow` map (8 B of
  16 B at VLEN=128, 48 B of 64 B at VLEN=512) appeared to share the VLEN-sized buffer with the
  cflow's data bytes. **Not a defect** — PSQ §2's `data` row makes the buffer *two-tenant in
  time*: the element set occupies it only during the address-ready→data-ready window and is
  then overwritten by the data. The residual is the intra-cycle read-before-write rule (H6).
- **Load-side slot-index aliasing.** Initially suspected: `LQIdxW`'s "slot = low n bits" rule
  appeared to break for the non-power-of-two `VLQSize = 120`. **Not a correctness defect** —
  the age key is a concatenation of a wrap counter and the slot index, so the low bits are the
  slot by construction, and the span bound still holds. Downgraded to a wording issue (C6).

**Not reviewed.** Implementation code (`pymtl3/o3/lsq_v2/`), test files, ADR bodies, the
plan-set, and neighbouring block specs (IQ, Commit, ROB, PhysRegFile, WriteBack, DTLBProbeCL,
MMU). Claims about those files are quoted from the LSQv2 set's own statements about them, and
are marked as such (S2, C5, H5). No other reviewer's report was read.

**Coverage, stated honestly.** The set is ~3 MB, so the read was targeted at mechanism-bearing
text rather than exhaustive. Read in full: Block preamble and §§0–6, 9; PSQ §§1.2, 2, 3.0, 3.3,
3.4, 3.6, 3.8, 4; VSQ §3.2; Parent §§3.1, 3.6; LoadUnit §§1.0, 3.4; LRQ §§3.2, 3.3; RAW §3.3;
RAR §3.4; MergeBuffer §3.2; StoreUnit §3.1a; VectorLSQ §2; LQSupport §3. Sampled by targeted
extraction rather than read end-to-end: Block §§7 (validation/cutover, 102 K chars) and 8
(v1 delta, 59 K); the interface tables and state tables of most sub-blocks; Parent §§1.2a/1.2b
(the W-row wiring mesh), 3.2, 3.4, 3.5, 3.7; PSQ §§1.1, 3.1, 3.2, 3.5, 3.7, 3.9; LRQ §§1.1, 2,
3.5, 3.6, 3.8, 3.9; LoadUnit §§1.1, 1.2, 3.1a, 3.3, 3.8; MergeBuffer §§1.1, 1.2, 2, 3.1, 3.4;
StoreUnit §§1.1, 1.2, 3.2–3.9; StoreSetCL, VirtualLoadQueue and TestbenchInjection (grep-level
excerpts only); and every sub-block's §6 test obligations, §7 v1 delta and §8 open items.

Consequence for calibration: the findings above are grounded in the sections read in full, and
the cross-file audits (§9) covered **all 15 files exhaustively** for the properties they test.
But a defect confined to an unread section — most plausibly the Parent W-row mesh (§1.2b, 68 K
chars), PSQ §3.5's drain engine (28 K), or the StoreSetCL/VLQ/TestbenchInjection bodies — would
not have been caught. Those are the places to look first if a second pass is commissioned.
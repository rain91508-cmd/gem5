# Review: LSQv2 Gate-2 cflow-era spec set vs ADR 0043 — commit `edcbfe4d96`

**Date:** 2026-10-05 · **Commit under review:** `edcbfe4d96` ("ADR 0043 gather/scatter
architecture + Gate-2 cflow-era spec re-audit (all 15 specs)", docs-only).
**Question asked:** did every design change in ADR 0043 (and its related plans) get
faithfully translated into the 15 `LSQv2_*` specs, and is the updated spec set
consistent, clear, self-contained, and logically coherent?

**Artifacts reviewed (all under `src/cpu/pyo3/`):** the 15 `docs/block_spec_cl/LSQv2_*.md`
(~3 200 lines), `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
(the authority), ADRs 0005/0041/0042, `docs/superpowers/o3_execute/CONTEXT.md`,
`docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`,
`docs/reviews/audit_2026-10-04-gate2-*.md` (×6) + the three Phase-1 analysis reports,
`docs/status.md`. The worktree is clean and the LSQv2 specs at HEAD are byte-identical to
the commit, so this review audits the commit.

**Method.** Six parallel independent auditors (one per spec family — Block, S store-side,
L load-side, V vector, P parent/support — plus one whole-set cross-cutting auditor), each
doing a clause-by-clause check of the current file text against ADR 0043 *and* against its
own audit table, plus a **main-agent independent verification pass** that re-checked every
headline finding against the raw files. Several auditor findings were **overstated** and are
corrected here (marked *[corrected]*); a few were confirmed exactly. Mechanical facts
(CRLF, row counts, grep inventories) were re-run by the main agent.

---

## 1. Verdict

**The Gate-2 translation is substantively faithful to ADR 0043 — but the set is not yet
consistent, self-contained, or (in two places) internally coherent, and the audit record
overstates its own completeness.** Concretely:

- **Faithful translation: PASS (with findings).** Every mechanism ADR 0043 rules has a
  concrete home in the specs, and every retired mechanism is struck with an explanatory
  note (verified term-by-term: `numLsElem`, `reqNum`/`StoreQueueMultiple`, per-flow ranges /
  `lsqIdxStart`/`lsqIdxEnd`, `ByteMaskW`, `reg_offset`, born-`vec_inactive` / marker bundles,
  `paddr2`/`memory_type2`/`cross`, `st_data_ready_vec`, `set_can_wb_range`,
  `mark_range_committed`, positional frontiers, ADR 0041's PSQ-slot placeholder shape,
  `LRQSize==VLQSize`). No retired term has a live normative use **in most files** — with two
  genuine exceptions found (§4).
- **Consistent: FAIL (recoverable).** ~12 correctness-relevant contradictions between sibling
  specs (§3).
- **Clear: PASS-with-findings.** Mostly clear; a handful of prose/mechanism conflicts.
- **Self-contained: FAIL (recoverable).** Undefined symbols used normatively, one structure
  with no spec home, dangling cross-references (§3, §5).
- **Logically coherent: PASS-with-findings** in each file taken alone (only two in-file
  contradictions found), **but the *set* is not** — the seam-level contradictions in §3 are
  where coherence breaks.

**Do not treat the consolidated audit's "Cross-consistency sweep clean" and "the 29
ADR-silent gaps are the complete open list" as verified fact** — both are contradicted
below (§5, §6).

**Go/No-Go:** the *architecture translation* is sound and worth accepting; the *spec set*
is **not yet implementation-ready**. Resolve §3's HIGH findings (and the Block §4 / VectorLSQ
cflow-ownership wording) before Batch-1. **Batch-1 Lane-A (LQSupport/VLQ/RAR/RAW) is *not*
fully unblocked** as the record claims — LQSupport carries a live `ByteMaskW` key and RAW's
intra-uop registration criterion is stated inconsistently (§3-H11, §3-H12).

---

## 2. Answers to the four questions

| Question | Answer |
|---|---|
| Faithfully updated per ADR 0043 + plans? | **Mostly yes (~90%).** One ruled fix was never applied (SEGMENT count, plan B‑2) and it collides with a sizing invariant (**H1**); one ADR clause (load-commit R1–R3 mirror) has no faithful Block home (**M1**); the enterprise is faithful in substance. |
| Consistent? | **No** — ~10 cross-file contradictions on correctness-relevant mechanisms (§3). |
| Clear? | **Mostly** — per-file prose is clear; the seams are not (a port named two ways, a key named two ways, a frontier published with no consumer). |
| Self-contained? | **No** — undefined symbols used as normative bases (`uopNum`, `uop_id`, `aq_class`, `vl_eff`), no spec home for the LRQ and (arguably) the UnalignQueue, and dangling refs (`Block §6a`, 10 dead ADR links). |
| Logically coherent? | **Per-file yes** (two in-file contradictions: VSQ free-at-retire, PSQ CBO reachability); **as a set no**. |

---

## 3. Findings (most severe first)

Severity: **H** = contradicts ADR 0043 or contradicts a sibling spec on a correctness-relevant
mechanism; **M** = missing/ambiguous detail that blocks or misleads an implementer;
**L** = editorial/self-containment. Each line: `file §section (line)`.

### HIGH

**H1 — `MaxFlowNum` is contradicted by the SEGMENT flow-count formula it delegates to
[confirmed].**
`LSQv2_Block_Spec.md` §2.1 (l.109) declares `MaxFlowNum = VLEN/8` the "flow ceiling per uop"
and §2.6 (l.166–167) proves `PSQCredits ≥ MaxFlowNum` and `LRQSize ≥ MaxFlowNum` from it;
but §3.5(a) #1 (l.256) delegates `nsLsElem` to `VectorLSQ §2`, whose `SEGMENT(nf)` row
(`LSQv2_VectorLSQ_SubBlock_Spec.md:78`) is `(nf+1)·(VLEN/EEW)` — up to **8·MaxFlowNum**. At
parity (VLEN=128, EEW=8, nf=7) a segment uop has `nsLsElem = 128`, which overflows the declared
`NsLsElemW = 5 bits` (l.110) and `ElemIdxW = 4 bits` (l.111); and the §2.6 bounds are simply
false for segment uops. The plan-set's own **B-2** ("SEGMENT flowNum … still live and illegal —
H2 accepted, **unapplied**", plan-set §3.3/§5) is exactly this and was **not applied**.
*Impact:* silent under-sizing of `NsLsElemW`/`ElemIdxW`/`PSQCredits`/`LRQSize` for every
segment store. *Fix:* apply B-2 (either `field_idx`-split segments so each uop's count ≤
MaxFlowNum, or widen the widths/bounds explicitly).

**H2 — the AMO-DRAIN gate appears to deadlock: `amo_old_value` can never fire
[design-level; needs author confirmation].**
Chain assembled from three specs: the AMO SQ-half cflow drains only when `allocated ∧ canWB ∧
(allValid ∨ has_exception ∨ sc_failed)` (`LSQv2_PhysicalStoreQueue:133`); its `dataValid` comes
only from the RMW `write_data` (`:111`, C-3); the RMW fires from `amo_old_value`
(`LSQv2_StoreUnit:129`), which fires only when the **load** half completes; the load half is
held by `C_ST` until `drain_frontier ≥ sq_snap` (`LSQv2_LoadUnit:140,195`) — i.e. until the SQ
half drains; and `executed` (= "the RMW landed") is the R1 retire gate
(`LSQv2_VirtualStoreQueue:73,95`). If read literally this is a cycle: drain ⇐ RMW ⇐ load
completion ⇐ drain. The ADR's own "C-4 closed by construction" (ADR 0043 §10) is defeated by
its own AMO-DRAIN (§10). *Impact:* if real, every AMO hangs. *Note:* the intended escape is
almost certainly that `C_ST`'s `drain_frontier` advances past the AMO's SQ half because that
half is **younger** than the load half's `sq_snap` (dispatch order: the SQ half is allocated
first, so a *later* `sq_snap`), or that `allValid` is satisfied by the RMW-independent
`addrValid` — but **no spec states this**, and the two "provably empty" precondition claims
(§3-M9) are asserted, not proven. *Action:* the architect must confirm the break in the cycle
and the specs must state the precondition explicitly.

**H3 — the VSQ entry is freed at retire, contradicting ADR §2a and the PSQ's own free
condition [confirmed].**
`LSQv2_VirtualStoreQueue:94` (R1 walk) says "Clear `allocated`, advance `state_deq_ptr` past
each retired entry". But ADR 0043 §2a (l.33) and `LSQv2_PhysicalStoreQueue:142` say a VSQ entry
"is fully drained when its whole link list is drained AND freed AND its ORB residency is
empty". *Impact:* a retired-but-undrained (or Nacked/stale/ORB-resident) uop's VSQ slot and its
`sq_snap` age-key alias a newly dispatched uop, and `vsq_free` over-reports. The retirement gate
and the free condition are two different conditions; the spec conflates them.

**H4 — `uops[]` is keyed on `rob_idx` under a false uniqueness claim [confirmed].**
`LSQv2_VectorLSQ:27` — "`uops[]` keyed by `rob_idx` … **unique per in-flight uop by ROB
construction**", and `:67/:88` use `uops[rob_idx]`. This contradicts D-1=B (`Block:34`, and
`VirtualLoadQueue:15`, `VirtualStoreQueue:70`: all uops of one instruction share ONE `rob_idx`).
This is the plan-set's own **B-1** ("UNSOUND KEY"; two store uops collide in a shared
`delivered` bitmap), which the audit did **not** record as closed or open. The store-side fix
is visible (VSQ carries `uop_idx`, `VectorLSQ:67` keys stores on `entry_id`), but the load side
has no analog: two load uops of one instruction share `rob_idx` and would share `uops[rob_idx]`.

**H5 — `vstd[uop]`'s key `uop_id` is undefined, and non-unique under D-1=B [confirmed].**
`LSQv2_StoreUnit:54` carries `(tid, uop_id, vs_value[VLEN])`; `:89/:147` latch `vstd[u] =
{uop_id, …, delivered-cflow bitmap}`. `uop_id`'s space is named nowhere; the VSQ's own field is
`uop_idx` (`VirtualStoreQueue:70`) — three spellings (`uopIdx` Block:243, `uop_idx` VSQ:70,
`uop_id` StoreUnit:89). Under D-1=B `rob_idx` is not unique, so two store uops of one instruction
collide in `vstd[*].delivered`, against the once-per-cflow `write_data` assert
(`StoreUnit:149`, `PhysicalStoreQueue:111`). This is B-1 again, unflagged.

**H6 — `sq_phys_idx` names two different key spaces [confirmed].**
`LSQv2_StoreUnit:29/:92/:129` — `sc_rec`/`amo_rec`/the Q-5′ table's `sq_phys_idx` are keyed on
the **VSQ id**; `LSQv2_PhysicalStoreQueue:32/:225` — "`sq_phys_idx` names the allocated entry —
**PSQ slot or ORB slot**". `LoadUnit:195` routes `amo_old_value(sq_phys_idx, …)` through the
dispatch-latched Q-5′ table, which (pre-STA) can only hold the VSQ id — so the PSQ reading makes
the argument unallocated. [g-14] flags the re-key but leaves the contradicting PSQ sentence
normative, and the two files' [g-14] entries each address only their own half. **Same class as
the cross-cutting auditor's #1.**

**H7 — the PSQ credit counter has two owners and two decrementers [confirmed].**
`LSQv2_PhysicalStoreQueue:38/:69/:103` owns `free_credits` (`init = PSQSize + ORBSize`,
decremented by `reserve_credits` "called by Dispatch router (W1)"), while
`LSQv2_LSQParentCL:81` owns `state_psq_credits` and `LQSupport:38` says the counter "is the
parent's admission counter". The parent's W1 row names no PSQ call, so each side thinks the
other's mechanism is the one. Cancels are likewise incremented by both (parent §3.2 row 3
"`state_psq_credits += …`" and PSQ §3.7 "free its credit"). *Impact:* double-count on
admission and on cancel.

**H8 — `visibility_frontier` is published with no consumer [confirmed].**
`LSQv2_LSQParentCL:133` publishes it for "load completion gate (I18)", but no completion gate,
port, or read site exists in any spec (main-agent grep: `visibility` appears on the load side
only as a mention; no `LoadUnit`/`LRQ`/`MergeBuffer` gate consumes it). I18 (`Block:69`) is
declared "the **sole correctness pillar**" of the ORB's full bidirectional swap — so the pillar
is published-and-unconsumed. The nearest load-side mechanism is `C_RAW`/`C_ST`, which are
keyed on the **other** frontiers. *Impact:* the swap's correctness argument has no implementable
home.

**H9 — LRQ entry allocation timing is stated incompatibly three ways, and scalar loads are not
generation-gated [confirmed].**
`LSQv2_LoadUnit:116` (§3.1a #3) — "Each generated cflow allocates its LRQ entry **AT
GENERATION** (scalar loads are uniform — the scalar s0 accept IS a 1-flow cflow generation)";
`LSQv2_LoadUnit:75` — the LRQ `enqueue` port fires "s3 — **exactly once per replaying pass**";
`LSQv2_LoadQueueReplay:94` (§3.1 #1) — generation allocates a FreeList slot in `enqueue`, with
"FreeList empty at s3 ⇒ **protocol bug — hard raise**". Relatedly, ADR §6a rules "LRQ-full
stalls cflow generation at the source … scalar loads are uniform", but `LSQv2_LoadUnit:49`
gates only the *vector* source against LRQ `free_count` (`:88`), not the scalar source
(`:50` row 4). *Impact:* a legal non-replaying scalar load has no writer of its LRQ entry, or
the hard raise is reachable on a legal stream.

**H10 — the `write_addr` per-cycle slot bound is smaller than a uop's cflow count [confirmed].**
`LSQv2_PhysicalStoreQueue:39` bounds `write_addr`'s `slots` at `storeAddrPorts +
VStoreAddrPorts` (= 3), but `psLsElem = |slots|` is the cflow count, and Block §2.1 gives
`MaxFlowNum = 16` at VLEN=128 (and up to 128 for segments — see H1). `RAW:37`'s
`store_addr_writeback` bound (`≤ storeAddrPorts` = 2) has the same shape. *Impact:* a maximal
vector store uop cannot deliver its cflow set in one call; `psLsElem ≤ nsLsElem` is
unimplementable at the declared bound.

**H11 — LQSupport carries a live `ByteMaskW` key, which Block struck as superseded
[confirmed; a genuine sweep miss].**
`LSQv2_LQSupport:56` — `| write / read | as 1.2 | key = ByteMaskW-bit byte mask |`. Block §2.1
(l.115) strikes `ByteMaskW` ("SUPERSEDED (ADR 0043 §4)") and every other file re-keyed its mask
to `byte_present`/`BytePresentW`. `ByteMaskW` is **not on the consolidated sweep's term list**,
so the miss is invisible to the sweep claim. LQSupport is a Lane-A file.

**H12 — RAW's intra-uop registration criterion is stated three incompatible ways
[confirmed; Lane-A file].**
`LSQv2_LoadQueueRAW:79` ("a cflow whose own uop's VSQ id equals an older-store candidate's VSQ
id is not an at-risk pair"), `:97` (`entries[i].vsq_ref ≠ S.vsq_id`), and `:66` (`vsq_ref` =
the cflow's own uop's VSQ id when the load is an AMO/SC LQ half — `None` otherwise). At
registration time no candidate store exists, so `:79`'s test has no operand; and a **load uop has
no VSQ id of its own** (only AMO/SC LQ halves do), so [g-9]'s `vsq_ref` is undefined for
ordinary loads. The audit row D-2 claimed I16 was added at the registration site; it is stated
but not consistently operable. RAW's own new test `test_intra_uop_guard.py` cannot be written
unambiguously.

**H13 — the MergeBuffer cflow-return-beat interface cannot express a bank-conflict-split cflow
[confirmed; new from the Vector auditor].**
ADR §1's bank geometry makes a cflow's bytes non-contiguous ("up to one byte per dcache bank per
beat"; a bank conflict within a line SPLITS into a new cflow). But
`LSQv2_MergeBuffer:46` models a beat as `(mb_index, rob_idx, elem_idx_inside_vd, mask, data)`
and §3.1 #2 (`:80`) writes "at `elem_idx_inside_vd` over the beat's own byte range … flow size =
`EEW/8`" — i.e. **one contiguous range at a single element index**. `LSQv2_LoadUnit:79` instead
sends "`(mb_index, rob_idx, byte-key set from the reverse bank map, data)`". *Impact:* a
bank-conflict-split cflow's bytes sit at unrelated element offsets; the MB interface as written
cannot carry them, and `elem_valid[e] = elem_idx_inside_vd/(EEW/8)` mis-sets the bits for such
beats. The two files disagree on the payload shape (single key vs byte-key set).

### MEDIUM

**M1 — the load-commit R1–R3 mirror has no faithful Block home [confirmed].**
`LSQv2_Block_Spec:380` attributes the load-free/“hold-open” behavior to `commit_loads`, but the
owning spec (`LSQv2_VirtualLoadQueue:110`) says `commit_loads` "has **no** freeing effect" (free
is completion-driven). ADR §6a ("Load commit mirrors R1–R3: per-uop MergeBuffer writeback at the
ROB head; parked/failing uops hold the entry open") is stated correctly in VLQ/MergeBuffer, but
Block §6.1 points the reader at a port that frees nothing.

**M2 — the cflow-formation owner is tri-sited and Block §4 carries the wrong attribution
[confirmed; the audit's g-15 understates it].**
`Block:309` (§4 row 13) assigns "Vector-STA/LDU cflow computation (line-membership coalescing,
bank-conflict splits) … `psLsElem` release" to **VectorLSQ**; `VectorLSQ:12/:140` explicitly
disclaims it ("cflow formation is **not here**"); `StoreUnit:110–112` (§3.1a) and
`LoadUnit:112` (§3.1a) actually implement it. The audit calls this "wording; substance agrees" —
but the file **assigned the mechanism does not have it**. The Block file is the "vocabulary
authority", so this attribution is load-bearing.

**M3 — `resolved_addr` omits the VA the re-translate path requires [confirmed].**
`LSQv2_LoadQueueReplay:77` defines the field as "line PA + bank map"; `:127` (§3.6) requires
re-translating "from `resolved_addr`'s **vaddr**". No field carries the VA, and the VA is the one
operand a replayed cflow may never re-read (ADR §1). [g-L12] covers only the element→byte-key
question, not this. *Impact:* the TLBI-re-translate path is unimplementable as written.

**M4 — `tlb_walk_done` has no producer rule [confirmed].**
`LSQv2_LSQParentCL:135` publishes it as "an epoch/event pulse" but no rule states what event
produces the pulse, how a *pulse* carries an epoch, or how it is consumed (Q30's machinery
exists only in CONTEXT.md). LRQ §3.6 (`:127`) consumes it to re-arm stale re-translation.

**M5 — `sq_empty` is an orphan input [confirmed].**
Consumed as a wake disjunct in three LRQ causes (`C_FF`/`C_MA`/`C_ST`, `:102/:104/:105`), but
absent from LRQ §1.2's read table, not published by the parent, and not derivable — yet the
consolidated claims it "closes the F-7 residuals".

**M6 — the age matrix has no state home [confirmed].**
`LSQv2_PhysicalStoreQueue:163`'s state list has no `age_matrix`, though §3.3 (`:115`) and §3.8
(`:164`) consume it; `VSQ:52` exports `age_matrix(a,b)`; `LQSupport:110` assigns it to "the PSQ
spec's". Audit row P5 claimed a PSQ `age_matrix` export — it holds no such field.

**M7 — `C_SMF`'s "wake on promote-or-drain" half is unhomed [confirmed].**
ADR §4 rules the `C_SMF` wake as **promote-or-drain**; `LSQv2_PhysicalStoreQueue:121` and
`LoadQueueReplay`'s `C_SMF` row state only the **drain** key. The promoted (ORB→PSQ) case has
no stated wake producer.

**M8 — the entry-driven re-translation has no port [confirmed].**
PSQ §3.9 (`:168`) re-issues `translate_req` and matches "ADR 0022 tag + epoch", but §1.1/§1.3
have no such port and §1.3 names it as an output only; StoreUnit also claims `translate_req` as
its own output. No parent W-row exists. (The same gap applies to ORB entries.)

**M9 — the AMO-DRAIN forward-window-empty proof is asserted, never proven [confirmed].**
Block §6.3, `LoadUnit:195`, `StoreUnit:129` all state "the forward window is provably empty" and
"the intra-uop guard + empty window covers C-1's forwarding half", but no spec states the two
preconditions: (a) `drain_frontier ≥ sq_snap` ⇒ no PSQ entry with `vsq_id ≤ sq_snap` is a
forwarding candidate; (b) the AMO's own SQ half is excluded by `sq_snap`/`vsq_ref`, not by a
"self-skip field". Both are necessary; neither is stated. (Feeds H2.)

**M10 — `aq_class` and `barrier` have no producer on any port [confirmed].**
`LoadUnit:58` receives `aq_class` as an `execute_load` input; ADR says it is "marked at dispatch
from the frozen `is_atomic`" — but the frozen `insert_load` port carries `is_atomic` on the
**dispatch** call while the `aq_class` bit must reach the **execute** call and no carrier is
named. Likewise `StoreUnit:108` short-circuits "a barrier-flagged pass" but `execute_store_addr`
(`:52`) carries no `barrier`/`is_fence_store`. Unflagged (not in the gap list).

**M11 — a live superseded-term use: parent routes to PSQ `sc_released` [confirmed].**
`LSQv2_LSQParentCL:121` — "on the SC branch, to PSQ `sc_released` (**sole setter, v1 rule**)".
`LSQv2_PhysicalStoreQueue:97/:213/:223` struck `sc_released` ("superseded by R1's executed-gate
— C-4"). This directly contradicts the consolidated's "no live normative uses found".

**M12 — `st_addr_ready_ptr` / `st_addr_ready_vec` live in StoreSetCL [confirmed].**
`LSQv2_StoreSetCL:119` (§3.5, normative) uses the pre-publication-table pointer name
`st_addr_ready_ptr` and "drops the `st_addr_ready_vec` disjunct"; every other file re-keyed to
`st_addr_ready_frontier`. Audit row E-1 did not claim this line.

**M13 — "outside the keep-window" is undefined [confirmed].**
`LSQv2_LSQParentCL:107` clears fields "outside the keep-window" — v1 positional/pos-stack
language, undefined in v2 (no position identity). Blocks the squash implementation.

**M14 — the data-only ORB entry's free condition is unstated [confirmed].**
PSQ §3.2/§3.6 (`:111/:148`) temp-store early STD data in an ORB data-only entry and read it out
at STA, but nothing releases the entry if STA never computes cflows for it. Each STD-before-STA
uop could leak an ORB slot + credits. Unflagged.

**M15 — segment (nf=0) cflow unit still merges fields [confirmed].**
`VectorLSQ:78` uses `(nf+1)·(VLEN/EEW)` for all nf; at nf=0 this is a segment-of-1, but
`Block:256` says `nsLsElem == flowNum` and `Block:33` says cflow = "ALL active element bytes …
in ONE line" (implying per-element units). So for nf=0 the reserved unit (1 per element) and the
cflow's actual byte extent (nf+1 elements merged) disagree. This is the ADR's own residual and
is **unflagged** (B-2 covers "unapplied", not this). *Needs the architect's ruling.*

**M16 — the MergeBuffer's W5 completion-mark payload omits the `lq_idx` the VLQ requires, and
the consolidated falsely certifies it fixed [confirmed; new from the Vector auditor].**
`LSQv2_MergeBuffer:55` declares the W5 edge as `(tid, rob_idx)`; `LSQv2_VirtualLoadQueue:34`
requires `mark_committed(tid, marks: [(lq_idx, rob_idx)])`. The consolidated record's item 3
claims "VLQ, parent W5, and MergeBuffer §1.2 all updated consistently … verified fixed by V's
pass" — **but MB §1.2 was not updated** (MB §2 holds `entry_id` = the VLQ entry, so the datum
exists; only the declared payload is wrong). The W5 edge is non-wireable as specified.

**M17 — `vec_exec_context` has three claimed producers [confirmed; new from the Vector
auditor].** `LSQv2_VectorLSQ:55`/§3.2 #1 fires it; `LSQv2_LSQParentCL:51` (W2a) fires it from the
Issue router; `LSQv2_LoadUnit:59` says it "rides" `execute_vec_load`. The B-4 deadlock fix's
firing edge is unattributed — one implementer might wire it twice.

**M18 — the vector execute ports carry no per-uop selector [confirmed; new from the Vector
auditor].** `execute_vec_load`/`execute_vec_store` (`VectorLSQ:46/:47`, parent W2) carry
`(tid, rob_idx, …)` only. Under D-1=B every sibling uop shares `rob_idx`, so `sta_issued`
marking and the `mb_index` join cannot address a specific uop mid-instruction. (The scalar twin
`execute_load` carries `lq_idx` — `LoadUnit:58`.) This is the genuine residual behind g-V5, which
instead flags the *operand* transport — which is actually wired (parent W2, LoadUnit §1.1,
StoreUnit §1.1) — so g-V5 is **misdirected** (VectorLSQ §8 #5 flags as un-wired a mechanism the
parent/L specs fully specify).

**M19 — set-coherence items** — see §5 for the audit-record and §6 for gap-list integrity (also
MEDIUM).

**M20 — `flow_fault` survives as live vocabulary after the commit restyled the beat
[confirmed; new from the Vector auditor].** `LSQv2_MergeBuffer:101` keeps `flow_fault` as the
§3.4 heading (and MB §1.0 l.18), and `LSQv2_LoadUnit:80` ships a live signal named "vector
`flow_fault`", while `MergeBuffer:157` strikes "`flow_data`/`flow_fault` per-flow arrival
semantics" and MB §1.1/§7 restyle it "cflow return fault". The term is not on the consolidated
straggler list. (Low-severity: it is a naming straggler, not a live pre-ADR mechanism.)

**M21 — `cbo_blocked` is unreachable in the PSQ [confirmed; new from the Store auditor].**
`LSQv2_PhysicalStoreQueue:107` (§3.1) says clean/flush/inval CBOs are "a forward/RAW candidate by
the uniform key"; but §3.3's candidate predicate (`:115`) excludes `¬cbo(clean/flush/inval)`, and
§3.3 rule 2 (`:122`) fires `cbo_blocked` only for a non-zero CBO. A younger load therefore either
reads the line after the CMO (`hit`/`miss`) or must take an unreachable branch; the test
obligation (`:199`, `test_forwarding.py`) asserts a behaviour the filter forbids.

**M22 — the StoreUnit cannot honour the "RAW at PSQ promotion" deferral [confirmed; new from
the Store auditor].** `LSQv2_StoreUnit:67` fires `store_addr_writeback` at "STA s1 (at PSQ
promotion for ORB-routed cflows — PSQ §3.6)", but the `write_addr` call returns the allocated
ids in the same call (`PSQ:39`) and the StoreUnit cannot know at s1 whether its cflow landed in
the PSQ or the ORB, so it cannot decide whether to fire now or defer. (This is the same
promotion-visibility seam as M7.)

### LOW

- **L1** — Dangling cross-ref: `Block §6a` in `LoadUnit:25/:50/:117`, `VirtualLoadQueue:34/:86`
  (the Block spec has no §6a; intended §6.4/§6.4a). Valid `Block §6.4a` exists (3 files).
- **L2** — Block header lists **10 dead ADR links** (`adr/0005-split-access-tlb.md`,
  `0010-commit-pop-by-position.md`, `0017-storeset-training.md`, `0022-tag-encoding.md`,
  `0024-lsq-refactor.md`, `0027-sta-std-split.md`, `0035-lfst-lifetime.md`,
  `0039-fault-descriptors.md`, `0041-sq-barrier-placeholders.md`, `0042-sre-epochs.md`) — the
  real files use different slugs. **Pre-existing** (the commit edited that line but left them),
  and every other LSQv2 file has 0 dead links.
- **L3** — `uopNum`/`uopNum_max` (the sizing basis for `VStdEntries`/`VecUopEntries`/
  `MergeBufferSize ≥ 8`) is defined in no `LSQv2_*` file; `vl_eff`, `sc_rec` used in Block
  without definition.
- **L4** — `LqIdxW` (VLQ) vs `LQIdxW` (Block/LoadUnit) spelling split; `bank map` vs `bank_map`.
- **L5** — `record frees at loop-end ∧ all-STA-acked` (`Block:132`, `:405`) uses the retired
  "flow loop"; flagged [g-V2].
- **L6** — CONTEXT.md lacks dedicated term records for the coined names `BankAddrW`,
  `BytePresentW`, `VStdEntries`, `VecUopEntries`, `NSQSize`, `FlowIssueRate` (6 of ~14 coined
  symbols are absent; the ADR says terms are "recorded in CONTEXT.md").- **L7** — `ElemIdxW` declared but never consumed; `VsIdxW`/`PsIdxW`/`OrbIdxW` defined locally
  in specs contrary to Block §2's "no local constant" preamble.
- **L8** — `Block:213` still lists "ADR 0041 barrier placeholders" under "Frozens inherited
  verbatim" while `Block:412` supersedes ADR 0041 for placeholders — a same-file contradiction.
- **L9** — Whole-chunk test file naming cites the retired "two-fragment splice" in one place
  (`MergeBuffer:149` still references slice arrival, which is correct; the retired-splice
  language survives only as a strike — OK).
- **L10** — `VectorLSQ:45`'s `accept_vec_uop` bound "≤ `VLoadPorts`**+1** / cycle" is a local
  arithmetic on a Block parameter (I2 tension).

---

## 4. Supersession (retraction) integrity

**Verified clean (no live normative use) in:** Block, VLQ, LRQ, LoadUnit, RAR, VSQ, PSQ,
StoreUnit, VectorLSQ, MergeBuffer, TestbenchInjection — every retired term is a strike-through,
a `SUPERSEDED` note, a definition-by-repurposing, or the frozen v1 `insert_store` arg
(`is_fence_store`).

**Live normative uses found (contradicting the sweep claim):**
- `sc_released` — `LSQv2_LSQParentCL:121` (see M11);
- `st_addr_ready_ptr` / `st_addr_ready_vec` — `LSQv2_StoreSetCL:119` (see M12);
- `ByteMaskW` — `LSQv2_LQSupport:56` (see H11; term not on the sweep's list).

**Corrected auditor overstatements:** `vec_replay`/`vecReplay` (`Block:304`,
`VectorLSQ:10/:25/:160`) is **not** a superseded-term live use — it is a carried V15 identity
(the pre-commit "vec_replay fields" that the LRQ replaced were its *fields*, not the identity).
The load auditor flagged it as live; it is not.

---

## 5. Audit-record integrity

**Row counts — exact (main-agent verified):** Block 54, S 49, L 38, V 33, P 46 = **220**, as
claimed. CRLF = 0 on all 15 files, as claimed. The CRLF and row-count claims hold.

**Claims that do NOT hold:**
1. **"Cross-consistency sweep clean" is false** — H6/H7/H2/M2/M11/M12 are live cross-file
   contradictions the sweep certified clean.
2. **"No live normative uses found" for the swept terms is false** — `sc_released`,
   `st_addr_ready_ptr`/`_vec`, and the un-listed `ByteMaskW` are live (see §4).
3. **Audit rows claiming edits that do not exist:**
   - **Block row 24** ("§7 updated" for vector-LFST): `LSQv2_Block_Spec.md` §7 has **zero**
     occurrences of `LFST`.
   - **Block row 10** ("§0 + §6.1 re-keyed" to the uniform line+bitmap key): §0 states no
     forwarding key (only §2.2's organization cell); §6.1 step 4 self-references a non-existent
     §0 statement.
   - **S row P5** ("`age_matrix` export"): the PSQ exports/owns no `age_matrix` (M6).
   - **S row P17** (`is_cbo` superseded): `is_cbo` appears neither live nor in a struck list.
   - **S row P13** ("VSQ free condition exported"): present-but-unconsumed, and the VSQ's actual
     retire-time free is **present-but-unclaimed** (H3).
4. **Ledger miscounts in the audit tables:** the consolidated labels family S "22 / 15 / 12 / —",
   but the S table contains 3 rows classed ALIGNED (`P22`, `V4`, `S17`) and the split does not
   correspond to any single-label partition of the 49 rows. The Block column "19 / 21 / 12 / 4"
   sums to 56 for a 54-row table, and the V column "12 / 7 / 8 / 6" contradicts the V table's own
   classes (9 CONTRADICTS / 9 MISSING / 8 SUPERSEDED / 6 ALIGNED). The **row** counts
   (54/49/38/33/46 → 220) are correct; only the class columns are wrong.
5. **Consolidated item 3 ("VLQ, parent W5, MergeBuffer §1.2 all updated consistently … verified
   fixed") is false** — MB §1.2's W5 payload was not updated (M16).
6. **The 33-row V table is not a complete edit census** — no V row covers B-1 (the `rob_idx`
   key, H4) or B-2 (the SEGMENT count, H2/H1), and TestbenchInjection has ≥6 edits no row
   covers; several `§0`-row claims point only at the header "Decisions carried" bullet.
7. **Overstated framing:** g-15 is presented as "substance agrees; wording differs" — it is
   stronger: the file assigned the mechanism (`Block:309`) **disclaims** it (M2).

**Verified accurate (spot-checks):** Block rows 10 (BytePresentW/`C_SMF` two-cflow obligation),
14 (VLQ per-uop), 17 (`st_data_ready_vec` retirement), 21 (R1/R2/R3), 39 (credit-metering
constraints), 45 (`retire_pos` advisory), 49 (I19); S rows P4 (`vec_inactive` deletion), P13
(drain/K-beats), P14 (`set_can_wb` sole setter), P20 (frontier facts); L rows 2/10/13/24/25;
V rows M1/M4/M5; P rows A-11/F-3. All matched file text.

---

## 6. Gap-list integrity

**The consolidated gap index has 28 rows, not the claimed 29** (main-agent count). **g-8 is
absent with no tombstone** in the consolidated (only two wave-1 audit asides mention it). The
commit message's "g-1..g-15" therefore promises an ID that does not exist.

**Per-file gap-tag inventory (main-agent):** g-1..g-7, g-9..g-15 are each tagged in ≥1 spec.
*Correction to the cross-cutting auditor:* **g-13 is tagged** (`VSQ:183`) and **g-15 is tagged**
(`StoreUnit:235`) — the claim "never tagged in any spec" is wrong. The only untagged IDs in
their *expected* files are g-13 in the PSQ/StoreUnit (which address it by name without the tag)
and g-15 in the Block (the file with the wrong attribution does not flag itself — M2).

**Gaps NOT on the list (main-agent + auditors):**
- **H1/H4/H5/H6** (SEGMENT count, `uops[]`/`vstd[]` keys, `sq_phys_idx`) — the plan-set's own
  B-1/B-2, absent from the 29;
- **M10** (`aq_class`/`barrier` producer), **M14** (data-only ORB free), **M15** (nf=0 unit),
  **H8** (visibility consumer), **M11/M12** (live superseded uses), **H9** (LRQ allocation
  timing) — none indexed;
- The LRQ's **missing spec home** — not recorded.

**Gaps that ARE indexed and genuinely ADR-silent (verified):** g-1 (`FlowIssueRate`),
g-2 (`ORBSize`), g-3 (`NSQSize`), g-4 (VLEN tiers), g-5 (beat width), g-6 (UQ high-side
memoryType), g-7 (`bc_free_sq_entries`), g-9 (CSR name), g-10 (`barrier_processed` setter),
g-V1..V9, g-L11 (C_FF wake), g-L12 (LRQ fields), g-P1 (ORB primitive), g-P2 (F-32 rename —
present as `StoreSetCL:147/:179` and indexed), g-P3 (age-matrix home — but M6 shows the home is
asserted and empty).

**Headline-gap assessment:**
- **g-5 (cflow beat width vs the frozen 64-bit `StoreToDCacheReq.data`) is a blocking design
  hole, not an unfilled parameter.** ADR §1 rules "one dcache beat per cflow" with a VLEN-sized
  buffer; at VLEN=128 a beat needs 16 B — 2× the frozen width, 8× at VLEN=512. Both escapes
  break a ruled item (widen the "frozen" port / split into `VLENB/8` beats contradicting
  "one beat per cflow"). Framing it as a payload-width question understates it.
- **g-12's cross-line high side** (one forwarding key + one RAW slot on the low line, yet both
  lines drain) is a **correctness** question (whether drain-only ordering is sound), not a
  parameter.

---

## 7. Recommended actions (gate plan)

**Gate A — must-fix before any implementation (correctness-relevant):**
1. Resolve H2 (AMO-DRAIN cycle) and M9 — state the RMW/`drain_frontier` precondition explicitly;
   this is an architect ruling.
2. H3 — one stated owner for the VSQ free condition (R1 retire vs drained ∧ freed ∧ ORB-empty).
3. H1 — apply plan B-2 (SEGMENT count) and re-derive `NsLsElemW`/`ElemIdxW`/`PSQCredits`/
   `LRQSize` bounds; M15 (nf=0) ruling.
4. H4/H5/H6 — one key space for `uops[]`/`vstd[]`/`sq_phys_idx`; define `uop_id` (or key on the
   VSQ `uop_idx`/`entry_id`).
5. H8 — name the consumer/port for `visibility_frontier` (or re-derive the load-side rule).
6. H9 — one LRQ allocation-timing statement; gate the scalar source (ADR §6a).
7. H7 — one credit-counter owner (parent); remove the duplicate `reserve_credits`/`free_credits`.
8. H11/H12 — LQSupport `ByteMaskW` → `byte_present`; RAW's registration criterion made operable.

**Gate B — must-fix before the set is "self-contained":**
M2 (Block §4 attribution), M3 (`resolved_addr` + VA), M4 (`tlb_walk_done` producer), M5
(`sq_empty`), M6 (age-matrix home), M7 (`C_SMF` promote), M8 (re-translate port), M10
(`aq_class`/`barrier` producer), M11/M12 (live terms), M13 (keep-window), M14 (data-only ORB);
L1–L7.

**Gate C — record/bookkeeping:** update ADR 0043's stale Status line (it says "Q1–Q37 … spec
edits not yet applied" while the edits are applied and the rulings ran to Q40); mark ADR 0041
and 0042 superseded-by-0043; fix the plan-set's "DRAFT — awaiting grill" Status; re-emit the
consolidated gap index as **28** rows with an explicit g-8 tombstone; reclassify the family-S
ledger; correct or annotate the audit rows in §5; add the coined terms to CONTEXT.md.

**Batch-1 note:** Lane-A (LQSupport/VLQ/RAR/RAW) is **not** clean — LQSupport (H11) and RAW
(H12) need Gate-A fixes; VLQ and RAR are clean.

---

## 8. Appendix — per-file verdicts

| File | Verdict |
|---|---|
| `LSQv2_Block_Spec.md` | FAITHFUL-WITH-GAPS (H1, M1, M2, H4-source, L1–L4) |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | DIVERGENT (H2, H3-consumer, H6, H7, H10, M6, M7, M8, M14) |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H3, H5-source) |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H2, H5, H6, M10) |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (M1-consumer, L1) |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H9, M3, M5, M9, M10, L1) |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H9, M3, M5, M7) |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | FAITHFUL |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H12, H10) |
| `LSQv2_LQSupport_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H11, g-P1, M6) |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H7, H8, M4, M5, M11, M13) |
| `LSQv2_VectorLSQ_SubBlock_Spec.md` | DIVERGENT (H1-source, H4, M2, M15, M17, M18) |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (H13, M16, M20, g-V6..V9 flagged) |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | FAITHFUL-WITH-GAPS (M12, g-P2) |
| `LSQv2_TestbenchInjection_Spec.md` | FAITHFUL (B-15 landed: `vl` dropped; B-14/B-16 also landed) |

**ADR 0043 clauses with the strongest faithfulness:** §2 free-list + credits + STA release,
§2a drain order, §5 ORB/swap/reader-guard (nine sites), §6 NSQ (six rules), §7/§7a single
address + naming, §8 R1/R2/R3 + STD routing, §9 vector LFST, §10 placeholders + VSQ-id
frontiers + C-6/C-7/C-8/C-9/C-10/C-11/C-12, §11 TLBI stale + CBO + admission + credit sizing.
**Clauses with weak/absent homes:** §1 decode-split `uopNum` (undefined), §1 B-6 operand set
(present), §4 `C_SMF` promote (M7), §6a LRQ allocation timing (H9) + load-commit mirror (M1).

---

*Reviewer's note: this review was assembled from six independent read-only clause audits (Block,
S, L, V, P families + a whole-set cross-cutting pass — all 15 files covered) plus a main-agent
verification pass; where an auditor's finding was overstated it is corrected above and marked
(e.g. `vec_replay` is not a live superseded-term use; g-13/g-15 **are** tagged in the specs;
RAMSize does not exist). The high-severity findings H1–H13 were each re-confirmed against the
raw files by the main agent. H2 is a reasoning-chain finding that requires the architect's
confirmation before it is treated as a definite deadlock; H3's resolution direction (drained-
conditioned free) is clear but needs the two files reconciled.*

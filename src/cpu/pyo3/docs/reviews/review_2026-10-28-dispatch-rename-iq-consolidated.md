# Independent Consolidated Review — Dispatch / Rename / IQ (spec + CL)

> **Date:** 2026-10-28
> **Scope:** Dispatch, Rename (+ RenameMap, FreeList), IQ block specs and their CL implementations.
> **Independence:** This review was performed fresh from the specs, ADRs, and CL code only. No other
> reviewer's report in `docs/reviews/` was read. No tests were run (review-only task).
>
> **Sources reviewed:**
> Specs: `block_spec_cl/Dispatch_Block_Spec.md`, `Rename_Block_Spec.md`, `RenameMap_Block_Spec.md`,
> `IQ_Block_Spec.md`, `FreeList_Block_Spec.md`.
> ADRs (status headers + cited sections): o3_execute 0020/0027/0028/0033/0034/0042/0043,
> o3_control 0002/0003/0005/0006/0009.
> CL: `dispatch_cl.py`, `rename_cl.py`, `rename_map_cl.py`, `free_list_cl.py`, `iq_cl.py`,
> `int_iq_cl.py`, `mem_iq_cl.py` (plus targeted greps of `scoreboard_cl.py`, `commit_cl.py`,
> `backward_ctrl_ifc.py`, `float_iq_cl.py`/`branch_iq_cl.py` = thin subclasses).

---

## 0. Executive summary

| Question | Verdict |
|----------|---------|
| Spec consistent / clear / self-contained / coherent? | **No, not as a set.** Each spec is individually detailed, but the IQ spec's normative body implements a *superseded* architecture, the Dispatch spec contradicts both the IQ spec and the CL on the insert contract and the flow-control architecture, and the Rename/RenameMap pair carries stale seqnum/FreeList-checkpoint text that its own update notes contradict. A reader cannot derive "the design" from the specs without reconstructing it from ADR 0027/0033/0034/0041/0042/0043 §20. |
| Hardware friendly? | **Mixed.** The *live* (CL/ADR) design is largely HW-sane: bitvector consumer-mask wakeup (no dep-graph CAM), 5-cluster partitioning, batched insert, position-keyed checkpoints with bounded tag window. But: (a) the specs still advertise non-synthesizable structures as normative (variable-length consumer lists, seqnum CAM), (b) the CL select path is an O(N²)-ish full-table scan where the spec's ready-queue shape is the HW-cheaper one, (c) the stale-wakeup workaround (`producer_seqnums` per entry) is an expensive per-entry CAM born from an acknowledged ADR 0033 spec gap, (d) logic-level balance is acceptable but the Dispatch CL white-box capacity probe is not an RTL-convertible pattern. |
| Functionally correct? | **Mostly, with hardening evidence** (single-fire asserts, stale-wakeup filters, phys-reg conservation invariant, lost-wakeup fixes), **but one leak-prone abort path in Rename (C1) and one spec/CL contradiction on checkpoint capture timing (C4) need resolution.** Not test-verified in this review. |
| CL matches spec / spec missing function statements? | **CL does NOT match the specs' normative text for any of the three blocks.** The CL implements ADR 0027/0033/0034/0040/0041/0042/P1/P7/P8 designs that the specs never state (11 missing-function-statement groups, §4 M1–M11); conversely the specs state functions the CL does not implement (M8–M10). The specs are missing the *current* design; the CL is the de-facto spec. |

Severity counts: **HIGH ×6** (S1, S2, S3, M1, M2, C1), **MEDIUM ×12**, **LOW ×5**.

---

## 1. Spec quality — consistency, clarity, self-containment, coherence

### S1 (HIGH) — IQ spec normative body describes a superseded architecture
`IQ_Block_Spec.md` §3.1–§3.8, §4.1–§4.8, §5.2–§5.9 normative text and pseudo-code implement the
**pre-ADR-0020/0028/0033** model: per-slot `insert`/`insertNonSpec`/`insertBarrier` with `insert_ack`,
`wb_wake_seqnum` + shared seqnum CAM (§4.8), phys-reg-indexed `dependGraph` with consumer-chain walk
(§4.1, §5.3–§5.4), MemDepUnit child (§3.3, §4.10, §5.2 pseudo-code calls `memDepUnit[...].insert`),
unified `instList` + `fu_or_lsq_done_idx` release (§3.7, §5.9), `state_nonSpecInsts` dict (§4.5),
memory-replay lists (§4.7, §5.8). Every one of these is struck only by "Update (ADR …): …superseded"
callouts; the *live* design (ADR 0033 consumer-mask + counter wakeup, ADR 0034 SRE squash) has **no
consolidated normative statements** — it exists only in scattered notes (§2.3/§4.6/§6.1a and the
ADR 0033 citations). §6.1a's NACK-gated ReadOperand references `pending_src_count` restore,
`acked_mask`, and re-issue rules "ADR 0033 §12–14" that **no section of the spec defines**.
Consequences: not self-contained; a new implementer following the pseudo-code would build the dead
model; internal coherence is only recoverable by reading the ADR chain in order.

### S2 (HIGH) — Insert-path contract contradiction: Dispatch spec vs IQ spec
- Dispatch spec §1.2 (ruling note): `iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]`, **batched,
  one call per non-empty cluster**, `rdy()` true iff the cluster has ≥ `len(reqs)` free slots counting
  pending inserts, **all-or-nothing** ("Dispatch blocks and retries the same batch next cycle").
- IQ spec §3.1: per-slot `insert`/`insertNonSpec`/`insertBarrier` CalleeIfcCLs with **per-slot
  `insert_ack` and partial accept** ("A cycle may accept a subset of MaxWidth slots…replayed next
  cycle"). The batched `iq_dispatch` appears only inside the §4.6 callout.
Both are presented as current. They cannot both be the interface. (The CL implements the batched
shape with *partial* fulfillment — a third variant, see C3.)
Also: `recordProducer` caller is contradictory — Dispatch spec §3.1 says "called by Dispatch on the
NOP/bypass path"; IQ spec §3.1 says "invoked by IEW…**not by Dispatch**". Dispatch spec's own note
flags this as an unresolved consistency item.

### S3 (HIGH) — Dispatch spec vs Dispatch CL: two different flow-control architectures
The Dispatch spec (§2.2, §3.2, §3.3, §5.2–§5.3, §6.1) specifies the gem5-faithful design: per-thread
**skid buffer** `(renameToIEWDelay+1)×renameWidth`, **5-state FSM** (Running/Blocked/Unblocking/
Squashing/Idle), peek-then-pop `dispatchOne` status enum, `block(tid)` with M4/H2 guards, M2
multi-cycle squash walk at `SquashWidth` entries/cycle with per-entry `bc_dispatched*` counting,
M3 `emptyRenameInsts`. The CL (`dispatch_cl.py`) has **no skid buffer** ("No skid buffer — Rename
backpressure via rdy()"), a **4-state FSM** (no Unblocking), a per-thread FIFO of `2×renameWidth`,
rdy()-level backpressure, and a P7-D4 position-keyed FIFO drain on squash. `ic_drain` was removed in
the CL (dead-interface sweep, 2026-10-01) while spec §1.4/§3.4 still specifies drain behavior.
`bc_dispatched`/`bc_dispatched_to_lq`/`bc_dispatched_to_sq` (spec §1.5, Rename §1.9 accounting) are
produced by nobody live (the Dispatch CL's `up_bc_contribute` emits only block/unblock).
One of the two documents must be rewritten; the spec's M1–M4/H1–H3/C1–C2 ruling labels currently
describe behavior the model does not have.

### S4 (MEDIUM) — Rename spec self-contradiction left in normative text (confidence signal)
§3.9 trigger 1 and §4.8 still gate the conditional-branch checkpoint on
`fe_branch_confidence_high[tid]`, while the in-place update note admits this contradicts §1.10
(per-instruction `dr_inst_branch_confidence_high` — "internal contradiction"). The normative text was
never corrected. Same stale table in RenameMap §2.4.

### S5 (MEDIUM) — RenameMap spec: seqnum and FreeList checkpoints still functional in normative text
ADR 0009 (**Status: Accepted — implemented 2026-09-25**) re-keys checkpoints to `(rob_idx, 2-bit gen)`
extended distance with "seqnum diagnostic only", and ADR 0006 removes FreeList checkpoints. Yet:
§2.3 `rmap_ckpt_seqnum` is "for CAM drive and verification"; §4.6 Phase 1 headline still reads
"Checkpoint restore (1 cycle, **atomic with FreeList**)" with step 2 "Restore FreeList state…
atomically" struck only by a note; §6.3 diagram keys the CAM on `ckpt_seqNum <= SQ`; §8 constraints 5
(checkpoint atomicity "of the speculative map **and FreeList state**") and 7 (invalidation keyed on
`ckpt_seqNum[m] > N.ckpt_seqNum`) remain seqnum/FreeList-keyed — while §4.6 step 4 says "The seqnum is
not used". A reader of §8 alone implements the wrong recovery.

### S6 (MEDIUM) — Checkpoint interface naming/optionality mismatches (Rename vs RenameMap)
Rename §1.3 lists `rmap_ckpt_save_id`; RenameMap §2.3 declares `rmap_ckpt_save_done_id`. Rename §1.3
marks the whole checkpoint group "(optional)" although ADR 0005 makes checkpoints **mandatory for
all ROB sizes** and Rename §3.9 says so. Rename §1.3 omits `rmap_ckpt_id`, `rmap_ckpt_restore_tid`,
and the per-slot `rmap_ckpt_seqnum/tid/valid` outputs that RenameMap §2.3 declares.

### S7 (MEDIUM) — Checkpoint-CAM ownership ambiguous
Rename §3.8 pseudo-code performs `ckpt_slot = CAM_lookup(tid, squash_seq_num)` **in Rename**; §3.9
says the CAM is inside RenameMap ("Rename calls `checkpoint_restore` and consumes the returned slot,
so the CAM and the map can never disagree") — yet the interface has Rename supplying
`rmap_ckpt_restore_id`. The CL resolves it (restore_id is a hint; RenameMap selects —
`rename_cl.py` P8 comment "the id is a hint only; RenameMap selects"), but the spec must state one
ownership model.

### S8 (LOW-MEDIUM) — Broken ADR links throughout
All spec links use `../changes/o3_execute/adr/…` / `../changes/o3_control/adr/…`; `docs/changes/` no
longer exists (renamed to `docs/superpowers/`). Every ADR link in the Dispatch and IQ spec headers
and inline citations is dead. (Cited `superpowers/…` paths verified: ADR 0028 Accepted, ADR 0033
Draft-but-integrated, ADR 0034, 0042 Accepted/implemented, 0043 Accepted.)

### S9 (LOW) — Signal-naming/production inconsistencies
- `ri_size` (Dispatch §1.1) is not produced by Rename §1.2 (`rename_to_iew` has only
  `ri_valid`/`ri_insts`; the CL bundles `ri_size` anyway).
- `inst.readySrcIdx[]` (Dispatch §3.1 pseudo-code) vs `ri_inst_src_ready` (Rename §1.2) naming.
- Dispatch §1.5 names `iew_block`/`iew_unblock`; Rename §1.9 (and the CL) use
  `bc_iew_block`/`bc_iew_unblock`. Dispatch M4 (assert only on Running/Idle→Blocked transition) vs
  CL level-assert of `bc_iew_block = fifo_full` every cycle — semantics differ.

### S10 (MEDIUM) — IQ spec keeps entire dead subsystems as normative structures
`state_nonSpecInsts` dict (§4.5), `state_instList`/replay lists (§4.7), seqnum CAM (§4.8), MemDepUnit
sub-components (§4.10), memory-replay §5.8 — all eliminated by ADR 0020/0028/0033 but still spec'd
as data structures with reset values (§8.4) and drain conditions (§8.3 references MDU
`isDrained()`). The drain-detection section is unusable against the live model.

### S11 (MEDIUM) — Rename capacity-check statements ungrounded
Rename §1.3 defines `rmap_can_rename_result` as "sufficient free registers exist for the **first
instruction**"; RenameMap §2.1/§4.5 define it as "every renameable class has ≥1 free register".
The per-instruction `renameMap.canRename(inst)` invoked in Rename §3.2's loop is **not defined
anywhere** in the RenameMap spec's interface or functionality sections. (The CL has `can_rename()`
in RenameMapCL but RenameCL never calls it — it renames optimistically and aborts on failure.)

### S12 (MEDIUM) — Specs are seqnum-keyed; the model is position-keyed
Rename §3.8 classifies Phase-2/Phase-3 walk ranges by `seqNum` (`ckpt_seqNum < seqNum <= SQ`);
Dispatch §3.3 drains by seqnum watermark; IQ §5.10 compares `inst.seqNum > squash_boundary[tid]`.
The CL (P7/P8/ADR 0042/ADR 0034) keys everything by ROB position/`alloc_no`/SRE position-domain
checks and explicitly **removed** the seqnum fallbacks by directive. ADR 0009 admits a "dual-key
transition until P7" — P7 has since landed in the CL; the specs were not migrated.

---

## 2. Hardware friendliness

### 2.1 What is good (live design)
- **Wakeup without CAM:** per-entry 64-bit `consumer_mask` producer→consumers wake bus +
  counter-based `pending_src_count` (ADR 0033) replaces both the phys-reg-indexed variable-length
  consumer lists (spec §4.1 — correctly denounced as "not synthesizable" in the ADR 0033 note) and
  the shared seqnum CAM (§4.8). Direct global-ID routing `cluster_base + local_idx` avoids
  associative lookup entirely.
- **Cluster partitioning:** 5 independent IQs with per-cluster issue width; no global `claimed[]`
  mask; cross-cluster traffic is a mask broadcast (5 × 64-bit + seqnum) — modest fanout.
- **Batched insert:** one `iq_dispatch` call per cluster per cycle; combinational free-slot scan maps
  to a free-bitmap + priority encoder. Store STA/STD decomposition (ADR 0027) keeps per-FU issue
  simple at the cost of 2 IQ slots per store (documented in CL; missing from spec, M3).
- **RenameMap:** per-class SRAM + bounded bypass buffer (depth formula given), bulk commit protocol
  with intra-call forwarding (O(commitWidth) mux chain), checkpoint tag window sized by construction
  assert (`NumCheckpoints × Interval < 4×M`). The extended-distance CAM is ~47 slots of
  subtract/compare + min-subject-to-constraint — moderate and bounded.
- **FreeList:** single-write net-count update (C1 fix), FIFO per class, G1 guard for zero regs.
- **Latency:** insert→select 1 cycle, wakeup→select-eligible 1 cycle (registered-select) —
  consistent between spec §6.3 and CL pending/commit layering. Back-to-back dependent issue ≈2
  cycles/hop both in spec and CL.

### 2.2 Concerns
- **H-a (MEDIUM, spec hazard):** the IQ spec's normative structures advertise non-synthesizable
  shapes (§4.1 variable-length consumer pool with `next` pointers; §4.8 associative seqnum CAM;
  §5.4 "walk the consumer chain" loops with `IQ_MAX_WAKEUP_FANOUT` deferral). If RTL derivation
  starts from §4/§5 normative text it inherits the wrong micro-architecture. The HW-friendly shape
  lives in the ADRs/CL, not the spec.
- **H-b (MEDIUM):** CL select (`int_iq_cl.up_process`) is a full-table scan: per issue round an
  O(N) candidate scan plus an O(N) `is_oldest` age-matrix check, plus an O(N) branch-serialization
  scan — O(IssueWidth × N) to O(IssueWidth × N²) comparisons per cycle per cluster. The spec's
  per-op-class **ready queues + oldest-head peek** (§4.3/§4.4) is the priority-encoder shape an RTL
  wants. The divergence (no ready queues in CL) makes the CL's timing profile unrepresentative of
  the intended RTL.
- **H-c (MEDIUM):** `producer_seqnums = {producer_gid: seqnum}` per IQ entry (stale-wakeup fix for
  the acknowledged "ADR 0033 §1 spec gap: consumer gid recycling leaves stale bits") is up to 64 ×
  48-bit associative per-entry storage — the most expensive structure in the live IQ and *not* in
  any spec or ADR. Cheaper alternatives (per-slot generation bits in the wake mask, or clearing a
  consumer's bit in all producer masks at consumer dealloc via the same 64-bit broadcast) should be
  grilled; at minimum the cost belongs in the spec.
- **H-d (LOW-MEDIUM):** Dispatch CL probes IQ internals
  (`_iq_parent_ref` → `_target_iq._free_count()`) to budget batch slots. This white-box coupling has
  no RTL analogue (it would be the `iq_free_entries`/rdy interface) and breaks the block boundary the
  specs (and ADR 0007's control/datapath split) draw.
- **H-e (LOW):** Rename critical path (lookup → SB query → `src_ready`, plus intra-bundle
  "latest-match-wins" bypass compare over up-to-16 entries per class per lookup, 32 lookups/bundle)
  is flagged in spec §4.3 with a two-cycle-pipeline option — good — but the bypass priority mux cost
  is unquantified. The RenameMap restore path (47-slot extended-distance CAM) is acceptable.
- **H-f (LOW, throughput):** LSQ accepts 1 load + 1 store per cycle (spec Dispatch §1.3 M1) —
  serializes memory bursts; spec documents the fix direction (widen LSQ pending slots) and the
  `dispatch_slot` age-key generalization. Acceptable interim, but it caps sustained IPC for
  mem-heavy code and should stay visible on the perf list.
- **H-g (LOW):** `iq_dispatch` free-slot scan additionally scans `pending_inserts` per candidate
  slot (O(reqs × N × pending)) in CL — fine as CL, in HW collapses to the free-bitmap already
  accounting for reserved slots.

**Logic-level balance:** the spec's registered-select split (wakeup committed at edge, select
combinational next cycle) is the right shape and is what the CL does. The combinational select round
(age-matrix AND-reduction + serialize scan + issue_req call) is the deepest CL round; spec §3.5's
`IQ_FU_ALLOC_PIPELINED` escape exists but the CL's "FU allocation deferred" (fu_idx=0 at issue)
makes it shallower than spec §5.5 (which includes `getUnit`+`freeUnitNextCycle` in the same cycle) —
the spec should reconcile this with ADR 0030/0033's actual FU-allocation ownership.

---

## 3. Functional correctness

Evidence of serious hardening in the CL (single-fire assert on `fu_real_complete`,
`state_seqnum_mismatch_error` diagnostics, producer_mask + seqnum stale-wakeup filtering,
lost-wakeup scoreboard re-check at insert, squashed-entry dependency-honoring drain (Trap #5),
FreeList conservation invariant, `check_phys_reg_invariant`, P8 construction assert, CAM-miss hard
errors). Findings below are the residual concerns.

### C1 (HIGH) — Rename abort path can leak physical registers / pollute spec_map
`rename_cl.py` has three abort-after-rename paths:
1. `rename_to_iew` not rdy → calls `clear_bypass()` (which cascades to FreeList `clear_alloc`) ✔
2. `rob_insert` rejects all → calls `clear_bypass()` ✔
3. **`not all_valid` (FreeList empty mid-bundle, ~line 2069) → sets Blocked and `continue` with NO
   `clear_bypass()`/`clear_alloc()` call** ✘
`rename_bundle` has already allocated FreeList entries and staged bypass writes
(`_pending_bypass_apply = tid`), which `@update_ff` then commits. The batch is retried next cycle
with fresh allocations, orphaning the first set (never referenced by any ROB entry → permanent phys
reg loss) and briefly clobbering `spec_map`. The other two paths' comments describe the intended
undo ("undo the FreeList allocation (clear_alloc so head/count are NOT advanced)") — path 3 is
inconsistent with them. **Recommend: add the same `clear_bypass()` undo to the `not all_valid` path
and a regression test for mid-bundle FreeList exhaustion.**

### C2 (MEDIUM) — Partial-rename policy contradicts spec
Spec Rename §3.2: "Partial rename/insert is retained (no rollback)… the failing instruction is
pushed back… earlier instructions already renamed are **committed**." CL: whole-batch abort + undo +
retry (`continue` without popping). Both can be made correct, but they are different contracts —
and C1 shows the CL's rollback variant is not airtight. Pick one and align.

### C3 (MEDIUM) — iq_dispatch rdy/partial-accept semantics differ from spec on both sides
CL `_dispatch_rdy` = "≥1 free slot anywhere" (parent: any cluster) and the method **partially
fulfills** (returns fewer indices, `-1` per unallocated req). Dispatch handles `-1` by un-popping
the FIFO entry and blocking. Spec (Dispatch §1.2) says the guard is per-batch
(≥ `len(reqs)` free **counting pending inserts**) with all-or-nothing retry of "the same batch".
The CL's per-cluster `_free_count()` probe + `batch_cluster_slots` shadow partially compensates but
is the white-box mechanism of H-d. Net behavior is probably safe, but the contract as documented is
neither of the two spec statements.

### C4 (MEDIUM) — Checkpoint capture timing: spec and CL capture opposite sides of the trigger
Spec §3.9/§4.8: "state captured **BEFORE** the trigger's dest regs renamed… Phase 2 walk range is
`(ckpt_seqNum, SQ]` (**includes** the trigger's rename)." CL (`rename_cl.py` C5 comment): collect
the trigger in the same cycle, "so the checkpoint captures the spec_map **AFTER** the trigger's dest
regs are renamed… stop collecting younger instructions." Each is internally consistent (replay
ranges differ correspondingly) but they are not the same design; the ROB walk bound is threaded via
`rob_ckpt_save(alloc_no=…)` in the CL. Functional risk is in the boundary instruction's mapping on
nested squash. Spec must state the chosen capture point and matching walk-range convention.

### C5 (LOW-MEDIUM) — Lost/stale wakeup residual risk is mitigated but asymmetric
`fu_real_complete` broadcasts `consumer_mask & ~acked_mask`; consumers filter by `producer_mask`
and check `producer_seqnums`. On seqnum mismatch the wakeup is **dropped** and only a diagnostic
flag is set (R_FV08 forbids the assert). If the "consumer_mask cleared at dealloc" invariant is ever
broken (it is the spec gap the code comments cite), a legitimate wakeup is silently lost → hang.
The single-fire assert covers double-fire; consider making `state_seqnum_mismatch_error` fatal in
test runs.

### C6 (LOW-MEDIUM) — R→IEW pipeline register absent in CL
Spec §1.1/§4.1: `rename_to_iew` is registered (`renameToIEWDelay`), skid sizing derives from it.
CL: Rename calls `rename_to_iew` in its `@update_once`; Dispatch consumes the request in the **same**
tick (`M(rename_to_iew) < U(up_process)`; "rename push is immediate — same-cycle visibility is
required"). The pipeline stage and its latency/skid-sizing consequences do not exist in the model.
This also explains the vestigial `bc_dispatched*` accounting (S3). Timing/throughput conclusions
drawn from the CL will not match a `renameToIEWDelay=1` RTL.

### C7 (LOW) — Misc-reg WAW and SerializeAfter hold behaviors are spec/CL-divergent
`handleMiscRegWaW` (Rename §3.5) unimplemented (known CONTEXT item 13 — the spec's own note is
fine, keep it). But `bc_serialize_after_active` (Rename §3.6 / IQ §3.9 / §5.5 gate on younger
issue) is produced by Commit, forwarded on the backward bus — and marked a "dead field" in
`backward_ctrl_ifc.py`; the IQ CL implements a different, local CondBranch serialization
(`cfg_serialize_branches`, with a documented wrong-path-redirect rationale). The spec'd
Commit→IQ hold is therefore unimplemented and the implemented mechanism is unspecified.

---

## 4. CL vs spec — missing function statements (spec gap inventory)

Specs missing statements for functions the CL **implements** (via ADRs not yet folded in):

| # | Missing in spec | Implemented in CL (source of truth) |
|---|-----------------|-------------------------------------|
| M1 (HIGH) | ADR 0033 wakeup engine: `consumer_mask`, `pending_src_count`, `increment_src_count`, `add_consumer`, per-source `iq_set_dependency` with ADR 0027 RS1→primary/RS2→STD routing, `producer_mask` + `producer_seqnums` stale-wakeup filtering, early-ack (`fu_early_complete`) / `fu_nack` with `acked_mask`/`last_ack_mask`, single-fire rule, consumer-GID recycling rules | `iq_cl.py`, `int_iq_cl.py` §Layer-1/§3b–3g |
| M2 (HIGH) | ADR 0034 SRE squash: SRE id assigned at ROB insert and threaded (rename→dispatch→IQ), ROB-owned SRE state machine, `rob_sre_query` shadow distribution, issue-time position-domain wrong-path check, `was_squashed` sticky flag (SRE-recycle race fix) | `iq_cl.py` `up_distribute_sre_shadow`, `int_iq_cl.py` `_sre_wrong_path` |
| M3 (MEDIUM) | ADR 0027/0028 STA/STD decomposition: store = 2 MemIQ slots (STA+STD, `paired_idx`), `iq_dispatch` returns STA index, AMO/SC dual-register, NACK propagation STA→STD, STA/STD dealloc-at-issue | `mem_iq_cl.py`, `iq_cl.py` `_iq_set_dependency_method` |
| M4 (MEDIUM) | ADR 0041 fence/aq/rl barrier: FENCE family allocates one SQ barrier placeholder (`is_fence_store`+`barrier`), aq plain-load placeholder + sq_idx handoff, AMO rl barrier anchoring | `dispatch_cl.py` Phase A |
| M5 (MEDIUM) | P1/P7/ADR 0042 position keys: `rob_idx`, `alloc_no`, `dispatch_slot`, `sre_id` threaded on rename bundle → IQ/LSQ payloads; P7 position-keyed dispatch drain (`_p7_fifo_keep`) | `dispatch_cl.py`, `rename_cl.py` |
| M6 (MEDIUM) | Trap squash path: `bc_trap_squash`, `arch_map_restore` (spec_map ← arch_map), forced-checkpoint re-arm (`ckpt_forced`), boot-slot-0 re-seed, stale-save-pending discard | `rename_cl.py` Phase 2, `rename_map_cl.py` `arch_map_restore` |
| M7 (MEDIUM) | Dispatch→Scoreboard producer tracking (`sb_set_producer`/`sb_get_producer`, `state_producer_id`) and Dispatch→IQ `iq_set_dependency` — interfaces appear in NO spec signal table | `dispatch_cl.py` Phase B, `scoreboard_cl.py` |
| M8 (LOW) | Batched `commit_set_req` bulk protocol with intra-call forwarding is spec'd (RenameMap §2.2/§4.3 — good); the CL's `rename_bundle` single-call bundle (lookup+rename combined) is a different but benign shape — note in spec | `rename_map_cl.py` |

Specs stating functions the CL **does not implement** (reverse gaps):

| # | Spec'd | Status in CL |
|---|--------|--------------|
| M9 (MEDIUM) | IQ §4.6 `entry_id`/`mb_index`/`dest_vec_reg` W1 dispatch-echo write edge + §9 `VectorLsIqSize` (LSQ admission `LsInstEntries = ceil((VectorLsIqSize+NSQSize)/2)` depends on it) | **Zero occurrences in the CL tree** (grep-verified). The ADR 0043 §20 G-5/G-39 contract (Dispatch computes the pair from `iq_dispatch` return and puts it on `lsq_insert_*`) is also not realized: the CL's `lsq_insert_load/store` payloads carry seqnum/rob_idx/alloc_no but **not** `{cluster_id, iq_local_id}` (the pair is stamped on the inst object after the LSQ calls). Either implement the echo edge or strike/defer the whole family — right now the LSQv2 admission formula has no live source. |
| M10 (MEDIUM) | IQ §3.9/§5.5 `bc_serialize_after_active` issue gate | Dead field (see C7); replaced by unspecified local branch serialization. |
| M11 (LOW) | IQ §2.5 "dispatch bundle carries ONLY the Instruction object reference (Python reference in CL)" | CL serializes DynInstRename to `dict` at Rename and **re-decodes the machInst word at Dispatch** to recover a runnable pyisa Instruction (`dispatch_cl.py` header + `_build_iq_req`). Modeling artifact with an RTL consequence (the machInst word or full micro-op bits must ride to Dispatch). |
| M12 (LOW) | Rename §1.6 `rob_insert_ack` per-slot retry semantics / `rob_insert_set_can_commit` incl. `is_store_conditional` | CL drops `is_store_conditional` from can_commit at insert (revision 6c comment: SC can_commit only via SQ writeback ack). In-spec per the CL's citation, but the Rename spec table still says SC ⇒ set_can_commit. |

---

## 5. Consolidated findings & recommended actions

| ID | Sev | Area | Action |
|----|-----|------|--------|
| S1 | HIGH | IQ spec | Rewrite: one normative current-model section (ADR 0027/0033/0034 folded in); move pre-0028 text to a "historical" appendix or delete. Include M1–M3 statements. |
| S2 | HIGH | IQ/Dispatch spec | Decide the insert contract (batched `iq_dispatch`; all-or-nothing vs partial) and the `recordProducer` caller; make both specs say the same thing. |
| S3 | HIGH | Dispatch spec/CL | Grill: skid+5-FSM (spec) vs FIFO+rdy+4-FSM (CL). One architecture must be documented; likely rewrite spec to the CL shape + record ADR, or implement the spec. Reconcile `ic_drain`, `bc_dispatched*`, `iew_block` semantics. |
| C1 | HIGH | rename_cl | Add `clear_bypass()`/`clear_alloc()` undo to the `not all_valid` abort path; regression test for mid-bundle FreeList exhaustion. |
| M1,M2 | HIGH | IQ spec | As S1 — the live wakeup + squash engines are entirely unspecified. |
| S4–S7 | MED | Rename/RenameMap spec | Purge stale `fe_branch_confidence_high[tid]`, FreeList-atomicity, seqnum-keyed text; fix §8 constraints 5/7; unify `*_save_id`/`*_save_done_id`; state CAM ownership (RenameMap selects). |
| S10,S11,S12 | MED | IQ/Rename spec | Delete dead subsystems from normative sections; define or remove `canRename(inst)`; migrate spec keying from seqnum to positions (P7/P8). |
| C2,C3,C4 | MED | spec+CL | Align partial-rename policy, rdy/partial-accept contract, and checkpoint capture point (before vs after trigger rename) with the walk-range convention. |
| M4–M7,M9,M10 | MED | specs | Fold ADR 0041/0042/0034/trap-path/producer-tracking statements into Dispatch/Rename/IQ specs; resolve M9 (implement W1 echo + `VectorLsIqSize` or strike — LSQv2 admission currently cites a value with no home). |
| H-b,H-c | MED | IQ CL/spec | Spec the ready-queue select shape (or justify full-scan); grill cheaper stale-wakeup filtering than per-entry `producer_seqnums`. |
| S8,S9,C5–C7,M8,M11,M12 | LOW | all | Fix `../changes/` links; naming sync; make `state_seqnum_mismatch_error` fatal under test; document R→IEW register presence/absence; note re-decode modeling; update SC `set_can_commit` table row. |

**Bottom line:** the CL model is the living design and is generally careful and HW-conscious, but the
spec layer — the project's declared source of truth per IMPORTANT.md — is currently a superseded
snapshot with layered corrections. Until S1–S3 and M1–M2 are resolved, "spec-first" debugging on
these three blocks will keep rediscovering the divergence this review documents.

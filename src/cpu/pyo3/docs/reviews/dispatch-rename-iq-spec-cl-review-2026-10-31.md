# Dispatch / Rename / IQ — Spec + CL Consolidated Review (2026-10-31)

Independent review performed by a single reviewer with no reference to other review
reports. Scope: the five block specs (Dispatch, Rename, RenameMap, FreeList, IQ —
revisions 2026-10-30) against their CL implementations (dispatch_cl.py, rename_cl.py,
rename_map_cl.py, free_list_cl.py, iq_cl.py, int_iq_cl.py, mem_iq_cl.py,
branch/float/vector_iq_cl.py wrappers, read_operand_base_cl.py).

Review questions, verbatim from the task:
1. Is the spec consistent, clear, self-contained and logically coherent?
2. Is the spec hardware friendly (minimize CAM, logic balanced between stages,
   throughput/cycle latency optimized) and functionally correct?
3. Does the CL implementation match the spec, or is the spec missing function
   statements?

---

## 0. Verdict summary

| Area | Verdict |
|---|---|
| Spec consistency | **Mostly good, with real defects** — 1 cross-spec contradiction (NOP/IQ), 2 intra-spec contradictions (checkpoint age term; STA/STD drain invariant), stale interface tables (P7 position signals) |
| Spec clarity | **Good** — ADR supersession is tracked explicitly and OPEN/divergence notes are honest; a few under-specified mechanisms (S6) |
| Spec self-containedness | **Weak in the P7/P8 area** — the position-key machinery lives in prose while the interface tables (Rename §1.7/§1.9, IQ §5.6) were never updated |
| Logical coherence of the design | **Coherent except the NACK path** — the specd NACK-gated ReadOperand is the load-bearing wall of the speculative-wakeup protocol and is absent in the CL (S1) |
| HW friendliness | **Good overall** — the ADR 0033 wakeup design (64-bit mask broadcast + counters) eliminates wakeup CAMs; the one unbalanced stage is Dispatch, which the spec claims is single-cycle |
| CL matches spec | **Substantially yes** — the 2026-10-30 spec revisions ("normative text states the live design") made the match close; the remaining deltas are enumerated below, most flagged as OPEN in the specs already |
| Spec missing function statements | **Yes, a handful** — NACK-gate enforcement, ReadOperand direct-completion dealloc route, AMO/SC uop types, FFlags register class, FreeList init-consumed reset |

---

## 1. High-severity findings

### S1 — NACK-gated ReadOperand is specd but does not exist in the CL; NACKed consumers are never un-issued
*Spec:* IQ §5.4 (ADR 0043 §20 G-61) + §6: "a NACKed consumer is dropped at
ReadOperand (combinational fu_nack gate in its read cycle), reset to not-issued, its
pending_src_count restored, its acked_mask bit cleared, and its entry pinned until
re-ack/real-complete". WAKE_LEAD = ISS_LAT + 1 = 3, where "+1 is the NACK-guard cycle".
*CL:* `read_operand_base_cl.py` contains zero NACK logic (grep: no `nack` in any
read_operand file); `int_iq_cl.py` section 3g (wb_nack) increments
`pending_src_count` and clears `all_srcs_ready` **only for non-issued entries**, and
nothing in any cluster ever clears `issued` except the `fu_real_complete` dealloc.
Select skips `issued` entries, so a speculatively-issued consumer that is later
NACKed either (a) executes with stale operand data because no gate exists, or (b) if
dropped downstream, leaks its IQ slot forever. Today this is masked by timing
(early-ack/NACK ordering vs the 1-tick ReadOperand buffer), but that timing is an
unstated invariant — the specd *mechanism* (the gate) is absent.
*Action:* either implement the gate + the un-issue path, or re-rule the mechanism
(e.g. "consumers of load early-acks never issue before real completion" as an
explicit timing contract) and delete the G-61 text. This is a grill decision, not a
trivial fix.

### S2 — IQ spec §5.2 lists "atomics/SC" as non-spec inserts; MemIQ's scheduleNonSpec is a no-op stub
*Spec:* IQ §5.2: "Non-spec inserts (is_non_speculative, e.g. atomics/SC/CSR/system
per Decode) set is_non_spec and skip the ready enqueue until §3.4's release."
*CL:* `mem_iq_cl.py:887-902` — MemIQ `scheduleNonSpec` is a documented no-op stub
("MemIQ: non-spec instructions don't route here"), while `iew_cl.py:842-846` fans the
release out to all five clusters including mem_iq. pyisa confirms AMO/LR/SC classes
do NOT set `IsNonSpeculative` (only CSR/system/FENCE-family do), so the CL is
self-consistent — but if anyone implements the spec sentence as written, every AMO/SC
in MemIQ deadlocks on a release that never fires.
*Action:* correct §5.2's example list (drop atomics/SC; SC completion is the SQ
writeback-ack path per Rename §3.7 Revision 6c) or rule a real MemIQ release path.

### S3 — Cross-spec contradiction: NOP handling (bypass IQ vs normal IQ insert)
*Spec:* Rename §1.1 (`dr_inst_is_nop`: "NOP (bypasses IQ)") and Rename §3.2 note
("NOP IQ-bypass: NOPs do not consume IQ entries (§1.1, §3.7)") vs Dispatch §3.2
("NOPs follow the same path (normal IQ insert...)") and IQ §3.1 recordProducer item
("the CL inserts NOPs as ordinary entries (zero-work ops through the normal
lifecycle)"). Three specs, two different designs.
*Action:* one ruling: NOPs are ordinary IQ entries today; strike the Rename §1.1/§3.2
bypass language (or, if the bypass is wanted, it is the Dispatch-side recordProducer
OPEN item in IQ §3.1).

---

## 2. Medium-severity findings

### S4 — P7/P8 position-key machinery missing from the interface tables (self-containedness)
The P7 directive removed seqnums as functional keys, and the CL consumes a set of
position signals that no signal table defines:
- Rename §1.7 squash-walk table: no `rob_squash_walk_phase` — yet
  `rename_cl.py:916-931` hard-errors when a walk beat lacks the phase bit.
- Rename §1.9 backward-bus table: no `bc_rename_squash_pos`,
  `bc_trap_squash`, `bc_rename_squash_instr_rob_idx`,
  `bc_rename_squash_boundary_prev`, `bc_rob_alloc_ptr`, `bc_rob_gen` — all consumed
  by `rename_cl.py:1152-1462`.
- Rename §3.8 step 2 (m3) still spells the serialize-survival test as
  `serializeInst->seqNum <= squash_seq_num` while the CL compares alloc positions
  (`rename_cl.py:1165-1180`) and the directive says the seqnum test was removed.
A reader implementing from §1.7/§1.9 alone would build the wrong interfaces.

### S5 — Checkpoint extended-distance age term spelled two ways (intra-spec)
- Rename §3.9 / RenameMap §4.6: `ext(m) = ((cur_gen − tag.gen) mod 4) × M +
  (A − tag.rob_idx)` — RAW signed difference. Matches the CL
  (`rename_map_cl.py:1236-1241`, whose docstring explicitly argues the RAW form:
  "a mod on the age term would double-count the wrap the mod itself folds in").
- RenameMap §3.4: "age(e) = (alloc_ptr − e) mod maxE" — MOD form, which combined
  with genΔ×M is the wrong rank.
Unify on the RAW form (Rename §3.9 is the normative one and matches the CL).

### S6 — IQ §5.6 wrong-path predicate under-specified
Spec: `wrong_path ⟺ shadow[sre_id].state == SQUASHING ∧ alloc_no(entry) >
shadow[sre_id].boundary_pos`. The CL never compares the stored `alloc_no` field
directly; it reconstructs an epoch-relative position:
`_an = alloc_count − ((tail_ptr − rob_idx) % max_entries)`
(`int_iq_cl.py:196-199`, mirrored in mem_iq_cl.py). A literal reading of §5.6
compares the wrapping global alloc position against an epoch-relative boundary —
wrong across wraps. §4.4 hints that the shadow's position meta feeds the predicate
but never defines the derivation. Put the reconstruction formula into §5.6.

### S7 — IQ uop_type enumeration missing AMO/SC
IQ §3.5 / §4.1: `uop_type ∈ {NONE, STA, STD, LDA}`. The CL adds persistent `AMO` and
`SC` primary uops for paired atomics (`mem_iq_cl.py:1243-1253`; `MemUopType.AMO/SC`),
with LDA-like lifecycle (LSQ-owned `fu_real_complete`). §2.6's paired-atomic
ownership rule already implies these types. Add them to §3.5/§4.1 and state their
lifecycle (persistent, dealloc at LSQ-fired fu_real_complete, ownership per §2.6).

### S8 — IQ §5.8 drain invariant contradicts the STA/STD exception two bullets later
"An IQ slot frees only via a fu_real_complete for an entry that has ISSUED" vs
"STA/STD: deallocate at issue" in the same section. The mask-hygiene argument
survives (STA/STD consumer_mask ≡ 0) but the invariant sentence is literally false
for them. Additionally the CL silently drops a late `fu_real_complete` aimed at a
freed STA/STD slot (`mem_iq_cl.py:646-649` BUGFIX note) — that late-fire case is not
specd. Fix the invariant wording ("except STA/STD, which free at issue with a
statically-zero consumer_mask; a completion fired at an already-freed STA/STD slot
is a no-op").

### S9 — Rename Unblocking drain order: spec and CL disagree directly
Rename §3.10: "Drain skidBuffer[tid] before reading new insts[tid]".
CL (`rename_cl.py:1681-1699`): deliberately drains **insts first** (SEQNUM-FIX
comment: skid holds newer instructions; insts-first preserves ROB seqnum
monotonicity). One of the two is wrong by construction. Since the P7 phase-tagged
walk no longer depends on seqnum monotonicity, re-rule explicitly and align both.
As written, a reader cannot tell which contract is live.

### S10 — Partial-ROB-ack / failed-dispatch recovery contract is inconsistent (and the spec misdescribes the CL)
Three different recovery styles exist in `rename_cl.py`:
1. `rob_insert` acks nothing (num_accepted == 0) → `clear_bypass()` + FreeList
   `clear_alloc()` undo (lines 2307-2319).
2. `rename_to_iew.rdy()` fails after rename → same undo (lines 2204-2225).
3. FreeList-empty (`not all_valid`) → **no undo**, partial renames retained
   (lines 2069-2092); and partial ack (0 < num_accepted < num_renamed) → **no undo**
   (line 2481 blocks without clearing).
All three are functionally safe (the retry re-renames and its `prev` chains the
first allocation, so commit frees it — temporary over-allocation only), but the
spec's own characterization ("CL: bundle-atomic abort + clear_bypass/clear_alloc
undo on any slot failure", Rename §3.2 comment) misdescribes case 3, and the spec's
gem5-derived text ("partial rename retained, no rollback") misdescribes cases 1-2.
The spec's OPEN note "the two recovery contracts must be unified" is correct and
should be resolved with one ruling + one code style.

### S11 — Register-class enumeration: FFlags class absent from all three specs
RenameMap §1.1, Rename §7 (`NumRegClasses_renameable=7`), FreeList §1.2/§2.2: classes
0-6 renameable + Misc (7, never in FreeList). The CL (post-ADR-0050/D9) uses **8
renameable classes with FFlags** (64 phys regs, arch fflags) and handles Misc via a
flat-offset identity mapping outside the class arrays:
`rename_map_cl.py` `_cfg_num_renameable_classes = 8` (the inline comment still says
"# 7"), `free_list_cl.py:132`, phys/arch class lists include
`NumPhysFFlagsRegs/NumArchFFlagsRegs`. The spec tables and parameter defaults are
stale, and FreeList §2.2's "Misc slot 7 always-false" describes a layout that no
longer exists.

### S12 — FreeList §4.5 reset values contradict the init-consumed requirement
FreeList §4.5: `head[c] = 0`, `count[c] = NumPhysRegs[c]`. RenameMap §4.7 (and
FreeList §8.5 references) require the first `NumArchRegs[c]` registers to be consumed
by the initial architectural mappings. The CL does the correct thing:
`head = consumed[c]`, `count = NumPhysRegs − consumed` (`free_list_cl.py:177-222`,
`cfg_init_consumed_per_class`). As written, §4.5's literal reset would re-expose the
boot-mapped registers to allocation. Fix §4.5 to the consumed-offset form.

---

## 3. Low-severity findings

### S13 — Dispatch FSM: specd 4 states, CL effectively 2
Dispatch §3.4 defines Idle and Squashing as committed states. The CL never commits
either: on squash it goes straight to `FSM_RUNNING` (`dispatch_cl.py:630-633`, drain
committed the same edge), there is no Idle transition anywhere (reset starts at
RUNNING, which matches the table's Running/"reset" entry), and the `FSM_IDLE` /
`FSM_SQUASHING` skip guards in up_process are dead. Also the §3.4 "batch budget
exhausted → Blocked" entry does not happen in the CL (width-limited mid-thread break
leaves FSM Running, which is the better behavior). Functional impact nil; align the
spec table with the committed-state behavior or implement the states.

### S14 — Dispatch squash flag uses `seqnum > 0` as presence sentinel
`dispatch_cl.py:263-277` (`_squash_method`/`_squash_rdy`) and 628-633 treat
`pending_squash_seqnum[tid] > 0` as "a squash is pending". A legitimate squash whose
boundary instruction has seqnum 0 (the very first instruction) would be silently
ignored by both the rdy and the detection. The project's own fail-loud convention
(P2's `>= 0` / -1 sentinel for scheduleNonSpec) shows the right pattern; dispatch
should carry an explicit pending flag.

### S15 — `rmap_can_rename_result` pre-check specd in Rename §3.2, absent in the CL
The CL goes straight to the M0/M1 checks and the bundle response
(`rename_resp_valid` per-slot is authoritative, per the 2026-10-30 revision). The
pre-loop `rmap_can_rename_result` check in the spec's pseudo-code is dead text for
the CL. Mark it optional or remove it.

### S16 — `rob_insert_set_can_commit` drops the `canCommit()` term
Rename §3.7: `isNop || isBarrier || isNonSpeculative || inst.canCommit()`. CL
(`rename_cl.py:2251-2266`): the first three only (with the documented Revision-6c SC
ruling). Update the spec to the RISC-V ruling (canCommit term removed).

### S17 — MemIQ `iq_dispatch.rdy()` requires ≥ 2 free slots (conservative)
`mem_iq_cl.py:514-532` returns `free >= 2` so a store never splits, but a **load**
also cannot be inserted when exactly 1 slot is free — contradicting IQ §3.1's
per-req-count rdy contract. Masked in practice by Dispatch's per-cluster
`_free_count()` probe with per-req slot_cost, which is the real gate. Align rdy with
the probe semantics (≥ slot_cost of the head req) or document the conservatism.

### S18 — Dispatch spec §3.1 "this is the batch's first req" ambiguity
The spec checks `iq_dispatch.rdy()` on "the batch's first req" inside the per-thread
loop; the CL checks it only while `batch_count == 0`, i.e. the first instruction of
the **whole multi-thread batch** (`dispatch_cl.py:803-805`). Clarify "batch" = the
cycle's global dispatch batch.

### S19 — iq_dispatch.rdy() contract vs CL parent rdy (documented, but imprecise)
ADR 0033 §2's all-or-nothing rdy ("true iff the target cluster has ≥ len(reqs) free
slots counting pending inserts") is implemented as an OR over clusters
(`iq_cl.py:328-342`) plus Dispatch's internal `_free_count()` probe of cluster
objects (`dispatch_cl.py:937-982`, reaching `_iq_parent_ref` into sibling internals —
a layering wart the spec's "free-count probe" note does not fully capture). The
behavior is fine; the spec should state the probe as the load-bearing mechanism and
note the cross-module reference is a CL shortcut to be replaced by a proper
`free_slots(c)` callee in RTL.

### S20 — Spec missing function statements (small)
1. **ReadOperand direct-completion dealloc route**: `read_operand_base_cl.py:529-572`
   — NoNeedFU / pre-exec-fault / predicate-false entries complete via
   `direct_complete` and fire `completion_done → iq.fu_real_complete` (the sole dealloc
   route for them, plan-set 2026-08-23 Problem 2 Route A). IQ §5.8's dealloc paths do
   not list this; NOPs (ordinary entries per S3's resolution) rely on it.
2. **ReadOperand ic_squash position-mark** of in-transit fromiq entries
   (`read_operand_base_cl.py:198-215`) — not covered by IQ/Dispatch (presumably it is
   ReadOperand-spec territory; cross-reference it from IQ §3.8's squash row).
3. **Dispatch rdy() also encodes** the single-pending-bundle constraint and
   pending-entry accounting (`dispatch_cl.py:226-253`) — not stated in Dispatch §2.2.
4. **bc_iew_block level vs rdy() mismatch within a cycle**: the bus block level does
   not count pending rename entries while rdy() does — harmless but worth one
   sentence.

### S21 — IQ parent `_dispatch_rdy` OR-of-clusters vs per-cluster contracts
Same family as S19: the parent rdy is "any cluster has space", the per-cluster rdy is
"≥1 free slot (permissive)", and MemIQ is "≥2". Documented as the OPEN partial-
fulfillment divergence — confirmed accurate.

---

## 4. Hardware-friendliness assessment

### What is good (keep)
- **Wakeup path (ADR 0033)**: 64-bit `consumer_mask` broadcast + `pending_src_count`
  counters — no dependency CAM, no consumer lists, no seqnum lookups on the wakeup
  path. Wakeup→select-eligible = 1 cycle; insert→select-eligible = 1 cycle. This is
  the right shape.
- **Allocation** = free-bitmap scan + priority encoder (`iq_dispatch` free-slot scan,
  indices in index order). **Squash** = O(1) per-thread SRE range check at issue with
  a sticky flag; no IQ walk. Both are RTL-friendly.
- **Age matrix** N×N per cluster with N ≤ 24 — feasible; spec correctly notes the
  comparator-tree alternative for larger clusters.
- **FreeList** per-class FIFOs with the C1 single-write count update; no CAM.
- **RenameMap** SRAM + bypass buffer + a 47-slot tag CAM used only at squash — the
  only CAM in the rename subsystem, and it is tag-only `(rob_idx, 2-bit gen)`.
- **Registered-select timing split (IQ §6, W1/S1/E1)** is well balanced and the
  ISS_LAT=2 / WAKE_LEAD=3 accounting is coherent.
- Spec is honest about its own divergences (select scan vs ready queue, partial
  fulfillment, occupancy readback) — the CL baseline is explicitly labeled
  unrepresentative where it is.

### Concerns
1. **Dispatch is the unbalanced stage.** Dispatch §4 claims single-cycle combinational
   dispatch covering: FIFO push, squash drain, view build, round-robin select, LSQ
   inserts (check-before-insert), batched `iq_dispatch`, producer resolution
   (shadow CAM + `sb_get_producer` + dedup CAM + per-source `iq_set_dependency`),
   `sb_set_producer`. For 8-wide that is a very deep combinational cone — deeper than
   anything the IQ spec allows itself. The CL does all of it in one `@update_once`
   (plus a full instruction re-decode, a CL-only artifact). Recommend ruling a
   registered split for RTL (e.g. Phase A select+alloc | Phase B dependency setup) —
   the intra-batch shadow already implies the Phase A/B boundary, and the batched
   `iq_dispatch` contract survives it. Alternatively state explicitly which paths are
   multi-cycle-eligible in RTL.
2. **`producer_seqnums` backstop (IQ §4.1)** — spec already flags it as the most
   expensive field (64 × SeqNum per entry); the per-slot-generation-bit alternative is
   named as a future ruling. Agree; recommend promoting that ruling before RTL.
3. **Mask state per entry** is 4 × 64-bit (consumer_mask, producer_mask, acked_mask,
   last_ack_mask) ≈ 256 bits. The two ack masks exist solely for load speculative
   wakeup; if NACKs are load-only (they are), the ack bookkeeping could be narrowed
   (e.g. acked count + one snapshot row per cluster rather than per entry). Worth an
   OQ, not a blocker.
4. **Rename critical path** — spec §4.3 lists it honestly (lookup→scoreboard→ready;
   rename→alloc→map write; half-cycle ROB insert; intra-bundle bypass CAM) with a
   ≥6-wide pipelining note. Acceptable as specd; the CL matches (single
   `@update_once`, bundle-internal bypass).
5. **CL select is a functional proxy** — O(W·N²) scan-all-entries per pick
   (`int_iq_cl.py:841-996`). The spec's ruled RTL shape (per-op-class ready queue +
   head priority-encode) is fine; just do not time-derive from the CL.
6. **Throughput bounds are explicit and optimized**: dispatchWidth/cycle,
   ≤1 load + 1 store per thread per cycle to the LSQ (M1, known bound), one batched
   call per cluster, per-cluster issue widths (4/2/1/1/5). MemIQ store slot_cost=2 is
   correctly accounted in every capacity check (spec pseudo-code and CL probe).

---

## 5. Functional-correctness assessment of the specd design

Coherent and correct as specd, with the exceptions already raised:
- Counter-based wakeup + dedup-distinct-producers + lost-wakeup scoreboard re-check
  + drain invariant: coherent (S8 wording fix needed).
- Lazy SRE squash + sticky `was_squashed` + position-domain predicate: coherent once
  S6's derivation is written down.
- Checkpoint CAM + 3-phase forward replay + trap arch-restore + FIP carry rule: the
  CL implements exactly the specd protocol (including boot-slot seeding, duplicate-
  save assert with slot-0 exemption, restore re-arm, forced post-trap save), and the
  extended-distance CAM is sound with the RAW age term (S5).
- FreeList conservation (free-once via `reclaimed` marks, FIP carry, G1 guard,
  double-free debug assert): coherent and matched by the CL.
- The NACK half of the speculative-wakeup protocol is the one place where the spec's
  correctness argument depends on a mechanism the CL does not have (S1).

---

## 6. CL-vs-spec match summary (confirmed matches, for the record)

- Dispatch: per-thread FIFO (2×renameWidth) + whole-batch rdy; check-before-insert
  ordering (LSQ rdy → batch-level iq rdy → per-cluster slot budget with store
  cost 2); LSQ-insert-before-IQ-req; batched iq_dispatch with per-req local index and
  -1 un-pop safety net; intra-batch shadow → sb_get_producer with ready-override;
  dedup by distinct producer; per-source `iq_set_dependency` (ADR 0027 routing);
  `sb_set_producer` + shadow; SYSTEM_PRIV → Branch; FENCE/aq/rl SQ-placeholder
  anchors; P7 blanket drain with `alloc_no ≤ boundary_pos` keep rule and fail-loud
  on missing positions; ic_drain removed; bc_dispatched* unpopulated (as specd OPEN).
- Rename: FSM 6-state; skid capture on Blocked/Unblocking/SerializeStall; M0
  rename_to_iew rdy pre-check; M1 bypass-stall check; per-slot `rename_resp_valid`
  authoritative; SerializeBefore/After handling incl. temporary-WAW flag, m11
  skid-push_front re-queue, m3 position-based survival test; checkpoint triggers
  (4+re-arm), C5 stop-collect, Fix-A post-insert save with gen-carry; P8 single-source
  CAM (hint-only id), trap arch-restore with checkpoint invalidation + slot-0 re-seed
  + counter arm + forced save; 3-phase walk via ROB phase bits (fail-loud); FIP
  backpressure; sb_unset-before-sb_query ordering; SRE threading; rob_idx/alloc_no
  stamping.
- RenameMap: bundle rename with intra-bundle bypass (latest-wins reverse scan);
  FreeList encapsulation; misc identity; pin-counter path present but dead (specd as
  CONTEXT item 14); bulk one-call commit protocol with intra-call forwarding and
  @update_ff full-clear; ckpt save/restore/arch-restore priorities in @update_ff
  exactly as §4.6 orders them; phys-reg double-alloc invariant check.
- FreeList: combinational alloc with virtual-head advance and per-slot failure;
  fire-and-forget free; unified count commit (C1); no same-cycle free→alloc bypass
  (as specd); double-free guard; reset with consumed offset (see S12 for the spec).
- IQ: 5 clusters, global-ID partition and routing (incl. SYSTEM_PRIV re-mark and
  No_OpClass → Int normalization); batched per-cluster dispatch with pending-insert
  accounting in `_free_count()`; STA/STD/LDA split with dealloc-at-issue vs
  mark-issued; paired-atomic primary ownership; parent-side RS2→STD redirect and
  AMO/SC dual-register; counter-based wakeup with producer_mask + seqnum backstop
  (mismatch → diagnostic flag, not a raise); same-cycle add_consumer inclusion in
  completion masks; single-fire assert; acked/last_ack snapshot protocol; non-spec
  release by rob_idx; SRE shadow distribution before cluster up_process; BranchIQ
  CondBranch serialization with the p-bge full-dealloc rule; select-time was_squashed
  pre-pass; 1-tick buffered ReadOperand handoff with bypass_query-first reads.

---

## 7. Recommendation list (ordered)

1. **Grill S1** (NACK-gate: implement vs re-rule) — biggest spec/CL correctness gap.
2. **Fix spec text S2, S3, S5, S8, S11, S12** — pure spec corrections, no design risk.
3. **Update interface tables S4** (add the P7 position signals + walk phase bit) and
   **S6** (write the alloc-position reconstruction into §5.6).
4. **Grill S9** (Unblocking drain order) and **S10** (partial-ack recovery contract).
5. **Grill S7** (AMO/SC uop types) — or fold into the next IQ spec revision.
6. **Ruling on Dispatch pipelining** (HW concern 1) before RTL derivation.
7. Low items S13-S21 as opportune spec-hygiene edits; S14 is a small CL fix.

*Reviewer: main-agent independent review (pyo3-debug skill session, no sub-agents,
no reference to prior review reports). Evidence line numbers refer to the working
tree at review time (2026-10-31).*

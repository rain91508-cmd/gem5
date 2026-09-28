# Plan-Set 2026-09-25: Seqnum Removal P6–P8 — Feasibility Addendum

> **Status: DRAFT — pending grill rulings (D1–D7).** Once ruled, this doc is the
> implementers' authoritative input and **supersedes the P6/P7/P8 sections of
> [2026-09-05-plan-set-seqnum-removal.md](2026-09-05-plan-set-seqnum-removal.md)**.
>
> Method: three Phase-1 analyzers, static analysis on canonical. **HEAD moved
> mid-analysis** (7313e2b56c → 7bf83b149b, 19:48: block-test harnesses +
> violation-signal rob_idx carrier only — no model pick/ckpt/walk code); all
> three reports were verified against the post-7bf83b state. Analyzer copies
> sa-p6/p7/p8 deleted unused; canonical untouched by this session.
>
> **Parallel-session coordination (2026-09-25):** a concurrent session is
> implementing P2/P4/P5 (copies `sa-p2-lsq-identity-pymtl3`,
> `sa-p4-fence-barrier-pymtl3`, `sa-p5-store-set-positional-pymtl3`, created
> 19:52/20:05). File-disjointness vs this plan-set: **P6 (rob_cl
> head-export + commit_rob_ifc + commit_cl pick) and P8 (rename_cl /
> rename_map_cl / rob_cl ckpt metadata / commit_rob_ifc / ckpt ifcs) are
> disjoint from P2/P4/P5** and may proceed concurrently. **P7 overlaps the
> LSQ/IQ files P2/P4/P5 touch** — P7's implementer must force-re-copy
> canonical only after the parallel session's merges land.

## Rulings

| # | Decision | Status | Ruling |
|---|---|---|---|
| D1 | Landing order P6/P7/P8 | **RULED 2026-09-25** | **P6 → P8 → P7** |
| D2 | P6 policy authority | **RULED 2026-09-25 (user)** | RR + inline backfill supersedes spec §2.4 OldestReady. Goal: thread fairness + full commit-bandwidth use. OldestReady branch deleted (user: "simply use round robin"); spec edit at merge. |
| D3 | P6 key provenance | **RULED — MOOT (user)** | RR+backfill compares no ages → no head_age_key, no sanctioned seqnum read. Deleted from the plan. |
| D4 | P7 dispatch-FIFO skid filter | **RULED (user) — MECHANISM CORRECTED in implementation** | Blanket drain was the INTENT, but the code proved the FIFO holds **POST-ROB-insert** instructions awaiting IQ dispatch (the old filter's `seqnum <= boundary` keep-branch; gate evidence: an unconditional drain orphaned the correct-path head `pc=0x800004fc` — its FIFO copy was dropped, so it never reached the IQ → `rv64mi-p-illegal` wedge at ~6000c, caught by LRSC_DEBUG). **Final mechanism: position-based drain** — drop FIFO entries with `alloc_no > boundary_pos` (wrong-path present), KEEP `<=` (correct-path in-ROB); seqnum fallback for fixtures. This is the user's D4 intent with the boundary test the code requires. |
| D5 | P7 FU/WB epoch binding + SRE re-key depth | **RULED — REVISED (user, code-verified)** | Bare rob_idx range checks in FU/WB/IQ are sound WITHOUT sre_id epoch binding: the free-on-complete discipline (rob_cl Phase-3 gate `in_range ∧ can_commit ∧ ¬reclaimed` + persistent free-walk + count-based alloc) guarantees a slot is allocatable only after every downstream copy drained. No sre_id on issue bundles. Free-on-complete becomes a documented, asserted load-bearing invariant. FULL SRE re-key to rob_idx ranges still stands (the SRE's own keys). |
| D6 | P7 `entry.squash_seq` stamp disposition | **RULED (user)** | delete — zero functional readers; `reclaimed` bit + SRE union own free-once. |
| D7 | P8 wrap-aliasing guard for rob_idx ckpt tags | **PROVISIONAL (default adopted)** | Tag = (rob_idx, 2-bit window-generation from the ROB's alloc-wrap counter, per thread); restore ranks by extended distance `genΔ × M + age` (~11-bit mini-seqnum, monotonic across 4 windows, ZERO seqnum reads) + construction-time assert `NumCheckpoints × Interval < per-thread partition` + boot-slot next_free reset fix. Contest to flip to assert-only. |

> D1 was ruled interactively. D2–D7 are **provisional adoptions** of the
> analyzer recommendations — the user went silent at D2 after requesting the
> full picture. Per the skill's grill gate, Phase-2 implementers do NOT
> dispatch until the user confirms ("adopt") or contests specific D#s.

---

## P6 — SMT commit arbitration: round-robin + inline backfill (REWRITTEN per user ruling)

**Verdict: feasible; the mechanism is REPLACED.** User ruling 2026-09-25 (D2):
the goal is thread **fairness** and **full commit-bandwidth use** — arbitration
is round-robin with inline backfill, **superseding Commit_Block_Spec §2.4's
OldestReady** (spec edit lands at merge). The plan's head-distance mechanism
and the analyzer's head-age-key amendment are both dropped (D2/D3): no age
comparison anywhere, **zero sanctioned seqnum reads**.

**Mechanism (functional spec):** per cycle, starting at the existing RR
pointer (`_next_rr_ptr`) over Running threads: commit from the selected
thread while its head is ready and commit slots remain; when the thread's
head is not ready (or it has no valid head), advance the RR pointer to the
next Running thread **inline** and keep filling; stop when `commit_width` is
exhausted or no ready thread remains. The OldestReady branch and its
`rob_youngest_seqnum` read at commit_cl.py:1296-1315 are **deleted**; the
RoundRobin branch is extended with the backfill loop.

**Verify items (implementer):** (i) the commit loop must support entries from
multiple threads in one cycle — per-retire side effects
(commit_stores/commit_loads pops, §3.4 bb_idx naming, trap handling) must
fire per-retire in program order per thread; (ii) backfill stops at a
trap/squash-pending head; (iii) the RR pointer advance semantics when a
thread is skipped mid-cycle.

**Tests:** `test_oldest_ready_selection` replaced by RR+backfill selection
tests: backfill fills slots from the next thread when the selected head is
stalled; bandwidth fully used across two ready threads; no backfill past a
trap head; empty-ROB thread skipped; RR pointer fairness across cycles.
`conftest.make_rob_resp` needs no new field. ROB suite unchanged.

**Validation:** block suites Commit, ROB, O3Control, run PER-DIRECTORY
(known conftest-shadowing quirk), plus ONE smoke run of rv64ui-p-add — with
MaxThreads=1 backfill degenerates to the single thread, so the cycle count
must be IDENTICAL to pre-change; any delta is a plan gap.

**MERGED + VERIFIED 2026-09-25:** implementer realized the selection level
(Commit 70 / ROB 59 / O3Control 45 in the copy; smoke 2454 cycles
byte-identical); patches applied onto c9e417db72 (P2 landed concurrently);
verification sub-agent on canonical PASS (same suites + smoke, exit=1,
2454 cycles, commit log identical); staged. **PLAN GAP FILED (verify item
i):** the commit loop retires ONE entry per cycle ("Multiple retires in one
cycle are not modeled here"; commitWidth=8 structurally 1) — the
full-bandwidth half of D2 requires per-thread head export + multi-slot
rob_retire/rmap/commit_stores plumbing, filed as its own work item (ADR
0008 "Negative"); the fairness half + seqnum removal are complete. Spec
§2.4/§1.2/§8 superseded accordingly; ADR 0008 written. P6 copy deleted.

## P7 — squash ranges → rob_idx (feasible; one soundness caveat + one plan-gap)

**Verdict: FEASIBLE**, mostly class-(a) after P1/P3/anchor-law. **Soundness
resolved by user challenge + code verification (D5 REVISED):** a bare rob_idx
range check is sound in this model WITHOUT sre_id epoch binding, because of
the **free-on-complete discipline**: the squash walk's Phase-3 gate frees only
`in_range ∧ can_commit ∧ ¬reclaimed` entries (rob_cl.py ~1445, "Free-on-
complete"), a persistent free-walk repeats until every in-range zombie has
drained (`free_done`), and allocation is count-based (`free = max_entries −
count`) — so a slot becomes allocatable only AFTER its entry reached
can_commit, i.e. after the FU copy was consumed into the completion and the
IQ entry was released at issue. A stale downstream copy can never reference
an allocatable slot. **No sre_id on issue bundles**; `sre_id` stays IQ-
internal as today. The free-on-complete invariant becomes a documented,
asserted, load-bearing invariant (P7 ADR); the dual-predicate A/B instrument
stays as the empirical gate. Plan-gap resolved by user ruling (D4): the
dispatch-FIFO skid filter becomes a blanket per-thread drain (see D4).

**Site map** (canonical `pymtl3/o3/`; a=plumbing exists, b=new plumbing,
c=other-plan scope, d=diagnostic/leave):

| Site | Class |
|---|---|
| rob_cl `_in_sre_union` + Phase-3 membership (424-450, 1211-1313, 1440-1503) + R5 term | (a) |
| rob_cl Phase-2 stop (1157/1390) + invalidation-walk stop (2054) | (b-trivial): rob_idx on ROBSquashReq / `bc_rename_squash_seqnum`→idx |
| rob_cl Phase-2 START `seqnum > ckpt_seqnum` (1096) + rename CAM (1265-1335) | **P8 scope** (correct unchanged under P7) |
| rob_cl `_state_youngest_seqnum` (1945) / `_state_committed_seqnum` SRE drain | (a) tail/head-arc re-key |
| rob_cl `squash_seq` stamp (2105) | no functional readers → **delete** (D6) |
| rename Phase-2/3 beat classification (884-905) | (a) if walk resp gains per-beat phase bit (rec) |
| rename serialize held-inst (1133) | (b) verify held inst rob_idx (implementer verify item) |
| dispatch FIFO skid filter (618-680, 1275-1281) | **(a→simplified)** — blanket per-thread drain of pre-ROB entries (D4); the filter comparison is DELETED |
| iew ic_squash fan-out + max_sn 5-cluster scan (799-894) | (a) — max_sn scan DELETED, replaced by exported SRE list + alloc ptr |
| int/mem_iq issue-time SRE check + sticky (int 809-860/1007, mem 931/998) | (a) — `entry["sre_id"]` already threaded; extend `rob_sre_query` shadow (iq_cl:754) |
| fu_pool ic_squash (1822-2000), write_back latch/checks (264-270, 587-660) | (a) — bare rob_idx range check; sound via free-on-complete (D5 revised); no new fields |
| write_back oldest-mispredict prescan (592) | (b) — live tail export via rob_sre_query extension (rec) |
| lq_core/sq_store squash walks (1237 / counterpart) | (a) — entries already carry rob_idx; add boundary_idx to ic_squash_lsq latch |
| commit-boundary LQ/SQ pops (lq_core:3244 `seqnum > cl_seq`) | (b) — per-retire rob_idx equality via ADR-0008 pass-through |
| AMO self-skip, non-spec/fence CAM, recycle guards, insert params, `bc_non_spec_seqnum`… | **P2 scope** (equality identity, not ranges) |
| P5 scope: lq violation oldest-wins (2122-2157) | unchanged |

**Origins:** all boundaries fan out from Commit (`bc_rename_squash_seqnum` bus
+ `rob_squash` + `ic_squash`). BAC mispredict legs: branch-resolve bundle
carries rob_idx (P1). Resteer P0: frontend-only, no ROB boundary. Trap:
fault-slot rob_idx (P1) + head−1. Interrupt/squashAll/commit-flush: head−1.
SquashAfter (fence.i/non-spec): capture head rob_idx when SquashAfterPending
set (same pattern as `cmt_simple_bb_idx`). IEW violation: `ic_squash_rob_idx`
(landed 09-25). **Every origin has the squashing instruction's rob_idx today.**

**Predicate (functional spec):** `age(x) = (alloc_ptr[tid] − x) mod M` — exact
program-order rank over live entries (FIFO invariant). `younger(x,b) ⟺
age(x) < age(b)` (retired b ⟹ age(b) > count ⟹ all live younger — correct).
ROB-internal epoch membership: `younger(x, E.boundary_idx) ∧
fwd_dist(boundary→x) ≤ fwd_dist(boundary→youngest_idx)`; sound because
window-slot reuse requires the last window zombie's retire = drain. External
consumers (FU/WB/IQ in-flight copies): **bare rob_idx check**
`younger(entry.rob_idx, boundary_idx)` — sound via free-on-complete (D5
revised: a copy cannot outlive its slot's allocatable state). R5 same-cycle
term: `younger(rob_idx, SQ_idx)`. Drain test: `(youngest_idx − head) mod M ≥ count`.
Plumbing: ROB exports per-tid `{alloc_ptr, max_entries}` + per-SRE
`{state, boundary_idx, youngest_idx}` via `rob_sre_query` → existing
`set_sre_shadow`; one-shot latches for IEW/WB/FU/LSQ carry the same. All
compares become log2(M)-bit modular arithmetic; the iew max_sn scan and
48-bit comparators disappear.

**Dependencies (revised):** (i) **P7 proceeds WITHOUT P2** — LSQ invalidation
re-keys on existing per-entry rob_idx; remaining P2 sites are equality
identity, not ranges. The plan's "needs P1+P2+P3" is too coarse; no P7a/P7b
split needed. (ii) **P7/P8 decoupled** — Phase-2 START (ckpt seqnum scan) is
correct independent of the idx-keyed stop/membership; export the per-beat
phase bit so rename consumes bits, not bounds. (iii) **Exit criterion** (plan
correction): P7 closes "no functional seqnum RANGE reads"; equality reads
close with P2.

**Validation:** ADR-0046 fv-strict gate protocol verbatim (gate 1
byte-identical `rv64ui-p-add` det+perms{1,2,3}; gate 2 normalized value-stream
diff=0 on rv64mi-p-illegal, rv64si-p-dirty, rv64ua-p-lrsc, rv64ui-v-add ×
seeds{1,2,3}) plus a P7-specific dual-predicate instrument (seqnum-predicate
vs idx-predicate per-entry agreement counter, diff must be 0 — the
SRE_LEDGER_RANGE methodology) before deleting each seqnum read. Suites: ROB
59, Rename 84, Commit 65, IEW 112 (per-directory conftest quirk), Dispatch,
IQ, FUPool 51, WriteBack, LQCore 118, SQStore 117, LSQParent 265, O3Control.
Squash-heavy ELFs: rv64ui-p-bne/jalr, rv64mi-p-illegal/ma_fetch,
rv64ua-p-lrsc, fence_i, rv64si-p-dirty; interrupts via TB-driven commit block
tests. Zero-stale proofs under ≥3 `PYMTL3_SCHED_PERM_SEED`;
`cl_checker --fv-strict` 0/0 (162-waiver baseline); full rv64ui-p → remote
farm.

## P8 — checkpoint tag → rob_idx (feasible; NOT blocked on P7; soundness hole found)

**Verdict: FEASIBLE and NOT blocked on P7** — the trigger's rob_idx is already
in rename's hands at the save site, and every restore caller can supply a
boundary rob_idx today. But the plan's bare "wrap-aware rob_idx distance" has
a real soundness hole (D7).

**Lifecycle (current):** save — Rename detects the trigger pre-rename (4
ADR-0005 conditions, rename_cl.py:1749-1813), captures
`ckpt_trigger_seqnum = inst.dr_inst_seqnum` (:1806), issues the save only
after ROB-insert+dispatch succeed (:2251); rename_map buffers
`(ckpt_id, tid, seqnum)`, applies in @update_ff (dup-(tid,seq) assert
1600-1609). ROB save sets `ckpt_seqnum[tid]` and
`ckpt_slot_index[tid] = tail_ptr % max_e` **before insert in the same
@update_ff ⇒ ckpt_slot_index ≡ trigger rob_idx already** (rob_cl:1895-1908).
Restore — commit bc bus `bc_rename_squash_seqnum[tid]`; rename mirror CAM
(largest meta_seqnum ≤ squash_sq, 1266-1280) → `rename_map.checkpoint_restore`
(:1300-1303) whose CAM is `valid ∧ tid ∧ ckpt_seqnum[slot] <= restore_sq`
(max, 1119-1127); @update_ff copies ckpt_map→spec_map + younger-invalidation
`ckpt_seqnum[m] > restored_seqnum` (1496-1502). Trap squash: arch_map_restore
+ inval-all + slot-0 re-seed (1440-1468); `next_free` NOT reset on re-seed.
CAM-miss fallback: no restore, replay-all (rename_cl:1320-1337). Walk request
issued by o3_control_cl.py:530 with seqnum start; Phase-2 bound
`entry.seqnum > ckpt_seqnum` (rob_cl:1096) = P7/P8-decided scope.

**Mechanism (functional spec):** save — capture
`rob_insert_resp.rob_idx[ckpt_trigger_offset]` (rename already consumes it at
:2209 in the same @update_once) → new `rmap_ckpt_rob_idx` on
RenameMapCheckpointSaveReq → `_state_ckpt_robidx[slot]`; same field on
ROBCkptSaveReq → ROB's `ckpt_slot_index` (**the ROB save path DOES consume
the field** — `tail_ptr % max_e` is the first-insert slot of a bundle, not
the trigger's slot at offset > 0, ADR 0005 C5). Restore — per-slot
predicate, HW-translatable (parallel subtract+compare, 8 slots): qualify
`valid ∧ tid ∧ ext(ckpt) ≥ ext(B)`, select **minimum** extended distance
`genΔ × maxE + age(e)` (the YOUNGEST qualifying checkpoint — an earlier
draft of this section said "max age", which would select the oldest
qualifier; the implementer caught and corrected it, ADR 0009); invalidate
strictly-newer tags `ext(m) < ext(restored)`. Boundary keys per caller:
mispredict — `ic_misp_rob_idx` (P1, commit_cl:1044; iew_cl:1012), B =
misp_rob_idx (−1 mod maxE when include=False); trap — fault-slot rob_idx
(P1) or `robhi_rob_idx` (exists since P2); squashAfter — head rob_idx
(same field). None is a functional seqnum read.

**Soundness hole (D7):** bare mod-N distance is unsound for tags older than
one window — a candidate >partitionSize instructions old can falsely rank
"newer" and win the CAM, restoring a stale snapshot whose committed renames
point at freed phys regs (impossible under seqnum total order). Exposed by
(a) the trap re-seeded slot 0 (survives up to NumCheckpoints saves), (b) any
config with `NumCheckpoints × SquashCheckpointInterval ≥ partitionSize` —
true for SMT-partitioned (8×16=128 ≥ 96/64); MaxThreads=1 today is safe by
margin (128 < 192).

**Dual-key transition (landing before P7, per D1):** P8 re-keys save tag /
restore select / invalidation; the walk Phase-2 bound (rob_cl:1096), rename
beat classification (rename_cl:897-901) and SRE union stay seqnum-keyed as
P7's explicit scope. Walk beats need `rob_squash_walk_rob_idx` only at P7.

**Boot slot (adopted rec):** on trap re-seed also reset
`_ckpt_next_free`/mirror `next_free_local` to 0; exempt slot 0 from the
duplicate-save assert ((tid, rob_idx 0) collides with the first instruction);
boot seed queried only before the first post-reseed save.

**Validation:** suites per-directory: `o3-block-tests/Rename/` (test_rename_cl
34, test_rename_map_cl 27, test_free_list), ROB 59, Commit 66, O3Control 45.
ELFs: rv64mi-p-{csr,illegal,breakpoint,misaligned} (trap recovery + forced
save), rv64ui-p squash-heavy (mispredict restores). Gaps to fill with new
RenameMap unit tests: CAM-miss/empty restore, distance-ordering + wrap cases,
post-trap re-seed + first-save overwrite. No dedicated nested-mispredict
(LIFO double-restore) ELF test exists — add a unit-level one.

**Notes (adopted unless vetoed):** BPU v2 hist checkpoints are separate
machinery (`bpu_cpred_ifc_v2.py:82-143` `ckpt_idx`) — out of scope (verified
untouched). RenameMap spec:205 ("metadata not stored in current model") is
stale — fixed in the P8 spec edit. **Pre-existing hazard filed, NOT P8's
fix:** a checkpoint whose trigger has retired (head > trigger, possible when
<16 instructions in flight at squash) can be selected by today's max-seqnum
CAM and reverts committed renames; no trimming exists (CONTEXT.md
"checkpoint trimming" unimplemented). P8 must not widen it; own grill later.

**MERGED + VERIFIED 2026-09-25:** implementer audited a complete (interrupted
prior session's) implementation in the copy against the authorized mechanism —
zero translation errors, mechanism untouched — and ran the full protocol.
Copy: Rename 91 (34+34+23 incl. 7 new `TestP8RobIdxTagCAM`) / ROB 59 /
Commit 70 / O3Control 45; smoke rv64ui-p-add 2454 cycles exit=1 commit-log
byte-identical; rv64mi-p-csr PASS; dual-predicate instrument 69/69 MATCH,
0 CAM-misses. Patches applied onto e4dca800c6 (P5/P4 landed concurrently) —
12 files, 0 rejects; verification sub-agent on canonical PASS (same suites;
smoke commit-stream identical; the 2454→1836 cycle shift proven caused by
ADR-0041's fence-port deletion reordering elaboration — pre-change control
shows 1835 — not by P8). Staged. ADR 0009 written; RenameMap spec note
updated. Plan-gap notes folded into the mechanism text above (ROB consumes
rob_idx at save; min-ext correction). P8 copy deletion pending final
report.

---

## P7 IMPLEMENTATION STATUS (direct implementation, in progress 2026-09-26)

**Architecture decided during implementation (supersedes the analyzer's
"sre_id on issue bundle" and "delete the max_sn scan" specifics):**

- **Position key:** the ROB keeps a per-thread running **allocation
  counter** `_state_alloc_count` (HW: 2-bit window generation + slot index —
  the P8 tag shape; zero seqnum reads). A live entry's alloc position =
  `alloc_count − age(slot)`, `age = (tail − slot) mod max_entries`.
  Absolute positions are captured wherever needed (SRE boundary/youngest,
  squash boundary, checkpoint triggers) and compared as **totals** — this is
  the same role seqnum played but on a narrow key.
- **SRE dict** is now `{state, youngest_pos, boundary_pos}` (seqnum fields
  and the dead `oldest` deleted); `_in_sre_union(tid, alloc_no)`; drain =
  `last_retired_alloc_no ≥ youngest_pos` (retire records
  `_state_last_retired_alloc_no` per retirement). Transition/lowering
  compare captured positions (total order within 4 windows = safe; the
  both-retired corner cases were proven harmless by case analysis).
- **Boundary transport:** every squash origin (trap / squashAfter / IEW
  violation / branch mispredict) ships the **unoffset instruction slot +
  boundary-prev flag** — new bc fields `bc_rename_squash_instr_rob_idx` /
  `bc_rename_squash_boundary_prev` — because the pre-decremented P8 value
  (−1) collides a slot-0 wrap with the empty-ROB sentinel. The ROB/o3_control
  derive `boundary_pos = pos(instr) − prev` (wrap-proof); empty-ROB fallback
  = `_state_last_retired_alloc_no`.
- **Walk:** `RenameROBSquashWalkReq` gains the same (instr, prev) pair;
  SQ_pos derivation in the walk method; walk state carries SQ_pos (index 8
  of the pending tuples) + `_state_walk_sq_pos`. Phase-2 START bound =
  `_state_ckpt_alloc_no` (save: trigger's alloc_no from the insert resp
  `rob_alloc_no`; restore: mispredict → per-slot stored position
  `_state_ckpt_alloc_no_slots[restore_ckpt_id]`; trap → boundary pos).
- **`entry.squash_seq` DELETED (D6)** — field, write, diag reads.
- **IQ issue-time checks** (int_iq 4 sites, mem_iq 2 sites) re-keyed via
  local `_sre_wrong_path(entry, sre)` helper using the shadow meta
  (`boundary_pos` + per-thread `alloc_count`/`tail_ptr`/`max_entries`
  repeated into every shadow entry by `iq_cl.up_distribute_sre_shadow`);
  standalone fixtures without meta fall back to the seqnum comparison
  (never reached at runtime).

**DONE so far:** rob_cl core (state/helpers/SRE/walk/ff squash+retire+drain/
sre_query/ckpt save+restore+per-slot store/stamp delete), interfaces
(walk req, ROBSquashReq, CommitToROBReq, insert resp `rob_alloc_no`,
CkptSave `alloc_no`+`ckpt_id`, CkptRestore `rob_idx`/`rob_idx_prev`/
`restore_ckpt_id`, bc bus instr/prev), commit origins + fire + rob_req,
o3_control bus+walk builder, rename save/restore calls + `_p8_trig_alloc_no`,
iq_cl shadow shape, int_iq, mem_iq.

**REMAINING (in order):**
1. `commit` window export: add `alloc_count` (+max_entries if missing) to
   `rob_read_head` resp → commit Section-7 refresh → bc bus; compute each
   origin's `boundary_pos` there (position travel for the fan-out).
2. **alloc_no as identity payload** (thread like rob_idx): rename
   `ri_inst_*` bundle → dispatch_cl → IQ entry dict → `iq_issue_req` →
   ReadOperand buffers → FU bundles; WB completion buffers; LSQ
   insert_load/insert_store (lq/sq entries already carry rob_idx).
   Rationale: entries must carry their OWN position — snapshots go stale
   for post-redirect entries, which is exactly the max_seqnum-guard bug.
3. **iew fan-out** (`up_control`, iew_cl:808-899): latch
   `pending_ic_squash_pos` (boundary_pos), keep the 5-cluster max scan but
   **position-based** (max entry alloc_no > boundary_pos → `max_sn_pos`;
   plan said delete — deviation reported; deleting needs a new ROB→iew SRE
   channel), pass (tid, boundary_pos, max_sn_pos) to
   `ic_squash_{dispatch,iq,lsq,wb,fu_pool,ro_*}`.
4. Downstream predicates: `dispatch` (D4 = **blanket per-thread drain, no
   predicate**), `int/mem_iq` ic_squash methods (what they do beyond the
   done shadow checks), `lsq_parent/lq_core/sq_store` walks (entries carry
   alloc_no; boundary = boundary_pos; commit-boundary pops → per-retire
   rob_idx equality via ADR-0008 pass-through — entries carry alloc_no so
   pops can also be `alloc_no ≤ last_retired`… decide per site),
   `fu_pool` (window `boundary_pos < an ≤ max_sn_pos`), `write_back`
   (`pending_squash_boundary` → pos; oldest-mispredict prescan → position
   pick), `read_operand_base` ro_* squash methods.
5. `rename_cl` beat classification: per-beat phase bit (plan) or
   position compare vs bc squash pos; held-inst verify item.
6. Compile → 4-ELF gate (baselines: add 2453 / bne 2482 / illegal 4573 /
   lrsc 17416, seed 42, hashseed 1, logs in /tmp/p7base/) → fv-strict →
   merge to canonical as patches onto HEAD → verify → commit.

**GATE (2026-09-26):** full copy compiles; elaboration + first run fixed
through three failure classes (now TRAPS #32: nested-def-in-update-block,
module-level helper scope, builder/factory `alloc_no` kwarg chains).
**rv64ui-p-add PASS exit=1 @2453 cycles — byte-exact pristine baseline.**
bne / illegal / lrsc running. Implementation chain completed: rob_cl core →
interfaces → commit origins/boundary_pos → o3_control → rename
save/restore/beat-phase-bit → iq shadow + int/mem predicates → dispatch D4
blanket drain → iew fan-out (pos latch + max-sn position scan) → lsq
parent/lq/sq walks+pops → fu_pool gates → write_back windows/prescan →
   read_operand marks.

**B2 ROOT CAUSE (2026-09-26, analyzer) — P7 re-keyed the walk's Phase-2
START bound and broke forward replay.** The walk's Phase-2 (replay) start
was re-keyed to read the shared register `_state_ckpt_alloc_no[tid]`
(written by every checkpoint SAVE). On a mispredict, commit issues the
ckpt-restore and the squash/walk request in the SAME cycle, so the walk
reads the LAST SAVE's trigger position (tail-side, e.g. 415) instead of
replaying from the oldest live entry — 415 > SQ_pos (375) ⇒ the start scan
finds nothing ⇒ **Phase-2 emits ZERO beats on every schedule** (walk-beat
census: 485/485 beats phase=1, zero phase=0). Survivors' post-checkpoint
mappings are never re-SET into RenameMap, so a surviving instruction can
commit and free its old phys reg while `spec_map` still holds the
checkpoint's stale value ⇒ `PHYS_REG_INVARIANT DOUBLE-ALLOC` (e.g. P19 at
retire of rob_idx 182) — and the SYMPTOM is schedule-probabilistic while
the DEFECT is schedule-independent. Canonical keys the start on the
REQUEST-carried `rob_squash_walk_ckpt_seqnum`, which the caller leaves at 0
⇒ replay-all-from-oldest-live. **Also a plan deviation:** the P7 site map
marked "Phase-2 START … P8 scope / correct unchanged under P7"; the
implementation re-keyed it anyway — that deviation is the bug.
**Corrected mechanism (in-spec, faithful to canonical):** Phase-2 START =
the oldest live entry (head), stop at `SQ_pos`; the request carries no
checkpoint bound in canonical either (field is always 0), so replay-all is
the canonical semantic. `_state_ckpt_alloc_no` is demoted to a
diagnostic/verification mirror (keeping it as the walk's authority is what
broke this). Do NOT "improve" this by carrying a real ckpt bound — that
would change canonical behavior and is out of P7 scope. Guard: walk-beat
phase census + a full-budget stream check (see B1 note below).
**Consequence for B1:** the earlier "5 missing re-execution writes"
(illegal, first 960 cycles) is exactly what a never-firing Phase-2
predicts — B1's "tooling artifact" verdict compared only the FINAL line at
full budget, not the full stream; after the fix, re-run a full-budget
STREAM comparison (not just the halt line) to settle whether B1 was also
this defect's symptom.

**MERGE ATTEMPT (2026-09-26) — STOPPED by the stop-rule.** The patch
applied to canonical cleanly (22 files, 0 rejects, canonical byte-identical
to the copy after apply; diagnostics stripped first) and the per-file audit
found NO translation error (all changes class a/b; leftover seqnum reads
are the known by-design set). It stopped on the commit-log halt gate:
`rv64ua-p-lrsc` under `tools/diag/commit_log.py` **asserts deterministically
2/2** at `cyc=867` — `rename_map_cl.py:1420 BGE_DBG PHYS_REG_INVARIANT
DOUBLE-ALLOC class=0 phys_regs={16} pend_set=True pend_commit=True` —
while **pristine HEAD halts under the identical env/schedule
(`# HALTED cyc=19273 exit=1`)**. Schedule-dependence confirmed:
`PYTHONHASHSEED=1` → P7 halts (16386, repeatable); `PYMTL3_DETERMINISTIC_SCHED`-style runs halt on BOTH sides (P7 18309, base 19291 → the
documented ±900 tie class). So **B2 is RE-OPENED with a concrete
reproducer** — it is a real, schedule-exposed P7 defect, not resolved by
the sentinel fix (that fix removed one trigger; this schedule family has
another). Canonical was restored to HEAD; nothing staged; the copy
(diagnostics stripped) and `/tmp/p7_merge.patch` remain on disk.
Repro: `cd src/cpu/pyo3 && PYO3_PYMTL3_COPY=<copy> <venv>python3
tools/diag/commit_log.py --elf riscv-tests/isa/rv64ua-p-lrsc` (default env;
note the tool's default `--max-cycles 960` still contains cyc 867).
Most-implicated machinery (per the earlier B2/B1 hypothesis): the Phase-2
replay / checkpoint-restore position path (`_state_ckpt_alloc_no` +
`_state_ckpt_alloc_no_slots` derivation, rename beat-phase + restore
consumption) — root-cause before re-attempting the merge.

**GATE ROUND 4 (2026-09-26) — B1/B2 RESOLVED (both were measurement
artifacts of the commit_log driver's default 960-cycle window).**
> **SUPERSEDED for B2 by the MERGE ATTEMPT note above:** the "not
> reproducible post-fix" conclusion was schedule-specific (PYTHONHASHSEED=1
> clean); the default-env schedule asserts deterministically. B1's
> resolution stands.
- **B1 = TOOLING ARTIFACT, not a P7 bug.** `tools/diag/commit_log.py`
  defaults to `--max-cycles 960`; all "stream" logs were 960-cycle
  prefixes, and the "5 missing final writes" were simply the base being a
  few commit-events further along inside that fixed window (a commit-phase
  rate difference, not lost instructions). With a real budget the copy
  HALTS: `rv64mi-p-illegal` copy `# HALTED cyc=4574 exit=1` — **identical
  cycle and identical final committed instruction as the base (4574)**.
- **B2 = not reproducible post-sentinel-fix.** The single
  `PHYS_REG_INVARIANT DOUBLE-ALLOC` sighting predates the ckpt-sentinel
  fix (round 2, fix 3). Post-fix full-budget runs halt cleanly and
  deterministically on both trees: copy `lrsc # HALTED cyc=16386 exit=1`
  (repeat run: 16386 again), base `17390 exit=1`. Single non-repro is not
  proof — the remote full regression is the watchpoint; the assert args
  (`phys_regs={16} pend_set=True pend_commit=True`) are recorded here for
  any future sighting.
- Cycle-delta note: across drivers the same copy is +892 slower
  (pyo3_run_one) and 1004 faster (commit_log) than base on lrsc — the
  documented schedule/source-layout tie-sensitivity class (add/bne are
  cycle-EXACT in both drivers).
**Fixes F1–F4 applied this round:** F1 boundary-slot-freshness invariant
comment + `[last_retired, alloc_count]` assert at the derivation; F2
`SQUASHING`-SRE **half-range** assert (`alloc_count − youngest_pos <
2·max_e` — the mod-4M wrapping counter is only orderable inside half its
modulus, i.e. 2 windows; an earlier draft said 3 windows, corrected after
the gen-wrap review) + the HW (gen+idx / 4-window / wrap-aware difference)
contract documented in `_rob_sre_query`; F3 near-full-ring stop-shape note
at the §3.5 walk stop (pre-existing shape, preserved); F4 dispatch drain
fails loud on a missing `ri_inst_alloc_no` instead of failing open. The
asserts were exercised by every gate run (illegal/lrsc/add/bne) without
firing.

**GATE ROUND 3 (2026-09-26) — USER DIRECTIVE: seqnum fallbacks removed,
replaced with `raise`.** Every `pos is None → seqnum` fixture fallback is
gone; a missing position is now a loud hard error naming the site. Files
touched: int_iq/mem_iq (`_sre_wrong_path`), dispatch (`_p7_fifo_keep`),
rename (beat classification, serialize-held survival test + DR-twin
position stamping at the insert site), lsq_parent (squash-walk entry),
lq_core (force_ack + commit_loads pop), sq_store (commit_stores canWB
pass), write_back (direct mark, prescan filter, oldest-mispredict pick
now by min-alloc-position, younger-mark, main-loop window, insert-mark),
fu_pool (both ic_squash loops: force-match by `alloc_no == boundary_pos`
+ window), read_operand (mark), iew (SEQNUM max-sn scan DELETED — its
consumers raise now; `max_sn = 0` inert). The only remaining seqnum
reads are by-design (P2 equality identity, P5 positional store-set, P8
checkpoint machinery, latch-as-activity-flags, diagnostics).
**[Superseded in part — see "PHASE 4 CLOSEOUT AUDIT" at the end: sites #2/#3
(LQ violation scan + pending-insert age guard) are a P5 plan-vs-implementation
gap, not by-design.]**
Re-gate after the directive: **add 2453 EXACT, bne 2482 EXACT, illegal
4575, lrsc 18308 — all PASS, no raise fired** (B1/B2 stream findings
from Gate Round 2 remain open).

**GATE ROUND 2 (2026-09-26) — NOT PASSED; MERGE BLOCKED.** Three root-cause
fixes landed during the gate (all kept):
1. **Window-refresh ordering** (commit_cl): `_next_bc_rob_*` (alloc ptr /
   count / max_entries / last-retired) were refreshed in Section 7, AFTER
   the squash origins — origins saw the per-cycle reset zeros, so
   `_p7_boundary_pos` fell back to −1 on EVERY squash; the bc bus delivered
   `pos=-1` everywhere, WB's position windows then marked correct-path
   completions squashed → heads that never execute (`rv64mi-p-illegal`
   wedge @~6000c, first found via LRSC_DEBUG + a runtime probe script).
   Fix: refresh the window state immediately after rob_resp assembly
   (before the origin loop).
2. **Dispatch D4 correction** (see the D4 ruling row): the FIFO holds
   POST-insert instructions; blanket drain orphaned the correct-path head's
   dispatch → position-based keep/drop (`_p7_fifo_keep`).
3. **ckpt_alloc_no boot sentinel −1** (rob_cl, 4 sites): the seqnum world's
   "no checkpoint" sentinel is 0 = *before all*, but position 0 is
   entry-0's real slot; 0-initialized bound made the boot-window Phase-2
   start skip entry 0.

Gate results on the final copy: **rv64ui-p-add 2453 EXACT, rv64ui-p-bne
2482 EXACT** (PASS, byte-equivalent); **rv64mi-p-illegal PASS 4575
(baseline 4573, +2)**; **rv64ua-p-lrsc PASS 18308 (baseline 17416,
+892)**; `cl_checker --fv-strict` **0 violations** (pre-probe).
**Two blockers found by the stream gate (base is byte-deterministic under
PYTHONHASHSEED=1 — proven by a base-vs-base control, 0-line diff):**
- **B1 — rv64mi-p-illegal commit-stream tail divergence:** the copy's
  normalized stream lacks the base's final 5 register writes (pcs
  0x80000008..0x24, x31/x30) and ends its log at a different final retire
  (copy: pc 0x4 seq 1638; base: pc 0x28 seq 1613). Hypothesis trail:
  zero Phase-2 (p2=True) beats were observed for the whole run under the
  P7_BEAT probe (all 314 beats were Phase-3) — i.e., replay never fires in
  the copy. Next: compare rename's `_next_ckpt_seqnum` (walk-req source)
  vs the ROB's `_state_ckpt_alloc_no` authority per squash — the probe
  shows the walk req carried `ckpt_seq=0` while the ROB had already saved
  `seq=1/alloc_no=0` (two authorities disagree at the boot squash: the
  seqnum SENTINEL 0 vs a REAL position 0).
- **B2 — rv64ua-p-lrsc nondeterministic PHYS_REG_INVARIANT double-alloc:**
  `rename_map_cl.py:1420 BGE_DBG PHYS_REG_INVARIANT cyc=870: DOUBLE-ALLOC
  class=0 phys_regs={16} pend_set=True pend_commit=True` — fired once on
  the copy under the commit_log driver; the copy's rerun and base's run
  did not fire it (schedule-dependent, P7 changes source layout → det-sched
  order). A real invariant violation even if schedule-exposed; likely the
  same missed/misclassified Phase-2 replay family as B1.
**Copy-only diagnostics left IN PLACE (env-gated, MUST BE STRIPPED AT
MERGE):** `P7_BEAT_LOG` prints in rename_cl (beat classification),
rob_cl (`P7_P2SCAN` walk inputs, `P7_CKPT_SAVE` save apply). All earlier
probe prints (P7_WB_LOG/P7_DRAIN_LOG/P7_SRE_DIAG variants) were stripped;
`py_compile` clean.

**P7 MERGED (2026-09-26, merge+audit agent) — gate PASS on canonical.** The
`sa-p7-squash-ranges-pymtl3` change set (22 model files, diagnostics already
stripped) was applied onto clean canonical HEAD `9ea90f547d` per-file
(`patch -p0`, 0 rejects, no `.orig`, canonical byte-identical to the copy after
apply, `py_compile` clean on all `o3/` + `o3/interfaces/`). Per-file audit:
every hunk class (a) semantics-preserving re-key or (b) intentional
assert/comment/hard-error (the seqnum-fallback→`raise` directive + F1–F4);
**no SUSPECT**. High-risk semantics verified: `(slot, prev)` boundary
derivation `pos(instr) − prev` (wrap-proof; a pre-decremented `rob_idx−1`
collides a slot-`max_e−1` wrap with the empty sentinel), walk phase bits, D4
keep `alloc_no ≤ boundary_pos` / drop `>` (FIFO-is-post-insert), LQ pop stop
`alloc_no > robhi_alloc_no` / SQ `alloc_no ≤ retire_pos`, WB/FU window
`boundary_pos < an ≤ max_sn_pos` with force-match `==`, and fixture-only raise
reachability.
**NEW site-map scope cross-check:** every re-keyed site was checked against the
P7 site map. The only site the map assigns elsewhere that had been re-keyed is
the walk Phase-2 START (map: "P8 scope … correct unchanged under P7") — the B2
defect. The fix restores canonical semantics (Phase-2 starts at the **oldest
live entry**; the request ckpt bound stays 0; `_state_ckpt_alloc_no` /
`_state_ckpt_alloc_no_slots` are save/restore-maintained **diagnostic mirrors
only** — the walk must not read them), and **no other out-of-scope site was
re-keyed**. (The restore scan's position mirror is P8-adjacent but recorded in
the P7 DONE list as save/restore plumbing; it is a faithful image of
`seqnum > rseqnum`.)
Leftover seqnum reads are by-design only: P2 equality identity, P5 store-set,
P8 ckpt machinery, activity/age flags (commit's IEW age guard
`ic_squash_seqnum ≤ rob_youngest` plus the `_state_youngest_seqnum` /
`_state_committed_seqnum` exports that feed the diagnostic seqnum payload), and
diagnostics. **[Amended by "PHASE 4 CLOSEOUT AUDIT" at the end: the LQ
store→load violation scan (`lq_core_cl.py`) and the same-cycle pending-insert
age guard (`lsq_parent_cl.py`) are functional seqnum age compares, i.e. a P5
gap — the "P5 store-set" label above covers only the store-set tag and the
store-side LFST recompute.]**
**Canonical gate (PYO3_PYMTL3_COPY unset, PYTHONHASHSEED=1, seed 42):** add
2453 / bne 2482 / illegal 4575 / lrsc 19290 — all PASS exit=1 and
**cycle-identical to pristine HEAD** under `PYMTL3_DETERMINISTIC_SCHED=1` (the
default schedule is id/ASLR-random; raw pristine add/bne/illegal/lrsc =
2414/2135/4534/19290). The nominal baselines 4573/17416 did not reproduce for
**pristine either** under this env; merged == pristine is the operative check.
`rv64ua-p-lrsc` under `tools/diag/commit_log.py` default env
`--max-cycles 20000`: 3/3 `# HALTED cyc=17417 exit=1`, zero
`PHYS_REG_INVARIANT`/assert text (pristine control 2/2 `cyc=19171 exit=1`).
`rv64mi-p-illegal` normalized architectural stream vs pristine at 20000 cycles:
206/206 lines, **diff 0** (B1 closed; only schedule-dependent `PERF_COUNTERS`
differ). `cl_checker --fv-strict` run from inside the tree: **No violations
found.** Docs: ADR 0010
(`o3_control/adr/0010-p7-squash-positions-robidx.md`); ROB Block Spec
§3.6.1–3.6.3 amended; `status.md` refreshed. **Staged, not committed** (owner's
decision).

## Cross-fix-conflict map

| Shared surface | P6 | P7 | P8 | Resolution |
|---|---|---|---|---|
| `rob_cl.py` | head export | walk/SRE re-key | ckpt metadata | serialize per D1 order; each implementer force-re-copies canonical first |
| `commit_rob_ifc.py` | head_age_key fields | — | ckpt req/resp rob_idx fields | additive fields; serialize |
| ROB per-thread **alloc-ptr export** (new primitive) | — | consumer (range membership) | consumer (restore CAM age) | first lander builds it, second consumes |
| `rob_sre_query` extension (per-SRE boundary/youngest idx + alloc ptr) | — | owner | — | P7 only |
| `rename_cl.py` | — | beat classification (deferred) | capture/save/restore/trap | P8 first per D1 |
| `commit_cl.py` | pick swap | — | boundary key supply (already holds ic_misp_rob_idx) | additive |

---

## POST-MERGE CONSTRAINT AUDIT (2026-09-26) — no missing constraint

Audit of the merged canonical for under-constrained scheduling (skill
SCHED_BISECT method; the schedule-dependence that exposed B2 made this the
right hunt). Result: **P7 adds/removes ZERO `M(...)<U(...)` /
`U(...)<U(...)` declarations and requires none** — every P7-new same-tick
cross-block pair is already covered by existing edges (verified-present,
falsifiable, with declaration sites): dispatch `M(ic_squash)<U(up_process)`
:1450 (D4 `pending_drain_pos`); WB :1190, ReadOperand :662, FUPool :2419,
LSQParent :2121; IEW `M(backward_ctrl_in)<U(up_control)` :917 (pos latch);
IQ `M(rob_sre_query)<U(up_distribute_sre_shadow)` :954 + per-cluster
`U(distribute)<U(cluster.up_process)` :957-961; o3_control :624-633
(commit→bus→squash_walk→rename chain, covering the new `_next_bc_*` pos
fields); rename :3051-3052 (walk-phase read); rob :2775-2780.
**Single static flag, judged a FALSE POSITIVE:** `PendingVarCheckPass` shows
the P7-new `pending_squash_pos` written by LSQParent `ic_squash` and read by
`up_squash_walk` with no edge *at that pair* — but it is transitively
implied (`U(iew.up_control) < U(lsq.up_process) < U(lq_core.up_process) <
U(up_squash_walk)`): injecting the reverse edge raises `UpblkCyclicError`
(the forward path is already in the DAG), injecting the forward edge changes
nothing (identical cycles), and schedule dumps place `iew::up_control`
before `lsq::up_squash_walk` 10/10. Attribution: **pre-existing latent gap**
— pristine already reports the same uncovered pair for `pending_squash`,
`pending_squash_num`, `pending_squash_tid`, `pending_store_set_squash`; P7
merely adds one variable to it (pass delta pristine 19/14 → canonical
20/15). Do NOT add the redundant declaration (minimality). Empirical:
`PYMTL3_SCHED_PERM_SEED` sweeps show **no observable flip** — canonical is
cycle-identical to pristine per seed (lrsc 19290 across seeds 0-9 vs pristine
0-5; add 2453 / bne 2482 / illegal 4575, seeds 0-3). Residual: the pass's
construct-local-helper blind spot (TRAP #20) and seeds beyond 0-9; cheap next
probe = extend the `dump_sched_hq` order census (no simulation) if a wider
sweep is ever wanted.

Default merge order (D1 rec): **P6 → P8 → P7**, one implementer per problem on
its `sa-{problem}-pymtl3` copy, strict serialization (every problem touches
`rob_cl.py`).

## Adopted recommendations (pending veto)

1. P7 WB oldest-mispredict prescan: live tail export via the rob_sre_query
   extension (not move-into-ROB).
2. P7 commit-boundary LQ/SQ pops: per-retire rob_idx equality via ADR-0008
   pass-through (implementer verifies the pop driver can carry it; else head-arc).
3. P7 rename serialize held-inst: verify rob_idx present post-insert; capture
   from insert resp if not.
4. P6 validation descope to unit tests (no SMT workload exists); SMT bring-up
   separate.
5. P6 ready-gating stays `head_valid`-only; residual `rob_youngest_seqnum`
   reader (IEW age validation) is P7 scope.
6. P8 boot-slot re-seed resets `next_free`; slot 0 exempt from dup-save assert.
7. P8 spec edit fixes stale RenameMap:205; retired-trigger checkpoint hazard
   filed for its own future grill (P8 must not widen it).
8. P7 exit criterion = "no functional seqnum RANGE reads"; P2 owns equality
   reads (plan text corrected accordingly).
9. `robhi_rob_idx` ALREADY EXISTS on ROBHeadInst (P1 plumbing, rob_cl
   `_fill_head_inst`) — the P8 analyzer's "field to add" for trap/squashAfter
   boundary keys is unnecessary; use it as-is.

## PHASE 4 CLOSEOUT AUDIT (2026-09-26) — grep sweep

**Method.** Over `pymtl3/o3/` (excluding `o3-block-tests/`): every code line
(cmt-stripped) containing `seqnum` was filtered to the *functional* shapes —
comparisons (`< > <= >= == !=`), arithmetic, `min/max/sorted(key=)`, and
keyed indexing. Pure assignments, dataclass fields, `to_dict`/`from_dict`,
`_u48` normalisation, and `print`/trace payload are out of scope by the
plan's Phase-0 carve-out (payload kept).

**Result — the functional surface is five sites, in four categories:**

| # | Site | Shape | Ruling |
|---|---|---|---|
| 1 | `commit_cl.py` IEW-squash age guard: `iew.ic_squash_seqnum[tid] <= rob_resp.rob_youngest_seqnum[tid]` | age compare, gates whether the squash is accepted | **By-design (documented)** — the ADR 0001 invariant (`squashedSeqNum <= youngestSeqNum`). Re-keying needs a ROB-exported *youngest position*; no `rob_youngest_pos` exists today → new ROB/interface plumbing. **Filed** (see below). |
| 2 | `lq_core_cl.py` store→load violation scan: `entry["seqnum"] <= pending_violation_store_seq` ("only younger loads can be violators") and `entry["seqnum"] < violator_seqnum` (oldest-wins) | age compare ×2 | **GAP — not what P5 intended.** P5's mechanism text says "Violation oldest-wins: wrap-aware SQ-order distance from the tail"; P5's scope lists `lq_core_cl.py`. The P5 commit (`31098fb056`) touched only `lsq_parent_cl.py` + `store_set_cl.py`; this scan still compares seqnums. But spec §3.4 phrases the predicate itself in seqnums (`le.seqnum < violator.seqnum`) and the `violation_check` CalleeIfcCL carries only `store_seqnum` — so re-keying = **spec §3.4 amendment + a store-position transport + a grill**. |
| 3 | `lsq_parent_cl.py` same-cycle pending store/load age guard: `pending_insert_store_seqnum < pending_insert_load_seqnum` (the rvc-freeze fix) | age compare ×2 | Same class as #2: the pending insert slots carry no alloc position; needs dispatch→LSQ position plumbing. **Filed** with #2. |
| 4 | Activity/validity **flags**: `iew_cl.py` `if seqnum > 0` (ic_squash latch) and WB `state_squash_boundary[tid] > 0` / `pending_squash_boundary[tid] > 0` | read only as "window active" booleans; every functional comparison behind them is position-based (`..._pos is not None`, position windows) | **Accepted as-is; prune candidate.** Equivalent position-only flag exists, so these can be retired with the dead-plumbing batch. |
| 5 | Equality/identity: `lsq_parent_cl.py` P3 recycled-slot guard `entry["seqnum"] == slot["seqnum"]` | equality | **By-design** (P2 owns equality identity; P3 demoted it to an assertion-grade guard). |

Diagnostic payload only (no functional read): `ckpt_seqnum`,
`ckpt_restore_seqnum`, `rob_squash_walk_ckpt_seqnum` (request field read only
to build the walk response's seqnum payload), `robhi_seqnum`, `_state_youngest_seqnum`
/ `_state_committed_seqnum` (exported for the diagnostic payload).

**Verdict.** The plan's exit criterion — "no functional seqnum **range** reads"
— held for P7's scope (all squash-range predicates are positional; verified in
the merged gate). The **goal statement** ("seqnum is debug-only") is *not* fully
reached: sites #1–#3 are functional **age** comparisons, and #1 is an explicitly
accepted leftover while #2/#3 are a P5 plan-vs-implementation gap that the
earlier "by-design (P5 store-set)" shorthand mis-described (P5's positional
ruling covered the store-set tag and the *store-side* LFST recompute; the
*LQ-side* scan was left on seqnum).

**Filed (needs a grill before any code):** re-key the LSQ violation-scan age
predicates (#2) and the pending-insert age guard (#3) onto allocation
positions — LSQ spec §3.4/§1.1 amendment, `violation_check` payload extension,
and a distance-bound analysis (a load and the overlapping older store can be
farther apart than the ROB half-window in principle, so the raw-`rob_idx`
half-range rule is not automatically sound; this is the decision the grill must
settle). Also filed with it: expose `rob_youngest_pos` to retire #1.

**Docs touched in this pass:** ADR 0034 amendment (range key → ADR 0010),
`commit_rob_ifc.py` ckpt save/restore docstrings, `iq_issue_ifc.py` `squashed`
field, `rob_cl.py` ckpt save/restore docstrings + walk header, `write_back_cl.py`
insert-mark comment, `commit_cl.py`/`lq_core_cl.py`/`sq_store_cl.py`/
`lsq_parent_cl.py` commit-pop comments.


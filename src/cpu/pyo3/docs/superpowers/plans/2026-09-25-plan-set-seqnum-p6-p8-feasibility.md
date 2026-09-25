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
| D4 | P7 dispatch-FIFO skid filter | **RULED (user)** | Blanket per-thread drain: every instruction of the squashed thread NOT in the ROB is squashed (sound — the boundary is always in-ROB, pre-ROB is always younger). No bb_idx filter, no count cut, no seqnum. Verify: FIFO holds only pre-insert instructions; per-thread scoping; decode-side refill. |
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

## Cross-fix-conflict map

| Shared surface | P6 | P7 | P8 | Resolution |
|---|---|---|---|---|
| `rob_cl.py` | head export | walk/SRE re-key | ckpt metadata | serialize per D1 order; each implementer force-re-copies canonical first |
| `commit_rob_ifc.py` | head_age_key fields | — | ckpt req/resp rob_idx fields | additive fields; serialize |
| ROB per-thread **alloc-ptr export** (new primitive) | — | consumer (range membership) | consumer (restore CAM age) | first lander builds it, second consumes |
| `rob_sre_query` extension (per-SRE boundary/youngest idx + alloc ptr) | — | owner | — | P7 only |
| `rename_cl.py` | — | beat classification (deferred) | capture/save/restore/trap | P8 first per D1 |
| `commit_cl.py` | pick swap | — | boundary key supply (already holds ic_misp_rob_idx) | additive |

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

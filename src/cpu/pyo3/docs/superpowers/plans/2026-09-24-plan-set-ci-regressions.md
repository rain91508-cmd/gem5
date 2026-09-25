# Plan-set — CI regression fixes (commit 7313e2b56c, 2026-09-24)

Authoritative input for Phase-2 implementers. One section per problem, plus a
top cross-fix-conflict section. Mechanisms are the analyzers' functional specs;
implementers translate them to code and may NOT change the mechanism.

CI report: `pyo3-ci#35948494932`, 12/2813 not passing. Commit `7313e2b56c`
(= HEAD). Four Phase-1 analyzers ran on isolated copies under `sa-*-pymtl3/`.

Repro harness (all analyzers used it):
`cd src/cpu/pyo3 && PYO3_PYMTL3_COPY=<copy> PYMTL3_SEED=0 PYTHONHASHSEED=0
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=<perm>
/home/chenpeng/gem5/venv/bin/python3 _run_one_test_worker.py <elf> --max-cycles <cap>`

---

## GRILL CONSENSUS (2026-09-24, user rulings) — supersedes the P3/P4 sections below

**Scope:** fix all now, verify together. P1 already merged (5 stale markers removed).

**P3 + P4 are ONE change: "corrective BTB update policy," aligning code to ADR-0047
§6/§8. No new ADR** (treated as code-vs-spec; the misleading `installs TWICE /
re-attempt the install` comment in `_btb_install_allowed` is corrected, not codified).
The earlier producer-demote and fetch/decode-defensive options are DROPPED — fix at the
root (the install) so the phantom `(taken,0)` record is never created.

Mechanism (authoritative for the implementer):
1. **Gate the install** (`_btb_install_allowed`, `bpred_unit_v2_cl.py:332`) to
   `type-1 corrective ∧ resolved-taken ∧ (BTB-MISS for a new-address allocation)`.
   - Promote = BTB-miss ∧ taken → allocate a new cell (as today).
   - BTB-hit whose target was wrong → update the existing cell **in place** (no new
     slot); a hit that is already correct installs nothing.
   - Resolved NOT-taken → install nothing.
2. **Plumb `bpu_squash_btb_miss` onto `BPUSquashReq`**, populated at the corrective
   origins from the branch's predict-time BTB residency (`dec_bpu_btb_miss`):
   P1 commit-origin `bac_v2_cl.py:606-643` and P3a decode-origin `:680-696`.
3. **`btb_v2_cl._write_cell`**: when the target cell's current record is
   `valid ∧ is_valid ∧ _wants_slot` and the incoming record also `_wants_slot`, REUSE
   `old.slot` and write only the target payload (never call `_first_free_slot`); only
   allocate when the consumption class changes / cell was empty. (Restores the §3.6
   `needed ≤ cfg_slots` invariant → fixes the ziccid pool-exhaustion assert.)
4. **Correct the `branch_type`** on every install from the resolving DynInst, so a
   DirectCond's effective `_slot_type` is COND (wants a slot, not always-taken) and the
   `(taken, _wants_slot=False, target=0)` phantom is unconstructible.

**Validation (merged P3+P4):** assert `rv64uziccid-p-ziccid` `exit==1` (perms {493934621,
0} + sweep 0..9); the 4 v-mode tests (`rv64uzba-v-sh{1,2,3}add_uw`, `rv64ui-v-and`)
`exit==1` at ≥2 perms; guards `rv64uzba-p-sh1add_uw` / `rv64ui-p-and` / `rv64ui-p-add`
still PASS; `run_all_rv64vv.sh 1800 60000` no new fails; BTB/BACV2/BPredUnitV2 block
suites; drive the phantom `(taken,target=0)` count → 0. **TDD:** add a `test_btb_v2_cl`
case (fill a set pool to 16, issue a same-address slot-consuming re-install → asserts
in-place reuse, no new allocation, slot id preserved) and an install-gate case (a
resolved-not-taken and a BTB-hit-correct corrective emit no install).

**P2 (lrsc):** DEFERRED. After P3+P4 merges, re-run `rv64ua-{p,v}-lrsc`; only if still
deadlocked, open a dedicated implementer to bisect `99fa4646bf`'s redirect/refetch path
(taken redirect into an LR-headed loop block never refetched → ROB drains). Fix the
stale "lrsc = slow-but-passing" budget framing in status.md / runners when touched.

---

## RESOLVED (2026-09-25 grill) — P4 v-mode ghost record: way exclusivity + prediction-record law

Supersedes the phantom-taken/`btb_miss`-gate mechanism above. Re-traced cause: a
BTB **way is re-tagged for a new window while the previous tenant's per-offset
record cells survive**, so a read of window `0x2ea0` returns a ghost record
(`valid=1 br_type=7 is_valid=0 slot=0 target=0`) that was never installed for
that window. Because class 7 is "always taken", `predict_ft` emits
`(terminal_idx>=0, taken=1, pred_target=0)`; `build_inst` substitutes `pc+4`
while keeping `pred_taken=True`; Decode `_check_early_mispredict` Case 2 turns
that contradiction into an architectural resteer to the statically-decoded taken
target = the `fail:` label. All four `-v-` ELFs have their final compare at the
same user VA `0x2eac` (window `0x2ea0`, offset 6) — one trigger, four symptoms.
Ghost appears at cycle 2627; the legitimate `br_type=4 tgt=0x2f04` install does
not land until cycle 9739. **The prior "IEW-origin install mis-stamped a
DirectCond" diagnosis was wrong** — that install is correctly stamped and lands
after the fatal predict, which is why the landed not-taken guard changed nothing.

**Rulings:**
1. **Always destroy cells on re-tag.** Whenever a way is assigned a new window
   tag, its 16 record cells and their pool-slot claims are destroyed **in the
   same cycle**, regardless of whether admission needed an eviction for slot
   pressure. Rejects both "keep lazy evict + filter at read" (adds a per-record
   window-identity field — treats the symptom) and "guard the re-mark only".
2. **Assertion:** a record whose class consumes a target slot but which holds no
   slot claim (`slot=0` / `is_valid=0` / `target=0`) is a should-never-fire state.
   The producer-side `terminal_idx>=0 ∧ pred_target=sentinel` assert was NOT
   selected separately — it is covered by ruling 3's demote.
3. **Both mechanisms in one round** — way exclusivity AND the prediction-record
   law: a target-less taken terminal is **demoted to not-taken at the producer**;
   `build_inst` may never pair `pred_taken=True` with `pred_pc=pc+size`; and
   Decode may not issue an architectural resteer whose prediction the resolver
   will not be compared against.
4. **Housekeeping:** strip the now-orphaned `bpu_squash_btb_miss` field (no
   producer, no consumer, and its promote-gate was withdrawn by the 2026-09-25
   "all ANB" ruling). Keep the `_do_btb_install(taken)` guard as §3.5 alignment.

**Spec amendments required (this is a real gap, not a code slip):** BPredUnit v2
§1.1/A-3 + §2.4 must forbid `(terminal_idx>=0 ∧ pred_target=sentinel)` — as
written, any legitimate Return/Indirect whose RAS/iPred misses emits it legally —
and no BTB spec rule currently states that re-tagging a way destroys the prior
tenant's records (§3.6 addresses slot pressure only). One ADR covering the
prediction-record contract alongside the commit-release law from §P2.

**Validation:** the 4 `-v-` ELFs at >=2 perms must reach `exit=1`; guards
`rv64uzba-p-sh1add_uw` / `rv64ui-p-and` / `rv64ui-p-add` / `rv64ui-v-beq`
(PASS@15505 today, must not regress) / `rv64uziccid-p-ziccid`; BTBv2 / BACV2 /
BPredUnitV2 block suites run from inside the copy (Trap #30). Success
fingerprint: phantom `(taken, target=0)` count at a user-test PC -> 0.
Full `-v-` regression is the remote farm's, not local.

---

## RESOLVED (2026-09-25 grill) — P2 lrsc row-strand: commit catch-up release

Supersedes the "lost redirect" framing in §P2 above. Root cause: not a lost
redirect — `bacPC` DOES land on the loop target and `predict_ft` is refused
forever by `hist_full` because the 32-row arena is pinned by rows that have no
instruction left to commit. Measured on the fixed tree: `alloc_total=113`,
`rel_commit=67`, `rel_squash=14` FROZEN across ~40 loop iterations,
`live_rows=32` with `rob_count=0`; 15 accepted correctives reclaimed nothing.

**Design decisions (rulings):**
1. **No row reuse.** Every squash/resteer takes the **ANB** path; deciding
   whether a row may be re-armed for a refetch is intractable, so it is not
   attempted. Reuse-removes-strand was explicitly withdrawn — the strand is
   instead handled by (2).
2. **Commit release becomes a catch-up walk with a retained target.** Add a
   per-tid latched last-commit `bb_idx` **L**. On reset `L = invalid (None)` and
   the release path is INERT until the first commit establishes a valid `L`. Each
   commit carrying a valid `bb_idx` sets `L := bb_idx`, then frees head rows
   **while `head != L`**, terminating on agreement or an empty arena ("until
   commit and head agree" = that row is still under commit). This replaces
   §3.3's *"One head row per commit / the head advances one per releasing
   event"*, which is the rule that fell behind (113 vs 67+14) and deadlocked.
   `L` belongs to the **commit release path only**; a new commit always overrides
   it, and the **squash release path never touches it**.
3. **Validity:** a valid `L` **must be reachable from the head — write the
   assertion.** Not reachable ⇒ stale slot aliasing (F-57: pool slots are
   recycled) ⇒ must fail the run, never drain.
4. **Bound:** free at most `max_releases_per_cycle` rows per cycle and **resume
   from the retained `L` on later cycles** — the latch is what makes the walk
   re-entrant, and it keeps the walk RTL-translatable. Unbounded one-cycle drain
   is rejected.
5. **Precondition (load-bearing):** **every commit carries a valid `bb_idx`** —
   BAC §0.1 req 4 / §3.3's strong form. The `robhi_bb_idx is None` and
   `else -1` tolerances become should-never-fire.
6. **New detector:** a **cycle-driven** forward-progress assertion (arena
   saturated ∧ predict refused ∧ ROB empty ∧ no pending squash) — the existing
   three instruments are all commit-event-driven or gated on `live_n >= depth`,
   so this exact state reads 0 on all of them (`release_accounting_residual` is
   an identity and can never fire; the orphan assert is sampled only after halt,
   which a deadlock never reaches).

**Also withdrawn from earlier drafts:** "make hist list position the anchor
domain" (the SM is a linked list; `squash_to` already frees by walking links, so
the index/position distinction was a false problem — the real question is only
whether an externally supplied anchor index is correct for the squash/resteer);
the generation-tag as a *requirement*; the "free-all anchor mode"; sourcing the
anchor from the hist list.

**Open detail for the implementer:** whether the squash-path anchor also gets an
explicit validity assertion under (5), and the exact cycle threshold for (6).

**Correction to ruling 3, accepted 2026-09-25 at merge.** The clause "`build_inst`
may never pair `pred_taken=True` with `pred_pc=pc+size`" is **not a valid
invariant** and the decode-side guard written from it was reverted: a branch can
be **legitimately taken to its own next instruction**, so suppressing that shape
breaks `FrontEnd/test_frontend_v2_compose.py` (FTQ head-cache re-push). The
operative law is the "i.e." gloss, which the two producer sites already satisfy
**by construction**: exactly one `{taken, target}` pair is produced at predict, is
the pair that steers fetch, is propagated verbatim onto the DynInst
(`fd_inst_pred_pc → dr_inst_pred_pc → rename → dispatch`), and is the pair
compared at resolve. `build_inst`'s `else pc+4` substitution is still removed —
that substitution *invented* a target, which is distinct from forbidding the
value. Any future decode-side guard must be formulated so it cannot suppress a
`target == pc + inst_size` taken prediction.

Ruling 2's assertion likewise gates on **consumption class** (`_wants_slot ⇒
is_valid ∧ slot >= 1`), not on `target != 0` — several existing tests install
`DirectUncond` with `target=0` at a genuinely claimed slot, and a target-based
predicate would have wrongly failed them; a negative-control test pins that
metadata-only (return/indirect) records still read clean through the same gate.

Ruling 3's producer demote legitimately invalidated two predictor **fixtures**
(`test_terminal_is_the_lowest_taken_record`,
`test_only_records_up_to_the_terminal_push_history`), both of which constructed a
taken terminal with `target=0` — precisely the state this ruling outlaws. Their
**assertions are unchanged**; only the fixture's terminal record gained a real
target. Acceptable, and recorded because it touches pre-existing tests.

---

## GRILL ROUND 2 (2026-09-25, post-merge) — release law, stale tests, dead surfaces

**Release law (replaces §1.4's equation).** Two mechanisms, by ownership:
1. A squash/resteer frees the YOUNGER rows of hist + ckpt, and the whole
   pipeline — FTQ, Fetch, Decode, Dispatch, IEW — squashes the instructions
   younger than the causing instruction. Same event, two halves.
2. A row whose BB has **no on-the-fly instruction left** is then released by
   the commit **catch-up** walk (the retained-`L` walk above), because it is
   older than the commit cursor by the time it empties.
Caveat recorded for honesty: on the pre-fix lrsc geometry the stranded rows sat
**younger** than `L`, so (2) could not have reached them; what actually cured lrsc
was the anchor fix making (1) effective for the first time (`rel_squash` 14 → 1357,
`lr_committed` 40 → 1025, PASS @19290). (2) remains the backstop, unproven for the
younger-than-`L` shape. Do not cite the catch-up walk as sufficient on its own.

**Stale BACV2 tests (14, verified stale not regression).** Resolve by ASSERTING the
new contract: an absent/negative/unreachable anchor RAISES. Rewrite the four
anchor-semantic cases (invalid anchor, FTQ-oldest fallback ×2, resteer-carries-no-bb_idx)
to expect failure; delete the drain-leg cases (P5 is gone, `bc_drain_stall` has no
producer).

**Dead surfaces deleted (2026-09-25, landed).** Three, not two:
- BAC `ftq_oldest_bb_idx` → `FTQ.get_oldest_bpu_anchor()` caller port: zero
  consumers after the anchor law. The FTQ callee itself and its FTQ block tests
  stay (mechanism intact, anchor *role* retired — delta §1).
- `dec_bpu_btb_miss`: the field on both `DecodeBPUCorrectionReq` and the
  `bac_ctrl_ifc` bus, its `to_dict` entry, the Frontend copy, and decode's two
  resets. `TestMemberBtbMissStaysDead` now asserts the field's **absence** (the
  `k_cnt` convention). That file's header also carried a claim contradicting
  delta §3.1 — "a leading member whose actual direction is taken is caught by
  Case 2" — corrected: Case 2 is gated on `isUncondControl ∨ pred_taken`, so a
  predicted-NT conditional is resolve-time, which is what
  `TestLeadingMemberTakenDetectedByCase2` pins in its two arms.
- BAC `ftq_invalidate` → `FTQ.invalidate_ifc` caller port, **found during this
  sweep**: zero call sites, and v1's `invalidate_ftq` resteer flag never landed
  in v2 (no such field exists anywhere under `pymtl3/o3/`). BAC v2 §1.2 and the
  §1.4 request list corrected. `bc_drain_stall` is *kept* on the bundle (its
  producer `frontend_cl.py:221` is live) but BAC no longer reads it; recorded
  in §1.5.

**RESOLVED (2026-09-25 grill) — the OPEN residency item above.** Closed by
DERIVATION, not by plumbing: BPredUnit v2 §3.5 **condition 5b** filters a
DirectCond install request on predict-time BTB residency, derived from the anchor
row's `ft_wbase` + `ft_bitmap` (window test first — `_member_ft_off` clamps
out-of-window PCs to offset 0 and would read a false "resident").
`fd_inst_is_member` is NOT plumbed. Ruled with the exposure left open, per user
decision: a resident record holding a **wrong target** can then never be repaired
by an install — every target-repair case is resident by construction, because the
terminal's offset is in `ft_bitmap` — so Decode Case 2 keeps redirecting fetch
correctly while the record stays wrong until the window is evicted. Grounds for
accepting: after in-place slot reuse + way-exclusivity the case should be
unreachable. **If a DirectCond ever re-mispredicts with a stable, non-evicting
window, lift condition 5b first.**
Still outstanding: a pinning test for `_btb_resident` (exposed as
`BPU.btb_resident`), and the 14 stale BACV2 tests above — 8 drive the deleted
drain leg and ~20 script `ftq.oldest_bb_idx`, which nothing reads now.

---

## Cross-fix conflict map (drives merge order)

P3+P4 merged into one section (`btb_v2_cl.py` `_write_cell` + `bpred_unit_v2_cl.py`
`_btb_install_allowed`/`_make_btb_update_req` + `bpred_unit_v2_cl` squash-req producer
and `bac_v2_cl.py` corrective payload). P2 (`bac_v2_cl.py`/`ftq_cl.py` redirect) is the
only remaining conflict partner, now serialized AFTER P3+P4.

| File | P1 | P2 lrsc | P3 ziccid | P4 v-mode |
|------|----|---------|-----------|-----------|
| `o3-block-tests/Testbench/test_o3_core_v2.py` | EDIT | | | |
| `o3/btb_v2_cl.py` | | ? | `_write_cell` slot reuse | record type stamping (`_write_cell`/`_do_btb_install`) |
| `o3/bac_v2_cl.py` | | redirect refetch (P0/P5 drain) | | corrective branch_type (`:610-630`) |
| `o3/ftq_cl.py` | | FTQ reallocate-on-redirect | | FTQ `(taken,0)` terminal |
| `o3/bpred_unit_v2_cl.py` | | | | `predict_ft` step-4 target mux |
| `o3/per_thread_fetch_cl.py` | | | | `build_inst` `pred_pc` fallback |
| `o3/decode_cl.py` | | | | `_check_early_mispredict` Case 2 |

Shared surfaces: **P3 ∩ P4 on `btb_v2_cl.py`** (both center on `_write_cell`);
**P2 ∩ P4 on `bac_v2_cl.py`/`ftq_cl.py`** redirect/resteer path.

**Relationship to establish in Phase 2 (do not assume):** P4's phantom-taken and
P2's lost-redirect both live on the v2 redirect path and both were introduced by
`99fa4646bf`. It is plausible the P4 root cause (wrong branch-type stamp → phantom
taken) is a sibling of the P2 redirect defect. The P4 implementer must report whether
its fix also clears `rv64ua-{p,v}-lrsc`; if so P2 and P4 MERGE AS ONE.

**Assigned merge order:**
1. **P1** — test-only, no conflict. Merge independently/first.
2. **P4** — the frontend redirect/type-stamp root-cause candidate; lands before P2/P3
   so they inherit its `bac/ftq/btb` changes.
3. **P2** — re-copy canonical (now containing P4) and check whether lrsc already passes;
   fix only the residual redirect-refetch if it does not.
4. **P3** — re-copy canonical (containing P4's `btb_v2_cl.py`) then apply the localized
   `_write_cell` slot-reuse. If P4 already reworked `_write_cell` stamping, re-verify the
   exhaustion repro still trips before editing.

---

## P1 — stale `xfail(strict)` markers in `test_o3_core_v2.py` (block-Testbench)

**Symptom:** 5 tests report `[XPASS(strict)]` = FAIL. The `@pytest.mark.xfail(strict=True,
reason="L9b ACCEPTANCE SCAFFOLD ... F-42 ...")` markers were written while F-42 (v2
BAC/BPU `hist_full` livelock) was open; the v2 core now executes `rv64ui-p-add` to
`exit==1`, so they pass and strict-xfail flags them.

**Root cause:** stale acceptance-scaffold markers (BAC/BPU v2 landed; F-42 fixed).

**Affected:** `o3-block-tests/Testbench/test_o3_core_v2.py` only. Non-degeneracy confirmed:
pytest-in-copy → `7 passed, 1 xfailed`; `_run_one_test_worker.py rv64ui-p-add` → `exit=1`;
sweep seeds {0,1,2,3,7} all `halted=1 exit=1 predicted_ft=992`, `store_committed=1`.

**Mechanism (authorized):** DELETE the 5 stale `xfail(strict=True)` decorators, weaken
nothing:
`TestElfOnV2Core::{test_rv64ui_p_add_passes_on_v2, test_v2_core_commits_instructions_and_retires_stores}`;
`TestNackChainOrdering::{test_elf_reaches_exit_on_every_schedule_seed, test_no_seed_stalls_the_frontend, test_the_sweep_actually_executed_the_frontend}`.

**Flags / NOT in scope:** the 6th marker on
`TestCoreBuildsV2Frontend::test_v2_core_exposes_the_testbench_surface` is **legitimately
still red** — `O3CoreCL` genuinely dropped the external port `decode_to_rename` after the
v2 swap (real defect, currently masked by xfail, not a CI failure). Its reason string is
stale (names F-42, wrong cause). User decision: leave as-is this session, or open a
follow-up. Do NOT promote this marker.

**Repro/validate:** `cd <copy>/o3-block-tests/Testbench && pytest test_o3_core_v2.py -v -rX`.

---

## P2 — `rv64ua-p-lrsc` / `rv64ua-v-lrsc` TIMEOUT (hard deadlock)

**Symptom:** both TIMEOUT even at `--max-cycles 200000`, schedule-INDEPENDENT (perm 0 and
reported perms behave identically). Not a cycle-budget issue. LSQ LR/SC reservation is
healthy — SCs SUCCEED (confirmed via commit log).

**Root cause:** after ~40 iterations of the LR-headed loop, a TAKEN branch
(`0x80000210 bnez a1 -> 0x800001fc`) resolves/commits but the v2 frontend never refetches
the redirect target; the ROB drains to empty (`rob_free=192, retire_cnt=0`) and nothing is
re-dispatched → permanent stall. Same cause both modes; `-v-` only runs the identical loop
under Sv39.

**Affected:** v2 frontend BAC/FTQ refetch after a taken control transfer whose target block
begins with an LR — unified-squash path (`bac_v2_cl.py` redirect/resteer anchors; `ftq_cl.py`
reallocate-on-redirect). Introduced `99fa4646bf` (baseline `aa4c9f9a3e` passed @51K/136K).

**Mechanism (functional spec):** Restore invariant — *when a taken branch resolves/commits
with target T, the frontend must (re)issue a fetch for T and deliver it to the ROB; the ROB
must never be left permanently empty with a redirect-to-T outstanding.* Concretely BAC/FTQ
must not lose / fail-to-reallocate the fetch target for a redirect into a
reservation(LR)-headed block (the same "FTQ flushed whole-thread / redirect PC lost / pool
pinned" hazard already cited for `rv64ui-p-{sb,sh,sw}`).

**Status-staleness flag:** `LRSC_CYCLES=60000` / `VV_CYCLES` framing and status.md's
lrsc budget present lrsc as "slow but passing"; that is now false — it hard-deadlocks.

**Repro/validate:** p/v-lrsc halt `exit==1`; regression `rv64ua-{p,v}` (19 each), `rv64ui-{p,v}`
(esp loops + sb/sh/sw), block FrontEnd/BAC/FTQ + LSQ (SQStore/LQCore/LSQParent).

**Flags:** hard decision — is P2 a distinct defect or the same lost-redirect as P4? Resolve
before implementing separately. If P4's fix clears lrsc, drop P2.

---

## P3 — `rv64uziccid-p-ziccid` ERROR (`BTBv2CL` slot-pool exhaustion assert)

**Symptom:** deterministic Python `AssertionError` before halt, at BOTH perms (schedule-
independent). `rv64uziccid` = Ziccid self-modifying-code coherence test (fence/.balign/
`fence.i`); it needs NO new instruction/CSR — crash happens before any unsupported decode.
NOT a harness/xfail candidate.

**Root cause:** `btb_v2_cl.py::_write_cell` (canonical ~`:763`) allocates a fresh target-slot
via `_first_free_slot` on EVERY slot-consuming write and never reuses the slot bound to the
cell it overwrites. When set 0's 16-slot pool is exactly full (all 16 `.balign 8192` windows
alias to set 0: `index = win % num_sets`, `256 % 16 == 0`) and the incoming install is a
way-tag-hit RE-install of the same branch at a cell that already holds a slot,
`_group_need` correctly yields `needed=0` (reuse semantic) → no eviction → `_first_free_slot`
returns 0 → `assert slot > 0` fires.

**Affected:** `o3/btb_v2_cl.py`: `_write_cell` (+ `_group_need`/`_holds_slot`/`_first_free_slot`
/`_apply_installs` in `up_process`). Introduced `99fa4646bf` (added btb_v2_cl.py).

**Mechanism (functional spec):** In `_write_cell`, when a slot-consuming install overwrites a
cell whose current record is `valid ∧ is_valid ∧ _wants_slot` AND the new record also
`_wants_slot`, REUSE the existing slot (`newrec.slot = old.slot`; write only the target
payload); only call `_first_free_slot` when the consumption class changes (empty/metadata-only
→ slot-consuming, or direct→indirect/return). Restores agreement between `_group_need`'s
"already-holds-slot ⇒ doesn't count toward needed" and actual pool consumption, so occupancy
moves by exactly `needed` and the §3.6 `needed ≤ cfg_slots` bound holds.

**Repro/validate:** `rv64uziccid-p-ziccid` `exit==1` at perms {493934621, 0} + sweep 0..9;
`rv64ui-p-add` baseline; BPredUnitV2 `test_btb_v2_cl.py` (add a TDD case: fill set 0 pool to
16, issue a way-tag-hit re-install at a slot-holding cell, assert it lands with no new
allocation and preserves the same slot id).

**Flags:** not a spec gap — §3.6 (`needed = slot-requiring records new/without slot`) pins the
reuse interpretation. HW-friendly (target reg-file write-through). The alternative
(count re-install as new to force eviction) contradicts the spec; do not take it.

---

## P4 — `rv64uzba-v-sh*add_uw` + `rv64ui-v-and` FAIL (phantom taken/target=0)

**Symptom:** ONE cause for all 4. Deterministic (`exit=69`/`cycles=15521` identical across 3
perms; `exit=45`/`15586` for v-and). p-mode variants PASS. Wrong tohost (control-flow), NOT
datapath / LSQ / TLB / schedule race.

**Root cause:** the v2 BPU emits `(terminal_idx>=0, pred_target=NO_PRED_TARGET=0, taken=True)`
for a *direct conditional* (`bne a4,t2,fail`). The FT record was mis-stamped class 7
(`IndirectUncond`), so `_is_always_taken_class` forces `taken_mask=1` and BTB
`_wants_slot=False` → target reads 0. `per_thread_fetch_cl.build_inst` silently substitutes
`pred_pc = pc+4` while keeping `pred_taken=True`; `decode_cl._check_early_mispredict` Case 2
then reads `(taken, fall-through-target)` as a REAL mispredict and resteers fetch to the
statically-computed taken target = the `fail:` label. The resolve-time check compares against
the same pc+4-corrupted pred so it cannot undo it (`mispredict=False`); the fail path retires
and writes the wrong tohost. Values are correct; only control flow is wrong (both ELFs die at
PC `0x2eac`). The wrong class-7 stamp on a DirectCond record comes from the IEW-origin
corrective install (`bac_v2_cl.py:610-630`) leaving `branch_type` unstamped (only
`commit_cl.py:1075` writes `bc_misp_inst_branch_type`).

**Affected:** `bpred_unit_v2_cl.py::predict_ft` step-4 target mux; `btb_v2_cl.py` record
`br_type/is_indirect` stamping; `per_thread_fetch_cl.py::build_inst` `pred_pc` fallback;
`decode_cl.py::_check_early_mispredict` Case 2; `bac_v2_cl.py:610-630` corrective branch_type.

**Mechanism (functional spec):** Restore invariant **"a TAKEN prediction always carries a
usable target."** Three coordinated legs:
1. **Producer (BPU):** if `terminal_idx>=0` and the target mux yields `NO_PRED_TARGET` for a
   class whose target is not RAS/iPred-supplied, DEMOTE the terminal to not-taken
   (`terminal_idx=-1`, sequential `next_pc`) rather than inserting `(taken=1, target=0)` into
   the FTQ.
2. **Root (BTB stamp):** a corrective install must take `branch_type` from the resolving
   DynInst (IEW path currently leaves it unstamped) so a direct branch never carries an
   indirect class.
3. **Defensive:** `build_inst` must NOT pair `pred_taken=True` with `pred_pc=pc+size`; and the
   resolve-time mispredict check must compare against the RAW FTQ prediction so a wrong
   frontend resteer is always correctable at execute.

**Classification:** REGRESSION `51f6c76fa7`(PASS@19238) → `99fa4646bf`(FAIL@33969) →
HEAD(FAIL@15521). I1 fix `67512727f3` only shortened the wrong path; did not cause/mask it.
The known deferred `-v-` bpred gap is a *performance* gap that still returned exit=1 — this
reaches a WRONG tohost, so raising the cap is irrelevant.

**Repro/validate:** the 3 uzba + rv64ui-v-and assert `exit==1` at ≥2 perms; guards
`rv64uzba-p-sh1add_uw` / `rv64ui-p-and`; `run_all_rv64vv.sh 1800 60000`; BPU/BACV2 block
tests from inside the copy; drive `[BPU_NOTARG]` phantom-taken-target0 count 179 → 0; watch
`mispred_squash`/`all_squashes`.

**Flags — GRILL REQUIRED:**
- **SPEC GAP:** BPredUnit v2 §1.1/A-3 defines `pred_target=0` as the terminal-less sentinel,
  but `predict_ft` step 4 can return `pred_target=0` WITH `terminal_idx>=0`. No invariant
  forbids "terminal ⇒ target≠0"; `i1_violation=0` so it is silently legal. Needs a spec ruling
  (+ likely a model ADR).
- **HARD DECISION:** fix at producer (BPU demote) vs fetch attach vs Decode Case 2 — differ in
  coverage and in BPU training (`_initiate_decode_squash` trains `branch_taken=1` on the
  phantom, self-perpetuating it). Also whether §2.4 / ADR-0042 "force every non-cond class
  taken" should apply to a record whose type was never stamped.
- **HW-UNFRIENDLY:** `(pred_taken=1, pred_target=pc+4)` is a state no real BTB produces; the
  `else pc+4` fallback invents it.
- Analyzer tooling note: `diff_spike.py`/`commit_log.py` gave a BOGUS first-divergence (drops
  x0-dest instructions); used `BGE_DEBUG` `[CMT_COMMIT]` lossless retire stream instead.

---

## GRILL ROUND 3 (2026-09-25): the law made absolute, and a resteer that was a duplicate

**Ruling.** The anchor law is **absolute**: every squash AND every resteer names
the row of its causing instruction, and an absent / negative / unreachable value
FAILS the run. The anchor-less P0-A path (resteer = "FTQ + bacPC repair, no BPU
squash") is removed — BAC's P0 leg now validates unconditionally.

**A premise of that ruling was mine and it was WRONG, so it is recorded as
falsified.** I argued the Fetch PC-below-range arm (`per_thread_fetch_cl.py:1145`)
was unreachable in v2 because `ftq_squash(tid)` is thread-wide. The very first
real run disproved it:
`o3-block-tests/Fetch::TestAssertionANoBBLeftUnmarked::test_rv64ui_p_add_leaves_no_bb_unmarked`
— fetch PC `0x80000038` below head `start_pc 0x80000040`. I also had the cause
wrong: it is not trap-recovery rarity. A probe trace (`/tmp/probe_below_range.py`,
read-only wrapper over the composed core) showed the corrective arriving at BAC at
cycle **2346** (`type=1 anchor=2 pc=0x80000034 tgt=0x80000038`) and the arm firing
at **2347**, with BAC still `Squashing`. So:

- the resteer was a **duplicate** of a squash BAC had already taken;
- it had **no causing instruction** to name (which is what the law refuses to
  substitute for);
- its `ftq_pop_req` was **also wrong** — it discarded the FT BAC was about to build
  on;
- the real condition is fetch's PC redirected **backwards into an already-popped
  region** while the flush is in flight → the correct action is to **wait one
  cycle**. Implemented; the Fetch suite went 207+1-fail → **208 passed**.

Spec: new delta §2.5 carries the trace and the reasoning; BAC v2 §1.4 now says
`bb_idx` is MANDATORY on the resteer and the §1.5 anchor contract drops its
`valid=0` escape. `FetchToBACResteerReq`/`pt_bac_resteer_req_*` comments updated to
match. The remaining producer is the §2.3 control-miss leg alone.

**Block-test disposition (all suites green; remote farm still owns the ISA set).**

| Suite | Result | What changed |
|---|---|---|
| BACV2 | **82 passed** (was 70 pass / 14 fail) | 4 drain-leg tests deleted → 1 guard (`test_bc_drain_stall_has_no_effect_on_bac`); 7 anchor tests rewritten to the law; 3 new negative tests (`NO bb_idx` / no-anchor sentinel / not reachable); `make_resteer_req` defaults a real anchor (`RESTEER_ANCHOR = 7`); `StubFTQ.oldest_bb_idx` deleted and its 5 remaining script sites removed; deleted-port test now also pins `ftq_oldest_bb_idx` + `ftq_invalidate` |
| BPredUnitV2 | **245 passed, 1 xfailed** (was 237/4 fail) | The 4 install tests used a *resident* DirectCond, which condition 5b now suppresses → `one_member_bb(rec_offset=8)` moves the member so the corrective is a genuine BTB miss (assertions unchanged); new `TestDirectCondResidencyFilter` (4 tests) pins resident-suppression, non-resident-install, **window-test-before-bitmap-test**, and DirectUncond exemption |
| Decode | 115 passed | `TestMemberBtbMissStaysDead` asserts the field's absence; header corrected (Case 2 does NOT catch a predicted-NT member's taken resolution) |
| Fetch | 208 passed | the wait arm above |
| FTQ / FrontEnd / Testbench | 168 / 16 / 115+1xf | no change needed |

**Non-vacuity note.** `test_a_resident_directcond_installs_nothing` would also pass
if the install path were simply broken; it is paired in the same class with
`test_a_nonresident_directcond_installs` on the same fixture, so the pair pins the
filter rather than a dead path.

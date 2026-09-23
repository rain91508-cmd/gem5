# Plan-set — remove v1 and apply Fix 6 (no v1 back-compat)

Date: 2026-09-22
Ruling: *"git tag the head as bac_v1. remove v1, and apply fix 6 to canonical.
there is no need to back compatible to v1."*

## 0. Recovery points (created BEFORE any deletion)

| ref | points at | contains today's fixes? |
|---|---|---|
| **`bac_v1`** | the working-tree state (snapshot `f0157d8c`) | **YES** — verified `hist_is_reachable` + `!=` present |
| **`pre_v1_removal`** | same snapshot | YES |

**Why both:** `git tag bac_v1 HEAD` alone would have been **inadequate** — HEAD is
commit `51f6c76fa7`, which predates today's merges, and **53 paths** (incl. the v2
modules as *untracked* files, and the merged fixes) are not in it. `bac_v1` was
re-pointed at a snapshot that includes them, verified by reading the file out of
the tag. Recovery: `git checkout bac_v1 -- src/cpu/pyo3/`.

## 1. Verified dependency map (the reason this is not a blunt delete)

**v1-only modules** (deletable): `bac_cl.py` (1497), `bpred_unit_cl.py` (2658),
`btb_cl.py` (506), `gshare_cl.py` (741), `bimodal_cl.py` (377), `tage_cl.py` (609).
Total ≈ 6,388 lines.

**BLOCKING dependencies — v2 imports FROM v1 modules:**

| v2 file | imports | from |
|---|---|---|
| `bpred_unit_v2_cl.py:69` | `BranchType` | `bpred_unit_cl` |
| `btb_v2_cl.py:63` | `BranchType` | `bpred_unit_cl` |
| `bpred_unit_v2_cl.py:72` | `SimpleIndirectPredictorCL` | `indirect_pred_cl` |
| `bpred_unit_v2_cl.py:107` | `RASCL` | `ras_cl` |
| `frontend_cl.py:31` | (v1 BAC imports, for `FrontendCL`) | `bac_cl` |

**So `ras_cl.py` and `indirect_pred_cl.py` are SHARED — they MUST be kept.** Only
`BranchType` must be relocated out of `bpred_unit_cl.py` (it is defined there at
`:63`; the natural home is `o3/interfaces/`).

## 2. Order (each step independently verifiable)

1. **Relocate `BranchType`** out of `bpred_unit_cl.py` into `o3/interfaces/types.py`
   (or a new `interfaces/branch_type.py`), re-export it from `bpred_unit_cl` while
   that file still exists, and re-point `bpred_unit_v2_cl.py` / `btb_v2_cl.py`.
   Delete the re-export only at step 5. **Verify v2 suites green.**
2. **Remove the `PYO3_V1_FRONTEND` gate** (`o3_core_bare_metal_tb_cl.py:1438-1451`)
   and the dynamic `up_bpu_comb`/`up_process` resolution
   (`o3_core_cl.py:348-356`) — with one frontend, `up_process` is the only answer.
3. **Apply Fix 6** (now unblocked — v1's walk was the only consumer of
   `bpu_update_tgt_end`): delete `rob_set_end_of_bb`, `robhi_end_of_bb`,
   `bc_commit_end_of_bb`, `BPUUpdateReq.bpu_update_tgt_end`, and BAC v2's
   production of it. **This is the actual Fix 6 goal.**
4. **Delete `FrontendCL`** and its v1 wiring from `frontend_cl.py`; keep
   `FrontendV2` only.
5. **Delete the v1 modules** (`bac_cl`, `bpred_unit_cl`, `btb_cl`, `gshare_cl`,
   `bimodal_cl`, `tage_cl`) and the `BranchType` re-export.
6. **Delete the v1-only tests** (`o3-block-tests/BAC/`, `o3-block-tests/BPredUnit/`)
   and any test importing a deleted module.
7. **Delete the stale `bac_v1`-era docs claims** that describe v1 back-compat
   (ADR status lines, spec "shared with v1" notes).

## 3. Acceptance

- `rv64ui-p-add` still halts, `exit_code == 1`, `assertion_a_violation == 0`.
- Per-directory suites green: BACV2, BPredUnitV2, FTQ, Fetch, Decode, Commit,
  ROB, FrontEnd, Rename, Testbench.
- **`grep -rn "PYO3_V1_FRONTEND\|FrontendCL\|bac_cl\|bpred_unit_cl\|btb_cl\b\|gshare_cl\|bimodal_cl\|tage_cl" pymtl3/o3 pymtl3/o3_testbench` → empty** (only the
  kept-by-design `ras_cl`/`indirect_pred_cl` remain).
- `cl_checker --fv-strict` + `py_compile` clean.

## 4. Explicitly NOT in scope

- `ras_cl.py`, `indirect_pred_cl.py` — **shared with v2, keep.**
- `storage_manager_cl.py` — shared.
- The v2 work itself — untouched.

## 5. Risk

- Editing `commit_cl.py`/`rob_cl.py`/`bac_ctrl_ifc.py` touches files the recently
  merged Fix 3 also edited; the merge order must keep Fix 3's `None` handling.
- Deleting `FrontendCL` (step 4) previously broke 70 tests when attempted before
  v2 worked. **v2 works now** (halts, A=0), so the precondition holds — but run
  the suites after step 4 before proceeding to step 5.

---

## 6. COMPLETION RECORD (2026-09-22) — all seven steps done

| Step | Result |
|---|---|
| Tag | `bac_v1` + `pre_v1_removal`, both verified; recovery `git checkout bac_v1 -- src/cpu/pyo3/` |
| 1. Relocate `BranchType` | DONE — now in `o3/interfaces/types.py`; `bpred_unit_v2_cl.py`/`btb_v2_cl.py` re-pointed; 4 v2 TESTS re-pointed too (`FTQ/test_ftq_cl_spec_v3_window.py`, `BPredUnitV2/{test_bpu_v2_btb_install,test_btb_v2_cl,test_bpred_unit_v2_cl}.py`) |
| 2. Remove `PYO3_V1_FRONTEND` | DONE — gate + the dynamic `up_bpu_comb` resolution gone |
| 3. Fix 6 | DONE — `end_of_bb`/`tgt_end` **0 occurrences** outside v1 |
| 4. Delete `FrontendCL` | DONE — class (572 lines) + its v1-only header import + `make_frontend` helper + `debug_ftq_full.py` scratch script |
| 5. Delete v1 modules | DONE — `bac_cl` (1497), `bpred_unit_cl` (2658), `btb_cl` (506), `gshare_cl` (741), `bimodal_cl` (377), `tage_cl` (609) |
| 6. Delete v1 tests | DONE — `o3-block-tests/BAC/`, `o3-block-tests/BPredUnit/`, `FrontEnd/test_frontend_cl.py` (2475 lines), `TestK1ParityWithV1` + `make_gshare_v1` in `BPredUnitV2/test_gshare_v2_cl.py` |
| 7. Clean v1 claims | DONE for the **false** claims. 44 **provenance** cites remain (e.g. "v1 `bimodal_cl.py:196` has the same shape") — inert design references to now-deleted files, deliberately kept: they document WHY a v2 shape was chosen. |

**Verified:** `rv64ui-p-add` halts `EXIT=1`, `assertion_a_violation = 0`. All suites green —
BACV2 77, BPredUnitV2 206+1xf, FTQ 163, Fetch 208, Decode 115, Commit 65, ROB 59,
FrontEnd 16 (was 89; the drop is the intended 2475-line v1 file), Rename 84,
O3Control 45, StorageManager 28. Import check: all v2 modules import; `FrontendV2`
present, `FrontendCL` gone.

**Kept by design (shared with v2):** `ras_cl.py`, `indirect_pred_cl.py`,
`storage_manager_cl.py`, `ftq_cl.py`, `params`.

**Process notes worth keeping.**
1. **`git tag bac_v1 HEAD` would have been unsafe.** HEAD predated that day's merges,
   so 53 paths (incl. the v2 modules as *untracked* files and the release-rule /
   assertion fixes) were not in it. The tag was re-pointed at a working-tree snapshot
   and verified by reading the fixed files back OUT of the tag.
2. **Editing a file a sub-agent owns cost 20 spurious Testbench failures.** The main
   agent removed `rob_set_end_of_bb` from Commit while an agent owned the rest of the
   chain, leaving two dangling consumers (`o3_control_cl.py` wiring + the backward-bus
   read) and a `None` flowing into `bpu_update_tgt_end` → `int(None)`. **Read the error
   before believing a failure is pre-existing.**
3. **The agent's copy was more complete than the main agent's partial edit** — merged
   as authoritative. Stopping it one turn early was premature (it had already passed
   its grep proof).


## 7. BAC spec §0 implementation notes EXTRACTED 2026-09-23

> User ruling: the v2 spec states functionality only; status, measurements
> and design-history narrative move here verbatim. Nothing is discarded.

  > **RESOLVED (2026-09-25) — candidate (c), the group-exit path, is the
  > chosen rule; it is in two parts and BOTH are needed.**
  >
  > **Measured root cause (§0.1 req 4).** The rule was gated on BTB
  > residency, so a BB whose branch the BTB holds no record for was
  > classified branch-less and got **no ending FT** — its row was allocated
  > and never stamped on any commit. On `rv64ui-p-add`: 5 of 653 FTs
  > carried `is_branch=1`, **20 of 28 BB transitions were never marked**, and
  > **22 of 31** row transitions in the commit stream left an unmarked row
  > (assertion A fail 22/31). Both pools saturated (32/32) and the core
  > stopped at 306 commits in 12 000 cycles (v1: `exit_code == 1`).
  >
  > **Part 1 — an FT NEVER spans a control transfer** (the half that was
  > missing). A window whose branch is not BTB-resident leaves the branch at
  > `wbase + 28` while `bacPC` is `wbase + 4`, so an FT formed there covers
  > **[wbase+4, wbase+32)**: it *contains* the branch but cannot end at it,
  > because BAC may only end an FT at a BTB-recorded member or at the window
  > edge. The BB boundary is therefore not merely unmarked, it is **not
  > expressible**. The fix is the group-exit signal: the FT ends at the first
  > control transfer in `[start_pc, window edge)`, so a boundary exists for
  > pre-decode to signal. Sandbox measurement with it alone: `is_branch=1`
  > inserts go 5 → **427 of 787** (54%), and A violations fall 22 → **16**.
  >
  > **Part 2 — mark ① reads the pre-decode, not the BTB.** With part 1 in
  > place the FT's exit *is* the branch, so Fetch's mark becomes
  > `is_exit ∧ (ftq_is_branch ∨ is_branch)`: Fetch already computes
  > `is_branch` from its own pyisa pre-decode of `machInst` for every
  > instruction, at the mark site — **no new information path**, and a
  > non-control exit still does not mark.
  >
  > **Part 2 is LANDED and green. Part 1 is NOT: it needs a new FTQ insert
  > field** (`ftq_is_branch` = the *group* signal from the fetch side rather
  > than "this FT ends the BB"), consumed by Fetch's own attach. **This is a
  > plan gap: the FTQ delta spec does not define that feed-forward, and part 1
  > is outside the dispatch that landed part 2.**
  >
  > **What part 2 alone measures (honest, and much smaller than it looks).**
  > The row-transition form of assertion A goes **22 of 31 before → 22 of 31
  > after**; the stricter form used by the guard test goes **18 of 32 after**.
  > The set of unmarked rows moves rather than shrinks (rows 19/26/29 fixed;
  > 25/27/30 newly affected), and commits go **306 → 314**. The reason is
  > measured, not inferred: **the mark reaches the release only ~1 time in
  > 655 FTs**, because on this ELF the non-resident branch is almost always
  > *interior* to the FT (`is_exit` false), and part 2 requires the exit to be
  > a control transfer. The landed P2 reorder (§3.2) recovers only one more
  > marked row. So part 2 is correct as far as it goes and is **not** what
  > unblocks the ELF — **part 1 is.**
  >
  > **Why the other two candidates were rejected (all three prototyped on the
  > live core, `rv64ui-p-add`, not derived).**
  > **(a) "a BB ends at the FT whose `end_pc` holds the branch"** — the
  > premise is false on this workload as measured: every non-resident branch
  > sits at `wbase + 28` with `bacPC = wbase + 4`, so **no FT's `end_pc` ever
  > holds it**; hence also the 2-bit instruction-size field cannot give the
  > boundary (offsets 14..15 do not fit). A sandbox of (a) moved `is_branch=1`
  > inserts 5 → 60 and marked rows 9 → 10 (**zero** A improvement).
  > **(b) "the FT whose window read returned a non-empty record set `n > 0`
  > ends the BB"** — measured to be a strict *no-op*: all 5 FTs with `n > 0`
  > already had `is_branch=1`, so it adds nothing. It is also unsound: a
  > window can hold a record while the BB's terminal is elsewhere.
  > **(c) the group-exit path** — the only one that produces a boundary at all
  > (above), and the only one that needs no new BTB behaviour.
  >
  > **Everything else measured under part 1 alone** (the remaining blockers are
  > named, not fixed, because they are other dispatches): assertion A stays
  > **16/31**, pools stay **32/32**, the ELF still does not halt. Two causes,
  > both verified by sandbox toggles: (i) the per-commit `bc_commit_end_of_bb`
  > sampling drops a mark whenever a commit-squash fires that cycle — on this
  > run that cost **1 of 9** marked commits (the cycle-11 mark, the record's
  > terminal, which under P1-first never released its row and left the head
  > pinned); the landed P2 reorder fixes exactly this leg, and it is NOT
  > enough on its own; and (ii) row 1's
  > bb_idx is corrupted to 0 by `robhi_bb_idx` for every `[0x80000050,
  > 0x800000d0)` instruction, which commits as the 2-instruction "row 0" and
  > releases row 0 while row 1 is still in flight — a **commit-side `bb_idx`
  > attribution defect**, independent of the ending-FT rule.
  >
  > 4 below was blocked on the open decision; it is now blocked on that plan
  > gap plus (i)+(ii).
  >
  > **ELF-suite state (measured, this tree).** `Testbench/test_riscv_tests_isa.py`
  > on the default v2 core: **47 failed, 1 passed** (1309 s). Every failure is
  > the 12 000-cycle F-42 stall timeout. **The one pass is `rv64ui-p-lui`, and
  > it is NOT this change's doing** — it passes on the pristine v2 tree too
  > (verified: `exit_code = 1` on both), so the true v2 baseline was already
  > 47/1 and the documented "48 failed" was one stale. The landed parts are
  > therefore baseline-neutral on the ELF suite. With `PYO3_V1_FRONTEND=1` the
  > same suite is **48 passed** (350 s), matching the documented v1 baseline,
  > so the shared `per_thread_fetch_cl.py` change does not regress v1.


## 8. BAC spec §0.1 implementation notes EXTRACTED 2026-09-23

### concept bullet

```
- **end_of_bb (BB-end bit)** — narrowed vs v1's FT-exit semantics; exactly
  two producers: ① fetch attach
  `end_of_bb = is_exit ∧ (ftq_is_branch ∨ is_branch)`
  (`is_exit = pc + inst_size >= end_pc`; `is_branch` is Fetch's own pyisa
  pre-decode of the exit instruction — the landed half of §0's part 2, so the
  mark no longer depends on BTB residency for an FT whose *exit* is the
  branch); ② commit marks the retiring
  corrective branch (generalized v1 ADR-0016 site (c)). BAC only forwards.
  **`ftq_is_branch` means "this FT ends the BB"**, NOT "this FT contains a
  branch": an FT whose members are all predicted not-taken *is* its BB's ending
  FT and terminates the BB at the aligned window edge (§3.3).
```

### req1

```
1. **The corrective squash truncates younger rows and the StorageManager frees
   them.** Already true for **hist** (`hist_squash_to`, §3.4-5) and for
   RAS/iPred. **Missing for the cpred ckpt chain**: `cpred_squash_to_req` is
   wired in the BPU and **never called** on the corrective path, so the 1:1
   checkpoint rows are not freed by the squash and the ckpt pool exhausts
   alongside hist. Add the call.
```

### req2-4

```
2. **The commit path releases the head row when the commit's `bb_idx`
   disagrees with the head.** One head per commit. This **replaces**
   `end_of_bb`/`tgt_end` as the release trigger.
3. **`end_of_bb` is removed from the ROB entry and the commit-release
   interface.** Consumers to retire: `rob_set_end_of_bb` and the ADR-0016
   site-(c) mark in Commit, `robhi_end_of_bb`, `bc_commit_end_of_bb`,
   `BPUUpdateReq.bpu_update_tgt_end`, and the BPU's release gate.
   **This SUPERSEDES ADR-0016** — that ADR *is* the `end_of_bb`
   release-discriminator decision; its status line must say so, not be silently
   deleted.
4. **Every ROB commit carries a valid `bb_idx` (user: "a hard requirement").**
   **Not currently satisfied** — it is the open decision in §0 above. This is
   what makes requirement 2 safe: the release assumes every row's commits carry
   its own `bb_idx` (assertion A), and A is violated today 20/28 times.
```

### WARNING block

```
> **WARNING (F-57/F-58, 2026-09-22): the A-violation counts in this document and
> §0 ("20/28", "22/31", "18/32") are WITHDRAWN — the counters compare StorageManager
> slot indices, which the pool reuses, and `assertion_a_unmarked` is dead (its mark
> register is never assigned). See review §11 F-57…F-62.**


```


## 9. BAC spec further extraction 2026-09-23

### assertion block

```
**THE PREDICATE IS LIST POSITION, NOT SLOT INDEX (F-57, re-specified
2026-09-22).** An earlier form compared `bb_idx` against `hist.head(tid)` as
**magnitudes**, which is unsound: `bb_idx` is a free-list SLOT and the pool
**reuses** slots (measured: 82 allocations onto 3 live indices), so index order
is not age order. All 27 hits it reported were index artifacts. **The normative
predicate is `not is_reachable(tid, ev.bb_idx)`** — "the commit names a row not
reachable from the hist head", i.e. no longer live. See BPU v2 §3.3 for the full
statement; `assertion_a_overrelease` and `assertion_a_unmarked` are **DELETED**
(noise and dead respectively), and the counts **28 / 375 / 11–25** are
**WITHDRAWN**.

**Measured under the corrected predicate: 0 violations on `rv64ui-p-add`**, and
every one of its 470 commit events names a row **on the live list**. The `hist`
list is in age order, so `commit_bb_idx != head` provably means "a **younger**
row" — which is exactly the proof the §3.3 release rule relies on.

**Requirement 4 is therefore not falsified by A, but it is not proven either.**
The predicate above tests the **weak** form ("the named row is still live"). Req
4's stated invariant is the **strong** form — "every commit carries its row's
**own** `bb_idx`". A misattributing commit can satisfy the weak form and violate
the strong one; `0x800000d0` committing with `rob.bb_idx = 0` against a fetch
attribution of `fd_inst_bb_idx = 1` is such a case (review F-63), and it is
under separate analysis. A sound weak-form result must **not** be reported as
req 4 satisfied.

Requirements 2 and 3 are landed (release keyed on the disagreement; the v2 path
no longer reads `bpu_update_tgt_end`); req 3 remains partially applied — see BPU
v2 §3.3's status note for the v1 consumer that blocks it.
```

### F-23 cite

```
   `_last2byte_key(pc, inst_size)` (ADR-0018, F-23). Direction-counter training,
```

### L273 cite

```
| `issued_tick[tid]` | 1 | **Per-tick issue budget** (§1.4), a plain per-tick local (v1 keeps the analogous `num_taken` a local, `bac_cl.py:723`): set when this tid's one `squash_req` issues, cleared at the top of every tick. Must be an explicit budget — deriving "already issued?" from the register's occupancy fails, because the retry clears it before the priority chain runs and a later chain source would then issue a second squash. |
```

### decode cite

```
  agrees with the landed decode behaviour, which suppresses its own `dec_bpu_*`
  when commit squashes that tid (`decode_cl.py:1830-1859`).
```


## 10. BAC spec extraction 2026-09-23 (part 2)

### 1.3 anchor

```
"the oldest live row", and the read is dead in v1 anyway (`bac_cl.py:332`,
`:1202-1206`). The squash anchor is **`BPU.cur_bb_idx`** (the live in-flight BB
row), queried from the BPU (R14) — correct by construction because it *is* the
row a squash must truncate to.
```

### 1.4 pseudo

```
`squash_req(type=0, BPU.cur_bb_idx)` + FTQ flush, `_bacPC ← pc`; ack
```

### 1.5 anchor src

```
the anchor from `BPU.cur_bb_idx` (§1.3) — this path carries no row either.
```

### valid=0 src

```
from `BPU.cur_bb_idx`. `valid=0` only when no row is live anywhere (fresh
```

### P0 pseudo

```
      else:               squash_req(type=0, BPU.cur_bb_idx, pc)
```

### P5 pseudo

```
P5  stalls_drain → type-0 squash (anchor BPU.cur_bb_idx) + ftq_squash → Idle
```

### 3.2 superset

```
- **Why the older squash dominates.** Every v2 squash anchors at
  `BPU.cur_bb_idx` (R14), the *in-flight* BB row. A younger event's anchor is
  at least as new, so truncating to the newer anchor frees a **strict subset**
  of what the older event already frees. The older squash is a superset
  operation.
```

### row delete

```
| `bc_commit_end_of_bb[tid]` | 1 | **BB-end** (§0), from ① or ②; the BPU release gate |
```

### update_req payload

```
| `update_req{valid, tid, bb_idx, end_of_bb[, train_*]}` | BAC→BPU | same-tick callee | Commit event (§3.6); rdy = train slot free (commit mode) else always |
```

### P2 pseudo

```
P2  bc_commit_bb_idx valid && !P1:  update_req(bb_idx, end_of_bb)
```

### 3.6

```
On P2, BAC fires `update_req{bb_idx, end_of_bb}` — a *per-retiring-event*
trigger; the release decision and any train-mode event handling live in BPU
v2 §3.3. BAC keeps no walk state (v1's doneSeqNum fallback for unit tests:
deleted — tests drive `update_req` directly).

`bc_commit_end_of_bb` is the **BB-end** mark (§0), i.e. `is_exit ∧
ftq_is_branch` from attach — not v1's FT-exit. `bc_commit_bb_idx` is the
retiring instruction's BB row. In commit mode the same event carries the
per-member train fields (BPU v2 §1.3); the BB-end event is the release.
```


## 11. BAC spec extraction 2026-09-23 (part 3)

### port ftq

```
`ftq_get_by_bb_idx` (unwired/dead in v1).
```

### port btb_miss

```
(composed-dead in v1: Case-3 removed, signal has no producer).
```

### port drain

```
(unwired dead in v1); `bpu_drain_complete(tid)` query kept (quiescence).
```

### heading

```
`ftq_invalidate` retained for drain path. **Removed vs v1:**
```

### heading

```
**Removed vs v1:** `dec_bpu_btb_miss` and the whole PlaceholderOnly path
```

### hist_full rationale

```
    # emit NOTHING; bacPC unchanged; end generation; retry next cycle.
    # (v1 §3.4 protocol verbatim: a fall-through FT through a rejected
    #  predict poisons the anchor chain → deadlock. Rationale included here
    #  because v2 rejects for ANB allocation pending, same class.)
```

### timing mark1

```
| N+2 | — | — | per inst: `slot = (pc−window_base)>>1` (absolute window index); branch insts get `{pred, size, bb_idx}`; mark ① `end_of_bb = is_exit ∧ is_branch`; stop-and-jump on `pred_target ≠ 0` at exit |
```

### flow head

```
Retiring BB-end inst (mark ①/②) → P2 `update_req(bb_idx, end_of_bb)` →
```

### flow payload

```
Retiring inst → P2 `update_req(bb_idx, end_of_bb)` →
```

### A-4

```
- **A-4** the squash anchor is queried from the BPU (`cur_bb_idx`), never
  sourced from an upstream bundle (§1.3/§1.4) — the producers cannot supply one.
```

### A-6

```
- **A-6** `ftq_is_branch` means "this FT ends the BB", so an all-NT member set
  is an ending FT (§0). Validated by landed fetch behaviour: a *non-branch*
  carrying `end_of_bb` + `ftq_predicted_taken` is already a control miss
  (`per_thread_fetch_cl.py:1398-1405`).
```

### 8 type2

```
| type-2/PlaceholderOnly + retry buffer + `get_last_valid_bb_idx` | deleted (composed-dead in v1) |
```

### 8 bc_commit

```
| `bc_commit_end_of_bb` = FT-exit | = BB-end (§0) |
```

### 8 anchor

```
| type-0 anchor = BAC's `_last_valid_bb_idx` / FTQ head | `BPU.cur_bb_idx` (R14) |
```


## 12. BPU spec end_of_bb extraction 2026-09-23

### xref

```
H₀ / end_of_bb ①② / k_cnt / ft_wbase / ft_bitmap): BAC v2 spec §0 —
```

### row end_of_bb

```
| `end_of_bb` | 1 | BB-end mark ①/② (BAC §0/§1.5) |
```

### 1.3 commit-mode

```
A mispredicting branch is **not** flushed from the commit stream — commit marks
its ROB entry `end_of_bb` (`commit_cl.py:1050-1063`, ADR-0016 site (c) = R2's
mark ②) and it retires, so its `update_req` does arrive. The mode gate is what
stops that event from double-training.
```

### 3.3 fsm fields

```
Per-thread single-slot FSM (v1 M-B structure): `_pending_update{bb_idx,
end_of_bb, train_*}` → `up_bpu_comb` steps.
```

### 3.3 gate

```
  if ev.end_of_bb:
      if row.valid and ev.bb_idx == hist.head(tid):         # names the row
          release row + its ckpts (cpred; RAS/iPred if !=-1)  # I4, exactly once
```

### release rule

```
**Release rule (REVISED 2026-09-22 — user-aligned; supersedes F-2/R2 and
ADR-0016's `end_of_bb` discriminator).** A commit whose `bb_idx` **disagrees
with the hist head** releases the head row:

```
if row_valid and ev.bb_idx != hist.head(tid):
    release the head row + the ckpts it points to     # I4, exactly once
```

Rationale: a row's commits all carry its own `bb_idx` (**assertion A**), so a
commit naming a *newer* row proves every older row — the head included — is
complete.

- **One head row per commit.** The head advances one per releasing event.
- **`end_of_bb` no longer participates.** The ROB entry's `end_of_bb`,
  `robhi_end_of_bb`, `bc_commit_end_of_bb` and `BPUUpdateReq.bpu_update_tgt_end`
  are **removed** (user: "the end_of_bb removal from ROB and commit release
  interface"); **ADR-0016 is superseded** and its status line must say so.

  **STATUS 2026-09-22 — PARTIALLY LANDED, with the reason measured.** The v2
  path's last reader is gone (`bpred_unit_v2_cl.py` no longer reads
  `bpu_update_tgt_end`; the release is driven by `!=` alone). The four
  carriers are RETAINED because this removal is one chain with TWO consumers,
  and the plan named only the v2 one:

  ```
  rob_set_end_of_bb / robhi_end_of_bb  ->  bc_commit_end_of_bb
                                          ->  bpu_update_tgt_end
                                              -> (v2) release gate -- NOW GONE
                                              -> (v1) bpred_unit_cl.py:
                                                 _next_update_fsm_target_end
  ```

  v1 consumes the field at exactly one place, as its **update-walk trigger**,
  and v1 is a required `PYO3_V1_FRONTEND=1` non-regression baseline. Deleting
  the interface therefore needs a DECIDED replacement for that trigger — not a
  mechanical edit — so it is escalated rather than guessed. The mark ① site
  (`per_thread_fetch_cl.py:1979`) is deliberately untouched: it feeds the BAC
  commit interface and is the measurement instrument for the parallel btbend
  dispatch.
```

### superseded warn

```
> **SUPERSEDED (F-57/F-58, 2026-09-22).** The three-counter form described below was
> unsound (slot-index comparison) and is replaced by the list-position predicate in the
> re-specified block. See review §11 F-57…F-62.
```

### 3.4 comment

```
     # COMMIT mode writes it at Z's own commit event instead — Z is NOT
     # flushed from the commit stream: commit marks the mispredicting branch's
     # ROB entry end_of_bb (ADR-0016 site (c), `commit_cl.py:1050-1063`), which
     # is R2's mark ②, and that entry retires, so its update_req arrives and
     # §3.3's commit arm fires there. This is why the §3.3 mode gate is
     # mandatory: without it both arms would fire for Z.
```

### 4.3 source

```
Cycle M:   marked commit (source ① or ②) → BAC P2 → update_req buffered
```

### 4.3 cond

```
             end_of_bb:   hist.release_head + ckpt releases buffered
```

### adr note

```
`H₀(BB_{n+1})` and would violate row_n's own I1. The ADR's §5 text carries a
matching SUPERSEDED note.
```


## 13. BPU spec extraction 2026-09-23

### 1.4 bb_idx row

```
| `bb_idx` | BBRowIdxWidth | **The squash's FLUSH POINT — never `BPU.cur_bb_idx`.** **CORRECTED 2026-09-23 (F-74).** The previous text here specified `BPU.cur_bb_idx` for both types and asserted `bc_commit_bb_idx == `cur_bb_idx` for a corrective. **Both claims were false and the deadlock they produced is measured**: `cur_bb_idx` is the LIVE IN-FLIGHT row = the **list tail**, so `hist_squash_to` frees only rows *younger than the tail* — i.e. almost none (`rel_squash = 6` over 28 squashes; anchors at positions 19/24 … **31/32**) — while `ftq_squash(tid)` discards the whole thread's FTQ. Instructions went, rows stayed, nothing could ever release them, the arena pinned 32/32 and `rv64ui-p-{sb,sh,sw}` deadlocked.
```

### backpressure

```
so a discarded
corrective cannot be reconstructed later — dropping is a bug, not a policy.
```

### assertion block

```
  *(The former "A is violated 20 of 28 BB transitions" is **WITHDRAWN** — F-58.)*

  **RE-SPECIFIED 2026-09-22 (F-57; SUPERSEDES the three-counter form).** The
  first implementation compared **StorageManager slot indices** and was unsound:
  `bb_idx` is a free-list SLOT and the pool **reuses** slots (measured: 82
  allocations onto 3 live indices), so an index comparison is **not an age
  test**. All 27 measured "violations" were index artifacts — in allocation-epoch
  space the commit stream is monotone (`up 37/307, down 0`). Two of the three
  counters were unsound or dead (see the WARNING block above and review §11).

  **THE ONE NORMATIVE PREDICATE — list position, not index:**

      violation  ⇔  the commit names a row NOT reachable from the hist head
                    ⇔  not is_reachable(tid, ev.bb_idx)

  - **Why this is the right form.** The `hist` list is in **age order** (head =
    oldest), and `is_reachable` walks it (`_is_reachable_next`, on the same
    `_next_*` convention as the release gate, so no timing change). Measured:
    **all 470 commit events name a row ON the live list**, and the head is the
    list's first element — therefore `bb != head` provably means "a **younger**
    row", which is exactly the proof the `!=` release rule above relies on.
  - **This is a should-never-fire assertion**, reported via `get_perf()` so a
    violation fails the run. **Measured 0 on `rv64ui-p-add`** under this
    predicate. It must be proven **non-vacuous** by firing on a constructed
    violation, and **non-degenerate** by covering a horizon reaching more than
    3 rows.
  - **DELETED — `assertion_a_overrelease`.** Measured `freed & NOT re-allocated
    = 0/2605`; every hit was index-reuse recency. It measured nothing about A.
  - **DELETED — `assertion_a_unmarked`.** Its mark register `_state_a_mark_bb_idx`
    was **never assigned** (self-assign only), so the counter degenerated into a
    plain up-transition count on the same broken index proxy. **The numbers
    "22/31", "18/32", "11–25", "24", "375" are WITHDRAWN.**
  - **The end-to-end guard** `Fetch/test_fetch_cl.py::TestAssertionANoBBLeftUnmarked`
    is retained but must be repaired: it broke its loop on `dut.halted` while the
    BPU's `_pending_update` slot drains only at `sim_tick`, so it observed 3 rows
    instead of 12 (measured: flush=0 → 470 events/3 rows; flush=200 → 575
    events/12 rows).
```

### F:**Member event sourcing (F-3

```
**Member event sourcing (F-3).**
```

### F:(F-14 acceptance: proves the

```
(F-14 acceptance: proves the folding path is exercised)
```

### F: (F-6, option (a)).

```
 (F-6, option (a)).
```

### F:**Counter-index rule (F-23, 

```
**Counter-index rule (F-23, normative
```

### F:**Branch-type encoding (F-26

```
**Branch-type encoding (F-26r, normative).**
```

### F:# Intra-cPred order (normati

```
# Intra-cPred order (normative, F-6):
```

### F:**Required new TDD anchors (

```
**Required new TDD anchors (F-14/§6.5).**
```

### F:(F-14/§6 test table)

```
(F-14/§6 test table)
```

### paren .py cites stripped

```
7 occurrences
```


## 14. BPU spec final extraction 2026-09-23

### btb field

```
Encoding matches the landed BTB field;
```

### wired

```
(callee-comb; wired through BPU, owned by BTB_v2)
```

### index provenance

```
Landed v1 does exactly this (`gshare_cl.py:608-615`, `_compute_index` then
`_compute_index_keyed`), and **v2 keeps it unchanged**.
```

### branchtype

```
is **the landed `BranchType`
```

### ras provenance

```
2. **independently, any corrective that needs a RAS/iPred state change**
   allocates. Landed v1 behaviour, carried forward: `_ras_correct` Case 1 fires
   a *fresh* `ras_push_req`/`ras_pop_req`, each
```

### 0.2 migration

```
   # START slot -- which is what the landed model does today.  Once the install
   # address, this key and Fetch's slot all move to the last-2-byte convention
   # TOGETHER (§0.2 migration), it collapses to the key directly:
```


## 15. Delta spec extraction 2026-09-23 (part A)

### 1.1 mark para

```
**`ftq_is_branch` is the sole source of mark ①** — consistent with BAC §0's
"① fetch attach `end_of_bb = is_exit ∧ ftq_is_branch`", and with the landed
evidence that a **non-branch** instruction carrying `end_of_bb` is already
treated as a control miss (`per_thread_fetch_cl.py:1398-1405`).
```

### plan-gap block

```
> **PLAN GAP (found 2026-09-25, requirement 4).** `ftq_is_branch` was intended
> as the sole source of mark ①, but BAC sets it from **BTB membership**
> (`is_branch = n > 0`), so an FT whose branch the BTB holds no record for is
> inserted with `is_branch = 0` and mark ① never fires — measured on
> `rv64ui-p-add`: 5 of 653 FTs, and **18 of 32** BB transitions still leave
> their row unmarked. Two consequences, both measured:
>
> 1. **The field's meaning is currently `(n > 0) ∨ terminal`, not "this FT
>    ends the BB".** The two coincide only when the BTB is warm. Per BAC §0 the
>    decided fix is that the FT must **end at the first control transfer in
>    `[start_pc, window edge)`** — an FT must never span a control transfer —
>    and this entry field must then carry the **group-exit signal from the
>    fetch side**, not BTB membership. **This document does not define that
>    feed-forward**; adding it is a plan decision (both the field's source and
>    the FTQ delta it implies).
> 2. Until it lands, mark ① also ORs Fetch's own pre-decode `is_branch` (the
>    landed part of the fix), which covers the case where the FT's exit *is*
>    the branch. It cannot cover the case where the branch is **interior**,
>    because `is_exit` is false there and the FT cannot be split.
```

### attach formula

```
is_exit   = (pc + inst_size >= ftq_end_pc)    # CHANGED: >=, was == (F-29 ruling)
end_of_bb = is_exit ∧ (ftq_is_branch ∨ is_branch)   # MARK ① (2026-09-22)
```

### 5.2 formula

```
is_exit   = (pc + inst_size >= end_pc)          # CHANGED: was == end_pc
end_of_bb = is_exit ∧ ftq_is_branch             # mark ① (unchanged form)
```

### control miss

```
The landed check
(`per_thread_fetch_cl.py:1398-1405`) reads:

```
if (not inst.is_branch) and inst.end_of_bb and ftq_predicted_taken: → control miss
```

In v2 `end_of_bb` implies `is_branch` (mark ① is a conjunction), so the
`not is_branch` arm becomes **unreachable**. The check must be re-expressed on
the v2 facts:

```
control miss  ⇔  inst is NOT a control instruction
                 AND the exit instruction of this FT carries pred_taken=1
```

i.e. the trigger is **"a predicted-taken FT whose exit is not a branch"**, which
is a *pre-decode* fact about the exit instruction, not about `end_of_bb`. Leaving
the v1 predicate in place would silently stop detecting this class (the guard is
now always false on its first conjunct).
```

### carriers

```
`end_of_bb` / `bb_idx` are the only terminal carriers, and the sole
    consumer is Commit's P2 walk trigger via `bc_commit_end_of_bb` (v1 path
    `bac_cl.py:539-556`, v2 path `bac_v2_cl.py:463-470`) feeding
    `BPUUpdateReq.bpu_update_tgt_end` → the BPU release, which is exactly the
    delta §1.1 / BPU §3.3 contract.
```

### driving test

```
  - **Driving test:** an interior member (`is_branch=1`, `end_of_bb=0`) driven
    through the real Rename → ROB path arrives with `end_of_bb=False` while the
    FT exit arrives with `end_of_bb=True`; the branch field is data, never a
    terminal signal. L8,
    `Fetch/test_fetch_v2_window.py::TestDownstreamTerminalInference`.
```


## 16. Delta spec extraction 2026-09-23 (part B)

### 5.1 evidence

```
### 5.1 Verified consistent

| # | Claim | Evidence |
|---|---|---|
| A1 | `is_branch` as "ends the BB" is the landed intent, not a new invention | Fetch already treats a **non-branch** with `end_of_bb` + `predicted_taken` as a control miss (`per_thread_fetch_cl.py:1398-1405`) — only reachable if a non-branch can carry `end_of_bb` |
| A2 | `end_pc` is exclusive and the exit test is exact | `is_exit = pc + inst_size == ftq_end_pc` (`:1867`) matches BAC §0/§3.3 |
| A3 | `pred_target = 0` is the no-terminal sentinel | stop-and-jump gates on `!= 0` (`:1349`, `:1423`); consistent with A-3 |
| A4 | FT-level predictions are already exit-scoped | `pred_taken = ftq_predicted_taken and is_exit` (`:1868`); `pred_pc` exit-gated (`:1874`) — so combined FTs need no change here |
| A5 | `bb_idx` already rides every instruction | `fd_inst_bb_idx=ftq_bb_idx` (`:1883`), through `dr_inst_bb_idx` → `ri_inst_bb_idx` → ROB → `bc_commit_bb_idx` |
| A6 | FTQ insert is ≤1/cycle and single-pending | `_pending_bac_insert` (`ftq_cl.py:196`, `:271`) |
| A7 | `dec_bpu_btb_miss` is composed-dead | decode Case-3 returns False without squashing (`:1610-1637`); sole setter inside the dead `_initiate_decode_squash` (`:1685`) |


```

### 5.3 status

```
### 5.3 **F-30 — `clear_head_history` and `bb_idx`: NOT a live bug (corrected)**

**My original finding was over-stated; the review's reasoning is right.** I
claimed that clearing the head's `bb_idx` to 0 would stamp `bb_idx = 0` on the
next FT's instructions and make the commit-walk train row 0. **Measured** on the
landed FTQ:

```
after insert: head valid=True  bb_idx=55  history_valid=True
after clear : head valid=True  bb_idx=0   history_valid=False   <-- looks alarming
after pop   : head valid=False bb_idx=0
```

The `bb_idx = 0` window exists — but **it is not observable by any consumer**,
for two independent reasons:

1. **`clear_head_history` is always followed by `pop_head` in the same cycle.**
   All six landed Fetch sites that clear also set `pt_ftq_pop_req` in the same
   response (`per_thread_fetch_cl.py:1141/1162/1356/1406/1430/1464`). FTQ applies
   the clear in its Phase 3 and the pop in its Phase 5 of the **same
   `@update_once` pass**, so `_next_head_valid` ends `False`.
2. **Fetch reads committed state.** `_build_tick_req` reads `_state_ftq_head`,
   which is only updated by the `@update_ff` at the end of that pass — by which
   time both the clear and the pop have landed. Fetch therefore never sees
   `head_valid=True` together with `bb_idx=0`.

So `bb_idx` may be cleared; the entry does not survive to be read. **No spec
change to the clearing behaviour is required.**

**What v2 DOES owe, because the pairing is now load-bearing.** In v1 the pairing
was incidental — nothing read the head's `bb_idx`. In v2 **Fetch reads
`head.ft_bb_idx` on every FT to stamp every instruction** (§2.1), so the safety
argument now rests entirely on "clear is always paired with pop in the same
cycle". That is an unstated convention carrying a correctness-critical
consequence. v2 must:

- **state it**: "`clear_head_history` must be issued together with `pop_head` in
  the same cycle; a clear without a pop leaves a head entry readable with
  `bb_idx = 0` and is a **protocol violation**, not a no-op";
- **assert it**: a should-never-fire assertion (FTQ-side) that a
  `clear_head_history` pending without a same-cycle `pop_head` pending is an
  error. This is the R15 "assert, no fallback" posture applied here.
- **keep the L7 test**: verify a cleared-and-popped FT never yields a
  `head_valid ∧ bb_idx == 0` read. That is the *consumer-side* form of the
  guarantee the review describes ("the decode should stall"), and it is what makes
  the invariant testable rather than argued.


```

### 5.4 claims

```
### 5.4 Claims to re-verify rather than assume

- **"Rename/ROB/Dispatch/FUPool need zero change." — VERIFIED (L8, 2026-09-20).**
  Asserted by the 2026-09-19 A3 analyzer and repeated here; the risk was that
  `fd_inst_is_branch` / `fd_inst_pred_taken` semantics for **interior members**
  (branches that are *not* the FT exit) would be misread as "FT terminal" by a
  downstream block. **Both the grep and the driving test find no such consumer.**
  - **Grep:** `fd_inst_is_branch` / `fd_inst_ftq_is_branch` have **no consumer
    outside Fetch and Decode**. At the D→R boundary only `dr_inst_is_branch` and
    `dr_inst_pred_taken` exist, and **nothing reads either field** anywhere
    downstream (not Rename, not `RenameROBInsertReq`, not the ROB, not Dispatch,
    not the FUPool, not Commit); nor is `is_branch` carried into
    `rename_types.DynInstRename` at all — Rename's `dr→ri` mapping simply omits
    it. `ftq_is_branch` and `bb_idx` are the terminal carriers. Downstream only
    `bb_idx` matters — the BPU's release keys on it alone (BPU §3.3) and there
    is no end-of-BB bit anywhere on the path (BAC §0.1-3).
  - **Driving test:** an interior member driven through the real Rename → ROB
    path carries its FT's `bb_idx` while the FT exit carries the same one — the
    branch field is data, never a terminal signal.
- **`IndirectCond` vs `CallIndirect` are indistinguishable from a BTB record**
  (F-26 residual). Attach and Decode inherit that ambiguity; it becomes
  load-bearing at the RAS/iPred boundary, which is BPU-side. Flagged so Decode is
  not blamed for it.


```

### 5 heading

```
## 5. Audit — does the landed/designed behaviour match the intended design?
```

### 5.2 heading

```
### 5.2 **F-29 — terminal-less FT ending instruction (RULED)**
```

### 5.2 ruling

```
**Ruling (user, 2026-09-20):**
```

### 5.2 rationale+measurement

```
**Why the equality was insufficient.** BAC ends a terminal-less FT at the
**window edge** (`end_pc = window_base + FT_SIZE`), a 32B-aligned address, and
nothing guarantees an instruction's exclusive end lands exactly there. Under the
old equality **no instruction carries `end_of_bb`**, so per BPU v2 §3.3 the BB row
is never released — I4 violated, one hist row leaked per such FT,
`drain_complete` never asserts.

**Measurement** (`riscv64-unknown-elf-objdump -d`, 10101 windows over 132 ELFs):

| population | windows | no exact-edge instruction |
|---|---|---|
| all windows | 10101 | 108 (1.0 %) |
| windows **containing a branch** | 7398 | **14 (0.19 %)** |

**Read that measurement with one caveat:** the count is over the **linear
disassembly**, and a window can show no exact-edge instruction simply because the
linear dump is not the executed path (a window straddling two functions has a gap
the linear layout does not fill). In such a window the instruction actually
fetched at that address *does* cross the edge, so the `==` test missed it while
the `>=` test catches it. So the number is an **upper bound on how often `==`
alone would be wrong**, not a precise leak rate — but it establishes that the
equality is not sufficient in general, and the `>=` form is correct for every
shape either way.

**Two things that must NOT change with it:**

1. **The prediction-attach condition stays exit-scoped by FT-level facts, not by
   `is_exit`.** `pred_taken = ftq_predicted_taken ∧ is_exit` and
   `pred_pc = ftq_pred_target` only when `is_exit ∧ is_branch ∧ pred_target ≠ 0`.
   Broadening `is_exit` is harmless here because a terminal-less FT carries
   `ftq_predicted_taken = 0` and `pred_target = 0`, so no prediction is attached
   to the crossing instruction. For an FT **with** a terminal, `end_pc = terminal
   + inst_size` and instructions are contiguous, so `>=` and `==` select the same
   instruction — the two predicates differ **only** for terminal-less FTs, which
   is exactly the intended scope.
2. **The FT-pop test stays `pc >= end_pc`** (single-owner `pop_owner_ft` guard
   unchanged). Pop already used `>=`; only the *mark* was lagging.

**Alignment guarantee, v1 vs v2.** v1's mark was safe because `is_branch` meant
"the exit is a branch" and a branch's exclusive end is instruction-aligned **by
construction** — the BTB recorded its address. v2 extends the mark to non-branch
terminations (an all-NT member set ends the BB at the edge), where that guarantee
is absent; `>=` is what restores it.

### 5.5 New FTQ tests this delta implies (TDD anchors for L7)

1. `window_base` + `slots_valid` + `slot_size` round-trip through insert → head
   read, including the max-density case (all 16 slots valid). **Assert
   `slots_valid` equals the BPU row's `ft_bitmap` for the same FT** — the whole
   point of the shared encoding is that these are the same integer, so the test
   should compare them directly rather than each against a literal.
2. `slots_valid` is **absolute-indexed**: an FT starting mid-window has its
   members at their window offsets, not compacted to 0..n−1.
3. **No inheritance**: a branch-less FT carries the `bb_idx` the BPU returned,
   not the previous branch's; the propagation state does not exist.
4. **`clear_head_history` preserves `bb_idx`** and clears only
   `bpu_history_valid` (the F-30 guard).
5. Duplicate `bb_idx` across a BB's FTs is expected; `_entries_by_bb_idx` is
   gone / not consulted.
6. `is_branch=1` with `pred_target=0` is storable and readable (all-NT edge FT).

---


```


## 17. Delta spec extraction 2026-09-23 (part C)

### 6 open-items status table

```
## 6. Open items

| # | Item | Needs |
|---|---|---|
| F-29 | terminal-less FT could leave the BB row unreleased | **RULED** — `is_exit` becomes `pc + inst_size >= end_pc` (§5.2); prediction-attach unchanged |
| F-30 | `clear_head_history` + `bb_idx` | **NOT a bug** — the clear is always paired with a same-cycle pop and Fetch reads committed state, so the entry never survives to be read (§5.3). Owed instead: state the pairing convention, **assert** it, and keep the consumer-side L7 test |
| F-31 | member-set representation | **RESOLVED (user ruling): match the BPU's `ft_bitmap`** — `slots_valid` is the identical 16-bit absolute bitmap, with `slot_size` (2 bits × 16) beside it for the non-impliable `inst_size`. Corrections: my original claim that the interface style *cannot* express `List[SlotRecord]` was **false** — `List[Dataclass]` is the landed pattern (`BTBWindowResp.records`, `BackwardControlBus.commit_info`). The flattening is a **consistency** choice (one representation across BTB/FTQ/BPU), not a forced one |
| F-38 | §3.1 Case-2 claim ("an actual taken target mismatches → Case 2 fires" for a leading member) did not match the landed Case 2, which is gated `isDirectControl ∧ (isUncondControl ∨ pred_taken)` — a predicted-NT conditional cannot enter it, because Decode has no direction knowledge | **CORRECTED** — §3.1 now states the uncond case as Case 2's reach for members and assigns the predicted-NT conditional member's taken resolution to resolve-time (IEW/commit). Pinned both arms in `Decode/test_decode_v2_members.py::TestLeadingMemberTakenDetectedByCase2`. Found by L8 |
| F-39 | §2.3's re-expressed control-miss predicate | **IMPLEMENTED** as `inst.fd_inst_pred_taken ∧ ¬inst.fd_inst_is_branch` — a pre-decode fact about the exit instruction, NOT `(¬is_branch) ∧ end_of_bb ∧ ftq_predicted_taken` (whose middle conjunct is always false under mark ①) and NOT `ftq_predicted_taken ∧ ¬is_branch` (which additionally fires on a `branch_taken=1, is_branch=0` head, then leaves `pt_bac_resteer_req_pc` = end_pc while the exit already redirected PC to the bogus target). The exit-scoped `pred_taken` is the bit that actually carries the prediction. Verified by `test_trigger_fires_without_the_ft_level_mark_one` plus both original arms |
| F-26r | `br_type` numeric encoding + slot-consumer set | spec text in BPU §3.6 (carried) |
| F-23 | counter-index rule (unstated; L2/L2b diverged) | spec text in BPU §1.6.2/§3.1 (carried) |
| F-25 | ADR-0047 §5's "bit-identical" claim is false | re-word ADR §5 (carried) |

```

### 1.2 cite

```
`ftq_cl.py:886-895` and the `bac_to_ftq` twin at `:930-940`)
```

### 1.4 measured

```
(measured: `FtqWait` at
```

### 2.1 F-29

```
**`is_exit` is a `>=` test, not an equality** (F-29, §5.2).
```

### 2.1 cite

```
`per_thread_fetch_cl.py:1874-1878`)
```

### 2.1 landed

```
  predicted-taken" regression,
```

### 3.1 landed

```
  is taken: the landed Case 2 is gated
```

### 3.1 cite

```
`decode_cl.py:1610-1637`); v2 keeps that and
```

### 3.2 cite

```
 (unchanged, `decode_cl.py:1701`)
```

### landed stripped

```
1
```


## 18. BPU spec final extraction 2026-09-23 (b)

### 1.3 train_taken

```
matching landed v1
```

### 3.3 landed

```
exactly as landed v1 does
```

### 3.5 landed

```
and must not assume the install
landed.
```

### 3.5 measured

```
**Measured confirmation** (`rv64ui-p-add`, 12 000 cycles): 23 installs landed
across 22 distinct PCs, and **`0x80000000` landed TWICE** — a repeat install of
one branch, i.e. the retry path exercised on real hardware-level events. Port
occupancy peaked at **1 of 8** pending slots, so no install was dropped on this
run; 
```

### 3.6 measured density

```
  # MEASURED density (riscv-tests, 10101 windows over 132 ELFs, objdump): max
  # 8 slot-consuming branches in any single 32B window (1br=4341, 2=2664,
  # 3=1660, 4=425, 5=211, 6=4, 7=2, 8=4, 16=0).  At half the slot count,
  # two real-density windows coexist in one pool; the 16-dense pathology is
  # not reachable in the corpus.  Recorded so any future re-sizing is a

```

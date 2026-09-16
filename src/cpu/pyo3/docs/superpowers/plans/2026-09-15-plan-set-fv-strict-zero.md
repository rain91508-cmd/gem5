# Plan-set: clear all `cl_checker --fv-strict` violations — Round 1

Date: 2026-09-15. Baseline HEAD: `453e2b4b33` (branch `pycpu`), `o3/` clean.
Baseline run: `python3 -m cl_checker --fv-strict o3/` → **208 records = 140 errors
+ 68 warnings** over **120 error sites / 20 gate-FAILing files**.
Inventory: `docs/reviews/fv-strict-violation-inventory-2026-09-15.md`.
Per-file listings: `/tmp/fv/<block>.txt` (index `/tmp/fv/_index.txt`).
Raw JSON: `/tmp/fv_strict_o3.json`.

## 0. User-authorized policy (binding for every implementer)

- **P1 — Scope**: `src/cpu/pyo3/pymtl3/o3/` only. `pyo3_cpu_cl.py`,
  `pyo3_mmu_cl.py`, `o3/interfaces/` are OUT (interfaces already clean).
- **P2 — "Cleared" = zero errors AND zero warnings** in the fv-strict run over
  `o3/`, i.e. `python3 -m cl_checker --fv-strict o3/` prints
  `No violations found.` and exits 0.
- **P3 — Fix mechanism = the checker's own advice.** Every violation message
  carries a suggestion (rename to `s._next_X` / `s._state_X` / `s._pending_X`,
  split writers, reset to the exact construct initial value, pre-allocate to
  fixed size + valid flags, `for i in range(N)`, move the write into
  `@update_ff`, route through an interface port, use an Enum, define the callee
  method inside `construct()`). **Apply it verbatim.** Behavior must not change
  beyond what the restructure forces; every rename the checker suggests is the
  name to use, including its handling of the leading underscore
  (`s._next_icache_buf_vaddr` stays underscored).
  - If the advice is ambiguous (the message says *"Usage context is unknown —
    choose a prefix based on the variable's role"*) or looks wrong for the site,
    **STOP and report a plan gap. Do not invent a mechanism.**
- **P4 — Waivers**: `# cl_check: allow=<RULE>` (rule-scoped, the existing
  in-tree idiom) is added ONLY for (a) the **3 R20 sites** (user decision: R20 is
  waived, not fixed) and (b) **diag-related code** (diagnostic counters / dump
  scaffolding) when P6's diag handling cannot clear it. Zero waivers for datapath
  violations.
  - **P4b-AMENDED (user decision 2026-09-16)**: *"if `_pair_cur_max` is used for
    diagnosis only, then the violation can be ignored/waived."* The VAND-PAIR call
    log and everything that iterates it are **diag-only**, so their violations are
    waived rather than restructured. Sites: `storage_manager_cl.py`
    `# VAND-PAIR-BEGIN/END` block (already restructured in the merged fix — keep
    it, no revert) and **all of `bac_cl.up_vand_pair_check`** (`bac_cl.py`
    1649-1713: R23 @1668/@1671/@1673/@1687, R24 @1669/@1672/@1700/@1707) plus the
    `_vand_pair_state` R_VAR/R14 @242-244.
  - **Checker limitation the user must know**: `R_FV01`/`R_FV02`/`R_FV04`/`R_FV08`
    /`R_FV12` never call `is_suppressed` (verified — zero hits in those rule files;
    `fv_strict.py` docstring says "cannot be waived"). So a *waivable* diag rule
    (R23/R24/R_VAR/R14/R32/R33) can be waived under P4b, but an **`R_FV*` diag
    violation still must be restructured or needs a checker change.** Concretely
    `bac_cl.py:1015` sits inside the `PYO3_VAND_FTQC` diag branch (guard at :970)
    yet is an **R_FV02** error → not waivable today. Options: (i) restructure that
    one loop to a constant bound + guard (it is inside `if
    os.environ.get("PYO3_VAND_FTQC")=="1"`, so it is dead in normal runs);
    (ii) add `is_suppressed` to the FV rules so P4b works uniformly. Main agent
    picked **(i)** for this round — do not change the checker silently — and
    (ii) is parked as a separate checker-design question.
- **P5 — No new module-level functional state** (the `train-combined` lesson):
  all new state is per-instance `s.*`.
- **P6 — Diagnostic scaffolding stays in the model**, but becomes CL-legal:
  `_diag_*` / `_df_*` counters get the prefix their real write context has
  (checker advice), and are reset in the `@update_ff` `if s.reset:` branch where
  R17 demands it. Counters are NOT deleted and NOT moved out of `o3/`.
  `print()` inside `@update_ff` (R_FV08 ×4) and `open()` inside `up_commit`
  (R32 ×1) are side effects inside a transition function: move them to the
  nearest legal context or delete the dead debug block — implementers report
  which of the two they found correct for the site.
- **P7 — Validation is mandatory per batch** (see §2). A batch is not "merged"
  until its checker is clean, its block suite matches the recorded baseline, and
  a behavior-diff check is green where the batch touched a block with ISA guards.

## 1. Behavior-equivalence gate (how "no behavior change" is proven)

CL-legal restructures (rename, explicit reset, append→indexed write, callee-method
hoist) are byte-exact; writer-context moves and loop restructurings are not
necessarily. Every batch therefore runs, in its own copy:

```bash
# A. determinism: same binary, two runs, identical commit log
#    (real knobs, verified in pymtl3/passes/sim/*: PYMTL3_DETERMINISTIC_SCHED,
#     PYMTL3_SCHED_PERM_SEED. Trap #19: PYO3_SCHED_SEED is a no-op.)
export PYMTL3_DETERMINISTIC_SCHED=1
python3 tools/diag/commit_log.py <ELF> --cycles 5000 > /tmp/<batch>-A-log.txt   # see tool --help
# B. cross-copy equivalence: canonical (HEAD) vs the batch copy, same ELF/seed
#    run commit_log.py once with PYO3_PYMTL3_COPY unset (canonical) and once with it
#    set (copy), diff the logs; also compare the PASS cycle count from the ISA guard.
# C. schedule robustness: DETERMINISTIC only proves ONE schedule. Also run the
#    copy at perms PYMTL3_SCHED_PERM_SEED=1..3 (deterministic unset) and confirm
#    the same terminal cycle count, so a constant-bound-loop break cannot hide a
#    schedule-order-dependent divergence.
```

A diff is not automatically a failure: an R19/R15 writer-context move (callee →
`@update_ff`/`@update_once`) **legitimately shifts visibility by a cycle** and
must be reported as such with a one-line explanation, not silently accepted. The
main agent reviews every reported diff.

If `commit_log.py` cannot run a chosen ELF in the copy for infra reasons, the
fallback is the block suite + the guard ELF PASS/cycle count; report that too.

### §1.1 MANDATORY: cycle COUNT is not an oracle on trap-heavy ELFs (measured 2026-09-16)

Control experiments (BASE=`453e2b4b33` tree, EDIT=fv-csr's 4 files, NULL/NULL2 =
BASE + one COMMENT line at line 1 / line 200, PATHA/PATHB = byte-identical trees
at different depths, all via `commit_log.py --elf`, `PYMTL3_DETERMINISTIC_SCHED=1`
+ `PYMTL3_SCHED_PERM_SEED`):

- `rv64ui-p-add` / `-p-` straight-line tests are **stable** → exact byte diff is
  the right gate there.
- `rv64mi-p-illegal` is **NOT reproducible per process even on unmodified code**:
  the same tree at the same path with the same env gave 4376 and 4390 (and
  4377/4391 under the other driver), while its update-block schedule hash stayed
  byte-identical. So a BASE-vs-EDIT cycle delta on trap ELFs proves nothing by
  itself. **The implementer's `DynamicSchedulePass` src_loc/first-line
  explanation was REFUTED** (HQHASH `51dc7bcb3a53` identical for comment-only,
  path-only and real edits); residual nondeterminism is elsewhere — leading
  candidate `SimpleSchedulePass.py:128` `list(top.get_all_update_ff())`
  set-iteration order, which varied every rep but did not correlate with the mode.
- The gate that DOES discriminate is the **architectural value stream**, with the
  per-run-volatile fields normalized:
  ```bash
  norm() { grep '^core' "$1" | sed -E -e 's/ seq=[0-9]+//' -e 's/=P[0-9]+/=P/g'; }
  diff <(norm BASE_*.log) <(norm EDIT_*.log)   # 0 lines = PASS; any diff = hard fail
  ```
  Verified with this recipe on fv-csr: `illegal` (3 seeds, 556-line logs),
  `dirty` (347 lines), `lrsc` (10486 lines) — **0 diff in all 9 combos**, exit=1
  everywhere, even where the cycle count moved (4391 vs 4377 on seed 1).
  Note the RAW md5 (seq kept) differs on that seed while the normalized stream
  does not — so `seq=`/`=P32` phys-tag columns must be stripped or the gate
  produces false failures.

**Per-batch requirement:** gate 1 (exact diff, `rv64ui-p-add`, det + perms {1,2,3})
for everyone; **plus gate 2** (value stream on `rv64mi-p-illegal`,
`rv64si-p-dirty`, `rv64ua-p-lrsc`) for any batch touching a block that produces or
consumes fault/trap data — fv-rob, fv-sq, fv-commit, fv-lsq, fv-bpred (BPredUnit
placeholder/trap anchor path). Report cycle deltas; do not chase them; a VALUE
diff is a hard fail and a plan gap.

## 2. Batches, copies, merge order

One copy per batch (`tools/make_pymtl3_copy.sh <batch>` →
`sa-<batch>-pymtl3/`, `PYO3_PYMTL3_COPY` exported). Each agent owns exactly its
listed files and never edits `src/cpu/pyo3/pymtl3/o3/` directly.

| batch | files owned | violations (err/warn) | wave |
|---|---|---|---|
| `fv-sm` | `storage_manager_cl.py` | 23 / 1 | A |
| `fv-ptf` | `per_thread_fetch_cl.py` | 17 / 0 | A |
| `fv-rename` | `rename_cl.py` | 7 / 0 | A |
| `fv-csr` | `csr_file_cl.py` (+ `write_back_cl.py`, `read_operand_base_cl.py`, `decode_cl.py` warnings) | 2 / 12 | A |
| `fv-rob` | `rob_cl.py` | 30 / 8 | B (after A: inherits sm/ptf merged) |
| `fv-sq` | `sq_store_cl.py` | 11 / 16 | B |
| `fv-commit` | `commit_cl.py` | 9 / 8 | B |
| `fv-lsq` | `lsq_parent_cl.py`, `lq_core_cl.py`, `dtlb_probe_cl.py` | 12 / 17 | B |
| `fv-bpred` | `bimodal_cl.py`, `gshare_cl.py`, `ras_cl.py`, `btb_cl.py`, `tage_cl.py`, `indirect_pred_cl.py`, `bpred_unit_cl.py` | 15 / 18 | B |
| `fv-bac` | `bac_cl.py` | 12 / 1 | B |

Wave A is data-coupled to Wave B through the **merge order**: Wave-B agents start
from a copy force-re-made from canonical *after* Wave A is merged+staged, so they
see the merged `StorageManagerCL` / `PerThreadFetchCL` interfaces. Within a wave,
batches touch disjoint files and run in parallel.

Cross-batch call sites (interface changes must be producer+consumer in one batch):
- `fv-sm`'s `_find_in_next_data_upd` `while` is reported once per each of 5
  `StorageManagerCL` callee readers — all inside `storage_manager_cl.py`.
- `fv-bpred`'s `ras_cl.py` / `gshare_cl.py` callee-write fixes (`_squash_to_req_method`
  → `pending_*`) need the matching caller in `bpred_unit_cl.py` — same batch ✓.
- `fv-rob`'s `_rob_squash_walk_method` writes `s._state_rob_entries` from a callee
  method (R19/R15 ×2 each): the walk is driven by callers in `commit_cl`/`lsq`;
  `fv-rob` owns `rob_cl.py` only and must report any caller-side change as a plan gap.
- `fv-sq`'s `state_sq` multi-writer (R_VAR 25 writes + R15) and `fv-commit`'s
  `_pending_interrupt` (R17/R20) are independent files.

## 3. Per-batch authorized mechanisms (checker advice, verbatim)

Each entry: **rule @ site → the checker's advice**. Details live in
`/tmp/fv/<block>.txt`; the implementing agent follows P3 and reports any site
where the advice cannot be applied as written.

### fv-sm (`storage_manager_cl.py`) — 23 err / 1 warn
- **R_FV01 + R21 @526 (`up_process`), @970 (`_find_in_next_data_upd`)** → replace
  `while` with `for i in range(N)` + valid flag / constant trip count. @970's
  scan is newest-over-`_next_data_upd_count`: bound it by the fixed max
  `_next_data_upd*` array size and break on a valid flag.
- **R24 @1125/@1177/@1237/@1264/@1308/@1519** → `_pair_cur.append()` in 6 callee
  methods → pre-allocate `_pair_cur` to max size and write by index with a
  count/valid flag.
- **R_VAR + R14 + R_FV12 @177 (`s._pair_out`)** → advice ambiguous, so it was
  reported as a plan gap. **MAIN-AGENT ADJUDICATION (in-spec, no user
  interrupt)**: the site is env-gated VAND-PAIR *diag* scaffolding, so P4b's
  diag allowance applies. Authorized fix:
  1. `s._pair_out = [None]` — a constant-expression literal (clears non-waivable
     **R_FV12**); stop aliasing the construct-local cell `_pair_prev_out`, and
     write the payload as `s._pair_out[0] = (…)` **inside the existing `@update_ff`
     VAND-PAIR snapshot** (clears **R14**: element write in `@update_ff`).
  2. Keep the public name **`_pair_out`** — `bac_cl.py` reads it via
     `getattr(hb, "_pair_out")`, and renaming would pull a second file into this
     batch for a diag-only gain. Add **`# cl_check: allow`** on the declaration
     for **R_VAR** only, with a one-line reason (intentional diag-alias name,
     read by name from BAC).
  3. Behavior must be unchanged with `PYO3_VAND_PAIR` unset (it is off by
     default) and identical call-log content when set.
- **R17 @1612/@1614 (`_pending_pp2_tid`, `_pending_ppr_tid`)** → reset value must
  exactly match the construct initial value.
- **R_FV02 @618** → `range(i+1, …)` bound is not a compile-time constant.

### fv-ptf (`per_thread_fetch_cl.py`) — 17 err / 0 warn
- **R_VAR @270-291 (@next_icache_buf_*, `_next_icache_free_list_*`,
  `_next_next_txn_id`, `_next_pop_owner_ft`)** → these `next_*` are written by
  BOTH callee methods and `@update_ff`; the advice for this class is *"split into
  `pending_` (callee buffers incoming requests) and `state_` (`@update_ff`
  manages persistent state)"*. Callee writes → new `pending_*` buffers,
  `@update_ff` writes → `state_*`, `@update_once` computes `next_*`. This is the
  largest single restructure in the round — if the icache-buffer linked list
  cannot be split without a visibility change, report a plan gap.
- **R17 @371/@372** (`_pending_fetch_buf_fault{,_addr}` never reset) → add to
  `if s.reset:` with the construct initial value.
- **R17 @604** (`_next_icache_buf_fault_addr` reset ≠ init) → exact match.

### fv-rename (`rename_cl.py`) — 7 err / 0 warn
- **R_FV04 @1376/@1383/@1384** → ListComp in `@update_once` → fixed-size
  pre-allocation, element writes.
- **R24 @1576/@1918** → `_insts_sns.append()` / `_bad_sns.append()` → indexed
  writes into a pre-allocated array + count.
- **R_FV02 @1573** (`min(_insts_count(tid), 12)`) and **@1916** (`num_renamed`) →
  constant bound (the fixed max) + `if i < live_count` break.

### fv-csr (+ warn-only `write_back_cl.py`, `read_operand_base_cl.py`, `decode_cl.py`) — 2 err / 12 warn
- **R23 @569/@755** (`csr_file_cl`) → iterate over `range(N)`, not an iterable.
- **R32 @398** (`VMContext()`), **write_back @842/@865**, **read_operand_base
  @506/@516**, **decode @2040** → external function calls inside update blocks →
  pre-allocate the struct as component state (P3 pattern used elsewhere:
  `rob_cl._state_fault_info`) or move the helper inside `construct()`.
  `open()` at `commit_cl:1342` belongs to `fv-commit`.

### fv-rob (`rob_cl.py`) — 30 err / 8 warn (largest; runs Wave B)

**USER-AUTHORIZED DESIGN (2026-09-16) for the unbounded squash-range list** — this
overrides the checker's generic "pre-allocate" advice at these 6 sites, because an
independent bound analysis proved the list has **no lossless static bound** today
(the only writers are `rob_cl.py:1791` append / `:1796` SUBSUMES-collapse, the
only clearing is reset `:1545`; measured 82 live ranges after 5000 cycles of
`rv64ui-v-add`, ~16/1000 cycles, monotone — any constant bound silently drops
membership → premature `free_done` → phys-reg double-free, the 6i invariant):
1. New component parameter **`cfg_squash_ranges_max`** (per thread) sizing
   `_state_squash_ranges` as a fixed array of `(bound, tail)` slots + an
   occupancy count. The **already-dead** `s._state_squash_ranges_tail`
   (`:299`, `:1548`, written nowhere else) is repurposed as that counter.
   Not `rob_size` (user: "a parameter to control the entries number").
2. **Stall dispatch when the pool is full** — mirrors ADR-0044's atomic pool gate:
   the squash that cannot get a range slot must back-pressure instead of dropping
   the range. Reuse the existing ROB→dispatch/O3Control backpressure signal; if no
   such channel exists at the squash entry point, STOP and report (that is a
   design gap, not a translation detail).
3. **Release aligned with ROB release** (user: "the squash-range can be released
   when the last rob entry is released"): a range is freed at the same edge that
   the last in-range, not-yet-`reclaimed` entry it covers is reclaimed. At most
   one live range per covered entry ⇒ live-range count ≤ in-ROB entries, so the
   pool cannot fill in normal operation and `cfg_squash_ranges_max` only needs to
   cover the worst-case overlap of nested undrained squashes.
3a. **USER DECISION 2026-09-16 — pool-full gate lives at DISPATCH, not on the
   squash path** (verbatim): *"the stall is not on the squash path. as long as
   there're 1 free squash range entry left, the squash can be accepted by use the
   empty entry or merged with a previously allocated entry. so we can stall new
   instruction from enter the ROB (stall at dispatch) when all squash range entry
   are used. no need to stall on the squash side."*
   Consequences (this supersedes the analyzer's HARD DECISION and both my options):
   - **A squash is NEVER rejected.** With the pool full, ABSORB-SUBSUME merges the
     new `(bound, tail)` into the range that can absorb it (the topmost, per the
     corrected rule) — the covered set still grows correctly, count stays at max.
   - **Backpressure is on `rob_insert`**: when `count == cfg_squash_ranges_max`,
     new instructions are not accepted into the ROB (ack=False → Rename Blocked →
     Dispatch stalls) — reusing ADR-0034's SRE-exhaustion channel, which the
     duplication audit confirmed already exists at `rob_cl.py:517-531` but has
     never fired (0 events on the ISA tests).
   - Rationale that makes this sound: a range only *exits* via the release rule,
     and release is driven by retirement; stalling insertion stops new wrong-path
     work being created while the pool is saturated, so the pool drains instead of
     merging indefinitely. No squash-request protocol change, no O3Control/Commit
     handshake change → smaller blast radius than either analyzer option.
   - Still to verify during implementation (report, don't assume): the merge-only
     regime must not let one range's `(bound, tail]` window grow so wide it
     re-includes already-retired seqnums in a way that changes `free_done` — the
     analyzer's release-at-`tail <= committed` plus skip-same-cycle covers this,
     but measure it under a trap storm (`rv64mi-p-illegal`, 111 squashes).
3b. **USER DECISIONS 2026-09-16 (final for this item)**:
   - `cfg_squash_ranges_max` default = **8** (user-confirmed; ≥ InsertWidth so a
     quiet pipeline never stalls on the pool; measured live peak ≤2 under P1).
   - The nested-overlap observation ((2730,2736)+(2731,2736) on
     `rv64mi-p-illegal`) is a **DEFECT, not a semantics change**: the user ruled
     *"this violates the SUBSUMES rule … this should be repaired"* — the repair
     restores 6i's documented non-overlapping/exactly-one-range invariant.
     Analyzer `fv-range-repair` is producing the exact corrected insertion rule +
     a tail-regression check at the same site (SUBSUMES collapsing to a smaller
     tail would silently drop membership — investigate item 3 of its brief) and a
     value-stream equivalence measurement. **The `fv-rob` implementer is NOT
     dispatched until both the repair card AND the SRE-duplication audit land**,
     because the user also flagged a possible **no-duplication-function violation**
     between ADR-0034's SRE pool and the 6i range list (same data shape,
     `(oldest,youngest,boundary)` vs `(bound,tail)`, both recording squash
     epochs in the ROB) — audit `fv-sre-dup-audit` answers
     independent / working-together / duplicated; "duplicated" would be a design
     escalation, not an fv-strict fix.

3c. **`fv-sre-dup-audit` VERDICT (2026-09-16): WORKING TOGETHER, not DUPLICATED.**
   SRE owns *wrong-path issue suppression* (IQ-facing, epoch lifetime, has per-epoch
   `sre_id` + O(1) membership + pool backpressure); the range list owns *reclaim
   bookkeeping* (ROB/FIP-facing, reclaim lifetime). Deleting either breaks a live
   consumer, so it is NOT a no-duplication violation — the real checklist hit
   (`CL_MODELING_CHECKLIST.md` §8 Dead Code/Redundancy) is the **dead fields**:
   `_state_squash_ranges_tail` (confirmed dead) and SRE `oldest` (written, never
   read — `rob_sre_query` exports only state/boundary). ADR-0034 is mostly LIVE
   (issue-time SRE check fires; the D3 `was_squashed` sticky is by-design per §5;
   **D2 `state_squash_max_seqnum` survives in `write_back_cl.py` as a WB pop-time
   safety net**, not in the IQs; SRE-exhaustion ack=False fired 0 times — dormant).
   `reclaimed` bit is load-bearing precisely BECAUSE the range list is never
   released; after the bounded-pool+release lands it is still needed to close the
   process-vs-retire window (retire gate `:703-707`).
   **Consequence for the repair**: the sibling `fv-range-repair` card and
   `fv-sre-replace-feas` must be read TOGETHER — direction "SRE replaces ranges" is
   buildable (release-on-drain == the authorized release rule) but needs
   per-SRE tail semantics; "ranges replace SRE" is NOT viable (no per-epoch id →
   reintroduces D2's ambiguity, no O(1) membership). Recommendation leans
   **keep both, document the boundary, delete the two dead fields**.
4. **SPEC-FIRST (iron rule)**: `ROB_Block_Spec.md` §3.5 and ADR 0034 define the
   range semantics (NEW-ABOVE/SUBSUMES) but are **silent on cardinality and on any
   drain**. Amend spec + write the new ADR **before** coding, including the
   default value of `cfg_squash_ranges_max` and the exact release predicate.
   Suggested default: derive from the per-cycle squash bound × max in-flight
   nested squashes; state the arithmetic in the ADR rather than picking a magic
   number.
5. Sites covered: R23 @1075/@1166/@1301/@1359 (membership scans) + @1785
   (order-sensitive find-first, keep lowest-index-first), R24 @1791 (append →
   indexed write + count), R_FV12 @298 + R17 @1545 (the reset ListComp /
   non-constant init: element writes, NOT `[[]]*N` — that aliases inner lists and
   would leak across threads once `cfg_max_threads > 1`).

- **R19 + R15 @1133/@1333** (`_rob_squash_walk_method` writes
  `s._state_rob_entries`) → buffer into `pending_*`, write the state in
  `@update_ff`.
- **R19 @1108/@1109** (callee writes `_df_cycle`/`_df_simcycle`) → P6: rename per
  advice (`_pending_df_cycle` for the callee-only one; `_df_simcycle` is written
  in callee + `@update_ff` → the advice's split applies).
- **R_VAR @317** (`_state_rob_entries` multi-context) → advice: split
  `pending_`/`state_`.
- **R23 @1075/@1166/@1301/@1359** (`for _r in _ranges`), **@1785**
  (`enumerate(...)`) → `range(N)` with the fixed max range-count + valid flags.
- **R24 @1791** (`_ranges.append()`) → indexed pre-allocated write.
- **R_FV04 @1545/@1563** (ListComp in `@update_ff`) → element writes.
- **R_FV12 @298/@327** (`_state_squash_ranges`, `_state_fault_info` non-constant
  init) → constant-expression init, or `# cl_check: const_func` on a factory per
  the rule's own allowance.
- **R17 @1520 ×2, @1545, @1563, @419** → missing/mismatched resets.
- **R_FV08 @1567/@1896/@2019/@2201** (`FaultInfo()`), **@1752/@1869** (`print()`)
  → P3/P6: pre-allocated fault struct; print out of `@update_ff`.
- **R14 @287, R32, R33** warnings → per advice.

### fv-sq (`sq_store_cl.py`) — 11 err / 16 warn
- **R_VAR @276 + R15 @2557** (`s.state_sq` written in `@update_once` line 2557 +
  24× in `@update_ff`) → advice: move the `@update_once` write out of state
  (next_* wire or the ff block).
- **R24 @2916**, **R_FV04 @2112**, **R_FV08 @2871 (`FaultInfo()`) / @2926
  (`print()`)**, **R14 + R_VAR @474-479 diag**, **R32/R33** → per advice + P6.

### fv-commit (`commit_cl.py`) — 9 err / 8 warn
- **R17 @2729** (`_pending_interrupt` reset ≠ init) → exact match.
- **R17 @298/@321/@322/@325** (`_next_cmt_simple_bb_idx`, `_next_bc_*` never
  reset) → add resets.
- **R20 @476** (`interrupt_in` rdy) → **waived** (P4a: `# cl_check: allow` + one
  line why).
- **R32 @1342 `open()`** → P6: no file I/O in an update block.
- **R_VAR + R14 @246-248 diag**, **R32 @1012/@1465**, **R33** → per advice.

### fv-lsq (`lsq_parent_cl.py`, `lq_core_cl.py`, `dtlb_probe_cl.py`) — 12 err / 17 warn
- **R17 @474/@494/@533/@549** (`pending_insert_{load,store}_*` never reset) →
  add resets.
- **R24 @3303 / `lq_core` `_parts.append()`**, **R_FV08 @3313 `print()`**,
  **R32 `fault_code_of()`/`FaultInfo()`/`as_fault_info()` sites** → per advice/P6.
- **R_VAR + R14 `lq_core:477` `_diag_cycle`** → per advice.

### fv-bpred (`bimodal`, `gshare`, `ras`, `btb`, `tage`, `indirect_pred`, `bpred_unit`) — 15 err / 18 warn
- **R19 + R26 @bimodal:240 / gshare:372 / ras:404** → callee method calls
  `s.chkpt.clear()` / `s.ckpt_sram.clear()` directly: buffer the squash into
  `pending_*` and do the clear in `@update_ff`; the direct sub-component call
  goes through an interface port (R26 advice).
- **R26 @bpred_unit:1468/@1471** (`s.ras.ckpt_head()`, `s.ipred.ckpt_head()`) →
  route through the existing/new CalleeIfcCL port.
- **R15 @bpred_unit:2406** (`_state_last_placeholder_bb_idx` in `@update_once`) →
  write in `@update_ff`.
- **R_VAR @bpred_unit:549** (`_pending_vfx_pend` callee + `@update_once`) → split
  per advice.
- **R20 @bpred_unit:743 ×2** → **waived** (P4a).
- **R34 @gshare:574/579/587** → move `_counter_at`/`_chkpt_ghr_at`/`_curr_ghr`
  inside `construct()`.
- **R32 @bpred_unit:648-684 `BPUSquashResp()`**, **R33 `chkpt`/`hist_buf`
  strings**, **R23 @btb:243**, **R26 @tage:595/@indirect_pred:580**, **R32
  @btb:328** → per advice.
- **R29 @fetch_cl:550** (`s.ftq_peek_reset` unused) → `fetch_cl.py` is NOT in a
  batch above: fold into `fv-ptf` **only if** trivially removable; otherwise the
  main agent handles it as a one-off after Wave A. Report, don't guess.

### fv-bac (`bac_cl.py`) — 12 err / 1 warn (policy CHANGED by user 2026-09-16)

Most of this file's backlog is **VAND-PAIR / VAND-FTQC diagnostic scaffolding**,
which the user ruled is waivable rather than restructurable (P4b-AMENDED):
`up_vand_pair_check` (1649-1713) owns R23 @1668/@1671/@1673/@1687 + R24
@1669/@1672/@1700/@1707, and `_vand_pair_state` @242-244 owns R_VAR + R14.
**Waive those with rule-scoped `# cl_check: allow=<RULE>` + a one-line "diag-only,
env-gated (PYO3_VAND_PAIR), off by default" reason.** Do NOT restructure them.
The remaining non-diag work: **R_FV02 @1015** — inside the
`PYO3_VAND_FTQC` branch (guard at :970) but non-waivable by the checker, so it
needs a constant bound + an occupancy guard that keeps trailing iterations no-ops
(it scans `_ftqc_sm._pending_we_count`). Verify with gate 1 that the diag paths
you waived still behave identically when their env var IS set.


- **R24 @1669/@1672/@1700/@1707** (`.append()` in `@update_once`) → indexed
  pre-allocation.
- **R23 @1053/@1063/@1668/@1671/@1673/@1687** (`for x in hcalls/ccalls/sorted(...)`)
  → `range(N)` + sort-free selection or a pre-sorted constant-size array. The
  `sorted()` sites change evaluation order if restructured wrongly: validate with
  a behavior diff (§1) and report.
- **R_FV02 @1015** (`s._ftqc_sm._pending_we_count` bound) → constant bound +
  break.
- **R_VAR + R14 @243** (`_vand_pair_state`, never written in `@update_ff`) → the
  advice says `next_`; confirm the write context first, report if ambiguous.

## 4. Main-agent merge flow (per SKILL.md)

1. Wave A merges first (sm → ptf → rename → csr; they touch disjoint files, order
   is by size for review comfort).
2. Per batch: cherry-pick fix-only changes from the copy into canonical `o3/`,
   strip diagnostic prints, spawn a verification sub-agent that re-runs
   `python3 -m cl_checker --fv-strict <touched files>` + the block suite on
   canonical; `git add` on pass, `git restore <paths>` (+`git clean -fd` for new
   files) on fail.
3. `git diff HEAD` is the review surface; session starts clean so it is exact.
4. After Wave A is staged, force-re-make Wave-B copies (`make_pymtl3_copy.sh
   --force <batch>`) so B implements on top of merged A.
5. Round closes with a full-tree sweep:
   `python3 -m cl_checker --fv-strict o3/` must print `No violations found.`
   Follow-up rounds then extend to `o3_rtl/` equivalence + the ISA suite.

## 5. Status of this plan-set

Policy authorized by the user 2026-09-15 (scope `o3/` only, MMU excluded;
errors+warnings in scope; fix-all except R20 waived; waivers limited to diag
code; mechanism = checker advice). The batch breakdown is orchestration detail
under that policy — no further design decision is expected from the user before
Wave A. Plan gaps are the channel for anything the advice cannot cover.

## 6. Merge ledger (running)

| batch | status | checker | block suite | behavior diff |
|---|---|---|---|---|
| `fv-rename` | **MERGED + STAGED** (canonical `o3/rename_cl.py`, +56/−17) | `No violations found.` exit 0 on canonical | Rename 84 → 84 | `rv64ui-p-add` det/perm0: canonical vs copy both HALT@2454, 874-line commit log byte-identical; `TRACE_D2R=1` re-run also byte-identical (2330 diag lines) |
| `fv-sm` | **MERGED + STAGED** (canonical `o3/storage_manager_cl.py`, round 2 incl. `_pair_out` adjudication) | `No violations found.` exit 0; **1 rule-scoped waiver** `allow=R_VAR` @193 | SM 28 → 28 | off-gate `rv64ui-p-add` byte-identical @2454; **on-gate** `PYO3_VAND_PAIR=1` also byte-identical (20 BAC VANDPAIR lines match) + direct 8-point diag probe identical |
| `fv-ptf` | **MERGED + STAGED** (`o3/per_thread_fetch_cl.py`, +150/−159) | `No violations found.` exit 0, **0 waivers** | Fetch 186→186, FrontEnd 72→72, BAC 96→96 | det `rv64ui-p-add` byte-identical @2454; perms {1,2,3} identical (orchestrator-added guard) |
| `fv-csr` | **MERGED + STAGED** (`csr_file_cl`, `write_back_cl`, `read_operand_base_cl`, `decode_cl`) | `No violations found. (10 waivers)` exit 0 (all 10 pre-existing; **0 added**) | CSRFile 29, WriteBack 89, ReadOperand 48, ROInt 14, ROMem 6, Decode 105, FrontEnd 72 — all == canonical | gate 1 `rv64ui-p-add` byte-identical @2454; **gate 2** value stream 0-diff on `illegal`/`dirty`/`lrsc` ×3 seeds (main-agent-verified) |
| `fv-bac` (WAVE B, early) | **VALIDATED — MERGE HELD** (main-agent decision, see note) | `No violations found. (12 waivers)` exit 0; **11 new diag waivers + 1 R_FV02 fix** | BAC 96→96, FrontEnd 72→72, Fetch 186→186 | gate 1 byte-identical @4 seeds; **diag-on** `PYO3_VAND_PAIR=1` + `PYO3_VAND_FTQC=1` (428-line payload + `pend=1` hit rows on bne/beq) identical |

**Both `fv-csr` blockers were answered before merge** (implementer resumed after
a provider error): (1) `TRAP_WRITE_KEYS` equivalence — producer enumeration over
`commit_cl.py:2632-2688` + `fu_pool_cl.py:1013/1031` plus an escape probe on the
trap ELFs (31 calls) showed **0 escapes** and only the documented string key
`_redirect`; (2) the sibling-copy ReadOperand harness quirk reproduced **exactly**
on a pristine zero-edit copy (conftest double-load binds `MetadataKey` to a class,
not the module) → filed below as a separate test-infra issue.

**Residual note accepted on merge:** `decode_cl.py:2043-2051` is not a pure
wrapper move — OLD skipped when the callback was unwired, NEW skips when the
*returned value* is `None`. BAC's `_get_last_valid_bb_idx_method` returns
`s._state_last_valid_bb_idx[tid]` initialized `[-1]` and never `None`, so the two
are equivalent in the composed model and in unwired standalone Decode tests.
Flagged for a follow-up nit commit if the campaign closes clean.

**Main-agent review of `fv-csr` before any merge (both must be answered):**
1. `csr_file_cl.py` added a module-level `TRAP_WRITE_KEYS` tuple (12 entries) so the
   two R23 loops can be `range(12)` instead of iterating a dict. That is a real
   narrowing: any int key a producer sends that is not in the table is silently
   dropped. Static enumeration of the comment's claim is not sufficient evidence —
   an assertion probe at the consumption site over the trapping ISA tests is.
2. It claims the ReadOperandInt/Mem block suites fail for *any* `sa-*-pymtl3`
   sibling copy (infra quirk, not its edits). Must be demonstrated against a
   PRISTINE zero-edit copy, not asserted.


**Wave-A independent verification sweep (sub-agent, OLD `453e2b4b33` vs staged
NEW): ALL PASS — 44 OLD/NEW pairs, zero divergence.**
- Fetch/icache paths (the fv-ptf re-seed removal) — `rv64ui-p-{bne,jal,jalr,add}`,
  `rv64ui-v-add` (@19410, the I-cache refill-under-VM case), plus extra stress the
  verifier added unprompted: `rv64si-p-icache-alias`, `rv64ui-p-fence_i`,
  `rv64ui-v-fence_i` (I-cache flush paths) — byte-identical commit traces + same
  cycle counts at perms {1,2,3,7,11,42} (+99). It confirmed the perms really
  produce different schedules (SCHEDHASH `8088c0…`→`6fca3e…`) rather than the
  sweep being one schedule seven times.
- **Re-seed-removal claim, independently checked**: static — in NEW nothing outside
  `@update_ff` reads `_state_icache_buf_*`/`_state_next_txn_id` (pure anchors), and
  no stale `_next_*` name survives anywhere in o3/, block-tests, testbench or
  tools; empirical — identical on all runs above. Both halves hold.
- Reset/trap sensitivity: `rv64mi-p-illegal` (trap→flush→refetch) MATCH @ {1,2,3}
  (4393 cyc, 449-line log).
- `rename_cl.py` diag hunks: `TRACE_D2R=1` full stdout byte-identical (2850
  `[REN_*]` lines incl. 1006 REN_DECREQ + 1324 REN_LOOP, md5 `af8861d1…`).
  `REN_FREELIST_EMPTY` isn't exercised by that ELF; the verifier judged its hunk
  formatting-preserving (same slice values) — consistent with my own review that
  `collected` cannot exceed `num_renamed`, so no truncation path exists.
- Suites: Fetch 186 / FrontEnd 72 / BAC 96 / SM 28 / Rename 84, 0 failed.
- Checker: whole `o3/` = 93 err / 67 warn (expected Wave-B residue; grep shows 0
  hits in the three merged files); individually all three `No violations found.`
- Caveat noted: the verifier ran OLD/NEW **in parallel per pair** (against the
  sequential-sims guidance). Harmless here — det+perm pins the schedule, and no
  run hit the 5-min hang threshold — but Wave-B verifiers should stay sequential.


**Tree progress after Wave-A merge (rename + sm + ptf staged):** `o3/` fv-strict
= **160 records / 93 errors + 67 warnings** (from 208 / 140 + 68) — 48 records
cleared; 1 new rule-scoped waiver exists in the whole staged set (`sm:193`).

**Latent bug found by `fv-ptf` (OUT of scope here — needs a user decision, tracked
in status.md Open Issues):** `per_thread_fetch_cl.py:649` `drain_ifc`'s
`rdy=lambda: s._state_pending_fetch_queue_count > 0` names an attribute that does
not exist (the real one is `_state_fetch_queue_count`, declared @362/393/449/573).
`fetch_cl.py:828` does call `s._cfg_pt_drain[tid](1)`, so the drain branch raises
`AttributeError` when its rdy is evaluated; green suites/ISA tests mean that rdy
is never reached true in the current tests. Not checker-flagged (R20 only inspects
pending-var references), and fixing it converts a latent crash into a real guard =
behavior change → deferred, do not silently fix in an fv-strict batch.

fv-strict = **177 records / 110 errors** (from 208 / 140) — 31 records cleared.

**Independent schedule-robustness verification (sub-agent, pre-change
`453e2b4b33` tree vs staged tree, 22 sequential sim runs):** **PASS, zero log
diffs.** `rv64ui-p-add` deterministic + perms {1,2,3,7,11} non-det (identical
`HALTED cyc=2454`, byte-identical logs), plus exception/CSR coverage
`rv64ui-p-ma_data` (@7852) and `rv64si-p-dirty` (@2275), all 5 seeds OLD=NEW.
Checker on canonical: `No violations found. (18 waivers)` exit 0; suites
StorageManager 28, Rename 84. Two tool-usage corrections recorded: `commit_log.py`
takes `--elf <path>` (not a positional arg), and setting `PYMTL3_SCHED_PERM_SEED`
*implicitly* forces the deterministic branch (`DynamicSchedulePass.py:95-116`), so
a "non-deterministic sweep" is really N seeded permutations of a stable base
order — which is exactly the reproducible-variation property the sweep needs.


Wave-A `fv-sm` notes for later batches:
- Round 1 also surfaced the R21/R_FV01 @970 fix (newest-first `while` scan →
  constant-bound `for` with `i = count-1-_k`) clearing 10 records at once (5
  callee readers × 2 rules) — the same pattern applies to any other read-helper
  while-loop.
- The `_pair_out` case is the template for **diag-only alias cells**: constant
  `[None]` init + element write inside the existing `@update_ff` block + reset in
  `if s.reset:` + a rule-scoped `allow=R_VAR` to keep a name another file reads by
  `getattr`. Use `allow=<RULE>` (the checker supports it; 13 existing sites in
  `o3/`) rather than a blanket waiver, so other rules stay live at that line.

Review note on `fv-rename` (accepted): all 3 hunks live inside
`os.environ.get("TRACE_D2R")` diag branches — datapath untouched, so the "diag
code stays in the model" policy (P6) and P3's advice are satisfied together. The
`_dr_sns` loop bound `s._cfg_rename_width` (=8) is safe because `decode_cl`
populates `dr_insts` with `count ≤ MaxWidth` (8) and the restructure also keeps a
`len()` guard; `_bad_sns` bounded by `_cfg_rename_width` because `collected` is
capped by `max_insts ≤ _cfg_rename_width - to_iew_index`.

Wave-B batches (`fv-rob`, `fv-sq`, `fv-commit`, `fv-lsq`, `fv-bpred`, `fv-bac`)
start only after Wave A is merged + staged, from copies force-re-made on merged
canonical.

## 7. Side findings (NOT part of the fv-strict fix set — tracked, not acted on)

1. **`rv64mi-p-illegal` is not run-to-run reproducible even on unmodified code**
   (4376 vs 4390 for the same tree/path/env; schedule hash identical). A
   pre-existing schedule-robustness hole on the trap path, exposed by this
   campaign's controls, not caused by it. Needs its own debug round (Trap #13/
   #20 shape). Leading suspect: `SimpleSchedulePass.py:128` unsorted
   `list(top.get_all_update_ff())` iteration.
2. **Block-test harness: `sa-*-pymtl3` sibling copies break ReadOperandInt/Mem**
   (13F/1 and 6F/0) via a path-dependent conftest double-load that binds
   `pymtl3.dsl.MetadataKey` to a class instead of a module. Reproduced on a
   pristine copy with zero edits → an infra bug in the copy workflow, not model
   code. Affects `tools/make_pymtl3_copy.sh` users generally.
3. **`tools/diag/commit_log.py:167` crashes on `rv64uziccid-v-ziccid` on CANONICAL**
   (`IndexError` on `prf.state_int[pr.flat_index]` for a squashed-head redirect, after
   80 core lines) — a *tool* bug, reproduced identically on both trees, so the
   260K-cycle ELF is currently unreachable through the diag tool (use
   `tools/sched_bisect/pyo3_run_one.py` or the pytest guard instead).
4. **`commit_cl.py` had a double-declaration shadow** for `s._pending_interrupt`
   (live `[False]*N` @238 + stale SSIP-era `[None]*N` @368; the second re-init is
   what R17 recorded as the construct init). Removed by fv-commit. General lesson
   for the remaining batches: when R17 says "reset ≠ init", check for a second
   declaration before touching the reset line.
5. **`per_thread_fetch_cl.py:649` `drain_ifc` rdy names a nonexistent attribute**
   — see status.md Open Issues (found by fv-ptf; deliberately not fixed).

### Merge-hold rationale (fv-bac)
The change is verified and its copy is intact, but the other four Wave-B
implementers are **baselining against the canonical worktree** right now
(gate 1 = canonical vs copy). Merging `bac_cl.py` mid-flight would move the
reference under them; the restructured scan is inside an env-gated diag branch so
it *should* diff to zero, but there is no reason to spend that bet. Merge it
together with the next Wave-B landing once the in-flight agents report.
Wave-B copies already contain pre-merge `bac_cl.py`; that is fine — no batch
owns it, so there is no conflict, only a stale-but-inert copy of it.

### fv-bac audit notes (main agent, before merge)
- 11 waivers are all rule-scoped, one per violating line (2 inline trailing, the
  rest on the diag line itself); audited the 5-below scan window at each: no
  datapath line falls inside any window (`allow=R23,R24` sites pair loop+append
  only; the pre-existing `allow=R30` @257 and the new `R_VAR,R14` @252 are 5 lines
  apart but each covers only its own declaration).
- R_FV02 bound = `s._cfg_max_pending_updates = P.MaxBPUHistoryDepth + 4`. I
  verified the derivation is real, not a magic number: all three cpred variants
  (`gshare_cl.py:123`, `bimodal_cl.py:113`, `tage_cl.py:136`) compute
  `cfg_hist_depth + 4`, gshare passes it as `cfg_max_write_entries_per_cycle`
  (:140), and `storage_manager_cl.py:1372` refuses writes past
  `_cfg_max_write_entries` — so the clamp is ≥ the real `_pending_we_count` max.
  The implementer's reason for a *mirror* instead of reading the SM's attribute is
  a checker fact I confirmed: `R_FV02._is_constant_bound` accepts an `Attribute`
  only when `node.value.id == "s"`, so `s.bpu.cpred.chkpt._cfg_max_write_entries`
  can never pass. Worth remembering for other cross-component bounds.
- Residual risk (recorded in the file's own comment): BAC is now tied to the
  predictor's `+4` sizing convention. Acceptable for a diag-only scan; if a
  future cpred overrides `cfg_max_pending_updates` larger, this bound must rise.

## 8. PRIOR-CAMPAIGN CONTEXT (important — affects the definition of "done")

An **earlier, complete `--fv-strict` campaign** exists:
`docs/superpowers/plans/2026-08-11-plan-set-fv-strict-clean.md`, committed
**`704298a34f`** ("clear cl_check --fv-strict violations across all CL models"),
reaching **0 errors + 2 warnings** suite-wide. Its policy decisions are
therefore precedents that bind this round:

- **Waivers required explicit user permission per item**, and the authorized set
  was small: **R32 dataclass constructors** + "Class-3 protocol tokens" + the
  two **R33 `amo_op`** sites (lsq_parent, sq_store) which were
  **user-DECLINED for Enum conversion** ("cross-4-file string protocol; Enum =
  protocol change"). ⇒ The `amo_op` R33 gap fv-lsq reported this round is the
  **SAME** item already adjudicated in August; the correct action is the
  previously-authorized waiver, not a new decision. Same for every other R33
  `amo_op`/protocol-string site.
- **Four checker defects were authorized to be FIXED IN THE CHECKER** (not the
  model): `is_suppressed` span, R_FV08 `_BUILTINS` += `any`/`all`, R33 skipping
  `ast.Subscript.slice`, and cfg-variable registration through `if`/`try`
  bodies. I verified all four are present in the current checker (`r_fv08:86-87`,
  `r33:110/194`, `r32:82`, `ast_utils:311/1661`) and that the checker has had no
  new commits since `704298a34f` — so the checker is unchanged since that
  campaign and these fixes are intact.
- **Precedent that a design change may be accepted even at +1 cycle** when the
  alternative is a waiver (P1's fence-complete and lq_core.insert paths took
  ACCEPT +1 CYCLE, with tests updated). ⇒ For fv-sq's `state_sq` R15 write,
  "restructure" is acceptable **if** it is the same class of layered-routing fix
  the parent already took for its other 12 write-classes — NOT a new design.
- ⚠️ **That campaign also landed a known regression** (rv64ui ISA Testbench
  timeout, tracked separately, bisected later). So "checker-clean" and
  "behaviorally correct" were already known to diverge under this checker; our
  §1/§1.1 gates exist precisely to catch what it missed.
- The task framing ("clear all fv-strict violations") was **already achieved once
  and then regressed** — 178/59 → 0/2 in August, back to **208/140** by
  2026-09-15. This round's work should therefore end with a **CI gate** or a
  documented re-check cadence, not just a green tree; otherwise it regresses a
  third time. (Parked as an Open Issue: wire `cl_checker --fv-strict o3/` into
  the pyo3-ci workflow with a baseline allowlist.)

## 9. Round-1 merge ledger (FINAL, 2026-09-16)

| batch | files | result | gates |
|---|---|---|---|
| fv-rename | `rename_cl.py` | 7→0 | Rename 84; gate1 byte-identical; TRACE_D2R stdout identical |
| fv-sm | `storage_manager_cl.py` | 24→0 (1 waiver) | SM 28; gate1 + on-gate `PYO3_VAND_PAIR` identical |
| fv-ptf | `per_thread_fetch_cl.py` | 17→0 (0 waivers) | Fetch 186/FrontEnd 72/BAC 96; gate1 + perms |
| fv-csr | `csr_file_cl/write_back_cl/read_operand_base_cl/decode_cl` | 2/6→0 | CSRFile 29/WriteBack 89/RO 48+14+6/Decode 105; gates 1+2 |
| fv-commit | `commit_cl.py` | 9/8→0 (1 waiver R20) | Commit 65/ROB 59/IEW 112; gates 1+2 |
| fv-bac | `bac_cl.py` | 12/1→0 (11 diag waivers + R_FV02 fix) | BAC 96/FrontEnd 72/Fetch 186; gate1 + diag-on identical |
| fv-rob | `rob_cl.py` | 30/8→0 (6 diag waivers) — **incl. ADR-0045 ledger** | ROB 59/Commit 65/Rename 84/SQStore 117/LQCore 118/WriteBack 89; gates 1+2; occupancy ≤2/8; 0 stalls; union-equiv 0/608 |
| fv-lsq | `lsq_parent_cl/lq_core_cl/dtlb_probe_cl` | 12/17→0 (R33 amo_op waiver) | LSQParent 265/LQCore 118/DTLBProbe 29/SQStore 117; gates 1+2 |
| fv-bpred | 7 BPU files | 15/18→0 + **1 R_VAR handled separately** | BPredUnit 96/BAC 96/FrontEnd 72/Fetch 186/SM 28; gates 1/1b/2 |
| (carve-out) | `int_iq_cl.py`, `mem_iq_cl.py` | 2→0 (`_diag_cycle`→`_state_diag_cycle`) | IQ 132 |
| fv-sq | `sq_store_cl.py` | 11/16→0 (copy clean; **merge pending final report**) | SQStore 117 baseline |
| fv-iqdiag | — | never needed (carve-out covered it) | — |

| fv-sq | `sq_store_cl.py` | 11/16→0 (4 waivers: 2×R33 amo_op precedent, 2×R_VAR/R14 dead diag cells) | SQStore 117/LQCore 118/LSQParent 265; gates 1+2 (0-diff ×9) |
| (main) | `fetch_cl.py` R29 | →0 via `# @export` annotation + comment (port IS wired by `frontend_cl.py:162`) | — |
| (main) | `lsq_parent_cl.py` R33 | →0 via the 2026-08-11 precedent waiver (user-declined Enum) | — |

**FINAL TREE STATE: 1 error, 0 warnings** (from 208 records / 140 errors / 68 warnings). The single
remaining error is `bpred_unit_cl.py:563` `_pending_vfx_pend` — the deliberate same-cycle FIXC
hand-off (arm in `_do_squash` under `up_bpu_comb`; consume-and-clear in `_predict` under the
`predict_req` CalleeIfcCL). R_VAR's `next_`/`state_` split would delay it past the tick, re-timing
the `d1fd45b5db` contract; awaiting the user's waiver decision (Aug-11 precedent waives this class).

Discovered during closure (worth recording): `run_all_rv64ua_p.sh` runs `rv64ua-p-lrsc` at a RAISED
60000-cycle cap and the canonical reference is **PASS@~42K-54K**. The `19060`/`17172` figures the
batch reports compared were 20K-capped `commit_log.py` runs — i.e. **nobody was comparing a PASS to a
PASS**. The correct runner (`python3 _run_one_test_worker.py rv64ua-p-lrsc --max-cycles 60000`) gives
**PASS@19059 on the staged tree**, so the lrsc "cycle delta" that three batches chased
(`fv-csr`, `fv-commit`, `fv-lsq`) was an artifact of the wrong tool, not a regression. Use
`_run_one_test_worker.py` for any ELF whose loop-carried dependency needs > 20K cycles.

## 10. INDEPENDENT VERIFICATION (sub-agent, OLD=`453e2b4b33` vs staged NEW) — **GLOBAL CLAIM TRUE**

| claim | result |
|---|---|
| whole-tree checker | `1 error, 0 warnings (162 waivers)`, exit=1, wall **1m46s** — the 1 = `bpred_unit_cl.py:563` `_pending_vfx_pend` (present at baseline too) |
| baseline reproduced | restored tree = **140 errors, 68 warnings (137 waivers)** — exactly the §0 baseline figure |
| per-file | 9/10 target files `No violations found.`; bpred = the 1 known error |
| gate 1 `rv64ui-p-add` seeds 0-3 | diff **0 lines** all 4; cycles OLD 2454 == NEW 2454 |
| gate 2 trap ELFs × seeds 1-3 | **9/9 full diff = 0**; cycles illegal 4391→4377, dirty 2275→2250, lrsc 19060→17172 (observations, not failures) |
| gate 4 `v-and` / `v-lb` seeds 1-3 | **full diff = 0** (11427 / 18812 lines); 19581→19506, 27660→27631; no bimodality |
| 17 block suites | **all exact, 0 failed, 1625 tests** (59/65/84/117/118/265/29/96/96/72/186/28/132/112/89/29/48) |

**Methodology finding (important for future rounds):** `tools/diag/commit_log.py` **truncates
mid-stream** — an end-of-stream `IndexError` on `prf.state_int[pr.flat_index]` for vector ELFs
(`v-and`/`v-lb`) and a short truncation with no `HALTED` line on some `lrsc` reps. That truncation
produced **apparent** `lrsc` value mismatches in two batches (files truncated mid-write). Re-running
on `tools/run_o3_trace.py --commit-output` (same format, guarded read) halts correctly at exit=1 on
both trees for all 12 runs, with 0 divergence. **Use `run_o3_trace.py` for gate 2, or
`_run_one_test_worker.py` for long ELFs; `commit_log.py` is only reliable on short straight-line
ELFs.**

Artifacts: `/tmp/fv-final/` (trees, logs, per-file checker output, suite output, drivers).
Nothing committed; index holds the staged set.

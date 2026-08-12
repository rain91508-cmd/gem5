# 2026-08-11 Plan-set: Clear `cl_check --fv-strict` violations for all CL models

Goal: clear every `cl_checker --fv-strict` violation across
`src/cpu/pyo3/pymtl3/o3/*_cl.py` — **fix properly, no workaround; a waiver
needs explicit user permission.** Phase 1 analyzers (11, on isolated
`sa-{problem}-pymtl3/` copies) all completed. This is the authoritative input
for the grill gate and Phase 2 implementers.

Baseline (canonical, det=1): **178 errors + 59 warnings across 19 files**
(128 `# cl_check: allow` comments present — most are misplaced/ineffective).

## Cross-cutting finding: three fix classes

The analyzers converged on **3 fix classes**. The grill decided the policy
split (2026-08-11, user correction):

1. **Model fix (proper)** — real discipline gap; restructure to the
   CL 5-layer pattern (pending_/next_/state_, @update_ff as sole state
   writer, fixed pre-allocated buffers + count, cfg-bounded loops). Default
   for all genuine gaps.
2. **Checker fix (fix the checker, not the model)** — the violation is a
   **false positive** / checker classification gap. **User-authorized for a
   CURATED set of 4 checker defects only** (the "7 checker defects" from the
   grill, items 1/4/6/7):
   - **(item 1) `is_suppressed` span** (ast_utils.py:165-190) — scan the
     full spanning line range of the enclosing statement, not just line + 1.
   - **(item 4) R_FV08 `_BUILTINS`** (r_fv08_pure_update_ff.py:43) — add
     `any`/`all`.
   - **(item 6) R33 subscript walk** (r33_string_to_enum.py:88) — do NOT walk
     into `ast.Subscript.slice` (dict-key false positives, e.g. dtlb_probe
     `entry["paddr"]`).
   - **(item 7) cfg registration** (ast_utils.py:1164 `_extract_statement`)
     — recurse into `ast.If`/`ast.Try` bodies so conditionally-assigned cfg
     vars (lq_core `cfg_lq_per_thread`, sq_store `cfg_sq_per_thread`) register.
   **Items 2/3 (R30 Pattern 3, R29 same-file) are NOT checker fixes — see
   below.**
3. **Waiver (`# cl_check: allow`)** — legitimately intentional design.
   **Requires explicit user permission per item.** Authorized set so far:
   item 5 (R32 dataclass constructors) + the Class-3 protocol tokens.

## Problem → analyzer → mechanism map

### P1 — lsq-parent-r15 (`lsq_parent_cl.py`) — 81 R15 + 3 R17 + 6 R30 + 1 R33
**Class 1 (model fix).** Parent `up_process`/`up_once_store_execute_resp`
mutate child `state_sq/state_lq/state_storesToWB/l1-l2_spec_shift_reg`
directly. Route all 13 write-classes (B–M) through child CalleeIfcCL →
pending → child `next_*`/`@update_ff`:
- EXTEND existing: `lq_core.insert` (D), `sq_store.insert` (E),
  `sq_store.set_phys_addr` (J), `lq_core.set_phys_addr` (K).
- NEW child ifcs: `sq_store.non_spec_release` (B), `lq_core.set_execute_fields`
  +`set_split` (F/G), `sq_store.force_complete` (H), `sq_store.set_execute_fields`
  +`set_store_data` (I), `lq_core.push_l1_spec`/`push_l2_spec` (L), move
  `up_once_store_execute_resp` into SQStoreCL (M).
- R17: add 3 `*_producer_sq_idx` to `up_clear` reset (reset 0). Trivial.
- **Grill decisions (2026-08-11):**
  - **C/L (fence_complete, L1/L2 shift):** **ACCEPT +1 CYCLE.** Route through
    child CalleeIfcCL → pending_* → child @update_ff. No waivers. ADR 0029's
    "immediately unblock" is superseded by the latency-line discipline (ADR
    0033); fence completion is a memory-ordering barrier, not timing-critical.
  - **D:** **EXTEND `lq_core.insert` kwargs, update tests.** Abandons the
    same-tick dispatch+issue guarantee (ADR 0024 D6 deviation) — block tests
    that insert+execute in one tick are split into two. Implementer must
    update those tests.
  - **R30 (6): MODEL fix (not checker).** The 5 "false positives" are
    forwarding-bridge CalleeIfcCLs and if-nested `//=` — under the 1-level
    alias rule these must be exposed at the parent level using
    checker-recognized forms (`//=`, `connect()`, or `s.X = s.child.port`),
    OR restructured so each child interface is reached at exactly one level.
    1 genuinely dead (`sq_store.has_stores_to_wb` — **delete**; the parent
    duplicates the logic in `up_clear` via `state_has_stores_to_wb`, so the
    port is unused).
  - **R33 amo_op:** waiver (cross-4-file string protocol; Enum = protocol
    change).

### P2 — iq-ifc (`iq_cl.py`) — 28 errors
**Class 1 (model fix).** Mirror the cluster IQ gold pattern (`int_iq_cl.py`,
already fv-strict-clean):
- R26: CallerIfcCL pass-through array `s.wb_wakeup_fanout = [CallerIfcCL() for
  _ in range(5)]`, wire `//=` to each cluster's `wb_wakeup`, call in
  `range(5)` loop (iew_cl.py:206-233 house pattern).
- R20/R24/R_FV02: pre-allocate `pending_broadcasts`/`pending_nack_broadcasts`
  to `cfg_max_broadcasts_per_cycle = IssueWidth*5` (40) + count; `rdy: count <
  len`; loops `range(40)`+guard.
- R_FV02 392/432: parent-level `s.cfg_max_pending_inserts = P.MaxWidth`.
- R24/R_FV04 (dispatch): fixed arrays (distinct_clusters/bucket_reqs/counts),
  mirror dispatch_cl.py:930-940.
- R_FV04/R23 (621/628): pre-allocated shadow fill + `range(5)`.
- **Grill decisions (2026-08-11):** (a) **convert ALL 20 child-callee calls**
  to the CallerIfcCL pass-through pattern for consistency (the 10 flagged +
  the 10 escaping via local routing). (b) 40-slot broadcast bound is
  load-bearing (over-run → deadlock); sizing matches cluster capacity.

### P3 — rob-sre (`rob_cl.py`) — 12 errors + 8 warnings
**Class 1 (model fix) for the 12 errors; Class 3 (waiver, user decision) for
the 7 R32 message constructors.**
- R20 (483): pre-allocate `_pending_sre_updates = [None]*cfg_insert_width` +
  count; `rdy: count + InsertWidth <= len`. (bimodal_cl pattern.)
- R20 (646): merge `_pending_squash_walk_tail` into `_pending_squash_req =
  (req, tail)` tuple.
- R23/R24 (1653/450/469): same fixed buffer + `range(cfg_insert_width)`+guard;
  `row`/`shadow` pre-allocated locals.
- R_FV02 (506): `range(n)` → `range(s._cfg_max_threads)`.
- R_FV08 (1463): inline `_apply_squash_to_sres` loop into `up_rob_ff` step 3
  (or `s._apply_squash_to_sres` s.method() form + `range(s._cfg_num_sres)`).
- R_FV12 (320/357): add `# cl_check: const_func` above `_make_sre_list`.
- **R32 (7 constructors):** user decision — (a) extend `_pre_*` reuse
  convention (4 trivially safe; 3 need field-reset block), or (b) waiver.
  Prior §7 doc already called them "acceptable".
- **Prior waiver changes:** R20's old waiver should be removed (clean fix now).

### P4 — rename-sre (`rename_cl.py`) — 14 violations
**Class 1 (model fix) for debug extraction; Class 3 (waiver) for constructors.**
- R_FV02×2 + R_FV04×7 (all debug-only `BGE_DEBUG`): extract 3 debug regions
  into **module-level pure helpers** + guarded call. Trade-off: 3 helper calls
  flagged R32 → 3 waiver comments.
- R24×2 (skidBuffer): move misplaced `# cl_check: allow=R24` comments to
  statement-start (2385/2395) — matches accepted insts-queue pattern.
- **R32×3 (ROBCkptSaveReq/RestoreReq):** user decision — waiver vs.
  construct-local `_mk_ckpt_*` wrappers.

### P5 — rename-map (`rename_map_cl.py`) — 12 violations
**Class 1 (model fix); 1 checker-fix candidate.**
- R24/R_FV02/R_VAR: fixed-size pending commit buffer
  (`_pending_commit_valid/class/arch/is_commit/tid/phys` arrays +
  `_pending_commit_count`), rdy `count < cfg_max_dest_regs`, loops
  `range(cfg_max_dest_regs)`+guard, clear `count = 0`.
- R_FV02 (1201/1218/1207): bound by `_cfg_max_arch_regs`/`_cfg_max_phys_regs`
  + guard.
- **R_FV08 (any()): checker gap** — `any`/`all` missing from R_FV08 `_BUILTINS`
  (model is FV-pure). Checker-fix candidate; fallback: explicit OR-loop.
- **print()×2 → assert (2026-08-11):** convert to `assert` (fail-fast),
  matching free_list_cl.py:621.
- **is_commit retention (2026-08-11):** **full-clear each cycle**
  (`count = 0`) — drops the dead-path retention; behavior-equivalent in
  practice.

### P6 — store-set-r20 (`store_set_cl.py`) — 9 R20
**Class 1 (model fix).** Single-slot scalar pending buffers; rdy checks a
separate `_valid` flag, not the data vars. Two validated variants:
- **Variant A (canonical):** drop `_valid` flags, None-init data vars; rdy
  references every written var; **consumers must clear data vars to None**
  (load-bearing). Requires 5 LSQParent test assertion updates.
- **Variant B (low-churn):** keep `_valid` flags; rdy checks `not valid AND
  data vars is None` (decode_cl.py:700/717 precedent). LSQParent tests
  unchanged.
- **Grill decision (2026-08-11):** **Variant B** — keep `_valid` flags; rdy
  checks `not pending_valid AND data vars is None`; LSQParent tests unchanged.

### P7 — iew-r20 (`iew_cl.py`) — 3 errors + 19 warnings
**Mixed: Class 3 (waiver) for R20; Class 1 (model fix) for R29/R30 AND
R23/R_FV02.**
- R20: legit waiver, but `# cl_check: allow=R20` is **misplaced** (line 110 vs
  107/108) — pure comment relocation.
- **R29 + R30 (19): MODEL fix (not checker).** Under the 1-level alias rule,
  restructure the interface exposure so each `lsq`/`iq` sub-interface is
  exposed at IEW level exactly one level up using checker-recognized forms
  (`//=`, `connect()`, or `s.X = s.child.port`), and `violation_signal`/
  `csr_read` are referenced within IEW's own bodies or connected via
  checker-visible `//=`. No cross-file/multi-level aliasing.
- **R23/R_FV02 (max_sn loop):** **OPT_A (2026-08-11)** — add 5 per-cluster
  `cfg_iq_size_int/float/branch/vector/mem` construct params, unroll 5
  cluster blocks (matches IQCL `up_bc_contribute`).

### P8 — sq-store-r17 (`sq_store_cl.py`) — 11 errors + 1 warning
**Class 1 (model fix).** (Validated in working copy: 0 errors after.)
- R17×6: add 6 `pending_violation_push_*` arrays to `up_clear` reset as
  `[0] * (cfg_sq_size * 2)`.
- R26×3: internal `s.clear_reservation(...)` self-calls → shared local helper
  `_clear_reservation(addr, tid)` buffering to pending; port delegates.
- R_FV02: (a) promote `cfg_sq_per_thread` if/else → top-level ternary; (b)
  `range(pending_violation_push_count)` → `range(cfg_sq_size*2)`+guard.
- **R33 amo_op:** waiver (cross-file string protocol).

### P9 — csr-fp (`csr_file_cl.py`) — 7 violations
**Class 1 (model fix).** `_FP_FFLAGS/_FP_FRM/_FP_FCSR` are CSR-number
constants, not state. **Grill decision (2026-08-11): Option A** — make them
module-level constants next to `MISA_DEFAULT`; edit the 11 `s._FP_X` read
references to bare `FP_X`. R_FV12: add `# cl_check: const_func` above
`_make_fflags_pending`.

### P10 — fv02-remaining (commit/free_list/lq_core/write_back) — 4 R_FV02
**Class 1 (model fix) ×3; Class 2 (checker fix) ×1.**
- commit:1348, write_back:782, free_list:618 → `range(cfg_*)+break` guards
  (same-file precedent).
- **lq_core:1581: checker false positive** — `cfg_lq_per_thread` assigned in
  `if/else`, `_extract_statement` doesn't recurse. **Option A (root):** fix
  `_extract_statement` to recurse into `ast.If`/`ast.Try`; **Option B:** model
  `range(cfg_lq_size)`+break. (Same defect as sq_store cfg_sq_per_thread.)

### P11 — misc-warn (R32/R33/R28/R29 across 11 files) — 29 warnings
**Class 3 (waiver) for constructors + protocol tokens; Class 1 (model fix)
for module-level helpers; Class 2 (checker fix, authorized items) for the
false positives.**
- **Class A — 22 pure @dataclass constructors:** **waiver** (item 5 — user
  authorized). The `is_suppressed` span fix (item 1) will also make existing
  closing-paren waivers effective, reducing how many new waivers are needed.
- **Class B — module-level helpers** (`_finalize_load_data`×4 lq_core,
  `_apply_squash_to_sres` rob): **proper-model-fix** — move into construct()
  as local functions (rob: `s.`-method + `range(cfg_num_sres)` loop).
- **Class C — R33:** dtlb_probe:328-329 **checker fix** (item 6 — subscript
  walk); lsq_parent/sq_store amo_op → **waiver** (protocol token).
- **Class D — R28** `Type=tuple`: fixed 2-tuple (hit,data), deliberate —
  **waiver** (comment relocation; item 1 makes it effective).
- **Class E — R29** `s.csr_read`: **MODEL fix** (item 3) — expose the
  connection at IEW level via a checker-visible `//=`, or restructure so
  `write_back.csr_read` is reached at one level up.

## Cross-fix conflict surface

Files touched by >1 plan (need merge-order care):
- **`lq_core_cl.py`** — P1 (new ifcs + state write routing) + P8/P10
  (`cfg_lq_per_thread` R_FV02). P1 owns the big change; P8/P10 are small.
- **`sq_store_cl.py`** — P1 (insert/phys_addr/force_complete ifcs) + P8
  (R17/R26/R_FV02). Both touch `up_clear`, construct, and the writeback path.
  **Merge order: P8 (self-contained fixes) then P1 (interface additions), or
  combined.**
- **`iew_cl.py`** — P7 only.
- **`rob_cl.py`** — P3 only (P11's Class B `_apply_squash_to_sres` is the SAME
  function P3 inlines — P3 supersedes it; P11 should defer rob to P3).
- **`rename_cl.py`** — P4 only.
- **`rename_map_cl.py`** — P5 only.
- **`iq_cl.py`** — P2 only.
- **`csr_file_cl.py`** — P9 only.
- **`store_set_cl.py`** — P6 only.
- **`lq_core_cl.py`/`sq_store_cl.py` cfg if/else** — P8 + P10 both touch the
  cfg-promotion pattern; the checker-side `_extract_statement` fix (P10 Option
  A) would subsume both (decide before implementing).

## Checker fixes (Class 2) — AUTHORIZED SET (4 items, user-confirmed)

The grill authorized a **curated set of 4 checker fixes only**. The checker
has a test suite (`cl_checker/tests/run_tests.py`, 44 cases) that must stay
green after each; add regression cases.

1. `is_suppressed` (ast_utils.py:165) — scan the full spanning line range of
   the enclosing statement, not just line + 1 above. (clears misplaced-waiver
   R32/R28 warnings across iew/rob/etc.)
2. R_FV08 `_BUILTINS` — add `any`/`all`. (clears rename_map R_FV08×1)
3. R33 — don't walk into `ast.Subscript.slice` (dict-key false positives;
   clears dtlb_probe R33×2).
4. R_FV02/cfg registration — `_extract_statement` recurses into `ast.If`/
   `ast.Try` (clears lq_core:1581 + sq_store:2348 cfg R_FV02 false positives).

**NOT checker fixes (user decision):** R30 Pattern 3 (item 2) and R29
same-file (item 3) are **model** fixes — the rule "interface alias can only
cross 1 level of hierarchy" means the MODEL must expose each sub-component
interface at exactly one level up, using checker-recognized exposure forms
(`//=`, `connect()`, or a 1-level `s.X = s.child.port`), and must not rely on
the checker seeing multi-level or cross-file aliasing.

## Waivers — authorized (2026-08-11)

**Approved:**
| Site | Rule | Reason |
|------|------|--------|
| rob_cl.py 7× ROB*Resp constructors | R32 | dataclass message ctors — **item 5 authorized** |
| rename_cl.py 3× ROB ckpt req constructors | R32 | same — **item 5 authorized** |
| rename_cl.py 3× debug-helper calls | R32 | module-level debug helpers — approved |
| iew_cl violation_signal | R20 | legit single-slot pulse; **comment relocation** (line 110 → 107/108) |

**Not yet approved (deferred):**
| Site | Rule | Reason |
|------|------|--------|
| lsq_parent/sq_store amo_op | R33 | cross-4-file string protocol token — **user declined for now** |
| read_operand_base bypass_query | R28 | Type=tuple deliberate — **user declined for now** |

**Not waivers (resolved by other means):**
| Site | Rule | Reason |
|------|------|--------|
| write_back csr_read / iew csr_read | R29 | **model fix** (item 3) |
| iew_cl R30/R29 (19) | R30/R29 | **model fix** (item 2) |
| rename_cl 2× skidBuffer | R24 | comment relocation (fix, not waiver) |

## Grill state (2026-08-11) — decisions locked

1. **Policy split:** Class 1 model-fix default; Class 2 checker-fix for the 4
   authorized items (1,4,6,7); Class 2 **model-fix** for items 2,3 (1-level
   alias rule); Class 3 waiver for item 5 (R32 ctors) + approved R20 comment
   relocation.
2. **Per-problem decisions locked:**
   - P1: C/L **accept +1 cycle**; D **extend insert + update tests**;
     R30 **model fix**; has_stores_to_wb **delete**.
   - P2: **all 20** child-callee calls → CallerIfcCL.
   - P5: print→assert; **full-clear each cycle** (is_commit retention drop).
   - P6: **Variant B** (keep _valid flags).
   - P7: **OPT_A** (unroll 5 clusters).
   - P9 (csr-fp): **Option A** (module-level constants) — recommend;
     implementer confirms.
3. **Checker fixes (4 authorized):** is_suppressed span, R_FV08 any/all,
   R33 subscript, cfg recursion. Implement + keep 44-case suite green.
4. **Waivers approved:** R32 ctors (rob 7 + rename 3 + debug 3), R20 iew
   comment relocation.
5. **Still open (user declined for now):** R33 amo_op (2 sites), R28
   Type=tuple (1 site). These keep their violations until the user decides.
6. **Cross-file conflicts:** merge order **P8 → P1** for sq_store/lq_core
   (P8 self-contained first, verify, merge; then P1 force-re-copies canonical
   containing P8 and adds the new child ifcs on top).

## Merge progress (2026-08-11)

- **P8 sq-store** — MERGED + VERIFIED (cl_checker 0E/1W declined, SQStore 117/117, LSQParent 265/265, ISA sanity 4/4). Staged.
- **P6 store-set** — MERGED + VERIFIED (0E/0W, StoreSet 19/19). Staged.
- **P10 fv02-remaining** — MERGED + VERIFIED (0E/7W pre-existing, Commit 65/65, FreeList 23/23, WriteBack 89/89, LQCore 116/116). Staged.
- **P4 rename-sre** — MERGED + VERIFIED (0E/0W, Rename 84/84, imports OK). Staged.
- **P9 csr-fp** — MERGED, VERIFY sub-agent running. Staged.
- **P5 rename-map** — MERGED + VERIFIED (12→1; the 1 = any() R_FV08 resolved by checker-fix; Rename 84/84). Staged.
- **P3 rob** — MERGED + VERIFIED (20→0, ROB 59/59, IQ SRE 37/37). Staged.
- **P7 iew** — MERGED + VERIFIED (0E/19W-P11-scope, IEW 113/113, backward-compat confirmed). Staged.
- **P2 iq** — MERGED + VERIFIED (28→0, IQ 132/132). Staged.
- **P11 misc-warn** — MERGED + VERIFIED (0E/2W-dtlb-R33-checker-pending; 736 block tests passed; 3-way merges preserved P7/P10). Staged.
- **checker-fixes** — MERGED + VERIFIED (48/48 suite; 4 false positives cleared; bpred_unit surfacing confirmed as expected plan-gap). Staged.
- **NEW — bpred-unit (plan gap):** MERGED + VERIFIED (8 R26 + 2 R30 → 0; BPredUnit 93/93, BAC 96/96, FrontEnd 72/72; checkpoint equivalence confirmed). Staged.
- **Remaining after P1 + bpred-unit:** 2 user-declined R33s (lsq_parent amo_op, sq_store amo_op). read_operand R28 was resolved by the is_suppressed-span checker fix.
- **Full-suite baseline after P1 (all 11 problems merged, checker-fixes merged):** **8 errors + 4 warnings** (from 178/59) = 8 R26 + 2 R30 bpred_unit (plan-gap, in progress) + 2 R33 amo_op (declined).

## Arc complete (2026-08-11)

**Committed `704298a34f`** — full-suite **0 errors + 2 warnings** (2 R33 amo_op, user-declined). All 11 problems + checker-fixes + bpred-unit merged/verified/staged. Block suites green across the board.

**Known regression (tracked as open issue, NOT fixed here):** rv64ui ISA Testbench integration times out (pipeline stall). P1-innocent (A/B-verified); attributed to the parallel merges (P2/P3/P5/P7/P11/bpred-unit). Next arc: bisect + fix. Pre-commit style-checker auto-fixes are unstaged (formatting-only) + `IEW/test_probe.py` stray — clean up before next commit.
- **P1 lsq-parent** — MERGED (0E/1W-lsq_parent, 0E/0W-lq_core, 0E/1W-sq_store; 3-way merged lq_core/sq_store to preserve P8/P10/P11; 7 test files updated for +1-cycle/interface changes), VERIFY sub-agent running (CRITICAL — largest merge). Staged.
- Full-suite baseline after P8/P6/P10/P4: **143 errors + 56 warnings** (from 178/59).

# FTQ/Fetch CL code — audit of commit 82f99a86e1 ("land BAC/BPU/FTQ/Fetch review fixes")

**Date:** 2026-10-30 (commit dated 2026-10-31 +0800)
**Pulled:** `24729b472e` → `82f99a86e1` by fast-forward pull, working
tree clean before and after. The commit is 30 files,
+1965/−491, spanning BAC, BPU, FTQ and Fetch.
**Scope of this audit:** FTQ/Fetch CL code only — `ftq_cl.py`,
`per_thread_fetch_cl.py`, `fetch_cl.py`, `storage_manager_cl.py`,
`frontend_cl.py` (one import line), and the FTQ/Fetch tests that
pin them. BAC code (C-01…C-11), BPU code beyond its FTQ call
site, TAGE code, and the commit's spec edits outside the FTQ spec
are **out of scope** except where an interface touchpoint forces
a mention. The FTQ spec changes in the commit are read as
supporting evidence for the code, not audited as spec text.
**Method:** read the full FTQ/Fetch CL diff, re-checked the
mechanisms against the current tree (SM apply order, tick
phase order, getter call site, counter commit path, test pins),
and `py_compile` on the five changed CL files (clean).
**Suites were NOT re-run by this audit.** The commit message
claims "suites green; 204/204 dark, armed and TAGE-armed; streams
identical"; those claims are reported, not re-verified here.
**Verdict: PASS with observations.** Every FTQ/Fetch code item
from `ftq-fetch-cl-code-issues-consolidated-2026-10-30.md` that
this commit claims to land is in fact landed, and the mechanisms
check out against the CL's own ordering rules. No new FTQ/Fetch
CL defect was found in the diff. One spec-code gap survives
(O-1, LOW): the F-01 spec counterpart the commit's own plan
proposed was not made. The remaining observations are
conservative-direction quirks and one harmless residual, not
defects.

## 1. What landed, item by item

All references are to the post-pull tree unless marked "diff".

| Code-issues item | Landed as | Where |
|---|---|---|
| F-01 (VF-01, BLOCKER): IALIGN seal + TrapPending | Yes, exactly as specified | `per_thread_fetch_cl.py` IALIGN arm: `_pending_status = FetchStatus.TrapPending`, `_pending_assembly_sealed = True`, then the pointer advance and `break` (diff hunk at ~1529) |
| F-02 (VF-02): top ledger slot | Yes, one character + comment | `abandon_unsent_icache_entry`: `idx > _cfg_num_icache_entries` (was `>=`), with the free-list `1→…→entries→0` rationale in the comment |
| F-03 (VF-10 silent drop): refusal visibility | Yes, counters, not repair | `ftq_cl.py`: `_pending_perf_ftq_inserts_refused` (capacity) and `_pending_perf_ftq_inserts_dropped_control` (Invalid / same-cycle squash-reset), both ports, committed in `update_ff`, cleared on reset, exposed in `get_perf()` |
| C-01 pending-inclusive fullness (the FTQ half) | Yes | `ftq_cl.py:_count_with_pending` feeds `is_full` and `num_free_entries`; `rdy` via `_has_insert_capacity` (global SM full) |
| F-09 (G6): squash-flush getter | Yes, and the consumer moved | `ftq_cl.py:get_sq_flush(tid)` returns committed `(bits, seq)`; `bpred_unit_v2_cl.py:5129` calls it ("its getter, never by reaching into `_state_sq_flush_*`"); no direct `_state_sq_flush_*` read remains in the BPU file |
| F-10 (G10f): oldest-anchor deletion | Yes, all three layers | `ftq_cl.py:get_oldest_bpu_anchor` callee + port deleted; `storage_manager_cl.py:find_oldest_bpu_anchor` deleted (its docstring carried the deleted inheritance rule); `bb_idx_covering_pc` docstring reworded to "no oldest-row fallback"; FTQ spec §4.8 stub already in place from the apply pass |
| F-11 (G10c): NoGoodAddr retirement | Yes, hole left deliberately | Enum value 12 replaced by a comment ("Leave the hole rather than silently renumber a wire"); `_is_valid_paddr` deleted. This matches the deletion advice in the code-issues review exactly |
| F-12 (G10m): dead controls | Yes, all three | `_pending/_state_predicted_branch`, the walk check, `get/set_predicted_branch` deleted; the vacuous `pt_icache_req_valid` veto deleted (replaced by a comment naming the real guards); SM `find_oldest_bpu_anchor` deleted (see F-10) |
| F-13 (G10i): dead txn counters | Yes | `_pending_next_next_txn_id` / `_state_next_txn_id` initialisations, resets and latch line deleted; "txn_id = idx" comments replace the "do NOT reset (unused)" comments |
| VF-22 (part): comment rot | Yes, the items in the diff | `fetch_cl.py` Step 7 comment corrected to the D13 fill-time pop; `fd_inst_fetch_tick` comment corrected to "carried at 0; no producer (G10b)"; FTQ header "Locked=2" comment corrected to two states; head-register comments corrected to "no head register; `sm_peek_front` is the head" |
| Frontend import | Yes, trivial | `frontend_cl.py` drops the unused `BACTickResp` import (BAC-side cleanup surfacing in the frontend file; no behaviour) |

Not in this commit, correctly: F-04/F-05 (SMT, G7 deferred),
the Decode fault-exemption question (undecided, out of scope),
and any repair of a refused insert (the counters observe; the
queue still does not repair, as F-03 specified).

## 2. Mechanism checks (why the landed code is believed, not just present)

- **F-01 ordering is safe.** Phase 1 signal processing runs
  before `_fetch` (`_tick_dispatch` calls
  `_check_signals_and_update` first; the tick code comments
  say so explicitly), and Phase 3 reports `_pending_status`.
  The IALIGN arm's `TrapPending` assignment therefore cannot
  be overwritten by same-tick signal processing, and the seal
  (`_pending_assembly_sealed`) is the separate D17 state that
  survives the next cycle's Priority 3a release of the status
  — which is exactly the seal/status split D17 requires.
  The arm runs only under the Phase 2 `Running` /
  `IcacheAccessComplete` gate, as before.
- **C-01 pop-not-subtracted is justified by the SM's own
  order.** The SM apply pass commits `push_back` before
  `pop_front` (its order comment: "commit push_backs →
  commit inserts → execute pop_fronts"), so a buffered pop
  cannot free a slot a same-pass insert could use. Counting
  the pop would make `rdy` true for an insert the apply
  pass must then refuse — the exact failure C-01 fixes.
  The one-cycle full-release bubble this preserves is the
  one the validated review already accepts.
- **Counter separation is exact.** In `up_ftq_sm` the
  capacity branch (`sm_push_back` returns INVALID) and the
  control branch (Invalid status or same-cycle squash/reset
  bit) are distinct `else` arms on both ports, and each
  increments only its own counter. A test asserting the
  separation exists (see §3). The counters ride the normal
  `_pending_perf_*` → `update_ff` commit path and are
  cleared on the reset branch, so they cannot leak across
  a reset the way the F-02 slot did.
- **Getter returns committed state, as contracted.** FTQ
  §4.4a (as updated by this commit) says the getter returns
  the committed record and that `reset_state` records
  nothing; the implementation reads `_state_sq_flush_*`
  directly and the new `test_ftq_sq_flush_getter.py` pins
  both the return value and the reset behaviour.
- **Deletions leave no dangling caller.** Post-pull greps
  find no remaining code reference to `get_oldest_bpu_anchor`,
  `find_oldest_bpu_anchor`, `set/get_predicted_branch`, or
  `_is_valid_paddr` in the model, and no remaining reference
  to `_state_next_txn_id` / `_pending_next_next_txn_id`.
  (One comment mention survives in `bac_v2_cl.py:1076` —
  "fallback, removed; `get_oldest_bpu_anchor` has no BAC
  caller" — which is a historical note, not a caller, and
  the deliberate `test_the_getter_does_not_exist` guard in
  the FTQ tests is intentional.)

## 3. Test pins (read, not run)

- F-01: `test_fetch_v2_d14_two_slot_fill.py:824`
  `test_an_ialign_fault_seals_at_the_first_misaligned_position`
  — exactly one IALIGN fault, `TrapPending`, seal true, and
  no second fault on the following cycle; squash clears the
  seal. This is the pin the code-issues review asked for.
- F-02: `test_fetch_v2_ft_stamped_pdb.py:645`
  `test_abandoning_the_top_slot_returns_it_to_the_free_list`
  — slot 8 squash-before-send returns to the free list.
- C-01/F-03: `test_ftq_full_pending.py` — pending insert
  counts as full before the edge; pending pop makes room
  only after it applies; refused insert counted; normal
  fill never refuses; control drop not counted as capacity
  refusal. The five tests map one-to-one onto the mechanism
  claims in §2.
- F-09: `test_ftq_sq_flush_getter.py` — getter returns the
  committed record; `reset_state` does not record a flush.
- F-10: `test_ftq_cl_spec_alignment.py`
  `test_the_getter_does_not_exist` — the deleted getter
  cannot silently return. (The BACV2 guard asserting the
  port does not exist on the BAC dut is a separate, still
  valid guard and is untouched by this commit.)

## 4. Observations

### O-1 — LOW: F-01's spec counterpart was proposed but not made

The commit's own plan document (landed in the same commit
under `docs/`) proposes a Fetch §3.9 edit naming the IALIGN
arm as a **surfaced** fault for seal purposes, with the
2-mod-4 / `misa.C=0` rule stated explicitly. The commit does
**not** touch `Fetch_Block_Spec.md` at all. The current Fetch
spec discusses IALIGN only as an instruction-size rule
(§3.3 grill note, §3.5 table, §6.5-adjacent comment) and does
not state that the IALIGN arm seals and sets `TrapPending`.
The code is correct and the spec no longer contradicts it
(the old §3.3 pseudo-code omission was already handled by
the apply pass's attribution work), but a reader
implementing from the spec alone would still miss the seal
on this arm — the same class of gap VF-01 was. Fix: one
paragraph in Fetch §3.9 (or §3.3), no code change, no grill
needed (the ruling is F-01 itself).

### O-2 — LOW (conservative direction): `size()` is still committed-only

The commit correctly carves out the §4.9 exception in the
FTQ spec: `isFull` and `numFreeEntries` are pending-inclusive
(`count_eff`), while `isEmpty`, `isHeadReady` and `size`
read committed state only. Consequence: during a cycle with
a buffered insert, `size(tid) + numFreeEntries(tid) !=
FTQSize`. No composed caller of `size` was found in the
model (the callee exists; BAC gates on `is_full`, not
`size`), so this is currently a documentation wart, not a
defect. If any future consumer sums the two, it will
miscount for exactly one cycle. The spec's §4.9 table now
states the split explicitly, so the wart is at least
visible. No change recommended unless a `size` consumer
appears.

### O-3 — NOTE (by design, not a regression): `rdy` is still the global SM gate

`_has_insert_capacity` is `not sm_is_full()` — the global
free-list test, not a per-thread `count_eff >= FTQSize`
test — while `is_full` is now per-thread pending-inclusive.
At `MaxThreads = 1` with SM depth == FTQSize the two
coincide, which is the validated configuration. Under SMT
or a depth/size mismatch they diverge in the direction the
validated review flagged (VF-10): a thread can be
pending-inclusive-full while another thread's insert is
still `rdy`-true. This is the G7 multi-thread TODO, not
something this commit introduced or was asked to fix. Do
not "fix" it by making `rdy` per-thread without revisiting
G7 — the two-port arbiter and the global free list are one
design decision.

### O-4 — NOTE (conservative direction): doomed pending inserts count toward full

`_count_with_pending` adds a buffered insert for the tid
regardless of whether that insert will survive apply (it
may be dropped on Invalid status or a same-cycle
squash/reset). The effect is fail-safe — the queue may
read full for a cycle on an insert that never lands, which
stalls a producer, rather than reading room it does not
have, which loses an FT — but it means `is_full` can be
transiently true for a doomed insert. Acceptable as is;
worth knowing when debugging a one-cycle full bubble that
does not correspond to a landed entry.

### O-5 — TRIVIAL: two residuals

- `pt_new_predicted_branch` survives as an interface field
  (`per_thread_fetch_ifc.py`, always constructed as
  `False` in `per_thread_fetch_cl.py:1080`). No model
  consumer reads it (no reference in `fetch_cl.py` or
  `bac_v2_cl.py`), so this is interface-compat residue,
  not a live control. Full removal would touch the
  interface struct and its serialisation; leaving it is
  the cheaper correct choice, but it should not be
  mistaken for a live signal by a future reader.
- The F-01 code comment says "Only the squash the trap
  provokes may un-seat the assembly." The mechanism it
  describes is un-*sealing*, not un-seating the pointer
  (the pointer is un-seated by `do_squash`/reset, a
  different act). One-word comment fix, no behaviour.

## 5. What this audit does NOT cover

- BAC code in the commit (C-01/C-05 checked inserts, C-02
  squash precedence, C-03 reset clears, C-04 update checks,
  C-06…C-09 spec corrections, BAC §3.3/§1.6 spec edits):
  the FTQ half of C-01 is audited above; the BAC half is
  a separate audit.
- BPU code beyond the `get_sq_flush` call site (the
  orphan-evaluator logic that consumes the record).
- The commit's plan document (`docs/...-plan-review-fixes-
  bac-bpu-ftq-fetch.md`, 661 lines) except where cited
  for O-1: it was read as the author's intent record, not
  audited line by line.
- Test execution: no suite was run for this audit. The
  commit's gate claims (suites green, 204/204 dark/armed/
  TAGE-armed, streams identical) are the author's, and the
  test pins in §3 are the reason those claims are
  plausible for the FTQ/Fetch half — they are not a
  substitute for running them.

## 6. Status of the code-issues list after this commit

Closed by this commit (code side): F-01, F-02, F-03
(counters; repair still deliberately absent), F-09, F-10,
F-11, F-12, F-13, and the VF-22 items listed in §1. The
FTQ/Fetch code-side blocker (F-01) is therefore cleared;
whether the FTQ/Fetch work as a whole is sign-off-ready is
a separate decision that also weighs the SMT TODO, the
undecided Decode fault-exemption question, and O-1's spec
paragraph — none of which this audit rules on.
Still open: F-04, F-05 (G7 multi-thread TODO, `status.md`),
O-1 (Fetch §3.9 IALIGN paragraph), O-5 (comment/field
residue). Nothing in this commit reopens a previously
closed item, and nothing in it contradicts the spec as
updated by the same commit (the §4.9 exception and the
§4.1a/§4.4a updates match the code exactly).

*Audit of 82f99a86e1, FTQ/Fetch CL scope only. Not committed;
written to the reviews directory as a working audit.*

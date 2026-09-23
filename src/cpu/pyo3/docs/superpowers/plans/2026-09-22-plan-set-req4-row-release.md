# Plan-set — Requirement 4: every ROB commit carries a valid `bb_idx`
# (row release, assertion A, stall)

Date: 2026-09-22
Status: **awaiting user go-ahead** — no implementation dispatched.
Origin: `docs/reviews/review_2026-09-19-adr47-v2-bac-bpu-specs.md` (F-46/F-47);
`BAC_CL_v2_Block_Spec.md` §0.1 reqs 1–4; `BPredUnit_CL_v2_Block_Spec.md` §3.3.

## 0. User rulings this plan implements (2026-09-22)

| Id | Ruling |
|---|---|
| I1 | Implement the **revised** release scheme (§3.3 `!=`). |
| I2 | A BTB-miss mispredict branch **promotes** and starts a new BB: the squash creates the new BB and thereby **ends the old BB** in the revised scheme — `bb_idx` changes, and release happens at commit when `bb_idx` switches. **This replaces Part 1.** |
| I3 | BAC has no instruction bytes, but **the BTB can say where the branch ends**, so the BTB controls hist-row allocation per v2 spec. **This replaces the Part-1 feed-forward.** |
| I4 | The mispredict squash **must call** `cpred_squash_to_req`; implement + test via **TDD**. |
| I5 | Remove the `end_of_bb` carriers properly. |
| I6 | Use **`None` as the guard** for an absent `bb_idx`. |
| I7 | **Enforce** assertion A in the model. |
| D1 | **Adopt `!=` first and validate it.** |
| D2 | **The resteer from Decode is the channel** to BAC, correcting uncond / indirect / call / return branches. |
| I8 | **The BTB is indexed/tagged/allocated/installed at the branch's LAST-2-BYTE address**, so `offset` correctly identifies where the FT's fetch range actually ends — and **all predictor training is at that same last-2-byte address**. Applied to the v2 specs as BAC §0.2 (F-48). |

**Consequence: Part 1 and its feed-forward are DELETED from the plan**
(I2 + I3 supersede them). The `end_of_bb` mark is retained but **re-scoped**:
I6 passes the mark to the BAC commit interface via `None`-guard, and removes it
from the ROB entirely.

## 1. Measured baseline (both analyzers; canonical = copy = HEAD)

`rv64ui-p-add`, 12 000 cycles, `PYO3_V1_FRONTEND` unset:

- `hist_buf` count=32/32 `is_full=True`; `ckpt` 32/32 `is_full=True`; FTQ
  `is_full=False count=0`; `bacPC` frozen; core stops ~306–314 commits.
- Accounting: `alloc=34 rel_commit=1 rel_squash=1` → **32 rows leaked** (I4).
- Release gate: BAC drives `tgt_end=1` **12×**; BPU receives `tgt_end=1` **12×**;
  **`release_head` fires 1×**. 11 of 12 reject on `bb_idx != head` with
  `row_valid=True` throughout; `head` pinned at **0**; every rejecting arrival
  carries `bb_idx` **> head** (19,20,…,31) — never `<`.
- Assertion A: **22/31** (row-transition form) / **22/313** (commit-stream form).
  **The two denominators are unreconciled** — a measurement gap, see §6.
- Propagation chain is **faithful**: 0 of 3690 Fetch-stamped instructions
  mismatch their FT's `ftq_bb_idx`; `commit.bb_idx` names the right FT, 314/314.
  The value is **wrong, not defaulted** (an earlier "defaults to 0" claim was
  retracted).

## 2. Defects and fixes

### Fix 1 — adopt §3.3's `!=` release rule; retire the `tgt_end` gate  (I1, D1, I5, I6)

**Defect.** `bpred_unit_v2_cl.py:1159-1160` implements the SUPERSEDED rule:

```python
if ev.bpu_update_tgt_end:
    if row_valid and ev.bpu_update_bb_idx == s.hist_head(tid):
```

Its own comment concedes *"a stale or unmapped target is a NO-OP, not a leak"* —
that no-op **is** the leak.

**Mechanism.** A commit naming a newer row proves every older row complete:

```python
# §3.3 REVISED 2026-09-22.  `!=` frees the head; `tgt_end` no longer participates.
if ev.bpu_update_bb_idx is not None and row_valid:
    if ev.bpu_update_bb_idx != s.hist_head(tid):
        release head + the ckpts it points to      # I4, exactly once
```

Fires on all 11 currently-rejected arrivals. **The head must advance**, so this
is the only fix that drains the pools.

**`!=` overshoot (accepted, to be validated per D1).** `!=` also fires when a
commit names an OLDER row (`<`), which proves nothing about completion. Today
all 11 rejections are `>` so it is safe **on this workload**; `<` is not
disproven in general. Owning decision: run the A assertion (Fix 4) over the
`rv64ui-p` suite; if any `<` event appears, escalate to `>` or gate on validity
(Fix 3). **Do not silently widen to `!=` at other sites.**

### Fix 2 — row allocation follows the BTB's branch-end; squash ends the old BB  (I2, I3 — replaces Part 1)

**Defect.** BAC ends an FT only at a BTB-**recorded member** or the **window
edge** (`bac_v2_cl.py:669-686`). A branch the BTB lacks is *contained* by an FT
but can never *end* one — the BB boundary is **not expressible**, so assertion A
can rise on an FT whose end is a fall-through (`csrw mtvec` @`0x800000dc`, real
branch interior @`0x80000110`).

**Mechanism (grounded, verified at source).**

1. The BTB record **already carries the branch end**, and under **I8 / BAC §0.2**
   `offset` is the **last-2-byte** slot, so the exclusive end is
   **`window_base + 2*offset + 2`** — uniform for both instruction sizes and all
   four branch classes, needing **no `inst_size`** at the end-pc site. (The
   landed `bac_v2_cl.py:671-674` form `wbase + 2*offset + inst_size_bytes` yields
   the **same address** — verified exact: `2*offset_l2b + 2 == pc + sz` — so this
   is a clarity/uniformity change at the end-pc site, **not** a latent bug fix.
   The live defect is only that the rule is BTB-membership-gated at all.) The BTB
   is therefore already the authority for "where the branch ends" — no new signal,
   no pre-decode in BAC.
2. A **corrective squash re-arms allocation**: `_do_squash` sets
   `_next_ANB[tid] = 1` (`bpred_unit_v2_cl.py:1242` anchor-gone, `:1304`
   step-4 both types), and `predict_ft` re-arms on `arm` (`:1433-1437`). The
   redirected BB therefore allocates a **new** row, and the committed stream's
   `bb_idx` **switches** — the old BB's end observable.
3. A BTB-**miss** mispredict **installs** the branch
   (`_do_btb_install`, allowed from the corrective at `:1393-1394`,
   `cfg_update_btb_at_squash=True`, `:184`), so the next prediction of that BB
   **has** a record and ends the FT there.
4. **The Decode resteer is the channel** (D2): the decode-side correction
   carries the full branch description to BAC —
   `dec_bpu_branch_type`, `dec_bpu_is_call`, `dec_bpu_is_uncond`,
   `dec_bpu_inst_size`, `dec_bpu_pc`, `dec_bpu_next_pc`, `dec_bpu_bb_idx`
   (`frontend_cl.py:309-318` merging into `bac_backward_ctrl` → BAC's P3a at
   `bac_v2_cl.py:523-551`). This corrects uncond / indirect / call / return —
   the classes `_btb_install_allowed` admits unconditionally
   (`bpred_unit_v2_cl.py:258-270`).

Net: A's boundary defect closes by **the squash ending the old BB and the BTB
acquiring the record**, not by BAC learning to pre-decode.

### Fix 3 — carry `bb_idx` validity as `None`  (I6)

**Defect.** `0` is a legal allocated index and every hop substitutes it for
"absent": `fetch_cl.py:1221` (`else 0`), `decode_cl.py:1182`,
`rename_cl.py:792`, `rob_cl.py:2735` (all `getattr(..., 0)` / `.get(..., 0)`).
The FTQ is the only block with a correct sentinel (`-1`, `ftq_cl.py:573`) and it
is **discarded** at `fetch_cl.py:1221`. `_u8(-1) & 0xFF == 255`, also legal.

**Mechanism.** `None` is the guard, per I6 — out-of-band, so no new `[15:0]`
wide field and no sentinel that collides with a legal index:

- The four fallbacks above become `None`-preserving (`getattr(x, f, None)`).
- Downstream must not stringify `None`; wherever a wire value is needed, a
  validity bit rides with the value (the same `(value, valid)` pair the spec's
  `bc_commit_bb_idx: [None]*max_threads` already uses for "no commit event",
  `commit_cl.py:329`, `bac_ctrl_ifc.py:45`).
- **`to_dict()`/`from_dict()` must round-trip `None`** — a round-trip test per
  affected dataclass; today `bpupdatereq.bpu_update_bb_idx` is an `int` and
  would coerce `None` to `0` (the bug, reintroduced at the wire).

### Fix 4 — enforce assertion A  (I7)

**Defect.** Only perf counters exist (`alloc_total == rel_commit + rel_squash`);
A is unenforced. **A "is the committed row live?" guard passes today (0
violations) and is therefore useless** — the guard must be the BB-boundary form.

**Mechanism.** Should-never-fire assertion, BB-boundary form: no commit may
carry a row older than one already superseded (i.e. `ev.bb_idx` must never be
`< hist.head(tid)`), plus the row-transition form the guard test already uses.
Per the analyzer: the first violation is at transition 33.

### Fix 5 — call `cpred_squash_to_req` on the corrective path  (I4)

**Defect.** `bpred_unit_v2_cl.py:509-510` wires it; **zero call sites**. The
ckpt chain has no squash path — only commit-release — so speculative
checkpoints leak.

**Mechanism.** Call it on the corrective, for the 1:1 chain, at the same point
`hist_squash_to` frees younger rows (`:1322`). The v1 precedent is
`bpred_unit_cl.py:2071`. **Test via TDD**: RED first — a corrective that
truncates rows must free the corresponding ckpts, watched failing on today's
model before the fix.

### Fix 6 — remove the `end_of_bb` carriers  (I5, I6)

Remove `rob_set_end_of_bb` (`rob_cl.py:1001-1009`, called `commit_cl.py:1059`),
`robhi_end_of_bb` (`rob_cl.py:2673`), `bc_commit_end_of_bb`
(`commit_cl.py:332/2018/2783`, `bac_ctrl_ifc.py:46`), and
`BPUUpdateReq.bpu_update_tgt_end` (`bpu_update_ifc.py`, BAC `bac_v2_cl.py:456`,
BPU gate `:1159`). Fix 1 removes the last consumer.

**Retained, deliberately:** the Fetch mark ① (`per_thread_fetch_cl.py:1979`,
`end_of_bb = is_exit and (ftq_is_branch or is_branch)`) is **not** deleted — it
feeds the BAC-side commit interface via the `None`-guard (I6) and is the
measurement instrument for Fix 2. It stops being an *ROB* field.

### Fix 7 — delete the dead duplicate `_do_update` loop  (housekeeping)

`bpred_unit_v2_cl.py:1452-1457` and `:1459-1464`: identical loops; the first
sets `s._pending_update[tid] = None`, so the second is dead. Verified at source.

### Fix 8 — apply the last-2-byte convention at the sites that still recover `pc` as the START  (I8)

**Defect (representation, not address).** Under §0.2 the record's `offset` is the
last-2-byte slot, so any site that reconstructs the branch **start** as
`window_base + 2*offset` is off by one slot for a 32-bit branch (and for a 16-bit
branch on a 4-byte boundary). Affected: the `keys[i]` derivation (spec line
converted), the `train_req` key row, and **`bac_v2_cl.py:671-674`**'s end-pc
form (same address — a uniformity change).

**Mechanism.** Consume the recorded slot directly as the key:
`key = window_base + 2*offset` (already the last-2-byte address), and the FT end as
`window_base + 2*offset + 2`. Where a consumer genuinely needs the branch start,
recover it as `l2b − (sz − 2)` through one helper — **but note no frontend
consumer needs the start after this ruling**, so that helper should not be added
speculatively.

**This is NOT a separate dispatch** — it is folded into Fix 2 (BTB-end), which
touches the same arithmetic. Do it there, with a test asserting the two forms
agree (`2*offset_l2b + 2 == pc + sz`) across both sizes and both alignments.

## 3. Order, and why

1. **Fix 4 (assertion A) — FIRST.** Not because it fixes anything, but because
   every later fix needs it to prove itself. It is the only instrument that
   distinguishes "drained" from "drained by leaking at a different rate".
2. **Fix 1 (`!=`)** — the stall. Small, self-contained. Validate: pools
   `is_full()` False, `alloc == rel_commit + rel_squash`, `exit_code == 1`.
3. **Fix 5 (`cpred_squash_to_req`)** — TDD; independent of 1.
4. **Fix 3 (`None` validity)** — touches the whole chain; do it after 1 so the
   stall is gone and each hop's change is observable.
5. **Fix 2 (BTB-end / squash-ends-BB)** — closes A. Largest; needs the ELF
   suite.
6. **Fix 6 (remove carriers) + Fix 7** — last; Fix 1 must have removed the last
   reader first.

**Do not bundle Fix 1 and Fix 2** — the first is a gate, the second is
prediction-side. Bundled, a regression cannot be attributed.

## 4. Acceptance (must all hold)

- `hist_buf`/`ckpt` `is_full()` False; `alloc == rel_commit + rel_squash`;
  assertion A = 0 and never fires; `exit_code == 1` on `rv64ui-p-add`.
- `Testbench/test_riscv_tests_isa.py` — full `rv64ui-p` suite (v2 baseline
  measured this tree: **47 failed, 1 passed**).
- Non-regression: `PYO3_V1_FRONTEND=1` suite **48 passed**; block suites at
  baseline (BACV2 74, BPredUnitV2 201+1xf, FTQ 153, Fetch 205, Decode 115,
  FrontEnd 89, BAC 72+24xf).
- ≥5-seed `PYMTL3_SCHED_PERM_SEED` sweep uniform; `cl_checker --fv-strict` and
  `py_compile` clean.
- New tests (RED first, per TDD): A-assertion fires on a synthetic violating
  commit; ckpt squash on the corrective; `None` round-trips `to_dict`/
  `from_dict` for every affected dataclass.

## 5. Open items carried forward (not blockers)

- **Denominator reconciliation**: assertion A is 22/31 (row-transition) vs
  22/313 (commit-stream). Reconcile before quoting either in a spec.
- **`!=` overshoot**: validate over the suite (D1). Escalate on a `<` event.
- **`clear_head_history`** must keep clearing only `bpu_history_valid` and
  **never `bb_idx`** (delta §1.3 / F-30) — the F-30 guard test must stay green.
- **`decode_cl.py:2051`** (`dr_inst.dr_inst_bb_idx = _last_bb`) is inert on v2
  (`dec_bpu_btb_miss` always False; FrontendV2 omits
  `_cfg_bac_get_last_valid_bb_idx`, `frontend_cl.py:793`). Confirmed
  non-contributory; decide whether to delete as residue.
- **BTB pool-depth under last-2-byte addressing (raised, NOT ruled).** The BTB's
  capacity accounting (`_wants_slot`, per-set shared pool, `needed <= cfg_slots`)
  is a BTB-internal concern distinct from the address convention. Under
  last-2-byte addressing a fully-consumed window's last-2-byte slot lies
  **outside** the `FT_SIZE` window, which raises a question about pool depth that
  I8 does not settle. Needs a ruling before any BTB capacity change; **not
  folded into Fix 2**.
- **`FetchToBACResteerReq` is PC-only** (`fetch_bac_ifc.py:28`). D2's channel is
  the **decode-side** correction (`dec_bpu_*`), not this port — no widening
  needed. Confirm during Fix 2 that no uncond/call/return correction is
  reachable only via the PC-only port.

## 6. Known measurement hazards (carried from this round)

- **Probe binding** — bind to the BAC/BPU-side `CallerIfcCL`, not the child SM's
  callee; confirm every load-bearing count at **two** points in the chain.
  (Fourth instance this arc, incl. one my own.)
- **Running from `o3-block-tests/Testbench` silently loads canonical, not the
  copy.** Verify `[pymtl3] using COPY : <path>` prints. → belongs in `TRAPS.md`.
- Raw counts vary with the copy's `pycache`; trace the **invariant**, not the
  count.

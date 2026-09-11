# ADR 0023: Per-BB Hist-Row Ownership + Checkpoint GHR Advance at Store-Time

**Status: Accepted (2026-09-10); LANDED to canonical 2026-09-11 (uncommitted at time of writing)**

## Decision

The CL model's hist-buf rows are **per basic-block (BB)**, not per predicted
branch, and a gshare checkpoint stores the **BB-start GHR advanced by the
previous ending branch's predicted direction** — `(running_ghr << 1) |
prev_ending_predicted` — at the previous ending branch's detect. This
**reverses ADR-0013's** "checkpoint stores the pre-branch GHR; do NOT apply
the `(entry.ghr << 1) | A_taken` advance."

## Context

The decode-time BTB-miss placeholder (removed per ADR-0015 §1) used to mask a
GHR-coherence defect: a no-lookup (never-predicted, BTB-missed) branch that
resolves TAKEN had no checkpoint of its own, so its corrective-squash train
indexed the gshare counter at a scattered running GHR and the always-taken
loop-back branch never saturated → re-mispredict every iteration. Removing the
placeholder exposed this (rv64uc-v-rvc +8%, ziccid-v risk).

## The per-BB model

1. A predicted (BTB-hit) branch E, at detect, **ends the current BB**, creates
   a **new hist row**, and its target starts a new BB with that row's bb_idx.
   E is the end + owner of the **previous** BB's row, not the new BB's.
2. A branch's bb_idx therefore names the **current BB's row**, allocated by the
   previous BB's ending branch. **One row per BB.**
3. **Checkpoint GHR = advanced at store-time**: at E_{n-1}'s detect, the
   checkpoint saves `(running_ghr << 1) | E_{n-1}.predicted` — the GHR in
   effect at the start of the next BB. Restore is **direct** (no
   reconstruction, no hist-walk, no `condBbIdx=-1` fallback).
4. A no-lookup branch found TAKEN: allocate the BTB, **promote to owner of the
   current BB** (its bb_idx = R_n), train + restore from R_n's checkpoint,
   create R_{n+1} = `(R_n GHR << 1) | own_resolved_direction`. The squash of a
   BB-end (owner) is the **same process** — both share the same pre-branch
   info; only the BTB-alloc differs.

## Why this reverses ADR-0013

ADR-0013 (2026-08-17) stored the pre-branch GHR in the checkpoint and
explicitly rejected the `(entry.ghr << 1) | A_taken` advance as "fragile and
per-path." The per-BB model makes that advance **structural, not per-path**:
the "pre-branch value" of a branch is precisely the BB-start GHR including the
previous ending branch's predicted bit. The store-time advance is the clean
statement of that invariant; reconstructing it at restore-time (hist-walk) was
the fragile form ADR-0013 rightly rejected.

## Consumer audit (confirmed self-consistent)

Under the store-time advance, all three checkpoint-GHR readers see the advanced
value and **none double-shifts**:

- `_do_train` (squashed + commit arms): restore → index/train at the restored
  (BB-start) GHR → *then* replay the branch's own bit → next BB. Exact
  lifecycle match.
- `squash_to` restore: restores directly to the saved (advanced) value.
- `_chkpt_ghr_at`: returns the stored (advanced) value.

The existing restore→index→replay structure is naturally compatible; the change
is minimal — the checkpoint stores `(g << 1) | p` instead of `g`.

## Consequences

- The decode-time Case-3 placeholder allocation is removed (ADR-0015 §1),
  flowing through this lifecycle's resolve-time promotion instead.
- A new ADR superseding ADR-0013's checkpoint-GHR bullet: its "pre-branch
  value" is re-defined as the BB-start GHR under the per-BB model.
- Block tests asserting the old "checkpoint stores pre-branch GHR" semantics
  must be updated.
- Spec updates: `BPredUnit_Block_Spec.md`, `gshare` sub-block, `Frontend`.

## Considered options (rejected)

- **Hist-walk reconstruction at restore-time** (the ghc-fix continuation copy):
  walks the hist list to find the lead's checkpoint and reconstructs
  `(lead.ghr << 1) | pred`. Rejected — it's the fragile per-path form
  ADR-0013 rejected, and it couldn't restore rvc or keep ziccid stable.
- **GHR-independent per-branch counter (M5b, earlier grill):** rejected by the
  user — the GHR must not be abandoned (it's the branch-before history).

## Landing addendum (2026-09-11) — what shipped alongside this ADR

This ADR's per-BB lifecycle landed as one bundle (10 files). The complete set:

1. **This ADR** — per-BB hist rows + store-time checkpoint advance
   `(running_ghr << 1) | pred_taken` (reverses ADR-0013's pre-branch GHR), plus
   `chkpt_alloc_ghr` and the explicit-restore train arm (`gshare_cl.py`,
   `bpred_unit_cl.py`, `interfaces/bpu_cpred_ifc.py`).
2. **Decode-time Case-3 placeholder REMOVED** (ADR-0015 §1) — the no-lookup
   conditional flows through decode normally; the resolve-time promotion owns
   it (`decode_cl.py`).
3. **Per-BB row allocation** — one row per BB; the extra (own+target)
   allocation is COLD-START only (`bpred_unit_cl.py`).
4. **Resolve-time no-lookup-taken promotion** — promote to owner of the current
   BB's row, restore directly from its checkpoint, create R_{n+1}
   (`bpred_unit_cl.py`).
5. **Last-2-byte BTB addressing** for lookup + install (`btb_cl.py`,
   `interfaces/bpu_btb_ifc.py`).
6. **BUG-1 — the BAC terminates an FT only at the branch the scan stepped to**
   (`(btb_access_pc or search_addr) == search_addr`) — a `+2` probe hit is a
   miss for FT formation (`bac_cl.py`). Correctness fix; measured neutral on
   cycles.
7. **BAC hist-full stall** — on `hist_is_full`, emit no FT and retry (spec:
   BAC_Block_Spec §3.3 Priority 5; BPredUnit §6.1/§1.1) (`bac_cl.py`).
8. **Fetch head-invalid stall** — no extraction / no `fetch_to_decode` / no
   fabricated fall-through when the FTQ head is absent (spec: Fetch_Block_Spec
   §2.2 `if !ftq_head_ready: FtqWait; return`) (`per_thread_fetch_cl.py`).
9. **FT-end exclusive-end scheme** — `end_pc = branch_pc + inst_size_bytes`;
   exact-match exit test `pc + inst_size == end_pc`; pop `pc >= end_pc`; peek
   covering `line(end_pc - 1)` (`bac_cl.py`, `per_thread_fetch_cl.py`).
10. **Option-2 single-owner FT pop** (`_state_pop_owner_ft`/`_next_pop_owner_ft`)
    — an FT-end-branch-taken must not be released twice (`per_thread_fetch_cl.py`).
11. **Perf-counter honesty** (separate fix, landed together) — `cpred_mispred`
    gated on `endBlocked=True`; new `cpred_btb_miss_redirect` counter
    (`bpred_unit_cl.py`, `perf_counters.py`, `o3_testbench/...tb_cl.py`).
    Observability-only.

**Known accepted impacts at landing** (user-approved, recorded in `status.md`
Open Issues — do NOT treat as defects introduced by the merge):
- ~2.3x slower than pre-merge canonical on `-v-` (and 46140 vs 19901; beq
  45881 vs 21165; rvc 87945 vs 57669). The gap is ADR-0023-era (the controlled
  pre-scheme tree is already 2.28x), attributed by a two-point inference —
  canonical has not yet been emission-traced.
- `rv64uziccid-v-ziccid` TIMEOUTs on both perms (pre-merge canonical passed
  @261593).
- ~20 block tests left STALE (they assert the removed placeholder / old `end_pc`
  / pre-stall fetch behavior).

**Measured behaviour (det=1 perm 0):** and 46140 | beq 45881 | rvc 87945 |
fmadd 76782 | lrsc 118254 | p-and 2613 PASS.

**Damage found and corrected during the merge:** the working copy was silently
missing the `up_btb` LRU-commit line (`_state_lru[set_idx] =
list(_next_lru[set_idx])`); restored to canonical's. Note all bundle perf numbers
were measured with that frozen LRU, so exact cycle reproduction on the merged
tree is not guaranteed.

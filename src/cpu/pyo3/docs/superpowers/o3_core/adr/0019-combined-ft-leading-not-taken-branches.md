# ADR 0019: Combined Fetch Targets — Leading Predicted-Not-Taken Branches

**Status: Superseded by ADR-0047 (2026-09-19).** Originally Proposed
(2026-09-05). Superseded because the landed 0022/0023/0042/0043/0044/0046
stack re-anchored the row-payload, GHR-advance, FTQ-attach and commit-walk
conventions this ADR assumed; formation semantics survive inside ADR-0047.

## Context

Today the frontend emits one fetch target (FT) per predicted branch: the BAC
scan stops at the first BTB hit (`bac_cl.py::_generate_fetch_targets`, break at
`btb_access_hit`), `BPU.predict()` runs once for that branch
(`bpred_unit_cl.py::_predict`), one hist row / checkpoint / `bb_idx` is
allocated, and the GHR shifts exactly one bit per FT. A window containing three
predicted-not-taken conditionals costs three FTs, three cycles of BPU
throughput, and three FTQ entries — even though none of them redirects fetch.

This ADR adopts the **combined FT**: all *leading predicted-not-taken*
BTB-resident conditionals in a window are folded into a single FT. The FT ends
at the first branch predicted **taken** (the terminal) or at the FT's maximum
size. The GHR receives a **variable multi-bit insert per FT** (leading 0s and
possibly a trailing 1), and all conditional members of the FT **share one
hist_buf row, one checkpoint, and one `bb_idx`** — the anchoring pattern the
BTB-miss placeholder already uses (`condBbIdx` shared-row semantics).

This is established practice for fetch-bundle (FTB-style) frontends:

- **Alpha EV8** (Seznec et al., ISCA 2002): up to **16 conditional branch
  directions per cycle** (max 2 taken) across two 8-instruction fetch blocks,
  pipelined over two cycles; *"on each cycle, up to 16 branches are predicted:
  0 to 16 bits to be inserted in the history vector"* — the variable multi-bit
  GHR insert; and *"branch infos from C, B and A are not valid to predict D!"*
  — branches predicted in the same cycle cannot see each other's directions.
- **Zen 5** (2024): the "2-ahead" predictor — dual-ported BTB/fetch, two taken
  branches per cycle across non-contiguous blocks.
- **XiangShan** (open-source, current): FTB blocks capped at 2 branch slots;
  TAGE-SC supplies a 2-bit `br_taken_mask` per block.
- Academic CBP TAGE-SC-L predicts one branch per cycle — a per-branch
  evaluation harness, not a frontend design.

Depends on ADR-0013 **as revised** (all-branch GHR over BTB-visible branches;
BTB-invisible branches shift nothing) and, for the multi-cycle configuration,
on the L1/L2-BTB design (deferred allocation, two-view GHR, finalize stage —
ADR-0021).

## Decision

### 1. FT formation semantics (both configurations)

- An FT spans `[start_pc, terminal)` where **terminal** = the first branch, in
  program order among the window's BTB-resident branches, **predicted taken**;
  or the FT maximum (window size / `cfg_ft_max_branches`, whichever comes
  first) if none is predicted taken.
- **Leading members** are BTB-resident direct conditional branches predicted
  not-taken. Calls, returns, indirects, and unconditional directs are always
  taken and can only be **terminals**, never leading members — so RAS and
  iPred operations remain terminal-only and the shadow-RAS / iPred machinery
  is untouched.
- At most one redirect per FT (the terminal). `max_taken_pred_per_cycle = 1`
  is unchanged (EV8 allowed 2; we are more conservative).
- An FT with **zero** predicted branches is today's no-branch FT: it allocates
  nothing and inherits the predecessor's `bb_idx` (ADR-0015 addendum).
- **Over-cap windows** (more BTB-resident branches than `cfg_ft_max_branches`):
  the FT ends after the cap; the next FT continues from the last folded
  branch's fall-through. In the multi-cycle configuration the continuation
  re-reads the same aligned window key (L1 hit) and proceeds from the next
  stored record.

### 2. One-cycle configuration (single BTB, `bpu_latency=1`)

On top of ADR-0020's substrate (window-organized BTB, window requests,
whole-FT prediction — landed first, all configurations), the one-cycle
configuration keeps allocation at predict time; prediction, allocation, and
the GHR shift all complete combinationally in cycle N, as today. The deltas
over ADR-0020:

1. **Batch prediction over the window response.** `predict_ft` receives the
   whole window's branch records (no scan); all members are predicted with
   **one** shared history image (§5), the terminal is selected, and the FT is
   formed. Member lookups after the terminal are computed and discarded
   (harmless — their tables are read anyway, and they were never fetched from
   this FT).
2. **One anchor per FT.** A single `hist_buf.alloc` + checkpoint (pre-FT GHR
   image) is taken **before** any member's speculative shift; member lookups
   run in **no-alloc mode** tagged with the shared `bb_idx` (the fused
   `cpred_lookup_req` split — interface mechanics in ADR-0020 §3). The
   snapshot-vs-shift ordering is guaranteed by the existing
   `M(lookup) < U(up_process)` constraint: the snapshot reads the GHR before
   the buffered `update_hist_req`s apply, and the pending array applies them
   in issue (program) order.
3. **Multi-bit GHR shift.** The B `cpred_update_hist_req`s are issued in
   program order and applied in order by the existing pending-array
   mechanism. (The per-instruction MRU concern from earlier drafts of this
   ADR is resolved by ADR-0020's window-organized storage: one access per FT
   → one MRU update per cycle.)

### 3. Two/multi-cycle configuration (L1/L2 BTB, deferred allocation)

Per the L1/L2 design: L1 and L2 BTB accessed in parallel; L2 resolves one cycle
later (or later still — the design is latency-generic); prediction is
**provisional** at the L1 stage and **finalized** at the L2 stage; nothing
allocates until finalization.

- **L1 stage (cycle N):** the FT-wide window response carries all branch
  records; cPred-L1 batch-predicts all of them against the **lookahead GHR
  pre-FT image**; the provisional combined FT is formed; the lookahead GHR
  takes the multi-bit provisional insert; the shadow RAS handles the
  (terminal-only) push/pop.
- **L2 stage (cycle N+1..):** cPred-L2 **batch-vets every member** (not just
  the terminal) against the shared pre-FT history, using banked parallel
  lookups (§6). Three outcomes: (i) L2 BTB miss + all members agree →
  finalize; (ii) L2 BTB hit (a branch L1 missed) → retry; (iii) any member's
  direction disagrees → retry.
- **Finalization (in order):** ONE row + checkpoints (front pre-FT image);
  the **front GHR shifts the members' final bits in program order** (TAGE path
  history likewise: one PC bit per member); front RAS terminal ops; ONE FTQ
  insert.
- **Retry:** restore lookahead GHR ← front and shadow RAS ← front, discard
  younger in-flight windows, and **re-form the FT from the L2 record**. The
  re-formed FT may have a **different shape**: a leading member re-graded taken
  by cPred-L2 becomes the terminal, shrinking the FT to `[start, that branch)`.
  Because the L2 stage already computed directions for *all* window branches,
  re-formation needs no second predictor lookup.
- The two-view exactness invariant is unchanged: `lookahead ≡ front(low bits) ⊕
  in-flight windows' provisional bits, in order` — the multi-bit insert is
  simply a wider delta.

### Implementation phasing (agreed sequencing)

- **Phase 1 — ADR-0020** (lands first, all configurations): window-organized
  storage, FT window requests, whole-FT prediction interface (batch member
  lookups, per-FT checkpoint capture, multi-bit shift machinery).
- **Phase 2 — this ADR, one-cycle portions**: §1 formation semantics, §4
  shared anchoring + FTQ format, §5 commit walk restructure, §7 decode
  reconciliation and placeholder interaction. Allocation remains at predict
  time; the GHR remains single-view.
- **Phase 3 — the L1/L2 ADR** (ADR-0021): §3's multi-cycle configuration —
  L2 BTB, deferred allocation, finalize/retry, two-view GHR, shadow RAS.

### 4. Shared anchoring (both configurations)

- One `bb_idx` / `hist_buf` row / checkpoint row per combined FT. The
  checkpoint captures the **pre-FT** history image (GHR; TAGE GHR + path
  history; nothing for bimodal).
- Every member trains against that shared image: `index_i =
  hash(pc_i, pre-FT image)`. Intra-FT bits are invisible to lookup *and*
  training (§5) — the shared checkpoint is exactly what makes the two
  consistent.
- **FTQ entry format**:
  - Unchanged: `ftq_tid`, `ftq_start_pc`, `ftq_end_pc`.
  - Repurposed: `ftq_bb_idx` = the **shared** row anchor for all members
    (`count = 0` → inherited, unchanged); `ftq_pred_target` = terminal's taken
    target, or the **window-end fallthrough** for terminal-less FTs (0 only
    when `count = 0`); `bpu_history_valid` = (`count > 0`).
  - New: `ftq_branch_count` + `ftq_branches[cfg_ft_max_branches]` records in
    program order — `{valid, offset (pc = start_pc + offset), br_type,
    pred_taken, inst_size}`. **No member targets**: leading members are
    predicted not-taken (targets never consumed at prediction; mispredict and
    training targets come from the resolve).
  - Terminal identification: the highest-index valid record with
    `pred_taken = 1` — by construction the last record; no separate field.
  - `count = 1` is bit-compatible with today's entry; `count = 0` is the
    no-branch FT (ADR-0014/0015 unchanged).
- Inherit rule restated: an FT with ≥1 predicted member owns its row; only
  branch-less FTs inherit (ADR-0015). A combined FT therefore anchors its own
  decode-time placeholders — strictly better than today's predecessor-inherit.

### 5. Commit walk restructure

- The walk's unit becomes the **FT row**: at the terminal's block-end commit
  (ADR-0016), the walk trains all members by consuming the consecutive ROB
  entries carrying the shared `bb_idx` in program order — each trained at
  `hash(pc_i, shared image)` — then frees the row once. Each member's ROB
  entry carries the shared `bb_idx`, propagated from the FTQ branch vector
  through fetch → decode → rename; the member's predicted direction and type
  ride the vector and are what execute compares against for mispredict
  detection.
- Mid-FT commits (non-terminal members): ADR-0016 hold, unchanged — train
  nothing, free nothing.
- **Mispredict of a mid-FT member** (predicted not-taken, actually taken):
  execute squash → `squash_to(shared bb_idx)`; the anchor row survives; the
  corrective train re-grades that member against the shared image; younger
  members' speculative bits are squashed with the FTQ (one-cycle config) or
  never allocated (multi-cycle config).
- Mispredict of the terminal (wrong target): unchanged — target correction on
  the shared row.

### 6. Batch direction prediction — the predictor contract

- **All members index with the pre-FT image, for lookup and training.** This
  is a named approximation (EV8's own constraint — same-cycle branches cannot
  see each other's directions). The alternative — in-cycle serial chaining
  (lookup → shift → lookup) — is B dependent table accesses per cycle and
  rejects the 1-cycle/batch timing; it is rejected here.
- The **history still evolves correctly**: members' bits shift in program
  order (0..N bits per FT), so younger FTs and later re-encounters see full
  history. The blindness is per prediction instance: the same branch predicted
  in a *different* FT configuration (e.g. after a taken predecessor redirects
  to it) is looked up and trained against that instance's image — coherence
  holds per instance.
- **Bank organization** (needed by both configurations in HW; free in the CL
  model): bank select = **raw intra-window offset bits, pre-hash**. Within a
  window the offset bits are the only bits that differ between members; they
  are stable per branch across histories (`offset = pc mod FT_SIZE` under
  aligned windows), so a branch always lands in the same bank at lookup and
  training. Banking **splits** capacity (B banks × 1/B entries = same total;
  each bank's set index loses `log2(B)` bits to the select); **replication**
  multiplies it (only appropriate for small L1-level tables). The BTB itself
  needs no banking — it is window-organized and one read serves the bundle.
- **Coverage caveat**: conflict-freedom is exact only when banks cover all
  offset slots (`B_max = FT_SIZE/min_inst`). With `B_max` smaller, over-dense
  windows can pair members into the same bank; the release valve is the split
  rule of §1 plus pipelined formation (+1 cycle, FTQ absorbs) — EV8 pipelined
  its 16-branch predictor over two cycles for the same reason.
- The multi-bit insert respects ADR-0013 (revised): visible members push 0/1
  by final direction; BTB-invisible branches push nothing — in both GHR views.

### 7. Decode reconciliation & placeholder interaction

- Decode matches each decoded branch against the FT's record list (per-member
  Case-1 normal match); type mismatches resteer as today (Cases 2/3).
- An **invisible branch X** inside a combined FT: decode discovers it →
  placeholder → anchors on the FT's **own** row (`condBbIdx` = shared
  `bb_idx`) — the FT owns a row whenever it has predicted members.
- **Residual approximation (inherited, widened)**: X's commit-time corrective
  train indexes with the shared pre-FT image, dropping the 0-bits of any
  members between the FT start and X (those bits exist in no row image).
  Combined FTs pack more not-taken conds, so the gap widens versus today.
  **Optional mitigation** (recorded, not required for v1): the row carries the
  FT's pushed-bits mask and member offsets, letting the corrective train
  reconstruct X's exact pre-branch index.

### 8. Configuration applicability matrix

| cPred | 1-cycle cfg | 2-cycle cfg: L1 role | 2-cycle cfg: L2 role | Two-view GHR | Notes |
|---|---|---|---|---|---|
| **gshare** | ✓ (multi-bit shift at predict) | ✓ (lookahead view) | ✓ (front view) | ✓ | Reference implementation of the two-view split |
| **TAGE** | ✓ (GHR + path history multi-bit) | possible, not default | ✓ default | ✓ | Batch vetting via offset-banked tables |
| **bimodal** | ✓ | ✓ | ✓ | n/a (no history) | Simplest case: no speculative direction state to restore on retry; batch lookups only |
| **iPred** | n/a | n/a | n/a | out of scope (ADR-0013 §7) | Indirects are always taken → terminal-only; RAS/iPred ops never fold |

### 9. Parameters

- `cfg_ft_max_branches` (B_max): cap on members per combined FT; bounds the
  FTQ branch vector, the bank count, and the split rule. Default 8
  (structural maximum is `FT_SIZE/min_inst_size` = 16 for 32B/2B; the CL model
  may raise it freely).
- Bank count = B_max; each bank's set index loses `log2(B_max)` bits.
- Multi-cycle configuration: in-flight bound K, skid depth — per the L1/L2 ADR.

### 10. Interactions with existing ADRs

- **ADR-0013 (revised)**: all-branch GHR over BTB-visible branches — the
  multi-bit insert is the same policy at wider width; invisible branches shift
  nothing in either view.
- **ADR-0014**: branch-less FTs allocate no hist — unchanged; combined FTs
  with members allocate exactly one.
- **ADR-0015**: branch-less inherit and uncond-resteer own-row — unchanged; a
  combined FT's row is never merged with a resteer row.
- **ADR-0016**: end-of-block release — the terminal is the block end; the
  walk's hold/free point moves from per-branch to per-row (§5).

### 11. Alternatives considered

- **Status quo** (per-branch FTs): wastes BPU cycles and FTQ entries on
  not-taken-dense windows.
- **In-cycle serial chaining**: B dependent table accesses per cycle; rejects
  the batch timing. Rejected.
- **Per-branch rows with intra-FT history**: restores correlation but loses
  the shared-row storage win and re-opens the placeholder anchoring gap.
  Rejected for v1.
- **TAGE terminal-only vetting**: saves ports, but the batch banks exist
  anyway and full vetting is the documented practice. Rejected.

### 12. Test plan

- **Unit**: GshareCL/TAGECL multi-bit shift and program-order application;
  no-alloc member lookups; two-view restore with multi-bit deltas
  (multi-cycle cfg); bimodal batch lookups.
- **Block**: combined-FT formation (scan collection; window response);
  commit walk over N-member rows; mid-FT-member mispredict; terminal target
  correction; over-cap split; FTQ vector round-trip.
- **Regression**: full riscv-tests suite; `PYMTL3_SCHED_PERM_SEED` sweep (new
  cross-component constraints for the batch calls); branch-dense microbenchmarks
  to exercise multi-member FTs and the split rule.

**Related:** ADR-0020 (FT window access interface + window-organized storage +
whole-FT prediction — the substrate this ADR's formation semantics consume),
ADR-0013 (revised 2026-09-05), ADR-0014, ADR-0015, ADR-0016, the L1/L2-BTB ADR
(ADR-0021). Precedents: Seznec et al., "Design Tradeoffs for the Alpha EV8
Conditional Branch Predictor" (ISCA 2002); Zen 5 2-ahead predictor (Chips and
Cheese, 2025); XiangShan FTB (OpenVerify docs).

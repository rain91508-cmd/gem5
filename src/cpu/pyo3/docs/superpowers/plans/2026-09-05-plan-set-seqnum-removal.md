# Plan-Set 2026-09-05: Remove Functional Seqnum Uses from the CL Model

> **Goal:** the fetch seqnum becomes diagnostic-only (trace/diff payload).
> All functional reads (identity matching, age ordering, squash ranges,
> checkpoint selection) are replaced by hardware-translatable mechanisms.
> Per user decision, the 48-bit `SeqNumWidth` counter is **kept** (no width
> shrink); only its *reads* are demoted to diagnostics.
> **Process:** each problem below goes through the skill's analyze → grill
> → implement flow; this doc is the implementers' authoritative input.

## Cross-fix-conflict map (merge order)

Files touched by multiple plans — merge in this order:

| Order | Plan | Primary files | Conflicts with |
|---|---|---|---|
| 1 | P1 ROB identity | rob_cl.py, commit_cl.py, iew_cl.py, write_back_cl.py, wb_rob_ifc.py, commit_rob_ifc.py | P6, P7, P8 |
| 2 | P2 LSQ identity | lsq_parent_cl.py, sq_store_cl.py, lq_core_cl.py, iew_cl.py, int_iq_cl.py, mem_iq_cl.py | P4, P5, P7 |
| 3 | P3 IQ wakeup epoch | int_iq_cl.py, mem_iq_cl.py, iq_cl.py, lq_core_cl.py (shift regs) | P7 |
| 4 | P4 fence placeholder (ADR 0041) | lsq_parent_cl.py, sq_store_cl.py, lq_core_cl.py, dispatch_cl.py | P2, P5, P7 |
| 5 | P5 store-set/violation positional | store_set_cl.py, lq_core_cl.py, sq_store_cl.py | P2, P4 |
| 6 | P6 SMT oldest-ready | commit_cl.py, commit_rob_ifc.py | P1 |
| 7 | P7 squash ranges | rob_cl.py, rename_cl.py, dispatch_cl.py, iew_cl.py, int_iq_cl.py, mem_iq_cl.py, fu_pool_cl.py, write_back_cl.py, lsq_parent_cl.py, o3_control_cl.py | P1–P6 (wide) |
| 8 | P8 checkpoint tag | rename_cl.py, rename_map_cl.py, rob_cl.py, commit_rob_ifc.py, renamemap_checkpoint_ifc.py, rename_rob_ifc.py | P1, P7 |

Serialize P7 last (it reads every block's new identity tags). P1→P2→P3
must precede P7; P4/P5 serialize with P2 per the table.

---

## P1 — ROB identity: rob_idx tags (grilled, decided)

- **Current:** ROB locates instructions by 48-bit seqnum equality —
  `rob_find` (mispredict recovery), `wb_rob_update` match, `end_of_bb`
  write (ADR 0016), fault-slot match, retire fault-slot release.
- **Mechanism:** the ROB allocates the instruction into a slot before
  downstream messages are built; all completion/recovery messages carry
  `rob_idx` (slot index, wrap-safe because it is never compared across an
  allocation — only equality-matched against the live occupant). Equality
  match on `rob_idx` replaces every seqnum equality match in rob_cl /
  write_back / commit's `rob_find`/`set_end_of_bb` path.
- **Invariant restored:** "a completion/recovery message can only affect
  the instruction that owns the ROB slot it names" — identical to the
  seqnum invariant, on a short index.
- **Validation:** rv64ui-p regression + block tests for commit, WB,
  mispredict redirect; mispredict-heavy test (e.g. a branch-loop ELF).

## P2 — LSQ identity: sq_idx / lq_idx (grilled, decided)

- **Current:** AMO self-skip (`entry["seqnum"] == load_seqnum`,
  sq_store_cl.py:830), producer dependency recycle-guard tags
  (`_set_dependent`), non-spec release / fence-complete CAM match
  (`entry["seqnum"] == target_seq`), store/load identity through
  `insert_load/insert_store(seqnum, ...)`.
- **Mechanism:** store identity = `sq_idx`, load identity = `lq_idx`
  (both already exist per entry; store_set already migrated to this).
  AMO self-skip compares `sq_idx`; recycle guards tag the dependent with
  the producer's `sq_idx`/`lq_idx`; non-spec release and fence-complete
  target a specific `sq_idx`/`lq_idx`. Message fields
  (`lsqii_seqnum`, `lsqei_seqnum`, `bc_non_spec_seqnum`, ...) become
  index-carrying fields.
- **Invariant:** "release/AMO/dependency events bind to the exact queue
  entry, immune to slot recycle" — recycle guard now compares the
  producer's `sq_idx` (equality on a live entry is recycle-safe by the
  same argument as P1, plus the existing valid-bit checks).
- **Validation:** rv64ua (AMO/fence), LR/SC tests, fence tests,
  non-spec (CSR/fence) block tests.

## P3 — IQ wakeup: epoch tags, assertions kept (grilled, decided; refined 2026-09-05)

- **Current:** wakeup/nack/early-complete payloads carry producer_seqnum.
  Wakeup/nack mismatch = assertion-grade invariant check (producer_mask
  is the correctness mechanism; int_iq sets `state_seqnum_mismatch_error`
  + skip, mem_iq asserts).
- **Refinement (grill round 3):** the early-complete guard
  (`_fu_early_complete_method`, int_iq:553 / mem_iq:700) is ALSO
  assertion-grade. The hold-until-real-completion discipline (load IQ
  entry deallocs only at `fu_real_complete`) plus the D4
  cancel-at-completion (`_cancel_shift_speculation` at every LDA
  completion site, same cycle, before dealloc; also on producer-stall,
  squash, and pending-push) close the recycle window: a shift-register
  pop can only fire while the registering load still owns the slot. The
  seqnum check predates the generalized cancel and is now
  defense-in-depth for the distributed "every completion site cancels"
  discipline. A suppressed early-complete is latency-safe (never
  correctness-safe-critical): `fu_real_complete` still wakes un-acked
  consumers via `consumer_mask & ~acked_mask`.
- **Mechanism (epoch):** each IQ entry gains a narrow `epoch` counter
  (3 bits, wraps; sized so a stale message cannot alias — a message is
  consumed within the drain window, and the slot must be reallocated ≥2³
  times inside that window to alias, which exceeds any physical reuse
  rate). The epoch increments on every (re)allocation of the slot.
  - Producer side: broadcasts carry `(gid, epoch, mask)` instead of
    `(gid, seqnum, mask)`. The LSQ shift register stores
    `(cluster, local_idx, epoch)`; its pop fires early-complete with the
    stored epoch.
  - Consumer side: dependency registration records the producer's epoch
    at `set_dependency` time (`producer_epochs[p_gid]`), replacing
    `producer_seqnums[p_gid]`. On apply: epoch mismatch ⇒ stale ⇒
    **assertion semantics on ALL three paths** — wakeup, nack, AND
    early-complete: flag + skip (int_iq, per R_FV08 @update_ff
    constraint) / assert (mem_iq), now keyed on epoch. The early-complete
    `return` is retained as the safety net (provably latency-safe —
    `fu_real_complete` still wakes un-acked consumers; a firing flag
    means a cancel site was missed).
  - The `producer_seqnums` dependency dict is assertion-only today
    (verified: its only readers are the wakeup/nack apply blocks) and
    simply becomes `producer_epochs`.
- **Invariant:** identical to today's — (a) "mask discipline broken" is
  still detectable and asserted; (b) "recycled slot must not wake a
  younger consumer" is still enforced (by the cancel mechanism, with the
  epoch check as its bug detector); both on a 3-bit key instead of 48.
- **Validation:** IQ block tests + a test with a load whose shift-register
  pop races its slot recycle (existing D4-race coverage, ADR 0033 §12).

## P4 — Fence/AQ/RL ordering: SQ barrier placeholder (grilled, decided) — ADR 0041

- **Mechanism:** as specified in
  [ADR 0041](../o3_execute/adr/0041-fence-aq-rl-ordering-via-sq-barrier-placeholder.md):
  SQ placeholder with `barrier=True`; active placeholder always-overlaps
  in the load SQ-scan (option 1); rl store's own entry anchors (no extra
  placeholder); FENCE's dummy LQ entry removed; placeholder disabled when
  the corresponding load/fence executes. `is_load_barred`/`is_store_barred`
  seqnum comparisons and `fence_complete` seqnum CAM are deleted.
- **Validation:** rv64mi/rv64ua fence/aq/rl tests, fence.i, memory-order
  litmus tests.

## P5 — Store-set / memory-violation: positional SQ walk (grilled, decided)

- **Current:** `state_storeList_seqnum[sq_idx]` age tag (commit),
  squash recompute invalidates `sn > squashed` and sets LFST to the
  max-seqnum surviving store, violation oldest-wins picks min seqnum.
- **Mechanism:** SQ is program-ordered, so age = position. Squash
  recompute: walk from SQ tail down to the squash point (identified by
  the squashed store's `sq_idx`); the first surviving store per ssid
  encountered is the youngest survivor → `LFST[ssid]`. The storeList
  seqnum tag is deleted. Violation oldest-wins: wrap-aware SQ-order
  distance from the tail (earliest store wins). Prediction path
  (`check_inst`, LFST waits) is already sq_idx-based — unchanged.
- **Invariant:** "LFST points at the youngest surviving store of the
  set; the oldest violation is reported" — positionally defined instead
  of seqnum-defined.
- **Validation:** store-set stress test with squashes mid-SSIT lifetime,
  violation tests (rvi memory-model suite subset).

## P6 — SMT oldest-ready: ROB head distance (grilled, decided)

- **Current:** `commit_cl.py:1180-1189` picks the thread with smallest
  `rob_youngest_seqnum`.
- **Mechanism:** compare each thread's ROB head position relative to its
  alloc pointer — distance = number of entries behind the alloc pointer
  (wrap-safe integer subtraction of indices). The thread with the
  oldest head (largest distance... i.e. head furthest behind alloc)
  wins. Pure pointer arithmetic on existing ROB state.
- **Invariant:** "the oldest ready thread commits first" preserved.
- **Validation:** SMT workload tests, OldestReady unit test.

## P7 — Squash ranges: rob_idx ranges (grilled, decided)

- **Current:** every block filters wrong-path work by
  `seqnum > boundary` (dispatch skid filter, rename Phase-2/3 walk
  classification, ROB squash walk `entry.seqnum > SQ`, IQ issue-time
  squash, FU/WB in-flight squash, LSQ invalidation, commit-boundary
  pops, `entry.squash_seq` double-free stamp).
- **Mechanism:** the squash boundary becomes the **rob_idx of the
  squashing instruction**; "younger than boundary" = wrap-aware index
  distance relative to the thread's alloc pointer (same primitive as
  P6). Range membership `(boundary_idx, redirect_idx]` replaces
  `(SQ, max_sn]`. The ROB walk's Phase-2 start (checkpoint bound) uses
  the checkpoint's rob_idx (P8). `entry.squash_seq` stamp becomes
  `entry.squash_idx` (rob_idx of the claiming squash). Non-ROB blocks
  carry rob_idx (from P1/P2) and evaluate range membership identically.
  The SRE `[oldest, youngest]` machinery (ADR 0034) is re-keyed on
  rob_idx ranges; its semantics are unchanged.
- **Invariant:** "an entry is squashed iff it was allocated into the
  (boundary, redirect] window" — window defined by indices instead of
  seqnums. Preserves ADR 0034's pre/post-redirect distinction.
- **Validation:** branch-mispredict + exception + interrupt squash
  tests, SMT squash tests, full rv64ui-p regression (squash-heavy).

## P8 — Checkpoint tag: rob_idx (grilled, decided)

- **Current:** checkpoint keyed by trigger-instruction seqnum; restore
  CAMs for largest seqnum ≤ squash point (`rename_map_cl.py:1114-1126`,
  `rename_cl.py:1310-1335`); younger-checkpoint invalidation by
  `seqnum > restored`.
- **Mechanism:** capture the trigger instruction's **rob_idx** at
  checkpoint-save time (instead of the fetch seqnum). Restore selects
  the checkpoint newest-but-not-younger-than the squash point by
  wrap-aware rob_idx distance; invalidation likewise by rob_idx
  distance. Same CAM structure, narrow key.
- **Invariant:** "restore recovers the architectural state as of the
  newest checkpoint at-or-before the squash point."
- **Validation:** trap/interrupt recovery tests, nested-checkpoint
  tests, checkpoint-CAM-miss fallback path (full replay).

---

## Diagnostics & cleanup (no separate plan; trivial-fix carve-out)

- Seqnum remains allocated at fetch and carried as a **payload field**
  for traces, Spike-gold diffing, and the hardcoded debug literals'
  filters (577/663/567, 214, 2580, ...) — no functional reads.
- Dead code to drop while touching files: `_ins_seq` (rob_cl.py:2054),
  `commit_last_committed_sn` (commit_cl.py:761), unused `seqnum` param
  in `fu_pool_cl.py:551` / `ro_inst_issued`.
- Optional (user deferred): CI grep gate forbidding functional reads of
  `.seqnum` outside line_trace/debug prints.

## Execution order

Phased (prioritized 2026-09-05); one implementer per problem on its
`sa-{problem}-pymtl3` copy. Within a phase, problems with disjoint file
sets run in parallel; same-file problems serialize in the listed order.

- **Phase 0 — baseline cleanup (trivial-fix carve-out, no behavior
  change):** dead code (`_ins_seq` rob_cl:2054,
  `commit_last_committed_sn` commit_cl:761, unused `seqnum` params in
  fu_pool_cl:551 / `ro_inst_issued`), hardcoded debug-literal filters.
  Run full regression to pin the pre-change baseline.
- **Phase 1 — identity tags (foundation, hot path):**
  - 1a = P1 rob_idx tags. First: every later plan consumes rob_idx.
  - 1b = P3 IQ epoch (disjoint files from 1a — parallel with it).
  - *Gate:* full rv64ui-p regression + block tests.
- **Phase 2 — LSQ identity & memory ordering (same files, serialize
  2a→2b→2c):**
  - 2a = P2 sq_idx/lq_idx identity (must land before P4/P5 restructure
    the same files),
  - 2b = P4 fence/AQ/RL placeholder (ADR 0041; semantically riskiest —
    own ADR + litmus validation),
  - 2c = P5 store-set/violation positional walk (smallest).
  - *Gate:* rv64ua/AMO/fence litmus tests + rv64ui-p.
- **Phase 3 — arbitration & recovery (widest blast radius, last):**
  - 3a = P6 SMT oldest-ready head distance (needs P1; tiny),
  - 3b = P7 squash ranges → rob_idx (needs P1+P2+P3; touches every
    block — force re-copy canonical before implementing),
  - 3c = P8 checkpoint rob_idx tag (needs P7's range semantics).
  - *Gate:* squash-heavy tests (mispredict/exception/interrupt, SMT) +
    full rv64ui-p.
- **Phase 4 — closeout:** sweep verifying no functional reads of
  `.seqnum` remain (grep audit; optional CI gate — user deferred),
  prune seqnum fields from messages that no longer carry them
  functionally (keep trace-payload fields), update status.md/spec docs.

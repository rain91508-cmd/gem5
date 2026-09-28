# ADR 0047: FT-Size Window BTB Access and Combined-FT Prediction

**Status: Proposed (grilled 2026-09-19). Supersedes and merges ADR-0019 and
ADR-0020** into one ADR written against the landed post-0046 code.

> **ADR-0048 AMENDMENT (2026-09-26/28), three statements below are superseded:**
> (1) **`cfg_cpred_train_mode` is DELETED.** There is no squash/commit routing and
> no "optional commit-mode"; §3.8's resolve event is the model's only
> counter-write and BTB-install site, so the commit walk is release-only in every
> configuration, not "in the default mode". (2) **A correct prediction is a
> training event.** "One occurrence gets one update" survives, but the writer is
> the resolve, and it also fires when the prediction was right — which is what
> lets a counter strengthen at all. (3) **The per-member train index gained a
> 2-byte slot term**: `hash(key_i, stored image)` is
> `((key >> cfg_inst_shift) ^ fold ^ ghr) % N` with `fold` the odd
> `SLOT_FOLD_MASK` when `key[1]` is set (BPredUnit v2 §1.6.2). Sites: §"Training
> extends today's scheme, per member", §"commit walk" step 2, and the §"Test
> plan" §5 line.

> **V2 AMENDMENT (grill 2026-09-19, later same day):** implementation pivots
> to **from-scratch v2 BAC + BPredUnit** (no v1 back-compat), specified in
> `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` and
> `BPredUnit_CL_v2_Block_Spec.md`. Where this ADR says the row is
> "allocated at predict" with payload `(H₀<<k)|bits` (§4/§5), the v2 model
> supersedes: **row per BB allocated by the first predict_ft call of the BB
> via the `alloc_new_bb` state; ckpt stores the live register = H₀(BB)** —
> lookup image == stored image == training image for every branch of the BB
> (invariant I1). Formation, window BTB, FTQ bitmap, and commit-walk
> sections stand; §5's "one-pass-delayed" note and the §10 pre-FT rejection
> are obsolete. TDD anchors move to the v2 specs §6. Two further v2
> refinements supersede detail text below: FTQ slots reduce to
> `{valid, inst_size}` with terminal facts at the FT top level plus a
> per-branch `k_cnt` derived at fetch attach (supersedes §5/§6 slot tuples
> and the row-`members[]` idea); the commit walk is release-only in the
> default squash train-mode (supersedes §7 member iteration; optional
> commit-mode trains from per-branch commit events). `end_of_bb` is now
> corrected at its sources — attached as `is_exit ∧ is_branch`, and marked at
> commit for a retiring corrective branch (generalizing ADR-0016 site (c)) —
> so a live row carries **no identity, terminal, fill or endBlocked fields**
> at all: it is born holding checkpoint pointers and dies on one marked
> commit (BPredUnit v2 §2.1/§3.3).

One sentence: the L1 BTB becomes **window-organized** (one aligned FT_SIZE read
per FT, shared per-set target slots), the cPred answers a **whole-FT batch
lookup** with **one shared history row per BB**, and an FT **folds all leading
predicted-not-taken BTB-hit conditionals** so the GHR takes one multi-bit
push per FT instead of one bit per branch — collapsing BPU cycles, rows and
FTQ entries spent on not-taken-dense windows.

## Context

ADR-0019/0020 (Proposed, never implemented) anchored on conventions the
landed stack has since replaced: ADR-0042 cond-only GHR advance (supersedes
the "revised 0013 all-branch" text), ADR-0023 store-time-advance checkpoint
payload, ADR-0018 last-2-byte direction key, the 2026-09-10 BAC RVC fixes
(exclusive `end_pc = branch_pc + inst_size`; BUG-1 double-probe guard),
ADR-0043/0044/0046 squash/carry/walk mechanics. Grill 2026-09-19 (D1–D7)
decided: merge, keep the landed conventions extended, FTQ bitmap, single
landing under TDD.

Today's per-branch facts this ADR removes: `bac_cl.py:812-851` probe loop
breaking at the first BTB hit; `gshare_cl.py:290-328` fused stateless lookup +
`chkpt_alloc` in one call; `btb_cl.py:212-214` single pending MRU/update slots
(multi-hit scans silently drop MRU); `ftq_cl.py` single-branch entry.

## Scope

**In:** window-organized L1 BTB; cPred FT-size batch lookup structures;
combined-FT formation; one-row-per-BB history/GHR/training; FTQ entry +
fetch/decode attach; commit walk; mispredict paths; **one-cycle configuration
only** (`bpu_latency=1`, allocation at predict).

**Out:** the multi-cycle L1/L2 configuration — ADR-0021 (L2 BTB, deferred
allocation, finalize/retry, two-view GHR, shadow RAS) stays a separate,
still-Proposed ADR and layers on §4's interfaces later; TAGE pushed-PC-bit
payload (§3, recorded); BTB-miss placeholder redesign (§6: explicitly
unchanged); BUG-2 `head_valid` stall bubble (separate open issue).

## Decision

### 1. BTB data structure — window-organized with shared target slots

- **Entry = one aligned window.** Key `align(start_pc, FT_SIZE)`; contents =
  up to `FT_SIZE/min_inst_size` = 16 **branch records** at 2B granularity:
  `{valid, offset, target-slot ref, br_type, is_call/is_return/is_indirect/
  is_uncond, inst_size}`. All BTB-resident branches of the window are stored
  — never capped below the structural max.
- **Per-set shared target slots** (ADR-0020 §1 scheme): each set owns
  `S = FT_SIZE/min_inst_size = 16` target-address slots **shared by all ways**;
  a record holds a slot reference. Slot consumers are direct-target branches
  (predicted-taken-resident conds, direct unconds, direct calls); **returns
  and indirects ride record metadata only** (targets come from RAS/iPred at
  predict). Full coverage ⇒ **admission never hard-fails**: evict-to-admit
  (invalid way preferred, else LRU valid ways until `free_slots ≥ needed`);
  the random branch-demotion mechanism is deleted from every configuration.
- Set associativity and LRU mechanics unchanged (`BTBCL._state_entries/
  _state_lru`), retargeted per-branch → per-window; `cfg_btb_entries/ways`
  keep meaning (now windows); tag recalibrated for aligned keys.
- **Training writes:** one window-entry update per training event; same-window
  member trainings coalesce into one write; **one MRU update per FT access**
  restores the single pending slot to sufficiency.
- Aligned key + offset records structurally retire the last-2-byte
  double-probe (BUG-1 class). The *direction* predictor keeps its ADR-0018
  last-2-byte index key, per member: `key_i = _last2byte_key(pc_i,
  inst_size_i)`.

### 2. Cond-predictor data structure changes for FT-size lookup

- **Batch lookup port per predictor:** one call takes the member list,
  performs B stateless table reads (no alloc, no checkpoint write, no history
  mutation), returns the direction vector. In the CL model this is one table;
  the HW mapping below is normative for the RTL translation.
- **Banking:** bank select = **raw intra-window offset bits, pre-hash**
  (`offset = pc mod FT_SIZE` is stable per branch across histories ⇒ same
  bank at lookup and at training). Bank count = `cfg_ft_max_branches`; each
  bank's set index loses `log2(cap)` bits — banking **splits** capacity (no
  replication). Conflict-freedom is exact only when banks cover all offset
  slots; over-dense windows pair members into a bank, and the release valve
  is the over-cap split rule (§3), not a stall.
- **StorageManager/rows:** same pools, same allocation count per FT as today
  (exactly ≤1 hist row + ≤1 checkpoint set); checkpoint **payload** widened
  only in that the store-time advance shifts by k bits (§3/§5). No new
  per-member storage.
- **The fused `cpred_lookup_req` splits** (ADR-0020 §3): stateless batch
  lookup vs. one shared `hist_buf.alloc` + checkpoint capture per BB (§4).

### 3. FT / BB formation

- An FT spans `start_pc` → **terminal** (first BTB-resident branch predicted
  taken) or → **aligned window edge** when no member is taken. **Leading
  members** = BTB-resident conds predicted not-taken. Calls/returns/indirects/
  uncond directs are always taken ⇒ terminals only ⇒ RAS/iPred stay
  terminal-only.
- **BB = an FT with ≥1 predicted (BTB-hit) member ends it.** The FT ending in
  a taken-or-not member set is the BB's *ending FT*; it owns one history row
  (§5). Zero-member FTs: fall-through, allocate nothing, inherit `bb_idx`
  (ADR-0014/0015 unchanged).
- **GHR push per ending FT:** members push in program order, **cond-only**
  (ADR-0042): leading members push their 0s; a taken-cond terminal pushes the
  trailing 1; uncond/return/indirect/call terminals and BTB-invisible
  branches push nothing. Width `k` = number of BTB-hit cond members.
- **Over-cap split:** more BTB-resident branches than `cfg_ft_max_branches` ⇒
  the FT splits at the cap; the continuation FT re-reads the same aligned
  window and takes records above the last folded offset.
- **Exit invariants preserved:** `end_pc = terminal_pc + inst_size`
  (exclusive; fetch's frozen exit test), terminal-less FTs end at the window
  edge. ADR-0019's `[start, terminal)` notation is corrected — the FT
  includes the terminal. `max_taken_pred_per_cycle = 1` unchanged.

### 4. Interfaces and control flow

**BTB access** — `BTBWindowReq{start_pc, tid} → BTBWindowResp{window_base,
records[16], count}`: exactly one request per FT per cycle; the BAC probe
loop is deleted; the consumer filters records with `offset < start_pc −
window_base`. This is the only BTB access path in every configuration.

**Prediction** — `bpu_predict_ft(BPUPredictFTReq{start_pc, records, tid}) →
{taken_mask, terminal_idx, bb_idx, pred_target}`, one call per FT replacing
per-branch `predict()`; a single-member FT is the degenerate list.

**Predict flow (cycle N):**
1. BAC: window read at `align(pc)` → filtered records.
2. If ≥1 member: ONE `hist_buf.alloc` + checkpoint capture (pre-advance
   read, advanced store — §5), then one batch no-alloc lookup per sub-predictor:
   every member indexes `hash(key_i, running GHR)`, same image for all.
3. Terminal = first taken member; FT formed; the k cond bits are issued as k
   ordered single-bit `cpred_update_hist_req`s — applied by the existing
   pending array in program order under the unchanged
   `M(lookup) < U(up_process)` constraint (the capture precedes the pushes).
4. RAS/iPred: terminal only.
5. FTQ insert (§6); next FT pc = terminal target (taken) or `end_pc`.
   The ADR-0044 atomic pool gate keeps its shape: the ending FT's need is
   still ≤1 hist row + its checkpoints, checked before any allocation.

### 5. History row, GHR and training semantics

- **One row per BB**, owned by the ending FT, allocated at predict (grill
  D2/D3/D7). **SUPERSEDED (grill 2026-09-20, R7/R11) — row payload is
  `stored = H₀(BB)`, i.e. the live register at the ANB entry-alloc cycle,
  written ONCE and never re-written.** The advance is *computed* at the
  corrective from the row's member bitmap, not stored:
  `g' = (H₀ << (k_cnt+1)) | taken` with
  `k_cnt = popcount(row.ft_bitmap[0 : ft_off])`. Reasons: (a) the landed
  convention already stores the pre-advance value — allocation and lookup share
  a call and `bpred_unit_cl.py:1691` immediately overwrites the alloc payload
  with the live read GHR; (b) `(H₀<<k)|bits` **is** `H₀(BB_{n+1})`, so storing
  it in row_n would break row_n's own invariant I1 for every member of BB_n
  (plan-set OD-2 option P-B). The row also carries `{ft_wbase, ft_bitmap[16]}`,
  built on the ending FT and written at the ending-FT predict cycle; see BPU v2
  §2.1/§3.1 and the review record
  `docs/reviews/review_2026-09-19-adr47-v2-bac-bpu-specs.md`.
- **Training extends today's scheme, per member.** *(Superseded in its routing
  by ADR-0048 §3/§5: the knob below is deleted and the sole writer is the resolve
  event, correct prediction included. What stands: one occurrence gets exactly one
  update, no per-member trained state, and the image is the row's.)* Train image =
  the row's
  stored image; no pre-FT reconstruction (that alternative was rejected, D7).
  Each member's counter write is routed **by `cfg_cpred_train_mode` alone**
  (default `"squash"`; `bpred_unit_cl.py:406`, `gshare_cl.py:684/714`) — the
  mode IS the routing, and **there is no per-member "already trained" state**:
  the two arms are mutually exclusive, so one occurrence gets one update. Same
  knob as today, now per member. GHR replay / row release semantics of the
  non-training arm unchanged.
- **Structural-parity invariant (F-25 — the earlier "bit-parity" claim was
  FALSE and is superseded):** for one-member FTs the whole path is
  **structurally** identical to today — same alloc, same push order, same
  restore/release *shape*, and **the same counter index for a given image**. It
  is **NOT** bit-identical in value, because the stored image changed:
  the landed v2 convention stores **`H₀`** (the live register at the
  alloc cycle), whereas today's rows carry the store-time-**advanced**
  `(H₀<<1)|pred`. Since the image is the high half of the index, the two designs
  produce **different counter indices by construction** — measured: same `pc`,
  same register, 4096-entry table → today indexes 104/106, v2 indexes
  1588/1590. Each design is self-consistent (lookup image == train image), which
  is what makes their *behaviour* comparable; their *indices* are not.
  **Consequences:** the acceptance gate is a **commit-log value-stream diff**,
  never a counter-index comparison; and the v2 unit parity test must inject
  today's advanced image into `chkpt_alloc` to make the index comparable (L2's
  `TestK1ParityWithV1` does exactly this, documented in-test).
- **TAGE recorded consequence:** path history is not right-shift recoverable;
  when the TAGE config lands, the row must additionally carry the FT's pushed
  PC bits (ADR-0019 §7's optional mitigation, mandatory for TAGE only). Not
  required for v1 (gshare/bimodal).

### 6. FTQ entry, fetch attach, decode, and BTB-miss branches

- **FTQ entry** = `{tid, start_pc, end_pc, pred_target, bb_idx}` + a fixed
  **16-slot bitmap** at 2B granularity over the aligned window:
  `{slot_valid, br_type, pred_taken, inst_size}`. Terminal = highest valid
  slot with `pred_taken` (or uncond/indirect/return type). All-invalid slots =
  zero-member FT ⇒ `pred_target` = fallthrough, `bb_idx` inherited. This
  gives interior members an attach rule and **closes the "branch interior to
  a branch FT" spec gap** (BUG-2's `head_valid` bubble remains separate).
- **Fetch/decode flow:** fetch attaches by direct index
  `slot = (pc − align(start_pc)) >> 1` — each member's ROB entry carries
  `{pred_taken, br_type, shared bb_idx}`; execute compares member vs actual.
  Decode matches decoded branches against the bitmap; type mismatches resteer
  as today.
- **BTB-miss branches — unchanged from today, which is LESS than a
  placeholder.** A BTB-miss conditional gets **no row and no squash at decode**
  (decode Case-3 removed by the 2026-09-15 era per the ADR-0015 defer/drop
  ruling + ADR-0023): it flows as a normal instruction and its ROB entry keeps
  the FTQ-inherited `bb_idx`. If it resolves **taken**, the commit-origin
  type-1 corrective promotes it: **own new hist row + own ck** at
  `(live_ghr<<1)|resolved`, `endBlocked` set, BTB installed (ADR-0015/0023).
  The `PlaceholderOnly` (type-2) machinery in BAC/BPU is **composed-dead** —
  `dec_bpu_btb_miss` has no live producer (`decode_cl.py:1566/:1600` never set
  it); only unit tests drive it. ADR-0019 §7's "combined FT anchors its
  placeholder row" idea is rejected in favor of today's mechanics; the dead
  type-2 path is a cleanup candidate (tracked, not part of this ADR's
  implementation).

### 7. Commit-train flow

1. Terminal commits at its block end (ADR-0016/0022 gate) → walk starts on
   that row.
2. Consume consecutive ROB entries carrying the shared `bb_idx` in program
   order; per member: ~~counter arm per `cfg_cpred_train_mode`~~ **(ADR-0048: the
   walk trains nothing; the resolve does)**, index
   `hash(key_i, stored image)` **(the index gained the 2-byte slot fold — BPredUnit
   v2 §1.6.2)**; GHR replay per the landed arm logic.
3. Free the row **exactly once** at the owner (P3 discipline: inherited
   `bb_idx` never releases). Mid-BB commits: hold, train nothing.

### 8. Mispredict flows

- **Member mispredicted not-taken→taken:** resolve squash → squash arm trains
  that member against the shared image; `squash_to(shared bb_idx)` restores
  the GHR per ADR-0043's predict-time-read carry; the anchor row survives to
  its release point; younger members of the FT are squashed, never trained.
- **Taken-terminal wrong target:** unchanged — target correction on the
  shared row; the window entry's target slot updates at resolve.
- **BTB-miss taken discovered at execute:** today's promote/new-BB (§6).
- **Decode type mismatch:** resteer as today.

### 9. Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `FT_SIZE` | 32 | Aligned window = today's fetch target width |
| `min_inst_size` | 2 | RVC granularity; 16 records/slots per window |
| `cfg_ft_max_branches` | **16** | Members per FT = HW bank count. **SET TO `FT_SIZE/minInstSize = 16` (grill 2026-09-20, R8)** so every FT slot may be a not-taken member — "all FT slots can be NT" — which makes the over-cap split **unreachable at the default** and turns the folding path (k up to 16) into the exercised case. A branch-dense microbench is a REQUIRED TDD anchor (F-14): every v2 mechanism (bitmap, I-B, `k_cnt`, multi-bit corrective advance, per-member train) fires only at k≥2. Does **not** size FTQ storage (bitmap is full-window). New — today's 1-branch/FT is structural (`bac_cl.py:843`). |

### 10. Interactions

- **0042/0023/0043/0044/0046:** kept as landed, generalized 1 bit → k bits;
  **not reopened**. **0018:** last-2-byte key kept per member.
- **0014/0015:** branch-less inherit, BTB-miss placeholder/promote unchanged.
- **0016/0022:** release point moves per-branch → per-row (terminal's block
  end).
- **0021:** out of scope; when it lands it splits §4's call into
  provisional/finalized without changing interface shapes.
- **0019/0020:** superseded here.

### 11. Rejected alternatives (grill record)

Revise-0019/0020-in-place (D1); pre-FT-image or dual-image checkpoint (D2/
D7 — one-pass-delayed convention wins); FTQ compact record vector (D4);
phased cap-1 landing (D6); in-cycle serial chaining of member lookups
(ADR-0019 §6); 0019 §7 placeholder-anchoring on the combined FT's own row
(D-fix: today's promote/new-BB wins).

### 12. TDD test plan (user directive: for **each new change**, the
corresponding block-level test is authored first and fails, then the change
lands)

- **§1 BTBCL:** window req/resp round-trip; aligned aliasing + offset filter;
  shared-slot evict-to-admit (invalid-way victim, LRU order, S-coverage never
  hard-fails); coalesced member training writes; one MRU per access; demotion
  path deletion.
- **§2/§4 predictors:** batch no-alloc lookup (occupancy invariant);
  all-members-same-image assertion; ordered k-bit push via pending array;
  terminal-only RAS/iPred.
- **§5:** k=1 bit-parity (existing single-branch suites reused unchanged);
  advanced-payload per-member train index; ~~`cfg_cpred_train_mode` routing per
  member (both modes)~~ → **ADR-0048's resolve-predicate pins instead** (the modes
  are deleted).
- **§3/§6:** formation (terminal / window-edge / over-cap split); bitmap FTQ
  round-trip incl. terminal = highest valid slot; fetch direct-index attach;
  BTB-miss promote-unchanged assertions.
- **§7/§8:** walk ~~train-all~~/free-once *(ADR-0048: release-only)*; member mispredict row survival +
  squash_to shared anchor; terminal target correction.
- **Regression:** full riscv-tests + `PYMTL3_SCHED_PERM_SEED` sweep over the
  new batch-call edges; branch-dense microbenchmarks for multi-member FTs;
  acceptance per plan-set 2026-09-15 §1.1 (value-stream comparison, not raw
  cycles, on trap/vector ELFs).

**Related:** supersedes ADR-0019, ADR-0020. Anchors: ADR-0014/0015/0016/0018/
0022/0023/0042/0043/0044/0046. Later: ADR-0021. HW precedents collected in
ADR-0019 (EV8, Zen 5 2-ahead, XiangShan FTB).

# LSQv2_LoadQueueReplay (LRQ) — the load's per-cflow physical structure + retry scheduler — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3 (call discipline), §3.6 (publication table)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W6/W13/W14
> **Support library:** [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md) §1.1 (FreeList)
> **Behavioral reference:** XS `LoadQueueReplay.scala` (XS spec §7.4, §9.1–§9.2)
> **gem5 reference:** none (gem5 re-issues from the IQ; the dedicated retry queue is XiangShan's)
> **Implementation:** `pymtl3/o3/lsq_v2/load_queue_replay_cl.py`
> **ADRs carried:** ADR 0020 (LSQ-owns-re-execution — the strictly-ordered head-poll becomes cause `C_SO` here), GAP-4B, **ADR 0043 §6a/§11 (LRQ as the load's PSQ+ORB — the authority for this spec's shape; Block I12 in its rewritten Wave-1 form)**

The LRQ is **two things in one structure** (ADR 0043 §6a):

1. **The load side's per-CFLOW physical structure — the PSQ+ORB analog.** EVERY load cflow — scalar or vector — allocates ONE LRQ entry at **generation**, frees it at **completion, out of order**; a replayed cflow reuses the SAME entry with a cause code; RAR registration rides the entry; the TLBI stale mark and the `fu_early_complete` dedupe bit (`early_fired`) live on the entry (Q36). **Scalar loads are uniform**: 1 flow = 1 cflow = 1 LRQ entry (no separate scalar path into the replay machinery — no XS-shaped "enter only on replay" exception).
2. **The retry scheduler.** A cflow that cannot complete this pass records **why** it is blocked and **what** it waits for on its entry, unblocks when the condition clears, and re-issues by priority — **data-class causes first, then the oldest**.

**LRQ-full stalls cflow GENERATION at the source** (I12): the generator (LoadUnit/Vector-LDU coalesce stage — LoadUnit §3.1a) holds when no free LRQ entry exists; there is NO load-side NSQ and NO load-side ORB (loads need no CAM visibility). One sentence: **every load cflow lives in exactly one LRQ entry from generation to completion; record what each blocked cflow waits for; when it clears, send the most valuable — data-ready, oldest — cflows back through the pipeline.**

## 0. Inherited Frozen Decisions (no re-litigation)

- ~~**I12 (old form):** `enq.ready` is always True; overflow is an assertion error; `LRQSize == VLQSize` is the capacity argument~~ — **SUPERSEDED (ADR 0043 §6a):** LRQ-full stalls cflow **generation** at the source (replaces the always-ready enqueue and the XS "a load holding an LQ entry can always enter the LRQ" guarantee); `LRQSize` is an **independent throughput parameter** (the tie is gone — Block §2.2/§2.6). No-cycle argument: a stalled generator holds no LRQ entry and blocks no wake producer; in-flight cflows complete independently.
- **I11 / plan §0.2.3:** **no `C_UNCACHE`** — there is no Uncache queue in v2; NC/device load cflows complete through the normal PA path with probe-skip (Block §5); NC cflows never probe and never early-complete (I11, Q36).
- **V13 / I2:** `LRQSize = 120` parity, 24 scaled (Block §2.2/§2.4) — an **independent** knob (VLEN-tiered above parity, Block §2.2 tier note); `LRQSize ≥ MaxFlowNum` is the per-uop config constraint (Block §2.6 — a uop's cflows are all LRQ-resident simultaneously; cflows ≤ flows); no local constants.
- **Cause set (locked — UNCHANGED by ADR 0043):** `C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4, C_SO=5, C_RAR=6, C_RAW=7` (3 bits, one cause per entry — the LoadUnit arbitrates multi-cause at s3, XS `hasHigherPriorityCauses` role). `C_RAR` is required by RAR §3.5 (full Nack); `C_SMF` by PSQ §3 (incomplete forward coverage). D-Cache micro causes (`C_DM/C_DR/C_BC/C_NK/C_WF/C_MF`) do not exist in v2 (I10); the in-flight same-cycle nuke case is covered by RAW's window (RAW §5).
- **I17 (VSQ-id frontiers):** `st_addr_ready`, `drain`, `visibility` are VSQ-id prefix pointers published by the parent (Block §3.6/§0); every wake below keyed on them is `is_not_before(frontier, block_ref)` over **VSQ ids** — `sq_snap` and `block_ref` are VSQ ids, never PSQ positions (physical slot order is not program order under the free list).
- **Q21 (per-uop MDP/ordering gate):** the C_MA cause is **uop-granular** — strict and non-strict entries alike wait on the uop-granular `st_addr_ready` frontier; **`st_data_ready_vec` is RETIRED** (Q38 — the non-strict single-slot disjunct is superseded; XS's shortcut dropped for the stricter uniform rule).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **Parent W6:** LoadUnit s3 → LRQ `enqueue` (generation + replay-return). **W13 (order 5):** squash frees flushed entries. **W14:** StoreSet LFST wakeup reaches `C_MA` waiters.
- **Replay identity (cflow era, ADR 0043 §1):** a replayed cflow re-translates and re-queries from its LRQ entry's **stored resolved address** (line + bank map) — the operand group is never re-read on replay (B-6/Q39).

## 1. Interfaces

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `enqueue` | LoadUnit s3 (W6) | `(tid, reqs: [(cflow, cause, block_ref, tlb_hint_id?)] ≤ LoadPorts)` | 1 call | Three arrival kinds (§3.1): **generation** of a new cflow (allocate — the cflow's LRQ entry is born here), replay-return-still-failing (reuse the same entry), replay-return-success (free it). |
| `generation_hold` | LoadUnit/Vector-LDU coalesce stage (LoadUnit §3.1a) | combinational read | — | `free_count == 0` ⇒ the generator holds cflow generation (I12). Not a call: the generator polls `free_count` (§1.2). |
| `squash_cancel` | Squash fan-out (W13, order 5) | `(tid, flushed_rob_idx_set)` | 1 call | Free flushed entries — uop-granular: entries of every flushed uop die (cause=killed; the `early_fired` bit's compensating `fu_real_complete` fires on kill — §3.7). |
| `mdp_wakeup` | StoreSetCL (W14) | `(tid, sq_idxs ≤ DependentBroadcastWidth)` | 1 call | Event wake for `C_MA` waiters on the named **VSQ ids** (the XS `wakeupToLRQ` analog — §3.2's `C_MA` row). Spurious-benign by the §1.2 principle; the frontier poll remains the normative backstop. |

### 1.2 Status reads (polled every cycle; the blocking evaluation inputs)

| Read | Source | Consumed by cause |
|---|---|---|
| `st_addr_ready` frontier | Parent publication table (Block §3.6) | `C_MA` (per-uop gate — the predicted **VSQ entry** covered), `C_RAW` (second disjunct) |
| `drain` frontier | Parent publication table (Block §3.6) | `C_SMF` (blocking store drained), `C_ST` (all older stores drained — AMO-DRAIN included) |
| ~~`st_data_ready_ptr` / `st_data_ready_vec`~~ | ~~PSQ~~ | ~~`C_FF`~~ — **`st_data_ready_vec` RETIRED (Q38)**; `C_FF` wakes on the drain-keyed rule below (the youngest covering store's data reachable via its drain) — see [g-11] §8 |
| `rob_head` | Parent publication table (a `rob_idx`, Block §3.6) | `C_SO` (a strictly-ordered load completes only when it IS the head) |
| `rar_full`, `ld_wb_ptr` | RAR / VLQ | `C_RAR` |
| `raw_full`, `st_addr_ready` frontier | RAW / publication table | `C_RAW` |
| `tlb_walk_done`: epoch/event pulse | Parent publication table (Q30 — re-arms stale entries' re-translation too) | `C_TM` |
| `free_count` | internal | the generator's `generation_hold` (I12) |

**Design principle (normative): every wake may be spurious.** A spurious wake costs exactly one re-issue round-trip (the cflow re-executes from its stored resolved address, fails again, re-enqueues on the SAME entry with a fresh cause) — never correctness. This is why the reads are simple statuses (no pulse-loss races, no wakeup-cancel scoreboard): a canceled store never advanced a committed frontier, and a stale `tlb_walk_done` bit at worst wakes one re-issue early.

### 1.3 Output (free internal interface, Block §3.6)

| Output | Payload | Per-cycle bound | Semantics |
|---|---|---|---|
| `reissue_out` | `(cflow payload incl. the entry's resolved-address identity, `sched_index`)` | **1/cycle** (assumed decision, §5 — [g-1] gates generation pacing, not this) | The selected candidate goes back to the issue router's load entry (W2 path) at LoadUnit s0. **The payload carries the LRQ entry's stored resolved address (line + bank map) — the re-issue re-translates and re-queries FROM THE ENTRY; the operand group is never re-read** (ADR 0043 §1). |

### 1.4 CallerIfcCL Outputs

None (the re-issue is internal; the LSQ's external completion ports are fired by LoadUnit/MergeBuffer, not here). Exception: the entry's `early_fired` compensation path fires `fu_real_complete` at final completion OR kill via the LoadUnit's completion site (§3.7) — LoadUnit §3.8 remains the fire site.

**Latency rationale:** enqueue allocates/reuses at the generation/replay edge (the s3 pass has already accounted the cflow — the alternative, back-pressure into s3, is exactly what I12's generation-side stall replaces: an s3 that cannot allocate held its cflow, while a held generator holds nothing); the re-issue is a same-cycle output of the selection pass so the re-issued cflow enters LoadUnit s0 next cycle; blocking evaluation is a poll (reads of committed frontiers) so no wake event can be lost between cycles.

## 2. Internal State

Per-thread: `state_lrq[tid] = { entries, free_list }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | enqueue (new/reuse), squash, success-return | Entry occupied — **one entry per live load cflow** (scalar-uniform). |
| `entries[i].scheduled` | `False` | selection sets; replay-return clears | Selected and in flight — excluded from selection until it returns. |
| `entries[i].uop` | — | enqueue | The cflow's re-issue identity: `rob_idx, lq_idx (the uop's VLQ entry), sq_snap (a VSQ id), pc, size, tid, isvec`. |
| `entries[i].resolved_addr` | — | generation (first translation); replay-return refreshes on re-translation | **The stored resolved address — line PA + bank map** (ADR 0043 §1): the replayed cflow re-translates and re-queries from HERE; the operand group is never re-read on replay. |
| `entries[i].mb_link` | — | generation (vector only) | `{mb_index, elem-key set}` — the uop's MergeBuffer link: which bytes of which slot this cflow's return beat fills via the reverse bank map. *[Field-set note — [g-12]: the ADR rules the entry carries the line + bank map and the uop's `mb_index` link to the MergeBuffer byte key, but does not enumerate the exact field set beyond that (e.g. whether the element-key set is stored or re-derived from the bank map). Flagged; the line + bank map + `mb_index` form is the ruled minimum.]* |
| `entries[i].cause` | — | enqueue (rewritten on reuse) | One of the 8 causes (§0 — the set is UNCHANGED). Asserted one-hot at free (XS parity). |
| `entries[i].blocking` | per-cause initial (§3.2) | enqueue sets; the poll/event evaluation clears | Blocked entries are not selectable. **Set-only at enqueue, clear-only by wake** — no re-block (a canceled wake source never advanced a committed frontier, so there is nothing to re-block on). |
| `entries[i].block_ref` | — | enqueue | What it waits on — a **VSQ id** (I17): the predicted VSQ entry (`C_MA`), the blocking store (`C_FF`/`C_SMF`/`C_ST`), nothing (`C_SO/C_TM` — self/rob-head), own `lq_idx` (`C_RAR`), own `sq_snap` (`C_RAW`). |
| `entries[i].tlb_hint_id` | — | enqueue (C_TM only) | The walk id to poll. |
| `entries[i].rar_reg` | — | generation/reuse | The RAR registration handle — **RAR registration rides the LRQ entry** (Block I12): the registration is born with the entry, moves with it through replays, and dies with it. |
| `entries[i].stale` | `False` | `tlbi_inv` sets (entry already translated); fresh translate result clears | TLBI stale-on-entry (ADR 0043 §11 / Q30 — §3.6). |
| `entries[i].early_fired` | `False` | s2 L1-probe hit sets (via the LoadUnit's early site); final completion or kill clears | The `fu_early_complete` dedupe bit (Q36 — §3.7): ONE compensating `fu_real_complete` per early, at final completion OR kill; replays don't re-early; NC cflows never probe (I11). |
| `free_list` | full | LQSupport §1.1 | Slot allocator — **exhaustion stalls generation** (`generation_hold`), never a mid-pipeline hold (I12). |

**Mutation discipline:** `uop`/`cause`/`block_ref`/`resolved_addr`/`mb_link`/`rar_reg` are rewritten only on (re)enqueue (the fresh translate result on a re-translation also refreshes `resolved_addr`); `blocking` transitions set→clear only; `scheduled` toggles selection↔return; `stale`/`early_fired` per §3.6/§3.7. One entry per cflow at all times (reuse, never a second slot — the no-double-enqueue assert).

## 3. Functionalities

### 3.1 Enqueue (LoadUnit s3; three arrival kinds)

1. **Generation** (a new cflow leaving the coalesce/ordering stage — `need_rep` or proceeding directly): allocate a FreeList slot, write all fields (`resolved_addr` from the s1 translation; `rar_reg` per §2; `mb_link` for vector cflows), `blocking` = the per-cause initial value (§3.2; `False` for a cause-free generation that proceeds to the query/data path — the entry still exists: every load cflow is LRQ-resident from generation to completion). FreeList empty at s3 ⇒ **protocol bug — hard raise** (the generator must have held at `generation_hold`; I12's no-cycle argument guarantees a free slot exists when generation fires).
2. **Replay-return still failing** (`is_replay ∧ need_rep`): **reuse** `sched_index` — rewrite `uop/cause/block_ref`, re-evaluate `blocking` (fresh initial value against current statuses), clear `scheduled`. No second slot. The re-issue departs from `resolved_addr` (never a re-read of the operand group).
3. **Replay-return success** (`is_replay ∧ ¬need_rep`): free `sched_index` (and with it `rar_reg` — the RAR registration dies with the entry).

### 3.2 Blocking initial values and wake conditions (per cause; poll every cycle)

| Cause | Waits for | `blocking` initial | Wake (clear `blocking`) — all frontiers are **VSQ-id** frontiers (I17) |
|---|---|---|---|
| `C_FF` | the youngest covering store's **data** | `True` unless the wake condition already holds | `is_not_before(drain, block_ref) ∨ sq_empty` — **[g-11:** the retired `st_data_ready_vec` was this cause's only per-slot wake; the ADR retires it for C_MA but does not name C_FF's replacement key. The drain-keyed form is stated as the conservative reading; flag for the architect.] |
| `C_TM` | the DTLB walk | `True` unless `tlb_walk_done` already covers the id | `tlb_hint_id ∈ tlb_walk_done` |
| `C_MA` | the StoreSet-predicted store's **address** (per-uop gate, Q21); `block_ref` = the predicted **VSQ entry** (strict entries: the load's own `sq_snap`) | `True` unless the wake condition already holds | `is_not_before(st_addr_ready, block_ref) ∨ mdp_wakeup-hit ∨ sq_empty` — **strict and non-strict alike** (the per-uop gate; the single-slot `st_data_ready_vec` disjunct is RETIRED — Q38; XS's shortcut dropped) |
| `C_ST` | **all older stores drained** (memory ordering / `aq`-class — the AMO-DRAIN gate rides this cause) | `True` | `is_not_before(drain, uop.sq_snap) ∨ sq_empty` |
| `C_SMF` | the blocking (un-fully-covering) store **drained** — PSQ §3 incomplete coverage; no multi-store merge in v2 | `True` | `is_not_before(drain, block_ref)` |
| `C_SO` | strictly-ordered: the load **IS the head** (ADR 0020 head-wait) | `True` | `uop.rob_idx == rob_head` (the parent-published `rob_idx`, Block §3.6) |
| `C_RAR` | RAR space, or become-oldest (RAR §3.5) | `True` | `¬rar_full ∨ ¬is_after(uop.lq_idx, ld_wb_ptr)` |
| `C_RAW` | RAW space, or blocking store addr-ready (RAW §3.4) | `True` | `¬raw_full ∨ is_not_before(st_addr_ready, uop.sq_snap)` |

The frontier comparisons are cyclic half-range (ADR 0042 discipline) over VSQ-id / VLQ monotone counters. `sq_empty` disjuncts: with no live store at all, nothing can be waited for.

### 3.3 Selection and re-issue (the two-level rule)

Candidates = `allocated ∧ ¬scheduled ∧ ¬blocking`. **Level 1 — cause class:** if any **data-class** candidate exists (`C_FF ∨ C_TM` — the re-issue is likely terminal: the data/translation is now available), only data-class candidates are eligible this cycle; otherwise all. **Level 2 — oldest:** within the eligible set, the smallest `lq_idx` in cyclic half-range order against `ld_wb_ptr` (program-order oldest — XS's `ldWbPtr` window then `AgeDetector`; the CL model is a single deterministic oldest-scan, det=1). The winner sets `scheduled` and appears on `reissue_out` this cycle (carrying the entry's `resolved_addr` — §1.3); LoadUnit s0 accepts it next cycle. **Re-issue rate: 1/cycle** (assumed decision, architect-reversible; the cflow-**generation** pacing knob is the separate [g-1] question — Block §2.3 gap note; recorded in §5).

### 3.4 Return path

Every re-issued cflow terminates at LoadUnit s3 as exactly one of: **complete** (→ MergeBuffer byte-fill or scalar writeback; LRQ free via kind 3), **fail-new-cause** (→ reuse via kind 2 — the cause may change, e.g. `C_FF` re-executed now fails `C_SMF`), or **squashed** (→ W13 frees). The cflow's identity (`resolved_addr` + `mb_link`) travels out on `reissue_out` and back on the next enqueue unchanged — the merge-buffer slot keyed by `mb_index` is only released by whole-uop completion (MergeBuffer §1), so a round-tripping cflow always finds its slot.

### 3.5 Squash (uop-granular)

W13 order 5: free entries whose `uop.rob_idx` is flushed — uop-granular (all cflows of a flushed uop die; cause=killed). In-flight (`scheduled`) re-issues of squashed cflows are killed at the LoadUnit (its pipeline flush discipline); a return from a squashed cflow is dropped at the enqueue (kind 2/3 with a flushed `rob_idx` → free, no rewrite). A killed entry with `early_fired` set fires its compensating `fu_real_complete` through the kill path (§3.7).

### 3.6 TLBI: stale-on-entry (ADR 0043 §11 / Q30 — replaces the v1 eager pipeline re-translation)

`tlbi_inv(tid)` marks **stale** every LRQ entry of `tid` that already carries a translation (`resolved_addr` valid): the stale mark lives ON the entry (every translated thing is housed — no pipeline-latch hunting). A stale entry: (i) is not selectable (a re-issue would consume a possibly-invalid PA); (ii) re-issues its translate **replay-shaped from the entry** (from `resolved_addr`'s vaddr — no operand re-read) when `tlb_walk_done` re-arms re-translation (the parent publication table's epoch/event pulse — Q30's machinery, XS's `replay_all` shape); (iii) clears `stale` on the fresh translate result (epoch-stamped — a re-issue can never consume the pre-invalidation result, Block §3.3). The entry is NOT freed by staleness — it is the cflow's residency until completion or kill. The ordering frontiers hold at stale entries on the store side; on the load side the stale mark itself blocks selection (equivalent effect). `tlbi_sync_comp` counts this structure's stale entries toward the parent's zero-stale aggregation (Block §6.7).

### 3.7 `fu_early_complete` entry-deduped compensation (Q36 / SG-6)

`fu_early_complete` fires on the cflow's **s2 L1-probe hit** (before its LRQ entry completes) — the speculative wakeup. The compensating `fu_real_complete` fires at the cflow's **final completion OR kill** — **ONE per early, deduped by the LRQ entry** (the entry's `early_fired` bit is the dedupe point; the entry's once-per-completion discipline is the mechanism). A replayed or re-translated cflow does **not** re-early (the bit stays set through replays; only final completion/kill clears it). Kill-after-early is covered by the entry's kill path (§3.5 — the compensation fires there). **NC cflows never probe** (probe-skip, I11) — hence never early, never need compensation.

### 3.8 Capacity and liveness (I12 — why generation-side stalling is sound)

**Capacity:** `LRQSize ≥ MaxFlowNum` (Block §2.6) bounds a uop's cflows; occupancy beyond that is throughput, not correctness. **Generation-side stall:** the coalesce/ordering stage polls `free_count`; at zero it holds cflow generation — the held generator holds NO LRQ entry (nothing half-housed), blocks no wake producer, and in-flight cflows complete independently, freeing entries. Hence no-cycle, no livelock at the allocation point; overflow past `free_count == 0` ⇒ a protocol bug upstream ⇒ hard raise, never a NACK into the pipeline.

**Liveness (why no 2048-cycle special mode is needed — normative argument, per plan §0.2.3):** a livelock requires a cycle of waiting; every cause's wake is produced by an event **outside** the LRQ whose progress the LRQ cannot block: `C_FF/C_MA` by the older store's STA/STD execution (stores never wait on loads to execute); `C_ST/C_SMF` by post-commit drain (R1's head-early per-uop drain retires stores independent of any younger load's replay state); `C_TM` by the DTLB walk (TB-served, unconditionally completes); `C_SO` by ROB-head advance (older instructions complete by induction — the head-of-ROB load is trivially unblocked); `C_RAR/C_RAW` by frontier advances plus the become-oldest disjunct (even at permanent fullness, the oldest waiter unblocks). No cause's producer waits on this queue, and selection is oldest-wins (no starvation among unblocked candidates), so every blocked cflow eventually re-issues and eventually completes. XS's `specialMode` exists for hardware port-starvation paths (MSHR pressure, bank arbitration) that the CL model does not have.

## 4. Timing

| Operation | Latency |
|---|---|
| `enqueue` → selectable | next cycle (edge commit; the same-cycle initial-value check covers already-satisfied wakes) |
| wake (status change) → selectable | next cycle (poll in the next `@update_once`) |
| selection → `reissue_out` | same cycle; LoadUnit s0 accept at N+1 |
| replay round-trip (s0→s3 return) | LoadUnit pipeline latency (LoadUnit §4) — departs from `resolved_addr` (no operand re-read) |
| `tlbi_inv` → stale marks visible | next cycle (edge); `tlbi_sync_comp` reflects the entry counts |
| generation hold (`free_count == 0`) → resumed | the cycle after a free lands (FL-2) |

**Intra-pass order (`@update_once`, det=1):** (1) `pending_squash_cancel` frees (+ kill-path compensations for `early_fired` entries — §3.7); (2) enqueue kinds 2/3 (returns) free/reuse; (3) blocking evaluation (poll §3.2's reads of committed frontiers; stale entries excluded from selectable-by-staleness, §3.6); (4) selection → `reissue_out`, set `scheduled`; (5) enqueue kind 1 (generation — after selection so a same-cycle new arrival cannot jump the queue); (6) `@update_ff`.

**Layer mapping:** intake Layer 1; evaluation/selection Layers 2–4; state Layer 5.

## 5. Simplifications and Explicitly Out of Scope

- **No load-side NSQ, no load-side ORB** (ADR 0043 §6a — the VLD-NSQ was withdrawn in the grill): generation-side backpressure replaces both; do not re-introduce either.
- **No cooldown/throttle** (XS `ColdDownCycles=16`, threshold 12): a hardware port-monopoly guard; the CL model has one re-issue port and oldest-wins fairness, so the guard has no object.
- **No `specialMode`** (XS 2048-cycle ROB-head anti-livelock): replaced by the §3.8 liveness argument.
- **No wakeup-cancel scoreboard** (XS `storeIssueScoreBoard` + `og0/og1/s0/s1Cancel` compare): v2 wakes poll **committed** frontiers — a canceled store never advanced one, so a false wake cannot happen by construction; residual spurious wakes are benign (§1.2 principle).
- **No banked organization** (XS banks entries `i % LoadPipelineWidth == port` per pipeline): the CL model is a single table with a deterministic oldest-scan; the 1/cycle re-issue rate is the conservative stand-in (assumed decision, §3.3).
- **No `C_UNCACHE/C_DM/C_DR/C_BC/C_NK/C_WF/C_MF`** (I11/I10 + RAW §5 coverage).
- **No fast-replay loop** (XS §9.3 s2-decided s3-fired pipeline preemption): all retries go through the LRQ — one path, deterministic, at a small latency cost that parity testing must note.
- Out of scope: cause arbitration among simultaneous failures (LoadUnit s3 owns it), the merge buffer (its spec), StoreSet wakeup production (StoreSetCL spec), the coalesce stage itself (LoadUnit §3.1a — the LRQ only receives its cflows), the s2 early-complete fire site (LoadUnit §3.8 — the LRQ owns only the dedupe bit).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LoadQueueReplay/`

| File | Obligation |
|---|---|
| `test_enqueue_kinds.py` | Generation/reuse/free paths; **every load cflow allocates at generation** (scalar = 1 cflow = 1 entry — uniform; no enter-only-on-replay scalar exception); reuse never allocates a second slot (no-double-enqueue); one-hot cause at free. |
| `test_generation_hold.py` | **I12:** free-list exhaustion stalls cflow generation (the coalesce stage holds; no mid-pipeline hold, no NACK into s3); the held generator holds no entry; in-flight cflows complete and free entries; generation resumes the cycle after a free (FL-2); overflow past zero → hard raise. |
| `test_cause_wake_matrix.py` | One case per cause: enqueue blocked → produce the wake (**frontier advance in VSQ-id space / hint pulse / drain advance / head advance / space free**) → selectable → re-issue; the become-oldest disjuncts (`C_RAR/C_RAW`) at permanent fullness; `sq_empty` disjuncts; **C_MA strict and non-strict both wait on the uop-granular `st_addr_ready` frontier (Q21 — no `st_data_ready_vec` path exists)**. |
| `test_priority.py` | Simultaneous unblocked data-class and non-data candidates → data-class wins; within a class, oldest `lq_idx` wins (cyclic order); a blocked-oldest does not block a younger unblocked (candidates only). |
| `test_replay_from_entry.py` | A replayed cflow re-translates and re-queries **from its stored resolved address** — the operand group is never re-read (assert: no execute-port operand fetch on re-issue; the translate departs from the entry's line); `resolved_addr` refreshes on re-translation. |
| `test_vec_cflow_identity.py` | A vector cflow replaying twice: its `mb_link` (`mb_index` + byte key) bit-identical across round-trips; the return beat lands in the **same** `mb_index` slot via the reverse bank map; RAR registration rides the entry through replays. |
| `test_tlbi_stale.py` | `tlbi_inv` marks translated entries stale on the ENTRY; a stale entry is not selectable; re-translation is replay-shaped from the entry (`tlb_walk_done` re-arm); the fresh epoch-stamped result clears stale (a re-issue never consumes the pre-invalidation result); `tlbi_sync_comp` counts reach zero. |
| `test_early_complete_dedupe.py` | Q36: early on the s2 L1-probe hit; ONE compensating `fu_real_complete` at final completion; kill-after-early fires it on the kill path; a replayed cflow does not re-early (`early_fired` persists through replays); NC cflows never early (probe-skip). |
| `test_spurious_wake.py` | A stale `tlb_walk_done` pulse wakes a `C_TM` entry early → the re-issue fails → re-enqueue (reuse) with no state corruption; counter of spurious rounds. |
| `test_liveness_stress.py` | The adversarial mixes: every cause represented, oldest waiter of each class unblocks in finite cycles (bounded-cycle assert, no special mode); generation-hold + every cause simultaneously (no cycle: a held generator blocks no producer). |
| `test_squash.py` | W13 order 5, uop-granular: all cflows of a flushed uop freed with cause=killed; kill-path compensation for `early_fired` entries; in-flight `scheduled` re-issues of squashed cflows never write back (LoadUnit kill); return-of-squashed frees without rewrite. |

## 7. v1 Delta (what this retires)

- **Replaces v1's in-entry polling + `fu_nack` retry path:** v1 kept failing loads resident in the LQ entry FSM (`stalled`, `pending_producers`, `stalling_store_seq` — LQCoreCL §2) and re-executed from the entry; v2 moves every retry into this queue with an explicit cause taxonomy, and the LQ data-path entry (v1 `state_lq` FSM) no longer exists (LoadUnit pipelines are stateless per pass).
- **ADR 0020 / GAP-4B (strictly-ordered head-poll)** becomes cause `C_SO` woken by the parent-published `rob_head` (a rob_idx — Block §3.6) — same semantics (LSQ-owns-re-execution), new home; a strictly-ordered load completes only when it IS the head.
- **Retires v1's `reschedule_to_iq` remnants and IQ-coupled retry** (already removed in v1; recorded here so nothing resurrects it).
- **New:** the StoreSet LFST→`C_MA` coupling (W14) is first-class; **every load cflow is LRQ-resident from generation to completion** (the PSQ+ORB-analog role — ADR 0043 §6a; the pre-ADR-0043 draft's "replay-only residency" shape is superseded); RAR registration rides the entry; the stored resolved address (replay never re-reads operands); the TLBI stale mark and `early_fired` dedupe bit on the entry.

## 8. Open Items

- **[g-11] `C_FF` wake key after `st_data_ready_vec`'s retirement (Q38):** the ADR retires `st_data_ready_vec` for its only *named* consumer (the non-strict C_MA disjunct) and states both strict and non-strict wait on the uop-granular `st_addr_ready` frontier. It does NOT explicitly re-key `C_FF` (whose wake was `st_data_ready_ptr`/`_vec` keyed on store **data** readiness — a different frontier). This spec conservatively re-keys `C_FF` onto the `drain` frontier (§3.2) — strictly conservative (a store's data is certainly final once drained) but possibly later than necessary. **Flagged for the architect; do not tune without a ruling.**
- **[g-12] LRQ entry field set beyond the ruled minimum:** ADR 0043 §6a/§1 rules the entry carries the resolved address (line + bank map), the cause/blocking discipline, the RAR registration, and the uop's MergeBuffer link (`mb_index`/byte-key reach); Q36 adds `early_fired`; Q30 adds `stale`. Whether the element→byte-key mapping is *stored* on the entry (a per-cflow byte set) or *re-derived* from the bank map at each return is not ruled — the stored-minimum form (`mb_index` + bank map) is used here. Flagged.
- **[g-1 → cross-ref] `FlowIssueRate` (Block §2.3 gap g-1):** whether cflow **generation** is parameter-rate-limited is ADR-silent; this spec assumes generation is bounded only by LRQ-fullness and the coalesce stage's issue slot (LoadUnit §3.1a). The Block spec retains the knob with its gap note.

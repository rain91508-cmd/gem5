# BAC v2 — Independent Consolidated Review (Spec + CL Model)

- **Date:** 2026-10-28
- **Reviewer:** main agent (independent; no other reviewer's report was read)
- **Scope:** `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` (primary), its companion
  `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` (as named by the BAC spec), the CL
  model `pymtl3/o3/bac_v2_cl.py`, the interface contracts
  (`interfaces/bac_ctrl_ifc.py`, `ftq_ctrl_ifc.py`, `bpu_predict_ifc_v2.py`,
  `bpu_btb_ifc_v2.py`, `bpu_squash_ifc.py`, `bpu_update_ifc.py`), and the block tests
  under `pymtl3/o3-block-tests/BACV2/`.
- **Out of scope / known-incomplete:** the L2 **TAGE** direction engine. `tage_v2_cl.py`
  does not exist and the BPU rejects the `TAGE` config
  (`bpred_unit_v2_cl.py:147 CPRED_L2_TYPES_NOT_IMPLEMENTED`). The multi-cycle **transport**
  (provisional → finalize, retry, lookaheadPC) *is* implemented and tested; only the TAGE
  engine is absent, as the task states.

## Verdict (summary)

| Question | Verdict |
|---|---|
| Spec consistent / clear / self-contained / logically coherent? | **Mostly coherent, but NOT fully self-contained and NOT internally consistent.** Several stale entries survive deletions, two normative tables are corrupted, and the "self-contained" claim is contradicted by §3.4/§6 deferring to v1. |
| Hardware-friendly (CAM, stage balance, throughput/latency)? | **Good on CAM (the core design goal is met), weak on one-cycle stage balance, and one numeric inconsistency (8 vs 16 reads).** A reachability walk sits on the squash/resolve path and must be understood as verification-only. |
| Functionally correct? | **The one-cycle datapath is correct and well-pinned by tests.** Two latent robustness gaps (unchecked FTQ-insert `rdy()`, unconditional drop of a younger same-cycle squash whose "superset" justification the code itself calls stale). |
| Does the CL model match the spec? | **Matches on behaviour, but the spec text lags the code in several load-bearing places** — most seriously the type-1 squash anchor carrier and the "registered vs combinational" backward bus. |
| Is the spec missing function statements? | **Yes.** §1.5 omits two live input signals, §2.1 omits the entire multi-cycle state set, and the serialize-after BTB-flush pulse (a normative behaviour with scheduling constraints) is not stated in the BAC spec at all. |

Severity legend: **[H]** correctness / would mislead an implementer · **[M]** internal
inconsistency or missing normative statement · **[L]** clarity, formatting, dead code.

---

## 1. Consistency, clarity, self-containment, coherence

### 1.1 [M] The "self-contained" claim is false for the FSM and squash handling
The header (line 5) asserts: *"This document is self-contained: all rules it depends on are
stated here … 'v1 §x' cites are provenance only."* Two sections use v1 cites **normatively**,
not as provenance:

- **§3.4 Squash handling** (line 614): *"As v1 §3.5 minus type=2 … Latencies unchanged
  (v1 §4.4 table)."* The actual squash-handling function is never restated; it is defined by
  subtraction from a document this spec says it **replaces** (line 3, "no v1 back-compat
  required").
- **§6 Control FSM** (lines 768–770): *"Identical to v1 §6.1 four-state FSM … transition table
  T1–T9 minus T2b."* The transition table **T1–T9 is not in this document.** An implementer
  cannot build the FSM from this spec alone.

Either restate the FSM table and the squash function inline (true self-containment), or drop
the self-contained claim and mark v1 as a normative dependency.

### 1.2 [M] Stale `stalls_drain` state contradicts the deleted drain path
§2.1's per-thread state table still lists **`stalls_drain[tid]` — "Drain request latch"**
(line 422). But §1.5 (lines 375–379) and §3.2 P5 (lines 484–487) both declare the drain path
**deleted** ("BAC no longer reads `bc_drain_stall`"). The implementation has no `stalls_drain`
(grep of `bac_v2_cl.py`/`bac_ctrl_ifc.py`: none). §2.1 is a leftover that contradicts §1.5/§3.2
and the code. Remove the row.

### 1.3 [M] §3.2 priority-chain order does not match execution order
The §3.2 pseudocode lists the chain as **P1 → P2 → P3a → … → P8 → P9 → P10** (lines 477–489).
The implementation runs a materially different order:

1. **P8** (Squashing→Running) is hoisted out of `_check_signals_and_update` into `up_tick` and
   runs **first** (`bac_v2_cl.py:1449`), before P1 — the code comment says this is deliberate so
   a same-cycle squash re-enters Squashing.
2. The **resolve** leg runs before everything (`:817`), per the ADR-0048 blockquote.
3. **P2** (commit `update_req`) is explicitly **moved above P1** (`:835` "P2 (moved ABOVE P1)"),
   because a P1-first `return` would drop a commit mark arriving on a squash cycle.

So the executed order is roughly *resolve → P2 → P1 → P3a → P6 → P7 → P9 → P10*, with P8 ahead
of all of them. The spec's canonical listing (P1 before P2, P8 between P7 and P9) is misleading.
The prose does acknowledge P2 is "non-exclusive; falls through" and that P8 gates, but the
**numbered chain a reader would implement from is wrong.** Reorder the §3.2 listing to match, or
add an explicit "execution order" note.

### 1.4 [L] Corrupted normative tables
Two tables are structurally broken in the Markdown and cannot be relied on as written:

- **§1.6** (lines 401–405): the `squash_req` row's continuation text ("…BPU.cur_bb_idx and never
  the FTQ's oldest queued row; BAC validates it … `_anchor_or_fail` …") spilled into **separate
  malformed table rows**, so the anchor law for `squash_req` renders as table noise.
- **§9** (line 826): the `FT_SIZE` row has a stray trailing `| minInstSize |` fragment and an
  over-long description that breaks the row.

### 1.5 [L] Dangling / duplicated sentences
- §3.2 (line 526) ends mid-sentence: *"…it does not fall through to a second squash source.
  **This**"* — the referent is missing.
- `_decode_type0_anchor` docstring (`bac_v2_cl.py:497–503`) **duplicates rung 2** verbatim
  ("else the FTQ entry covering the branch PC (`pc`) — its `bb_idx`;" appears twice). The code
  below it is correct (two rungs then fail); only the comment is garbled.

### 1.6 [M] Numeric inconsistency: "≤8 batch counter reads" vs a 16-slot window
§4.1's structural statement (line ~647) says P1 fits *"window SRAM read, **≤8 batch counter
reads**, terminal select and target mux."* Every other statement of the geometry says **16
slots**: §0.2(5) ("the row's slot space are the same 16 slots"), §9 (`minInstSize=2`,
`slot count = FT_SIZE/2 = 16`, `cfg_ft_max_branches = 16`), BPU §1.1 (`count` is 5 bits, 0..16),
and BPU §1.6.2a ("16 slot keys × 9 arrays = 144 reads"). The "≤8" is a stale figure from an
earlier geometry and understates the worst case by 2×. Correct it to 16.

### 1.7 [M] "Registered inputs" (spec) vs "combinational, delay=0" (interface)
§1.5's header (line 356) calls the backward-control bundle **"registered inputs."** The
interface contract says the opposite: `bac_ctrl_ifc.py:31` — *"All signals are combinational
(delay=0 in decoupled mode per Section 9.2)."* This is not cosmetic: it decides the
squash-redirect latency. §4.4's table ("commit 2 cycles: N signal → N+1 squash+FTQ flush → N+2
Running") only reconciles with §3.2's "the redirect is applied **immediately** on the cycle its
event is seen" if the bus adds a register stage (Commit drives at N, BAC sees it at N+1). With a
combinational bus the flush lands one cycle earlier than §4.4 states. Pick one and make §1.5,
§4.4 and the interface agree.

### 1.8 [L] Clarity: §0.2(6) is a normative rule buried in narrative
The straddle clause §0.2(6) (lines 163–196) interleaves the actual rule with a long historical
account (#108, #116, #55, ADR-0052 D9.4/D14/D16, #124 re-measurements, "One day on the record").
The load-bearing content is two sentences: *BAC emits byte ranges and never needs the instruction
start; a crossing instruction is owned by the key-holding FT and repaired one stage later in
Decode Case 1.* The rest should move to a rationale/appendix so the rule is extractable.

---

## 2. Hardware friendliness

### 2.1 [PASS] CAM minimisation — the central goal is met
The design's whole addressing scheme exists to **avoid content-addressable matching** on the
critical path, and it succeeds:

- The **last-2-byte key** convention (§0.2) makes a branch's slot *be* its key, so the member set
  of an FT is resolved by **one aligned window read** (§0.2(5): "one window read name the complete
  member set"), not by a per-branch CAM probe. This replaces v1's `access_req` probe loop (§8).
- The **member bitmap is absolute-indexed at 2B granularity** (§1.1 `slots_valid`, BPU §2.1
  `ft_bitmap`) — "one representation for the whole frontend, no conversion," so no associative
  compare is needed to align BAC's view with the BPU row's.
- The BB-row history is addressed by **`bb_idx` (a pointer/slot)**, not by content.
- The member filter in `_generate_fetch_target` (`bac_v2_cl.py:1201–1215`) is a **16-way parallel
  `key ≥ start_pc` mask + compaction**, i.e. a priority encoder over lanes — synthesizable, not a
  CAM.

No content-addressable structure appears on the predict path. This is a genuinely HW-friendly
front-end organisation.

### 2.2 [M] One-cycle stage balance is optimistic; the default path is very deep
§4.1 packs **window SRAM read → filter/slice → up-to-16 counter batch reads → terminal select →
target mux → RAS push/pop + iPred lookup** into a single combinational phase P1 ("ONE
combinational chain, no intermediate latches"). At the default `cfg_l2_enable=False` this is the
**normative timing**, and it is a long critical path for one cycle. The spec does provide the
escape hatch — the multi-cycle L1/L2 configuration (§4.6, ADR-0049, `predict_latency`) — so
stage balance *is* addressable, but only by leaving the default. Recommendation: state explicitly
that the one-cycle configuration is a functional/CL abstraction and that any realisable geometry
is expected to run the multi-cycle path; otherwise §4.1 reads as a synthesizable single-cycle
claim it cannot meet.

### 2.3 [M] `hist_is_reachable` is an O(depth) walk on the squash/resolve path
`_anchor_or_fail` (`bac_v2_cl.py:444`) calls `s.bpu.hist_is_reachable(tid, val)` on **every**
squash anchor and **every** resolve, and the type-0 anchors call it again as a pre-filter
(`:482`, `:516`, `:522`). The implementation is a **linked-list walk bounded by `_cfg_depth`**
(`storage_manager_cl.py:420–435`, `_is_reachable_next:478`), documented there as *"Debug-only …
O(depth) walk, acceptable for debug assertion."* The BPU spec (§2.2, §1.5) frames it as a
**should-never-fire assertion (R15)**. That is the right framing — but the BAC spec never says
the reachability check is **verification-only and not synthesized datapath**. As written, a
hardware reader could take a per-squash O(N) pointer chase as a timing requirement. Add one
sentence to §1.3/§1.5: *the anchor reachability check is a model assertion (should-never-fire);
it is not part of the redirect datapath and is not synthesized.*

### 2.4 [PASS] Throughput / latency discipline is clean
- **1 FT/cycle** (`maxFTPerCycle=1`, asserted), **≤1 squash/cycle/tid** via an explicit per-tick
  budget `issued_tick` (`:272`, re-seeded each tick `:1385`) rather than slot occupancy — the spec
  (§3.2) correctly explains why occupancy-derived budgeting would allow a second squash after a
  retry empties the slot. This is a subtle point the design gets right.
- **Backpressure** is a single mechanism: `hist_full` reject (one-cycle) / `ready` deassert
  (multi-cycle), with **retry-never-drop (R9)** for squashes. §4.6 makes the 2-cycle
  enqueue-to-consumption a **floor** under multi-cycle. Coherent and bounded.
- The in-flight bound `windows_in_flight ≤ predict_latency × maxFTPerCycle` is asserted
  (`:1142`), matching ADR-0049 §8.

### 2.5 [L] `//2` should be written `>>1` in the normative text
§1.1's `ftq_term_slot` description and §0's `ft_off` use `/2`; the code uses `// MIN_INST_SIZE`
(`:1290`, `:776`) and comments elsewhere stress power-of-two masks "stay synthesizable, unlike /
and %". For a hardware spec the shift form is the correct one to print.

---

## 3. Functional correctness

### 3.1 [PASS] One-cycle FT formation matches §3.3 exactly
`_generate_fetch_target` (`bac_v2_cl.py:1097–1324`) reproduces the §3.3 pseudocode order —
**entry test → window read → key filter → predict → (terminal/end-pc law) → INSERT → advance
`bacPC` → FTQFull latch** — and the normative "insert precedes the fullness check" invariant
(§3.3) is honoured (`:1302` insert, `:1321` full check). The end-pc laws are implemented as
specified: terminal → `wbase + 2*(offset+1)` (§0.2(2), `:1273`); all-NT / branch-less →
`wbase + FT_SIZE` (`:1281`). `pred_target=0` sentinel (A-3), `term_kind`, and the single
`term_slot` expression all match §1.1/§7. Reject-on-`hist_full` holds `bacPC` and emits nothing
(`:1232–1237`), matching §4.5. This path is well covered by `TestBACV2FTFormation`,
`TestBACV2InsertOrder`, `TestBACV2SlotsAbsoluteIndexing`.

### 3.2 [M] §3.3 shows a truncation branch that A-2 declares dead and the code omits
§3.3's pseudocode contains a live over-cap path:
```
trunc = len(recs) > cfg_ft_max_branches
recs  = recs[:cfg_ft_max_branches]
…
if trunc: end_pc = wbase + 2*recs[-1].offset + 2   # A-2
```
but §7 **A-2** (lines 786–789) says the path is **"DEAD at the default … do not implement or
test the truncation path unless the cap is lowered."** The implementation follows A-2: it
**asserts** `n <= cfg_ft_max_branches` (`:1219`) and never truncates (the no-terminal branch
always uses `wbase + FT_SIZE`, `:1281`). Two problems:

1. **Internal contradiction:** §3.3 presents `trunc` as part of the algorithm; §7 A-2 says it is
   dead and unimplemented. A reader implementing from §3.3 writes dead code.
2. **A-2's "Retained for other configurations" is false as implemented.** Lowering
   `cfg_ft_max_branches` below 16 does not select a truncation path — it trips the `assert` at
   `:1219` and crashes. So the spec advertises configurability the model cannot honour. Either
   implement the truncation branch behind the lowered cap, or state in A-2 that lowering the cap
   is unsupported (assert-by-design).

### 3.3 [M] FTQ insert is issued without checking `ftq_insert.rdy()`
`bac_to_ftq_rdy()` returns False when the FTQ is full **or** a `_pending_bac_insert`/
`_pending_insert` is already buffered (`ftq_cl.py:338–343`), and the insert method overwrites
`_pending_bac_insert` unconditionally (`ftq_cl.py:334`). BAC calls `s.ftq_insert(...)` at `:779`
and `:1302` **without** consulting `.rdy()`. In the single-thread one-cycle path this is safe by
the entry-test invariant (one insert per tick, gated on `not ftq_is_full`), and the spec even
mandates "an FT produced by an accepted prediction is **always** inserted." But nothing — neither
spec nor code — guards the case where that invariant is violated (a second thread, or a same-cycle
pop/insert interaction through the other `_pending_insert` producer). A silent overwrite of a
pending insert would lose an FT with no assertion. Recommend either an explicit
`assert s.ftq_insert.rdy()` before the call, or a spec sentence stating the invariant that makes
the unchecked insert safe and where it is enforced.

### 3.4 [M] Younger same-cycle squash is dropped on a justification the code calls "stale"
§3.2 (lines 528–531) makes it **normative** that when two squash sources fire in one cycle the
older wins and *"the retained event's anchor must free a **superset** of what the discarded
event's anchor would free — otherwise dropping the younger event would strand the rows it was
going to free."* `_buffer_retry` (`bac_v2_cl.py:562–563`) implements this as an unconditional drop
of the younger event. But the code comment immediately above (`:546–552`) states the original
subset rationale is **"stale"** now that each path anchors at its own flush point (post-2026-09-23
sourcing), i.e. a younger anchor is **no longer guaranteed** to free a subset.

After #116 deleted the Fetch resteer, only two sources remain — **Commit (P1)** and **Decode
(P3a)** — and the superset property does hold for them on an age argument (a commit-stage
instruction is older than a decode-stage instruction in the same cycle, so Commit's flush point is
an older row whose strictly-younger set is a superset). **But neither the spec nor the code states
that age argument.** The spec asserts the superset invariant as a requirement without re-deriving
it for the surviving two-source world, and the code drops the younger squash while carrying a
comment that its own justification is stale. This is a real coherence gap: add the age-ordering
proof (Commit older than Decode ⇒ superset) to §3.2, or gate the drop on an explicit
"older source dominates" check.

### 3.5 [PASS] Anchor law and resolve leg are correct and well-pinned
- `_anchor_or_fail` (`:417–448`) enforces the 2026-09-25 anchor law exactly: `None` / negative /
  unreachable **fails the run** naming the origin stage; no fallback to `cur_bb_idx` or FTQ-oldest.
  This matches §1.3/§1.4/§1.5's "BAC is the validator … no `valid=0` escape," and is pinned by
  `TestType0AnchorSourcing`, `TestSquashAnchorFreesTheFlushedRows`.
- The **resolve-first** ordering (ADR-0048) is implemented (`:817`, before P2/P1) and the
  `rdy()==False` case **raises** rather than dropping training (`:824–832`), exactly as §3.2's
  blockquote requires ("a dropped resolve is lost training that no correctness test can see").
  Pinned by `TestResolveLeg`.
- **inst_size domain edge:** the single byte→enum conversion `_size_bytes_to_enum` (`:102`, used
  at `:962`) correctly isolates the ROB's byte-count domain from the BPU's 0/1 enum, matching
  §1.5 and BPU §1.2. Pinned by `TestInstSizeConventionBoundary`.

### 3.6 [PASS] Multi-cycle transport is internally consistent
`_consume_finalized` (`:709`), `_consume_retry` (`:669`), `_void_transport` (`:623`) and the
lookahead/committed-PC split implement §4.6's rules: no provisional value enters committed state
(rule 1), `bacPC` moves only on a finalized record, the retry restores `lookaheadPC ← bacPC` and
asserts the oldest-window identity (`:692–704`), and the one-cycle parity assert
(`lookaheadPC == bacPC`, `:1116`) is **disarmed** under L2 and replaced by the in-flight-bound +
divergence-requires-in-flight checks (`:1141–1152`). Covered by
`test_bac_v2_finalize_consume.py` (`TestBACV2ProvisionalGeneration`,
`TestBACV2SquashDiscardsTransport`, `TestBACV2L2OffControlUnchanged`). The TAGE *engine* is absent
(expected), but the transport that would carry it is present and tested.

---

## 4. Spec ↔ implementation match, and missing function statements

### 4.1 [H] The type-1 (corrective) squash anchor carrier is mis-specified
This is the most serious spec/impl divergence.

- **Spec §1.5** (line 365): `bc_commit_bb_idx[tid]` — *"Retiring branch's BB row idx —
  walks/updates (§3.6) **and anchors type-1 squash**."*
- **Spec §3.2** pseudocode (line 479): `if mispredict_inst: squash_req(type=1, bc_commit_bb_idx, …)`.
- **BPU spec §1.4** (line 178): type-1 anchor is *"from `bc_commit_bb_idx` — the ROB head's row."*
- **Implementation** (`bac_v2_cl.py:910–918`): the type-1 corrective anchor is taken from
  **`tick_req.bc_bb_idx[tid]`**, *not* `bc_commit_bb_idx`. `bc_commit_bb_idx` is used **only** for
  the P2 training-walk `update_req` (`:876–883`). The code comment (`:892–900`) is explicit that
  this is deliberate: *"`bc_commit_bb_idx` is the COMMIT HEAD's row … it sat at/near the list tail
  while Z's row was older, so `hist_squash_to` freed ~nothing and stranded every flushed row."*

So the implementation is **correct** (anchoring the corrective at the mispredicting branch's own
stamped row, per BPU §3.4), and the **spec is wrong**: §1.5, §3.2 and BPU §1.4 all still name
`bc_commit_bb_idx` as the type-1 anchor. Anyone implementing the BPU-side corrective from the spec
would anchor at the commit head and re-introduce the exact strand defect the code documents. Fix
§1.5/§3.2 (and flag BPU §1.4) to name `bc_bb_idx` as the corrective anchor carrier.

### 4.2 [H] §1.5 omits two live input signals the implementation consumes
The §1.5 "Backward control bus → BAC_v2" table does **not** enumerate:

1. **`bc_bb_idx[tid]`** — the actual squash-anchor carrier (`bac_ctrl_ifc.py:41`; read at
   `bac_v2_cl.py:913`, `:917`). Given 4.1, this is the single most important input to the squash
   path and it is **absent from the interface table.**
2. **`bc_serialize_after_squash[tid]`** — the serialize-after level (`bac_ctrl_ifc.py:52`; read at
   `bac_v2_cl.py:1417`) that gates the BTB-flush pulse.

Both are live, both are consumed by BAC, neither is specified in BAC's own input table.

### 4.3 [H] The serialize-after BTB-flush pulse is implemented but not specified in the BAC spec
`_squash` (`bac_v2_cl.py:614–615`) issues `s.btb_flush_req(BTBFlushReq(valid=True))` when
`serialize_after_tick[tid]` is set, and the file adds **three scheduling-constraint blocks** to
make the flush land in the redirect cycle (`:1646–1673`: `U(up_tick) < M(btb_flush_req)` and
per-bank `U(up_tick) < U(btb.banks[b].up_process)` for L1 and L2). This is a normative behaviour
with real timing constraints. The **BPU** spec describes the *driver* (§1.6.1, ADR-0054), but the
**BAC** spec — which owns `_squash`, the pulse, and the constraints — is **silent**: §3.2 and §3.4
never mention the flush, `btb_flush_req`, or `bc_serialize_after_squash`. Add a function statement
to §3.2/§3.4 (BAC turns the serialize-after level into exactly one flush pulse at the redirect it
applies) and note the port in §1.6/§1.7.

### 4.4 [M] §2.1 omits the entire multi-cycle state set
§2.1's "Per-thread state" table lists `bacPC`, `bacStatus`, `stalls_drain` (stale, §1.2),
`pending_squash`, `issued_tick`, `_num_taken`. It does **not** list `lookaheadPC` — which §4.6
introduces only in prose ("BAC owns exactly one new view: `lookaheadPC`") — nor the rest of the
transport state the implementation maintains as registers/shadows: `windows_in_flight`,
`consumed_record`, `ready_hold_cycles`, `retry_consumes`, `retry_superseded`, `void_tick`
(`bac_v2_cl.py:229–303`). §2.1 is the normative internal-state list; it should enumerate the
multi-cycle state (or explicitly defer the whole set to §4.6 with a cross-reference).

### 4.5 [M] §1.5 names `bc_commit_pc`; the interface uses `commit_info[].pc`
§1.5 lists `bc_commit_pc[tid]` = "Corrected PC." The implementation reads the redirect target from
`ci.pc` (the `CommitInfo.pc` field, `:940`, `:991`); there is no `bc_commit_pc` field in
`bac_ctrl_ifc.py`. Align the spec table with the actual `CommitInfo` carrier.

### 4.6 [L] Minor dead code / unused parameter
- `_slots_bitmap(recs, n, min_inst_size)` (`:113`) takes `min_inst_size` but never uses it (the
  mask is `1 << recs[j].offset`). Drop the parameter or use it.
- `_pending_bac_resteer` / `_next_resteer_ack` are correctly **absent** (deleted per §1.4/§2.1);
  `test_no_deleted_ports_exist` pins this. Good — no action.

### 4.7 [PASS] Deletions are faithfully carried into the model
`ftq_read_head`, `ftq_get_by_bb_idx`, `ftq_oldest_bb_idx`, `ftq_invalidate`, `get_last_valid_bb_idx`,
`update_predecode`, `bac_resteer*`, type-2/PlaceholderOnly, and `bc_k_cnt`/`k_cnt`-on-the-wire are
all **gone** from both the interfaces and `bac_v2_cl.py`, matching §1.2/§1.4/§1.5/§1.7/§8. `k_cnt`
is correctly a **BPU-derived local** with no BAC port (§0), as specified.

---

## 5. Prioritised action list

**Must fix (would mislead an implementer / re-introduce a known defect):**
1. **§1.5 + §3.2 + BPU §1.4:** the type-1 corrective anchor is `bc_bb_idx`, **not**
   `bc_commit_bb_idx` (§4.1).
2. **§1.5:** add `bc_bb_idx` and `bc_serialize_after_squash` rows (§4.2).
3. **§3.2/§3.4 + §1.6/§1.7:** specify the serialize-after BTB-flush pulse and its port (§4.3).

**Should fix (internal inconsistency / missing normative statement):**
4. Remove stale `stalls_drain` from §2.1 (§1.2); add the multi-cycle state set to §2.1 (§4.4).
5. Resolve "registered inputs" (§1.5) vs "combinational, delay=0" (interface) and re-check §4.4
   latency (§1.7).
6. Reconcile §3.3's truncation branch with §7 A-2; state that lowering the cap is assert-by-design
   or implement truncation (§3.2).
7. Correct "≤8 batch counter reads" → 16 in §4.1 (§1.6).
8. Add the Commit-older-than-Decode age proof that justifies dropping the younger same-cycle
   squash (§3.4); reconcile with the code's "stale rationale" comment.
9. Reorder the §3.2 chain listing to match execution order, or add an execution-order note (§1.3).
10. State that `hist_is_reachable` is a verification-only assertion, not synthesized datapath
    (§2.3); state the invariant that makes the unchecked FTQ insert safe, or assert `rdy()` (§3.3).
11. Restore self-containment: restate the FSM table (T1–T9) and the squash function inline, or drop
    the self-contained claim (§1.1).

**Nice to fix (clarity / formatting / dead code):**
12. Repair the corrupted §1.6 and §9 tables (§1.4); fix the dangling "This" (§3.2 line 526) and the
    duplicated `_decode_type0_anchor` docstring rung (§1.5).
13. Move §0.2(6)'s historical narrative to an appendix (§1.8); print `>>1` not `/2` (§2.5); drop the
    unused `_slots_bitmap` parameter (§4.6).

## 6. What is genuinely good
- The **last-2-byte keying + absolute slot bitmap + window BTB** trio is a coherent, CAM-free
  member-set mechanism, and the spec is unusually rigorous about *why* each variant is wrong
  (start-derived vs key-derived `ft_off`, the straddle case, the fold field). The invariant framing
  (I1–I4, Assertion A/B, R9 no-drop, the anchor law) is strong and the model enforces the
  load-bearing ones as should-never-fire asserts rather than silent fallbacks.
- The **one-cycle datapath is correct** and the block-test suite
  (`test_bac_v2_cl.py`, 2351 lines; `test_bac_v2_finalize_consume.py`; `test_bac_v2_btb_flush.py`)
  pins formation order, absolute slot indexing, anchor sourcing, retry-never-drop, squash merge,
  the inst-size domain edge, the resolve leg, and the multi-cycle transport. Deletions are pinned
  too (`test_no_deleted_ports_exist`).
- The **multi-cycle transport is implemented and tested** even though the TAGE engine is not; the
  model **rejects** the TAGE config rather than silently substituting a bigger gshare
  (`bpred_unit_v2_cl.py:147`, `:241–256`), which is the honest failure mode.

---
*Independent review. No file under `docs/reviews/` other than this one was opened.*

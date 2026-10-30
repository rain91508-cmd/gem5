# FTQ / Fetch — Validated Consolidated Review (2026-10-28)

**Sources consolidated (2 reviews, both 2026-10-28):**
- A — `review_2026-10-28-ftq-fetch-spec-cl-consolidated.md` (330 lines;
  findings S1–S11, H1–H8).
- B — `review_2026-10-28-ftq-fetch-spec-cl-independent-consolidated.md`
  (715 lines; findings R-01–R-24), produced independently of A.

**Primary sources used for validation (spec-first, per
`.trae/skills/pyo3-debug/IMPORTANT.md`):** `block_spec_cl/FTQ_Block_Spec.md`,
`block_spec_cl/Fetch_Block_Spec.md`,
`block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md`, ADR-0052/0051/0053,
`pymtl3/o3/ftq_cl.py`, `pymtl3/o3/fetch_cl.py`,
`pymtl3/o3/per_thread_fetch_cl.py`, `pymtl3/o3/storage_manager_cl.py`,
plus `bac_v2_cl.py` only for the FTQ insert-port caller check in VF-10
and `bpred_unit_v2_cl.py` only for the squash-flush reader check in
VF-07. No test was run; cycle-ordering claims are statically read,
not run-proven.

**Validation outcome.** No finding from either review was refuted
outright. The overlap is very high: every HIGH/MEDIUM finding in A
appears in B, and B adds the delta-deleted-mechanism, `is_exit`,
SMT pop-buffer, and grouped spec-contradiction findings. Two findings
were refined in consolidation (VF-07, VF-12), and one B-only claim was
downgraded from defect to open question (VQ-01). Result: **24 validated
findings (VF-01–VF-24), 1 open question (VQ-01)**, plus a grill queue
in §4. Severity: HIGH = functional defect or spec law violated;
MEDIUM = contradiction, encoding gap, or live behaviour with no spec
statement; LOW = staleness, wording, or hygiene. "Conditional" means
the defect needs a stated condition (SMT, a specific slot, a specific
cycle) and was not run-proven.

**Verdict (unchanged from both sources, now validated): do not sign
off yet.** The single-thread core is sound and the core v2 laws are
implemented point for point, but VF-01 is a live HIGH defect, and the
spec set cannot serve as a sole implementation source until the
spec-primary findings (VF-03–VF-09, VF-16–VF-21, VF-23–VF-24 in part)
are ruled. Code-primary findings are VF-01, VF-02, VF-10 (silent-drop
part), VF-11–VF-12 (conditional), VF-15 (code part); the rest are
spec-primary or both.

---

## 1. Source map (deduplication)

| Validated finding | Source A | Source B | Status |
|---|---|---|---|
| VF-01 IALIGN seal | H1 HIGH | R-01 HIGH | Validated, both agree |
| VF-02 abandon off-by-one | H3 MEDIUM | R-02 MEDIUM | Validated, both agree |
| VF-03 `term_slot` encoding | S2/H2 MEDIUM | R-05 MEDIUM | Validated, both agree |
| VF-04 `buildInst` pseudo-code | S4 MEDIUM | R-06 MEDIUM | Validated, both agree |
| VF-05 FTQ §3.1 table | S3 MEDIUM | R-04 MEDIUM | Validated, both agree |
| VF-06 drain stall | S6 MEDIUM | R-10 MEDIUM | Validated, both agree |
| VF-07 squash-flush record | S7 MEDIUM | R-09 MEDIUM | Validated, refined (reader found) |
| VF-08 delta deleted mechanisms | — | R-03 MEDIUM | Validated (B-only) |
| VF-09 `is_exit` address vs positional | — (A §3 table notes delta §5.2 stale) | R-08 MEDIUM | Validated (B-only, A partially) |
| VF-10 FTQ insert ports + silent drop | H7 LOW | R-11 MEDIUM | Validated; severity raised (silent drop) |
| VF-11 SMT response broadcast | H5 LOW–MEDIUM | R-12 MEDIUM | Validated, conditional (SMT) |
| VF-12 SMT pop-buffer loss | — | R-12 MEDIUM | Validated-conditional, statically read |
| VF-13 request-path staging | H4 MEDIUM | R-14 MEDIUM | Validated (HW gap, not CL bug) |
| VF-14 FIFO-head fill / anchor walks | — (A positives note caps) | R-14 MEDIUM | Validated as budgeting gap |
| VF-15 spec-mandated behaviour missing | H6 MEDIUM | R-13 MEDIUM | Validated, both agree |
| VF-16 section numbering | S1 MEDIUM | R-15 MEDIUM | Validated, both agree |
| VF-17 stale parameters / rows | S5/S9 MEDIUM/LOW | R-15 MEDIUM | Validated, both agree |
| VF-18 ADR D9.3 memory latency | S11 LOW | R-15 MEDIUM | Validated (severity: MEDIUM, it is a normative contradiction) |
| VF-19 grouped spec contradictions | — (parts in S5/S8) | R-15 MEDIUM | Validated (B-only grouping) |
| VF-20 A-3 sentinel / self-containment | S8 LOW | R-16/R-24 LOW | Validated |
| VF-21 `NoGoodAddr` no entry | S10 LOW | R-18 LOW | Validated |
| VF-22 code-comment staleness | H8 LOW | R-24 LOW | Validated |
| VF-23 deferred-fault attribution | — | R-17 LOW | Validated (B-only) |
| VF-24 grouped LOWs (pop Invalid, E\|V, rearm, dead controls, query timing, etc.) | — (parts in H6/H8) | R-19–R-24 LOW | Validated (B-only grouping) |
| VQ-01 mid-window straddle reachability | — | R-13 (question) | Downgraded to open question |

**Refinements made in consolidation (not new defects):**
- **VF-07:** A and B both said the squash-flush record has no spec
  statement. B's slice initially said it has no reader; consolidation
  found BPU v2 CL reads `ftq._state_sq_flush_bits/_seq` directly
  (`bpred_unit_v2_cl.py:4798–4827`) to pair a flush with history
  truncation. The record is therefore not dead — the gap is the
  missing function statement, the unbounded bitmask width, and the
  absence of a proper interface (direct state access is not one).
- **VF-10:** A rated the second insert port LOW (spec documents one,
  CL has two). B adds that a bypassed insert (caller ignoring `rdy`,
  or SM alloc race) is silently dropped with no counter or error,
  and that `rdy` gates on global SM exhaustion rather than the
  spec's per-thread `is_full`. Severity is therefore MEDIUM for the
  silent-drop + gating parts; the port's mere existence is LOW.
  Consolidation also checked callers: only `bac_to_ftq` is wired in
  the composed system (`bac_v2_cl.py:355`); the plain `insert` port
  has no live composed caller, which makes "document it as
  test-only, or drop it" a grill decision (G8), not a proven live
  double-insert.
- **VF-12:** B's SMT pop-buffer loss is statically read (Step 1 of
  the next `up_dispatch` clears `_pending_ftq_pop_req` unconditionally;
  Step 7 dispatches against FTQ's one-slot pop buffer). It is
  validated as a mechanism, but its live occurrence under pymtl
  scheduling was not run-proven — hence "validated-conditional".
- **VF-03, combined reading:** A adds that `-1` is reachable only
  from fixture/deferred-fault paths, B adds that the stated formula
  yields 0–15 for both producer end laws and therefore never −1.
  Combined: the sentinel has no producer-defined meaning in either
  reading, which is why the grill (G1) is delete-vs-widen, not
  "keep as is".

---

## 2. Validated findings

### VF-01 [HIGH, code + spec] IALIGN misaligned-fetch fault does not seal the assembly (D17 violated)
Fetch §3.9 / ADR-0052 D17: the cycle surfacing a fault DynInst seals
the thread; only a squash un-seals. `per_thread_fetch_cl.py:_fetch`
IALIGN arm (~1526, `(current_pc & 3) == 2 and pt_misa_c == 0`) builds
the fault DynInst, advances the pointer by 4, and breaks, with no
`_pending_assembly_sealed = True` and no `TrapPending`. The surfaced
(~1574) and deferred-delivery (~1429) arms both set the seal. A
2-mod-4 PC + 4 lands on another 2-mod-4 PC, so absent a squash the
walk emits one fault DynInst per cycle. Fetch §3.3's IALIGN
pseudo-code likewise omits the seal and the advance amount.
**Fix:** seal + `TrapPending` in the CL; state both in §3.3.

### VF-02 [MEDIUM, code] `abandon_unsent_icache_entry` off-by-one leaks the top ledger slot
Fetch §1.5 (#129). `per_thread_fetch_cl.py:abandon_unsent_icache_entry`
(~2959) guards `idx >= _cfg_num_icache_entries`, while valid indices
are `1..entries` (free list `1→…→8→0`; `_icache_buf_write_response`
uses `>`). A held request at slot 8, squashed before send, is never
freed; PDB capacity drops 8→7 until `reset_stage`. **Fix:** `>` not
`>=`, plus a top-slot pin.

### VF-03 [MEDIUM, spec] `term_slot` 4-bit field with a `-1` sentinel
FTQ §1.1 / delta §1.1: 4 bits, "`-1` = no boundary", formula
`(end_pc - window_base)/2 - 1`. A 4-bit field holds only 0–15, the
formula yields 0–15 for both end laws, and no producer rule emits
−1. The CL carries it out-of-band as a Python int with a
`term_slot >= 0` guard in `build_inst`. FTQ §3.1 applies the same
collision reasoning to `bb_idx` but never resolves it here.
**Grill G1:** widen to 5 bits vs delete the sentinel (recommended:
delete — `term_kind` already carries terminal-ness).

### VF-04 [MEDIUM, spec] Fetch §3.5 `buildInst` pseudo-code contradicts its own prose
Prose (Fetch §1.4/§3.5, delta §2.1): `{pred_taken, pred_pc}` is ONE
pair, taken exit carries `pred_target`, else fall-through,
exit-scoped by `key_slot >= term_slot`. Pseudo-code writes
`inst.predPC = next_pc` unconditionally, omits the exit test and the
v2 attach facts (`slot`, `is_member`, `bb_idx`). The CL implements
the prose correctly. **Fix:** rewrite the pseudo-code to the pair law.

### VF-05 [MEDIUM, spec] FTQ §3.1 computed-properties table is v1-era, OPEN, and dead
`inRange` inclusive on both bounds, `isExitInst` at `endAddress()`,
against `start_pc <= pc < end_pc` everywhere else (FTQ §4.8a, Fetch
stage test, D9.3c/D14). The spec's own OPEN note admits it. No CL
counterpart exists, so a literal implementation disagrees with
`bb_idx_covering_pc`. Under D16 the table is also dead (assembly
never tests an address against a range; positions only).
**Grill G4:** delete vs re-cut (recommended: delete).

### VF-06 [MEDIUM, spec] Drain stall fully specified but absent from the CL
Fetch §3.13 (whole section), §3.8 Priority 5, §1.10, §2.1, §6.5
describe a live mechanism. `StallFlags` carries only `decode`
(removed 2026-10-01); the tick request has no drain field.
Related: CL `is_drained()` checks only queue emptiness +
`fault_pending_valid`, against §3.13's checklist (all threads Idle,
no `interruptPending`, `icacheLinkedBuf` all Free).
**Grill G5:** mark DELETED (recommended) vs restore the mechanism.

### VF-07 [MEDIUM, spec] FTQ squash-flush record has no function statement
`ftq_cl.py:up_ftq_sm` Phase 2 (~880–902), on squash only, records the
distinct `bb_idx` bitmask (`1 << bb_idx`, unbounded Python int) plus
a per-tid sequence. FTQ §4.8a mentions it only obliquely ("the
covering row and the flush set cannot disagree"). No section defines
trigger, payload, width, consumer, or the `bb_idx is None` skip rule.
Consumer (found in consolidation): BPU v2 CL reads the state
directly — no CalleeIfcCL getter, no spec statement.
**Grill G6:** add a function statement + proper interface
(recommended) vs document direct access as the interface.

### VF-08 [MEDIUM, spec] Delta still presents deleted mechanisms as normative
Delta §1.3 (`clear_head_history` "clears only `bpu_history_valid`",
called load-bearing), §1.4 (normative head re-push: "pushes its head
whenever it has a valid head"), §4 timing ("head register updated" /
"read head"), §1.5 (one live post-insert mutation left). FTQ §4.5
says the clear, its bit and its pop branch "are gone"; FTQ §1.2 /
Fetch §1.1 say head delivery and re-push were deleted by D13; the CL
has none of them. An implementer following the delta builds two
deleted protocols.
**Grill G2:** retire/mark DELETED the delta sections (recommended)
vs keep them as history (they are not marked as history today).

### VF-09 [MEDIUM, spec] Delta §5.2 `is_exit` in addresses vs delta §2.1 in positions
§5.2's normative form `is_exit = (pc + inst_size >= end_pc)` still
selects the crossing instruction as this FT's exit, while §2.1 defines
`is_exit` positionally (`key_slot >= term_slot`), states a crossing
instruction belongs to the next FT, and notes a member-free FT
legitimately selects no ending instruction — and §5.2 itself says the
crossing attribution was superseded. The CL follows the positional
form.
**Grill G3:** positional form (recommended, matches CL) vs address
form (would require changing the CL and the ownership law).

### VF-10 [MEDIUM, code + spec] FTQ insert: two ports, silent drop, global-vs-per-thread full
Spec documents only `bac_to_ftq`, 1 entry/cycle, 1 write port, a
single pending slot. CL has `bac_to_ftq_method` and `insert_method`
as separate pending slots, both consumed in one `up_ftq_sm` pass,
SM configured 2 writes/cycle; each port's `rdy` blocks when either
pending is set, but a pending insert consumed while `sm_push_back`
returns INVALID is skipped with no counter/error, and `rdy` gates on
global SM exhaustion, not per-thread `is_full` (equivalent only at
depth == FTQSize and `MaxThreads = 1`). Only `bac_to_ftq` is wired in
the composed system.
**Grill G8:** document the second port as test-only + state the
arbiter and refused-insert behaviour (recommended) vs drop the port.

### VF-11 [MEDIUM, code, conditional on SMT] I-cache response broadcast by per-thread index
`fetch_cl.py:icache_resp_method` copies one response into every
thread's pending buffer; every thread's ledger is searched by
`txn_id`, which is the per-thread index. A foreign response can match
a same-numbered local entry once `MaxThreads > 1`, staging foreign
bytes/fault under the local stamp. Partly interface-forced: the
response interface carries no tid field, and Fetch §2.2 notes the
multi-thread generalisation is a global `nextTxnId` counter while
"the single-thread CL model encodes txn_id as the allocated index".
Latent at the default `MaxThreads = 1`.
**Grill G7 (with VF-12):** declare single-thread-only for now
(recommended, matches params) vs commit to SMT (then guard by tid).

### VF-12 [MEDIUM, code, conditional on SMT, statically read] SMT pop-buffer loss
`_load_stage_at` raises `pt_ftq_pop_req` per thread; `up_dispatch`
Step 7 dispatches pops in a loop against FTQ's one-slot pop buffer,
and Step 1 of the next `up_dispatch` unconditionally clears
`_pending_ftq_pop_req`. Two threads filling in one cycle can therefore
lose the second pop silently (no counter). Same grill decision as
VF-11 (G7): per-thread pop buffering / explicit pop arbitration, or
no SMT claim.

### VF-13 [MEDIUM, HW] Request-path critical path has no staging plan
FTQ §9.1 names it honestly (chain read → stamp build → allocate →
raise in one cycle, D15); the end-of-cycle fill simultaneously does a
ledger read + free + an FTQ pop request; the peek is "0-cycle from
committed SM state". No registered-peek alternative, pipelined
request alternative, or frequency budget is stated anywhere. Not a
CL bug; a naive RTL conversion inherits a long combinational path.
**Grill G9:** state a registered-peek / replicated-head-register
staging (in the SM, not a cached head view in Fetch — D13) with a
one-cycle handshake credit, or state the accepted frequency cost.

### VF-14 [MEDIUM, HW budgeting] FIFO-head-only fill and anchor walks unbudgeted
Bytes reach a stage only by the fill of the ledger's FIFO head;
PDB depth 8, 1 fill/cycle, miss latency stated 10–40+ cycles, so one
slow head stalls stage fills once AB0/AB1 are exhausted (not
deadlock — the head's response eventually arrives or a squash
discards the chain). Anchor walks (`get_oldest_bpu_anchor`,
`bb_idx_covering_pc`, squash-flush walk) loop up to 8 with no stated
cycle cost (multi-cycle walk) or area cost (8 parallel comparators);
neither is on the per-cycle throughput path. Both are unbudgeted,
not decided. **Grill G9 (with VF-13):** record the budgets, or accept
them explicitly as stated costs.

### VF-15 [MEDIUM, spec + code] Spec-mandated behaviour missing from the CL
- `hasEnoughData` / `selectThread` data gating (Fetch §3.3/§4.1):
  absent; `get_fetching_thread` selects on status alone. The walk
  self-guards via `_ensure_ab0`/predecode/straddle, so the gap is
  narrow, but the misa.C-dependent `minInstSize` remaining-bytes test
  has no counterpart. Note the spec contradicts itself: §3.11's
  eligibility list has no data condition, so the CL follows §3.11.
- IQCount / LSQCount SMT policies (Fetch §2.4): only RoundRobin
  exists; the other two are unimplemented. RoundRobin itself is
  fixed-order, not rotating (priority pointer resets to 0 on every
  selection) — fairness wording, not starvation, since `up_dispatch`
  ticks every eligible thread each cycle.
- Sequence numbers (Fetch §3.5/§6.5): spec assigns at `buildInst`
  and resets to 0; CL assigns at drain to Decode, counter starting
  at 1. Per-thread FIFO order is preserved; cross-thread numbering
  follows drain order, not creation order.
- `fd_inst_fetch_tick` (Fetch §1.4/§3.5): built as `0`, never
  assigned anywhere in either Fetch file.
- `isDrained()`: see VF-06.
**Fix direction:** mark the unimplemented policies/gate, or
implement them; reconcile seqnum point + reset value and populate
the tick field (these three are code fixes once the spec states the
intended values — grill G10).

### VF-16 [MEDIUM, spec] Duplicate and missing section numbers
FTQ has two §2.3 sections and jumps §4.5 → §4.8 (no §4.6/§4.7, with
non-sequential §4.8a); Fetch jumps §1.5 → §1.7 and §1.8 → §1.10 with
no DELETED placeholder for §1.6/§1.9; the delta has two §1.5 sections
and a §5.2 with no §5.1. Any "§2.3"/"§1.5"/"§4.8" cross-reference is
ambiguous. **Fix:** renumber (no grill needed — both reviews agree,
and renumbering changes no law).

### VF-17 [MEDIUM, spec] Stale live-looking statements and parameter tables
FTQ §5.4 still lists `readHead()` as live (§4.2 deletes it); FTQ
§2.1's diagram still lists `taken` (folded into `term_kind`); FTQ
§5.3's `ftq_squash + peek_reset` row mixes FTQ's immediate
`sm_peek_reset` with Fetch's standing re-arm (covered only by one
sentence in Fetch §3.10); FTQ §6 / Fetch §7 still list
`maxFTPerCycle = 4` against the v2 BAC bound of 1 (so the FTQ sizing
formula is 4× the v2 bound if read literally); Fetch §7 still lists
`fetchToBacDelay` (leg deleted), `maxOutstandingIcacheReqs = 4`
against an 8-deep PDB, `numInsts = CacheLineWidth / minInstSize`
(line-derived, in a line-free design), and `instSeqNum` reset to 0
against the CL's 1; FTQ §1.5b says `reset_state` is "processed in
@update_ff" while the CL consumes the pending in `up_ftq_sm`
(@update_once) and commits in `up_ftq` (@update_ff) — a wording gap.
**Fix:** sweep both tables and the stale rows (no grill needed for
the rows both reviews agree are stale; the `maxFTPerCycle` value
itself is settled by BAC v2 §9 = 1).

### VF-18 [MEDIUM, spec] ADR-0052 D9.3 vs FTQ §2.3 on memory latency
D9.3: "memory latency does not propagate into FTQ occupancy".
FTQ §2.3: it does ("an entry whose bytes never land never frees");
FTQ §9.2 repeats the fill→pop route; Fetch §2.6: an entry that can
never be filled can never be freed. The spec side matches the later
D13/D14 fill-pop law; the D9.3 sentence is the outlier.
**Fix:** correct D9.3 in the ADR (no grill needed — both reviews and
the later rulings agree on which side is right).

### VF-19 [MEDIUM, spec] Grouped spec contradictions (B-only grouping, validated textually)
- **Oldest anchor:** FTQ §1.6 defines `ftq_anchor_idx` as the
  `bb_idx` of the OLDEST queued entry, while §4.8 returns the head's
  row if it has one, else the first row walking forward; if the
  oldest entry's `bb_idx` is `None`, §1.6 implies absent/INVALID and
  §4.8 returns a later row. §1.6 also presents the signal as live
  status while §1.5/§4.8 say it has no consumer.
- **BAC resteer input:** Fetch §3.4 says "BAC's input for one still
  exists and waits for its own deletion (task #116)" and §4.4 retains
  Fetch→BAC latency "only because BAC's input port still exists",
  while §1.7, §3.7 and delta §2.3 say #116 deleted the leg end to
  end on 2026-10-22. Fetch's behaviour (sends nothing) is agreed;
  the BAC-side input's existence is not.
- **State after `clearStates`:** §6.5's reset table gives
  `fetchStatus = Idle`, its activation paragraph says `clearStates`
  "sets `fetchStatus[tid] = Running`", and the §6.1 diagram shows
  Initial → Running via `clearStates`. Verified textually; the
  plausible reading is reset-value-then-activation in one call, but
  the spec never states the order — a grill wording question (G10),
  not a proven functional defect.
- **`txn_id` model:** §2.2 describes `nextTxnId` as a globally
  unique counter, while §1.5/§2.6 state the allocated entry index IS
  the `txn_id` (recycling through the free list), and §6.5 resets
  `nextTxnId` to 0. The spec never states which model is normative
  or how they coexist under SMT (see VF-11/G7).
- **`bb_idx` width:** Fetch types `fd_inst_bb_idx` as
  "`log2(ftq_entries)` bits" while FTQ types the same row as
  `BasicBlockIdxWidth` (8 bits); `ftq_entries` is never defined in
  the Fetch spec, and if it is FTQSize (8), 3 bits cannot hold an
  8-bit row.
- **Cache-line widths:** Fetch §1.5 states the line is not a
  front-end concept, yet `icache_resp_data` is typed `CacheLineWidth`
  and §2.5's decoder interface still takes `dec_bytes_in` at
  `CacheLineWidth × 8` plus a `dec_pc` input, neither reconciled
  with the pointer law that an address is never a decision input.
- **Walk selection vs tick eligibility:** §3.3's `selectThread()`
  requires `Running && hasEnoughData`, while §3.11's eligibility
  list also includes `Idle`, `Squashing`, `TrapPending` and
  `IcacheAccessComplete`. The spec never distinguishes tick
  eligibility from walk selection (see VF-15).

### VF-20 [LOW, spec] A-3 sentinel undefined; delta self-containment overstated
FTQ §1.1, delta §1.1 and delta §2.2 invoke the "A-3 sentinel"
(`pred_target != 0` means "has a terminal"), but none of the three
specs defines A-3, and no section states that PC 0 can never be a
taken target, so the sentinel alone cannot distinguish "no terminal"
from "taken to address 0". `term_kind` already states terminal-ness.
The delta header claims self-containment for its changes, yet
`term_kind`/`term_slot` rest on ADR-0052 D16, the demote law on BPU
v2 §1.8 step 4b, member ownership on BAC §0.2, and several laws on
CONTEXT.md; delta §1.1's `slot_size` row cites bare "§0.2(1)/(2)"
with no file qualifier, although the delta itself has no §0.2.
**Fix:** define or link A-3 (or delete the sentinel, since
`term_kind` subsumes it — grill G1/G10), and restate the two-field
terminal law where the delta introduces the fields.

### VF-21 [LOW, spec] `NoGoodAddr` has no stated entry condition
Fetch §6.2/§6.3 define the state ("translated address outside
physical memory"), its squash exit, and its place in the Inactive
list, but no section states what enters it, and no writer was found
in either Fetch file. Unlike `FtqWait`, it is neither stated as live
nor marked deleted. **Grill G10:** state its provenance or retire it.

### VF-22 [LOW, code comments] Stale docstrings and comments
`ftq_cl.py:get_oldest_bpu_anchor` docstring still asserts the retired
type-0 resteer squash-anchor law against FTQ §4.8 / delta §1.2 (the
function itself matches §4.8; the file header correctly says the role
is retired); FTQCL comments still say "HW encoding: Invalid=0,
Valid=1, Locked=2" (Locked deleted) and refer to a head register that
does not exist; `fetch_cl.py:up_dispatch` Step 7 still says "Pop FTQ
head entry after consuming its fetch target range" while the pop is
at the fill now (D13 ruling 3). Documentation-only, but in a
spec-first project these are the trap `IMPORTANT.md` warns about.
**Fix:** refresh the docstrings to the spec (no grill needed).

### VF-23 [LOW, spec] Deferred-fault attribution underspecified
Fetch §3.9 prose says a deferred fault DynInst carries "no
terminal-ness" (`term_kind` inert, `term_slot` naming no position),
but both fault pseudo-code arms build it with "attribution = this
stage's stamp" / "attribution = AB0's own stamp", and a stamp carries
`term_kind`/`term_slot`. Worse, §3.9 marks the stage used when
parking, so the end-of-cycle fill may replace AB0 before delivery —
the spec never says whether "AB0's stamp" at delivery means the
parked fault's stage or the then-current AB0. Related: the spec says
nothing about a *surfaced* fault DynInst's prediction attach, and the
CL passes the full stamp for surfaced and IALIGN faults, so a fault
DynInst on a taken-exit instruction can carry `pred_taken=True` with
`pred_target`; whether Decode exempts fault DynInsts from its
control-miss check was not checked (Decode outside this scope).
**Grill G10:** define the parked-fault attribution rule and the
surfaced-fault attach rule.

### VF-24 [LOW, grouped] Pop Invalid, E|V precedence, rearm ordering, dead controls, query timing, and other small gaps
- **Pop in Invalid:** FTQ §5.4 says Blocked, §5.2 T5 says counted
  dropped, §4.3 makes a head an assertion; the CL has no status gate,
  so a pop against an Invalid thread holding entries frees the head.
  Spec says Invalid is fixture-only, capping live impact.
- **E|V row:** Fetch §2.6 pseudo-code computes shift/fillAB0/fillAB1
  as independent ifs; in the AB0=E, AB1=V row both shift and fillAB0
  fire, which would overwrite the just-shifted target. The CL
  resolves it (`if fill_ab0: shift = False`, row commented
  unreachable since every clear forces both stages E). The spec
  should state the precedence.
- **Rearm ordering:** Fetch §3.10 pseudo-code has no blocked-port
  arm; the CL puts `pt_icache_req_blocked` first and returns without
  consuming the re-arm. The CL order is safer; the spec should state
  it.
- **Dead controls:** `_pending_predicted_branch` is never set to True
  anywhere in `pymtl3/` (setter has no caller); taken-terminal
  termination is actually the next iteration's
  `granule > term_slot` test. `_request_next_ft`'s
  `pt_icache_req_valid` veto is vacuous; the real single-port guard
  is `pt_icache_req_blocked` plus the assert in
  `_process_per_thread_resp`. StorageManager's v1 anchor helper
  (`find_oldest_bpu_anchor`, not wired by FTQ) repeats the deleted
  inheritance rule — a trap for a future caller.
- **Query timing:** FTQ §4.9 says queries are "all combinational
  (0-cycle)", but the CL reads committed `_state_*` (one cycle after
  `up_ftq_sm` computes `_next_*`); FTQ §9.2 tolerates a one-cycle
  delay for `ftq_full` visibility, so this is wording, not a proven
  functional gap.
- **Other small gaps (all validated textually):** pop-name mismatch
  counts only if `pop_name != 0` (guard unstated in FTQ §1.3); FTQ
  §5.3's priority table omits pop + peek-advance in one cycle (CL
  suppresses the advance when the pop re-seated the cursor) and
  regular-insert vs `bac_to_ftq`-insert order (CL processes regular
  first); a pending FTQ `invalidate` applied only when the
  squash/reset bit is clear is not cleared in that case, so it
  applies next cycle after the squash restored Valid (fixture-only,
  no live caller); global reset does not reset
  `ftq_term_taken_no_target` (diagnostic only); drain status is
  computed but not transmitted when Decode selects no thread (Decode
  also has the `get_fd_tid_not_empty` query, limiting impact);
  Fetch §3.8 live priorities run 1, 2, 3, 3a, 4, 5, 6, 8 with 7
  struck through (renumbering is cosmetic); peek port naming/types
  differ across specs (`ftq_peek_entry`/`FetchTarget` vs
  `ftq_peek_peek`/`FTQHeadEntry`, no stated equivalence); Fetch
  §3.13's `isDrained` parenthetical is redundant and its
  `icacheLinkedBuf` all-Free requirement conflicts with Discarded
  entries legitimately awaiting responses, and its caller is
  unstated; a faulted head response does not set
  `IcacheAccessComplete` in the CL (status-reporting divergence, no
  walk impact found); deferred-fault delivery sets the seal but not
  `TrapPending` in the CL (seal alone blocks assembly; reconcile the
  divergence); delta §1.1's "Fetch needs no `FT_SIZE`" claim is
  overstated (Fetch still aligns/requests/sizes by `FT_SIZE`); Fetch
  §2.6's "Squash is the ONLY path that destroys these entries"
  overstates the ledger law unless "destroys" means whole-chain
  invalidation, a distinction never defined; FTQ §5.4 cursor in
  Invalid is "n/a" while §3.4/§5.1 allow entries in Invalid awaiting
  squash.

---

## 3. Open question (not a validated defect)

### VQ-01 Mid-window straddle successor — reachability unknown
Fetch §3.3's straddle rule requires only "AB1 valid and AB1's first
granule IS this instruction's key"; the CL's `_complete_straddle`
additionally requires a window-aligned successor and reads the tail
always from AB1 offset 0, so a mid-window successor is waited on with
no exit except squash. Whether BAC's FT generation can present a
mid-window straddle successor could not be determined from the
FTQ/Fetch scope alone — it needs the BAC FT-formation law. The spec
must either rule the shape out or define the offset read and seat it
requires. This is a grill question (G10), not a proven defect, and
must not be counted as a 25th validated finding.

---

## 4. Grill queue — spec-related decisions to resolve (one at a time)

Spec-primary decisions (grill first, in this order, with a
recommended answer on each; decisions already ruled are marked
DECIDED below and in the grilling session):

- **G1 — `term_slot` sentinel (VF-03): DECIDED 2026-10-29 — delete
  the `-1` sentinel, keep `term_slot` at 4 bits.** No-boundary is
  carried by `term_kind=NO_TERMINAL` (with an inert slot); the CL's
  `-1` defaults and `>= 0` guards are to be retired with the
  sentinel when the spec/CL edits are made. Widening to 5 bits was
  rejected. Apply-pass refinement CONFIRMED 2026-10-30: the
  applied wording gates on the pairing (NO_TERMINAL + inert
  slot selects no exit; a terminal-less FT, whose term_slot
  is the window's last granule, is distinguished and does
  select a window-edge exit), not on a bare term_kind gate.
- **G2 — Delta deleted mechanisms (VF-08): DECIDED 2026-10-29 —
  retire/mark DELETED.** The user authorised updating the delta spec
  to match the implementation on this point. Delta §1.3
  (`clear_head_history`), §1.4 (head re-push), §1.5's post-insert
  mutation exception, and §4's head-register/read-head timing were
  marked DELETED in the delta spec (working-tree edit, not committed);
  the CL already implements the replacement law (peek presentation,
  immutable entries, no head register or push).
- **G3 — `is_exit` form (VF-09): DECIDED 2026-10-29 —
  positional** (`key_slot >= term_slot`, matches CL and BAC §0.2
  ownership law). The address form
  (`pc + inst_size >= end_pc`) in delta §5.2 was rejected; the
  §5.2 spec rewrite to the positional form is a separate edit step
  and has not been made yet. Note for that edit (from G1): the
  positional form's current `term_slot >= 0` guard will need to
  become a `term_kind` gate when the G1 sentinel deletion is edited
  in.
- **G4 — FTQ §3.1 table (VF-05): DECIDED 2026-10-29 — delete
  the table.** Re-cutting to the exclusive-end / positional law was
  rejected (under D16 assembly never tests an address against a
  range; a re-cut table would restate laws that already live in
  FTQ §4.8a and delta §2.1). The FTQ §3.1 deletion edit itself is a
  separate step and has not been made yet.
- **G5 — Drain stall (VF-06): DECIDED 2026-10-29 — mark DELETED
  in the spec.** Restoring the mechanism in the CL was rejected
  (no bus writer ever existed; CL removed it 2026-10-01). The
  DELETED-marking edit itself (including narrowing the §3.13
  `isDrained()` checklist to what the CL implements) is a separate
  step and has not been made yet.
- **G6 — Squash-flush record (VF-07): DECIDED 2026-10-29 —
  function statement + getter interface.** Documenting BPU's
  direct state access as the interface was rejected. The statement
  (trigger, payload, width, consumer, skip rule) and the CL getter
  replacing BPU's direct `_state_sq_flush_bits/_seq` read are
  separate edit steps and have not been made yet.
- **G7 — SMT scope (VF-11/VF-12/VF-19 txn_id): DECIDED
  2026-10-29 — declare single-thread in status.md, multi-thread
  as a TODO, specs stay multithread.** The validated scope is
  `MaxThreads = 1` (recorded as an OPEN TODO in
  `docs/status.md`, Open Issues), multi-thread support is an open
  item (response tid guard, per-thread pop buffering or explicit
  pop arbitration, shared-depth quota, global `nextTxnId` vs
  per-thread index) — but the FTQ/Fetch specs are NOT rewritten
  to single-thread-only; they stay multithread.
- **G8 — Second FTQ insert port (VF-10): DECIDED 2026-10-30 —
  document as test-only, with an arbiter + refused-insert
  behaviour.** Dropping the port was rejected. Evidence for the
  ruling (verified 2026-10-30): plain `insert` has 133 test call
  sites (132 across 5 FTQ test files + 1 BPU test site) and no
  non-test caller; `bac_to_ftq` is called directly in tests only
  twice. The test-only documentation edit (arbiter priority when
  both ports fire, refused-insert behaviour instead of a silent
  drop) is a separate step and has not been made yet.
- **G9 — HW staging and budgets (VF-13/VF-14): DECIDED
  2026-10-30 — state the staging + latency×throughput
  budgets.** Explicitly accepting the frequency / miss-latency
  cost was rejected. The staging statement (registered-peek / SM
  head-register with a one-cycle handshake credit, not a cached
  Fetch head view — D13) and the budgets (FIFO-head-only fill,
  anchor walks) are separate edit steps and have not been made
  yet.
- **G10 — Remaining spec wordings (VF-15/VF-19/VF-21/VF-23/VF-24):**
  `hasEnoughData` gate vs two-phase reality; seqnum assignment point
  + reset value (0 vs 1) and `fd_inst_fetch_tick` population;
  `NoGoodAddr` provenance vs retirement; parked-fault and
  surfaced-fault attribution rules; `clearStates` order (reset Idle
  then activation Running in one call?); oldest-anchor definition
  (§1.6 vs §4.8) and whether `ftq_anchor_idx` stays as a no-consumer
  signal; `bb_idx` width (8-bit `BasicBlockIdxWidth` vs
  `log2(ftq_entries)`); cache-line width typings; tick-vs-walk
  eligibility distinction; E|V precedence; rearm ordering; VQ-01
  mid-window straddle ruling. Recommended defaults are in the
  grilling session; none of these changes a law by itself except
  VQ-01 and the seqnum/tick values, which are flagged as such when
  grilled.
- **G10 procedure — DECIDED 2026-10-30: grill the sub-items one
  by one** (batch adoption of the recommended defaults rejected).
  G10a (`hasEnoughData` gate / tick-vs-walk eligibility):
  DECIDED 2026-10-30 — align spec to CL: drop the gate, data
  sufficiency enforced by the walk's self-guards, §3.11 stated
  as tick eligibility vs §3.3 walk selection. The spec edit has
  not been made yet. G10b (seqnum point + reset value,
  `fd_inst_fetch_tick`): DECIDED 2026-10-30 — align spec to CL:
  seqnum assigned at drain, counter starting at 1 (fixing the
  §6.5 reset table and the "per spec" comment), `fd_inst_fetch_tick`
  carried at 0 / unpopulated. The spec edit has not been made
  yet. G10c (`NoGoodAddr` provenance): DECIDED 2026-10-30 —
  retire it, mark DELETED in the spec (like `FtqWait`);
  stating a provenance for an unreachable state was rejected.
  The spec edit, and the separate code cleanup of the enum
  value / `_is_valid_paddr` hook, have not been made yet. Next
  sub-item G10d: parked- vs surfaced-fault attribution.
  G10d: DECIDED 2026-10-30 — align spec to
  CL: parked fault takes the delivery-time AB0's stamp with
  terminal-ness forced inert; surfaced fault takes the full
  latched stage stamp. Whether Decode exempts fault DynInsts
  from its control-miss check is NOT decided here (Decode
  outside scope, unchecked). The spec edit has not been made
  yet. G10e (`clearStates` order): DECIDED 2026-10-30 — split
  the acts: `reset_stage` gives `Idle`, `clear_states` is a
  partial reset leaving status untouched, `Running` is a
  separate transition (cursor presentation / tick Priority 8).
  The one-call reset-then-activation reading was rejected. The
  spec edit has not been made yet. G10f (oldest-anchor
  definition / `ftq_anchor_idx`): DECIDED 2026-10-30 — delete
  the signal and port entirely (spec + CL callee + FTQ tests);
  keeping it as a no-consumer query was rejected. Verified
  before the ruling: no model caller — unwired CalleeIfcCL
  only, no BAC caller, cascade fails rather than falling back
  to oldest. The deletion itself has not been made yet. Next
  sub-item G10g: `bb_idx` width — awaiting a ruling. G10g:
  DECIDED 2026-10-30 — 8-bit `BasicBlockIdxWidth` everywhere,
  delete the `log2(ftq_entries)` formula; resizing to
  `log2(ftq_entries)` was rejected (3 bits cannot address the
  32-row BPU arena, and `bb_idx` is a BPU row, not an FTQ slot).
  The spec edit has not been made yet. Next sub-item G10h:
  cache-line width typings — awaiting a ruling. G10h:
  DECIDED 2026-10-30 — restate in window terms: the
  `icache_resp_data` wire stays line-wide, Fetch's usable
  value is the window extracted by shift-and-mask, and the
  decoder interface takes `FT_SIZE` window bytes from the AB
  stages with pointer/granule selection, `dec_pc` deleted;
  keeping the line-based decoder interface was rejected.
  Verified before the ruling: no CL code change — the CL
  already carries a full line (`_uLine`) and predecode is
  internal to `per_thread_fetch_cl.py` reading stage windows,
  with no `dec_bytes_in`/`dec_pc` port at all. The spec edit
  has not been made yet. G10i (`txn_id` model): DECIDED
  2026-10-30 — index-is-`txn_id` is normative; delete
  `nextTxnId` from the spec tables, keep
  no-free-while-outstanding; the global counter was rejected.
  Verified before the ruling: CL allocate returns the slot
  index and stores `txn_id = idx`, while the counter fields
  are never incremented (reset and latched only, called
  unused). The spec edit has not been made yet, and the dead
  counter fields are a separate CL cleanup. Next sub-item
  G10j: `E|V` precedence — awaiting a ruling. G10j:
  DECIDED 2026-10-30 — align spec to CL: `if fillAB0`
  then `shift = False`, the `E|V` row is fill only;
  changing the CL to shift-then-fill was rejected (it would
  drop AB1's already-popped target). The spec edit has not
  been made yet. G10k (rearm ordering): DECIDED 2026-10-30
  — align spec to CL: the blocked-port veto comes first, a
  blocked cycle changes no state; changing the CL to the
  spec's fifth-position veto was rejected. The spec edit has
  not been made yet. G10l (pop in Invalid): DECIDED
  2026-10-30 — align spec to CL: pop has no status gate,
  pops the head even in Invalid; gating the CL pop on status
  was rejected (it would break the D13 unconditional-pop
  law). The spec edit has not been made yet. Next sub-item
  G10m: dead controls — awaiting a ruling. G10m:
  DECIDED 2026-10-30 — delete all three dead controls
  (predicted_branch flag/setter/getter/walk check, the
  vacuous `pt_icache_req_valid` veto, SM
  `find_oldest_bpu_anchor`) as cleanup; keeping them
  documented as unused was rejected. The cleanup itself has
  not been made yet. G10n (query timing): DECIDED
  2026-10-30 — restate §4.9 as combinational reads of
  committed state, one cycle behind pending updates; making
  CL queries read pending `_next_` state was rejected.
  Verified before the ruling: no CL effect — spec wording
  only, BAC's gate timing unchanged, internal FTQ counting
  unaffected, and this does not touch V-01. The spec edit
  has not been made yet. G10o (BAC resteer input):
  DECIDED 2026-10-30 — delete the stale §3.4 sentence and
  §4.4 retained latency: the port is gone; keeping them as
  superseded history was rejected. Verified before the
  ruling: §1.7 records #116 deleting BAC's input, buffer,
  tick leg and ack, and the CL agrees (`frontend_cl.py:186`,
  `fetch_cl.py:463`, no port or consumer in the model). The
  spec edit has not been made yet. G10p (SMT policies):
  DECIDED 2026-10-30 — declare RoundRobin-only as
  implemented, fixed list order, one turn per thread per
  cycle, no cross-cycle rotation; `IQCount`/`LSQCount` are
  future policies; implementing them plus true rotation in
  the CL was rejected (multi-thread work, G7 scope). The
  spec edit has not been made yet. G10q (remaining VF-24
  wording tail): DECIDED 2026-10-30 — adopt the whole tail
  as CL-aligned spec corrections, diff-check at apply, with
  any item that turns out to need a CL behaviour change
  split out instead; grilling the tail one by one was
  rejected. The spec edits have not been made yet. Final
  grill item VQ-01: mid-window straddle — awaiting a
  ruling. VQ-01: DECIDED 2026-10-30 — mid-window straddle
  unreachable in the composed machine; keep the
  `_complete_straddle` base check as a defensive guard;
  generalizing to mid-window successors was rejected.
  Grounded in BAC §3.3: an FT ends only at a taken
  terminal (`l2b+2`, successor is the target, not a
  straddle partner) or at the window edge (successor
  starts at a window boundary, base == key); the straddle
  fires only at `granule == term_slot` with size 4, and
  for a taken FT the walk steps over the terminal's key
  granule and never starts an instruction there — which
  also closes the degenerate `pred_target == end_pc`
  case. The spec edit stating this law has not been made
  yet. With VQ-01, the grill is complete: G1–G10
  (G10a–G10q) and VQ-01 are all decided.

Code-primary fixes that need no grill decision (both reviews agree,
spec already states the law): VF-01 (seal + `TrapPending`), VF-02
(`>` not `>=`), VF-15's tick/seqnum population once G10 fixes the
intended values, VF-22 (docstring refresh), VF-24's dead-control
cleanup. These are listed here so the grill does not re-litigate
them; they still need the user's go-ahead before any code is edited,
per the project's gates.

## 5. Recommended actions (priority order, after grilling)

1. VF-01, VF-02 (code fixes; no grill decision needed beyond G10
   values where noted).
2. G1–G6 spec rulings, then the corresponding spec edits
   (`term_slot`, delta retirement, `is_exit`, §3.1 table, drain
   stall, squash-flush statement).
3. G7–G8 (SMT scope, insert port) — these bound the remaining code
   work; do not implement SMT guards until G7 is ruled.
4. G9 budgets + G10 wordings, then VF-16/VF-17/VF-18/VF-22/VF-24
   sweep (renumbering, stale tables, D9.3 correction, docstrings).
5. VQ-01 ruling (BAC FT-formation law) — only after G3, since the
   positional `is_exit` law frames what a mid-window successor
   would mean.

*Validated consolidation of reviews A and B against spec, ADR and CL
sources as listed above; findings both reviews agree on are marked as
such, B-only and A-partial findings are marked, refinements and the
one downgrade are stated explicitly rather than silently merged.*

## 6. Post-apply follow-ups (flagged by the 2026-10-30 apply pass)

- **U1 — G5 drain-stall leftovers: DECIDED 2026-10-30 — strike
  all remaining live drain-stall references as DELETED.**
  Scope: the `stalls_drain[tid]` interface row and the
  `stalls[tid].drain` state row, the §4.2 Phase 1 "Process drain
  stall" step, the §6.1 diagram drain arms, and the §6.1 rows
  saying a drain stall parks a thread in `Idle`; §3.13 remains
  the single record of the deletion. Keeping them as history
  in the state machine was rejected. Grounded in the CL: the
  drain flag and the `pt_stalls_drain` gate were removed
  2026-10-01 and `StallFlags` carries only `decode`. The edit
  itself has not been made yet.
- **U2 — Fetch §6.5 pointer row: DECIDED 2026-10-30 — split
  the row.** `doSquash` un-seats the pointer; `clear_states`
  leaves it untouched, with the note that the next fill
  re-seats it on the new target's first granule. Keeping one
  un-seated value for both was rejected. Grounded in the CL:
  `clear_states` (`per_thread_fetch_cl.py:3298`) states the
  pointer is not part of the partial reset — only
  `do_squash` and the reset un-seat it. The edit itself has
  not been made yet.
- **U3 — FTQ §5.1 vs §5.4: DECIDED 2026-10-30 — clarify
  the §5.1 column as the `head_ready` view.** The column
  states whether `ftq_head_ready`/`readHead` present a head
  (no in Invalid); the cursor peek is a separate view that
  remains OK in Invalid (§5.4). Rewriting §5.1 to say the
  head is peekable in Invalid was rejected — true of the
  cursor, false of `head_ready`. Grounded in the CL:
  `ftq_peek_peek_method` (`ftq_cl.py:664`) has `rdy` always
  true and no status check. The edit itself has not been
  made yet. With U3, all three post-apply follow-ups are
  decided. U1–U3 edits APPLIED 2026-10-30 (working tree,
  uncommitted, diff check clean): Fetch spec +23 lines,
  FTQ spec +5 lines over the apply pass; whole tree now
  385 insertions / 294 deletions across the same 5 files.
  Remaining drain-stall mentions in the Fetch spec are
  DELETED markings or the §3.13 historical record only.

# BAC v2 — Consolidated Independent Review: Spec + CL Conformance

**Date:** 2026-10-28 · **Reviewer:** main agent (single-pass, no sub-agents)
**Scope:** `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` (834 ln) vs
`pymtl3/o3/bac_v2_cl.py` (1673 ln), with the interface files, the FTQ CL
surface, the BPU v2 companion spec and the ADRs the spec names (0047/0048/
0049/0051/0052/0054) consulted only where the BAC spec defers to them.

**Independence:** no other reviewer's report was read. `docs/reviews/` was
listed for naming convention only; `review_2026-09-19-*` and
`review_2026-09-24-*` (the prior BAC/BPU reviews) and all other reports were
deliberately not opened. Every finding below is derived from the spec text,
the model source, the block tests and the named ADRs directly.

**Out of scope (per task):** L2 **TAGE** implementation. It is expected
absent: `params.py` `CPredL2Type = "gshare"` with `"TAGE" -> phase 2B
(raises)`, and the TAGE spec (BPU §1.6.2a) was written 2026-10-28 with the
implementation planned under #138. No finding below counts its absence
against the BAC spec or the CL model.

**Evidence base:** BACV2 block suite run this session — **99 passed**;
`test_spec_last2byte_keying.py` — **21 passed** (see A-6: passing, but with a
verified blind spot). Findings cite spec §, and code file:line.

---

## 0. Verdict on the four questions

| Question | Verdict |
|---|---|
| Spec consistent? | **Mostly — 2 HIGH contradictions remain.** The type-1 squash-anchor carrier (A-1) and the `P2 && !P1` guard (A-2) are normative statements that contradict both the rest of the spec and the shipped model; A-2 if implemented as written strands rows. Several smaller stale statements (A-3, A-7). |
| Spec clear / self-contained? | **Clear in the large, not self-contained.** The self-containment claim (header) fails for BAC's *own* surfaces: the serialize-after BTB flush pair has no statement in the spec at all (A-4), and `resolve_req`, `ftq_bb_idx_covering`, the transport edges and marks ①/② live only in ADRs / BPU v2 / the delta spec. Deferring *BPU-internal* rules to the named companion is fine; deferring BAC's own ports is not. |
| Spec logically coherent & functionally correct? | **Yes at the core.** Last-2-byte keying, the catch-up release law, the anchor law, the reject protocol and the one-squash-per-cycle budget are mutually coherent and were each traced into the model. Two design-law gaps: the squash-merge "superset" property is asserted, never enforced (A-11), and `update_req` backpressure has no rule anywhere (C-2). |
| Hardware friendly? | **Yes in shape, understated in budget.** One window read + parallel counter reads + terminal select per P1, ≤1 FT/cycle, no unbounded loops. But §4.1's "≤8 batch counter reads" contradicts the 16-member cap (B-1), and two associative queries (FTQ covering-PC range compare; hist reachability) carry no HW-form/cost statement (B-2). |
| CL matches spec? | **The CL matches the design intent and every tested behavior; where they differ the CL is ahead of the spec text.** The divergences are exactly the stale spec statements (A-1, A-2, A-5) plus dormant gaps (`bc_is_call` stub C-3, unchecked `update_req` rdy C-2, `clearStates` vs `pending_squash` A-7). The spec is *missing function statements* in the A-4 places; the model is not missing functions there. |

Severity: **HIGH** = an implementer following the normative text builds a
functional bug, or two normative statements contradict each other.
**MEDIUM** = missing normative statement or spec/CL divergence with real but
latent impact. **LOW** = staleness, comment/narrative defects, clarity.

---

## A. Spec: consistency, clarity, self-containment, coherence

### A-1 (HIGH) — The type-1 squash anchor carrier: tables name the wrong signal

- BAC §1.5 table: `bc_commit_bb_idx[tid]` — *"Retiring branch's BB row idx —
  walks/updates (§3.6) **and anchors type-1 squash**"*.
- BPU v2 §1.4 repeats it: *"type 1 (mispredict): the mispredicting branch's
  own row, **from `bc_commit_bb_idx`** — the ROB head's row latched when the
  squash was set."*
- But BAC §1.4 prose says the two surviving squash sources are *"Commit's
  **`bc_bb_idx`** latch and Decode's `dec_bpu_bb_idx`"* — and that is what the
  model implements: the P1 anchor reads `tick_req.bc_bb_idx[tid]`
  (`bac_v2_cl.py:913/917`), while `bc_commit_bb_idx` is only the P2 walk
  signal (`bac_v2_cl.py:876-883`). The two are *different fields with
  different producers* (`interfaces/bac_ctrl_ifc.py:41-46`;
  `commit_cl.py:1063/1141/1576/1650` set `bc_bb_idx` at the causing
  instruction, `o3_control_cl.py:412` forwards both).

The model comments record that anchoring the corrective on the walk signal
was a **measured defect** (F-73: the walk row sat near the list tail while Z's
row was older, `hist_squash_to` freed ~nothing and stranded every flushed
row). The tables were never updated. A reader implementing from §1.5 / BPU
§1.4 rebuilds the defect.

**Fix:** split the §1.5 row into `bc_bb_idx` (squash anchor, both types — the
"causing instruction's row" latch) and `bc_commit_bb_idx` (P2 walk only);
fix BPU §1.4's type-1 bullet the same way.

### A-2 (HIGH) — §3.2 chain `P2 ... && !P1` contradicts itself, the model, and soundness

§3.2's chain writes `P2  bc_commit_bb_idx valid && !P1: update_req(bb_idx)
(non-exclusive; falls through)` — the guard `!P1` and the parenthetical
contradict each other. The model resolves it in favor of "fires through P1":
P2 is ordered **above** P1 (`bac_v2_cl.py:835-883`) and a commit on a
squash cycle still reaches the BPU, pinned by
`TestBACV2CommitEventSurvivesCommitSquash` (`test_bac_v2_cl.py:1841`).

The implementation is right and the guard is wrong-if-implemented: under BPU
§3.3's catch-up release rule a row frees only when a **later** commit names a
different row ("stops AT L — that row is still under commit"). A mispredicting
branch Z commits *on its own squash cycle*; suppressing that event with `!P1`
would strand Z's row (and, one row per mispredict, pin the arena). The §3.2
block also says the resolve is checked first "above every leg that can
truncate a row" — the model's order (resolve → P2 → P1 → P3a) satisfies this.

**Fix:** delete `&& !P1` from the chain; state the executed order once
(resolve, P2 walk, P1, P3a, P6, P7, P9, P10 — with P8 and the retry leg ahead
of the chain, see A-10).

### A-3 (MEDIUM) — §1.2 `ftq_squash(tid)`: "flush ≥ `squash_pc`'s FT" is stale

The interface takes **no pc**; the FTQ implements it as a **full per-tid
clear** (`ftq_cl.py:509-519` → `sm_clear(tid)`, `ftq_cl.py:899-916`), and
BAC §1.5's own anchor contract says *"the ROB is discarded from the head AND
the whole FTQ"*. The partial-flush phrasing is the only statement of a range
flush and would mislead an RTL implementer into building one. Note also that
BAC calls `ftq_squash`/`ftq_reset_state` without consulting `rdy()`; benign
today (the pending bit is idempotent) but it is the same protocol pattern
R9 polices elsewhere.

### A-4 (MEDIUM) — Missing function statements: live BAC surfaces named nowhere in the spec

The header claims self-containment ("all rules it depends on are stated
here (or in the companion BPU v2 spec it names)"). For BAC's own ports that
claim fails:

| Surface | Where it actually lives | Spec status |
|---|---|---|
| `bc_serialize_after_squash` input + `btb_flush_req` output + the one-pulse-at-`_squash` law (global L1+L2 flush) | **ADR-0054 only** (+ `bac_v2_cl.py:603-615`, `test_bac_v2_btb_flush.py`) | **zero mentions in the BAC spec** (verified by grep) |
| `resolve_req` + `BranchResolve` fields | ADR-0048; BPU §1.7/§3.8 | in §3.2's note and §8's delta table, but in **no interface table** (§1.5/§1.6) |
| `ftq_bb_idx_covering` (type-0 decode anchor rung 2) | §1.3 prose ("the `bb_idx` of the FTQ entry covering the correcting branch") | named in **no port list**; §1.2's "not present" list doesn't cover it |
| `bpu_void_inflight` / `bpu_notify_ftq_full` / `bpu_retry_pending` / `finalized_record` | BPU §1.8 (message shapes + pull-order rationale) | §4.6 states the *mechanisms* but no BAC-side port statement |

Deferring BPU-internal rules to the companion is fine; a BAC port with no
BAC-side statement is a hole — a reader wiring the block cannot find its own
surface in its own spec.

**Fix:** add these to §1.5/§1.6/§1.7 (or a §1.8 "auxiliary control edges"
table) with one line of law + pointer each.

### A-5 (MEDIUM) — §1.7 `updatepc` is a phantom port; the real reload path is unspecified

§1.7 lists `updatepc` (thread start/commit pc reload) among v2's ports. No
such port exists in v2 (`bac_v2_cl.py`) or in the v1 surface the section
audits. The real mechanisms are the plain accessor `clear_states(tid,
committed_pc)` (`bac_v2_cl.py:1358`) — called only by block tests, never by
the composed core (`frontend_cl.py` wires only `tick_req_ifc` and the FTQ/Fetch
edges) — and the bus field `bc_committed_pc`
(`bac_ctrl_ifc.py:79`, filled `frontend_cl.py:240`), which **no code reads**.
Either specify the mechanism that exists (and whether composed runs ever
reload), or delete the row; a listed-but-absent port is the same defect class
§1.4 spends three paragraphs deleting.

### A-6 (MEDIUM) — §4.2's attach formula is the superseded START form, and the doc-guard misses it

BAC §4.2 (N+2 Fetch attach): `slot = (pc−window_base)>>1` — the instruction's
**start**. The delta spec's same row (§3 / N+2) says
`slot=(pc+inst_size−2−window_base)>>1 (key slot, §2.1)`, and §0.2(1)/(4) key
`ftq_slots_valid` on the **last-2-byte** slot. For every 32-bit instruction
the two differ by one granule — the exact class ADR-0051's governance clause
("any change to ... the Fetch/Decode carry that follows from them requires the
user's audit") exists for. The row is also stale in its field set
(`{pred, size, bb_idx}` predates D16's `{bb_idx, is_member}` + mark ①).

The guard `test_spec_last2byte_keying.py` (21 passed) does not catch it: its
FORBIDDEN phrase is the **spaced** form `(PC - WINDOW_BASE) >> 1`, and
`_norm()` collapses whitespace runs but does not remove spaces — the file's
unspaced `(pc−window_base)>>1` normalizes to `SLOT = (PC-WINDOW-BASE)>>1`,
which does not contain the pattern. **Verified programmatically this
session.** The blind spot is one regex away.

**Fix:** rewrite §4.2's row in key form (e.g. `slot = (key(pc,sz) −
window_base) >> 1`); harden `_norm` (strip all whitespace, or add the
unspaced variant to FORBIDDEN) and confirm the guard fails on the old text.

### A-7 (LOW-MEDIUM) — Stale state/reset statements (§2.1, §3.5)

- §2.1 lists `stalls_drain[tid]` as per-thread state; §1.5 deletes the drain
  leg ("BAC no longer reads `bc_drain_stall`") and nothing implements it.
- §2.1 lists `_num_taken` as a budget; the model keeps a **dead** local
  (`bac_v2_cl.py:1392`, assigned 0, never read) and nothing enforces
  `maxTakenPredPerCycle` — safe only because 1 FT/cycle ⇒ ≤1 taken terminal,
  i.e. structurally. Say so, or delete the row.
- §3.5 "`bacStatus ← Running; bacPC ← committed_pc; ack/pending cleared`"
  references deleted v1 state (`_next_resteer_ack`, `_pending_bac_resteer`)
  and is silent on the v2 register `pending_squash` — which `clear_states`
  does **not** clear (`bac_v2_cl.py:1358-1366`). A pending squash surviving a
  clear would retry against a possibly-dead anchor and fail the run in
  `_anchor_or_fail`. State the intended behavior.

### A-8 (LOW) — §4.4's "commit 2 / decode 1" latency table never says where the extra cycle lives

Both signals ride the same registered `tick_req` bundle and BAC handles them
in the same leg with the same latency (`bac_v2_cl.py:886/995`). The
2-vs-1 difference can only come from the producers' assertion timing; the
table reads as if BAC itself delays the commit arm. One clause ("commit's
signal is asserted one cycle after the event; BAC sees both at N") fixes it.

### A-9 (LOW) — Dangling notation and broken tables

- Marks **①**/**②** used in §1.1 ("Attach derives mark ① from it") and §5.4
  ("Z retires marked ②") are defined only in the delta spec (§236/§307) and
  BPU §2.4/§3.3 — no definition or pointer in BAC.
- §1.6's squash_req row spills across four malformed table rows (lines
  401-405 read as signal rows but are one note). §9's `FT_SIZE` row has a
  stray `| minInstSize |` cell.
- §0's `k_cnt` paragraph is correct (and `_kcnt_of` at
  `bpred_unit_v2_cl.py:1807-1821` implements the key-form guard exactly as
  written) but the "holds only by accident on the start form" sentence
  sequence takes three readings to decode.

### A-10 (LOW) — §3.1's tick pseudocode is not the executed order

The model's `up_tick` runs: P8 (auto-transition) → P0a (squash retry) →
resolve → P2 → P1 → P3a → P6/P7/P9/P10 → deactivate → L2 consume → L2 retry
consume → generation. §3.1 shows only "P1 checkSignals, P2 generate"; P8 is
listed *inside* the §3.2 chain (between P7 and P9) although it is evaluated
before it; the retry leg appears only in §3.2's prose ("the retry runs before
the priority chain"). Case analysis shows the P8 relocation is behaviorally
equivalent under the early-return encoder, but the pseudocode should state the
executed order once (it is the thing implementers copy).

### A-11 (LOW) — The squash-merge "superset" property is a *must* with no enforcement point

§3.2: *"The retained event's anchor must free a superset of what the discarded
event's anchor would free — otherwise dropping the younger event would strand
the rows it was going to free."* The model simply drops/ignores the younger
event (`bac_v2_cl.py:562-564`, and P1/P3a early return via
`_squash_this_cycle`) with no check. The property holds today as a
consequence of program order (an older source names an older-or-equal
anchor), which is worth stating as *why*, or asserting as a *must*.

---

## B. Hardware friendliness

### B-1 (MEDIUM) — §4.1's P1 budget ("≤8 batch counter reads") contradicts the 16-member cap

§4.1: *"window SRAM read, **≤8** batch counter reads, terminal select and
target mux all fit in P1"* (BPU §4.1 says the same). But §9 sets
`cfg_ft_max_branches = 16 = FT_SIZE/minInstSize`, BPU §1.1's `count` is
"≤16 always" with a 16-bit `taken_mask`, and `CPredNumBanks = 16`
(`params.py:233`). The worst case is **16** parallel counter reads, not 8 —
the "≤8" looks like a leftover from an earlier geometry. The one-cycle chain
is the design's critical path: window SRAM read → 16-way filter/slice →
batch read at H₀ → first-taken priority select → RAS/iPred (serialized behind
the select) → target mux → insert fields. The spec asserts it fits but never
balances it; the multi-cycle L1/L2 configuration (ADR-0049, §4.6) exists
precisely because this chain is long. **Fix:** re-derive the P1 budget against
16 members (or state the real cap that makes ≤8 true), and give one sentence
of stage balancing for the one-cycle configuration.

### B-2 (LOW-MEDIUM) — Two associative queries carry no HW form or cost statement

1. `ftq_bb_idx_covering(tid, pc)` — "the FTQ entry covering pc" is an
   **8-entry range compare** (`start_pc ≤ pc < end_pc`, `ftq_cl.py:601-639`):
   a small CAM. CL walks it serially; fine in HW, but the spec never names the
   port (A-4), let alone its cost.
2. `hist_is_reachable(tid, row)` — runs on **every resolve and every squash
   anchor** (`bac_v2_cl.py:444`, via `_anchor_or_fail`). The CL walks a list.
   The spec's age-order claim (§0.1) makes the HW form an O(1) head/tail range
   check *if* the hist pool is an ordered ring — which should be said. If an
   implementer instead tags a 192-row arena to answer "reachable", that is a
   large CAM for a validation path.

**Fix:** one line each: the query, its HW form (range check vs walk vs CAM),
and its evaluated frequency.

### B-3 (LOW) — The `hist_full` reject is not side-effect-free at the BAC/BTB boundary

BPU §1.1: reject is *"side-effect-free: nothing allocated, no lookup, no push,
**no BTB/RAS touch**"*. But §3.3's normative order reads the window **before**
`predict_ft`, and the window read carries a buffered MRU promotion (BPU §1.2).
The model's own comment treats this as material: on the `ready`-hold path it
holds *before* the window read because *"a 'held' cycle that still touches
replacement state is not held"* (`bac_v2_cl.py:1158-1161`) — yet the reject
path reads the window and then rejects. The retry re-reads the same window,
so the practical effect is ~idempotent, but "retry identical call / no
lookup" (§4.5) is not literally true. Either discard the MRU promotion on
reject, or restate the law ("predict is side-effect-free; the window read's
MRU promotion is not").

### B-4 (LOW) — The serialize-after BTB flush pulse may be silently dropped

`squash` pulses only `if serialize_after_tick[tid] and s.btb_flush_req.rdy()`
(`bac_v2_cl.py:614`); when `rdy()` is False the pulse is **dropped**, no
retry — the pattern R9 forbids for `squash_req`. It is defensible (the flush
is global and one buffered flush covers consecutive redirects; MaxThreads=1),
but the idempotence reasoning lives only in a code comment. State the law
("the pulse is idempotent; a not-rdy drop is safe because …") or retry it.

### B-5 (INFO) — Throughput/latency shape is sound

1 FT/cycle × 32 B covers the full 8-wide dispatch (FT_SIZE derived
`next_pow2(MaxWidth*4)`); the straddle cost is +1 FTQ entry +1 predict +1 row
read and is measured (`straddle_emitted` 624/322/55 vs `straddle_waited`
24/21/34, §0.2(7)); reject costs ≥1 cycle; the multi-cycle configuration keeps
the front full via `lookaheadPC` and turns §4.2's 2-cycle enqueue-to-
consumption into a floor. The commit-redirect 2-cycle path holds `Squashing`
so no FT forms through an un-issued redirect. No throughput hole attributable
to BAC; the front-end-slack measurements in `status.md` support this.

---

## C. Functional correctness of the design

**What survives scrutiny (traced spec → code):** the last-2-byte convention is
applied uniformly in the model — `end_pc = key + 2` with no size term
(`bac_v2_cl.py:1273`), the absolute bitmap from `rec.offset`
(`_slots_bitmap`, :113-132), the A-1 key filter with equality kept as a real
member (:1205-1213), `k_cnt` derived at the key with the window guard
(`bpred_unit_v2_cl.py:1807`); the catch-up release law + assertion A/B are
sound given "every commit carries its own row"; the anchor law (fail-loud, no
fallback) closes the measured strand defect; the reject protocol avoids the
fall-through-poison deadlock; `issued_tick` is an explicit per-tick budget
exactly as §3.2 demands (not slot occupancy). The straddle attribution ruling
(§0.2(5)-(8)) is coherent and consistently applied.

### C-2 (MEDIUM) — `update_req` backpressure: no rule in the spec, no check in the model

§1.6 gives `update_req` an `rdy` ("train slot free (commit mode) else
always"); BPU §4.3 assumes "update_req buffered"; **nothing states what BAC
does when `rdy()` is False**, and the model just calls it
(`bac_v2_cl.py:876-883`) — no `rdy()` check (unlike `resolve_req`, which
raises, :824-832). The BPU's pending slot is single-entry per tid and
`_buffer_update` **overwrites** it (`bpred_unit_v2_cl.py:3823-3830`,
`_update_rdy` :3965-3969). At most one update per tick meets a per-tick
drain, so no loss is reachable today — but the code comment's claim ("if the
port is back-pressured … the mark is retried next cycle, because the
committing instruction … so the mark fires again") is false on its face: the
commit event is one cycle and `bc_commit_bb_idx` re-arms to `None`
(`bac_v2_cl.py:871-875` says so in the same comment block). A future
multi-retire or drain stall would silently drop a release and pin a row.
**Fix:** check `rdy()` and raise (same law as resolve), or state and assert
the "≤1 update/tick, drained per tick" invariant on both sides.

### C-3 (LOW-MEDIUM) — `bc_is_call` is listed as verbatim payload but is stubbed

§1.5 lists `bc_is_call` among the corrective payload "forwarded verbatim to
`squash_req`". `BcMispredictInst` has no `is_call` field
(`backward_ctrl_ifc.py:84-97`) and the P1 path hardcodes
`bpu_squash_is_call=False` (`bac_v2_cl.py:952`), while the decode path
forwards the real value (:1036). Dormant today — the BTB install is armed by
the resolve event, which carries its own `is_call` (ADR-0048) — but
"forwarded verbatim" is false and a future consumer of the squash payload
would train a mispredicted call as a non-call. **Fix:** drop the field from
the §1.5 table and `BPUSquashReq`, or extend the carrier.

### C-4 (LOW) — The size-domain boundary is normative-by-accident

Commit's `bc_misp_inst_size` is a **raw byte count**; every
`bpu_squash_*`/BTB size field is the **0/1 enum**. The conversion lives in one
helper with a long comment (`_size_bytes_to_enum`, `bac_v2_cl.py:102-110`,
F-45) — the classic "two conventions, one name" hazard this family keeps
getting burned by (BPU §1.2: "the ONLY convention in the v2 model"). The BAC
spec never states the boundary. One line in §1.5 makes it law.

### C-5 (INFO) — L2 TAGE absence is as expected

The multi-cycle transport BAC-side (lookahead, finalize-consume, void, retry,
FTQ-full notification) is implemented and pinned
(`test_bac_v2_finalize_consume.py`); the L2 **direction predictor** (TAGE) is
phase 2B and raises on selection. No BAC-side consequence.

---

## D. CL-vs-spec conformance matrix

| Spec provision | CL | Notes |
|---|---|---|
| §3.3 generation order (entry test → window read → filter → predict → insert → advance → full check) | conforms | `bac_v2_cl.py:1097-1324`; pinned (`test_window_read_precedes_the_predict_call`, `test_insert_precedes_the_ftqfull_latch`, `test_bacpc_is_advanced_only_after_the_insert`) |
| §3.3 end laws (terminal `key+2`; edge FT `wbase+FT_SIZE`), A-2 truncation unimplemented at default | conforms | `assert n <= cfg_ft_max_branches` (:1219) per §7 A-2 "do not implement" |
| §1.1 bundle: `ftq_is_branch` = BB-end (A-6), `pred_target=0` sentinel (A-3), `term_slot=(end−wbase)/2−1`, absolute `slots_valid` | conforms | `ftq_ctrl_ifc.py:29-75`; `TermKind` enum matches "2b, NO_TERMINAL/TAKEN" |
| §0.2(5)/A-1 key filter (equality = real member) | conforms | :1205-1213 |
| §3.2 priority chain + §3.2 P2 | **diverges** | model orders P2 above P1 and fires through P1 (A-2) — model right, spec text wrong |
| §3.2 squash-merge, R9 retry-never-drop, explicit `issued_tick` budget, status HOLD while un-issued | conforms | `pending_squash` as register (:251-263, :1409), `_retry_squash`, P8 gate (:1449-1454); pinned (`test_the_status_holds_squashing_until_the_squash_lands`, `test_the_outstanding_squash_survives_many_ticks_of_backpressure`) |
| §1.5 anchor contract / §1.4 anchor law (`_anchor_or_fail`, no fallback) | conforms | :417-448; type-0 commit latch :450-486 ("Fallback: NONE"); pinned (`TestType0AnchorSourcing`, `TestSquashAnchorFreesTheFlushedRows`) |
| type-0 decode anchor cascade (stamped row → FTQ-covering → fail) | impl-defined beyond spec | §1.3 gives the sources, not the order/validity rules; cascade is reasonable and pinned (`test_decode_type0_absent_latch_falls_to_the_ft_covering_the_pc`) — worth stating |
| §4.6 / BPU §1.8 multi-cycle transport | conforms | lookahead/consume/void/retry semantics match the table; `U(up_tick) < U(bpu.up_process)` edge declared (:1643-1644) |
| §3.5 `clearStates` | partial | pending not cleared (A-7) |
| §1.7 `updatepc` | **absent** | A-5 |
| §1.5 `bc_is_call` payload | **stubbed** | C-3 |
| §2.1 `stalls_drain`, `_num_taken` | absent / dead local | A-7 |
| §1.6 `update_req` rdy contract | unchecked | C-2 |
| ADR-0054 serialize-after flush | implemented, spec-silent | A-4 / B-4 |

**CL-comment defects (behavior fine, prose wrong — these mislead exactly the
"later reader" §1.4 warns about):**

1. `_buffer_retry` docstring: *"The redirect is applied IMMEDIATELY, and the
   status does NOT hold"* (`bac_v2_cl.py:555-560`) — the code **does** hold
   (P8 is gated on the empty slot), the spec says the hold is load-bearing,
   and a test pins it. The docstring is stale in the dangerous direction.
2. P1 comment *"…FTQ-oldest as fallback — see `_type0_anchor`"* (:905-906) and
   P3a comment *"else FTQ-oldest"* (:1002) name a rung that was **removed**
   (`_decode_type0_anchor`'s own docstring says so).
3. `_decode_type0_anchor` docstring lists rung "2." twice (:499-503).
4. `ftq_cl.py:543-575` (`get_oldest_bpu_anchor`) still claims *"this IS the
   type-0 resteer's squash anchor (2026-09-23)"* — superseded twice since;
   the BAC spec retired its anchor *role* (§1.2) but the method survives with
   a live-sounding docstring and no caller. A dormant surface with a
   misleading contract — delete it or mark the retirement in place.
5. `ftq_cl.py:601-623` claims a fallback to `get_oldest_bpu_anchor` and
   "end = start + FT_SIZE at BAC §3.3" (stale on both counts).

---

## E. Recommended fix list (priority order)

1. **A-1** — split `bc_bb_idx` / `bc_commit_bb_idx` in BAC §1.5; fix BPU §1.4's type-1 bullet.
2. **A-2** — delete `&& !P1` from §3.2's chain; state the executed tick order (A-10) in the same edit.
3. **A-6** — key-form §4.2 attach row; harden `test_spec_last2byte_keying.py` (`_norm` whitespace stripping) and re-run.
4. **A-4** — add the missing interface statements (serialize-after pair, `resolve_req` + fields, `ftq_bb_idx_covering`, transport edges) to §1.5–§1.7.
5. **B-1** — reconcile "≤8 batch counter reads" with the 16-member cap; state the P1 balance.
6. **C-2** — `update_req` backpressure rule (spec) + `rdy()` check or invariant assert (model).
7. **A-3** — `ftq_squash` = whole-per-tid flush wording.
8. **A-5** — `updatepc` row: specify the real reload mechanism or delete.
9. **A-7 / C-4 / C-3** — stale state rows, `pending_squash` reset law, size-domain boundary clause, `bc_is_call` disposition.
10. **D-comment defects 1–5** — stale docstrings (esp. the "status does NOT hold" one), and the orphaned `get_oldest_bpu_anchor` contract.
11. **B-2 / B-3 / B-4 / A-8 / A-9 / A-11** — HW-form notes for the two queries, the reject/MRU law, the flush-pulse drop law, latency-table origin clause, marks ①/② pointer, merge-superset enforcement.

Nothing above requires a behavioral change to the shipped model except C-2's
guard (defensive) and, if desired, B-4's pulse retry; the rest is spec text
bringing level with a model that is, on every tested behavior, already where
the design intends to be.

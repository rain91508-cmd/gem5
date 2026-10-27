# BAC v2 — Independent Comprehensive Review: Spec + CL Implementation

**Date:** 2026-10-28
**Reviewer scope:** `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` (834 lines, the v2 spec),
`pymtl3/o3/bac_v2_cl.py` (1673 lines), the interface modules it names
(`bac_ctrl_ifc.py`, `ftq_ctrl_ifc.py`, `bpu_predict_ifc_v2.py`, `bpu_btb_ifc_v2.py`,
`bpu_squash_ifc.py`, `bpu_update_ifc.py`, `backward_ctrl_ifc.py`), and — for cross-reference
verification only — the companion `BPredUnit_CL_v2_Block_Spec.md` sections that the BAC spec
cites (§0, §1.1, §1.4, §1.7, §1.8, §2.1, §3.3, §3.4, §3.8, §3.9, §4.1, §4.4).

**Independence statement:** this review read no other reviewer's report under `docs/reviews/`
(no `review_2026-09-19-adr47-v2-bac-bpu-specs.md`, no `review_2026-09-24-v2-bac-bpu-implementation.md`).
`docs/status.md` (the project status board, per the pyo3-debug skill) and the block test suite were used.

**Exclusion:** the L2 direction predictor (cPred-L2 TAGE, BPU v2 §1.6.2a / phase 2B) is not
implemented (`tage_v2_cl.py` does not exist; `O3Params.CPredL2Type = "gshare"`, TAGE raises).
BAC's **multi-cycle transport** (§4.6, `cfg_l2_enable`) IS implemented and is reviewed here;
the L2 answer stage behind it is out of scope per the review brief.

**Evidence run (2026-10-28, this tree):** BACV2 block suite — **99 passed** in 13.5 s
(`venv/bin/python -m pytest pymtl3/o3-block-tests/BACV2/ -q`), including the two classes the
spec itself names as pins (§1.4: `TestType0AnchorSourcing`, `TestSquashAnchorFreesTheFlushedRows`)
and `test_bac_v2_btb_flush.py` (a behavior the spec does not state — see F-02).

---

## 1. Verdict summary

| Axis | Verdict |
|---|---|
| Spec internally consistent | **Mostly — 4 stale/contradicting statements survive (F-01, F-03, F-05, F-14) and 1 contradiction with the companion BPU spec text (F-04).** The core mechanism (last-2-byte keying → row bitmap → derived k_cnt → bb_idx-disagreement release → flush-point anchor) is logically coherent. |
| Spec clear | **Weak in places.** The rules are recoverable but buried: two normative tables are malformed markdown (F-16); deletion archaeology is interleaved with the rules it deletes; the same ruling ("no k_cnt field") is restated six times. |
| Spec self-contained | **Largely yes**, within its stated contract ("all rules … stated here or in the companion BPU v2 spec it names"). Three dependencies escape the contract: the record-ordering law (F-12), `max_releases_per_cycle` (F-17), and the anchor *carrier naming* (F-01). |
| Hardware friendly | **Yes, with one timing-truth caveat.** No CAM anywhere in BAC (verified port by port); all addressing is index/arith; squash buffering is one register slot; the 2-bit FSM is deliberate. The §4.1 "everything fits in P1, one combinational chain" claim is a CL-model functional-equivalence statement, not a timing-closure claim, and its "≤8 batch counter reads" contradicts the 16-granule window read (F-11). |
| Functionally correct (spec mechanism) | **Yes on the arithmetic** — the l2b equalities, both end-laws landing on `term_slot`, straddle slot-0 / `k_cnt=0`, and the equality-case filter were re-derived and check out (§3 below). |
| CL matches spec | **The generation order, squash/retry/budget law, anchor validation, reject protocol, FSM, and the whole §4.6 multi-cycle transport are faithful.** The deviations found are concentrated in the **signal/interface tables** (F-01, F-02, F-06, F-07, F-08, F-09), not the data path. |
| Spec missing function statements | **Yes — one whole shipped mechanism is unstated (serialize-after BTB invalidation, F-02), plus five unlisted ports (F-06) and three unstated laws (F-08/F-09/F-12).** |

Overall: the model is healthy (99/99 green) and the design logic is sound. The spec's problem is
**drift**: it was amended by rulings through 2026-10-26, and the interface chapters — precisely the
chapters a hardware implementer would code from — still carry pre-ruling text in several rows.

---

## 2. Findings

Severity: **HIGH** = a normative statement contradicts the shipped model or another normative
statement, and a reader coding from it would produce wrong behavior. **MED** = misleading,
incomplete, or an unstated load-bearing dependency. **LOW** = stale text, hygiene.

### F-01 (HIGH) — Type-1 squash anchor carrier is mis-named in three normative places

- **Where:** BAC §1.5 `bc_commit_bb_idx` row ("walks/updates (§3.6) **and anchors type-1 squash**");
  BAC §3.2 P1 pseudo-code (`squash_req(type=1, bc_commit_bb_idx, full payload)`);
  BPU v2 §1.4 type-1 line ("from `bc_commit_bb_idx`").
- **Implementation:** the type-1 anchor is `tick_req.bc_bb_idx` (`bac_v2_cl.py:910-915`,
  origin string literally `"P1 commit-origin corrective (bc_bb_idx)"`); `_type0_anchor` reads the
  same signal (`:917`); `bc_commit_bb_idx` is used **only** for the P2 release walk (`:876-883`).
  The producers confirm the semantics: `commit_cl.py:347` ("`bc_bb_idx` — bb_idx of the
  squashed/committed branch"), `o3_control_cl.py:409-412` ("bc_bb_idx drives the BAC
  corrective/simple squash").
- **Why it matters:** the two signals are distinct rows — `bc_bb_idx` is Z's stamped row latched at
  squash-set; `bc_commit_bb_idx` is the commit cursor's row (the list-head side). A hardware author
  following §3.2 would anchor the corrective at the commit-walk row — which is exactly the
  near-tail anchor whose `hist_squash_to` frees the empty set, the measured stranded-row defect the
  2026-09-25 ruling removed (BAC §1.4 "the withdrawn fallbacks … are the measured cause of the
  `rv64ua-p-lrsc` strand"). The spec's own §1.4 and §2.1 name the correct source ("Commit's
  `bc_bb_idx` latch") — so the document contradicts itself, and the interface table is the side
  that is wrong.
- **Fix:** re-title §1.5: `bc_bb_idx` (row of the squashing/correcting instruction, both squash
  types) belongs in the table; strip "anchors type-1" from the `bc_commit_bb_idx` row; correct
  §3.2 P1 and BPU §1.4's type-1 carrier.

### F-02 (HIGH) — The serialize-after BTB invalidation is a shipped mechanism with no spec statement — and §0.2(6) actively contradicts it

- **Where:** §1.5 signal table (no `bc_serialize_after_squash`), §1.6 port table (no
  `btb_flush_req`), §3.2/§3.4 (no invalidation leg); §0.2(6) final sentence.
- **Implementation:** full mechanism exists and is tested — the bus level `bc_serialize_after_squash`
  (`bac_ctrl_ifc.py:47-54`) is seeded per tick (`bac_v2_cl.py:1415-1418`), and `_squash` pulses
  `btb_flush_req` exactly once per redirect when the level is set (`:614-615`), with the scheduling
  edges `U(up_tick) < M(btb_flush_req)` and `< bank.up_process` for L1 and L2 banks
  (`:1646-1673`). `test_bac_v2_btb_flush.py` covers it (e.g. "one flush pulse across a multi-cycle
  level"). `status.md:183`: **"#55 CLOSED 2026-10-26 — the BTB is invalidated by a committed
  serialize-after."**
- **Contradiction:** §0.2(6) still states "Reachable mainly through #55: the BTB keeps a taken
  record for a branch that self-modifying code removed, **because the flush port has no producer**."
  As of the closed record, the producer is BAC itself. The spec sentence is the only BAC-side text
  on the flush port and it says the opposite of the shipped design.
- **Fix:** add a §1.5 row (`bc_serialize_after_squash`), a §1.6 row (`btb_flush_req`, one pulse per
  serialize-after redirect, rdy = buffered-flush AND), a §3.2/§3.4 sentence placing the pulse at
  `_squash`, and replace §0.2(6)'s #55 clause with the closed semantics (flush-at-redirect + the
  remaining I-cache-late caveat if still real).

### F-03 (HIGH) — §3.2 priority-chain pseudo-code contradicts both its own prose and the implementation (P2 vs P1 order)

- **Where:** §3.2 code block: `P1 … ; P2 bc_commit_bb_idx valid && !P1: update_req(bb_idx)
  (non-exclusive; falls through)`.
- **Spec's own prose below the block:** "P2 … `update_req(bb_idx)` (non-exclusive; falls through)"
  — but the pseudo-code conditions it on `!P1`, and P1 ends in a `return`, so the `!P1` form *is*
  exclusive.
- **Implementation:** P2 fires **above** P1 and unconditionally (`bac_v2_cl.py:835-883`
  "P2 (moved ABOVE P1)"), with an explicit rationale (a mark arriving on a `bc_commit_squash` cycle
  must not be dropped by P1's early return) and a pin test (`TestBACV2CommitEventSurvivesCommitSquash`).
- **Verdict:** the implementation's shape is the one the prose intends; the pseudo-code is stale.
  Since §3.2 is the normative behavioral summary, it should read `P2 … : update_req(bb_idx)` before
  P1, unconditional, with the fall-through note.

### F-04 (HIGH, cross-spec with BAC §0 implicated) — the key-derived k_cnt law is contradicted by BPU §3.4-2's text, and the spec-cited guard test does not catch it

- **Where:** BAC §0 defines k_cnt "at the corrective (BPU v2 §3.4-2): `ft_off = (l2b −
  row.ft_wbase) >> 1` … the **key**, not the start". BPU §0 restates the key form verbatim.
  But **BPU §3.4 step 2** still prints `ft_off = (Z.pc − R.ft_wbase) >> 1`, guard
  `align_down(Z.pc) ≠ R.ft_wbase ⇒ 0` — the superseded **start** form, which BAC §0 says "is one
  slot low for every 32-bit branch" and "holds only by accident".
- **Code:** correct — `bpred_unit_v2_cl.py:1749-1770` (`_member_ft_off`, key-based, I-D guard on the key).
- **Governance hole:** BAC §0.2 claims "`test_spec_last2byte_keying.py` scans this file plus its two
  dependents so a start-slot formulation cannot re-enter silently." The FORBIDDEN list matches the
  literal `"(PC - WINDOW_BASE) >> 1"`; the BPU §3.4 line renders as `"(Z.PC - R.FT_WBASE) >> 1"`
  and passes the scan. The re-entry the guard exists to prevent has already happened in the one
  section BAC §0 cites by number.
- **Fix:** correct BPU §3.4-2 to the key form; generalize the FORBIDDEN patterns to a shape
  (variable-agnostic `\(?.*\.?pc - .*wbase\) >> 1` style) rather than the literal variable names.

### F-05 (MED) — §1.1 Notes still carry the retired `bpu_history_valid`

§1.1: "Notes: `bpu_history_valid` implicit 1 at insert (as v1)." §7 A-5 strikes exactly this:
"RETIRED by ADR-0052 D13 ruling 5: the bit, `clear_head_history` and the pop's refusal are deleted."
The note is stale by two rulings and re-introduces a concept the FTQ no longer has.

### F-06 (MED) — §1.6/§1.7 port inventory is incomplete against the implementation; one listed port is dead

Ports on the CL that no §1 table lists:

| Port | Where it is specified instead |
|---|---|
| `resolve_req` | §3.2 ADR-0048 note + §8 delta row only (not in §1.6) |
| `bpu_void_inflight` | §4.6 mechanism (kill set); BPU §1.8 names the rung |
| `bpu_notify_ftq_full` | §4.6 "FTQ full → stalls finalize"; BPU §1.8 |
| `bpu_retry_pending` | §4.6 Retry row; BPU §1.8 (PULLED, not pushed) |
| `btb_flush_req` | nowhere (see F-02) |
| `ftq_bb_idx_covering` | §1.3 implies the lookup ("the `bb_idx` of the FTQ entry covering the correcting branch / resume PC") but §1.2's port list omits the port |

And the reverse direction: §1.7 lists `updatepc` ("thread start/commit pc reload") as a retained
v2 port — there are **zero** references to `updatepc` in `bac_v2_cl.py` or `frontend_cl.py`; the
equivalent is the plain accessor `set_pc`. A §1 chapter whose stated purpose is
"completeness vs v1 implementation" is neither complete nor accurate against v2. An RTL wrapper
author working from §1 would under-build (6 missing rungs) and over-build (1 ghost port).

### F-07 (MED) — shared interface doc contradicts the anchor law

`bpu_squash_ifc.py:35-38` still documents `bb_idx` as: "type=0 (simple): bb_idx = `ftq_anchor_idx`
(oldest FTQ anchor)". BAC §1.3 forbids precisely this ("`head.bb_idx` … is not used as a squash
anchor"; `get_oldest_bpu_anchor()` "is likewise not a permitted anchor"), BPU §1.4 repeats the
ban, and the port `ftq_oldest_bb_idx` is deleted. Behavior in the CL is compliant (fallback is
NONE → `_anchor_or_fail`); the defect is that the type the messages are built from teaches the
withdrawd rule.

### F-08 (MED) — "Corrective payload forwarded verbatim" is unimplementable as written

§1.5: "`bc_branch_taken / bc_target / bc_pc / bc_br_type / bc_inst_size / **bc_is_call** /
bc_is_uncond` — Corrective payload forwarded verbatim to `squash_req`."
`BcMispredictInst` carries `{seqnum, tid, pc, branch_type, is_uncond, size}` — **no `is_call`,
no `target`**. The CL hard-codes `bpu_squash_is_call=False` (`bac_v2_cl.py:952`) and uses
`commit_info.pc` as the target (`:940`). For commit-origin correctives the call class therefore
reaches the BPU only via `branch_type` (if the producer populates `CallDirect/CallIndirect` there);
the decode arm does carry `dec_bpu_is_call`. Either drop `bc_is_call` from the row and state how
call-ness is recovered (branch_type), or make it a real Commit obligation. As written the spec
asserts a forwarding law with no carrier.

### F-09 (MED) — the resolve-before-truncation law has a hole around the retry leg, and the tick-beat contract is unstated

Two coupled gaps:

1. **Ordering:** §3.2 (ADR-0048 note) is normative that the resolve is validated and delivered
   "**FIRST, above every leg that can truncate a row**" because "a branch's own train must see its
   anchor row and its H₀ image alive." In `up_tick`, the P0a **retry** leg (`:1460-1462`) issues a
   pending `squash_req` — which truncates rows — *before* `_check_signals_and_update` delivers the
   resolve (`:810-833`). A retry that lands the same cycle as a resolve naming a row the retry
   frees hits `_anchor_or_fail` and fails the run. The window is narrow but the spec's own
   load-bearing argument ("both are load-bearing") does not survive the retry leg as placed.
   Either the spec carves the retry out ("above every *chain* leg") with the argument why that is
   still safe, or the resolve delivery moves ahead of P0a.
2. **Delivery contract:** §3.1 shows P1 `checkSignalsAndUpdate(tid)` running every tick; the CL
   runs the entire chain — resolve delivery included — only when a tick beat is buffered
   (`:1465`). "Training is never deferred or dropped" (§3.2 note 1) is therefore guaranteed only
   if `tick_req_ifc` is driven every cycle — a producer law nowhere stated in BAC §1.5
   ("via `tick_req_ifc` bundle, registered inputs") or §3.1. State it: *every cycle carries a
   beat; an absent beat is a dropped resolve.*

### F-10 (MED) — the squash-merge "superset" safety condition is asserted but neither guaranteed nor checked

§3.2: a discarded younger squash is safe because "the retained event's anchor **must** free a
**superset** of what the discarded event's anchor would free — otherwise dropping the younger event
would strand the rows it was going to free." The CL implements "older-wins" by *event age*
(`_buffer_retry` silently returns when the slot is occupied, `:562-564`) — and event age does not
order the anchors: a commit-origin flush point and a decode-origin flush point come from unrelated
instructions. No code checks the superset relation and no spec section proves it holds.
The argument that actually carries the safety — a younger *redirect* whose PC is skipped is
re-established downstream when the re-fetched path re-detects the condition (Decode Case 1/2 or
commit), and a younger *corrective*'s train is re-delivered as the re-fetch's own resolve — is
never stated. Re-state the law in the re-detection form, or add a debug-only age-comparison assert.

### F-11 (MED) — "≤8 batch counter reads" vs the 16-granule window (throughput arithmetic doesn't close)

§4.1 asserts structurally: "window SRAM read, **≤8** batch counter reads, terminal select and
target mux all fit in P1." But §9 sets `cfg_ft_max_branches = 16`, and BPU §1.6.2 (ADR-0050 R10)
says the counter read is "the WINDOW, not the member list … the hardware reads **every 2-byte
granule** in the window's key range" — i.e. **16** counter reads per FT, not ≤8; and §7's port
law serves "one counter per bank in the same cycle" (8 banks default), so 16 members do *not* read
conflict-free per cycle by that sentence alone. The three numbers (cap 16, ≤8 reads, 8 banks×1R)
are mutually inconsistent as stated. Either the ≤8 reflects the historical member-counted access
(pre-R10 — BPU §1.6.2 itself calls `window_count=0` "the member-counted access… every pre-R10
measurement used"), in which case §4.1 must be updated to the window law, or bank folding is
doing the work and should be cited.

### F-12 (MED) — the record-ordering law that `terminal_idx` depends on is stated in no spec

`terminal_idx` = "first taken record index" (BPU §1.1) over `records[]` "in FT-relative order"
— sound only if the window read hands records back in ascending slot order. The CL relies on it
and provides it (`btb_bank_v2_cl.py:777-787`, `_read_offsets_of_num` iterates offsets ascending),
but BAC §3.3 / BPU §1.2 ("raw, unfiltered") state no ordering law at all. One sentence in §1.2
("records are returned in ascending `offset`") turns an implementation habit into a contract —
BAC's filter+slice and the BPU's terminal selection both consume it.

### F-13 (LOW) — stale/dead spec entries: `stalls_drain`, "ack", `max_releases_per_cycle`, A-2 citation

- §2.1 still lists `stalls_drain[tid]` as per-thread state though §1.5/§3.2-P5 deleted the drain
  leg (the CL has no such register).
- §3.5 reset still reads "ack/pending cleared" — the ack was deleted with the resteer leg (§1.4).
- §0.1 req 2 uses `max_releases_per_cycle` — defined only in BPU §3.3, absent from BAC §9's
  parameter table despite §9 claiming parameter completeness for the block.
- §3.3 cites "over-cap truncation (§6 A-2)" — A-2 is in §7, not §6 (§6 is the FSM).

### F-14 (LOW, cross-spec) — BPU §3.3 contradicts itself on release rate

BPU §3.3's ruling (and BAC §0.1-2) is the catch-up walk "bounded per cycle by
`max_releases_per_cycle`"; the same section's last line still says "Walk latency: release is O(1)
at the event; **≤1 release/cycle**", and its opening pseudo-code block (`ev.bb_idx !=
hist.head(tid)` → release) is the superseded one-step form the section itself declares replaced.
BAC §0.1-2 is the correct text; fix the BPU section it inherits from.

### F-15 (LOW) — implementation doc-comment rot (no behavioral impact)

- `_decode_type0_anchor` docstring has the cascade rung "2. else the FTQ entry covering…" printed
  twice (`:500-503`), and both the P1 comment (`:903-906` "FTQ-oldest as fallback") and the P3a
  comment (`:999-1003` "else FTQ-oldest") describe the fallback rung that the 2026-09-25 law
  removed ("Fallback: NONE", `:467-473`). Three readers in one file are taught the banned anchor.
- `BACTickResp` is imported (`:41-43`) and `_next_status_change/_next_activity` are maintained, but
  no response object is ever assembled or returned — dead plumbing inherited from the v1 shape.
- `num_taken = 0` (`:1392`) is a vestigial local that nothing reads or writes.

### F-16 (LOW, clarity) — malformed normative tables

- §1.6: the squash_req row's continuation ("BPU.cur_bb_idx and never the FTQ's oldest queued row…",
  "(**_anchor_or_fail**)…", "(2026-09-25 anchor law…)") renders as three orphan table rows with
  empty cells — the anchor law, the spec's most re-litigated rule, is unreadable in its own port
  table.
- §9: the `FT_SIZE` row loses its description delimiter, folding the next row's label
  (`minInstSize`) into the FT_SIZE cell; the derived-value sentence and the geometry raise rule
  survive only for a reader who spots the merge.

### F-17 (LOW) — `bpu_drain_complete` arity drift

§1.7: "`bpu_drain_complete(tid)` retained (quiescence)". The CL calls `s.bpu_drain_complete(None)`
inside an all-thread `drain_complete()` (`:1368-1376`). Global query vs per-tid spec — harmless at
MaxThreads=1, but the table states the wrong signature.

---

## 3. Functional-correctness checks that PASS (re-derived, not just cited)

These were verified independently and are recorded so the fix-passes don't disturb them:

1. **l2b arithmetic (§0.2):** `(pc+sz−1)&~1 = pc+sz−2` for both sz∈{2,4} — exact; the "key fits 16
   bits hides the error" warning is justified since start-key and key-key differ by exactly one/two
   slots. `end_pc = window_base + 2·offset + 2 = pc + sz` (§0.2(2)) holds for 16-bit and 32-bit,
   straddle included. The CL's `end_pc = wbase + 2*(recs[term].offset+1)` (`:1273`) is the same
   address.
2. **Both end-laws land on `term_slot` (§1.1):** taken: `slot = (wbase+2·off+2 − wbase)/2 − 1 = off`
   (the terminal's own granule); edge FT: `(wbase+32 − wbase)/2 − 1 = 15`. One expression serves
   both; matches CL `:1290` and `:776` on the finalize path.
3. **Straddle bookkeeping (§0.2(5)/(6)/(8)):** the equality-case filter
   (`wbase + 2·offset ≥ start_pc`, CL `:1212`) correctly keeps the tail-keyed member; the straddler
   is slot 0 of the key-owning FT ⇒ `ft_off = 0` ⇒ `k_cnt = popcount(bitmap[0:0]) = 0` — consistent
   across BAC §0, BPU §0/I-D, and `_member_ft_off`.
4. **Generation order (§3.3):** entry-test → one window read → key filter → slice (unreachable at
   default cap — A-2 "do not implement" honored: `assert n <= cap` only, `:1219`) → predict →
   reject-holds-PC → INSERT → advance → post-insert FTQFull latch. Every leg lands where the
   normative order says (`:1104-1324`). A rejected predict inserts nothing — the "never emit a
   fall-through through a rejected predict" invariant is structural (early return before insert).
5. **Squash machinery (§1.4/§3.2):** `pending_squash` is register state seeded into `_next_` each
   tick; the issue budget is an explicit per-tick local set in the single `_issue_squash` choke
   point and cleared at tick top — the exact anti-pattern the spec warns about (deriving budget from
   slot occupancy) is named and avoided (`:528-540`). Retry-before-chain placement matches the
   spec's stated cycle; P8 is gated on the empty slot (`:1449-1454`), so Squashing holds across an
   un-issued squash and a retry restores Running the cycle *after* it lands (`_retry_squash`
   deliberately does not close status) — the N+2 commit / N+1 decode latencies of §4.4 reproduce.
6. **Anchor validation (§1.5/§1.6):** `_anchor_or_fail` rejects absent/negative/unreachable with
   the origin named (`:417-448`); both type-0 arms (commit latch, decode latch→covering-FT→fail)
   resolve exactly per §1.3; `BPU.cur_bb_idx` appears nowhere in the anchor paths.
7. **§4.6 transport fidelity:** provisional response advances `lookaheadPC` only (`:1255-1263`);
   `bacPC`/FTQ/status move only on finalized records (`:709-799`, insert verbatim + derived
   term_kind/term_slot); freshness is decided by message **object identity**, never
   `in_flight_id`/seqnum (§1.8 identity law — `:734-739`); retry rewinds to `bacPC` and
   *validates* `window_base` against the committed front instead of trusting it (`:692-706`);
   squash/reset supersedes the retry pulse and both arms are censused
   (`retry_total == consumed + superseded`); `ready` IS `predict_ft.rdy()` and the hold sits before
   the window read, with the MRU-promotion rationale stated (`:1154-1179`) — matching BPU §1.8's
   parenthetical "a held cycle that still reads the BTB has already taken its MRU promotion".
8. **No CAM in BAC:** every lookup is index-arithmetic or list-position; the only associative query
   in BAC's blast radius is the ≤8-entry FTQ covering-PC lookup (used only on the decode type-0
   fallback rung) — acceptable, but see F-06 for the missing port statement and note the scan
   should be declared bounded (oldest-matching-entry priority) if it survives into RTL.
9. **FSM (§6):** 2-bit, four states, reject-stall deliberately not a state, priority-encoder writes
   — implemented as spec'd; the "squash cancels prediction" mechanism is the Squashing gate on
   generation, no separate cancel — matches §3.2's "no separate cancel exists or is needed".
10. **Assertion A/B (§0.1):** weak-form reachability test in code, strong-form as producer
    obligation — the spec's both-forms-must-hold distinction is coherent and matches the
    `_anchor_or_fail` (weak) / commit-producer stamping (strong) split.

---

## 4. Hardware-friendliness assessment

**Strengths (deliberate, verified):**
- The window read replacing v1's ≤16-probe loop is the design's main CAM-avoidance win; one read
  per FT, MRU depth-1, no scan.
- Single bitmap encoding shared by FTQ and BPU row "bit-for-bit, no conversion at any boundary" —
  genuinely HW-friendly, and §0.2's size-free `end_pc` removes an entire mis-specification class.
- One-register squash buffer + explicit per-cycle budget instead of queues; release walk bounded per
  cycle; age by list position, not slot magnitude — all sound, cheap, and locally testable.
- Throughput: 1 FT (≤32B) per cycle with ≤1 taken-terminal per cycle matches the geometry;
  the post-insert FTQFull latch avoids losing an accepted FT (the "MUST precede" order is
  throughput-maximal, and correctly argued).
- Cycle-latency: commit-2/decode-1 redirect is the floor for registered-input squash; the reject
  costs exactly one cycle (retry unchanged); finalize-livelock is excluded by the oldest-window
  retry law + supersedes census.

**Caveats:**
- The §4.1 single-cycle claim ("window SRAM read + batch counter reads + terminal select + target
  mux … ONE combinational chain, no intermediate latches") describes the CL's zero-latency
  configuration, not a signable timing path. It should be labeled as such; the honest hardware
  configuration is ADR-0049's multi-cycle one, and §4.6 already specifies it. As written, §4.1's
  "structural statement" invites an RTL author to attempt the un-attemptable chain and to explain
  the 16-vs-8 counter-read gap (F-11).
- `ftq_bb_idx_covering` is the only CAM-ish consumer BAC has; keep it out of the steady-state path
  (it is — fallback rung only) and state its bound (F-06).
- Merge-by-drop (F-10) is HW-cheap (one slot, oldest-wins) but its correctness rests on
  re-detection, which the spec should state instead of the unproven superset claim.

---

## 5. Recommended fix order

1. **F-01** (anchor carrier naming in §1.5/§3.2 + BPU §1.4) — highest mis-implementation risk;
   behaviorally pinned by tests, so spec-only edit + one-line check that §5.2/§8 tables agree.
2. **F-02** (serialize-after flush: §1.5 row, §1.6 row, §3.4 sentence, delete §0.2(6)'s #55 clause).
3. **F-04** (BPU §3.4-2 key form + broaden `test_spec_last2byte_keying` FORBIDDEN patterns — the
   §0.2 governance clause promises this guard).
4. **F-03** (§3.2 chain pseudo-code to P2-before-P1 unconditional).
5. **F-09** (resolve vs retry-leg ordering decision — a design call: carve the retry out in text,
   or move resolve delivery ahead of P0a; either is small, pick one and pin it with a block test).
6. **F-06/F-07/F-08/F-12** (port inventory, interface docstrings, payload-forwarding wording,
   record-ordering law).
7. **F-10/F-11** (merge-safety restatement; 8-vs-16 counter-read arithmetic).
8. **F-05/F-13/F-14/F-15/F-16/F-17** (stale entries, table repair, dead plumbing).

None of these requires a CL change except F-09's alternative (resolve-before-retry) and possibly
F-15's dead-plumbing cleanup; the model is consistent with the *intended* spec everywhere the
spec's tables drifted.

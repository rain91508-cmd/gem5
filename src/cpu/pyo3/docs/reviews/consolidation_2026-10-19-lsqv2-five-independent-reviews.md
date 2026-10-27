# LSQv2 Spec Set — Consolidation of Five Independent Reviews (2026-10-19 / 2026-10-20)

## Header

- **Date:** 2026-10-19 (consolidation session)
- **Baseline:** all five reviews verified against spec text at HEAD `5d666d7c5e`. The spec
  text is unchanged between `ce6fd93f58` and HEAD (`git diff --name-only ce6fd93f58 HEAD --
  src/cpu/pyo3/docs/block_spec_cl/` is empty; no non-review file under `docs/` changed).
- **Sources (5 reviews, all claiming independence — no prior review read):**

| # | File | Date | Scope | Stated yield |
|---|---|---|---|---|
| R1 | `review_2026-10-19-lsqv2-spec-independent-review.md` | 2026-10-19 | 49 `block_spec_cl` files + ADR 0043 (incl. neighbor blocks) | 122 findings + 89 dup groups + 22 merge candidates |
| R2 | `review_2026-10-19-lsqv2-spec-consistency-and-duplication.md` | 2026-10-19 | 15-file LSQv2 set | "10 P0 + 35+ P1" (see §15 — not reproducible as stated) |
| R3 | `review_2026-10-20-lsqv2-spec-set-independent-audit.md` | 2026-10-20 | 15 files, baseline `ce6fd93f58` | 33 numbered findings + 8 Cleared |
| R4 | `review_2026-10-20-lsqv2-spec-set-independent-comprehensive.md` | 2026-10-20 | 15 files + template + ADR 0043, baseline `ce6fd93f58` | 8 findings (2 M, 6 m) |
| R5 | `_lsqv2_independent_2026-10-19/REVIEW-lsqv2-independent-2026-10-20.md` (Chinese) + `units/` + `verify/` | 2026-10-19→20 | 15 files | 21 Blockers + 26 Majors (claimed; §4 lists 32) + 15 overturned |

- **Method.** One extraction+verification agent per review extracted EVERY finding with
  source ID, severity, cited location, claim, and the review's own evidence quote, then
  re-verified each against the actual spec text at the cited location. The coordinator
  then merged findings with the SAME ROOT CAUSE into one consolidated entry (merely
  similar findings with different root causes were NOT merged), adjudicated the
  cross-review conflicts found during merging by direct re-reads of the spec text
  (flagged `Coordinator adjudication` where the coordinator overruled a verifier), and
  wrote this report. No spec file was edited, nothing was committed, no gate/census
  tool was run.
- **Verification standard.** Verdicts: **VALID** (spec text supports the claim as
  written), **PARTIAL** (core defect real, part overstated — the surviving core is
  stated exactly), **REFUTED** (spec text contradicts it / cited location does not say
  it / already correct), **UNVERIFIABLE** (cannot be checked). A consolidated entry is
  VALID if at least one source finding is VALID or PARTIAL (carrying the surviving
  core). REFUTED-everywhere claims are kept in §12, not dropped. Duplication groups /
  merge candidates get their own section (§8).
- **Hard rules applied.** No missing numeric value, producer, or mechanism is
  invented — architect-owed values are flagged TBD. No finding is presented as valid
  without a spec-text quote at file:line. Nothing from any review was dropped without
  being listed as consolidated, refuted, unverifiable, or carryover.

## Verdict summary

- **Source items accounted for: ~500 (502 counted)** (see §15 for the per-review accounting).
- **Consolidated defect entries: 182** — **128 VALID, 53 PARTIAL, 1 JUDGMENT**
  (design judgment, not a defect: MergeBuffer survival, C-F12), plus **11
  duplication/merge entries** (§8, mixed verdicts incl. sampled verification,
  extracted-only material, and carryover).
- **Refuted claims: 39** (§12, incl. 15 that R5's own adversarial review overturned).
- **Unverifiable: 3** (§13). **Carryover (not verified): R5 §8's 19 sub-items +
  R5 §10's 4 disagreements** (§14).
- **Headline.** The five reviews converge on the same picture: the LSQv2 mechanisms
  are largely sound, but the *recording* of them is not — superseded text stays live
  beside its replacement (WriteBack CAM, `wb_wake_seqnum`, G-44 asserts, §9
  uop-granular squash), per-tier/width statements disagree across files (ORBSize,
  `reserve_credits`, `uopNum`), and a dozen cross-structure carriers are missing or
  double-defined (`cause=killed`, `addrValid` re-set, `create_vec_load.data`,
  `lq_free_edge`, `dst_initialised`). R4's "implementation-ready" verdict is the
  outlier: its 8 findings all verified, but it does not engage the BLOCKER-class
  defects the other four reviews independently confirm (e.g. C-A02, C-A03, C-C01,
  C-D02, C-E01/E02, C-F03/F04). Conversely, several of R1's BLOCKERs do not survive
  contact with the live files (B-03 is deprecated-file-only; B-02's fields exist in
  live IEW §2.5).

## How to read the entries

Each entry: **consolidated severity** (BLOCKER / MAJOR / MINOR / NOTE / HYGIENE;
`v1-history` = located in v1 files, not a live LSQv2 defect) · **Sources** (review +
finding ID + that verifier's verdict) · **Surviving claim** · **Spec evidence**
(file:line + short quote) · **Consolidated verdict + reasoning** · **Fix direction**
only where the spec evidence makes it unambiguous. "Coordinator adjudication"
marks places where the coordinator overruled a verifier on direct spec evidence.
File names are abbreviated: Block = `LSQv2_Block_Spec.md`, Parent =
`LSQv2_LSQParentCL_SubBlock_Spec.md`, PSQ / VSQ / VLQ / LRQ / MB / RAR / RAW /
StoreUnit / StoreSet / VectorLSQ / TB / LoadUnit / LQSupport = the corresponding
`LSQv2_*` sub-block specs; IEW / IEWControl / Commit / Dispatch / IQ / WB /
ReadOperand (RO) / Scoreboard / PRF / ROB / O3 = neighbor-block specs;
LSQ / SQStore / MDU / LQCore = v1 files.

## §1. Theme A — Wakeup / completion / Scoreboard

**C-A01 | MAJOR | Sources: R1:B-01 (PARTIAL).** Surviving claim: PhysRegFile §6.2's
no-bypass invariant contradicts §6.4's split model (ready at N, value at N+2).
Evidence: PRF :373 "Both take effect at the N→N+1 boundary — the Scoreboard bit
flips to ready and the SRAM commits the value simultaneously" vs PRF :383–390
"`rf_write` … commits at N+1 … readReg at N+1 would return the stale pre-write
value". **Verdict: PARTIAL.** The contradiction is real; the sub-claim
"`bypass_query` is not defined in the set" is REFUTED — it IS defined at PRF §6.4.
What survives: §6.2's invariant is false under the §6.4 model. Fix: restate §6.2
under the split model; do not delete `bypass_query`.

**C-A02 | BLOCKER | Sources: R1:B-06 (VALID).** Claim: FUPool defines no
`fu_real_complete` / `fu_early_complete` / `fu_nack` / `sb_setReg` producer.
Evidence: FUPool :71/:184/:313 — the only 3 `fu_real_complete` mentions are inside
supersession-update banners, none operative; §1.2 operative: "The single completion
output port from FUPool … goes to WriteBack (NOT directly to the IQ)"; §3.4
operative gate is `fu_complete_valid` to WriteBack. **Verdict: VALID.** No port,
payload, timing, or firing rule for any ADR 0033 direct signal in FUPool. Fix:
write the operative producer (port + payload + firing rule) or strike the ADR
0033 direct-signal requirement for FUPool — architect decision, not invented here.

**C-A03 | BLOCKER | Sources: R1:B-09 (VALID), R1:R-C2 (premise VALID),
R1:T6 (AGREE notices, operative drifts).** Claim: ADR 0025 eliminates the
in-flight CAM but WriteBack §§3.1–3.6, 3.8, 4.2 still operate it. Evidence: WB
§2.1 "This entire subsection is eliminated … the in-flight tracking CAM … is
eliminated" vs §3.1/§3.2 "The CAM by seqnum (ADR 0009) is the lookup mechanism".
**Verdict: VALID.** Elimination notices and operative CAM sections cannot both be
implemented. Fix: rewrite the operative sections to the counter+WBInfo model
(ADR 0025's ruled replacement), not new mechanism.

**C-A04 | MAJOR | Sources: R1:M-51 (VALID), R1:R-C1 (premise VALID).**
Claim: operative sections still drive twice-superseded `wb_wake_seqnum`; if both
wake paths fire, dependents wake twice. Evidence: WB :155/:161 "`wb_wake_seqnum`
superseded twice" notice, yet :161–162 still define the interface rows and
:411/:438–440 drive `wb_wake_seqnum_valid[slot] = 1` in Phase C; :407 "STILL send
`wb_wake_seqnum` to IQ"; IQ :140 §3.2 `wb_wake_seqnum` CalleeIfcCL. **Verdict:
VALID.** Fix: delete the operative drive (or state the single wake path) — the
spec must not drive a twice-superseded signal.

**C-A05 | MAJOR | Sources: R1:M-30 (VALID).** Claim: three live wakeup paths for
the same event. Evidence: FUPool :889 "write PhysRegFile, signal IQ
(`wb_wake_seqnum`)"; :659 "`fu_or_lsq_done_idx` fires alongside
`fu_complete_valid`"; no operative step fires `fu_real_complete`/`sb_setReg`
(only banner mentions). **Verdict: VALID.** Fix: name the single wakeup path;
see C-A02, C-A04.

**C-A06 | MAJOR | Sources: R1:M-37 (VALID).** Claim: v1 `fu_or_lsq_done_idx`
at every completion is NOT clearly superseded in text. Evidence: LSQ :233 "the
LSQ MUST call `fu_or_lsq_done_idx(inst_list_idx)` after EVERY memory access
completion"; :522 calls it; grep `fu_or_lsq_done_idx` in Block: 0×. **Verdict:
VALID.** Fix: state supersession (or retention) explicitly in the LSQv2 set.

**C-A07 | MAJOR | Sources: R1:M-09 (VALID).** Claim: `setReg` caller named
Writeback in normative tables, FU/LSQ under ADR 0033. Evidence: O3 :215
"`setReg(phys_reg) | Writeback (IEW)`"; Scoreboard :20 "`setReg | Writeback /
IEW`" (+ :23 banner: "The Writeback / IEW caller label … is therefore stale");
PRF :308 "The Scoreboard's `setReg` (driven by Writeback in cycle N)".
**Verdict: VALID.** Fix: update the normative tables to FU/LSQ (ADR 0033) —
banners alone do not fix tables.

**C-A08 | MAJOR | Sources: R1:M-10 (VALID).** Claim: same-cycle bypass priority
contradicts commit priority. Evidence: Scoreboard getReg: `return
(state_regScoreBoard[idx] | sq_bypass) & ~unset_bypass` — unset wins over sq;
`up_commit`: `if sq_hit: … <<= 1 (priority 1) elif unset_hit: … <<= 0` — sq
wins over unset. **Verdict: VALID.** Opposite priority orders for the same
(sq, unset) pair. Fix: one priority order; architect decides which.

**C-A09 | MAJOR | Sources: R1:M-31 (VALID).** Claim: `fu_complete` width
self-contradictory. Evidence: FUPool :77 `fu_complete_valid | 1`; :78
`fu_complete_seqnum | SeqNumWidth` (scalar); :79–88 metadata arrayed
`[WritebackWidth]`; :91 "CompletionWidth = Min(IssueWidth, NumFUs_in_cluster)";
grep "`WritebackWidth =`" across set: 0 definitions. **Verdict: VALID.**
Scalar valid/seqnum vs arrayed metadata vs CompletionWidth bus; `WritebackWidth`
unvalued and unrelated to `CompletionWidth`. Fix: value `WritebackWidth` and
relate it to `CompletionWidth` (architect-owed), or unify the widths.

**C-A10 | MAJOR | Sources: R1:M-32 (VALID), R1:E10 (DRIFT, sampled VALID).**
Claim: divide-by-zero correction vs uncorrected operative copies. Evidence:
FUPool :274 "divide-by-zero is NOT an operand-dependent fault on RISC-V …
non-trapping" vs :84 fault_type examples "(misaligned EA, divide-by-zero, illegal
SRET)" vs :328 completionFaultDetect "Asserted when compute() detects an
operand-dependent fault (misaligned EA, divide-by-zero, illegal SRET)".
**Verdict: VALID.** Fix: apply the :274 correction to :84/:328.

**C-A11 | MAJOR | Sources: R1:M-33 (VALID).** Claim: same-cycle issue+squash —
suppression promised, escape specified. Evidence: FUPool §4.6 "Allocate + squash
matches the NEW FU … squash sees OLD seqnum (reads-old-values)… The new FU runs
to completion; design contract: the IQ MUST NOT issue and squash [in the] same
cycle". **Verdict: VALID.** The contract forbids the case the mechanism's escape
describes. Fix: align the §4.6 escape with the contract (or vice versa).

**C-A12 | MAJOR | Sources: R1:M-49 (VALID), R1:T3 (DRIFT, sampled VALID).**
Claim: wakeup→operand-read latency stated as 2, 3, and 4 cycles in different
places. Evidence: IEW :335 "Wakeup→select→operand-read takes WAKE_LEAD =
ISS_LAT + 1 = 3"; :341 table "Total (signal-fire → operand-read) … 2 cycles =
ISS_LAT"; WB §4.2 "Cycle N+D+L+1 (Writeback): Phase C" vs §4.4 "Cycle N+D+L+1
(WB push)… Cycle N+D+L+2 (Phase C)". **Verdict: VALID.** Fix: one latency
statement; WB :776 / IQ :1012 support 3.

**C-A13 | MAJOR | Sources: R1:M-50 (VALID).** Claim: Block's set-wide seqnum ban
vs seqnum-keyed operative paths in WB / IQ / ReadOperand. Evidence: Block
:327/:674 "seqnum is a frozen-signature pass-through only — never a functional
match key" vs IQ :24 "**Seqnum is the identifier**"; WB :386 CAM keyed by
seqnum; WB :699 squash filter `seqnum > ic_squash_seqnum`; RO :473/:488
`inst.seqNum > ic_squash_seqnum[entry_tid]`. **Verdict: VALID.** Fix: scope the
ban (frozen-signature pass-through vs functional match keys are different
things) or lift it where keys are real.

**C-A14 | MAJOR | Sources: R1:M-22 (VALID).** Claim: vector `expected_data`
has no producer/formula. Evidence: LoadUnit §3.8: "all emitted cflows'
`expected_data` … are set"; "`predicted_fill` = max over the emitted cflows of
`expected_data`"; `expected_data` occurs only at :201, :231, :284 — all uses,
no setter/formula. **Verdict: VALID.** Fix: state the producer/formula (the
shift-register push needs it).

**C-A15 | MAJOR | Sources: R1:M-21 (VALID).** Claim: scalar L1→L2 can fire two
`fu_early_complete` for one cflow but only one `fu_real_complete`. Evidence:
LoadUnit §3.8 scalar: "L1 stage pushed at issue … pops → early"; "L2 stage
entered only after an L1 NACK, pushed at T_tlb … pops → early"; "The pop fires
WITHOUT gating on the hit outcome"; vector: "at most ONE `fu_early_complete`
per uop". **Verdict: VALID.** Fix: gate the second pop or state the
double-early is benign and how the consumer dedups it.

**C-A16 | MAJOR | Sources: R1:M-29 (PARTIAL).** Claim: NACK timing assumes s3
of a miss lands exactly at E + ISS_LAT. Evidence: LoadUnit :202 "the NACK fires
at s3 of the miss — E + ISS_LAT for an early fired at E … arrives … in the
consumer's read cycle E + ISS_LAT + 1"; §3.5: "A row-5 pass holds at s3 and
re-executes s2 only each cycle". **Verdict: PARTIAL.** The timing is asserted,
not derived from any stated pop-cycle↔s3 link; parked re-execution re-runs s2
so s3 recurs. What does not survive: "no timing stated" — :202 does state
E + ISS_LAT. Fix: derive the timing from a stated pop-cycle↔s3 link.

**C-A17 | MINOR | Sources: R1:m-34 (VALID, narrowed).** Claim: ReadOperand
never mentions `bypass_query`; `commit_loads`/`commit_stores` lack producers.
Evidence: grep `bypass_query` in ReadOperand: 0×; grep
`commit_loads|commit_stores` drivers in Commit: no producer found (only a
non_spec_release mention at :343). **Verdict: VALID as narrowed** (the
"undefined in set" phrasing is wrong — `bypass_query` IS defined at PRF §6.4,
see C-A01; the surviving defect is ReadOperand's silence). Fix: ReadOperand
states its bypass source.

**C-A18 | MAJOR | Sources: R1:M-17 (VALID).** Claim: IQ shadow-scoreboard
combination rule missing. Evidence: O3 §2.2: shadow scoreboard "only catches the
Rename→IQ-insert race window", readiness from Rename via `readySrcIdx[]`; §2.7
table restates both sources; no combination formula in O3 §2.2/§2.7. **Verdict:
VALID.** Fix: state how the two readiness sources combine.

**C-A19 | MAJOR | Sources: R1:M-52 (VALID).** Claim: vector operand set needs
5 register reads; `MaxSrcRegs` stated 3–4 and sizes the read arrays.
Evidence: RO :93–94 vector operand set `base_vaddr, stride, idx_operand,
vma_mask, old_vd` (5); :782 `MaxSrcRegs` "compile-time (3–4, ISA-dependent)";
:50–54 `rf_read_req_valid[MaxWidth × MaxSrcRegs]`,
`rf_read_data[MaxWidth × MaxSrcRegs]`. **Verdict: VALID.** Fix: raise
`MaxSrcRegs` to cover the vector operand set (architect-owed number) or split
the vector reads out of the `MaxSrcRegs`-sized arrays.

**C-A20 | MINOR | Sources: R1:m-29 (VALID).** Claim: NoNeedFU gate order:
first (§3.4/§3.5) vs last (§5.1). Evidence: RO :522 "The NoNeedFU check is
invoked at the top of fupool_handoff/lsq_handoff (§3.4/§3.5) before the
fault/predicate gates"; :362 "NoNeedFU short-circuits before fault/predicate
checks"; grep NoNeedFU in §3.5 code (:393–458): 0×; :604 (§5.1) order "§3.2
pre-exec fault → §3.3 predicate → §3.7 NoNeedFU". **Verdict: VALID.** §3.5 LSQ
handoff code has no NoNeedFU check despite :522's claim; :604 orders NoNeedFU
last vs :522/:362 first. Fix: one order, and add the missing §3.5 check (or
correct :522).

**C-A21 | MINOR | Sources: R1:m-30 (VALID).** Claim: `wbCycle` advances on
completion accept AND resets each cycle. Evidence: WB :326 "`wbCycle` …
(advances on completion accept)"; :329 "reset at the start of each cycle's
@update_ff block". **Verdict: VALID.** Both statements present; their
combination is incoherent for a persistent write pointer. Fix: one rule.

## §2. Theme B — Squash boundary / fan-out

**C-B01 | MAJOR | Sources: R1:B-02 (PARTIAL after coordinator adjudication).**
Claim: `iew_to_commit` bundle lacks `rob_idx`/`sre_id` that Commit's SRE guard
hard-errors on. Evidence (R1): IEWControl §1.1 table rows carry no
`rob_idx`/`sre_id`; Commit §1.1: `ic_squash_sre_id` "Sentinel -1 = not supplied;
a missing id is a hard error"; Commit §3.7: `sre_id = …; assert sre_id >= 0`.
**Coordinator adjudication:** the live file refutes the BLOCKER as stated —
live IEW §2.5 :151–152 carries "`ic_squash_rob_idx, ic_squash_sre_id`" in the
`iew_to_commit` flow, and :154 states "squash boundary key is
`ic_squash_sre_id` + the SRE cancel test". IEWControl is DEPRECATED (banner
:14, "retained only for historical reference. Do NOT use"), so its §1.1 table
is not the live bundle. **Verdict: PARTIAL (downgraded from BLOCKER).**
Surviving residue: IEW §2.5 is a flow summary, not a normative port table — no
live normative table row carries the two fields. Fix: promote the fields to a
live normative home; do not rewire.

**C-B02 | (Refuted as a live defect — see §8, R-14.)** R1:B-03: IEWControl
consumes `bc_iew_squash_seqnum`, Commit never produces it. Coordinator
verification: `bc_iew_squash_seqnum` occurs 0× in live IEW and 0× in Commit
— the gap exists only inside the deprecated file. No live defect.

**C-B03 | BLOCKER | Sources: R2:5.10 (VALID), R5:B-05 (PARTIAL).** Claim: the
frozen 3-arg `ic_squash` cannot carry the fan-out's needed `vsq_snap` /
`lq_snap` / `include_inst`; §6.6 requires them; §3.1 declares only
`ic_squash(squashed_num, tid=0, boundary_pos=None)`; §7 W0 forbids adding
fields; TB is told to drive `include_inst` through that port. Evidence: Block
:588 "the squash emission carries [the ROB entry's] dispatch-time frontiers
`vsq_snap`/`lq_snap`" + "`ic_include_squash_inst` selects ≥ … against >";
Block :305 "`ic_squash` … `(squashed_num, tid=0, boundary_pos=None)` — **the
port is UNCHANGED and gains NO source field**"; TB :105 "`redirect(
(boundary_rob_idx, include_inst, tid=0))` — drive Block §3.1's frozen
`ic_squash(squashed_num, tid=0, boundary_pos=None)`"; Block :630 "W0 … a build
that adds a field to a frozen port … fails". R5's narrowing: "no carrier" is
REFUTED for `include_inst` (Parent :133) and `vsq_snap` (Parent :162 carries
it as `squashed_sq_idx`); surviving: the Commit→parent `ic_squash` hop itself
(Block :305, frozen 3-arg, `boundary_pos=None`) names no field carrying
`vsq_snap`; "emission carries frontiers" names a source (ROB stores them),
not a port field. **Verdict: VALID (PARTIAL core from R5 folded in).** Fix:
reconcile the frozen port with §6.6's payload — either the ROB-frontier
delivery is a separate (non-`ic_squash`) edge, stated as such, or the W0
freeze is amended; architect decision.

**C-B04 | MAJOR | Sources: R4:F4 (VALID).** Claim: `boundary_pos` names two
different things — the frozen `ic_squash` port's vestigial third argument vs
VLQ `cancel_after`'s live range bound carrying the boundary slot's emitted
`lq_snap` frontier — with no collision note. Evidence: Block :305 "`ic_squash`
| in | CalleeIfcCL | `(squashed_num, tid=0, boundary_pos=None)`"; VLQ :39
"`cancel_after` | Squash fan-out (W13, order 1) | `(tid, boundary_rob_idx,
boundary_pos, include_inst)` | … **`boundary_pos` carries that slot's stored
dispatch-time LQ frontier `lq_snap`**". **Verdict: VALID.** Fix: rename one use
or add a collision note stating they are different quantities.

**C-B05 | BLOCKER | Sources: R5:B-08 (VALID).** Claim: the squash mark has no
encoding home — either 3 bits are insufficient (width +1, touching §2) or a
separate `marked` bit is needed (§2 has none). Evidence: LRQ :25 "**Cause set
(locked — UNCHANGED by ADR 0043):** `C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4,
C_SO=5, C_RAR=6, C_RAW=7` (3 bits, one cause per entry …)"; LRQ :240
(`test_squash.py`): "all cflows of every flushed uop … **MARKED with
cause=killed — the mark is the whole logical effect**"; LRQ :95
"`entries[i].cause` … One of the 8 causes (§0 — the set is UNCHANGED).
Asserted one-hot at free (XS parity)." **Verdict: VALID.** The 8-cause set
exactly fills 3 bits with no `killed`; :240 uses `cause=killed` as the squash
mark; :95 asserts `cause` is one of the 8 at free. Fix: architect decides —
widen the cause field or add a `marked` bit (do not invent the choice here).
Cite note: the operative `cause=killed` text is at LRQ :240 (test row), not
:167 as R5 cited.

**C-B06 | MAJOR | Sources: R1:M-56 (VALID), R1:S5 (DRIFT, sampled VALID).**
Claim: squash membership stated as raw ≥ on `rob_idx` in two copies; wrap
treatment unspecified. Evidence: MB :103 "`slots[i].rob_idx ≥
boundary_rob_idx` when `include_inst`"; StoreUnit :259 `test_redirect_key.py`:
"`ic_include_squash_inst` selecting ≥ (boundary dies) against > (boundary
survives)"; StoreSetCL :124/:191: wrap-aware `is_after (Block §0's predicate
row)`. **Verdict: VALID.** Two raw-≥ copies vs wrap-aware StoreSet form.
Fix: state the membership with the wrap-aware predicate everywhere.

**C-B07 | MAJOR | Sources: R2:5.3 (VALID), R5:M-D23 (PARTIAL), R5:§7#7
(review-refuted — see reasoning).** Claim: Block §9 conventions table still
says squash is uop-granular; §6.6 says instruction-granular; authority order
makes §9 win. Evidence: Block :845 "Squash | walk-all within a structure;
**squash is uop-granular** (per-uop marks — no ranges to split)"; Block §6.6
heading (:586) "Squash / redirect (instruction-granular — the boundary is a
ROB slot, ADR §20 G-38)". R5's adversarial review overturned the *mechanism*
conflict (#7): per-uop entry marking vs ROB-slot boundary anchor are
compatible (cancellation sets point-identical); only un-retracted old wording
remains. **Verdict: VALID as a text defect (mechanism consistent).** The
reconciliation (mark-per-uop + instruction-granular boundary) is not stated in
the spec — Block :845's unstruck sentence is what an implementer reads. Fix:
strike/align the §9 cell and state the reconciliation (mark-per-uop within an
instruction-granular boundary) in one place.

**C-B08 | MAJOR | Sources: R2:5.4 (VALID).** Claim: Block groups RAR/RAW/LRQ
as freeing by boundary-instruction range membership on `rob_idx`; LRQ
actually frees by `lq_snap` range; Parent strikes the `rob_idx` form.
Evidence: Block :588 (tail) "RAR/RAW/LRQ free the matching entries by
**boundary-instruction range membership on `rob_idx`**"; LRQ :45
"`squash_cancel` … `(tid, lq_snap, include_inst)` … entries whose
`uop.lq_idx` lies in the flushed range"; Parent :157 "~~free the entries at or
after the boundary instruction's `rob_idx`~~ STRUCK — the range … is the ROB
slot's emitted **`lq_snap`** frontier, not a rob_idx filter". **Verdict:
VALID.** Fix: correct Block :588's three-way grouping to the `lq_snap` form.

**C-B09 | MAJOR | Sources: R5:B-18 (VALID).** Claim: with `include=1`, the
boundary store's own storeList/LFST entries wait for the async `free_store`
(Parent row 8b) to clear, violating StoreSet's own "nothing waits on a
physical free". Evidence: Block :65 (`is_after` row): the three predicates
are "**sign-of-subtraction** comparisons", i.e. `is_after(a,a)=false`
(strict); StoreSet :124: "Walk `state_storeList`: invalidate every entry with
`is_after(entry.vsq_id, squashed_sq_idx)`"; Parent :162 (order 8, StoreSet):
"`squashed_sq_idx` is the boundary slot's emitted vsq_snap frontier (the
range bound — the invalidation covers the VSQ ids at or after it, per
ic_include_squash_inst — ADR §20 G-38 …)". **Verdict: VALID.** Fix: state
whether the boundary store's own entries are invalidated synchronously by the
squash (not via the async free) — the "nothing waits on a physical free"
invariant requires it.

**C-B10 | HYGIENE/MAJOR | Sources: R1:M-19 (PARTIAL after coordinator
adjudication), R1:M-04 (deprecated-file-only — see §8), R1:R-F1 (merge
premise true of deprecated file only).** Claim: IEWControl is DEPRECATED yet
still treated as a live producer/consumer home. Evidence: IEWControl :14
"**DEPRECATED by ADR o3_execute 0032 … retained only for historical
reference. Do NOT use**"; Commit §1.1 consumes `iew_to_commit` inputs;
Dispatch consumes `ic_squash`/`ic_drain`. **Coordinator adjudication:** the
live producer is IEW itself (IEW §2.5 carries the `iew_to_commit` flow with
`ic_squash_rob_idx`/`ic_squash_sre_id`), so there is no missing live
producer/consumer — the defect is stale attribution to the deprecated file
wherever other specs cite IEWControl as the home. R1:M-04's seqnum-vs-SRE
clash is likewise deprecated-file-vs-live (live IEW §2.5 :154 states the SRE
cancel test), not live-vs-live. **Verdict: PARTIAL (downgraded).** Fix: re-point
citations from IEWControl to IEW; do not implement from the deprecated file.

**C-B11 | MAJOR | Sources: R1:R-F2 (PARTIAL, sampled), R1:M-05 (REFUTED —
see §8).** Claim: two StoreSet-training paths — IEWControl→IQ forward vs
LSQ-internal/direct. Evidence (verified half): Parent W7 :69
`violation(store_vsq_id, load_pc)` → StoreSetCL; Parent §3.5 :204 "StoreSet
trains per PRESENTED payload". Not located: the IEWControl→IQ forward path
for StoreSet training (IEWControl's violation input :88 feeds squash
origination, not an IQ training forward). **Verdict: PARTIAL.** Only the
LSQ-internal path is verified; the "two paths" premise is half-verified. Fix:
either locate and state the second path or strike it (do not assume it exists).

**C-B12 | MINOR | Sources: R1:m-23 (VALID).** Claim: `ic_drain` "until
released" with no release signal named. Evidence: FUPool :168–174:
"`ic_drain` … until released" — no release signal named; "may instead read
state directly" for `fu_drained`. **Verdict: VALID.** Fix: name the release
signal/condition.

**C-B13 | MINOR | Sources: R1:m-09 (VALID).** Claim: two per-commit seqNums
to Rename. Evidence: Commit :123 `bc_done_seqnum` "latest retired OR
squashed"; :134 `bc_rename_commit_seqnum` "last committed"; :311 "broadcast to
Fetch/BAC, IEW, Rename". **Verdict: VALID.** Two wires carrying near-identical
quantities with no stated distinction. Fix: state the distinction or merge.

**C-B14 | MINOR | Sources: R1:m-35 (VALID).** Claim: `rob_squash_walk_start_seqnum`
stale name. Evidence: ROB :51 `rob_squash_walk_start_seqnum` (SeqNumWidth
context). **Verdict: VALID.** Fix: rename to the current convention.

## §3. Theme C — DTLB / translation / routing / LoadUnit

**C-C01 | BLOCKER | Sources: R1:B-04 (VALID).** Claim: `dtlb_resp` carries
tag only but tables are keyed `(is_sq, tlb_hint)`; tag cannot name one cflow;
no `lq_idx`→`lrq_idx` map. Evidence: DTLBProbe §1.3: `dtlb_resp(tag, paddr,
fault, miss)` — tag only, no hint; §3.2 handler writes
`state_pending_pa[(is_sq, tlb_hint)]` though `dtlb_resp` carries no `tlb_hint`;
§1.1: `tlb_hint := lrq_idx` (load) while tag `idx = lq_idx`; §2: tables keyed
`(is_sq, tlb_hint)`. **Verdict: VALID.** The DTLB→Probe leg cannot index the
identity-keyed tables: decoding tag yields `(is_sq, is_frag1, lq_idx)`, not
`lrq_idx`. (The Probe→Parent `translate_result` leg is fine — 8 fields incl.
`tlb_hint`+epoch.) Fix: carry the routing key on `dtlb_resp` or state the
tag→key decode (architect decision).

**C-C02 | MAJOR | Sources: R1:B-05 (PARTIAL).** Claim: second
`translate_req` under the same hint overwrites epoch; first response echoes
the new era; consumer accepts a pre-invalidation result as fresh. Evidence:
DTLBProbe §3.1 step 1: `state_in_flight[(is_sq, tlb_hint)] = {…}` —
unconditional overwrite, no guard/assert; §2: "pair is unique per in-flight
request by construction … transaction slot is never shared"; §3.1: G-16 "the
requester's id … is held until the response this request issued has landed and
been matched-and-dropped". **Verdict: PARTIAL.** Surviving: unconditional
overwrite + no duplicate-in-flight assert/guard at §3.1. Not surviving: the
stale-accept scenario as a live exploit — it requires violating the G-16 hold
the spec itself states. Owed is the assert/guard, not a new mechanism.

**C-C03 | MAJOR | Sources: R2:5.9 (VALID).** Claim: Block E3 probe ports carry
`memory_type` at both ends; DTLBProbeCL's rows omit it, while DTLB :239 says
E3's `memory_type` is unaffected by the strike. Evidence: Block :314
"`VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr,
memory_type)` — E3"; DTLB :75 "`dcache_va_probe_req(tag, vaddr)`"; DTLB :76
"`dcache_va_probe_pa(tag, paddr)`"; DTLB :239 "E3's `memory_type` on
`VAProbeReq`/`VAProbePA` (Block §3.4) is unaffected by the strike."
**Verdict: VALID.** Fix: add `memory_type` to the DTLBProbeCL rows.

**C-C04 | MINOR | Sources: R1:m-16 (PARTIAL).** Claim: bare `L1_LAT`/`L2_LAT`
tokens with no alias stated. Evidence: tokens occur at LQCore :639–640,
LoadUnit :314. **Verdict: PARTIAL.** Both occurrences are in struck/tombstone
text; live text uses `L1_HIT_LAT`. Surviving: struck text retains tokens a
reader can mistake for live aliases. Fix: annotate the struck occurrences as
aliases-or-dead (or leave, with the tombstone rule stated).

**C-C05 | MINOR | Sources: R1:m-11 (VALID).** Claim: two `translate_resp`
send sites, no mutual-exclusion gate. Evidence: DTLBProbe :135–136 probe-miss
`translate_resp` send; :148 walk-completion `translate_resp` send; no
mutual-exclusion gate in the shown §3.3/§3.4 text. **Verdict: VALID.** Fix:
state the exclusion (or that the two sites cannot coincide).

**C-C06 | MINOR | Sources: R1:m-13 (VALID).** Claim: miss treated as a
`translate_result` outcome though delivered via the miss arm. Evidence:
LoadUnit :41/:135: miss listed among `translate_result` outcomes; DTLBProbe
§3.1: miss arm delivers via the miss path (not `translate_result`). **Verdict:
VALID.** Fix: align the outcome list with the delivery arm.

**C-C07 | MINOR | Sources: R1:m-17 (VALID).** Claim: fault arm includes
`memory_type` but `classify()` is never reached on fault. Evidence: DTLBProbe
§3.2 step 2: fault arm includes the `memory_type` field; `classify()` is
called only on the hit path — never reached on fault. **Verdict: VALID.** Fix:
state whether the fault arm's `memory_type` is classified or pass-through.

**C-C08 | MINOR | Sources: R1:m-21 (VALID).** Claim: probe groups sum to 5,
census is 7; extra 2 unassigned. Evidence: DTLBProbe :44 `DTLBPorts = 7`
("replaces the earlier ≤ 5"); :55–58 probe groups LQ = `DcacheReadPorts`
(3), SQ = `storeAddrPorts` (2) sum to 5; census 7 with the extra 2 (vector
STA + entry-driven re-translation) unassigned to groups. **Verdict: VALID.**
Fix: assign the extra 2 to groups (or state they share).

**C-C09 | MINOR | Sources: R5:M-B8 (PARTIAL, split by port).** Claim: three
orphan ports — `force_virt`, `dcache_va_probe_resp`, `l1_data` — zero
consumers / zero carrier. Evidence: `force_virt` confirmed orphan on the LSQ
side (StoreUnit :68, LoadUnit :72 lack it; DTLBProbeCL :42 default only);
`dcache_va_probe_resp`: no sub-block consumer, but Block :308 declares it as
an LSQ in-port; `l1_data`: no consumer read found, but Parent :67 lists the
tuple. **Verdict: PARTIAL.** Only `force_virt` is a true orphan; the other
two are declared/listed without a consumer read. Fix: either wire a consumer
or mark the declarations as reserved/future.

**C-C10 | MAJOR | Sources: R2:5.23 (VALID, all five), R1:m-19 (VALID),
R5:M-E30 (VALID).** Claim: five undefined carriers on normative predicates:
`flushed[i]`, `same-cycle-cancel`, `data_valid` producer, two Nack owners for
RAR admission, `lq_free_edge`. Evidence: RAW :113 "`need_check[i] =
allocated[i] ∧ is_after(…) ∧ datavalid[i] ∧ ¬flushed[i] ∧
¬revoking_this_cycle[i]`" — no `flushed` field in RAW §2, no writer (also R1
m-19: RAW §3.3 P0 `¬flushed[i]` at :113; §2 field table lists no `flushed`);
RAR :89 "`need_enqueue = req.valid ∧ is_after(req.lq_idx, ld_wb_ptr) ∧
¬same-cycle-cancel`" — defined nowhere; RAR :43 `alloc_and_query` payload
includes `data_valid` from LoadUnit s2; LoadUnit never states how s2 computes
it; RAR :56 "`rar_full` | LoadUnit s2 (Nack → `C_RAR`) | `free_count < 2 ×
LoadPorts`" vs RAR :92 "if `need_enqueue ∧ ¬free_list.can_allocate(offset)` →
the request Nacks" — two Nack owners disagree at `free_count = 2·LoadPorts −
1`; LRQ :167 "delivers the `lq_free_edge(lq_idx)` condition" (also R5 M-E30:
grep `lq_free_edge` in Parent: 0 hits; VLQ :213 references it) — no
port-table row and no Parent mesh row. **Verdict: VALID.** Fix: define each
carrier (field + writer + row) or remove its use.

**C-C11 | MAJOR | Sources: R2:5.28 (PARTIAL: (a) PARTIAL, (b) VALID, (c)
PARTIAL).** Claim: (a) `tlb_walk_done` = epoch level in §1.2a/W16 but
outstanding-set-empty aggregation in §2 and Block §6.7. (b) Per-tid
outstanding-translate counter has no §2 row, no increment/decrement rule, no
§3.4 publication row, yet feeds `tlbi_sync_comp`. (c) W4 and W4b fire the same
1-call/cycle RAW port from two rows with no same-cycle arbiter. Evidence: (a)
Parent :78 (W16) "**tlb_walk_done[tid] epoch publication**"; Parent :112
"`state_tlb_walk_epoch[tid]` | … **the `tlb_walk_done` epoch** … incremented
~~at each **walk-drain event** …~~ **at each TLBI mark**"; Block :428 "(ii)
**`tlb_walk_done[tid]` itself is a per-tid monotone epoch LEVEL**, not a
pulse". (b) No §2 row for a per-tid outstanding-translate counter exists
(only the struck mention at Parent :112); Block :318 "`tlbi_sync_comp` …
asserts at zero stale entries across LRQ/PSQ/ORB". (c) Parent :87 (W4b)
"**single shared call taken by three producers** … so the one-call bound is
a capacity statement" — no arbiter/priority named; RAW §3.3 :133 mentions a
"merged call of up to `P0Slots` contributors" (P0 merge, not a W4/W4b
arbiter). **Verdict: PARTIAL.** (a) The "two signals" framing overstates: the
aggregation meaning survives only as STRUCK text at Parent :112; the live
meaning is the epoch level everywhere — the defect is struck-text ambiguity.
(b) Confirmed: the counter the struck text presupposes has no live state row.
(c) Missing-arbiter confirmed; "loser silently drops" NOT established — RAW's
P0 merge may absorb same-cycle collisions. Fix: (b) add the counter row or
restate `tlbi_sync_comp` without it; (c) name the arbiter (or state P0 merge
absorbs collisions).

**C-C12 | MAJOR | Sources: R2:5.20 (VALID, all four).** Claim: four
normative gaps in StoreUnit: (1) undeclared cross-child read of
`state_tlb_walk_epoch`; (2) no source for STD `entry_id`; (3) `set_can_wb`
misattributed; (4) TLB-table-full RETRY arm has no state/bound. Evidence:
(1) StoreUnit :141 "the **`epoch` check compares the response's stamp
against the CURRENT published `state_tlb_walk_epoch[tid]` level**"; StoreUnit
§1.3 "Own reservation registers …; the committed redirect register …;
**nothing else**"; LoadUnit :92 declares `state_tlb_walk_epoch[tid]` in its
§1.3. (2) StoreUnit :158 scalar accept calls `write_data(tid, entry_id, …)`
with no stated source for `entry_id`; :180–:181 "the loop reads the element
set the entry it is routing ALREADY HOLDS … **not** a uop-level map and
**not** via any VSQ link-head indirection"; no §2 field stores an `entry_id`
resolver. (3) StoreUnit :198 "`set_can_wb` (this block's only influence on
drainability, via the VSQ's retire walk)"; StoreUnit §1.2 has no `set_can_wb`
output; VSQ :137 "Fire `set_can_wb(tid, vsq_id)` per retired entry" (§3.2
#1b). (4) StoreUnit :120 "a **full** table returns **no** id and the pass
takes the RETRY arm stated below" — no RETRY-arm text exists anywhere else
in StoreUnit; no §2 retry/hold field. **Verdict: VALID.** Fix: declare the
read (1), the resolver (2), the firer (3 — VSQ retire walk per the
evidence), and the RETRY arm/state/bound (4).

**C-C13 | MAJOR | Sources: R2:5.29 (PARTIAL).** Claim: W3's timing cell says
"combinational within the pass"; all three callees describe registered
responses consumed at s3. Evidence: callees register responses (RAR :50, RAW
:52, PSQ :57/:180) vs Parent W3 :64 "combinational within the pass".
**Verdict: PARTIAL.** W3 plausibly governs the calls; the defect is
underspecification (call vs response timing), not a flat contradiction. Fix:
state call timing and response timing separately in W3.

**C-C14 | MAJOR | Sources: R1:M-25 (VALID).** Claim: s2 fan-in unspecified.
Evidence: LoadUnit §3.1a #3: "THIS BLOCK IS THE ASSEMBLER OF THE PER-CYCLE
UNION (LOD-7)" for `generation_alloc`; §3.3 #2: query bundle "RAR
`alloc_and_query`, RAW register, PSQ `forward_query` — one call each (I5)"
— per-pass, with no per-cycle union assembler for the LoadPorts instances'
s2 queries. **Verdict: VALID.** Generation assembler explicit, s2 assembler
absent. Fix: state the s2 per-cycle assembler (or that none exists because
each instance is independent).

**C-C15 | MAJOR | Sources: R1:M-28 (PARTIAL).** Claim: LoadUnit ordering gate
omits `sq_empty` / `mdp_wakeup` disjuncts LRQ wake includes. Evidence:
LoadUnit §3.3 gate: C_SO (`rob_head`), C_ST (`drain_frontier`), C_MA
(`st_addr_ready` frontier) — no `sq_empty`/`mdp_wakeup`; LRQ §3.2: C_FF wake
`is_not_before(data_ready_frontier, block_ref) ∨ sq_empty`; C_MA has
`mdp_wakeup` event input. **Verdict: PARTIAL.** Literal omission confirmed.
Not surviving as "different pass sets": the two are different gates
(generation-time gate vs LRQ replay-wake table for resident waiters) — no
evidence a pass is admitted by one and wrongly held by the other. Fix: state
whether the generation gate needs the disjuncts.

**C-C16 | MAJOR | Sources: R1:M-24 (VALID).** Claim: row 3 can revoke a RAR
registration whose `alloc_id` does not exist yet. Evidence: LoadUnit §3.4 row
3: "Replay … revoke this pass's RAR/RAW registrations"; row 5b: "data
available but the RAR response slot is not yet valid … Hold … until the slot
is valid"; rows evaluated in order (row 3 before 5b); RAR §1.1:
`revoke(tid, entry_ids ≤ LoadPorts)` — entry_ids come from the query
response; RAR resp: `alloc_id: RarIdxW or None`, staged queries answer a
cycle later. **Verdict: VALID.** Fix: order row 3 after the response is valid
(or state revoke of a not-yet-allocated id is a no-op).

**C-C17 | MAJOR | Sources: R1:M-23 (VALID).** Claim: first-pass IO/device
loads bypass the LRQ head-gate. Evidence: LRQ §3.3: candidates exclude
`head_gated` (IO/device head-gate; `test_io_dev_head_gate`); LoadUnit §3.3
#3: "An NC pass issues its single `dcache_load_pa_req` immediately — NO head
hold in this block"; LoadUnit :183: "NC head hold DELETED … the IO/device
head wait is the LRQ's head-gated selection (LRQ §3.3)". **Verdict: VALID.**
Fix: state explicitly whether the head-gate applies to first selection or
only to re-issue (the current text leaves the first pass ambiguous).

**C-C18 | MAJOR | Sources: R4:F5 (VALID).** Claim: `xlate_epoch` carries two
distinct roles (PSQ entry's stored F1-B re-fire dedup key vs the struck
consumption-gate operand) and the Block never disambiguates. Evidence: PSQ
:289 "**Once per (`cflow`, `epoch`) (ADR §14 F1-B):** the §3.9 deferred fire
(site 3) fires once per (`cflow`, `epoch`); the `xlate_epoch` rewrite above
is what makes the rule evaluable from the entry's own state."; PSQ :125 (§2)
"`xlate_epoch` | `0` | `write_addr` … **The epoch of the translation this
entry's address fields came from**"; StoreUnit :141 "~~the **`xlate_epoch`
compare** is against the entry's stored `xlate_epoch` (PSQ …". **Verdict:
VALID.** Fix: one disambiguation sentence (stored dedup key vs struck gate
operand).

**C-C19 | BLOCKER | Sources: R5:B-10 (VALID).** Claim: after a TLB miss, the
retry-success path never re-sets `addrValid`, so the :236 promotion gate and
:213 `allValid` gate can never pass and the entry is stuck in the ORB
forever. Evidence: PSQ :127 "`addrValid` | `False` | `write_addr` sets —
**except on the `nack:1` arm, which does NOT** …; clean/drain clears;
**cleared at §3.1 `write_addr`'s allocation of this slot too**"; PSQ :277
(§3.9): the retry-success path "writes the address fields (`stale-clear =
the fresh result`), **and rewrites the entry's stored `xlate_epoch` with
the new epoch**" — no `write_addr` re-invocation, no `addrValid` set; PSQ
:236 "`eligible` … = `allocated ∧ addrValid ∧ ¬no_valid_translation ∧
¬da…". **Verdict: VALID.** Fix: set `addrValid` on the retry-success path.

**C-C20 | MAJOR | Sources: R2:5.21b (VALID), R2:5.21c (VALID).** Claim: (b)
`squash(squashed_sq_idx, tid)` has no `include` argument while Parent row 8
requires the ≥ arm; `is_after` implements only >. (c) §3.3 asserts
`addr_ready` has no reader while §2 invariant #1(b) reads it. Evidence: (b)
StoreSet :51 "`squash` | `(squashed_sq_idx, tid)`" (no include); StoreSet
:124 "invalidate every entry with `is_after(entry.vsq_id,
squashed_sq_idx)`" (strictly >); Parent :160 (row 8) "the invalidation covers
the VSQ ids at or after it, per `ic_include_squash_inst`". (c) StoreSet
:114–115 (§3.3) "`addr_ready` has no reader anywhere in the set (§3.4 #2
gates `clear_lfst` on nothing at all)"; StoreSet §2 invariant #1(b) "(b)
untranslated: that entry has `addr_ready == False`". **Verdict: VALID.** (c)
is a terminological nuance (the invariant read is definitional, not
operational) but §3.3's absolute claim is still false as written. Fix: add
the `include` argument (or the ≥ arm) to `squash`; soften §3.3's "no
reader" to "no operational reader".

**C-C21 | MAJOR | Sources: R5:M-E24 (PARTIAL).** Claim: store side's only
"completely input-less" mechanism outside vectors. Evidence: StoreUnit :104
(`amo_rec` row): "**STD accept** writes `{rs2, amo_op, size, old, fired}`
(C-2)"; StoreUnit :55 (`execute_store_addr`): "`(tid, vsq_id,
vaddr_operands, size, rob_idx, pc, flags{is_sc, is_atomic, is_release,
is_cbo, cbo_class, **barrier**}, cluster_id, iq_local_id)`" — **no `amo_op`,
no `rs2`**; StoreUnit :57 (`execute_store_data`): "scalar: `(tid, vsq_id,
data, squashed=False)`" — `data` is never named `rs2`; StoreUnit :59
(`amo_old_value`): "`(sq_phys_idx, data, size)`". **Verdict: PARTIAL.**
`amo_op`: no carrier confirmed. `size`: review wrong — carried in :55/:59.
`rs2`: only unnamed `data` (:57). AMO computation still underspecified via
`amo_op` alone. Fix: carry `amo_op` on an input (and name `rs2`).

**C-C22 | MAJOR | Sources: R5:M-E25 (VALID as a missing-statement gap).**
Claim: vector cflow `translate_req` count/timing/budget undocumented —
"missing statement", not a contradiction. Evidence: StoreUnit :38 (STA s1):
"`translate_result` (3-way, E2, **epoch-checked** and **attributed by
`tlb_hint`** …); hit → the §3.2 effect set …; miss → **entry-driven** Nack
mark"; StoreUnit :125: "compute the uop's **active flows** … **with the
uop's own element range `[uop_idx·(VLEN/SEW), (uop_idx+1)·(VLEN/SEW))` as
the third term**"; StoreUnit :218: "| Vector STA: cflow compute (s0) →
allocation + RAW (s1…s1+`psLsElem`−1) | 1 cycle to the first `write_addr`;
**the uop then holds its STA pipeline for `psLsElem` cycles total**".
None of :38/:125/:192/:218 states how many `translate_req`s a vector uop
emits, when, or under what budget. **Verdict: VALID** as the review's own
downgraded framing. Fix: state the vector `translate_req` count/timing/
budget in one place.

**C-C23 | MAJOR | Sources: R2:5.2 (VALID), R5:M-E28 (PARTIAL), R2:R1
(OPEN, confirmed).** Claim: Block/StoreUnit say store `translate_req
is_frag1` = cross-line LINE INDEX (M5); PSQ §3.9 strikes it (G-31, `line_idx`
DELETED, re-issue presents 0). Evidence: Block :157 "`is_frag1 = 0` ⇒ low
line, `is_frag1 = 1` ⇒ high line"; PSQ :277 "~~`is_frag1` here is the
cross-line LINE INDEX …~~ STRUCK (ADR §20 G-31): ~~`line_idx`~~ is DELETED
… this [re-issue] presents it as 0". R5 M-E28's narrowing: PSQ :311's
sentence is confusing ("LOAD-ONLY" then store-side split + supersede) but
self-resolving, so "self-contradictory" overstates; :328's dangling
cross-ref not located. R5 §7 #13 does NOT address this claim (it refutes a
different unit-level is_frag1 claim about PSQ :328/:332). **Verdict:
VALID.** Both readings are live in normative text on the same path. (Block
:668 itself also carries the G-31 retry-presents-0 half, so Block is
internally two-voiced too.) Fix: ruling needed — line-index (M5) or
per-cflow `vaddr` (G-31); R2's R1 ruling item is OPEN.

## §4. Theme D — Parameters / arithmetic / widths

**C-D01 | MAJOR | Sources: R3:F-1 (PARTIAL), R3:G-5 (PARTIAL, dup of F-1),
R3:C-13 (VALID), R5:M-A1 (PARTIAL).** Claim: `ORBSize` stated as both
`PSQSize/4` and `PSQSize/2` for the same configuration; "scaled" has two
referents. Evidence: Block :190 (Scaled-down column): "**8** =
`PSQSize/2` (**tier override, ADR §20 G-46** — minimal only; parity/scaled
keep `PSQSize/4`)"; Block :259: "`ORBSize = PSQSize/4` **at the parity and
scaled tiers** (`MinimalLsqV2Config` takes the ADR §20 G-46 override
`ORBSize = PSQSize/2` = 8 … **the ORB formula is per-tier: `/4` for
parity/scaled, `/2` for minimal**"; Block :663: "asserting `ORBSize ==
PSQSize/4` (16 parity) / `== PSQSize/2` (8 scaled — the §20 G-46 override)";
PSQ :103: "**Value ruled: `ORBSize = PSQSize/4` … — 16 parity / 4 scaled —
the formula governs the SIZE, with the minimal-tier override `ORBSize =
PSQSize/2` = 8 (ADR **§20 G-46** …; parity/scaled keep `PSQSize/4`)";
PSQ :394: "`ORBSize` numeric value: **`ORBSize = PSQSize/4`** — **16 at
the VLEN=128 parity point …, 8 in `MinimalLsqV2Config` (`PSQSize/2` — the
§20 G-46 tier override)**". **Verdict: PARTIAL.** Surviving core: three
wording residuals — the §2.2 :190 cell (value /2 in the "Scaled-down" column
whose prose says "scaled keep /4"), Block :663 ("8 scaled"), PSQ :103 ("4
scaled"). The R5 §7 #1 tiered reading (parity 16 / minimal 8) is consistent
with :259 + PSQ :394; what is NOT consistent is :663's assignment of /2 to
*scaled*. Fix: align :190, :663, PSQ :103 to the :259/PSQ-:394 per-tier
form (minimal=/2, parity/scaled=/4); do not invent a different tier rule.

**C-D02 | BLOCKER | Sources: R5:B-01 (VALID), R2:5.14 (VALID).** Claim: the
`reserve_credits` per-cycle pair bound is stated as ≤2 in one place and ≤
`StoreInsertPorts` (=4) in another; a forced-incentive dispatch bundle
`{16,2,2,2}` needs 4 pairs/cycle, so the two readings cannot both be
implemented. Evidence: PSQ :41 "`reserve_credits` … `(tid, [(vsq_id,
nsLsElem)] ≤ 2)` | **ONE VEC CALL per cycle, up to 2 (`vsq_id`,
`nsLsElem`) pairs (bound = draw rate)**"; Parent :60 (W1f):
"`reserve_credits(tid, [(vsq_id, nsLsElem)] ≤ 2)` — two at the ruled
draw-rate width (ADR §20 G-55)"; Block :717 (M2): "`reserve_credits` is
keyed by `vsq_id` — `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`"; VSQ
:292: "payload becomes `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`";
Block :618: "dispatch a legal worst-case bundle `{MaxFlowNum, 2, 2, 2}` in
one cycle". **Verdict: VALID.** Fix: one bound — either the draw-rate width
(≤2) is the payload bound (and the bundle test changes), or the payload
bound is ≤StoreInsertPorts (and the draw-rate statement changes); architect
decides, the spec must not state both.

**C-D03 | MAJOR | Sources: R5:M-A2 (VALID).** Claim: :254 and :255 in the
same section contradict each other. Evidence: Block :254:
"`PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` — the **per-uop** bound,
**and the ONLY liveness constraint on the ORB's size**"; Block :255:
"**`PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` — the DISPATCH-BUNDLE
bound (ADR §20 G-27), which strictly dominates the per-uop bound above.**"
**Verdict: VALID.** :254 claims its bound is the ONLY liveness constraint;
:255 states a strictly dominating one. Fix: strike "ONLY" in :254 (the
bundle bound dominates).

**C-D04 | MAJOR | Sources: R5:M-A3 (PARTIAL).** Claim: three generation
bounds coexist; whole-set atomic generation + scalar s0 sum 16+3=19 > 16,
defeating "`k>MaxFlowNum` unreachable, hence no hard raise". Evidence:
Block :646 (R3/LRQ generation): "the multi-generator case (`free_count ≥
k`, k = cflows generating this cycle ≤ `LoadPorts`) never trips the hard
raise on a legal stream."; LRQ :111: "The generator holds on **`free_count
< k`** (k = the cflows it would generate this cycle, ≤ **the generation
width** = the FreeList's `alloc_width = MaxFlowNum`, §1.1) and then
allocates the **whole set atomically in one combined step**"; RAW :111
(site 1): "`FlowIssueRate = 1` …". **Verdict: PARTIAL.** Three bounds
coexist (`MaxFlowNum` LRQ :111, `LoadPorts` Block :646, `FlowIssueRate=1`
RAW :111); 16+3=19 worst case is valid arithmetic. But simultaneous
vector+scalar generation reachability is unsettled; Block :646 merely
asserts "never trips the hard raise" with no combined-bound proof. Fix:
prove the combined bound (or state the reachability assumption).

**C-D05 | MAJOR | Sources: R5:M-A4 (VALID).** Claim: violates Block §2:124
"width/capacity home" discipline ⇒ RAR :128's `N+1+RarP0Slots−1` and
`test_staged_query.py` numbers cannot be pinned. Evidence: Block :124: "No
`LSQv2_*` spec may define a local capacity/width constant; all reference
this section."; grep `RarP0Slots` in Block: **0 hits**; RAR :81:
"`rar_p0[0 … RarP0Slots−1]` with **`RarP0Slots ≥ LoadPorts`** (the
one-call worst case …)"; RAR :128: "a **staged** query readable the cycle
after **its own** scan (≤ N+1+RarP0Slots−1 …)". **Verdict: VALID.** Fix:
home `RarP0Slots` in Block §2 (value + relation to `LoadPorts`).

**C-D06 | MAJOR | Sources: R1:M-54 (PARTIAL), R5:M-A5 (VALID), R3:F-7
(VALID), R1:m-41 (PARTIAL), R1:T11 (AGREE, sampled VALID).** Claim: two
load-bearing parameters have no value: `iq_completion_port_width` and
`VectorLsIqSize` (hence `LsInstEntries` is unvalued). Evidence: Block :315:
"W = `iq_completion_port_width`, parameter, value TBD"; IQ :632: same TBD;
IQ :1290: "This spec gives it no numeric default of its own"; Block :196:
"| Vector LS dispatch entries (IQ-sourced) | `VectorLsIqSize` |
*IQ-configured* | *IQ-configured* | **SOURCED FROM THE IQ — not an LSQv2-owned
capacity**"; Block :197: `LsInstEntries = ceil((VectorLsIqSize + NSQSize) /
2)` (in-set); Block :192: `NSQSize = 16 = MaxFlowNum` (in-set); set-wide
grep: `iq_completion_port_width` occurs only at Block :315 and once in LRQ
:231 (test row); no occurrence in Block §2. **Verdict: VALID (core).**
Both values missing (TBD / no numeric default) — **architect-owed, do not
invent**. Citation correction: the `LsInstEntries` formula is at Block :195–
:197, not Block :72 as R1 cited; the /2 derivation is unexplained in-set;
"inputs outside set" (R1 m-41) is wrong — inputs are in-set. Fix: architect
supplies both numbers; spec adds the /2 derivation.

**C-D07 | MAJOR | Sources: R1:M-60 (VALID), R1:A8 (DRIFT, sampled VALID).**
Claim: two ring-distance assert bounds coexist: `< VSQSize/2` vs `<
VSQSize`. Evidence: ADR :169 (§14 R4 AMENDMENT): "State in VSQ §3.3 (R4) /
Block I19 that … span < VSQSize/2" — no strike on the bound; :284 (§20
G-18): "span < VSQSize/2* — assumed the half-ring premise this ruling
rejected, so it could not stand … span < VSQSize, derived from the liveness
gate". **Verdict: VALID.** Fix: amend §14 R4's framing to G-18a's
liveness-gate derivation, not just the number (the :169 text also states the
"half-range discipline" / "span ≥ half the ring" condition G-18a rejected).

**C-D08 | BLOCKER | Sources: R2:5.7 (VALID), R5:B-17 (VALID).** Claim: VSQ
(and VectorLSQ) use `vstart = uop_idx·(VLEN/EEW) + elem`; Block/LoadUnit/MB
use `VLEN/SEW`. G-60 rules vl/vstart SEW-unit, so the VLEN/EEW side is
wrong. Evidence: VSQ :142 "`vstart = uop_idx·(VLEN/EEW) + elem`"; VSQ :317
same; VecLSQ :143 "`vstart = uop_idx·(VLEN/EEW …`"; Block :741 "`vstart =
uop_idx·(VLEN/SEW) + elem`"; MB :81 "`[uop_idx·(VLEN/SEW),
(uop_idx+1)·(VLEN/SEW))`". R5's worked example: VLEN=128, SEW=32, EEW=8,
`uop_idx`=1, `elem`=0 → SEW formula gives 4, EEW formula gives 16; the EEW
formula makes the participation window `[16,8)` empty, so the uop vacuously
completes and silently loses the resume read. MB :22's G-60 already ruled
SEW, but the four sites were never fixed. **Verdict: VALID.** Fix: change
the VSQ/VectorLSQ sites to `VLEN/SEW` (a correction per G-60, not a new
ruling — R2's R2 ruling item is review-inconsistent on this point).

**C-D09 | MAJOR | Sources: R5:M-E31 (PARTIAL), R2:5.31 (REFUTED by
coordinator — see reasoning).** Claim: clamp-vs-reject contradiction +
"3-bit field can express 8" arithmetic error. Evidence: VectorLSQ :79:
"`uopNum` is … Block §2.1's `uopNum` = `min(max(1, LMUL×EEW/SEW, LMUL) ×
(nf+1), 8)`"; Block :171: "**Uops per vector instruction** … **reject, not
a clamp** … the earlier 'the decoders re-encode … and the field clamps'
derivation is **withdrawn as the basis**"; Block :172: "| `uopNum_max` | 8 |
The `uopNum` ceiling — the largest value the **3-bit `uopNum` field** can
express at decode (`maxSplitUopNum = 8`, XS §4.3.1)". **Coordinator
adjudication:** R2:5.31 claimed "no `min(…,8)` clamp in VecLSQ §2" (grep
`min(max(1` finds no clamp) — that is wrong; the `min(…,8)` is present at
VectorLSQ :79 as quoted above. R2:5.31's REFUTED verdict is therefore
overturned; the clamp-vs-reject defect stands via R5 M-E31. **Verdict:
PARTIAL.** Surviving: (i) VectorLSQ :79 states the `min()` clamp form
unconditionally while Block :171 rules reject-not-clamp (on legal inputs
they agree, since the legality precondition makes `min()` a no-op — but an
implementer reading only VectorLSQ builds a clamp); (ii) Block :172's "3-bit
field can express 8" is arithmetically wrong as a statement about the
field (3 bits hold 0–7); the intended meaning (maxSplitUopNum=8 as a count)
is clear from context. R5's "`VLENB/8 = 16` not located" sub-claim: not
located at VectorLSQ :87, recorded as unlocated, not an error. Fix: align
VectorLSQ :79 with Block :171 (drop the `min()` or mark it as the
legal-range statement, not a truncation); fix the :172 wording.

**C-D10 | MAJOR | Sources: R2:5.18a (VALID).** Claim: ORB data-only entries
take 0 credit, so credits do not meter ORB occupancy; 16 pre-STA vector
stores reserving `nsLsElem`=2 fill all 16 ORB slots while `free_credits`
still reads 48; no ORB-full rule exists. Evidence: PSQ :103 "`ORBSize =
PSQSize/4` … 16 parity"; PSQ :223 "an **ORB data-only** entry never reaches
this cursor … so it contributes no pop-credit (§14 G-9)"; PSQ :102
"`free_credits` | `PSQSize + ORBSize`" (= 80 parity; 80 − 16×2 = 48).
**Verdict: VALID.** Fix: state an ORB-full rule (or prove ORB occupancy is
bounded by the credit count — it is not, per the arithmetic above).

**C-D11 | MAJOR | Sources: R2:5.24 (VALID).** Claim: shared FreeList
`do_allocate` is 1/cycle, but PSQ must confirm up to 3 allocations/cycle
(one per `write_addr` call, bound ≤ `storeAddrPorts + VStoreAddrPorts` = 3);
the `count ≤ alloc_width` escape is forbidden for PSQ (one `do_allocate(1)`
per `write_addr`). Evidence: LQSupport :32 "`do_allocate` | … | 1/cycle,
`count ≤ alloc_width`"; LQSupport :169 "one `do_allocate(1)` per `write_addr`
call"; LQSupport :26 "PSQ [STA-time per-cflow allocation]"; Parent :65 (W4)
"bound **≤ storeAddrPorts + VStoreAddrPorts calls/cycle**"; Block :226
"`storeAddrPorts` | 2". **Verdict: VALID.** Fix: reconcile the 1/cycle
shared primitive with the 3/cycle PSQ demand (per-call allocation vs
batched — architect decides the mechanism).

**C-D12 | MINOR | Sources: R2:5.36d (VALID).** Claim: MB cflow return
beat/fault bounds ≤ `LoadPorts` vector cflows have no derivation.
Evidence: MB :51 "cflow return beat | … | ≤ LoadPorts vector cflows"; MB :52
"cflow return fault | … | ≤ LoadPorts vector cflows" — no derivation
(`LoadPorts` = scalar count, Block §2.3 = 3). **Verdict: VALID.** Fix: derive
the bound (or state it as an assumption).

**C-D13 | MINOR | Sources: R2:5.36c (VALID, as a restatement residue).**
Claim: `VLoadPorts` accept bound restated at three sites. Evidence: Block
:235 "`VLoadPorts` | 1 | **the shared vector-dispatch budget**"; VecLSQ
:159 "per-cycle accept bound | **≤ `VLoadPorts`** … `execute_vec_load` ≤
`VLoadPorts`, `execute_vec_store` ≤ `VStoreAddrPorts`"; MB :49
"`alloc_slot` | … | ≤ `VLoadPorts`". **Verdict: VALID** as a restatement
residue (no single home). Fix: cite-only from one home.

## §5. Theme E — Store / PSQ / ORB / VSQ mechanisms

**C-E01 | BLOCKER | Sources: R5:B-09 (VALID).** Claim: under Block :44, a
`has_exception` entry never gets `canWB` ⇒ head wedges forever; PSQ :213's
`(allValid ∨ …)` disjuncts are dead; two sites carry false invariants with
test obligations. Evidence: Block :44: "`allValid := addrValid ∧ dataValid`
… `canWB` (R1's retire mark) is never set for a uop whose cflows are not
`allValid`."; Block :67 (`canWB` row): "the walk fires only when the uop is
`executed` ∧ its cflows are PSQ-resident ∧ its RAW has completed" — no
allValid/dataValid term; PSQ :213: "Entry eligibility at the cursor:
`allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)`".
**Verdict: VALID.** Fix: align :44 with :67 (drop the allValid gate) or
with :213 (make the disjuncts live) — one rule.

**C-E02 | BLOCKER | Sources: R5:B-11 (VALID).** Claim: head-mark + walker
propagation vs one-shot set are two different behaviors; the §6 test must
fail; if the head is popped first, successors permanently lose `canWB`
(unrecoverable wedge). Evidence: PSQ :305: "**Intra-pass order
(`@update_once`, det=1):** (1) `redirect_clean`; (2) drain engine …; (3)
`mark_stale` …; (4) `write_addr`/`write_data` …; (5) `set_can_wb`; (6)
frontier-fact walks …; (7) `forward_query` …; (8) ORB promotion/swap …;
(9) `@update_ff`." — no walker step; PSQ :188: "a **background scanner —
the walker, NO FIFO** — propagates it down the link list … **the walker
runs on its own schedule**"; PSQ :132 (`canWB` row): "`set_can_wb` (**sole
setter**, R1's rob-keyed hea…". **Verdict: VALID.** Fix: place the walker in
the §3.5 intra-pass order (or state it runs outside the pass with the
pop-ordering guarantee).

**C-E03 | MAJOR | Sources: R4:F1 (VALID), R5:M-E27 (PARTIAL).** Claim: the
Block's normative statement of the VSQ FREE/DEALLOC advance inputs was never
updated with ADR §20 G-42's third landing; Block says TWO triggers, VSQ has
three. Evidence: Block :550: "**The advance takes TWO TRIGGERS (ADR §20
M3):** (a) the `uop_drained(tid, vsq_id)` edge … and (b) the **RETIRE
edge** for an entry with **no cflow link list**…"; Block :812 (§8 M3 row):
"the FREE/DEALLOC advance takes **two triggers** — the `uop_drained` edge …
**and the RETIRE edge**…"; VSQ :108 (§3.2 #1a): "TWO triggers, ADR §20 M3,
**plus §20 G-42's THIRD LANDING the same advance consumes: the
cancel-MARKED entry's ASYNCHRONOUS physical free**, echo-drop-paced —
without it `state_dealloc_ptr` wedges behind a marked hole". R5 M-E27's
narrowing: Block :550 cites the mechanism home (VSQ §3.2 #1a), so the
direction (Block undercounts) is supported but the Block text itself is the
defect. **Verdict: VALID.** Fix: add landing (c) to Block §6.2 step 6 and
the §8 M3 row.

**C-E04 | MAJOR | Sources: R2:5.13 (VALID).** Claim: the
zero-participation-store rule is derived in ~nine separate places; the only
`psLsElem > 0` definition is in Parent §3.4, not at the frontier's home.
Evidence: Parent :195 "`(with store bytes)` = the SETTLED cflow count
`psLsElem > 0` (ADR §20 G-12 — the reading PSQ §3.8 rules …; this section
is the rows' publication home)"; PSQ :271: "Zero-participation store — the
`psLsElem = 0` reading of the three carve-outs"; mention counts for
"zero-participation": Block 10, VSQ 13, MB 12, PSQ 6, StoreUnit 6, TB 6,
VecLSQ 6, VLQ 6, Parent 4, StoreSet 2, RAW 1, LRQ 1. **Verdict: VALID.**
Fix: cite-only from Parent §3.4 (see also §7H, R2 cluster C2).

**C-E05 | MAJOR | Sources: R2:5.5 (VALID).** Claim: Block states the
admission conjunction unqualified (scalar stores included); Parent states
it only under "Vector variant (E4a)"; VSQ says the qualifier is the point.
Unqualified Block form lets a scalar store take the NSQ-slot-free escape
into a vector-only structure. Evidence: Block :72: "admission is `VSQ-free
∧ (NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ (avail ≥ nsLsElem ∨
NSQ-slot-free)`" (no qualifier); Parent :124–:125: "2. Vector variant (E4a)
… the conjunction is evaluated per request…"; Parent :122 scalar: "a
`free_credits` reading below `nsLsElem` stalls the scalar IQ path (the NSQ
is vector-only)"; VSQ :100: "the parent's **vector-store** conjunction (the
qualifier is the point: the NSQ terms exist only for a vector store…)".
**Verdict: VALID.** Fix: qualify the Block :72 conjunction as vector-only
(or state the scalar form separately).

**C-E06 | MAJOR | Sources: R2:5.8 (PARTIAL).** Claim: drain barrier
disagreement — PSQ :267 `drained` has no barrier term; Parent :184
`drain_frontier` holds at barrier entry. Evidence: PSQ :267 vs Parent :184
as cited. **Verdict: PARTIAL.** The drain-barrier disagreement is real, but
the `retire_ready` "subsumed" sub-claim was not found anywhere. Fix: add
the barrier term to `drained` (or state why the two differ).

**C-E07 | MAJOR | Sources: R3:L-8 (VALID), R3:D-16 (VALID, do-not-merge).**
Claim: "subsumes" undefined and apparently contradicted — §0:54 says
`visibility` subsumes `st_addr_ready`, but I17 routes `C_MA`→`st_addr_ready`
and `C_SMF`/`C_RAW`→`visibility`, with a stated reason they differ; keep
both predicates (genuinely different). Evidence: Block :54: "`visibility`
**subsumes** `st_addr_ready` for its consumers — one condition covers …";
Block :88 (I17): "`C_MA` waits on **`st_addr_ready`** …; **`C_SMF` waits
on `drain ∨ visibility`** …; `C_RAW` waits on **`visibility`** … **A
PSQ-resident store whose RAW check is still in flight satisfies
`st_addr_ready` but NOT `visibility`** — so a `C_SMF`/AMO-DRAIN reader
routed through `st_addr_ready` would clear its wait up to 3 cycles (RAW
P0–P3) early". **Verdict: VALID.** Fix: define "subsumes" (or strike it)
and add the guard sentence: `visibility` is strictly stronger;
substituting it for a `C_MA` wait is safe but pessimises by up to 3 cycles.
Do NOT merge the predicates.

**C-E08 | MINOR | Sources: R3:D-15 (VALID, evidence; merge is a
recommendation).** Claim: the `sta_done` conjunct + settled-escape is
restated per frontier row; state once, reference. Evidence: Block §0:51
(frontiers row), :52 (`st_addr_ready`), :53 (`drained`), :55
(`retire_ready`), :56 (`data_ready`), :89 (I18) — each restates the
`sta_done` conjunct. **Verdict: VALID.** Fix: single home + cites (see
§7H).

**C-E09 | NOTE | Sources: R3:D-17 (VALID, verified do-not-merge).** Claim:
`data_ready` (5th frontier) vs `retire_ready` — KEEP. Evidence: Block :56:
"a **fifth instance of an existing pattern**, not a new mechanism."; :652
tail, sub-bullet (d): "`data_ready` in particular is driven by the **data**
path alone: a store whose address is visible and whose check is complete
but whose data has not landed must hold `data_ready` **without** holding
`visibility` or `st_addr_ready` (the three are independent — a test that
cannot distinguish them proves nothing)." **Verdict: VALID** (verified
do-not-merge). No fix — recorded so the distinction is not re-litigated.

**C-E10 | MINOR | Sources: R3:C-17 (VALID).** Claim: §2.2/§2.6
`allValid`/`addrValid`/`dataValid` defined in Block §0:44–46 while §0:44
says "PSQ §2 owns the ctrl fields" — two homes, acknowledged. Evidence:
Block :44: "| `allValid` | … **`allValid := addrValid ∧ dataValid`** …
(this row is the Block-level gloss only — PSQ §2 owns the ctrl fields)";
:45: "| `addrValid` | PSQ-entry address-written flag…"; :46: "|
`dataValid` | PSQ-entry data-written flag…". **Verdict: VALID.** Fix: one
ownership statement (gloss vs owner) applied consistently.

**C-E11 | MINOR | Sources: R3:C-11 (VALID).** Claim: `sq_snap` ≡
`vsq_snap`; both spellings used (§2/§6.3 vs §3.6/§6.6). Evidence: Block
:50: "`sq_snap` ≡ `vsq_snap`: the same VSQ-id snapshot, spelled `sq_snap`
in Block §2 and `vsq_snap` on the squash path."; :305: "the squash emission
carries that ROB entry's dispatch-time frontiers **`vsq_snap`/`lq_snap`**";
:627: "both queues cancel every entry **at/after** the boundary slot's
`vsq_snap`/`lq_snap` frontier". Set-wide counts: `sq_snap` 353 / 13 files;
`vsq_snap` 72 / 6 files. **Verdict: VALID.** Fix: one spelling (or keep
both with the :50 equivalence as the single home).

**C-E12 | MINOR | Sources: R3:C-12 (VALID).** Claim: `squashed_num` vs
`squashed_sq_idx` for one quantity (frozen `ic_squash` vs StoreSetCL
`squash`); seam note present, bridged at Parent §3.2 order 8. Evidence:
Block :305: "**Seam note (PAR-23):** this frozen port spells the count
`squashed_num`; StoreSetCL §1.1's `squash` spells the same quantity
`squashed_sq_idx` — two spellings of one quantity, bridged at Parent §3.2
order 8. The frozen port is NOT re-spelled." **Verdict: VALID** (recorded
spelling pair; the seam note exists). No fix beyond the existing bridge.

**C-E13 | MINOR | Sources: R3:C-8 (VALID).** Claim: one VSQ id, three
names — `vsq_id` (dominant), `sq_idx`, `sq_phys_idx`. Evidence: Block :49:
"| `sq_phys_idx` | **The VSQ id** — one key space only (H6/C1-8)."; :132:
"| `SQIdxW` | `IdxW(VSQSize)` | the VSQ entry id (`sq_idx`, `entry_id` for
a store) |"; :296: "`→ sq_idx`"; :327: "Functional logic keys on `rob_idx`
/ VSQ id / `lq_idx` / `sq_phys_idx` / … **`sq_phys_idx` here means the VSQ
id**". Set-wide: `sq_phys_idx` 83 / 9 files; `sq_idx` 110 / 11 files.
**Verdict: VALID.** Fix: one canonical spelling with the others as
deprecated aliases (or keep with the :49 home).

**C-E14 | MINOR | Sources: R3:C-9 (VALID), R3:D-13 (VALID, merge
recommendation).** Claim: two width rows, one width — `SQIdxW` and `VsIdxW`
both `IdxW(VSQSize)`; merge into one row. Evidence: Block :132: "|
`SQIdxW` | `IdxW(VSQSize)` | …"; :133: "| `VsIdxW` | `IdxW(VSQSize)` |
the **VSQ id** — same width as `SQIdxW` (spelling unified: sub-block
specs saying `VsIdxW` mean this row)." **Verdict: VALID.** Fix: one row,
other as deprecated alias.

**C-E15 | MINOR | Sources: R3:C-10 (VALID).** Claim: three spellings of one
retire-gate fact — `raw-check-complete` / `raw_check_complete` /
`check_complete`; acknowledged at §0:48 but all three occur in normative
text. Evidence: Block :48: "**Canonical spelling (set-wide):** the
hyphenated prose fact names `cflow-resident` / `raw-check-complete`; the
symbol form `raw_check_complete` (VSQ §1.2/§1.3) and the short form
`check_complete` (VSQ §3.2) denote the same fact." Set-wide:
`raw-check-complete` 15 / 3 files; `raw_check_complete` 52 / 7 files;
`check_complete` 53 / 7 files. **Verdict: VALID.** Fix: one spelling in
normative text (keep the others in prose only, or alias them).

**C-E16 | MAJOR | Sources: R1:M-53 (VALID), R1:T7 (DRIFT, sampled VALID).**
Claim: Block §6.4a step 5 says a zero-participation store's `sta_done` ∧
residency ∧ check-complete "hold"; §8 says `sta_done` never sets.
Evidence: Block :578: "`sta_done` ∧ residency ∧ check-complete hold because
`retire_ready` excludes it from its candidate set"; :709: "zero cflows: no
`write_addr`, hence `sta_done` never sets". **Verdict: VALID.** Fix: scope
the edit to the zero-participation sentence only — do NOT touch the same
bullet's other, correct sentence ("`sta_done` HOLDS a not-yet-STA'd store at
the head", non-zero-participation pre-STA case). (Scope note from the
pre-consolidation Step-1 spot-check.)

**C-E17 | MINOR | Sources: R1:m-31 (VALID).** Claim: "1a's trigger (b)"
cited with no antecedent. Evidence: Block :578: "it then frees on 1a's
trigger (b), FREE/DEALLOC following RETIRE"; grep `1a's trigger` in Block:
only use sites (:578, :657, :709) — no defining 1a list with triggers
(a)/(b). **Verdict: VALID.** Fix: define the 1a trigger list or cite it.

**C-E18 | MINOR | Sources: R1:m-39 (PARTIAL).** Claim: zero-participation
credit-release carrier — `set_executed` vs PSQ parent fan-out row.
Evidence: Parent W19 :83: "StoreUnit / VectorLSQ → VSQ (+ the PSQ, for the
zero-participation credit release — ADR §20 G-12) … `set_executed(tid,
uop_id, fault)`". **Verdict: PARTIAL.** Parent W19 names `set_executed`
(in-set) with PSQ noted for credit release; the alleged second conflicting
description was not located; "outside set" is wrong. Surviving: the carrier
description is split across two framings without a single home. Fix: one
home for the carrier.

**C-E19 | MINOR | Sources: R1:m-40 (PARTIAL).** Claim: retire assert "holds
trivially" rests on ROB behavior outside set. Evidence: VLQ :123: "§20
G-48 adjudication … a cancel-MARKED hole holds `state_deq_ptr` — and
in-order retire cannot pass it either, so the assert holds trivially".
**Verdict: PARTIAL.** "Holds trivially" verified at :123; the leg (in-order
retire cannot pass the hole) is asserted without a cited ROB home. Not
surviving: ROB is in-set, so "outside set" is wrong — the gap is an
unstated home, not an out-of-set dependency. Fix: cite the ROB home.

**C-E20 | MINOR | Sources: R1:m-42 (PARTIAL).** Claim: G-25 asserts fail
literal/case matching. Evidence: ADR :299 asserts: "`promote-oldest` =>
`standing`; `test_orb.py` => `straddl`"; PSQ :237: "STANDING age-exchange
(ADR §20 G-25)"; PSQ :329: `test_orb.py` row exists ("full bidirectional
swap … oldest-best promotion …") — "STRADDLING-HEAD" not in the visible
window. **Verdict: PARTIAL.** Surviving: promote-oldest mismatch verified
(spec says STANDING). Not fully verified: STRADDLING-HEAD at :329 not
verified in the visible window. Fix: align the asserts with the spec's
STANDING wording.

**C-E21 | MAJOR | Sources: R5:M-E26 (VALID).** Claim: implementing §2
violates invariant #1's ⇐ direction. Evidence: StoreSet :69 (LFST row,
Set/cleared-by column): "`alloc_store` (§3.1); `clear_lfst` invalidate
(§3.4 squash, §3.4 #5 `free_store`, §3.3 step 3 translation — F3-12);
**threshold clear**"; StoreSet :106 (§3.2 #5): "when it reaches Block
§2.2's **`StoreSetClearThreshold`** …, **clear the whole SSIT** (all
invalid, strict bits included) and reset the counter."; StoreSet :77
(invariant #1): "`state_lfst[s].valid ⟺` that store is **dispatched but not
yet translated**". **Verdict: VALID.** A threshold clear invalidates LFST
entries for stores that ARE dispatched-but-not-yet-translated, breaking
the ⇐ direction. Fix: exempt untranslated stores from the threshold clear
(or restate the invariant).

**C-E22 | MAJOR | Sources: R5:M-B13 (PARTIAL).** Claim:
listener-identity conflict; the declared home has no such edge. Evidence:
VSQ :148: "**`free_store` listener (ADR §20 G-50):** the PSQ declares
itself the `free_store` listener on this FREE/DEALLOC edge; Parent order 8b
fires for squashed pre-STA uops too."; PSQ :51: "**The VSQ FREE/DEALLOC
edge's listener is StoreSetCL's `free_store(tid, vsq_id)`**"; Parent :311:
"**[g-P7 — RULED and APPLIED (ADR §17).]** The removal callee is
**`free_store(tid, vsq_id)`** and the fan-out row is **8b** (§3.2).";
Parent :163: "| 8b | **StoreSetCL** (`free_store(tid, vsq_id)`) | …".
**Verdict: PARTIAL.** The wording conflict is real (VSQ :148 "PSQ declares
itself the listener" vs PSQ :51 "listener is StoreSetCL's `free_store`").
"Declared home Parent §1.2b" sub-claim not located in any cited text.
Fix: one listener-identity sentence (StoreSetCL is the listener; PSQ
declares the edge — or vice versa, architect decides).

**C-E23 | MINOR | Sources: R3:G-7 (VALID).** Claim: the `a` subsection
appears AFTER the `b` subsection (lines 149, 160, 190). Evidence: VSQ :149:
"### 3.3 Redirect cancel & recovery…"; :160: "### 3.3b The no-alias
condition — the RING-DISTANCE BOUND…"; :190: "### 3.3a `sq_snap` (R1 — the
pre-own-reserve frontier)". **Verdict: VALID.** Structural only. Fix:
renumber §3.3a before §3.3b.

**C-E24 | MINOR | Sources: R3:G-6 (VALID, evidence; banner is a
recommendation).** Claim: two acceptance gates are declared red while §0
reads as gated; recommend a one-line status banner in §0 listing which of
I1–I20 / Gates 1–4 are met vs declared-pending. Evidence: Block :79 (I8):
"**STATUS: PENDING F-56 — this invariant is a REQUIREMENT, not a met
gate.**"; :638 (Gate 2): "*(Measured status note: at this pass the tool is
not yet green — … the only Block-named row (`W19b`) is UNRESOLVED both
before and after this pass … so no comparison runs against a Block row;
this row states the acceptance line, not a claim that today's run
passes…*". **Verdict: VALID.** Fix: the §0 banner (editorial).

**C-E25 | NIT | Sources: R3:C-16 (VALID).** Claim: §4 sub-block map
numbering runs 3,4,…,15 then `2` (TestbenchInjection) last. Evidence:
Block :453–:465: rows numbered 3,4,5,6,7,8,9,10,11,12,13,14,15; :466: "|
2 | [LSQv2_TestbenchInjection_Spec.md](…) | harness obligations … |".
**Verdict: VALID.** Fix: renumber.

**C-E26 | MINOR | Sources: R3:C-15 (VALID).** Claim:
`TestbenchInjection` does not follow the Variant B §-shape; §§1–4 are
injector/PMA/stub/responder, not Interfaces/State/Functionalities/Timing;
Block §0:30's deviation covers §0 shape but not this. Evidence: TB
headings: "## 1. RAR Release Injector (V2)" (:31); "## 2. PMA Injection
(V11)" (:47); "## 3. Vector Uop Stub (V14…)" (:59); "## 4. Responder
Obligations (…)" (:126). Block :30: deviation (a) covers "§0 is 'Concepts
and Invariants (normative)' in this Block spec and 'Inherited Frozen
Decisions' in the sub-block specs" — §0 shape only; no §1–§4 shape
deviation for TB is declared there. **Verdict: VALID.** Fix: declare the
TB §-shape deviation (or reshape TB).

**C-E27 | MINOR | Sources: R3:C-14 (VALID).** Claim: variant-declaration
pointer missing in 2 files — `LSQParentCL` and `TestbenchInjection` do not
carry it; 12 of 14 do. Evidence: 12 files carry the verbatim line "Variant:
LSQv2 variant declared at Block §0 (Variant statement); …" (LQSupport:15,
RAR:15, RAW:15, Replay:20, LoadUnit:15, MergeBuffer:16, PSQ:15,
StoreSetCL:16, StoreUnit:15, VectorLSQ:16, VLQ:14, VSQ:15). Parent §0 (23
lines) and TB §0 (lines 11–30) contain no Variant line. **Verdict:
VALID.** Fix: add the pointer line to Parent and TB §0.

**C-E28 | MINOR | Sources: R3:L-12 (VALID).** Claim: §3.1's
"Frozen-vs-extended" preamble says scalar execute rows are "not themselves
the v2 contract … v1 frozen baseline", while the same table lists the v2
payload as its "Signature" — simultaneously baseline and contract,
disambiguation prose-only. Evidence: Block :286: "**but the scalar execute
rows are not themselves the v2 contract** — … this table's rows for
`execute_load`/`execute_store_addr` are the **v1 frozen baseline**, marked
as such."; :297: "| `execute_load` | … | **v1-frozen baseline:**
`(lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)`.
**v2 scalar payload (authority: LoadUnit §1.1) — …:** `(tid, rob_idx,
sre_id, pc, lq_idx, …)` |"; :298: same dual form for
`execute_store_addr`. **Verdict: VALID.** Fix: separate the baseline row
from the contract row (or mark which column is which).

**C-E29 | MAJOR | Sources: R2:5.27 (PARTIAL after coordinator
adjudication), R5:§7#9 (review-refuted — see reasoning).** Claim: the
recovery window disagrees with itself in three places (+ Block): §4.2
"clears the cycle the marks are written" vs §4.4 "clears the next cycle"
vs §6 test "NACK while recovering" vs Block "no stall gate at all".
Evidence: Parent :104: "marks written ⇒ `recovering` clears"; Parent :105:
"`recovering` clears the cycle the marks are written"; Parent :265
(§4.4): "`recovering` clears the next cycle and dispatch resumes";
Parent :285: "`test_recovery_stall.py` | inserts NACK while `recovering`;
re-admitted the cycle after the mark pass"; Block :588 (tail): "there is
no insert-`rdy()` stall gate during the window". **Coordinator
adjudication:** R5's adversarial review overturned this (#9) as "three
faces of one convention" (FF-write cycle / visible cycle /
test-expectation cycle). That reconciliation is plausible but is NOT
stated in the spec text — the three sentences literally say different
cycles, and nothing in the text defines the FF-write/visible distinction.
**Verdict: PARTIAL (downgraded from R2's VALID).** Surviving: the text
never states the reconciling distinction, so an implementer faces three
literally different sentences. Fix: write the FF-write/visible
distinction into §4.2/§4.4 (or align all three to one cycle).

**C-E30 | MAJOR | Sources: R2:5.25 (VALID).** Claim: Parent §1.2a claims
every cross-child read goes through the parent / "the one cross-child read
path", but the mesh lacks ≥5 read classes verified in the children
(VSQ→PSQ/RAW `age_matrix`, RAR/RAW→LoadUnit+LRQ `rar_full`/`raw_full`,
LRQ+PSQ→parent `stale_count`/`has_stale`, VSQ `vsq_free`/`empty`/
`recovering`, `lq_free_edge`). Evidence: Parent :32: "### 1.2a
Combinational-read mesh (F-12's fix; every cross-child read goes through
the parent)"; Parent :230: "the parent publishes it through §1.2a's mesh
(the one cross-child [read path])"; PSQ :87/172/310: "this structure reads
[`age_matrix`] … it does not own it"; LRQ :72: "`stale_count` /
`has_stale` | combinational read"; PSQ :60: "`stale_count[tid]` /
`has_stale[tid]` | … **the parent's read-mesh row for this export is the
parent spec's edit**"; zero hits for `age_matrix`, `rar_full`,
`stale_count`, `vsq_free`, `lq_free_edge` anywhere in Parent. **Verdict:
VALID.** Fix: add the missing mesh rows (or narrow the §1.2a claim).

**C-E31 | MAJOR | Sources: R2:5.26 (VALID).** Claim: seven child callee
edges have no parent wire row: RAR/RAW `revoke`, PSQ `alloc_tlb_txn`,
StoreUnit `set_reservation`, LoadUnit `lrq_reissue`, StoreUnit `sc_eval`,
MB `alloc_slot`, LoadUnit→MB beat/`flow_fault`. Parent table claims
exhaustiveness at 38 rows. Evidence: Parent counts: `revoke` 0,
`alloc_tlb_txn` 0, `set_reservation` 0, `lrq_reissue` 0, `flow_fault` 0;
`sc_eval` 3 hits (prose only, no W-row — StoreUnit claims "parent §3.3"
for it, Parent §3.3 has none); `alloc_slot` 2 hits (prose only, no W-row
for VectorLSQ→MB); Parent :291: "the census and the table list the SAME
38 rows"; child sides: RAR :45: "`revoke` | LoadUnit s3 (W3 return
path)"; StoreUnit :58: "`set_reservation` | LoadUnit s3"; LoadUnit :62:
"`lrq_reissue` | LRQ `reissue_out`"; LoadUnit :82–:83: "vector return-beat
scatter | MergeBuffer", "vector `flow_fault` | MergeBuffer"; MB :52:
"cflow…". **Verdict: VALID.** Fix: add the seven W-rows (or correct the
exhaustiveness claim). Note: R2 §8.2's "`alloc_tlb_txn`'s second
StoreUnit→PSQ edge" is a duplicate listing of an interface already in
§5.26's scope, not a new defect.

**C-E32 | MAJOR | Sources: R2:5.22 (VALID).** Claim: Block §7 still
requires "violations 1007/963 → near 0, cycles strictly down"; StoreSet
records that phrasing as retracted, replaced by report-only ±10% window —
which Block §7 itself carries at :673. Two incompatible acceptance texts.
Evidence: Block :600: "violations 1007/963 → near 0, cycles strictly
down"; Block :673: "**Perf window (Q-8, report-only):** same-ELF v1/v2
cycle diff per benchmark module, tolerance ±10%"; StoreSet :205: "Block
§7 rules the v1/v2 cycle comparison **report-only with a ±10% tolerance**";
StoreSet :220: "The **predictor's** ON-vs-OFF A/B is the strict comparison
…; the module cycle diff is the windowed one". **Verdict: VALID.** Fix:
strike :600's acceptance text (retracted) and keep :673's window.

**C-E33 | MAJOR | Sources: R2:5.32 (VALID).** Claim: stores take
`ls_insts[]` records (freed on `sta_acked ∧ std_trigger_delivered`) but
have no `ls_insts_free` admission term; the gate is stated for loads only,
so a store burst can over-subscribe the table. Evidence: VecLSQ :124: "for
a store instruction that is that sibling's **`sta_acked ∧
std_trigger_delivered`**"; VecLSQ :109–:110 (§3.1 #2): "**loads** — …
**and `ls_insts_free`**, this block's own record gate" (no store half);
Parent :126: "**load uop:** VLQ-free ∧ MergeBuffer-slot-free ∧
`ls_insts_free`"; Parent :125 (store uop) gives only the credit
conjunction, no `ls_insts_free`; Block :382: "a **load** uop reserves its
VLQ entry, its MergeBuffer slot **and its instruction's `ls_insts[]`
record**". **Verdict: VALID.** Fix: add the `ls_insts_free` term to the
store admission gate (or state why stores cannot over-subscribe).

**C-E34 | MAJOR | Sources: R5:B-19 (PARTIAL).** Claim: a normal store
sequence can trip a hard raise; 7 shape fields have no reader (deletable
redundancy). Evidence: VectorLSQ :116: "the uop shape it needs — `vecMode`,
`eew`, `nf`, `vl`, `vstart`, `nsLsElem` — reaches the Vector-LDU on the
`execute_vec_load` payload itself (ADR §20 M4, §1.1), **so this block's
record is never consulted for it**"; VectorLSQ :155: "Nothing is read from
the record on this edge — the uop shape rides the accept's own payload …
**the record holds the config its siblings still read**"; VectorLSQ :118:
"the record frees **when the instruction's LAST uop frees** … **"LAST" is
t…". **Verdict: PARTIAL.** Store-side gate gap confirmed:
`ls_insts_free` only in load conjunction (Parent :126, Block :261
load-side-only) while stores also latch (VectorLSQ :110), landing on
Parent :128 tripwire; shape rides the execute payload (VectorLSQ :116).
But "self-negation" overstates: :116 is shape-scoped, :155 edge-scoped,
and `uopNum` IS read at free (:118). Fix: add the store-side
`ls_insts_free` term (same gap as C-E33, store half); the 7 shape fields'
readers need a ruling (delete vs keep as record).

**C-E35 | MAJOR | Sources: R3:F-5 (PARTIAL).** Claim: shared squash-mark
rule stated in three normative homes, one of which (the declared home)
denies it. Evidence: LQSupport :130: "**Scope:** this rule is shared by RAR
and RAW only. … RAR §0/§1.1 and RAW §0/§1.1 cite this section and state
only their structure-specific pointers."; RAR :104: "2. **Squash (the
mark):** … **`entries[i].rob_idx ≥ boundary_rob_idx` when `include_inst`,
strictly after when `¬include_inst`**"; RAW :105: identical text; RAR :46:
"the entry-side test is **`entries[i].rob_idx ≥ boundary_rob_idx` when
`include_inst`**, strictly after when `¬include_inst`"; RAW :48:
identical; RAR :167 / RAW :166: §6 rows restate both comparison arms.
**Verdict: PARTIAL.** Core confirmed — the comparison is restated verbatim
in §3, §1.1, and §6 of both consumers, contradicting the home's "state
only their structure-specific pointers". The review's compliance count is
wrong (it says 2 of 4 sites per file comply; in fact :46/:48 ALSO restate
the comparison, so only 1 of 4 sites per file (§0) is pointer-only) — the
finding is stronger than the review states, not weaker. Fix: make the
consumers cite-only (or restate the home's denial).

**C-E36 | MAJOR | Sources: R3:F-4 (VALID), R3:D-19 (VALID, pointer to
F-4).** Claim: amendment history is carried inline in normative rows,
often repeated in 3–4 places; superseded text rivals live text; this is
the mechanism that produced C-D01. Evidence: Template B.3: "Supersession:
`**SUPERSEDED** (ADR nnnn; was: {old rule})` — keep the old text struck by
the marker". LQSupport :49: "~~**Why the dynamic form is the binding
one…~~ **[STRUCK (C20)…"; :169: "~~…assert the ONE dynamic conservation
invariant…~~ **[RESCOPED (coverage-audit C20)…"; :174: "~~**H25/PT-H25** —
the credit/free-list relation is **ONE invariant in ONE spelling…~~
**[STRUCK (coverage-audit C20 — same strike as §1.1a/§6)…"; :184: "[C20
— …] … Sites carrying the strike: §1.1a, §6's `test_psq_orb_freelist.py`
row, §7's H25 sentence, this entry."; Block :65 carries the struck mod-4
quadrant paragraph. **Verdict: VALID.** The four-copy C20 repetition is
exactly as claimed (the §8 entry itself enumerates the four sites).
Inline struck history is pervasive and template-permitted. The causal claim
"this mechanism produced C-D01" is interpretive, not text-provable, but
the structural finding stands. Fix: move amendment history out of
normative rows (appendix/changelog) — editorial, architect-owned scope.

**C-E37 | BLOCKER | Sources: R5:B-20 (VALID).** Claim: `write_addr` (M6)
delivers `psLsElem` (≤16) cflows one per cycle; after the 1st cycle the
four frontiers' universal quantifiers are already satisfied ⇒ same
vacuity hole M1 once closed, and §6 `:330` proves the intermediate state
reachable. Evidence: PSQ :294: "the uop-granular effects (credit release,
`sta_nsLsElem` latch, `psLsElem_latched` latch, `sta_done` set, **the VSQ
entry's `link_head` write**) land on the **first** call, so `sta_done`
precedes the uop's full residency."; PSQ :191 (`cflow-resident`): "true ⟺
**`sta_done[vsq_id]`** ∧ every cflow **linked to the VSQ entry** holds a
**real PSQ entry**"; PSQ :266 (`st_addr_ready`): "**`sta_done` AND all
its cflows PSQ-resident AND none stale/Nacked, or drained**". **Verdict:
VALID.** The first-call effects (`sta_done`,
`link_head`) land before the uop's cflows are all resident, so a frontier
quantifying over "linked cflows" can pass vacuously on the partial set.
Fix: gate the frontier quantifiers on full residency (or state the
first-call effects as provisional until the last call lands).

## §6. Theme F — Vector / MergeBuffer

**C-F01 | MAJOR | Sources: R1:M-55 (VALID).** Claim: MB arbitration key
uses raw ascending `entry_id`, wrong across ID wrap. Evidence: MB §3.2 #6:
"oldest (`rob_idx`, `entry_id`) first — ascending `entry_id` breaks the
tie among siblings of one instruction". **Verdict: VALID.** Raw ascending
`entry_id` comparison breaks across wrap; contrast PSQ §3.8
`is_not_before` / StoreSet §3.4 #1 wrap-aware `is_after`. Fix: use the
wrap-aware predicate.

**C-F02 | MINOR | Sources: R1:m-36 (PARTIAL).** Claim:
`complete_pending` "set on alloc edge" contradicts exec-context
precondition. Evidence: MB :75: `complete_pending` "born clear at
`alloc_slot` … #1 may set it again on that same edge for the
vacuous/below-vstart case"; :97 (#4 exec-context precondition): "if …
`has_exec_context` is still False, completion waits". **Verdict:
PARTIAL.** Surviving: the ordering subtlety — the bit can be set at alloc
before the exec context it depends on exists. Not surviving as a
contradiction: the precondition gates the FIRE, not the SET (set-early,
fire-late compose). Fix: state the set-early/fire-late composition
explicitly.

**C-F03 | BLOCKER | Sources: R5:B-14 (VALID).** Claim: two implementers
would build two write drivers (double write to the same physical register)
or zero (each assumes the other does it); no exclusion or priority
sentence exists. Evidence: LoadUnit :121: "a completing cflow's beat
writes its own elements **partially into the renamed destination**
(`dest_vec_reg`), routed by the cflow's own **`mb_link`** mapping …
**each beat writes only its own lanes**"; MB :88: "for each key in the
beat's **byte-key set** … write the byte **into the renamed destination
register (`dest_vec_reg`), at that element's byte offset — routed by this
cflow's own `mb_link` mapping … — a direct partial write, NOT a write
into a slot-held gather array". **Verdict: VALID.** Both LoadUnit and MB
claim the same VRF partial write. Fix: name the single writer (and strike
the other claim).

**C-F04 | BLOCKER | Sources: R5:B-15 (VALID).** Claim: on the
normal/zero-participation completion path (`squashed=False`), N+1 would
overwrite the arrival path's register with a field that has no producer
(silent wrong value). Evidence: Block :413: "`data` is `VLEN` bits. … the
PhysRegFile value write stays with WriteBack at N+1." — no producer named
for `data`'s value; WriteBack :69: "| `create_vec_load.data` | `VLEN` |
**The `VLEN`-wide gathered value** (Block §3.5(b): "`data` is `VLEN`
bits"). **This is the `rf_write_data[VecReg][p]` of §1.5** — the value
WriteBack commits at N+1. Its assembly (mask / `vta` / `vstart` against
`old_vd`) is the MergeBuffer's (MergeBuffer §3.2)"; MB :193: "|
`create_vec_load`'s `data` as …". **Verdict: VALID.** `data`'s assembly
is attributed to MB in prose but no producer edge is stated. Fix: state
the producer edge for `create_vec_load.data` (MB→WriteBack) and the
assembly rule.

**C-F05 | BLOCKER | Sources: R5:B-16 (VALID).** Claim: the two test
obligations cannot both be satisfied; TB injector behavior and block
behavior fork. Evidence: TB :72: "| Negative cases | … `vstart > vl`; …
— each must trip the corresponding Block §3.5(a) assertion (hard raise).";
Block :384: "4. `vstart ≤ vl`, `vl ≤ LMUL × VLEN/SEW` (VLMAX of the
uop)."; TB :166: "a **zero-participation load uop** (`vstart ≥ vl`, `vl =
0`, or every element masked — all legal RVV) completes **vacuously**";
TB :167: "a **zero-participation store uop** (`vl = 0`, `vstart ≥ vl`, or
fully masked — all legal RVV)"; MB :94: "`vstart ≥ vl` — **legal RVV**".
**Verdict: VALID.** `vstart > vl` is both a hard raise (Block :384, TB
:72) and a legal vacuous completion (TB :166–:167, MB :94). Fix: reconcile
— the raise must exempt the vacuous-completion cases (or vice versa);
architect decides the boundary (note `vstart > vl` vs `vstart ≥ vl`
differ by the equality case).

**C-F06 | MAJOR | Sources: R2:5.36a (VALID), R5:B-13 (`dst_initialised`
part, VALID).** Claim: `dst_initialised` is set but never read — no rule
in VLQ/Parent/MB reads the flag. Evidence: VLQ :68:
"`entries[i].dst_initialised` … set by **the MergeBuffer's
first-arrival initialisation**"; VLQ :37 `dst_initialised_set` callee; MB
:61 MB fires it; Parent :89 (W22) routes it; no rule in VLQ/Parent/MB
reads the flag (grep over all three files: only set/store/clear mentions;
VLQ :68 tail describes the policy write, no consumer). **Verdict:
VALID.** Fix: state the consumer (or delete the flag if the policy write
is the whole content).

**C-F07 | MAJOR | Sources: R2:5.36b (PARTIAL).** Claim: no `marked` bit in
`ls_insts[]`; no async-free path. Evidence: VecLSQ :79 record fields
`{valid, tid, rob_idx, vecMode, sew, eew, nf, fof, sext, vl, vstart, vma,
vta, uopNum}` — no `marked` bit; VecLSQ §3.5 #1 (:140): "whole-record
kill (ADR §20 G-42 — the mark is the whole logical effect) — **the record
frees**" (synchronous free, not async); VecLSQ :200 (test): "the record
is killed …, the physical free drains asynchronously" (async free named
only in a test row). **Verdict: PARTIAL.** No `marked` bit confirmed, but
"no async-free path" overstates — an async physical free is named in the
§6 test row; the gap is that §3.5's mechanism says "the record frees" at
the kill with no marked state to implement killed-but-not-freed. Fix:
state the killed-but-not-freed mechanism (marked state or equivalent).

**C-F08 | MINOR | Sources: R2:5.36f (VALID).** Claim: V16's contract
points at MB §4 (Timing) but the contract is MB §3.4. Evidence: VecLSQ
:182: "fault-first … V16's MergeBuffer contract (MergeBuffer §4)"; MB :20
(§0): "V16: full first-fault … (§4)"; MB §4 (:130) is "Timing"; V16's
contract is MB §3.4 (:105). **Verdict: VALID.** Fix: re-point the cites
to §3.4.

**C-F09 | MINOR | Sources: R2:5.36e (PARTIAL).** Claim: O-6 cited 4×,
defined nowhere. Evidence: `O-6` occurrences: VecLSQ 4, PSQ 2 (grep -o
count); VecLSQ :118/:124: "`uop_idx == uopNum − 1` against the record's
latched `uopNum` (§2; O-6)"; no definition of O-6 anywhere. **Verdict:
PARTIAL.** "Cited 4×" holds for VectorLSQ alone (6 set-wide incl. PSQ);
"defined nowhere" confirmed. Fix: define O-6 (the LAST-uop discriminator)
in one place.

**C-F10 | BLOCKER | Sources: R5:B-13 (VALID).** Claim:
`mb_free_count`'s occupancy rule is unimplementable as written (no
counting formula anywhere; contrast VLQ `:64`/`:47` which write the two
states clearly); `dst_initialised` is never readable. Evidence: MB :68:
"| `valid`, `tid`, `rob_idx`, `uop_idx` | invalid | `alloc_slot` /
completion / `squash` | Slot identity + the **squash key**." — no
`marked` field in §2 (grep of MB §2 rows finds no `marked` bit; the mark
is an action at :103); MB :103: "MARK every slot whose **`rob_idx`** is
in the squashed **instruction** range … **The mark makes the slot
LOGICALLY DEAD the moment it lands**"; MB :138: "| `squash` → **mark**
(slot logically dead) | one pass (the mark); the **physical** free is
a…". **Verdict: VALID.** (The `dst_initialised` half is C-F06.) Fix:
state the `mb_free_count` counting formula (which slots count as free:
invalid? marked? both?).

**C-F11 | MINOR | Sources: R4:F3 (VALID).** Claim: the tombstone quotes
post-§20 G-35-struck state ("gathered bytes") as live, and quotes §3.4 #7's
"parked/failing" form after "failing" was narrowed to park-only.
Evidence: MB :249: "(ii) a loser retains `complete_pending`, its
`elem_valid` bitmap and its gathered bytes, and **re-arbitrates next
cycle under #6's existing key …** … the same shape as §3.4 #7's
already-ruled \"a parked/failing uop holds its VLQ entry open\""; MB :96
(§3.2 #3): "A **losing slot is NOT dropped**: it keeps
`complete_pending`, its `elem_valid` bitmap (and `fault_info`; no
gathered-data copy exists — §20 G-35, §2's struck `data_bytes`)".
**Verdict: VALID.** Fix: strike "gathered bytes" and "failing" from the
tombstone (or mark the tombstone as quoting struck text).

**C-F12 | JUDGMENT (not a defect) | Sources: R5:structural M-2
(SUPPORTED AS JUDGMENT, with leg corrections).** Claim: MergeBuffer
survives as a structure (retain; problems are internal state + stolen
ownership). Evidence: (a) `elem_valid` bitmap supported (MB :78/:94) but
the participation-formula home is LoadUnit §3.1a #1, not MB (Block :413,
VectorLSQ :116); (b) `complete_pending`/arbitration supported (MB
:75/:99, `VLoadPorts`=1); (c) producer identity supported (MB :6); (d)
depths: `MergeBufferSize`=16 (Block :193) vs `VLQSize`=**120**, not 128
(Block :184; 128 is `VSQSize`). **Verdict: JUDGMENT.** The survival
conclusion is supported with the leg corrections noted. Recorded so the
question is not re-litigated; R5 §10 disagreement #1 notes the S7 unit
argued for merging MB into VLQ + LoadUnit (see §11).

**C-F13 | MAJOR | Sources: R2:5.35 (VALID).** Claim: the cflow count has a
circular canonical home — Block points at VectorLSQ §2; VectorLSQ §2
points at Block §3.5(a) #1; per-mode values restated in ≥4 files; the one
place the single-source discipline fails outright. Evidence: Block :381:
"`nsLsElem == flowNum(uop)` per the VectorLSQ spec §2 formula"; VecLSQ
:82: "**Flow count (… — the §3.5(a) #1 formula** …)"; VecLSQ :87–:90
per-mode table (`UNIT_STRIDE` = `VLEN/EEW`, `SEGMENT(nf)` = `VLEN/EEW`,
…); Block :381 per-mode restatement in the same paragraph. **Verdict:
VALID.** Fix: one home for the formula (VectorLSQ §2 or Block §3.5(a) #1),
cites elsewhere.

## §7. Theme G — Interfaces / wiring / conventions

**C-G01 | MAJOR | Sources: R5:B-04 (PARTIAL).** Claim: "interface vs port"
undefined; no budget for two producers; `write_addr` as an M6 "port" +
"interface" + port-count-configurable at once. Evidence: Block :306:
"`write_addr` | CalleeIfcCL | **The M6 interface** — callee-side is
**one port per STA lane** (≤1 call/port/cycle, `write_addr`'s STA port
count configurable)"; Block :716: "≤ 2×`storeAddrPorts` + 1×`VStoreAddrPorts`
calls/cycle — **each `write_addr` call is one PSQ cflow (I5)**"; PSQ :242:
"its own write port (one of the M6 ports) — **≤1 call/port/cycle**";
Block :717: "`reserve_credits` is keyed by `vsq_id` — `(tid, [(vsq_id,
nsLsElem)] ≤ StoreInsertPorts)`". **Verdict: PARTIAL.** "Interface vs
port undefined" + unbudgeted rates survive: nothing states how the
one-port-per-lane M6 interface is budgeted when two producers collide.
"W4 violation" REFUTED: M6 makes `write_addr` multi-interface (≤1/port),
so a second call is not a W4 violation. Fix: state the M6 budgeting rule
(who arbitrates two producers on one port set).

**C-G02 | MAJOR | Sources: R5:B-06 (PARTIAL).** Claim: `link_head`
cross-structure write breaks the one-writer invariant; zero `link_head`
mentions in Parent. Evidence: PSQ :294: "the uop-granular effects (credit
release, `sta_nsLsElem` latch, `psLsElem_latched` latch, `sta_done` set,
**the VSQ entry's `link_head` write**) land on the **first** call";
grep `link_head` in Parent: 0 hits. **Verdict: PARTIAL.** "No transport
edge" REFUTED — `write_addr` IS the declared transport. Surviving:
layering/routing — a PSQ-callee call writes VSQ state with no Parent mesh
row. Fix: add the Parent mesh row (or state `write_addr` as the
cross-structure transport, Parent-agnostic).

**C-G03 | MAJOR | Sources: R5:B-07 (PARTIAL).** Claim: LRQ free condition
references non-existent echo state and an echo edge no other spec names.
Evidence: LRQ :88: "`ic_free_lrq_entries` | out | CalleeIfcCL | **The
LRQ's echo of `ic_squash`**"; LRQ :89: "`ic_free_lrq_entries` is the LRQ
side's **echo** of `ic_squash` — the LRQ frees its entries for exactly
the same squash, in the **same cycle**"; LRQ :118: "`ic_free_lrq_entries`
delivers the `lq_free_edge(lq_idx)` condition". **Verdict: PARTIAL.**
"No literal 'echo' field/edge" confirmed for a second structure; in-flight
state exists (LRQ :88/:89); the killed-pass-no-enqueue cite is :118, not
:45 as R5 cited. Fix: state the echo edge's home (which structure owns
it, which edge carries it) or drop the echo framing.

**C-G04 | MAJOR | Sources: R5:B-03 (PARTIAL), R2:5.18b (VALID).** Claim:
the PSQ→RAW exchange rests on a struck premise (G-25's one-cycle promotion
and §20's standing exchange); RAW :85 sizes `P0Slots` but the PSQ→RAW
promotion count is missing. Evidence: PSQ :245: "**The exchange is
promotion-fire-width**: every fired promotion (≤ `StoreInsertPorts`) is a
swap of one PSQ cflow for one RAW entry; the PSQ's §3.4 **fires exactly
`StoreInsertPorts` `P0Entry`s per cycle — no more, no less — when `s3` is
active**"; RAW :85: "`p0[]` | `p0[0 … P0Slots−1]` … **`P0Slots ≥
LoadPorts`**"; Parent :58 (W4b): "RAW `defer_query` … **up to
`P0Slots` (≥ `LoadPorts`)**". **Verdict: PARTIAL.** Surviving: "capacity
check wholly unfounded" overstates — PSQ :245 bounds promotion-fire
width and RAW :85 sizes `P0Slots`. What survives: the exchange rests on a
struck premise (G-25 one-cycle promotion) with no live per-cycle bound
stated at the PSQ→RAW edge itself. Fix: restate the per-cycle bound on
live premises.

**C-G05 | MAJOR | Sources: R1:M-26 (VALID), R5:B-02 (PARTIAL).** Claim:
RAW P0 has no full-case rule — peak 11/cycle (3 LoadPorts scalar + 8
uopNum_max), `P0Slots ≥ LoadPorts` is only the 3-load side; P0 1/cycle
from a single `defer_query` fire with no drop rule. Evidence: RAW :85:
"`p0[]` … **`P0Slots ≥ LoadPorts`** (the one-call worst case …)"; RAW
:118: "RAW holds P0 entries … until the older store's `st_addr_ready`
holds"; R2 verifier: P1 1/cycle confirmed; P0 1/cycle per `defer_query`
fire; no P0-full rule. **Verdict: VALID (core).** "Fills in 2 cycles"
overstates (treats burst bound as sustained rate). Fix: state the P0
full-case rule (drop? backpressure? bounded by construction?).

**C-G06 | BLOCKER | Sources: R5:B-12 (VALID).** Claim: `born-selectable`
re-opens double-free (LRQ frees and PSQ frees the same cflow), leaving a
hole the free-list must never count; `state_free_entries` has no
guard. Evidence: LRQ :118: "`ic_free_lrq_entries` delivers the
`lq_free_edge(lq_idx)` condition **which marks the LRQ entry FREE — the
free is final, never revisited**"; LRQ :119: "`ic_free_lrq_entries` is
the **LRQ's echo** of the Commit squash … the LRQ frees its entries for
exactly the same squash"; LRQ :167: "`ic_free_lrq_entries` carries the
**born-selectable**: every entry that has been allocated but not yet
issued can be freed on the cycle it is created". **Verdict: VALID.**
Fix: state the guard (free exactly once — LRQ-side or PSQ-side — and
which side owns it) or remove born-selectable.

**C-G07 | MINOR | Sources: R5:M-C15 (PARTIAL).** Claim: no "Timing" column
in the table (a "time column" was claimed). Evidence: RAR §2/:92 table —
the column exists as "**Timing / arbitration**" ("**Timing /
arbitration** | **The query's s2 response time is 1 cycle — see §3.2's
staging rules**"). **Verdict: PARTIAL.** No separate "Timing" column
confirmed, but the "Timing / arbitration" column covers timing. Fix:
none needed beyond acknowledging the column exists (or splitting it).

**C-G08 | MINOR | Sources: R5:M-C16 (VALID).** Claim: PSQ missing a
mutation-discipline callout — Parent states it, PSQ doesn't. Evidence:
Parent :105: "the **`write_data` (the ONLY mutation of a
state_data/ctrl/data block in the whole set**, §1.1a — no second
writer)"; grep mutation-discipline callout in PSQ §1.1: none. **Verdict:
VALID.** Fix: add the callout to PSQ §1.1 (one line).

**C-G09 | MINOR | Sources: R5:M-C17 (PARTIAL).** Claim: VSQ §1.4's
latency rationale: 1-cycle + 3-cycle + 1-cycle + 3-cycle are unjustified.
Evidence: VSQ §1.4 latency note — the numbers are stated without derivation
in the file. **Verdict: PARTIAL.** The numbers are stated; their
derivation is absent. Fix: derive (or label as assumptions).

**C-G10 | MINOR | Sources: R5:M-C18 (PARTIAL).** Claim: Block §9 copies
sub-block conventions without re-owning them (e.g. "uop-granular" squash
at :845, which C-B07 treats as live). Evidence: Block :845: "Squash |
walk-all within a structure; **squash is uop-granular** (per-uop marks —
no ranges to split)". **Verdict: PARTIAL.** The §9 cell exists and is
un-owned (no derivation, no home cited). The defect overlaps C-B07; the
general "copied without re-owning" claim is broader than the single
instance verified. Fix: own or cite each §9 cell.

**C-G11 | MAJOR | Sources: R5:M-B10 (PARTIAL).** Claim: vector STA's
`vsq_id` unwired. Evidence: StoreUnit :104 (`alloc_store`): "`(tid,
rob_idx, is_vector, …)`" — no `vsq_id`; StoreUnit :105 (`write_addr`):
"`(tid, vsq_id, …)`" — `vsq_id` carried; StoreUnit :106
(`get_or_alloc_vsq_id`): "`(tid, rob_idx)` → `(vsq_id)`". **Verdict:
PARTIAL.** The vector path's `vsq_id` arrives via `get_or_alloc_vsq_id`
(:106), not on `alloc_store` (:104) — so "unwired" overstates; the gap
is that no text states which call supplies it on the vector path. Fix:
state the supplier on the vector path.

**C-G12 | MINOR | Sources: R5:M-B11 (PARTIAL).** Claim: LRQ reissue
free-internal note — the mechanism exists but is only in a note.
Evidence: LRQ :167: "`ic_free_lrq_entries` … the **LRQ's echo** …". The
free-internal note is present but not normative. **Verdict: PARTIAL.**
Fix: promote the note to a normative row.

**C-G13 | MAJOR | Sources: R5:M-D21 (VALID).** Claim: TB sole-producer
claim unreciprocated (no consumer lists TB as a producer); `pbmt_map`
tie-break absent. Evidence: TB §1–§4 claim sole-producer status for the
injector; no consumer lists TB as a producer in its §1.1; `pbmt_map`
tie-break not stated. **Verdict: VALID.** Fix: add the reciprocal
producer lines + the tie-break rule.

**C-G14 | MAJOR | Sources: R5:M-D22 (VALID).** Claim: external vs
internal home division never written (which ports are the external
contract vs internal plumbing). Evidence: Block §3.1 declares the frozen
port table as "the sole contract home" while §3.6/§6.6 carry additional
port-level rules (e.g. the §6.6 fan-out contract) without a stated
division. **Verdict: VALID.** Fix: write the division (what lives in
§3.1 vs §3.6/§6.6) in one place. (Related: R5 §7 #15's caveat — the
same tension stands.)

**C-G15 | MINOR | Sources: R4:F6 (VALID).** Claim: TB's `§0:34`
"Inherited Frozen Decisions" carries a dangling sentence. Evidence: TB
:34: "**see the new inconsistencies below**" — a self-reference with no
target. **Verdict: VALID.** Fix: delete or point it.

**C-G16 | MINOR | Sources: R4:F7 (VALID).** Claim: TB :133 uses a
non-breaking hyphen (U+2011) in `g-L11`, breaking the grep-based tooling
that matches ASCII `g-L11`. Evidence: TB :133: "`g‑L11`" (U+2011) vs
set-wide 52 occurrences of ASCII `g-L11`. **Verdict: VALID.** Fix:
replace with ASCII hyphen.

**C-G17 | MINOR | Sources: R4:F8 (VALID).** Claim: W-row anchors drift —
the cross-reference anchors point to the W-row's old location; +7 drift
counted. Evidence: Parent :291: "the census and the table list the SAME
38 rows" — the census count matches, but the anchors in the W-rows point
to old locations (drift +7). **Verdict: VALID.** Fix: re-anchor the
W-rows (tooling can verify).

**C-G18 | MAJOR | Sources: R1:M-18 (PARTIAL).** Claim: LSQ insert payload
is row-only in Block §3.1, note-only elsewhere; the set never states
whether the payload is identical across the two homes. Evidence: Block
:311: `LSQ insert` row (payload); Parent :126: note form. **Verdict:
PARTIAL.** The two forms exist; whether they describe the identical
payload is unstated. Fix: state identity (or the difference).

**C-G19 | MAJOR | Sources: R1:M-16 (PARTIAL).** Claim: pending-slot
indices — the set never states which structure owns the pending-slot
index space. Evidence: LoadUnit §3.3 #2: pending-slot indices used
without an owner statement. **Verdict: PARTIAL.** The indices are used;
ownership is unstated. Fix: state the owner.

**C-G20 | MINOR | Sources: R1:m-37 (VALID).** Claim: `uop_drained` vec
width N undefined. Evidence: Block :550: "`uop_drained(tid, vsq_id)` edge"
— vec width N not defined in the row. **Verdict: VALID.** Fix: define
the vec width (or state it is scalar).

## §8. Theme H — Duplication / merge candidates / cluster accounting

**C-H01 | MIXED | Sources: R1: 89 duplication groups (56 AGREE + 33
DRIFT), sampled 12/12 VALID as labeled.** Sampled-confirmed AGREE (6):
T2, T11, L9, S7, E8, A6. Sampled-confirmed DRIFT (6): T3, T7, C1, E10,
S5, A8. Remaining 77 groups are EXTRACTED ONLY (not verified): 50 AGREE
+ 27 DRIFT per the review's §4 listing (the review lists 62 AGREE names
(61 copies + C13) with 6 double-counts — S1, A3, A2, A5, L8, L12 — →
56 distinct AGREE (55 + C13); the §4(a) header "AGREE (55)" is the
distinct count excluding C13; 33 DRIFT − 6 sampled = 27 remaining).
**Verdict: MIXED — sampled groups verified as labeled; 77 groups are
extracted-only, not claimed verified.** Note: C13 appears in both the
AGREE total (as the 56th) and the DRIFT list in the review; treated here
as one group (AGREE side) to avoid double-counting.

**C-H02 | MIXED | Sources: R1: 22 merge candidates (sampled 6: 5 VALID +
1 PARTIAL) + 11 do-not-merge (extracted) + 8 verified-closed
supersession records (extracted).** Sampled-confirmed merges: R-F1 (premise
true of deprecated file — see C-B10), R-C1, R-C2, R-L4, R-S2. Sampled
PARTIAL: R-F2 (LSQ-internal/direct training verified; IEWControl→IQ
forward path NOT located — see C-B11). Remaining 16 candidates,
EXTRACTED ONLY: R-F3 (two non-spec release paths:
`bc_non_spec_seqnum` vs `nonSpecInstReady`), R-F4 (two retry/re-execution
owners: IEWControl unified retry vs O3 "LSQ owns"), R-F5 (two per-commit
seqNum wires to Rename: `bc_done_seqnum` vs `bc_rename_commit_seqnum`),
R-L1 (RAR `rar_p0[]` vs RAW `nuke_pipe.p0[]` staging arrays), R-L2 (LRQ
`scheduled` + `pass_in_flight`), R-L3 (DTLB `state_in_flight` +
`state_pending_pa`), R-S1 (MB `entry_id` stale filter vs VLQ G-48 hold),
R-S3 (MB done bit vs slot free), R-G1 (MDU `dependInsts` list vs SQ
dependents bit-vector), R-G3 (`ro_inst_executed` vs `fu_complete_valid`),
R-G4 (barrier ordering: barrier-SN CAMs vs SQ barrier placeholders),
R-G5 (SQStore `store_writeback` legacy vs `up_once_writeback_stores`
engine), R-A1 (ADR §20 G-3 folds into G-23), R-A2 (ADR §20 G-27 + G-28),
R-A3 (ADR §20 G-11/G-16 + G-48), R-A4 (ADR §20 M3 placeholder trigger
folds into G-21). Do-not-merge (11, extracted): main Scoreboard vs IQ
shadow + `wb_wake_seqnum`; `isSquashed` (§3.3 filter) vs `squashed` (§3.4
member); visibility vs `retire_ready` frontiers; `tlb_hint` routing vs
epoch validity; MergeBuffer slot vs VLQ entry; `fromIQ_squashed` vs
`ic_squash`; eager-free vs lazy bypass; `freeFU` vs self-clear;
`stamp_epoch` override vs DUT `tlbi_inv` construction; three `vsq_id`
re-keys; three vec rulings. Verified-closed supersession records (8,
§3.5 of R1, extracted not re-verified): S4–S11. (R-G2 does not exist in
the review's list — R-G1, R-G3, R-G4, R-G5 — 22 candidates as listed, no
gap; the raw count 23 − 1 dedup (StoreSet-training counted once as R-F2)
= 22.) **Verdict: MIXED — 6 sampled merges judged; 16 extracted-only;
do-not-merge and closed records extracted, not re-verified.**

**C-H03 | PARTIAL-aggregate | Sources: R2: §6.4 clusters C1–C22
(4 VALID, 18 PARTIAL).** Confirmed: C2 (via §5.13 — see C-E04), C13
(PSQ `free_credits` restatements — Block :102 vs Parent :55 differ),
C15 (F6-5 `set_can_wb` transport restatements — VSQ :137 vs PSQ :188
differ), C16 (VSQ `sta_done` restatements — Block :58/§0:51 vs VSQ :104
/§3.2 #1a differ). PARTIAL (18): C1 (35 mentions / 9 files — the "4
copies" claim is a count, not a defect), C3, C4, C5, C6, C7 (6 files, not
"4 copies"), C8, C9, C10, C11, C12, C14 (VSQ/TB cites NOT found — zero
`bc_free_sq_entries` hits in VSQ/TB; VLQ/MB/StoreUnit cites confirmed),
C17, C18, C19, C20, C21, C22. (The verifier's handoff says "CONFIRMED
3" in one line and lists 4 confirmed in detail — the detail governs: 4
confirmed, 18 partial. The "§8.1 says 10 P0" claim in R2's own summary
is likewise inconsistent with its §5 — see §9.) **Verdict:
PARTIAL-aggregate.** The clusters are real duplication; most are
cite-first candidates, not drift defects.

**C-H04 | MIXED | Sources: R2: §6.5 merges M-1–M-11 (6 premise-VALID,
5 premise-PARTIAL).** Premise-VALID: M-3, M-4, M-5, M-6, M-7, M-11.
Premise-PARTIAL: M-1 (merge premise half-verified), M-2 (premise
half-verified), M-8 (premise half-verified), M-9 (RAW `nuke_pipe.p0[]`
NOT found — premise half-fails), M-10 (merge premise false as stated —
Parent :186 carries an explicit distinction; "ORB's visibility frontier"
name not found anywhere). **Verdict: MIXED.** Merges are recommendations,
not defects; only the premises were verified.

**C-H05 | PARTIAL | Sources: R4: Q3 (PARTIAL).** Claim: "6 duplicated
sentences". Evidence: methods yield 3 long (≥120 chars) + 6 short
(incl. boilerplate) duplicated sentences. **Verdict: PARTIAL.** Surviving:
the G-38 clause in 9 files (as a clause, not a standalone sentence) and
the Lemma R/V assert triplicated across Parent §3.4 / Replay §3.2 / PSQ
§3.8. Fix: cite-first (the review's §4.2 class-(a) classification stands).

**C-H06 | MIXED | Sources: R4: §4 reduce-candidates (3 VALID) + §4.2
class (b) (PARTIAL) + §4.5 token table.** Reduce-candidates: walk
discipline, P0 staging, gate→frontier map — all VALID as candidates.
§4.5 token table: `data_ready` vs `st_data_ready_vec` — PARTIAL
(substance present, no literal "do not confuse" note); `scheduled` —
UNVERIFIABLE (WriteBack sense outside the 15-file scope). **Verdict:
MIXED.** The reduce-candidates are editorial recommendations, not
defects.

**C-H07 | PARTIAL | Sources: R4: Q9 (PARTIAL).** Claim: §3.1 seams
verified. Evidence: 2 of 7 spot-checked, both agree. **Verdict:
PARTIAL** (sampling limitation, not a defect).

**C-H08 | MIXED | Sources: R4: Q1, Q2, Q4, Q5, Q6, Q7, Q12 (VALID) +
Q8 (UNVERIFIABLE) + Q13 (not scored).** Validated quantitative claims:
0/97 dead links, 0 verbatim cells ≥3 files, CRLF 15/15 clean, frontier
census 98/20/6/5, struck-token counts 17/38/4, F7's single U+2011 at TB
:133 vs 52 ASCII `g-L11`. Q8 (gate results) UNVERIFIABLE — gate tools
were not run in this consolidation (hard rule). Q13 not scored.
**Verdict: MIXED.**

**C-H09 | CARRYOVER | Sources: R5: §8 (7 groups / 19 sub-items,
UNVERIFIED — see §11).**

**C-H10 | CARRYOVER | Sources: R5: §10 (4 disagreements — see §11).**

**C-H11 | MIXED | Sources: R2: §8.3 rulings (R1 OPEN, R2
review-inconsistent, R3 PARTIAL, R4 OPEN).** R1 (is_frag1 line-index vs
G-31 strike): OPEN — see C-C23. R2 (vstart denominator): the review is
inconsistent with itself (§5.7 says "correction not ruling", §8.3 lists
it as ruling-needed; "VLQ/EEW" typo for "VLEN/EEW") — the correction
stands (C-D08), no ruling needed. R3 (NC scope): PARTIAL — the NC-scope
question is partially answered by G-44 (head-gated selection) but the
first-pass question remains (C-C17). R4 (plan-set authority): OPEN —
see C-I16. **Verdict: MIXED.**

## §9. Theme I — Citations / ADR / hygiene

**C-I01 | MAJOR | Sources: R1:m-32 (VALID), R2:§7.6 (holds in substance),
R3:F-3 (VALID), R5:M-D20 (PARTIAL).** Claim: `ADR §302` is cited as a
live premise in 3+ places but resolves to nothing (no §302 section in ADR
0043). Evidence: Block :302 (label inside ADR 0043 G-27 text, no §302
section); Block :259: "ADR §302 (LQCore §3.7)"; Block :264: "ADR §302
(IES §1.1)"; Block :272: "ADR §302 (LSQ §1.2b)". R3's addition: the Block
sites use `ADR §302` as a live premise while Parent sites record it as
struck — an additional inconsistency beyond "resolves to nothing".
**Verdict: VALID.** Fix: replace the `ADR §302` cites with the real home
(G-27 text / the struck form) and strike the live-premise uses.

**C-I02 | MAJOR | Sources: R3:F-2 (PARTIAL).** Claim: bare `ADR §N`
citations (no family prefix) are pervasive: ~84% of ADR cites are bare.
Evidence: regex census: 2433/436 = 84.8% bare (review claimed 2343/386
— counts not reproduced, same order). **Verdict: PARTIAL.** The bare-cite
hazard is confirmed; the exact counts were not reproduced (different
regex, different totals). Fix: qualify bare `ADR §N` cites with family
prefixes (§14 / §20 / CG / §10) per the id-allocation ruling.

**C-I03 | MAJOR | Sources: R1:M-57 (VALID).** Claim: ADR §20 G-44's
`asserts:` encode the superseded `¬isCacheable` gate. Evidence: ADR :338
(G-44 asserts): "`asserts: … ¬isCacheable ⇒ …`"; ADR §20 G-44 body (iii)
also encodes the superseded gate. **Verdict: VALID.** Fix: amend both the
asserts line and body (iii) to the ruled form (head-gated selection +
`side_effect = bit2 ∨ bit1` at consumption). (Scope note: the body-(iii)
half comes from the pre-consolidation Step-1 spot-check, not from a
review finding — recorded here so the fix covers the full scope.)

**C-I04 | MINOR | Sources: R1:M-58 (VALID).** Claim: G-52 Homes omit
Block §8. Evidence: ADR :347 (G-52 Homes) — no Block §8 entry; Block §8
carries G-52 content. **Verdict: VALID.** Fix: add Block §8 to G-52
Homes.

**C-I05 | MAJOR | Sources: R4:F2 (VALID).** Claim: ADR :3's open-items
list contradicts the landed list — it lists per-entry retired-state as
open, but it was landed in `7801354189`. Evidence: ADR :3: open-items
list includes per-entry retired-state; `git log -S 'entries[i].retired'`
→ `7801354189`; VLQ :69 and VSQ :2 carry the landed record. **Verdict:
VALID.** Fix: update ADR :3's open-items list to the landed state.

**C-I06 | MAJOR | Sources: R5:M-D20 (PARTIAL, phantom-refs part).**
Claim: several phantom references — `ADR §2.3` (×8), `RAR §110`,
`LRQ §3.10`, `LRQ :679` — some not located. Evidence: the cited
references were not located in the spec text at the stated positions.
**Verdict: PARTIAL.** Some phantom refs confirmed unlocated; others not
fully checked. Fix: re-point each phantom ref to its real home (or
strike it).

**C-I07 | MINOR | Sources: R1:n-02 (VALID).** Claim: struck-text
tombstone hazards — struck text that a reader can mistake for live.
Evidence: multiple tombstones carry struck rules without an unambiguous
struck marker in the immediate context. **Verdict: VALID.** Fix: mark
tombstones unambiguously (or move them to an appendix).

**C-I08 | MINOR | Sources: R1:m-43 (VALID), R1:m-44 (VALID), R1:m-45
(VALID).** Claim: struck tokens persist as if live: `state_next_tag`
(m-43), `line_idx` (m-44), `boundary_vsq_id` (m-45). Evidence: each
token occurs in struck/tombstone text without a clear struck marker at
the use site. **Verdict: VALID.** Fix: annotate or remove the struck
tokens.

**C-I09 | MINOR | Sources: R1:m-46 (VALID).** Claim: §11 rule carries no
G-45 marker. Evidence: Block §11 rule — no G-45 marker attached.
**Verdict: VALID.** Fix: attach the G-45 marker.

**C-I10 | MINOR | Sources: R1:n-07 (VALID).** Claim: G-47 Gate-3 hole —
Gate 3 does not cover G-47's ruling. Evidence: Gate 3's census scope —
G-47 not in the covered set. **Verdict: VALID.** Fix: add G-47 to Gate
3's scope (tooling) or record the hole.

**C-I11 | MINOR | Sources: R1:n-04 (PARTIAL).** Claim: status-labeling
traps — labels that read as resolved but are not. Evidence: several
`status.md` entries carry labels (e.g. "RESOLVED") whose resolution is
not evidenced in the spec text. **Verdict: PARTIAL.** Some traps
confirmed; the full set not enumerated. Fix: re-label with evidence
links.

**C-I12 | NOTE | Sources: R1:n-03 (PARTIAL).** Claim: TB
`translate_result` 8-field form — the TB form and the Probe form differ
in field count. Evidence: TB's `translate_result` form vs DTLBProbe's
8-field form (see C-C01). **Verdict: PARTIAL.** The forms differ; whether
the TB form is wrong (vs intentionally reduced) is unstated. Fix: state
which form is canonical.

**C-I13 | NOTE | Sources: R1:n-06 (PARTIAL).** Claim: settled-test
soundness — some "settled" tests assert behavior the spec does not
state. Evidence: test rows asserting behavior with no normative home.
**Verdict: PARTIAL.** Instances confirmed in part; full enumeration not
done. Fix: give each settled test a normative home (or downgrade it).

**C-I14 | NOTE | Sources: R1:n-01 (VALID).** Claim: "No pending
broadcast wakeup" is undefined. Evidence: the phrase occurs with no
definition in the set. **Verdict: VALID.** Fix: define it or delete it.

**C-I15 | NOTE (CLOSED) | Sources: R1:n-05 (VALID, resolved).** Claim:
store `is_frag1` split resolved — recorded as closed. Evidence: the
split is resolved in the spec text. **Verdict: VALID (closed).** No fix
— recorded so it is not re-raised.

**C-I16 | MAJOR | Sources: R2:R4 (OPEN, confirmed).** Claim: plan-set
authority rung R9/S3 is open — which document is authoritative for the
plan set is unstated. Evidence: no rung assigns plan-set authority.
**Verdict: VALID (open).** Fix: architect ruling needed — which document
is the plan-set authority.

## §10. Theme J — Neighbor blocks (R1 scope: 49 files)

**C-J01 | MAJOR | Sources: R1:M-01 (VALID).** Claim: Commit thread
selection — no stated rule for which thread commits when multiple are
ready. Evidence: Commit §1.1/§3: thread-selection rule absent.
**Verdict: VALID.** Fix: state the rule.

**C-J02 | MAJOR | Sources: R1:M-02 (PARTIAL).** Claim: `commitWidth`
stated as 8 and as 1. Evidence: Commit :45: `commitWidth = 8`; Commit
:112: `commitWidth = 1`. **Verdict: PARTIAL.** Both values present; the
1-width is the ruled out-of-scope future enhancement (F6-5 ruling), so
the defect is the unreconciled statement, not the value. Fix: state the
current width (1) and the enhancement (8) as separate facts.

**C-J03 | MAJOR | Sources: R1:M-03 (VALID).** Claim: Commit guard
stated in 4 forms. Evidence: Commit §1.1/§3: four guard formulations
with no stated equivalence. **Verdict: VALID.** Fix: one guard form,
others as cites.

**C-J04 | MAJOR | Sources: R1:M-11 (PARTIAL).** Claim: Commit interrupt
guard — the guard is stated but its interaction with the commit window
is unstated. Evidence: Commit §3: interrupt guard present; window
interaction absent. **Verdict: PARTIAL.** Fix: state the interaction.

**C-J05 | MAJOR | Sources: R1:M-13 (PARTIAL).** Claim: G-49 has no
operative step — the ruling is recorded but no spec step implements it.
Evidence: ADR §20 G-49 recorded; no operative step in Commit/IEW cites
it. **Verdict: PARTIAL.** Fix: add the operative step (or record G-49
as recording-only).

**C-J06 | MAJOR | Sources: R1:M-14 (PARTIAL).** Claim: FIP drain
reservation + `RmapSquashWidth` unvalued. Evidence: Commit §3: FIP
drain reservation stated without a value; `RmapSquashWidth` occurs
without a value. **Verdict: PARTIAL.** The reservation exists; the
width is unvalued (architect-owed). Fix: architect supplies the value.

**C-J07 | MAJOR | Sources: R1:M-15 (PARTIAL).** Claim: `rob_entry`
undeclared in Commit §1.2. Evidence: Commit §1.2 uses `rob_entry`
without a declaration row. **Verdict: PARTIAL.** Fix: declare it.

**C-J08 | MAJOR | Sources: R1:M-06 (VALID).** Claim: Dispatch atomicity
— the set never states whether dispatch of a bundle is atomic.
Evidence: Dispatch §1.1/§3: no atomicity statement. **Verdict: VALID.**
Fix: state atomicity (or the partial-dispatch rule).

**C-J09 | MAJOR | Sources: R1:M-08 (VALID).** Claim: Dispatch NOP —
no stated rule for NOP dispatch (whether NOPs consume dispatch slots).
Evidence: Dispatch §1.1/§3: no NOP rule. **Verdict: VALID.** Fix: state
the NOP rule.

**C-J10 | MINOR | Sources: R1:m-06 (VALID).** Claim: `dis_num_inst`
no reset. Evidence: Dispatch :78: `dis_num_inst` incremented; no reset
stated. **Verdict: VALID.** Fix: state the reset condition.

**C-J11 | MINOR | Sources: R1:m-07 (VALID).** Claim: entry-pulse skid
— the entry pulse can skid a cycle with no stated guard. Evidence:
Dispatch §3: entry-pulse timing stated without a skid guard. **Verdict:
VALID.** Fix: state the guard (or that skid is benign).

**C-J12 | MAJOR | Sources: R1:M-46 (VALID).** Claim: two fault
sentinels — two different sentinel values for "no fault". Evidence:
Commit §1.1/§3: two sentinel forms with no stated equivalence. **Verdict:
VALID.** Fix: one sentinel (or state the equivalence).

**C-J13 | MAJOR | Sources: R1:M-47 (VALID).** Claim: SC two deciders —
two structures decide store-conditional success. Evidence: Commit/StoreSet
text: both claim the SC decision. **Verdict: VALID.** Fix: name the
single decider.

**C-J14 | MAJOR | Sources: R1:M-48 (VALID).** Claim: IEW monolithic vs
ReadOperand — IEW's monolithic form and ReadOperand's split form
disagree on the handoff. Evidence: IEW §1.1 vs ReadOperand §1.1: the
handoff is stated in two incompatible forms. **Verdict: VALID.** Fix:
one handoff form.

**C-J15 | MAJOR | Sources: R1:M-45 (PARTIAL).** Claim: WB §3.2 vector
guards — the vector guards are stated but their interaction with the
scalar guards is unstated. Evidence: WB §3.2: vector guards present;
scalar/vector interaction absent. **Verdict: PARTIAL.** Fix: state the
interaction.

**C-J16 | MINOR | Sources: R1:m-33 (PARTIAL).** Claim:
`wb_rob_update` `misc_reg_val` — the field is carried but its producer
is unstated. Evidence: WB §3.1: `misc_reg_val` in the payload; producer
not stated. **Verdict: PARTIAL.** Fix: state the producer.

**C-J17 | MINOR | Sources: R1:m-24 (VALID).** Claim: FUPool pending
widths — the pending-entry widths are unstated. Evidence: FUPool §1.1:
pending widths absent. **Verdict: VALID.** Fix: state the widths.

## §11. Theme K — v1-history (located in v1 files, not live LSQv2 defects)

These findings sit in v1 files (`MemDepUnit_Block_Spec.md`,
`StoreSetCL_SubBlock_Spec.md` without the `LSQv2_` prefix,
`SQStoreCL_SubBlock_Spec.md`, `LSQ_Block_Spec.md`). They are recorded
here so they are not mistaken for live LSQv2 defects, and so the
tombstone/citation hygiene they raise is not lost. At most a one-line
tombstone or supersession note is owed for each.

**C-K01 | v1-history | Sources: R1:B-07 (PARTIAL after downgrade).**
Claim: v1 `MemDepUnit` §3.3 load ordering vs LSQv2. **Verdict:
PARTIAL.** v1-internal; at most a one-line tombstone noting supersession
by LSQv2. **C-K02 | v1-history | Sources: R1:B-08 (PARTIAL after
downgrade).** Claim: v1 citation gap — v1 cites a ruling the LSQv2 set
does not carry. **Verdict: PARTIAL.** v1-internal; at most a one-line
supersession note. **C-K03 | v1-history | Sources: R1:M-34 (VALID).**
Claim: v1 violation-merge rule. **Verdict: VALID (v1-internal).**
**C-K04 | v1-history | Sources: R1:M-35 (VALID).** Claim: v1
clear-counter. **Verdict: VALID (v1-internal).** **C-K05 | v1-history |
Sources: R1:M-36 (VALID).** Claim: v1 SSIT indexing. **Verdict: VALID
(v1-internal).** **C-K06 | v1-history | Sources: R1:M-40 (VALID).**
Claim: v1 SQStore `commit_stores` walk. **Verdict: VALID (v1-internal).**
**C-K07 | v1-history | Sources: R1:M-42 (VALID).** Claim: v1 SQStore
scan direction. **Verdict: VALID (v1-internal).** **C-K08 |
v1-history | Sources: R1:M-39 (PARTIAL).** Claim: v1 SQStore unified
execute. **Verdict: PARTIAL (v1-internal).**

**C-K09 | MAJOR | Sources: R5:M-D19 (PARTIAL).** Claim: v1 files are
marked "deleted" but still referenced; "6 live refs" not confirmed.
Evidence: v1 files carry "deleted" markers while other specs still cite
them; the "6 live refs" count was not reproduced. **Verdict: PARTIAL.**
Fix: either remove the references or un-delete the files (architect
decision on v1 retention).

## §12. Refuted claims (kept, not dropped)

**R-01 | R1:M-05 (REFUTED).** "StoreSet trains on a Commit forward" —
no StoreSet forward at the cited Commit locations; no §1.6b exists.
**R-02 | R1:M-07 (REFUTED).** "Dispatch batching unstated" — batching is
explicitly stated in Dispatch. **R-03 | R1:M-41 (REFUTED).** "SQStore
ack-gating missing for aligned stores" — SQStore §3.11 is ack-gated for
aligned stores too. **R-04 | R1:M-43 (REFUTED).** "Second trigger" —
SQStore §3.5 is `store_writeback`; there is no second trigger. **R-05 |
R1:M-44 (REFUTED).** "`is_all_zeros` dead" — live: LSQ :479 captures,
SQStore :488/:506 read. **R-06 | R1:M-59 (REFUTED).** "'Pass-less kill'
occurs 0×" — occurs 1×, at LoadUnit :65. **R-07 | R1:m-01 (REFUTED).**
Claim contradicted by the cited text. **R-08 | R1:m-02 (REFUTED).** Claim
contradicted by the cited text. **R-09 | R1:m-15 (REFUTED).**
"`VLoadPorts` unvalued" — valued at Block :235 (= 1). **R-10 | R1:m-20
(REFUTED).** "`vl_eff` undefined" — defined at Block §2 :37. **R-11 |
R1:m-38 (REFUTED).** "`StoreSetClearThreshold` unvalued" — valued in-set
at Block :200 (= 250000). **R-12 | R1:B-03 (REFUTED as a live defect).**
`bc_iew_squash_seqnum` occurs 0× in live IEW and 0× in Commit — the gap
exists only inside the deprecated IEWControl file. **R-13 | R1:M-12
(REFUTED as a live defect).** IEWControl :456 `!= 0` seqNum test is
deprecated-file-only; the live IEW check is the SRE cancel test (IEW
§2.5 :154). **R-14 | R1:M-04 (REFUTED as a live defect).** The
seqnum-vs-SRE clash is deprecated-file-vs-live, not live-vs-live (live
IEW §2.5 :154 states the SRE test). **R-15 | R2:5.17 (REFUTED).** No
"discarded by idx" in PSQ §3.7; responses are matched by `tlb_hint`.
**R-16 | R2:5.21a (REFUTED).** "StoreSetEnable has no homes" — it has:
StoreSet :160 `slvpredctl.VEC_LFST_ENABLE` bit 9 + Block :240. **R-17 |
R2:5.31 (REFUTATION OVERTURNED — defect is real).** The verifier claimed
grep `min(max(1` finds no clamp; the `min(…,8)` clamp IS present at
VectorLSQ :79. The clamp-vs-reject defect stands via R5 M-E31 — see
C-D09. Recorded here so the overturned refutation is not lost. **R-18 |
R2:§7.6 H-3 (REFUTED).** "No content anywhere" — VSQ :160 §3.3b is H-3's
content. **R-19 | R2:§7.6 SG-6 (REFUTED).** "1 occurrence, no content" —
LRQ :175 §3.7 is SG-6's content (superseded but content). **R-20 |
R2:§7.6 STO-5/STO-8 (NOT ESTABLISHED).** No occurrences found; the
review's "VSQ §2/§3.2" placement not confirmed. **R-21 | R5:M-A6
(REFUTED).** 0-bit widths correct: `BankAddrW` 2/1/0 at VLEN=128/256/512;
`TidW` 0 with `MaxThreads`=1. **R-22 | R5:M-B9 (REFUTED).** Misquote:
Block :301 says "NOT a block-boundary port", not "NOT a Parent W-row";
all three sites agree. **R-23 | R5:M-B12 (REFUTED).** Wrong row: the
zero-participation credit return rides W19, not `free_store`; :51 names
the trigger chain. **R-24 | R5:M-C14 (REFUTED).** Template App A #6
governs sub-block specs; Block §6 is flows not FSM; Block :531 disclaims
§6 as FSM.

**R5 §7 overturned items (15 — review-refuted, with the review's
reasons; coordinator spot-checked #1, #2, #5, #15, no error found):**
**R-25** #1 ORBSize tiered (residual PSQ :103 "4 scaled" — see C-D01).
**R-26** #2 two-call credit decrement (closed by shared `avail`). **R-27**
#3 cross-line scalar load cflow count (1 flow / 1 cflow). **R-28** #4
non-power-of-2 id (packed construction). **R-29** #5 `sre_id` zero
definitions (defined in v1 + Commit + ROB). **R-30** #6 `reissue_out` /
W4b / W20 no W-row (rows exist). **R-31** #7 squash uop-vs-instruction
design conflict (per-uop marking vs ROB-slot anchor; cancellation sets
point-identical; only old wording remains — see C-B07). **R-32** #8
zero-participation store pollutes frontiers. **R-33** #9 recovering
clear-cycle three-way conflict (FF-write / visible / test-expectation
cycles; Parent :251 forecloses re-admit reading) — **coordinator
partially disagrees**: the FF/visible distinction is not in the text,
so the wording defect survives — see C-E29. **R-34** #10 TLBI epoch
latch conflict (`translate_result` has 8 fields incl. epoch). **R-35**
#11 MergeBuffer never-release path. **R-36** #12 PSQ evict-youngest
breaks I18. **R-37** #13 `is_frag1` three positions (Block :143/:155 +
StoreUnit :69 same caliber; PSQ :328 vs :332 different assertion
objects, co-true) — does NOT address R2:5.2 (PSQ :277 G-31 strike), see
C-C23. **R-38** #14 `redirect_clean` effective-cycle conflict (three
faces of one pass convention). **R-39** #15 `write_addr` absent from
Block §3 census (M6 cross-ref discipline; caveat: tension with §3's
"sole contract home" stands — see C-G14).

## §13. Unverifiable (3)

**U-01 | R5:M-A7 (UNVERIFIABLE).** The review itself flags it as not
secondarily re-verified; "RAR :160 written per 256" is false (no "256" in
RAR); the "256 ≡ 240" chain does not follow. **U-02 | R4:Q8
(UNVERIFIABLE).** Gate-result numbers — gate tools were not run in this
consolidation (hard rule); partial corroboration only (Parent §1.2b
recount = 38 rows). **U-03 | R4:Q11 `scheduled` (UNVERIFIABLE).**
WriteBack sense of `scheduled` lies outside the 15-file scope.

## §14. Carryover — R5 §8 unreviewed unit findings + §10 disagreements (NOT verified)

These were extracted from R5's main report but were never put through
the adversarial re-review, and the consolidation did not verify them
against spec text. They are listed here so nothing is dropped; they are
NOT claimed valid.

**C-§8-1 memoryType classifier (3 sub-items):** 3 unused encodings;
`isCacheable` at `b100`; `PBMT=11`. **C-§8-2 §6 vs sub-block (6):**
admission gate; record-free last-sibling; `fence.i` port; aq-load
placeholder; squash two calibers; LRQ `rob_idx` range. **C-§8-3 §3 port
contract:** authority inversion; `entry_id` circular definition.
**C-§8-4 VectorLSQ structural (3):** SEW≠EEW unit model; WHOLE
hard-raise vs tolerate; `chunk_idx` formula. **C-§8-5** test dirs/names.
**C-§8-6 Block §7 self-certifying assertions:** line/hit-count falsified;
§2 anchors misaligned 2 lines. **C-§8-7 FreeList dead fields/reset (3):**
reset value; free-degree invariant; free writes committed state.

**R5 §10 disagreements (4, carryover-adjacent):** (1) MergeBuffer
survival re-discuss if the goal is fewer structures (S7 unit argued for
merging MB into VLQ + LoadUnit); (2) RAR/RAW merge landing point
(unresolved — which file owns the merged RAR/RAW text); (3) whether the
§8 carryover items above should be promoted to Blockers or closed as
unit-level noise (the main report and the verify files disagree on
threshold); (4) whether the 21-Blocker count should include the §8
items (which would raise it) or stand as the adversarially confirmed set.

## §15. Coverage accounting

| Review | Claimed | Extracted | Reconciliation |
|---|---|---|---|
| R1 findings | 122 (9 B + 60 M + 46 m + 7 n) | 122 | Exact. Verdicts: 73 VALID, 38 PARTIAL, 11 REFUTED, 0 UNVERIFIABLE. |
| R1 duplication | 89 (56 AGREE + 33 DRIFT) | 89 | Exact. 12 sampled (6+6) all VALID as labeled; 77 extracted-only. |
| R1 merges | 22 | 22 | Exact (raw 23 − 1 dedup as R-F2; R-G2 numbering skipped). 6 sampled (5 VALID + R-F2 PARTIAL); 16 extracted-only. + 11 do-not-merge (extracted) + 8 verified-closed S4–S11 (extracted, not re-verified). |
| R2 §5 | "10 P0 + 35+ P1" | 52 atomic (8 P0 + 38 P1 + 6 P2) | **Not reproducible as stated.** §8.1's "10 P0" = §5's 8 P0 + §5.4 + §5.10 (promoted in §8.1 without relabelling §5); "35+" P1 not reproducible (27 labeled; 38 atomic); §1's "five" P0 contradicts §8.1's own 10-item list. Verdicts: 33 VALID, 16 PARTIAL, 3 REFUTED. |
| R2 §6.4 clusters | 22 | 22 | Verdicts: 4 VALID (C2, C13, C15, C16), 18 PARTIAL. (Verifier handoff says "CONFIRMED 3" in one line — detail list governs: 4.) |
| R2 §6.5 merges | 11 | 11 | Premise verdicts: 6 VALID (M-3–M-7, M-11), 5 PARTIAL (M-1, M-2, M-8, M-9, M-10). |
| R2 §8.3 rulings | 4 | 4 | R1 OPEN, R2 review-inconsistent, R3 PARTIAL, R4 OPEN (see C-H11). |
| R2 §7.6 | — | 3 checked | ADR §302 holds in substance; H-3 REFUTED; SG-6 REFUTED; STO-5/8 not established. |
| R3 findings | "3 blocking/major, 5 structural, 8 consistency, 4 clarity" | 33 numbered (F-1..F-7 + C-8..C-17 + L-8..L-12 + D-13..D-19 + G-5..G-8) | **Exec summary does not reconcile with body** (10 C items not 8; 5 L not 4; S1 appears 3× but G-5 duplicates F-1, so unique S1 defects = 2). Severity tally: S1×3, S2×7, S3×18, S4×5 = 33. Verdicts: 23 VALID, 10 PARTIAL, 0 REFUTED. |
| R3 Cleared | 8 | 8 | 8/8 CLEARED-CONFIRMED (spot-check basis; full sweeps not re-run for items 1, 3-part, 4-part, 7). Items: (1) 0 dangling links (97); (2) seqnum ban holds + MB heaviest user (30); (3) superseded-model residue clean (`gathered_bytes`=0); (4) numeric sweep (`DTLBPorts`=7 etc.); (5) no live open flags; (6) ordering-predicate algebra; (7) exactly 2 cross-file duplicate blocks, both intentional; (8) single numeric home real (§7 sweep (c)). |
| R4 findings | 8 (2 M, 6 m) | 8 | Exact. All 8 VALID. §4 reduce-candidates: 3 = 3 (VALID). §4.3 class (a): 1. §4.5 token table: 5 rows. Other checkable claims Q1–Q13: 7 VALID, 3 PARTIAL, 2 UNVERIFIABLE, 0 REFUTED (Q13 not scored). |
| R5 Blockers | 21 | 21 | Exact. 13 VALID, 8 PARTIAL, 0 REFUTED. |
| R5 Majors | 26 (claimed) | 32 (§4 lists A:1–7, B:8–13, C:14–18, D:19–23, E:24–32) | **Gap +6.** §1.2 funnel sums 21+26+15+1=63; with §4's 32 the sum is 69 ≠ 63. No reconciliation in the review. All 32 got verdict rows: 10 VALID, 17 PARTIAL, 4 REFUTED, 1 UNVERIFIABLE. |
| R5 Overturned | 15 | 15 | Exact (review-refuted; coordinator spot-checked #1, #2, #5, #15, no error found; #9 partially disagreed — see R-33 / C-E29). |
| R5 Structural | 1 | 1 | MergeBuffer survival — SUPPORTED AS JUDGMENT with leg corrections (see C-F12). |
| R5 §8 carryover | — | 19 sub-items / 7 groups | Not verified (see §14). |
| R5 §10 | — | 4 disagreements | Not verified (see §14). |

## §16. Limitations

- **Sampling.** R1's 89 duplication groups: 12 sampled (6 AGREE + 6
  DRIFT), 77 extracted-only. R1's 22 merge candidates: 6 sampled, 16
  extracted-only. R1's 11 do-not-merge + 8 verified-closed records:
  extracted, not re-verified. R3's 8 Cleared items: spot-check basis
  (full sweeps not re-run). R4's Q9: 2/7 seams spot-checked. R5's §7
  overturned list: 4/15 coordinator spot-checks.
- **No gate/census tools run.** By task rule, no gate tool was run in
  this consolidation; gate numbers (R4 Q8) are therefore unverifiable
  here. Spec text is the sole evidence base.
- **Scope differences.** R1 covered 49 files incl. neighbor blocks
  (Commit, Dispatch, IEW, FUPool, Scoreboard, PRF, ROB, ReadOperand,
  v1 files); R2–R5 covered the 15-file LSQv2 set (R4 also the template
  + ADR 0043). Neighbor-block and v1 findings therefore come only from
  R1 (Themes J, K). R1's deprecated-file findings (IEWControl) were
  re-scoped by coordinator adjudication (C-B02, C-B10, R-12–R-14).
- **Coordinator adjudications.** Five verifier verdicts were overruled
  on direct spec evidence, each flagged in place: R1 B-02 (VALID →
  PARTIAL, live IEW §2.5 carries the fields), R1 B-03 (VALID → REFUTED
  as live), R2 5.31 (REFUTED → defect real, VectorLSQ :79 carries the
  clamp), R2 5.27 (VALID → PARTIAL, recovery-window reconciliation
  unstated), R5 §7 #9 (review-refuted → wording defect survives, see
  C-E29). R2 cluster count corrected (4 confirmed, not 3).
- **Architect-owed (not invented).** `iq_completion_port_width`
  numeric value; `VectorLsIqSize` numeric default (needed to evaluate
  `LsInstEntries`); `RmapSquashWidth`; the `cause=killed` encoding
  choice (widen cause vs add `marked` bit); the single-writer choice for
  the VRF partial write (C-F03); the frozen-`ic_squash` vs §6.6 payload
  reconciliation (C-B03); plan-set authority (C-I16); v1 retention
  (C-K09). Nothing in this report supplies these values.
- **Pending decisions (unchanged).** No finding in this consolidation is
  ruled yet. Step-1 confirm-and-land (5 items, with 3 scope corrections)
  and Step-2 BLOCKER-family decisions remain with the user. This report
  is evidence, not a ruling.

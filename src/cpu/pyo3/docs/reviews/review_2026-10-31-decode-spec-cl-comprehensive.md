# Decode Block — Independent Spec/CL Comprehensive Review (2026-10-31)

> **Reviewer:** independent main-agent review (pyo3-debug session).
> **Independence:** performed WITHOUT reading `review_2026-10-28-decode-spec-cl-*`
> or any other reviewer's report. All findings below derive from a fresh
> line-by-line read of the two ruling specs, the CL, the interface dataclasses,
> and the block tests.
> **Reviewed artifacts:**
> - `docs/block_spec_cl/Decode_Block_Spec.md` (Rev 2, 2026-10-30, 879 ln)
> - `docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` (592 ln)
> - `pymtl3/o3/decode_cl.py` (2946 ln)
> - `pymtl3/o3/interfaces/decode_rename_ifc.py`, `fetch_decode_ifc.py`
> - `pymtl3/o3/params.py`, `interfaces/types.py` (constants only)
> - `pymtl3/o3-block-tests/Decode/` (122 tests, executed 2026-10-31)
> - Cross-block spot checks: `rename_cl.py` (decode_from rdy), `o3_core_cl.py`
>   / `frontend_cl.py` (dr_pop wiring), `pyisa/out/riscv/decoder.py`
>   (opClass producibility).

---

## 1. Executive summary

| Question | Verdict |
|---|---|
| Spec consistent? | **Yes** — internally consistent; the two prior pseudo-code defects (DR-flush on decode mispredict; dropping the mispredicted branch) are correctly fixed. Minor editorial defects (S-5, S-1). |
| Spec clear? | **Yes with gaps** — operative rules are inlined; but the `!rdy` semantics of the outgoing bundle/squash sends are undefined (S-3/S-4), and "pre-decoded" (§1.1) oversells what Fetch supplies (S-2). |
| Spec self-contained? | **Yes** — behavior is complete within spec+delta; §9 ruling index gives provenance. The is_non_speculative provenance chain is broken inside the spec itself (S-9). |
| Spec logically coherent? | **Yes** — Case 1/2/3-deferred, continuity rules 1–7, FSM priorities, commit-squash suppression, and the pair-law consequences all check out; open items O-1/O-2/O-4 are honest. |
| HW friendly? | **Mostly** — no CAM anywhere (verified, H-1), parallel gated target adders, O(1) flush + background reclamation, linked-list flagged as non-RTL. Main risk: the single monolithic decode stage is very deep at width 8 and §8.3's depth budget is incomplete (H-2). |
| Functionally correct (spec)? | **Yes** — case analysis is complete and coherent; fault handling and pair-law consequences are sound. |
| CL matches spec? | **Mostly.** The two known O-3 non-conformances are CONFIRMED and SHARPENED: (i) `is_non_speculative` is never populated AND has no carrier field (C-1); (ii) the DR-full handling is worse than "tail-repush can reorder/drop" — the mispredict-forward push silently DROPS the branch outright (C-2a), and the tail restore both reorders and can drop (C-2b). Plus minor divergences C-3..C-10. |
| Spec missing function statements? | **Yes, a few** — `!rdy` handling for decode_to_rename and the squash/BPU-correction outputs (S-3/S-4), is_non_speculative carrier point (S-9), block+unblock simultaneity priority (S-8), fault-decode exception policy (F-5). |

**Test evidence:** all 122 Decode block tests pass (`pytest
test_decode_cl.py test_decode_continuity.py test_decode_v2_members.py`,
4.5 s, 2026-10-31). No existing test drives the DR-full/PB-full corners of
C-2 — the O-3 failure modes are untested.

---

## 2. Spec quality findings

### S-1 (consistency, latent): opClass width vs the CL's own opClass numbering
Spec §1.3 declares `dr_inst_op_class` width 5, and both `fd_inst_op_class`
and `dr_inst_op_class` serialize through `& 0x1F`
(decode_rename_ifc.py:86, fetch_decode_ifc.py:98). But `decode_cl.py`
`_OPCLASS_MAP` assigns ints up to 70 (MatrixCmpOp=68, VectorConfigMovOp=70).
Any int >31 would be silently truncated by the 0x1F mask (68→4 = FloatAddOp,
70→6 = FloatCvtOp) on any to_dict/from_dict round trip. **Unreachable
today** — `pyisa/out/riscv/decoder.py` can emit only `SimdAddOp` (18) beyond
the base set (verified by grep) — but it is a real contract trap the moment a
vector/matrix opClass activates. Fix: trim `_OPCLASS_MAP` to the producible
set, or widen OpClassWidth, and state the invariant in §1.3.

### S-2 (clarity): "arrive already pre-decoded" (§1.1) vs full re-decode (§3.7)
§1.1 says instructions arrive "already pre-decoded (size, branch metadata,
prediction pair, bb_idx)", yet §1.3/§3.7 have Decode derive opClass,
register operands, branch flags, serialization and memory classification
from the raw `static_opcode`. In truth Fetch pre-decodes only size/branch
metadata; Decode performs the full ISA decode. Reword §1.1 to avoid implying
a shared decode result (this also matters for HW: it decides whether decode
trees live in Fetch or Decode).

### S-3 (missing statement): `!rdy` semantics of the decode_to_rename send
§4.1 phase 9 says "Bundle/interface sends with rdy checks" but never says
what happens when `rdy` is False. The CL: the bundle is buffered for the
cycle; if not accepted it is **silently dropped** at the next cycle's buffer
reset (decode_cl.py:1829-1836 clears `_next_caller_decode_to_rename_valid`),
leaving the instructions resident in the DR buffer and never re-presented in
a later bundle. This is safe today ONLY because Rename's `decode_from.rdy`
is `not _pending_decode_valid` — a single-slot handoff that Rename's
`up_rename` drains earlier in the same cycle (M<U constraint), so `rdy` is
effectively always True when Decode checks. Spec must state the intended
`!rdy` behavior (retry vs drop); if retry, the CL is wrong; if
drop-with-DR-residency is intended, the spec must define who re-sends.

### S-4 (missing statement): squash/correction outputs must be unconditionally accepted
Same pattern, higher stakes: `dec_squash_*` / `dec_bpu_*` are described as
combinational same-cycle (§1.4/§1.5/§4.2) with no acceptance rule. The CL
wraps them in rdy checks and drops them after one cycle if not accepted
(decode_cl.py:2318-2353) — but by then Decode has already set
`Squashing`, flushed the preload buffer, and invalidated the continuity
record. A dropped squash = lost redirect + divergent stream. The only safe
contract is "squash/correction sends are unconditionally accepted (no
rdy)". State it; simplify the CL to match.

### S-5 (editorial): delta spec has two sections numbered §1.5
"Insert-path additions" and "What is NOT changed" are both headed §1.5.
Renumber to §1.5/§1.6 (downstream §1.5 references exist in text).

### S-6 (self-containedness): OK
The main spec inlines every operative rule and cites rulings; §9 is a real
ruling index and correctly marks O-1/O-2/O-4 open. The v2 delta is declared
authoritative for its changes and the main spec's integrated statements
(Case gates, anchor law, k_cnt absence) match the delta verbatim.

### S-7 (consistency): `dr_pop` removed from the contract yet still exposed
§1.2 says `dr_pop`-style pop ports and `dr_tid_*` status signals "are
removed from the contract". The component still constructs
`s.dr_pop` (CalleeIfcCL) and `get_dr_tid_*` accessors (decode_cl.py:858-886,
2818-2836); grep confirms neither is wired in `o3_core_cl.py` /
`frontend_cl.py` — they exist for standalone tests only. Either sanction
"test-only port, unwired in integration" in §2.2 or delete; today the
boundary surface disagrees with the contract text.

### S-8 (underspecified): simultaneous block+unblock priority
§1.6 defines both pulses but not their relative priority if both arrive in
one bus beat for the same tid. The CL applies block then unblock
(unblock wins; decode_cl.py:1874-1877). State the priority or forbid the
co-occurrence.

### S-9 (spec-internal): the is_non_speculative provenance chain is broken
§1.3 marks `dr_inst_is_non_speculative` as **(D)** = "populated by Decode
from the instruction encoding (§3.7)". But §3.7's `populate_d_fields`
operates on the Fetch→Decode record, and `DynInstFetchDecode` has **no**
`fd_inst_is_non_speculative` carrier field (fetch_decode_ifc.py:23-84).
As written the (F)/(D) mechanism cannot be implemented: either add the
carrier field to the interface (and populate it in §3.7), or state that the
§3.5 set is stamped at the fetch→decode-rename conversion. This sharpens
O-3: the fix is an interface addition, not a one-line assignment.

### S-10 (coherence checks that PASS)
- Case-1 gate (`pred_taken ∧ ¬control`) and Case-2 gate
  (`isDirectControl ∧ (isUncondControl ∨ pred_taken)`, plus
  `uncond_flush_ft`) match delta §3.1 verbatim; a predicted-NT conditional
  correctly never enters Case 2.
- Continuity rules 1–7 are mutually consistent; rule 3 invalidation prevents
  double-fire; fault exemption (rule 4) + non-anchoring (rule 5) compose
  correctly; rule 6 ordering holds because Case 1/2 break first.
- Commit-squash priority is structurally exclusive (Squashing threads are
  selection-ineligible), and the BPU-suppression defense is correctly
  scoped to the same tid.
- Pair-law consequence (stale `pred_pc` → resolver double-compare) is
  correctly flagged open (O-2) with the conservative rule (never fix up).
- FSM: two functional states + stats-only Idle; unconditional
  Squashing→Running with selection-level stall gating — the previously
  contradictory conditionality is resolved coherently.

---

## 3. Hardware-friendliness findings

### H-1 (PASS): No CAM anywhere
Verified: preload/DR buffers are per-thread FIFOs over an indexed pool;
selection/drain eligibility is small comparator banks; the only content
addressing is by tid/index. Spec §8.1's claim holds.

### H-2 (main risk, partially acknowledged): monolithic decode stage depth
At width 8 one stage spans: 8× per-field decode trees (opClass + per-operand
reg extraction + branch flags + immediate extraction) + fflags injection +
8× (target adder + 64-bit compare) + continuity 64-bit compare + NOP
predicate + priority mispredict select + queue push. §8.3 mandates
registered preload staging for width>2 (good) but its depth list omits the
continuity comparator, the NOP predicate and the arbiter. Options the spec
should at least name: (a) split (D)-population into its own stage (costs 1
cycle on the mispredict-detection path, §4.3); (b) accept the depth with
frequency data. O-4 covers only adder serialization.

### H-3 (PASS): parallel target adders
`decodeWidth` × (`PC + sign_ext(imm)` + 64-bit compare), gated by
`isDirectCtrl` for power; first-mispredict = parallel compare + priority
select. The serialization trade-off reasoning in §8.4 is sound.

### H-4 (PASS with a spec TODO): O(1) flush + background reclamation
The O(1) head/tail/count reset + background valid-bit reclamation is the
right RTL form. The reclamation FSM and the "allocation accounting must
tolerate the background window" rule are named but not specified — add the
FSM sketch and the accounting invariant when this block goes to RTL.

### H-5 (PASS): storage modeling honesty
The linked-list StorageManager is explicitly flagged as a modeling
convenience with no one-cycle RTL form at width 8; multi-pop index math is
prescribed. Correct posture.

### H-6 (minor): two availability sources in one block
Decode selection uses the message-carried `fd_tid_not_empty` snapshot from
the delivered beat; drain selection uses the live
`_cfg_fetch_tid_not_empty(tid)` query. The spec blesses the snapshot as
transport (§1.1), but the asymmetry is unforced: worst case the snapshot is
stale-optimistic and a selection is wasted (self-correcting next cycle).
Unify or document.

### H-7 (minor): CL throughput corners
(i) The CL decode loop bounds POPS (`for _ in range(decodeWidth)`), so
squashed stragglers consume batch slots — up to `decodeWidth` pops may yield
0 decoded instructions; the spec's while-loop processes up to `decodeWidth`
non-squashed per cycle. (ii) The mid-batch DR-full break (C-2) stalls the
batch. Neither breaks correctness; both are throughput deviations the spec's
§8.5 "sustained decodeWidth/cycle" claim does not cover for the CL.

---

## 4. Functional-correctness findings (spec)

### F-1 (PASS): case coverage is complete
Case 1 (control miss), Case 2 (direct target/direction), Case 3 deferred,
continuity, commit squash, true-NOP, fault flow, machInst==0 — every
input class has a stated outcome, and the outcomes compose (fault exempts
continuity, NOP invalidates the anchor, etc.).

### F-2 (PASS): mispredict-forwarding + preload-only flush are the right call
The causing branch flows to Rename; only the preload buffer flushes; no
backward-bus broadcast (nothing older than the branch is wrong-path). The
spec's own history note documents why the previous revision was wrong.

### F-3 (PASS, open item honest): resolver double-compare
O-2 is correctly open with the pair-law-conservative rule (keep stale
pred_pc, never fix up).

### F-4 (cosmetic): pseudo-code mispredict push not reflected in `count`
§3.2's pseudo-code pushes the branch inside `check_early_mispredict` but
never increments `count`; the CL increments and presents it in the same
beat (more coherent for bundle sizing). Cosmetic; no behavior difference.

### F-5 (minor, missing statement): decoder exception policy
"A faulting instruction flows with (D) fields populated best-effort" — what
if the encoding is garbage and the decoder itself raises? The CL catches
KeyError/ValueError/AttributeError around the pyisa decode and falls back to
manual immediate extraction, deliberately propagating TypeError
(decode_cl.py:1510-1522). State the policy or declare it model-only.

---

## 5. CL vs spec conformance findings

### C-1 (CONFIRMS O-3, sharpened): `is_non_speculative` never populated
`_populate_d_fields` computes `serialize_after` exactly per §3.5
(fence.i ∨ CSR-6 ∨ sfence.vma; plain fence and funct3=0 excluded — verified
against params/EXTENSION 2), but `is_non_speculative` is left 0 everywhere,
and the trap/return-family rows (ns=1) are not computed at all. Root cause
includes S-9: no carrier field. Consequence: ROB insert / IQ gating never
see a non-speculative mark for FENCE.I / SFENCE.VMA / CSR / ecall/ebreak/
mret/sret/wfi.

### C-2 (CONFIRMS O-3, sharpened): DR-full handling has TWO failure arms
The spec's `push_capacity_for` pre-check does not exist; capacity is
checked only at push time.
- **(a) Mispredict-forward drop (worse than O-3's wording).** The mispredict
  path ignores `_dr_push_tail`'s return (decode_cl.py:2063-2067): if DR had
  ≥ quota−1 occupied at selection and the mispredict fires at batch position
  ≥2, the causing branch is neither pushed nor restored — it is **silently
  dropped**, leaving a seqnum hole and stalling Commit: exactly the failure
  §3.2's forwarding rule exists to prevent. Reachable whenever the backend
  backs up far enough.
- **(b) Tail restore = reorder + possible drop.** The normal push failure
  path does `_pb_push_tail` (decode_cl.py:2187-2191): the restored
  instruction lands BEHIND same-cycle fetch-delivery pushes in the pending
  push buffer (reorder — §3.2 forbids), and if the PB is at quota
  `_pb_push_tail` returns False and the instruction is silently dropped.
  Reachable: PB full + DR ≥ quota−1 in the same cycle.
Fix mechanism: implement the spec's pre-check (never pop without push room;
guarantee capacity for a potential forwarded branch before each pop; if a
restore is ever needed, restore at HEAD).

### C-3 (new, minor): absent `bb_idx` coerced to 0 for the BPU anchor
`bpu_req.dec_bpu_bb_idx = getattr(inst, "fd_inst_bb_idx", 0)`
(decode_cl.py:1731). The I6 convention (both interface files) says 0 is a
LEGAL row and absent must stay `None`. Unreachable in integrated v2 (every
completed instruction carries a bb_idx) but a latent wrong-row anchor for
standalone/fault paths. Use the None sentinel and let BAC validate.

### C-4 (new, minor): dead `fd_inst_ftq_is_branch` plumbing
The value is read (decode_cl.py:2026) and threaded into
`_check_early_mispredict` but never used inside (Case 3 is dead per delta
§3.1). The delta says the dead predicate's plumbing is deleted; this
remnant should go with the O-3 cleanup.

### C-5 (new, minor): drain gate has one extra condition
`_select_drain_thread` adds `_dr_not_full(tid)` to §3.1's four drain
conditions. Conservative, deadlock-free (Rename eventually pops), but a
behavioral difference vs the spec's stated gate. Document in §3.1 or remove.

### C-6 (new, minor): selection vs drain availability-source asymmetry
See H-6.

### C-7 (new, minor): bundle `dr_valid` array sized by the wrong parameter
The pre-allocated request sizes `dr_valid`/`dr_insts` with
`cfg_decode_rename_buf_size` (decode_cl.py:761-765) while §1.2 fixes the
bundle at decodeWidth; `dr_size` + padding keep it functionally correct.
Cosmetic contract mismatch.

### C-8 (PASS): verified-conformant core behavior
Verified line-by-line against the spec/delta:
- Case-1/Case-2 predicates incl. `uncond_flush_ft` and the
  `actual_target is not None` guard (model-robustness addition, see F-5);
- `dec_bpu_branch_taken = pred_taken ∨ is_uncond` (ADR-0015 Part 1);
- `dec_bpu_inst_size` 32b/16b encoding; full §1.5 payload field set;
- continuity: expected_next form, within-cycle chain via `_next_cont_*`,
  violation acts = Case-1 pair, `b` discarded, fault exemption both sides,
  NOP/fault non-anchoring, one-correction-per-cycle, rule-3 invalidation on
  all three redirect sources (decode squash, continuity raise, commit
  squash);
- true-NOP predicate exactly §3.8 (IntAlu/IntMult/IntDiv whitelist via the
  int→str map, No_OpClass excluded so illegal encodings trap, x0-discard
  and fault/serialize/branch/return exclusions), `dr_valid=False` channel;
- x0-dest discard; fflags injection (source appended, dest appended with
  dest[0] compaction, re-slice re-assignment, `can_issue` after injection);
  serialize set; branch-type mapping; memory classification (LR/SC/AMO);
  force_virt; CBO/hlv size extraction (CL extras consistent with LSQ
  plans);
- squashed-straggler skip; preload-only flush on decode squash; both-buffer
  flush on commit squash; same-cycle pending push/pop kill on flush;
  commit-squash BPU suppression (defense-in-depth, structurally
  unreachable); Squashing one-cycle transient gated on committed state;
  phase ordering matches §4.1 (bc → fetch pull → un-squash → select+decode
  → drain → squash dispatch/suppression → status → dispatch);
- M<U constraints for fetch_from/backward_ctrl; the cross-component
  constraint comment correctly explains why CallerIfcCL M<U belongs to
  FetchCL.

### C-9 (latent): op-class map/width — see S-1.

### C-10 (latent): bundle/squash `!rdy` drop semantics — see S-3/S-4
(unreachable today because Rename's rdy is an always-drained single-slot
handoff; undefined in spec; wrong if retry was intended).

---

## 6. Test evidence and coverage gaps

- **Executed:** `o3-block-tests/Decode`: **122/122 pass** (4.5 s).
- Coverage present: construction/reset, buffer ops (push/pop/flush/
  multi-thread isolation/shared-pool), selection (RR, stall skip, DR-full
  skip, squashing skip), decode of representative encodings, mispredict
  cases, continuity (within-cycle, cross-cycle, pred-taken target, fault on
  a and b), v2 members (NT-leading-member not a control miss; Case-2 arms;
  BTB-miss stays dead; no-k_cnt payload).
- **Gaps:** no test drives DR-full mid-batch (C-2a drop) or PB-full restore
  (C-2b reorder/drop); no test asserts `is_non_speculative` (C-1); no test
  covers simultaneous block+unblock (S-8). These are precisely the corners
  where the known non-conformances live.

---

## 7. Recommendations (ordered)

1. **C-1/S-9:** add `fd_inst_is_non_speculative` to `DynInstFetchDecode`
   (or stamp at conversion), populate per the §3.5 table, add a test.
2. **C-2:** implement the spec's `push_capacity_for` pre-check (capacity
   guaranteed before each pop, including room for a potential forwarded
   branch); if a restore is ever needed, restore at HEAD. Add DR-full /
   PB-full corner tests.
3. **S-3/S-4:** write the `!rdy` rules into §1.2/§1.4/§1.5/§4.1: bundle
   send = retry-or-defined-drop; squash/correction sends = unconditional.
   Align the CL.
4. **Spec edits:** S-2 (pre-decoded wording), S-8 (block/unblock priority),
   S-5 (duplicate §1.5), S-7 (sanction or delete `dr_pop`), F-5 (decoder
   exception policy), S-1 (opclass width invariant).
5. **Cleanup (trivial-fix class):** C-3 (bb_idx None sentinel), C-4 (dead
   ftq_is_branch plumbing), C-7 (bundle width), C-5 (document or drop the
   extra drain condition).
6. **H-2:** extend §8.3's stage-depth budget with continuity comparator,
   NOP predicate and arbiter, and name the split-stage alternative
   explicitly (O-4 companion).

---

## 8. Disposition

The Rev-2 spec is a substantial improvement: internally consistent,
coherent with the v2 delta, honest about open items, and hardware-aware in
its mapping notes. The CL is a faithful realization of the great majority
of the contract, with the two known O-3 non-conformances confirmed and now
precisely characterized (C-1, C-2a/b), plus a set of minor/latent
divergences that are all cheap to close. No new spec-gap requiring a user
design ruling was found beyond the already-open O-1/O-2/O-4 set; S-3/S-4
(!rdy semantics) are the only missing spec statements with correctness
potential, and they are unreachable in the current integration.

*End of review.*

# Decode Block — Spec/CL Independent Comprehensive Review (Consolidated)

> **Date:** 2026-10-28
> **Scope:** `docs/block_spec_cl/Decode_Block_Spec.md` (v1, 520 lines) together with
> `docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` §2.3/§3 (v2 delta), versus the
> CL implementation `pymtl3/o3/decode_cl.py` (2,946 lines),
> `pymtl3/o3/interfaces/fetch_decode_ifc.py`, `pymtl3/o3/interfaces/decode_rename_ifc.py`.
> **Review dimensions:** (A) spec consistency / clarity / self-containment / logical
> coherence; (B) hardware friendliness (CAM, logic-level balance, throughput / latency);
> (C) functional correctness (spec-level and CL-level, cross-checked against the gem5
> reference `src/cpu/o3/decode.cc` and the governing ADRs); (D) CL↔spec match, including
> functions present in one and missing in the other.
> **Independence:** performed entirely in the main agent context, in one pass. No other
> report in `docs/reviews/` was read; no sub-agents were used. Sources read: the specs
> above, `Rename_Block_Spec.md` §1.1, ADR-0012 / ADR-0048 / ADR-0052 (D16/D17),
> `pyisa_Decode_Info_Gap_Analysis.md`, `pyisa/out/riscv/isa_header.py` (flag ground truth),
> `rename_cl.py` / `fu_pool_cl.py` / `o3_core_cl.py` / `frontend_cl.py` (consumer side),
> and gem5 `src/cpu/o3/decode.cc` as behavioral reference.

---

# Revision 2 (2026-10-30) — Post-update re-review

The Decode spec has been rewritten in place as **Revision 2** of
`Decode_Block_Spec.md`, with every behavioral statement aligned to a ruling
source (ADR-0012, ADR-0015 + 2026-08-26 addendum, ADR-0048 + resolve-training
plan-set 2026-09-26 R1–R12, ADR-0052 D16/D17 #101/#112/#114, prediction-record
law plan-set 2026-09-24 ruling 3, plan-sets 2026-08-10 / 2026-08-12 EXTENSION 2 /
2026-08-13 / 2026-08-23 / 2026-09-22, Rename §1.1, v2 delta §3.1, gem5 parity).
Findings of this review that could be ruled are **resolved in the spec**;
findings without a ruling basis (or requiring implementation work) are **marked
still open** in the new spec §9 (items O-1…O-5).

## Re-visiting the four review questions (post-update)

| Question | Verdict at review (2026-10-28) | Verdict after spec Revision 2 |
|---|---|---|
| Spec consistent? | **No** — ≥5 internal contradictions | **Yes.** §1.2 rewritten to the Rename §1.1 flat bundle; §3.3 pseudo-code reconciled with §1.5 signal semantics; §4.1 phase ordering de-circularized; §3.1 vs §2.1 selection condition unified; quota text/widths reconciled (§2.1/§7). Residual uncertainties are explicitly parked as open items (O-1…O-5), not left as contradictions. |
| Spec clear / self-contained? | **No** — undefined names; 2 functional blocks only in ADRs/code | **Yes, for all ruled behavior.** §1.3 is now the complete field contract ((F)/(D)/(R) provenance); §3.5 carries the normative serialization-set table; §3.6 states the stream-continuity check in full (rules 1–7); §3.7/§3.8 state operand-population and true-NOP rules; pseudo-code uses only defined names. ADR citations are rationale, not the only definition. The one deliberately un-claimed field (`branch_confidence_high`) is marked open instead of asserted. |
| Spec hardware friendly + functionally correct? | **Mixed / not as written** | **Yes on both, per §8.** HW: no CAM anywhere; circular-FIFO multi-pop replaces pointer-chase as the normative form; O(1) flush + background reclamation; registered staging normative at width >2 (logic-depth balance); the adder trade-off stated honestly. Functional: the two destructive pseudo-code bugs (DR flush on mispredict, dropped branch) are corrected to gem5/CL parity; DR-full handling now has an order-preservation invariant; §4.3 costs (incl. the resolve-time second compare) are stated. |
| CL matches spec / spec missing function statements? | **CL sound but ≥12 divergences; ≥10 spec-missing statements** | **Spec now states every behavior the CL performs** (continuity check, injection rules, x0/fflags, mem flags, force_virt, serialization set, true-NOP, DR-full rule, uncond-flush rule, commit-squash mechanism, fault path). Remaining gaps are one-directional: CL conformance work (O-3) and un-ruled design items (O-1, O-2, O-4, O-5). |

## Findings disposition (all 22 findings)

| # | Finding (as reviewed) | Disposition |
|---|---|---|
| A-D1 | §3.3/§5.2 flushed DR buffer on decode mispredict | **Resolved** — spec Rev-2 §3.3/§5.2: preload-only flush (gem5 `decode.cc:354–362` parity) |
| A-D2 | §3.2 dropped the mispredicted branch | **Resolved** — §3.2/§3.3: causing instruction forwarded to Rename before batch stop (gem5 `:696–700`) |
| A-D3 | ≥10 missing function statements | **Resolved** — §3.5 table (serialization set), §3.6 (continuity, rules 1–7), §3.7 (x0, D9 fflags, mem flags, force_virt, can-issue ordering), §3.8 (true-NOP), §3.2 (DR-full rule, fault/illegal path), §3.3 (`uncond_flush_ft` rule), §3.4 (priority mechanism) |
| A-D4 | §1.3 provenance wrong / fields missing | **Resolved** — §1.3 rewritten: (F)/(D)/(R) truth table; `bb_idx`/`fault_addr`/`force_virt` added; `static_opcode` redefined as raw encoding; RegId class namespace stated. `branch_confidence_high` → **open (O-1)** |
| C-2 | 4 fields never cross the D→R boundary | **Split** — `serialize_before`/`is_barrier`: **resolved** as reserved-0 (verified: no pyisa RV64 producer); `is_non_speculative`: **ruled** in §3.5 but CL population **open (O-3)**; `branch_confidence_high`: **open (O-1)** |
| C-1 | CL DR-full push-back reorders/drops | **Ruled, CL fix open (O-3)** — §3.2 invariant: capacity pre-check + head-restore; the CL tail re-push must change |
| B-1 | linked-list 8-wide pop; 16/cycle synchronous flush | **Resolved in spec** — §8.1/§8.2: circular-FIFO multi-pop + O(1) flush with background reclamation are normative |
| B-2 | single-cycle bypass mega-stage | **Resolved in spec** — §8.3: registered staging normative at `decodeWidth > 2` |
| B-3 | "1–2 active adders" unrealizable | **Resolved in spec** — §3.3/§8.4: parallel adders default; serialization is an explicit latency trade-off → **open (O-4)** only as a frequency decision |
| B-4 | dual availability mechanisms; optimistic latency table | **Resolved in spec** — §1.1 transport note (one normative availability fact), §4.2 corrected (pull round-trip ≥1 cycle) |
| A-D5 | dec_bpu semantics vs §1.5 descriptions | **Resolved** — §1.5: `branch_mispredict` = corrective-vs-simple; `branch_taken = pred_taken ∨ is_uncond` (ADR-0015 Part 1), valid only when corrective |
| A-D6 | isNop 3-way divergence | **Resolved** — §1.3 `is_nop` reserved-0; §3.8 `dr_valid=False` is the only NOP channel (ADR-0012) |
| A-D7 | §4.1 circular phases; §3.1 vs §2.1 selection | **Resolved** — §4.1 reordered (delivery→select→decode→drain); §3.1 eligibility `fetch ∨ preload`, ¬Squashing; drain selection split from decode selection |
| A-D8 | soft-quota text vs widths vs CL hard caps | **Resolved in spec** — §2.1/§7 widths fixed (`log2(pool+1)`); CL MT hard-cap → **open-optional (O-5)** |
| A-D9 | FSM 3-state / transition contradictions | **Resolved** — §6: 2 functional states, stats-only Idle, unconditional un-squash |
| A-D10 | undefined pseudo-code names | **Resolved** — §1.3 contract names; §3.7 decode functions defined |
| A-D11 | stale §1.2 hybrid, deleted rows, naming drift | **Resolved** — §1.2 rewritten (Rename §1.1 authoritative); `bc_rename_block` naming unified |
| A-D12 | dead/optional signals normative | **Resolved** — §1.1 marks `fd_tid_count`/`fd_tid_not_full` optional |
| C-3 | second resolve-time mispredict on recovered branches | **Partially resolved** — §3.3 resolver note makes the consequence + pair-law rationale normative; suppression decision **open (O-2)** (plan-set 2026-09-24 ruling 3 requires `pred_pc` stay stale until ruled) |
| C-4 | branch_taken=1 on control miss | **Resolved** — §1.5 redefinition (ADR-0015 Part 1; informational for simple squashes) |
| C-5 | serialize set ≠ pyisa flags | **Resolved** — §3.5 normative table + documented deviations (EXTENSION 2 funct3=0 exclusion; plan-set 2026-08-23 sfence.vma) |
| C-6 | dead CL helpers, unused param, unreachable suppression | **CL cleanup open (O-3)** (spec unaffected) |

## Still-open items (carried into spec §9)

- **O-1** `branch_confidence_high`: produce at attach vs. delete from Rename §1.10 — no ruling exists.
- **O-2** Suppress the redundant resolve-time squash on decode-recovered branches — perf decision, un-ruled.
- **O-3** CL conformance: DR-full order preservation (C-1), `is_non_speculative` population (C-2), dead-helper cleanup (C-6).
- **O-4** Adder serialization for very-high-frequency targets — PPA decision.
- **O-5** Soft-quota sharing in the CL beyond `MaxThreads=1`.

---

## 0. Executive summary (as of the 2026-10-28 review; superseded in part by Revision 2 above)

**Verdicts against the four review questions:**

| Question | Verdict |
|---|---|
| Spec consistent? | **No.** ≥5 internal contradictions (§1.2 body vs its own REVIEW note; §3.3 pseudo-code vs §1.5 signal descriptions; §4.1 phase ordering circular; §3.1 vs §2.1 selection condition; soft-quota text vs count widths). |
| Spec clear / self-contained? | **No.** Pseudo-code uses ≥8 field/function names never defined in the spec (`machInst`, `readPredTarg`, `isControl`, `bb_idx`, `branch_offset`, `isSquashed()` …); two whole functional blocks (stream-continuity check, operand-injection rules) exist only in ADRs / code, not in the spec. |
| Spec logically coherent / functionally correct? | **Not as written.** Two pseudo-code statements, if implemented literally, are functionally destructive: `initiateDecodeSquash` flushes the decode→rename buffer (kills correct-path older instructions), and the decode loop drops the mispredicted branch on the floor (seqnum hole → Commit cannot retire it). The CL and gem5 both do the opposite. |
| Hardware friendly? | **Mixed.** Good: no wide CAM, per-thread FIFO discipline, gated target adder concept, one-thread-per-cycle simplicity. Bad: the 8-wide linked-list pop/push is pointer-chasing (8 dependent reads/cycle) plus up-to-16-entry synchronous flush; the "bypass" path is one combinational mega-stage (fetch-in → 8× decode trees → 8× adder+compare → buffer push); the "1–2 active adders" claim is not realizable for first-mispredict search. |
| CL matches spec? | **CL is functionally sound (matches gem5/ADRs) but diverges from the spec in ≥12 identified behaviors**, and the spec is missing ≥10 function statements the CL performs. The CL also has **1 real functional bug** (DR-full push-back: reorder / silent drop) and **1 systemic latent gap** (4 promised per-instruction fields never cross the Decode→Rename boundary). |

**Severity distribution:** 3 High (H-1…H-3 style findings below), 8 Medium, 7 Low. The two
spec pseudo-code bugs (D-1, D-2) and the CL push-back bug (C-1) are the must-fix items.

---

## Part A — Spec quality: consistency, clarity, self-containment, coherence

### A-D1 (HIGH) — §3.3 `initiateDecodeSquash` flushes the decode→rename buffer; this would destroy correct-path instructions

[Decode_Block_Spec.md §3.3](../../block_spec_cl/Decode_Block_Spec.md) pseudo-code
(`initiateDecodeSquash`, lines 314–339) ends with:

```
// Flush decode-to-rename buffer entries for this thread
decodeToRenameBuf.flush_all(tid)
```

and §5.2 ("Early Mispredict Flow") repeats it ("flush preload buffer + decode-to-rename
buffer for tid"). **This is functionally wrong.** At a decode-time mispredict, the
decode→rename buffer holds only *older* instructions (already decoded before the branch
in this or earlier cycles) — all of them correct-path and required to retire. Only the
preload buffer holds wrong-path (younger) entries. Flushing the DR buffer silently
deletes live instructions → seqnum holes larger than the tolerated NOP gap and lost
architectural work.

The CL deliberately does **not** flush it
([decode_cl.py:1748–1754](../../pymtl3/o3/decode_cl.py#L1748-L1754), comment: *"NOTE:
_dr_flush_all is intentionally NOT called here… Flushing dr would lose valid
instructions that must reach Rename and eventually Commit"*), and gem5 doesn't either
(`decode.cc:354–362` clears only `insts[tid]`/`skidBuffer[tid]`, the undecoded young
queues). The spec is the sole wrong party.

### A-D2 (HIGH) — §3.2 decode loop drops the mispredicted branch; CL and gem5 both forward it

Spec `decodeInsts` pseudo-code (§3.2, lines 250–274): `if checkEarlyMispredict(inst,
tid): break` **before** `push_tail(tid, inst)`. The offending branch is therefore never
pushed to the decode→rename buffer. But the branch is *correct-path*: the redirect target
(§4.3) is the branch's own target (Case 2) or its fallthrough (Case 1), and Fetch never
re-fetches the branch itself. Dropping it leaves a permanent hole in the seqnum stream and
prevents Commit progress.

CL pushes the branch and then breaks
([decode_cl.py:2043–2072](../../pymtl3/o3/decode_cl.py#L2043-L2072), *"On mispredict,
still send the branch instruction to Rename… Without this… a 'hole' in the seqnum
stream"*). gem5 does the same — `decode.cc:696–700` enqueues the inst into `toRename`
*before* the mispredict checks at :707–743. Spec must be corrected to "push, then break".

### A-D3 (HIGH) — Missing function statements: the spec omits ≥10 behaviors the CL performs

The CL performs all of the following with **no statement anywhere in the Decode spec**
(checked; some live only in ADRs or CL comments):

1. **Stream-continuity check** (ADR-0052 D16 step 2 / #101)
   ([decode_cl.py:2074–2123](../../pymtl3/o3/decode_cl.py#L2074-L2123)): per-thread
   continuity record (`_state_reg_cont_*`), expected-next computation, a whole new squash
   class (resteer to `expected_next(a)`, `dec_bpu_squash` without
   `dec_bpu_branch_mispredict`, instruction `b` discarded un-pushed), invalidation rules
   on every squash/redirect, fault-rider exemptions, and a want-0 perf counter
   (`decode_continuity_squashes`). This is an entire functional block with FSM-equivalent
   state; a reader of the block spec cannot know it exists. (Tested in
   `o3-block-tests/Decode/test_decode_continuity.py`.)
2. **x0-dest discard** (`num_dests → 0` when rd == x0, [decode_cl.py:1317–1325](../../pymtl3/o3/decode_cl.py#L1317-L1325)).
3. **Implicit fflags operand injection** (D9): flag-raising FP opClasses and fcsr CSR ops
   get an implicit `(FFLAGS,0)` source and dest ([decode_cl.py:1341–1399](../../pymtl3/o3/decode_cl.py#L1341-L1399)).
   Rename/FreeList/ROB config depends on this; spec §1.3 never mentions implicit operands.
4. **Memory-classification re-derivation**: `is_load/is_store/is_atomic/is_store_conditional`
   derived from the encoding (`_extract_mem_flags`, LR/SC/AMO funct5 split).
5. **`force_virt` derivation** for hlv/hsv (hypervisor two-stage translation).
6. **`serialize_after` re-derivation + EXTENSION 2**: fence.i (0x0F/funct3=1), sfence.vma,
   and — grill-approved in code but absent from spec — the six CSR-write instructions
   (SYSTEM funct3 ∈ {1,2,3,5,6,7}) as commit-time serialization points
   ([decode_cl.py:1410–1452](../../pymtl3/o3/decode_cl.py#L1410-L1452)).
7. **True-NOP elimination mechanics**: the ADR-0012 predicate appears only as a quote
   block in §3.2; the pseudo-code still shows `isNop = (opClass == No_OpClass)` (see A-D6),
   and the `dr_valid=False` delivery contract is not integrated into the pseudo-code.
8. **DR-full / batch-stop handling** (spec silent; CL behavior buggy — see C-1).
9. **`uncond_flush_ft` Case-2 extension**: an unconditional direct branch with
   `pred_taken=0` always flushes even when `actual_target == pred_pc`
   ([decode_cl.py:1630–1637](../../pymtl3/o3/decode_cl.py#L1630-L1637)); absent from both
   the base spec and the v2 delta §3.1.
10. **Commit-squash / decode-mispredict interaction**: CL structurally excludes same-tid
    co-occurrence (selection skips Squashing threads) and additionally suppresses the BPU
    correction ([decode_cl.py:2231–2237](../../pymtl3/o3/decode_cl.py#L2231-L2237)); spec
    §3.4 states only "commit squash takes priority" without the mechanism.
11. **Fault / illegal-encoding path**: `machInst == 0` handling
    ([decode_cl.py:1267–1269](../../pymtl3/o3/decode_cl.py#L1267-L1269)); spec §3.2 says
    nothing about what (D) fields a faulting or illegal instruction carries or whether
    decode decodes at all when `dr_inst_fault != 0` (the CL decodes it anyway and lets the
    true-NOP predicate's `fault == 0` guard keep it alive).

### A-D4 (MEDIUM-HIGH) — §1.3 field table: wrong provenance, missing fields, and four fields that never actually cross the boundary

- The [REVIEW 2026-07-05] note (line 98) claims `dr_inst_is_load/is_store/is_atomic/
  is_store_conditional/serialize_before/serialize_after/is_non_speculative/is_barrier/
  is_store_conditional/branch_confidence_high` are "carried through as (F)-fields from the
  pyisa staticInst (**not re-derived at Decode**)". Reality:
  - `is_load/is_store/is_atomic/is_store_conditional` and `serialize_after` **are
    re-derived at Decode** from the encoding (and `serialize_after` with an extension set
    that doesn't match pyisa's own `IsSerializeAfter` flags — e.g. `C_ebreak`
    ([isa_header.py:3104](../../pymtl3/pyisa/out/riscv/isa_header.py#L3104)) has
    `IsSerializeAfter=True` but the CL's funct3-based rule marks ebreak/ECALL-family
    `serialize_after=False`, relying on trap paths instead).
  - **`serialize_before`, `is_non_speculative`, `is_barrier` are never carried at all**:
    `DynInstFetchDecode` ([fetch_decode_ifc.py](../../pymtl3/o3/interfaces/fetch_decode_ifc.py))
    has no such fields, `_convert_to_decode_rename`
    ([decode_cl.py:1196–1239](../../pymtl3/o3/decode_cl.py#L1196-L1239)) never sets them,
    so `DynInstDecodeRename` defaults (`False`) reach Rename. Yet `rename_cl.py:821–824`
    copies them and `rename_cl.py:1885/1943/2264–2265` **acts on them** (serialize-stall,
    barrier / non-speculative gating), and `dispatch_cl.py:399/552` forwards
    `is_non_speculative` into the IQs (`mem_iq_cl.py:333`, `int_iq_cl.py:1222`). pyisa
    marks real instructions `IsNonSpeculative=True` (C_ebreak, Fence_i, …), so these are
    live semantics riding on a permanently-false wire.
  - **`branch_confidence_high` doesn't exist on `DynInstDecodeRename` at all**, and the
    consumer compounds it: `rename_cl.py:826–827` reads
    `getattr(dr_inst, "ri_inst_branch_confidence_high", False)` — the wrong attribute
    prefix on a `dr_inst` object — so it is `False` even if Decode ever set a
    `dr_inst_branch_confidence_high`. Rename §1.1/§1.10 treats this field as part of the
    normative bundle.
- `dr_inst_bb_idx`, `dr_inst_fault_addr`, `dr_inst_force_virt` are real bundle fields
  (used by CL and consumers) but **absent from the §1.3 table**.
- `dr_inst_static_opcode` is described as "Decoded static instruction / opcode"; the CL
  carries the **raw machine encoding** (`machInst`) and re-uses it as the decode input
  ([decode_cl.py:2014–2018](../../pymtl3/o3/decode_cl.py#L2014-L2018)). Name/width
  ("OpcodeWidth 16–32") doesn't say which.
- `dr_inst_flat_*_reg` "RegIdWidth" hides the register-**class** namespace
  (INT/FLOAT/FFLAGS, O3_Execution_Spec §4.1) that Decode must produce (D1 reg_class
  injection). Widths throughout are therefore under-specified for RTL.

### A-D5 (MEDIUM) — §3.3 signal semantics contradict §1.5 descriptions

- §1.5 defines `dec_bpu_branch_mispredict` as "Corrective vs. **simple squash**" — i.e.
  exactly the Case-1/Case-2 split. But §3.3 `initiateDecodeSquash` pseudo-code sets
  `dec_bpu_branch_mispredict = 1` **unconditionally**. The CL implements the §1.5
  meaning (Case 1 and continuity squashes pass `is_branch_mispredict=False`,
  [decode_cl.py:1586–1598](../../pymtl3/o3/decode_cl.py#L1586-L1598)). Spec contradicts
  itself; pseudo-code is the wrong side.
- `dec_bpu_branch_taken` is described as "Actual branch direction" but the formula
  `readPredTaken || isUncondCtrl` (copied faithfully from gem5 `decode.cc:331–332`)
  yields **taken=1 on a Case-1 control miss**, where the corrected PC is the fallthrough
  (i.e. "not taken" — the instruction is not even a branch). Either the description or
  the formula must be scoped ("only meaningful when `dec_bpu_branch_mispredict=1`"); the
  CL comment at [decode_cl.py:1708–1729](../../pymtl3/o3/decode_cl.py#L1708-L1729)
  explains the uncond Case-2 sub-case but the spec states nothing.

### A-D6 (MEDIUM) — `isNop` incoherence

§3.2 pseudo-code: `inst.isNop = (inst.opClass == No_OpClass)`. §1.3: `dr_inst_is_nop`
"(D) Instruction is a NOP". But:
- ADR-0012 (quoted in §3.2's own note) explicitly says the true-NOP whitelist is
  `{IntAlu, IntMult, IntDiv}` and **NOT** `No_OpClass` ("illegal encodings are
  No_OpClass… so they still trap").
- The CL sets `fd_inst_is_nop = False` **always**
  ([decode_cl.py:1401–1408](../../pymtl3/o3/decode_cl.py#L1401-L1408)) with a
  load-bearing rationale (marking fences as NOP bypasses the ROB serialize-after squash
  mechanism via `rename_cl.py:1907`'s `set_executed`).

So the pseudo-code formula is actively dangerous, the CL makes the field dead, and the
spec never reconciles `is_nop` with the `dr_valid=False` true-NOP channel. Three sources,
three behaviors.

### A-D7 (MEDIUM) — §4.1 phase ordering is circular; §3.1 selection condition contradicts §2.1

- Phase 2 ("Fetch pull — *if thread selected*…") writes `fd_tid_sel`/`fd_tid_sel_valid`,
  but the selection that produces those signals runs in Phase 3. The pull cannot both
  precede and depend on selection. The CL resolves it with a request/response pull
  (`decode_drain_sel` request late in the cycle; data lands in the preload buffer next
  cycle) — which the spec's "0 cycles (bypass)" §4.2 row does not describe.
- §3.1 eligibility is `fd_tid_not_empty[tid] && …`; §2.1 says `preload_not_empty[tid]`
  exists "for Decode thread selection". If the fetchQueue drains while the preload buffer
  holds leftovers, §3.1 as written never selects the thread (stall hole). CL uses
  `fd_has_data OR _pb_not_empty` ([decode_cl.py:1968](../../pymtl3/o3/decode_cl.py#L1968)).
- §3.1 pseudo-code also omits the Squashing-state exclusion that §6.2 mandates ("Not
  eligible for thread selection").
- CL further decouples the *drain* selection (`_select_drain_thread`, can be thread B)
  from the *decode* selection (thread A) — a superset behavior the spec does not
  describe at all (one `fd_tid_sel` in the spec).

### A-D8 (MEDIUM) — quota semantics: soft quota text vs hard-cap widths vs CL

§2.1/§2.2 specify a **soft** per-thread quota ("may exceed if other threads are below
quota"), yet §1.2 sizes `dr_tid_count` as `log2(decodeRenameBufSize+1)` — unable to
represent an over-quota count (needs `log2(total+1)`). The CL implements **hard**
per-thread caps (`_pb_push_tail`/`_dr_push_tail` return False at the quota,
[decode_cl.py:929–933](../../pymtl3/o3/decode_cl.py#L929-L933)) — no elastic sharing at
all. Spec self-inconsistent and divergent from CL.

### A-D9 (LOW-MEDIUM) — §6 FSM minor incoherences

- "3 states (2-bit enum)" where `Idle` is admitted to be stats-only and "functionally
  identical to Running — same code path" (§6.2) — a 2-state FSM + derived idle flag
  would do; as specified the extra state invites divergence (CL flips Running→Idle on
  preload-emptiness only, §4.1 Phase 4, ignoring fetchQueue state).
- §6.3 says `Squashing → Running` unconditionally "next cycle"; §4.3 conditions it on
  "if no commit squash, no rename stall". CL follows §6.3 (unconditional; selection
  gates separately).

### A-D10 (LOW-MEDIUM) — self-containment: undefined names

§3.2/§3.3 reference `machInst`, `readPredTaken`, `readPredTarg`, `isControl`,
`isDirectCtrl`, `isUncondCtrl`, `inst.bb_idx`, `inst.branch_offset`, `inst.isSquashed()`,
`decode_opClass/numSrcRegs/numDestRegs/destRegIdx` — none defined in §1.3 or elsewhere in
the spec (§1.3 has `dr_inst_pred_pc`/`pred_taken`/`is_uncond`/`branch_type` under
different names; `bb_idx`/`machInst`/`branch_offset` exist nowhere). A standalone reader
cannot implement §3.3 from this document.

### A-D11 (LOW) — stale editorial markers inside normative text

- §1.2 is a hybrid: body tables describe the StorageManager buffer + `dr_pop` port +
  `dr_tid_*` status signals, while the [REVIEW 2026-07-05] note at the top declares that
  whole design "pending rewrite" to a flat single-tid push and the elimination of those
  signals. **Rename §1.1** (the other side of the contract) already specifies the flat
  registered bundle (`dr_insts[MaxWidth]`, single-tid-per-beat), and the integrated
  wiring is exactly that (`o3_core_cl.py:131`,
  `s.frontend.decode_to_rename //= s.control.decode_from`). The spec body is stale by
  ~4 months and contradicts the sibling spec.
- §1.5 keeps a "DELETED (2026-09-25)" row in a live signal table with a multi-ADR
  narrative compressed into a cell. Move rulings to ADRs; keep tables to live signals.
- §2.3 says `stalls[tid].rename` comes "from `bc_rename_block`" while §1.6 names the bus
  field `renameInfo[tid].block` — pick one name.

### A-D12 (LOW) — dead/optional signals presented as normative

§1.1 `fd_tid_not_full` has no consumer in any Decode function; `fd_tid_count` feeds only
the optional "balance" hint in §3.1 ("the arbiter **can** skip…"). Fine as options, but
they sit in normative signal tables with computed widths.

---

## Part B — Hardware friendliness

### B-1 (HIGH) — 8-wide linked-list FIFO: pointer-chasing pop, deep push, high-bandwidth flush

Both buffers are StorageManager linked-list pools ("O(1) `push_tail`/`pop_head`", §2.1).
Per-op is O(1), but a decode cycle performs **up to `decodeWidth`=8 pops + 8 pushes**, each
pop an `idx = next[idx]` chase ([decode_cl.py:980–989](../../pymtl3/o3/decode_cl.py#L980-L989)
walks `pending_pops` links per pop — O(n²) links per batch in the CL). In RTL that is an
8-deep dependent read chain per cycle — either an 8R/8W multi-pumped register file
(16×threads×2 buffers × DynInstWidth flops) or a banked circular FIFO. The CL's model of
pop is fine functionally but the *spec* should state the HW structure: per-thread circular
FIFO with multi-pop pointer arithmetic is the hardware-friendly form; a linked list is not
one-cycle logic at width 8.

Flush is worse: `flush_all` frees up to `preloadBufSize`=16 entries **synchronously in one
cycle** in the CL ([decode_cl.py:2596–2627](../../pymtl3/o3/decode_cl.py#L2596-L2627)) —
16 frees/cycle of free-list write bandwidth. The spec's own plan is the HW-friendly one
("set `head/tail = INVALID`, `count = 0`, **background FSM** clears valid bits", §2.1) —
but then the spec must define the alloc/valid-bit interplay during the background window,
and the CL doesn't implement it (spec/CL divergence, and the CL form is the
non-synthesizable one).

**CAM note (user's explicit concern):** decode itself uses **no wide CAM** — free-list
head/tail + per-thread head/tail/count are plain pointers; the only compare arrays are the
`decodeWidth`-entry pending-buffer tid matches and the small eligibility ORs. This part is
well done; the danger is the pointer-chase and flush bandwidth, not CAM.

### B-2 (MEDIUM-HIGH) — logic-level balance: one mega-stage vs trivial neighbors

The "same-cycle accept + process" bypass (§2.1 role note, §3.2) puts this in a single
combinational step: Fetch data-in → preload push/pending visibility → 8× pop walk → 8×
pyisa decode trees (opClass + reg counts + reg indices + branch flags) → fflags/x0
injection muxes → 8× (PC + sign-ext-imm adder + 64-bit compare) → first-mispredict
priority → DR push → squash/BAC fanout. Everything else in the pipeline (select, FSM,
status) is 1–2 levels. The spec presents bypass (0 cycles) and staging (1 cycle) as
equals ("can be bypassed"); at `decodeWidth=8` the registered preload staging should be
**normative** and the bypass demoted to a small-width option, otherwise the stage defines
the clock period for the whole core.

### B-3 (MEDIUM) — the "1–2 active adders" claim is not realizable

§3.3: *"For `decodeWidth ≥ 8`, gate the adder with `isDirectCtrl` to reduce active adder
count to 1–2 per cycle."* Gating reduces **power**, not area: the first-mispredict search
must compare all 8 candidate targets in the same cycle (the loop breaks at the first hit,
but "first" is a priority over 8 parallel compares). Area = 8 adders + 8 comparators;
sharing 1–2 adders serializes detection into multiple cycles, which the spec never
proposes. State the real trade-off (8 parallel gated adders vs. k-cycle serialized
detection with latency impact on §4.3's 1-cycle recovery).

### B-4 (MEDIUM) — flush/latency/throughput accounting is optimistic

- §4.2 "Fetch → Decode: 0 cycles (bypass) or 1 cycle (staged)": the CL's pull protocol is
  `decode_drain_sel` request → Fetch response → preload push (≥1 cycle, message
  round-trip), and the availability info used by selection is a **message snapshot**
  (`fetch_req.fd_tid_not_empty`) plus a separate `_cfg_fetch_tid_not_empty` callback wire
  — two mechanisms for one fact, one of which can be stale (a stale-true
  `fd_tid_not_empty` wastes a selection slot and advances `rr_ptr`). For RTL collapse
  these to the spec's single combinational `fd_tid_not_empty` wire.
- Sustained throughput 8/cycle is fine (single beat per cycle, one thread), and
  batch-stop at first mispredict is intended; but every Case-2 mispredict in the CL
  **also** triggers a second resolve-time mispredict (see C-3) which squashes
  correct-path work — the effective branch-miss cost is higher than §4.3's
  "1 cycle of Squashing + fetch latency" suggests.
- Positive: per-thread FSM + `rr_ptr` + hard single-thread-per-cycle selection is
  simple, balanced, and SMT-safe; the `isDirectCtrl` gate on the target adder is the
  right idea (power); `MaxThreads=1` default removes arbitration from the timing path.

---

## Part C — Functional correctness

### C-1 (HIGH) — CL bug: DR-full push-back reorders or silently drops an instruction

[decode_cl.py:2187–2191](../../pymtl3/o3/decode_cl.py#L2187-L2191): when
`_dr_push_tail` fails mid-batch (DR at quota), the popped instruction is returned to the
preload buffer with **`_pb_push_tail` (the FIFO tail)** and the loop breaks.

- **Reorder:** younger instructions still sitting in the preload buffer (head) are now
  *ahead* of the older un-pushed instruction → the next decode cycle delivers `k+1…n`
  before `k` to Rename. Instruction-order corruption.
- **Silent drop:** `_pb_push_tail`'s capacity check
  ([decode_cl.py:929–933](../../pymtl3/o3/decode_cl.py#L929-L933)) compares
  `state_pb_count + pending_pushes` against the quota but **does not subtract this
  cycle's pending pops**; with a full preload buffer the push-back returns `False` — and
  the return value is ignored. The instruction vanishes from the machine.

Reachability: needs DR to fill mid-batch while rename hasn't asserted
`bc_rename_block` (e.g. `renameWidth < decodeWidth` config, block-pulse latency, or
rename consuming unevenly) — an edge case, but the failure is silent and architectural.
The spec has **no** DR-full statement (part of A-D3 item 8); the fix must be specified
(push-back to the **head** / re-push with order preservation, and capacity accounting
that includes pending pops) and then implemented.

### C-2 (MEDIUM-HIGH) — four promised fields never reach Rename (see A-D4)

`serialize_before` / `is_non_speculative` / `is_barrier` / `branch_confidence_high` are
consumed by live Rename/Dispatch/IQ logic but permanently `False` at the Decode→Rename
boundary. pyisa marks real instructions (`C_ebreak`, `Fence_i`, trap-class ops)
`IsNonSpeculative=True`; the model currently runs because compensating mechanisms
(serialize_after chain, trap paths) mask the gap. This is a latent functional hole, not
just a doc slip: either populate the fields (fetch pre-decode has the pyisa flags) or
delete them from Rename's contract. (Rename-side extra bug: the `getattr` prefix typo at
`rename_cl.py:826–827`.)

### C-3 (MEDIUM) — decode-recovered branch will mispredict a second time at resolve; by design (ADR-0048) but unstated

The CL pushes the Case-2 branch **without correcting `pred_pc`** (no gem5-style
`setPredTarg`, `decode.cc:741`). The resolve compare
(`fu_pool_cl.py:1358–1361`) therefore sees `actual != pred_target` and fires a full
resolve-time recovery — squashing the correct-path instructions fetched since the decode
redirect and redirecting to the same target — and this resolve mispredict is what feeds
ADR-0048's training ("resolve owns predictor training; Decode trains nothing"). The
coherence is defensible (decode corrects the front; resolve trains), but the Decode spec
and the v2 delta never state the consequence: **every decode-time target mispredict costs
a second, resolve-time squash of correct-path work**, and Decode must *not* fix up
`pred_pc` (a future "cleanup" that added the gem5 fix-up would silently disable
resolve-time training). This deserves a normative statement in §3.3.

### C-4 (MEDIUM) — Case-1 / continuity squash `dec_bpu_branch_taken` semantics (see A-D5)

`branch_taken = pred_taken || is_uncond` is `1` on a control miss whose redirect is the
fallthrough. If BAC/BPU ever consume `branch_taken` outside
`branch_mispredict=1`, this trains the wrong direction. CL comments imply the consumer
keys on `branch_mispredict`; the spec must say so explicitly (or make the field
`0`/`X` for simple squashes).

### C-5 (LOW-MEDIUM) — serialize_after re-derivation doesn't match the pyisa flag set

CL rules (fence.i / CSR-write family / sfence.vma) ≠ pyisa `IsSerializeAfter` (e.g.
`C_ebreak` marked True in pyisa, False by CL rule; CSR ops added by EXTENSION 2 are
presumably not marked in pyisa). The CL comment says trap instructions are deliberately
excluded (trap paths handle them). Functionally plausible, but it means the spec claim
"ISA-level immutable properties… carried through" (§3.5) is false in both directions and
the true serialization set is defined **only** by three hand-rolled encoding rules in
code. Needs a normative table (instruction class → serialize_before/after/non_spec) in
the spec.

### C-6 (LOW) — dead / misleading CL artifacts

- `_extract_mem_size`, `_extract_cbo_type`, `_extract_is_signed`, `mnemonic_to_amo_op`
  ([decode_cl.py:257/314/336/414](../../pymtl3/o3/decode_cl.py#L257)) have no in-module
  callers (test helpers at best); `mnemonic_to_amo_op` is non-synthesizable string
  matching with a `TODO(RTL)`. These read as decode functions but decode nothing in the
  datapath.
- `_check_early_mispredict`'s `ftq_is_branch` parameter is unused (Case-3 deleted).
- The commit-squash suppression block
  ([decode_cl.py:2231–2237](../../pymtl3/o3/decode_cl.py#L2231-L2237)) is unreachable
  (same-tid squash precludes selection); harmless, but it documents a "priority" that is
  actually structural exclusion.

### C-7 (positive) — CL behaviors that are correct and better than the spec

- Pushing the mispredicted branch before breaking (matches gem5) — spec is wrong (A-D2).
- Not flushing the DR buffer on decode mispredict (matches gem5) — spec is wrong (A-D1).
- Case-2 gate (`isDirectControl and (isUncondControl or pred_taken)`) matches both gem5
  (`decode.cc:722–723`) and the v2 delta §3.1's normative block verbatim.
- `is_branch_mispredict` split matches §1.5's "corrective vs simple squash" description.
- x0-dest discard + fflags injection ordering (`can_issue` computed after injection) is
  internally consistent; true-NOP predicate matches ADR-0012 exactly (including the
  `fault==0`, `is_return` exclusions), and the continuity record's anchor/invalidation
  rules (rule 5: true-NOP and faulting insts don't anchor) are coherent.
- Squash flushing of the preload buffer (young only, since older were already popped in
  order) is correct; fetch-pushed entries of the same cycle are correctly absorbed by
  the flush (pushes applied, then flush clears).

---

## Part D — CL ↔ spec match matrix

| Behavior | Spec | CL | gem5 ref | Verdict |
|---|---|---|---|---|
| Push mispredicted branch to Rename | drops it (§3.2) | pushes, then breaks | pushes (cc:696) | **spec wrong** |
| Flush DR buffer on decode mispredict | flushes (§3.3/§5.2) | does not flush | does not flush | **spec wrong** |
| `dec_bpu_branch_mispredict` on Case 1 | =1 (pseudo) / "simple squash" (§1.5) | =0 | n/a (panic path) | **spec self-contradictory** |
| `dec_bpu_branch_taken` formula | `pred_taken‖is_uncond` | same | same (cc:331) | matches; description misleading (A-D5) |
| Case-2 gate incl. leading members | v2 delta §3.1 | same | same (cc:722) | match |
| `uncond_flush_ft` (uncond & ¬pred_taken → always squash) | absent | present | absent | **spec missing** |
| Stream-continuity check + record + want-0 counter | absent | present (D16 #101) | n/a | **spec missing** |
| True-NOP `dr_valid=False` | note only; `isNop` formula conflicts | ADR-0012 predicate | n/a | **spec incoherent** |
| `is_nop` field value | `opClass==No_OpClass` | always False | setCanIssue only | **3-way divergence** |
| x0-dest discard | absent | present | (n/a — gem5 renames x0) | **spec missing** |
| fflags implicit src/dest (D9) | absent | present | n/a | **spec missing** |
| mem-flag / force_virt derivation | "not re-derived at Decode" | re-derived at Decode | derived at decode | **spec wrong** |
| serialize_after source | "carried (F), immutable" | re-derived + EXTENSION 2 | class flags | **spec wrong / CL extended** |
| serialize_before / non_spec / barrier / conf_high | "carried, consumed by Rename" | never carried (always False) | n/a | **spec wrong; latent hole** |
| Decode→Rename transport | buffer + `dr_pop` (body) / flat push (REVIEW note) | BOTH (message is integrated path; buffer drained) | rename queue | **spec stale; CL dual-path** |
| DR-full handling | absent | push-back to tail (buggy) | block + skidBuffer | **spec missing; CL buggy (C-1)** |
| Selection eligibility | `fd_tid_not_empty` | `fd_has_data ‖ pb_not_empty`, ¬Squashing | insts/skid nonempty | **spec incomplete** |
| Drain selection vs decode selection | one `fd_tid_sel` | two independent (A may decode while B drains) | n/a | **spec missing** |
| Availability signals | combinational wires | message snapshot + callback wire | time-buffer wires | structural mismatch (B-4) |
| Squash priority commit > decode | stated | structural exclusion + suppression | squash handlers | match in effect |
| FSM Squashing→Running | §6.3 uncond / §4.3 conditional | unconditional | Unblocking skid drain | spec minor self-conflict |
| Soft quota buffers | soft | hard per-thread cap | fixed queues | **spec/CL mismatch** |
| Flush implementation | O(1) + background FSM | synchronous full free | full clear | **spec/CL mismatch (B-1)** |
| `decodeWidth≤MaxWidth` | allows < | tied to `P.MaxWidth` | params | minor |

**Test coverage note:** `o3-block-tests/Decode/` contains `test_decode_cl.py`,
`test_decode_continuity.py`, `test_decode_v2_members.py` — the continuity check and v2
member gating are tested despite being spec-silent. No test was found (by name) for the
DR-full push-back path (C-1) or the dead-field contract (C-2).

---

## Findings summary (severity-ordered)

> Historical record of the 2026-10-28 review. Per-finding disposition
> (resolved / ruled-but-open / still-open) is in **Revision 2** at the top of
> this document.

| # | Severity | Kind | Finding |
|---|---|---|---|
| A-D1 | **High** | Spec functional bug | §3.3/§5.2 flush DR buffer on decode mispredict drops correct-path instructions |
| A-D2 | **High** | Spec functional bug | §3.2 loop drops the mispredicted branch (seqnum hole / commit stall) |
| C-1 | **High** | CL functional bug | DR-full push-back: tail re-push reorders; ignored failure drops the instruction |
| A-D3 | High | Spec completeness | ≥10 missing function statements (continuity check, fflags injection, x0 rule, serialize derivation, DR-full, fault path, …) |
| A-D4 | Med-High | Spec correctness | §1.3 provenance wrong; 4 fields never cross the boundary (consumers live) |
| C-2 | Med-High | CL/contract | serialize_before/non_spec/barrier/confidence_high permanently False at Rename |
| B-1 | Med-High | HW | 8-wide linked-list pop/push = pointer chase; 16/cycle synchronous flush vs spec's background FSM |
| B-2 | Med-High | HW | single-cycle bypass mega-stage (fetch→8×decode→8×adder→push) unbalances logic depth |
| A-D5 | Medium | Spec coherence | dec_bpu_branch_mispredict/taken descriptions contradict pseudo-code (§1.5 vs §3.3) |
| A-D6 | Medium | Spec coherence | isNop: pseudo-code vs ADR-0012 vs CL (always False) |
| A-D7 | Medium | Spec coherence | §4.1 phase circularity; §3.1 vs §2.1 selection condition; Squashing exclusion omitted |
| A-D8 | Medium | Spec coherence | soft-quota text vs count widths vs CL hard caps |
| C-3 | Medium | Spec missing | second resolve-time mispredict on decode-recovered branches (ADR-0048 design) unstated |
| B-3 | Medium | HW | "1–2 active adders" claim unrealizable; 8 adders+comparators needed |
| C-4 | Medium | Spec/CL | branch_taken=1 on control-miss (fallthrough redirect) needs scoping |
| C-5 | Low-Med | CL/spec | serialize_after rule set ≠ pyisa flags (ebreak etc.); only code defines the truth |
| A-D9 | Low-Med | Spec | FSM: 3 states where 2 suffice; §6.3 vs §4.3 transition condition |
| A-D10 | Low-Med | Spec | undefined names in pseudo-code (machInst, readPredTarg, bb_idx, …) |
| A-D11 | Low | Spec | stale [REVIEW 2026-07-05] §1.2 hybrid; deleted-row table; naming drift |
| A-D12 | Low | Spec | dead/optional signals (fd_tid_not_full, fd_tid_count) normative |
| C-6 | Low | CL | dead helpers (mnemonic_to_amo_op etc.), unused param, unreachable suppression |
| B-4 | Low | HW | dual availability mechanisms, stale snapshot; optimistic latency table |

---

## Recommendations (ordered)

> Status: items 1 and 4–7 are **done in spec Revision 2** (2026-10-30); items
> 2, 3, 8, 9 map to still-open items O-1…O-5 / CL conformance (O-3).

1. **Fix the two spec pseudo-code bugs now** (A-D1, A-D2): `initiateDecodeSquash` must
   flush *only* the preload buffer; `decodeInsts` must push the offending branch, then
   break. Both align the spec with CL + gem5; no code change needed. **DONE (Rev-2 §3.2/§3.3).**
2. **Fix C-1 in the CL and specify DR-full handling**: preserve order (head re-insert /
   bounded re-queue) and include pending pops in the push-back capacity test; add a block
   test for "DR fills mid-batch".
3. **Rewrite §1.2 to the Rename §1.1 flat registered bundle** (kill the StorageManager
   body or mark it historical), and decide whether the DR buffer survives as an internal
   structure at all — today it is write-then-drain churn on the integrated path.
4. **Fold the missing functions into §3** (A-D3): a normative §3.6 "stream continuity
   check" (ADR-0052 D16 step 2), a normative operand-population subsection (x0, fflags,
   mem flags, force_virt, serialize set with an instruction-class table), and a DR-full /
   fault-path statement. Keep ADR references as rationale, not as the only definition.
5. **Truth-align §1.3** (A-D4/C-2): either populate `serialize_before`/
   `is_non_speculative`/`is_barrier`/`branch_confidence_high` at Decode (the pyisa flags
   exist upstream) or delete them from the Rename contract; fix the
   `rename_cl.py:826` getattr prefix; add `bb_idx`/`fault_addr`/`force_virt` and the
   RegId class namespace to the table; rename or redefine `dr_inst_static_opcode`.
6. **Reconcile §3.3 with §1.5** (A-D5): make `dec_bpu_branch_mispredict` the Case-1/2
   discriminator in pseudo-code and scope `dec_bpu_branch_taken` ("only valid when
   branch_mispredict=1"; = `pred_taken‖is_uncond` retained for gem5 parity).
7. **HW section for RTL hand-off** (B-1…B-3): specify per-thread circular FIFOs with
   multi-pop pointer math (not linked-list chases), the flush as O(1) invalidation +
   background free with its alloc interplay, the registered preload staging as normative
   at width 8, and the honest adder-count trade-off.
8. **State the double-recovery contract** (C-3) in §3.3: Decode deliberately leaves
   `pred_pc` stale so resolve-time training (ADR-0048) fires; every decode target
   mispredict costs one later resolve squash. This prevents a future "harmless cleanup"
   from silently deleting the training path.
9. Retire stale editorial markers (A-D11), drop dead signals (A-D12), delete dead CL
   helpers (C-6), and collapse the availability path to one combinational wire set (B-4).

*End of consolidated review.*

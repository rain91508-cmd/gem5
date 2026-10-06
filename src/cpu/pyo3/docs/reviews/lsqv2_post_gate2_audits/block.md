# Fresh clause-by-clause audit — `LSQv2_Block_Spec.md` @ HEAD `ad9903b463` vs ADR 0043 §1–§13

Auditor: independent. Method: read ADR 0043 §1–§13 in full, read Block in full (574 lines),
then verified every claim with live greps over Block + the 15 `LSQv2_*` siblings. Fixlogs and
the ADR's own Status line were treated as claims, not evidence. `file:line` = HEAD text.

Severity: **H** contradicts the ADR or a sibling on a correctness-relevant mechanism;
**M** blocks/misleads an implementer; **L** editorial. No `src/cpu/pyo3/**` file was modified.

---

## H — correctness-relevant contradictions

### H1. §6.1 step 4 still carries the pre-R5 addr-ready RAW-registration key
`LSQv2_Block_Spec.md:421` — "RAR registration (rides the LRQ entry), RAW registration (**iff an
older un-translated store exists**)". Violates ADR §13 R5 ("key on the **visibility condition** —
an older store that is neither (PSQ-resident ∧ its RAW check complete) nor drained"), and
contradicts Block's own §0 I18 (`:75`), §3.6 (`:325`) and §6.4 step 3 (`:450`), all of which state
the visibility/PSQ-residency key. LRQ §3.1's 12-step rewrite passes the addr-ready form to
LSQParentCL `state_redirect_rob_idx`-style registers; LoadUnit §3.3 latches the gate mark.
LoadUnit's *stale-doc* note §0:304 is the only other live addr-ready-as-registration residue.
Under the live text an **ORB-resident (translated) older store** produces no registration ⇒ the
scenario I18 §7 (`:491`) makes a test obligation (ORB eviction + younger load ⇒ nuke on promote)
cannot happen on the key as written. **Fix:** replace the parenthetical with "iff an older
invisible store exists (the visibility condition — §0 I18)". *(Class: FIDELITY defect.)*

### H2. The intra-uop match guard's site list is the struck three-site form (I16, §7)
`LSQv2_Block_Spec.md:73` — "I16 (intra-uop match guard, uniform — **three sites**) — cflow-vs-cflow
matching (forwarding CAM, RAW violation query, **RAW registration eligibility**)". `:482` repeats
it as a test obligation ("the intra-uop guard at all three match sites"). ADR §4 does list
registration eligibility, but that clause was **adjudicated wrong** (Review A H12; response doc
§3.2; fixlog Gate-A/B/C): registration is decided by the frontier test alone because no store
candidate exists there, and the guard lives **only at the RAW P1 match site** — live sibling text
`LSQv2_LoadQueueRAW_SubBlock_Spec.md:17/84/102/141` states this explicitly ("THE guard's only site,
H12"). Block, as vocabulary authority, propagates the struck form to every sibling agent, and
§7's obligation asks for a test of a site that does not exist. **Fix:** two sites (forwarding CAM,
RAW P1 query) + one sentence "registration eligibility is the frontier test, not a guard site".
*(Class: CONTRADICTION with a sibling.)*

---

## M — blocks/misleads an implementer

### M1. Block's set-wide sweep claims are false against live sibling text
`:498` sweep (d) asserts "`grep -n 'LqIdxW\|bank map'` — **zero hits** (spellings unified, L4)"
and `:216`/`:498(c)` assert "no local `...IdxW = ceil(log2(...))` line exists in any `LSQv2_*` spec
(L7)". Live: `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:27` defines `LqIdxW = ceil(log2(VLQSize))`
(and `:16` names `LqIdxW`); `...LoadQueueRAR:31` defines `RarIdxW`; `...LoadQueueRAW:33` defines
`RawIdxW`; `VLoadPorts+1`-style local arithmetic aside, the spelling "bank map" (space) is live in
**seven** files (MergeBuffer `:12/23/46/80/136/169`, Testbench `:74`, PSQ, StoreUnit `:163`,
ParentCL `:62`, LQSupport). `:126` then says the sub-block specs "align on these **in their next
pass**" — which is the honest state and contradicts the sweep's absolute claim. Block is the
authority the family agents edit against; a sweep listed as passing that does not pass is worse
than no sweep. **Fix:** mark sweeps (c)/(d) as *open* (they close when VLQ/RAR/RAW/… land their
naming pass), or re-word to "no *new* local `...IdxW` beyond the three carried items". *(Class:
CONSISTENCY + SELF-CONTAINMENT.)*

### M2. `allValid` — normative in the gate's siblings, undefined set-wide, absent from Block
ADR §2a conditions VSQ free on whole-link-list "drained ∧ **freed**"; PSQ's implementation of
"freed" is `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:155` — "`allocated ∧ canWB ∧ (allValid ∨
has_exception ∨ sc_failed)`". `allValid` is used 3× in PSQ and 4× in StoreUnit and **defined
nowhere** in the set (already flagged by the Gate-2 fidelity review, `review_…-fidelity.md:177`,
unfixed). Block's `canWB` row (`:53`) states the same drain-eligibility fact without it, so a
reader who follows Block never learns the drain's third condition. **Fix:** add `allValid` to §0
(or adopt Block's spelling) and state the third conjunct in the `canWB` row. *(SELF-CONTAINMENT.)*

### M3. `pair_vsq_ref` used normatively in the AMO-DRAIN proof, defined nowhere in Block
`:442` — "The `pair_vsq_ref` / I16 guard stays as the *general* same-instruction rule". §0 defines
the guard's third element as "different VSQ uop"; the name `pair_vsq_ref` appears only in PSQ §1.1
(`forward_query` payload) / PSQ §3.3 and LoadUnit `:203`. Block's §2 width/parameter tables, §0
`uop_id`/`sq_phys_idx` rows and §3.5(a) payload all omit it. **Fix:** one §0 row or one §6.3
parenthetical ("`pair_vsq_ref` = the AMO/SC LQ half's own SQ half's VSQ id — PSQ §1.1").
*(SELF-CONTAINMENT.)*

### M4. §2.3's L10 note describes a sibling state that no longer exists
`:184` — "VectorLSQ §1.1 bounds `accept_vec_uop` at '≤ `VLoadPorts`+1 / cycle' … **Until ruled,
treat VectorLSQ's `+1` as implementation-local slack**." Live VectorLSQ §1.1 (`:46`) states
`≤ VLoadPorts / cycle` and flags the removed `+1` at §8 #6 (`:202`). The Block note therefore
mis-describes the current sibling and misdirects the reader to look for a `+1` that is gone.
**Fix:** update the note to "the `+1` was removed and is flagged at VectorLSQ §8 #6; nothing to
resolve in Block". *(CONSISTENCY — stale cross-reference.)*

### M5. I12's "LRQ-full stalls cflow generation" is silent on the scalar-s0 consequence
I12/`:69` and §6.4 step 3/§7 R3 (`:486`) name the **scalar s0 accept as a generation** whose LRQ
entry is allocated there, and LoadUnit §3.1a #3 row 4 implements it as a row-4 **issue-slot hold**
("both sources hold together when the free list cannot cover this cycle's generation set",
LoadUnit `:49`). Block's no-cycle argument — "a stalled generator holds no LRQ entry and blocks no
wake producer" — covers the vector coalesce stage but not an s0 accept hold (the IQ slot is held,
which is the same class of resource the ADR rejects for stores). The ADR rules only
"generation-side backpressure"; Block asserts the stronger "no-cycle" claim over a source the ADR
does not describe. **Fix:** state the scalar case explicitly and either justify the s0 hold or
route it as a dispatch-side stall. *(ADR-SILENT GAP carried as an ADR claim.)*

### M6. `FlowIssueRate` is presented as a live normative knob with a flagged ADR silence and no consumer
`:181` (and VectorLSQ §1.2 V10) — "[GAP g-1 …] The knob is retained pending a ruling". A retained,
unruled pacing knob in the authority's parameter table invites an implementer to build it.
**Fix:** mark it explicitly **non-normative / do-not-consume until ruled**, or delete. *(ADR-SILENT
GAP presentation.)*

### M7. §3.1's frozen-vs-extended prose over-claims the scalar execute ports
`:220` — "`execute_load`/`execute_store_addr` gain the address-operand set (`base_vaddr`, `stride`,
`idx_operand`, `vma_mask`), the per-uop selector `uop_idx`, and `barrier`". The port table's own
frozen rows (`:226`/`:227`) show the scalar signatures unchanged, and §3.5(a) puts the operands on
`execute_vec_load`/`execute_vec_store`. The ADR §1 sentence says exactly this, so Block is
ADR-faithful — but the *scalar* port cannot gain them (no `uop_idx` exists for a scalar uop), and
the frozen-surface discipline keys on this prose. **Fix:** "the vector variants gain …".
*(FIDELITY adjacent; L-leaning M.)*

---

## L — editorial

- `:124` — the sentence "Every sub-block spec that previously opened with a local `XIdxW =
  ceil(log2(...))` line now cites these rows instead — the formula is unchanged there; only the
  *home* moved." appears **twice verbatim** in one paragraph.
- `:59` (I2) — "no spec or code contains a **bare numeric capacity**" is contradicted by §2.1's own
  `uopNum_max | 8` (`:137`) and §2.1's `MaxThreads … 1` (`:122`). The table home is I2-legal; the
  check clause's absolute wording is not. Re-word to "the only numeric literals are §2's table
  cells and §2.4".
- `:35` — `vl_eff`'s definition uses `e0` ("`fault_elem ∈ (e0, vl)`") without defining it; `e0` is
  defined only at MergeBuffer §3.4 #2. Add the half-clause.
- `:51`, `:323` — `mb_index` is used normatively (MergeBuffer slot id) with no Block define home.
- `:103` — the cause gloss lists `C_NK` among causes "do not exist in v2"; naming a non-existent
  cause in the vocabulary authority is noise (ADR's own 3-bit set is the 8 named).
- `:541`/`:554` — "struck/do-not-re-introduce" labels (H4/C1-1, M18, F1-1/H8, N2, M6) are review
  labels presented as defined terms; harmless but undefined in Block.
- §8's struck lists quote `:204` "loop-end ∧ all-STA-acked" and `:552` "'uop record frees at
  loop-end ∧ all-STA-acked'" as the retired ADR §2 wording — the ADR (`0043:29`) is **still live**
  in this form, so the struck-list is a correction *to the ADR*, not a Gate-2 translation. Worth
  marking as such.
- `:421` also says "The LRQ entry allocates … at generation" **after** the RAW-registration clause;
  harmless, but the sentence order puts registration before allocation.
- Block §4's row order (3,4,…,15,2) is the family's canonical numbering, not a defect.

---

## Link / cross-reference checks (all clean)

- All **16** ADR slugs in the header resolve (the "10 dead ADR links" L2 claim is fixed; `:498(e)`
  is accurate). All 22 markdown links resolve, including `../xiangshan/xiangshan-lsq-*.md`.
- Spot-verified section anchors: `PSQ §3.4` `set_can_wb` ✓ (`:141`) and facts (`:147`) ✓; `PSQ
  §3.6` ORB ✓ (`:167`); `PSQ §3.5` drain ✓ (`:149`); `RAW §3.1 #1 / §3.2 #1 / §3.3` ✓; `LRQ §3.2a`
  ✓ (`:106`); `VSQ §3.2 #1b` ✓ (`:99` ff.); `LoadUnit §3.1a`/`§3.4`(table `:153`) ✓; `MergeBuffer
  §3.4` ✓; `StoreUnit §1.2/§3.2/§3.3` ✓; `LSQParentCL §3.6` NSQ ✓ (`:153`); `StoreSet §5/§8` ✓;
  VectorLSQ `§3.1 #1` ✓ and `§6 test_nf_encoding.py` (name check only — §6 is a table with no such
  heading) ✗ **minor dead name**.
- Block has **no §6a** ✓ (every `§6a` hit is the ADR's section, cited as "ADR 0043 §6a"); no
  dangling "§6a of this spec". Its own §6 subsections are §6.1–§6.7.
- The `VLoadPorts+1` cross-ref is the one stale one (M4).

---

## Self-containment census (the list the task names)

| Symbol | Status in the set |
|---|---|
| `uopNum`, `uopNum_max` | defined, §2.1 `:136`/`:137` (formula + ceiling 8) — but see L on I2's wording |
| `vl_eff` | defined §0 `:35` (uses undefined `e0`) |
| `sc_rec` | defined §0 `:36` ✓ |
| `MaxThreads` | §2.1 `:122`, self-flagged `[GAP S1a]` ✓ honest |
| `C_SMF`/`C_MA`/`C_SO`/`C_ST` | defined §1 gloss `:103` ✓ |
| `NsLsElemW`, `ElemIdxW`, `VsIdxW`, `PsIdxW`, `OrbIdxW`, `BytePresentW` | all in §2.1/§2's width table ✓ |
| `VStdEntries`, `VecUopEntries` | defined §2.2 `:159`/`:160` ✓ |
| `NSQSize` | defined §2.2 `:157`, value TBD `[g-3]` ✓ honest |
| `FlowIssueRate` | defined §2.3 `:181` but unruled + unconsumed (M6) |
| `pair_vsq_ref` | **undefined in Block** (M3) |
| `allValid` | **undefined set-wide** (M2) |
| `e0`, `mb_index` | undefined in Block, inferable from MergeBuffer (L) |
| I2 ("no local constant / no bare numeric capacity") | **true of this file** (zero local constants outside §2) but **false set-wide** (M1) |

---

## What is faithful (verified independently)

- **Split hierarchy + `uopNum`** (§1): uop → flows (static `nsLsElem = flowNum(vecMode,VLEN,EEW,nf)`)
  → cflows (Vector-STA/LDU, line membership, bank-conflict split, `cflow_count ≤ nsLsElem`); D-1=B
  one-ROB-entry + `uop_id = (entry_id, uop_idx)` stated once and propagated (`:24`, `:34`, `:41`,
  `:298`, `:310`). Ownership is right: cflow formation credited to Vector-STA/LDU (§4 row 12/13,
  `:352`), **not** VectorLSQ — the M2 defect is fixed.
- **Bank geometry** (§1): `VLENB` banks, VLEN-sized buffer, byte *n* ↔ bank *n*, `bankaddr =
  log2(64/VLENB)`, one beat per cflow, bank-conflict split, worst-case cflows/uop = flow count;
  `BankAddrW` §2.1 — matches ADR §1 word for word (incl. load-side symmetry + the 4 K page clause).
- **PSQ free list + credits** (§2/§7a): dispatch `nsLsElem` reservation, STA-time
  `free += nsLsElem − psLsElem`, one entry per cflow, masked-off flows allocate nothing, born-
  `vec_inactive` deleted, ONE VSQ entry per uop, ORB sizing = dispatch→STA window; naming sweep done.
- **ORB** (§5): smart extension, full bidirectional swap incl. addr-ready evictions, visibility
  frontier as the sole correctness pillar, reader-guard with ADR §5's six exact cases, ORB entries
  never forward/translate, free counter init = PSQ + ORB.
- **NSQ** (§6): vector-only, VSQ-order promotion, STA+STD together, scalar stalls its IQ, VLD-side
  NSQ withdrawn, backpressure = VSQ full OR NSQ full.
- **Age** (§3): VSQ id as the age key, pre-computed age matrix, per-entity link lists, VSQ holds the
  link head; frontiers are VSQ-id prefix pointers (I17), `sq_snap` re-keyed, no PSQ-position age.
- **Forwarding** (§4): uniform `{line PA, 64-bit byte-present bitmap}` key, coverage = ⊆ bitmap,
  single-entry youngest match, no merge, two cflows of one uop ⇒ `C_SMF`, RAW at line granularity
  with one payload slot per cflow (F-59/F-60 collapsed).
- **Load side** (§6a): VLQ per uop, LRQ per cflow (scalar-uniform), generation-side backpressure,
  no load-side NSQ/ORB, RAR registration riding the LRQ entry, MergeBuffer shape unchanged with
  reverse-bank-map scatter and per-uop `create_vec_load`.
- **Commit/recovery** (§8 + R2/R3): D-1=B, R1 head-early per-uop drain, R2 drain-then-trap with
  `vstart = uop_idx·(VLEN/EEW) + elem`, R3 post-vstart cancel, the vstart three-case semantics
  (incl. drain-then-interrupt), squash uop-granular.
- **§10 package**: VSQ-only barrier placeholders with all six companions; `barrier_processed` setter
  flagged `[g-10]`; AMO-DRAIN over AMO+LR+SC with `aq_class` from the frozen `is_atomic`; C-2
  `amo_old_value`/`amo_rec` + Q-5′ transport keyed by `lq_idx`; C-3 single write; C-4 closed by R1;
  C-8 NC/MMIO fault; C-9 misaligned raise; C-10 `atom_w`; C-6/C-7; addressed CBOs as real PSQ
  entries; FENCE ∩ CBO = ∅.
- **Rulings R1–R6**: R1's pre-own-reserve `sq_snap` with the proof (§6.3 `:438`–`:442`, closing
  H2/M9), R2's single-owner `PSQCredits` (§0/§2.2/§2.6, no parent FF), R3's generation-time LRQ
  allocation, R4's RETIRE (retire pointer, stays `allocated`) vs FREE (drained ∧ freed ∧ ORB-empty,
  dealloc pointer), R5's unified visibility condition + the **amended three-conjunct retire gate** +
  the replaced row-6b park + the ORB-no-drain liveness invariant, R6's `SEGMENT ∧ nf = 0` raise
  (delegated to VectorLSQ §3.1 #1, where it is present and correct).
- **§2 parameters / §2.6 sizing / §3.1 frozen discipline / §3.5 payloads / §6.x walkthroughs / §7
  obligations**: all present, ADR-shaped, and the ADR-silent items are flagged rather than invented
  (`[g-1]`…`[g-10]`, `[S1a]`, `[L10]`, `[g-R5-facts]`) — the honest-gap discipline holds.
- **I1–I19**: all 19 present; I3/I5–I15/I17/I19 verified against the ADR (I1/I2/I4/I12/I16/I18
  carry the findings above).

**Net:** the mechanism translation is faithful; the defects are one stale pre-R5 key (H1), one
struck guard-site list propagated as authority (H2), and a cluster of self-containment /
cross-reference drift (M1–M7) that a family agent editing against Block would carry into the
sub-block specs.

Note: `git status` shows `M src/cpu/pyo3/riscv-tests` (untracked hypervisor test dirs inside the
submodule) — pre-existing, unrelated to this audit; no file under `src/cpu/pyo3/**` was modified here.

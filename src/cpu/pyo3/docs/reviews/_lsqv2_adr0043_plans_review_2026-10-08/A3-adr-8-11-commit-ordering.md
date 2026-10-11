# A3: ADR §8–§11 fidelity (vector commit, StoreSet/MDP, aq-rl-FENCE-AMO, carry-overs)

**Verdict:** 0 BLOCKER / 2 MAJOR / 3 MINOR

Slice: ADR 0043 lines 77–121 (§8 vector commit, §9 StoreSet/MDP, §10 aq/rl/FENCE/AMO,
§11 carry-overs), read through the later amending rulings (§12–§20: R5, G-1…G-13, §15 R1–R5,
§20 M1/M2/M3/G-1…G-22) against the live specs at HEAD 720fef444f. Documents only; src/ ignored.

---

## Findings

### A3-1 [MAJOR][CONSISTENCY] — Parent §3.4's `st_addr_ready_frontier` row states the residency-only fold: `sta_done` and `none stale/Nacked` are missing from the publisher's own gloss

The row's Meaning cell defines the frontier as:

> "the oldest VSQ entry (with store bytes) not yet fully address-visible — a **VSQ-id prefix
> pointer** (I17; all its cflows PSQ-resident or drained). **Holds at a barrier VSQ entry until
> `barrier_processed`**"
> — `docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:163`

Both fold homes rule a strictly stronger form. PSQ §3.8:

> "`st_addr_ready` = the oldest VSQ entry (with store bytes) not yet fully address-visible —
> **`sta_done` AND all its cflows PSQ-resident AND none stale/Nacked, or drained**"
> — `docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:250`

and PSQ §3.8's STO-6/PT-H1 note explicitly calls the residency-only reading the *defect* it
fixed ("a stale/Nacked cflow **is** `allocated` … a residency-only reading would let a stale
store **pass** `st_addr_ready`", `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:250`), while Block
§0 rules the conjunct: "its fold reads the cflow universe and therefore carries the `sta_done`
conjunct (ADR §20 M1 …)" (`LSQv2_Block_Spec.md:49`). The parent's own §3.4 closing note
tacitly counts only "**the three `sta_done`-carrying rows above**"
(`LSQv2_LSQParentCL_SubBlock_Spec.md:175`) — i.e. the publisher table carries M1's conjunct on
drain/visibility/retire_ready but not on `st_addr_ready`, although PSQ §3.8 says "Each of the
**four** carries the `sta_done` conjunct" (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:246`)
and M1's Homes name "parent §3.4's frontier rows" (ADR `0043…md:223`).

**Authority:** ADR 0043 §20 M1 (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md:223`);
PSQ §3.8's canonical row (`:250`).
**Impact:** an implementer or `test_status_aggregation` cross-walk building the published fold
from §3.4 alone produces a frontier that passes pre-STA stores and stale/Nacked-but-resident
cflows — the exact STO-6/M1 vacuity the set ruled closed; correctness is saved only by
`visibility` carrying its own `sta_done`, so the defect is a wrong published pointer + MDP
quality, not a memory-order hole.
**Fix:** restate the parent row's gloss as PSQ §3.8's form (`sta_done ∧ all-PSQ-resident ∧
none stale/Nacked, or drained`, plus the barrier clause already present), and change "three"
at `LSQv2_LSQParentCL_SubBlock_Spec.md:175` to match.

### A3-2 [MAJOR][CONSISTENCY] — `st_addr_ready`'s consumer edges are triple-contradicted; Block §3.6 carries a phantom "C_ST residual" edge that Block §8's own BLK-01 fix struck

Three homes give three different answers:

1. Block §3.6 (declared the cross-walk home): "`st_addr_ready` → **`C_MA`** … **and `C_ST`'s
   residual address-visible half**" — `docs/block_spec_cl/LSQv2_Block_Spec.md:404`. The phrase
   "address-visible half" occurs **nowhere else in the spec set** (grep-verified, single hit).
2. Parent §3.4's consumer column: "the **per-uop MDP/ordering gate** (`C_MA` …) …, the
   `C_ST`/`C_SMF`/AMO-DRAIN sites, StoreSet's strict gate …, and RAW §1.3 as a **diagnostic
   read only**" — `LSQv2_LSQParentCL_SubBlock_Spec.md:163`.
3. The actual readers and the set's own fix row say only C_MA (plus strict/diagnostic):
   - LRQ §3.2 `C_ST` wake = `is_not_before(drain, uop.sq_snap) ∨ sq_empty`
     (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:134`); `C_SMF` = `drain ∨ visibility` (`:136`);
   - LoadUnit §3.3 reads `st_addr_ready` only on the `ss_dep`/C_MA arm
     (`LSQv2_LoadUnit_SubBlock_Spec.md:142`);
   - Block §8 BLK-01's own fix: "I17 now **splits the operand per gate**: `C_MA` →
     `st_addr_ready`; `C_ST`/AMO-DRAIN → `drain`; **`C_SMF` → `drain ∨ visibility`** … §3.6
     carries the per-frontier consumer edges" (`LSQv2_Block_Spec.md:731`).

So Block §8 claims §3.6 holds the corrected edges while §3.6:404 still carries the pre-BLK-01
shape ("residual"), and Parent §3.4 over-attributes C_ST/C_SMF/AMO-DRAIN to `st_addr_ready`
contradicting its own `drain_frontier` row (`LSQv2_LSQParentCL_SubBlock_Spec.md:164`).

**Authority:** ADR §10's VSQ-id frontier ruling (`0043…md:96`, generic), §14 G-8's C_SMF wake
(`:154`); the set's BLK-01 fix (`LSQv2_Block_Spec.md:731`).
**Impact:** Block:404 declares "A gate that reads a frontier other than the one listed here is
a defect (I17's check)" — the list itself names a gate edge no structure implements, so the
sweep either fails or enforces the wrong edges; parent §3.4's column would route a
test-writing implementer to key C_ST/AMO-DRAIN on `st_addr_ready` (3-cycle-early wake, the
BLK-01 divergence).
**Fix:** strike "and `C_ST`'s residual address-visible half" from `LSQv2_Block_Spec.md:404`,
and narrow the parent column at `LSQv2_LSQParentCL_SubBlock_Spec.md:163` to C_MA + StoreSet
strict + RAW diagnostic.

### A3-3 [MINOR][CONSISTENCY] — Parent §3.4's `data_ready_frontier` row omits the `sta_done` conjunct Block §3.6 rules normative, and the two homes dispute who publishes the frontier

Block §3.6: "Definition: the oldest VSQ entry **(with store bytes) whose `sta_done` holds** and
which is not yet **fully `dataValid`** … **The `sta_done` conjunct is shared with the other
four (ADR §20 M1) … the pre-STA vacuity fix applies to all five folds**"
(`LSQv2_Block_Spec.md:405`, which also claims "this is its publication home"). Parent §3.4:
"The oldest VSQ entry **(with store bytes)** not yet fully `dataValid` — i.e. some
PSQ-resident cflow of it still lacks data" — no `sta_done` (`LSQv2_LSQParentCL_SubBlock_Spec.md:167`),
while the same row's scope caveat says "the parent publishes what Block §0/§3.6 define".

**Authority:** ADR §16 g-L11 (`0043…md:188`, names frontier/fold/wake but no `sta_done`) +
Block §3.6's stated extension of M1 to all five folds (`LSQv2_Block_Spec.md:405`).
**Impact:** the two publication homes state different conjuncts; the only consumer (`C_FF`)
cannot be raised against a pre-STA entry (its `block_ref` comes from a matched PSQ entry), so
no reachable wedge — this is definition drift, not a hole.
**Fix:** add "whose `sta_done` holds" to the parent row (or drop it from Block §3.6 and record
the conjunct as intentionally absent), and name one publication home for `data_ready`.

### A3-4 [MINOR][FIDELITY] — PHANTOM Homes cite: DTLBProbeCL names LRQ `§3.10`, which does not exist (ADR §20 G-10 already condemned this exact citation)

> "`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.6/**§3.10** reads the resulting level as a
> **generation tag** under ADR §20 G-10"
> — `docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md:159`

The LRQ spec's section census ends at §3.8 (headings §3.1, §3.2a, §3.2, §3.3–§3.8 —
`LSQv2_LoadQueueReplay_SubBlock_Spec.md`, grep of `^### `). ADR §20 G-10 ruled this precise
cite phantom: "**both paragraphs; LRQ's §3.x ends at §3.8, so the former '§3.10' citation was
phantom**" (`0043…md:263`).

**Authority:** ADR §20 G-10 (`0043…md:263`).
**Impact:** the re-arm mechanism itself is correctly applied at LRQ §3.6 (on-the-mark rule +
generation-tag role, `LSQv2_LoadQueueReplay_SubBlock_Spec.md:164`); only the section number is
wrong, so a reader chasing §3.10 finds nothing — record-drift, not a mechanism hole.
**Fix:** delete "§3.10" from `DTLBProbeCL_SubBlock_Spec.md:159` (keep §3.6).

### A3-5 [MINOR][CLARITY] — Parent §3.4's "a reader who finds 'four' anywhere … has a stale copy" is falsified by PSQ §3.8's deliberate scoped "four"

Parent: "**The frontier count is FIVE** … a reader who finds "four" anywhere in the set has a
stale copy (Block §0/§3.6 both state five)" (`LSQv2_LSQParentCL_SubBlock_Spec.md:159`).
PSQ §3.8 opens "The **four** ordering frontiers … (**A fifth sibling**, ADR §16 `g-L11`'s
`data_ready`, is the same pattern … this section's four are the ones this structure's
*residency, drain, check-complete* facts drive)" (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:246`)
and later says "the five pointers" (`:248`) — a scoped, intentional usage, not a stale copy.

**Authority:** ADR §16 g-L11 fifth frontier (`0043…md:188`).
**Impact:** a literal sweep applying the parent's warning flags correct text (or, worse, a
"sweeping" editor deletes PSQ's accurate scoping note).
**Fix:** qualify the parent warning ("except PSQ §3.8's scoped 'four fact-driven frontiers'").

---

## Coverage (mechanisms verified APPLIED)

**§8 vector commit (D-1=B, R1/R2/R3, vstart, STD):**
- R1 head-early per-uop drain with the §13 R5 amendment = `executed ∧ sta_done ∧ all-cflows-
  PSQ-resident ∧ RAW-check-complete`: Block §0 fact rows (`LSQv2_Block_Spec.md:46/:50/:554`),
  VSQ §3.2 #1b three-conjunct gate + stop condition (`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:121-136`),
  PSQ §3.4 `set_can_wb` sole-setter + both facts with `sta_done` (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:181-185`),
  Parent `retire_ready_frontier` row incl. M1 + placeholder carve-out + settled escape
  (`LSQv2_LSQParentCL_SubBlock_Spec.md:166`); G-3's settled escape stated in Block §3.6:406,
  PSQ §3.8, VSQ §3.2 #1b; M1's three cases (PRE-STA HOLDS / DRAINED LEAVES / EXCEPTING-AT-STA
  PASSES) at PSQ §3.4:187-191; G-3 admission-edge `sta_done` clear (Block:45, PSQ:81).
- G-2 `drained = sta_done ∧ (link-list empty ∧ ORB-empty)` + mandatory placeholder carve-out:
  PSQ §1.2/§3.8 (`:54/:246-251`), Parent drain row (`:164`), Block §0:49.
- G-12/G-21 zero-participation STORE vacuous retire: StoreUnit §3.1a coalesce-edge
  `set_executed` + full `nsLsElem` release (`LSQv2_StoreUnit_SubBlock_Spec.md:124/:153`),
  PSQ §3.0 mutator + W19 listener port (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:47/:142`),
  PSQ §3.8 `psLsElem = 0` settled carve-outs (`:255`), VSQ §3.2 #1b explicit vacuous-retire
  paragraph + G-21 ordering note (FREE/DEALLOC follows RETIRE for every class, `:117-119/:135`),
  tests: `test_zero_participation_store.py` (StoreUnit:239, TB:159).
- R2 drain-then-trap owned by the VSQ head walk with `vstart = uop_idx·(VLEN/EEW)+elem`
  (g-13): VSQ §3.2 #3 (`:137`), R3 §3.2 #4; vstart three-case at Block §0:60 + VectorLSQ:134.
- STD routing / STD-before-STA (ORB data-only temp-store): StoreUnit §3.5/§3.7 + §6
  `test_sta_std_order.py` (`LSQv2_StoreUnit_SubBlock_Spec.md:186/:240`); G-9 no-fifth-mutator
  (PSQ:146); `elem_to_cflow` per-entry (StoreUnit §3.1a, PSQ §2).

**§9 StoreSet/MDP:** vector LFST CSR-gated per-uop with `slvpredctl.VEC_LFST_ENABLE` bit 9 of
`0x5C2` reset 0 as static-config wire (StoreSetCL §0:20, §5:159, §7.1:214, `test_vector_lfst_csr.py`:175);
per-uop `mark_store_addr_ready(vsq_id)` (g-P2, one-arg post-§20 shrink); vector-load
SSIT query/training at instruction PC; per-cflow RAW named as the correctness backstop
(StoreSetCL:20); g-22's four sizing rows in Block §2.2.

**§10 aq/rl/FENCE/AMO:**
- Six barrier companions incl. visibility-frontier clause, drain-gate hold, H1 no-op-pop class
  removal, scalar-only, rl/aq-AMO real PSQ entries: Block §6.5 (`LSQv2_Block_Spec.md:558`),
  VSQ §3.6 (#1 setter = parent rob-keyed walk per §19 g-10, #2–#4), rob_idx anchor
  (VSQ:24, Block:558); M3 two-trigger FREE/DEALLOC with `uop_drained` not overloaded:
  VSQ §3.2 #1a (`:102-110`), Block §6.2 step 6, PSQ §3.5 note (`:216`).
- VSQ-id ordering frontiers / `sq_snap` pre-own-reserve: five pointers at Block §0:49/:80,
  Parent §3.4 (five rows + `st_data_ready_vec` RETIRED `:173`, `mb_free_count` `:171`,
  `rob_head` `:169`, epoch carriers `:168/:170`), PSQ §3.8; §12 R1 sq_snap at VSQ §3.3a, Block §6.3.
- AMO-DRAIN scope AMO+LR+SC with the R1 cycle-break proof (Block §6.3:528-536, LoadUnit §3.9:199-210);
  C-6 `valid ∧ same-line ∧ LR-older` + C-7 armed-intent poll (StoreUnit §3.4:155-163);
  retention package (squash fan-out LoadUnit/StoreUnit rows = Parent W13 `:68`; XS NoSpec
  rejected recorded Block:558).
- AMO package: C-2 `amo_old_value(sq_phys_idx,data,size)` hook + `amo_rec` (LoadUnit §1.2:84,
  §3.9:207; StoreUnit §1.1:57, §2:102, §3.3 #3:150), C-3 single-write (StoreUnit:150/:245),
  C-4 closed by R1 (Block:540), C-9 misaligned AMO/SC raises (StoreUnit:116, LoadUnit:208),
  C-10 3-valued `cmd` on both ports (StoreUnit §3.1 #3:117, LoadUnit §3.1, DTLBProbeCL §0/§1.1),
  C-8 NC fault predicate `¬isCacheable` + store-half `write_addr(has_exception)` (LoadUnit:208,
  StoreUnit §3.2 #4:145).
- G-6 E2 addendum **present in DTLBProbeCL**: `cmd ∈ {ld,st,atom_w}` (:25/:60), `tlb_hint`
  req+resp+miss arm (:39/:85/:111-117), `DTLBPorts = 7` census (:41), ADR-0022 tag re-spec
  `[is_sq][is_frag1][idx]` (:16-22), walk-drain name `tlb_walk_drain(tid)` (:151), plus G-20's
  request-side `epoch` (:227) and the §8 obligation register (:217-227).

**§11 carry-overs:**
- TLBI: stale marks on LRQ/PSQ+ORB entries (LRQ §3.6:162, PSQ §3.9:261, Parent W16:71);
  epoch stamped on `translate_req` echoed on result (G-20: LoadUnit:69/:124, StoreUnit:117,
  DTLBProbeCL:227, `test_translate_result_fields.py`:189); re-arm **on the mark** (§20 G-10):
  LRQ §3.6 both paragraphs + tag-only epoch (`:164-167`), no epoch compare in the wake;
  PSQ exports `stale_count`/`has_stale` (`:56`), LRQ exports (`:70`); `stale_epoch` latch
  (LRQ §2:96) is LRQ-only per Block G-7 note.
- Violation register class-pending bits: Parent §3.5 rules 1–5 (detector-never-drops,
  RAW>RAR same-cycle, covered-window same-class drop RAW-always/RAR-older-or-equal,
  train-per-presented-payload, ADR 0003 port untouched) `:177-185`.
- Addressed CBOs real PSQ entries: `cbo_class` ZERO/INVAL/CLEAN/FLUSH row (PSQ:113), zero-byte
  cflow + maintenance-action drain beat (`:204/:207`), FENCE≠CBO dual-class dissolution
  (VSQ §3.6 placeholder, StoreUnit §3.1 #4 barrier short-circuit).
- Scalar misaligned: in-line native one-bank-mapped entry (LoadUnit §3.6:177/:128, StoreUnit
  §3.6 heading + §3.2 a) with §15 R4 supersession markers everywhere UnalignQueue appears
  (Block §0:57/:106, ADR §7/§11 tombstones); two-cflow line-crossing with M5 line-index
  `is_frag1` (StoreUnit §3.1 #3).
- Store admission credit + NSQ slack: Parent §3.1 #2 conjunction incl. head-priority term
  (`:112`), PSQ `reserve_credits` keyed `vsq_id` (M2, `:39/:71`), `state_psq_credits` FF
  DELETED (`:95`), four-mutator census `test_credit_owner.py` (PSQ:314).
- Cflow translate Nack entry-driven retry: PSQ §3.9 mark+re-issue via W4a, StoreUnit §3.2 #3
  "no IQ re-issue", `test_sta_miss_fault.py`; W4a/W4b reconciliation applied (Parent:79-80,
  PSQ:269/:347, StoreUnit §8:287/:289).
- `fu_early_complete` dedup: LRQ §3.7 `early_fired` + `kill_real_complete` (`:71/:97`),
  LoadUnit §3.8, NC-never-probes (LoadUnit:133).
- Credit-metered sizing: Block §2.6 `PSQCredits ≥ MaxFlowNum` per-uop with "**NO
  instruction-level PSQ constraint exists**" (`:240`), `LRQSize ≥ MaxFlowNum` (`:241`),
  `MergeBufferSize ≥ uopNum_max` (`:243`), RAR/RAW hard floor ≥ 2 (Block:203), VLEN tier table
  (`:189-205`).
- Parent status publication table: five frontiers + `rob_head` + two `tlb_walk_done` carriers +
  `mb_free_count` + `st_data_ready_vec` RETIRED (`LSQv2_LSQParentCL_SubBlock_Spec.md:159-175`).
- Exec-context call B-4: `vec_exec_context(tid, mb_index, vma_mask, old_vd)` fired with
  `execute_vec_load` (Block §3.6:401, MergeBuffer §1.1:47, producer W2a); `has_mask` collapsed
  into `has_exec_context`, unmasked ⇒ `vma_mask = all-ones` (MB §2/§3.2, §20 applied).
- Per-uop create_vec_load Q40 with §20 G-13 instruction-level `vl`/`vstart` + **uop_idx term**
  in every participation restatement (LoadUnit §3.1a #1 `:116`, StoreUnit §3.1a `:122`,
  MergeBuffer §2/§3.1 `:77/:90`, VLQ `:87`, Block:545/:654); fabricated "ADR §20: never a
  per-uop value / no decode pre-slice" citation absent (verified grep); G-15 `squashed` two-case
  carrier at Block:579 + MB §3.5.

**Cross-checks that came back clean:** no live `[GAP]/STILL OPEN` flag remains in any primary
spec for this slice (only struck-through tombstones, MergeBuffer:235-236); case-collision ids
(§14 vs §20 G-1/G-10) are disambiguated at use sites; phantom `PSQ §3.1a` and `LRQ §3.10`
cites are flagged in-spec (StoreUnit §3.2:143) except the one at A3-4; DTLBProbeCL scope-lock
and obligation register (§8) present.

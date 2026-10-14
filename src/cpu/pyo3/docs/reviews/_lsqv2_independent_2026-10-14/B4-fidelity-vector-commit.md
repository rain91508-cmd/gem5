# B4 — Vector Commit / Drain / MergeBuffer Fidelity Review (independent)

Scope: ADR 0043 §8 (D-1=B, R1–R3, vstart tri-state), §11 SG-6, §20 G-12/G-15/G-17/G-32/G-35/G-43/G-45,
and the MergeBuffer `has_mask` + `elem_to_cflow` per-entry rulings — verified against the 15
`LSQv2_*.md` specs in `src/cpu/pyo3/docs/block_spec_cl/`.

Method: per-ruling walk over `Homes:` from A1–A8 (extended where a dependent was found),
reading the containing row/section, live text only (strikes excluded). Verdict per finding:
BLOCKER / MAJOR / MINOR / NIT.

---

## Summary of findings

| Sev | Ruling | Site | Finding |
|---|---|---|---|
| MAJOR | §20 G-35 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:65` (+`:206`) | The G-35 initialised flag has a declared clear and NO declared setter anywhere in the spec set. |
| MAJOR | G-17 / record split | `LSQv2_StoreUnit_SubBlock_Spec.md:16`, `:54` | Normative justification still runs through the DELETED per-uop `uops[]` record and the pre-§20 "freed at this very accept" lifetime. |
| MINOR | §20 G-43 | `LSQv2_LoadUnit_SubBlock_Spec.md:119`, `:267` | The write path still asserts re-writes are "value-identical" with no note that value-equality moved to the TEST layer. |
| MINOR | §8 STD routing | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (absent) | The `must:` VSQ home has zero occurrences of STD-before-STA / the data-only ORB park. |
| MINOR | §8 vstart tri-state | LoadUnit / StoreUnit / VLQ (absent) | The three cases are not carried into any of the three `should:` homes. |
| MINOR | §8 D-1=B | `LSQv2_LSQParentCL_SubBlock_Spec.md` (no row) | The `must:` Parent home never declares "one ROB entry per vector instruction" — only its consequence (`uop_idx` selector, `:55`). |
| NIT | §8 partial-drain rejection | `LSQv2_Block_Spec.md` (no row) | No home records the REJECTION itself (no "unsound"/"REJECTED" text survives); only I4's positive form (`:67`) is present. |

No BLOCKER. The commit/drain/MergeBuffer body is unusually faithful: for every ruling below the
mandated text is present verbatim or in an explicitly cross-referenced owner row.

---

## Per-ruling verdicts (unflagged = PRESENT-AND-CORRECT)

**§8 D-1=B — one ROB entry per vector instruction (RC-A1-26).** CORRECT at Block `:24`, `:34`, `:41`,
`:183`, `:745`; VectorLSQ `:28`, `:70`; VSQ `:125`. See MINOR for the Parent.

**§8 R1 head-early per-uop drain + `executed` = PSQ-resident AND check-complete (RC-A1-27).**
CORRECT. Deciding line, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:120` (§3.2 #1b):
"`retire_ready` covers this entry" is exactly conjuncts 2 ∧ 3 — cflow-resident is explicitly
"no cflow ORB-resident, and none stale/Nacked". Same conjunct set restated at Block `:561`
(with the `sta_done` conjunct of ADR §20 M1), PSQ `:184/:192`, Parent `:155`.
The ORB-resident-holds-the-head consequence is stated in VSQ `:16`, PSQ `:20`, Block `:733`.

**§8 R2 drain-then-trap + `vstart = uop_idx·(VLEN/EEW) + elem` (RC-A1-28).** CORRECT and
single-owned. Deciding line, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:139`: "The head walk is the
trap owner and the only structure that computes `vstart` … no other structure computes `vstart`".
Identical formula at Block `:561`, `:720`, VectorLSQ `:134`, VSQ `:9/:83/:253/:308/:322/:332`.
Test obligation lands at VSQ `:253` (`test_r2_r3.py`).

**§8 R3 post-vstart cancel (RC-A1-29).** CORRECT: VSQ `:140` ("cancels younger siblings' VSQ entries
and undrained cflows pre-drain"), cross-referenced PSQ `:267`, Block `:561`.

**§8 vstart tri-state (RC-A1-30).** CORRECT at Block `:60` and VectorLSQ `:134` (all three cases,
including drain-then-interrupt and the "set only by a taken trap" invariant), with the invariant
asserted at Block `:649`. See MINOR for the three missed `should:` homes.

**§8 STD routing / STD-before-STA parks in the ORB (RC-A1-31).** PARTIAL. STD stays uop-granular
(Block `:225`), the ORB data-only park is specified at Block `:400/:559`, PSQ `:158`, StoreUnit
`:171/:187/:241/:245`. See MINOR for the VSQ home.

**§8 "head partial drain is unreliable" REJECTED (RC-A1-32).** No surviving "unsound" text exists
anywhere in the 15 files (only LoadQueueReplay `:148` uses the word, on an unrelated subject), so
the check-hint negative is satisfied. See NIT — the positive rejection is unrecorded.

**§11 SG-6 `fu_early_complete` entry-deduped (RC-A1-51).** CORRECT: LRQ `:172` ("ONE per early,
deduped by the LRQ entry … replays don't re-early; NC cflows never probe"), LoadUnit `:194/:197`,
`:106`. See G-45 for the vector re-base.

**§20 G-12 zero-participation STORE retires vacuously and releases `nsLsElem` (RC-A3-12).**
CORRECT in every home. Deciding line, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:259`: "read
'(with store bytes)' and the placeholder carve-out as the SETTLED cflow count — `psLsElem > 0`
excludes, `psLsElem = 0` carves out", plus the anti-M1 qualifier ("a pre-STA entry has no settled
count … it is HELD by `sta_done`"). Also StoreUnit `:125/:154/:172/:240`, VSQ `:107/:119/:137/:286`,
PSQ `:47/:142/:216/:320`, Parent `:179`, TestbenchInjection `:166`. The two non-dependent files
(LoadQueueRAW `:204`, LoadQueueReplay `:25`) register the absence explicitly, as does MergeBuffer
`:217` — the desired behaviour.

**§20 G-15 `create_vec_load.squashed` = completes but no `rf_write`; narrowed to case (ii)
(RC-A3-15).** CORRECT. Signature with the field is present on MB's `create_vec_load` row (§1.2);
the definition is owned at Block `:398`, including the split — "(i) redirect … `WriteBack.isSquashed`
… (ii) below-`vstart` re-issue … is the **only** case `squashed` carries, and its single setting site
is MergeBuffer §3.5 #1" — with the G-49 persistence rationale struck. MB `:57` registers the added
field; MB §3.5 states the single setting site. Case (i)'s carrier lives in `WriteBack_Block_Spec`
(external), as mandated.

**§20 G-17 `ls_insts[]` depth = own parameter `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)`;
`VecUopEntries` DELETED; `uops[]` → `ls_insts[]` per INSTRUCTION (RC-A3-17).** CORRECT at every
`must:` home: Block §2.2 rows `:183` (record table), `:184` (`VectorLsIqSize`, marked IQ-sourced),
`:185` (`LsInstEntries` + the `ls_insts_free` gate) and `:247/:249/:588/:642` (machine-checkable
equalities + config-sweep test); VectorLSQ `:3/:70/:100/:101/:235/:245`. One `VecUopEntries`
occurrence is genuinely struck (Block `:710`). All other `VecUopEntries` / `uops[` occurrences are
unstruck but sit inside deletion/superseded-form prose (see Additional check 1). See MAJOR#2.

**§20 G-32 faulting vector store clips at producer AND at retry (RC-A4-06).** CORRECT in all three
`must:` homes: StoreUnit `:103` (per-uop fault latch) + `:144` ("the clip is TWO-PLACED … this pass
… is the first place") + `:177/:238/:283`; PSQ `:126` (retry sets `has_exception`) + `:267` (the
retry-fault arm) + `:204` (the settled-outcome guard); VSQ `:139` + `:289` (the ordering premise).
Block `:601` carries the straddling-cflow test case.

**§20 G-35 per-cflow PARTIAL writeback; first arrival initialises the rest (RC-A4-09).** PARTIAL.
Correct where it matters: MB §2 strikes `~~data_bytes~~`, §3.1 #2 writes each beat's bytes into the
renamed destination with out-of-order arrivals and first-arrival policy initialisation, §3.2 #2
strikes the completion-time assembly, §3.2 #4 gives the exec-context precondition. LoadUnit §3.1a #4
is likewise correct and names the whole-register G-49 scope. See MAJOR#1 for the VLQ half.

**§20 G-43 g-V10 split: LIVE structural only, value-equality at TEST layer (RC-A4-17).** CORRECT at
MB §3.1 #3 (monotone `elem_valid` + key-range structural RAISE; cacheable value-equality
TEST-layer; NC last-write-wins by rule), closed at MB §8 item 11, tested at TestbenchInjection
`:170/:172`. See MINOR for the LoadUnit home.

**§20 G-45 vector early + compensation re-base to the UOP (RC-A4-19).** CORRECT: LoadUnit §2 adds
`uop_early_fired` to `state_coalesce` and strikes the generation-completion discharge; LoadUnit
§3.8 (`:194/:197`) fires ONE `fu_early_complete` per vector uop; LRQ `:172` states the vector kill
half ("a per-cflow kill with the uop still alive settles nothing"); MB is named the settlement;
Block `:302/:614` carry the producer note and `test_vector_early_dedupe.py`. The scalar/vector split
is stated explicitly at every LoadUnit site — no site conflates them.

**MergeBuffer `has_mask` ruling (RC-A2-42(a)).** CORRECT — no LIVE `has_mask` field survives.
All 14 occurrences are deletion or tombstone statements (MB `:20/:47/:69/:70/:77/:154/:198/:244`,
Block `:56/:407`), including the negative assertion at MB `:154` ("assert `has_mask` is absent — no
field, no payload member, no writer, and no rule reads it") and the positive encoding (MB §8 item 9:
"`vm = 1` presents `vma_mask = all-ones`").

**MergeBuffer loser re-arbitrates from its own slot (RC-A2-42(b), G-35 companion).** CORRECT: MB
`complete_pending` is the carrier (§2), `#6` gives the oldest-`(rob_idx, entry_id)` key with
ascending `entry_id` for siblings, `#3` states "THERE IS NO pending-fire queue", §8 item 10 records
the closure, `test_unmasked_uop.py`/`test_exec_context_merge.py` land the obligations. No second
`has_mask` field exists — matching the ruling.

**`elem_to_cflow` per-ENTRY (RC-A2-34).** CORRECT: PSQ `:73` ("`elem_to_cflow` is housed HERE, per
entry") + `:23/:111`; VectorLSQ `:70/:114/:115` record that it "leaves the uop record entirely";
Block `:183/:368/:551/:558/:749/:793/:795` re-scope the recorded justification. The VSQ
`link_head`-reach indirection is struck where it appears (Block `:400/:559`).

---

## Detailed findings

### MAJOR-1 — G-35: the VLQ `dst_initialised` flag has a declared clear but NO declared setter

`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:65` declares `entries[i].dst_initialised` with its clear
("cleared by `enq_alloc` at the admission edge (§3.1 #2)") and attributes its set to the
MergeBuffer's first-arrival initialisation. But **no port, W-row or export in any of the 15 specs
carries that set**: the pair==flag token `dst_initialised` occurs only in this file (4×), and the
residual tag `[dst-init-edge]` occurs only in this file (3×). The parent's W5 row
(`LSQv2_LSQParentCL_SubBlock_Spec.md:59`) is `mark_committed(tid, marks: [(lq_idx, rob_idx)])` —
which fires at completion, not at first arrival. VLQ §8 records this honestly:

> "… but the **port/W-row that carries that set from the MB to this ledger does not exist yet**
> (the MB's current W5 edge is the per-uop `mark_committed`, which fires at completion, not at
> first arrival)."

The MergeBuffer, which the ruling makes responsible for the initialising write, does **not**
register the residual: MB §8 opens with "No `[g-*]` flag remains open in this file, and **no open
item remains either**", and the only acknowledgement (MB §3.1 #2) is "the flag's home is VLQ §2 —
not this block's", with no output row. The two files' open registers therefore disagree, and the
flag is specified-but-unwired: an implementer following these specs has no port through which to set it.

Severity MAJOR: this is the third `must:` home of G-35, and the flag's whole purpose is the
"initialisation happened" fact the ledger exists to record; unlike G-48's
similar residual below it in the same section, it has **not** been ruled to a delivery form.

### MAJOR-2 — `LSQv2_StoreUnit_SubBlock_Spec.md:16` and `:54` still normatively use the DELETED
per-uop `uops[]` record, with the pre-§20 lifetime

Both rows justify ADR §20 M4 (the uop SHAPE riding `execute_vec_store`) by the record's free:

- `:16` — "the VectorLSQ `uops[]` record that held it is **freed at this very accept** (ADR §14
  G-11) — so the shape is not merely *read before* that free, it is **carried INTO it by this port**"
- `:54` — "**The carrier is required, not merely convenient:** the VectorLSQ `uops[]` record is
  freed at this very accept (ADR §14 G-11), so the shape's role is discharged **at** the accept"

Both premises are false after the §20 split (RC-A2-33): there is no per-uop `uops[]` record, and the
surviving `ls_insts[rob_idx]` is discharged at the **instruction's last** uop's accept — so for every
non-last sibling uop the stated reason does not hold. The file itself uses the correct name exactly
once (`:276`, an ownership disclaimer) and never re-points these two rows. Contrast the LoadUnit,
which carries the same row with the re-scope: `LSQv2_LoadUnit_SubBlock_Spec.md:108` — "G-11 as
re-scoped by §20 … discharged at the **instruction's last** `execute_vec_load` accept". The M4
conclusion survives either way (the shape genuinely does ride the port), so this is a correctness
defect in the *stated reasoning* rather than in behaviour — but these are normative rows, and the
reasoning they encode recurs at Block `:559`/`:627`/`:629`/`:749` by reference.

### MINOR-3 — G-43's LoadUnit home was not passed with the split

`LSQv2_LoadUnit_SubBlock_Spec.md:119` still characterises a re-issued cflow's re-write as
"idempotently … re-written value-identically" and `:267` (`test_vector_cflow.py`) as "re-issued
cflow re-writes idempotently", with only a bare cross-ref to MergeBuffer §3.1 #3. Neither notes that
under G-43 the LIVE check is **structural only** (`elem_valid` monotone + keys inside the uop's
element range) and that value-equality is a TEST-layer RAISE — the reading the §6 row would encode
as an acceptance test. A reviewer auditing the write path from this file alone sees the pre-G-43
claim standing.

### MINOR-4 — the VSQ never states the STD-before-STA / ORB-park lifecycle

Zero occurrences of "STD-before-STA" (and no "data-only ORB entry" park sentence) in
`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`, although it is a `must:` home for RC-A1-31. Its only STD
reference is `set_store_delivery_done` (`:40`, `:309`). What the VSQ entry does while the uop's data
sits parked in an ORB entry — nothing changes vs. a pre-STA uop — is nowhere said on the VSQ side;
the reader must infer it from PSQ `:158` and StoreUnit `:171`.

### MINOR-5 — the vstart tri-state is absent from all three `should:` homes

`LSQv2_LoadUnit_SubBlock_Spec.md`, `LSQv2_StoreUnit_SubBlock_Spec.md` and
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` carry **no** occurrence of the tri-state (no
"drain-then-interrupt", no "VI_ELEMENT_SKIP", no redirect/RAW-nuke case). Both have `vstart`
extensively (15–19 occurrences) but only as the participation formula. Block `:60` and VectorLSQ
`:134` carry all three cases, so the obligation is not orphaned — it is simply not propagated to
three files that are cited as dependents.

### MINOR-6 — the Parent never declares D-1=B's one-ROB-entry rule

`LSQv2_LSQParentCL_SubBlock_Spec.md` is a `must:` home for RC-A1-26 but states only consequences —
e.g. `:55` "D-1=B shares `rob_idx`, so without it [`uop_idx`] neither … can name a uop
mid-instruction" — and never declares that all uops of one vector instruction share ONE ROB entry,
nor that the retire walk is therefore instruction-triggered and per-uop beneath.

### NIT-7 — the rejection itself is unrecorded

No home records that the "partial drain at head is unsound" claim was REJECTED: no
"unsound"/"REJECTED" sentence survives near Block §3.5/§6.4a or VSQ §3.2. The positive form
(I4, Block `:67`) is present, and nothing contradicts the ruling, so this is only a traceability gap:
the next auditor has no marker stopping them from re-raising the claim.

---

## Additional checks

### 1. `uops[]` → `ls_insts[]` record split — every home uses the new name?

Yes for normative uses; 34 `uops[` occurrences remain, **all of them unstruck but all inside
superseded-form / tombstone prose** that explicitly names the deletion:

`LSQv2_VectorLSQ_SubBlock_Spec.md` 14 (`:6,10,12,28×2,47,48,64,70×2,101,113,186,204×2,243,247`),
`LSQv2_Block_Spec.md` 10 (`:64,183,257,382,385,394,446,551,700,792`),
`LSQv2_LoadUnit_SubBlock_Spec.md` 3 (`:108,288,307`),
`LSQv2_MergeBuffer_SubBlock_Spec.md` 2 (`:22,90`),
`LSQv2_StoreUnit_SubBlock_Spec.md` 2 (`:16,54`),
`LSQv2_LSQParentCL_SubBlock_Spec.md` 1 (`:81`),
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` 1 (`:23`),
`LSQv2_TestbenchInjection_Spec.md` 1 (`:18`).
Zero in LQSupport / LoadQueueRAR / LoadQueueRAW / LoadQueueReplay / StoreSetCL / VLQ / VSQ.
`VecUopEntries`: exactly **one struck** occurrence (`LSQv2_Block_Spec.md:710`,
`~~VecUopEntries = uopNum_max (8)~~`); the ~30 others are deletion tombstones in Block `:159,160,183,
203,234,247,257,258,388,446,633,642,710,792`, LoadUnit `:108`, MergeBuffer `:22`, PSQ `:23`,
VectorLSQ `:3,6,10,12,28,70×2,101,109,184×2,186,206,235×2,245×2`.
**Every one of those rows names ADR §20 and the DELETION — except `LSQv2_StoreUnit_SubBlock_Spec.md:16`
and `:54`, which use the deleted name and its deleted lifetime as live justification** (MAJOR-2).

### 2. IQ vs VectorLSQ ownership of the per-uop record — one owner or two?

**Exactly one owner: the IQ.** `IQ_Block_Spec.md:423–425` declares `entry_id`, `mb_index`,
`dest_vec_reg` as per-uop dispatch→issue state written by the LSQ's dispatch echo (W1), with the
reason stated on the row ("ADR 0043 §20's record split moved the per-uop half off the deleted
VectorLSQ `uops[]` table"). The LSQv2 side consistently disclaims: VectorLSQ `:101` "no per-uop
record and no `VecUopEntries` slot are part of the W1 admission any more", `:70` "(i) dispatch→issue
per-uop state — `entry_id`, `mb_index`, `dest_vec_reg` … the IQ entry", Block `:183` "moved the
per-uop dispatch→issue state to the IQ entry"; six other LSQv2 files cite the same rule. No file
declares a second owner, and no LSQv2 side keeps a local copy. Clean.

### 3. MergeBuffer vs LoadQueueReplay — duplicated mechanism?

**No — different granularity, no overlap.** LoadQueueReplay is **per-cflow** scheduling/replay state
(§2: `cause`, `blocking`, `block_ref`, `scheduled`, `pass_in_flight`, `early_fired`, one entry per
cflow; its loser-of-arbitration is the re-*selection* predicate `allocated ∧ ¬scheduled ∧
¬blocking`). MergeBuffer is **per-uop** assembly/completion state (§2: `elem_valid`,
`complete_pending`, `done`, one slot per uop; its loser re-arbitrates by keeping
`complete_pending` set — MB §3.2 #3: "THERE IS NO pending-fire queue"). The two "carry-the-loser"
solutions look similar but neither spec duplicates the other's state, and both name their own
arbiter key explicitly (LRQ selection order vs MB's oldest `(rob_idx, entry_id)`). The one area that
*was* at risk — a per-uop echo counter duplicating LRQ's G-16 hold — was explicitly **REJECTED**
(`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:206`: "a second copy of state the LRQ already owns") in
favour of LRQ's `lq_free_edge(lq_idx)`.

### 4. Single authoritative per-vector-instruction commit protocol?

**Yes, one — with clean ownership split, not competing statements.** `LSQv2_Block_Spec.md:561`
(§6.4a step 5) is the narrative authority for retire/drain under D-1=B + R1/R2/R3 (including the R5
amendment, the M1 `sta_done` conjunct, and the G-12 vacuous case); the normative per-uop mechanism
homes are `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:120` (store retire walk / gate) and
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` §3.2–§3.3 (load completion marking + completion-driven
dequeue); PSQ owns the five published frontiers; `LSQv2_LSQParentCL_SubBlock_Spec.md:155` only
*routes* `commit_stores`/`commit_loads` to those two and re-states their gates as routing rows
("The VSQ retire walk reads …"). VectorLSQ explicitly disclaims completion (`:136`: "VectorLSQ does
**not** complete uops"). `Commit_Block_Spec.md` contains no vector commit protocol at all (its only
though that also means nothing outside the LSQv2 set records D-1=B at the commit boundary.
(`Commit_Block_Spec.md`'s four "vector" occurrences are all incidental prose — a "… per-slot accept
vector" at `:90`, "for each destination `d`" at `:307`, `:353`, `:360` — none is a vector-instruction
commit rule.)

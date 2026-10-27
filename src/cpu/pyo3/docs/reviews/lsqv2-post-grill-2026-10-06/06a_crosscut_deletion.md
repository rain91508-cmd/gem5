# Cross-cut family review (part A: deletion sweep + shared numbers) — LSQv2 spec set (2026-10-06, post-grill)

**Files reviewed (all 15 `LSQv2_*.md` as a SET, 4008 lines):**
`LSQv2_Block_Spec.md` (720) · `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (192) · `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (217) · `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (252) · `LSQv2_LoadUnit_SubBlock_Spec.md` (305) · `LSQv2_LQSupport_SubBlock_Spec.md` (158) · `LSQv2_LSQParentCL_SubBlock_Spec.md` (275) · `LSQv2_MergeBuffer_SubBlock_Spec.md` (227) · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (328) · `LSQv2_StoreSetCL_SubBlock_Spec.md` (204) · `LSQv2_StoreUnit_SubBlock_Spec.md` (301) · `LSQv2_TestbenchInjection_Spec.md` (115) · `LSQv2_VectorLSQ_SubBlock_Spec.md` (235) · `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (196) · `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (283)

**Scope:** J1 (retired-term deletion sweep, all 15 files) · J4 (shared names, shared numbers, frontier count) · the J5-partial MergeBuffer positive-claim judgment. Citations/ownership — sibling agent.
**Authority read:** ADR 0043 §1–§19 (the binding authority; §15 R4 and §16/§17/§18/§19 read line by line), `reviews/lsqv2-post-grill-2026-10-06/00_BRIEF.md`.

## Verdict

**J1 (deletion sweep) — the retirement is real.** Every retired term on the seed list is either absent, or present only inside a supersession/tombstone/strike note, a frozen v1 port-argument, or a legitimate definition-by-repurposing. I found **no live normative use of any retired mechanism**; the only surviving retired *word* with normative weight is the prose noun "promoted" in one LRQ table cell (XC-6), and even there the wake expression beside it is correct. The `UnalignQueue` deletion (§15 R4) is the most thoroughly swept: 85 hits across 10 files, every one a strike/tombstone/exclusion, and the near-miss spellings (`unalign_queue`, bare `uq` as an identifier, `xhold`, `uq_pending`) are clean. What did survive the mechanical edits is a *second* class the brief predicted: **stale status vocabulary on ruled flags** — four separate files still certify flags as "not ruled by ADR §16/§17" that §18/§19 have since ruled (XC-2…XC-5). Those are the "record layer overstates" hazard in a new form: here the *specs* understate.

**J4.1 (names) — clean.** `uop_id := (entry_id, uop_idx)` is the only per-uop record key set-wide (294 hits, zero uses for the architectural pair); `sq_phys_idx` is the VSQ id everywhere (81 hits, zero PSQ/ORB-entry uses); `ps_idx`/`orb_idx` are entry ids; `sq_snap` is consistently a pre-own-reserve VSQ id. One boundary case is worth naming rather than fixing: MergeBuffer §3.2 #6 arbitrates on `(rob_idx, entry_id)` and states that this *is* the `uop_id` pair — true on this path because the VLQ allocates one entry per uop in program order, and the text says so.

**J4.2 (numbers) — one real disagreement.** All fourteen fixed quantities (`VLENB` banks, `log2(64/VLENB)` bankaddr, one beat/cflow, `PSQCredits = PSQSize + ORBSize`, `PSQSize = 4·MaxFlowNum`, `NSQSize = MaxFlowNum`, `VecUopEntries = uopNum_max = 8`, `VStdEntries = uopNum_max`, `MB ≥ 8`, `LRQSize ≥ MaxFlowNum`, `K = DcacheWritePorts = 1`, `DTLBPorts = 7`, `FlowIssueRate = 1`, `LFSTEntries = 2^SSID`, scalar store/load `nsLsElem = 2`/`1`, `MaxThreads = 1`, both parity/scaled pairs) agree everywhere they appear — with **zero** stale `DTLBPorts = 5/6` remnants. The exception is **XC-1**: the ORB-sizing *reason* survived §17 verbatim from §2, so `LSQv2_Block_Spec.md:166` and `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:77` each assert in one sentence both "independent of `PSQSize`" and "`ORBSize = PSQSize/4`".

**J4.3 (frontier count) — five, everywhere but one unqualified pair.** Block §0/§3.6, LRQ §0/§1.2/§3.2, parent §3.4, VSQ §0/§8, PSQ §8 and Testbench §5 all say five and enumerate all five. The only "four"s are in PSQ §3.8:203 and PSQ §1.2:52, both of which are **self-consistent** (each enumerates `data_ready` as a fifth sibling in the same paragraph/row) — exactly the false positive the brief warns about, judged not-a-finding — but both are reached by the parent §3.4 instruction "a reader who finds 'four' anywhere in the set has a stale copy", so that instruction is itself falsified (XC-8, LOW).

**J5-partial (MergeBuffer positive claim) — a stale label, not a false claim.** MB §7's five rows and §8's header both rule their items in the same breath as calling them open (XC-7).

There is **no BLOCKER**: nothing here stops an implementer from proceeding.

## Ruling → spec coverage table (J4-relevant authorities: shared names, shared numbers, frontier count)

| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
| `uop_id := (entry_id, uop_idx)` is the record key | Block §0:41 (the ONE definition) | yes | `(rob_idx, uopIdx)` kept as the distinct **architectural** pair (:346/:360); Block :668/:678 are the struck-list rows |
| `sq_phys_idx` = the VSQ id (one key space) | Block §0:46, :669 | yes | every consumer agrees (LoadUnit :61/:84, StoreUnit :57, parent :187-190, PSQ :40, VSQ :249) |
| `ps_idx`/`orb_idx` = entry ids, never ages | Block §2:123; PSQ §1:19 | yes | `IdxW(PSQSize)`/`IdxW(ORBSize)`; no age use found |
| `sq_snap` = VSQ id, pre-own-reserve | parent §3.7:74 ("sampled BEFORE this instruction's own SQ/LQ halves reserve"); Block :79; LRQ :206 | yes | |
| banks = `VLENB` | Block §0:33; PSQ §0:15; MB :48; Testbench :20/:79 | yes | |
| `bankaddr` width `log2(64/VLENB)` | Block §2:151 (2/1/0 @128/256/512); PSQ §0:15 (same, `line offset = n + VLENB·bankaddr[n]`) | yes | no independent re-derivation anywhere |
| one beat per cflow | Block :306; PSQ §3.5:165; Testbench :79; MB :48 | yes | |
| `PSQCredits = PSQSize + ORBSize` (init of `free_credits`) | Block §0:39/§2.2:167/§2.6:235; PSQ §2:76 | yes | single owner (PSQ `free_credits`), parent reads combinationally — consistent set-wide |
| `PSQSize = 4·MaxFlowNum` | Block §2.2:183 | yes | parity 64 = 4×16 |
| `ORBSize = PSQSize/4` | Block §2.2:166/§2.2:184/§2.6:230/:567; PSQ §0:27; parent :259 | **formula yes — reason NO** | **XC-1**: the "independent of `PSQSize`" clause survives beside it in two rows |
| `NSQSize = MaxFlowNum` (does not scale down) | Block §2.2:168/§2.6:230; parent §3.6:178 | yes | 16/16 in both configs |
| `VecUopEntries = uopNum_max = 8` | Block §2.2:171/§2.2:189/§2.6:230 | yes | |
| `VStdEntries = uopNum_max` | Block §2.2:170/§2.2:189 | yes | "8 (= `uopNum_max` at parity)" |
| `MergeBufferSize ≥ 8` | Block §2.2:169/§2.2:188/§2.6:229 | yes | |
| `LRQSize ≥ MaxFlowNum` | Block §2.6:230 | yes | the `== VLQSize` tie is superseded at Block :163/:241 and VLQ :20 |
| `K = DcacheWritePorts = 1` | Block §2.3:205; PSQ §3.5:159 | yes | |
| `DTLBPorts = 7` | Block §2.3:206/§2.6:240; StoreUnit :66/:177/:205/:217/:280/:295; parent :79/:85/:250/:265/:275 | yes | **no stale 5 or 6 survives anywhere** (grep-verified) |
| `FlowIssueRate = 1` | Block §2.3:212; LRQ :40/:236/:240/:252; LoadUnit :117/:189/:302; LQSupport :33/:150; parent :60/:250/:272; PSQ :9; VSQ :9/:259; VectorLSQ :22 | yes | the three moved sites (`alloc_width = MaxFlowNum`) are named consistently |
| `LFSTEntries = 2^SSID` (64 = 2^6) | Block §2.6:231; §2.2:173 | yes | `SSID` declared not-LSQv2-owned at Block :128 |
| scalar store `nsLsElem = 2`, scalar load `= 1` | Block §0 `Flow`:32/§0 `nsLsElem`:37/:491/:563; VSQ :78/:242 | yes | uniform across the set |
| `MaxThreads = 1` | Block §2.1:131 | yes | "value = 1"; `S1a` tombstoned |
| `ORBSize` parity 16 / scaled 4; `PSQSize` parity 64 / scaled 16 | Block §2.2:166-167, §2.4:219; PSQ §0:27 | yes | |
| Frontier count = **five** (three → four by §14 G-3 → five by §16 `g-L11`) | Block §0:48/§0 I17:79/§3.6:378; parent §3.4:145/§1.2a:38; VSQ §0:19/§8:230; LRQ §0:25/§1.2:53/§3.2:129; PSQ §3.8:203/§1.2:52 (self-qualified); Testbench :100 | yes (with XC-8) | the older `three` survives only as struck text (PSQ :328, VSQ :281) |

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `XC-1` | **HIGH** | `LSQv2_Block_Spec.md:166`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:77` | The ORB-sizing **reason** states the *negation* of the sizing **formula**, in one sentence each. Block: "its size is a constant for the dispatch→STA window only, **independent of `PSQSize`** (ADR 0043 §2); … **Sized by ADR §17 (`[g-2]` closed): `ORBSize = PSQSize/4`** — 16 at the VLEN=128 parity point, 4 in `MinimalLsqV2Config`." PSQ: "ORB sizing is a dispatch→STA-window constant, **independent of `PSQSize`** (ADR 0043 §2; **value ruled: `ORBSize = PSQSize/4`** …)." The clause is verbatim ADR §2 ("ORB sizing is for the dispatch→STA window only (constant, independent of PSQSize)"), never amended, while §17 `g-2` fixes the value as a function of `PSQSize` — and ADR §184 itself asserts both: "`ORBSize = PSQSize/4` (16 at parity — the ORB must absorb one uop's over-reservation … plus slop)". The whole-corpus double-check confirms these are the set's **only** two carriers of the "independent of `PSQSize`" clause (ADR §2/§184 excepted) — so the edit that applied §17 landed *beside* the §2 text rather than replacing it. Direct confirmation that the contradiction is load-bearing: `MinimalLsqV2Config` has `PSQSize=16 ⇒ ORBSize=4`, while "constant independent of PSQSize" still implies 16 | ADR 0043 §2 vs §17 `g-2` (and §184) | Strike the "independent of `PSQSize`" clause in both rows and keep the true half — "a constant for the **dispatch→STA window** only" — with `ORBSize = PSQSize/4` as the ruled form. Cite §17 as superseding §2's parenthetical. |
| `XC-2` | **HIGH** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:269` | `[g-10]` is still certified open — "**[g-10 — STILL OPEN; the parent's]** … the producer marked TBD … **Not ruled by ADR §16/§17**" — while ADR §19 `g-10` rules exactly that producer ("the `barrier_processed` setter rides the parent's existing rob-keyed ROB-head walk"), **and the same file already applies the ruling at its own §3.6:168** ("**The producer is RULED (ADR §19 `g-10`): the parent's rob-keyed ROB-head walk.**"). The sibling `[g-13]` note two lines above *is* tombstoned (struck through + "CLOSED (ADR §17)"), so the file's own convention was available and not applied to this id | ADR §19 `g-10`; VSQ §3.6:168 | Convert VSQ §8:269 to a struck-through CLOSED tombstone naming ADR §19 and the §3.6 #2 producer, as `[g-13]` at :270 does. |
| `XC-3` | MEDIUM | `LSQv2_Block_Spec.md:584` (sweep (f), the gap-register census) | The census — a **pass-condition** claim ("Pass = zero unregistered ids") — still lists `g-9` and `g-10` among ids that "remain open" and describes `g-13` as "**now ruled** … the VSQ pass owns the mechanism". ADR §18 ruled `g-9` (the vector-LFST CSR = `slvpredctl` bit 9) and §19 ruled `g-10`; §17 ruled `g-13`, which the same spec's own §6.4a step 5 states. The sentence immediately before says "the unregistered-id count is 0 and the pass condition is met for the first time" — the count is right, the *enumeration* is stale | ADR §18 `g-9`; §19 `g-10`; §17 `g-13` | Rewrite the "remain open" list to `g-7` + `g-14` only, or mark each of `g-9`/`g-10`/`g-13` "ruled §18/§19/§17, mechanism home named". |
| `XC-4` | MEDIUM | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:317`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:264` | `[g-7]` is carried as **open** in both files. PSQ: "**[g-7 — still OPEN; the parent spec's]** … **not ruled by ADR §16/§17** — … its home is parent §8". VSQ: "**Not ruled by ADR §16/§17** — registered, not invented". ADR §19 rules it ("`g-7` — `bc_free_sq_entries` publishes `min(VSQ-free, floor(free_credits / 2))`"), and the parent spec already applies it at §3.4:143 and tombstones it at §8:254; the spec that carries the ruled quantity — Block §3.6:286's `bc_contribution` row — cites it as "**RULED, ADR §19 `g-7`**". The "not ruled by §16/§17" wording is literally true and materially misleading: §19 is the ruling section | ADR §19 `g-7`; Block §3.6:286; parent §3.4:143/§8:254 | Replace both notes with a CLOSED tombstone citing ADR §19 and cross-referencing Block §3.6's `bc_contribution` row as the home. |
| `XC-5` | MEDIUM | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:271` vs `LSQv2_StoreUnit_SubBlock_Spec.md:296` vs `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:318` | One flag id, two contradictory statuses across three files. VSQ: "**[g-14 — STILL OPEN; a register-side confirmation, not a mechanism]** … **Not ruled by ADR §16/§17** — … the flag stands exactly as written". StoreUnit: "**~~[g-14]~~ — CLOSED** (all three files agree; the confirmation is recorded, not pending)". PSQ: "**~~[g-14]~~ — CLOSED** (all three files agree…)". VSQ is the dissenter, and it is the file that asserts the three-file agreement does not hold | register-consistency (H6/C1-8); VSQ §1.3:58 exports the re-key | Pick one status. The mechanism is settled and the two other files record the confirmation, so retiring VSQ's note to CLOSED is the consistent resolution. |
| `XC-6` | MEDIUM | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:133` | The `C_SMF` row's **Condition** cell still reads "the blocking (un-fully-covering) store **promoted into the real PSQ or drained**" — a live prose use of the `promoted(…)` predicate ADR §14 G-8 deleted. The same row's Wake cell two columns right is correct ("**`is_not_before(drain, block_ref) ∨ is_not_before(visibility_frontier, block_ref)`** — ADR 0043 §4 rules the wake as **promote-or-drain** … The phantom **`promoted(block_ref)` is deleted**"), and §8's delta row confirms "the phantom `promoted(...)` term is deleted (no producer exists — PSQ forbids a promote port)". The struck token is `promoted(`; the surviving noun "promoted into" escaped the rename because it carries no parenthesis | ADR §14 G-8; LRQ §8:237; Block §8:700 | Reword the Condition cell to the two published frontiers ("its coverage completed by ORB→PSQ promotion or by drain — PSQ §3"). The semantics are already right; only the name is stale. |
| `XC-7` | MEDIUM | `LSQv2_MergeBuffer_SubBlock_Spec.md:209`–`213` and `:216` | The five MB rows each label their item "**the OPEN …**" (`the OPEN Q40 re-write-vs-skip pin` / `whole-chunk × first-fault flag` / `seqnum producer` / `multi-uop vl_new question` / `"wrong-value / reasoning resume" note`) **while the same row's second cell rules it** (RULED: `g-V6` skip the value write / `g-V7` min-faulted-element / `g-V8` seqnum pass-through / `g-V9` only the truncating uop / `g-V10` hard error), and while the table's own preamble says this file "is the mechanism home for all five". §8's header carries the same stale vocabulary: "**Open Items (flagged — ADR-silent; for the architect)**" — the parenthetical is now false, because §16/§17 are exactly the ADR sections that ruled them, and §8's own first sentence concedes it ("the five flags this file carried … are all RULED"). | ADR §17 `g-V6`…`g-V10`; ADR §16; §8's own preamble | **Judgment: a stale-open *wording*, a real but low-grade defect — not a false claim.** The "here is the flag, here is its ruling" framing is fine; the defect is the label. The text was produced by splicing the new ruling cell onto the old struck-cell label, and the residual risk is concrete: a reader skimming row labels in §7, or the §8 header alone, concludes five items are undecided. Fix: drop "OPEN" from the five row labels (the *quoted* historical text inside the cell may keep it) and retitle §8 "Open Items (ruled; the residual follow-ups are items 6–8)" — noting the one genuine residual, item 6 (`seqnum`'s upstream leg). |
| `XC-8` | LOW | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:203`; `:52` | Unqualified "**four**" for the frontier count. §3.8: "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready` — are VSQ-id prefix pointers"; §1.2: "the **four** VSQ-id prefix pointers (`st_addr_ready`, `drain`, `visibility`, **`retire_ready`**; §3.8)". **Judged the way the brief instructs: neither is the phantom.** Each names `data_ready` as a fifth sibling in the same paragraph/row ("A fifth sibling … is the same pattern over this structure's per-entry `dataValid` fact") and scopes its own "four" to the facts *this structure* drives — self-consistent, and therefore **not** a finding on its own. The defect is elsewhere: `LSQv2_LSQParentCL_SubBlock_Spec.md:145` instructs "a reader who finds **'four'** anywhere in the set has a stale copy (Block §0/§3.6 both state five)" — a claim the working tree falsifies twice, in the file that instruction says publishes the fifth. | ADR §16 `g-L11`; parent §3.4:145 | Keep PSQ's self-qualified count; either add "of this structure's facts" to the §1.2 cell as §3.8 already does, or soften the parent's absolute ("a **bare** 'four' with no sibling enumerations is a stale copy"). |

**Counts:** 0 BLOCKER · 2 HIGH · 5 MEDIUM · 1 LOW · **8 findings total.**

## Supersession grep audit (J1)

Method: `grep -rnE <term> LSQv2_*.md` over all 15 files (4008 lines), then a second pass filtering out lines whose hit sits in a supersession/strike context (`supersed|deleted|retire|struck|tombstone|closed|do not re-introduce|former|~~|no longer|replaced|obsolet|DEAD|moot|phantom|dead`).
Classification: `live` = a normative use (finding) · `sup` = supersession/strike/tombstone note (ok) · `diff` = different, still-valid referent (named) · `frozen` = a frozen v1 port-argument name that must stay.

### J1.1 — the UnalignQueue deletion (ADR §15 R4)

| Retired term | Hits | Classification | File:line |
|---|---|---|---|
| `UnalignQueue` | 85 across 10 files | **sup** — every hit is a supersession note, a strike note, a `[g-6]`/`[g-12]` tombstone, or a "DELETED — do not re-introduce" exclusion | StoreUnit 9/19/47/102/113/114/115/168/171/172/217/239/252/269/293; PSQ 9/19/85/104/106/167/243/270/274/290/316; Block 56/105/135/413/546/562/623/661/683/686/704; RAR 17/174; RAW 194; Testbench 20/23/80/112; VSQ 242; parent 66/226/250; LoadUnit 21/179/287 |
| `unalign_queue` (snake_case) | 0 | — | — |
| `Unalign` (bare, without `Queue`) | 0 | — | — |
| `unaligned` | 29 | **diff** — the live referent is the *RVV architectural* condition (`addr_misaligned`, "vector unaligned raises at s0", `test_alignment_classes`), plus "in-line misaligned"; never the retired structure | MergeBuffer 24/171; LoadUnit 17/38/122/126/155/189/252/265/281; Testbench 67/98; Block 9/32/87/105/545/661; StoreUnit 9/217; PSQ 19/243; RAR 116 |
| `uq` (bare identifier) | 0 identifier uses | **sup** — occurs only in the literal compound `uq_pending` and as struck rows `~~\`uq\`~~` | StoreUnit 92/102/172; PSQ 243; Block 56/686 |
| `uq_pending` | 14 | **sup** | PSQ 104 ("**The former `uq_pending` state is DELETED**"), PSQ 106 (`~~uq_pending~~`), PSQ 243 ("no `uq` record, no `uq_pending`"); Block 56/661; parent 66/226; Testbench 23/107/112; PSQ 9/19/274/290 |
| `xhold` | 33 | **sup** — struck field row + DELETED + strike lists; the one live-sounding hit is explicitly labelled a deleted *store-side* structure | StoreUnit 92/102/103/114/172/217/239/252/267 (§2: "**DELETED (ADR §15 R4)**"); Block 56/661/686/704; PSQ 9/19/243; parent 66/226; Testbench 23/80/107/112; **LoadUnit 179** (see below) |

**The `LoadUnit:179` judgement (made, not a finding).** LoadUnit §3.6 #2 reads: "the UnalignQueue / high-side `is_frag1` translate pass / `xhold` pending half are **deleted** with it". The sentence's subject is the store side; the paragraph's own live claim is the opposite pole — "**This is a LOAD-side pipeline half, not an entry**". ADR §15 R4's load-side rule names exactly this ("keeps its existing behavior … the load-side two-pass logic remains a pipeline splice, not an entry"), so the naming is anticipated, not stale. **Not a finding.** LoadUnit:47/:124/:179-181's live `frag1`/`high side` uses are likewise the retained *load-side* splice.

### J1.2 — the single-address / two-fragment deletion (ADR 0043 §7 + §15 R4)

| Retired term | Hits | Classification | File:line |
|---|---|---|---|
| `paddr2` | 10 | **sup** | PSQ 19 ("**superseded**"), PSQ 85, PSQ 106 (`~~cross`/`paddr2`/`memory_type2`~~`), PSQ 243; StoreUnit 168 ("supersedes ADR 0005's in-entry `paddr2`"), 217; Block 56/306/661 |
| `memory_type2` | 10 | **sup** | PSQ 19/106/270; StoreUnit 171/217; Block 56/306/661/686 |
| `cross` (the struck sibling field) | — | **sup** | PSQ 106 strike row only |
| `reg_offset` | 7 | **sup** — "retired by construction" ×4 + the VectorLSQ §7 struck list | MB 21/56/65; Block 338; VectorLSQ 182 |
| `set_can_wb_range` | 1 (as a substring of `set_can_wb`) | **diff** — the live port is `set_can_wb(tid, vsq_id)`; the `_range` form is gone | PSQ 43 |
| `mark_range_committed` | 6 | **sup** | VLQ 35 (`~~mark_range_committed~~ … **SUPERSEDED**`), VLQ 196 ("the port-name migration … has **landed**"), parent 59 ("the per-flow `mark_range_committed(start, num)` is superseded"), MB 180, Block 661 |
| `range_echo` | 1 | **sup** — inside the MB §7 struck list | MB 180 |
| `lsqIdxStart` / `lsqIdxEnd` | 4 + 4 | **sup** | Block 61 ("`lsqIdxStart`/`lsqIdxEnd` retired"), Block 341, VectorLSQ 182, Testbench 68 ("The `lsqIdxEnd − lsqIdxStart ≠ numLsElem` case is re-…") |
| `flow_map` / `phys_enq_ptr` | 2 / 5 | **sup** | VectorLSQ 113 ("superseded — the prior loop and its `sq_phys_idx = phys_start + flow_idx` arithmetic are retired with the `flow_map`"), VectorLSQ 182; VSQ 87/206/226/228; Block 661 |
| `reqNum` | 8 | **sup** — struck row + "no `reqNum` skew, A-4 dissolves" | Block 60 (`~~reqNum~~` **SUPERSEDED**), 79/623/661; VSQ 226; RAW 24; parent 18/250 |

### J1.3 — vector-coalescing / per-flow deletion

| Retired term | Hits | Classification | File:line |
|---|---|---|---|
| `numLsElem` | 6 | **sup** ×5 + **one sanctioned definition-by-repurposing** | Block 11 (`~~per-flow vector allocation (`numLsElem = flowNum`)~~`), Block 19 (struck new-ADR bullet), Block **37** — "XS's `numLsElem` repurposed" (**the OK case the brief names**), Block 661; Testbench 68; VectorLSQ 182. **No use as an allocated/reserved count survives.** |
| `vec_inactive` | 9 | **sup** — the born-`vec_inactive` PSQ convention is DELETED | PSQ 171 ("~~**vec_inactive**~~ no-op-pop classes are **DELETED**"), PSQ 106/260; Block 63/661; VectorLSQ 16/102 ("supersedes the prior born-`vec_inactive` rule")/182; MB 76 |
| `vec_active` | 1 (substring of `mask-active`) | **diff** — MB 76's hit is **`mask-active`** ("`mask[e]` = 1 ⟺ element `e` is mask-active"). The bare token `vec_active` does not occur | MB 76 |
| `st_data_ready_vec` | 29 | **sup** — RETIRED (Q38) everywhere, pinned by test rows and two dedicated near-miss notes | LoadUnit 89/142/268/281; LRQ 26/53/129/131/206/248; StoreUnit 145; StoreSet 123; parent 159/241; PSQ 210/264/274; Block 386/582/661 |
| `st_data_ready_ptr` | 2 (as near-miss notes) | **sup** | LRQ 53 ("`st_data_ready_ptr`/`st_data_ready_vec` were a *per-entry vector* … (RETIRED, Q38)"); Block 386 ("`data_ready` is **not** … `st_data_ready_ptr`") |
| `old_vd_write` | 4 | **sup** | MB 20/47/180; VectorLSQ 182 |
| `has_old_vd` | 2 | **sup** — MB 70 "generalizes `has_old_vd`"; MB 180 struck list | MB 70/180 |
| `ByteMaskW` | 7 | **sup** | Block 154 (`~~ByteMaskW~~` **SUPERSEDED**), 661; LQSupport 59, 146 ("the assertion is that `ByteMaskW` has no …"), 150 |
| `SsIdxW` | 1 (the hit is `SSID`) | **diff** | Block 128 |
| `hasException` (camelCase) | 2 | **sup** — Block 681 is a self-declaring completeness note (see "clean" list) | Block 681; LRQ 206 (uses `has_exception`) |
| `is_fence_store` | 1 | **frozen** — the frozen `insert_store` port argument; must stay | Block 265 |
| `tlb_miss` | 9 | **sup** — the RAW payload field is struck (ADR §14 G-1(iii)) | RAW 21/44/113/153/185 |
| `promoted(` (predicate) | 0 literal; 17 hits of the word `promoted` | **sup** at LRQ 237/Block 700 (`promoted(...)` deleted) + **`live` as prose at LRQ:133 — XC-6** | LRQ 133/215/237; Block 700 |
| `rar_reg` | 38 | **sup** — DELETED (ADR §17 `g-L13`); RAR is the normative home | RAR 21/72/100/157/177/183; LRQ 29/92/230/241/250; parent 274; VSQ 260; PSQ 310 |
| `sc_released` / `non_spec_release` | 22 / 20 | **sup** — FULLY RETIRED (ADR §17 `g-11`); VSQ is the statement's home | VSQ 9/168/261/276; PSQ 9/106/272/307/319; StoreUnit 9/248/281; LRQ 244; parent 139/250/257 |
| `possible_load_violation` | 6 | **sup** — v1 blanket re-exec retired | RAW 169; RAR 166/168; Block 10/298; LoadUnit 280 |
| `flowNum` **as a runtime count** | 11 | **diff — all 11 are the static function** `flowNum(vecMode, VLEN, EEW, nf)` (I15). No runtime-count use survives | VSQ 21/78; Block 11/19/37/77/344; VectorLSQ 18/75/99/166 |

### J1.4 — the `sq_phys_idx` / `uop_id` key-space sweep (J4.1, reported here because it is a grep sweep)

| Pattern | Hits | Classification | File:line |
|---|---|---|---|
| `sq_phys_idx` used for a **PSQ/ORB entry id** | **0** | **clean** — every use is the VSQ id | Block 0-row 46 ("**The VSQ id** — one key space only (H6/C1-8)"), 36/292/376/577/669; LoadUnit 23/61/84/206/269; StoreUnit 57; StoreSet 17; parent 74/75/131/186-190; VSQ 249/271; PSQ 33/40/294 |
| `uop_id` used for the **architectural pair** | **0** | **clean** — Block §0:41 is the ONE definition; Block 668/678 are the struck-list rows | Block 41/346/360/362/554/579/648/668/678; MB 98/170/191/192; VSQ 36/58/77/96; VectorLSQ 28/46/70/101/106/113/170/174/188; StoreUnit 98/166/237; parent 74/75/81/192; LoadUnit 107; Testbench 61/64 |
| `ps_idx` / `orb_idx` used as an age | **0** | **clean** | Block 123 ("the PSQ **entry** id (`ps_idx`) — a physical cflow entry, never an age"); PSQ §1:19 (the `ps_idx`/`orb_idx` return discriminator) |
| `sq_snap` = a VSQ id, pre-own-reserve | consistent | **clean** | Block 79; parent §3.7:74 ("**sampled BEFORE this instruction's own SQ/LQ halves reserve**"); LRQ 206; VSQ 249/271 |

### J1.5 — the one residual: live status vocabulary on ruled flags

Not a grep-a-retired-noun sweep but the same class of hazard, and the sweep found it four times: **XC-2** (VSQ `g-10` STILL OPEN), **XC-3** (Block's gap-register census lists `g-9`/`g-10` open, `g-13` "now ruled"), **XC-4** (PSQ + VSQ `g-7` "not ruled by ADR §16/§17"), **XC-5** (VSQ `g-14` STILL OPEN vs two CLOSED siblings). All four are cases where §18/§19 ruled an item after the file's "not ruled by §16/§17" note was written, and the note was never revisited — the mirror image of the "record layer overstates" hazard.

## Frontier-count sweep (J4.3)

The VSQ-id frontiers went **three → four** (ADR §14 G-3) **→ five** (ADR §16 `g-L11`). Every count word and enumeration, judged semantically:

| Site | Says | Consistent? |
|---|---|---|
| Block §0:48, §0 I17:79, §3.6:378, §7:582, §7 `g-21`:556, §8 `g-L11`:638 | **five**, enumerated with `data_ready` | yes |
| Block §3.6:379 | per-frontier **consumer** split, all five named | yes |
| Block §3.6:380 | "`data_ready` — **the fifth frontier** (ADR §16 `g-L11`), stated in full here because this is its publication home" | yes |
| parent §3.4:145 | "**The frontier count is FIVE** … a reader who finds 'four' anywhere in the set has a stale copy" | **its own instruction is falsified by PSQ 203/52 → XC-8** |
| parent §1.2a:38, §3.4 rows 152/153 | five, enumerated | yes |
| VSQ §0:19, §8:230, §8:239, §8:262, §8:277 | "**FIVE** pointers — four per ADR §14 G-3, the fifth per ADR §16 `g-L11`" | yes (the "four" here is the historical sub-set, explicitly labelled) |
| LRQ §0:25, §1.2:53, §3.2:129, §3.8/§8:239/248 | five; `C_FF` keys on `data_ready_frontier`, `drain` disjunct dropped | yes |
| PSQ §3.8:203 | "The **four** ordering frontiers …" — **then** "A fifth sibling, ADR §16 `g-L11`'s `data_ready`, is the same pattern … this section's four are the ones this structure's *residency, drain, check-complete* facts drive." | **self-consistent — the brief's named false positive; NOT a finding** |
| PSQ §1.2:52 | "the **four** VSQ-id prefix pointers (`st_addr_ready`, `drain`, `visibility`, **`retire_ready`**; §3.8)" then "A fifth sibling fold (cross-ref, ADR §16 `g-L11`)" | self-consistent; the unqualified count is the XC-8 residual |
| PSQ §3.8:207/:208/:210 | `retire_ready` = "the **fourth** pointer"; `visibility`; "**Both ordering frontiers hold at stale/Nacked entries**" | yes — "both" scopes to the two the R4/TLBI rule touches |
| PSQ §8:286/:291/:300/:308, Testbench §5:100, RAW §8:186, Block §8:696 | "the **fourth** VSQ-id prefix pointer `retire_ready`" | yes — the ordinal is historical and each says so |
| PSQ §8:328 / VSQ §8:281 | "the **three old frontiers**", struck-through, marked **FALSE at HEAD** | yes (struck) |
| **No** site claims "three frontiers" as live | — | — |

## Shared-number tabulation (J4.2)

| Quantity | Value asserted | Where | Agreement |
|---|---|---|---|
| banks | `VLENB` (16/32/64 @ VLEN 128/256/512) | Block §0:33; PSQ §0:15; MB:48; Testbench:20/79 | unanimous |
| `bankaddr` width | `log2(64/VLENB)` = 2/1/0 | Block §2:151; PSQ §0:15 | unanimous (MB/LoadUnit/StoreUnit/VectorLSQ/PSQ §2 cite `BankAddrW` without re-deriving) |
| beats per cflow | 1 | Block:306; PSQ §3.5:165; Testbench:79; MB:48 | unanimous |
| `PSQCredits` | `PSQSize + ORBSize`; init of `free_credits`; ≥ `MaxFlowNum` | Block §0:39/§2.2:167/§2.4:219/§2.6:226 | unanimous; ~55 hits, all consistent, single-owner (PSQ `free_credits`) |
| `PSQSize` | 4·`MaxFlowNum`; 64 parity / 16 scaled | Block §2.2:183/§2.4:219; PSQ §0:27 | unanimous |
| `ORBSize` | `PSQSize/4`; 16 parity / 4 scaled | Block §2.2:166/§2.2:184/§2.4:219/§2.6:230/:567; PSQ §0:27; parent §8:259 | formula unanimous — **the reason clause contradicts it at two sites → XC-1** |
| `NSQSize` | `MaxFlowNum` = 16, does not scale down | Block §2.2:168/§2.4:219/§2.6:230; parent §3.6:178/§8:256 | unanimous |
| `VecUopEntries` | `uopNum_max` = 8 | Block §2.2:171/§2.2:189/§2.6:230 | unanimous |
| `VStdEntries` | `uopNum_max` = 8 | Block §2.2:170/§2.2:189 | unanimous |
| `MergeBufferSize` | ≥ 8 (`uopNum_max`); 16 parity / 8 scaled | Block §2.2:169/§2.2:188/§2.6:229; MB §8:227 | unanimous |
| `LRQSize` | ≥ `MaxFlowNum`; 120 parity / 24 scaled; **independent knob** | Block §2.2:162/§2.6:230; VLQ:17/:20 | unanimous; the `== VLQSize` tie is dead everywhere |
| `K` | `DcacheWritePorts` = 1 beat in flight per VSQ entry | Block §2.3:205/§3.4:495; PSQ §3.5:159; parent W10:65; Testbench:77 | unanimous |
| `DTLBPorts` | **7** = `LoadPorts(3) + storeAddrPorts(2) + VStoreAddrPorts(1) + 1` | Block §2.3:206/§2.6:240; StoreUnit :66/:177/:205/:217/:280/:295; parent :79/:85/:250/:265/:275 | unanimous — **zero stale `5` or `6`** |
| `FlowIssueRate` | 1 cflow/cycle **per pipeline** | Block §2.3:212; LRQ:40/236/240/252; LoadUnit:117/189/302; LQSupport:33/150/154; parent:60/250/272; PSQ:9; VSQ:9/259; VectorLSQ:22 | unanimous |
| `LFSTEntries` | 64 = `2^SSID`, `SSID` = 6 | Block §2.2:173/§2.6:231/:568; StoreSet:30/:66/:146 | unanimous |
| `SSITEntries` / `strictResetPeriod` / `StoreSetClearThreshold` | 1024 / 8192 / 250000 | Block §2.2:172-175; StoreSet:24/:146 | unanimous |
| scalar store `nsLsElem` | **2** | Block §0 `Flow`:32/`nsLsElem`:37/:491/:563; VSQ §2:78/:242; parent §3.1:109 | unanimous |
| scalar load `nsLsElem` | **1** | Block :37/:87 | unanimous |
| `MaxThreads` | 1 ("parameterized with the value stated") | Block §2.1:131/§8:634 | unanimous |
| `MaxFlowNum` | `VLEN/8` = 16/32/64 | Block §2.2:182/§2.6:232; parent §3.6:178 | unanimous |
| `VLQSize` / `VSQSize` | 120 / 128 parity; 24 / 32 scaled | Block §2.2:159/161/§2.4:219; VLQ:17; VSQ:23/129/150 | unanimous |

## J5-partial: MergeBuffer positive-claim judgment

Folded into **XC-7**. Verdict in short: the words "the OPEN …" in MB §7 rows 209–213 are **a stale-open wording defect, not a false claim** — the same row rules the item, the table preamble says the file is "the mechanism home for all five", and §8's opening sentence concedes the flags "are all RULED". The defect is not harmless: §7's row labels and §8's header are exactly the text a skimming reader sees, so five ruled items read as five architect questions. §8's header ("Open Items (flagged — ADR-silent)") is **no longer accurate** — its parenthetical is falsified by §16/§17, the two ADR sections that ruled `g-V6`…`g-V10`; only items 6–8 (the `seqnum` upstream leg, the `g-5` tombstone, and the `alloc_slot`/`mb_free_count` confirmation) are legitimately still live, and none is an architect question.

## Items checked and found clean

- **`hasException` completeness note (Block 681) is TRUE under the strict reading, but its arithmetic is uncheckable-as-written.** `hasException` (camelCase) occurs in exactly one file — Block:681, twice, both in the declaring note itself — and every other file uses `has_exception` only. But the note's corpus counts do **not** reproduce: it says "PSQ 22, StoreUnit 10, VSQ 5, RAW 3, **parent 2**, and this file 9 times elsewhere". Measured: PSQ 22 ✓, StoreUnit 10 ✓, VSQ 5 ✓, RAW 3 ✓, Block 14 (2 self + 12 elsewhere, not 9) ✗, **parent 5 not 2** ✗. The note's *claim* ("the set's only occurrence of that camel-case spelling") is nonetheless correct — parent's 2 is `has_exception` the spelling at §1.2:80/§1.3:123, which its own `grep` counted, while its per-file token count is 5. **EDITORIAL-grade; reported here rather than as a finding row** (it is a count typo inside a metanote with a true conclusion; the fix belongs to whoever next touches Block §8).
- **`st_addr_ready_ptr`** — 8 hits total, all inside strike notes or the retirement test rows: StoreSet §3.5:123 (names it to strike it), §6:166 (asserts it is retired), §7:182, and Block §7(d):582. Consistent with Block's restated sweep (d) ("no *third spelling* in normative text"). No live use.
- **`LRQSize == VLQSize`** — dead: Block §2.2:163 ("the tie is superseded — I12"), §2.6:241 (`~~LRQSize == VLQSize~~ **SUPERSEDED**`), VLQ §0:20 (struck old-form I12), Block §8:661. No `LQ == VLQ` spelling anywhere.
- **`is_fence_store`** — correct as-is: the frozen `insert_store` argument at Block §3.1:265 only; the dual-class encoding it belonged to is struck at PSQ §0:25 ("a FENCE and a CBO are never the same VSQ entry (dual-class encoding deleted)").
- **`mark_range_committed` — the two files that previously disagreed now agree**: VLQ §8:196 ("the port-name migration … has **landed** in the parent W5 row") matches parent W5:59 (`mark_committed(lq_idx)` scalar / per-uop vector mark). This is the prior review's stale-note finding, actually fixed.
- **`numLsElem` definition-by-repurposing** — Block §0 `nsLsElem`:37 ("XS's `numLsElem` repurposed") is the sanctioned form the brief names; no allocated-count use survives.
- **`possible_load_violation`** — Block §1:10 lists it among "Superseded by this spec" and Block §7:298 says the `snoop_inv` call surface is kept while its semantics are replaced — correctly framed, not a live use.
- **The `-1`/`+1` parameter spellings** — `uopNum_max` = 8 is asserted once (Block §2.1:148) and cited 27 times without a competing literal; `MaxFlowNum = VLEN/8` likewise; no file re-derives a width locally (Block §2's "one width home" discipline holds for `BankAddrW`, `PsIdxW`, `OrbIdxW`, `NsLsElemW`, `BytePresentW = 64`, `ReqTagW`).
- **`free_credits` single-owner** — 30 hits, one storage site (PSQ §2:76), the parent's `state_psq_credits` tombstoned (parent §2:95), every other mention a read or a call. Consistent.
- **`promoted` elsewhere** — the English verb "promotes"/"promotion" at LRQ:215, LRQ:133's wake cell, parent:153, Block:700 is correct usage describing ORB→PSQ promotion, a live mechanism; only the predicate-noun in LRQ:133's Condition cell is stale (XC-6).

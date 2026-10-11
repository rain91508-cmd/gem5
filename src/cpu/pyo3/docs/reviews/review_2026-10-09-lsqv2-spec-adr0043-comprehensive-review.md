# LSQv2 spec set — comprehensive review against ADR 0043 and the related plan-sets (2026-10-09)

Reviewed state: branch `pycpu`, HEAD `720fef444f` (`tools(diag): harden homes_dependent_census`, after
`1d3c55aaca` "correct the record, apply the five-review fix pass, grill G-20..G-22").
Inputs: the 15 `docs/block_spec_cl/LSQv2_*.md` specs (4,360 lines), ADR 0043 (§1–§20, 45 rulings in §20),
four LSQ plan-sets, `o3_execute/CONTEXT.md`, and the external owner specs the set depends on.
Method: 18 Phase-1 reviewers (6 spec-group, 4 ADR-coverage, 1 plans, 5 cross-cut, 1 adversarial-coherence,
1 clarity) → 13 adversarial verifiers, each one problem. **Review only: no spec, ADR, CONTEXT, plan or code was
edited.** Sub-reports: `docs/reviews/lsqv2-full-review-2026-10-09/` (A1–A18, V1–V13, `00-BRIEF.md`,
`00-INDEX.md`). The tree stayed identical under a concurrent HEAD move to `c10b5a2f`:
`git diff 720fef444f HEAD -- block_spec_cl/` is empty, so every line citation here is still live.

## 1. Verdict

**Faithfulness at the sites ADR 0043 *names* is now high. Faithfulness at the sites that must *consume* the
ruling is the failure, and it is structural — the ADR's per-ruling `Homes:` checklist cannot verify it, and
the three gates built on it certify a pass they are blind to.** **Consistency and coherence are not at an
implementable standard.**

Of **34 blocker-class claims raised, 18 survived adversarial verification**; 16 were downgraded or refuted —
including the one that would have re-opened the FENCE wedge, which is genuinely **closed** at HEAD (§6). Six
**MAJOR-or-worse defects were found by verification that no Phase-1 reviewer had seen**, and one reviewer's
supporting quotation turned out to be spec text presented as an ADR quote.

Bottom line: **the set is not implementation-ready.** This session confirmed **18 blockers**; adversarial
reconciliation with the parallel 2026-10-09 review (§13) adds **2 more it confirmed and this session missed**,
so the merged set is **20**. Of the 20, **8 are pure application gaps** (the ruling exists; the text was never
carried to the site — fixable by editing to the ADR), **2 are undefined-lifecycle gaps** the ADR never ruled but
clearly must, and **10 are design decisions the set cannot answer internally** — they belong to the architect
(§9's grill queue).

| Question asked | Answer |
|---|---|
| Are all ADR 0043 design changes updated to the spec? | Mostly at the named home, **no** at the dependents: 6 verified rulings are applied where named and contradicted where consumed. |
| Are the related plan-sets reflected? | Architecture yes (A13: every standing plan ruling traces to a verifiable site), **record layer no**: three of four plans still issue live instructions that ADR §11–§20 overturned, incl. an `I1`/`I4` id collision with opposite laws. |
| Consistent? | No — the 72-row seam matrix measures **31 agree / 13 partial / 13 mismatch / 6 contradicted / 9 missing-row-or-orphan**; set-wide invariant I5 exists in three registers. |
| Clear? | Force discipline is good, **9 rules are readable two ways with an observable difference**, one of which (`RAR:110`) the spec itself declares unreconciled *and* forbids choosing. |
| Self-contained? | Internally close (2,337 alias-qualified citations → 1 failure) but **8 verified obligations have no honoured owner outside the 15 files**, and the composition layer routes a reader to **v1**. |
| Logically coherent? | No — **12 verified mechanism defects**, and two of ADR 0043's own liveness arguments are unsound as arguments (§7). |

## 2. The confirmed blocker set (adversarially verified at HEAD)

B1–B18 came from this session's 18 reviewers and 12 verifiers; **B19–B20 came from the parallel review and were
confirmed by V13 after this session had missed them** (§13).

| # | Defect | Site(s) | Verified by | Class |
|---|---|---|---|---|
| B1 | §20 **M4**'s ruled 8-field tuple is on **0 of 7** load declarations; `field_idx`/`chunk_idx` occur in only 4 files. A SEGMENT **load** address is uncomputable (`VecLSQ:126` consumes `field_idx`, no carrier, `uop_idx` route textually barred). `Block:377` presents the ruled item as "reported, not settled" on a false ADR premise ("which M4's own tuple does not enumerate" — it does). | `Block:374/377`, `VecLSQ:118/126`, `LoadUnit:59`, `ReadOperand:87-92`, `Parent:55` | V1 (A6 F-03, A10 F-01, A12 F-01, A14 F-05, A15 F-07) | application gap |
| B2 | §20 **G-1**'s three-term cancel return is correct at `PSQ §3.0/§3.7`, but the **superseded two-branch text stands at six sites**: `Parent:137/258/281`, `Block:662`, `VSQ:47/149` (last three missed by Phase 1). Stranded credit `psLsElem − k` = **1** (cross-line scalar, any tier) to **15 of 20** = 75 % of `MinimalLsqV2Config`'s pool (max vector). `Parent:258` pins the two-branch form as a test, `PSQ:311` pins conservation — both gates cannot pass one build. | as above | V2 (A6 F-01, A11 F-01/F-05, A1 F-02) | application gap |
| B3 | **G-1's latch has no lifecycle.** `sta_nsLsElem`/`nsLsElem_resv` clear at "the uop's free/dealloc" — an edge `PSQ:59/214` shows the PSQ **fires, never receives**; `psLsElem_latched` has no clear at all; `PSQ:79`'s claim "re-latched at next admission §3.0" is false. Mis-return fires after a **drained** or **vacuously-retired (`vl=0`)** occupant: a recycled-id pre-STA cancel returns 0 (whole reservation stranded) or stale `psL−0` (over-return 16 > 2). | `PSQ:71/77/79/140/242`, `Parent:137` | V2 (A14 F-03, corrected) | needs ratification `[gap]` |
| B4 | **VSQ-id recycle residue.** `VSQ:97`'s carve writes exactly five fields; free (`VSQ:110`) and cancel (`VSQ:147`) clear only `allocated`. Exhaustive grep finds **zero clearers** for `executed`, `barrier_processed`, `fault`, `link_head`. Walk: id 7 store A → FENCE B ⇒ B is born `executed=1`, its conjuncts are vacuous for a placeholder, so **B retires un-processed**. The spec's own §6 demands the opposite (`VSQ:248` "assert the field is empty at allocation"). Same class: `data_only` (`PSQ:134`) has **no setter and no clearer**, yet `PSQ:225`'s `eligible` reads it. | `VSQ:79/81/82/97/106/110/135/147/248/251`, `PSQ:134/150/225/242` | V4 (A2 F-02, A14 F-02) | application gap + `[gap]` |
| B5 | **§20 G-18's liveness gate is the wrong operand.** It reads a per-slot `allocated` bit at all five sites (`VSQ:59/164`, `LRQ:142`, `StoreSet:87`, `RAR:104`, `Block:582`); for a dead reference at distance *d*, the slot is necessarily re-occupied once *d* ≥ 128, so the bit reads **1** — and *d* ≥ 256 is exactly the inversion band the gate was ruled for. The sound operand already exists (window membership `dealloc ≤ ref < enq`, `VSQ:162`) but is neither adopted as the gate nor exported. | as above | V4 (A17 F-06, A5 F-09 partial) | application gap |
| B6 | **ORB straddling-head deadlock.** The invariant guarantees only the *single oldest cflow* is PSQ-resident (`PSQ:21/225`); the retire gate consumes *∀ cflows of the oldest uop* (`PSQ:184`); `Block:553` itself parks an already-eligible head cflow in the ORB. PSQ 16/16 + ORB 4/4 + `free_credits=0`: no drain pop (head holds `retire_ready`), no swap (needs a new issue **and** an `orb_free_list` slot) ⇒ **absorbing**. ADR:140's defence ("credits admit up to `PSQSize` before any park") is false — init is `PSQSize+ORBSize` and the park trigger is "no free PSQ slot". | `PSQ:21/146/184/225`, `Block:553`, `ADR:140` | V5 (A17 F-01, new) | `[gap]` |
| B7 | **§20's NSQ head-priority is not a priority.** `Parent:193`'s head term and `Parent:195`'s promotion gate are the **same expression on the same combinational `free_credits` read**, so it reserves nothing. At minimal config (free 20, `head.nsLsElem=16`), one 16-credit arrival takes 20→4 and starves the parked head forever — the parked head *is* the drain blocker (`Block:45/67`). "Bounded by the drain rate, not by arrivals" is circular. Parity needs only `16 ≤ free < 32`. | `Parent:193/195/112/239`, `Block:52/64` | V5 (A17 F-02, new) | `[gap]` |
| B8 | **MergeBuffer slot recycle.** No clear anywhere of `elem_valid` / `data_bytes` / `has_exec_context` / `mask` / `old_vd` / `fault_*` / `done` at free or `alloc_slot`. A re-allocated slot satisfies the completion condition on its predecessor's bits (`MB:90`), and a stale all-zero `mask` + stale `has_exec_context` fires the **vacuous** completion at the alloc edge (`MB:71`). Compounding: the element index space is declared uop-local (`MB:69`) but used instruction-global (`MB:77/90/110`) — out of range at LMUL>1. | `MB:69/71/77/90/96/110` | V5 (A3 F-02 confirmed, A3 F-01 downgraded to MAJOR) | application gap |
| B9 | **The load-side TLBI discriminator is vacuous.** `DTLBProbeCL:88`: "only the epoch separates them" — and the epoch is pinned by the very request it must separate (`Parent:99`, `DTLBProbeCL:155/192`: the level advances only when no `translate_req` is unanswered). `LRQ:44` latches `stale_epoch :=` the current level, `LoadUnit:213` stamps the re-issue with that same level ⇒ `E vs E` matches ⇒ a **pre-invalidation PA is consumed**, `stale` cleared (`LRQ:164(iii)`), `tlbi_sync_comp` asserted (`Parent:71`). `Block:586` demands refusal "even though the level never moved" — unconstructible. | `LRQ:44/164`, `LoadUnit:213`, `DTLBProbeCL:88/155/192`, `Parent:71/99` | V6 (A17 F-03, new) | `[gap]` |
| B10 | **DTLB request-tag collision.** Layout `[is_sq:1][is_frag1:1][idx:7]` (`DTLBProbeCL:18/20`). Load: a bank-conflict split inside one line ⇒ both requests **tag = 5** (`LoadUnit:117`). Store: `is_frag1`/`line_idx` is only 0/1 (`StoreUnit:66`, `PSQ:122`) ⇒ the **third line of a scalar cross-line pair collides**. `state_in_flight[tag]`/`state_pending_pa[tag]` keep one row ⇒ overwrite ⇒ `:128`'s echo attributes both responses to one requester. `:190`'s own test cannot catch it (it demands an "identical tag differing only in `is_frag1`" — self-contradictory). | `DTLBProbeCL:18/20/97/98/107/126/128/190` | V6 (A15 F-01) | `[gap]` |
| B11 | **D-Cache beat attribution.** `LoadDCacheResp(idx, is_frag1, data, fault)` (`Block:292`) + "responses route by tag" (`LoadUnit:21`) + park/complete on tag-match (`:159/160`): the two same-line cflows are both **(5,0)**, the request carries no cflow id (`Block:296`), the MergeBuffer filter is per-uop (`MB:83`) ⇒ the wrong beat lands under correct element keys, **silently**. `LRQ:93` concedes the key cannot separate them. | `LoadUnit:117/124/151/159/160`, `Block:292/296` | V6 (A4 F-01) | `[gap]` (attribution) |
| B12 | **RAW permanent missed-violation window.** `RAW:151` accepts "writeback at N (same cycle as register) → no detection". `RAW:133`: P0 latches before `register` in the same pass; `RAW:81`: the key is visible only at N+2 while the load completes at N+1; `StoreUnit:36` fires `write_addr` and the RAW check in one cycle. The only closer (`row-6b` park) was **struck** (`LoadUnit:161`, `Block:517`). `RAW:140`'s "the CAM catches it" is the falsified premise ⇒ the load completes on stale data. | `RAW:81/133/140/151`, `StoreUnit:36` | V9 (A5 F-03) | `[gap]` (closer) |
| B13 | **`RAR:110` is unimplementable as written.** The file records its own per-cycle bound as an unreconciled contradiction (`LoadPorts`=3 queries vs one `RARSize` scan) **and** states "a reader must not silently pick one side"; no staging array exists; `RAR:194`'s register line reads "None.". ADR §20 rules nothing here (searched 219–300). | `RAR:110/194` | V9 (A5 F-02, A18 F-01) | one ruling closes it `[gap]` |
| B14 | **`boundary_pos` has no producer.** `VLQ:107` assigns the expansion to the parent, but `VLQ:62` carries no `uop_idx`, `Parent:81` bars the only candidate lookup ("not a read surface", "no VLQ export"), and `Block:289`/`TBInject:104` supply it in **ROB-position space** while `Block:517` calls `retire_pos` advisory and never gives its space (`VLQ:116`'s hard raise then fires on a legal load+5-ALU stream: `4 < 1`). Non-load boundaries have no VLQ entry at all. | `VLQ:62/107/116`, `Parent:81/211`, `Block:289/517` | V9 (A5 F-01, A14 F-12) | `[gap]` |
| B15 | **The load age-key width is unsound at every configuration** — and this is the set's only *width* failure (the store side is sound). `LQIdxW = IdxW(120) = 7` ⇒ modulus 128, safe distance 64 < the legal live window `VLQSize` = 120; worse at tiers (`Block:198`: `IdxW(480)`=9 ⇒ 256 < 480). Three mutually exclusive moduli are declared for one space: `Block:58` "own declared width", `RAR:73`/`VSQ:172` `2·VLQSize` (=240, not a power of two, so **no width implements it**), `VLQ:27/68` "monotone extended, never wrapped" (7 bits cannot hold it). Live-pair counterexample: `is_before(0,119)` = false on two live loads. `StoreSet` writes keys at `VsIdxW` but compares at `VSQIdW` (`:30`) — same 64-vs-128 failure. | `Block:58/121/129/198`, `RAR:73`, `VLQ:27/68`, `VSQ:172`, `StoreSet:30` | V9 + V10 **independently** (A5 F-04, A18 F-06) | `[gap]` |
| B16 | **A vector trap writes memory past `vstart`.** The `fault` leg sets `executed` (`VSQ:40/82/194`); the head walk must pass a faulting store ("retire, not stall", `VSQ:135`); `set_can_wb` marks **every** linked cflow "regardless of `has_exception`" (`PSQ:181`); drain is per-cflow, so non-faulting siblings above the fault element issue `dcache_store_pa_req` (`PSQ:204`) while only the faulting cflow no-ops (`PSQ:208`). Both cancels are strictly-younger (`VSQ:147`, `PSQ:242`) so **R3 cannot reach them**. Deciding conflict: ADR §8:82 "≥ `vstart` not written" vs `PSQ:181+204`. The no-retire alternative **wedges** the entry (neither free trigger fires) — both readings unsound. | `VSQ:135/137/138/147`, `PSQ:181/204/208`, `ADR:82` | V7 (A17 F-04, new) | `[gap]` |

| B17 | **Bundle credit over-draft.** `VSQ:96` tests credit **per store req** against one combinational read of the committed `free_credits` while `vsq_free` is tested against the bundle sum, and `Block:64`/`Parent:112`/`PSQ:140` each state "no within-bundle subtraction window". Reset-edge bundle {16,2,2,2} ⇒ **22 > 20**; worst legal 4×16 at `MaxFlowNum`=16 ⇒ over-draft **48** = 2.4× the tier's whole `PSQCredits`, tripping `PSQ:140`'s `free_credits ≥ 0` and `PSQ:39`'s hard raise. `psLsElem ≤ nsLsElem` (`ADR:115`) and `PSQCredits ≥ MaxFlowNum` (`Block:240`) are per-uop and cannot bound a bundle sum. **But `ADR:316` lists "within-bundle admission subtraction (A-6's fix)" as a Rejected alternative** — so the specs are *faithful* and only an ADR change can close this. | `VSQ:96`, `PSQ:39/140`, `Block:64/240`, `Parent:112/114`, `ADR:115/316` | V3 (A8 F-01, A17 re-derived 22>20) | `[gap]` |
| B18 | **§20 G-5's dispatch echo has no address producer.** The echo edge does exist (`Block:301` `iq_dispatch_echo`, `Parent:54` W1, `IQ:423-427` — so `Block:385`'s "wired nowhere" is itself stale prose), but its **address half has no producer**: `insert_*` (`Block:280-281`) and `VecLSQUop` carry neither `cluster_id` nor `iq_local_id`, grep = 0 in Dispatch and IEWControl, and G-5(ii) adds the pair only at issue (`Block:273`) — after the write edge. | `Block:273/280/281/301/385`, `Parent:54`, `IQ:423-427` | V11 (A15 F-03, partly refuted then relocated) | `[gap]` |
| B19 | **`kill_real_complete` has no consumer and its payload cannot form the message it claims to send.** `grep` finds it 9× in `LRQ` + one LoadUnit *test* row and **0× in `Parent`, `Block`, `IQ`**; `LRQ:71` fires it as `(tid, lrq_idxs)` but `fu_real_complete` is `(cluster_id, iq_local_id)` (`Block:299`), and `grep cluster_id\|iq_local_id LRQ` = **0** — the parent holds that pair only as the W1/W2 dispatch echo *into* the IQ, with no `lrq_idx → (cluster_id, iq_local_id)` reverse map. H13's no-pass kill compensation is therefore unreachable, so a killed-without-pass entry stays pending forever. (Corroborates the orphan-edge half of A14 F-11: the edge is absent from the self-declared-"EXHAUSTIVE" 28-row census.) | `LRQ:71`, `Block:299`, `Parent:50/54` | **V13**, from Session A's A-B1 — **this session missed it** | `[gap]` (carrier) |
| B20 | **`LRQ §3.3` states both writer rules for `scheduled`, and the carve-out defeats itself.** `LRQ:146` carries "**the winner sets `scheduled`**" *and* "the selection pass is not a writer … the 'selection sets' writer is struck", then carves out "unless it is a re-selected entry whose last pass ended in a replay fate — and that fate already cleared it". Replay **does** clear it (`LRQ:111`) and re-issue **skips** `generation_alloc` (`LRQ:71`), so a replay-reissued cflow is in flight while `¬scheduled` ⇒ it can be re-selected ⇒ two passes / double free / duplicate scatter, contradicting the file's own `LRQ:86`/`:100` invariant. V9 adjudicated `scheduled` at `:86/106/219` and never quoted `:146`. | `LRQ:71/86/100/111/146` | **V13**, from Session A's A-B2 — **this session missed it** | application gap |

Also MAJOR-class and verified: **I5's three registers** + unnamed merge owners (6+ callee rows: `do_allocate` 1/cycle vs
3, `set_can_wb` ≤1 vs `uopNum_max`=8, `set_executed` ≤1 vs 5 arms, `reserve_credits` "1 call" vs its own
"**Two-call**" semantics, StoreSet with no bound column at all — B18's edge is the same shape one level earlier);
`§20 G-4`'s `(rob_idx, uop_idx)` boundary has **no producer anywhere** (`uop_idx` = 0 hits in ROB/Commit/IEW/
IEWControl/IQ/Dispatch); `Commit:334` defers LSQ interface authority to `LSQ_Block_Spec §1.13/§3.5`, which
`Block:638` marks **deleted**; `ReadOperand:103` sources `old_vd` from `dest_vec_reg` while the template lives in
`prev_phys_reg`, which `Rename:67` discards; `WriteBack:108`'s `rf_write_data` width cell is 2×–8× short of the
VLEN the same file requires; `PSQ:246` scopes M1's `sta_done` obligation to **four** frontiers, omitting
`data_ready`; the `§14`/`§20` **`G-n` id collision** is unqualified at 375 of 899 citations despite ADR:232's
standing rule; `is_before`'s optional **quadrant form** (`Block:58`) inverts the relation for **50.4 %** of
reachable pairs at m=7 and re-admits the branch the same row forbids (the arithmetic form itself is correct —
the prior round's fix landed; the quadrant escape must go); and 9–10 citations to a **nonexistent ADR §2.3** /
`§6.4`, one of which is the sole provenance for the ORB-sizing rationale.

## 3. Axis A — faithfulness to ADR 0043

Measured, not asserted:

| ADR slice | Reviewer | Result |
|---|---|---|
| §1–§11 design narrative | A7 | 103 atomic decisions: **94 PRESENT, 9 PARTIAL, 0 ABSENT/WRONG**. §4's "all match sites"→two narrowing live at all five sites; §7's `UnalignQueue` text struck everywhere; §7a naming sweep clean (`numLsElem`: 0 live uses). |
| §12–§15 | A8 | 32 bullets: **27 APPLIED, 2 superseded-in-part, 2 correctly recorded superseded**; no §8 register presents a ruled §12–§15 id as open. |
| §16–§19 `[g-*]` grill | A9 | **0 ruled flags presented open** (344 `[g-*]` tokens / 298 lines + all 15 §8 registers read); **all 113 `Homes:` tokens resolve, 0 phantom homes**; §19's "EMPTY" correction is now historical. |
| §20 `G-1…G-22` | A11 | **All 22 (+3 amendments) present at every named home with the right formula, width, owner and cycle.** The "ruled-but-never-applied-at-its-own-home" class that caught G-10/G-11/G-12 is closed. G-13's fabricated citation is gone. |
| §20 `M1…M6` + 18 id-less bullets | A10 | **18 of 24 faithfully applied.** Both claims left standing by the 2026-10-08 review are **dead at HEAD**: M6's struck single-call premise no longer derives widths; M5's `is_frag1` index is applied at all six re-translate sites. |
| §20 as an instrument | A12, V12 | Gate (iii) now parses **45/45** bullets (the "25 of 43" defect is genuinely fixed) but sees **45 of 99** `Homes:` clauses — the §12–§19 half added *in response* to the last finding is outside its regex. |

**Where it still fails, and how:** the failures are all of one shape — *the edit lands where the ruling was
named, and the contradicting sentence survives where it is referenced.* Six verified instances (B1, B2, B4, B5,
B8, plus `§20 G-13`'s unsatisfiable sibling test at `Block:577` and the `NSQ` head-priority term missing at its
own named home `VectorLSQ:16/100` — three independent reviewers, and `ADR:247` names it). Note B2's severity
comes from surviving at **three sites Phase 1 missed** — the class is still under-counted, not fully measured.

## 4. Axis B — consistency

A14 built the 72-row cross-file seam matrix that ADR §20's gate (ii) was supposed to machine (it has no
artefact — §8). **AGREES 31 · PARTIAL 13 · MISMATCH 13 · CONTRADICTED 6 · MISSING-ROW/ORPHAN 9.** Every §20
re-keying (`vsq_id`, `tlb_hint`, `uop_id`, W4a/W4b) landed at *both* ends; what is unguarded is arithmetic and
ownership: per-cycle intake vs production (§2's MAJOR list), flag set/clear ownership across a VSQ-id recycle
(B4), `block_ref`'s key space (produced as a PSQ/ORB entry, consumed as a VSQ id in the frontier compare and as
a slot by the reader-guard), and row existence — `Parent:50` declares its 28-row census "EXHAUSTIVE" while ≥10
declared edges have no row (`write_resolved_addr` is self-conceded at `LRQ:42`; `set_barrier_processed` is absent
from the census though §19 `g-10` ruled it).

## 5. Axis C — self-containment

Inside the 15 files, citation hygiene is strong: 2,337 alias-qualified citations → 1 genuine failure (`A9`),
0 malformed tables, LF-only 15/15 (V12 settled this against A12). The defects are load-bearing identifiers used
with no definition, storage or owner — `cflow` (payload of three ports, no entry field), `slot` (the s2→s3
routing key of four structures, defined nowhere), `free_count` (in I12's inequality, no accessor row, no
definition against the pending-free mask), `boundary_pos`/`retire_pos` (B14), `data_only` (B4), plus
`xlate_epoch` / `eligible` / `boundary_pos` in **neither** `Block §0` nor `CONTEXT.md` (A16), and `isCacheable`
used but never declared as a port field (V10 refuted the code-space gap but not the declaration gap).

Outside the 15 files, **8 obligations have no honoured owner** (V11), of which the two worst are B18-class
(`G-5`'s echo address half, `G-4`'s `uop_idx` producer). A15's headline that the DTLB addendum and IQ record
split were missing is **dead** — V6 measured `memory_type`/`tlb_hint`/`tlb_hint_id`/`atom_w`/`epoch` at
20/45/15/10/52 occurrences in `DTLBProbeCL` — so the outward gap is now *sufficiency*, not *absence*.

**The v1/v2 authority boundary is the most consequential self-containment defect** (A16 F-01, V11 F-07 agree):
`O3_Execution_Spec.md:3`, `top_spec/*` and `IEW_Block_Spec.md` cite **v1 only**; all five v1 LSQ files carry
zero `LSQv2`/ADR-0043 markers; `LSQ_Block_Spec.md:10` still says "**THIS spec is authoritative**"; and
`Commit:334`, `ReadOperand:74`, `WriteBack:51/624`, `Dispatch:47` defer LSQ authority to those files. A reader
entering through the composition layer — the mandated entry point — lands on a generation with no
cflow/PSQ/ORB/NSQ machinery.

## 6. Adjudication of the reviewers' conflict: is the FENCE wedge closed?

Phase 1 split 1-vs-6, so V8 re-derived it. **Closed at HEAD.** Placeholders take 0 credit (`Block:61`,
`VSQ:18`, `PSQ:24`); `retire_ready` excludes a placeholder and a `psLsElem = 0` store (`Block:406/80`,
`PSQ:252/255`, `Parent:166`); the W19 credit release is discharged (`PSQ:47/142`, `Parent:76`); a FENCE retires
on `executed` = `barrier_processed` (setter: the parent's ROB-head walk, ADR §19 `g-10`) and frees on M3
trigger (b). The setter does not read `drain`, so there is no circularity. Consequently **A1 F-01 is refuted as
a blocker** (`Block:554` says `sta_done` "holds" for a store that never calls `write_addr`, but its own next
clause reconciles it: "because `retire_ready` excludes it … pointer covers" — one behaviour, MINOR phrasing),
A1 F-13 and A11 F-09 are harmless (a documented vestigial guard; an analogy across frontiers), and A5
F-05/A10 F-03 are **read-only restatement gaps with no behavioural delta** (a pre-STA store can never read
addr-ready, because `st_addr_ready` carries `sta_done`). What survives from that thread is **not** a wedge:
§10 companion (4)'s conservative drain-side barrier hold exists only at `Parent:164` and is absent from the two
rows that *define* `drain` (`Block:49`, `PSQ:251`), while `Block:410` actively rules "one predicate on **two**
frontiers" — an under-hold and a re-derivation hazard of the PT-H20 class, needing a family rule.

## 7. Axis D — logical coherence, and two ADR arguments that do not hold

12 of the 18 blockers are mechanism failures (B4–B16 minus the pure application ones). Two are failures **in
ADR 0043 itself**, not in their application — they must be re-argued, not re-applied:

1. **"Monotone; no deadlock"** — at **`ADR:140` (§13), not §5 as reported**: a quantifier slip (an invariant
   about the oldest *cflow* used to conclude a fact about the oldest *uop*), a premise its own
   **evict-youngest** rule inverts (conceded at `PSQ:226`), and two false safety nets (the credit starter
   `PSQ:146`, and §13's "bounded by PSQ drain progress"). B6/B7 are this argument's casualties.
2. **`ADR:115`/`ADR:316`** — the credit admission defence is per-uop (`psLsElem ≤ nsLsElem`) and cannot bound a
   bundle sum, and within-bundle subtraction is *explicitly rejected*. The specs are faithful; the arithmetic
   is not sound. This is an ADR decision to revisit, not a text defect.

Also unsound-as-written: §20 **G-18a**'s re-based assert is unfalsifiable given G-18's own gate and the
contiguous window (`VSQ:158/160/162` vs `:166/175` — the operand set is unpinned); §20 **G-17** created
`VectorLsIqSize` with **no value at either tier**, so the gate it ruled "untestable" is still symbolic; and
G-13's `Block:577` test needs siblings with different `nsLsElem`, unreachable under I15/`Block:363`
(TBInject:154 asserts the invariance) — an unsatisfiable stimulus, not a `[gap]`.

## 8. Axis E — clarity, and the verification instrument

Force discipline is genuinely good: `must` 325, `never` 1,014, `should` only 10 and mostly inside quoted
rulings; **0 live open-markers** across all 15 §8 registers (A9, A12, A16 and A18 measured independently and
agree). But **9 rules read two ways with an observable architectural difference** (A18), one of which — B13 —
the text forbids resolving, and one of which — `is_before`'s quadrant escape — inverts the whole set's age
relation for half its reachable inputs while a single deletion fixes it. The amendment layer is woven into the
normative body: **74 table cells > 1,500 characters, 3 > 5,000, max 7,270** (`VectorLSQ:70`; the 85-`§`-ref cell
is `PSQ:9`), 17 lines with unbalanced `**`. The set *states* the cure at `Block:49`/`Block:739` (a normative-body
+ notes split) and does not apply it uniformly.

The instrument, measured by A12 and reproduced by V12:

| Claim | Settled |
|---|---|
| Gate (iii) parses all §20 rulings | **45/45** — the 25-of-43 defect is genuinely fixed. |
| Coverage of the checklist | **45 of 99** `Homes:` clauses (46 %); the 53 §12–§19 clauses added *in response* to the last review are unchecked by any instrument. |
| PASS-by-suppression | 390 identifiers, **106 dropped as "ambient"** — including `write_addr`, `sta_done`, `nsLsElem`, `vsq_id`, `rob_idx`; filter off ⇒ **232 unlisted (ruling,file) pairs across 35 rulings**; 3 rulings checked vacuously; 8 rulings where "NOT a dependent: X" counts as coverage. |
| M4's blindness | Confirmed by code: `identifiers()` drops parenthesised tuples, so `field_idx`/`chunk_idx` never enter M4's id set and the gate prints "M4 ok" (B1). |
| Gate (i)/(ii) artefacts | **1 of 3 gates is mechanical.** No live-open-flag census tool; the W-row matrix's only artefact is a pre-`1d3c55aaca` hand report whose last recorded run was MISMATCH; its machine form `test_wrow_census.py` is unwritten and no `LSQv2_*` test dir exists; `transport_census.py` exits 1 (`No module named 'pymtl3'`). |
| `status.md:78-82` | **False attestation (V12, new):** it certifies "Gate 2 (W-row seam matrix): clean" with no artefact and no run, and repeats the "§0–§9" claim that is false for 14/15 files — violating `ADR:289`'s "before any further 'closed' claim". |
| `Homes:` pointer integrity | Two different defects, conflated by three reviewers: **dangling = 1 of 1,122**; **section resolves but carries none of the ruling = 22** (A8's 5 and A10's 13 both reproduce). |

## 9. Grill queue — the design direction only the architect can set

Per `IMPORTANT.md`, these are spec gaps, not edit gaps. 23 items — items 21–23 arrived from the parallel
review via V13 — each with the reviewer that proved it:

1. **B17 / credit bundle admission** — allow within-bundle subtraction (ADR:316 currently rejects it), or bound the bundle's summed `nsLsElem` at admission. *(V3)*
2. **B6 / ORB liveness** — reserve an ORB slot for the swap, or make the swap not require one, or re-argue §13's "no deadlock" at the uop quantifier. *(V5)*
3. **B7 / NSQ head-priority** — a real reservation for the parked head, or drop the priority claim and bound admission per head. *(V5)*
4. **B9 / load-side stale discriminator** — bump the level at the mark, or a per-request sequence, or gate the re-arm. *(V6)*
5. **B10 / DTLB request key** — who re-keys `state_in_flight`/`state_pending_pa`: add a cflow/txn leg to the tag, or move to a per-request table. *(V6)*
6. **B11 / D-Cache beat attribution** — cflow id on the request/response, or an ordering rule for same-line splits. *(V6)*
7. **B12 / RAW same-cycle window** — reinstate a closer (park, or a writeback-order assert), or accept and document the window. *(V9)*
8. **B13 / RAR per-cycle admission** — Session A recommended "`≤ LoadPorts` responses/cycle; LQSupport's read width allows it"; **V13 refutes that option as foreclosed**: `LQSupport:138` says "No multi-port arbitration: one query of each kind per cycle suffices" and `:59` "scans the whole array per query … not because of arbitration". The choice is therefore the **RAW-style staging array** or a change to LQSupport's query discipline. *(V9, V13)*
9. **B15 / load age space** — widen `LqIdxW` to cover the window, or bound the window below the safe distance; and pick ONE modulus among `Block:58` / `2·VLQSize` / monotone. *(V9, V10)*
10. **B16 / vector trap vs `vstart`** — gate the drain per-cflow on the fault element, or do not mark non-faulting cfows on the fault edge; plus the `vl`/`vstart` **element unit** for `EEW≠SEW` (`VLEN/SEW` appears once, `VLEN/EEW` at 41 lines) and a SEGMENT rule (ADR §8 is SEGMENT-silent). *(V7)*
11. **B14 / `boundary_pos` and `retire_pos`** — who expands `(rob_idx,uop_idx) → alloc_pos`, and in which space `retire_pos` lives. *(V9)*
12. **B4 / B3 / the clear-at-admission doctrine extended** — G-3 ruled it for `sta_done`; ratify extending it to `executed`, `barrier_processed`, `fault`, `link_head` (+ the cancel-latch fields) or re-key them. *(V4, V2)*
13. **G-18a's assert falsifiability** and its operand set. *(V4)*
14. **`ps_idx`/`orb_idx` cross-structure encoding** — "the ADR does not rule"; `PsIdxW`=6 and `OrbIdxW`=4 overlap by value; four state holders need a discriminator. *(V10)*
15. **No modulus/anchor for any `rob_idx`-space compare** (`RAW:113`'s oldest-select, `Block:403`, `RAR:71`), which `Block:129` disclaims owning. *(V10)*
16. **`data_only`** — setter, clearer, bound (live ≤ `VStdEntries`=8 vs `ORBSize`=4, never compared), and the empty-`orb_free_list` rule the handled `alloc_tlb_txn` "Table full ⇒ RETRY" has. *(V5)*
17. **I5's register + merge ownership** — "per interface instance", callee rows state aggregates, **name the merging owner**; `PSQ` declares zero `pending_*` buffers. *(V3)*
18. **`memory_type` / probe-skip re-home** — G-6's scope lock declines what `Block:298` consumes; and where the `isCacheable` discriminator lives for `g-V10`'s NC re-read HARD ERROR. *(V6)*
19. **Frontier family rule** — `Block:410` "two frontiers" vs `Parent:164`'s drain-barrier hold; align `Block:49`/`PSQ:251` or strike the parent clause. *(V8)*
20. **Out-of-set owners** — decode/rename split rows, the dispatch-edge address pair, the squash-boundary uop half, Commit's three callee rows, the `old_vd` carrier, per-class writeback width, the **composition-layer v1→v2 repointing + v1 supersession stamp**, and `status.md`/`CONTEXT.md`'s missing G-7/G-8 registration rows. *(V11)*
21. **B19 / `kill_real_complete`'s carrier** — does the LRQ entry store the IQ identity (`cluster_id`, `iq_local_id`) at generation, or does the parent keep an `lrq_idx → identity` reverse map? Either way the edge needs a routing row; today it has neither. *(V13, from Session A)*
22. **B20 / `scheduled`'s single writer** — pick "the winner sets it" or "the selection pass is not a writer", and if the latter, add the re-selection-after-replay-clear path or bar it; `test_no_double_inflight` should extend past the first fate. *(V13, from Session A)*
23. **`write_addr` has no Nack signal to read** — the slot tuple is byte-identical at `SU:68` ≡ `PSQ:41` with **no Nack/valid bit**, yet `PSQ:41` ("a Nacked slot writes the entry's Nack mark instead of the address") and `PSQ:123` ("`write_addr` sets — a Nacked slot does NOT") require the callee to distinguish. A3/A14 graded this edge "consistent at both ends": the shared omission **was** the defect. *(V13, from Session A's §5(b))*

## 10. Recommended fix sequence

1. **Two one-line deletions that stop the set-wide rot first:** remove `is_before`'s quadrant escape (`Block:58`)
   and `PSQ:246`'s "four" (§6). Both are load-bearing on ~180 gates.
2. **The pure application gaps (7):** B1, B2, B4 (fields the doctrine already covers), B5, B8, the NSQ
   head-priority row at `VectorLSQ:16/100`, `RAW §1`'s `sta_done` restatement, `G-4`'s `(rob_idx,uop_idx)` at its
   `nuke`/`flushAfter` anchors. Each is "carry the ruling to the site", no ruling needed.
3. **The `Homes:`-dependent-census rebuild** *before* further fix waves, because the current instrument is what
   let 18 blockers survive three "clean" gates: cover §12–§20's 99 clauses, stop suppressing identifiers, count a
   disclaimer as *not* coverage, and re-key `Homes:` by **consumer** (the lesson `CONTEXT.md` §20 already records
   and does not implement). Fix `status.md:78-82`'s Gate-2 attestation in the same pass.
4. **Grill the 20-item queue (§9), one decision at a time.** Items 1–3, 4–6, 9, 10 are mechanism-level: a fix
   applied before the ruling is a second mechanism to re-litigate later.
5. **Close the authority boundary** (item 20): stamp the five v1 files superseded with their v2 successor and
   repoint `O3_Execution_Spec.md`/`top_spec`/`IEW`/`Commit`. This is cheaper than any of the above and prevents an
   implementer from building the wrong generation.
6. **Then** the MAJOR seam arithmetic (item 17) and the clarity/plan-record layer (74 oversized cells, the
   three plans' live-but-overturned instructions, the `I1`/`I4` collision, and 14/14 absent test obligations).

## 11. Honest open-items register

- **Not verified by me:** every finding is reviewer-reported and verifier-adjudicated from the **spec text**; no
  CL model run and no riscv test was executed this session, so nothing here is code-confirmed. Where a claim
  needed a hardware judgement ("is this realizable"), the verdict rests on the pymtl3 CL discipline, not simulation.
- **Coverage boundary:** 13 non-LSQv2 specs were grepped, not read, by the spec-group reviewers (their B/C claims
  rest on quoted lines); A18 did not read `VLQ §3` end to end; A13 indexed but did not read every narrative plan
  section; V11's external verdicts cover only the named rows.
- **Refuted, and recorded so it is not re-raised:** the FENCE-wedge recurrence (A1 F-01), "the DTLB E2 addendum /
  IQ record split were never written", A2 F-08 (`youngest_psq_record`'s range — `PSQ:69` fixes it to the PSQ
  array), A2 F-04's "bounded by nothing" (live ≤ 8, but unbounded *vs* `ORBSize`), A7 F-03 (§5-vs-§11 — the
  harmonisation is stated verbatim; only the ADR amendment marker is missing), A5 F-11 (XiangShan `:485` gives
  s2→s3 = 1 cycle, so `RAR:31`'s "2-cycle" is a stage-pair label), A4 F-03's `scheduled=False` reading,
  A18 F-04/F-05 as phrased, A15 F-02's "file defect" (the decline *is* the ruling), A12's "2 malformed rows"
  (they are valid rows with escaped pipes — "fixing" them would corrupt correct text), A12 F-06's `ADR:7`
  half (time-scoped and self-disclaiming — do not delete), A13 F-08's code leg (`lsq_parent_cl.py:1459/1679` are
  tombstones), A10 F-02's width leg, A4 F-04's wedge leg, A17's forwarding-store-squashed, LRQ fill-vs-free and
  store-side-TLBI scenarios.
- **Reviewer-reliability data for the next round:** 34 blocker claims raised → 18 confirmed (**53 %**); 6 of the
  confirmed set were **new** (found only by the adversarial pass V5/V6/V7); 3 MAJORs were raised by verifiers
  that no Phase-1 reviewer saw (`status.md`'s false Gate-2 attestation, `WriteBack:63/969` → nonexistent
  `Block §2.15`, `ADR:259`'s G-5 home naming the very phantom `VectorLSQ:248` records as fixed). One Phase-1
  report (A11 F-01) supported its finding with a quotation attributed to the ADR that is in fact spec text —
  substance survived via `adr:255`, provenance did not. **Exact-phrase grep remains the only cross-reviewer
  evidence that counts; convergence is not it.**

## 12. Bottom line

The last three fix waves did what they claimed **at the sites the ADR names**: §1–§11 traces to 94/103
decisions present, all 22 §20 grill rulings sit at their homes with the right formula and owner, 0 ruled flags
are presented open, and the two "confirmed consequences" of the 2026-10-08 review are genuinely dead. What the
waves could not see — by construction, because the per-ruling checklist and the one working gate only look at
named homes — is the other half of the machine: **the dependent sites.** Eighteen verified blockers, twelve of
them mechanism failures rather than wording, three sets of state with no clearer anywhere, two unsound liveness
arguments inside ADR 0043 itself, and a record that certifies a gate which has no artefact. The set is faithful
to the ADR and not yet buildable from it. Nothing was edited this session; §9 is the decision queue, and items
1–10 are the ones I would grill before any further edit wave.

## 13. Relation to the parallel 2026-10-09 review of the same HEAD

A second session reviewed the identical tree while this one ran (`review_2026-10-09-lsqv2-adr0043-plans-fidelity-coherence.md`,
sub-reports in `_lsqv2_adr0043_plans_review_2026-10-08/`, recorded in `status.md` as **3 BLOCKER / 51 MAJOR / 90 MINOR**
with fidelity "YES at mechanism level"). That is a 6× disagreement about severity on the same bytes, so V13 adjudicated
it rather than leaving the reader to choose. The tree is unchanged across the concurrent HEAD move
(`git diff 720fef444f HEAD -- block_spec_cl/` = empty), so both reports cite live lines.

**Both sessions were partly right.**

- **Session A caught two blockers this session missed** — B19 (`kill_real_complete`: 0 consumers, payload cannot
  form the message) and B20 (`LRQ:146`'s dual `scheduled` writer rules with a self-defeating carve-out). Both are
  confirmed on the text, and B20 is exactly the class this session's own method was built to find: V9 adjudicated
  `scheduled` at `:86/106/219` and **never quoted `:146`**. That is a miss, recorded as one.
- **This session's count is not inflation** — the gap is a *scope* effect (homes vs. dependents and field
  lifecycles: A2–A7 checked rulings at their primary homes, which is structurally blind to B1/B2/B5-class
  survive-at-the-consumer defects and to B4/B8's no-clearer-anywhere state) **and** a *severity-bar* effect
  (A demoted the StoreUnit carriers, `field_idx` and G-1's return to MAJOR; B promoted them to BLOCKER under
  brief §5). Two of A's three blockers overlap this set (B13 via RAR §3.4); its third (A-B1) is new.
- **Where A over-reached, V13 refuted it:** A's "`st_addr_ready`'s '(with store bytes)' exclusion and its barrier
  hold are **mutually exclusive**" is wrong — the barrier clause names its own override rationale and the FENCE
  retires via VSQ `executed = barrier_processed`, not the frontier, so there is no contradiction and no wedge.
  That is V8's ruling (FENCE path **closed**) holding under a second adversarial look; the surviving item is
  `Block:410` "two frontiers" vs `Parent:164` "three" — an under-hold needing a family rule, not a blocker.
- **Where this session over-reached, V13 corrected it:** A14 F-11 graded the `write_addr` seam "consistent at
  both ends", and A3/A14 both missed that the shared slot tuple carries **no Nack bit** while `PSQ:41/123` require
  the callee to read one (item 23). Consistent-and-wrong-at-both-ends is invisible to a both-ends comparison, which
  is the strongest argument in this session for adding *field-lifecycle* and *payload-sufficiency* columns to the
  seam matrix rather than only name/timing agreement.
- **A's recommended fix for B13 is foreclosed** by `LQSupport:138`/`:59` (no multi-port arbitration; one query of
  each kind per cycle), so the grill choice is narrower than either report stated (item 8).

**Merged, deduplicated confirmed blocker set = 20** (B1–B20): 8 application gaps, 2 undefined-lifecycle gaps,
10 needing a ruling. The two reports share exactly one blocker (B13) at confirmed severity — which is the most
useful number in this section, because it says neither panel reproduced the other's core, not that either was
noise. A fourth fix wave should work from the **union**, and should re-key the census by consumer *and* field
lifecycle before certifying anything closed.

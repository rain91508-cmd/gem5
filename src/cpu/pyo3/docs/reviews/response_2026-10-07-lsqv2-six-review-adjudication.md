# Response: the six 2026-10-06/07 LSQv2 spec-set reviews

**Reviews responded to** (all under `docs/reviews/`):

| Tag | File | Style | Raw findings |
|---|---|---|---|
| **R1** | `lsqv2-post-grill-2026-10-06/20_CONSOLIDATED_REVIEW_PANEL_B.md` | panel of 10 per-family + a 13-claim verification auditor | 154 rows → ≈120 unique (5 BLOCKER / ~30 HIGH) |
| **R2** | `lsqv2-post-grill-2026-10-06/00_CONSOLIDATED_REVIEW.md` | sibling six-family panel (`MA-*`/`STG-*`/`XC-*`/`PAR-*`) | 4 BLOCKER · ~36 HIGH · ~70 MED · ~40 LOW |
| **R3** | `review_2026-10-07-lsqv2-spec-comprehensive.md` | 11 analysis units, Chinese | 97 deduped (17 B / 39 M / 41 m) |
| **R4** | `review_2026-10-07-lsqv2-spec-set-full-review.md` | six panels + main-agent verification ("generation five") | 3 F1 · 19 C1 · ~24 C2 |
| **R5** | `review_2026-10-07-lsqv2-spec-adr0043-post-grill-fidelity-coherence.md` | single-agent, ADR-delta focus | 1 MS · 6 RR |
| **R6** | `review_2026-10-06-lsqv2-spec-latest-fidelity-coherence.md` | coordinator + 6 workers | 3 HIGH · 10 MED + stale class |

**All six reviewed the same commit: `eabc1d9e62`.** That is the single most useful fact in this document — six independent passes, three different unit schemes (per-file, per-family, per-seam), and they converge.

**Method of this response.** I read all six in full, then re-derived the headline claims directly from the working tree (`grep`/`sed`, never trusting a report). §2 records what I verified myself and what I am accepting on report. §3 records where the reviews **disagree with each other** and adjudicates. §5 is the architect queue. Nothing was modified; this document is the only write.

---

## 1. Verdict

**Every review is honest and none fabricated.** Spot-checking found the citations accurate to the line; where they disagree (§3) it is over severity or over a judgement call, never over the text. Two of the six (R1, R2) explicitly cross-read each other and say so.

**The findings are valid, in a specific and recurring shape.** The mechanism layer survives — for the *tenth* consecutive wave. What fails is the **propagation of a ruling from the ADR into the file that owns its mechanism**, and the **reconciliation of the registers (`§8`, `§0` headers, `§7` censuses) with the bodies**. Six reviews, one commit, same diagnosis, arrived at independently.

**Counts after my dedup** (collapsing the same seam reported by several reviews — R1's own §4 dedup map and R3's §9.4 cross-map do most of this):

| Class | Count | Nature | Needs |
|---|---|---|---|
| **MECH** | **6** | a ruled mechanism is unimplementable, unbuildable, or computes the wrong thing | architect ruling (4) / ruling already exists, half-applied (2) |
| **SEAM** | **11** | a payload, return, field or edge referenced by one file and undeclared at the producer | text fix once MECH is ruled |
| **REGISTER** | **~21 sites** | flag text contradicting the landed ruling, in the same file | mechanical sweep |
| **RECORD** | **~10** | ADR / CONTEXT / plan-set contradicting their own landed text | mechanical sweep |
| **COMPLY** | **~64** | change-history prose in normative sections; 7/12 walks unbounded | sweep |

**The headline:** ADR §19's *"Net: zero open flags"* is **false as a textual claim**. R1 counts 21 live open-presentations across 7 files; R6 counts ~14 live sentences; R2 counts 5 §8 registers; R3 counts 5; R5 counts 6 (RR-1…RR-6). The mechanisms are ruled; the registers still say otherwise.

---

## 2. First-hand verification

Each row re-derived from the raw text by me, at `eabc1d9e62`. "✓" = the review's claim matches the text exactly.

| # | Claim | Reported by | Verified | Evidence |
|---|---|---|---|---|
| **V1** | `is_before`'s formula is inverted vs its own prose | R1 B1, R2 MA-11, R6 H-A | **✓ VALID** | `Block:57` states `is_before(a,b) ≡ 0 < ((a−b) mod 2N) < N` "— **a** is strictly older". With larger-id = younger that yields "b is older". `ADR 0042:82` instantiates the same shape `(sq_snap − store_sq_alloc)` for "the store is older". The row's own direction gloss (`is_not_before(frontier, sq_snap)` = "the frontier has advanced to or past `sq_snap`") also contradicts the formula. **The prose is right; the formula is wrong.** Restated identically at `RAW:23`. |
| **V2** | The load-side beat extension (G-2/E5) is half-applied | R1 B2, R2 LDU-1 | **✓ VALID** | `Block:280` store = `StoreToDCacheReq(…, data, bank_map, …)`; `Block:279` + `LoadUnit:72` read = `LoadToDCacheReq(paddr, size [, data_out?], idx, is_frag1, memory_type)` — **no bank_map, no data field**. `PSQ:60` itself says "`LoadToDCacheReq` widens **symmetrically**", and ADR §14 G-2 rules it. **A half-applied ruling, not a new decision.** |
| **V3** | Pre-STA retire facts read vacuously TRUE | R4 F1-3 (R1 carried) | **✓ VALID — correctness hole** | `PSQ:152` `cflow-resident` ⟺ "**every** cflow linked to the VSQ entry holds a real PSQ entry"; `PSQ:153` `raw_check_complete` ⟺ "**every one of its cflow slots** has been presented to RAW … or is vacuous (§3.4: `has_exception`/NC only)". A not-yet-STA'd store has **zero** cflows ⇒ both are vacuous-TRUE ⇒ `§3.8`'s `visibility`/`st_addr_ready` pass it (clause (a) "has any cflow outside the real PSQ" is false; clause (b) "check not complete" is false). §13 R5's central claim — "an addr-unknown store … is *outside the PSQ*" — is **falsified by the quantifiers**. |
| **V4** | The pre-STA cancel credit return has no transport | R1 B3, R2 STG-3, R3 F-21 | **✓ VALID** | `PSQ:39` `reserve_credits (tid, counts: [nsLsElem])` — **no `vsq_id`**; `PSQ:68` `sta_nsLsElem[vsq_id]` is "**written by `write_addr`**"; `PSQ:199`'s cancel walk is over **entries**, which a pre-STA uop has none of. **ADR §15 R1 itself carries the same defect** — it ruled the PSQ computes the return but never gave the PSQ a per-uop key for the un-STA'd class. |
| **V5** | A zero-cflow placeholder never frees its VSQ slot | R1 B4, R2 VSQ-1, R3 F-03 | **✓ VALID — liveness hole** | `VSQ:171` free fires on the `uop_drained` edge, which `VSQ:48` defines as "fired once per VSQ entry, on the **last link-list pop**". `VSQ:171` #4 asserts a placeholder's free "completes in the same cycle the retire fires" — **nothing fires that edge for an entry with no pops.** 128 FENCEs ⇒ dispatch wedges. |
| **V6** | `g-store-pc-carrier` is unimplementable as declared | R4 F1-2, R5 MS-1, R3 F-06, R6 M-E | **✓ VALID** | `StoreSetCL:67` `state_storeList[VSQSize]` = `{valid, vsq_id, ssid, rob_idx, addr_ready}` — **no `pc`**. `StoreSetCL:45` `alloc_store(tid, pc, vsq_id, rob_idx, is_vector_uop?)` inserts `{vsq_id, ssid, rob_idx, addr_ready=False}` — the `pc` feeds only the SSIT lookup. ADR §18's ruled resolver ("StoreSetCL resolves `store_pc` from its own per-`vsq_id` `storeList`") therefore cannot form. `RAW:215`'s CLOSED header sits over its own OPEN body. **One field.** |
| **V7** | ADR §13 R5 still carries the sentence §14 G-6 struck and ordered reworded | R4 C1-13, R5 RR, R6 M-D, R3 F-14, R2 MA-14 | **✓ VALID** | `ADR:128` reads "the load replays from its **LRQ entry's stored VA**"; `ADR:144` (G-6) says "*Reword ADR §13 R5*" and rules squash+refetch. All five load-side specs were reworded; the **authority was not**. |
| **V8** | The load-side `resolved_addr` write edge is undeclared | R1 LDU-4, R2 VLQLRQ-3 (independent) | **✓ VALID** | `LoadUnit:72`'s `generation_alloc` call carries `resolved_addr` **in**; no row declares the write of a re-translated address back into the LRQ entry, though `LRQ:104/:109` describe `resolved_addr` being rewritten by the re-translation. |
| **V9** | The cross-line scalar store's two translate requests cannot have distinct tags | R1 STG-1/2, R3 F-19 | **✓ VALID** | `StoreUnit:116` says "`idx` = **the VSQ id**" and, in the same bullet, "two ordinary tags, same `ReqTagW` shape, **distinct `idx`**". Both cflows belong to ONE VSQ entry ⇒ `idx` is identical. Response routing is "by `idx`" (`PSQ:60`) ⇒ the two responses are indistinguishable. The same bullet also holds "**one STA pass issues both requests and collects both results at s1**" against "**two translates across cycles**" (the census justification). |
| **V10** | `execute_vec_load` has two payload shapes (g-L15 half-applied) | R1 C1-1, R2 LDU-2, R6 H-C, R4 C1-1 | **✓ VALID** | Ruled 10-field form at `Block:355` + `LoadUnit:59`; the **8-field** form (no `mb_index`, no `lq_idx`) at `VectorLSQ:47`, the parent's W2, and `TB:64`. `Block:358` says the ruling "picked the port payload" — the other three sites were not re-read. |
| **V11** | `g-9` is half-applied; `StoreSetCL:149` contradicts itself inside one bullet | R1 CC-1, R2 SET-1, R3 F-02, R4 C1-12, R6 M-H | **✓ VALID** | `StoreSetCL:149` states the ruling (`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0) and then, in the same bullet, re-asserts the pre-§18 reading ("does **not** rule the register's name, address, or default … **Do not invent a name, address or default**"). `§8:204` says CLOSED. The ruled **interface row** has no home. |
| **V12** | `rar_reg` remnants survive in the LRQ's own §0/header | R4 C1-15, R2 VLQLRQ-1, R6 M-A | **✓ VALID** | `LRQ:9` and `:28` state `rar_reg` "is a back-reference only" — the **rejected** alternative — while `:29/:92/:98` and `RAR:72` state the **deletion** (g-L13). |
| **V13** | The parent still prices a scalar store at **1** credit | R2 MA-13, R1 STG-8, R3 F-08 | **✓ VALID** | `parent:175` "Scalar stores that fail the **1-credit** reservation stall…" against §15 R4's `nsLsElem = 2`, which the same file states at `:109`. **The fourth "unflagged error fixed" in the ADR Status line is half-fixed.** |
| **V14** | The RAR §0 age key contradicts RAR §3.4 | R6 H-B (H18 residue) | **✓ VALID** | `RAR:19` "RAR's only age key is the registered entry's `rob_idx`" vs `RAR:71` "**NOT the violation age key (H18)** … the age key is `entries[i].lq_idx`". |
| **V15** | `whole_line`'s polarity is inverted in RAW §0 | R3 F-05 | **✓ VALID** | `RAW:16` — "drops the 2-bit sub-line field `[1:0]` **unless** `whole_line` is set". `LQSupport:99` — `entry_key[23:2] == query[23:2]` **and** (`whole_line` **or** `entry_key[1:0] == query[1:0]`)`, i.e. setting `whole_line` **widens** the match. Opposite readings; a CBO would miss its nuke under RAW's. |
| **V16** | `ORBSize` is self-contradictory one clause apart | R2 MA-1, R3 F-38 | **✓ VALID** | `Block:166` in one row: "its size is a constant … **independent of `PSQSize`** (ADR 0043 §2); … **Sized by ADR §17 (`[g-2]` closed): `ORBSize = PSQSize/4`**". ADR §2.3 vs §17 is a genuine **authority-level** conflict. |
| **V17** | The §8/§0 stale-open class | all six | **✓ VALID** | `VSQ:269` "**[g-10 — STILL OPEN**; the parent's]" vs `VSQ:39` "RULED, ADR §19" — **same file**. Same shape for g-7 (`PSQ:317` vs `PSQ:54`), g-9 (`StoreSetCL:25` vs `:204`), g-14 (`VSQ:271`), `Block §7(f):584`'s "g-7, g-9, g-10, g-13 remain open" over its own "now ruled". |
| **V18** | `squash` appears **0** times in the Testbench spec | R3 F-22, R2 PST | **✓ VALID** | `grep -c squash LSQv2_TestbenchInjection_Spec.md` = **0**. 14 of 32 §6 scenarios are unconstructable; ownership is unassigned. |

**Accepted on report, not personally re-verified** (I read the argument and the cited site but did not re-derive): the TB supportability matrix (R3 §6.E, 32 rows), the 7/12 unbounded walks (R3 §5.4), the ~64 change-history hits (R3 §5.1), R1's per-family MEDIUM lists, R2's `BLK-*` list, and the `xlate_epoch`/`VecUopEntries`-as-admission-term findings (`R2 XC-2`, `R1 BLK-09`) — the last two I judge plausible and cheap to fix either way.

**One report I am downgrading.** R3's **F-10a** ("`MergeBuffer has_mask` has zero consumers; the `vm=1` mask encoding is unspecified") I verify only in part: `has_mask` **is** declared with a consumer class — `MB §2`'s state row and `§3.2 #4`'s `has_exec_context` precondition are the same field under two names, so the defect is **two names for one field**, plus `vm = 1 ⇒ vma_mask = all-ones` being unstated. Real, but **MEDIUM, not BLOCKER**. R1's own dismissal of the `PSQ:203` "four frontiers" cell is correct (the sentence names `data_ready` as an explicit fifth sibling in the same cell) — but I still recommend the mechanical fix, because implementers grep for the numeral.

---

## 3. Where the reviews disagree — adjudicated

**D1 — `is_before`: three reviews say the formula is inverted, two treat the row as correct, one is silent.**
R1 (B1), R2 (MA-11), R6 (H-A) flag it; R4 §4 cites `Block:57` as a *clarity* positive; R3/R5 do not mention it.
**Ruling: R1/R2/R6 are right — the formula's operands are swapped; the prose and every consumer follow the prose.** Verified independently (V1). Fix is the operand swap at `Block:57` and `RAW:23`, plus giving `is_after` a formula (it is used at `RAR §3.1/§3.3/§3.5`, `LRQ §3.2`, `StoreSetCL §3.4` and defined nowhere). R4's citation is not a contradiction — it praises the row for being *defined once*, not for the algebra.

**D2 — "four frontiers" at `PSQ:203`: defect or not?**
R1 dismisses it (correctly — the cell names the fifth); R3 (F-07) and R6 grade it a defect.
**Ruling: R1's reading is right on the text; the reviews are right on the risk.** Grade **EDITORIAL**. Recommend a set-wide numeral audit rather than a live edit, because the count is load-bearing elsewhere (`parent:38/:246` says "whoever writes *four* is a stale copy").

**D3 — `is_after`: does it need a definition?**
Only R6 (M-G) raises it.
**Ruling: VALID and cheap.** Every site that uses it (`RAR`, `LRQ`, `StoreSetCL`) relies on the same direction convention the `is_before` row is getting wrong, so fixing one without the other leaves the ambiguity in place. One clause on the same row.

**D4 — severity of the load-side beat gap (V2).**
R1 grades BLOCKER, R2 grades HIGH, R3/R4 omit it.
**Ruling: BLOCKER is right, but it is not a new decision** — ADR §14 G-2 already rules the symmetric widening, and `PSQ:60` already states it. It is a half-applied ruling. Fix per G-2; no grill needed.

---

## 4. The deduped defect map

### 4.1 MECH — a ruled mechanism that cannot be built (the architect queue)

| # | Defect | Sites | Reports | Disposition |
|---|---|---|---|---|
| **M1** | Retire facts vacuous pre-STA ⇒ `visibility` passes an addr-unknown store ⇒ a younger load reads stale memory with no repair | `PSQ §3.4/§3.8`, `Block §0` facts, `parent §3.4` | R4 F1-3, R1 BP-C1-1 | **one clause, three homes**; no new mechanism |
| **M2** | Pre-STA cancel credit return has no `vsq_id` transport (**ADR §15 R1 shares the defect**) | `PSQ §1.1/§2/§3.7`, `VSQ §1.1` | R1 B3, R2 STG-3, R3 F-21 | **ruling: key `reserve_credits` by `vsq_id`, or the parent's W1 echo owns the return** |
| **M3** | A zero-cflow placeholder never fires the free edge | `VSQ §3.2 #1a`, `§3.6 #4` | R1 B4, R2 VSQ-1, R3 F-03 | **ruling: VSQ-internal vacuous free, or the parent/PSQ fires `uop_drained` for it** |
| **M4** | The uop *shape* (`vecMode/eew/nf/vl/vstart/nsLsElem`) has no carrier into either cflow computation; the record it lives in is freed at the accept that needs it | `Block §3.5(a)`, `StoreUnit §3.1a`, `LoadUnit §3.1a`, `VectorLSQ §2` | R4 F1-1 (R1 PT-H6 carried) | **ruling: shape fields on the vector execute ports (g-18 precedent) vs a retained record + declared read surface** |
| **M5** | The cross-line scalar store's two translate requests cannot carry distinct tags while `idx` = the VSQ id; and the same bullet is same-cycle *and* cross-cycle | `StoreUnit §3.1 #3/§3.6 #2` | R1 STG-1/2, R3 F-19 | **ruling: a line-index bit in the tag, or rule the two translates cross-cycle and say so** |
| **M6** | `write_addr` is bound "1 call" with a single-slot payload while `storeAddrPorts = 2` legalizes two s1 completions in one cycle | `PSQ §1.1/§3.1` | R4 C1-10, R1 BP-C1-2 (2 rounds) | **widen to a per-uop list (the `reserve_credits` pattern), or rule the s1 drain 1/cycle** |

**Half-applied rulings in the same class** (no ruling needed, just application): **V2** (load beat), **V6** (`storeList.pc`), **V10** (`execute_vec_load` arity), **V9**'s distinct-`idx` clause, **V11** (`g-9` interface row).

### 4.2 SEAM — undeclared producer/consumer (fix once MECH is ruled)

R1 C1-1…C1-9 and R4 C1-1…C1-9 are the same list seen from two directions. Deduped, in the parent's route order:

- **W2** — `mb_index`/`lq_idx` absent (V10); parent's prose names "the `mb_index` join" while omitting the field.
- **W4 / W4a / W4b** — the PSQ's site-3 deferred RAW fire is claimed by **both** W4a and W4b in the parent's own table, and 13 citing sites split. **The conflation originates in ADR §17's own sentence.**
- **W6a** — no combinational `lrq_idx` return, though `LRQ:28` asserts the row carries it "verbatim" (R3's amendment needs the handle).
- **W18a/§3.7 #1** — `mb_index` declared at `:98`/`:192`, absent from the latch payload at `:74`/`:186`.
- **W21** — contradicts `Block:383`'s ruled single carrier for the load identity join.
- **`mark_store_addr_ready(vsq_id, ssid, storeSetHit)`** — `ssid`/`storeSetHit` have no dispatch→StoreUnit carrier.
- **`stale_epoch`** on the store side — claimed by `parent §1.2a/§3.4` and `Block:382`; `grep stale_epoch` in the PSQ = **0**.
- **`stale_count`/`has_stale`** — LRQ exports them; the PSQ (which houses the PSQ+ORB marks) exports no count, so `tlbi_sync_comp`'s store term has no producer.
- **The VSQ link head** — four sites (incl. `ADR §3` itself and `parent W12`) attribute it to the VSQ; the VSQ has zero link-head state; the lists live PSQ-side keyed `vsq_id`.
- **`xlate_epoch`** — rides into every PSQ entry at STA and is never stored, though G-1/F1-B key on it (R2 XC-2).
- **`seqnum`** — `MB §1.1` latches it from `alloc_slot`; no upstream leg declared.
- **`resolved_addr`** (load side) — no declared write edge (V8).

### 4.3 REGISTER — the dominant class, and the one that keeps recurring

**~21 live open-presentations across 7 files** for flags the ADR ruled. Every one is a §8 register, a §0 header, or a §7 census cell that keeps the pre-ruling text while the file's own §1/§3 states the ruling. Verified samples: `VSQ:269` (g-10), `PSQ:317` (g-7), `StoreSetCL:25/:149` (g-9), `VSQ:271` (g-14), `Block §7(f):584` (g-7/g-9/g-10/g-13), `TestbenchInjection:7/:107/:115` (g-9, four mutually contradictory stances in one file).

**Root cause, stated once:** §16–§18 landed as **header stamps**. The pass that applied them edited the mechanism row and stamped the file's §8 register **without re-reading the sibling files' §8 registers** — and §19 was ruled afterwards and touched **only the ADR**. The edit unit was the file; the register is per-flag.

**Four of seven in-spec "grep = 0 / verified" self-attestations are falsified**, two **unachievable** (the token's only occurrence is inside the sentence asserting its absence). Recommendation, which I endorse: **delete the numeric attestations** rather than re-run them.

### 4.4 RECORD — the authority contradicting itself

- **ADR §13 R5:128** still carries the G-6-struck sentence (**V7**).
- **ADR §17's own sentence** creates the `W4a`/`W4b` split that 13 sites then cite (R1 P5).
- **ADR §2.3 vs §17** on `ORBSize` (**V16**).
- **ADR §14 G-13 vs §17 g-13**, **G-1/g-1**, **G-10/g-10** — case-collision ids.
- **ADR Status line:** "10 fixlogs" (11 exist); "55 flags (36 open / 15 closed / 3 double-booked)" → 36+15+3 = **54**; "ALL SECTIONS APPLIED / ZERO OPEN FLAGS" (**V17**).
- **`UnalignQueue` three live-time descriptions** at `ADR §7:63`, `§11:106`, `§14 G-13:151` after `§15 R4` deleted it — **the 15 specs are clean (grep = 0); the ADR is the one that is wrong.**
- **CONTEXT.md ≈8 stale records** (`:640/:708` UQ, `:712` scalar credit 1, `:644` CSR TBD, `:728` `tlb_walk_done` + three frontiers, `:788` `rar_reg`, `:792` G-13 as-live). The file already knows the fix pattern (it stamps supersessions for VLD-NSQ and G-10) — these were never stamped.
- **Q17–Q20, Q22–Q24 cannot be enumerated anywhere** (`ADR` has 11 Q-numbers; `CONTEXT` has 8; the `docs/` tree is missing six). The ADR Status line claims §1–§11 covers Q1–Q40.
- **`test_backward_bus_sq.py`** (ADR §19) and the **g-8 tombstone** (ADR §17) exist nowhere.

### 4.5 COMPLY

Change-history prose ≈64 hits in 15/15 files, worst at `parent §7:250` (a whole section organised by wave) and `RAW:22` (**change history inside the §0 frozen-decision region**). 7 of 12 "walk" processes have no per-cycle bound or stop condition — the compliant template already exists in the same set (`PSQ §3.5:159`, ≤ `DcacheWritePorts`/cycle). `VectorLSQ` has no Timing section and no deviation note.

---

## 5. Architect queue

Six items genuinely need a ruling — the spec does not contain the answer, and sub-agents are forbidden from inventing one. Recommended answers in bold.

| # | Question | Recommendation |
|---|---|---|
| **Q-A** | **M1's clause.** How do the retire facts treat a VSQ entry that has not yet reached STA? | **State the vacuity, not the emptiness: `cflow-resident` and `raw_check_complete` are FALSE for any VSQ entry with no allocated cflows that is not drained; the `has_exception`/NC carve-out applies only at/after STA.** Homes: `Block §0` fact rows, `PSQ §3.1a/§3.4/§3.8`, `parent §3.4`. |
| **Q-B** | **M2's ledger owner.** Key `reserve_credits` by `vsq_id`, or let the parent's W1 echo own the return? | **Key it: `reserve_credits(tid, [(vsq_id, nsLsElem)])`.** The PSQ already keys everything else on `vsq_id`; a second owner re-creates the R2 two-owner problem. Requires an **ADR §15 R1 amendment** (the ruling's own text assumes the key exists). |
| **Q-C** | **M3's free producer.** Vacuous VSQ-internal free, or does the parent/PSQ fire `uop_drained` for a placeholder? | **VSQ-internal vacuous free**, on the retire edge, with the dealloc accounting kept distinct. `uop_drained` stays strictly "the PSQ popped a real entry" (it is what settles `retire_ready` — overloading it with a no-pop case weakens that). |
| **Q-D** | **M4's shape carrier.** Shape fields on the vector execute ports, or a retained record + declared read surface? | **Port fields** (the `g-18` dispatch-latched-extension precedent; Q-2 already rules shape is not a register value, and G-11's leak closure survives). Correct the three "role discharged at accept" claims either way. |
| **Q-E** | **M5's tag.** A line-index bit in the ADR-0022 tag, or are the two translates cross-cycle? | **Cross-cycle, and say so.** The census already justifies `DTLBPorts = 7` on the cross-cycle reading; changing the tag space costs `ReqTagW` and touches ADR 0022. Fix the "collects both at s1" clause. |
| **Q-F** | **M6's bound.** Widen `write_addr` to a per-uop list, or rule the s1 drain 1/cycle? | **Widen** (the `reserve_credits`/`forward_query` pattern is already the set's convention for multi-slot calls). |

Plus three **authority** reconciliations only I can make (no sub-agent may touch the ADR): the `W4a`/`W4b` attribution sentence in §17; the `ORBSize` §2.3-vs-§17 conflict; the §13 R5 reword §14 G-6 already ordered. And one **record** decision: whether to inline the Q1–Q40 list.

---

## 6. Proposed plan

The six reviews agree on the sequencing and so do I. **But the most important recommendation is about the *delivery unit*, not the order** — see §7.

**Pass-1 — the authority (ADR 0043), before anything else.** *Rationale: everything downstream is checked against this document; until it is self-consistent, spec edits chase a moving target.*
§13 R5 reword (V7); the three `UnalignQueue` tombstones; the `W4a`/`W4b` sentence; the `ORBSize` §2.3/§17 reconciliation; the Status line corrected to the honest state (sections applied except the named; N open presentations; one admitted fix half-applied); the G-n/g-n case collisions; the Q1–Q40 enumeration (or an explicit "Q-numbers carry no independent force" statement); `G-13` marked superseded by §15 R4.

**Pass-2 — the six MECH items (Q-A…Q-F), one edit each, in the same edit as their SEAM consumers.** §4.1 + §4.2 together, because a payload fix without its producer is exactly how this class is born.

**Pass-3 — the REGISTER sweep (~21 sites)**, keyed on *register-vs-body agreement*, not on struck-identifier greps. This is the pass that must **not** be per-file.

**Pass-4 — the record layer**: CONTEXT's 8 records, the plan-set's completion status, deletion of the numeric attestations, the missing `test_backward_bus_sq.py` obligation (or retract the claim), and marking `lsqv2-final-2026-10-06/`'s panels superseded (they review the pre-wave-2 state and are being cited as current).

**Pass-5 — compliance**: the change-history sweep and the 7 unbounded walks.

**Then** a fresh review **and only then** Batch-1. Batch-1's Lane-A (LQSupport/VLQ/RAR/RAW) has no MECH item against it; it can start in parallel if you want.

---

## 7. What I am not doing, and why

**Not a seventh per-file pass.** R1 §7.1 names the correct unit and I accept it: **a ruling should be delivered as a per-ruling checklist, not a per-file wave.**

The evidence is now overwhelming. The `§8-register-vs-body` class was **diagnosed in wave-2**, and wave-3's remedy was another per-file pass — so the class **recurred**, at 21 sites, one generation later. A per-file wave guarantees only that *every file was read by someone*; it guarantees nothing about *every ruling reaching its homes*. The same root produces R3's **F-13** (Q1–Q40 not enumerable): **ADR 0043 has no machine-checkable responsibility matrix.**

Two concrete consequences:

1. Each ruling in the ADR gains a **"must appear in" file list**, and the pass is delivered and verified per ruling.
2. Two **mechanical gates** before any further "closed" claim: a **live-open-flag census** (grep for open markers *and* for staleness against the ruling — the sweep that missed these hunts identifier spellings, while the residue is *semantic status under a surviving flag-id*), and the **W-row seam matrix** (R4 reports it caught 6 of its 12 route/carrier C1s — the demonstrated unit).

**Not re-certifying the numeric attestations.** Four of seven are false and two are unachievable. Delete them; a claim that cannot be true is worse than no claim.

**Not treating the volume as progress.** R1: 154 rows; R2: ~150; R3: 97; R4: ~46; R6: ~20. That is not five times the trouble — it is one invariant failing five times, in five different vocabularies. The architecture has survived every review unchanged; the composition keeps failing. Each wave's defects are smaller and more local than the last, and this one is the first where **no review re-opened a settled mechanism** — six passes, zero mechanism reversals.

---

*Docs-only response. Nothing outside `docs/reviews/` was modified; no spec, ADR, CONTEXT or model file was touched. All line numbers are `eabc1d9e62`.*

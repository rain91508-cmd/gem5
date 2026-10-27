# B2 — Store-side structure fidelity (PSQ / ORB / NSQ / VSQ)

Unit B2 of the `pyo3-debug` independent review (`_lsqv2_independent_2026-10-14`).
Scope: the 15 `LSQv2_*.md` specs under `src/cpu/pyo3/docs/block_spec_cl/`.
Authoritative mandate source: A1 / A2 / A3 / A4 ruling catalogs only (verbatim `Homes:` + `asserts:`).
No simulation, no `status.md`, no `tools/diag/*_census.py`, no pre-existing review output.

Aliases used below: **Block** = `LSQv2_Block_Spec.md`, **PSQ** = `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`,
**VSQ** = `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`, **Parent** = `LSQv2_LSQParentCL_SubBlock_Spec.md`,
**LQSupport** = `LSQv2_LQSupport_SubBlock_Spec.md`, **LRQ** = `LSQv2_LoadQueueReplay_SubBlock_Spec.md`,
**RAW** = `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, **StoreUnit** = `LSQv2_StoreUnit_SubBlock_Spec.md`,
**VectorLSQ** = `LSQv2_VectorLSQ_SubBlock_Spec.md`, **TB** = `LSQv2_TestbenchInjection_Spec.md`.

---

## 1. Per-ruling verdict table

Verdict vocabulary: **P+C** = present-and-correct · **P-WR** = present-but-wrong-row ·
**P-S** = present-but-stale · **PART** = partial · **ABS** = absent.

| # | Ruling (catalog id) | Homes checked (catalog floor, extended) | Verdict | Deciding line |
|---|---|---|---|---|
| 1 | §2 PSQ free-list / dispatch reserves `nsLsElem` / STA releases `nsLsElem − psLsElem` (RC-A1-06) | PSQ, StoreUnit, Parent, Block, LQSupport, VectorLSQ | **P+C** | PSQ:98 `free_credits` row: "`reserve_credits` (−`nsLsElem`, **keyed `vsq_id`** — §20 M2), STA allocation path (release `nsLsElem − psLsElem`, **once, at the call that BEGINS the uop's allocation** — §20 M6(a))" |
| 2 | §2 masked-off / skipped flows allocate NOTHING (RC-A1-08) | PSQ, StoreUnit, LoadUnit, **LRQ**, MergeBuffer, Block, VectorLSQ | **PART** | PSQ:214 "masked-off flows never allocate"; LoadUnit §3.1a #1 "Masked-off flows … generate **no cflow and no LRQ entry**"; **LRQ: no statement anywhere** (see F5) |
| 3 | §2 `dest_vec_reg` on the alloc slot (RC-A1-09 / B-5) | MergeBuffer, Block, VectorLSQ, Parent W1 | **P+C** | MergeBuffer:46 `alloc_slot` payload `(… seqnum, dest_vec_reg, nsLsElem, …)`; MergeBuffer:65 field row `dest_vec_reg` \| — \| `alloc_slot` (only); Parent:54 "for a VECTOR uop the row carries `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}` — this row IS the dispatch echo" |
| 3b | §2 B-9 `VStdEntries` bound / B-10 record bound | Block, StoreUnit | **P+C** | Block:182 `vstd (StoreUnit) \| VStdEntries \| 8`; StoreUnit:170 `vstd[u]` latched once per uop; `reg_offset` appears only inside a strike note (Block:360) |
| 4 | §2.3 / ORBSize: size formula vs rationale (RC-A1-07, RC-A2-29) | Block §2.2/§2.4/§2.6, PSQ §2, LQSupport | **P+C** (PSQ:99 carries both tiers + the G-46 minimal override = 8, self-reconciling; see correction note F1-WD) | Block:247 "`ORBSize = PSQSize/4` **at the parity and scaled tiers** (`MinimalLsqV2Config` takes the ADR §20 G-46 override `ORBSize = PSQSize/2` = 8 …)"; Block:248 "ADR §2.3's 'independent of `PSQSize`' names the **dispatch→STA window** (the rationale …), **not** the number" |
| 5 | §20 G-46 `MinimalLsqV2Config`: ORBSize = PSQSize/2 = 8, pool 20 → 24 (RC-A4-20) | Block §2.2/§2.4/§2.6/§7, PSQ §0/§2/§8 | **P+C** | Block:243 "`MinimalLsqV2Config` satisfies it by the G-46 ORB override (`ORBSize := PSQSize/2 = 8`, pool 24 ≥ 22 … **the former 20 < 22 tension is CLOSED by the override**)"; PSQ:99 carries both tiers + the G-46 minimal override (= 8) in one sentence — see correction note F1-WD |
| 6 | §2a Q5 drain order: VSQ program order; whole link list drained ∧ ORB-empty before free; `storesInFlight` counts allocated cflows (RC-A1-10) | Block, VSQ, PSQ, Parent, StoreUnit | **P+C** | PSQ:198 "Cflow beats issue in **VSQ program order** … `storesInFlight` counts **allocated cflow entries** outstanding — never reserved credits"; PSQ:216 "A VSQ entry is **fully drained** when its whole link list is drained AND freed AND its ORB residency is empty"; Block:219 `DcacheWritePorts` row (K beats) |
| 7 | §3 VSQ-id + pre-computed age matrix; linked entries (RC-A1-11) | PSQ, VSQ, Block, RAW, LoadUnit | **P+C** | VSQ:59 "`age_matrix(a, b)` … **This structure is its HOME (M6)**"; PSQ:120 "`vsq_id` / `link_next` … **The head of the list is NOT here — the VSQ entry holds it**"; VSQ:81 `entries[i].link_head`; PSQ:75 `link_head[vsq_id]` writer paragraph |
| 8 | §20 G-18 `(n+2)`-bit serial age key; stale target never compared (RC-A3-18) | Block §0/§2, VSQ §1/§1.3/§3.3b/§8, LRQ, RAW, RAR, StoreSetCL | **P+C** | Block:126 "`VSQIdW` \| `IdxW(VSQSize) + 2` (`= n + 2`, so `m`)"; VSQ:30 "modulo-`2^m` sequence number with **`m = VsIdxW + 2`** (`VSQSize = 128` ⇒ `n = 7`, `m = 9`)"; VSQ:59 "**A target that is not live is never compared here or at any consumer**"; RAR:105 liveness gate; StoreSetCL:87 "`ss_dep.sq_idx` carries a LIVENESS GATE obligation"; RAW:102 stale-target release arm; LRQ:24 `m = n + 2` |
| 9 | §5 ORB = smart PSQ extension; full bidirectional swap (RC-A1-14) | PSQ, Block, Parent, LQSupport, VSQ | **P+C** | PSQ:226 "**Full bidirectional swap is allowed, including addr-ready evictions**"; Block:51 same + "**PSQ §3.6 carries the rule and its proof**"; LQSupport:43 "the ORB POLICY is PSQ §3.6's, the ORB's normative home … this lib supplies only the slot-id **PRIMITIVE**" |
| 10 | §5 visibility frontier (RC-A1-15) | Block, PSQ, Parent, LoadUnit, RAW, VSQ, LRQ | **P+C** | Block:81 I18 canonical (with `sta_done`); PSQ:257 `visibility` bullet; Parent:169 publication row; LoadUnit:161 struck (R5 re-scope, correct); LRQ:119 struck |
| 11 | §5 ORB does not forward / does not translate; reader-guard nine sites; free-counter init = PSQ+ORB (RC-A1-16) | PSQ, Block, RAW, RAR, StoreSetCL | **P+C** | PSQ:226 "**ORB entries never forward and never run the STA-time first translation** — 'never translate' is exact only as **no translation path of its own**" (§3.9 re-issue named as the sole path); PSQ:242 nine-site list; PSQ:98 `free_credits` reset `PSQSize + ORBSize` |
| 12 | §6 NSQ vector-only + §20 NSQ HEAD PRIORITY (RC-A1-17, RC-A2-40, RC-A4-02) | PSQ, Parent W1/§3.6, Block, VSQ, VectorLSQ, StoreUnit, LRQ | **P+C** (one spelling drift, F4) | Parent:198 rule 0 "the admission conjunction gains the term **`(NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem)`**"; Parent:198 rule 3 "the sentence '**VSQ full OR NSQ full**' … is **STRUCK**"; Parent:199 "STA+STD halves promote together"; VectorLSQ §3.1 #2 full conjunction; VSQ:97 same; LRQ:200 "No load-side NSQ, no load-side ORB" |
| 13 | §20 G-26 drain cursor DEFERS on a parked node (RC-A3-26) | PSQ §3.5/§6, Block §7 | **P+C** | PSQ:200 "**The cursor DEFERS a parked link node; it never stalls on one (ADR §20 G-26)** … **defers** — rather than blocks — on ORB-resident or stale/Nacked nodes"; Block:597 G-26 test row |
| 14 | §12 R1 `sq_snap` pre-own-reserve (RC-A1-57) | Block, LoadUnit, VSQ, RAW, Parent, PSQ, LRQ, StoreUnit | **P+C** | Block:48 "`sq_snap` \| The **VSQ allocation frontier at the instruction's dispatch position, taken BEFORE the instruction's own SQ/LQ halves reserve**"; VSQ:188 §3.3a; RAW:18; LRQ:136; Parent:210 (W18a latch); PSQ:338; StoreUnit:267 |
| 15 | §12 R2 PSQ OWNS `free_credits`; `state_psq_credits` DELETED (RC-A1-58) | Block, PSQ, Parent, LQSupport, VSQ, VLQ, VectorLSQ, StoreUnit, StoreSetCL | **P+C** | PSQ:98 "**The PSQ OWNS it (ADR 0043 §12 R2): this FF is the counter's single storage site.**"; Parent:95 "~~`state_psq_credits`~~ \| — \| **DELETED**"; PSQ:144 "**Single owner**"; LQSupport:20 "**the PSQ owns it and the parent reads it combinationally**"; VSQ:243 "No credit accounting here" |
| 16 | §13 R5 visibility hold (RC-A1-61) | Block, RAW, LRQ, PSQ, Parent, LoadUnit, VSQ, VLQ | **P+C** (one stale restatement, F2) | RAW:19 "the registration condition is **`is_before(visibility_frontier, sq_snap)`** and the release condition is **`is_not_before(visibility_frontier, sq_snap)`**"; RAW:102 release arm; PSQ:257 |
| 17 | §20 M1 `sta_done` conjunct on both retire facts, set at `write_addr` (RC-A2-22) | Block §0, PSQ §1.2/§2/§3.1/§3.4/§3.8, Parent §3.4, RAW, LRQ, StoreSetCL, StoreUnit, VSQ | **P+C** (PSQ/Block/Parent) · **PART** (RAW) | PSQ:184 "**`cflow-resident`**: true ⟺ **`sta_done[vsq_id]`** ∧ every cflow linked to the VSQ entry holds a **real PSQ entry**"; PSQ:81 "**SET by this structure at the `write_addr` edge**"; Block:255 (§2.6) same; **RAW: 0 occurrences of `sta_done`** — see F2 |
| 18 | §20 M2 `reserve_credits` keyed by `vsq_id` (RC-A2-23) | PSQ §1.1/§2/§3.0/§3.7, VSQ §1.1, Parent W1, Block, StoreUnit, VectorLSQ | **P+C** | PSQ:39 "`reserve_credits` \| Dispatch router (W1) \| `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`"; Parent:54 W1 "**keyed by `vsq_id` — payload `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`, ADR §20 M2**"; VSQ §1.1 `enq_alloc` row; PSQ:321 test "assert `reserve_credits`' payload carries the `vsq_id` per slot" |
| 19 | §20 M3 VSQ FREE/DEALLOC takes TWO triggers (RC-A2-24) | VSQ §3.2 #1a/§3.6 #4, PSQ §3.5, Block, Parent | **P+C** | VSQ:106 "**(a) the `uop_drained(tid, vsq_id)` edge — the DRAINABLE class**"; VSQ:107 "**(b) the RETIRE edge — an entry with NO cflow link list**"; VSQ:110 "**Why `uop_drained` is NOT overloaded for case (b)**"; PSQ:221 same + "**This structure makes no change for the placeholder**" |
| 20 | §20 G-1 cancel return = `+1`/entry PLUS latched residual `psLsElem_latched − k` (RC-A3-01) | PSQ §2/§3.0/§3.7/§6/§7, Block, Parent, StoreUnit | **P+C** (PSQ/Block/Parent) · **NIT** (StoreUnit, F8) | PSQ:79 "`psLsElem_latched[vsq_id]` — the G-1 partial-run residual … §3.7's mutator 4 returns **`+1` per allocated entry PLUS `psLsElem_latched − k`**"; PSQ:321 three-branch test |
| 21 | §20 G-2 `drained` = `sta_done ∧ (link list empty ∧ ORB-empty)` + placeholder carve (RC-A3-02) | PSQ §1.2/§3.8, Parent §3.4, Block §0 | **P+C** | PSQ:255 "`drained` is `sta_done ∧ (link list empty ∧ ORB-empty)`, carved out for a zero-cflow placeholder (ADR §20 **G-2**)"; PSQ:250 "but not all four carry it the same way (ADR §20 G-2 corrects the earlier 'all four facts carry it' blanket)". PSQ:200's shorter `drained = link list empty ∧ ORB-empty` is explicitly reconciled at §3.8 ("**the FREE/DEALLOC condition itself is unchanged** — every entry that reaches it already has `sta_done = 1`") — **not** a defect |
| 22 | §20 G-3 `sta_done` cleared at the ADMISSION edge (RC-A3-03) | PSQ §2/§3.0/§6/§7, Block §0/§2.6, VSQ §7 | **P+C** | PSQ:81 "**CLEARED at the ADMISSION EDGE, symmetric with the `nsLsElem_resv[vsq_id]` latch (ADR §20 G-3)** … **FREE/DEALLOC-clear is REJECTED**"; PSQ:360 index row; PSQ:321 two-occupant test |
| 23 | §20 G-21 FREE/DEALLOC FOLLOWS RETIRE (RC-A3-21) | VSQ §3.2/§3.3b/§8, StoreUnit §3.1a/§3.3, PSQ §3.5/§3.8, Block §0/§7, Parent §1.2b/§3.2 | **P+C** | VSQ:114 "**Ordering note — FREE/DEALLOC FOLLOWS RETIRE for every class (ADR §20 G-21, RULED; the former 'CAN pass' heading is struck)**"; VSQ:117 cancel-marked third exit; StoreUnit §3.1a vacuous arm "**gains the retire**" |
| 24 | §20 G-22 PSQ declares itself a second listener of Parent W19 (RC-A3-22) | PSQ §1.1/§3.0, Parent §1.2b W19/§3.2, StoreUnit §3.1a, Block §7 | **P+C** | PSQ:47 "(W19 zero-participation release — **listener, not a callee**) … **this structure is declared the **SECOND LISTENER of the parent's `W19` row** … **no new port, no new producer and no timing change follow**"; Parent:76 "**(+ the PSQ, for the zero-participation credit release)** … the PSQ takes `nsLsElem` from its own admission-keyed `nsLsElem_resv[vsq_id]`" |
| 25 | §20 G-23 clear-at-admission doctrine; `Set / cleared by` column head (RC-A3-23) | VSQ §2/§3.1/§6, PSQ §2, StoreUnit §2, MergeBuffer §2, StoreSetCL §2, VectorLSQ §2, Block §0 | **P+C** | `Set / cleared by` head present in PSQ(4), VSQ(3), Block(2), MergeBuffer(1), StoreSetCL(1), StoreUnit(1), VectorLSQ(1), VLQ(1); `Written by (single writer)` / `Written when` = **0** outside Block §2's own asserts (Block:2 each, struck/asserted); VSQ:98 "the `enq_alloc` carve carries all ten per-occupancy fields, five written and five cleared, ADR §20 G-23" |
| 26 | §20 G-25 ORB age-exchange STANDING + ATOMIC (RC-A3-25) | PSQ §3.6/§0/§6, Block §7, VSQ §0/§6 | **P+C** | PSQ:230 "**the exchange is STANDING, not something a new issue has to trigger … and the exchange is ATOMIC: both free lists are unchanged by it, so no free ORB slot and no external trigger are required**"; Block:51 "**STANDING and ATOMIC (ADR §20 G-25)**"; PSQ:316 `test_orb.py` |
| 27 | §20 G-31 Nacked slot keeps pre-translation fields; `line_idx` DELETED (RC-A4-05) | PSQ §1.1/§2/§3.1/§3.9, StoreUnit §1.2/§3.2, Parent W4, Block §7 | **P+C** | PSQ:41 `write_addr` slot tuple carries `nack`; PSQ:123 "`addrValid` … **except on the `nack:1` arm, which does NOT (ADR §20 G-31 …)**"; PSQ:122 "~~`line_idx`~~ … **DELETED (ADR §20 G-31) — struck row**"; PSQ:319 "a Nacked slot's retry producer retains `vaddr`/`bank_map`/`size`/`cbo_class` … and skips only `line_paddr`/`memory_type`"; live `line_idx` outside struck spans = 0 |

### Homes notes (catalog floor vs. ceiling)

- **RC-A2-29's `must:` home `Block §2.3` is phantom for ORB sizing.** Block's §2.3 is "Ports (v1 scalar values carried unchanged; vector ports are new, V10)" (Block:209) and contains **zero** `ORBSize` occurrences. The rationale/size statement actually lives at Block §2.2:178, §2.4:198 and §2.6:247/248. Not a spec defect — a catalog home error.
- **RC-A1-15's `must:` home "LoadUnit §3.4 names the visibility frontier as a completion gate" is superseded text.** LoadUnit:161 and LRQ:119 are struck by §13 R5 (the I18 load-completion gate is gone). Correct as struck; the live consumer is RAW's registration/release.
- **Legitimate dependents the catalog did not name:** `LSQv2_TestbenchInjection_Spec.md` (§4 capacity/watermark API `occupy_credits`/`prefill_orb`/`prefill_psq`, :115; `test_visibility_frontier_sampler.py`, :164) is a real consumer of the PSQ/ORB/credit structure and carries G-31/G-27/G-46 obligations; `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` carries the G-23 `Set / cleared by` head and the `LQIdW = IdxW(VLQSize)+2` load half of G-18.

---

## 2. Duplication / redundancy questions (asked explicitly)

### 2.1 Credit accounting — is `credits == psq_free_list.free_entries + orb_free_list.free_entries` (or the capacity form) stated normatively in more than one place?

**The premise in the task brief is not borne out.** Only **one** file ever stated it:

| # | File:line | Exact wording | Status |
|---|---|---|---|
| 1 | `LQSupport:45` | "~~**`credits == psq_free_list.free_entries + orb_free_list.free_entries`**~~" | **STRUCK** (coverage-audit C20) |
| 2 | `LQSupport:47` | "the capacity spelling **`credits ≤ psq_free_list.size + orb_free_list.size`** is implied by the dynamic form and is **satisfied by every under-count**" | **STRUCK** as a "corollary of the dynamic form" |
| 3 | `LQSupport:43` (strike-note tail) | "this file asserts only FreeList-primitive properties (§6) **plus the capacity bound `credits ≤ psq_free_list.size + orb_free_list.size`**" | **LIVE claim** |
| 4 | `LQSupport:168` (§8 C20 record) | "this file asserts only FreeList-primitive properties (§6) **plus the capacity bound …**" | **LIVE claim** (duplicate of #3) |
| 5 | `LQSupport:153` (§6 test row, RESCOPED) | "The credit-counter conservation … **and the capacity bound are asserted where the counter lives: PSQ §6 (`test_redirect_clean.py`) / §7, and Block §7 R2's single-owner credit census**" | **LIVE denial** — contradicts #3/#4 |
| 6 | `PSQ:317/318/321` (§6) | "conservation: the post-cancel `free_credits` equals pre-dispatch …"; "**Single-owner census (R2)**: `free_credits` is the only `PSQCredits` storage site"; "zero net drift" | **LIVE normative** — **no free-list relation** |
| 7 | `Block:254` (§2.6) + `Block:624` (§7 R2) | "**Single-owner credits (ADR 0043 §12 R2)**: `PSQCredits` has exactly ONE storage site"; "an FF census/assert that there is exactly ONE `PSQCredits` storage site … credit conservation across admission → STA release → drain frees → squash" | **LIVE normative** — **no free-list relation** |

Neither `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` nor `LSQv2_LSQParentCL_SubBlock_Spec.md` contains any
`credits == …` / `credits ≤ …` string (grep for `credits == ` returns only `LQSupport:45`). `Parent:45` names
`free_credits` only as the read operand of the admission test.

**Can they drift? Yes — and they already have.** `LQSupport:43`/`:168` claim the capacity bound as this file's
assertion; `LQSupport:153` re-assigns it to PSQ §6/§7 and Block §7 R2; PSQ §6/§7 and Block §7 R2 actually assert
only *single-owner* + *zero-net-drift* + *exactly four mutators* and **never state a credit↔free-list relation at
all**. Net effect: after C20 the set has **no live invariant tying `free_credits` to `psq_free_list`/`orb_free_list`
occupancy** — the capacity bound is orphaned (finding **F3**), and the undeclared symbol `free_entries` survives
only inside the struck text (the declared spelling is `free_slot_cnt`, `LQSupport:32`).

### 2.2 Is there exactly one owner for `free_credits`?

**Yes — the PSQ.** Every occurrence, classified:

| File | Role | Evidence |
|---|---|---|
| `PSQ` (27) | **OWNER + sole mutator set** | `:98` "**The PSQ OWNS it … this FF is the counter's single storage site**"; `:144` "**Single owner**"; `:146` "**The list is exhaustive**" (four mutators) |
| `Block` (18) | declares the ownership, does not hold | `:39`, `:179`, `:254`, `:624` |
| `Parent` (22) | **reads combinationally**, holds no FF | `:45` "PSQ `free_credits` (the `PSQCredits` counter — PSQ-owned, ADR 0043 §12 R2)"; `:95` `~~state_psq_credits~~` **DELETED**; `:112` seeds `avail` from the combinational read |
| `LQSupport` (7) | disclaims | `:20`, `:43`, `:140` "The `PSQCredits` counter is not here" |
| `VSQ` (8) | disclaims | `:243` "**No credit accounting here**"; `:293` R2 index row |
| `VectorLSQ` (1) | names it as the single counter | `:114` "**from the PSQ's `free_credits`** — the single counter" |
| `RAW` (1), `StoreSetCL` (1) | read-only cross-ref (the parent's mesh row) | `RAW:32`, `StoreSetCL:167` |
| `TB` (5) | **test-only watermark knob, explicitly not a mutator** | `:115` "`occupy_credits(k)` … **Test-only initial-state knobs**: they change the **watermark**, never the functional path … the DUT's own mutators … remain the only credit arithmetic the assertions observe" |

No file other than the PSQ mutates it; `state_psq_credits` appears only in strikes (`Parent:95`, `Block:747`).
**Verdict: single owner, clean.** The residual risk is not ownership but the orphaned invariant of §2.1.

### 2.3 Visibility frontier — one owner?

- **Canonical definition:** `Block:81` (I18), and it **does** carry `sta_done`.
- **Fact producer:** `PSQ §1.2`/`§3.4`/`§3.8` (PSQ:257 defines the `visibility` pointer; PSQ:184/185 define the two facts).
- **Publisher (read-not-owned):** `Parent:169`.
- **Consumers that re-state it:** `RAW:19/65/102` (predicate restated **without** `sta_done`), `VSQ:182` (Lemma V), `LRQ:137`.

**Verdict: one owner, two canonical spellings — they have drifted (finding F2).**

### 2.4 ORB swap-in / swap-out rule — one owner?

- **Normative home:** `PSQ §3.6` (promote-oldest / evict-youngest, the STANDING+ATOMIC exchange, the nine-site reader-guard, the proof).
- `Block:51` restates it but explicitly defers: "**PSQ §3.6 carries the rule and its proof**".
- `LQSupport:43` explicitly defers: "**the ORB POLICY is PSQ §3.6's, the ORB's normative home** … this lib supplies only the slot-id **PRIMITIVE**".
- `PSQ:0`, `PSQ:8 §368` index rows point at §3.6.

**Verdict: exactly one owner; no drift. Clean.**

### 2.5 NSQ promotion rule — one owner?

- **Normative home:** `Parent §3.6` (rule 0 head priority POST-TAKE, rule 1 vector-only, rule 2 promotion in VSQ order + STA/STD together, rule 3 the struck slogan).
- Restatements: `Block:52` (NSQ row), `VSQ:18` + `VSQ:97` (admission conjunction), `VectorLSQ §3.1 #2` (admission gate), `PSQ:39/140` (the promotion edge as a `reserve_credits` call site only).
- Spelling drift: `Block:52`'s stall-negation third disjunct uses `credits < nsLsElem`; `Parent:198` uses `avail < nsLsElem` (finding **F4**).

**Verdict: one owner, three restatements, one live spelling drift.**

---

## 3. Severity-ranked findings

| Sev | Ruling | File:line | Finding |
|---|---|---|---|
| ~~**MINOR**~~ **WITHDRAWN (false positive)** | §2.3 / ORBSize, §20 G-46 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:99` | **CORRECTION:** Direct read of PSQ:99 shows the value list carries BOTH tiers in one self-reconciling sentence — "`ORBSize = PSQSize/4` … 16 parity / 4 scaled — … the minimal-tier override `ORBSize = PSQSize/2` = 8 (ADR §20 **G-46** … parity/scaled keep `PSQSize/4`)". PSQ §0 (:27) and §8 (:381) independently state the same 16-parity / 8-minimal split. **No contradiction exists; this finding is withdrawn.** (Residual readability tracked as B6-2.) |
| **MINOR** | §13 R5 as amended by §20 M1 | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:19-21, 65, 102` | RAW — a `must` home of §13 R5 and a `should` home of M1 — has **0** occurrences of `sta_done`; its three local restatements of the I18 visibility condition ("neither (PSQ-resident ∧ its RAW check complete) nor drained") omit the `sta_done` conjunct that `Block:81`, `PSQ:54` and `PSQ:255` all carry, so the consumer-side spelling is the pre-M1 one. |
| **MINOR** | §12 R2 / credit accounting (duplication) | `LSQv2_LQSupport_SubBlock_Spec.md:43, 153, 168` | The capacity form `credits ≤ psq_free_list.size + orb_free_list.size` is claimed as this file's assertion at §1.1a (:43) and §8 (:168) but is re-assigned to PSQ §6/§7 and Block §7 R2 by §6's RESCOPED row (:153) — and neither PSQ nor Block ever states it; after C20 struck the equality the credit↔free-list relation has **no owner anywhere in the set**. |
| **MINOR** | §6 / §20 NSQ head priority (G-27/G-28) | `LSQv2_Block_Spec.md:52` vs `LSQv2_LSQParentCL_SubBlock_Spec.md:198` | Block §0's stall-negation spells its third disjunct `(credits < nsLsElem ∧ NSQ-full)` (a raw combinational read of `free_credits`), while Parent §3.6 rule 3 and §3.1 #2 spell it `(avail < nsLsElem ∧ NSQ-full)` — the operand G-27 rules must be used; the two normative statements of the same negation differ. |
| **MINOR** | §2 masked-off flows allocate nothing | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (whole file) | The LRQ — a `must` home of RC-A1-08 — never states that a masked-off flow generates no cflow and no LRQ entry (its only `mask` hits are `free_mask`/`pending-free mask`); the rule exists at `LoadUnit §3.1a #1` and `VectorLSQ:102` but the allocation home itself is silent. |
| **NIT** | §3 / §20 G-18 width home | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:30` | `VsIdxW = ceil(log2(VSQSize))` is a local width definition, breaching Block §2's "one width home" rule (`Block:657`); `RAW:37` records the identical removal for `RawIdxW` and the VSQ was not swept. |
| **NIT** | §12 R2 / the four mutators | `LSQv2_TestbenchInjection_Spec.md:115` | The four mutators are attributed to "**ADR §20 M2's four**"; M2 only keys `reserve_credits` by `vsq_id` — the four-mutator list is §12 R2 / PSQ §3.0. |
| **NIT** | §20 G-1 `psLsElem_latched` | `LSQv2_StoreUnit_SubBlock_Spec.md` (whole file) | `psLsElem_latched` has 0 occurrences in StoreUnit although StoreUnit §1/§4 is G-1's `should` home; the field is PSQ-internal so no mechanism is missing, but the home is unlanded. |

---

## 4. Counts

- Rulings owned and checked: **27** (§2 ×3, §2.3/ORBSize, §20 G-46, §2a Q5, §3, §20 G-18, §5 ×3, §6/NSQ ×2, §20 G-26, §12 R1, §12 R2, §13 R5, §20 M1, M2, M3, G-1, G-2, G-3, G-21, G-22, G-23, G-25, G-31).
- Verdicts: **P+C 24** · **P-S 1** · **PART 2**.
- Findings: **0 BLOCKER · 0 MAJOR · 4 MINOR · 3 NIT** (7 total). Finding F1 above was withdrawn as a verified false positive (direct read of PSQ:99 shows both tiers + the G-46 override = 8 in one self-reconciling sentence); the row-level count below is updated accordingly.
- Row-level defects found: **0** (the PSQ:99 ORBSize value list carries both the base tier `PSQSize/4` and the G-46 minimal-tier override `PSQSize/2 = 8` in a single self-reconciling sentence; the prior F1 was a partial-read false positive, now withdrawn).

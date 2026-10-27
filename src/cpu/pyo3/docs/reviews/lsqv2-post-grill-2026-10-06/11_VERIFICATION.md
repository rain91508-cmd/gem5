# 11 — VERIFICATION AUDIT of the panel's high-severity claims (HEAD `eabc1d9e62`)

Scope: independent confirmation/refutation of 13 claims against the **raw spec text** and
**ADR 0043** only. Panel reports were used as the source of the *claims*, never as evidence.
Method per claim: open the cited `file:line`, read its neighbourhood, run the cited greps.

Rule applied throughout (per `.qoder/skills/pyo3-debug/IMPORTANT.md`): a statement that is a
**supersession note** ("~~[g-X]~~ — CLOSED by ADR §Y") is **not** a finding; a **live normative
sentence** that contradicts the binding ruling **is**. Several sites are **hybrid** (a CLOSED
header with a live stale body) — those are called out explicitly below.

**Tally: 12 CONFIRMED, 1 PARTIAL (claim 12), 0 REFUTED.** Sub-sites that are panel false
positives are listed inside claims 4, 7 and 12.

---

## Claim 1 — BLK-01 `is_before`/`is_not_before` direction at `LSQv2_Block_Spec.md:57`

**VERDICT: CONFIRMED.**

(a) `block_spec_cl/LSQv2_Block_Spec.md:57` (live §0 vocabulary row, self-declared "the set's ONLY
definition"):
> `is_before(a, b)` ≡ `0 < ((a − b) mod 2·N) < N` — `a` is strictly **older** than `b`

and in the same row: "`is_not_before(a, b) := ¬is_before(a, b)` — `a` is at-or-younger-than `b`".

(b) `superpowers/o3_execute/adr/0042-seqnum-age-keys-positions.md:82`:
> half-range rule `0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize`

0042's subtraction is **newer − older** (sq_snap is the younger snapshot, store_sq_alloc the older
entry). Block:57's row claims to state "the same form ADR 0042 §'HW shape' states as
`0 < ((a − b) mod 2·N) < N`" while assigning `a` the **older** operand — i.e. the operand order is
inverted relative to 0042 and relative to its own gloss.

(c) Worked example, frontier=3, sq_snap=5, N=8 (modulus 16):
- Spec's literal formula: `is_before(3,5)` = `0 < ((3−5) mod 16)=14 < 8` = **false** ⇒
  **`is_not_before(3,5)` = TRUE**.
- 0042 direction: `is_before(3,5)` = `0 < ((5−3) mod 16)=2 < 8` = **true** ⇒
  **`is_not_before(3,5)` = FALSE**.
- The row's own prose ("`is_not_before(frontier, sq_snap)` reads 'the frontier has advanced **to or
  past** sq_snap'") gives **FALSE** for frontier 3 vs reference 5 (3 has not passed 5).
So the **literal formula is the only reading that returns TRUE**, and it contradicts both the
prose gloss and ADR 0042. Every consumer written `is_not_before(<frontier>, <reference>)` —
`C_ST`/`C_SMF`/`C_MA`/AMO-DRAIN wakes — fires a cycle early/late inverted under the formula.

(d) Set-wide consumption: `is_before` = **39** occurrences, `is_not_before` = **75**, in **11 of the
15 files** (Block 13/26, RAW 17/11, LRQ 5/15, RAR 2/1, PSQ 1/3, VSQ 1/4, LoadUnit 0/4, parent 0/5,
StoreSet 0/2, VLQ 0/3, LQSupport 0/1). Total 114 predicate uses (plus 27 `is_after`, a distinct
predicate). The row's own self-attestation "~71 uses set-wide, ~21 as `is_before`, ~37 as
`is_not_before`" is **understated by ~2×** (and is repeated at `LSQv2_Block_Spec.md:685`).

(e) No other file **re-defines** the predicate. `LSQv2_LoadQueueRAW_SubBlock_Spec.md:23` **repeats
the identical inverted formula** ("`is_before(a,b)` ≡ `0 < ((a−b) mod 2N) < N`, `a` strictly
*older*"), so the defect has a second normative restatement site;
`LSQv2_LoadQueueReplay_SubBlock_Spec.md:24` and `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:117` cite
the Block row without a formula.

**Consolidated-report meaning:** BLK-01 stands as a BLOCKER — one live §0 definition, direction
inverted against its own gloss and ADR 0042, with a duplicated inverted formula at RAW:23 and 114
consumer uses.

---

## Claim 2 — VSQ-1: no free producer for a zero-cflow (placeholder) VSQ entry

**VERDICT: CONFIRMED.**

- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:103` (§3.2 #1a):
> this structure advances `state_dealloc_ptr` past every entry whose **`uop_drained(tid, vsq_id)`** edge has fired (ADR §16 `g-P5` — the PSQ's drain pop is the source …)

- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:171` (§3.6 #4):
> Under R4 a placeholder has no cflow link list to drain, so its free condition is `link list empty (vacuous) ∧ freed (vacuous) ∧ ORB-empty (never resident)` — i.e. the free step (§3.2 #1a) completes in the same cycle the retire fires

Producer search, set-wide (`uop_drained` = 14 lines/6 files): the **only** producer is the PSQ drain
pop — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:175` ("A VSQ entry with several cflows fires once
per entry, on the pop of the **last** of its link list"), routed by parent W20
(`LSQv2_LSQParentCL_SubBlock_Spec.md:78`), which itself states the consequence: "without it the
VSQ's dealloc step … **has no producer** for the drained fact". A placeholder has **no pop at all**:
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:171` — "~~barrier~~ / ~~vec_inactive~~ no-op-pop classes
are **DELETED**"; VSQ:84 (`state_dealloc_ptr` "driven by the PSQ's `uop_drained` edge"); VSQ:198
("the edge arrives the cycle after the PSQ's **last pop**").

Is any other rule the producer? No. §3.2 #1b's RETIRE walk "**Do NOT clear `allocated` here** (R4)"
(`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:121` region); the parent's placeholder row
(`LSQv2_LSQParentCL_SubBlock_Spec.md:110` §3.1 #1b) covers insert/routing only; `test_barrier_placeholder.py`
(VSQ:220) tests entry shape, not the free. The only "no cflows ⇒ free immediately" text **is**
VSQ:171's assertion — an outcome claim with no carrier. VSQ:105–109 even names the case ("a **pure
placeholder** (zero cflows) … whose vacuous free §3.6 #4 already names") without adding a producer.
Residual contradiction: §4.1 step 2a still reads "advance `state_dealloc_ptr` past the entries whose
**PSQ drained fact is set**" — the combinational read that :103/:78 declare SUPERSEDED.

ADR coverage: §10 companion (4) rules only that "a processed barrier **retires** with its rob_idx —
no pop exists"; §16 g-P5 rules the drained-fact carrier as a **pop-fired edge**; §19 g-10 rules only
the `barrier_processed` **setter**. **No ADR section rules the free path of a PSQ-credit-less
placeholder.**

**Consolidated-report meaning:** VSQ-1 stands as a BLOCKER — a zero-cflow entry can never clear
`allocated`, so `state_dealloc_ptr`/`vsq_free`/the `drain` frontier and StoreSet row 8b wedge at the
first processed FENCE.

---

## Claim 3 — LDU-1: `LoadToDCacheReq` lacks the ruled bank-address (byte-key) half of G-2

**VERDICT: CONFIRMED, with one precision correction (the read **width** half did land; the
**byte-key** half did not).**

- `LSQv2_LoadUnit_SubBlock_Spec.md:72`:
> `LoadToDCacheReq(paddr, size, idx, is_frag1, memory_type)` (E3) — **one beat per cflow**

- `LSQv2_Block_Spec.md:279` vs `:280` (frozen-port table):
> 279: `LoadToDCacheReq(phys_addr, size, data_out?, idx, is_frag1, memory_type)` … **the D-Cache data width is `VLEN`** (ADR §14 G-2)
> 280: `StoreToDCacheReq(phys_addr, size, data, **bank_map**, cbo_type, idx, is_frag1, memory_type)` — … `bank_map` is the per-byte bank-address map — the byte-key set — so ONE cflow beat rides ONE call

ADR §14 G-2 is itself store-worded for the key set ("`StoreToDCacheReq` gains a `VLENB`-wide
beat-data field + the per-byte bank-address map") and extends to the read side only "the D-Cache
read/write data **width** … `LoadToDCacheReq` widens symmetrically". `LSQv2_Block_Spec.md:306`
repeats exactly that asymmetry ("the D-Cache data width is `VLEN`, **and the store request** carries
a `VLENB`-wide beat plus its per-byte bank map"). The response `LoadDCacheResp(idx, is_frag1, data,
fault)` (Block:275) carries no key either, and `size` cannot express per-bank selection
(LoadUnit:125: the vector pass uses "the cflow's **byte set** (not a per-flow `size`)").

Every `[g-5] CLOSED` tombstone rests on the **write** half only:
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:315`, `LSQv2_StoreUnit_SubBlock_Spec.md:292`,
`LSQv2_MergeBuffer_SubBlock_Spec.md:226`, `LSQv2_TestbenchInjection_Spec.md:111` and `:22`,
`LSQv2_Block_Spec.md:695` — each names "**`StoreToDCacheReq`** gains … the per-byte bank-address
map", with at most the parenthetical "(`LoadToDCacheReq` widens symmetrically)".

Mitigating fact (does **not** close the gap): the LoadUnit **does** hold the cflow's bank map
locally — `LSQv2_LoadQueueReplay_SubBlock_Spec.md:87` (`mb_link` = `{mb_index, bank_map}`) and `:86`
(`resolved_addr` = "VA + line PA + bank_map"), consumed at LoadUnit:118/#4 for the return-beat
scatter. That makes the **reverse** mapping available to the LSQ; it does not tell the D-Cache which
line position to read per bank, which is what a VLENB-wide read beat requires.

**Consolidated-report meaning:** LDU-1 stands as a BLOCKER for vector cflow **reads**, but state it
precisely: G-2's width clause is applied to `LoadToDCacheReq` (Block:279), its **byte-key** clause is
not; "unimplementable one-beat-per-cflow on reads" is the consequence, and the fix is a read-side
key field (or an explicit "read returns the whole line" rule) — neither exists in the text.

---

## Claim 4 — CC-1/SET-1: ADR §18 `g-9` vs live "do not invent a name, address or default"

**VERDICT: CONFIRMED.** Binding text: ADR §18 g-9 — "`slvpredctl.VEC_LFST_ENABLE` = **bit 9** …
(`0x5C2` …), reset value **0** … StoreSetCL §5 gains the interface row". The value **is** applied at
`LSQv2_StoreSetCL_SubBlock_Spec.md:149` (first half) and `:204`, and at `LSQv2_Block_Spec.md:213`
("Identity now RULED (ADR §18 `g-9`)"). Ruling per cited line:

| Site | Ruling |
|---|---|
| `:20` | **LIVE stale.** "existence ruled by §9, **name/address/default NOT ruled** — [g-9]" |
| `:25` | **LIVE stale** (and self-contradicting — its own opening says "the grill CLOSED four"): "The **one flag that remains open is `[g-9]`** … it stays flagged and **no name, address or default is invented** (§5, §8)" |
| `:45` | **CLAIM-MISSTATED.** The `alloc_store` row only *cites* the id ("a config parameter, Block §2.3 [g-9]"); it issues no "not ruled" instruction. Stale citation, not a contradiction. |
| `:149` | **LIVE contradiction inside one bullet.** Opens "RULED at ADR §18 `g-9`: `slvpredctl.VEC_LFST_ENABLE` = bit 9 …" and closes "**RE-VERIFIED … and STILL OPEN** … `[g-9]` therefore **remains open and is this spec's only open flag** … **Do not invent a name, address or default.**" |
| `:182` | **LIVE stale** (§7 row, present-tense): "ADR §9 CSR scope **confirmed as existence-only** … name/address/default are [g-9] … — **no value invented**" |
| `:184` | **LIVE stale** (§7 grill-pass row): "**`[g-9]` — LEFT OPEN (see §8):** … the flag stays and nothing is invented" |
| `:189` | **LIVE stale narrative** (§8 opener): "`[g-9]` is the ONE flag that survives, and it survives because the grill did not rule it" |
| `:190` | **Supersession note — legitimate header** ("[g-9 — CLOSED: RULED by ADR §18 …]"), **but with a live stale tail**: "This is an architect parameterization ruling, not a spec fix … **no name, address or default is invented here** (§5)". Do **not** report the header; report the tail only. |

Second half (the §18 interface-row requirement): **REFUTED as applied — i.e. genuinely missing.**
`VEC_LFST_ENABLE` occurs in this file **once**, at `:204`. There is **no** config-input row in
§1.0's contract table (`:34–:38`), §1.1 (`:42–:49`) or §1.2 (`:53–:55`); §5:149 is a design-note
bullet, not an interface row. And `LSQv2_StoreSetCL_SubBlock_Spec.md:59` (§1.3) says:
> `check_inst` is the only combinational surface.

which directly contradicts §18's "the LSQ reads one bit, **combinationally**, as a **static
configuration input** (`VEC_LFST_ENABLE`) on the StoreSetCL".

**Consolidated-report meaning:** CC-1/SET-1 stands as a BLOCKER on two counts — six live stale
"do-not-invent" instructions (drop :45 and the :190 header) **and** the §18 combinational
config-input row was never added, with §1.3:59 actively forbidding it.

---

## Claim 5 — CC-4/PST-1: §15 R4 `nsLsElem = 2` vs a live "1-credit" scalar store

**VERDICT: CONFIRMED**, and parent:175 is the **only** live spec site.

- `LSQv2_LSQParentCL_SubBlock_Spec.md:175` (§3.6 NSQ rule 1) — **LIVE stale**:
> Scalar stores that fail the **1-credit reservation** stall their (scalar, separate) IQ's dispatch path instead

  The same file's §3.1 #1 (`:109`) is correct and tombstones the old text: "The former '1 PSQCredit
  / `nsLsElem = 1`' text predated R4 and contradicted Block §6.4/§6.5 and PSQ §8".
- `superpowers/o3_execute/CONTEXT.md:624` — **LIVE stale**: "scalar stores that fail the **1-credit
  reservation** stall …". The line's only supersession marker is `[Superseded clause retained for
  history.]`, which sits **after** the VLD-NSQ withdrawal sentence and not before the credit clause.
- `superpowers/o3_execute/CONTEXT.md:712` — **LIVE stale**: "**Scalar stores need 1 credit**;
  counter=0 stalls the scalar IQ path".

Set-wide census, stale-value occurrences (`1`-credit / `nsLsElem = 1` for a store):

| Site | Classification |
|---|---|
| parent `:175` | **LIVE — real finding** |
| CONTEXT `:624`, `:712` | **LIVE — real finding** |
| parent `:109` | **Supersession note** (quotes the struck form) — not a finding |
| PSQ `:112` "one credit per freed entry" | **False positive** — different quantity (drain `+1`/entry) |
| VectorLSQ `:81` | **False positive** — substring artifact of `nsLsElem = 128` |

Live correct-value (`nsLsElem = 2` / "two" for a scalar store) census: `LSQv2_Block_Spec.md:37` (§0
definition), `:60`, `:63` (I1), `:87`, `:227`, `:491` (§6.4 step 1), `:563` (§7 obligation);
`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:18`, `:78`, `:95` (live) + `:242` (§7 delta note);
`LSQv2_LSQParentCL_SubBlock_Spec.md:109` (live, with tombstone); `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:112`
(live), `:290` (§7 delta note). No spec states a **numeric** `1` for a store reservation other than
parent:175.

**Consolidated-report meaning:** CC-4/PST-1 stands as HIGH: ADR §19's own claim ("the parent's
admission text still said scalar `nsLsElem = 1` … fixed") landed at parent:109 only; parent §3.6
rule 1 and both CONTEXT term records remain at 1.

---

## Claim 6 — CC-2/SU-5: site-3 deferred RAW fire attributed to `W4a` instead of `W4b`

**VERDICT: CONFIRMED** (with the ADR's own contribution noted).

Parent rows: `LSQv2_LSQParentCL_SubBlock_Spec.md:79` (**W4a**) = "PSQ/ORB entry-driven
re-translation → DTLB … **Distinct from W16's TLBI event … and from W4's SU→RAW/PSQ edge**";
`:80` (**W4b**) =
> | **W4b** | **PSQ §3.9 deferred fire → RAW** (the third `store_addr_writeback` fire site) | **`store_addr_writeback(vsq_id, paddr(line), byte_present, whole_line)`** …

Misattributing sites (cite W4a for the PSQ's RAW fires):
1. `LSQv2_StoreUnit_SubBlock_Spec.md:82` — "The **formal W-row attribution** of the PSQ's two fires is settled by the parent's **NEW row `W4a`** … site 2's promotion fire and site 3's deferred fire";
2. `:134` — "the W-row attribution is the parent's `W4a`";
3. `:299` — "**now RULED: the parent's `W4a`**";
   StoreUnit contains **zero** `W4b` occurrences.
4. The parent **contradicts itself**: `:58` (W4 row) — "the PSQ's two RAW fires (site 2 at
   promotion, site 3 at the §3.9 deferred fire) ride **W4a** below" — while `:79` (W4a) is the TLB
   row and `:80` (W4b) is the deferred fire. Parent:79 contains **no** "site 2/site 3/TWO RAW fires"
   text (verified by direct grep of that line).
5. `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:258` ("the PSQ's two RAW-fire port owners are `g-16`'s
   (`W4a`)") and `:272`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:309` (same sentence); `:323`.

Correct half, for fairness: ADR §17's own `g-V4-adjacent` split says "**the PSQ's two RAW-fire port
owners are `g-16`'s**" — i.e. the conflation originates in the ADR, and §16 `g-16` defines W4a as
the translate row. Two files state the corrected form: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:220`
("a reader following `W4a` alone lands on a TLB row, so **cite `W4b`** for this fire") and
`LSQv2_LoadQueueRAW_SubBlock_Spec.md:209` ("the deferred re-query edge itself … is the parent's
**`W4b`**"). Files citing W4a for site 3: **5** (StoreUnit, parent, PSQ, VSQ, RAW); only 2 carry the
W4b correction; `W4b` occurs in just 3 files (parent 5×, PSQ 1×, RAW 1×).

**Consolidated-report meaning:** CC-2/SU-5 stands as HIGH and should be routed as **ADR-text + spec
reconciliation** (ADR §17's `g-V4-adjacent` sentence needs the same split §17 already applied to
`g-V4-adjacent`), not as a pure spec defect.

---

## Claim 7 — CC-6: "ZERO OPEN FLAGS" vs live open presentations

**VERDICT: CONFIRMED — 21 live sites presenting §14–§19-ruled items as open** (plus 3 unruled-live
residues that also contradict the Status line). Independent census: grep of `\[g-`, `[GAP`, `OPEN`,
`open`, `TBD`, `pending`, `not ruled`, `flagged`, `invented`, `ratification` across all 15 files.

Ruled item still presented as open:

| # | Site | Flag | Ruled by |
|---|---|---|---|
| 1 | `LSQv2_Block_Spec.md:48` | g-10 | §19 |
| 2 | `LSQv2_Block_Spec.md:385` | g-10 | §19 |
| 3 | `LSQv2_Block_Spec.md:584` | **g-7, g-9, g-10, g-13** ("remain open") | §19/§18/§19/§17 |
| 4 | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:264` | g-7 "OPEN — the parent's" | §19 |
| 5 | `…VirtualStoreQueue…:269` | g-10 "STILL OPEN" | §19 |
| 6 | `…VirtualStoreQueue…:279` | g-7 "STILL OPEN" | §19 |
| 7 | `…VirtualStoreQueue…:271` | g-14 "STILL OPEN" | closed set-wide by file agreement (PSQ:318, StoreUnit:296) |
| 8 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:175` | "[g-7] — the parent spec's, **open**" | §19 |
| 9 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:317` | g-7 "still OPEN" | §19 |
| 10 | `LSQv2_LSQParentCL_SubBlock_Spec.md:94` | g-7 "Flagged, not invented" | §19 |
| 11 | `LSQv2_LSQParentCL_SubBlock_Spec.md:139` | g-10 "[g-10: … not this setter's exact form]" | §19 |
| 12 | `LSQv2_LSQParentCL_SubBlock_Spec.md:139` | g-11 "the PSQ's open item" | §17 (FULLY RETIRED) |
| 13 | `LSQv2_LSQParentCL_SubBlock_Spec.md:156` | "**[g-P4 — NEW flag id** … Flagged for ratification]" | §17 (ratified) |
| 14 | `LSQv2_StoreSetCL_SubBlock_Spec.md:20` | g-9 | §18 |
| 15 | `…StoreSetCL…:25` | g-9 | §18 |
| 16 | `…StoreSetCL…:149` | g-9 "remains open … Do not invent" | §18 |
| 17 | `…StoreSetCL…:182` | g-9 existence-only | §18 |
| 18 | `…StoreSetCL…:184` | g-9 "LEFT OPEN" | §18 |
| 19 | `…StoreSetCL…:189` | g-9 "the ONE flag that survives" | §18 |
| 20 | `LSQv2_VectorLSQ_SubBlock_Spec.md:22` | g-1 "pending a ruling" | §16 |
| 21 | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:215` | hybrid: CLOSED header + "**Left open and flagged**" (`g-store-pc-carrier`) | §18 |

Hybrid header/body (counted once at claim 4, listed here for completeness, not double-counted):
`LSQv2_StoreSetCL_SubBlock_Spec.md:190` — "**[g-9 — CLOSED: RULED by ADR §18 …]** … **no name,
address or default is invented here** (§5)".
Counter-evidence that the §19 value *is* applied elsewhere: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:273`
— "the backward-bus publication quantity `bc_free_sq_entries` is **RULED (ADR §19 `g-7`)**" — so the
PSQ is one-file two-tone (`:273` ruled vs `:175`/`:317` open).

Unruled-but-live (also falsify "ZERO OPEN FLAGS", but no §14–§19 ruling covers them):
`LSQv2_LQSupport_SubBlock_Spec.md:158` (`g-P1` "Flagged, not resolved"),
`LSQv2_MergeBuffer_SubBlock_Spec.md:225` (`g-V8` residual — `alloc_slot` payload lacks `seqnum`),
`LSQv2_StoreSetCL_SubBlock_Spec.md:200–202` (three "NOT edited here" cross-file items).

**Panel false positives inside this claim (do not consolidate):**
- `…VirtualStoreQueue…:276` — "**~~[g-11]~~ — CLOSED, FULLY RETIRED (ADR §17)**" is a **supersession
  note**, legitimate, not an open presentation.
- `LSQv2_MergeBuffer_SubBlock_Spec.md:209–213` — the "OPEN g-V6…V10" rows are in §7's table,
  **"Struck / added" column** (before-state), and §8 `:218–:224` tombstones all five: "The five
  flags this file carried … are all RULED; items 1–5 below are their TOMBSTONES". Legitimate.
- `…StoreSetCL…:190` header and `LSQv2_TestbenchInjection_Spec.md:22/:24/:111/:113` are CLOSED
  tombstones (TB:111's self-check even reads "Nothing to apply; tombstone intact").

Verification of the four §18/§19 items named:
- **g-7** `min(VSQ-free, floor(free_credits/2))` — stated at `LSQv2_Block_Spec.md:286`,
  `LSQv2_LSQParentCL_SubBlock_Spec.md:143` ("**RULED, ADR §19 `g-7`**") and parent `:254`; still
  "open" at sites 3–6, 8–11 above.
- **g-9** `slvpredctl` — applied at `Block:213`, `StoreSet:149` (head), `StoreSet:204`, `TB:24/:113`;
  contradicted at sites 15–20 + the combinational-input gap in claim 4.
- **g-10** `set_barrier_processed(tid, vsq_id)` — port **is** declared with the ruled producer at
  `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:39` ("**parent — the rob-keyed ROB-head walk (RULED, ADR
  §19 `g-10`)**"), state writer at `:79`, body at `:168`, parent tombstone at `:255`; contradicted at
  sites 1, 2, 3, 5, 12.
- **`accept_vec_uop` convention** — **correctly landed**: `LSQv2_VectorLSQ_SubBlock_Spec.md:60`
  "**CLOSED as a CONVENTION, ADR §18** … **RULED: the two namespaces need not agree**", header `:5`
  states both names, §8 item 7 (`:232`) struck; `Block:215` carries the bound. No open presentation
  of this pin found anywhere in the 15 files.

**Consolidated-report meaning:** CC-6 stands as HIGH — "ZERO OPEN FLAGS" is falsified by 21 live
sites across 7 files (Block, VSQ, PSQ, parent, StoreSet, VectorLSQ, RAW), not the ~13 the panel
listed; the `accept_vec_uop` half of §18/§19 **is** clean and should be reported as applied.

---

## Claim 8 — Frontier-count divergence (four vs five)

**VERDICT: CONFIRMED at the wording level; severity lower than claimed (both sites do carry a
fifth-sibling cross-reference in the same cell/line).**

Canonical parent statement, `LSQv2_LSQParentCL_SubBlock_Spec.md:145`:
> **The frontier count is FIVE** — `st_addr_ready`, `drain`, `visibility`, `retire_ready` and **`data_ready` (ADR §16 `g-L11`'s fifth)**; a reader who finds "four" anywhere in the set has a stale copy

"Four" sites (PSQ): `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:52` — "the inputs from which the
parent derives and publishes the **four** VSQ-id prefix pointers (`st_addr_ready`, `drain`,
`visibility`, **`retire_ready`**)" (same cell later adds "**A fifth sibling fold (cross-ref, ADR §16
`g-L11`)**: the parent's `data_ready` frontier is the same pattern"); `:203` — "The **four**
ordering frontiers … (**A fifth sibling, ADR §16 `g-L11`'s `data_ready`, is the same pattern …**")".
PSQ:308 also states "the **FIFTH** parent frontier". No other file says "four": Block `:48`/`:79`/
`:378`/`:582`, VSQ `:19`/`:230`, LRQ `:25`/`:53`, parent `:145` all say **five** (LRQ:25's "four of
the five" is a consumer-count, legitimate).

Enumeration identity: same five names, same owner (parent publishes; PSQ produces per-entry facts),
verified at Block:48 ≡ Block:79 ≡ Block:378 ≡ parent:145 ≡ VSQ:19 ≡ LRQ:25; consumers are consistent
(`retire_ready` → VSQ retire walk only, parent:152 / VSQ:19; `data_ready` → `C_FF` only, parent:153 /
LRQ:53 / Block:48).

**Consolidated-report meaning:** report as a **terminology/mechanical-staleness** finding on 2 PSQ
cells (each already self-qualifying), not as a mechanism divergence — the five-frontier set is
consistently owned and enumerated everywhere else.

---

## Claim 9 — RA-3: the fifth half-applied re-key (`store_addr_writeback` payload)

**VERDICT: CONFIRMED, and the stated reason is invalid.**

Field-by-field:
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44` —
> `(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] ≤ MaxFlowNum + storeAddrPorts slots …)`

  → 5 fields: `rob_idx`, `vsq_id`, `paddr(line)`, `byte_present`, `whole_line`.
- `LSQv2_LSQParentCL_SubBlock_Spec.md:80` (**W4b**) —
> `store_addr_writeback(vsq_id, paddr(line), byte_present, whole_line)`

  → 4 fields; **no `rob_idx`**. (Same port spelled 5-wide at RAW:44 and quoted 5-wide at
  `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:218`: "`RAW:41` carries `(rob_idx, vsq_id, paddr(line),
  byte_present, whole_line)`".)

The justification question — `LSQv2_LoadQueueRAW_SubBlock_Spec.md:22`:
> **The `rob_idx` payload field is NOT deleted by this** (it stays for the oldest-select tie-break and the anchor; it is simply no longer the age operand)

That reason does **not** hold: the tie-break and the anchor both operate on the **load's own**
`rob_idx`, which is written by `register` only, not by the store payload — `…RAW…:76`:
"`entries[i].rob_idx` | — | **register (only)** | The oldest-select tie-break and the anchor source
— NOT the age operand"; the P0 compare is `is_after(entries[i].sq_snap, S.vsq_id)` (`:110`), the
merge is load-vs-load (`:114`), and the anchor payload is `(load_rob_idx, load_sre_id, load_pc, …)`
(`:118`, I13 at `:25`). The **only** real consumer of the store-side `rob_idx` is
`nuke_out.store_rob_idx` — which RAW:44 itself flags as unformable from the PSQ side ("the PSQ-side
fires cannot populate either … a live cross-file gap the ADR's amendment names only for the *age
key*"), and ADR §18 `g-store-pc-carrier` resolves `store_pc` only, never `store_rob_idx`.

Secondary (in-claim) observation, verified: `…PhysicalStoreQueue…:218` cites "`RAW:41`/`RAW:102`'s
`is_after(entries[i].rob_idx, S.rob_idx)`" — those are pre-amendment line numbers and the quoted
compare is **struck** in RAW (`:76`: "`is_after(entry.rob, store.rob)` … is **struck**"), so the PSQ
mis-describes its named consumer's current state.

**Consolidated-report meaning:** RA-3 stands as HIGH: the re-key landed the *age operand* on both
sides but left the *payload field set* divergent (RAW 5 / parent W4b 4), with a justification that
the file's own §2 row contradicts.

---

## Claim 10 — VM-1: ownership of cflow formation

**VERDICT: CONFIRMED — two live sites assign formation to VectorLSQ.**

Owner-assigning sites, all named:

| Site | Statement | Ruling |
|---|---|---|
| `LSQv2_LSQParentCL_SubBlock_Spec.md:19` | "cflow computation is **VectorLSQ/STA-LDU territory**; ADR 0043 §1" | **LIVE, CONTRADICTS** §16 g-15 |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:249` | Out of scope: "vector flow/cflow address production (**VectorLSQ**)" | **LIVE, CONTRADICTS** |
| `LSQv2_Block_Spec.md:349` (§3.5 boundary) | "The LSQ owns … Vector-STA/LDU **cflow computation**" | correct |
| `LSQv2_Block_Spec.md:413` (§4 row 12) | "the map builder is **THIS block's STA** — ADR §16 `g-15`, **not** the VectorLSQ record" | correct |
| `LSQv2_Block_Spec.md:414` (§4 row 13) | "**NOT the cflow computation, and NOT the element→cflow map builder**" | correct |
| `LSQv2_StoreUnit_SubBlock_Spec.md:123` | "The compute's owner — and the map's … **this section is the NORMATIVE HOME**" | correct |
| `LSQv2_StoreUnit_SubBlock_Spec.md:125` | "**Who may NOT build it:** VectorLSQ" | correct |
| `LSQv2_LoadUnit_SubBlock_Spec.md:113` (§3.1a) | Vector-LDU coalesce stage owns load-side formation | correct |
| `LSQv2_VectorLSQ_SubBlock_Spec.md:24` / `:153` | "**This block computes no cflows**" / "Cflow formation is not here" | correct (disclaims) |
| `LSQv2_VectorLSQ_SubBlock_Spec.md:107` / `:114` | narrate "Vector-LDU/Vector-STA" doing it, citing LoadUnit/StoreUnit §3.1a | correct (cross-ref, not an ownership claim) |

Neither stale site is a supersession note: parent:19 is an §0 "decisions carried" bullet asserting
current ownership; PSQ:249 is the live §5 out-of-scope list.

**Consolidated-report meaning:** VM-1 stands as HIGH; the fix is a two-line re-word (parent:19 →
"StoreUnit STA §3.1a / LoadUnit coalesce §3.1a"; PSQ:249 → same), not a mechanism change.

---

## Claim 11 — LRQ / `sta_nsLsElem` credit-return circle

**VERDICT: CONFIRMED — the circle is relocated, not broken.**

The three declarations:
1. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:68` —
> **`sta_nsLsElem[vsq_id]` — the R1 cancel-return record (ADR §15 R1).** One field per in-flight store uop, **written by `write_addr`**

   (§2's writer table `:74–:78` carries no `sta_nsLsElem` row; set-wide grep: the field occurs only
   in PSQ `:66/:68/:120/:262/:274/:289`, and `:120` is the `write_addr` path.)
2. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:39` — `reserve_credits` payload:
> `(tid, counts: [nsLsElem] ≤ StoreInsertPorts)`

   — **no `vsq_id`**, so the admission-edge decrement cannot be recorded per uop key. §3.0's
   "exhaustive" mutator list (`:114`) confirms only `free_credits` is touched there.
3. `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:208` / `LSQv2_LSQParentCL_SubBlock_Spec.md:112` — the
   VSQ holds `entries[i].nsLsElem` (VSQ:96) but does no credit accounting, and §15 R1 removed
   `credit_return` from `redirect_clean` (`PSQ:44`: "The payload carries NO `credit_return` field").

The requirement is stated but unsourced: `PSQ:199` (§3.7) — "a **not-yet-STA'd** uop contributes its
whole `nsLsElem`", and `PSQ:68` — "the PSQ can compute the conserving cancel return **without any
VSQ input**". With `sta_nsLsElem` written only at `write_addr` and `reserve_credits` un-keyed, the
never-STA'd uop's `nsLsElem` is exactly the value the PSQ cannot obtain. (VSQ's own `nsLsElem` field
is declared unread for the return: "nothing reads it for the credit return".)

**Consolidated-report meaning:** VSQ-2 stands as MEDIUM and needs one ruling-level fix: add
`vsq_id` to `reserve_credits` (or have mutator 1 write `sta_nsLsElem`), otherwise the §15 R1
cancel-return computation is unformable for squashed-pre-STA stores.

---

## Claim 12 — the "grep = 0" self-attestations

**VERDICT: PARTIAL — 4 of 7 attestation sites falsified outright; 1 is a self-referential artifact;
1 is CLAIM-MISSTATED; 1 (Block:215) is falsified as a cross-file residual.**

| Site | Attestation (quoted) | Actual (command run) | Ruling |
|---|---|---|---|
| `LSQv2_LSQParentCL_SubBlock_Spec.md:274` | "`grep rar_reg` in this file = **1**, and that one occurrence is a quoted ABSENCE in the W6a payload list ('`rar_reg = None` at birth')" | **2 lines / 4 hits** (line 60 W6a row, line 274 attestation). The quoted string *does* occur — but at :60 in the form "**no `rar_reg`: DELETED by ADR §17 `g-L13`**", not `rar_reg = None` | **att-false** (count and characterisation) |
| `…VirtualStoreQueue…:260` | "the name appears only in this note, never in a state table or a port" | **2 lines / 4 hits**; second is `:9` (§0 ADRs-carried prose) | **att-false as a count; att-true in substance** (no state/port row) |
| `…VirtualStoreQueue…:261` | "`grep sc_released`/`non_spec_release` here = **0**" | **4 lines / 16 occurrences** each name (`:9`, `:168`, `:261`, `:276`) | **att-false** |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:310` | `g-L13` … "`grep rar_reg` here = 0" | **1 line / 2 hits — both inside the attestation itself** | **att-false as a raw grep; semantically true** (no field site) |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md:217` | "`grep rar_reg` here = 0" | **1 line / 2 hits — both inside the attestation itself** | **att-false as a raw grep; semantically true** |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:196` | "**None.** … Both are recorded as cross-family notes, **not as VLQ-side open items**" | The line scopes its own "None" to this file and names both residuals as external; VLQ contains **no** `grep` attestation at all | **CLAIM-MISSTATED** — att-true as written |
| `LSQv2_Block_Spec.md:678` | "`lq_idx_of` = **0 occurrences set-wide**" | **8 hits in 3 files** (Block ×4 lines, LoadUnit ×2, parent ×2) | **att-false** |
| `LSQv2_Block_Spec.md:215` | "**Residual flag:** VectorLSQ's §8 #6 still labels this 'ruling pending'" | `LSQv2_VectorLSQ_SubBlock_Spec.md:231` — "**[L10 — CLOSED: the `+1` is struck]** … the former 'ruling pending' label is **removed**" | **att-false** (the cross-file condition no longer holds) |

Systemic note for the consolidated report (verified, not inferred): **6 of the 8 attestation sites
quote a grep whose search token appears inside the attestation sentence itself**, so a literal
`= 0` is unachievable by construction; the honest form is "no state-table or port row names it".

---

## Claim 13 — POSITIVE CHECK on the ADR Status line's own claims

**VERDICT: CONFIRMED on every sub-item; one caveat on (a) scope.**

(a) **LF-only — CONFIRMED.** `grep -c $'\r'` = **0 for all 15 files**
(Block 0, LoadQueueRAR 0, LoadQueueRAW 0, LoadQueueReplay 0, LoadUnit 0, LQSupport 0, LSQParentCL 0,
MergeBuffer 0, PhysicalStoreQueue 0, StoreSetCL 0, StoreUnit 0, TestbenchInjection 0, VectorLSQ 0,
VirtualLoadQueue 0, VirtualStoreQueue 0). Caveat: the Status line's "§0–§9 heading structure
unchanged" was **not** re-verified line-by-line here (only §0–§8 headings are present in several
files, e.g. StoreSetCL/MergeBuffer run §0–§8).

(b) **No live bare-`W6` citation — CONFIRMED.** All surviving `W6` tokens are split-history
references: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:28` "**Parent W6 (SPLIT — W6a/W6b)**", the
parent's quoted historical statement in its W6a row, and the parent §7 "W6 SPLIT (R3's birth edge)".
Zero citations use bare `W6` as a live route.

(c) **`rar_reg` gone from the parent's W6a payload — CONFIRMED.**
`LSQv2_LSQParentCL_SubBlock_Spec.md:60`: "**no `rar_reg`: DELETED by ADR §17 `g-L13`**, the LRQ keeps
no RAR back-reference". (The residual defect is only the file's *count* attestation at `:274`, see
claim 12.)

(d) **Ruled values — all present, no stale site found:**

| Ruling | Site |
|---|---|
| `banks = VLENB` | `LSQv2_Block_Spec.md:33`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:15` |
| `bankaddr = log2(64/VLENB)` | `LSQv2_Block_Spec.md:151` (`BankAddrW` = 2/1/0 at VLEN 128/256/512) |
| `DTLBPorts = 7` | `LSQv2_Block_Spec.md:206` (derivation) + `:240` (census) — **7 requesters named**: LoadPorts 3 + storeAddrPorts 2 + VStoreAddrPorts 1 + entry-driven re-translation 1; restated in the parent's W4a row `LSQv2_LSQParentCL_SubBlock_Spec.md:79` |
| `PSQSize = 4·MaxFlowNum` | `LSQv2_Block_Spec.md:183` |
| `ORBSize = PSQSize/4` | `LSQv2_Block_Spec.md:166`, `:184`, `:230`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:314` |
| `NSQSize = MaxFlowNum` | `LSQv2_Block_Spec.md:168`, `:190`, `:230`; `LSQv2_LSQParentCL_SubBlock_Spec.md:178` |
| `VecUopEntries = uopNum_max = 8` | `LSQv2_Block_Spec.md:171`, `:189`, `:230` (`uopNum_max` = 8 at `:148`) |
| `LFSTEntries = 2^SSIDW` | `LSQv2_Block_Spec.md:231` (§2.6), `:173` (64 ⇒ SSID 6) |
| one dcache beat per cflow | `LSQv2_Block_Spec.md:33`; `LSQv2_LoadUnit_SubBlock_Spec.md:72`/`:125`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:60`/`:165`; `LSQv2_TestbenchInjection_Spec.md:20`/`:79` |
| scalar store `nsLsElem = 2` | live at 13 spec sites (see claim 5 census) — **one stale site** (parent:175) + 2 CONTEXT sites |

---

## Noticed, unverified

- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:323` quotes the parent's `W4a` row as containing
  "This row also carries the formal attribution of the PSQ's TWO RAW fires — site 2 … and site 3 …";
  `LSQv2_LSQParentCL_SubBlock_Spec.md:79` contains no such sentence.
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:218` cites "`RAW:41`/`RAW:102`"; the live sites are
  `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44` and `:110`.
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:218` attests "no `rob_idx` (0 occurrences in this
  file)" while `LSQv2_LoadQueueRAW_SubBlock_Spec.md:215` measured "grep `rob_idx` = 2, both in prose
  describing the absence".
- `LSQv2_LSQParentCL_SubBlock_Spec.md:200` (StoreSet's view) flags the parent row 8b as
  "one-file, two-tone residue"; not independently re-verified here.

# Cross-cut review **part B: citation resolution + ownership** — LSQv2 spec set (2026-10-06, post-grill)

**Files reviewed (all 15 as a SET, read-only):**
`LSQv2_Block_Spec.md` (720) · `LSQv2_LSQParentCL_SubBlock_Spec.md` (275) · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (328) ·
`LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (283) · `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (196) · `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (252) ·
`LSQv2_LoadQueueRAW_SubBlock_Spec.md` (217) · `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (192) · `LSQv2_LoadUnit_SubBlock_Spec.md` (305) ·
`LSQv2_StoreUnit_SubBlock_Spec.md` (301) · `LSQv2_VectorLSQ_SubBlock_Spec.md` (235) · `LSQv2_MergeBuffer_SubBlock_Spec.md` (227) ·
`LSQv2_StoreSetCL_SubBlock_Spec.md` (204) · `LSQv2_LQSupport_SubBlock_Spec.md` (158) · `LSQv2_TestbenchInjection_Spec.md` (115).

**Authority read:** ADR 0043 §1–§19 in full (binding) · `CONTEXT.md` (vocabulary) · ADR 0041/0042 (partial-supersession notes) ·
the prior review set + `fixlog_2026-10-06-grill-final-two.md` (claims only).

**Method.** Machine-extracted every cross-reference class and set-differenced against its definition site:
all `W<n>` tokens vs the parent's W-table rows; all `I<n>` vs Block §0's I1–I19; all `[g-*]` vs ADR §16–§19 ids; every
`<File> §N[.M]` vs that file's parsed heading tree (**all 15 files' headings parsed, every citation checked — not a sample**);
all `G-<n>` / `R<n>` vs their §12–§15 homes; and every retired referent from the brief's J2 list.

---

## Verdict

**FAITHFULNESS — good.** The three defects ADR 0043's Status line claims the pass found are all genuinely fixed at HEAD and I
re-verified each: RAW's `vsq_id` re-key is complete on **both** sides (the consumer is `RAW:109`'s
`is_after(entries[i].sq_snap, S.vsq_id)` plus the `store_addr_writeback` payload's `vsq_id` field at `RAW:44` — the producer side
is real, not just the PSQ's half); bare-`W6` citations are all gone (only the parent's own row labels W6a/W6b and one explicitly
labelled "Parent W6 (SPLIT — W6a/W6b)" shorthand); and the parent's W6a row no longer carries `rar_reg` (it carries the
DELETED-by-`g-L13` note instead, `parent:60`). §19's two rulings landed in the right homes (parent §2/§3.4, PSQ §2/§3.7, Block
§2.3/§3.1), and the unflagged `nsLsElem = 2` error is corrected in the parent's admission text.

**SUPERSESSION — one HIGH live claim remains.** The ADR Status line asserts "zero open flags" and the fixlog asserts "this pass
found no new inconsistencies". At HEAD **three `[g-*]` open-item entries still declare themselves STILL OPEN although their
ruling has landed live in the same file** (VSQ §8 lines 269/271/279; the PSQ's §8 line 317 agrees with them, while the PSQ's §7/parent
§8 already say CLOSED). The g-7 case is the sharpest: the same file that says "STILL OPEN … not ruled by ADR §16/§17" also states
the ruled quantity at its §7. An implementer's flag census therefore disagrees with the record layer, and the stale text is
correctness *adjacent* (it claims the producer is unwritten when the parent §2/§8 writes it).

**CONSISTENCY — good, one seam.** Same concept ⇒ same name is holding across this set (frontier set = five everywhere;
`set_can_wb`, `mark_store_addr_ready`, `raw_check_complete`, `sq_phys_idx` ≡ VSQ id, `uop_id := (entry_id, uop_idx)` all
single-spelled). The remaining divergence is the PSQ's two **RAW-fire port attributions**: `g-V4-adjacent` is ruled that both
PSQ-side fires are `W4a`'s, while the parent's own W4b row says those same files cite "the parent's `W4a`" for an edge W4a does
not carry — the ruling and the row now contradict each other about the same interface (finding XC-3).

**SELF-CONTAINMENT — one unfollowable citation.** Every `W`, `I`, ADR-`§`, `G-`, `R`, and cross-file `§` citation in this set
resolves to an existing target **except two** (`Block §1.2` in VectorLSQ, `PSQ §3.1a` in Block — the latter is a citation of a
section the same line declares does not exist, PAN-11's precedent recurring). One interface field (`xlate_epoch`, written into
every PSQ entry by `write_addr`) has **no storage home** in the PSQ's state tables — a real RTL gap, hence a finding.

**COHERENCE / IMPLEMENTABILITY — the set is buildable from these documents.** The five frontiers' producer/consumer edges are
each named twice (producer file + parent publication row); the credit counter has exactly one storage site with a machine-checkable
FF census; the retire/free split (R4) has a single settling event (`uop_drained`, W20) with a named producer and consumer. The
one ownership defect the brief flagged as known (G-12's circular ordering-mark table) **is genuinely closed** — verified below.

---

## Citation resolution table

Legend: **✓** resolves and supports the claim · **✗** unresolvable · **~** resolves but the claim is contested.

### W-rows (the parent's row labels are the target space)

| Citation | Cited in (file:line) | Target exists? | Claim supported? | Verdict |
|---|---|---|---|---|
| `W1`…`W21` (bare) | set-wide, 700+ uses | ✓ 27 of 28 base rows present; **`W6` bare is NOT a row** | n/a | ✓ |
| `W6` bare | 2× total: `LRQ:28` ("**Parent W6 (SPLIT — W6a/W6b)**"), `parent:250` ("v1's … superseded by the W1–W21 wiring table") | ✗ as a row label | both uses are the **explicit split shorthand** and neither asserts a W6 row exists | ✓ legitimate — the prior defect is fixed |
| `W6a` | `LRQ:28`, `parent:60`, `LoadUnit:71`, `parent:239` | ✓ `parent:60` | "`generation_alloc` — R3's birth edge, one LRQ entry per load cflow at generation, k ≤ MaxFlowNum" — row says exactly this, incl. the `alloc_width = MaxFlowNum` FreeList clause | ✓ |
| `W6b` | `LRQ:4/28/38`, `LoadUnit:4/76/224` | ✓ `parent:61` | "the s3 FATE edge, never an allocation" + carries `lrq_idx` (R3 AMENDMENT) — matches | ✓ |
| `W4a` (ADR §16 `g-16`) | `parent:81`, `PSQ:221`, `RAW`, `Block:698` | ✓ `parent:81` row present | = the PSQ/ORB **entry-driven `translate_req` re-issue** | ✓ exists; **~** see XC-3 for the RAW-fire attribution claim made of it |
| `W4b` (the pass's new row) | `parent:82`, `StoreUnit:204`, `PSQ:221` | ✓ `parent:82` | = the PSQ §3.9 **deferred RAW re-query** (third `store_addr_writeback` fire site) | ✓ |
| `W19b` (g-V4) | `parent:80`, `VectorLSQ:64`, `parent:245` | ✓ `parent:80` | = `set_store_delivery_done(tid, uop_id)` | ✓ |
| `W20` (g-P5) | `parent:78`, `VSQ:48/84/103`, `PSQ:175` | ✓ `parent:78` | = `uop_drained(tid, vsq_id)` fired by the PSQ drain pop | ✓ |
| `W21` (g-V5) | `parent:81`, `VectorLSQ:230` | ✓ `parent:81` | = the `(rob_idx, uop_idx) → lq_idx` identity resolution | ✓ |
| `W13`, `W17`, `W9`… | set-wide | ✓ | arc descriptions match their rows | ✓ |

**`test_wrow_census.py` satisfiability (J2):** the parent §1.2b table contains exactly the 28 rows
`{W1,W2,W2a,W3,W4,W5,W6a,W6b,W7,W8,W9,W10,W11,W12,W13,W14,W15,W16,W17,W18,W18a,W18b,W19,W19b,W20,W4a,W4b,W21}`
— **no duplicate W#, and all of W1–W21 are present** once W6 is read as the split pair (the obligation's own text says
"W1–W21 all present, no duplicate W#", which is **satisfiable** under that reading, and the §1.2b census paragraph spells the
suffix rule out — "no renumbering of W1–W21 is implied by a suffix"). **Not a finding**, but the census test as worded cannot
distinguish "W6 exists" from "W6 is the W6a/W6b pair": a one-clause tightening is worth it (XC-8, LOW).

### `I<n>` invariants (target = Block §0's list)

Block §0 defines **exactly I1–I19** (`Block:63–81`). The set-wide cited set is **exactly `{I1…I19}`** — a complete bijection,
no orphan and no dangling cite. Per-invariant spot-checks of the *claim*:
`I12` (LRQ == VLQ tie superseded) — cited 36×, all uses are the per-cflow backpressure reading; the tie itself is struck at
`Block:241`. `I16` (two match sites) — `Block:78` narrowed to the forward CAM + RAW P1, matches RAW §3.3 P1 and PSQ §3.3. `I17`/
`I18` — five frontiers / visibility condition, consistent with the parent's publication table. **No finding.**

### `[g-*]` ids (target = ADR §16–§19, with §12–§15 for the earlier ids)

| Class | Result |
|---|---|
| Cited in specs, **not defined anywhere in ADR 0043** | **4: `[g-14]` (3 files), `[g-19-carry]` (PSQ), `[g-19c]` (StoreUnit), `[g-V1]` (VectorLSQ)** — see XC-6 |
| Defined in ADR, never cited with brackets | `g-4`, `g-V5`, `g-distance`, `g-mark`, `g-reference` — all benign (prose/cross-refs; `g-4`'s ruling IS carried as prose in LRQ §0/§2/§8 and RAW §8) |
| Double-booked ids the §17 register bullet sends to "distinct IDs" | `g-21` still appears **twice** (parent §8 + VSQ §8) and is still called "DOUBLE-BOOKED"; `g-V4-adjacent` still appears **once** in PSQ §8 — **not a defect**, both files disambiguate in place |

### Cross-file `§` citations (all 15 heading trees parsed; every citation checked)

| Citation | Cited in | Target | Verdict |
|---|---|---|---|
| **`Block §1.2`** | `VectorLSQ:231` | Block §1 has **no** subsections (only §0, §1, §2, §2.1 …) | ✗ **XC-4** — a stale citation **inside the note that records the same-stale-citation fix** |
| **`PSQ §3.1a`** | `Block:48`, `Block:687` | PSQ has no §3.1a (§3.1 is undivided) | ✗ **XC-4** — the corrected text names the *referring* file's section instead of the target's |
| `Block §6.4a` (9×) | parent, MergeBuffer, VectorLSQ, VSQ | ✓ `Block:518` (the heading regex needs `[a-z]?`, which is why a naive check reports it missing) | ✓ |
| `LoadUnit §3.1a` (25×), `StoreUnit §3.1a` (8×) | Block, LQSupport, LRQ, PSQ, VectorLSQ | ✓ both exist as sections | ✓ |
| `LQSupport §1.1a`, `LRQ §3.2a`, `VSQ §3.3a`, `VSQ §3.3b`, `Block §2.1`… all others | set-wide | ✓ | ✓ |
| `PSQ §4` / `RAW §4` (P0→P3 latency) | StoreUnit §4 | ✓ `RAW:120` Timing; PSQ §4 Timing | ✓ |

### ADR-section citations

Every cited ADR 0043 section is one of §1, §2, §2a, §3, §4, §5, §6, §6a, §7, §7a, §8, §9, §10, §11, §12, §13, §14, §15, §16,
§17, §18, §19 — **all exist in the 237-line ADR** (note the intermediate headings §2a/§6a/§7a are unnumbered `###` headings the
specs cite by name; verified present). Cited sub-ids resolve: `§12 R1–R4`, `§13 R5/R6`, `§14 G-1…G-13` + amendments, `§15 R1–R5`
— **every combination cited exists**, no `§14 G-<n>` cited for something §15 changed *without* the supersession being marked
(the two cases that exist — G-10 by §15 R1, G-13 by §15 R4 — are both marked "SUPERSEDED by" in every file that cites them).
ADR-0041/0042 citations (`ADR 0041 … superseded for pure placeholders`, `ADR 0042 anchor law`) match the partial-supersession
notes. **No finding.**

### Orphaned citations (referent deleted by a later ruling)

| Referent | Deleted by | Live references found? | Verdict |
|---|---|---|---|
| `UnalignQueue` / `uq` / `uq_pending` / `xhold` / the high-side pass | §15 R4 | 60+ hits, **all** = strike-through rows, "DELETED (ADR §15 R4)" tombstones, "do not re-introduce" lists, or the Block §8 retirement table | ✓ clean |
| `rar_reg` | §17 `g-L13` | `LRQ:92` struck row, `LRQ:29` "keeps NO back-reference", `RAR:21/72/177` (the ruling's NORMATIVE HOME), `parent:274`, `VSQ:260`, `PSQ:310` — every occurrence is the deletion statement or an explicit "grep … = 0/1" audit | ✓ clean |
| `credit_return` (as a `redirect_clean` field) | §15 R1 | `VSQ:38/137/219` ("computes NOTHING credit-related", payload "exactly `(tid, boundary_vsq_id)`"), `PSQ:44`, parent §3.2 order 3 | ✓ clean |
| `promoted()` predicate | §14 G-8 | only `LRQ:237` + `Block:700` as the tombstone ("the phantom … is deleted") | ✓ clean |
| `sc_released` / `non_spec_release` | §17 `g-11` | all 5 files = "FULLY RETIRED" statements with named homes | ✓ clean |
| record-free scope (G-11) | §15 R5 | `VectorLSQ:109` scoped to `uops[]`; `LoadUnit` §2 record keeps its lifetime | ✓ clean |
| `is_fence_store` dual-class, `set_can_wb_range`, `ByteMaskW`, `tlb_miss` payload field | §11/§14 | hits are retired-field rows / "STRUCK (ADR §14 G-1(iii))" | ✓ clean |

---

## Owner map

| Mechanism | **Definer (file:line)** | **Citers** | Circular / dup? |
|---|---|---|---|
| Five VSQ-id frontiers (definitions) | PSQ `328:203–208` (§3.8 per-frontier meanings) + Block `48` (§0 vocabulary) + parent `145–158` (§3.4 table, publication) | LRQ §1.2/§3.2, RAW §1.4, LoadUnit §3.3, VSQ §3.2/§1.2, PSQ §3.5 | **No** — producer(PSQ) → publisher(parent) → consumer named per row; frontier *count* is FIVE in Block §0/§3.6/§7, parent §1.2a/§3.4/§6/§8, VSQ, LRQ, PSQ §1.2 (PSQ §3.8's "four" is explicitly scoped "the four **this structure's own** §3.1a/§3.2/§3.4 facts feed") |
| `free_credits` (`PSQCredits`) counter | **PSQ** `76`, `112`, PSQ §3.0 | parent §1.2a/§2/§3.1 #2/§3.4 (`bc_free_sq_entries`), LQSupport `133` (declines), Block §0/§2.6, VSQ §1.3 | **No** — one storage site, one writer set; parent's `state_psq_credits` is a struck row (`parent:95`) |
| `retire_ready` / `data_ready` fact production | **PSQ** `152–153` (§3.4/§3.6 `cflow-resident`, `raw_check_complete`, `dataValid`) | parent publishes (`parent:152–153`), VSQ §3.2 #1b consumes, LRQ `C_FF` consumes `data_ready` | **No** |
| RAW fire sites (three) | StoreUnit §3.2 #1b (site 1), PSQ §3.6 (site 2, promotion), PSQ §3.9 (site 3, deferred) | RAW §1.1 payload, parent W4/W4a/W4b, StoreUnit `265` | **No ownership cycle**, but see **XC-3** (the port attribution is stated two incompatible ways) |
| Credit return on cancel | **PSQ** `66/68` (`sta_nsLsElem` + its own allocated count), §3.7 | VSQ `38/137/219` (declines), parent §3.2 order 3, `Block:620` | **No** — R1 vs G-10 both marked |
| Q-5′ dispatch-latched pending table | **parent** `87:98` (§2 `state_pending_lq`), `182:182–193` (§3.7), latch `W18a` `74` | LoadUnit §1.1/§3.3, StoreUnit §2/§3.3, Block §3.6, VectorLSQ §3.2 #2/§8 #5 | **No — the G-12 cycle is CLOSED** (see below) |
| uop_record free (vector load/store) | **VectorLSQ** §3.2 #4 / §3.3 #3 (`execute_vec_load` accept / STA-ack ∧ STD-trigger) | Block §3.5/§6.4, StoreUnit §3.5, MergeBuffer, parent W19b | **No** |
| Credit/admission conjunction | **parent** §3.1 #1–#3 (`parent:112`) | VSQ §3.1 #1, PSQ §3.0, Block §6.4a, VectorLSQ §3.1 | **No** (VSQ §3.1 #1 states its own half then defers) |
| `barrier_processed` setter | **parent** — rob-keyed ROB-head walk (ADR §19 `g-10`) | VSQ `39/168` (flag owner), PSQ §3.8 (reads the flag, owns no barrier state), Block §6.5 | **No** — one producer, one owner, read-only consumers; `VSQ:269`'s stale "STILL OPEN" is XC-1 |
| tag / epoch / reader-guard triple | **PSQ** `79` (§2) for `reader_guard`; tag `idx` = VSQ id (ADR 0022), epoch level = parent `97` | RAW `32` (4 read sites), StoreSetCL `153` (LFST-walk site), parent §1.2a `37` (read mesh), PSQ §3.6 | **No** — PSQ-internal, publication explicitly refused in all four files |
| element→cflow map | **StoreUnit STA** §3.1a `123` (normative home) | PSQ §0/§1.1 `41`, VectorLSQ §0/§1.1, Block §4 rows 12/13 + §3.6(b) | **No** — VectorLSQ explicitly disclaims the build |
| `generation_alloc` (birth edge + handle) | **LRQ** `39` + §1.1/§3.1; returns `[(lq_idx, lrq_idx)]` | LoadUnit §1.2 `71` (latches `lrq_entry_id`), parent W6a `60` | **No** |
| Age matrix over VSQ ids | **VSQ** `59` (`age_matrix` export), §1.3 `158` | PSQ `70/135/242` (reads, "No PSQ-side age matrix (M6)"), LQSupport `113/130` (declines), RAW §3.3, Block §0 | **No** |
| NSQ (parking) | **parent** §3.6 (`parent:171–181`) | Block §0/§2.2/§4 row 3/§6.4a, PSQ §3.0, VectorLSQ §3.1 | **No** |
| `sq_empty` | **parent** §3.4 `158` | LRQ §3.2 (three wake disjuncts), VSQ, Block §0 | **No** |

**G-12 (the known circular case) — verified CLOSED at HEAD.** The ADR §14 G-12 amendment ruled the PARENT owns the table and
required (a) a parent §2 state row, (b) the `insert_load`/`insert_store` fire sites, (c) LoadUnit's citation re-pointed. All three
are present: `parent:98` (`state_pending_lq`, "the parent OWNS it (ADR §14 G-12, MC-12/PAR-1; §3.7)"), `parent:74` (**W18a** =
the latch edge) + `parent:187` (the latch site), and `LoadUnit:139` ("the marks reach this pass on the parent's Q-5′-class
dispatch-latched pending table"). The parent's old W18 "rides Block §3.6" deferral is struck in-row (`parent:73`); Block §3.6's
bullet (`Block:383`) still contains the phrase "the parent's Q-5′-class pending table" but **now names the parent as latcher**
("are latched by the parent's Q-5′-class pending table … and read combinationally by the vector execute edges") — so the loop is
one-directional and the phrase "the parent's" is accurate rather than a deferral. **No finding** — the brief's hypothesis that
this is still HIGH at HEAD is not borne out.

**Circularity elsewhere:** searched every ownership statement whose text names another file as producer. The only residual is
**XC-3**, and it is a contested *row attribution* (W4a vs W4b) rather than a mutual deferral — both endpoints name the PSQ, so
the mechanism has an owner; only the citation is wrong.

**Mechanism with no owner — the next one (J3.3).** `xlate_epoch` is a member of `write_addr`'s slot tuple
(`PSQ:40`, `StoreUnit:67`), written into every PSQ entry at STA and semantically load-bearing ("a `has_exception`/NC store never
reaches this handler"; the stale-re-arm and the epoch-stamped match both key on it once the entry exists), yet **no PSQ §2
table has an `xlate_epoch` field** (`grep xlate_epoch` inside PSQ §2 = 0; the ctrl table carries only the mark bit
`no_valid_translation`), and §3.9 says only "the fresh result clears the mark and writes the address fields". The LRQ by
contrast names its latch explicitly (`LRQ:94`, `entries[i].stale_epoch`). → **XC-2**.

---

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| **XC-1** | **HIGH** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:269`, `:271`, `:279` (and `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:317`) | **Three `[g-*]` open-item entries declare themselves STILL OPEN although the ruling has landed live in the same file — the "zero open flags" claim is false in the flags' own home.** `:269` — "**[g-10 — STILL OPEN; the parent's]** `barrier_processed` setter: ADR 0043 names the flag and its companions but not its producer … **Not ruled by ADR §16/§17**", while `:39` in the same table says "**parent — the rob-keyed ROB-head walk (RULED, ADR §19 `g-10`)**" and parent `:255` says "CLOSED: RULED by ADR §19". `:279` — "**[g-7 — STILL OPEN; the parent's]** … Not ruled by ADR §16/§17", while its own §7 `:273` and parent `:254` carry the ruled quantity. `:271` — "[g-14 — STILL OPEN]", while StoreUnit `:296` and PSQ `:318` say "CLOSED (all three files agree)". PSQ `:317`'s "[g-7 — still OPEN]" contradicts PSQ `:273`'s "RULED (ADR §19 `g-7`)". | ADR §16–§19; ADR Status line ("ZERO OPEN FLAGS"); `fixlog_2026-10-06-grill-final-two.md` "**New inconsistencies: None**" | Rewrite the four rows as tombstones naming their rulings (g-10 → §19, g-7 → §19, g-14 → the `sq_phys_idx` ≡ VSQ-id agreement). The §19 commit edited VSQ §1.1/§3.6 for g-10 but did not sweep the same file's §8 — the identical failure mode §19's own commit message describes for `nsLsElem = 2`. |
| **XC-2** | **HIGH** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:40` (payload), `:89`–`:106` (§2 tables — **no field**), `:214`–`:218` (§3.9) | **Unhoused state: `xlate_epoch` is carried into every PSQ cflow entry at STA and never stored.** `write_addr`'s slot tuple declares it (`(…, memory_type, xlate_epoch, has_exception, …)`), StoreUnit `:67` re-declares it, and §3.9's per-entry rules implicitly require it — but neither §2's data/ctrl table nor the §2 per-thread record has the field, and the `no_valid_translation` mark is a **bit**, not an epoch. Without the epoch stored, a **stale** PSQ entry cannot tell a fresh result from a pre-invalidation one, and §3.9's promise is unavailable: "matching responses by **ADR 0022 tag + epoch** (an epoch-stamped response can never be consumed by a pre-invalidation re-issue)". LRQ does name its latch (`LoadQueueReplay:94` `entries[i].stale_epoch`). | ADR §11 ("epoch-stamped translate responses … so a re-issue can never consume the pre-invalidation result"); ADR §14 G-7(ii) | Add `stale_epoch` (or `xlate_epoch`) to PSQ §2's ctrl table, written at `write_addr` and latched at `mark_stale` — the LRQ's `stale_epoch` row is the model. If instead the epoch truly is not stored, §3.9's "epoch-checked" latency row (`:232`) and the "can never be consumed" claim must be struck. |
| **XC-3** | **MEDIUM** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:221` vs `LSQv2_LSQParentCL_SubBlock_Spec.md:82` (+ `:81`) | **Contradictory citation for the same interface: the deferred RAW fire is attributed to `W4a` by the ruling, and to `W4b` by the row that exists because `W4a` cannot carry it.** `g-V4-adjacent` (§17) splits the id and rules *"the PSQ's two RAW-fire port owners are `g-16`'s, i.e. `W4a`'s, so both PSQ-side fires … are this structure's own outputs"* — and PSQ §3.9 repeats that — **inside the same paragraph** that says "**cite `W4b` for this fire**". The parent's W4b row states the reason the ruling's form is stale: "*PSQ §3.9 and RAW §3.3 both cite 'the parent's `W4a`' for an edge W4a does not carry*". A reader following the ruling's sentence lands on a TLB row. | ADR §16 `g-16` (creates W4a); ADR §17 `g-V4-adjacent` (splits the id); ADR §14 G-1(i) (the fire) | Restate §17's `g-V4-adjacent` sentence to match the rows: `W4a` = the re-issue **carrier**, `W4b` = the RAW **fire's** delivery row; make PSQ §3.9 and RAW §3.3 cite `W4b` for the fire and `W4a` only for the `translate_req`. |
| **XC-4** | **LOW** | `LSQv2_VectorLSQ_SubBlock_Spec.md:231`; `LSQv2_Block_Spec.md:48` and `:687` | **Two unresolvable cross-file `§` citations, one of them inside the note that records the identical fix.** VectorLSQ's MC-5 note says the earlier citation was corrected — "*the earlier citation read 'Block §1.2's `VLoadPorts` row' — **Block §1 has no subsectio*…" — and then cites `Block §2.3` in the same sentence while `Block §1.2` **still occurs verbatim elsewhere in the line's neighborhood** (`grep -n 'Block §1.2'` → this line). Separately, Block asserts "*PSQ **§3.1a** and the parent §3.4 carried it*", but PSQ has no §3.1a — the section before PSQ §3.2 is §3.1 (undivided). | — (citation hygiene) | `Block §1.2` → `Block §2.3`; `PSQ §3.1a` → `PSQ §3.1` (or `§3.2` if the intended referent is the STA write). |
| **XC-5** | **MEDIUM** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:95` vs `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:68` | **Same file's own §8 contradicts the rule §2 states.** §8 is marked "CLOSED" but §2 still carries the pre-ruling text: "*The phase-1 cancel increment rides this structure's … [g-20] family*" vs §3.0's struck "**The cancel increment is the PSQ's alone** (no `credit_return` ever rides `redirect_clean`)". | ADR §15 R1 | Strip the §2 sentence (PSQ §3.0/§3.7 already state the ruled form), or mark it struck in place as VSQ §1.1/§3.2 do. |
| **XC-6** | **LOW** | `LSQv2_StoreUnit_SubBlock_Spec.md:300`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:327`; `LSQv2_VectorLSQ_SubBlock_Spec.md:197` | **Four `[g-*]` ids are asserted CLOSED / registered in the spec set but do not exist in ADR 0043: `[g-14]`, `[g-19-carry]`, `[g-19c]`, `[g-V1]`.** `g-14` is cited as a register item in three files ("STILL OPEN; a register-side confirmation"); `g-19-carry` is introduced as "the StoreUnit's `[g-19-carry]`"; `g-19c` is called "a re-verified tombstone from the `SU:132` fix"; `g-V1` is called "RULED by ADR §14 G-11". The **substance** of all four is settled elsewhere (`g-14` ≡ H6/C1-8, `g-19-carry` ≡ `g-19`, `g-19c` ≡ G-1(ii), `g-V1` ≡ G-11) — only the ids are unbacked. | ADR §17 register-integrity bullet; ADR §14 G-11 | Either add the four ids to ADR 0043's register (with the substantive ruling they alias) or renumber the tombstones onto `g-19`/`g-14`/G-11. Note `g-14`'s unresolved half is *not* a mechanism: Block §0 `:46` already rules `sq_phys_idx` ≡ the VSQ id. |
| **XC-7** | **MEDIUM** | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:39` + `:75`, `:98` vs `:210`, `:233` | **The `generation_alloc` return (ADR §15's R3 AMENDMENT) is stated only in `§6`'s test row and `§7`'s delta — not in §1.1's interface row or §2's mutation discipline.** §1.1's row gives the payload and no return; §2's discipline lists which fields the birth edge writes but never mentions the handle. The ruling requires the *contract* to be stated in LRQ §1.1/§2. The LoadUnit side **is** complete (`LoadUnit:71` "`generation_alloc`: `(tid, cflows: …)` → **`[(lq_idx, lrq_idx)]`** combinationally"). | ADR §15 R3 AMENDMENT (LOD-2/LOD-7); ADR §14 R3 AMENDMENT | Add "→ returns `[(lq_idx, lrq_idx)]` combinationally, one per payload cflow" to LRQ §1.1's `generation_alloc` row and to §2's birth-edge sentence. |
| **XC-8** | **LOW** | `LSQv2_LSQParentCL_SubBlock_Spec.md:246` | **`test_wrow_census.py`'s acceptance text can be read as requiring a row `W6` that must not exist.** The obligation says "**W1–W21** all present, **no duplicate W#**", while the table's rows are W1–W21 *with W6 replaced by W6a/W6b*. Satisfiable under the census paragraph's suffix rule, but a mechanical checker that enumerates `^W6$` **fails**. | ADR §14 G-12's ruling text (cites W18 as the parent's row); ADR §12 R3 | Reword the obligation to "base rows W1–W21 present as themselves or as their ruled split/added variants (W6 ⇒ W6a+W6b; W4 ⇒ +W4a/W4b; W19 ⇒ +W19b), no duplicate W#". |
| **XC-9** | **EDITORIAL** | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44` / `:109` | **Not a defect — recorded and cleared:** the ADR Status line's "RAW's `vsq_id` re-key was HALF-APPLIED set-wide (the PSQ side shipped, its named consumer did not)" is **now fully applied**. The consumer side is live: `RAW:44`'s `store_addr_writeback` payload carries `vsq_id`, and P0 is written `is_after(entries[i].sq_snap, S.vsq_id)` — `rob_idx` persists in the payload as a declared-for-MDP-training field only. Kept as a row so the panel does not re-open it. | ADR §14 G-1 AMENDMENT (MC-13) | none |

---

## Items checked and found clean (so no one redoes this)

1. **Bare `W6` citations** — exactly 2 occurrences set-wide (`LRQ:28`, `parent:250`), both the explicit "W6 SPLIT — W6a/W6b"
   shorthand. The ADR Status line's "three citations pointed at a nonexistent `W6` row" is **fixed**.
2. **`W4a`, `W6a`, `W6b`, `W4b`, `W19b`, `W20`, `W21`** all exist as parent §1.2b rows and say what is claimed of them.
3. **Parent W-row census** — 28 rows, no duplicate W#, W1–W21 covered; each suffixed row sits beside its base row.
4. **`I1`–`I19`** — defined set and cited set are identical; no `I<n>` cites a nonexistent invariant. Block §0's invariant list
   diffed (not sampled).
5. **`[g-*]` resolution** — every bracketed id cited in the specs resolves in ADR 0043 **except** the four of XC-6; every id the
   ADR rules is cited somewhere except the benign `g-4`/`g-V5`/`g-distance`/`g-mark`/`g-reference`.
6. **Cross-file `§` citations — exhaustive, not sampled** (all 15 heading trees parsed): exactly two unresolvable targets, both
   XC-4. `Block §6.4a`, `LoadUnit §3.1a`, `StoreUnit §3.1a`, `LQSupport §1.1a`, `LRQ §3.2a`, `VSQ §3.3a/§3.3b` all resolve.
7. **ADR-section and ADR-sub-id citations** — `§2a/§6a/§7a/§12 R1–R4/§13 R5–R6/§14 G-*+amendments/§15 R1–R5/§16–§19` all exist;
   no spec cites §14 G-<n> for something §15 quietly changed without a "SUPERSEDED by" marker (the two real cases, G-10 and
   G-13, are marked everywhere they appear).
8. **G-12 circularity (the brief's known instance)** — **closed**: parent §2 `state_pending_lq` row + §3.7 + W18a/W18b + the
   struck W18 deferral + LoadUnit §3.3 #1's re-pointed citation all present (`parent:73/74/75/98/185/187`, `LoadUnit:139`).
9. **Retired-term orphan sweep** — `UnalignQueue`, `uq`, `uq_pending`, `xhold`, the high-side pass, `rar_reg`, `credit_return`,
   `promoted()`, `sc_released`/`non_spec_release`, `paddr2`, `memory_type2`, `set_canWB`, `tlb_miss` (payload field): every
   occurrence is a tombstone, a "do not re-introduce" list, or a retirement-table row. No live reference to a deleted referent found.
10. **`sq_phys_idx` key space** — every occurrence reads/asserts "= the VSQ id"; no occurrence uses it as a PSQ/ORB entry id
    (entry ids are `ps_idx`/`orb_idx` throughout, per Block `:669`'s census).
11. **`uop_id` contract** — `uop_id := (entry_id, uop_idx)` in VectorLSQ `:70`; the architectural pair `(rob_idx, uop_idx)` is
    kept distinct and bridged by `vsq_id_of`/W21. Block `:678` records the former double-composition as fixed.
12. **Frontier count = FIVE** at every site that states a count (Block §0/§3.6/§7(d), parent §1.2a/§3.4/§6/§8, VSQ §0/§1.3/§7,
    LRQ §0, PSQ §1.2); PSQ §3.8's "four" is explicitly scoped to that structure's own §3.1a/§3.2/§3.4 facts.
13. **Owner map with no owner and no citer** — none besides XC-2 (`xlate_epoch`); `reader_guard`, the age matrix, the ORB, the
    NSQ, `sq_empty`, `barrier_processed`, the element→cflow map, `generation_alloc` each have exactly one definer and explicit
    decliners in the files that might have claimed them.
14. **ADR §19 application** — `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))` present in parent §3.4/§8, Block §2.3,
    PSQ §1.2/§7; the `barrier_processed` setter present in VSQ §1.1/§3.6, parent §2/§8, Block §6.5; the unflagged
    `nsLsElem = 2` correction present in parent §3.1 #1.

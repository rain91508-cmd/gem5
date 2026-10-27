# A3b — StoreUnit issue side + StoreSetCL (LSQv2 delivered-state review)

**Scope reviewed.** ADR 0043 requirements homed in `docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md` (305 ll.) and `docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md` (234 ll.): §1, §2/§2a, §7, §8, §9, §10 (C-2/C-3/C-9/C-10), §11, §14 (G-1, F1-B/[g-22]), §15 R4, §16 `g-15`, §17 (`g-22`, `g-L13`, `g-P2`, `g-19b`, `g-V4`, `g-18`, `g-cc-split`, `g-store-pc-carrier`), §18 (`g-9`), §20 (M4, M5, M6, `write_data` signature, `mark_store_addr_ready` shrink, `mdp_wakeup`/`vsq_ids`), plus unanticipated-defect hunting (§3.1a completeness, the alignment classification, the three `write_data` sites, §8 discipline, self-attestations).
**Method.** Read both files end to end in windows; read ADR 0043 §1–§20 in full; targeted cross-file greps into Block (`§3.5(a)`, `§2.2`, `§2.6`), PSQ (`write_data`/`write_addr`), VectorLSQ (`§2/§3.4`, `field_idx`, `UNIT_STRIDE_WHOLE`) and LoadUnit (alignment classes) for producer/consumer seams. No test/build/python run. Sibling files read only at cited lines.

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| APPLIED | 44 |
| PARTIAL | 5 |
| MISSING | 2 |
| CONTRADICTED | 2 |
| OVERCLAIM | 1 |
| N/A | 1 |
| UNVERIFIED (not completed before write) | 1 |
| **Total requirement rows** | **56** |

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-A §3.1a's SEGMENT enumeration has no carrier for `field_idx` — MISSING, S1

- **Requirement (ADR §1/§20 M4):** the Vector-STA computes the uop's active flows per addressing mode; §20 M4 rules that the uop **shape** rides `execute_vec_store` because "nothing else in the design carries it to the two computations that need it".
- **Home checked:** `LSQv2_StoreUnit_SubBlock_Spec.md:54` (the `execute_vec_store` payload), `:121` (§3.1a mode enumeration), `LSQv2_Block_Spec.md:365-367` (the E4a port signature), `LSQv2_VectorLSQ_SubBlock_Spec.md:126`, `LSQv2_Block_Spec.md:329-330`.
- **What the text says:** StoreUnit:54 — `"(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand, vma_mask, **vecMode, eew, nf, vl, vstart, nsLsElem**)"`; StoreUnit:121 — `"per addressing mode — UNIT_STRIDE/WHOLE/STRIDED/INDEXED/SEGMENT, keyed on vecMode with vl/vstart bounding the participating range"`.
- **Gap:** the segment flow's address is `base + (e·(nf+1) + field_idx)·(EEW/8)` (VectorLSQ:126), and `field_idx` is a **per-uop** payload field that decode splits out (Block:329, VectorLSQ §8 #9). It is **not** in the M4 shape tuple, **not** on `execute_vec_store` (Block:365-366), and StoreUnit §3.1a never names it. `nf` alone (0..7) gives the field *count*, not *which* field this uop owns; the mod-arithmetic form Q-4 explicitly struck (VectorLSQ:208) is the only way to recover it.
- **Consequence:** an implementer computing SEGMENT store addresses from the port payload either emits every field's address for every segment uop (each field written `nf+1` times, wrong data and wrong `psLsElem` vs credit accounting) or invents `k mod (nf+1)` arithmetic, which ADR Q-4 banned — the cflow set for segment stores is unimplementable from the declared carrier.
- **Suggested fix:** add `field_idx` to §20 M4's tuple on `execute_vec_store` (Block §3.5(a) + StoreUnit §1.1 + VectorLSQ §1.1), or state that §3.1a derives it from an explicit port field; and have §3.1a name it in the SEGMENT row.

---

## 3. S2 findings

### R-B The scalar **size-alignment** check (C-9) has no home in the scalar classification — PARTIAL, S2

- **Requirement (ADR §10 C-9):** "an AMO/SC whose address is not aligned to its size (2/4/8 B) completes with `FaultInfo(addr_misaligned)` — no fragment split, no second translate."
- **Home checked:** `LSQv2_StoreUnit_SubBlock_Spec.md:112-115` (§3.1 #2 a/b/c), `:241` (test).
- **What the text says:** `:113` — `"a. Scalar aligned / in-line misaligned: ONE cflow…"`; `:115` — `"c. Vector misaligned: … **Misaligned AMO/SC raises the same way** (C-9 — no fragment split ever)"`.
- **Gap:** classes (a)/(b) classify scalar addresses **only** by line membership; neither tests alignment against `size`. The C-9 check is stated as a parenthetical **inside the vector clause**, so the scalar path's predicate list has no entry for it. A `size=4` AMO at `addr=2` is in-line → class (a) → one `translate_req`, one `write_addr`, and an executed misaligned RMW — instead of the required `FaultInfo(addr_misaligned)` with no second translate.
- **Consequence:** a misaligned AMO/SC silently performs a misaligned atomic in hardware (or takes an arbitrary route through 2b), rather than faulting; the `test_amo.py` obligation ("misaligned AMO raises (no split — C-9)") has no stated mechanism to implement against.
- **Suggested fix:** add a scalar size-alignment conjunct to §3.1 #2 (a fourth predicate, or a pre-classification early raise), and move the C-9 sentence out of the vector clause into its own scalar-alignment bullet.

### R-C §3.1a omits the VEC-1 natural-alignment invariant that its own bound rests on — MISSING, S2

- **Requirement (ADR §1 bank geometry + `cflow_count ≤ issued flows ≤ nsLsElem`):** worst-case cflows per uop = the flow count.
- **Home checked:** `LSQv2_StoreUnit_SubBlock_Spec.md:121`, `LSQv2_VectorLSQ_SubBlock_Spec.md:87` (`"Natural-alignment invariant (VEC-1 — the property cflow_count ≤ issued flows rests on). Every modelled flow is naturally aligned to its own byte extent"`), `LSQv2_Block_Spec.md:353` (`g-P9` domain with the same reasoning).
- **What the text says:** StoreUnit:121 — `"worst case = the flow count"` — asserted, with **no** premise; `grep -n 'VEC-1|natural-align|straddle'` over StoreUnit = **0 hits**.
- **Gap:** the bound is only true because every flow is naturally aligned (the VEC-1 fix, `EEW = 64` domain for `UNIT_STRIDE_WHOLE`). The StoreUnit — the block that performs the split — states the conclusion and never the premise, and does not state the `EEW = 64` domain on the mode it lists (see R-E). An implementer who admits a non-aligned flow extent gets cflows-per-uop > flow count > `nsLsElem`, overflowing the credit reservation with no assert to catch it.
- **Suggested fix:** one clause in §3.1a: "every active flow is naturally aligned to its own byte extent (VectorLSQ VEC-1), hence no flow straddles a 64 B line and cflows-per-uop ≤ flow count"; plus assert `psLsElem ≤ nsLsElem`.

### R-D Alignment classification: StoreUnit says "three-way", LoadUnit says four (F-63) — CONTRADICTED, S2

- **Requirement (quality; ADR §7's s0 check):** the two s0 alignment checks should be comparable; LoadUnit's F-63 fix promoted the classification to **four** classes.
- **Home checked:** `LSQv2_StoreUnit_SubBlock_Spec.md:19, 35, 111, 112` (all live: `"alignment three-way"`, `"Alignment three-way (scalar + vector …)"`); `LSQv2_LoadUnit_SubBlock_Spec.md:122` — `"FOUR classes (F-63 — the former \"three-way\" wrongly folded a class into `aligned`…)"`, `:38`, `:252`, `:298`.
- **What the text says:** StoreUnit:112 — `"2. **Alignment three-way (scalar + vector, ADR 0043 §7 + ADR §15 R4):**"` with clauses a/b/c.
- **Analysis:** for the store path the two *scalar* live classes (aligned and in-line-misaligned) genuinely collapse — §3.1 #2a states `"ONE cflow"` for the merged class and both cases produce identical hardware (one translate, one slot, one beat), so the store has no behavior to distinguish. **The four-way text is therefore correct for stores; the defect is the wording plus the cross-file seam.** LoadUnit's F-63 record explicitly says the "three-way" name was wrong *because in-line misaligned was folded into aligned* — a reader of both files sees one file name the same defect "fixed" and the other still carrying the struck name.
- **Consequence:** a test writer writing one shared "s0 alignment classification" test for both units derives incompatible class enums (3 vs 4); a reviewer greps `three-way` and re-litigates a fixed flag.
- **Suggested fix:** rename to e.g. "alignment classification (2 scalar classes + vector raise — in-line is not folded silently: it is a labelled class in #2a)" and add a cross-ref to LoadUnit F-63 explaining the asymmetry. **The `in-line-misaligned` input *is* stated** (`:113`: `"an in-line misalignment (any bank pattern, incl. 16 B-crossing within one 64 B line)"`) — only the class *count* label is stale.

### R-E §3.1a lists `UNIT_STRIDE_WHOLE` on the store path without its `EEW = 64` domain — PARTIAL, S2

- **Requirement (ADR §17 `g-P9`):** "add the `EEW = 64` domain to Block §3.5(a) #1's `UNIT_STRIDE_WHOLE` row."
- **Home checked:** `LSQv2_StoreUnit_SubBlock_Spec.md:121`; `LSQv2_Block_Spec.md:353` (APPLIED); `LSQv2_VectorLSQ_SubBlock_Spec.md:78/162` (`"load-only, §4 #5"`).
- **What the text says:** StoreUnit:121 — `"per addressing mode — UNIT_STRIDE/WHOLE/STRIDED/INDEXED/SEGMENT"`.
- **Gap:** two defects in one word: (i) no `EEW = 64` domain is repeated at the site that consumes it (VectorLSQ §2 is the normative home, so this is a citation gap, not a second source); (ii) the mode is **load-only** — a whole-chunk store is an `EEW = 8` unit-stride store (VectorLSQ:162), so listing WHOLE as a *store* addressing mode tells an implementer to write a mode branch that can never legally fire. `grep 'UNIT_STRIDE_WHOLE' StoreUnit` = 0 hits outside :121.
- **Suggested fix:** drop WHOLE from §3.1a's store list with a "(load-only; VectorLSQ §4 #5)" note, or keep it with the `EEW = 64` domain and the load-only marker.

### R-F `StoreUnit:266` still says the `write_addr` bound is "**one** call" — CONTRADICTED (internal), S2

- **Requirement (ADR §20 M6):** `write_addr` is per-cflow, `psLsElem` calls per uop, bound `≤ storeAddrPorts + VStoreAddrPorts`; §20 M6 also says the record at `StoreUnit:292` must point to M6 and "does not still assert a single wide call".
- **Home checked:** `LSQv2_StoreUnit_SubBlock_Spec.md:266` (§7 table, H10/C1-9 row) vs `:67`, `:132`, `:172`, `:296`.
- **What the text says:** `:266` — `"| **H10 / C1-9** — the `write_addr` slot bound | §1.2 `write_addr` row; §3.1a; §3.2 #1a (**one** call, `psLsElem ≤ MaxFlowNum`) |"`.
- **Gap:** every normative body site correctly says "one **slot** per call, `psLsElem` calls"; this §7 cross-reference row still says "**one call**", which reads as the pre-M6 single-wide-call model. **Verified separately: `:292` is clean** — it is the "rulings with NO StoreUnit text site" paragraph and makes no call-count claim; the `g-5a` record that M6 corrected now lives at `:296` and correctly points to ADR §20 M6. So the reported `:292` worry is a **false alarm**; the real residue is `:266` (and the ADR's own line reference is off by 34).
- **Consequence:** a reader skimming §7's compliance table concludes the interface is one call per uop and writes a `write_addr` payload with `psLsElem` slots — the exact struck form.
- **Suggested fix:** `:266` → "`psLsElem` calls, one slot each (ADR §20 M6); `psLsElem ≤ MaxFlowNum` is the per-uop total".

---

## 4. S3 findings (one line each)

- **S3-1** `StoreUnit:125` cites `"VectorLSQ §3.3 #2"` — VectorLSQ has §3.1/§3.2/§3.4… (no §3.3); the builder-disclaimer text is at VectorLSQ **§3.2** (#2). Dangling section cite.
- **S3-2** `StoreUnit:121` cites `"VectorLSQ §3"` for the mode-keyed active-flow enumeration — the formulas are VectorLSQ **§3.4** (its §3.3 does not exist; see S3-1). A reader sent there cannot resolve it.
- **S3-3** `StoreUnit:133` (§3.2 #1b) states the once-per-`(cflow, epoch)` rule **only** as "the once-per-cflow discipline (§3.5 #3)"; ADR §14 F1-B names §3.2 #1b as the site that must state *once per (cflow, epoch)*. The epoch form is present at `:80` (§1.2 C1-10a, site 3) and `:233` (§6) — **PARTIAL, the fact exists in the file but not in the section the ruling names.**
- **S3-4** `StoreUnit:241` self-attests `"assert grep UnalignQueue in live code = 0"`; ADR §20's closing note **deleted this class of attestation** ("the in-spec `grep = 0 / verified` attestations are deleted rather than re-certified — four of seven were false"). Also the obligation is unexecutable as written (no "live code" under `pymtl3/o3-block-tests/LSQv2_StoreUnit/`). — OVERCLAIM.
- **S3-5** `StoreSetCL:17` first clause: `"v1's seqnum-keyed tables are re-keyed to sq_idx/rob_idx"` — but every state-table key in the file is `vsq_id` (`:67`, `:68`) and `:30` glosses `SQIdxW` as "the same width under a legacy spelling". The alias is declared *within* `:17` (its own gloss), so this is **not** the contradiction the main agent flagged as unverified — the residue is the stale first clause only.
- **S3-6** `StoreUnit:184` says "`set_can_wb` (this block's only influence on drainability…)" — but §1.2's `set_executed` row is the C1-10b `executed` setter, and `set_can_wb` is the VSQ retire walk's; the two names are not reconciled in this file (terminology survivor).
- **S3-7** `StoreUnit:5` banner (`ADRs carried`) restates whole ADR sections in prose at 3.1 KB; §0 then restates them. Not a defect, but it doubles the surface a "which wording is live" check must cover.

---

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | §1 coalescing by **line membership**, not contiguity | APPLIED | StoreUnit:121 (`Coalescing is by line membership, not address contiguity`) |
| 2 | §1 bank conflict within a line **splits**; 1 beat/cflow | APPLIED | StoreUnit:121 |
| 3 | §1 `FlowIssueRate = 1` is the generation pacer | APPLIED | StoreUnit:67, :121 (cited as the per-call bound's premise); :292 registers `g-1` as no SU site |
| 4 | §2/§2a allocate at STA, one entry per cflow | APPLIED | StoreUnit:17, :132 |
| 5 | §2/§2a release `free += nsLsElem − psLsElem` at STA | APPLIED | StoreUnit:17, :132, :262 |
| 6 | §15 R4 cross-line scalar = 2 cflows, 1 VSQ entry, own PA + memoryType | APPLIED | StoreUnit:114, :172 |
| 7 | §15 R4 UnalignQueue DELETED (`uq`/`uq_pending`/`xhold`/`is_frag1` high-side pass); hits tombstones only | APPLIED | StoreUnit:92, :102, :103, :173, :219, :269, :297; `uq_pending` = 0 hits; every `xhold` hit struck/tombstone |
| 8 | §15 R4 `nsLsElem = 2` for every scalar store | APPLIED | StoreUnit:17, :111, :132, :232 |
| 9 | §8 STD uop-granular `vstd[uop]` + per-cflow `write_data` loop | APPLIED | StoreUnit:98, :165, :166 |
| 10 | §8 STD-before-STA temp-store in an ORB entry | APPLIED | StoreUnit:166, :182, :235 |
| 11 | §10 C-2 `amo_rec[…]={rs2,amo_op,size,old,fired}` at STD, completed by `amo_old_value`, ONE `write_data` | APPLIED | StoreUnit:101, :147 |
| 12 | §10 C-3 STD accept for `is_atomic` does NOT call `write_data` | APPLIED | StoreUnit:147, :240 |
| 13 | §10 C-9 misaligned AMO/SC → `FaultInfo(addr_misaligned)`, no split/2nd translate | **PARTIAL** | stated StoreUnit:115 but only inside the *vector* clause; no scalar predicate (R-B) |
| 14 | §10 C-10 `translate_req` `is_load` → 3-valued `cmd ∈ {st, atom_w}` named, not bool | APPLIED | StoreUnit:66 (`cmd ∈ {st, atom_w}`), :116 |
| 15 | §7 vector unaligned raises — s0 gains a vector term | APPLIED | StoreUnit:19, :35, :112, :115 |
| 16 | §14 G-1 site 1 = the StoreUnit STA-s1 fire | APPLIED | StoreUnit:68, :77-78, :133 |
| 17 | §14 G-1 AMD: RAW age compare re-keyed on `vsq_id` — §3.2 #1b agrees | APPLIED | StoreUnit:68 (one payload slot per cflow, intra-uop-guarded — no `rob_idx` age claim); RAW file is the home |
| 18 | §14 F1-B/[g-22] RAW once per (cflow, epoch), stated in §3.2 #1b | **PARTIAL** | epoch form at StoreUnit:80, :233; §3.2 #1b (:133) only says "once-per-cflow" (S3-3) |
| 19 | §16 `g-15` map builder = StoreUnit STA, §3.1a normative home | APPLIED | StoreUnit:123, :280, :301 |
| 20 | §20 map home → per PSQ/ORB entry data buffer; SU citations updated (per-entry sets at address-ready, no uop-level map) | APPLIED | StoreUnit:98, :124, :166, :273; `elem_to_cflow` token = **0** hits |
| 21 | §17 `g-V4` completion surface = `set_store_delivery_done(tid, uop_id)` | APPLIED | StoreUnit:70, :282 |
| 22 | §17 `g-18` `barrier`-field widening APPROVED | APPLIED | StoreUnit:53, :117, :302 |
| 23 | §20 M4 shape rides `execute_vec_store`; the three "role discharged at accept" claims corrected | APPLIED | StoreUnit:16, :54, :127 (`a prose claim … is the defect M4 names`), :255 |
| 24 | §20 M4 shape **completeness** for §3.1a's computation | **MISSING** | `field_idx` absent from StoreUnit:54 and Block:365; formula at VectorLSQ:126 needs it (R-A) |
| 25 | §20 M5 `is_frag1` = cross-line LINE INDEX; no live "distinct idx" / "collects both at s1" | APPLIED | **live/struck state verified:** live at StoreUnit:66, :116, :172, :178, :219, :289, :299 all say LINE INDEX / "across cycles"; `"distinct idx"` and `"at s1"` occur only inside `**STRUCK**`/`(the former … clause is STRUCK)` spans at :116, :178, :299. `:19`/`:113` are **not** M5 sites — they are the alignment "three-way" label (R-D) |
| 26 | §20 M6 `write_addr` per-cflow, 1 slot/call, bound `storeAddrPorts + VStoreAddrPorts` | APPLIED | StoreUnit:67, :132 |
| 27 | §20 M6 release fires once at the call that BEGINS allocation; no counter / partial rule | APPLIED | StoreUnit:67, :132, :172, :183, :207 |
| 28 | §20 M6 the `g-5a` record points to M6, not a single wide call | APPLIED | StoreUnit:296 (`g-5a / [g-5-adjacent] CORRECTED (ADR §20 M6)`); **`:292` makes no call-count claim — the reported :292 concern is unfounded** |
| 29 | §20 `write_data` = PSQ §1.1 `(tid, entry_id, byte_lanes, data)`, extras trailing — **all three** caller sites | APPLIED | 3 fires enumerated: **(1)** scalar accept StoreUnit:145; **(2)** vector routing loop StoreUnit:166; **(3)** AMO `amo_old_value` StoreUnit:147; (SC resolution StoreUnit:155 adopts the same order with the two data args absent). Callee agrees: PSQ:41, PSQ:138 |
| 30 | §17 `g-19b` mixed hit/Nack per-slot reading ratified (§3.2 #5) | APPLIED | StoreUnit:141, :174, :286, :305 |
| 31 | §17 `g-cc-split` two ordinary tags, `DTLBPorts = 7`, cross-line pass settled (§3.6) | APPLIED | StoreUnit:178, :284 |
| 32 | §3.1a completeness — all modes, SEGMENT, release, masked-off allocate nothing | **PARTIAL** | release + masked-off APPLIED (StoreUnit:121); SEGMENT lacks `field_idx` (R-A); WHOLE listed without domain/load-only marker (R-E) |
| 33 | §17 `g-P9` `EEW = 64` domain agreement | **PARTIAL** | Block:353 + VectorLSQ:78 APPLIED; StoreUnit:121 lists WHOLE bare (R-E) |
| 34 | §3.1a `nsLsElem − psLsElem` release stated | APPLIED | StoreUnit:121, :132 |
| 35 | §8 Open Items: no live "STILL OPEN" for a ruled flag | APPLIED | StoreUnit:296-305 — all nine rows are `CLOSED`; StoreSetCL:220-234 — all five `CLOSED`. **No ruled flag presented as open in either file.** |
| 36 | Alignment classification vs LoadUnit F-63 four-way; in-line input stated | **CONTRADICTED** | StoreUnit:19/:35/:111/:112 "three-way" vs LoadUnit:122 "FOUR classes (F-63 …)"; in-line input IS stated at :113 (R-D) |
| 37 | VEC-1 natural-alignment invariant stated where the split bound is asserted | **MISSING** | StoreUnit:121 asserts `worst case = the flow count` with 0 VEC-1/natural-align/straddle hits (R-C) |
| 38 | §8 self-attestation discipline | **OVERCLAIM** | StoreUnit:241 `assert grep UnalignQueue in live code = 0` — ADR §20 deleted this class (S3-4) |
| 39 | §9 vector stores get LFST entries, CSR-gated | APPLIED | StoreSetCL:20, :46 (`is_vector_uop?` gate), :211 |
| 40 | §9 entries **per-uop**, not per-cflow | APPLIED | StoreSetCL:20, :76, :163 |
| 41 | §9 vector-load SSIT query/training at instruction PC; LFST perf-only for vectors | APPLIED | StoreSetCL:163, :190 |
| 42 | §17 `g-22` — cite Block §2's four rows, don't restate | APPLIED | StoreSetCL:24, :149, :192, :205, :225 (`this spec is a CITOR`); Block:646 carries the rows |
| 43 | §17 `g-L13` delete `rar_reg` | N/A | `rar_reg` = 0 hits in StoreSetCL (it is LRQ's home — sibling-owned) |
| 44 | §18 `g-9` `VEC_LFST_ENABLE` = `slvpredctl` bit 9, reset 0, static cfg input, §5 row | APPLIED | StoreSetCL:38, :156, :172, :211, :220 |
| 45 | §17 `g-P2` `updateLFST` → `mark_store_addr_ready`, `sq_idx` → `vsq_id` | APPLIED | StoreSetCL:19, :48, :106, :185, :206 |
| 46 | §18 `g-store-pc-carrier` — `storeList {valid,vsq_id,pc,ssid,rob_idx,addr_ready}`; `alloc_store` inserts `pc`; §3.2 #0 states `vsq_id → store_pc` | APPLIED | StoreSetCL:68, :46, :87, :96 |
| 47 | §20 `mark_store_addr_ready` shrinks to `(vsq_id)`; `ssid`/`storeSetHit` deleted; reason = "handler reads only `vsq_id`" | APPLIED | StoreSetCL:48, :110-112 (`ssid is not needed … for anything else in this handler`), :177, :232 |
| 48 | §20 `execute_store_addr`'s own `ssid` field deleted | APPLIED | StoreUnit:53 (`**`ssid` is REMOVED from this payload`…), :136 |
| 49 | §20 `mdp_wakeup` payload spelled **`vsq_ids`**, StoreSetCL §1.2 normative | APPLIED | StoreSetCL:56, :231 |
| 50 | §11 StoreSet trains **per presented payload** | APPLIED | StoreSetCL:94, :173 |
| 51 | §14/§15 `ss_dep`/`C_MA` with `block_ref` = the predicted VSQ entry | APPLIED | StoreSetCL:86, :176 (`st_addr_ready_frontier`); the LRQ-side `C_MA` key is the sibling's home |
| 52 | LFST walk among the reader-guard's nine sites | UNVERIFIED | not swept (PSQ `g-PE` is the guard's home; the StoreSetCL `storeList` walk is stated as a bounded CAM at :118) |
| 53 | `free_store(tid, vsq_id)` has a port row | APPLIED | **row EXISTS** — StoreSetCL:50 (`§1.1` callee row) + :121 (§3.4 #5) + :144 (§4) + :226 (`g-P7 CLOSED`). The "no port row" report is **false** |
| 54 | `:17` vs `:30` key spelling | PARTIAL | alias declared inside :17's own gloss + :30's legacy note; first clause still says tables "re-keyed to `sq_idx`/`rob_idx`" while `:67/:68` key `vsq_id` (S3-5) |
| 55 | `write_addr` "one call" residue at `StoreUnit:266` | CONTRADICTED | see R-F (S2); `:292` clean, `:296` correct |
| 56 | §8 discipline on both files | APPLIED | no open/ruled-flag mismatch found; all `OPEN` tokens are `CLOSED` headings |

---

## 6. Flags for the architect (spec gaps, open decisions)

1. **`field_idx` has no carrier on the store execute port (R-A, S1).** ADR §20 M4's shape tuple was written from the *load*-side participation formula (`[vstart, min(vl,vl_eff)) ∩ mask`), which does not need it; the store's SEGMENT address formula does. Decision needed: widen `execute_vec_store` (and symmetrically `execute_vec_load`) with `field_idx`, or restore a declared derivation. This is a **new** ruling, not a mis-applied one.
2. **C-9's scalar home (R-B).** Either §3.1 #2 gains a scalar size-alignment class, or the architect should record that the AMO/SC size check happens at the AddressCalcFU before the LSQ — in which case StoreUnit must say so instead of burying C-9 in the vector clause.
3. **The ADR's own line references to this file are stale:** §20 M6 cites `StoreUnit:292` for the `g-5a` record; the record is at **`:296`** (and `:292` is clean). §20 also cites `StoreUnit:82`/`:113` in other rulings — reviewers working from ADR line numbers will read the wrong rows.
4. **Alignment class count:** recommend an explicit cross-file note (StoreUnit ↔ LoadUnit F-63) recording *why* the store keeps three names and the load uses four, so the next sweep does not re-file R-D.
5. **Not verified before this report was written:** the LFST-walk membership of the reader-guard's nine sites (row 52), and sizing arithmetic at `MinimalLsqV2Config` for `storeAddrPorts + VStoreAddrPorts` against M6's call bound (I5/I6 makes it hold per instance, but the config numbers were not computed).

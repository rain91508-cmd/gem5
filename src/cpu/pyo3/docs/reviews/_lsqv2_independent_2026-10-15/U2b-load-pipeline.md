# U2 — Independent Review: Load Pipeline (LoadUnit / LoadQueueRAR / LoadQueueRAW / LoadQueueReplay)

- Reviewer: unit U2 (independent; no prior review material read)
- Baseline: git commit `004886cdf8`
- Date: 2026-10-15
- Primary sources: ADR 0043 (full), plan-set Rev S3, CONTEXT.md term records (L589–end), Template, the four in-scope spec files; token sweeps via Grep over all 15 `LSQv2_*` specs.
- Scope: `LSQv2_LoadUnit_SubBlock_Spec.md`, `LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md`.

## Findings

---

### U2-1
- **Severity:** M
- **Category:** faithfulness
- **Location:** LSQv2_LoadUnit_SubBlock_Spec.md:98 · LSQv2_LoadQueueRAR_SubBlock_Spec.md:68 · LSQv2_LoadQueueRAW_SubBlock_Spec.md:73 · LSQv2_LoadQueueReplay_SubBlock_Spec.md:83 (+ ADR 0043 §20 G-23)
- **Finding:** All four files' §2 internal-state tables still use the pre-G-23 column head:
  `| Field | Reset | Written by | Meaning |`
  ADR §20 G-23 ruled: *"seven files are still on an old head at the time of ruling and are converted by this bullet"*, because the `Written by` head *"cannot express a clearer"*. These four files are exactly on that old head, and several of their fields have exit-path clearers the head cannot express (LRQ `entries[i].early_fired` cleared at final completion/kill; RAR/RAW `entries[i].allocated` cleared by free-law/squash/revoke; LoadUnit `stale`, `early_fired`).
- **Expected (ADR §20 G-23):** *"Every per-occupancy field — per VSQ id, per PSQ/ORB slot, per MergeBuffer slot, per StoreUnit record — is either written at the admission/alloc edge or cleared there."* — with the column-head conversion ordered set-wide.
- **Fix direction:** Convert the four §2 column heads to a `Set / cleared by` form (the G-23-ruled head) and enumerate each field's clearer(s) in the converted column.

---

### U2-2
- **Severity:** m
- **Category:** clarity
- **Location:** LSQv2_LoadUnit_SubBlock_Spec.md:72 (+ ADR §14 G-2 / §20 G-41)
- **Finding:** The `dcache_load_pa_req` output row declares `LoadToDCacheReq(paddr, size, data, bank_map, idx, is_frag1, memory_type, cflow_hint)` and states *"`data` is the **`VLENB`-wide cflow beat** (one byte per dcache bank…)"*. On a **read request**, the beat's bytes originate in the D-Cache, so `data` has no issuer-side value at s0/s2 issue; the row's own rationale explains only `bank_map` ("exactly what the return beat's direct partial write consumes") and leaves `data` unfillable at issue. G-2 rules only that *"the D-Cache read/write data width aligns to `VLEN`… `LoadToDCacheReq` widens symmetrically"* — the field is sanctioned, but its request-side semantics are never defined.
- **Expected:** A request payload field must be either populated by the issuer or explicitly declared reserved/unused on the read path (the response `LoadDCacheResp` is where the beat data arrives, §3.4 row 6).
- **Fix direction:** One sentence stating the request-side meaning of `data` (e.g. byte-lane descriptor / reserved on the read path; the beat data rides `LoadDCacheResp`).

---

### U2-3
- **Severity:** m
- **Category:** consistency
- **Location:** LSQv2_LoadUnit_SubBlock_Spec.md:190 vs :194 (+ ADR §20 G-45)
- **Finding:** §3.7 says the block's vector-path contribution is *"the **per-request** `fu_early_complete` / `fu_nack` pair of §3.8 (**which are per-cflow**, not per-uop-destination)"*, while §3.8 states the ruled form: *"VECTOR (ADR §20 G-45 — the early is per-uop): at most **ONE `fu_early_complete` per uop**, fired at the **first probe hit among the uop's cflows**… later sibling hits fire nothing."* An implementer reading §3.7 alone would fire one early per vector cflow, contradicting G-45's per-uop dedupe (`uop_early_fired`).
- **Expected (ADR §20 G-45):** *"(i) **the early is per-uop**: at most ONE `fu_early_complete` per uop, fired at the first probe hit among its cflows, carried by a new `uop_early_fired` bit in `state_coalesce`."*
- **Fix direction:** Reword §3.7's parenthetical to "per-request events, but the early is per-uop deduped (§3.8/G-45)".

---

### U2-4
- **Severity:** m
- **Category:** faithfulness
- **Location:** LSQv2_LoadQueueReplay_SubBlock_Spec.md:152 (+ ADR §20 G-35)
- **Finding:** §3.4 Return path still reads: *"**complete** (→ **MergeBuffer byte-fill** or scalar writeback; LRQ free via §3.1's s3 `enqueue` complete kind)"*. G-35 superseded the gather/byte-fill: *"each cflow writes **its own elements, partially, into the renamed destination**… The MB keeps only the exec-context mask and the per-element completion bitmap."* LoadUnit §3.1a #4 explicitly strikes "the former return-beat scatter into the MergeBuffer slot". The LRQ return-path summary therefore names the superseded data path as the complete fate's effect.
- **Expected (ADR §20 G-35):** *"the first arrival initialises the rest… Later cflows patch in"* — a direct partial write, not a byte-fill of the MB slot.
- **Fix direction:** Replace "MergeBuffer byte-fill" with "direct partial write into the renamed destination (G-35, LoadUnit §3.1a #4)".

---

### U2-5
- **Severity:** m
- **Category:** clarity
- **Location:** LSQv2_LoadUnit_SubBlock_Spec.md:60 (+ ADR §17 `g-L14`, CONTEXT M3)
- **Finding:** The `lrq_reissue` input row describes its payload as *"`lrq_idx` … + the LRQ entry's cflow payload (incl. its stored resolved address — **line + bank map**)"* — omitting the stored **VA**. The same file's §3.10 requires it: *"when `retranslate` is set, the pass issues `translate_req` from the entry's stored `vaddr`"*; LRQ §1.3 carries the full enumeration *"VA + line PA + bank_map"* and §2/M3 records *"the VA is stored because the re-translate needs it"*. The parenthetical enumeration is incomplete in the file that consumes the field.
- **Expected:** The payload enumeration in the consumer must match the producer's (LRQ §1.3: VA + line PA + bank_map).
- **Fix direction:** Extend the parenthetical to "VA + line + bank map".

---

### U2-6
- **Severity:** m
- **Category:** duplication
- **Location:** LSQv2_LoadUnit_SubBlock_Spec.md:58 vs :140 (and §6 `test_ordering_gate.py`:270) (+ ADR §14 G-12)
- **Finding:** Two carriers are declared for the same five ordering marks on the **scalar** path. §1.1's `execute_load` payload lists `sq_snap, … strictly_ordered, aq_class, ss_dep{valid, sq_idx, strict}` as payload members, while §3.3 #1 (and the §6 test) state the marks *"reach this pass on the **parent's Q-5′-class dispatch-latched pending table** (keyed `lq_idx`)… read combinationally here by **both** the scalar and the vector halves"* (G-12). No strike or precedence note reconciles the payload copy with the table copy — a consumer cannot tell which is operative (two mechanisms for one job).
- **Expected (ADR §14 G-12):** the Q-5′ dispatch-latched pending table is the marks' carrier; *"LoadUnit §1.1's attribution note is corrected to name the pending table."*
- **Fix direction:** Either strike the redundant payload members in §1.1 (keeping only `rob_idx/sre_id/pc` for the anchor and `lq_idx` as the table key) or state that the payload copies are dispatch-latch inputs and the table is the sole read path.

---

### U2-7
- **Severity:** m
- **Category:** duplication
- **Location:** representative: LSQv2_LoadUnit_SubBlock_Spec.md:161,163,171,173 · LSQv2_LoadQueueRAW_SubBlock_Spec.md:95,171,183,191,199 · LSQv2_LoadQueueReplay_SubBlock_Spec.md:119,124,127,158,190 · LSQv2_LoadQueueRAR_SubBlock_Spec.md:11,17 (+ ADR §14 G-6 / §13 R5)
- **Finding:** The mechanism "a nuke is squash + refetch, unconditionally; the stored-VA departure is the live-entry replay kind only" is restated in full — including the same R1-amended/row-6b replacement argument — at ≥15 sites across the four files. G-6's Homes name exactly two spec sites for the fix (LoadUnit §3.4/§3.5; RAW §7's dangling wording). CONTEXT's "W-row discipline" requires every other file to *"cite it by name and section and state only its own half"*; these are full restatements, and one of them already drifted once (RAW §7's row needed the LOD-5 re-word).
- **Expected:** One normative home states the mechanism; siblings cite.
- **Fix direction:** Single-source the statement (LoadUnit §3.4/§3.5), reduce sibling occurrences to one-line citations.

---

## COVERAGE TABLE — ADR 0043 rulings whose `Homes:` name LoadUnit / RAR / RAW / LoadQueueReplay

Status: VERIFIED = mechanism quote-checked in the named section(s). NOT-FOUND = no load-side content exists at the named home (the mechanism is store-side or parent-side; the load-side home appears over-listed — an ADR checklist issue, not a spec defect, per the closing note's unlisted-dependent search).

| ADR § | Ruling | Homes in my four files | Status |
|---|---|---|---|
| §10 | C-2 RMW hook | LoadUnit §1.2/§3.9 | VERIFIED |
| §10 | C-8 NC/MMIO atomics fault | LoadUnit §3.9/§3.4 row 2 | VERIFIED |
| §10 | C-9 misaligned AMO raises | LoadUnit §3.9 | VERIFIED |
| §10 | C-10 atomic translate class | LoadUnit §3.1 #2 | VERIFIED |
| §11 | TLBI stale-on-entry + epoch | LRQ §2/§3.6, LoadUnit §3.10 | VERIFIED |
| §11 | squash-on-TLBI rejected (the TLBI-path bullet) | LRQ §2/§3.6 | VERIFIED |
| §11 | violation register class-pending (RAR half) | RAR §0 (W8 consume side) | VERIFIED |
| §11 | fu_early_complete entry-deduped | LoadUnit §3.8, LRQ §3.7 | VERIFIED (incl. G-45 re-base) |
| §11 | credit-metered sizing | LRQ §0 | VERIFIED |
| §11 | parent publication / `st_data_ready_vec` retired | LRQ §0/§3.2, LoadUnit §1.3 | VERIFIED |
| §11 | Q40 per-uop `create_vec_load` | LoadUnit §0/§3.7 | VERIFIED |
| §12 | R1 `sq_snap` pre-own-reserve | LoadUnit §0/§3.9, RAW §0, LRQ §3.2 (C_ST) | VERIFIED |
| §12 | R3 LRQ allocation at generation | LRQ §1.1/§3.1, LoadUnit §1.0/§1.2/§3.1a | VERIFIED |
| §13 | R5 visibility hold (unified) | RAW §0/§3.1/§3.2, LRQ §1.2/§3.2a, LoadUnit §1.3, RAR §0/§5 | VERIFIED |
| §13 | R1-AMENDED (store-retire gate; load-side consequence) | LoadUnit §3.4 row-6 note | VERIFIED |
| §13 | row-6b park REPLACED | LoadUnit §3.4/§3.5 | VERIFIED |
| §14 | G-1 third fire site + MC-13 re-key | RAW §0/§1.1/§3.3/§3.4/§8 (consumer-side home) | VERIFIED |
| §14 | G-4 RAR registration lifetime | RAR §0/§2/§3.3, LRQ §0/§2/§3.1, LoadUnit §1.2/§3.4 | VERIFIED |
| §14 | G-5 I16 match-site-only | LoadUnit §0, RAW §0/§3.1/§3.3 | VERIFIED |
| §14 | G-6 nuke = squash + refetch | LoadUnit §3.4/§3.5, RAW §7, LRQ §3.2a/§3.5, RAR §0 | VERIFIED |
| §14 | G-7 `tlb_walk_done` split | LRQ §1.2/§2/§3.2/§3.6, LoadUnit §3.2 #4/§3.10 | VERIFIED |
| §14 | G-8 `promoted()` folds into visibility | LRQ §3.2 (C_SMF), LoadUnit §3.4 | VERIFIED |
| §14 | R3 AMENDMENT (LOD-2: `generation_alloc` returns `lrq_idx`) | LRQ §1.1/§2/§3.1, LoadUnit §1.0/§1.2/§2/§3.2 | VERIFIED |
| §14 | F1-B once per (cflow, epoch) | RAW §3.3 | VERIFIED |
| §14 | R4 AMENDMENT (ring-distance; superseded in part by §20 G-18) | RAW §0/§1.4, LRQ §0/§1.2, RAR §0 | VERIFIED (files carry the amended G-18(2) liveness-gate form) |
| §15 | R2 zero-participation load completes vacuously | LoadUnit §3.1a #1 | VERIFIED |
| §15 | R4 two-cflow cross-line store (load side) | LoadUnit §3.6, RAR §0, RAW §1.1/§3.3 | VERIFIED |
| §15 | R5 G-11 scope | LoadUnit §2/§7 | VERIFIED |
| §16 | `g-1`/`g-P6` pacing pair | LoadUnit §1.0/§1.2/§3.1a/§7/§8, LRQ §1.1/§3.8/§8 | VERIFIED |
| §16 | `g-PE` reader_guard | RAW §0, RAR §0 | VERIFIED |
| §16 | `g-L15` mb_index/lq_idx echoes | LoadUnit §1.1/§2, LRQ §2 | VERIFIED |
| §16 | `g-L11` data_ready_frontier | LRQ §1.2/§3.2/§8, LoadUnit §3.4/§8 | VERIFIED |
| §17 | `g-L12` byte-key map re-derivation | LRQ §2 (normative home) | VERIFIED |
| §17 | `g-L13` rar_reg DELETED | RAR (normative home), LRQ §0/§2/§3.1, RAW §7 tombstone | VERIFIED |
| §17 | `g-L14` retranslate transport | LRQ §1.3/§3.6, LoadUnit §1.1/§3.10 | VERIFIED |
| §17 | `g-frag1` keep the store-side bit | LoadUnit §0, RAR §7, RAW §7 (cited, not restated) | VERIFIED |
| §17 | `g-13` VSQ head walk owns R2/R3 | RAR §2/§3.3, LRQ §2/§7 (named) | NOT-FOUND (store-side walk; no load-side content at the named sites) |
| §17 | `g-19b` safe per-slot mixed hit/Nack | RAR §2/§3.3, LRQ §2/§7 (named) | NOT-FOUND (store-side STA registration; no load-side content at the named sites) |
| §18 | `g-store-pc-carrier` | RAW §1.3/§3.4/§8 | VERIFIED |
| §20 | M1 `sta_done` conjunct (consumer halves) | LoadUnit §1.3 (visibility key note) | VERIFIED |
| §20 | M4 uop shape rides the ports | LoadUnit §1.1 | VERIFIED |
| §20 | M5 (+G-9) `is_frag1` store-side line index | LoadUnit §0/§1/§4, LRQ §1/§2 | VERIFIED |
| §20 | W4a/W4b attribution | RAW §1.1/§7 | VERIFIED |
| §20 | UnalignQueue tombstone | LoadUnit §0/§7 | VERIFIED |
| §20 | `vsq_ids` spelling | LRQ §1.1 (mdp_wakeup) | VERIFIED |
| §20 | `uops[]` → `ls_insts[]` split | LoadUnit §1.1/§2/§7 | VERIFIED |
| §20 | PSQ exports `stale_count` | LRQ §1.3, LoadUnit §1.2 (has_stale OR) | VERIFIED |
| §20 | `entries[i].fault` kept + producer | RAW §1, LRQ §6 (named) | NOT-FOUND (VSQ/PSQ-side fault record; no RAW/LRQ content at the named sites) |
| §20 | `mark_store_addr_ready` shrink to `(vsq_id)` | LRQ §1/§3 (C_MA/vsq_ids), RAW §1/§2 (named) | PARTIAL — LRQ half VERIFIED; RAW half NOT-FOUND (no RAW-side content) |
| §20 | `scheduled` set at generation / cleared at fate | LRQ §0/§2/§3.1/§3.3, LoadUnit §3.1a/§3.8; RAR §0/§6 (named) | PARTIAL — LRQ/LoadUnit VERIFIED; RAR half NOT-FOUND |
| §20 | R4 ring-distance constructed (lemmas) | RAW §0/§1.4 (named) | VERIFIED (as amended by G-18) |
| §20 | G-2 `drained` carries `sta_done` | RAR §0, LRQ §1/§2, LoadUnit §3/§1 (consumer halves) | VERIFIED |
| §20 | G-3 `sta_done` clears at admission (LRQ consumer note) | LRQ §0 (I17 bullet, explicitly named) | VERIFIED |
| §20 | G-4 (rob_idx,uop_idx) squash key — as amended by G-38 | LoadUnit §1.1/§3.4, RAR §0/§2, RAW §0/§2, LRQ §2/§3.5 | VERIFIED |
| §20 | G-5 LSQ→IQ interface | LoadUnit §1.1/§2, LRQ §2 (named) | PARTIAL — LoadUnit VERIFIED (cluster_id/iq_local_id on the port); LRQ §2 has no G-5 content (G-34's pair is there instead) |
| §20 | G-6 DTLB E2 addendum scope | LRQ §3.2 (C_TM), LoadUnit §3.1 #2 | VERIFIED |
| §20 | G-7/G-8 ReadOperand/WriteBack owners | LoadUnit §1.1 | VERIFIED (producer-side citation) |
| §20 | G-10 stale re-arm on the mark | LRQ §3.6, LoadUnit §3.10 | VERIFIED |
| §20 | G-11 tlb_hint := lrq_idx | LoadUnit §1.1/§3.1/§3.2, LRQ §1.1/§2/§3.2 | VERIFIED |
| §20 | G-12 zero-participation store (registered absence) | RAW §7, LRQ §0 | VERIFIED |
| §20 | G-13 vl/vstart instruction-level + participation uop-range term | LoadUnit §3.1a #1 | VERIFIED |
| §20 | G-14 free_width drain rate | LRQ §3.5/§4/§8 | VERIFIED |
| §20 | G-16 identity outlives the kill | LoadUnit §3.1 #2/§3.2 #4, LRQ §1.1/§2/§3.5 | VERIFIED |
| §20 | G-18 liveness gate (stale target never compared) | RAW §3.2 #4/§3.3, RAR §3.3, LRQ §3.2, LoadUnit §3.3 #1 | VERIFIED |
| §20 | G-30 epoch advances at the mark | LRQ §1.2/§2/§3.6, LoadUnit §3.1 #2/§3.10 | VERIFIED |
| §20 | G-31 Nack keeps pre-translation fields; `line_idx` deleted | LoadUnit §0 | VERIFIED |
| §20 | G-32 clip at producer and retry (load-side guarantee) | LoadUnit §3.1a #3 | VERIFIED |
| §20 | G-33 `LQIdW` load age key | RAR §2/§3.3/§3.4/§3.5, LRQ §3.2/§3.5 | VERIFIED |
| §20 | G-34 kill_real_complete identity + rate; `pass_in_flight` | LRQ §1.1/§1.3/§2/§3.3, LoadUnit §1.2/§3.1a #3 | VERIFIED |
| §20 | G-35 per-cflow partial writeback | LoadUnit §3.1a #4/§3.5 (see U2-4 for the LRQ residual) | VERIFIED (with U2-4 residual) |
| §20 | G-36 RAW same-pass bypass | RAW §1.1/§3.3/§4/§5/§6; LoadUnit §3.5 unchanged | VERIFIED |
| §20 | G-37 RAR allocation/query width split | RAR §1.1/§1.2/§2/§3.4/§3.5/§4/§6 | VERIFIED |
| §20 | G-38 squash boundary = ROB slot | LoadUnit §1.1/§3.4, RAR §1.1/§2/§3.3, RAW §1.1/§2/§3.2, LRQ §1.1/§2/§3.5 | VERIFIED |
| §20 | G-41 `cflow_hint := lrq_idx` | LoadUnit §1.2/§3.4/§4, LRQ §3.5 (hold includes the echo) | VERIFIED |
| §20 | G-42 mark-and-drain | LoadUnit §3.4 row 1, RAR §3.3 #2, RAW §3.2 #2, LRQ §3.5 | VERIFIED |
| §20 | G-44 NC head-authorization, one shot | LoadUnit §1.3/§3.3 #3/§3.5 | VERIFIED (local derivation from the published `rob_head` is a faithful implementation of "issued from Commit's head publication") |
| §20 | G-45 per-uop early/compensation | LoadUnit §2/§3.8 | VERIFIED (see U2-3 for the §3.7 wording residual) |
| §20 | G-48 VLQ held until echoes land (`lq_free_edge`) | LRQ §3.5 (free rule paragraph) | VERIFIED |
| §20 | G-49 below-vstart preservation | LoadUnit §3.1a #1/#4 | VERIFIED |

Table notes: (a) the NOT-FOUND/PARTIAL rows are ADR-side `Homes:` over-listings — the mechanisms are store-side or VSQ-side and no load-side content exists at the named sections; recorded here per the closing note's "unlisted-dependent search" so the checklist owner can prune them. (b) Each file's §8 register was checked against its body: LoadUnit §8 (4 tombstones — all RULED, consistent), RAR §8 (None — consistent), RAW §8 (1 closed item + tombstones — consistent), LRQ §8 (5 tombstones — all RULED, consistent).

## Superseded-model token sweep (Grep, all 15 specs)

Tokens swept: per-flow PSQ slots, marker bundle, born-`vec_inactive`, in-entry `paddr2`/cross, LRQ==VLQ sizing tie, `st_data_ready_vec`, whole-chunk splice, F-59/F-60/F-61/F-62 fix directions, seqnum as a functional key, UnalignQueue (+`xhold`/high-side re-inject), per-flow range reservation & whole-range marking, `sc_released`/`non_spec_release`, `VecUopEntries`, `mark_store_addr_ready`'s `ssid`/`storeSetHit` args, phantom `promoted(block_ref)`, `rar_reg`, `sq_idxs`, `uops[]`, per-uop vl/vstart pre-slices, `free_width` as accept cap, `is_frag1` as store-side class discriminator, `line_idx`, within-bundle admission subtraction, "replays from its LRQ entry's stored VA" applied to a nuke. **Result: no live occurrence in any of the 15 specs** — every hit sits in a strike/tombstone/deleted/negative-control context (e.g. `rar_reg` only as "DELETED", `paddr2` only as "superseded", `promoted(` only as "the phantom … is deleted", `line_idx` only as G-31's strike). The one superseded-model phrase found as live text is U2-4 ("MergeBuffer byte-fill", LRQ §3.4).

## Totals

- **By severity:** B: 0 · M: 1 · m: 6 (7 findings)
- **By category:** faithfulness 2 (U2-1, U2-4) · consistency 1 (U2-3) · clarity 2 (U2-2, U2-5) · duplication 2 (U2-6, U2-7)

## Top-3 findings

1. **U2-1 (M)** — the §20 G-23 column-head conversion ("Written by" → a head that can express clearers) is unapplied in all four load-family §2 tables, leaving several exit-path-cleared fields unrepresentable.
2. **U2-4 (m)** — LRQ §3.4 still names the superseded "MergeBuffer byte-fill" as the complete fate's data path, contradicting G-35's direct partial write.
3. **U2-6 (m)** — the scalar ordering marks have two unreconciled declared carriers (the `execute_load` payload and the G-12 Q-5′ pending table) in the same file.

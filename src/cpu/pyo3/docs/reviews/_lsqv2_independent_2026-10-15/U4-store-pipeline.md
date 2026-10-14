# U4 — Store pipeline unit review (StoreUnit + StoreSetCL)

- Unit: U4 (independent reviewer, store pipeline)
- Date: 2026-10-15
- Baseline: git commit 004886cdf8
- Scope: `LSQv2_StoreUnit_SubBlock_Spec.md` (314 lines), `LSQv2_StoreSetCL_SubBlock_Spec.md` (241 lines)
- Authorities read in full: ADR 0043 (§1–§20, chunked), plan-set Rev S3, CONTEXT.md term-record range (from :589), Block template.
- Method: ADR read fully first; both spec files read fully; every ADR ruling whose `Homes:` names either file located and quote-checked; Grep token sweeps for the superseded-model list across the two files and the 15-spec set where cross-file consistency required (parent W-rows, VectorLSQ record naming). No file under `docs/reviews/`, no status.md/session_log.md, no WebSearch. No spec file modified.

---

## Findings

### U4-1
- Severity: M
- Category: faithfulness
- Location: StoreUnit §0 (`:16`), §1.1 `execute_vec_store` row (`:54`), §6 `test_vec_sta_cflow.py` row (`:239`), §7 v1-port bullet (`:261`); cf. ADR §20 record-split ruling (`uops[]` → `ls_insts[]`)
- Finding: The superseded per-uop VectorLSQ record name survives as live text in four places, with the pre-split "freed at this very accept" rationale:
  - `:16` "the VectorLSQ `uops[]` record that held it is **freed at this very accept** (ADR §14 G-11) — so the shape is not merely *read before* that free, it is **carried INTO it by this port**"
  - `:54` "the VectorLSQ `uops[]` record is freed at this very accept (ADR §14 G-11)"
  - `:239` test obligation "…with the VectorLSQ record freed at that same accept"
  - `:261` "…the VectorLSQ record holding it is freed at this very accept (§1.1)"
- Expected: ADR §20: "the VectorLSQ uop record is split by LIFETIME: `uops[]` → `ls_insts[]`, and `VecUopEntries` is DELETED"; the per-instruction `ls_insts[rob_idx]` record holds only cross-uop config and frees on the instruction's **last** uop (Block §:627: "the edge is that of the instruction's **last** store uop"); "The store's post-issue per-uop record is therefore **empty**." The same StoreUnit file already cites the ruled name at `:276` ("the VectorLSQ `ls_insts[]` instruction record (ADR §20)"), so the file contradicts itself.
- Fix direction: replace `uops[]` with `ls_insts[]` at :16/:54/:261 and reword the "freed at this very accept" rationale (the shape rides the port per M4 regardless; the per-instruction record frees on the last sibling); re-scope the :239 test assertion accordingly.

### U4-2
- Severity: M
- Category: faithfulness
- Location: StoreSetCL §1.1 `check_inst` row (`:45`); §7 delta bullet (`:189`); ADR §20 (`mark_store_addr_ready` SHRINKS to `(vsq_id)`)
- Finding: `:45` still routes the deleted argument: "For a **store**, the `ssit_hit`/`ssid` half seeds `alloc_store` and the uop's `ssid` field (echoed to StoreUnit **for the W4 call**)." `:189` repeats: "the new halves feed `alloc_store`, the uop `ssid` echo (**W4**), and V2-F4."
- Expected: ADR §20: "`mark_store_addr_ready` SHRINKS to `(vsq_id)`; `ssid` and `storeSetHit` are DELETED… The `execute_store_addr` payload's own `ssid` field is dead with it… and is deleted." StoreUnit §1.1: "`ssid` is REMOVED from this payload (RULED 2026-10-07)". StoreSetCL's own §0 W4 pin, §1.1 `mark_store_addr_ready` row, §3.3 and §6 test all state the shrink — the `check_inst` row and the §7 bullet are the un-migrated half.
- Fix direction: strike the "echoed to StoreUnit for the W4 call" clause at :45 and the "(W4)" tie at :189; the SSID halves feed `alloc_store` only.

### U4-3
- Severity: m
- Category: self-containment
- Location: StoreSetCL §2 `state_storeList` row (`:68`)
- Finding: "the array is per-thread — **the parent's §1 §1.1 rule is unchanged (`state_storeset[tid]`, §2's opening)**". `state_storeset` occurs nowhere in `LSQv2_LSQParentCL_SubBlock_Spec.md` (grep = 0) and nowhere else in StoreSetCL; the parent's mesh rows name the block "StoreSetCL" with no such state row.
- Expected: every cross-reference (file + section) must resolve (template/Block conventions; the set's own phantom-citation rule, cf. ADR §20 M1's retraction of a phantom `PSQ §3.1a` cite).
- Fix direction: re-point to the actual parent row (the §1.2a mesh / §1.2b W1 row that routes `check_inst`/`alloc_store`) or delete the parenthetical.

### U4-4
- Severity: m
- Category: clarity
- Location: StoreUnit §3.2 #1c (`:140`) + §1.2 `mark_store_addr_ready` row (`:70`); ADR §20 M6 (the run is `psLsElem` s1 stages)
- Finding: Under M6 a vector uop's STA run spans `psLsElem` cycles (one `write_addr` per s1 stage), but the spec never states **which** stage's edge fires the single per-uop `mark_store_addr_ready(vsq_id)` and the addr-ready event: §3.2's effect list (a/b/c) reads as "fire at s1" for every stage of the run, while §1.2/§3.3 scope it "once per store uop" and StoreSetCL §6 asserts "a multi-cflow store uop produces **one** call". Firing at the first edge would also wake `C_MA` waiters before the uop's later cflows have addresses (the frontier is per-uop VSQ-id granularity).
- Expected: an implementable spec pins the edge; V2-F2 keys readiness events on "the `write_addr` edge", which is ambiguous for a multi-call run.
- Fix direction: state that the single call fires on the **last** cflow's `write_addr` edge of the uop's run (when the whole uop's address set is PSQ-visible), and say so in §1.2/§3.2 #1c.

### U4-5
- Severity: m
- Category: faithfulness
- Location: StoreUnit §3.2 #1b (`:137`); ADR §14 F1-B/[g-22] (Homes include "StoreUnit §3.2")
- Finding: §3.2 #1b justifies the site split with "the **once-per-cflow** discipline (§3.5 #3) is what keeps the split safe" — but §3.5 #3's once-per-cflow rule is the **write_data delivery** discipline, and F1-B re-keyed the RAW fire discipline to **once per (cflow, epoch)** with re-fire on re-promotion. The (cflow, epoch) form appears in this file only at the C1-10a note (site 3) and in §6's `test_sta_miss_fault.py` wording, not at the ruled home §3.2 #1b.
- Expected: ADR §14 F1-B: "the once-per-cflow discipline becomes **once per (cflow, epoch)**, uniformly with G-1's deferred fire… Align StoreUnit §3.2 #1b, PSQ §3.6/§3.9, RAW §3.3."
- Fix direction: restate #1b's discipline as once-per-(cflow, epoch) (site 1 fires once per pass; a stale re-issue at a new epoch is a legal re-fire), and stop citing §3.5 #3 for the RAW fire.

### U4-6
- Severity: m
- Category: clarity
- Location: StoreUnit §2 `sc_rec` row (`:101`); ADR §20 G-23
- Finding: the row's clear-site list reads "…resolution clears; **cleared when the record is (re)armed at the admission edge** (ADR §20 G-23 — a recycled `vsq_id` is born SC-record-free…)". Nothing is "armed" at the admission edge (arming is `sc_eval`'s act, §3.4 #2); G-23's doctrine is that the per-occupancy field is **cleared at the admission edge**. The sentence conflates the G-23 admission-edge clear with the arming verb and reads self-contradictory next to "resolution clears".
- Expected: ADR §20 G-23: "Every per-occupancy field … is either written at the admission/alloc edge **or cleared there**."
- Fix direction: reword to "cleared at the admission edge (G-23); `resolution` clears it within an occupancy" — the `amo_rec`/`fault_latch` rows (`:102`/`:103`) already use the correct form.

---

## COVERAGE TABLE — every ADR 0043 ruling whose `Homes:` names StoreUnit and/or StoreSetCL

| ADR ruling | File(s) checked | Status |
|---|---|---|
| §9 (vector LFST, per-uop, CSR-gated) | StoreSetCL (intro/§0/§1.1/§5/§6); StoreUnit §1.2 (CSR cite) | VERIFIED |
| §10 VSQ-only barrier placeholders (incl. `barrier` carrier) | StoreUnit §1.1/§3.1 #4/§6/§7 | VERIFIED |
| §10 AMO-DRAIN (scope AMO+LR+SC, `aq_class`→`C_ST`) | StoreUnit §0/§3.3 #3/§6 | VERIFIED |
| §10 C-2 (RMW hook, `amo_rec`, Q-5′ transport, pre-own-reserve `sq_snap`) | StoreUnit §2/§3.3 #3/§6 | VERIFIED |
| §10 C-3 (single-write discipline) | StoreUnit §3.3 #3/#5 | VERIFIED |
| §10 C-8 (NC/MMIO atomics fault) | StoreUnit §3.1 #2c/§5/§6 | VERIFIED |
| §10 C-9 (misaligned AMO raises) | StoreUnit §3.1 #2c | VERIFIED |
| §10 C-10 (`atom_w` translate class) | StoreUnit §1.2/§3.1 #3 | VERIFIED |
| §11 B-7 (entry-driven Nack retry) | StoreUnit §3.2 #3/§3.8/§5 | VERIFIED |
| §12 R1 (`sq_snap` pre-own-reserve) | StoreUnit §0 header/§2/§3.3 #3/§6/§7 | VERIFIED |
| §12 R2 (PSQ owns `PSQCredits`) | StoreUnit §3.1a/§3.2 #1a/§7; StoreSetCL §5 (no credit path) | VERIFIED |
| §14 G-1 (third RAW fire site + vacuous carve-out) | StoreUnit C1-10a/§3.2 #4/§6/§8 | VERIFIED |
| §14 G-2 (beat width; `write_addr` granularity NOT ruled by it) | StoreUnit §1.2/§8 [g-5] | VERIFIED |
| §14 G-12 (Q-5′ marks carrier; owner = parent) | StoreUnit §1 (Q-5′ key refs); StoreSetCL §1.0/§1.1 | VERIFIED (weak) |
| §14 G-13 — SUPERSEDED by §15 R4 | StoreUnit §0/§1.0/§2/§3.6/§5/§7 (supersession markers) | VERIFIED |
| §14 F1-B/[g-22] (once per (cflow, epoch)) | StoreUnit §3.2 #1b | **DEFECT (U4-5)** |
| §14 R4-amendment (no-alias condition; refined by §20 G-18) | StoreSetCL §1/§2 (`VSQIdW` storage; §3.1 #3 liveness gate) | VERIFIED (as refined by G-18) |
| §15 R2 as amended by §20 G-12 (zero-participation store) | StoreUnit §3.1a/§3.3 #6/§6 | VERIFIED |
| §15 R3 (`DTLBPorts = 7`) | StoreUnit §1.2/§3.6 settled note/§8 | VERIFIED |
| §15 R4 (two ordinary cflows; UQ deleted) | StoreUnit §2/§3.6/§5/§7; StoreSetCL §5 (scalar `nsLsElem = 2`) | VERIFIED |
| §16 g-P5 (`uop_drained` W20) | StoreSetCL §0/§1.1/§3.4 #5/§7.1/§8 | VERIFIED |
| §16 g-1/g-P6 (pacing pair, `FlowIssueRate = 1`) | StoreUnit §1.2 `write_addr` row | VERIFIED |
| §16 g-15 (map builder = StoreUnit STA; per-entry home) | StoreUnit §3.1a/§2/§3.5 #2/§8 | VERIFIED |
| §16 g-16 (`W4a` = DTLB re-issue only) | StoreUnit §1.2/§3.8/§7 | VERIFIED |
| §16 g-cc-split (two ordinary tags; census holds) | StoreUnit §3.1 #3/§3.6/§4/§8 | VERIFIED |
| §16 g-PE (reader_guard PSQ-internal) | StoreSetCL §5 | VERIFIED |
| §17 g-11 (`sc_released`/`non_spec_release` retired) | StoreUnit §7/§8 | VERIFIED |
| §17 g-13 (VSQ head walk owns R2/R3; fault identity) | StoreUnit §1.2 `set_executed` row | VERIFIED |
| §17 g-17 (ORB data-only two-event free) | StoreUnit §3.5 #2 (temp-store cross-ref) | VERIFIED (weak) |
| §17 g-19b (mixed hit/Nack per-slot) | StoreUnit §3.2 #5/§3.6 #2/§6/§8 | VERIFIED |
| §17 g-V4 (`set_store_delivery_done`, W19b) | StoreUnit §1.2/§3.5 #3/§7 | VERIFIED |
| §17 g-V5 (operand tuple on Q-5′ table) | StoreUnit §3.1a (operands from port) | VERIFIED (weak) |
| §17 g-P2 (`mark_store_addr_ready` rename) | StoreSetCL §0/§1.0/§1.1/§2/§3.3/§4/§7/§8; StoreUnit §1.0/§1.2/§3.2 #1c | VERIFIED |
| §17 g-P7 (`free_store`, row 8b) | StoreSetCL §1.1/§3.4 #5/§4/§6/§7.1/§8 | VERIFIED |
| §17 g-18 (`barrier` widening APPROVED) | StoreUnit §1.1/§3.1 #4/§7/§8 | VERIFIED |
| §17 g-frag1 (bit kept; M5 line index) | StoreUnit §1.2/§3.1 #3/§3.6/§5/§7 | VERIFIED |
| §17 g-22 (four sizes homed in Block §2.2) | StoreSetCL §0/§2/§5/§7.1/§8 (citor) | VERIFIED |
| §18 g-9 (`slvpredctl.VEC_LFST_ENABLE` bit 9, 0x5C2, reset 0) | StoreSetCL §1.0/§1.1/§5/§6/§7.1/§8; StoreUnit §1.2 (cite) | VERIFIED |
| §18 g-store-pc-carrier (`store_pc` from `storeList`) | StoreSetCL §1.1/§2/§3.2 #0/§6; StoreUnit §1.2 (site-1 payload per RAW §1) | VERIFIED |
| §19 g-10 (`barrier_processed` setter = rob-keyed walk) | StoreUnit §1.2 (placeholder demarcation) | VERIFIED |
| §20 M2 (`reserve_credits` keyed by `vsq_id`) | StoreSetCL §5; StoreUnit §1/§3 (PSQ-owned arithmetic) | VERIFIED (weak) |
| §20 M3 (FREE/DEALLOC two triggers; `free_store` event-agnostic) | StoreSetCL §1.1/§3.4 #5/§6 | VERIFIED |
| §20 M4 (uop shape rides `execute_vec_store`) | StoreUnit §0/§1.1/§3.1a/§6 | VERIFIED |
| §20 M5 (`is_frag1` = cross-line line index) | StoreUnit §1.2/§3.1 #3/§3.6/§4/§5/§6 | VERIFIED |
| §20 M6 (`write_addr` per-cflow; release once on first call; M6(d) cost) | StoreUnit §1.2/§3.1a/§3.2 #1a/§3.7/§4/§6 | VERIFIED |
| §20 `W4a`/`W4b` reconciliation | StoreUnit §1.2 C1-10a/§3.2 #1b/§7/§8 | VERIFIED |
| §20 UnalignQueue tombstone reaches the specs | StoreUnit §1/§2/§5/§7 | VERIFIED |
| §20 case-collision ids (G-13 vs g-13, G-10 vs g-10) | StoreUnit §7/§8 | VERIFIED |
| §20 `mdp_wakeup` payload = `vsq_ids` | StoreSetCL §1.2/§8; StoreUnit §3.3 #2 (W14 cite) | VERIFIED |
| §20 record split (`uops[]` → `ls_insts[]`; store post-issue record empty) | StoreUnit §0/§1.1/§6/§7 | **DEFECT (U4-1)** |
| §20 `elem_to_cflow` per PSQ/ORB entry | StoreUnit §2/§3.1a/§3.5 #2/§6 | VERIFIED |
| §20 `xlate_epoch` stored (PSQ entry; request-stamped) | StoreUnit §1.1 s1_l/§1.2/§3.1 #3 | VERIFIED |
| §20 link list explicit (`link_next`/`link_head`) | StoreUnit §3.6 #2/§4 (link-list order) | VERIFIED (weak) |
| §20 `entries[i].fault` producer | StoreUnit §1.2/§2 | VERIFIED |
| §20 `mark_store_addr_ready` shrink to `(vsq_id)` | StoreUnit §1.1/§1.2/§3.2 #1c/§6; StoreSetCL §0/§1.1/§3.3/§6 | **DEFECT (U4-2)** — StoreSetCL :45/:189 stale |
| §20 G-1 (three-branch cancel return; `psLsElem_latched`) | StoreSetCL §5; StoreUnit §1/§4 (PSQ-owned) | VERIFIED (weak) |
| §20 G-2 (`drained` carries `sta_done` + placeholder carve-out) | StoreUnit §4 (sta_done conjunct note) | VERIFIED (weak) |
| §20 G-3 (`sta_done` clears at admission) | StoreUnit §4 (weak; PSQ-owned) | VERIFIED (weak) |
| §20 G-4 (load-side squash re-key; store-side carve-out kept) | StoreUnit §1.1/§3.9/§6 | VERIFIED |
| §20 G-5 (vector ports gain `cluster_id`/`iq_local_id`) | StoreUnit §1.1 | VERIFIED |
| §20 G-6 (E2 addendum fields consumed: `cmd`/`epoch`/`tlb_hint`) | StoreUnit §1.2/§3.1 #3/§3.2 #1/§4 | VERIFIED |
| §20 G-9 (M5 scoped to `translate_req`; drain needs no index) | StoreUnit §1.2/§3.8 (re-issue re-presents s0 bit; retry presents 0) | VERIFIED |
| §20 G-11/G-11a/G-16/G-19 (store TLB txn table; slot hold; RETRY; alloc callee) | StoreUnit §1.2/§3.1 #3/§3.2/§3.8/§3.9/§6 | VERIFIED |
| §20 G-12 (zero-participation store completes vacuously) | StoreUnit §3.1a/§3.3 #6/§6 | VERIFIED |
| §20 G-13 (`vl`/`vstart` instruction-level; `uop_idx` term in participation) | StoreUnit §3.1a | VERIFIED |
| §20 G-20 (`epoch` stamped on request, echoed) | StoreUnit §1.2/§3.1 #3/§3.2 #1/§3.8 | VERIFIED |
| §20 G-21 (FREE follows RETIRE; vacuous store retires normally) | StoreUnit §3.1a/§3.3 #6/§6 | VERIFIED |
| §20 G-22 (credit release via parent fan-out; PSQ listener) | StoreUnit §3.1a (producing edge; PSQ §3.0 cited) | VERIFIED |
| §20 G-23 (clear-at-admission doctrine; `amo_rec`/`fault_latch`) | StoreUnit §2 | VERIFIED (wording garble = U4-6 on `sc_rec`) |
| §20 G-30 (epoch compare vs current level; advance at mark) | StoreUnit §3.2 #1/§3.8 | VERIFIED |
| §20 G-31 (Nacked slot keeps pre-translation fields; `nack:1`; `line_idx` deleted) | StoreUnit §1.2/§3.2 #3/§6/§7 | VERIFIED |
| §20 G-32 (two-placed clip; `fault_latch`) | StoreUnit §2/§3.1 #2c/§3.2 #4/§3.6/§6 | VERIFIED |
| §20 G-33 (`VSQIdW` storage in StoreSetCL) | StoreSetCL §1/§2/§7.1 | VERIFIED |
| §20 G-36 (no `staNukeQueryReq`; rationale re-pointed to P0 bypass) | StoreUnit §5 | VERIFIED |
| §20 G-38 (squash boundary = ROB slot; no `uop_idx`) | StoreUnit §1.1/§3.4 #4/§3.9/§6 | VERIFIED |
| §20 G-42 (mark-and-drain; `rsv` clears at mark; no `tlb_txn` free on kill interplay) | StoreUnit §1.1/§3.4 #4/§3.9 | VERIFIED |
| §18 `accept_vec_uop` convention | VectorLSQ-owned; no StoreUnit/StoreSetCL duty | n/a (not a home) |
| §20 G-11 store-table side note (Homes to StoreUnit §3.1/§3.2) | covered by the G-11/G-16/G-19 row above | VERIFIED |

Superseded-model token sweep (Grep, both files): `per-flow PSQ slots` 0 · `marker bundle` 0 · `born-vec_inactive` 0 · `paddr2`/`cross` only in supersession headings (StoreUnit :174/:224) · `LRQ==VLQ` 0 · `st_data_ready_vec` only as retired (StoreUnit :150; StoreSetCL :213) · `whole-chunk splice` 0 · `memory_type2` only as superseded need (:306) · `seqnum` only as v1 `producer_seqnum` widening record (StoreSetCL :17/:91/:189) · `UnalignQueue`/`xhold`/`uq`/`uq_pending` only as DELETED markers · high-side re-inject only as struck · per-flow range reservation 0 · `sc_released`/`non_spec_release` only as retired (StoreUnit :256/:294) · `VecUopEntries` 0 (live) · `mark_store_addr_ready`'s `ssid`/`storeSetHit` only as DELETED — except U4-2's two stale sites · phantom `promoted(` 0 · `sq_idxs` 0 (live; only struck at StoreSetCL :238) · `uops[]` live at 4 sites — U4-1 · per-uop `vl`/`vstart` pre-slices 0 · `is_frag1`-as-class-discriminator fully amended to line index · `line_idx` only struck (StoreUnit :68/:282) · within-bundle admission subtraction 0 · `staNukeQueryReq` only as rejected (StoreUnit :230) · dual-class CBO/FENCE 0.

§8 register check: StoreUnit §8 — all ten entries CLOSED, none contradicted by the body (spot-checked `g-5`/M6, `g-15`, `g-18`, `g-19`, `g-19b`, `g-19c`, `g-cc-split` against body text). StoreSetCL §8 — first item "REGISTERED, no open flag"; all others CLOSED/RESOLVED, consistent with the body. No live "STILL OPEN" presentation found in either file.

---

## Totals

- By severity: **B 0 · M 2 · m 4** (6 findings)
- By category: faithfulness 3 (U4-1, U4-2, U4-5) · clarity 2 (U4-4, U4-6) · self-containment 1 (U4-3) · consistency 0 · coherence 0 · duplication 0

## Top 3 findings

1. **U4-1** — StoreUnit still presents the deleted per-uop `uops[]` record as live in 4 sites (one a test obligation), contradicting the §20 `ls_insts[]` split that the same file cites at :276.
2. **U4-2** — StoreSetCL §1.1/§7 still route the deleted `ssid` "echo to StoreUnit for the W4 call", half-applying the §20 `mark_store_addr_ready(vsq_id)` shrink that the same file seals elsewhere.
3. **U4-4** — for a vector uop whose M6 run spans `psLsElem` s1 stages, no spec states which stage's `write_addr` edge fires the single per-uop `mark_store_addr_ready`/addr-ready event, leaving wakeup timing ambiguous.

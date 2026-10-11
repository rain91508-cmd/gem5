# A8: plan-set fidelity inventory

**Scope:** plan-set → spec/ADR fidelity for the three LSQv2 plans (plan-1 = 2026-10-02-plan-set-lsq-v2.md; plan-2 = 2026-10-02-plan-set-lsq-v2-spec-set.md; plan-3 = 2026-10-03-plan-set-lsq-v2-refinement.md) against the 15 `LSQv2_*` specs and ADR 0043 §12–§20. Authority: ADR 0043 wins on conflict. Verdicts: (i) SPECIFIED · (ii) SUPERSEDED (ADR cite) · (iii) DEFERRED (cite) · (iv) **DROPPED-SILENTLY = fidelity gap**. Plans' own in-place `[SUPERSEDED …]` markers and blanket headers count as record for (ii).

**Verdict:** 0 B / 1 MAJOR / 3 MINOR

**Rollup:** 68 inventory rows — (i) 48 · (ii) 15 · (iii) 3 · (iv) 2 (→ A8-1, A8-2). All R*/V* mechanism ids, plan-1 §0 scope classes, §1.4 frozen/E1–E4 promises, §4 validation commitments, §5 ADR impacts, §6 risks, plan-2 §0/§2/§5/§6/§7, plan-3 §1–§5 gate decisions and §7 test obligations were checked; mechanisms the ADR §12–§20 plainly restate are marked "restated" without re-verification (panels A4–A7 cover those).

## Findings

**A8-1 [MAJOR][FIDELITY]** — plan-2 §3 card 1's W0 acceptance test — "interface-contract test (every frozen port present with the v1 signature, from W0)" (`2026-10-02-plan-set-lsq-v2-spec-set.md:147`) — never reached any spec and was never deferred: no test row across the 15 specs names a frozen-port-presence/signature check (grep `signature|frozen.*test|port census` → only the seqnum-pass-through rows), and `pymtl3/o3-block-tests/LSQv2_Block/` (the card's own test dir) appears in zero specs. The §3.1 census (`LSQv2_Block_Spec.md:263` ff.) and §8's "every §3.1 port maps 1:1 (unchanged signature" row are prose only. Authority: plan-2 §3 card 1; the frozen-interface promise itself is plan-1 §1.4. Impact: the one red test that would catch a dropped/reshaped v1 port before cutover does not exist as a spec obligation, so the freeze rests on prose a reviewer must manually diff. Fix: add a Block §7 row `test_interface_contract.py` (assert every §3.1 v1-frozen port present with its v1 signature; E-extensions listed exhaustively).

**A8-2 [MINOR][FIDELITY]** — plan-1 §4 regression commitment to `PYO3_SS_STATS` / `PYO3_DISABLE_STORESET` instrumentation with the `_ss_instrument.py` copy discipline (`2026-10-02-plan-set-lsq-v2.md:569`) has 0 hits in all 15 specs and in ADR 0043, and no deferral cite; the Metrics row it was meant to feed did carry over (`LSQv2_Block_Spec.md:628`). Impact: the "violations trained / set_dependent / clear_lfst fire count" metrics have no named measurement mechanism, so a later implementer may re-derive or drop the counters. Fix: one clause in Block §7's Metrics bullet naming the stats hook (or an explicit "tooling-level, out of spec scope" note).

**A8-3 [MINOR][FIDELITY]** — plan-3 §2 SG-9 ("probe-skip predicate vs XS `mmio`, test-visible", `2026-10-03-plan-set-lsq-v2-refinement.md:101`) has 0 hits in the ADR and all 15 specs, and was queued to Gate 5/6 with no recorded disposition. Re-verification: the substance is *mostly* present — Block §5's classification states "PMA-non-cacheable Memory maps to `memoryPbmtIo` (matches XS `resp.mmio = !cfg.c`)" (`LSQv2_Block_Spec.md:481`), the Q-9 hand-written truth-table oracle is mandated (`LSQv2_Block_Spec.md:616`), and `test_probe_skip.py` asserts `¬isCacheable ⇒ zero VAProbeReq` (`LSQv2_LoadUnit_SubBlock_Spec.md:269`) — but the specific boundary sentence SG-9 asked for (v2's probe-skip key is the physical-attribute `¬isCacheable`, identified with XS's `mmio` hint) is nowhere stated on the probe-skip row itself. Impact: a test author cannot tell whether XS's `mmio` variant and v2's predicate are the same oracle. Fix: one sentence at Block §5's probe-decision map row.

**A8-4 [MINOR][RECORD]** — plan-3 §7's enumerated test obligations (13 named A/B files + edits to 8 C files) were re-authored during the cflow re-write the plan's own S3 revision ordered ("Gate 2 must be re-authored against ADR 0043"), but 14 of the 23 names have 0 hits in the specs and no old→new mapping record exists anywhere: `test_tlbi_park_reissue`, `test_stale_store_frontier`, `test_amo_pair_order`, `test_admission_bundle_size`, `test_dual_class_cbo`, `test_violation_second_carrier`, `test_squashed_arg_ignored`, `test_mask_participation`, `test_exec_operands`, `test_vstd_key`, `test_sta_nack_reissue`, `test_max_range_release`, `test_capacity_maxflow`, `test_capacity_table`. Re-verification: every *obligation* survives under a new name or a recorded retirement — e.g. B-6 operands → `test_mode_strided.py`'s "stride from the execute-port operand set (never dispatch)" (`LSQv2_VectorLSQ_SubBlock_Spec.md:180`), mask → `test_mask.py`/`test_unmasked_uop.py` (`LSQv2_MergeBuffer_SubBlock_Spec.md:157`), admission-bundle/dual-class/max-range are rejected-by-construction (ADR Rejected alternatives "Within-bundle admission subtraction… subsumed"; ADR §11 dual-class dissolves), capacity → Block §7 sizing equalities (`LSQv2_Block_Spec.md:608`). Impact: plan→test traceability is broken for a reader auditing §7; nothing correctness-relevant is missing. Fix: one mapping line in the adjudication response or plan-3 §7 marked "re-authored under ADR §S3".

## Coverage

Legend: P1 = plan-set-lsq-v2, P2 = plan-set-lsq-v2-spec-set, P3 = refinement; cites to `docs/block_spec_cl/` unless shown otherwise; "ADR §x" = 0043.

| # | Plan item | Verdict | Cite |
|---|---|---|---|
| 1 | P1 §0.2.1#1 LoadQueueRAR IN (R2) + aligned snoop/release, keep-older | (i) | RAR §1/:9; Block §3.2; I14 |
| 2 | P1 §0.2.1#2 vector LS IN; R5 one-LSQ-entry-per-flow, range-cancel | (ii) | ADR §1/§6a; Block:19 in-place marker |
| 3 | P1 §0.2.1#3 memoryType IN (E2/E3, probe-skip, PMA+PBMT V3) | (i) | Block §5, §3.3–3.4; DTLBProbeCL:24 |
| 4 | P1 §0.2.1#4 VSQ/PSQ two-level + ADR 0041 multi-slot placeholders | (ii) | ADR §2/§7a (credits), §10 (VSQ-only); plan §2 markers |
| 5 | P1 §0.2.1#5 issued-successful-SC forwards (V2-F1) | (i) | PSQ:22; Block:10 (2026-08-27 decision retired) |
| 6 | P1 §0.2.1#6 StoreSet strict mode (V2-F4) | (i) | StoreSetCL:23 |
| 7 | P1 §0.2.1#7 / §0.3 G6 clear_lfst fix (V2-F3, ADR 0035 addendum) | (i) | StoreSetCL:22, §3.4/:117 |
| 8 | P1 §0.2.2 Sbuffer owned by PL2; fence consequence doc-only | (iii) | Block §1/:94 (owner PL2, re-entry trigger) |
| 9 | P1 §0.2.2 O3↔PL2 wiring out (R4/V4); interfaces TB-served | (iii) | Block §1/:95; plan-1 §0.2.4 |
| 10 | P1 §0.2.3 OUT: HybridUnit / WPU-LWT-LVP / LRQ cooldown+special | (i) | Block §1/:98-100 |
| 11 | P1 §0.2.3 OUT: 13-cause replay (C_DM/C_BC/C_DR) | (i) | Block §1/:101; LRQ:203; LoadUnit:240 (C_DM divergence recorded) |
| 12 | P1 §0.2.3 OUT: AtomicsUnit bypass (keep LQ+SQ pair) | (i) | Block §1/:102; StoreUnit:227 (G-3(a)) |
| 13 | P1 §0.2.3 OUT: CBO FSM (ADR 0018 stays) / MSHR+bank | (i) | Block §1/:103; LoadUnit:242; PSQ:320 (0018 re-shaped by ADR §11) |
| 14 | P1 §0.3 G1 root-cause fixes V2-F1+F2+F3 | (i) | `V2-F2` in Block/StoreSetCL/StoreUnit (`test_v2f2_endpoint.py`) |
| 15 | P1 §0.3 G8 memoryType, G9 PL2 (deferred) | (i)/(iii) | Block §5; Block:421 future-consequences list |
| 16 | P1 §0.5 XS vector decomposition facts; V5 confirmed → per-flow | (ii) | ADR Context + §1/§6a; Block:19 |
| 17 | P1 §0.5.4 V6 EEW {8,16,32,64}, VLEN-derived, maxFlowNum not copied | (i) | Block §2.1/:20; I2 |
| 18 | P1 §0.5.5 V7 single per-uop merge buffer | (i) | MergeBuffer:10; ADR §6a "unchanged in shape" |
| 19 | P1 §0.5.6 / §2 queue inventory: no AGU, queues shared; nothing vector-only | (ii) | ADR §6 adds vector-only NSQ; Block §4 map |
| 20 | P1 §0.6 V9 decode/rename split; E4(a) hand-off frozen contract | (i) | Block:24, §3.5(a) |
| 21 | P1 §0.6 V10 vector ports (1 each, uops/cycle); FlowIssueRate 1/cyc | (i) | Block §2.3; Block §7 `g-1` row/:610 |
| 22 | P1 §0.7 V13 XS sizes verbatim + scaled-down parity config (risk 1b) | (i)/(ii) | Block §2.2/§2.4; Block:21 [MODIFIED by ADR §11] |
| 23 | P1 §0.7 LRQ == VLQ capacity invariant | (ii) | ADR §6a (I12 tie superseded); plan:311 marker; VLQ §0 |
| 24 | P1 §0.7 V15 mask+tail+vstart; mask-off "occupies entries" | (ii)/(i) | mask-off allocate-nothing: ADR §2; boundary (V15) = Block I9 |
| 25 | P1 §0.7 V16 full first-fault (partial success in MB) | (i) | MergeBuffer:18, §3.4; Block §7 first-fault row |
| 26 | P1 §1.1 hard cutover, no v1 fallback, v1 deleted at Batch 8 | (i) | Block §7/:629; §8 retirement rows |
| 27 | P1 §1.2 TDD/det=1; v1 block tests retired at cutover | (i) | Block I6/I8; §7/:630; §8 test-retire row |
| 28 | P1 §1.3 bring-up order steps 0–8 | (iii) | plan-internal; walking-skeleton test cites "plan §1.3" (Parent:256) |
| 29 | P1 §1.4 frozen v1 port list (all 24 names) | (i) | Block §3.1 census (:281-:306); all 24 present |
| 30 | P1 §1.4 E1 snoop/release + TB release injector (V2) | (i) | Block §3.2/:315; TB §1; `test_rar_release_injector.py` |
| 31 | P1 §1.4 E2 memoryType in DTLB resp; E3 on probe+PA access | (i) | Block §3.3/:319, §3.4/:323 |
| 32 | P1 §1.4 E4 vector access+writeback (a/b/c); later E5/g-18/g-frag1/M4 | (ii) | Block §3.5/:327; Block:50 records freeze lift to E1–E5+ |
| 33 | P1 §1.4 "each extension needs an ADR" | (ii) | ADR §14 G-2, §16–17, §20 M4; plan:50/394/587 markers |
| 34 | P1 §2 tree: VLQ per-flow range ledger, walk-all recovery | (ii) | ADR §6a per-uop; VLQ §0/:12-24 [SUPERSEDED] |
| 35 | P1 §2 RAW registration, oldest-wins, C_RAW | (i) | RAW §3 (cause set LRQ:23 adds C_SMF/C_RAR/C_RAW) |
| 36 | P1 §2 LRQ cause codes + vecReplay fields (elemIdx, mbIndex, …) | (i)/(ii) | causes (i) LRQ:23; vecReplay field set → `mb_link` (ADR §16 g-L12; LRQ:89) |
| 37 | P1 §2 VSQ pure post-commit walk; squash ∩ canWB = ∅ (D1-R2) | (i)/(ii) | I4 rewritten head-early per-uop (ADR §8 R1) with in-place amendment; VSQ §3 |
| 38 | P1 §2 PSQ drains direct (no Sbuffer), memoryType at STA | (i) | Block I10; PSQ §2 entry field |
| 39 | P1 §2 readiness broadcasts stAddrReadyVec / stDataReadyVec | (ii) | st_addr_ready → frontier (I17); st_data_ready_vec RETIRED (ADR §11/Q38; Parent:173, Block:411) |
| 40 | P1 §3 batches 0–8 / spec batch | (iii) | plan-internal; waves W0–W5 complete (P2 S4, 15/15) |
| 41 | P1 §4 parity suite w/ caps (lrsc p/v/vv, sw/sh/sb/sd) | (i) | Block §7/:574 (both configs) |
| 42 | P1 §4 vector tests per mode + mask/tail/vstart/first-fault | (i) | Block §7/:575; range-cancel tests superseded (plan:555 marker, ADR §6a) |
| 43 | P1 §4 memoryType tests (truth table, probe-skip, PA carries type) | (i) | Block §7/:616; TB §4 |
| 44 | P1 §4 RAR injector tests (released/flushAfter/older-preserved) | (i) | Block §7/:617 |
| 45 | P1 §4 `PYO3_SS_STATS` / `PYO3_DISABLE_STORESET` instrumentation | **(iv)** | **A8-2** — 0 hits in 15 specs + ADR |
| 46 | P1 §4 scaled-down config + metrics list + hygiene (CRLF, det=1) | (i) | Block §7/:618/:628/:630 |
| 47 | P1 §4 cutover gate: full parity green, no fallback | (i) | Block §7/:629 |
| 48 | P1 §5 rewrite/retire list (LQCoreCL, SQStoreCL at cutover) | (i) | Block §8 rows; P2 §6 table |
| 49 | P1 §5 "New ADRs required" set | (ii) | ADR 0043 exists; Block:11 in-place supersession |
| 50 | P1 §5 retired: 2026-08-27 SC-never-forwards; ADR 0016 blanket | (i) | Block:10; RAR:9/:168 |
| 51 | P1 §5/§6 flagged gaps (i)–(v): G6, G9, PMA surface, has_stores_to_wb@PL2, maxFlowNum inconsistency | (i)/(iii) | fixed (i); deferred (ii)+(iv) Block:421; §2.5; Block:20 |
| 52 | P1 §6 risks: RAR injector (2), PMA surface (3), per-flow cost (4), XS ships 1 deviation (5), no-fallback (7), isLastElem DontCare (8) | (i)/(ii) | TB §1; §2.5; (4)→ADR §1/§6a; deviation recorded Block:19; Block:629; VectorLSQ:172 |
| 53 | P2 §0 naming rules; master inventory = 15 files; LSQv2_ prefix | (i) | 15 files present, names match P2 §1 |
| 54 | P2 §0 coexistence: v1 specs valid until cutover, delete at cutover | (i) | v1 files present; Block §8; DTLBProbeCL:12 "kept + amended" |
| 55 | P2 §0 numbers rule (constants → Block §2); hygiene CRLF/det=1 | (i) | Block §7 sweeps (c); I2; :630 |
| 56 | P2 §2 skeleton §0–§8 mandatory (§0 decisions, §1 call bound, §6 red tests, §7 v1 delta, §8 open items) | (i) | all 14 sub-specs carry §0–§8; Block extends to §9 (allowed); VLQ §8 = None |
| 57 | P2 §2 I11 no-Uncache line in memory specs | (i) | Block I11/:74; cited in 8 specs (line paraphrased, not verbatim) |
| 58 | P2 §3 card 1 Block tests: config/VLEN sweep + memoryType truth table | (i) | Block §7/:608 sizing sweeps, :616 truth table |
| 59 | P2 §3 card 1 Block test: interface-contract test (W0) | **(iv)** | **A8-1** — no spec names it; `LSQv2_Block/` test dir 0 hits |
| 60 | P2 §4 authoring DAG / hard sequencing 1–5 | (iii) | moot post-S4 (15/15 authored, S4 status line) |
| 61 | P2 §5 invariants I1 (per-flow) | (ii) | Block I1 rewritten per-uop+credits (ADR §1/§2) |
| 62 | P2 §5 invariants I2–I11 (VLEN, memoryType, post-commit, call bound, det=1, §7 delta, red tests, vector boundary, no Sbuffer, no Uncache) | (i) | Block §0 I2–I11 (I4 content amended per ADR §8 R1, marker inline) |
| 63 | P2 §6 retirement table (+ DTLBProbeCL keep+amend) | (i) | Block §8 rows 5–14 |
| 64 | P2 §7 Q1–Q6, Q8 resolutions (naming, standalone MB, folded VStd/contract/classifier, no Uncache) | (i) | matching files/sections (MergeBuffer, StoreUnit §3, Block §2/§3/§5) |
| 65 | P2 §7 Q7 test plans OPEN (default per-block files) | (iii) | ADR §17 `g-testplan` deferral; Block §7/:614; `block_testplan/` still absent |
| 66 | P3 §0 + Gate 0: twelve unapplied §8 rulings + Q-6 sweep | (ii)/(i) | ADR Consequences "Gate-0 note"; sweep since run (ADR Status/:7) |
| 67 | P3 §1 X-1..X-9 conflict resolutions; §2 A-2/A-4/A-6/A-12/A-17/A-20/A-21 ADAPTs; Gap-1/Gap-2 verdicts; SG-1..SG-10 | (ii)/(i) | ADR §10/§11 + Consequences (A-2, SG-5/7/8 close); Gap-1 vestigial Block:274; Gap-2 squashed dropped Block:273; **SG-9 → A8-3**; SG-10 "no action" |
| 68 | P3 §3 static-count + B-14/15/16; §3.3 B-1..B-13; §4 C-1..C-12; §5 Gates 1–4 decisions (D-1..D-6, G-1..G-8, HD-1..HD-4, Q-5/E4a, F-7/C-5, B-4, B-2, B-9..B-12); §7 test obligations | (ii)/(i) | see note below |

**Row 68 detail (all verified individually):** static-count restated ADR §1 + I15; B-14 struck (0 hits; VectorLSQ:99), B-15 fixed (TB:66), B-16 stated (Block:345, VectorLSQ:19); B-4/B-6/B-7/B-9/B-10/B-11/B-12 → ADR §11/§1/§2/§11; B-1 → ADR §8 D-1=B + Block uop_id row; B-3/B-13 → ADR §8 R1/§6a; B-2 → Block §7 H1/B-2 + VectorLSQ §2; C-1..C-12 → ADR §10 package (restated); Gate-1 D-1 rec **A** → ADR §8 D-1=B, **rejection recorded** (ADR Rejected alternatives); G-1/G-2 → ADR §10; G-3 → StoreUnit:227; G-4 → ADR §10 "C-4 retired by R1"; HD-1/HD-4 → ADR §11; HD-2 → ADR §4 guard (replaces); HD-3 → ADR §11 dissolve, Block:312 explicit; F-7/C-5 → ADR §10 frontiers + §11 (st_data_ready_vec retired, record at Parent:173); Gate-2 D-3 keep-V5/R5 → ADR builds-on line; D-6 VLEN-tiered → ADR §11 adopted; Gate-3 G-5 rejection **recorded** (ADR Rejected alternatives), G-6 delta recorded (ADR §10), G-8 → Block I19; Gate-4 Block §2.7 params table → content landed as §2.1–2.6 (section number drifted, content present); Gate-5/6 F-43→S4, F-55 CRLF, F-56→Q7 deferral. §7 regression floor + Q-8 ±10% re-baseline → Block:618 + ADR Consequences; §7 test obligations → **A8-4** (re-authored, no mapping).

**Consistency spot-checks (ADR Consequences :291-300 / Rejected alternatives :302-317 vs plan fates):** every rejection with a plan-side antecedent is recorded — D-1=A (vs P3 Gate-1 rec A), within-bundle admission subtraction (vs A-6 rec), XS blanket NoSpec+BlockBack (P3 G-5 rec "Reject" — consistent), AMO-only drain gate (vs G-2 rec (b)), PSQ-slot placeholders (P1's ADR 0041 shape — P1 carries in-place markers), vector misaligned/UnalignQueue (P3-era F-61 direction). No case found of a plan saying "accepted" while the ADR rejects it unrecorded.

**Not re-verified here (other panels' slices):** internal correctness of ADR §12–§20 mechanism rulings as delivered in the specs; CONTEXT.md term records; response-doc adjudications beyond what was needed as a cite.

# Plan-set fidelity + open-gap register — LSQv2 (HEAD 343ccf84b6+)

Audit date 2026-10-06. Docs-only. No repo file was edited and no test was run. The only write
performed is this report file.

---

## 0. Coverage & method (files, line counts, positive controls, what you did NOT cover)

### 0.1 Tooling actually observed

The stated caveat understates the situation: the UNC mount is not merely unreliable, it is
**unreadable from this host shell**.

- `ls //wsl.localhost/Ubuntu-22.04/home/cp/gem5/src/cpu/pyo3/docs/superpowers/plans/` →
  `ls: cannot open directory ...: Permission denied`
- `grep -c "nsLsElem" //wsl.localhost/.../LSQv2_Block_Spec.md` → `Permission denied`
- The session working directory `\\wsl.localhost\Ubuntu-22.04\home\cp\gem5` itself does not exist
  for the shell, so every bare command failed before running.

Consequence: **no** read or search of the repo was done over the UNC path or with the `Grep`/`Glob`
tools. 100 % of the evidence below was produced inside WSL
(`wsl.exe -d Ubuntu-22.04 -- bash -lc …`) either against the repo paths or against a working copy.
Multi-statement `wsl -- bash -c '…'` was used only for short read-only pipelines; longer scans were
written as `.sh` files, `tr -d '\r'`-cleaned into `/tmp/lsqv2/`, and executed there (several early
`for` loops produced empty output precisely because of `\r`/quoting; those were re-run as scripts and
the null results discarded).

### 0.2 Working copy (`/tmp/lsqv2/`), with line counts

Plans: `2026-10-02-plan-set-lsq-v2.md` 657 · `2026-10-02-plan-set-lsq-v2-spec-set.md` 455 ·
`2026-10-03-plan-set-lsq-v2-refinement.md` 374. ADR: `0043-…-nsq.md` 161 (read in full, §1–§13 +
Consequences + Rejected alternatives). Specs (all 15, `docs/block_spec_cl/`): Block 573 ·
LQSupport 151 · LSQParentCL 226 · LoadQueueRAR 164 · LoadQueueRAW 170 · LoadQueueReplay 217 ·
LoadUnit 281 · MergeBuffer 184 · PhysicalStoreQueue 277 · StoreSetCL 181 · StoreUnit 266 ·
TestbenchInjection 105 · VectorLSQ 205 · VirtualLoadQueue 191 · VirtualStoreQueue 232.
Reviews: analysis A 178 / B 377 / C 310 · audit_gate2 consolidated 72 + block 82 + S 84 + L 57 +
V 65 + P 94 · response_2026-10-05 97 · fixlog gateABC consolidated 56 + block 67 + S 74 + L 72 +
V 71 + P 97 · fixlog R5R6 168 · status.md 2240 (LSQv2 block read at 505–545).
Read in full: ADR 0043, all three plans, the consolidated Gate-2 record, the response, both
cross-family fixlogs, the R5/R6 fixlog, `IMPORTANT.md`.

### 0.3 Positive controls (all passed)

| Null result claimed | Control that proves the search works |
|---|---|
| "`B-8` absent from all 15 specs" | `B-5`/`B-6`/`B-7`/`B-9`/`B-10`/`B-11→(absent)`/`B-13` all return hits in the same scan (`/tmp/lsqv2/idscan2.out`, 488 lines) |
| "`A-20`, `SG-1/2/3`, `SG-7`, `SG-8→(1 hit)`, `HD-4/5` absent" | `SG-5` (8 hits), `SG-6` (1), `HD-1` (1), `HD-2` (1), `HD-3` (1) hit in the same scan |
| "no `LSQv2_*` test plan exists" | `ls docs/block_testplan/` returns 4 non-LSQv2 files (`BAC/BPredUnit/FTQ/Fetch_Test_Plan.md`) |
| "DTLBProbeCL spec has no memoryType/`atom_w`/LSQv2 text" | the same file `head` shows a live v1 header pointing at `LSQ_Block_Spec.md`; `grep -c LSQv2` = 0 while `grep LSQv2` across `block_spec_cl/` returns the 15 spec files themselves |
| "g-8 absent from the register" | `g-7`/`g-9` both present in `audit_2026-10-04-gate2-consolidated.md`, and the record's own CORRECTIONS §5 states "g-8 is absent with no tombstone" |

### 0.4 Not covered (scope limits of this assignment)

- **No code or test inspection.** `pymtl3/o3/lsq_v2/` does not exist (confirmed) and no
  `pymtl3/o3-block-tests/LSQv2_*` directory exists (confirmed); that is expected for a docs-only
  phase and is not scored as a defect.
- I did not re-adjudicate the 220 Gate-2 audit rows, the Review A H1–H13/M1–M22/L1–L10 list, or
  Review B's C1 list except where an item's *plan* provenance or *gap-register* status was in
  question.
- I did not audit `docs/superpowers/o3_execute/CONTEXT.md` term records (referenced by ADR 0043 as
  carrying the Q1–Q40/R1–R6 rulings) — out of the plan/spec scope given.
- I read `review_2026-10-06-lsqv2-spec-set-closure-review.md` only as a corroboration source; its
  F1-1/F1-2 findings are re-derived from primary text here (§5.1, §3.2) rather than cited as authority.
- The A/B/C analyzer reports' internal reasoning (A-1…A-21, B-1…B-13, C-1…C-12, SG, HD, F-59…F-62)
  was used to test the ADR's "closes X" claims, not re-audited for their own correctness.
- **Citation precision convention used here.** Every finding in §7 and every verdict in §5 carries a
  file + § + line that was read directly and is quoted from that line. In the §1 ledger the
  "plan location" cells are **section anchors** (e.g. "plan-set1 §0.5.2") with the heading line
  where verified; the numbered decision rows there are located by their plan's own numbering scheme,
  not by a per-row line number. Verified section-heading lines: plan-set1 — §0 :56, §0.5 :165,
  §0.5.2 heading region :182–218 (decision line :209), §0.6 :288, §0.7 :302 (V13 table :304 ff.),
  §1 :333, §1.3 :368, §1.4 :382 (E-table :394 ff.), §2 :410, §3 :486, §4 :540, §5 :574, §6 :603
  (risk 9 :637), §7 :643; spec-set — §0 :18 (Cross-references :28, Numbers :29, Hygiene :30,
  Authority :31), §1 :35 (rows :39–53; row 3 LSQParentCL :41, row 4 LQSupport :42, row 5 VLQ :43,
  row 6 RAR :44, row 7 RAW :45), §2 :62, §3 :100 (W0 :102, W1 :168, W2 :199, W3 :290, W4 :334;
  card-1 acceptance line :119), §4 :366, §5 :400 (I11 :414), §6 :418, §7 :433 (Q7 :443, Q9 :445),
  §8 :449; refinement — §0 :19 (twelve-edits finding :33–40), §1 :42, §2 :68 (verdict :71;
  A-2 :77, A-4 :78, A-6 :79, A-12 :80, A-17 :81, A-20 :82, A-21 :83; Gap 1 :87, Gap 2 :90;
  SG-1…SG-10 :95–97), §3 :106 (§3.1a :122, §3.1b :146, B-4 :175, B-3 :176, B-13 :177, B-1 :178,
  §3.3 :182, §3.4 :192), §4 :208 (C-1…C-12 :230–236, §4.4 :243), §5 :258 (Gate 1 :262–277,
  Gate 2 :281–291, Gate 3 :293–309, Gate 4 :311–317, Gate 5/6 :319–322), §6 :326 (Gate 0 :328),
  §7 :350, §8 :368 (S3 row :374); Block — §0 :30 (Cflow :33, canWB :53, `~~reqNum~~` :55,
  `~~Range~~` :56), I1 :58, I2 :59, I4 :61, I15 :72, I16 :73, I17 :74, I18 :75, §2.1 :142,
  §2.2 :147–162, §2.3 :178–186, §2.4 :188, §2.6 :194–210 (:196 B-3/SG-8, :200 RAR/RAW≥2,
  :203 retire-gate facts), §3.1 :222–246, §3.5(a) :296, §3.6 :323–324, §4 :340–355, §5 :367–406,
  §6.4a :455–460, §6.5 :462 (body :464), §6.6 :466 (:468), §6.7 :470, §7 :489–497, §8 :507–557.

---

## 1. Decision ledger

Legend for **verdict**: `SUPERSEDED-marked` = superseded by ADR 0043 and marked as such in both the
plan and the specs; `SUPERSEDED-plan-unmarked` = superseded, marked in the specs but **not** in the
plan; `REACHED`; `NEVER REACHED`; `PENDING-labelled`; `CONTRADICTS` = reached the specs in a form
that fights the plan/ADR.

| decision | plan location | ADR relation | spec home | verdict | note |
|---|---|---|---|---|---|
| R1/D1 from-scratch rebuild, clean-room `lsq_v2/` | plan-set1 :4–6, :263–269 | untouched | Block :7 "Implementation: `pymtl3/o3/lsq_v2/`"; Block §8 v1-code rows | REACHED | |
| R1/D2 issued successful SC may forward | plan-set1 :7 | kept | Block §8 "SC-never-forwards (→ V2-F1)"; PSQ §3.5 successful-SC drain class | REACHED | |
| R1/D3 StoreSet strict mode | plan-set1 :7 | kept | StoreSetCL §0 V2-F4, §3.5, `strictResetPeriod` | REACHED | |
| R1/D4 + R3 no Sbuffer in LSQ (I10) | plan-set1 :8, :22 | kept | Block I10 :67 (approx.), §0 bullet "No Sbuffer … (R3/V4)" | REACHED | |
| R2/D1-R2 pure post-commit drain (I4) | plan-set1 :9 | **re-scoped** §8 R1 + §13 R5 | Block I4 :61 rewritten as head-early per-uop + three conjuncts | SUPERSEDED-marked (specs) | the *amendment* is marked; the plan's "post-commit" phrasing survives unchanged in plan-set1 |
| R2/D2-R2 registration-based RAW | plan-set1 :9 | re-granulated to cflow (§4) | RAW §0 "ADR 0043 §4 (cflow granularity)" :16 | REACHED+superseded-in-form, marked | |
| R2/D3-R2 lean LRQ | plan-set1 :9 | **overturned** (§6a: LRQ = per-cflow PSQ+ORB analog) | LRQ §0 #1 :13 "EVERY load cflow … allocates ONE LRQ entry at generation" | SUPERSEDED-marked (specs) / plan-unmarked | plan-set1 still says "lean LRQ" |
| R2 LoadQueueRAR promoted into scope | plan-set1 :9–11 | kept | RAR spec exists; Block §4 row 6 | REACHED | |
| R3 vector IN scope | plan-set1 :12 | re-architected (§1/§2) | VectorLSQ, MergeBuffer, Block §6.4a | REACHED | |
| R3 memoryType IN scope | plan-set1 :12–13 | kept | Block §5 + slice table, LoadUnit/StoreUnit/PSQ slices | REACHED (LSQ side) | DTLB side never authored → PLN-06 |
| R3 frozen-with-approved-extensions E1–E4 | plan-set1 :14, §1.4 :382–408; the "Nothing else may move" rule is the blockquote at :48–52 | kept, extended in practice | Block §3.1 rows + "Frozen-vs-extended" note :220 | REACHED, but **g-5** is an unapproved 5th extension | see PLN-02 |
| R4/V2 TB release injector | plan-set1 :16 | kept | TestbenchInjection §1; RAR §0 E1 bullet :15 | REACHED | |
| R4/V3 config PMA + PBMT | plan-set1 :16 | kept | Block §2.5 `PMA_REGIONS`, §5 classification | REACHED | |
| R4/V4 O3↔PL2 out of v2 | plan-set1 :17 | kept | Block §0 scope bullet; §3.7 future consequences | REACHED | |
| **R5/V1′ one LSQ entry per flow, `numLsElem = flowNum`** | plan-set1 :18–22, §0.5.2 :209–218, §2 tree :415–417, §3 :494–496, §5 :583, §6 :627 | **OVERTURNED** (ADR §2/§6a) | Block §0 `~~reqNum~~`/`~~Range~~` rows :55–56 + "SUPERSEDED v2-draft mechanisms" :541; I1 :58 rewritten per-uop | SUPERSEDED-marked in specs / **plan entirely unmarked** | PLN-01 |
| R5 hard cutover, no v1 fallback | plan-set1 :22 | kept | Block §8 retirement table | REACHED | |
| V5 per-flow allocation confirmed | plan-set1 :24 | overturned | Block I1 (per-uop + credits) | SUPERSEDED-plan-unmarked | |
| V6 EEW{8,16,32,64}, ceiling `VLEN/8`, all constants VLEN-derived (I2) | plan-set1 :24–26, §0.5.4 :222–240 | kept, extended (`MaxFlowNum` = cflow bound) | Block §2.1 `MaxFlowNum`/`NsLsElemW`/`BankAddrW`; §2.6 asserts | REACHED | I2 violated in StoreSetCL → PLN-08 |
| V7 single per-uop merge buffer | plan-set1 :26, §0.5.5 :268–280 | kept in shape, re-keyed (per-element byte bitmap; `reg_offset` retired) | Block §0 "Merge-buffer slot"; MergeBuffer §0/§1.1/§2 | SUPERSEDED-marked | |
| V8 full vector scope (unit/strided/indexed/segment) | plan-set1 :26 | kept | VectorLSQ §2 mode table + §3.4 addressing | REACHED | |
| V9 uop split is decode+rename's | plan-set1 :27 | kept | Block §0 last bullet; VectorLSQ §0 | REACHED | |
| V10 `VLoadPorts`/`VStoreAddrPorts`/`VStoreDataPorts` = 1 | plan-set1 :27, §0.6 :300 | re-read: `VStoreDataPorts` now paces the per-cflow `write_data` loop | Block §2.3 three rows; VectorLSQ §0 :22 | SUPERSEDED-marked | `FlowIssueRate` survives but is ADR-silent → **g-1** |
| V11 PMA injected by TB | plan-set1 :28 | kept | Block §2.5; TestbenchInjection §2 | REACHED | |
| V12 dedicated VStd unit folded into StoreUnit | plan-set1 :28; spec-set Q3 :441 | kept, re-shaped (STD uop-granular + per-cflow routing, ADR §8) | StoreUnit §2 `vstd[u]` :96, §3.3 #1; Block §3.5(c) | REACHED+marked | |
| V13 XS sizes verbatim (VLQ120/RAR96/RAW56/VSQ128/PSQ64) | plan-set1 :29, §0.7 :304–314 | modified §11 (VLEN-tiered; RAR/RAW = throughput knobs) | Block §2.2 + §2.6 + §2.4 | SUPERSEDED-marked | tier *values* → **g-4** |
| V13 invariant (d) `LRQ == VLQ` | plan-set1 :35, :311, §3 :501 | **overturned** (§6a, I12 independent) | Block §2.6 `~~LRQSize == VLQSize (I12)~~ — SUPERSEDED` | SUPERSEDED-marked in specs / plan-unmarked | |
| V14 decode/rename stub first, VEC-D parallel | plan-set1 :29–30, §3 Batch VEC-D :521–527 | kept | TestbenchInjection §3 (synthetic uop stub) | REACHED | |
| V15 mask + tail(vta) + vstart | plan-set1 :30, §0.7 :318–324 | kept, vstart promoted to first-class (ADR §8 3-case) | Block I9, §0 `vstart (three-case)` row; MergeBuffer §2/§3.4 | REACHED+marked | |
| V16 full first-fault (partial success) | plan-set1 :30, §0.7 :324 | kept | MergeBuffer §3.4 #2/#3 (`fof`,`vl_eff`,`vl_new`) | REACHED | whole-chunk×ff → **g-V7** |
| §0.2.1 #5 SC forwards / #6 strict / #7 clear_lfst | plan-set1 :76–79 | kept | StoreSetCL §0 V2-F3/V2-F4; PSQ §3.5 | REACHED | `updateLFST` name → **F-32** |
| §0.2.3 exclusions (HybridUnit/WPU/MSHR/cooldown/AtomicsUnit-bypass/CBO-FSM) | plan-set1 :86–96 | partly reversed | §11 CBO-as-real-entry, §11 misaligned-UDQ | SUPERSEDED where reversed; Block §5/§8 records it | CBO FSM exclusion now "addressed CBOs are real PSQ entries" (Block :252) — marked |
| §0.2.4 "memory interfaces TB-served" | plan-set1 :100–108 | kept | Block §3.7, TestbenchInjection §4/§5 | REACHED | |
| §1.1 clean-room package + §1.2 TDD loop + §1.3 bring-up 0–8 (:368–379) | plan-set1 :338–366 | kept | Block §7 cutover gate | REACHED | batch numbering conflict with "Lane-A Batch-1" → §3 below |
| §1.4 frozen port list (30+ names) | plan-set1 :384–392 | kept frozen **in the Block table** | Block §3.1 rows, incl. `insert_store(... is_fence_store ...)` | REACHED | violated in substance by **g-5** |
| E1 snoop/release re-semantics | plan-set1 :396 | kept | Block §3.2; RAR §0/§1.1 `release` | REACHED | |
| E2 `DTLBToLSQResp.memoryType` | plan-set1 :397 | kept | Block §3.3 | **NEVER REACHED** the owning spec | PLN-06 (DTLBProbeCL addendum) |
| E3 memoryType on probe + PA access + probe-skip | plan-set1 :398 | kept | Block §5 + slice table; LoadUnit §1.1; PSQ §3.5 | REACHED (LSQ side) | |
| E4(a) uop hand-off contract `numLsElem/vl/sew/lmul/eew/uopIdx/nf/lsqIdxStart-End` | plan-set1 :399 | renamed+re-keyed (§7a `nsLsElem`; §6a range fields retired) | Block §3.5(a) payload listing + 4 assertions | SUPERSEDED-marked in specs; plan row unmarked | field name drift only, L |
| E4(b) `vldout` writeback | plan-set1 :399 | kept, per-uop (Q40) | Block §3.5(b); MergeBuffer §1.1 `create_vec_load` | REACHED | |
| E4(c) VStd producer | plan-set1 :399 | kept | Block §3.5(c); StoreUnit §3.3 | REACHED | |
| §2 tree internals: `vecReplay(elemIdx, mbIndex, elemIdxInsideVd, vecActive, mask)`, `stAddrReadyVec/stDataReadyVec` | plan-set1 :415–455 | overturned (§6a mb_link; §11 `st_data_ready_vec` RETIRED) | LRQ §2 `mb_link`; Parent §3.141 struck row | SUPERSEDED-marked in specs / plan-unmarked | |
| §3 Batch 0 / Spec / L / S / R / M / VEC / VEC-D / MEM / V | plan-set1 :486–537 | re-sequenced ("see plan-set Gate re-sequencing at S3", ADR Consequences) | refinement §6 Gate 0–6 | SUPERSEDED-marked (refinement S3) | plan-set1 §3 itself carries no note |
| §4 validation: parity suite, scaled-down config, vector tests, memoryType tests, RAR-injector tests, CRLF hygiene, det=1 | plan-set1 :540–572 | kept + Q-8 ±10% re-baseline | Block §2.4 `MinimalLsqV2Config`, §7 obligations | REACHED | `block_testplan/LSQv2_*` count = 0 → PLN-11 |
| §5 new-ADRs-required list | plan-set1 :574–601 | partly answered by ADR 0043 itself | Block header "New ADRs required (file at implementation, per plan-set §5)" | PENDING-labelled | per-flow allocation ADR is struck in Block, never in the plan |
| §6 risk 9 "CRLF discipline on all new files" | plan-set1 :637 | — | verified true (0 CR in 15/15) | REACHED | see §6.4 |
| **Gate-0 claim: ADR lands *before* the twelve unapplied §8 edits** | ADR Consequences last bullet; refinement :34–38, :328–331 | the ADR defers Gate 0 | Q-6 rob-key re-wording **applied** (Parent :124, Block :250, VSQ §3.2 #1b); seqnum ban applied (Block :251, :497); `predicated` vestigial **not** applied in Block | REACHED-in-part | the *claim itself* is honest — 10 of 12 landed with the Gate-2 rewrite; two §8 dispositions did not (PLN-09, and F-55b scoping) |
| spec-set §0 naming/kinds/code-path/test-path rules | spec-set :20–27 | — | 15 files conform exactly (`LSQv2_<Block>_SubBlock_Spec.md`, etc.) | REACHED | |
| spec-set §0 cross-refs by file+section, never line numbers | spec-set :28 | — | **3 live violations**: PSQ :116 `RAW:37`, PSQ :158 `LoadUnit:79`, VSQ :101 `VSQ:94` | NEVER REACHED (rule violated) | L (PLN-14) |
| spec-set §0 "CRLF = 0 on every new file" | spec-set :30 | — | measured 0 CR on all 15 specs **and** the 3 plans **and** ADR 0043 | REACHED | the "no repo doc satisfies it" claim is **false**; F-55b scoping sub-point never applied → PLN-13 |
| spec-set §0 numbers must reference Block §2; no local constant | spec-set :29 | — | violated: StoreSetCL :24/:63/:64 | NEVER REACHED (audit) | PLN-08 |
| spec-set §0 authority order (plan-set R9 > spec-set > Block > sub-block) + "deviations go to the plan-set §7 first" | spec-set :31 | — | ADR 0043 overturned plan-set decisions; plan-set §7 has no S/R row after R10 | CONTRADICTS (process) | this is the root of PLN-01 |
| spec-set §1 15-spec inventory (+ Batch/Wave columns) | spec-set :35, rows :39–53 | — | all 15 authored, names match | REACHED | Batch column is the basis of §3 below |
| spec-set §2 skeleton §0–§8 (:62–99) + per-cycle bound + memoryType-slice + no-Uncache line + §6 concrete tests | spec-set :62–99 | — | heading census intact in all 15 (R5R6 fixlog verified; spot-checked §8 in 8 files) | REACHED | |
| spec-set §3 card 1 Block §2 acceptance "no bare numeric capacity; grep audit clean" | spec-set :119 | — | fails on StoreSetCL | NEVER REACHED | PLN-08 |
| spec-set §3 cards 2–15 (per-file content obligations) | spec-set :139–360 | largely rewritten by ADR §1–§11 | each card's *mechanism* has a home, restated at cflow granularity | REACHED-in-transformed-form | card 5 VLQ "reserves `numLsElem` consecutive entries" is the superseded text; the VLQ spec itself carries the corrected §0 |
| spec-set §4 DAG W0–W5 + 5 hard sequencing rules | spec-set :366–397 | — | waves executed as W0→W5 (plan-set §7 R10; status :533) | REACHED | |
| spec-set §5 I1–I11 | spec-set :400–414 | I1/I12 rewritten; I2/I3/I4/I5…I10/I11 kept | Block §0 I1…I19 | SUPERSEDED-marked (I1, I4, I12) / REACHED (rest) | I12 was promoted into the invariant list by ADR §6a |
| spec-set §6 retirement list (:418–431) (5 v1 specs deleted at cutover; DTLBProbeCL "keep + amend"; v1 tests retired; `LSQv2_*` test plans added) | spec-set :418–431 | kept | Block §8 mirrors it **but** `block_testplan/` has 0 LSQv2 files and DTLBProbeCL was never amended | NEVER REACHED (2 of 8 rows) | PLN-06, PLN-11 |
| spec-set §7 Q1–Q6, Q8 resolved | spec-set :433–442 | kept | naming/structure conform | REACHED | |
| spec-set §7 Q7 (test plans per-block vs consolidated) | spec-set :443 | ADR silent | unresolved; no test plans exist | PENDING-**un**labelled (header says "no deferred items") | PLN-11 |
| spec-set §7 Q9 "HOLD — authoring not started" | spec-set :445 | — | all 15 authored | PENDING line is **stale** | PLN-04 |
| refinement §0 aggregate counts (:31–35) (A 27 items KEEP20/ADAPT7; B 13+12+6; C 12+8) | refinement :31–35 | ADR Consequences re-scopes B | commit message restates "27 items: KEEP 20 / ADAPT 7 / DROP 1 gap" | REACHED-and-consistent | the plan's own §2 line 84 says "REPLACE 0 / DROP 0; 2 gaps → Gap 1 DROP" — the commit's "DROP 1 gap" matches the *gap*, not an item. Honest. |
| refinement §1 X-1…X-9 merge-order assignments (PSQ lifecycle 3-step; StoreUnit C→B→A; Block §0 one author; D-1 first; one translate-path pass after the DTLB addendum) | refinement :42–72 | Gate 2 re-authored them against cflows | Gate 2/ABC waves used the same family partitioning (status :533, :523) — X-3's "single author pass" was replaced by parallel families | REACHED-in-substance | X-9's precondition (DTLBProbeCL addendum) was never met → PLN-06 |
| refinement §2.1 A-2 retire-space | :88–91 | **closes A-2** (ADR §6a) | VLQ §0 :14 per-uop entry freed at uop completion; VSQ §3.2 | REACHED | |
| A-4 `sq_snap` producer split | :92 | dissolved (ADR §10) | Block I17 :74; VSQ §208 re-keyed | SUPERSEDED-marked | |
| A-6 admission vs backward-bus count | :93 | **closes A-6** (ADR §11 credit edge + NSQ slack) | Parent §3.1 #2 :99; Block §2.6 | REACHED, marked | the plan's "within-bundle running subtraction" is an ADR *rejected alternative* — plan row unmarked |
| A-12 dual-class CBO/fence | :94 | **closes A-12** (ADR §11) | Block :252 "a FENCE and a CBO are never the same VSQ entry" | REACHED | `fence_store` bit never added to `write_addr` (correctly — superseded), but plan-set1 §5's ADR-0035-addendum framing survives |
| A-17 SC violation scan | :95 | subsumed (§4 intra-uop guard, §10 AMO-DRAIN) | I16 :73; RAW §3.3 P1 | REACHED-marked | |
| A-20 eager TLBI re-translation | :96–97 | **closes A-20** (ADR §11 stale-on-entry + epoch) | Block §6.7 :470; PSQ §3.9; LRQ §2 stale bit; Parent §3.4 `tlb_walk_done` | REACHED (mechanism) / **ID cited nowhere** | PLN-12 |
| A-21 violation register | :98 | **closes A-21/HD-1** (class-pending bits) | Parent §3.5 :143 "closes A-21/HD-1" | REACHED-and-cited | |
| Gap 1 `predicated` DROP → "record as vestigial in Block §3.1/§8" | :100–103 | ADR silent | Block :226 still lists `predicated`; LoadUnit :58 drops it and demands the Block row be re-declared | NEVER REACHED | PLN-09 |
| Gap 2 execute-time `squashed` ADAPT | :104–107 | ADR silent | LoadUnit §3.4 row 1 redirect-kill filter | REACHED | |
| SG-1…SG-3 (stale stores / parked pass / response routing) | :110–112 | **closed** by ADR §11 | Block §6.7; PSQ §3.9; epoch-stamped responses Parent §3.4 | REACHED (mechanism) / IDs uncited | PLN-12 |
| **SG-5** `non_spec_release` precondition unowned | :113 | **"SG-5 closes"** (ADR Consequences) | VSQ §1.1 `set_executed` :41 "(an AMO's = the RMW landed, C-4/**SG-5**; a placeholder's = `barrier_processed`)"; Block `canWB` :53; VSQ §3.2 #1b carve-out :114 | REACHED-and-cited | but the *same* residual lives on as **g-11** |
| SG-6 early-complete dedupe | :114 | **closes SG-6** | LRQ §3.7 :149 "(Q36 / SG-6)" entry-deduped `early_fired` | REACHED-and-cited | |
| **SG-7** ADR 0041 barrier-marking table "inherited by citation only" | :115 | **"SG-7 closes (no CBO/fence dual-class exists — §11)"** | VSQ §3.6 restates all **six companions** as owned live text :147–158 | REACHED, but the ADR's stated *reason* answers only half of SG-7 | the other half (owner pinned) is in fact satisfied by VSQ §3.6 → not a defect |
| **SG-8** VLEN vs `numLsElem == flowNum` capacity identity | :116 | **"SG-8 closes"** (§11 credit-metered sizing) | Block §2.6 :196 "…credit metering + the NSQ replace it (… **SG-8 closes**)" | REACHED-and-cited | |
| refinement §3.1/§3.1a static flow count + adversarial verification | :115–146 | **cited normatively** by ADR §1 ("adversarially verified … plan-set §3.1a") and Block I15 :72 | Block I15; VectorLSQ §0 :18 + §2 :83; TestbenchInjection §3 | REACHED-and-cited | the only place a plan section is *imported* as authority by the ADR — verified present |
| B-14/B-15/B-16 (Gate 3) | :141–148 | ADR silent | B-14 struck in Block :296; B-15 pinned in TB :58; B-16 in VectorLSQ :19 / Block :285 | REACHED | |
| **B-1** `uop_id := rob_idx` unsound | :157–160 | re-scoped by D-1=B; fixed as H4/H5 | Block §0 `uop_id` row; VectorLSQ §2 :70 `uops[uop_id]`; StoreUnit :96; cited "H5 / B-1" | REACHED-and-cited | |
| **B-4** MergeBuffer mask deadlock | :166 | ratified as `vec_exec_context` (ADR §11) | Block §3.6 :323; MB §0 :20 + §1.1 :45; Parent W2a :53 (single producer, M17) | REACHED | |
| **B-3** store deadlock | :167 | **"closes the B-3 deadlock"** (ADR §2a/§8 R1) | Block I4 :61 + §2.6 :196 "B-3 was closed by D-1=B + R1, not by sizing"; VSQ §3.2 #1b | **CONTRADICTS as amended** | the §13 amendment makes the closing mechanism unsatisfiable on the Nack/stale path → PLN-01/§5.1 |
| **B-13** nuke inside a vector range | :168 | **closes by construction** | Block §0 `~~Range~~` :56; VLQ §3 :102; VSQ §3.3 :126; VectorLSQ §3.6 :129 — all four state "no ranges to split (B-13 closes by construction)" | REACHED-and-cited ×4 | |
| **B-2** SEGMENT `(nf+1)·(VLEN/EEW)` | :176 | ADR §1/§2 + H1 | VectorLSQ §2 :81 struck-and-replaced `VLEN/EEW` per uop + `field_idx`; Block §8 :547 | REACHED-and-cited | |
| **B-5** `dest_vec_reg` producer / `reg_offset` | :176 | carried forward (ADR §2) | MB §0 :21, §2 `dest_vec_reg` :63; Block §0 Flow row "reg_offset is retired" | REACHED-and-cited | |
| **B-6** operand set — "THE gather/scatter blocker" | :150–155 | fixed in cflow form (ADR §1) | Block §3.5(a) :293 + §3.5 "the vector execute-issue ports" :303; LoadUnit §1.1 :59; StoreUnit §0 :16; VectorLSQ §0 :23; TB :59 | REACHED-and-cited (B-6/Q39) | |
| **B-7** STA Nack re-issue producer | :177 | **closes B-7** (ADR §11 entry-driven retry) | StoreUnit §3.2 #3 :129 + §5 :207 "B-7, ADR 0043 §11"; PSQ §3.9 | REACHED-and-cited | the third RAW fire site is exactly the missing piece → PLN-01 |
| **B-8** marker-bundle / born-`vec_inactive` | :177 | **superseded** (ADR §2, Consequences) | Block I1 :58 "the Q-2(b) marker-bundle rule and the born-`vec_inactive` PSQ convention are superseded"; PSQ §2 struck-fields :102 + §3.5 deleted no-op classes | REACHED-and-cited | the *ID* "B-8" appears nowhere in the specs (L) |
| **B-9** `VStoreDataPorts` + named `VStdEntries` bound | :177 | carried (ADR §2, Q-3-amended) | Block §2.2 `VStdEntries` row :159 "one entry per in-flight vector store uop in STD delivery (B-9/Q-3-amended)" | REACHED-and-cited | |
| **B-10** bounded uop table + admission in the echo | :177 | carried (ADR §2) | Block §2.2 `VecUopEntries` :160; Block §3.5(a) #2 :290; VectorLSQ §3.3 #3 :111 | REACHED-and-cited | value/basis → **g-V3** |
| **B-11** RAR/RAW sizing | :177, §3.4 :181–190 | **closes B-11 + D-6** (ADR §11 credit-metered sizing) — *replaces* the plan's `RAWSize ≥ MaxFlowNum` recommendation with "throughput knobs, hard floor ≥ 2" | Block §2.6 :200 | REACHED, **but the ADR's resolution is the opposite of the plan's recommendation and the plan row carries no note** | PLN-01 (same class) |
| **B-12** §8.4 capacity formula granularity | :177 | superseded by per-uop bounds | Block §2.6 (instruction-level constraints struck) | REACHED | ID uncited |
| refinement §4.1 premise correction (v1 AMO is not `non_spec`) | :214–222 | ADR §10 keeps the per-instruction marks | Parent/LoadUnit `aq_class` dispatch marks | REACHED | |
| §4.2 **C-4** retire-but-never-committed hang | :226–230 | **C-4 retired by R1** (ADR §10) | PSQ §3.4 (i) executed conjunct; VSQ §3.2 #2 "R1 never retires an un-`allValid` store (C-4 closed by construction)" | REACHED-and-cited | |
| §4.3 **C-1** AMO self-skip/pair transport | :232 | subsumed (§4 intra-uop guard + §10) | I16 :73; Block §3.6 Q-5′ pair transport | REACHED-marked | |
| **C-2/C-3/C-8/C-9/C-10** AMO package | :232–237 | ratified ADR §10 | StoreUnit §3.3 #3 (`amo_rec`, `amo_old_value`, single-write), §3.2 #4 (C-8 fault), §1.2 `cmd ∈ {st, atom_w}` | REACHED | C-10's owner spec does not exist → PLN-06 |
| **C-5 / F-7** `sq_drain_ptr` producer | :233, §5 Gate-1 :266 | fixed by §10 VSQ-id frontiers | Parent §3.4 :135 `drain_frontier` published | REACHED-and-cited | |
| **C-6** SC verdict 3 terms | :234 | rides along (ADR §10) | StoreUnit §3.4; Block §0 `sc_rec` row | REACHED | |
| **C-7** `sc_eval` armed-intent | :234 | rides along | StoreUnit §3.4 #2 | REACHED | |
| **C-11** squash fan-out LoadUnit/StoreUnit rows | :237 | §10 retention package | Parent §3.2 fan-out (incl. NSQ rows) + §7 :216 | REACHED | |
| **C-12** aq placeholder shares the load's `rob_idx` | :237 | §10 | VSQ §3.6 closing paragraph "(C-12)" | REACHED-and-cited | |
| Gate-1 **D-1** (plan rec. **A** = one ROB entry per uop) | :259 | **ruled B** (ADR §8) | Block §0 Uop row "share ONE ROB entry (D-1=B)" | CONTRADICTS-the-plan / marked only by the plan's blanket header | PLN-01 |
| Gate-1 **G-1/G-2** AMO-DRAIN + AMO/LR/SC scope | :260–261 | ruled (ADR §10) | Block §6.3; LoadUnit §3.9; StoreUnit §3.2 #4 | REACHED | |
| **G-3** AtomicsUnit boundary (LSQ-internal) | :262 | ADR §10 RMW hook in LoadUnit/StoreUnit | StoreUnit §3.3 #3; LoadUnit §1.2 `amo_old_value` | REACHED | |
| **G-4** commit-scan re-examine | :263 | retired by R1 | PSQ §3.4 | REACHED-marked | |
| **HD-1…HD-5** | :264–267 | ruled in §10/§11 | HD-1 cited (Parent §3.5); HD-2 cited (I16); HD-3 cited (Block :252 area); HD-4/HD-5 uncited but mechanism present (§11 TLBI + epoch) | REACHED | PLN-12 for HD-4/5 |
| **Q-5/E4a, F-7/C-5, B-4** Gate-1 rows | :268–270 | ratified §11/§10/§11 | see B-4/C-5 above | REACHED | |
| Gate-2 **D-2/D-3/D-4/D-5** | :276–279 | folded into §1/§2/§8 | `virtual_pos`→VSQ-id (Block §0); V5/R5 kept as nsLsElem worst-case; `vma_mask` on the ports; uop-record lifetime §3.3 #3 | REACHED | D-2's `phys_start_of(vpos)` replaced by free-list links — plan unmarked |
| Gate-4 row "one new Block §2.7 parameters table (F-11's pending item)" | :310 | — | Block has §2.1–§2.6, **no §2.7** | NEVER REACHED | the tables were folded into §2.1–§2.3; unmarked L |
| Gate-4 row "re-run the I2 grep audit **from inside WSL**" | :315 | — | refinement :315 vs. the StoreSetCL residue | NEVER REACHED (audit not passed) | PLN-08 — and ironically this is the one item my audit completed |
| Gate-5/6 rows (F-43 spec-set→S4, F-56 test dirs + Q7, F-55 CRLF rule, unapplied-ruling sweep) | :314–317 | — | none landed | PENDING-**un**labelled (the closure declares the set closed) | PLN-04, PLN-05, PLN-11 |
| §7 new/changed test obligations (A 7 files, B 8, C 8 + rewrites) | :333–343 | re-scoped | each named test appears in the corresponding spec §6 (spot-verified: `test_visibility_gate.py` LoadUnit §6/LRQ §6, `test_nf_encoding.py` VectorLSQ §6, `test_orb.py` PSQ §6, `test_vstd_key.py`→`test_vstd.py` StoreUnit §6) | REACHED | test *files* still don't exist (docs-only) |
| §8 S3 "ADR 0043 supersedes this plan-set's vector sections" | :374 | — | the blanket note that legitimises the specs' supersession strikes | REACHED | scope of the note is "vector sections" only |

---

## 2. ADR "closes X" claims audit

Every closure claim in `## Consequences` and §11/§10/§8/§2a, tested against spec text.

| claim | claimed mechanism | is it in the specs? | verdict |
|---|---|---|---|
| **B-1** superseded/re-scoped | `uop_id = (entry_id, uop_idx)` re-key | yes — Block §0, VectorLSQ §2/§3.1 #3, StoreUnit §2, cited "H5 / B-1" | CLOSED |
| **B-3** superseded (and "closes the B-3 deadlock" §2a/§8) | R1 head-early per-uop drain | text exists (Block I4 :61, §2.6 :196, VSQ §3.2 #1b, Parent :162) — **but as amended by §13 the gate has an unsatisfiable conjunct** | **CLAIM UNSUPPORTED ON A DOCUMENTED PATH → H (PLN-01)** |
| **B-5** superseded/re-scoped | `dest_vec_reg` on `alloc_slot`; `reg_offset` retired | yes — MB §0 :21, §1.1 :44, §2 :63 | CLOSED |
| **B-6** superseded/re-scoped (cflow STA contract) | operand set on the execute ports | yes — Block §3.5(a)/:303, LoadUnit §1.1, StoreUnit §0, TB §3 | CLOSED |
| **B-8** superseded/re-scoped | masked-off flows allocate nothing | yes — Block I1 :58, PSQ §2 struck :102, PSQ §3.5 deleted no-op classes | CLOSED (ID never cited, L) |
| **B-9** superseded/re-scoped | `VStdEntries` named bound + `VStoreDataPorts` | yes — Block §2.2 :159 cites "B-9/Q-3-amended" | CLOSED |
| **B-11** superseded/re-scoped (§11 "closes B-11 + D-6") | credit-metered per-uop bounds; RAR/RAW throughput knobs floor ≥ 2 | yes — Block §2.6 :196–200 | CLOSED in the specs; **the plan's opposite recommendation is unmarked** (PLN-01) |
| **B-13 closes by construction** | per-uop queues, no ranges | yes ×4 (Block §0 :56, VLQ :102, VSQ :126, VectorLSQ :129) | CLOSED |
| **A-2 closes** (one retire space) | VLQ per-uop freed at uop completion | yes — VLQ §0 :14 (the *ID* is only cited once, in Parent §3.5's A-21 line; A-2's own closure is asserted by §Consequences and by VLQ §0's rewrite) | CLOSED |
| **F-61/F-62 superseded** (vector unaligned raises; single-address entries) | §7 | yes — LoadUnit §3.2 #5 :125, PSQ §2 struck `cross/paddr2/memory_type2` :102, PSQ §7 :249, Block §5 :265 | CLOSED — and F-62's *need* survives as **g-6**, correctly flagged |
| **Q-2(b) marker-bundle + born-`vec_inactive` superseded; H1's `vec_inactive` no-op-pop class deleted with it** | STA-time cflow allocation | yes — Block I1 :58; PSQ §3.5 "~~barrier~~ / ~~vec_inactive~~ no-op-pop classes are DELETED" | CLOSED |
| **SG-5 closes** (`non_spec_release` precondition = R1's executed-gate; placeholder "executed" = `barrier_processed`) | §10 + R1 | yes — VSQ §1.1 :41, §2 :80, §3.2 #1b #1 + carve-out :107/:114, Block `canWB` :53 | CLOSED — but the *residual field disposition* is precisely **g-11**, so the closure is partial by the ADR's own text |
| **SG-7 closes** (no CBO/fence dual-class) | §11 | yes — Block :252; and the *other* half (barrier table owner) is pinned at VSQ §3.6 (six companions restated) | CLOSED |
| **SG-8 closes** (credit-metered sizing replaces the identity-as-capacity claim) | §11 | yes — Block §2.6 :196 literally says "SG-8 closes" | CLOSED |
| §11 "closes **A-6**" | credit edge + NSQ slack | yes — Parent §3.1 #2 :99, Block §2.6, PSQ §3.1 `reserve_credits` :108 | CLOSED |
| §11 "closes **A-12**/HD-3" | addressed CBOs are real PSQ entries; dual class dissolved | yes — Block :252, PSQ §3.5 CBO class, StoreUnit §3.2 #1b `whole_line` | CLOSED |
| §11 "closes **A-20**, SG-1/2/3, HD-4/5" | stale-on-entry + epoch | mechanism yes (Block §6.7, PSQ §3.9, LRQ stale bit, Parent `tlb_walk_done`); **IDs cited nowhere** | CLOSED-in-mechanism, L traceability gap. `tlb_walk_done`'s carrier is re-derived, honestly flagged **g-P4** |
| §11 "closes **A-21**/HD-1" | class-pending bits | yes — Parent §3.5 heading literally "(Q31/ADR 0043 §11; closes A-21/HD-1)" | CLOSED |
| §11 "closes **B-7**" | entry-driven retry | yes — StoreUnit §3.2 #3, §5 :207, PSQ §3.9 | CLOSED — the re-translation *completion* has no RAW fire site → PLN-01 |
| §11 "closes **SG-6**" | `early_fired` dedupe | yes — LRQ §3.7 :149 "(Q36 / SG-6)" | CLOSED |
| §11 "closes the F-7 residuals" (publication table) | rob_head, tlb_walk_done, mb_free_count join; `st_data_ready_vec` retired | yes — Parent §3.4 :137/:138/:139 + struck :141 | CLOSED |
| §11 "closes **B-11 + D-6**" | credit-metered sizing + VLEN tiering | principle yes (Block §2.2/§2.6); **tier values not set** → g-4 | PARTIAL (correctly flagged) |
| §10 "fixes **C-5**/F-7; dissolves **A-4**" | VSQ-id frontiers | yes — Block I17 :74, Parent §3.4 :134–135, VSQ §7 :208 | CLOSED |
| §10 "subsumes **C-1**'s forwarding half"; **C-6/C-7** ride unchanged | intra-uop guard; 3-term SC verdict; armed intent | yes — I16 :73, StoreUnit §3.4 | CLOSED |
| §10 **G-5 rejected / G-6 delta recorded** | blanket NoSpec rejected | yes — VSQ §3.6 retention paragraph; Block rejected-alternatives | CLOSED |
| §10 **C-11** squash fan-out rows; **C-12** aq `rob_idx` sharing | | yes — Parent §3.2/§7 :216; VSQ §3.6 "(C-12)" | CLOSED |
| §12 **R1** "closes the AMO-DRAIN cycle, H2 + M9" | `sq_snap` pre-own-reserve | yes — Block §0 `sq_snap` row, §3.5(a), §6.3, LoadUnit §3.9, VSQ §3.3a, RAW §1.1 | CLOSED |
| §12 **R2** "closes H7/C1-11" | PSQ owns `free_credits`; parent FF deleted | yes — Block §0 `PSQCredits` + §2.6 single-owner, Parent §2 struck row + §3.1, LQSupport §1.1a | CLOSED |
| §12 **R3** "closes H9/C1-3/C1-4" | allocate at generation, `free_count ≥ k` | yes — LRQ §3.1 :97 + `generation_alloc` :37, LoadUnit §3.1a | CLOSED |
| §12 **R4** "closes H3" | RETIRE vs FREE/DEALLOC, two pointers | yes — VSQ §3.2 #1a/#1b, PSQ §3.5 | CLOSED; the *carrier* of the drained fact is unowned → **g-dealloc-source** (new, unregistered) |
| §13 **R5** "I18 hold unified"; **R1 AMENDED**; "no separate load retire-gate needed" | visibility keys RAW; store retires only when resident+check-complete | yes — Block I18 :75 + `R1-amended` row (:45), VSQ §3.2 #1b, RAW §3.1/§3.2, PSQ §3.4, Parent §3.4 :136 (re-scoped, so the fixlog's "new inconsistency" is fixed) | CLOSED in text — but the check-complete conjunct is the PLN-01 deadlock; and **`g-R5-facts`** (carrier) is unregistered |
| §13 **R6** nf=0 hard raise | VectorLSQ §3.1 #1 contract assert + §2 note | yes — VectorLSQ §2/§3.1 #1/§6 `test_nf_encoding.py`/§8 #8 CLOSED | CLOSED — this is the one Gate-A/B/C "needs a ruling" item that was fully closed |
| §13 **ORB-no-drain liveness invariant** "Monotone; no deadlock" | ORB has no D-Cache interface; promote-oldest/evict-youngest | yes — PSQ §3.5 new paragraph + §3.6, Block I18 | CLOSED for the ORB path **only**; the invariant never addresses stale/Nacked straight-to-PSQ entries → the hole PLN-01 sits in |
| §6a "closes A-2 … and **B-13**"; "I12's LRQ==VLQ tie superseded" | | yes ×4 + Block §2.6 struck | CLOSED |
| §7 "supersedes F-61 … and F-62" | | yes | CLOSED |
| §9 vector LFST CSR-gated per-uop | | yes — Block §2.3 :182, StoreSetCL §0 :20 | CLOSED; CSR name/address/default → **g-9** (correctly flagged) |
| §Consequences "Gate-0 note: this ADR lands **before** the twelve unapplied §8 edits" | plan-set §0 process finding | Q-6/seqnum-ban edits verified applied; `predicated`-vestigial edit verified **not** applied in Block | HONEST-BUT-INCOMPLETE: the note promised the edits were still ahead; at HEAD 11 of 12 landed by other means and 1 did not (PLN-09) |
| §Consequences "Naming sweep at Gate 2: `numLsElem` → `nsLsElem`/`psLsElem`" | | yes — no live `numLsElem` normative use; all survivors are strikes/definitions/frozen signatures | CLOSED |

---

## 3. Batch/lane readiness for Lane-A Batch-1 (LQSupport/VLQ/RAR/RAW)

### 3.1 The label does not exist in the plans

- plan-set1 §3 defines **Batch 0 / Spec / L / S / R / M / VEC / VEC-D / MEM / V** (:486–537).
- plan-set1 §1.3 bring-up step 1 = "Walking skeleton: v2 `LSQParentCL` that only allocs/deallocs".
- spec-set §1 Batch column: **`LSQv2_LSQParentCL` = Batch 1** (:44), `LQSupport` = "R/L" (:45),
  `VLQ` = "L" (:46), `RAR` = "R" (:47), `RAW` = "R" (:48).
- Therefore, in the plans' own numbering, **"Batch-1" is the LSQParentCL walking skeleton**, and none
  of LQSupport/VLQ/RAR/RAW is Batch-1. "Lane-A" appears only in the Gate-2/closure reviews
  (`audit_2026-10-04-gate2-consolidated.md:69`, `response_2026-10-05…:92`) — a reviewer coinage the
  commit message then adopted as if it were the plan's gate. **PLN-07 (M)**: the readiness claim is
  asserted against a batch definition no plan contains, and the plan's actual Batch-1 artifact (the
  parent skeleton) is not in the named set.

### 3.2 Per-structure implementability from current text

| structure | §8 open items | verdict for a Batch-1 red test |
|---|---|---|
| `LQSupport` | 1: **g-P1** (ORB linked-list primitive boundary — "stated, not resolved", §1.1a :38 / §8 :151) | **implementable.** Its own obligations (FreeList invariants, `genPartialPAddr` hashes, `LqMaskModule`, the three match kinds, `BytePresentW` after H11) are self-contained. g-P1 only affects whether the ORB age-ordered list gets a library primitive; PSQ §3.6 owns it today. |
| `VirtualLoadQueue` | "None" (:§8) + a cross-family status note | **implementable.** Per-uop enqueue, `mark_committed` per-uop (W5 migrated), completion-driven free, `pop_by_retire_pos` advisory + `youngest_seqnum` authoritative, uop-granular `cancel_after` (:102), `ldWbPtr` export. No undefined interface found. |
| `LoadQueueRAR` | "None" | **NOT implementable as written.** §3.3 free condition #1 (`deq_not_block`: the entry survives until `ld_wb_ptr` passes the registrant's `lq_idx`) **contradicts** `LoadQueueReplay` §3.1 :101 ("complete → free `sched_index` (and with it `rar_reg` — **the RAR registration dies with the entry**)"). A younger registrant completes long before an older querying load; LRQ's edge kills the registration RAR still needs → missed `flushAfter`. The root is ADR §6a's "RAR registration rides the entry", which the RAR spec (XS-verbatim §3.3) does not honour. **PLN-03 = H.** A Batch-1 `test_per_cflow_registration.py` / `test_release_and_race.py` cannot be written without ruling the owner. |
| `LoadQueueRAW` | "None"; §8 heading "still None" (R5R6 fixlog) | **implementable at its own ports** (register / release / `store_addr_writeback` / P0–P3 / nuke payload / MDP train), with two caveats: (a) its *input* contract is incomplete — `store_addr_writeback` fires on "exactly one of two edges" (StoreUnit :76), which is unsatisfiable for a straight-to-PSQ cflow that Nacked then re-translated (PLN-01), so `test_cause_wake_matrix.py`-style RAW tests can be written but the *store side* of the release path cannot; (b) it depends on the VSQ's `age_matrix` and `sq_snap` (Batch-S neighbours), which a unit test can stub. The H12 clause was struck and the match-site-only ruling is now univocal (§0/§3.1/§3.3) → **clean**. |

**Answer to the task's question:** no, the four are not all Gate-2-clean/unblocked. LQSupport and VLQ
are genuinely implementable; **RAW is implementable only if the store-side fire-site ruling lands**;
**RAR is blocked outright** by the LRQ lifetime contradiction. Both blockers sit on interfaces
(LRQ↔RAR, StoreUnit/PSQ↔RAW) that a Batch-1 test suite would exercise in its first two red tests.

### 3.3 Batch-level readiness, per the plans' real batches

- **Batch 0** (baseline + harness): not a spec obligation. **Batch Spec**: done (15 files).
- **Batch L** (VLQ + LRQ + load pipeline): VLQ clean; LRQ carries **g-L11**, **g-L12**, g-1
  cross-ref and the PLN-03 contradiction. **Batch S** (VSQ + PSQ + write engine): blocked by
  **PLN-01** (retire gate) and **PLN-02/g-5** (drain port). **Batch R** (RAW + RAR): blocked by
  PLN-03. **Batch M** (StoreSet): clean except F-32 name + g-9 + the I2 residue.
  **Batch VEC / MEM / V**: gated behind g-5, g-V*, and the missing DTLBProbeCL addendum.

---

## 4. Reconciled open-gap register

### 4.1 Is the register still accurate? No.

`audit_2026-10-04-gate2-consolidated.md:72` (final line, the restated verdict): "The consolidated
gap list below is the working open list (**28 IDs**; g-8 never existed)." That list was frozen at
Gate 2. Since then two waves (**Gate-A/B/C**, **R5/R6**) opened new IDs that live **only in the
specs** and were never registered — the Gate-A/B/C consolidated fixlog says so itself ("Pre-existing
g-list (28) carried; **new/modified this pass**: g-5a … Gaps now answered by text (candidates to
close…): g-14 … g-15"), and the R5/R6 fixlog added `g-R5-facts`. **PLN-05 = M.**

### 4.2 Reconciled inventory (28 registered + 12 unregistered + 2 unregistered spec contradictions)

Statuses: **RESOLVED** = the specs now answer it (ratification still welcome); **OPEN** = the specs
flag it and take no ruled value; **CONTRADICTS** = the specs' text fights the ADR/plan.

| ID | gap | home(s) at HEAD | verdict |
|---|---|---|---|
| g-1 | `FlowIssueRate` fate | Block §2.3 :181 `[GAP g-1]` "retained pending a ruling; flag, do not remove"; cross-refd LRQ §8, LoadUnit §8 | OPEN |
| g-2 | `ORBSize` value | Block §2.2 :155 "TBD [g-2]"; PSQ §2 :75, §8; Parent §8; + scaled config :188 "TBD" | OPEN (value only; init formula ruled) |
| g-3 | `NSQSize` value | Block §2.2 :157; Parent §3.6 #4 :160, §8 | OPEN |
| g-4 | VLEN-tier values | Block §2.2 :162 `[GAP g-4]` | OPEN |
| **g-5** | cflow beat payload vs frozen 64-bit `StoreToDCacheReq.data` | Block §2.1 :142 `[GAP g-5]`, §3.1 :239; PSQ §3.5 :158 + §8 :268; StoreUnit §8 :259; Parent §8 :225; TB §4 #6 :74 + §8 :103 | **OPEN — lane-blocking (see §5.1, PLN-02)** |
| **g-6** | UnalignQueue high-side `memoryType` | Block §5 :265 `[GAP g-6]`; PSQ §3.5 :159 + §8 :270; StoreUnit §2 `uq = {paddr, memory_type?}` :100, §8 :260 | **OPEN** (§5.2) |
| g-7 | `bc_free_sq_entries` quantity under credit metering | Block §3.1 :245; Parent §2 :82/§3.4 :128/§8; PSQ §8 :271; VSQ §1.3 :57 | OPEN |
| g-8 | *(never existed)* | acknowledged in the record's CORRECTIONS #5 | CLOSED-VOID (tombstone now present) |
| g-9 | vector-LFST CSR name/address/**default** | Block §2.3 :182; StoreSetCL §5/§8 :179; TB §8 :104 | OPEN (widened by the P family to include the default) |
| **g-10** | `barrier_processed` setter | Block §6.5 `[GAP g-10]`; VSQ §1.1 `set_barrier_processed` :40 + §3.6 #1 :149 + §8 :227; Parent §8 :222 | **OPEN, partially answered** (§5.3) |
| **g-11** | `sc_released`/`non_spec_release` disposition | Parent §3.3 route **STRUCK** (§8 :223); PSQ §7 :251 + §8 :272; StoreUnit §7 :235; LRQ §8 relabel note | **OPEN, effectively retired** (§5.4) |
| g-12 | cross-line scalar high-side RAW/forward coverage | PSQ §8 :273; StoreUnit §3.6, §8 :261 | OPEN |
| g-13 | R2/R3 trap-fire owner + `elem` calculator | VSQ §8 :228 | OPEN |
| g-14 | `sq_phys_idx` re-key to VSQ id | Block §0 defines it as the VSQ id; PSQ §1/§8 :274; StoreUnit §2 :99, §8; VSQ §1.3 :58 | **RESOLVED-in-text** (ratification pending) |
| g-15 | VectorLSQ-vs-StoreUnit cflow-compute attribution | Block §4 row 13 rewritten in Wave 1; StoreUnit §3.1a :121 + §8 :263 ("[g-15], unchanged") | **RESOLVED-in-text** (StoreUnit still lists it — minor record lag) |
| g-V1 | load-record free condition | VectorLSQ §8 #1 :197 | OPEN |
| g-V2 | uop-record free-condition wording | VectorLSQ §8 #2 :198 "**CLOSED by this pass**"; Block §2.6 one statement | **RESOLVED** |
| g-V3 | `VecUopEntries` sizing rule | VectorLSQ §8 #3 :199; Block §2.2 :160 (default 8, no basis) | OPEN |
| g-V4 | STA-ack / STD-trigger notification surface | VectorLSQ §8 #4 :200; PSQ §8 `[g-V4-adjacent]`; VSQ §8 `[g-V4-adjacent]` | OPEN |
| g-V5 | W2→STA/LDU operand transport | VectorLSQ §8 #5 :201 "**MISDIRECTED, corrected**" (M18) | **RESOLVED-as-void** |
| **g-V6** | Q40 re-write-vs-skip | MergeBuffer §3.5 :116 + §8 #1 :179 | **OPEN — and the ADR overclaims** (§5.5) |
| g-V7 | whole-chunk × first-fault | MergeBuffer §8 #2 :180 | OPEN |
| g-V8 | `create_vec_load` `seqnum` producer | MergeBuffer §8 #3 :181 | OPEN |
| g-V9 | multi-uop `vl_new` carrier | MergeBuffer §8 #4 :182 | OPEN |
| g-L11 | `C_FF` wake key | LRQ §1.2 :49 struck row, §3.2 :122 drain-keyed rule, §8 :215; LoadUnit §8 :281 | **OPEN, conservative form taken** (§5.6) |
| g-L12 | LRQ entry field set | LRQ §2 `mb_link` :81, §8 :216 | OPEN (self-contradiction §2-vs-§8 fixed; stored-vs-re-derived residual) |
| g-P1 | ORB linked-list primitive boundary | LQSupport §1.1a :38, §8 :151 | OPEN ("stated, not resolved") |
| g-P2 | `updateLFST` key/name | StoreSetCL §8 :181 "closed except the name"; Parent §1.2 W4; StoreUnit | **RESOLVED** (name lives on as F-32) |
| g-P3 | age-matrix home | RAR §0 :18 "not RAR's … the VSQ's"; LQSupport §3.5/§5 corrected; VSQ §3.4 exports | **RESOLVED** |
| **g-5a** *(unregistered)* | `write_addr` call payload width (chunking not adopted) | PSQ §3.1 :116, §8 :269 | OPEN — new |
| **g-16** *(unregistered)* | parent W-row for PSQ/ORB entry-driven `translate_req` | PSQ §1.3 :60, §8 :275; StoreUnit §1.2 :65/§3.2 #3 :129/§7 :254 | OPEN — new |
| **g-17** *(unregistered)* | data-only ORB entry leak check | PSQ §3.2, §8 :276 | OPEN — new (testable obligation) |
| **g-18** *(unregistered)* | `barrier` carrier widens the frozen `execute_store_addr` | StoreUnit §1.1 :52, §8 :264 | OPEN — new; **same frozen-port class as g-5** |
| **g-19** *(unregistered)* | residency notice (who tells StoreUnit a cflow is PSQ-resident) | StoreUnit §1.2 :80, §3.2 #1b :127, §8 :265 | OPEN — new |
| **g-19b** *(unregistered)* | mixed hit/Nack vector uop | StoreUnit §3.2 #5 :133, §8 :266 | OPEN — new |
| **g-V10** *(unregistered)* | wrong-value / reasoning resume | MergeBuffer §3.4 #8 :112 (`GAP g-V10`) + §8 #5 :183 | OPEN — new |
| **g-P4** *(unregistered)* | `tlb_walk_done` carrier + producing signal | Parent §1.2a/§2 `state_tlb_walk_epoch`/§3.4 :138/§8 :224; TB §8 :105 | OPEN — new (spec-derived, honestly flagged) |
| **g-R5-facts** *(unregistered)* | routing surface for the two retire-gate facts | VSQ §8 :232; PSQ §3.4 :147; Block §2.6 :203; Parent §3.6-note :164 | OPEN — new; **load-bearing for PLN-01's fix** |
| **g-dealloc-source** *(unregistered)* | parent row carrying the drained fact back to the VSQ | VSQ §8 :231; PSQ §3.5 | OPEN — new |
| **S1a** *(unregistered)* | `MaxThreads` value owner | Block §2.1 :122 `[GAP S1a]` | OPEN — new (low: single-thread TB today) |
| **F-32** *(unregistered here)* | `updateLFST` misnomer rename | StoreSetCL §8 :180 | OPEN |
| *(no ID)* | **RAR registration lifetime** (LRQ vs RAR) | LRQ §3.1 :101 vs RAR §3.3 | **CONTRADICTS — PLN-03** |
| *(no ID)* | **third RAW fire site** (stale/Nacked/faulting cflow → `raw-check-complete`) | PSQ §3.4 :147 vs StoreUnit :76/#3 :129 | **CONTRADICTS — PLN-01** |

### 4.3 Totals

- Register as printed at `audit_2026-10-04-gate2-consolidated.md:72`: **28** (g-8 tombstoned).
- Of those 28 at HEAD: **5 RESOLVED-in-text** (g-14, g-15, g-V2, g-V5, g-P2, g-P3 → 6 by my count,
  of which g-14/g-15 are "answered, ratification pending"), **23 OPEN**.
- **12 new IDs opened after the register was frozen, none registered**: g-5a, g-16, g-17, g-18,
  g-19, g-19b, g-V10, g-P4, g-R5-facts, g-dealloc-source, S1a, g-V4-adjacent.
- **2 ID-less spec↔spec contradictions** (PLN-01, PLN-03) not in any register.
- **Reconciled working open list: 23 + 12 = 35 gap IDs, plus 2 contradictions plus F-32 = 38 open
  correctness/design items** — vs the record's claimed 28, and vs the commit's "29 ADR-silent gaps
  consolidated as the next grill agenda".

---

## 5. The headline gaps

### 5.1 g-5 — beat payload vs the frozen 64-bit data port — **OPEN, blocks the store-drain lane (H)**

Question asked: *is a 64 B cflow beat actually expressible on the frozen port?* **No.**
- The ruled mechanism: Block §0 Cflow row :33 "A PSQ entry's data buffer is `VLEN`-sized …
  **One dcache beat per cflow**"; ADR §1 "up to one byte per dcache bank per beat".
- The frozen carrier: Block §3.1 :239 `StoreToDCacheReq(phys_addr, size, data, cbo_type, idx,
  is_frag1, memory_type)`; Block §2.1 :142 `ElemDataW = 64` "Scalar store data width (frozen
  `StoreToDCacheReq.data`)".
- The specs' own analysis: PSQ §3.5 :158 — "the frozen `StoreToDCacheReq.data` is 64 bits and its
  address/size fields are a single contiguous span; neither can carry `VLENB` bank-scattered bytes
  nor a per-byte key set … widening `StoreToDCacheReq` or adding a keyed field is the ruling the
  frozen-port question needs." H13's byte-**key-set** requirement (PSQ :158, MB §1.1/§3.1 #2,
  LoadUnit §3.1a, TB §4 #6) makes it worse: even 64 bits of *dense* data is insufficient, because
  the scattered per-byte offsets have no field.
- Why H, not M: **every** store drain goes through this port (PSQ §3.5 is "the drain engine … uniform,
  VSQ program order"), and a cflow's byte set is *by construction* non-contiguous for exactly the
  bank-conflict-split case the mechanism exists to create. So Batch S, the I4 drain half of I4/R1/R2,
  the `MinimalLsqV2Config` parity run, the TB responder (TestbenchInjection §4) and the whole vector
  store lane are unimplementable until ruled. plan-set1 §1.4 requires an ADR for any port change and
  lists only E1–E4; E3 added `memory_type`, not width. The blockage is total and unresolved →
  reported at the severity its blockage warrants.
- It does **not** contradict the ADR (the ADR is silent), so it is correctly *flagged*, and five files
  flag it consistently. The defect is that the closure ("spec set closed / Batch-1 unblocked") was
  declared over a frozen-port question that no ruling answers.
- Related, same class, unregistered: **g-5a** (`write_addr` ≤ `MaxFlowNum` slots in one call),
  **g-18** (the `barrier` field widening the frozen `execute_store_addr`).

### 5.2 g-6 — UQ high-side `memoryType` — **OPEN (M)**

Block §5 :265 `[GAP g-6]`; PSQ §3.5 :159 issues the high side "`is_frag1=1`, same `idx` … its
`memory_type`: [g-6]"; StoreUnit §2 :100 declares the record as `uq = {paddr, memory_type?}` — the
question mark is the spec admitting the field is unruled. F-62's *need* genuinely survives the
supersession (the ADR retired `paddr2`/`memory_type2`, i.e. the old *fix*, not the hazard). Narrow
blast radius (cross-page, mixed-attribute scalar stores only), and it does not block a lane. Honest
flag, no contradiction.

### 5.3 g-10 — `barrier_processed` setter — **OPEN, partially answered (M)**

The ADR names the flag and six companions but no setter. The specs went further than the ADR:
VSQ §1.1 :40 declares a real callee port `set_barrier_processed(tid, vsq_id)` ≤1/cycle, and VSQ
§3.6 #1 :149 names the producer in prose ("the parent's release path"). What is missing is the
**parent-side edge**: Parent §8 :222 keeps the flag as open ("the VSQ spec owns the ctrl-bit
discipline"), and no parent W-row/fan-out order fires `set_barrier_processed` (the fan-out table
§3.2 and §3.3's `nonSpecInstReady` route do not name it). So the mechanism is now *almost*
implementable — a Batch-S test could assert the callee — but the trigger event is unrouted.
Same structural shape as **g-dealloc-source** and **g-R5-facts** (producer/consumer both known, the
carrier unnamed). Verdict OPEN; not a contradiction.

### 5.4 g-11 — `sc_released` / `non_spec_release` disposition — **OPEN, effectively retired (L/M)**

The Gate-A/B/C wave struck the parent's live route (M11/C1-12 — Parent §3.3, recorded at Parent §8
:223), the PSQ struck the field (PSQ §2 :102, §7 :251 "v1's `sc_released`/release-≠-commit drain
gate is superseded … residual [g-11]"), and StoreUnit re-plumbed SC on `sc_eval` (§7 :235). The
*remaining* question is purely whether any release-ordering role survives beyond
`barrier_processed` + `sc_eval`; nothing in the set now claims one. So functionally resolved, with an
explicit confirmation request outstanding. Note the label collision history: LRQ §8 :215 records
"Tag relabelled g-11 → g-L11 … the consolidated gap list's [g-11] means sc_released" — the L family
originally hijacked the ID and later repaired it; the register itself was never annotated.

### 5.5 g-V6 — Q40 re-write-vs-skip — **OPEN, and the ADR overclaims closure (M)**

ADR §11: "**Per-uop `create_vec_load` (Q40, ratified** as what R1-load implies): uop k's
`create_vec_load` fires when uop k's bitmap fills … **vstart-resume uops below vstart re-issue with
no-access semantics**." MergeBuffer §8 #1 :179: "below-`vstart` uops re-issue `create_vec_load` with
no-access semantics — but whether the re-issue **re-writes the destination register value or skips the
value write** (scoreboard edge only) is not ruled (§3.5). ADR 0043's Q40 line and the CONTEXT record
both defer it", and the V-vector audit calls it "the one the architect explicitly deferred".
So "no-access semantics" settles the *access*, not the *writeback/scoreboard edge*. Verdict: the ADR's
"ratified" is narrower than its wording; **OPEN**, not a silent contradiction (the spec flags it).
Blast radius: the trap-resume path and the vector scoreboard ready-bit; it does not block a lane, but
it does make `test_vstart_resume.py`-class assertions unwriteable.

### 5.6 g-L11 — the `C_FF` wake key — **OPEN, with a spec-chosen conservative form (M)**

ADR §11 retired `st_data_ready_vec` naming only one consumer ("its only consumer, the non-strict C_MA
single-slot disjunct"). It never re-keyed `C_FF`, whose v1/XS wake is store-**data** readiness, a
different frontier. The specs: LRQ §1.2 :49 strikes the read row, §3.2 :122 replaces the wake with
`is_not_before(drain, block_ref) ∨ sq_empty` and labels it "[g-L11 …] conservative… **Flagged for the
architect; do not tune without a ruling**"; LoadUnit §8 :281 cross-refs; Parent §3.4 :135 publishes
`drain_frontier` so the form *is* wired. Verdict: **OPEN but not contradicting** — the ADR is silent,
the spec chose the strictly-safe reading and said so. Cost is performance (a forwarding-capable load
waits for the drain), and Q-8's ±10% window will absorb it. Correct handling per the STOP rule; the
only defect is that the register does not list it as answered-by-choice.

---

## 6. Status honesty

### 6.1 ADR 0043 `## Status:` (line 3) — **STALE (M)**

> "…Gate-2 spec edits APPLIED to all 15 `LSQv2_*` specs (commit `edcbfe4d96`, merged `f2136d9da4`);
> **the R1–R4 rulings and the Gate-A/B/C review fixes are the outstanding spec-edit work** (see
> `docs/reviews/response_2026-10-05-gate2-cflow-spec-reviews.md`)."

At HEAD `343ccf84b6` the R1–R4 rulings **and** the Gate-A/B/C fixes are applied (verified in text:
Block §0 `sq_snap`/`PSQCredits`/`uop_id`, LRQ §3.1 generation birth, VSQ §3.2 #1a/#1b R4 split, and
the H/M items in `fixlog_2026-10-05-gateABC-*`), and §13 (R5/R6 + the R1 amendment + the liveness
invariant) has been applied per `fixlog_2026-10-05-R5R6.md` (verified: Block I18, VSQ §3.2 #1b three
conjuncts, LRQ §3.2a, VectorLSQ nf hard-raise). The Status line's heading enumeration stops at "R1–R4
(Gate-2 review, 2026-10-05)" and never mentions §13 or R5/R6. Both reviewer reports are **correct**;
the response doc's own Gate-C promised "ADR 0043 Status line → Q1–Q40 + applied"
(`response_2026-10-05…:82`) and it was not done. Per `IMPORTANT.md` ("always check the `## Status:`
line at the top of each ADR before trusting it"), a reader following that line would treat the
set as unfinished.

### 6.2 `2026-10-03-plan-set-lsq-v2-refinement.md:3` — **STALE (M)**

> "Status: grill COMPLETE (Q1–Q40…) + Gate-2 review rulings **R1–R4** (2026-10-05); Gate-2 spec edits
> APPLIED to all 15 `LSQv2_*` specs; **Gate-A/B/C review fixes in progress**. The binding authority is
> ADR 0043 (**its §12 carries R1–R4**)…"

Three defects: (a) "in progress" — the same commit that declared the set closed applied them
(`fixlog_2026-10-05-gateABC-consolidated.md` + `status.md:523`); (b) "its §12 carries R1–R4" is now an
incomplete authority pointer (R5/R6 are §13, and §13 *amends* §8's R1); (c) §8 revision history stops
at S3 — no S4 line records the R5/R6 wave. The reviewer report is **confirmed**.

### 6.3 `2026-10-02-plan-set-lsq-v2.md:4–5` — **MOST STALE (M)**

> "**Status:** GRILL RESOLVED rounds 1–5 (2026-10-02). Round 3 was a **full audit**; rounds 4–5 close
> the vector/allocation forks."

The file's own §7 records **R9 and R10** (spec-set rulings; "All 15 LSQv2 specs authored"), so the
header under-reports its own history by five rounds, and — decisively — the plan that
`spec-set §0` makes the **top of the authority order** ("plan-set R9 > this spec-set > Block …")
contains **zero mentions of ADR 0043** and zero supersession marks on R5/V1′/V5, the range model,
`reqNum`, `LRQ == VLQ`, ADR 0041 PSQ-slot barrier placeholders, `numLsElem`, `vecReplay`'s field
list, or the §5 "New ADRs required: vector LSQ allocation: one LSQ entry per flow" item. Verified by
scan: `grep -c 'supersed|ADR 0043' 2026-10-02-plan-set-lsq-v2.md` → 2 hits, both about D4-R2/2026-08-27,
none about ADR 0043. This is the single largest plan-fidelity defect (PLN-01).

### 6.4 `2026-10-02-plan-set-lsq-v2-spec-set.md:8–13` — **STALE (M)** and §0 house-rule check — **CLEAN except two rules**

> "**Status:** PLANNED (S3) — 15 specs, no deferred items … **Authoring not started (Q9 = HOLD)**;
> order in §4; remaining open items in §7."

All 15 specs are authored (plan-set §7 R10; `status.md:533`), so "Authoring not started" is false at
HEAD, and §8's revision history has no **S4** row even though plan-set1 §7 R10 cites "spec-set S4" —
a dangling reference (PLN-04). "No deferred items" is also inaccurate against §7's own Q7 = OPEN and
Q9 = HOLD.

§0 house rules vs reality for these files:

| rule (spec-set :20–31) | reality | verdict |
|---|---|---|
| file naming `docs/block_spec_cl/LSQv2_<Block>_<Kind>_Spec.md` | 15/15 conform | **satisfied** |
| code path `pymtl3/o3/lsq_v2/` | directory absent (docs-only phase) | n/a, expected |
| test path `pymtl3/o3-block-tests/LSQv2_<Block>/` | **absent**; `o3-block-tests/` has only v1 `LSQParent` | not yet — pending F-56 |
| test plan `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` | **0 files** (4 unrelated plans exist) | not yet — pending Q7/F-56 |
| coexistence: v1 specs valid until cutover | `LSQ_Block_Spec.md`, `LQCoreCL_*`, `SQStoreCL_*`, `LSQParentCL_*`, `StoreSetCL_*` all still present | **satisfied** |
| **cross-refs by file + section, never line numbers** | 3 live violations: PSQ :116 `RAW:37`, PSQ :158 `LoadUnit:79`, VSQ :101 `VSQ:94` | **violated** (L, PLN-14) |
| **every constant referenced to Block §2; no local constant** | `SSITEntries=1024` / `LFSTEntries=64` declared and used in StoreSetCL (§0 :24, §2 :63–64); Block §2 has no SSIT/LFST rows | **violated** (M, PLN-08) |
| **CRLF = 0 on every new file** | byte-counted **on the repo files, not the copies**: 0 CR / 0 LF-mismatch on all 15 specs, all 3 plans, ADR 0043, status.md and all 20 review docs | **SATISFIED** |
| authority order (plan-set > spec-set > Block > sub-block); "deviations go to the plan-set §7 first" | ADR 0043 overturned plan-set decisions; plan-set §7 has no post-R10 entry | **violated** (root of PLN-01) |

**On the memory's claim that "no repo doc satisfies" the CRLF rule: it is false, and was already
adjudicated false.** `response_2026-10-03-lsq-v2-spec-set-reviews.md:27` — "CRLF/CR count, all 15
`LSQv2_*.md` + `_TEMPLATE_CL_Block_Spec.md` | **CRLF = 0, CR = 0** for all 16 files | **F-55 is
wrong**"; :428 (Q-12) — "all 33 v1 specs are also CRLF=0"; :463 records the accepted measurement. My
independent count agrees. **The residue is the accepted sub-point F-55b** ("scope the CRLF rule";
:81 calls B's "secondary point" valid, :397/:371 route it to Gate 5/6) — the spec-set §0 Hygiene cell
was never scoped and remains as written. That is an L, not a falsehood.

### 6.5 `docs/status.md` — **internally honest, with a header lag**

Newest LSQv2 entry (line 515) is the 2026-10-06 closure review, recorded **above** the closure claim
(line 517) and stating "faithful, but **NOT impl-ready yet**: 2 new F1s + 22 C1s (5 correctness-carrying)".
Line 517 still asserts "**The LSQv2 spec set is now closed** … COMMITTED as `343ccf84b6` … PUSHED",
and line 533 keeps "Lane-A Batch-1 tests (LQSupport/VLQ/RAR/RAW) are Gate-2-clean and unblocked"
without the correction the same file's own Gate-A/B/C entry (:523, "Lane-A Batch-1 fixes landed")
partially supplies. So: the log is newest-first and does not hide the counter-verdict, but the
"closed"/"unblocked" sentences are never walked back, and `Last updated: 2026-10-05` (:10) is one day
behind its own newest entry. (L, PLN-15.)

### 6.6 Commit-message fidelity

`343ccf84b6`'s "27 items: KEEP 20 / ADAPT 7 / DROP 1 gap" matches refinement :71 (REPLACE 0 / DROP 0
for items; Gap 1 DROP) — honest. "29 ADR-silent gaps consolidated" matches `status.md:533` "29
gaps (g-1…g-15 …)" which the Gate-2 record later corrected to **28** (g-8 never existed) — the commit
restates the retracted number; the correction is in the record (`…-consolidated.md` CORRECTIONS #5)
and `status.md:517`, not in the message. "5 retracted claims, g-8 tombstone → 28 gaps" is accurate.
The five named headline gaps (g-5, g-6, g-10/g-11, g-V6, g-L11) are all still open at HEAD (§5).

---

## 7. Findings

### H

**PLN-01 — H — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md §3.4 (:147)` vs `LSQv2_StoreUnit_SubBlock_Spec.md §3.2 (#1b/#3, :127/:129)`; authority claim `ADR 0043 §8 R1 + §13 R5 + §13 liveness invariant`**
Source claim: ADR §8 "R1 Head-early per-uop drain … **This is the liveness mechanism** that feeds NSQ/ORB and **closes the B-3 deadlock**"; §13 "the amended R1 is always satisfiable … **Monotone; no deadlock**"; Block :196 "B-3 was closed by D-1=B + R1".
> `PSQ §3.4`: "**raw-check-complete**: true ⟺ … every one of its cflow slots has been presented to RAW (§3.6's fire: the STA-s1 fire for straight-to-PSQ cflows …; the promotion-time fire for ORB-routed cflows …)"
> `PSQ §3.4`: "A Nacked/stale cflow's check cannot complete until its fresh translation lands"
> `StoreUnit :76`: "The RAW `store_addr_writeback` for a cflow fires on **exactly one of two edges**"

Wrong: a straight-to-PSQ cflow whose translate **Nacks** or which is **TLBI-staled** takes `StoreUnit §3.2 #3` (no RAW call) and is already PSQ-allocated, so *promotion* never happens and *STA-s1* never repeats — **there is no third fire site**. `cflow-resident` does flip true on the fresh result (PSQ §3.4), so conjunct 2 resolves while conjunct 3 does not: the store can never retire, the ROB head is held permanently on the ordinary TLB-miss store path, and its post-re-translation address never queries RAW, so an older registered load is never nuked (missed violation). The faulting-cflow form is the same shape (`has_exception` → no RAW call, PSQ §3.4 "not candidates of either class", yet the fact demands "every slot presented"). §13's liveness invariant only reasons about ORB residency, so the ADR's "no deadlock" claim has no mechanism behind it on this path. Independently confirmed by `review_2026-10-06…` F1-1. Fix: rule the third fire site (PSQ §3.9 fresh-result arrival ⇒ RAW presentation, reusing `store_addr_writeback`) plus a `has_exception`/stale carve-out in the `raw-check-complete` definition, and restate §13's invariant to cover it.

**PLN-02 — H — `LSQv2_Block_Spec.md §2.1 (:142)` `[GAP g-5]` + `§3.1 (:239)`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md §3.5 (:158)` / `§8 (:268)`; plan-set1 §1.4 (:382–408)**
Source claim: plan-set1 :50 / §1.4 "most v1 interfaces stay frozen; the handful that *must* change … are listed explicitly as **E1–E4** and grilled individually. **Nothing else may move.**"; ADR §1 bank geometry "One dcache beat per cflow".
> Block §2.1: "**[GAP g-5:** ADR 0043 is silent on the E3 store-request payload width for a cflow beat — one beat carries up to `VLENB` bytes (one per bank), which exceeds the frozen 64-bit `StoreToDCacheReq.data` at every VLEN. Flagged, not resolved.]"
> PSQ §3.5: "widening `StoreToDCacheReq` or adding a keyed field is the ruling the frozen-port question needs."

Wrong: an unresolved frozen-port question sits under the **only** store-drain path in the design (every
scalar and vector cflow; plus the H13 byte-key-set requirement), so Batch S / the vector store lane /
the TB responder cannot be implemented, yet the set is declared closed and Batch-1 unblocked.
Severity follows the blockage. Fix: grill E5 (or amend E3) to define the store-beat payload
(`data` width + a per-byte key/bankaddr set), then align Block §3.1/§2.1, PSQ §3.5, StoreUnit §1.3,
Parent §3.1 and TestbenchInjection §4 in one pass.

**PLN-03 — H — `LSQv2_LoadQueueReplay_SubBlock_Spec.md §3.1 (:101)` vs `LSQv2_LoadQueueRAR_SubBlock_Spec.md §3.3 (:92–95)`; authority `ADR 0043 §6a` ("RAR registration rides the entry")**
> LRQ §3.1: "**Complete** …: **free** `sched_index` (and with it `rar_reg` — the RAR registration dies with the entry)."
> RAR §3.3: "**`deq_not_block`:** `¬is_before(ld_wb_ptr, entries[i].lq_idx)` — VLQ's dequeue frontier passed the registrant's VLQ position: every older load has completed and dequeued."
> RAR §2: "`entries[i].lq_idx` … Release key against VLQ `ld_wb_ptr` (§3.3)."

Wrong: RAR's release law (XS-verbatim, and required by I14) keeps a **younger** registrant's entry alive until the **older** querying load completes; LRQ frees it at the registrant's own completion, which happens first. Result: a missed `flushAfter` — the exact hazard RAR exists to close — and a Batch-1 RAR/LRQ test has no coherent lifetime to assert. Both §8s say "None", so the contradiction is invisible to the register. Fix: state in LRQ §3.1/§3.4 that a completing cflow **releases** its `rar_reg` handle to RAR's own free walk rather than killing it (RAR owns the lifetime; the LRQ only drops the handle), and add the reciprocal note in RAR §3.3.

### M

**PLN-04 — M — `2026-10-02-plan-set-lsq-v2-spec-set.md:8–13`, `:445`, §8 (:451–455)** — stale status: "**Authoring not started (Q9 = HOLD)**" and "**no deferred items**" against 15 authored specs; no **S4** revision row although plan-set1 §7 R10 and Block §0 cite "spec-set S4". Fix: add an S4/S5 row and rewrite the Status cell.

**PLN-05 — M — `audit_2026-10-04-gate2-consolidated.md:72`** — "**The consolidated gap list below is the working open list (28 IDs; g-8 never existed)**" while the R5/R6 + Gate-A/B/C waves opened **12** IDs that exist only in the specs (g-5a, g-16, g-17, g-18, g-19, g-19b, g-V10, g-P4, g-R5-facts, g-dealloc-source, g-V4-adjacent, S1a) and closed 5 of the 28. Reconciled open set = **35 g-IDs + 2 contradictions + F-32**. Fix: re-issue the register as `audit_2026-10-06-…` with the new IDs, closures, and the two contradictions, or add an explicit pointer line.

**PLN-06 — M — `LSQv2_Block_Spec.md §8` (DTLBProbeCL row) + `ADR 0043 §10 C-10` + plan-set1 §1.4 E2/E3 + spec-set §1/§6** — the E2/E3 **DTLBProbeCL addendum was never authored**: `docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` (mtime Sep 30) returns **0** hits for `memoryType`, `atom_w`, `epoch`, `LSQv2`, and still declares "Parent spec: LSQ_Block_Spec.md". Block §8 nonetheless states it as "**kept + amended** (E2 field + epoch stamp + skip mechanics + `atom_w`)", and ADR C-10 assigns the atomic command class to "the DTLBProbeCL E2 addendum" — an owner that does not exist. refinement X-9 gated the whole translate-path pass on it ("after the DTLBProbeCL E2 addendum (M13) is written"). Fix: write the addendum (or mark Block §8 "not yet authored" and route M13 to the grill).

**PLN-07 — M — `2026-10-02-plan-set-lsq-v2.md §1.3 (:368–379) / §3 (:486–537)` + `2026-10-02-plan-set-lsq-v2-spec-set.md §1 (:44–48)` vs commit `343ccf84b6` and `status.md:533`** — "Batch-1" in the spec-set inventory is **LSQParentCL only**, and plan-set1 §1.3 step 1 is the parent walking skeleton; "Lane-A" is a reviewer coinage (`audit…consolidated:69`). The commit's "Lane-A Batch-1 … Gate-2-clean and unblocked" therefore (a) applies a label the plans do not define, (b) omits the plan's actual Batch-1 artifact, and (c) is false for two of its four members (PLN-03, PLN-01). Fix: restate the readiness claim against the plan's batches, or add a batch/lane mapping table to plan-set1 §3.

**PLN-08 — M — `LSQv2_StoreSetCL_SubBlock_Spec.md §0 (:24)`, §2 (:63–64)** vs `LSQv2_Block_Spec.md` I2 (:60) and spec-set card 1 acceptance (:119) — I2 "no spec or code contains a **bare numeric capacity**" and "no `_SubBlock_Spec` contains a bare numeric capacity; **grep audit clean**" are violated by `SSITEntries=1024` / `LFSTEntries=64` and `state_ssit[1024]` / `state_lfst[64]`; Block §2 has no SSIT/LFST rows at all. This is precisely refinement Gate 4's "re-run the **I2 grep audit** from inside WSL" item. Fix: add `SSITEntries`/`LFSTEntries` rows to Block §2.2 (or §2.7) and reference them from StoreSetCL.

**PLN-09 — M — `2026-10-03-…-refinement.md §2.2 (:87–88)` (Gap 1 DROP) vs `LSQv2_Block_Spec.md §3.1 (:226)` and `LSQv2_LoadUnit_SubBlock_Spec.md §1.1 (:58)`** — the disposition was "record `predicated` as **vestigial** in Block §3.1/§8". Block still lists `execute_load(lq_idx, vaddr, tid, squashed, predicated, …)` with no note; LoadUnit **drops** both args, explains why, and then states "its Block §3.1 execute row **must be re-declared in the same batch**" — which has not happened, leaving one port with two live signatures. Fix: re-declare Block §3.1's `execute_load` row (frozen-args-retained + extension note, matching the §3.1 "Frozen-vs-extended" note) and mark `predicated` vestigial.

**PLN-10 — M — `ADR 0043 §11` ("Per-uop `create_vec_load` (Q40, **ratified** …)") vs `LSQv2_MergeBuffer_SubBlock_Spec.md §8 #1 (:179)` [g-V6]** — the ADR's "ratified" covers the per-uop firing edge, not the re-write-vs-skip value edge the specs say the architect deferred; the closure record treats Q40 as done. Similar over-claim shape: §Consequences "SG-7 closes (no CBO/fence dual-class exists)" answers only half of SG-7's stated content (the other half, table ownership, is in fact closed by VSQ §3.6). Fix: narrow §11's Q40 line to the ratified half and cross-ref g-V6; add the SG-7 half-sentence.

**PLN-11 — M — spec-set §0 (:24), §6 (:418–431), plan-set1 §4 (:540–572), I8, refinement Gate 5/6 (F-56, Q7) vs HEAD** — no `docs/block_testplan/LSQv2_*` file exists (4 unrelated plans) and no `pymtl3/o3-block-tests/LSQv2_*` directory exists, while I8 makes "a spec without red tests … drafted, not authored" and every spec §6 names concrete files. Q7 (per-block vs consolidated test plans) is still OPEN and the spec-set header claims "no deferred items". Fix: either create the per-block test-plan stubs or record Q7/F-56 as explicitly deferred out of the "closed" claim.

**PLN-12 — M — `2026-10-02-plan-set-lsq-v2.md` as a whole (30+ live superseded statements: :18–22, :24, :77, :79, :209–218, :295–296, :306–314, :35, :415–417, :436–437, :463–468, :494–501, :512, :550, :583, :607, :627–628)** — the file the spec-set §0 places at the **top of the authority order** carries no ADR-0043 supersession marker at all (see §6.3), so an implementer reading it produces exactly the per-flow/range/`reqNum` model the specs retired. Per this brief's rule ("a plan with an unmarked stale decision is an M"), this is the plan-side defect, and it is systemic rather than local. Fix: prepend a Gate-0 status block ("§§ R5/V1′/V5/V13(d)/E4a/§2 tree/§3 Batch S/VEC are superseded by ADR 0043 §2/§6a/§10/§11 — read Block §0/I1–I19 for the live model") and strike-in-place with the house `~~…~~ (superseded by ADR 0043 §x)` form.

**PLN-13 — M — `2026-10-02-plan-set-lsq-v2-spec-set.md §0` Hygiene cell (:30)** — the **accepted** sub-point of F-55 (`response_2026-10-03…:81` "B's secondary point — that the 'CRLF = 0' rule was written…"; routed "F-55b (scope the CRLF rule)" at :371/:397, refinement Gate 5/6 :316) was never applied: the cell still reads "CRLF = 0 on every new file" with no scope, even though the rule is satisfied today. Note this is a *pending-ruling* item, **not** a falsehood: byte counts give 0 CR on all 15 specs, the 3 plans and ADR 0043. Fix: scope the rule (docs + `pymtl3/**`) and cite the Q-12 measurement.

### L

**PLN-14 — L — `LSQv2_PhysicalStoreQueue…:116` (`RAW:37`), `:158` (`LoadUnit:79`); `LSQv2_VirtualStoreQueue…:101` (`VSQ:94`)** — three line-number cross-references inside specs, against spec-set §0's "by **file + section** …, never by line number (line refs rot)". Fix: convert to § refs.

**PLN-15 — L — `docs/status.md:10` vs `:515`/`:517`/`:533`** — "Last updated: 2026-10-05" behind a 2026-10-06 entry; the "spec set is now closed" and "Lane-A … unblocked" sentences are never qualified by the entry above them. Fix: bump the header and add one qualifier clause.

**PLN-16 — L — `2026-10-02-plan-set-lsq-v2.md §3 (:502–504)`** — batch-design point (b) ends "…flows inside a uop default to 1/cycle and are tunable**; vector uop, shared by load and store**;": item **(c)** is truncated/mangled (the original (c) was "vector uop, shared by load and store"). Fix: restore (c).

**PLN-17 — L — `2026-10-02-plan-set-lsq-v2.md §2 (:478–479)`** — "buffer-empty for fence gates." duplicated on consecutive lines. Fix: delete one.

**PLN-18 — L — `LSQv2_LSQParentCL_SubBlock_Spec.md §3.4 (:136)`** — a normative table cell uses typographic curly quotes (“an older store neither PSQ-resident-and-check-complete nor drained”) where the set otherwise uses straight quotes. Fix: normalise.

**PLN-19 — L — `reviews/fixlog_2026-10-05-gateABC-consolidated.md` ("**two ruling items remain** before it is fully closed") and `audit_2026-10-04-gate2-consolidated.md:9–14`** — the fixlog's verdict was never annotated after R5/R6 closed both items the same day; the Gate-2 record's per-family class tallies (56-for-54, V's 12/7/8/6 vs 9/9/8/6) are still uncorrected despite the record's own CORRECTIONS #4. Fix: annotate both.

**PLN-20 — L — gap-ID hygiene**: informal tags `g-5-adjacent` (PSQ :116), `g-V4-adjacent` (PSQ §8, VSQ §8), `M6-adjacent` (MB §8 #6) and the repaired-but-unannotated `g-11→g-L11` / `g-12→g-L12` collisions (LRQ :215/:216) make the register unindexable; `g-P1…g-P4` and `g-L11/g-L12` also break the `g-<n>` numbering convention the consolidated list established. Fix: normalise to the family-prefixed form in the re-issued register.

**PLN-21 — L — `ADR 0043 §11`/`§Consequences` ID traceability**: of §11's sixteen "closes …" IDs, **A-20, SG-1, SG-2, SG-3, HD-4, HD-5, B-8, B-12** are cited **nowhere** in the 15 specs (verified by full-set scan, 488-line result, positive controls passed), unlike A-21/HD-1, SG-5, SG-6, SG-8, B-1/B-5/B-6/B-9/B-10/B-13, which are. Mechanisms are present; only the traceability is missing. Fix: add the ID tags to the corresponding spec §7 delta rows.

---

## 8. Checked and clean

1. **Supersession practice is correct where applied.** The Block spec's `~~reqNum~~`/`~~Range~~` rows,
   the `~~st_data_ready_vec~~` parent row, the PSQ struck-fields line (`cross`/`paddr2`/
   `memory_type2`/`vec_inactive`), VectorLSQ's "Superseded v2-draft mechanisms" list and StoreUnit's
   retirement rows all follow the house `~~strike~~ + (superseded by ADR 0043 §x)` form. Counted as
   correct practice, not defects.
2. **CRLF / line endings.** 0 CR bytes on all 15 specs, all 3 plans, ADR 0043, `status.md` and the 20
   review docs, **measured on the repo paths**, not just copies. The plan §0 hygiene rule is satisfied
   for these files; the "no repo doc satisfies it" claim (Review B F-55) is refuted here and was
   already refuted at `response_2026-10-03…:27/:81/:428/:463`.
3. **Spec inventory.** 15 `LSQv2_*.md` files, exactly the spec-set §1 list, names and kinds conform.
4. **The Gate-A/B/C + R5/R6 rulings really are in the text** (independent verification, not
   fixlog-trust): R1 `sq_snap` pre-own-reserve (Block §0/§3.5(a)/§6.3, RAW §1.1), R2 single-owner
   credits (Block §2.6, Parent §2 struck FF, LQSupport §1.1a), R3 generation-time LRQ birth with
   `free_count ≥ k` (LRQ §3.1/:37), R4 retire-vs-free two pointers (VSQ §3.2 #1a/#1b, PSQ §3.5),
   R5 visibility key + struck row-6b park (Block I18, RAW §3.1/§3.2, LRQ §3.2a, LoadUnit §3.4),
   R6 nf=0 hard raise (VectorLSQ §2/§3.1 #1/§6/§8 #8 CLOSED), the ORB-no-drain invariant (PSQ §3.5/§3.6).
5. **The R5R6 fixlog's own "NEW inconsistencies" were all closed afterwards**: the parent's
   `visibility_frontier` row is re-scoped to the R5 key (Parent §3.4 :136, no longer "the
   load-completion gate"), W12/§3.3 carry the three-conjunct gate (:63), StoreUnit's `set_executed`
   says "1 of 3", and Block §6.6's "keep-window" is struck (Parent §3.2 order 3 :110; the only
   surviving `keep-window` hits are the strike notes).
6. **Superseded-term census is clean.** No live normative `numLsElem`, `state_psq_credits`,
   `ByteMaskW`, `sc_released`, `st_addr_ready_ptr`, `st_addr_ready_vec`, `mark_range_committed`,
   `set_can_wb_range`, `paddr2`, `reg_offset`, `flow_map`, `vec_inactive`, `set_canWB` outside
   strikes/definitions/frozen signatures; `is_fence_store` survives legitimately as a frozen
   `insert_store` argument.
7. **Naming unification held set-wide**: `uop_id := (entry_id, uop_idx)`, `sq_phys_idx` ≡ VSQ id,
   `sq_snap` ≡ a VSQ id, `st_addr_ready_frontier`, `BytePresentW` — cross-checked in Block §0,
   StoreUnit, VSQ, VLQ, RAW, LRQ, VectorLSQ, TB.
8. **§0–§8 skeleton preserved** in all 15 files (Block §8 carries the two "as applied" tables for
   ADR §12 and §13, the fixlog's census is accurate, and the §8 "Open Items" of VLQ/RAR/RAW read
   "None" as claimed).
9. **ADR §1's import of plan-set §3.1a is real** — the adversarial flow-count verification exists at
   `2026-10-03-…-refinement.md:122–148`, states "the claim **STANDS**", gives the six counterexample
   classes, and is carried normatively into Block I15 (:72) and VectorLSQ §0 :18 / §2 :83.
10. **Analyzer-A "27 items / KEEP 20 / ADAPT 7" and the Gate-0 "twelve unapplied edits" statements
    are honest** as written; the commit's restatement matches. Q-6's rob-keyed re-wording, the seqnum
    ban (Block :251 + §7 audit :497), and Gap 2's redirect-kill filter are verifiably applied.
11. **g-L11 and g-6 were handled per the STOP rule** — the specs name the conservative reading, tag it
    `[g-L11]`/`[g-6]`, and refuse to tune it. That is the documented correct behaviour for an
    ADR-silent point, and I report it as OPEN rather than as a contradiction.
12. **Frozen-port surface is otherwise intact**: every Block §3.1 row is present with its v1 argument
    list plus a "Frozen-vs-extended" note (:220), and the plan's frozen names (`insert_load`,
    `execute_load`, `commit_loads`, `nonSpecInstReady`, `ic_squash`, `violation_ack`, `tlbi_inv`,
    `bc_contribution`, `fu_*`, `sb_setReg`, `violation_signal`) all appear in §3.1.
13. **No fabricated closure found in the ADR's §12/§13 ruling set** — R1–R6 and the liveness invariant
    all have spec text; the only unsupported closure is B-3/R1's on the Nack/stale path (PLN-01).
14. **Positive-control methodology** for every null result is recorded at §0.3; the two UNC-path
    failures at §0.1 are hard errors, not silent misses.

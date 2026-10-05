# Block spec — LSQv2 review vs ADR 0043 (HEAD = 343ccf84b6+)

**File under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md` (573 lines, 117,304 B)
**Authority:** `/home/cp/gem5/src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` (161 lines; `## Status: Accepted — rulings Q1–Q40 … + R1–R4`; §13 = R5–R6 + the R1 amendment + the ORB liveness invariant). No higher-numbered ADR touches this material; ADR 0041 is explicitly superseded for pure placeholders by ADR 0043 §10 (correctly recorded at Block:248).
**Reviewer:** 1 of 10 parallel spec reviewers. DOCS-ONLY — no repository file was modified.

**Tooling note.** Every search was run inside WSL (`wsl.exe -d Ubuntu-22.04 -- …`) from a `C:/` working directory; the `\\wsl.localhost\…` UNC cwd intermittently reports "does not exist" and the `Read` tool returned a false `File does not exist` for `/home/cp/gem5/.qoder/skills/pyo3-debug/IMPORTANT.md` (which `ls` proves present). Every null result below was re-run against a control string known to be present in the same file before being believed (controls recorded inline).

---

## 0. Coverage

### Files read (full)

| File | Lines | How read |
|---|---|---|
| `block_spec_cl/LSQv2_Block_Spec.md` (**assignment**) | 573 | full, via local copy (lines 1–573, no gaps) |
| `.qoder/skills/pyo3-debug/IMPORTANT.md` | ~190 | full (`wsl cat`) — spec-first iron rule + ADR-supersession rules |
| `superpowers/o3_execute/adr/0043-…-nsq.md` | 161 | full (§1–§13, Consequences, Rejected alternatives) |
| `reviews/fixlog_2026-10-05-gateABC-block.md` | 67 | full |
| `reviews/fixlog_2026-10-05-R5R6.md` | 168 | §7 (Block) + "Verified" + "NOT cleanly applicable" + "NEW inconsistencies" |

### Files read (targeted — only the sections the Block names or contradicts)

`LSQv2_LSQParentCL` (:46, :82, :83, :90, :94–:101, :128, :139, :158, :162, :206, :209, :211, :216, :220); `LSQv2_LoadUnit` (heading census, §1.1 :54–:64); `LSQv2_StoreUnit` (heading census, §1.1 :48–:60, :96, :159, :181, :224, :249); `LSQv2_VectorLSQ` (:6, :12, :28, :46–:48, :55, :70, :78, :97, :102, :109, :111, :119, :128, :166–:170, :183, :189, :198, :201); `LSQv2_VirtualStoreQueue` (:16, :18, :31, :37, :41, :50, :51, :58–:60, :77, :80, :96, :108, :109, :143, :177, :185, :202, :208, :219, :231, :232); `LSQv2_MergeBuffer` (:5, :20, :22, :34, :44–:47, :79, :80, :95, :122, :133, :155, :163, :169, :174); `LSQv2_LoadQueueReplay` (heading census); `LSQv2_PhysicalStoreQueue` (:21 + ORB/liveness/fact rows); `LSQv2_StoreSetCL` (:17); `LSQv2_TestbenchInjection` (:56, :57, :59, :74); `reviews/response_2026-10-05-gate2-cflow-spec-reviews.md` (:52, :86); `reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md` (§8.1–§8.8 heading census); `reviews/review_2026-10-05-*` (C1-2 rows :115, :305); `superpowers/plans/2026-10-02-plan-set-lsq-v2.md` §5; `superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` §8; v1 `block_spec_cl/LSQ_Block_Spec.md` (heading census).

### Mechanical passes run over the Block file

1. **Link resolution** — every relative markdown link extracted and `test -e`'d: **38 unique targets, 0 dead** (16 ADR + 1 xiangshan + 14 LSQv2 siblings + 7 other block specs). Confirms the fixlog's L2 claim and §7 sweep (e).
2. **Heading census** — 36 headings; §0–§9 with §2.1–§2.6, §3.1–§3.7, §5.1–§5.3, §6.1/§6.2/§6.3/§6.4/§6.4a/§6.5/§6.6/§6.7. **§8 has no subsections.**
3. **§-reference census** — every `§N` token extracted; each resolved against this file's heading census or a named sibling's (LoadUnit, StoreUnit, LRQ, VSQ, PSQ, VectorLSQ, MergeBuffer all dumped). Unresolved: `§8.1`, `§8.2`, `§8.4`; ambiguous: `(§3.4)` at :349.
4. **Struck-mechanism residue sweep** — `row 6b`, `completion gate`, `st_data_ready_vec`, `numLsElem`, `vec_inactive`, `paddr2`, `memory_type2`, `NumLsElemW`, `lsqIdxStart`, `reqNum`, `StoreQueueMultiple`, `LqIdxW`, `bank map`. **All 13 clean** — every survivor is inside a `~~strike~~`, a SUPERSEDED/STRUCK/RETIRED/RE-SCOPED note, the §7 sweep list, or the §8 struck table.
5. **Term-coverage sweep** — `pair_vsq_ref`, `is_not_before`, `is_before`, `redirect_clean`, `st_addr_ready`, `barrier_processed`, `cflow-resident`, `raw-check-complete`, `elemIdxInsideVd`, `mb_index`, `bank_mapping` counted across all 15 specs, to separate "Block-undefined" from "set-undefined".
6. **memoryType predicate algebra** — §5.1's five codes re-derived against its four derived predicates (`isDeviceRegion = bit2`, `isMMIO = bit1`, `isPbmtNC = bit0 ∧ ¬bit1`, `isCacheable = ¬bit0 ∧ ¬bit1`) and §5.2's `classify()`: **consistent** — no unreachable code, no double classification, `isCacheable` true for `b000` only, and the PBMT-overrides-PMA precedence reproducible from the pseudocode.
7. **Parameter cross-check** — every parameter named in a §0/§1/§3/§4/§6/§7 row or prose site matched against a §2.1/§2.2/§2.3 declaration: **no undeclared parameter**.
8. **Width arithmetic** — `NsLsElemW = ceil(log2 16)+1 = 5` ✓; `ElemIdxW = 4` ✓; `BankAddrW = log2(64/16) = 2` ✓; `ReqTagW = IdxW(max(120,128))+2 = 9` ✓; `NumFUs_Mem = 3+2 = 5` ✓; `DTLBPorts 5 ≤ 3+2` ✓; `MaxFlowNum = 128/8 = 16` ✓; `PSQCredits = 64+ORB ≥ 16` ✓; `LRQSize 120 ≥ 16` ✓; `RAR 96 ≥ 2`, `RAW 56 ≥ 2` ✓; scaled config `LRQ 24 ≥ 16` ✓, `PSQ 16+ORB ≥ 16` ✓, `MB 8 ≥ 8` ✓.

### NOT covered

The internal correctness of the 14 siblings beyond the interface/term/naming seams the Block touches; `pymtl3/o3/lsq_v2/` code (does not exist yet — pre-implementation spec set); `DTLBProbeCL_SubBlock_Spec.md` (a v1 file the Block amends by addendum); ADR 0041/0042 internals; the two Gate-2 reviews' ~44 findings except where they became ADR §12/§13 rulings or were cited by the fixlogs.

---

## 1. Fidelity matrix

Verdicts: **F** = Faithful · **P** = Partial · **C** = Contradicts · **n/a** = not Block-scoped.

| # | ADR 0043 ruling | Block spec location(s) | Verdict | Note |
|---|---|---|---|---|
| §1-a | instruction → LMUL uops (decode) → flows (static) → cflows (runtime) | §0 :32–:34; §1 :82; header :24 | **F** | All four levels defined once, in the normative concept home. |
| §1-b | Vector-STA coalesces by **line membership**, not contiguity | §0 :33; §6.4a :457 | **F** | Verbatim. |
| §1-c | banks = VLENB always (16/32/64) | §0 :33; §2.1 :134 | **F** | |
| §1-d | PSQ entry buffer VLEN-sized, byte *n* hard-aligned to bank *n* | §0 :33; §2.1 :142 | **F** | `[g-5]` correctly flags the E3 beat-width gap. |
| §1-e | `bankaddr = log2(64/VLENB)`; line offset = `n + VLENB·bankaddr[n]` | §0 :33; §2.1 :140 | **F** | Formula identical in both places. |
| §1-f | **one dcache beat per cflow** | §0 :33 | **F** | |
| §1-g | bank conflict splits a new cflow; cflows/(uop,line) = max bank multiplicity; worst case = the flow count | §0 :33; §2.1 :135 | **F** | `cflow_count ≤ issued flows ≤ nsLsElem ≤ MaxFlowNum` chain stated. |
| §1-h | load-side symmetry (one translation + one beat per cflow; 64 B never crosses 4 K; reverse bank map scatter) | §0 :33; §6.4 :449 | **F** | Uses `bank_mapping` at :33 vs canonical `bank_map` — BLK-13. |
| §1-i | **B-6 fix**: `execute_vec_load`/`execute_vec_store` gain `base_vaddr`, `stride`, `idx_operand[≤VLEN]`, `vma_mask[VLEN]` beside `old_vd`; read by ReadOperand Phase A | §3.5(a) :307–:308; :312 | **F** | Field-for-field match, incl. `old_vd` on the load variant only. |
| §1-i′ | …the same ruling as reflected in the **frozen-surface** section | §3.1 note :220 | **C** | Names `execute_load`/`execute_store_addr` as the gainers. → **BLK-02 (H)** |
| §1-j | VectorLSQ never reads a register; no dispatch-time register value for addressing | :293; :312 | **F** | The retired `stride` payload field + range echo are recorded. |
| §1-k | replayed cflow re-translates from its **LRQ entry's stored resolved address**; operand group never re-read | :312 | **F** | |
| §2-a | free-list PSQ; dispatch reserves worst-case `nsLsElem`; STA releases `nsLsElem − psLsElem`; entries allocated at STA one per cflow | §0 :37–:39; I1 :58; §2.2 :154/:156; §6.4a :457 | **F** | |
| §2-b | each uop allocates ONE VSQ entry at dispatch, in order | I1 :58; §3.5(a) :297; §6.4a :456 | **F** | |
| §2-c | ORB sizing = the dispatch→STA window only, constant, independent of `PSQSize` | §2.2 :155 | **F** | Value TBD `[g-2]` — flagged, not invented. |
| §2-d | masked-off/skipped flows allocate nothing; Q-2(b) markers + born-`vec_inactive` deleted | I1 :58; §7 :481; §8 :541 | **F** | Both appear only in strike notes. |
| §2-e | `dest_vec_reg` rides the MB `alloc_slot` payload; `reg_offset` retired by construction | §0 :32 | **F** | |
| §2-f | STD pacing = `VStoreDataPorts` with a named Block §2 bound `VStdEntries` | §2.2 :159; §2.3 :180; §3.5(c) :316 | **F** | Named in Block §2 as the ADR requires. |
| §2-g | VectorLSQ uop table bounded by a Block §2 parameter; admission folded into the W1 echo | §2.2 :160; §3.5(a) :289 | **F** | |
| §2-h | record "frees at loop-end ∧ all-STA-acked" | §2.6 :204; §6.4a :457; §8 :552 | **C** (adjudicated) | Struck and replaced by C1-2 without citing ADR §2 or an amendment. → **BLK-19 (L)** |
| §2a-a | drain in **VSQ program order**; K = `DcacheWritePorts` beats in flight within one VSQ entry | §2.3 :174; §6.2 :431 | **F** | |
| §2a-b | a VSQ entry frees only when its whole link list is drained ∧ freed ∧ ORB-empty | §6.2 :432; §6.4a :460 | **F** | |
| §2a-c | `storesInFlight` counts **allocated cflow entries**, not reserved credits | §2.3 :174; §6.2 :431 | **F** | |
| §2a-d | I4 at uop granularity | I4 :61; §0 :53 | **F** | |
| §3 | slot order ≠ program order ⇒ **age matrix over VSQ ids**; each PSQ entry carries its VSQ id; entries linked; VSQ holds the link head | §0 :40; §6.4a :457 | **F** | Home correctly delegated to VSQ (M6). |
| §4-a | uniform key `{line PA, 64-bit byte-present bitmap}`; a cflow's bank map expands combinationally | §0 :33; §2.1 :141; §2.2 :154 | **F** | `BytePresentW` labelled as coined at Gate 2. |
| §4-b | coverage = requested ⊆ bitmap; single-entry youngest match; no merge; uncovered (incl. two cflows of one uop) ⇒ `C_SMF`, wake on promote-or-drain | §1 :103; §7 :482 | **F** | |
| §4-c | RAW at line granularity, one payload slot per cflow | §2.2 :151; §6.2 :428 | **F** | |
| §4-d | **intra-uop guard** at all three match sites: line ∧ bitmap ∧ **different VSQ uop** | I16 :73 | **F** | Three sites enumerated; "NOT a load self-skip" carried. |
| §5-a | ORB = smart PSQ extension; free-list + linked-list per thread with age order; oldest-best promotes; new issue may replace the youngest PSQ entry | §0 :46 | **F** | |
| §5-b | **full bidirectional swap incl. addr-ready evictions**; correctness rests on the visibility frontier | §0 :46; I18 :75; §6.4a :459 | **F** | |
| §5-c | **reader-guard**: a swap stalls while any reader is mid-flight | I18 :75 | **F** | All six ADR reader classes listed verbatim. |
| §5-d | free counter init = PSQ + ORB entries | §0 :39; §2.2 :156; §2.6 :202 | **F** | |
| §5-e | ORB entries never forward and never translate | §0 :46; §6.4a :459 | **F** | |
| §6-a | NSQ = vector-only parking on credit shortfall; STA/STD halves park together | §0 :47; §6.4a :456 | **F** | |
| §6-b | promotion in VSQ order when the counter covers the head uop's worst case | §0 :47; §6.4a :456 | **F** | |
| §6-c | scalar stores stall their separate scalar IQ; VLD-NSQ withdrawn | §0 :47; I12 :69 | **F** | |
| §6-d | dispatch's vector-store backpressure = VSQ full OR NSQ full | §0 :47 | **F** | |
| §6a-a | VLQ = per-uop ledger; per-flow ranges + whole-range marking retired | §2.2 :149; §0 :56; §4 :344 | **F** | |
| §6a-b | LRQ = the load's per-cflow structure; allocate at generation, free at completion out of order; replay reuses the entry with a cause code; RAR rides it | I12 :69; §2.2 :152; §4 :347 | **F** | |
| §6a-c | **LRQ-full stalls generation at the source**; no load NSQ, no load ORB; no-cycle argument | I12 :69; §6.4 :450 | **F** | The no-cycle justification is carried verbatim. |
| §6a-d | `LRQSize` independent (I12's LRQ==VLQ tie superseded) | §2.2 :152; §2.4 :188; §2.6 :206 | **F** | |
| §6a-e | scalar loads uniform: 1 flow = 1 cflow = 1 LRQ entry | I12 :69; §6.1 :421 | **F** | |
| §6a-f | load commit mirrors R1–R3; a failing/parked uop holds the entry open | §6.1 :423 | **F** | The M1 correction ("the port is not a free site") is applied. |
| §6a-g | MDP/ordering gates per-uop (`ss_dep`/`C_MA` with `block_ref`, `C_SO`, `C_ST`) | §6.4 :450; §1 :103 | **F** | |
| §6a-h | MergeBuffer unchanged in shape; exec-context rides the uop-level call | §0 :51; §4 :353 | **F** | |
| §7-a | PSQ keeps **one address per entry**; in-entry `paddr2`/`cross` dropped | §0 :52; §3.4 :265; §8 :541 | **F** | |
| §7-b | UnalignQueue serves **scalar cross-page stores only** | §0 :52; §1 :100; §3.4 :265 | **F** | |
| §7-c | **vector unaligned raises**; the s0 alignment check gains a vector term | §1 :82; :100; §0 :52; §4 :350; §7 :481 | **F** | Stated in five places incl. the test obligation. |
| §7-d | supersedes F-61 and F-62's `memory_type2` direction | §1 :82; §3.4 :265; §8 :541 | **F** | `[g-6]` correctly preserves F-62's surviving need. |
| §7a | `nsLsElem`/`psLsElem` naming; the E4a payload, admission checks and free-counter arithmetic switch | §0 :37–:38; §2.1 :138; §3.5(a) :274; §8 :541 | **F** | Sweep complete — `numLsElem` survives only in provenance notes. |
| §8-a | **D-1=B**: one ROB entry per vector instruction | §0 :34; header :24; §3.5(a) :298 | **F** | |
| §8-b | …so the per-uop key must be `(rob_idx, uopIdx)` | §0 :34; :24; :298; :310 | **C** | Four sites say `(rob_idx, uopIdx)`; §0 :41 says `(entry_id, uop_idx)` and calls itself "the ONE definition". → **BLK-01 (H)** |
| §8-c | **R1 head-early per-uop drain**, in uop order, freeing credits; the B-3 liveness mechanism | I4 :61; §6.2 :430; §6.4a :460 | **F** | |
| §8-d | **R2 drain-then-trap**, `vstart = uop_idx·(VLEN/EEW) + elem`, byte-exact Spike | §6.4a :460 | **F** | Formula transcribed exactly. |
| §8-e | **R3 post-vstart cancel**; uops fully below `vstart` are no-access no-ops | §6.4a :460; §3.5(b) :314 | **F** | |
| §8-f | **vstart three-case** semantics | §0 :54; §6.6 :468; §6.4 :452 | **F** | All three cases, incl. "assertable" and "latency architecturally invisible". |
| §8-g | squash is uop-granular (no ranges) | I1 :58; §0 :56; §6.6 :468; §9 :569 | **F** | In the CL-conventions table too. |
| §8-h | **STD routing**: uop-granular `vstd[uop]`; per-cflow `write_data` loop via the element→cflow map on the uop record / VSQ link head; ORB entries carry their own bytes | §3.5(c) :316; §6.4a :458 | **F** | |
| §8-i | **STD-before-STA** temp-stores in an ORB entry (data-only, no line) | §3.5(c) :316; §6.4a :458 | **F** | |
| §8-j | the "partial drain at head is unsound" claim is rejected | §6.2 :430 / §6.4a :460 | **F** | No residual "unsound" text in the file. |
| §9-a | vector stores DO get LFST entries, **CSR-gated** | §2.3 :182; §4 :354; §1 :82 | **F** | CSR name TBD `[g-9]` — correctly flagged. |
| §9-b | entries **per-uop**, never per-cflow (SSIT is PC-indexed; per-cflow would thrash the 64-entry LFST) | §2.3 :182 | **F** | The thrash rationale is carried. |
| §9-c | vector-load SSIT query/training stays at instruction PC; LFST is performance-only, backstopped by the per-cflow RAW query | §2.3 :182 | **F** | |
| §10-a | **VSQ-only barrier placeholders**; ADR 0041's PSQ-slot shape superseded | §6.5 :464; §6.2 :427; §3.1 :248; §4 :348; §8 :541 | **F** | The L8 fix verified: 0041 removed from the frozen list and marked NOT frozen. |
| §10-b | no PSQ slot, no free-list credit, never NSQ/ORB | §6.5 :464; §0 :55; §2.6 :196 | **F** | |
| §10-c | the **six companions** | §6.5 :464 | **P** | All six clauses present but renumbered (H1's no-op-pop folded into #4; rl/aq promoted to #6). → **BLK-16 (L)** |
| §10-d | **VSQ-id frontiers** published by the parent; `sq_snap` becomes a VSQ id; arithmetic is `is_not_before(frontier, sq_snap)` | §0 :44; I17 :74; §3.6 :324 | **F** on the ruling | The predicates are never defined and no home is named. → **BLK-15 (L)** |
| §10-e | `st_addr_ready` holds at `barrier ∧ ¬processed` | §6.5 :464 | **P** | §0 :44 qualifies the frontier "(with store bytes)", excluding the zero-byte placeholders companion (2) needs it to hold at. → **BLK-06 (M)** |
| §10-f | **AMO-DRAIN**, scope AMO+LR+SC; `aq_class` marked at dispatch from frozen `is_atomic`; `C_ST` holds the PA read until `drain_frontier ≥ sq_snap`; the SQ half is a real PSQ entry (one cflow) | §6.3 :436; §1 :82; :96 | **F** | |
| §10-g | at pass the forward window is provably empty (no self-skip field); the RMW hook fires exactly once | §6.3 :439–:442 | **F** | Both previously-unstated preconditions are now stated. |
| §10-h | NC/MMIO atomics **fault** (C-8); predicate `¬isCacheable(memory_type)`; load half → access-fault `FaultInfo`, store half → `write_addr(has_exception=True)` + no-op drain; LR/SC alike | §5.3 :405; I11 :68; §6.3 :444; header :23 | **F** | Full predicate + both halves + the LR/SC scope. |
| §10-i | **retention package**: XS blanket NoSpec+BlockBack rejected with its cost recorded; per-instruction aq/rl marks + placeholders kept; ROB-head aq-disable timing kept with the delta recorded | §6.5 :464 | **F** | G-5 and G-6 both recorded with costs. |
| §10-j | a placeholder VSQ entry carries the anchor's `rob_idx`; an aq-load anchor **shares** the load's `rob_idx` | §6.5 :464 | **F** | The `nonSpecInstReady` rationale carried. |
| §10-k | the **squash fan-out gains LoadUnit/StoreUnit rows** (rsv clear via the rob_idx boundary; redirect-register publisher named) | §6.5 :464 | **P** | Content complete but stated in §6.5, not §6.6 (Squash/redirect). → **BLK-17 (L)** |
| §10-l | C-6 (SC verdict = `valid ∧ same-line ∧ LR-older`) and C-7 (`sc_eval` armed-intent, polled under `sc_rec.valid ∧ addrValid`) | §0 :36; §6.3 :444; §7 :482 | **F** | |
| §10-m | **C-2**: `amo_old_value(sq_phys_idx, data, size)` at the completing `is_amo_half` cflow's final completion; same discipline as `set_reservation`; `amo_rec[sq_phys_idx] = {rs2, amo_op, size, old, fired}`; then ONE `write_data` with `f(old, rs2)` | §3.6 :322; §6.3 :444; §7 :482 | **F** | Signature exact; all five `amo_rec` fields listed. |
| §10-n | C-2 **pair transport** via the Q-5′ dispatch-latched pending table keyed by `lq_idx`; dispatch allocates the SQ half **first** | §3.6 :322; §6.3 :438 | **F** | The "SQ half first" ordering R1's proof depends on is stated at both sites. |
| §10-o | **C-3**: STD accept for `is_atomic` does NOT call PSQ `write_data`; the double-write assert holds by construction | §6.3 :444 | **F** | |
| §10-p | **C-4** retired by R1 (an AMO's VSQ entry retires only when executed) | §6.3 :444; §0 :53 | **F** | |
| §10-q | **C-9** misaligned AMO/SC raises `addr_misaligned` — no fragment split, no second translate | §6.3 :444; §7 :482 | **F** | |
| §10-r | **C-10**: `translate_req`'s `is_load` becomes 3-valued (`ld`/`st`/`atom_w`); owned by the DTLBProbeCL E2 addendum | §3.1 :237; §3.3 :261; §5.3 :401; §6.1 :420; §6.2 :428; §6.3 :444; §8 :514 | **F** | All three values used at their call sites; ownership correctly delegated. |
| §11-a | **TLBI stale-on-entry + epoch**: stale on LRQ / PSQ+ORB; both frontiers hold; per-entry re-translation; epoch-stamped responses; the parked-pass problem dissolves | §6.7 :472; §3.3 :261; §3.1 :216; I3 :60 | **F** | "no unhoused pipeline passes exist" carried verbatim. |
| §11-b | `tlbi_sync_comp` = zero stale entries across the **three** structures | §3.1 :243; §6.7 :472 | **F** | LRQ/PSQ/ORB named at both sites. |
| §11-c | **violation register: class-pending bits** — one payload register + RAW/RAR bits; detectors never drop their own detections; same-class retry dropped only when covered (RAW always; RAR vs an older-or-equal anchor); StoreSet trains per payload; ADR 0003's port untouched | §3.6 :326; §3.2 :257 | **F** | All four sub-clauses present. |
| §11-d | **addressed CBOs are real PSQ entries** (cbo.zero = a zero-byte cflow; clean/flush/inval = whole-line bitmap, no data; drain issues the action); a FENCE and a CBO are never the same VSQ entry; addressless ops stay VSQ-only | §3.1 :252; §6.2 :427; §1 :97; §8 :541 | **F** | SG-7's dissolution recorded. |
| §11-e | **scalar misaligned**: in-line = one bank-mapped entry; line-crossing = one entry + second PA in the UnalignQueue, drain issues both sides in order; loads symmetric; engages ⟺ line crossing | §0 :52; §3.4 :265; §7 :482 | **F** | The ⟺ condition stated. |
| §11-f | **store admission** = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` at the admission edge; the free list can never go negative | I1 :58; §2.6 :202; §3.5(a) :297; §6.4a :456; §0 :38 | **P** | Conjunction + never-negative both stated, but the reserve's fire condition on the NSQ-park branch is contradictory. → **BLK-04 (M)** |
| §11-g | **cflow translate Nack: entry-driven retry** — the mark stays in the PSQ/ORB entry (same machinery as TLBI stale) and drives its own re-translation; the entry is the retry producer | §6.4a :457; §7 :482 | **F** (mechanism) | The record-free half of the same ADR sentence is the C1-2 substitution (§2-h). |
| §11-h | **`fu_early_complete`: entry-deduped compensation** (`early_fired`, fired at final completion or kill, replays don't re-early, NC cflows never probe) | §7 :482 | **P** | Named only in the §7 census; no Block mechanism site and §4 row 8 does not list it although LRQ §3.7 owns it. → folded into **BLK-14 (L)** |
| §11-i | **credit-metered sizing**: `PSQCredits ≥ MaxFlowNum`; `LRQ ≥ MaxFlowNum`; `MB ≥ 8`; **no instruction-level PSQ constraint**; RAR/RAW throughput knobs (occupancy ≤ `LRQSize`), hard rule ≥ 2 | §2.6 :196–:200 | **F** | The per-uop reading is pinned and the `uopNum × MaxFlowNum` product shown never resident. SG-8 closure recorded. |
| §11-j | XS sizes at VLEN=128 parity; VLEN-tiered above | §2 :109; header :21; §2.2 :145; :162 | **F** | `[g-4]` correctly flags principle-not-values. |
| §11-k | **publication table**: `rob_head` and `tlb_walk_done` join; `mb_free_count` joins the admission conjunction; **`st_data_ready_vec` is RETIRED** | §3.6 :324; §3.5(a) :297; §6.4 :448; §8 :541 | **F** | All four Q38 clauses, incl. the retirement reason (Q21's per-uop gate). |
| §11-l | **exec-context ratified**: `vec_exec_context(tid, mb_index, vma_mask, old_vd)` fired with `execute_vec_load`; the MB slot gains mask/has_mask; completion counts `[vstart, min(vl,vl_eff)) ∩ mask` | §3.6 :323; §3.5(b) :314; §0 :35; §6.4 :449/:451 | **F** | Signature exact; `vl_eff` defined in §0 with an explicit home note. |
| §11-m | **per-uop `create_vec_load`** (Q40): uop k's fires when uop k's bitmap fills; the scoreboard ready-bit is per-uop-destination; vstart-resume uops re-issue no-access | §0 :51; §3.1 :242; §3.5(b) :314; §6.4 :451 | **F** | All three Q40 clauses. |
| §12 R1 | `sq_snap` = the VSQ frontier at the **instruction's** dispatch position, taken **before** its own halves reserve; consequences (a)–(d); `pair_vsq_ref`/I16 stays as the general rule. **Apply: Block §3.5(a)/§6.3** | §0 :43; §6.3 :438–:442; §3.6 :322; I17 :74; I19 :76; §7 :484; §8 :523/:553 | **P** | The ruling + all four consequences + the labelled proof are correct. But the ADR's apply-list names **Block §3.5(a)**, which never mentions `sq_snap`; :293 retired the range echo without replacing it, and no Block-declared port carries `sq_snap`. → **BLK-03 (M)** |
| §12 R2 | the PSQ owns `free_credits`; the parent's `state_psq_credits` FF is **DELETED**; the parent **reads** it combinationally; **all mutators PSQ-side** (parent W1 `reserve_credits(−nsLsElem)`, STA release `+nsLsElem − psLsElem`, drain `+1`/entry, the cancel increment via the parent's PSQ squash-fan-out row) | §0 :39; §2.2 :156; §2.6 :202; §6.4a :457; §7 :485/:498b; §8 :524/:550 | **F** | **All four mutators named with exact signs**, the deleted FF named, the combinational read stated, a single-storage-site sweep assert added. The strongest-translated ruling in the file. |
| §12 R3 | LRQ allocates at **GENERATION**; the s3 `enqueue` is the replay re-enqueue only; the hard raise moves to generation; the multi-generator race closes as `free_count ≥ k`, k ≤ `LoadPorts`, atomic combined prealloc | I12 :69; §2.2 :152; §4 :347; §6.1 :421; §6.4 :450; §7 :486; §8 :525 | **F** | The `free_count ≥ k` / `k ≤ LoadPorts` / atomic-prealloc detail is in §7's R3 obligation. |
| §12 R4 | **RETIRE** (`set_can_wb`, retire pointer, feeds `stores_to_wb`/fence.i, stays `allocated`) vs **FREE/DEALLOC** (drained ∧ freed ∧ ORB-empty; clears `allocated`, advances the dealloc pointer = `state_deq_ptr`, feeds `vsq_free` + the drain frontier); slot + age key held enqueue→fully-drained ⇒ no aliasing; VSQ 128 vs PSQ 64 = 2× headroom | §0 :53; §3.1 :250; §6.2 :430–:432; §6.4a :460; §7 :487; §8 :526/:551 | **F** | Both events and both pointers named, the no-aliasing argument stated, §6.2 restructured 5→6 steps. The 2× headroom is implicit in §2.2. |
| §13 R5-a | the load's RAW **registration AND release** key on the visibility condition — an older store neither (PSQ-resident ∧ RAW-check-complete) nor drained — per-entry or as the published frontier (equivalent) | §0 :44; I18 :75; §3.6 :325; §6.1 :422; §6.4 :450; §4 :346/:347/:350; §8 :534 | **F** | Both edges keyed; the per-entry/frontier equivalence stated. |
| §13 R5-b | the condition **subsumes addr-ready** (an addr-unknown store has no PSQ entry — allocation is at STA — like an ORB-resident one) | §0 :44; I18 :75; §3.6 :325 | **F** | The "allocation is at STA" premise is carried, which is what makes the subsumption valid. |
| §13 R5-c | the store's RAW check fires **when the store enters the PSQ** (STA s1; promotion for ORB-routed) | §6.2 :428; §6.4a :457/:459; §8 :535 | **F** | Correctly marked cross-ref only (StoreUnit §1.2/§3.2, PSQ §3.6 own it). |
| §13 R1-AMD | a store **retires only when executed ∧ cflows PSQ-resident ∧ RAW check complete**; an ORB-resident store holds the ROB head; a younger load is held **by program order** ⇒ **no separate load retire-gate**; the check-complete conjunct covers P0–P3 | §0 :53 + new :45 row; I4 :61; §2.6 :203; §3.1 :250; §6.2 :430; §6.4a :460; §7 :492; §8 :536 | **F** | All three conjuncts, the P0–P3 rationale, the no-separate-load-gate consequence and the accepted cost. A dedicated §0 row was added. |
| §13 R5-d | the **row-6b park is REPLACED** (no in-place s2 re-query; the park stays for the D-Cache wait); a violation is repaired by the RAW nuke + replay from the LRQ entry's stored VA | I18 :75; §6.1 :422; §6.4 :450; §7 :491; §8 :537/:541/:554 | **F** | Residue sweep: **zero** live "row 6b"/"completion gate" text; all six occurrences are strike/re-scope notes. The D-Cache-wait park is explicitly preserved. |
| §13 R5-e | **accepted cost recorded**: the ORB's ROB-freeing benefit is reduced, bounded by PSQ drain progress | §0 :45; I18 :75; §8 :536 | **F** | Recorded as a deliberate trade, per the ruling. |
| §13 Liveness | (1) ORB cflows cannot drain — **no D-Cache interface**, `dcache_store_pa_req` for PSQ-resident only, promotion is the only path; (2) promote-oldest/evict-youngest ⇒ the drain frontier always advances ⇒ monotone; (3) **the starter is guaranteed because the PSQ fills before the ORB overflows (credits admit up to `PSQSize` before any park)** | I18 :75; §6.4a :459; §7 :491; §8 :538 | **P** | (1) and (2) fully stated incl. the PSQ §3.5 home and a §7 assert. **(3) — the induction's base case — appears nowhere in the Block, and a set-wide grep finds it in none of the 15 specs.** → **BLK-05 (M)** |
| §13 R6 | `vecMode = SEGMENT ∧ nf = 0` is a **hard raise** (VectorLSQ §3.1 #1); `nf = 0` is the normal non-segment flag; segment-ness derives from `nf ≠ 0` | §7 :493; §8 :539 | **F** | Home correctly delegated (VectorLSQ §3.1 #1 verified present). §3.5(a)'s own `nf` comment omits it → **BLK-18 (L)**. |
| Conseq-a | naming sweep `numLsElem` → `nsLsElem` + `psLsElem` | §0 :37–:38; §2.1 :138; §8 :541 | **F** | Residue sweep clean. |
| Conseq-b | the Q-8 ±10% window must be **re-baselined** (multi-beat drain, NSQ park latency, ORB swap churn) | §7 :496 | **F** | All three causes + "the 2026-08-31 StoreSet numbers are not inherited". |
| Conseq-c | B-13 closes by construction; A-2 closes; F-61/F-62 superseded; Q-2(b) + born-`vec_inactive` superseded; SG-5/SG-7/SG-8 close | §0 :56/:58; §2.6 :196; §3.1 :252; §6.5 :464; §8 :541 | **F** | Every closure recorded at its mechanism site, not only in §8. |
| Conseq-d | `vstart` becomes first-class architectural state on **both** sides | §0 :54; §6.1 :423; §6.4a :460 | **F** | The load mirror is stated ("the load's R2 analog"). |
| Conseq-e | Gate-0 note: ADR 0043 lands before the twelve unapplied §8 edits | not restated | **n/a** | Plan-set bookkeeping, not a Block obligation. The related unqualified `§8.x` refs are → **BLK-10 (L)**. |
| Rejected | D-1=A; strict global FIFO drain; two-rule forwarding CAM; ORB as credit slack only; bounded swap; vector misaligned via UnalignQueue/F-61; VLD-NSQ; whole-instruction-only load commit; PSQ-slot placeholders; PSQ-position frontiers; AMO-only drain gate; XS blanket NoSpec+BlockBack; within-bundle admission subtraction; IQ re-issue for Nacks | §6.5 :464; I12 :69; §2.6 :196; §8 :541 | **F** | Every rejection with a live "do not re-introduce" obligation is in §8's list. |

**Matrix totals: 78 rows — F 70 · P 6 · C 2 · M 0 · n/a 1.** (The two **C** rows are BLK-01 and BLK-02 seen from the ADR side; the six **P** rows are BLK-03/04/05/06/16/17 plus the §11-h nit folded into BLK-14.)

---

## 2. Findings

### H — correctness / coherence

---

#### BLK-01 · **H** · `LSQv2_Block_Spec.md` §0 (`uop_id` row vs `Uop` row), §3.5(a) #3 + note, header · lines 41, 34, 298, 310, 24 · ADR 0043 §8 (D-1=B) + the §12 R1/R4 vocabulary

**Quote (line 41 — §0's `uop_id` row, self-declared the single definition):**
> `| uop_id | **The per-uop identity symbol** (the ONE definition; vstd/uops[] and every per-uop record key on it — H5). **uop_id := (entry_id, uop_idx)** — the uop's own queue entry id plus its uopIdx within the instruction. Concretely: store side (vsq_id, uop_idx); load side (lq_idx, uop_idx).`

**Quote (line 34 — §0's `Uop` row, the *same* section, seven rows earlier):**
> `All uops of one instruction **share ONE ROB entry** (D-1=B, XS parity — ADR 0043 §8), so **the uop identity is (rob_idx, uopIdx) — rob_idx alone is NOT unique** (H4/C1-1); every per-uop record is keyed on uop_id (§0 uop_id row).`

**What is wrong.** The single normative concept table defines the uop identity **two incompatible ways, seven rows apart**, and one of the two explicitly claims to be "the ONE definition":

| Form | Sites in this file |
|---|---|
| `(rob_idx, uopIdx)` | header :24 ("`a per-uop key must be (rob_idx, uopIdx) = uop_id`"), §0 `Uop` :34, §3.5(a) #3 :298 ("the per-uop identity is `(rob_idx, uopIdx)` — the `uop_id` of §0"), §3.5(a) :310 ("Together with `rob_idx`, `uop_idx` forms the `uop_id` of §0") |
| `(entry_id, uop_idx)` | §0 `uop_id` :41, §4 row 13 :352, §6.4 step 3 :450, §6.4a step 3 :458, §8 struck table :548 |

These are **different key spaces**, not two spellings of one key. `rob_idx` names the *instruction* (D-1=B); `entry_id` is the uop's own VSQ/VLQ slot. Under D-1=B a `vsq_id` is already uop-unique, so `(vsq_id, uop_idx)` is redundant-but-valid, whereas `(rob_idx, uopIdx)` requires a `rob_idx → entry_id` resolution that the record does not carry (VectorLSQ §2 :70 keeps `rob_idx` "for flush/debug only"). Records keyed one way cannot be joined with records keyed the other.

This is not cosmetic duplication. :298 enumerates the records that key on it — "the VectorLSQ uop record, `vstd[]`, the `sta_acked`/`std_trigger_delivered` flags, `elem_to_cflow`, and the MergeBuffer's completion arbitration (oldest-`rob_idx`-first, tie-broken by ascending `uopIdx`) all key on `uop_id`" — and :528 declares **"this spec is the vocabulary authority for those edits — the `uop_id`, `sq_phys_idx`, `PSQCredits` and retire/free spellings above are the ones they must adopt."** The vocabulary authority contradicts itself on the first of the four spellings it is authoritative for.

**Provenance.** `fixlog_2026-10-05-gateABC-block.md` introduced **both** forms in the same pass — its H4/C1-1 row says "§0 `Uop` row: … **the uop identity is `(rob_idx, uopIdx)`**", its H5 row says "**One definition: `uop_id := (entry_id, uop_idx)`**" — and its Flag #1 records the choice as unresolved: *"If the architect prefers the literal `(rob_idx, uop_idx)` on the load side, that is a one-line change in §0 + §3.5(a) #3 — flagged for confirmation."* The confirmation was never folded into the text; the flag lives only in the fixlog, so nothing in the spec tells a reader which form governs.

**Sibling alignment (grep-verified).** `VectorLSQ` :28/:70/:97/:166/:183, `VirtualStoreQueue` :77 ("**The pair `(vsq_id, uop_idx)` IS `uop_id`** (Block §0's one definition — H5)"), `StoreUnit` :54/:96/:159/:224/:249 all use the `entry_id` form. `MergeBuffer` :95/:155/:174 uses `(rob_idx, uop_idx)` for completion *arbitration ordering*. So the set is split along exactly the line the Block was supposed to close, and VSQ cites "Block §0's one definition" for a form Block §0 also contradicts.

**Suggested fix.** Adopt `(entry_id, uop_idx)` (what §0's "ONE definition" row, §4, §6.4, §6.4a, §8 and four siblings already use) and rewrite :24/:34/:298/:310 to distinguish the two roles explicitly: the *addressing* pair on the execute ports is `(rob_idx, uop_idx)`, the *record key* is `uop_id := (entry_id, uop_idx)`, resolved via the VSQ/VLQ `*_id_of(rob_idx, uop_idx)` lookup.

---

#### BLK-02 · **H** · §3.1 "Frozen-vs-extended" note · line 220 · ADR 0043 §1 (the B-6 fix) + §3's own frozen-interface contract

**Quote:**
> `> **Frozen-vs-extended (B-6/M18/M10).** The v1 argument list of each port below is **retained verbatim** … The two vector-relevant execute ports additionally carry the **v2 extension fields** on the vector variant — execute_load/execute_store_addr gain the address-operand set (base_vaddr, stride, idx_operand, vma_mask; Q-2/B-6), the per-uop selector uop_idx (M18), and barrier for the STA payload (M10).`

**What is wrong.** This note names the **wrong ports** for the ADR's B-6 operand set and thereby declares a change to two *frozen v1* ports.

1. **Contradicts ADR 0043 §1**, which names the gainers explicitly: "`execute_vec_load`/`execute_vec_store` gain `base_vaddr`, `stride` (signed, STRIDED), `idx_operand[≤VLEN bits]` (INDEXED, one register slice), and `vma_mask[VLEN bits]` beside `old_vd`". The Block's own §3.5(a) port table (:307–:308) declares exactly those two ports with exactly those fields — so :220 contradicts the ADR *and* the same spec's normative declaration 87 lines later.
2. **Contradicts §3.1's own table.** Rows :226/:227 read `execute_load (lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)` and `execute_store_addr (sq_idx, vaddr, tid, squashed, cluster_id, iq_local_id)` — no `base_vaddr`, `stride`, `idx_operand`, `vma_mask`, `uop_idx` or `barrier`. The note says these ports "gain" six fields the port table does not show.
3. **Contradicts :253 in the same section:** "**Vector execute ports:** not v1-frozen — the canonical signatures are §3.5(a) (E4a)." If the vector ports are separate and not v1-frozen, `execute_load`/`execute_store_addr` did not gain the operand set.
4. **Contradicts the section's own contract.** :13 states the block keeps "the v1 **external interface frozen** except for the approved extensions E1–E4 (§3.2–§3.5)", and §3.1's title is "Frozen v1 ports (v1 arguments unchanged …)". A note asserting that two frozen ports gained five vector address operands plus `uop_idx` plus `barrier` is precisely the silently-changed frozen port this review is asked to catch.
5. **Drops `old_vd`** from the enumerated set (the ADR includes it; :307 has it on `execute_vec_load`) and **adds `barrier`** to the STA payload, which :227 does not carry (`barrier` lives on `insert_store` :225 and on StoreUnit §1.1's `flags{…, barrier}`).
6. **Adds `uop_idx` to the scalar ports.** A scalar access is one uop (:82), so `uop_idx` on `execute_load`/`execute_store_addr` is meaningless; :307–:308 correctly put it only on the vector variants.

An implementer who reads §3.1 — the section that defines the frozen contract and the cutover-compatibility promise — instead of §3.5(a) would extend the two frozen scalar ports rather than build the two new vector ports, breaking the "v1 callers keep working" guarantee that :220 itself invokes.

**Suggested fix.** Rewrite :220 to name `execute_vec_load`/`execute_vec_store` (§3.5(a), E4a) as the carriers of `base_vaddr`/`stride`/`idx_operand`/`vma_mask`/`old_vd`/`uop_idx`, state that `barrier` rides `insert_store` + StoreUnit's STA `flags`, and state that no frozen v1 argument list changed.

---

### M — incomplete translation / ADR-silent gaps that block implementation

---

#### BLK-03 · **M** · §3.1 port table, §3.5(a), §3.6 · lines 226, 293, 322 · ADR 0043 §12 R1 ("Apply: Block §3.5(a)/§6.3") + §10 (VSQ-id frontiers)

**Quote (line 226 — the only Block-declared `execute_load` shape):**
> `| execute_load | in | CalleeIfcCL | (lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id) | LoadPorts/cycle |`

**Quote (line 293 — §3.5(a), the section ADR §12 R1 names as an apply site):**
> `The former stride payload field and the lsqIdxStart/lsqIdxEnd range echo are retired — dispatch carries only what the per-uop reservation needs.`

**What is wrong.** `sq_snap` is load-bearing for **every** load in this spec — I17 (:74) makes it the operand of all `C_ST`/`C_SMF`/`C_MA`/AMO-DRAIN arithmetic and I18 (:75) makes it the RAW registration/release key ("register while `is_before(visibility_frontier, sq_snap)`, release at `is_not_before`"). Yet:

- **No port in §3.1's table carries it.** `grep -n sq_snap` over the file returns :43, :74, :75, :76, :82, :322, :325, :432, :436, :438–:442, :482, :484, :487, :523, :553 — **all prose/proof/test sites, zero interface rows.**
- **§3.5(a)** — the section ADR §12 R1 explicitly names as an apply site — retired the dispatch-time range echo (:293) without stating what replaced it, and never mentions `sq_snap`.
- **§3.6's only mention (:322) is inside the AMO Q-5′ bullet:** "dispatch allocates the SQ half first and stamps its position into the LQ half's pending record, together with the instruction's pre-own-reserve `sq_snap`". That transport is AMO-pair-only (a `lq_idx`-keyed table read by the `is_amo_half` cflow) and cannot serve an ordinary load's RAW registration.

The owner spec has it: `LoadUnit` §1.1 declares `execute_load (tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{valid, sq_idx, strict}, cluster_id, iq_local_id)`. So the Block's "folded interface contract" is *less* complete than the sub-block it declares itself to outrank (§3 :214 — "Authority order: plan-set R9 > spec-set S3 > **this §2/§3/§5** > sub-block specs"), while §3.1 :220 simultaneously defers ("Exact per-port shapes: LoadUnit §1.1 / StoreUnit §1.1"). Both cannot hold. Field-level divergences, none reconciled:

| Field | Block §3.1 :226/:227 | LoadUnit / StoreUnit §1.1 |
|---|---|---|
| `sq_snap` | absent | present (every load) — the I17/I18/R1 key |
| `ss_dep{valid, sq_idx, strict}` | absent | present — ADR §6a's per-uop MDP gate input |
| `aq_class` | absent | present — ADR §10's AMO-DRAIN mark |
| `is_amo_half`, `is_lr` | absent | present — C-2's fire condition |
| `rob_idx`, `sre_id`, `pc`, `size` | absent | present (`sre_id` is I13's anchor-law carrier) |
| `predicated` | **present** | absent |
| address operand | `vaddr` | `vaddr_operands` |
| store flags | absent | `flags{is_sc, is_atomic, is_release, is_cbo, cbo_class, barrier}` |
| `ssid` | absent | present (StoreSet) |

**Suggested fix.** Either widen §3.1's signature column to the v2 payload (naming `sq_snap`, `ss_dep`, `aq_class`, `is_amo_half`, `sre_id`) and delete the :220 deferral, or state that §3.1's column is the *v1 frozen prefix only* with the authoritative v2 payload in the owner spec's §1.1 — and in either case add `sq_snap`'s general (non-AMO) transport to §3.5(a), as R1's apply-list requires.

---

#### BLK-04 · **M** · §3.5(a) #2, §6.4a step 1, §2.6, §0 `PSQCredits` · lines 297, 456, 202, 39 · ADR 0043 §11 (store admission: credit edge + NSQ slack)

**Quote (line 456 — §6.4a step 1):**
> `1. Dispatch: insert_store with VecLSQUop → ONE VSQ entry (in order) + nsLsElem PSQCredits **taken at the admission edge** (I1: VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)); on credit shortfall the uop's STA/STD halves park in the NSQ (vector-only) …`

**What is wrong.** The credit-reservation fire condition is self-contradictory on the NSQ branch. The same sentence (a) takes `nsLsElem` credits at the admission edge and (b) admits via a disjunct whose second arm is true **exactly when `credits < nsLsElem`**. Taken literally, a uop admitted through the `NSQ-slot-free` arm decrements `free_credits` by more than is available — driving the counter negative, which §0 :38 forbids ("`psLsElem ≤ nsLsElem` by construction (**the free list can never go negative**)") and ADR §11 forbids identically ("the free list can never go negative").

The same defect appears at :297 ("a store uop additionally takes `nsLsElem` PSQCredits **at the admission edge** (§2.6 credit rule, I1)") and :202 ("every mutator is PSQ-side (parent W1 `reserve_credits(−nsLsElem)` **at the admission edge** …)"). §0's `PSQCredits` row (:39) enumerates the mutators as "decremented `nsLsElem` at the admission edge; incremented by the STA-time release and by drain frees" — with **no park/promote event at all**, so the concept table is silent on the branch too. §7 :485 does list "credit conservation across admission → STA release → drain frees → squash cancel → **NSQ park/promote**", implying such an event exists, but no §0/§2/§3/§6 statement says the reserve is *deferred* on the park branch.

The sub-block resolves it — `LSQParentCL` §3.6 #2: "credits taken at the **promotion** edge — the admission edge of the promoted uop, through the PSQ `reserve_credits` call" — but the Block outranks the parent by its own §3 authority order, so the less precise statement governs.

**Suggested fix.** Add to §6.4a step 1, §3.5(a) #2 and §2.6 that on the `NSQ-slot-free` arm **no credit is taken at dispatch** — the `reserve_credits(−nsLsElem)` call moves to the NSQ promotion edge (parent §3.6 #2), which is the promoted uop's admission edge — and add "NSQ promotion" to §0 :39's mutator list.

---

#### BLK-05 · **M** · §0 I18 · line 75 · ADR 0043 §13 liveness invariant, clause (3)

**Quote (line 75 — I18's liveness sentence):**
> `**The ORB-no-drain liveness invariant keeps the amended gate satisfiable:** the ORB has **no D-Cache interface** (the drain engine issues dcache_store_pa_req for PSQ-resident entries only — PSQ §3.5), so an ORB-resident cflow reaches memory **only by promotion**; the ORB's **promote-oldest / evict-youngest** policy keeps the PSQ holding the **oldest** in-flight cflows ⇒ the drain frontier always advances ⇒ **monotone, no deadlock**.`

**What is wrong.** ADR §13's liveness invariant has **three** clauses; the Block states two. The missing third is the induction's base case:

> ADR §13: "**The starter is guaranteed because the PSQ fills before the ORB overflows (credits admit up to `PSQSize` before any park).** This converts §13's 'reduced ORB benefit' from a risk into a **bounded, provable** cost."

Without it the argument as written is an induction step with no base case: "promote-oldest/evict-youngest keeps the PSQ holding the oldest" presupposes the PSQ is non-empty, which is exactly what the starter clause establishes. The ADR calls the result "**bounded, provable**"; the Block asserts "**monotone, no deadlock**" without the premise that makes it provable.

This matters because the invariant is the **sole** justification for the R1 amendment's satisfiability — I18 itself says the amendment holds younger loads by program order and that an ORB-resident store "holds the ROB head until it promotes". If the starter is not guaranteed, an ORB-resident oldest store can hold the ROB head indefinitely, which is the deadlock the amendment was ruled to avoid.

A set-wide grep for the clause (`'before any park'`, `'PSQSize before'`, `'overflows'`) returns **zero** hits in all 15 `LSQv2_*` specs (control: `grep -c 'ORB'` on the PSQ spec = 51, so the mechanism home was readable and searched). PSQ §0 :21 carries clauses (1) and (2) only, in the same truncated form.

**Suggested fix.** Append the ADR's starter clause to I18 (:75) and to PSQ §0's liveness bullet: the base case holds because credits admit up to `PSQSize` before any park, so the PSQ fills before the ORB can overflow and the oldest in-flight cflow is PSQ-resident from the outset.

---

#### BLK-06 · **M** · §0 `VSQ-id frontiers` row vs §6.5 companion (2) · lines 44, 464 · ADR 0043 §10 (six companions, #2)

**Quote (line 44 — the §0 definition):**
> `… st_addr_ready = the oldest VSQ entry **(with store bytes)** not yet fully address-visible; drain = the oldest not fully drained (link list empty ∧ ORB-empty); …`

**Quote (line 464 — §6.5, companion 2 of the ADR's six):**
> `(2) the addr-ready frontier holds at barrier ∧ ¬processed;`

**What is wrong.** §0 restricts `st_addr_ready` to VSQ entries **with store bytes**; §6.5 companion (2) — transcribed from ADR §10 — requires the *same* frontier to hold at a **VSQ-only barrier placeholder**, which by ADR §10 has "no PSQ slot, no free-list credit" (:464, and §6.2 step 1 :427) and therefore no store bytes at all. The two cannot both be true: under §0's qualifier a placeholder is not a candidate, so the frontier skips it and companion (2) never fires; under companion (2) the qualifier is wrong.

The consequence is not merely definitional. ADR §10's stated rationale for the companion is that "a zero-cflow entry would otherwise be **vacuously passed**" — and "(with store bytes)" *is* the vacuous-pass condition the companion exists to prevent, so §0 restates the failure mode as the definition. The qualifier also silently excludes **addressless** ops, which ADR §11 rules "stay VSQ-only" (:252 records this correctly), so it is unclear whether it was meant for addressless CBOs or is simply stale.

`drain` in the same row is unqualified and its placeholder behaviour is handled separately (§6.5 companion (4): "a processed barrier retires with its `rob_idx` — no pop exists"), and `visibility`'s barrier clause is stated in I18 (:75) — so `st_addr_ready` is the **only** one of the three frontiers whose §0 definition excludes placeholders while a §6.5 companion requires it to hold at them.

**Suggested fix.** Delete "(with store bytes)" from :44 and add "including a VSQ-only placeholder, which holds the frontier at `barrier ∧ ¬processed` (§6.5 companion 2)".

---

#### BLK-07 · **M** · §2.1 `uopNum` / `uopNum_max`, §2.2, §2.6 · lines 136, 137, 159, 160, 198 · ADR 0043 §11 (credit-metered sizing) + §2 (B-9/B-10) + Block I2

**Quote (line 136 — the formula row):**
> `| uopNum | max(1, LMUL×EEW/SEW, LMUL) × (nf+1) for segments, widening (WVV/WVW/VVW/VWREDU/VWREDO) LMUL×2 | **Uops per vector instruction** … Sizes VStdEntries/VecUopEntries and the MergeBufferSize floor (§2.2/§2.6). |`

**Quote (line 137 — the ceiling row):**
> `| uopNum_max | 8 | The uopNum **ceiling** (UopNumDecoder's largest one-hot value); parity default of VStdEntries/VecUopEntries and the MergeBufferSize ≥ 8 floor (§2.6). |`

**What is wrong.** The formula row and the ceiling row are inconsistent as written, and three §2 parameters are sized off the ceiling. With `nf` declared "0..7" (:277), `(nf+1)` reaches 8 and `LMUL` reaches 8, so :136's formula yields up to **64** uops per instruction while :137 asserts the ceiling is **8**. §2.6 :198 then makes `MergeBufferSize ≥ uopNum_max` a machine-checkable constraint, and §2.2 :159/:160 default `VStdEntries` and `VecUopEntries` to `8 (= uopNum_max at parity)`. If decode can emit more than 8 uops per instruction, the sizing basis for all three is wrong — as the fixlog itself concludes (`fixlog_2026-10-05-gateABC-block.md`, "New inconsistencies" bullet 4): *"the transcribed formula … can exceed 8 for segment/widening combinations at high LMUL … **the LSQ sizes against the ceiling, so if decode can exceed 8 the sizing basis is wrong.** Worth a ruling."*

The reconciliation is a real RVV legality constraint — a segmented access requires `LMUL × (nf+1) ≤ 8`, so `uopNum ≤ 8` always — but **the spec never states it**. §3.5(a) #4 (:299) gives only "`vstart ≤ vl`, `vl ≤ LMUL × VLEN/SEW`", and :136's parenthetical "(which emits only `{1,2,4,8}`)" describes XS's *decoder output*, not a constraint on the formula. This also violates the Block's own **I2** (:59): "every flow-count/width constant is a formula over §2 parameters; **no spec or code contains a bare numeric capacity**" — `uopNum_max = 8` is a bare literal whose claimed derivation from :136 does not hold.

Note the fixlog explicitly chose **not** to flag this in the spec body ("flagged here rather than in the spec body"), unlike the ten `[g-1]`…`[g-10]` gaps that *are* tagged inline. A reader of the spec therefore sees a clean ceiling and no warning.

**Suggested fix.** Add the RVV legality constraint `LMUL × (nf+1) ≤ 8` to §2.1's `uopNum` row (or to §3.5(a)'s assertion list) so `uopNum_max = 8` is derived rather than asserted, or tag the tension `[g-11]` inline as the other ten gaps are.

---

#### BLK-08 · **M** · §0 `Flow` row vs §2.1 `ElemIdxW` row · lines 32, 139 · ADR 0043 §1/§4 (byte-keyed cflows); the ADR never names `elemIdxInsideVd`

**Quote (line 32 — §0, the normative concept home):**
> `| **Flow** | One element access inside one vector uop: one address + one byte mask. … Bytes land at byte offset **elemIdxInsideVd** inside the destination (loads) or source (stores) vector register (reg_offset is retired — one uop writes exactly one VLEN register, B-5). |`

**Quote (line 139 — §2.1):**
> `| ElemIdxW | ceil(log2(MaxFlowNum)) | Width of elemIdx / elemIdxInsideVd. **Reserved**: no LSQv2 normative consumer — the cflow era keys elements by the per-byte key set / mb_index … not by an element index; … (Declared-but-unconsumed; L7.) |`

**What is wrong.** `elemIdxInsideVd` is used **normatively** in the §0 concept table — it is the stated rule for where a flow's bytes land in the vector register — while §2.1 declares it has **no normative consumer** anywhere in the set. Grep confirms it: `elemIdxInsideVd` occurs in exactly **2** places across all 15 `LSQv2_*` specs, both in this file (:32 and :139), and it is **defined nowhere** — no spec says what it is, who produces it, its range, or how it relates to `vstart`/`vl`/the mask. So §0 states a byte-placement rule in terms of an undefined symbol that §2.1 simultaneously declares unused.

The mechanism that replaced it is identifiable but is **not** cross-referenced from §0: MergeBuffer's H13 byte-key form. `LSQv2_MergeBuffer_SubBlock_Spec.md` :80 rules "**Byte-key write (H13 — the beat carries a key set, not a range):** for each key in the beat's **byte-key set** (`line + bankaddr …`)", and its :169 struck table retires exactly the element-index form: "Beat payload `(mb_index, rob_idx, elem_idx_inside_vd, mask, data)` and 'write at `elem_idx_inside_vd` over the be…'". ADR 0043 §1/§4 agree with the byte-key form (a cflow is "ALL active element bytes … that fall into ONE 64 B cache line"; forwarding is by "{line PA, 64-bit byte-present bitmap}"), and §0's own `Cflow` row (:33) uses the bank-map formulation, not an element index.

So §0's `Flow` row is **stale pre-cflow text still looking normative**: not struck, carrying no supersession note, stating a placement rule in the retired coordinate space — in the section headed "Concepts and Invariants (**normative**)".

**Suggested fix.** Rewrite §0's `Flow` row in the H13 byte-key form ("bytes land at the MergeBuffer slot positions selected by the cflow's per-byte key set / reverse `bank_map` — MergeBuffer §3.2 #2"), and either delete `ElemIdxW`/`elemIdxInsideVd` from §2.1 or mark the §0 usage as the decode-side split bound only.

---

#### BLK-09 · **M** · §3.1 retire-key note vs seqnum-ban note, §7 · lines 250, 251, 497 · ADR 0042 (anchor law) + Block I13; the ADR is silent on `youngest_seqnum`'s status

**Quote (line 250):**
> `- **Retire key (Q-6, §8.1 — subsumed by R1):** retire_pos is demoted to an advisory assertion watermark; the **authoritative retire key is youngest_seqnum** (semantically youngest rob_idx). …`

**Quote (line 497 — §7, a machine-checkable audit):**
> `- **Seqnum ban (set-wide audit, Q-6 §8.2):** **grep seqnum in functional code = 0 matches** — seqnum is a frozen-signature pass-through only; …`

**What is wrong.** Two normative statements in the same spec cannot both be satisfied.

1. **:250 makes `youngest_seqnum` the authoritative retire key** — a functional match key by definition, since it selects which VSQ entries the R1 head walk retires (:430 confirms "each uop's VSQ entry **retires** via the rob-keyed `commit_stores` walk"). **:251 then bans `seqnum`** as "never a functional match key". The parenthetical "(semantically youngest `rob_idx`)" is the intended reconciliation — the *value* is a `rob_idx` — but the spec never states that the port field `youngest_seqnum` **carries a `rob_idx`**, only that it is "semantically" one. An implementer cannot tell whether to compare it against `seqnum` state or `rob_idx` state.
2. **:497's audit is unsatisfiable as written.** §3.1's own frozen table contains the token: `insert_load(seqnum, …)` (:224), `insert_store(seqnum, …)` (:225), `commit_loads`/`commit_stores(tid, youngest_seqnum, retire_pos)` (:229), `create_vec_load(seqnum, …)` (:314), `violation_signal(tid, load_seq, …)` (:236). Receiving a frozen port argument in functional code is unavoidable, so `grep seqnum` in functional code cannot return 0 matches. The audit can never pass, which makes it dead normative text — the opposite of the "machine-checkable" framing §2.6 uses.
3. **I13 (:70) and :251/:497 agree** that functional keys are `rob_idx` / VSQ id / `lq_idx` / `sq_phys_idx` / `(cluster_id, iq_local_id)` / `tid` — a list that does **not** include `youngest_seqnum`, contradicting :250 a second time.

The ADR is silent here (ADR 0042 governs `sre_id` epochs and positions-as-age-keys; ADR 0043 §12 R4 governs RETIRE vs FREE but never names the retire *key*), so this is a spec-internal coherence defect, not an ADR contradiction.

**Suggested fix.** State at :250 that the `youngest_seqnum` argument's **value is a `rob_idx`** (the port name is frozen; the content is not a seqnum), and restate :497's audit as "no functional path *uses* `seqnum`/`youngest_seqnum`/`load_seq` as a match key" rather than a zero-grep-hit claim.

---

### L — clarity / self-containment / hygiene

---

#### BLK-10 · **L** · §3.1 (:250, :251), §3.5(a) #1 (:296), §7 (:497) · dangling `§8.1` / `§8.2` / `§8.4`

**Quote (line 251):** `- **Seqnum ban (Q-6 §8.2, set-wide):** …`  ·  **Quote (line 296):** `the whole-chunk unit-stride uop = VLENB/8 8 B slice flows (Q-10 §8.4; load-only)`

**What is wrong.** This file's §8 ("v1 Delta and Retirement") has **no subsections** (heading census verified), so `§8.1`, `§8.2` and `§8.4` do not resolve internally. They are also **unqualified** — no file name precedes them, unlike every other cross-spec reference in the file ("LoadUnit §1.1", "PSQ §3.5", "VSQ §3.2", "LRQ §3.2a", "VectorLSQ §2", "MergeBuffer §3.4"). Their actual target is `docs/reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md` (§8.1 "Rulings — Q-1…Q-7", §8.2 "Amendments — second-round answers", §8.4 "Fourth-round rulings (Q-10 / Q-11)"), a document this spec **never names or links** (`grep -c 'response_2026-10-03\|response_2026-10-05'` = 0; control: the file is 712 lines and readable). Verified not to resolve in any of the three plan-sets either (`2026-10-02-plan-set-lsq-v2.md` has no §8.x; `…-spec-set.md` §8 = "Open items"/"Revision history"; `…-refinement.md` §8 = "Revision history"), nor in v1 `LSQ_Block_Spec.md` (no `## 8` headings; control `grep -c 'LSQ'` = 124). This qualifies the self-containment claim at :13 ("**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4)").

**Suggested fix.** Qualify all three as `response_2026-10-03-lsq-v2-spec-set-reviews.md §8.1/§8.2/§8.4` (and add that file to the header's reference block), or drop the §-numbers and keep only the `Q-6`/`Q-10` ruling ids.

---

#### BLK-11 · **L** · §2 "one width home" preamble · line 124 · duplicated sentence in normative text

**Quote (the whole of line 124):**
> `IdxW(N) := ceil(log2(N)) (index into one structure). Every sub-block spec that previously opened with a local XIdxW = ceil(log2(...)) line now cites these rows instead — the formula is unchanged there; only the *home* moved. Every sub-block spec that previously opened with a local XIdxW = ceil(log2(...)) line now cites these rows instead — the formula is unchanged there; only the *home* moved.`

**What is wrong.** The second and third sentences are byte-identical — a copy/paste duplication in the paragraph that establishes the L7 "one width home" rule the §7(c) sweep enforces. Cosmetic, but it sits in the normative preamble of the section the whole spec set must reference for widths, and it is the kind of artefact that makes a reader doubt whether the *rest* of the paragraph was edited deliberately.

**Suggested fix.** Delete one of the two identical sentences.

---

#### BLK-12 · **L** · §2.4 scaled-down parity configuration · line 188 · broken code span in normative config text

**Quote:**
> `` `MinimalLsqV2Config`: `VLQSize=24, RARSize=24, RAWSize=12, LRQSize=24` (value unchanged; the tie to `VLQSize` is gone — independent knob)`, PSQSize=16, VSQSize=32, MergeBufferSize=8, VStdEntries=8, VecUopEntries=8`, everything else unchanged …``

**What is wrong.** A stray backtick immediately after "independent knob)" closes the intended single config literal and opens a second code span beginning with a comma. The rendered result is two fragments — `VLQSize=24, RARSize=24, RAWSize=12, LRQSize=24` and `, PSQSize=16, …, VecUopEntries=8` — with the parenthetical as bare prose between them. This is the mandatory scaled-down parity config that §7 (:480) requires the **whole parity suite** to run under ("run in BOTH §2.2 and §2.4 configs"), so it is copy-transcription-critical text.

**Suggested fix.** Move the parenthetical outside the code span (or delete the stray backtick) so the config reads as one literal.

---

#### BLK-13 · **L** · §0 `Cflow` row · line 33 · a third spelling of a term §2 declares canonical, which the §7 sweep cannot catch

**Quote (line 33, end of the `Cflow` row):** `… and the return beat scatters to the MergeBuffer via the reverse **bank_mapping**.`

**What is wrong.** §2's naming note (:126) rules: "**Naming (unified — L4):** … `bank_map` (not "bank map") is the **canonical spelling** of the PSQ entry's per-byte `{present, bankaddr}` map." Line 33 — in the normative concept table, and the *first* place a reader meets the term — uses `bank_mapping`, the **only** occurrence of that spelling in all 15 `LSQv2_*` specs (per-file counts verified: Block 1, all others 0). The §7(d) sweep meant to catch this greps `'LqIdxW\|bank map'` (:498) — a pattern with a space, which does **not** match `bank_mapping`, so the sweep reports clean while the violation survives in §0. Census in this file: `bank_map` at :52, :126, :141, :312, :350, :353, :449, :557; `bank map` (mentions only) at :126, :498, :557; `bank_mapping` at :33. The fixlog's L4 row claims the file "was swept to `bank_map` (6 prose occurrences)" — the sweep missed the §0 row.

**Suggested fix.** Change :33 to `bank_map` and widen the §7(d) pattern to `bank.map` (or add `bank_mapping`) so the sweep actually covers the rule it enforces.

---

#### BLK-14 · **L** · §4 sub-block map row 10 · line 349 · ambiguous internal §-reference (plus a producer/consumer naming seam)

**Quote (line 349, row 10 = the PSQ spec):** `… **the `cflow-resident` / `raw-check-complete` retire-gate facts (§3.4)**; R1 head-early per-uop drain (no Sbuffer) |`

**What is wrong.** A bare `(§3.4)` inside this file resolves to **Block §3.4**, which is "E3 — `memoryType` on the L1 probe and the D-Cache PA access" (:263) and says nothing about retire-gate facts. The intended target is **PSQ §3.4**, as §2.6 (:203) correctly writes it: "are **PSQ-produced** (PSQ §1.2/§3.4/§3.6)". Most sibling references in the §4 table are file-qualified by the row's own link, but this row's other citations (`§3.6` for the ORB home, `§13 R5`) are likewise bare, so the convention is not self-evident. Related seam: the Block and PSQ call the second fact **`raw-check-complete`** (PSQ 8 hits) while its declared consumer VSQ §1.2 :51 names its read row **`check_complete` fact** (VSQ: 0 hits of `raw-check-complete`) — routed in §4 below.

**Suggested fix.** Write "(PSQ §3.4)" at :349, and adopt one spelling for the second retire-gate fact across Block/PSQ/VSQ.

---

#### BLK-15 · **L** · §0 I17/I18, §0 `VSQ-id frontiers` row · lines 44, 74, 75 · `is_not_before` / `is_before` used normatively, never defined, no home named

**Quote (line 74 — I17):** `… C_ST/C_SMF/C_MA/AMO-DRAIN arithmetic is **is_not_before(frontier, sq_snap)** over VSQ ids — the same space as the age matrix.`

**What is wrong.** These two predicates carry the entire ordering semantics of four replay causes and both RAW edges (:75 — "register while `is_before(visibility_frontier, sq_snap)`, release at `is_not_before`"), yet neither is defined in §0's concept table, in §2's width table, or anywhere else in this file, and **no owning spec is named**. VSQ ids are **cyclic** (VSQ §2 :31 — "the VSQ id … monotone extended, **cyclic half-range** per ADR 0042"), so the predicates must be modular half-range comparisons, not linear `≥`; the Block never says so, and a linear reading silently breaks at wrap for a 128-entry VSQ. Usage census: `is_not_before` appears in 10 of the 15 specs (Block 3, RAW 7, LRQ 8, LoadUnit 3, PSQ 3, VSQ 2, parent 2, LQSupport 1); the only definitional hint anywhere is VSQ §6 :202's *test* row "`age_matrix`/`is_not_before` over VSQ ids (**cyclic half-range**)". This is a self-containment tension: the Block declares itself the normative home for the block's concepts and invariants (:13, :28) but leaves its most-used ordering primitive to a parenthetical in a sibling's test table.

**Suggested fix.** Add a §0 concept row defining `is_before(a,b)` / `is_not_before(a,b)` as the ADR 0042 cyclic half-range comparison over VSQ ids, naming VSQ §3.4's `age_matrix` as the home.

---

#### BLK-16 · **L** · §6.5 · line 464 · the "six companions" enumeration is renumbered relative to ADR 0043 §10

**Quote (line 464, companions 4–6):** `(4) the drain gate holds/skips on the VSQ flag (a processed barrier retires with its rob_idx — no pop exists; **H1's no-op-pop classes lose the barrier class**); (5) placeholders are scalar-only …; (6) rl-stores and aq-AMOs keep REAL PSQ entries …`

**What is wrong.** ADR §10's six companions are (1) `barrier_processed`; (2) the addr-ready frontier holds at `barrier ∧ ¬processed`; (3) the visibility barrier clause; (4) the drain gate holds/skips; (**5) H1's no-op-pop classes lose the barrier class**; (6) placeholders are scalar-only — with "rl-stores/aq-AMOs keep real PSQ entries" as a *seventh*, uncounted sentence. The Block folds ADR #5 into its own #4 and promotes the uncounted rl/aq sentence to #6. **All six ADR clauses are present** (verified clause by clause), so this is not a fidelity defect — but the 1:1 mapping is lost, and §7 (:482) obliges tests for "VSQ-only barrier placeholders (**six companions**)", so a test author cross-checking the ADR's numbered list against the Block's gets a different item 5 and item 6.

**Suggested fix.** Restore the ADR's numbering (H1's no-op-pop clause as its own #5, scalar-only as #6) and move "rl-stores/aq-AMOs keep real PSQ entries" out of the enumeration, as the ADR has it.

---

#### BLK-17 · **L** · §6.5 vs §6.6 · lines 464, 468 · the ADR §10 squash-fan-out ruling is stated only in the fence section

**Quote (line 464 — §6.5 "Fence & non-spec"):** `The squash fan-out carries LoadUnit/StoreUnit rows (rsv clear via the rob_idx boundary; the committed-redirect register's publisher named — C-11).`

**What is wrong.** ADR §10's retention package rules that "The squash fan-out gains LoadUnit/StoreUnit rows (rsv clear via the rob_idx boundary; redirect-register publisher named)". The Block states it — but in §6.5 (*Fence & non-spec*), not in **§6.6 (*Squash / redirect (uop-granular)*)**, the section a reader consults for squash behaviour, which says only ":468 `ic_squash(squashed_num, tid, boundary_pos)`: the parent fans out to every sub-block (LSQParentCL §3)". §6.6 mentions neither the LoadUnit/StoreUnit rows, nor the `rsv` clear, nor the redirect-register publisher. The ruling is present in the file but misplaced, and §8's §12/§13 as-applied tables (:521–:539) do not index it, so there is no path from the ruling to its statement.

**Suggested fix.** Move (or duplicate) the sentence into §6.6 and add a C-11 row to §8's as-applied table.

---

#### BLK-18 · **L** · §3.5(a) `nf` payload comment + contract assertion list · lines 277, 296–299 · ADR 0043 §13 R6

**Quote (line 277):** `  nf: int                           # segment field count − 1 (0 = non-segment), 0..7`

**What is wrong.** §3.5(a) is the Block-owned `VecLSQUop` hand-off contract, and :295 introduces the four assertions as "What the LSQ may assume (assertions fire on violation — **these are the contract**)". R6's ruling — `vecMode = SEGMENT ∧ nf = 0` is a **hard raise** — is not among them, and the `nf` field comment states the encoding without the illegality. The ADR assigns the mechanism home to VectorLSQ §3.1 #1 (verified present: "the R6 encoding assert"), and the Block correctly carries the obligation in §7 (:493) and the §13 as-applied table (:539), so this is **not** a fidelity gap. It is a self-containment nit with a concrete asymmetry: `VectorLSQ` §3.1 #1 introduces its own list as "**Contract assertions (Block §3.5(a) #1–#4 — hard raise)**" and then *adds* R6 to it, so the child's assertion list is a superset of the parent contract it cites. A producer implemented from §3.5(a) alone would emit `SEGMENT ∧ nf = 0` and hit a hard raise in the child that the parent contract never warned about.

**Suggested fix.** Add "(R6: `SEGMENT ∧ nf = 0` is unencodable — hard raise; VectorLSQ §3.1 #1)" to the :277 `nf` comment, or a fifth contract assertion.

---

#### BLK-19 · **L** · §2.6 record-free bullet, §6.4a step 2, §8 struck table · lines 204, 457, 552 · ADR 0043 §2 (the superseded sentence is not cited)

**Quote (line 204):** `The retired "frees at loop-end ∧ all-STA-acked" wording (a flow-loop residue) is struck — there is no loop.`

**What is wrong.** The struck wording is **live normative text in ADR 0043 §2**: "the VectorLSQ uop table … frees at loop-end ∧ all-STA-acked (the entry-driven Nack retry of §11 makes loop-end safe)". The substitution is properly adjudicated — `response_2026-10-05-gate2-cflow-spec-reviews.md` :52 rules C1-2 "**CONFIRMED** … One statement (fold into g-V2)", and Review B :305 directed "strike the Block's 'loop-end ∧ all-STA-acked' live text" — but the **ADR was never amended**: §12 covers R1–R4 and §13 covers R5–R6, and neither touches §2's free condition. The Block's strike note cites **no ADR section**, so a reader who follows the header's declaration that ADR 0043 is "**the authority for every vector/cflow mechanism in this spec**" (:9) and reads §2 will implement the *wrong* free condition. The sibling records it correctly — `VectorLSQ` §8 :189 labels the struck text "**ADR §2's compressed wording**" and :198 records "the ADR §2 'loop-end ∧ all-STA-acked' text recorded as struck" — so the Block is the only one of the two normative homes whose note omits the citation. (The strike itself is complete: all three Block occurrences of "loop-end" — :204, :457, :552 — are strike notes.)

**Suggested fix.** Cite the superseded ADR section at :204/:457/:552 — "(supersedes ADR 0043 §2's 'loop-end ∧ all-STA-acked' sentence, per C1-2)" — and add an amendment line to ADR 0043 §2 (routed in §4 below).

---

#### BLK-20 · **L** · §0 `sq_phys_idx` row vs §2 width table vs §3.1 · lines 42, 116, 117, 225 · four spellings of one key space with no alias declaration

**Quote (line 42):** `| sq_phys_idx | **The VSQ id** — one key space only (H6/C1-8). …`  ·  **Quote (line 116):** `| SQIdxW | IdxW(VSQSize) | the VSQ entry id (**sq_idx**, entry_id for a store) |`

**What is wrong.** The H6/C1-8 fix declares "one key space only" but never lists the aliases, and the file uses four spellings for that one space: `sq_phys_idx` (:42, :251, :322, :444, :497), `sq_idx` (:116, and as the `insert_store` return at :225), `vsq_id` (:458, and throughout VSQ/StoreUnit — e.g. `StoreUnit` :54 "`uop_id := (vsq_id, uop_idx)`"), and `entry_id` (:289, "(stores) … entry id"). §0's `VSQ id (age key)` row (:40) adds a fifth label and gives its width as "`VsIdxW` = `SQIdxW`" — while §2's table carries `SQIdxW` and `VsIdxW` as **two separate rows with the identical formula** `IdxW(VSQSize)` (:116, :117), reconciled only by the parenthetical "spelling unified: sub-block specs saying `VsIdxW` mean this row". Because :42 is the row that closes a Gate-A **H** finding by asserting a single key space, the missing alias list undercuts the fix: :251 has to add a gloss ("**`sq_phys_idx` here means the VSQ id**") precisely because the identity is not declared once. The §7 sweeps (:498) cover `rob_idx`, `free_credits`, `IdxW` and spellings — but not this one.

**Suggested fix.** Add the alias list to §0's `sq_phys_idx` row (`sq_idx ≡ sq_phys_idx ≡ vsq_id ≡ entry_id`(store)), or fold `SQIdxW`/`VsIdxW` into one row, and add a §7 sweep that all four spellings resolve to the VSQ id.

---

### Findings summary

| Sev | Count | IDs |
|---|---|---|
| **H** | 2 | BLK-01, BLK-02 |
| **M** | 7 | BLK-03, BLK-04, BLK-05, BLK-06, BLK-07, BLK-08, BLK-09 |
| **L** | 11 | BLK-10 … BLK-20 |
| **Total** | **20** | |

---

## 3. Self-containment & clarity assessment

**Verdict: strong, with two localised failures.** The spec is unusually close to implementable-from-alone for a document of this scope, and the claim at :13 ("**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1 spec and no XiangShan source") survives audit with three qualifications.

**What works well.**

- **§0 does its job as the normative concept home.** All 24 concept rows and all 19 invariants (I1–I19) are single-sited; I checked every one against its ADR source and found no weakened or strengthened variant. Terms that previously lived only in siblings are now defined here with explicit "defined here, not only in the X" notes (`vl_eff` :35, `sc_rec` :36) — exactly the right discipline for a vocabulary authority.
- **The strike discipline is genuinely clean.** My residue sweep over 13 struck mechanism names found **zero** cases of a mechanism struck in one place and restated live in another. Every survivor sits inside `~~strike~~`, a SUPERSEDED/STRUCK/RETIRED/RE-SCOPED note, the §7 sweep list, or the §8 struck table. This is the property the review brief specifically asked me to test, and it holds. Two full "do not re-introduce" tables (:541, :545–:557) make the negative space explicit, which is rare and valuable.
- **Gap flagging is honest and consistent.** Ten inline `[g-N]` tags (`g-1` `FlowIssueRate`, `g-2` `ORBSize`, `g-3` `NSQSize`, `g-4` VLEN tier values, `g-5` cflow beat payload width, `g-6` UnalignQueue `memoryType`, `g-7` `bc_free_sq_entries` content, `g-9` vector-LFST CSR, `g-10` `barrier_processed` setter, `g-R5-facts` routing) plus `[GAP S1a]` (`MaxThreads`) each state that the ADR is silent, name what is missing, and refuse to invent a value. I verified each against ADR 0043 and **all eleven are correct** — the ADR is genuinely silent on each. `MaxThreads` in particular is handled exactly right: flagged as "not an LSQv2-owned constant" rather than assigned a number, with the `IdxW(1) = 0` degeneracy named.
- **Ambiguous-WHEN statements are rare.** BLK-04 (credit reserve on the NSQ branch) and BLK-09 (retire key) are the only cases where a normative statement leaves "when does this fire / what is the key" genuinely undetermined. Everything else — RETIRE vs FREE, the three R1-amended conjuncts, the STA-time release, the drain gate, the Nack retry, the exec-context call, the R2 trap point, the R3 cancel point — has an unambiguous edge.
- **The §8 as-applied tables (:521–:539) are an excellent audit aid.** One row per §12/§13 ruling with the exact spec locations; this is what let me verify R1–R6 coverage quickly and what surfaced BLK-19's missing citation.
- **§5's memoryType fold is fully self-contained**: encoding, four derived predicates, the `classify()` pseudocode, the PBMT-overrides-PMA precedence with its XS rationale, and a per-owner slice table that assigns every downstream decision. I re-derived all five codes against all four predicates with no contradiction.

**What fails.**

1. **The vocabulary authority contradicts itself on its first vocabulary item (BLK-01).** :528 promises "the `uop_id`, `sq_phys_idx`, `PSQCredits` and retire/free spellings above are the ones they must adopt" — and `uop_id`, the first of the four, has two definitions seven rows apart inside §0. Three of the four are clean (`sq_phys_idx` carries only the alias-completeness nit BLK-20; `PSQCredits` and retire/free are exemplary), but the failure is in the highest-leverage position in the file.
2. **§3.1 is the weakest section.** It carries the frozen-interface contract, the E1–E4 declaration, the retire-key note, the seqnum ban and the CBO/FENCE encoding — and it contains BLK-02 (wrong ports for the B-6 operand set), BLK-03 (payload divergence from the owner specs plus an unresolved authority-order conflict between :214 and :220), BLK-09 (retire key vs seqnum ban), BLK-10 (two of the three dangling `§8.x` refs) and BLK-20 (one of the four key spellings). The "Signature (condensed)" licence is doing too much work: it is used both for genuine abbreviation and for payloads that omit ADR-load-bearing fields, with no marker distinguishing the two.
3. **Cross-references are ~95 % resolvable, and the failures are unqualified rather than wrong.** Only `§8.1`/`§8.2`/`§8.4` (BLK-10) fail outright and only `(§3.4)` at :349 (BLK-14) is ambiguous; every sibling reference I checked resolves to a real heading (LRQ §3.2a ✓, LoadUnit §1.0/§1.1/§1.2/§3.1a/§3.4/§3.5/§3.9 ✓, StoreUnit §1.1/§1.2/§3.1a/§3.2 ✓, VSQ §3.2/§3.4 ✓, PSQ §3.4/§3.5/§3.6/§3.8 ✓, MergeBuffer §3.4 ✓, VectorLSQ §2/§3.1 ✓). All **38** relative file links resolve. The convention problem is that most sibling refs are file-qualified while a handful are bare, so a bare `(§3.4)` reads as internal.
4. **Two terms used normatively in §0 are undefined in the set**: `elemIdxInsideVd` (BLK-08 — 2 occurrences set-wide, both in this file, one declaring it unused) and `is_before`/`is_not_before` (BLK-15 — 30+ occurrences across 10 specs, defined nowhere, cyclic semantics recoverable only from a sibling's test table). Both are in the section that exists to prevent exactly this.
5. **§4's sub-block map numbering** starts at 3 and lists row 2 last (:342–:355), with no row 1. The count is right (14 siblings, matching :13) but the ordering invites a reader to hunt for a missing row.

**Overall:** an implementer could build the vector/cflow mechanism, the credit metering, the ORB/NSQ, the R1-amended retire gate, the AMO-DRAIN package and the TLBI/epoch machinery from this file plus the named siblings. They could **not** resolve the uop identity key without consulting the fixlog or the siblings, and they would mis-wire the vector execute ports if they read §3.1 without also reading §3.5(a).

---

## 4. Cross-spec issues to route

Observed in files that are not mine, found while verifying the Block's seams. Ordered by the reviewer family best placed to act.

### To the **load family** (LoadUnit / LRQ / RAW / RAR / VLQ / LQSupport)

1. **[H-class] `LSQv2_LoadUnit_SubBlock_Spec.md` §1.1 — `execute_vec_load` is missing `uop_idx`.** Its payload is `(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` and it cites "Block §3.5(a)", but Block §3.5(a) :307 declares `(tid, rob_idx, **uop_idx**, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])`. ADR 0043 §1 requires the operand set on this port and M18 (Block :310) requires the selector: "under D-1=B every sibling uop shares `rob_idx`, so without it neither the `sta_issued` marking nor the `mb_index` join can address a specific uop". Every other carrier has it — StoreUnit §1.1 :53, VectorLSQ :47, LSQParentCL W2 :52, TestbenchInjection :59 — so LoadUnit is the single outlier, on the port that drives the whole vector-load cflow path; its own §3.1a coalesce stage cannot address a specific uop without it.
2. **[M] The `(rob_idx, uop_idx) → entry_id` resolution for the load side is not declared anywhere.** VectorLSQ :102/:109 accept uops "addressed by `(rob_idx, uop_idx)`" while its records key on `uop_id = (lq_idx, uop_idx)` (:70/:97). VSQ exports `vsq_id_of(rob_idx, uop_idx)` (:58) for the store side; I found **no** VLQ analogue. Whichever spec owns the load-side lookup should state it, or the VectorLSQ record cannot be reached from `execute_vec_load`. Interacts with BLK-01.
3. **[L] `LSQv2_LoadUnit_SubBlock_Spec.md` §1.1's `lrq_reissue` row uses the deprecated spelling "bank map"** ("its stored resolved address — line + bank map"), which Block §7 sweep (d) is supposed to catch — evidence the sweep was not run against LoadUnit.
4. **[confirm-only, clean] LRQ §3.2a exists and matches** the Block's :347/:537 references ("The `visibility` frontier — the RAW registration/release key (RE-SCOPED: not a load-completion gate — ADR 0043 §13 R5)"). LoadUnit §3.4 (s3 decision table) and §3.5 (Park at s3 — the D-Cache wait) both exist, so the Block's "row-6b struck, the park stays for the D-Cache wait" claim is consistent with its owner.

### To the **vector family** (VectorLSQ / VSQ / MergeBuffer)

5. **[M] Retire-gate fact naming diverges between producer and consumer.** Block §2.6 :203 and PSQ (8 hits) call the second fact **`raw-check-complete`**; VSQ §1.2 :51 names its read row **`check_complete` fact** and VSQ has **0** hits of `raw-check-complete`. Block §2.6 :203 explicitly routes to "VSQ §1.2/§3.2 #1b", so the Block's cross-reference does not textually match its target row. One spelling should win (the producer's, per the Block).
6. **[L] `VectorLSQ` :102/:109 vs :28/:70/:97** — the same file uses `(rob_idx, uop_idx)` for *addressing* and `(entry_id, uop_idx)` for *keying* without distinguishing the two roles. That is the correct design (see BLK-01's fix) but it is only inferable; stating it would also resolve the Block's ambiguity.
7. **[L] `MergeBuffer` :95/:155/:174 keys completion arbitration on `(rob_idx, uop_idx)`** while citing "Block §3.5(a) #3" — i.e. it depends on the Block form that BLK-01 shows is contested. Whichever way BLK-01 is resolved, MergeBuffer's key must be re-checked (an *ordering* key over `rob_idx` is fine; a *record* key is not).
8. **[L] `VectorLSQ` §8 :189/:198 record the C1-2 closure correctly** ("ADR §2's compressed wording … recorded as struck") — the Block should match this citation (BLK-19).

### To the **parent/support family** (LSQParentCL / LQSupport / StoreSetCL / TestbenchInjection)

9. **[H-class, already known and still open] `LSQParentCL` §3.4's publication-table row still describes `visibility_frontier` as "the load-completion gate (I18, F1-1/H8)"** consulting the LoadUnit completion decision, "woken on promote-or-drain". ADR 0043 §13 R5 **struck** that gate, and `fixlog_2026-10-05-R5R6.md` :152–:155 flags it as unedited ("**This is now stale** … a parent-spec edit is required"). This is the largest live contradiction in the set on an R5 mechanism: the parent **owns** the publication table (Block §3.6 :324, §4 row 3 :342), so the owner spec still asserts a gate the authority deleted. **I confirm the residual is still present at HEAD.**
10. **[M, already known and still open] `LSQParentCL` §3.3/W12 still says `commit_stores` routes the VSQ retire walk with "R1's per-uop executed-gate" (one conjunct)**; ADR §13 R1-AMENDED makes it three. Flagged at `fixlog_2026-10-05-R5R6.md` :158; still present.
11. **[M] `LSQParentCL` §3.6 #2 resolves BLK-04 correctly** ("credits taken at the **promotion** edge — the admission edge of the promoted uop"). Because the parent is *more* precise than the Block here while the Block declares itself higher in the authority order (§3 :214), the fix should land in the Block; the parent's wording is the model.
12. **[L] `StoreSetCL` :17** — "v1's seqnum-keyed tables are re-keyed to **`sq_idx`/`rob_idx`**" uses the `sq_idx` spelling that BLK-20 shows is never declared an alias of `sq_phys_idx`/`vsq_id`.
13. **[confirm-only, clean] `LSQParentCL` :90 correctly states the age matrix is VSQ-owned and not parent state (M6)**, consistent with Block §0 :40; and :83 correctly records the `state_psq_credits` deletion per R2.

### To the **store family** (StoreUnit / PSQ) and to the ADR owner

14. **[confirm-only, clean] `StoreUnit` §1.1 is the best-aligned sibling**: `execute_vec_store` has `uop_idx` (:53), `execute_store_data` declares `uop_id := (vsq_id, uop_idx)` (:54), `amo_old_value(sq_phys_idx, data, size)` matches Block §3.6 exactly with the "`sq_phys_idx` = the VSQ id" gloss, and `flags{…, barrier}` matches Block §3.1's M10 claim (:220) — which is *why* BLK-02's note is wrong about the **port**, not about the field.
15. **[M] ADR 0043 §2 needs an amendment line.** Its live sentence "the VectorLSQ uop table … frees at loop-end ∧ all-STA-acked" was superseded by the adjudicated C1-2 ruling (`response_2026-10-05-gate2-cflow-spec-reviews.md` :52), but neither ADR §12 (R1–R4) nor §13 (R5–R6) records it. Since every LSQv2 spec header declares ADR 0043 "the authority", a stale normative sentence inside it is a set-level defect (Block-side half = BLK-19).
16. **[L] ADR 0043's `## Status:` line does not mention §13/R5–R6** — it reads "Accepted — rulings Q1–Q40 (three grill sessions 2026-10-04) + R1–R4 (Gate-2 review, 2026-10-05)" although §13 exists and is the newest authority in the file, and although the Status line also still calls the R1–R4 spec edits "the outstanding spec-edit work" (they landed in `343ccf84b6`). Per `IMPORTANT.md`'s supersession rules a reader checks `## Status:` first; it under-reports the ADR's own scope and currency.
17. **[L] ADR 0043 §13's liveness-invariant base case is missing set-wide** (BLK-05) — the fix belongs in both Block I18 and PSQ §0 :21.

---

## 5. Checked and clean

Verified correct, so coverage is visible. Each item was checked against ADR 0043's own text (not another spec's summary) and, where applicable, against the sibling that owns the mechanism.

**Links and structure**
1. **All 38 relative markdown links resolve** (0 dead), including all 16 ADR links in the header, the cross-area `../o3_control/adr/0010-p7-squash-positions-robidx.md`, and `../xiangshan/xiangshan-lsq-spec.md`. Confirms the fixlog's L2 claim ("10 dead ADR links fixed, +1 XS link found and fixed") and §7 sweep (e). The header's "New ADRs required" list matches `2026-10-02-plan-set-lsq-v2.md` §5 item-for-item, with the per-flow item correctly struck and annotated.
2. **ADR 0041 supersession handled correctly** (:248): removed from "Frozens inherited verbatim", replaced by an explicit "**NOT frozen: ADR 0041's barrier placeholder shape**" sentence, and the prior same-line contradiction with §6.5 is gone (the L8 fix). Consistent with `IMPORTANT.md`'s "highest-numbered non-superseded ADR wins".
3. **Heading skeleton intact**: §0–§9 with §6.4a preserved; 36 headings; no orphan or renumbered section. §4's map lists all 14 siblings (matching :13's count) and each maps to a real file. The `§0–§9` census matches `fixlog_2026-10-05-R5R6.md`'s "10 for Block" claim.

**§0 concepts and invariants**
4. **All 24 concept rows** (Flow, Cflow, Uop, `vl_eff`, `sc_rec`, `nsLsElem`, `psLsElem`, `PSQCredits`, VSQ id, `uop_id`, `sq_phys_idx`, `sq_snap`, VSQ-id frontiers, R1-amended, ORB, NSQ, `ldWbPtr`, `released`, `memoryType`, Merge-buffer slot, UnalignQueue, `canWB`, vstart, + the 2 struck rows) are each defined **once**, and each matches its ADR source. Every item on the brief's §0 checklist is present and single-sited; only `uop_id`'s *content* is defective (BLK-01).
5. **All 19 invariants I1–I19** are present, each with a *Check:* clause, and each traced to its ADR ruling: I1 (§2/§11), I2 (V6/§11), I3 (§5 slice), I4 (§8 R1 as amended by §13 R5 — all three conjuncts, plus "`squash ∩ canWB = ∅`"), I5, I6, I7, I8, I9, I10, I11 (+C-8), I12 (§6a, incl. the no-cycle argument and "no load-side NSQ/ORB"), I13 (ADR 0042), I14, I15 (static flow count, with the B-14 deletion), I16 (§4's intra-uop guard at all three sites, incl. "NOT a load self-skip"), I17 (§10 VSQ-id frontiers), I18 (§13 R5 in full — the condition, the subsumption, both consumers, the no-park rule, the nuke repair, the ORB-no-drain invariant, the barrier clause, the reader-guard at all six reader classes, and a *Check:* asserting the load **completes**), I19 (INV-RECOVER min-rule re-keyed into VSQ-id space, with the named test file).
6. **The two struck concept rows** (`reqNum` :55, `Range` :56) carry correct supersession notes citing ADR 0043 §2/§11 and §6a respectively, name what replaced them, and name the retired symbols (`lsqIdxStart`/`lsqIdxEnd`).

**§1 split hierarchy and scope**
7. **The full hierarchy is stated** (:82, §0): instruction → LMUL uops (decode) → flows (static) → cflows (runtime), with bank geometry (banks = VLENB, VLEN-sized PSQ buffer, `bankaddr = log2(64/VLENB)`, one beat per cflow, bank-conflict split, worst case = the flow count) and load-side symmetry — all matching ADR §1 clause by clause.
8. **The out-of-scope table (:86–:100)** gives an owner or re-entry trigger for all 14 exclusions, as its header promises; the vector-unaligned row correctly points at the ADR §7 raise rather than at the UnalignQueue, and the Sbuffer row documents the future PL2 fence-visibility consequence rather than silently dropping it.
9. **The replay-cause gloss (:102–:103)** expands all eight Block-used mnemonics, names the normative home (LRQ §0/§3.2), and states the locked 3-bit cause set with the six non-existent causes enumerated. The fixlog's Flag #2 (the gloss words are editorial, not quoted) is honestly disclosed.

**§2 parameters and widths**
10. **Every parameter named anywhere in the file has a §2 declaration row** — no undeclared parameter (pass 7). All 11 width symbols are in the "one width home" table, `IdxW(N) := ceil(log2(N))` is defined, and L7's "no local `...IdxW` in any sub-block spec" rule is stated at both :111 and :216.
11. **All §2.2 capacity rows** match the header's XS-parity list (:21) and ADR §11: VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 / PSQ 64, MB 16, `VStdEntries` 8, `VecUopEntries` 8. The three TBDs (`ORBSize`, `NSQSize`, VLEN tier values) are tagged `[g-2]`/`[g-3]`/`[g-4]` with the correct "the ADR rules the principle, not the values" framing. VSQ 128 vs PSQ 64 supplies ADR §12 R4's stated 2× headroom.
12. **§2.6's credit-metered sizing rules are exact**: `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` (per-uop), `LRQSize ≥ MaxFlowNum` (per-uop), `MergeBufferSize ≥ uopNum_max`, `RARSize ≥ 2` / `RAWSize ≥ 2` as "the only hard rule" with RAR/RAW as throughput knobs at occupancy ≤ `LRQSize`, and "**NO instruction-level PSQ constraint exists**" with the reason (the `uopNum × MaxFlowNum` product, 128 at parity, is never resident because each uop reserves, STA-allocates and drains in its own turn). SG-8's closure recorded; B-3's closure correctly attributed to D-1=B + R1 rather than to sizing.
13. **§2.6's R2 single-owner constraint (:202) is the strongest-translated ruling in the file**: one storage site named (PSQ `free_credits`), init named (`PSQSize + ORBSize`), the deleted parent FF named, the combinational read stated, **all four mutators named with their exact signs** (parent W1 `reserve_credits(−nsLsElem)`; StoreUnit STA release `+nsLsElem − psLsElem`; PSQ drain `+1`/entry; cancel `+` via the parent's PSQ squash fan-out row), and a "exactly one writer set, one storage site" sweep assert added. Matches ADR §12 R2 word for word.
14. **All width arithmetic re-derived by hand and correct** (pass 8): `NsLsElemW` 5, `ElemIdxW` 4, `BankAddrW` 2, `ReqTagW` 9, `NumFUs_Mem` 5, `DTLBPorts ≤ LoadPorts + storeAddrPorts`, `MaxFlowNum` 16. The §2.6 config-sweep asserts (`MaxFlowNum == VLEN/8`, `NsLsElemW == ceil(log2(MaxFlowNum))+1`) are consistent with §2.1, and the H1/B-2 overflow they guard against (`(nf+1)·(VLEN/EEW)` = 128 = 8·`MaxFlowNum`) is arithmetically correct.
15. **`ReqTagW`'s namespace justification (:121)** is now explicit ("each ID range is a separate namespace the tag only needs to be unique *within*"), which is what makes ADR 0022's `[is_sq:1][is_frag1:1][idx:N]` scheme sound for two queues of different size.
16. **§2.4's scaled-down config is complete** — all nine values present and each consistent with its §2.2 parity row and with §2.6's floors (`LRQSize 24 ≥ MaxFlowNum 16` ✓, `PSQSize 16 + ORB ≥ 16` ✓, `MergeBufferSize 8 ≥ uopNum_max 8` ✓, `RAR 24 ≥ 2`, `RAW 12 ≥ 2` ✓) — and §7 :480 correctly requires the parity suite under **both** configs. (Only the markdown is broken: BLK-12.)
17. **§2.3's port rows** are internally consistent (`NumFUs_Mem = LoadPorts + storeAddrPorts = 5`, `DTLBPorts 5` at its stated upper bound), the K-beat rule and the `storesInFlight` counting rule are both attached to `DcacheWritePorts` as ADR §2a requires, and the two flagged knobs (`FlowIssueRate` `[g-1]`, `VLoadPorts+1` `[L10]`) are flagged with both candidate readings rather than silently resolved.

**§3 interfaces**
18. **E1–E4 are all declared and correctly scoped**: E1 snoop/release with the RAR re-semantics, `flushAfter` from the older load's own PC, the `kind` default that keeps v1 RAW callers working, and ADR 0016's supersession (:257); E2 `memory_type` + the epoch stamp with the ADR 0022 tag basis and the DTLBProbeCL addendum as owner (:261); E3 `memory_type` on the probe and both PA channels, the probe-skip rule with its LoadUnit owner, the scalar cross-line UnalignQueue, and the F-62 supersession (:265); E4 (a) the `VecLSQUop` payload with all 15 fields, (b) `create_vec_load` + `vl_new`, (c) the VStd producer (:267–:316).
19. **The `VecLSQUop` payload (:272–:291) is complete and matches ADR §2/§12**: `isvec`, `nsLsElem`, `vl`, `vstart`, `sew`, `lmul`, `eew`, `nf`, `uopIdx`, `field_idx`, `chunk_idx`, `vecMode` (all five enum values, with B-16's "alignment never selects the mode"), `vma`, `vta`, `fof`, `sext`, `entry_id`. The `field_idx`/`chunk_idx` fields that `343ccf84b6` claims to have fixed are **both present with Q-4 attributions and correct non-applicable defaults** (`field_idx` 0 for non-SEGMENT, `chunk_idx` 0 when the mode does not chunk), and :296's per-mode `nsLsElem` table uses `field_idx` per uop exactly as the H1/B-2 fix requires.
20. **The address-operand exclusion from dispatch (:293)** is stated with its reason (Q-2: "dispatch carries only what the per-uop reservation needs") and names both retired fields (`stride`, `lsqIdxStart`/`lsqIdxEnd`).
21. **§3.5(a)'s four contract assertions** are all present and correct: #1 the static `flowNum` per-mode table with the struck pre-Gate-2 SEGMENT row and its recorded failure mode; #2 one VSQ/VLQ entry + credits + the MB slot with `mb_free_count`; #3 consecutive `uopIdx` and the shared `rob_idx` (content correct; the key form is BLK-01); #4 `vstart ≤ vl ≤ VLMAX`.
22. **The §3.5(a) vector execute-port table (:307–:308) matches ADR §1 exactly**, including `old_vd` on the load variant only, `idx_operand[≤VLEN]`, `vma_mask[VLEN]`, the signed `stride`, and the `VLoadPorts`/`VStoreAddrPorts` bounds. :312 adds the ReadOperand-Phase-A ownership, the "VectorLSQ never reads a register" rule and the replay-no-operand-re-read rule, all verbatim from the ADR.
23. **`vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])` (:323)** — signature and fire condition ("fired with `execute_vec_load`") match ADR §11 exactly, and the MB slot's mask/has_mask addition is recorded.
24. **`amo_old_value(sq_phys_idx, data, size)` (:322)** — signature, fire point ("the completing `is_amo_half` cflow's final completion"), the `set_reservation` discipline analogy, the full `amo_rec` field list, the C-3 single-write rule and the Q-5′ pair transport (SQ half allocated first) all match ADR §10 C-2/C-3.
25. **`translate_req`'s 3-valued `cmd ∈ {ld, st, atom_w}` (:237)** matches ADR §10 C-10 including the `is_load` supersession, the XS `TlbCmd.atom_write` parity note, the non-LR-atomic scope, the store-only-page rationale, and the DTLBProbeCL E2 addendum ownership; both scalar call sites use the right value (:420 `cmd = ld`, :428 `cmd = st`).
26. **`tlbi_sync_comp` (:243)** — declared as an out-port with the correct assertion condition ("zero stale entries across LRQ/PSQ/ORB") and cross-referenced to §6.7, matching ADR §11.
27. **The parent status publication table (:324)** matches ADR §11's Q38 ruling completely: the three VSQ-id frontiers, `rob_head` (with the C_SO wake semantics and the `nonSpecInstReady`-analog note), `tlb_walk_done` (with Q30's epoch/event-pulse description), `mb_free_count` (as part of the admission conjunction), and **`st_data_ready_vec` RETIRED** with its consumer identified and the Q21 replacement named.
28. **The frozen-port audit is clean apart from BLK-02**: I compared every §3.1 row against the v1 inherited list at :248 and found no silently-changed v1 argument; `violation_ack`/`ic_squash`/`nonSpecInstReady` semantics are explicitly unchanged; the five v1 dead interfaces are listed as staying dead; and `violation_signal`'s only change (`kind`) is attributed to E1.
29. **The CBO/FENCE encoding note (:252)** matches ADR §11: never the same VSQ entry, addressed CBOs as real PSQ entries with whole-line bitmap and no data, drain issues the maintenance action, addressless ops VSQ-only, and the A-12/HD-3 dual-class direction superseded with "no `fence_store` bit is produced".
30. **§3.7's authority order and the three "not built in v2, recorded as future consequences"** (PL2 buffer-empty fence visibility, O3↔PL2 wiring, a real snoop producer) match the header's R4/V4 bullets and §1's out-of-scope table.

**§5 memoryType**
31. **The encoding table, the four derived predicates and `classify()`** are mutually consistent (pass 6): `isCacheable` is true for `b000` only, matching the "only `b000`" note; the PBMT-overrides-PMA precedence is stated with its XS §10.4 rationale and the documented foot-gun; PMA-non-cacheable Memory → `memoryPbmtIo` with the XS `resp.mmio = !cfg.c` parity note.
32. **§5.3's slice table** assigns every downstream decision to exactly one owner (DTLBProbeCL addendum, LoadUnit, StoreUnit, PSQ, AMO/SC, RAR) with no overlap and no gap, and the C-8 row carries the full predicate plus both halves plus the LR/SC scope.

**§6 flows**
33. **§6.1 (scalar load)** is coherent end to end: dispatch → issue → s0/s1 translate + probe-skip → s2 query bundle + LRQ allocation at generation (R3) → s3 completion with the three same-cycle outputs → commit that frees nothing (the M1 fix). Step 5's R5 rewrite is complete and correctly reasoned: the load **completes**, the store-side gate produces the hold, and the RAW nuke + LRQ-stored-VA replay is the repair — with a *Check:* that asserts the pre-R5 park does not exist.
34. **§6.2 (scalar store)** is coherent across all six steps, with RETIRE (step 4) and FREE/DEALLOC (step 6) as distinct events, all three R1-amended conjuncts, the "entry stays `allocated`" rule, both pointers named, R4's no-aliasing guarantee, and the ORB-resident head-hold tied back to §6.1 step 5. Step 1 correctly separates the three dispatch cases (real store / VSQ-only placeholder / addressed CBO).
35. **§6.3 (LR/SC/AMO)** is the most carefully argued section in the file. The R1 pre-own-reserve proof is complete: the `vsq_id ≥ sq_snap` consequence, the broken cycle stated as `drain ⇐ RMW ⇐ load-completion ⇐ drain`, the "no new term" claim, the forward-window exclusion **by construction**, and both previously-unstated preconditions ((a) a drained entry is never a forwarding candidate; (b) the pair exclusion is the `sq_snap` boundary itself, not a self-skip field). The `pair_vsq_ref`/I16 guard is correctly retained as the *general* rule rather than being conflated with the AMO case. All of C-2, C-3, C-4, C-6, C-7, C-8, C-9, C-10 appear with their correct fire points.
36. **§6.4 / §6.4a (vector load / store uop)** are coherent and complete: masked-off flows allocate nothing at both ends; the NSQ park/promote path; the STA-time release attributed to the PSQ's single counter; the Nack entry-driven retry with the addr-ready frontier holding; the C1-2 record-free condition with its reason (the `elem_to_cflow` map must survive until STD delivery); the ORB park/swap with the no-D-Cache-interface rule and the promote-oldest/evict-youngest monotonicity; and R2/R3's trap-and-cancel with the exact `vstart` formula.
37. **§6.6 (squash)** correctly states uop-granular squash on both queues, the redirect kill filter for in-flight cflows, the `vstart` three-case dispatch, the `redirect_clean` attribution to the PSQ with the v1 positional "keep-window" language struck (M13), the `canWB` immunity (I4), the LQ ≤ 3 / SQ ≤ 4 recovery windows, and I19's governance of surviving references. **The Block "keep-window" fix that `343ccf84b6` claims is present and correctly attributed.**
38. **§6.7 (TLBI)** matches ADR §11 clause for clause: stale marks on the housing structures (LRQ for load cflows, PSQ/ORB for store cflows), "no unhoused pipeline passes exist", both frontiers holding at stale entries, per-entry re-translation on both sides, the epoch stamp, stale-clear = the fresh result, and `tlbi_sync_comp` aggregating across all three structures.

**§7 / §8 / §9**
39. **§7's Gate-2 rulings block (:483–:493)** gives a test obligation for every one of R1, R2, R3, R4, C1-2, H1/B-2, H4/H5, I18, R1-amended and R6, each with the named sub-block test-file home; the R1 obligation is correctly framed as *proving* the window empty rather than asserting it, including the negative case and the `sq_snap`-vs-`vsq_id` assertion.
40. **§7's five Gate-2 review sweeps (:498)** are all mechanically executable and target real defects (`rob_idx`-only record keys, `free_credits` storage-site census, `IdxW` resolution, spelling unification, dead links) — subject to BLK-09's unsatisfiable grep and BLK-13's incomplete pattern.
41. **§8's two as-applied tables (:521–:527, :532–:539)** index every §12 and §13 ruling to its Block locations, and I verified each cited location exists and states the ruling. The two "do not re-introduce" tables (:541, :545–:557) cover all 11 Gate-2 struck items and all 12 superseded v2-draft mechanisms with a named replacement for each.
42. **§9's CL conventions** are complete and consistent with the rest of the file: the five-layer state-mutation discipline, the `@update_ff`-before-`@update_once` ordering, the I5 one-call-per-interface rule, the uop-granular squash + `canWB` immunity, symbolic widths referencing §2, and the red-test-first rule (I8). The closing scope statement names every peer the LSQ may call and forbids direct child-to-block calls except through the parent.
43. **The header's architectural-context block (:15–:24)** correctly subordinates the plan-set to ADR 0043 ("Where a bullet below conflicts with ADR 0043 … the ADR wins"), and each of the six plan-set bullets that ADR 0043 touches carries an inline `[SUPERSEDED …]`/`[MODIFIED …]`/`Retained` annotation with the governing ADR section — so a reader can tell at every point which text is normative. The one exception is the `uop_id` clause of the last bullet (BLK-01).
44. **Superseded-text handling overall is exemplary**: I found no instance of struck text left looking normative except BLK-08 (`elemIdxInsideVd` in §0's `Flow` row, which is stale rather than struck), and no supersession note citing a wrong ADR section — the only citation defect is BLK-19's *missing* citation.

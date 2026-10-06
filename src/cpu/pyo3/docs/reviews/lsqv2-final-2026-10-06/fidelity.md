# ADR 0043 faithfulness panel — LSQv2 final review (2026-10-06)

Panel 6 of 6. Object: the 15 `LSQv2_*` specs at HEAD (f06637c911) vs ADR 0043 §1–§14 + Consequences, the three plan-sets, and the fixlog claims. All citations verified in the text; fixlog claims re-derived by grep/read, not trusted.

## 1. Ruling-by-ruling table

Legend: **F**=faithful, **D**=deviant, **M**=missing, **X**=contradicted. File shorthand: Blk=LSQv2_Block_Spec, PSQ, VSQ, SU=StoreUnit, LU=LoadUnit, LRQ, VLQ, RAW, RAR, Par=LSQParentCL, LQS=LQSupport, VLSQ=VectorLSQ, MB=MergeBuffer, SS=StoreSetCL, TB=TestbenchInjection (all in `docs/block_spec_cl/`).

### §1 Split hierarchy
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| uopNum uops, decode split | Blk §2.1 `uopNum` :140 (with the XS `{1,2,4,8}` clamp), §0 Uop row :34 | F | clamp is an XS-verified addition, noted as such |
| static numLsElem→nsLsElem | Blk I15 :76, §3.5(a)#1 :307; VLSQ §2 table :74-90 | F | per-mode formula incl. fixed SEGMENT row |
| cflow coalescing by line membership | Blk §0 Cflow :33; SU §3.1a :118-122; LU §3.1a :112-117 | F | "not address contiguity" stated both sides |
| banks=VLENB; bankaddr bits; line-offset formula | Blk §2.1 `VLENB`/:138, `BankAddrW`/:144; PSQ §0 :15 | F | formula verbatim (n + VLENB·bankaddr[n]) |
| bank-conflict split; worst case = flow count | Blk §0 :33; SU §3.1a; LU §3.1a#2 | F | both sides |
| symmetric load side; reverse bank map | LU §3.1a#4 :117, §3.7 :188; MB §3.1#2 | F | return-beat scatter, idempotent re-write |
| operand delivery: base_vaddr/stride/idx_operand/vma_mask beside old_vd, ReadOperand Phase A | Blk §3.5(a) table :314-321; SU §1.1/§0 :16; LU §1.1/§0 :16 | F | B-6 exactly as ruled |
| no dispatch-time register reads | Blk §3.5(a) :304, :323; VLSQ §1.1 :47 | F | "VectorLSQ never reads a register" verbatim |
| replay re-translates from LRQ stored resolved address; operand group never re-read | Blk §3.5(a) :323 (two replay kinds per G-6); LRQ §1.3/:64, §2 `resolved_addr` :81 | F | live-entry kind only after G-6 — faithful as amended |
| G-13 amendment (UQ = post-success; xhold = pre-success; high-side Nack re-issue; s0 prio 1) | SU §3.6#2 :165-169, §1.0 :44, §2 `xhold` :102 | F | see §14 below |

### §2 Free-list PSQ
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| worst-case nsLsElem reservation at dispatch | Blk I1 :62, §2.6 :200/:206; PSQ §3.0 :106-112; Par §3.1#2 :102 | F | admission edge = credit edge |
| STA cflow computation + over-reservation release | SU §3.1a/:120, §3.2#1a :127; PSQ §1.1 `write_addr` :40 | F | `free += nsLsElem − psLsElem` |
| entries allocated at STA one per cflow | PSQ §3.1 :114-118; Blk §2.2 PSQ row :158 | F | one wide call, `psLsElem ≤ MaxFlowNum` (H10/C1-9) |
| one VSQ entry per uop at dispatch, in order | VSQ §1.1 `enq_alloc` :36, §3.1 :93-97 | F | |
| ORB sized dispatch→STA only | Blk §2.2 :159; PSQ §2 :75 | F | value TBD [g-2] (ADR-silent, flagged) |
| masked-off flows allocate nothing; Q-2(b)+born-vec_inactive deleted | Blk I1 :62; PSQ §0 :16, §2 struck :102, §3.5 :165; SU §3.5#2 | F | both strikes recorded together |
| B-5 dest_vec_reg on alloc_slot; reg_offset retired | Blk §0 Flow :32; VLSQ §6 `test_alloc_contract` :164 | F | |
| VStdEntries bound | Blk §2.2 :163; SU §3.5#1 :158 | F | |
| B-10 uop-table bound + W1 echo; free at loop-end ∧ all-STA-acked — as superseded by C1-2/G-11 | Blk §2.6 :208-210; VLSQ §3.3#3 :111 (store), §3.2#4 :105 (load) | F | ADR's "loop-end" wording itself superseded with a note; faithful |

### §2a Drain order
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| VSQ program order; K beats in flight | PSQ §3.5 :153; Blk §6.2#5 :445; Par W10 :63 | F | K = DcacheWritePorts |
| VSQ retires/frees when link list drained+freed ∧ ORB empty | PSQ §3.5 :167; VSQ §3.2#1a :103; Blk §6.2#6 | F | R4 split makes retire/free two events (see §12) |
| storesInFlight counts allocated cflow entries | Blk §2.3 :178; PSQ §1.2 :54, §3.5 :153 | F | |
| I4 at uop granularity | Blk I4 :65; PSQ §0 :20 | F | as amended by §13 (three conjuncts) |

### §3 Age matrix
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| age matrix over VSQ ids; PSQ entry carries VSQ id; entries linked; VSQ holds link head | VSQ §1.3 :59 (HOME, M6), §3.4 :140; PSQ §2 :68, §3.3 :131; Blk §0 VSQ-id row :40 | F | matrix explicitly VSQ-owned, PSQ reads |

### §4 Forwarding/RAW
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| uniform {line PA, 64-bit bitmap} key | PSQ §3.3 :124-141; Blk §2.1 `BytePresentW` :145 | F | |
| coverage = requested ⊆ bitmap; single youngest match, no merge; uncovered → C_SMF wake promote-or-drain | PSQ §3.3#2 :134-138; LRQ §3.2 C_SMF :128 | F | G-8's two-frontier form |
| RAW line granularity, one payload slot per cflow | RAW §0 :16; SU §1.2 :67 | F | F-59/F-60 collapse recorded |
| intra-uop guard as NARROWED by G-5 (forward CAM + RAW query P1 only) | Blk I16 :77; RAW §3.3#2 :103 (P1 only); Par W3 :55; LU §0 :26; SU §0 :18 | F | all five sites agree on the two-site set; RAW §0:17 correct per ruling |

### §5 ORB
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| free-list + linked-list per-thread, age order; lacking addr/data prefer to stay; oldest-best promotes; new issue may replace youngest; youngest record | PSQ §3.6 :169-187; Blk §0 ORB :50 | F | F-62's "no object" defect fixed (Block) |
| FULL bidirectional swap incl. addr-ready evictions; visibility frontier sole pillar | PSQ §3.6 :173; Blk I18 :79 | F→seam | see Finding F1: eviction-after-release window not closed by any rule or flag (below) |
| reader-guard (9 sites) | PSQ §3.6 :187; Blk I18 | F | identical 9-site list twice |
| free counter init = PSQ+ORB; ORB never forwards/never translates | PSQ §2 :74, §3.3 :128/:141 | F | |

### §6 NSQ
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| vector-only; park STA/STD halves; scalar stores stall scalar IQ; VSQ-order promotion; STA+STD together | Par §3.6 :158-167; Blk §0 NSQ :51 | F | home = parent per Blk §3.6 |
| VLD-NSQ withdrawn | Par §3.6#1 :162; LRQ §5 :185; Blk header :20-24 | F | withdrawal recorded |
| dispatch backpressure = VSQ full OR NSQ full | Par §3.6#3 :164; Blk §0 :51 (as the negation of I1) | F | Block restates as exact negation of I1 — consistent |

### §6a Load side
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| VLQ per-uop ledger, freed at uop completion; closes A-2/B-13 | VLQ §0/:14, §1.1 :33; Blk §2.2 :153 | F | ranges struck with notes |
| LRQ per-cflow; every cflow allocates at generation, frees at completion out of order; replay reuses entry with cause; RAR rides entry (as amended by G-4) | LRQ §0 :13, §1.1 :37-39, §3.1 :97-106; Par W6a/:58 | F | R3 honored |
| LRQ-full stalls generation at the source; no load NSQ/ORB; no-cycle | LRQ §3.8 :159-163; Blk I12 :73 | F | `free_count ≥ k` atomic prealloc |
| LRQSize independent knob superseding I12 | Blk §2.2 :156, §2.6 :212; VLQ §0 :20 | F | strike-with-note |
| scalar uniform | LRQ §0 :13; LU §1.0 row 4 :50 | F | 1 flow = 1 cflow = 1 entry |
| load commit mirrors R1–R3; fault = completion (F-32) | Blk §6.1#6 :437; VLQ §3.2#2 :86; LU §3.4 row 2 :154 | F | narrowing landed in Block |
| MDP gates per-uop, block_ref = predicted VSQ entry | LU §3.3 :136-142; LRQ §3.2 C_MA :126; Blk §6.4#3 | F | block_ref is a VSQ id (Blk I18) |
| MergeBuffer unchanged in shape; byte-keyed per-uop; cflow beats via reverse bank map; idempotent | MB §3.1#2, §0 :80-84; Blk §6.4#2 | F | |

### §7 UnalignQueue / §7a naming
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| single address per entry; UQ scalar-only cross-line; vector unaligned raises; F-61/F-62 superseded | PSQ §0 :19, §2 struck :102; SU §3.1#2/:111-114, §3.6; LU §3.1#5-6; Blk §0 :56, §1 :86/:104 | F | raises recorded at both s0 sites |
| nsLsElem/psLsElem in E4a payload, admission, credit arithmetic | Blk §0 :37-38, §2.1 `NsLsElemW` :142; PSQ §3.0; Par §3.1#2 | F | naming sweep complete |

### §8 Vector commit
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| D-1=B one ROB entry per instruction | Blk §0 :34, §3.5(a)#3 :309; everywhere via `uop_id := (entry_id, uop_idx)` | F | H4/H5 one definition (Blk :41) |
| R1 head-early per-uop drain AS AMENDED by §13 (executed ∧ cflows PSQ-resident ∧ RAW check complete) | VSQ §3.2#1b :105-116; PSQ §3.4 :143-149; Blk I4/:65, §6.2#4 :444 | F | three-conjunct gate in ≥5 files, consistent |
| R2 drain-then-trap, vstart = uop_idx·(VLEN/EEW)+elem | VSQ §3.2#3 :117; Blk §6.4a#5 :474 | F | Spike formula verbatim |
| R3 post-vstart cancel | VSQ §3.2#4 :118 | F | |
| vstart three-case semantics, never-speculative assertable | Blk §0 :58, §6.6 :482 | F | |
| STD routing: vstd[uop], per-cflow write_data via element→cflow map, ORB data-only STD-before-STA | Blk §3.5(c) :327; SU §3.5 :156-160; PSQ §3.2 :122 | F | |

### §9 StoreSet
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| vector LFST entries, CSR-gated, per-uop; SSIT at instruction PC; RAW backstop; performance-only | SS §0 :12/:20, §1.1 `alloc_store` :44; Blk §2.3 :186 | F | CSR name [g-9] flagged (ADR-silent) |

### §10 aq/rl/FENCE + AMO package
| Ruling | Home(s) | V | Notes |
|---|---|---|---|
| VSQ-only placeholders; six companions; placeholders scalar-only; rl-stores/aq-AMOs real entries | VSQ §3.6 :146-157; Blk §6.5 :476-478; Par §3.1#1b :100 | F | all six companions listed; [g-10] setter flagged (ADR-silent) |
| VSQ-id ordering frontiers; sq_snap = VSQ id; is_not_before arithmetic | Blk I17 :78; PSQ §3.8 :193-202; Par §3.4 :133-146 | F | four frontiers incl. G-3's |
| AMO-DRAIN scope AMO+LR+SC via aq_class at dispatch + C_ST; RMW once; NC/MMIO fault C-8 | LU §3.9 :197-207; SU §3.3#3 :140; Blk §6.3 :448-458 | F | R1 pre-own-reserve proof in Blk §6.3 |
| retention package (G-5/G-6/C-12/C-11 of §10); rob_idx on placeholder; squash fan-out LU/SU rows | VSQ §3.6 :157; Par §3.2 rows 3b/3c :114-115, §3.5 :148-156 | F | |
| C-2 amo_old_value + amo_rec; C-3 single-write; C-4 retired by R1; C-9 misaligned AMO raises; C-10 3-valued translate cmd (DTLBProbeCL E2 addendum) | SU §3.3#3, §3.2#4; Blk §3.1 `translate_req` :248, §3.3 :272, §5.3 :419 | F | C-10's E2 slice lives in the v1 DTLBProbeCL addendum per Blk §3.3 — the named owner |

### §11 Sixteen carry-over bullets
TLBI stale-on-entry + epoch (Blk §6.7 :484-486; LRQ §3.6 :149-153; PSQ §3.9) F · violation register class-pending (Par §3.5 :148-156) F · addressed CBOs real entries (PSQ §3.1/:116, §3.5 :162; Blk :263) F · scalar misalignment in-line/UQ (SU §3.6) F · credit edge + NSQ slack (Par §3.1#2; Blk I1) F · cflow Nack entry-driven retry (PSQ §3.9 :204-210; SU §3.2#3 :132) F · fu_early_complete entry-dedup (LRQ §3.7 :155-157; LU §3.8 :190-195) F · credit-metered sizing (Blk §2.6 :198-214) F · parent publication table incl. rob_head, tlb_walk_done (SPLIT per G-7), mb_free_count, st_data_ready_vec RETIRED (Par §3.4 :133-146) F · exec-context call normative (Blk §3.6 :334; Par W2a :54) F · per-uop create_vec_load Q40 (Blk §3.5(b) :325; MB §3.4; LU §0 :27) F. **All F.**

### §12 R1–R4 with named apply-sites
| Ruling | Named sites — verified? | V |
|---|---|---|
| R1 sq_snap pre-own-reserve | Blk §0 `sq_snap` :47/§6.3 :452 — ✓; LU §1.1/§3.9 :200 — ✓; VSQ §2/§3.2/§3.3a :134 — ✓ | F |
| R2 PSQ owns PSQCredits, parent reads | Blk §0 :39/§2.6 :206; PSQ §3.0 :110; Par §2 :86 (FF DELETED); LQS §1.1a :32/:40 | F |
| R3 LRQ allocates at generation; s3 = replay re-enqueue; `free_count ≥ k` prealloc | LRQ §3.1 :97-99 (raise moved to generation); LU §3.1a#3; Par W6a; LQS :32 | F |
| R4 VSQ retire vs free; VSQ:94 fixed to match PSQ:142/§3.8/§2a | VSQ §2 :71/:87, §3.2#1a/1b; PSQ §1.2 :56; Blk §6.2#4/#6 | F |

### §13 R5/R1-AMEND/R6/liveness
| Ruling | Home(s) | V |
|---|---|---|
| R5 visibility-condition registration/release; row-6b park replaced; accepted cost recorded | RAW §0 :19/§3.1#1 :84/§3.2#1 :94; LU §3.4 struck row 6b :159; LRQ §3.2a :108-118; Blk I18 :79; cost in VSQ §0 :16(c), Blk :49 | F |
| R1-AMEND three-conjunct retire gate | VSQ §3.2#1b; PSQ §3.4; Blk I4/:57; Par §3.3 :127/:140 | F |
| R6 SEGMENT ∧ nf=0 hard raise (VectorLSQ §3.1 #1) | VLSQ §3.1#1 :95, §2 :85-89, §6 `test_nf_encoding` :171 | F |
| Liveness invariant (ORB no D-Cache interface; promote-oldest/evict-youngest; monotone proof) | PSQ §3.5 :155, §3.6 :175-178; Blk I18; VSQ §0(d) | F |

### §14 G-1…G-13
| Ruling | Named sites — verified | Sibling-hunt result | V |
|---|---|---|---|
| G-1 deferred fire + vacuous carve-out + strike tlb_miss/§3.3#4 | PSQ §3.9 :208 (generator); RAW §0 :21 + §3.3#4 struck :105; SU §1.2/:67, §3.2#4 :133; VSQ §1.2/:51, §3.2#1b; Blk §6.4a#2 :471 | dedup/RAW/SU/VSQ/Blk all agree on three sites + carve-out | F |
| G-2 VLENB beat + bank map; D-Cache width = VLEN | Blk §2.1 :146/§2.3 :249-250/§3.4 :276; PSQ §1.3 :60, §3.5 :159-160; SU §8; MB §1.1; TB :74 | [g-5] tombstoned everywhere; g-5a closed | F |
| G-3 retire_ready fourth frontier | Par §3.4 :140 ✓; Blk §0 :48/:49, §2.6 :207, §3.6 :335; VSQ §1.2/:49, §3.2#1b; PSQ §1.2/:52, §3.8 :199 | **residue:** PSQ §8 :296 + VSQ §8 :238 `[g-21]` still claim the parent row is missing → C2-1 | F (residue) |
| G-4 RAR owns lifetime; strike "dies with it" ×3 | RAR §0 :19, §3.3#1 :96; LRQ §0 :28, §2 :87, §3.1 :103; VLQ §5 :162 | RAR `deq_not_block` is the sole release law; test row present | F |
| G-5 I16 match-site only | Blk I16; LU §0; Par W3; RAW §3.3#2; SU §0 cited | no "registration eligibility" site survives anywhere | F |
| G-6 nuke = squash+refetch | Blk §3.5(a) :323, §6.1#5/:436, §6.4#3; LU §3.4 row 6 :158; LRQ §3.2a, §3.5 :147; RAW §2 note | stored-VA scoped to live-entry replays everywhere | F |
| G-7 tlb_walk_done split | Par §3.4 :142-143 + §1.2a :39-40; LRQ §1.2/:54, §2 `stale_epoch` :89, §3.6 :151; LU §3.2#4 :133; Blk §3.3/:272, §3.6 :336 | type-error record present; [g-P4] identity flagged (ADR-silent) | F |
| G-8 promoted() folded into visibility | LRQ §3.2 C_SMF :128 (the ruled two-frontier form); Blk §8 record | `promoted(` set-wide = strike records only (grep 4 hits, all meta) | F |
| G-9 ORB data-only entry: no new decrement | PSQ §3.0 :112, §3.2 :122, §3.7 :191; test row :251/:255 | four-mutator exhaustiveness stated | F |
| G-10 credit_return carrier; AMENDED conserving arithmetic [g-20] | VSQ §1.1/:38, §1.2/:47, §3.3#3 :129; PSQ §1.1/:44, §3.7 :191; Par §3.2 order 3 :113; Blk §3.7 | [g-20] registered in PSQ/VSQ/Par §8; conserving composition implemented | F |
| G-11 load record free at execute_vec_load accept | VLSQ §3.2#4 :105, §1.1 :47, §6 :167; LU §3.1a#4 :117; Blk §2.6 :210 | both branches of `test_uop_record_free.py` pinned | F |
| G-12 ordering marks ride Q-5′ pending table | Blk §3.6 :337; LU §1.1/:58, §3.3#1 :138; VLSQ §1.1 :47, §2 :70 | `VecLSQUop` carries none of the five — negative attribution everywhere | F |
| G-13 high-side Nack/xhold/UQ boundary | SU §3.6#2 :165-169, §1.0 :44, §2 :102, §6 :233 | UQ=post-success / xhold=pre-success never overlap | F |

### Consequences section
B-1/H5 (`uop_id`), B-3 (D-1=B + R1), B-5, B-6 (§3.5(a)), B-8, B-9 (`VStdEntries`), B-11 (§2.6) — each superseded-or-re-scoped WITH notes (Blk §8 :565-585). B-13 closed (uop-granular, Blk :60/:482). A-2 closed (per-uop queues, VLQ §0). F-61/F-62 superseded with notes (Blk §1/:104, PSQ §7). Q-2(b)+born-vec_inactive superseded (Blk I1, PSQ §0). SG-5 closed (canWB row :57 — "executed" = barrier_processed for placeholders, VSQ §3.6#4). SG-7 closed (no fence_store bit, Blk :263). SG-8 closed (§2.6 per-uop bounds). **All checkable in the specs — F.**

## 2. Plan-set coverage

| Plan item | Status | Evidence |
|---|---|---|
| Refinement plan-set §0 Gate-0 (12 unapplied §8 edits + Q-6 re-word) | CLOSED | ADR line 162 note; gateABC fixlogs; Blk §8 struck tables |
| §3.1a B-14 ("capped by vl" strike) | DONE | Blk §3.5(a)#1 :307; VLSQ §2 :95 |
| B-15 (TB formula drops `vl`) | DONE | TB §7 :100 ("no `vl` term") |
| B-16 (vecMode fixed at decode) | DONE | VLSQ §2 :78; Blk §3.5(a) :296 |
| §5 Gate-1..4 decisions (D-1, G-1..G-8, HD-1..4, C-6..C-12, B-2, B-9..B-12, A-6, A-12) | DONE or superseded-with-note | each landed in the ruling-by-ruling table above; X-1..X-9 serialization honored by the single-owner/one-carrier forms |
| §7 validation obligations (per-report test list) | LANDED as spec-level obligations | sub-block §6 tables supersede the plan list; e.g. `test_tlbi_park_reissue.py` → LRQ `test_tlbi_stale.py` + `test_spurious_wake.py` (mechanism replaced by stale-on-entry — no silent drop, the replacement is named in LRQ §7) |
| 2026-10-02 plan-set R1–R9 (D1 rebuild, E1–E4, V1–V16) | DONE; V5/R5 per-flow allocation **SUPERSEDED with note** (Blk header :19), V13's LRQ=VLQ tie superseded with note (:21), V12 VStd folded into SU §3.5 with note | |
| Spec-set plan: 15-file inventory, naming rules, no local constants, CRLF=0, test plans at `docs/block_testplan/LSQv2_*_Test_Plan.md` | 14/15 rules held; **test plans: 0 of 15 exist** (re-verified: `ls block_testplan | grep -ci lsqv2` = 0) | Block §4 :371 requires them; response row N flagged it; no supersession note anywhere → **silently unmet plan obligation** (L1-3) |

No other silently-dropped plan item found: every superseded plan ruling (per-flow ranges, Q-2(b), PSQ-slot barriers, paddr2, VLD-NSQ, row-6b park, LRQ=VLQ, st_data_ready_vec, PSQ-position frontiers, ADR 0041 shape) is struck WITH a note at its surviving site — the house convention is honored.

## 3. Fixlog spot-check table

| Fixlog | Claim (sampled) | Holds? | Evidence |
|---|---|---|---|
| textpass-block | `uop_id` one definition: :41 record key, :34 both identities | YES | Blk :34/:41/:309 — no site equates the pairs |
| textpass-block | `allValid` defined at :42 as gloss, PSQ owns ctrl | YES | Blk :42; PSQ §2 :94-96; no `allValid :=` elsewhere (S-family grep = 0 re-verified by read) |
| textpass-block | I16 re-titled "two sites", third dropped w/ G-5 attribution | YES | Blk :77 |
| textpass-block | G-3: `retire_ready` 12 occurrences in Block; fourth frontier in §3.6 | YES | Blk :48/:49/:207/:335/:444/:474/:593 (count ≈12) |
| textpass-block | F-64: uopNum `{1,2,4,8}` clamp added | YES | Blk :140-141 |
| textpass-S-store | PSQ:195 `visibility` gains check-complete clause (a)/(b); "near-equivalent" withdrawn | YES | PSQ §3.8 :200; differential assert in `test_frontiers.py` :254 |
| textpass-S-store | PSQ:193 barrier clause added to `st_addr_ready` | YES | PSQ §3.8 :197 |
| textpass-S-store | G-9: "`grep -c 'and its credit'` in PSQ = 0" | YES-in-substance | 4 grep hits exist but ALL are strike/closure records naming the deleted clause (:112/:122/:255/:277); no live use. The V check was hit-count-worded, not live-use-worded (the same looseness P-family's own F-46 fix warns about) — noted, not a C1 |
| textpass-S-store | SU:80/127 → explicit three-site split; [g-19] two readings | YES | SU §1.2 C1-10a :76-81, §3.2#1b :128 |
| textpass-S-store | SU:132 fault/NC carve-out closes row-O deadlock | YES | SU §3.2#4 :133 |
| textpass-L-load | G-4: three "dies with it" struck; `rar_reg` back-reference | YES | LRQ :28/:87/:103 (2 grep hits = the strike records); RAR §0 :19 |
| textpass-L-load | LoadUnit `uop_idx` 8 occurrences (was 0) | YES | grep count = 8 exactly |
| textpass-L-load | VLQ:117/:184 release re-keyed to visibility | YES | VLQ §3.5 :117, §7 :184; "addresses are ready" = 1 (the strike record) |
| textpass-L-load | C1-4: `state_coalesce` re-keyed per-uop | YES | LU §2 :94/:106 |
| textpass-L-load | F-63 alignment three-way → four-way | YES | LU §3.1#1 :121, test :251 |
| textpass-P-parent | A: RAW:21→22 re-worded; `st_addr_ready_frontier` only strike/diagnostic | YES | RAW :19/:22/:40/:57; live-use = 0 (verified per-hit) |
| textpass-P-parent | C: LQSupport :7/:18 PSQ-owned; "lives in the parent" = 0 | YES | LQS :7/:18/:40/:132 |
| textpass-P-parent | G: W6 split into W6a `generation_alloc` / W6b fate edge | YES | Par :58-59 |
| textpass-P-parent | C1-21: `storeList` → `VSQSize` | YES | SS :24; `SQSize` = 3 (all strike notes) |
| textpass-P-parent | G-3 parent row added; "grep retire_ready in Parent = 6" | YES | Par :16/:36/:140/:169/:215 (≥6) |
| textpass-V-vector | M-1: MB stale filter re-keyed to `entry_id` w/ sibling reason | YES | MB §3.1#1 :80 |
| textpass-V-vector | V-1/V-2: stale `field_idx`/`chunk_idx` flags struck | YES | "does not yet show" = 0 in VLSQ; §8 #9 CLOSED |
| textpass-V-vector | M-5: masked-off-arriving-byte clause deleted | YES | MB §3.1#2 replacement (grep = 0) |
| textpass-V-vector | M-9: beat width aligned to VLENB | YES | MB §1.1; grep VLENB ≈13 |
| R5R6 | R1-AMENDED three-conjunct gate in VSQ/PSQ/Blk | YES | VSQ §3.2#1b; PSQ §3.4; Blk I4 |
| R5R6 | row-6b park STRUCK (LoadUnit) + replaced by nuke | YES | LU §3.4 :159-161; LRQ §3.2a |
| R5R6 | R6 hard raise in VLSQ §3.1#1 | YES | VLSQ :95 |
| R5R6 | ORB-no-drain invariant stated in PSQ §3.5 | YES | PSQ :155 |

**29 claims sampled across 6 fixlogs — all hold in substance.** One V-check (S-store G-9) is hit-count-worded where live-use was meant; no fabricated claim found. Third-wave honesty: **no C1.**

## 4. New findings

- **F1 — the monotone visibility frontier vs. addr-ready eviction of a check-complete store: a released younger load's violation is unrepaired.** PSQ §3.6 allows "full bidirectional swap **including addr-ready evictions**" and evict-youngest ("a new issue may replace the youngest PSQ entry"); Par §3.4 :139-140 publish `visibility_frontier` as **monotone** (re-based only by the I19 min-rule on squash). Sequence: store S STA-fires (site i) → P0–P3 elapses → check-complete → `visibility` passes S → younger load L completes **and releases its RAW registration** (RAW §3.2#1) → a new issue evicts S (legal: addr-ready, youngest) → S is now outside the PSQ while the frontier is **past** it → S re-promotes (site ii fires) → drains. Any load reading memory in the eviction window — including L — is stale and unregistered; the re-promotion fire finds no registrant. This retroactively breaks ADR §5's own pillar ("the address-ready frontier never passes a VSQ entry that has any cflow outside the real PSQ") for the post-release window, and neither [g-22] (framed as fire-count/stickiness only) nor the reader-guard (mid-flight only) nor Par §8's [g-21] (monotonicity "asserted, not proven", no counterexample named) covers it. Fix directions (needs-architect): (a) make a check-complete, frontier-passed entry **eviction-ineligible**; (b) on eviction, treat the entry's VSQ id as a visibility retake — recompute (and let the frontier retreat to it) so later loads re-register, stating the retreat's interaction with RAW §3.2#1's committed-frontier timing keystone; or (c) re-mark released loads on eviction. Text-level statement is possible, but the choice changes the frontier's monotonicity contract — needs-architect.
- **C2-1 — stale cross-family flags contradicting HEAD: `[g-21]` in PSQ §8 :296 and VSQ §8 :238** both state "the parent's publication table still lists the three old frontiers (no `retire_ready` row) … its `st_addr_ready_frontier` row does not carry the barrier clause … the parent's §3.6 `[g-R5-facts]` note still describes the carrier as flagged." All three are false at HEAD: Par §3.4 :137 (barrier clause), :140 (`retire_ready_frontier`), §3.6 :169 ([g-R5-facts] CLOSED). The S-family pass registered the flag; the P-family pass landed the fix; the S-family flag text was never struck — exactly the response doc's failure class (c) "retired text surviving in the sibling file the fix wave did not visit," now inside a *flag*. An editor following [g-21] would re-add a duplicate row. Fix: strike both [g-21] bodies as CLOSED-by-Par-§3.4. **Additionally, `[g-21]` is double-booked**: Par §8 :234 uses the same id for a different item (frontier-monotonicity test obligation). Register-hygiene fix needed.
- **L1-1 — StoreUnit §7 :262 residue:** the C1-10b delta row still says "this block is **one of its two producers**" of `set_executed`, while VSQ §1.1 :40 ("sole store-side producer"), Parent W19 :72 and the S-family STX-02 fix ("the StoreUnit's four store-side fire points are the sole store-side producer") state one producer. Strike the "two producers" wording.
- **L1-2 — VLQ §8 :192 stale cross-family note (ii):** says Block §6.1 step 6 "must take the same F-32 narrowing" — Block :437 already carries it ("so 'failing' here means never-completing only (F-32 narrowing)"). Strike the note.
- **L1-3 — plan obligation unmet:** `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` — required by the spec-set plan's naming table and Blk §4 :371 — 0 of 15 exist (response row N; still true). Needs a note (planned at Batch-1) or the files.
- **Honesty observation (not a C1):** the S-family fixlog's V-checks use hit-count greps in two places ("'and its credit' = 0"; "'PA is moot' → 0 outside the corrective sentence") where live-use was meant — the substance holds in both, but the practice is the one the set's own §7 sweeps (F-45/F-46) retired.

## 5. Faithfulness verdict

| ADR section | Verdict |
|---|---|
| §1 split hierarchy / bank geometry / operand delivery | **PASS** |
| §2 free-list PSQ + credits + masked-off + B-mechanics | **PASS** |
| §2a drain order (K beats, storesInFlight, I4) | **PASS** |
| §3 age matrix | **PASS** |
| §4 forwarding/RAW key + intra-uop guard (G-5 form) | **PASS** |
| §5 ORB | **PASS with F1 seam** (swap legality vs monotone frontier) |
| §6 NSQ | **PASS** |
| §6a load side (VLQ/LRQ/R3/no-NSQ/commit mirror/MB) | **PASS** |
| §7 single address + UQ; §7a naming | **PASS** |
| §8 vector commit (D-1=B, R1-amended, R2, R3, vstart, STD routing) | **PASS** |
| §9 StoreSet | **PASS** (CSR name honestly flagged, ADR-silent) |
| §10 aq/rl/FENCE + AMO package (C-2/3/4/8/9/10) | **PASS** |
| §11 sixteen carry-overs | **PASS** |
| §12 R1–R4 (named apply-sites all present) | **PASS** |
| §13 R5 / R1-AMEND / R6 / liveness invariant | **PASS** |
| §14 G-1…G-13 (named sites + sibling hunt) | **PASS** (C2-1 flag residue on G-3's wake) |
| Consequences (supersession ledger) | **PASS** — every strike carries a note |

**Overall faithfulness: PASS.** Every load-bearing mechanism clause of ADR 0043 §1–§14 has a concrete, consistent home; no ruling is missing, mis-homed, or contradicted; the G-10 arithmetic delta is implemented in its conserving form and registered ([g-20]) rather than silently reinterpreted. The ADR-silent items (ORBSize/NSQSize values, g-1, g-6, g-7, g-9, g-10, g-18, g-19/g-19b, g-22, g-L11…g-L15, g-P4, [M11], g-15, g-17) are all flagged at their owning sites, not silent — the flag discipline held this round.

**Most dangerous remaining seam:** F1 above — the addr-ready eviction of a check-complete store against the monotone visibility frontier (a released younger load's missed violation). It is the one place where two independently-faithful rulings (§5's full swap + §13's monotone frontier) compose into an unrepaired violation window, and no open flag names it.

**Implementation-ready judgement: conditionally yes.** The set is implementation-ready for the scalar and load lanes and for Batch-1 bring-up of the store lane **except** that F1 needs one architect ruling before the ORB eviction policy and the RAW release keystone are coded, and C2-1/L1-1/L1-2 should be struck first (they are one-line text fixes). The ADR-silent flags ([g-2]/[g-3] sizes, g-22's exactly-once rule, g-19's residency notice, g-L14's retranslate transport) are parameterization/mechanism-pick decisions that can land with implementation, provided none is silently decided.

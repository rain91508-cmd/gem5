# Ruling coverage matrix — synthesis backbone (main agent)

Purpose: (a) make sure **every** normative ruling in ADR 0043 has a reviewer that owns it;
(b) be the skeleton the consolidated report's fidelity section is built from.

Reviewer agents:
- **A1** `LSQv2_Block_Spec.md` (normative core)
- **A2** parent + VSQ + VLQ
- **A3** PSQ + StoreUnit + StoreSetCL
- **A4** LoadUnit + Replay
- **A5** RAW + RAR + LQSupport
- **A6** VectorLSQ + MergeBuffer + Testbench
- **A7** set-wide coherence (W-row seams, re-key survivors, name collisions, live-open census, citations)
- **A8** plan-sets + ADR self-consistency
- **A9** quality (self-containment, clarity, reader-level coherence)

## §1–§11 (original design narrative)

| Ruling | Subject | Primary homes | Owner |
|---|---|---|---|
| §1 | split hierarchy; bank geometry; cflow coalescing; one beat/cflow; operand delivery (B-6) | VectorLSQ, LoadUnit, StoreUnit, PSQ, Block §2 | A6, A4, A3 |
| §2 | PSQ free-list; dispatch reservation; STA-time release; masked-off flows allocate nothing; B-mechanics carried | PSQ, VSQ, StoreUnit, Block | A3, A2 |
| §2a | drain order (VSQ program order, K beats) | PSQ, VSQ | A3, A2 |
| §3 | age matrix over VSQ ids; linked entries; link head | PSQ, VSQ | A3, A2 |
| §4 | uniform line+bitmap key; intra-uop guard; RAW line granularity | PSQ, RAW, LoadUnit | A3, A5 |
| §5 | ORB: smart extension; bidirectional swap; visibility frontier; reader-guard | PSQ, VSQ, parent | A3, A2 |
| §6 | NSQ: vector-only non-scheduling queue | VSQ, PSQ, parent | A2, A3 |
| §6a | load-side redesign: VLQ per-uop; LRQ per-cflow; load commit mirrors R1–R3; per-uop gates; MB unchanged | VLQ, LRQ/Replay, LoadUnit, MergeBuffer | A2, A4, A6 |
| §7 | single address/entry; cross-line = 2 cflows (R4); vector unaligned RAISES | PSQ, LoadUnit, StoreUnit, Block | A3, A4 |
| §7a | nsLsElem / psLsElem naming | set-wide | A1, A3 |
| §8 | vector commit: D-1=B, R1 head-early drain, R2 drain-then-trap, R3 post-vstart cancel, vstart 3-case, STD routing, STD-before-STA | VSQ, PSQ, StoreUnit, Block §6 | A2, A3 |
| §9 | StoreSet/MDP under cflows; CSR-gated vector LFST; per-uop entries | StoreSetCL, Block §2.3 | A3 |
| §10 | aq/rl/FENCE under cflows: VSQ-only placeholders (+6 companions); VSQ-id frontiers; AMO-DRAIN; retention package; AMO mechanism C-2/C-3/C-4/C-8/C-9/C-10/C-6/C-7 | VSQ, PSQ, LoadUnit, StoreUnit, RAW | A2, A3, A4, A5 |
| §11 | v1 carry-overs: TLBI stale+epoch; violation class-pending; addressed CBOs; scalar misaligned; admission credit-edge; cflow Nack retry; fu_early_complete; credit-metered sizing; parent publication table; exec-context call; per-uop create_vec_load | PSQ, RAW, RAR, Replay, parent, LoadUnit | A3, A5, A4 |

## §12 Gate-2 rulings R1–R4

| Ruling | Subject | Homes | Owner |
|---|---|---|---|
| R1 | `sq_snap` excludes own reserves; forward window empty | Block §3.5(a)/§6.3, LoadUnit §1.1/§3.9, VSQ §2/§3.2 | A2, A4 |
| R2 | PSQ owns `PSQCredits`; parent reads it; no parent FF | PSQ, parent, LQSupport §1.1a | A2, A3, A5 |
| R3 (+AMD) | LRQ alloc at generation; `generation_alloc` returns `lrq_idx` | LRQ, LoadUnit §1.2/§2 | A4 |
| R4 (+AMD) | VSQ RETIRE vs FREE/DEALLOC; two pointers; ring-distance bound | VSQ §3.2/§3.3(b), PSQ §3.5/§3.8, Block I19 | A2, A1 |

## §13 R5/R6

| Ruling | Subject | Homes | Owner |
|---|---|---|---|
| R5 | visibility hold unified; R1 amended (PSQ-resident ∧ check-complete); row-6b park replaced; nuke = squash+refetch | LoadUnit §3.4/§3.5, RAW §2, PSQ, StoreUnit | A4, A5, A3 |
| R6 | `SEGMENT ∧ nf=0` hard-raise | VectorLSQ §3.1 #1 | A6 |
| liveness | ORB cflows cannot drain; promote-oldest; monotone | PSQ, VSQ | A3, A2 |

## §14 G-1…G-13 (+ amendments)

| Ruling | Subject | Homes | Owner |
|---|---|---|---|
| G-1 (+AMD) | third RAW fire site; deferred fire; vacuous-complete; age-key re-key | PSQ §3.9, RAW, StoreUnit | A3, A5 |
| G-2 | cflow beat + `VLENB` field + bank map; D-Cache width = VLEN | Block, TB | A1, A6 |
| G-3 (+AMD) | `retire_ready_frontier`; settled escape | parent §3.4, PSQ §3.4/§3.8, VSQ §3.2 | A2, A3 |
| G-4 | RAR owns registration lifetime | RAR, LRQ | A5, A4 |
| G-5 | intra-uop guard = match-site-only | PSQ §3.3, RAW §3.3, Block I16, LoadUnit §0 | A3, A5, A1 |
| G-6 | nuke = squash+refetch (fresh LRQ entry) | LoadUnit §3.4/§3.5, RAW §2 | A4, A5 |
| G-7 | `tlb_walk_done` splits into two carriers | parent, LRQ §2/§3.2 | A2, A4 |
| G-8 | `C_SMF` wake = drain ∨ visibility; delete `promoted()` | PSQ §3.6 | A3 |
| G-9 | ORB data-only entry: no new decrement | PSQ §3.0/§3.2/§3.7 | A3 |
| G-10 (+AMD) | cancel-return carrier (→ superseded by §15 R1) | PSQ §3.7, VSQ §1.2 | A3, A2 |
| G-11 (+§15 R5) | uop record free at accept (VectorLSQ record ONLY) | VectorLSQ §2, LoadUnit §2 | A6, A4 |
| G-12 (+AMD) | ordering-mark carrier = PARENT's pending table | parent §2, Block §3.6, LoadUnit §1.1 | A2, A4 |
| G-13 | SUPERSEDED by §15 R4 (UQ deleted) | — | A3, A8 |
| G-3 AMD | `retire_ready` settled escape | as G-3 | A2, A3 |
| F1-B/[g-22] | RAW fire once per (cflow, epoch); re-fire on re-promotion | StoreUnit §3.2, PSQ §3.6/§3.9, RAW §3.3 | A3, A5 |
| R4 AMD | no-aliasing rests on ring-distance bound | VSQ §3.3, Block I19 | A2, A1 |
| R3 AMD | `generation_alloc` returns `lrq_idx` | LRQ §1.1/§2, LoadUnit §1.2/§2 | A4 |

## §15 R1–R5

| Ruling | Subject | Homes | Owner |
|---|---|---|---|
| R1 (+§20 M2) | PSQ computes cancel return; `reserve_credits` keyed by `vsq_id` | PSQ §1.1/§2/§3.0/§3.7, VSQ §1.1, parent W1 | A3, A2 |
| R2 | zero-participation load uop completes vacuously | MergeBuffer §3.2, VLQ §3.5 | A6, A2 |
| R3 | `DTLBPorts = 7` | Block §2.2/§2.6 | A1 |
| R4 | cross-line scalar store = 2 cflows; UQ DELETED; `nsLsElem=2` | Block §0/§4/§11, StoreUnit §2/§3.6, PSQ §2/§3.5 | A1, A3 |
| R5 | G-11 scoped to VectorLSQ record only | VectorLSQ §2, LoadUnit §2 | A6, A4 |

## §16 g-* batches 1–2

| Ruling | Subject | Owner |
|---|---|---|
| g-P5 | `uop_drained(tid, vsq_id)` new parent W-row | A2, A3 |
| g-1/g-P6 | pacing pair: 1 cflow/cycle; `alloc_width=MaxFlowNum` ×3 sites | A5, A2, A3 |
| g-15 | element→cflow map builder = StoreUnit STA | A3, A6 |
| g-16 | new `W4a` for entry-driven `translate_req` re-issue | A2 |
| g-PE | `reader_guard` PSQ-internal; ADR-0022 tag `idx`=vsq_id | A3 |
| g-L15 | `mb_index` + vector `lq_idx` ride `execute_vec_load` | A4, A6 |
| g-cc-split | two ordinary tags; `DTLBPorts=7` holds | A5, A1 |
| g-V6 | below-`vstart` uop skips value write | A6, A4 |
| g-L11 | 5th frontier `data_ready_frontier`; `C_FF` re-key | A2, A3 |

## §17 g-* batches 3–4 + singletons

| Ruling | Subject | Owner |
|---|---|---|
| sizing | `ORBSize=PSQSize/4`, `NSQSize=MaxFlowNum`, `VecUopEntries` (→DELETED §20), MaxThreads, VLEN tiers | A1 |
| g-22 | StoreSet sizes in Block §2.2 | A1, A3 |
| g-11 | `sc_released`/`non_spec_release` fully retired | A5 |
| g-13 | VSQ head walk owns R2/R3, computes `elem` | A2 |
| g-17 | two-event ORB data-only free rule + test | A3, A6 |
| g-19b | safe per-slot mixed hit/Nack reading | A5 |
| g-L13 | delete `rar_reg` | A5 |
| g-V7..g-V10 | MB/V16 rules | A6 |
| g-V4 | `set_store_delivery_done(tid, uop_id)` | A3, A6 |
| g-V5 | operand tuple on the pending table | A2 |
| g-P4 | `tlb_walk_done` epoch LEVEL + `stale_epoch` | A2, A4 |
| g-P9 | `EEW=64` domain in `UNIT_STRIDE_WHOLE` | A1 |
| g-P7 | `free_store(tid, vsq_id)`, row 8b | A2 |
| g-P2 | `updateLFST`→`mark_store_addr_ready`; `sq_idx`→`vsq_id` | A3 |
| g-18 | `barrier` widening of frozen `execute_store_addr` | A3 |
| g-L14 | `retranslate` 1-bit on `reissue_out` | A4 |
| g-L12 | element→byte-key map re-derived from `mb_index`+`bank_map` | A6, A4 |
| g-frag1 (+§20 M5) | store-side `is_frag1` = line index | A3, A1 |
| g-21 | `test_frontier_monotone.py` accepted | A1, A2 |
| g-testplan | 15 testplan files deferred (stated) | A8 |
| register integrity | double-booked ids; tombstone `g-8`; 6 disagreers | A8 |

## §18 the three closing rulings

| Ruling | Subject | Owner |
|---|---|---|
| g-9 | `slvpredctl.VEC_LFST_ENABLE` = bit 9, reset 0; static config input | A3, A1 |
| `accept_vec_uop` | naming convention, both names kept | A6 |
| g-store-pc-carrier | PSQ fires present `vsq_id`; StoreSetCL resolves `pc` | A3, A5 |

## §19 the two final rulings

| Ruling | Subject | Owner |
|---|---|---|
| g-7 | `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))`; contract; test row | A2, A1 |
| g-10 | `barrier_processed` setter rides the rob-keyed ROB-head walk | A2 |

## §20 the 2026-10-07 six-review grill

| Ruling | Subject | Homes | Owner |
|---|---|---|---|
| M1 | pre-STA vacuity: `sta_done` conjunct on both retire facts | Block §0, PSQ §3.1a/§3.4/§3.8, parent §3.4 | A1, A3, A2 |
| M2 | `reserve_credits` keyed by `vsq_id` | PSQ §1.1/§2/§3.0/§3.7, VSQ §1.1, parent W1 | A3, A2 |
| M3 | VSQ free's second trigger (placeholder) | VSQ §3.2 #1a/§3.6 #4, PSQ §3.5 | A2, A3 |
| M4 | uop shape on both vector execute ports | Block §3.5(a), LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1 | A1, A4, A3, A6 |
| M5 | `is_frag1` as cross-line line index | StoreUnit §3.1 #3/§3.6 #2, Block §2.1/§2.3 | A3, A1 |
| M6 | `write_addr` per-cflow; credit release re-homed | PSQ §1.1/§3.1/§3.2, StoreUnit §3.1a/§3.2, Block §2.3 | A3, A1 |
| W4a/W4b | attribution reconciled; `W4b` owns both PSQ-side RAW fires | parent §1.2b, StoreUnit §1.2/§3.2, PSQ §1.3/§3.6/§3.9, VSQ §8 | A2, A3 |
| ORBSize | §17's formula is the size; §2.3's sentence is the rationale | Block §2.2/§2.3/§2.4/§2.6, ADR §2.3 | A1, A8 |
| UQ tombstone | UQ tombstone reaches the ADR (3 places) | ADR §7/§11/§14 G-13 | A8 |
| case collisions | `G-n` vs `g-n`; 55→54 arithmetic | ADR Status ¶, §16 | A8 |
| `mdp_wakeup` | field = `vsq_ids` | parent W14, LRQ §1.2, StoreSetCL §1.2 | A2, A5 |
| record split | `uops[]`→`ls_insts[]`; `VecUopEntries` DELETED; 3-way split | VectorLSQ, Block §2, IQ (requirement) | A6, A1 |
| `elem_to_cflow` | per-entry, in the PSQ/ORB data buffer | PSQ, VectorLSQ, Block, StoreUnit | A3, A6 |
| `xlate_epoch` | STORED on the PSQ entry | PSQ | A3 |
| stale export | PSQ exports `stale_count`/`has_stale` | PSQ, parent W16 | A3, A2 |
| link list | `next`/`link_next` + `link_head` explicit state | PSQ, VSQ | A3, A2 |
| `entries[i].fault` | KEPT; producer = uop completion/fault path | VSQ | A2 |
| `mark_store_addr_ready` | shrinks to `(vsq_id)`; `ssid`/`storeSetHit` deleted | StoreSetCL §3.3, StoreUnit | A3 |
| NSQ head priority | admission gains the head-first term | PSQ, VSQ, Block §3.1 | A3, A2 |
| LRQ `scheduled` | set at generation, cleared at s3 fate | LRQ, LoadUnit | A4 |
| MB `has_mask` | one field with `has_exec_context`; loser re-arbitrates | MergeBuffer | A6 |
| ring-distance | constructed (lemmas land; assert + named residual) | VSQ §3.3b/§8, Block I19 | A2, A1 |
| `nuke_out` | store operand = `store_vsq_id` | RAW §1.1/§3.4/§6, StoreSetCL §3.2 #0, parent W7 | A5, A3, A2 |
| `write_data` | signature = PSQ §1.1's | PSQ §1.1, StoreUnit callers | A3 |
| closing note | delivery unit = per-ruling checklist + 2 gates | process (ADR) | A8 |

## Coverage check

Every ruling above has ≥1 owner. Cross-cutting (A7, A9) and plan-set/ADR (A8) have no
ruling ownership by design — they own the *relations* and the *process artifact*.

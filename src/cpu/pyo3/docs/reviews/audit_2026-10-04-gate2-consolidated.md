# Gate-2 Consolidated Audit Record — v2 spec set vs ADR 0043 (2026-10-04/05)

**Scope:** the complete LSQv2 spec set (15 files) audited and edited against ADR 0043 (Q1–Q40 rulings) in two waves: Wave 1 (Block spec alone — vocabulary authority) + Wave 2 (four parallel family agents on disjoint files: S = PSQ/VSQ/StoreUnit, L = VLQ/LRQ/LoadUnit, V = VectorLSQ/MergeBuffer, P = parent/LQSupport/RAR/RAW/StoreSet/TestbenchInjection). All edits are translations of ruled ADR content; every ADR-silent point was FLAGGED, never invented. Docs-only; nothing committed.

**Per-family audit tables (the authoritative row-level records):**

| Family | Audit table | Rows | C / M / S / A |
|---|---|---|---|
| Wave-1 Block | `docs/reviews/audit_2026-10-04-gate2-block.md` | 54 | 19 / 21 / 12 / 4 |
| S (store) | `docs/reviews/audit_2026-10-04-gate2-S-store.md` | 49 | 22 / 15 / 12 / — |
| L (load) | `docs/reviews/audit_2026-10-04-gate2-L-load.md` | 38 | 10 / 16 / 8 / 4 |
| V (vector) | `docs/reviews/audit_2026-10-04-gate2-V-vector.md` | 33 | 12 / 7 / 8 / 6 |
| P (parent/support) | `docs/reviews/audit_2026-10-04-gate2-P-parent-support.md` | 46 | per-file counts inside |
| **Total** | | **220** | |

**Main-agent cross-consistency sweep (post-Wave-2, verified mechanically):**
1. **CRLF=0 on all 15 specs** (verified per file).
2. **Superseded-term stragglers classified** — every remaining occurrence of `numLsElem`, `st_data_ready_vec`, `mark_range_committed`, `set_can_wb_range`, `vec_inactive`, `paddr2`, `reg_offset`, `flow_map`, `is_fence_store` is a supersession note, a definition-by-repurposing (`nsLsElem` = "XS's numLsElem repurposed"), a retired-port strike-through table row, or the **frozen v1 `insert_store` signature** (`is_fence_store` is a frozen port arg and must stay). No live normative uses found.
3. **Cross-family port-name integrity:** VLQ's W5 edge (`mark_range_committed` → per-uop `mark_committed`) — VLQ, parent W5, and MergeBuffer §1.2 all updated consistently (L flagged the MB §1.2 concern; verified fixed by V's pass). `alloc_slot` carries `entry_id` (not `range_echo`) end-to-end across VectorLSQ → MergeBuffer.
4. **g-15 (cflow-computation boundary):** Block §4 assigns cflow formation to VectorLSQ while StoreUnit §3.1a performs it at STA s0 — **flagged by S; NOT reconciled silently.** The substantive content agrees (STA s0 computes cflows from the execute-port operands; VectorLSQ latches the uop record and does not emit bundles); the discrepancy is the Block §4 inventory's attribution wording. **Routed to the gap list for the architect.**

## Consolidated gap list (ADR-silent; awaiting architect ruling — do not treat as resolved)

| # | Gap | Raised by | One-line statement |
|---|---|---|---|
| g-1 | `FlowIssueRate` fate | Wave-1 (L depends) | Does the knob survive the cflow era (pacing cflow generation), or is it subsumed by `VLoadPorts`/LRQ-full backpressure? |
| g-2 | `ORBSize` value | Wave-1 | No value/derivation (dispatch→STA window sizing). |
| g-3 | `NSQSize` value | Wave-1/P | No value/derivation. |
| g-4 | VLEN-tier values | Wave-1 | The tiered-config table's derived sizes above VLEN=128 (formula vs. explicit numbers). |
| g-5 | cflow beat payload width | Wave-1/S/P | The dcache beat carries ≤VLEN bytes + bankaddr vs the frozen 64-bit `StoreToDCacheReq.data` — a frozen-port question (F-1 class). |
| g-6 | UnalignQueue high-side `memoryType` | Wave-1/S | F-62's need survives the supersession: which type does the high-side beat carry? |
| g-7 | `bc_free_sq_entries` under credit metering | Wave-1/P | What count does the parent publish now (credits? PSQ-free? both)? |
| g-9 | Vector-LFST CSR name/address | Wave-1/P | Unnamed custom CSR. |
| g-10 | `barrier_processed` setter | Wave-1/S | The setter form (v1's `fence_complete` is dead; `non_spec_release` superseded — who writes the VSQ flag?) |
| g-11 | `sc_released`/`non_spec_release` disposition | S | The residual of the superseded release path — full retirement vs a renamed form. |
| g-12 | Scalar line-crossing RAW/forward coverage | S | Does the high-side (UQ) half participate in RAW/forwarding, or is it ordered by drain only? |
| g-13 | R2/R3 trap-fire owner + `elem` calculator | S | Who computes `vstart = uop_idx·(VLEN/EEW)+elem` and fires the trap (VSQ? parent? Commit?). |
| g-14 | `sq_phys_idx` vs VSQ-id re-key | S | `amo_rec`/`sc_rec`/the Q-5′ table keys — S re-keyed to VSQ ids per Q27; ADR kept the old name. Ratify. |
| g-15 | VectorLSQ-vs-StoreUnit cflow boundary | S | Block §4's attribution wording vs StoreUnit §3.1a's STA-s0 compute (substance agrees). |
| g-V1 | Load-record free condition | V | The ADR's wording lacks the load-side free-condition form. |
| g-V2 | Uop-record free-condition wording | V | "loop-end ∧ all-STA-acked" is undefined without a loop; B-10's full form applied, needs ratification. |
| g-V3 | `VecUopEntries` sizing | V | No value/derivation (parity default 8 conflates uopNum with in-flight uops). |
| g-V4 | STA-ack/STD-trigger interface surface | V | The exact call shape for the ack/trigger edges. |
| g-V5 | W2→STA/LDU operand transport | V | Cross-family: how the operand set physically reaches STA/LDU (Block §3.5 vs the IQ path). |
| g-V6 | **Q40 re-write-vs-skip pin** | V | Below-`vstart` uop re-issue: re-write the vd value or skip the write (scoreboard edge only)? **The one the architect explicitly deferred.** |
| g-V7 | Whole-chunk × first-fault interaction | V | `vlm/vlr`-class uops under V16 truncation. |
| g-V8 | `seqnum` producer on the vector completion path | V | The frozen-signature pass-through's producer. |
| g-V9 | Multi-uop `vl_new` carrier | V | `vleff` across uops (per-uop `vl_new` vs one instruction-level value). |
| g-L11 | **C_FF wake key** | L | Q38 retired `st_data_ready_vec` for C_MA, but C_FF's wake is also data-ready keyed — L declared the conservative drain-keyed form pending ruling. |
| g-L12 | LRQ entry field set | L | Beyond the ruled minimum (resolved addr + mb_link): stored byte-key map vs re-derive from the bank map. |
| g-P1 | ORB linked-list primitive boundary | P | LQSupport's FreeList vs the ORB's per-thread age-ordered linked list — the exact primitive split. |
| g-P2 | F-32 `updateLFST` rename | P | Still unruled (flagged, not applied). |
| g-P3 | Age-matrix home | P | PSQ-spec-owned (cross-ref'd from LQSupport) — ratify the home. |

## Verdict

The spec set is now **cflow-era consistent end-to-end**: 220 audited divergences resolved across all 15 files with supersession notes at every strike, the load/store symmetry realized (VLQ↔VSQ per-uop, LRQ↔PSQ+ORB per-cflow), and the frozen v1 port surface untouched. The 29 ADR-silent gaps above are the complete open list — none blocks Batch-1 Lane-A tests (LQSupport/VLQ/RAR/RAW are Gate-2-clean); the g-5/g-6/g-10/g-11 cluster touches the frozen-port/CBO surface and should be ruled before the S-family §6 tests are authored.

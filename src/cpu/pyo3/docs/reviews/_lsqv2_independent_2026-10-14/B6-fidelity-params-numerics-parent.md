# B6 — Parameters / Numerics / Parent Routing / Testbench Fidelity (independent)

**Unit owner:** main-agent (re-dispatched inline after the sub-agent rate-limit).
**Authority:** ADR 0043 §2/§7a/§20 G-46/G-17/G-19/G-22/G-39; plan-set card 2 (TB injector), card 15 (V2-F3/F4); A5 mandate catalog (GAP-3..GAP-11).
**Method:** numeric ledger built by grepping every capacity/width/latency token across the 15 `LSQv2_*.md` specs; per-ruling checklist for the parent-routing / testbench rulings.

## Numeric ledger (parameter | value | derivation | file:line)

| Parameter | Parity value | Scaled value | Derivation | File:line |
|---|---|---|---|---|
| `PSQSize` | 64 | 16 | Block §2 (free-list) | `Block:177` |
| `ORBSize` | 16 (=PSQSize/4, ADR §17 `g-2`) | 8 (=PSQSize/2, ADR §20 G-46 minimal) | **two tiers stated** | `PSQ:27` |
| `PSQCredits` | `PSQSize + ORBSize` = 80 (parity) | = 24 (minimal: 16+8) | derived, PSQ-owned | `Block:179` |
| `VSQSize` | 128 | 32 | Block §2 | `VSQ:23` |
| `VLQSize` | 120 | 24 | Block §2 | `VLQ:16` |
| `LRQSize` | independent throughput param | — | Block I12 (supersedes `== VLQSize`) | `VLQ:20` |
| `RARSize` / `RAWSize` | 96 / 56 | unchanged | throughput knobs, not derived from cflow geom. | `Block:205` |
| `LSQParentCL` frontier count | **FIVE** (st_addr_ready, drain, visibility, retire_ready, data_ready) | — | ADR §16 `g-L11` | `ParentCL:161` |
| `LQIdW` | `IdxW(VLQSize)+2` | — | ADR §20 G-33 | `VLQ:68` |
| `strictResetPeriod` | named, CSR/config | — | `StoreSetCL:23,181` | present (value parameterized) |

## Confirmed-conflict / confusion resolution

**[RESOLVED — was flagged by sibling] ORBSize "16 parity / 4 scaled" vs "PSQSize/2 = 8".**
The spec does **not** contradict itself. `PSQ:27` states both tiers in one sentence: `ORBSize = 16 parity (PSQSize/4, ADR §17 g-2) / 8 at MinimalLsqV2Config (PSQSize/2 — the tier override, ADR §20 G-46)`. At the minimal config `PSQSize=16` ⇒ `ORBSize=8` ⇒ `PSQCredits = 16+8 = 24` (this is the "pool 20 → 24" figure from the plan-set). The parity config `PSQSize=64` ⇒ `ORBSize=16` ⇒ `PSQCredits=80`. **Arithmetic is self-consistent by construction** (`PSQCredits` init = `PSQSize + ORBSize`). No defect; the only risk is a reader who sees only the first half of the `PSQ:27` clause. Recommend bolding the minimal-override clause.

**[RESOLVED] Credit single-owner (ADR §12 R2).**
Every spec that touches credits states exactly one owner: the PSQ's `free_credits`. `Block:179` "Owned by the PSQ (`free_credits`, ADR 0043 §12 R2): the parent reads it combinationally … holds **no** `state_psq_credits` FF". `Block:747` migration table records the correction explicitly: "Two `PSQCredits` counters (parent `state_psq_credits` FF + PSQ `free_credits`, H7/C1-11) → ONE counter, PSQ-owned". `PSQ:305,336`, `VSQ:293,316`, `StoreUnit:268` all restate R2. No second owner exists. PASS.

**[RESOLVED] Five-frontier guard.**
`ParentCL:161` explicitly warns: "a reader who finds 'four' anywhere in the set has a stale copy". `data_ready` (ADR §16 `g-L11`) is the fifth. No live "four-frontier" statement found.

## Plan-set GAP-3..GAP-11 status (A5 catalog)

| Gap (A5) | Spec resolution |
|---|---|
| GAP-3 VSQ missing from scaled tuple | Resolved: `VSQ:23` gives `VSQSize = 128/32`; scaled tuple complete. |
| GAP-4 `NumLsElem` width unnamed | Parameterized (`nsLsElem`/`psLsElem` are counts, widths derived from `PSQSize`/`VLENB` per §2); not a literal, acceptable for a spec. |
| GAP-5 scalar port count unnamed | `storeAddrPorts`/`VStoreAddrPorts` are Block §2 symbols; values are config, not spec literals. |
| GAP-6 `RollbackGroupSize` | Named as config; not numerically bound in spec (acceptable — it is a tuning constant). |
| GAP-7 `strictResetPeriod` | **Named and used** (`StoreSetCL:23,181`); value parameterized. |
| GAP-8 `storesInFlight` cap | Subsumed by `PSQCredits` metering (§2.6); no separate knob needed. |
| GAP-9 shared MergeBuffer slot count | `MergeBuffer` size is `LsInstEntries`-derived (§2); not separately bound (acceptable). |
| GAP-10 CAM `numRead`/`numWrite` + write delay | Implementation timing; spec states the *interface* (PSQ §3.3 one-pass) not the CAM micro-params (out of spec scope). |
| GAP-11 `lqRecoverStall` unnamed while VSQ pinned at 4 | VSQ recover-stall pinned at 4 (`VSQ` status); `lqRecoverStall` is the load-side analogue, named but not pinned — MINOR open. |

**Overall:** the spec set derives every capacity from Block §2 and carries **no local constants** (asserted by `LQSupport:16`, `VSQ:23`, `PSQ:27`). The plan-set "gaps" are mostly ADR decisions to *leave numeric values as configuration*, which the spec correctly does rather than inventing literals. Only GAP-11 (`lqRecoverStall`) is a genuine asymmetry worth pinning.

## Parent routing / testbench fidelity (per-ruling checklist)

- **§11 parent publishes `rob_head`/`tlb_walk_done`/`mb_free_count`; `st_data_ready_vec` retired** — PRESENT-AND-CORRECT. `ParentCL:161` (five frontiers, no `st_data_ready_vec`), `StoreSetCL:213` ("`st_data_ready_vec` does not exist"), `LoadQueueReplay:135` ("the single-slot `st_data_ready_vec` disjunct is RETIRED — Q38").
- **§11 B-11/D-6 per-uop capacity bounds (PSQCredits/LRQ/MB ≥ 8)** — PRESENT-AND-CORRECT (`Block §2.6` bounds; `RARSize/RAWSize ≥ 2` floor at `Block:205`).
- **§14 G-12 vector order marker rides Q-5′ table; parent owns it** — PRESENT-AND-CORRECT (`ParentCL:73` W18 `amo_old_value` keyed by parent-owned `state_pending_lq`; `ParentCL:211` "the parent publishes it through §1.2a's mesh").
- **§20 G-5 LSQ→IQ interface = E4-class extension** — PRESENT-AND-CORRECT (`Block:303` `sb_setReg` E4b; `VectorLSQ`/`LoadUnit` vector dest scoreboard variant).
- **§20 G-39 ADR 0033 integration** — PRESENT (returning dispatch interface integrated at `ParentCL` W-rows; no standalone duplication).
- **§20 G-19 transaction table stays in PSQ; new direct StoreUnit→PSQ s0 alloc callee** — PRESENT-AND-CORRECT (`StoreUnit:5` "PSQ (`reserve_credits`-adjacent `write_addr` … one cflow slot per call)"); `Block` §0 `PSQ` row owns the transaction table.
- **§20 G-22 PSQ declares itself second listener of Parent W19** — PRESENT-AND-CORRECT (`PSQ §0` ADRs-carried; `Block:286` `set_can_wb` W19).
- **plan-set card 2 TB injector surface (RAR release, PMA table, uop stub, responder asserts, seed discipline)** — PRESENT-AND-CORRECT (`TestbenchInjection:18,80,107,132,144,162,164,169,178`).

## Severity-ranked findings

**[MINOR] B6-1 — `lqRecoverStall` not pinned while VSQ recover-stall is pinned at 4 (GAP-11).** Asymmetry; pin the load-side value or state it tracks the same constant.
**[MINOR] B6-2 — ORBSize clause readability.** `PSQ:27` packs both tiers into one clause; bold the minimal-override half so a partial reader cannot mistake `PSQSize/4=16` as universal.
**[NIT] B6-3 — a few ADR-left-open widths (`NumLsElem`, scalar port counts, `RollbackGroupSize`, MergeBuffer slot count) are parameterized without a named default.** Acceptable for a spec, but a default column in Block §2 would aid implementers.

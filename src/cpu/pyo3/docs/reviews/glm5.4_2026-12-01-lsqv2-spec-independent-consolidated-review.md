# LSQv2 Spec — Independent Consolidated Review (2026-12-01)

| | |
|---|---|
| **Reviewer** | WorkBuddy (single main agent, no sub-agents) |
| **Scope** | All 15 `LSQv2*.md` files under `src/cpu/pyo3/docs/block_spec_cl/` (5,426 lines, 2.96 MB) |
| **Independence** | No file under `docs/reviews/` (or any other reviewer's output) was opened or read. Only file *names* were listed to locate the review folder. Conclusions below are derived solely from the spec set plus one on-disk census of the implementation/test tree. |
| **Command environment** | All commands executed in WSL (`wsl.exe -- bash -lc`), project root `/home/cp/gem5`; the report was written through the Windows path and verified in WSL. |
| **Review dimensions** | (1) consistency, (2) clarity, (3) self-containment, (4) logical coherence, (5) functional correctness, (6) hardware implementation friendliness, (7) performance / cost improvement suggestions |
| **Line references** | `File:line` refers to the current on-disk text (e.g. `PSQ:164` = `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` line 164). Abbreviations: BLK=Block_Spec, PAR=LSQParentCL, PSQ, RAW, RAR, LRQ=LoadQueueReplay, LU=LoadUnit, SU=StoreUnit, MB=MergeBuffer, SS=StoreSetCL, VEC=VectorLSQ, VSQ, VLQ, TB=TestbenchInjection, LQS=LQSupport. |

---

## 1. Executive summary

### 1.1 Verdict per dimension

| Dimension | Verdict | Key basis |
|---|---|---|
| **Consistency** | **Mixed — 2 HIGH, ~9 MEDIUM cross-file conflicts** | The core R5/M1 retire-gate story is now stated coherently in three homes (BLK §0, PSQ §3.8, PAR §3.4). But two defects survive amendment sweeps: the RAW settle-pulse attribution gap (H-1) and the StoreSet cold-start contradiction (H-2). Several sub-blocks still carry text that the Block-level rulings struck (M-2, M-3, M-4). |
| **Clarity** | **Poor (structural)** | 929 lines exceed 1,000 characters, 327 exceed 2,000, the longest is 15,233 chars (LRQ). 250 `STRUCK`, 125 `SUPERSEDED`, 1,058 `RULED`, 2,465 dated stamps. Amendment history is inlined inside normative sentences; 11 `****` and 47 `( —)` strike artifacts remain. Rules are correct but hard to extract. |
| **Self-containment** | **Not self-contained by construction** | The authority order (BLK:17) puts ADR 0043 above the Block spec; ADR 0058 and dozens of "§20 G-n" rulings are normative and live outside the set. Ten external dependencies and two open assumptions (BLK:991–992). I8 (red tests first) is explicitly PENDING (BLK:94). |
| **Logical coherence** | **Good at the mechanism level; two genuine contradictions** | Credit conservation (PT01, PSQ §3.0), the six-frontier discipline, and the squash mark/async-free model are coherent and well argued. H-1 and H-2 are real logical breaks, not wording. |
| **Functional correctness** | **Plausibly correct on paper except H-1** | No implementation exists (`pymtl3/o3/lsq_v2/` absent; only 2 of ~296 named tests on disk). The paper design closes the R5 vacuity hole, the ORB deadlock, and the commit race — but H-1 reopens the R5 hole through a different door (settle mis-attribution after replay-free). |
| **Hardware friendliness** | **Moderate — implementable, with several avoidable costs** | Positives: serial-number age keys, free-list PSQ, one credit counter, clear-at-admission doctrine, registered frontiers, fixed-latency RAW pipeline. Negatives: seven per-cycle prefix folds with ring rotation, same-pass replay search, full-Instruction NSQ holders for every store, 7-wide DTLB, wide PSQ/LRQ entries, and several mechanisms whose O(1) hardware form is unstated (M-5). |

### 1.2 Findings index

| ID | Severity | Dimension | One-line | Evidence |
|---|---|---|---|---|
| H-1 | **HIGH** | Correctness | RAW settle pulse carries no slot identity; a replay-freed slot reallocated inside the 3-cycle window inherits a false `raw_check_settled` → R5 hole reopens | RAW:62–63; PSQ:164; PSQ:214; PSQ:180 |
| H-2 | **HIGH** | Coherence / perf | StoreSet can never train from reset: a store enters `storeList` only on an SSIT hit, but training requires it to be in `storeList` | SS:99 vs SS:108, SS:113 |
| M-1 | MEDIUM | Consistency | VLQ depth 120 is not a power of two, yet `lq_idx` is defined as a sequence number whose low 7 bits are the slot index | BLK:149; VLQ:95 |
| M-2 | MEDIUM | Consistency | "Post-take" head-priority form survives in Parent and VectorLSQ after being struck by the U-002 jump-over fix | PAR:52; VEC:116 vs BLK:82, PAR:263 |
| M-3 | MEDIUM | Consistency | `ordered` = element-order completion in Block, store-only in VectorLSQ | BLK:476 vs VEC:187 |
| M-4 | MEDIUM | Consistency / ports | VRF partial-write owner wording conflicts (LoadUnit "route only" vs "this block's direct partial write") | LU:137, LU:141 vs LU:195, LU:230, LU:238 |
| M-5 | MEDIUM | HW friendliness | `cflow-resident` is a universal over a linked list evaluated per VSQ entry per cycle; no O(1) aggregate is specified | PSQ:254; PSQ:327 |
| M-6 | MEDIUM | Perf / cost | RAW 24-bit fold key has deterministic aliases; false-positive nukes squash and pollute StoreSet; no exact-tag confirm exists | LQS:113; RAW:133 |
| M-7 | MEDIUM | Self-containment | Completion-port discipline for NSQ re-promotion (IQ entry already consumed `fu_real_complete`) is not stated in-set | PAR:265; SU:15 |
| M-8 | MEDIUM | HW cost | "Pre-computed age matrix" vocabulary vs the one sign-of-subtraction law; VSQ leaves "built table" open (128×128 FF with broadcast update) | BLK:48; VSQ:70 |
| M-9 | LOW-MED | Correctness margin | Store-commit vs RAW-outcome separation is exactly 1 cycle and implicit (frontier registers one cycle behind) | PSQ:384; PSQ:382 |
| M-10 | LOW-MED | Clarity | MergeBuffer value-equality obligation is "cacheable-scoped" but no replay class is shown to re-write a written element | MB:11, MB:13, MB:30 |
| M-11 | LOW | HW cost | `storeList` is keyed by `vsq_id` slot yet described as a CAM read | BLK:225; SS:108 |
| L-1 | LOW | Clarity | Strike artifacts and dangling text after the U-008 deletion pass | BLK:66, BLK:67; census in §4 |
| L-2 | LOW | Sizing | `TLBTxnN = 16` is an "accepted ceiling, not a derivation" | BLK:163 |
| V-1..V-4 | Validation | — | See §7 | |

---

## 2. Architecture as understood (so the authors can check the reviewer's reading)

- **Two-level queue model.** Virtual side keeps program order: VSQ (128, one entry per store uop, per-thread partition) and VLQ (120, one entry per load uop). Physical side holds cflows: PSQ (64 free-list entries, one per store cflow, linked under its VSQ entry) and LRQ (120, one per load cflow, allocated at generation, freed at completion, reused on replay).
- **Credit metering.** A store uop reserves `nsLsElem` credits at the admission edge (vector: static flow count; scalar: always 2) out of one global `free_credits = PSQSize + ORBSize = 80`. At STA the over-reservation `nsLsElem − psLsElem` is released. Five mutators, one owner (PSQ), proved conserving (PT01, PSQ §3.0).
- **NSQ (all-store FIFO).** Every dispatched store also creates an NSQ holder holding the Instruction reference; it drops when the commit-pointer fold passes. Credit shortfall or a parked own-thread head parks the arrival; promotion is per-owner in VSQ order, work-conserving round-robin across owners.
- **Ordering by six VSQ-id prefix frontiers.** `st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`, folded per cycle by the PSQ and published by the parent. Every ordering gate is a `is_before/is_not_before/is_after` sign-of-subtraction compare on `(n+2)`-bit serial numbers.
- **RAW/RAR.** RAW registers every load cflow at s2 (optimistic `datavalid`), releases when `visibility` passes the load's `sq_snap`. A store's STA-s1 writeback (or PSQ §3.9 deferred fire) presents to a 3-stage pipeline; P3 fires the oldest violating load as `raw_nuke` (squash + refetch) and a per-channel **settle pulse** that sets `raw_check_settled` on the presented PSQ slots. RAR is the external-snoop / E1 flush-after mechanism keyed on `lq_idx`.
- **R5 + M1 retire gate.** A store retires only when `executed ∧ sta_done ∧ cflow-resident ∧ raw-check-complete ∧ instruction committed`. This holds younger loads by program order; there is no load-side park. Pre-STA entries hold; drained entries leave via the settled escape.
- **Drain.** In-order cursor over VSQ ids then link lists; a slot pops at D-cache **accept** (accept-release), responses carry no credit effect. One beat per cycle (`DcacheWritePorts = 1`).
- **PSQ-full escape (ADR 0058).** A failed `write_addr` triggers a same-pass youngest-first search over `(W, psq_resv_ptr]`; the victim is replay-freed (credits paid immediately), re-promoted from the NSQ, and re-executed STA+STD. Window cancel extends to all granted-but-undrained entries beyond the target.
- **Vector.** uops → flows (static reservation) → cflows (runtime, one 64 B line per cflow, one dcache beat per cflow, bank-split on conflict). Load-side returns go LoadUnit → MergeBuffer → VRF as per-byte partial writes; the per-uop `create_vec_load` fires when the bitmap fills. Scalar cross-line store = two ordinary cflows under one VSQ entry.
- **StoreSet.** SSIT 1024 direct-mapped, LFST 64×2 slots, `storeList[VSQSize]`, strict mode, `clear_lfst`; vector-store LFST gated off by default.

This reading matches the spec's own end-to-end flows (BLK §6) on every path I traced (scalar load/store, cross-line store, AMO-DRAIN, vector load uop, redirect, TLBI). The findings below are therefore about specific seams, not the overall shape.

---

## 3. Correctness and coherence findings (detailed)

### H-1 (HIGH) — RAW settle pulses have no slot identity; replay-free + reallocation inside the 3-cycle window mis-sets `raw_check_settled`

**What the spec says.**
- RAW outputs: "`settle_sta_pulse` | (1-bit pulse, **no payload**) | ≤ 1/cycle … Consumed directly by the PSQ, which sets `raw_check_settled` for **exactly the slots of that presentation** … per-channel order alone identifies which presentation a pulse settles — no tag rides either pulse" (RAW:62–63).
- PSQ: "`raw_check_settled` … set … on RAW's settle pulse for the channel that presented this slot's check; **cleared at §3.1 `write_addr`'s allocation of this slot**, and re-cleared whenever a new fire replaces this slot's query" (PSQ:164). "The pulse, not a local count, is the setter … no PSQ-side countdown, free-running timer or fired-generation record exists" (PSQ:255).
- The PSQ §2 state table (PSQ:79–171) contains **no** structure that records which slots were presented in cycles N, N−1, N−2; the only `state_*` bundles are `state_psq`, `state_psq_credits`, `state_tlb_walk_epoch` (the last a tombstone).
- Replay search victim eligibility: "the retire mark must be clear … **no reader-guarded exclusion exists** (no guard state survives §3.6's deletion — the same-cycle reader race is a pass-ordering constraint of this search)" (PSQ:214). Replay-free "is paid immediately at the free" (PSQ:180).

**The gap.** To set "exactly the slots of that presentation" from an untagged pulse, the PSQ must keep a 3-deep per-channel history of presented slot-id sets. The spec neither names that structure nor says what happens to a history record whose slots have since been replay-freed. Trace at parity:

| Cycle | Event |
|---|---|
| N | Store uop V (retire mark clear) presents its cflow on slot X to RAW on the STA channel; P0 latches; a history record {X} is implied |
| N+1 | A younger store W fails `write_addr` (free list empty); the search selects V (mark clear, non-null head); V is replay-freed; X returns to the free list; `raw_check_settled[X]` is not re-cleared by any stated rule (the clear is at *allocation*) |
| N+1 or N+2 | W's `write_addr` allocates X for its own cflow; `raw_check_settled[X] := 0` at allocation; W's cflow is presented at N+2 |
| N+3 | The N-presentation's pulse arrives and sets `raw_check_settled[X] = 1` — but X now houses **W's** cflow, whose own check does not settle until N+5 |
| N+4 | If W's other cflows are already settled, W's `raw-check-complete` reads true two cycles early → `visibility` passes W → a younger load's RAW registration releases and the load can complete on stale data; if W actually violates at its own N+5, nothing is in flight to nuke |

This is exactly the unrecoverable failure the `sta_done` conjunct (ADR §20 M1) was added to prevent, re-entered via the settle carrier. The "(cflow, generation) pair is a producer-side identity … RAW carries no generation field" statement (RAW:130) is correct for RAW, but the PSQ consumer of the pulse also carries none.

**Why existing protections do not cover it.** The M1 `sta_done` conjunct, the `addr_arrived_cnt == psLsElem_latched` full-arrival gate, and the settled escape all operate on the *current* occupant's facts; none of them can see that the pulse refers to a previous occupant. The Q3 ruling "exact for every contributor" (PSQ:255) addresses latency, not identity.

**Recommended fix (choose one, in order of preference).**
1. **Pending-check exclusion (smallest change).** Add a per-slot `check_pending` bit set at presentation and cleared by the pulse; replay search and window-cancel eligibility gains `¬check_pending` for every slot of the candidate uop (window ≤ 3 cycles, so the delay is bounded by the pipeline depth). One bit × 64 slots; no new port. Also specify that a slot with `check_pending` set is never returned to the free list.
2. **Specified presentation history.** Add to PSQ §2 a per-channel 3-deep shift register of presented `{slot set}` records (≤ 4 slots × `PsIdxW` per stage), and a rule that replay-free / cancel clears the freed slot ids out of every pending record. Then "exactly the slots" becomes well-defined and testable.
3. **Tagged return.** Replace the two pulses with a 4-slot return bus carrying `(channel, ps_idx, generation)`. More wires; only needed if RAW's pipeline ever becomes variable-latency (it is fixed at +3 today).

Also add a §6 obligation: `test_settle_vs_replay_free.py` — present slot X at N, replay-free at N+1, reallocate X at N+2, assert `raw_check_settled[X]` follows the new occupant's own presentation only.

### H-2 (HIGH) — StoreSet cannot bootstrap: the store is tracked only after it is trained, and trained only if it is tracked

**What the spec says.**
- Dispatch: "`alloc_store` (store dispatch): same SSIT lookup … **on hit** … insert the `storeList` entry … **on miss do nothing** — untrained stores are invisible to the predictor until their first violation trains them (§3.2)" (SS:99).
- Training: "`store_pc = state_storeList[vsq_id].pc` … if the entry is gone the call is **dropped, never mis-trained**" (SS:108). "**If the violating store is not in `storeList` (untracked at dispatch), the call is dropped, never mis-trained** … Future instances of the same store PC train when the store is tracked at dispatch" (SS:113).

**The contradiction.** A store PC gets an SSID (i.e. becomes "tracked") only through `violation()` rule 2, which writes both SSIT slots (SS:111). But `violation()` runs rules 1–3 only when the store's `storeList` entry exists (SS:108, SS:113), and that entry is created only when the store's SSIT lookup **hits** at dispatch (SS:99). From reset every lookup misses, so no store is ever inserted, so no violation ever trains, so no lookup ever hits. The sentence "until their first violation trains them" is false under the file's own rule 4. Note rule 4 explicitly says "no retroactive `storeList` insert either", closing the only self-consistent exit.

**Impact.** StoreSet is the primary squash-avoidance mechanism for load–store ordering; with it dead, every load that runs ahead of an unresolved older store becomes a RAW nuke (squash + refetch + re-execute). The project's stated goal (reduce squash / speculative loads) is defeated regardless of how well the rest of the LSQ works. Raw/RAR still provide correctness, so this is "performance-only" in the spec's taxonomy — but it is the difference between the design meeting its objective or not.

**Recommended fix.** Decouple *tracking* from *prediction*:
- Insert the `storeList` entry for **every** store at dispatch (the table is already sized `VSQSize` and keyed by `vsq_id`, so the cost is one write port, zero extra capacity) — i.e. `alloc_store` writes `storeList` unconditionally and the SSIT/LFST effect remains hit-gated.
- Training then always resolves `store_pc` and allocates an SSID for an untrained store PC, matching gem5 (`StoreSet::addSSBIT`/`recordStore` trains from the PC pair regardless of prior tracking) and XiangShan.
- Alternative if the authors prefer hit-gated `storeList`: carry `store_pc` (or `rob_idx` with a ROB→pc read) in the VSQ entry so the RAW `nuke_out` can carry it; then training needs no `storeList` lookup. This costs ~32–40 bits × 128 VSQ entries, which is why option 1 is preferred.
- Add a §6 obligation: `test_storeset_cold_start.py` — fresh reset, one store→load violation pair, assert both SSIT slots valid and the second dynamic instance of the load waits on the LFST producer.

### M-1 (MEDIUM) — VLQ depth 120 breaks the "slot index = low bits of the sequence number" identity

`LQIdW = IdxW(VLQSize / NumEnabledThreads) + 2` with "the slot index stays the low `IdxW(VLQSize / NumEnabledThreads)` bits" (BLK:149). At parity the depth is **120**, so `IdxW(120) = 7` and the sequence number is 9 bits. A sequence number that increments by 1 per allocation has `seq mod 128` in its low 7 bits, but the physical slot must be `seq mod 120`; after the first wrap (`seq = 120`) the two disagree (low 7 bits = 120, slot = 0). The spec itself notices that "the `2 × depth` form holds only when the per-thread depth is a power of 2 … 256 ≠ 240" (BLK:149) but never states how the VLQ slot is derived. VLQ §3.1 #3 only says "physical wrap … is handled by extended arithmetic on monotone counters" (VLQ:95). The VSQ (128) does not have this problem.

**Fix options.** (a) Make the VLQ physical array 128 entries with 120 usable (one wasted entry, 0.8 % area) so the identity holds; or (b) state that `lq_idx` is a 9-bit serial number and the slot is maintained as a separate modulo-120 pointer, and that no consumer derives the slot from the key (then RAR/LRQ entries storing `lq_idx` as a *reference* are fine, but any "index by low bits" use must be named and removed). Option (a) is the hardware-friendly one.

### M-2 (MEDIUM) — Struck "post-take" head-priority form still present in two sub-blocks

Block I1 (BLK:82), the NSQ row (BLK:67) and Parent §3.6 rule 0 (PAR:263) all state that the **post-take** form on `avail − its_takes` is STRUCK by the U-002 jump-over fix (the live form is `own-head-empty` evaluated before the take). Yet:
- Parent §1.2a: "§20 G-28's head-priority term is evaluated **post-take** on the running balance" (PAR:52).
- VectorLSQ §3.1 #2: "the head-priority conjunct **post-take** on `avail − its_takes` (ADR §20 G-28)" (VEC:116).

Both are restatements that cite the conjunction's home, so the Block text wins by the authority order — but a reader implementing from the sub-block file gets the wrong rule. Sweep both sites.

### M-3 (MEDIUM) — `ordered` is "element-order completion" in Block and "stores only" in VectorLSQ

Block §3.5: "`ordered` = element-order completion" (BLK:476); TB spec repeats it (TB:89). VectorLSQ §4.1 #6: "for an ordered uop … cflows complete in element order … **Loads: loads stay unordered** (Q-42 (A))" (VEC:187). In RVV 1.0 the ordered attribute (indexed mop=11) is defined for both loads and stores and is observable only by other harts / IO. This spec has IO/device loads that are commit-gated and issued from the LRQ (BLK:97), so ordered IO loads *are* potentially observable — the spec should either (i) state that ordered applies to store drain only and that IO loads are issued in element order by the LRQ's age rule anyway (if true — the LRQ selection is oldest-first per entry; prove that an ordered IO uop's cflows therefore issue in element order, or add a rule), or (ii) raise at decode for ordered indexed IO loads. Right now the two files disagree and no test pins either behavior.

### M-4 (MEDIUM) — VRF partial-write ownership wording conflict in LoadUnit

C-F03 struck "the competing writer claim" and made LoadUnit route-only: "This block performs no VRF write itself … this block routes, the MergeBuffer writes" (LU:137, LU:141). But §3.4 row 6 still says "vector → **the direct partial write into the renamed destination** via the reverse bank map / `mb_link` (§3.1a #4) … each cflow writes only its own lanes" (LU:195); §3.7 says "the MergeBuffer … applies the direct partial write … (the MergeBuffer is the sole writer, U-PF06)" in one clause and "**This block's vector contribution** at a completing cflow is the **direct partial write only**" in the next (LU:230, LU:238). The parenthetical "(§3.1a #4)" is the only hint that the *writer* is the MergeBuffer. This is a port-budget question (which block owns the VRF byte-masked write port and the first-arrival whole-register initialization), not a wording nit. Sweep LU:195/230/238 to "routes the beat to the MergeBuffer, which performs the partial write".

### M-5 (MEDIUM) — `cflow-resident` needs an O(1) aggregate that the spec never names

"`cflow-resident`: `sta_done` ∧ `addr_arrived_cnt == psLsElem_latched` ∧ **every cflow linked to the VSQ entry holds a real PSQ entry**" (PSQ:254); the frontier-fact walk "computes the per-entry facts ONCE per entry into a shared ready mask … each fold's prefix advance reads its own bit-plane" (PSQ:327). In hardware a per-cycle universal over a linked list of up to 16 nodes for each of 128 VSQ entries is not implementable as written; the implementer needs a per-uop counter such as `nonresident_cnt` (incremented on stale/Nack/replay-free of a slot, decremented on fresh result or re-STA allocation), so the fact becomes `nonresident_cnt == 0` in constant time. The spec deliberately keeps "no resident count" (PSQ:214, U-052) — correct for *drain exclusion*, where the mark itself is the test — but the frontier facts still need an aggregate. Name it.

### M-6 (MEDIUM) — RAW key aliases produce deterministic spurious nukes; an exact-tag confirm is cheap

The RAW key is a 24-bit fold: `[23:2] = paddr[27:6] ⊕ paddr[49:28]`, `[1:0] = paddr[5:4]` (LQS:113). The spec acknowledges "address pairs differing in BOTH bit j and bit j+22 cancel in the XOR — a deterministic aliasing" (LQS:113) and that a match "is a pure line match" (LQS:119). RAW §3.4 accepts the consequence: "a line-granular/fold false-positive nuke also trains its pair; the pollution is performance-only … **no exact-PA confirmation gate exists or is added**" (RAW:133). For a workload with two buffers 4 GiB apart offset by 64 B (bits 6 and 28 differ), every overlapping access is a squash + a bogus StoreSet dependency. The PSQ forwarding CAM already uses the uniform line key; storing the full line tag (~34 bits at 50-bit PA) in each RAW entry and ANDing it into P1 costs 56 × ~34 ≈ 1.9 Kbit and removes the class. RAR's 16-bit hash (LQS §3.1) has the same property with a higher rate (2⁻¹⁶ per compare) but fires only on E1 release events, so it is lower priority.

### M-7 (MEDIUM) — Completion-port discipline on NSQ re-promotion is outside the set

A replayed store "rides promotion form through W2/W4 **like a fresh dispatch**" (PAR:265, PAR:111) with the held Instruction reference (PAR §3.6 rule 5). The store's original IQ entry has already issued (and may be gone, or may still exist under lazy issue-time cancel — PAR:271). Whether the re-executed STA/STD re-fires `fu_real_complete`/`set_store_delivery_done` (ADR 0033 ports) or must be suppressed is not stated in any LSQv2 file; the set relies on ADR 0020 ("LSQ owns re-execution", listed as carried at BLK:9) which is not in the set. Add one paragraph to Parent §3.6 rule 2 stating the rule, and a test.

### M-8 (MEDIUM) — "Age matrix" vocabulary invites a 128×128 table the design does not need

Block §0: "store-to-load youngest-match uses a **pre-computed age matrix** over VSQ ids" (BLK:48), while the same section defines every ordering test as a sign-of-subtraction compare on `(n+2)`-bit serial numbers (BLK:73) and VSQ §1.3 leaves the export as "a built table **or** a combinational compare" (VSQ:70). A built 128×128 matrix needs a broadcast update on every allocation and is exactly what the serial-number law was introduced to avoid. Strike the matrix form; mandate the subtractor (9-bit for VSQ/LQ, `ROBIdxW+2` for rob).

### M-9 (LOW-MED) — The store-commit vs RAW-outcome margin is one cycle and implicit

`raw_check_settled` sets at N+3 (PSQ:382); `retire_ready` "registers one cycle behind the fact's change" (PSQ:384); the VSQ walk fires at its next pass. The store therefore commits at N+4 or later, while the nuke for the same presentation fires at N+3 and is consumed by the parent's class-pending arbiter. Correctness relies on (a) that one-cycle registration being an invariant rather than a timing choice and (b) the arbiter gating commit on a pending violation. State it as an invariant with a test (`test_retire_after_raw_outcome.py`), so a future "zero-cycle fold" optimization cannot silently remove the margin.

### M-10 (LOW-MED) — MergeBuffer value-equality obligation without a scenario that needs it

"Re-issued cflows re-write idempotently" (MB:13, MB:30); "value-equality is a TEST-layer obligation (cacheable-scoped)" (MB:11, the `g-V10` split under ADR §20 G-43). The set does not enumerate a replay class in which a cflow re-writes an element it already wrote: completions free the LRQ entry, TLBI-stale returns are dropped *before* the beat lands, and vstart-resume skips elements below `vstart`. If no class exists, strike the obligation; if one exists (e.g. a replay after a forward-from-PSQ pass whose first result was already applied), the "same value" claim needs a proof, because a cacheable re-read may legitimately observe a different value under coherence traffic.

### M-11 (LOW) — `storeList` is direct-indexed, not a CAM

"per-VSQ-entry store record CAM `{valid, vsq_id, pc, ssid, rob_idx, addr_ready}`, keyed by `vsq_id`" (BLK:225); "a CAM read of the per-uop key against FF state" (SS:108). Since the table is `VSQSize` entries keyed by the VSQ slot, the read is an indexed read by the low `n` bits plus a valid/`vsq_id`-tag check. Fix the wording to avoid an implementer building a 128-entry CAM.

### L-1 (LOW) — Strike artifacts

Examples: BLK:66 ends with a dangling "a new issue may replace" (a leftover edit prompt); BLK:67 contains "**** entries hold the full Instruction object reference"; 11 `****` and 47 `( —)`-shaped gaps across the set (table in §4.2). Harmless to semantics, harmful to trust.

### L-2 (LOW) — `TLBTxnN = 16` is declared, not derived

"The 16 is an accepted ceiling, not a derivation from `DTLBPorts`" (BLK:163). With `DTLBPorts = 7` and a page-walk latency bound `L_walk`, the bound is `7 × ceil(L_walk / 1)` requests in flight plus retries; stating it makes the parameter checkable.

---

## 4. Clarity and self-containment assessment

### 4.1 Structural readability

The spec set is a *decision log* and a *specification* interleaved. Every normative sentence is surrounded by its own history: which review found the prior defect, which ADR section ruled, on what date, which alternative was struck. For a fresh implementer the operative rule is present but must be mined; for a reviewer the history is valuable. Measured on disk (WSL census):

| Metric | Value |
|---|---|
| Files / lines / bytes | 15 / 5,426 / 2.96 MB |
| Lines > 1,000 chars | 929 |
| Lines > 2,000 chars | 327 |
| Longest single line | 15,233 chars (LRQ) |
| `STRUCK` / `SUPERSEDED` / `RULED` | 250 / 125 / 1,058 |
| Dated stamps (`20xx-xx-xx`) | 2,465 |
| `****` artifacts / `( —)` gaps | 11 / 47 |
| Block spec alone | 500 KB in 1,018 lines |

Positive observations that deserve keeping: single-homing discipline (Block §0 is the vocabulary home, PSQ §3.8 the fold home, Parent §3.4 the publication home, and the files cross-cite rather than restate); the "three homes agree" pattern for the six frontiers; the explicit "do not conflate" warnings (pre-STA hold vs drained leave); and the Block-level invariants I1–I20 with named checks.

**Recommendation.** Produce a "Current Rules" consolidation pass: for each mechanism, one normative paragraph per home, with the history moved to an appendix or to git. The set already did this once for struck text (U-008, 2026-11-30 per SU:15) — the remaining in-line `RULED`/date parentheticals are the next 80 % of the readability win.

### 4.2 Self-containment

The spec's own "Self-contained (qualified)" claim (BLK:13) is honest but the qualification is large:
- **Authority order** (BLK:17): plan-set R9 > spec-set S3 > Block > sub-blocks, **and ADR 0043 wins over any lower text it conflicts with**. ADR 0043 is "the authority for every vector/cflow mechanism in this spec". ADR 0058 deletes a core structure (ORB). Dozens of "§20 G-n" rulings are the live rules for settle, squash marking, residency, over-reserve. None of these are in the set.
- **Ten external dependencies** (BLK:991): DTLB E2 addendum, IQ W33 mirror, Dispatch deferred insertion, Commit/ROB gate, ReadOperand delivery, WriteBack filtering, IQ dispatch echo, PhysRegFile byte-masked write ports, TLBI controller, and the L1/L2 probe. The LSQ cannot be built or tested without them.
- **Two open assumptions** (BLK:992): the six frontier samplers and the unvalued `L1_HIT_LAT`/`L2_HIT_LAT`.
- **M-7** adds one more: ADR 0020's re-execution discipline is load-bearing and outside the set.

This is a documentation-architecture choice, not a defect, but it means "self-contained" should read "self-contained modulo ADR 0043/0058/0020/0033 and the §20 rulings". If the goal is a spec a hardware team can implement from, fold the operative ADR rules into the Block spec's §0 as numbered invariants with a pointer to the ADR for rationale.

---

## 5. Hardware implementation friendliness

### 5.1 What is friendly

| Property | Where | Why it helps |
|---|---|---|
| Serial-number age keys, sign-of-subtraction compare | BLK:73 | No age matrix, no wrap special-casing; one 9-bit subtractor per compare site |
| Free-list PSQ + one global credit counter, single owner | PSQ §3.0, BLK §2.6 | No position identity; conservation is proved (PT01) |
| Clear-at-admission doctrine | BLK:108 (I20) | Recycled ids/slots are born clean by construction; no exit-path enumeration |
| Registered frontiers; consumers read committed pointers | PSQ §4, RAW:111 | One cycle of timing slack between the fold and every gate |
| Fixed-latency RAW pipeline (+3), parallel P1 | RAW §3.3 | Predictable; the same-pass bypass is a write-latency workaround, not a reorder |
| Drain cursor with no FSMs; accept-release pop | PSQ §3.5 | Slots free at accept; no response-side credit path |
| Per-uop entries, uop-granular squash | ADR 0043 §6a | No range splitting on squash |
| In-order pipeline structure s0–s3 mirroring XS | LU §1.0, SU §1.0 | Familiar to implementers coming from XiangShan |

### 5.2 What is unfriendly or under-specified for hardware

| Concern | Evidence | Assessment |
|---|---|---|
| **Seven per-cycle prefix folds** (six frontiers + commit pointer) over 128 VSQ entries, each a ring-ordered priority encode with a variable rotation point | PSQ §3.8 (PSQ:327–343), BLK:58 | Implementable as rotate + priority encoder per thread (~7 × 128-bit rotate/encode). The per-entry fact is the hard part (M-5). Recommend one shared "ready bit-plane" per fact with the owner mask applied at the fold (the spec already suggests this) and an explicit pipeline budget row in PSQ §4. |
| **Same-pass replay search** with youngest-first selection, replay-free, credit payment and later-lane retry ordering inside one cycle | PSQ:214, PSQ §4 (PSQ:386) | PT14 (PSQ:388) budgets the selection only. The free-list → search → free → retry chain is a combinational loop unless the retried `write_addr` of the waiting lane is explicitly *not* retried in the same cycle. State that the search result is consumed at the next STA attempt. |
| **Full-Instruction NSQ holder for every store** | PAR §3.6 rule 1, rule 5 | 128 × Instruction reference (~100–200 bits) ≈ 13–25 Kbit, plus a write port per `StoreInsertPorts`, for a structure that is only read on promotion. Admitted stores never use their holder. See P-6. |
| **7-wide DTLB** | BLK:260 | The census treats every STA/load lane's maximum simultaneous request as a port. Real cores front-end-share; a 7-read DTLB is large. Consider a smaller service width with a per-requester retry (the retry machinery already exists for `TLBTxnN`-full). |
| **Wide PSQ entry** | PSQ §2 | VLEN-bit data buffer (128) + 64 × (present + 2-bit bankaddr) map (192) + `elem_set` (64, overlaid) + line PA/VA + ctrl ≈ 400 bits × 64 ≈ 25 Kbit, plus the forwarding CAM (64 × [line tag + 64-bit bitmap]) searched from 4 load ports. Comparable to XS; acceptable but should be in a cost table. |
| **LRQ entry payload** | LRQ:104 | `rob_idx, uop_idx, lq_idx, sq_snap, pc, size, dest_phys_reg, tid, isvec, force_virt, cause, block_ref, tlb_hint` ≈ 120–130 bits × 120 ≈ 15 Kbit. Carrying `pc` per cflow is only for the nuke payload; an AMO/sc path and the RAW entry already carry the load's identity, so the LRQ `pc` could be dropped for ordinary loads (saves ~30–40 bits × 120). |
| **Two-phase mark / paced physical free** | ADR §20 G-42, LQSupport §3.5, `free_width = 4` (BLK:268) | A squash of a full LRQ takes 30 cycles to physically free, during which generation is held (LRQ §3.8). See P-7. |
| **Unspecified aggregates** (M-5, M-7, settle history in H-1) | — | The CL model can walk lists; silicon cannot. Each universal-over-a-list fact needs a named counter. |
| **Age-matrix vocabulary** (M-8) | BLK:48, VSQ:70 | Risks a 16 Kbit table with broadcast writes that the design does not need. |

### 5.3 Verdict

The architecture is implementable in the XiangShan mould: nothing in it violates a structural principle that XS's `mem/lsqueue/` already breaks. The hardware risks are concentrated in (i) the per-cycle fold facts, (ii) the same-pass search, (iii) three stateful seams where the CL-level "walk a list" has no stated O(1) form, and (iv) a few sizes (DTLB width, NSQ holders) chosen for modeling convenience. All are fixable without changing the architecture.

---

## 6. Performance and cost improvement suggestions (prioritized)

| # | Change | Expected effect | Cost | Priority |
|---|---|---|---|---|
| **P-1** | Fix StoreSet bootstrap (H-2): unconditional `storeList` insert; SSIT/LFST stay hit-gated | Restores prediction from the first violation; this is the single largest lever on squash count | 1 write port; 0 capacity | **Must** |
| **P-2** | Close the settle attribution gap (H-1), preferred form: `check_pending` exclusion | Correctness; also makes the replay search provably safe against the RAW reader | 64 bits + 1 eligibility term | **Must** |
| **P-3** | Exact line-tag confirm in RAW entries (M-6) | Removes the deterministic-alias nuke class and its StoreSet pollution | ~1.9 Kbit | High |
| **P-4** | Enable vector-store LFST by default after validation (today CSR-gated off, BLK:272) | Vector stores are per-uop in LFST (never per-cflow), so cost equals scalar; today every load behind a vector store is an unpredicted RAW risk | ~8 entries' pressure | High |
| **P-5** | Scale `DcacheWritePorts` (and `FlowIssueRate`) with VLEN | A 16-cflow scatter store = 16 drain cycles at VLEN=128; 64 at VLEN=512. The tier table scales PSQ/LRQ/VSQ but leaves drain width at 1 (BLK:258, BLK:278) | 1 extra write port at VLEN ≥ 256 | Medium |
| **P-6** | Lazy NSQ holders: allocate a holder only when a store parks (dispatch fail, search victim, self-replay) | Saves 128 × Instruction-ref for admitted stores; the STA pipeline can capture the holder at search time | NSQ may be full at search time → the search waits for a free slot (bounded by commit fold) | Medium |
| **P-7** | Raise `free_width` for LRQ/RAR/RAW frees on squash, or bulk-clear on `recovering` | Cuts post-squash LRQ refill from 30 cycles to a few | Wider free mask | Medium |
| **P-8** | Reserve 1 credit for scalar stores and let the cross-line second cflow draw from the `ORBSize` over-reserve (the `eorn`/`IORN` cap already models over-reservation) | Doubles the scalar-store admission window (80 vs 40 un-STA'd stores); XS-style | Needs a replay path when the over-reserve is exhausted (already specified for PSQ-full) | Medium |
| **P-9** | Mandate subtractors; delete the age-matrix vocabulary (M-8) | Avoids a 128×128 broadcast table | none | Medium |
| **P-10** | Name the O(1) aggregates (M-5) and the settle history (H-1) in PSQ §2 | Makes the frontier folds implementable as written | ~2 counters per VSQ entry | Medium |
| **P-11** | Share one "line-ready" bit-plane between `st_addr_ready`, `data_ready` and `visibility` where their conjuncts coincide | The three folds differ by one or two terms; a common sub-mask reduces the rotate/encode count from 6–7 to 4–5 | none (synthesis) | Low |
| **P-12** | DTLB service width 7 → 4 with per-requester retry (retry exists for `TLBTxnN`-full, BLK:163) | Smaller TLB; cost is a few extra retry cycles under peak vector load | none | Low (validate) |
| **P-13** | Drop `pc` from ordinary-load LRQ entries (carry it in the RAW/RAR entry, which already stores it for the nuke) | ~4 Kbit | — | Low |
| **P-14** | VLQ array 128/120 usable (M-1 option a) | Restores slot = low bits; 0.8 % area | — | Low |
| **P-15** | Revisit the in-order drain "data-invalid head is a stall" (PSQ:270) once PL2 has a write buffer: allow younger ready stores to enter the buffer | Throughput under late store data | Requires PL2 (out of scope today) | Future |

What I would **not** change: the R5/M1 retire gate, the six-frontier single-home discipline, the clear-at-admission doctrine, the serial-number age law, and accept-release drain. These are the parts of the design that are both correct and cheap.

---

## 7. Validation status and recommended tests

| ID | Observation | Evidence |
|---|---|---|
| V-1 | I8 (red tests first) is PENDING by the spec's own banner; the set names ~296 test rows (294 live) | BLK:94, BLK:715 |
| V-2 | On disk, `pymtl3/o3-block-tests/LSQv2/` contains exactly two files (`test_w0_frozen_ports.py`, `test_wrow_census.py`); `pymtl3/o3/lsq_v2/` does not exist | WSL census, 2026-12-01 |
| V-3 | 22 test rows have no unique home cite | BLK:717 |
| V-4 | VLEN 256/512 tiers are "derived, not measured, no tier above 128 is implemented or tested" | BLK:245 |

Consequently every correctness statement in this review (including the positive ones) is a paper assessment. Recommended additions to the §6 obligation tables, in order:

1. `test_settle_vs_replay_free.py` (H-1): slot X presented at N, replay-freed N+1, reallocated N+2; the new occupant's `raw_check_settled` must follow only its own presentation.
2. `test_storeset_cold_start.py` (H-2): fresh reset, one violation pair, both SSIT slots valid, second load instance waits.
3. `test_vlq_wrap_120.py` (M-1): wrap the VLQ allocation pointer past 120 and assert `lq_idx` → slot resolution for every consumer that stores a `lq_idx` reference (RAR entries, Q-5′ pending table, LRQ `uop` field).
4. `test_retire_after_raw_outcome.py` (M-9): assert no store `set_can_wb` fires earlier than P3 + 1 of its last presentation under a zero-load and a saturated-pipeline scenario.
5. `test_raw_alias.py` (M-6): two lines differing in bits 6 and 28 only; with the confirm field, assert no nuke; without, assert the nuke (documenting the accepted cost).
6. `test_nsq_repromotion_completion.py` (M-7): a replayed store's re-STA must not double-fire `fu_real_complete`/`set_store_delivery_done`.
7. `test_ordered_io_load.py` (M-3): ordered indexed IO load issues its cflows in element order (or raises at decode, per the ruling to be made).

---

## 8. Recommended actions

**Before any implementation (blocking)**
1. Resolve H-1 by adding the `check_pending` exclusion (or the equivalent) to PSQ §3.1/§2 and the matching test.
2. Resolve H-2 by making `storeList` insertion unconditional; update SS §3.1 #4 and §3.2 #4.

**Spec hygiene pass (one sweep)**
3. Strike the post-take text at PAR:52 and VEC:116 (M-2).
4. Decide the `ordered`-load semantics and align BLK:476, VEC:187, TB:89 (M-3).
5. Sweep LoadUnit LU:195/230/238 to route-only wording (M-4).
6. State the VLQ slot derivation (M-1), the O(1) residency aggregate (M-5), and the NSQ re-promotion completion rule (M-7).
7. Remove the age-matrix vocabulary (M-8) and the `storeList` "CAM" wording (M-11).
8. Clean the 11 `****` / 47 gap artifacts and the dangling edit prompt at BLK:66 (L-1).

**Performance items to evaluate on the first RTL/CL model**
9. P-3 (RAW exact confirm), P-4 (vector LFST), P-8 (scalar credit = 1 + over-reserve), P-7 (free width), P-5 (drain width at VLEN ≥ 256).

**Documentation architecture**
10. Decide whether the LSQv2 set should absorb the operative rules of ADR 0043/0058/0020/0033 and the §20 rulings (so that "self-contained" becomes true), or keep the ADR-supreme model and say so in BLK §1 instead of "Self-contained (qualified)".

---

## Appendix A — Method notes

- **Read coverage.** Block spec: §0 (complete), §2 (complete), §7/§9 (heads), §3.5/§6 (targeted). Sub-blocks: PSQ §3.0/§3.1/§3.4/§3.5/§3.8/§4; RAW §1.3/§3.1–§3.4; LoadUnit §3.1a/§3.4 (rows 2–6)/§3.7/§3.8; StoreSet §3.1/§3.2; VectorLSQ §3.1/§4.1; Parent §3.6 (+ §1.2a, §1.2b rows on NSQ); LQSupport §3.2/§3.3; LRQ §3.8/§3.9; VSQ §1.3/§3.3b; VLQ §2/§3.1; MergeBuffer contract rows; StoreUnit header/§1/§7 delta rows; TestbenchInjection §3 rows. Lines were read through the Windows path with the Read tool; all census, link and artifact checks were Python one-liners executed in WSL.
- **Checks run (WSL).** Line/byte census per file; amendment-density census (`STRUCK`/`SUPERSEDED`/`RULED`/dated stamps/`****`/gap artifacts); local-link check (98 local links, 0 broken); section-number inventory; `state_*` bundle inventory for PSQ §2; on-disk test/implementation tree census.
- **Not read.** No file under `docs/reviews/`; no ADR files (`superpowers/o3_execute/adr/*`); no XiangShan or gem5 source. Where a finding depends on an ADR (e.g. ADR 0020 in M-7) it is stated as a self-containment gap rather than a contradiction.

## Appendix B — Parameter snapshot used in cost remarks (parity, VLEN=128)

| Parameter | Value | Source |
|---|---|---|
| `VLQSize` / `VSQSize` / `PSQSize` / `LRQSize` / `RARSize` / `RAWSize` / `NSQSize` | 120 / 128 / 64 / 120 / 96 / 56 / 128 | BLK §2.2 |
| `ORBSize` / `PSQCredits` / `IORN` | 16 / 80 / 16 | BLK §2.2 |
| `MergeBufferSize` / `VStdEntries` | 16 / 8 | BLK §2.2 |
| `SSITEntries` / `LFSTEntries` / `storeList` | 1024 / 64 / 128 | BLK §2.2 |
| `LoadPorts` / `storeAddrPorts` / `storeDataPorts` | 3 / 2 / 2 | BLK §2.3 |
| `VLoadPorts` / `VStoreAddrPorts` / `VStoreDataPorts` / `FlowIssueRate` | 1 / 1 / 1 / 1 | BLK §2.3 |
| `DcacheReadPorts` / `DcacheWritePorts` / `DTLBPorts` / `TLBTxnN` | 3 / 1 / 7 / 16 slots | BLK §2.3, §2 |
| `P0Slots` / `DeferredFirePorts` / `free_width` | 4 / 1 / 4 | BLK §2.3 |
| `VSQIdW` / `LQIdW` / `SQIdxW` / `PsIdxW` | 9 / 9 / 7 / 6 | BLK §2 |

*End of report.*

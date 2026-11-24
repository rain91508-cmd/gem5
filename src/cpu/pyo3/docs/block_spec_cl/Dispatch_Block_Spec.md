# Dispatch Block — Block Specification

> **Parent spec:** [IEW_Block_Spec.md](IEW_Block_Spec.md) · **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (control plane):** [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (shared):** [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/iew.cc` dispatch path (`dispatchInsts`, `checkSignalsAndUpdate`) — note the flow-control architecture below deliberately departs from gem5's skid buffer (see §2.2)
> **Normative rulings:** `o3_execute/CONTEXT.md` **Dispatch Round-9 grilling (2026-07-09)** · [ADR 0007](../superpowers/o3_execute/adr/0007-iew-control-datapath-split.md) · [ADR 0033](../superpowers/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §2/§5–§7 (returning `iq_dispatch`, producer tracking) · [ADR 0034](../superpowers/o3_execute/adr/0034-squash-range-entry.md) §4 (`sre_id` threading) · [ADR 0041](../superpowers/o3_execute/adr/0041-fence-aq-rl-ordering-via-sq-barrier-placeholder.md) (fence/aq/rl anchors) · [ADR 0042](../superpowers/o3_execute/adr/0042-seqnum-age-keys-positions.md) Design C (`dispatch_slot`) · [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §20 G-39 · plans `2026-09-05-plan-set-seqnum-removal.md` (P1 `rob_idx` / P2 LSQ identity / P7 `alloc_no` drain), `2026-09-26` Design C.

---

## 0. Revision note (2026-10-30)

Rebuilt around the **Round-9 grilling ruling (2026-07-09)**, which is the authoritative flow-control
design: **per-thread FIFO + rdy() backpressure + 4-state FSM**; the gem5 skid buffer / 5-state FSM /
`sortInsts` / `Unblocking` shape of the previous revision is **rejected** ("simpler than spec's skid
buffer (gem5 C++ artifact)"; `_Avoid_: "skid buffer", "5-state FSM", "sortInsts", "Unblocking
state"`). Folded in: ADR 0033 batched `iq_dispatch` + producer tracking, ADR 0041 barrier anchors,
ADR 0042 `dispatch_slot`, P1/P2/P7 position keys, `ic_drain` removal (dead-interface sweep
2026-10-01). `OPEN:` notes mark ruled-but-unimplemented items (tracked in
`docs/reviews/review_2026-10-28-dispatch-rename-iq-consolidated.md`).

---

## 1. Overview

Dispatch is the **control-plane** sub-block of IEW (ADR 0007) implementing the Dispatch pipeline
stage. It receives renamed instructions from Rename (`rename_to_iew`), buffers them in per-thread
FIFOs, round-robin-selects up to `dispatchWidth` uops per cycle across threads (U-167: the dispatch budget counts uops — §2.3), performs
**check-before-insert** into the IQ (batched `iq_dispatch`) and the LSQ (`insert_load`/
`insert_store`), and owns the per-thread dispatch FSM and the dispatch-cycle dependency setup
(producer resolution → `iq_set_dependency` / `sb_set_producer`, ADR 0033 §5–§7). Dispatch owns **no
datapath**: no FU allocation, no execute, no writeback.

## 2. Interfaces and Signals

### 2.1 Rename → Dispatch: `rename_to_iew` (CalleeIfcCL)

Method-based bundle `RenameToIEWReq`: `ri_valid[MaxWidth]`, `ri_insts[MaxWidth]` (serialized
DynInst dicts: `ri_inst_seqnum/tid/pc/op_class/num_srcs/num_dests/flat_src_reg[]/flat_dest_reg[]/
phys_src_reg[]/phys_dest_reg[]/src_ready[]`, memory flags `is_load/is_store/is_atomic/
is_store_conditional/is_barrier/is_non_speculative`, `ri_inst_sre_id` (ADR 0034 §4), `ri_inst_rob_idx`
(P1), `ri_inst_alloc_no` (P7), `ri_inst_branch_confidence_high`, `ri_inst_static_opcode`, fault),
`ri_size`. Rename sends one thread's bundle per cycle.

**Timing (CL baseline):** the bundle is consumed in the same dispatch cycle (`M(rename_to_iew) <
U(up_process)`); flow control is **rdy() backpressure**, not a pipeline register. An RTL may
register the bundle (`renameToIEWDelay`) without changing this spec's contracts.
**Baseline divergence note:** the CL re-decodes the carried `static_opcode` word to recover a
runnable pyisa `Instruction` (the dict serialization drops the object); in RTL the micro-op bits
ride the bundle.

### 2.2 Per-thread flow control (Round-9 ruling)

| Element | Definition |
|---|---|
| FIFO | Per-thread FIFO of renamed entries awaiting dispatch; depth `2 × renameWidth` (accepts a full rename batch on top of a full previous batch). |
| `rename_to_iew.rdy()` | True only if **every** thread's FIFO can absorb a full `renameWidth` batch (whole-batch acceptance — no partial drops). |
| FSM | **4 states** (§6): `Running`, `Blocked`, `Squashing`, `Idle`. No `Unblocking` state and **no skid buffer** (ruled out as a gem5 C++ artifact). |
| Backpressure out | `bc_iew_block[tid]` (level: FIFO cannot accept a full rename batch) and `bc_iew_unblock[tid]` (pulse on full→non-full recovery) on the backward bus to Rename. Rename stalls/advances on these. |

### 2.3 Dispatch → IQ: batched `iq_dispatch` (CallerIfcCL, ADR 0033 §2)

One call per non-empty cluster per cycle: `iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]` —
one **local IQ index** per req (STA index for stores). Dispatch computes
`global_id = cluster_base + local_idx` in the same `@update_once` and stamps `inst.iq_local_id` /
`inst.cluster_id`. **Dispatch is per-uop (U-167, RULED 2026-11-22; ADR 0033 §2 as amended):** decode splits an instruction into uops, and each uop takes one dispatch port and is dispatched exactly like a single-uop instruction. Per cycle, Dispatch sends, per cluster, the uops that fit under BOTH limits, in program order (an instruction's uops in uopIdx order): (1) `dispatchWidth` — the total number of uops dispatched in the cycle, across threads and clusters (the §3.1 loop's budget counts uops); and (2) the target cluster's free slots counting pending inserts. The batch is the cycle's sent set for the cluster, and all-or-nothing applies to the sent set only — no whole-instruction atomicity, no whole-cycle-group atomicity: `rdy()` is evaluated against the sent set, so it holds by formation (the sent set is sized by a free-count probe of the cluster) and every sent req receives an index. An instruction whose uops do not all fit is partially dispatched: Dispatch holds the instruction at its FIFO head together with its next-uop position and sends the remaining uops in later cycles; the resident head uops are issuable meanwhile, and the held tail blocks younger dispatch in order, exactly as a single-uop instruction facing a full IQ does. **CLOSED (U-167, 2026-11-22):** the former OPEN CL divergence is closed — the CL's per-cluster free-count probe and partial fulfillment are the ruled formation, not a divergence, and the per-instruction un-pop/retry unit is superseded (the §3.2 `-1` arm is unreachable for a sent req and survives in the CL only as a safety net). Companion calls
(same cycle, Phase B): `iq_set_dependency(producer_gid, consumer_gid, src_idx)`,
`sb_set_producer(dest_flat, gid)`, `sb_get_producer(flat) -> (ready, producer_id)` (ADR 0033 §2/§11;
Scoreboard holds `{ready, producer_id}` per phys reg).

**Entry form (IQ-entry-per-uop, RULED 2026-11-20; landed 2026-11-22):** the reqs this section sends are per-uop — each req allocates its own per-uop IQ entry (IQ §4.1), carrying that uop's own sources and single destination. The form is adopted for LSQv2: the vector load/store program is the driver — its instructions split into independently-tracked uops, and the LSQ's per-uop dispatch→issue state rides the uop's own entry (IQ §3.9).

### 2.4 Dispatch → LSQ: `insert_load` / `insert_store` (CallerIfcCL, combinational)

Each returns its queue identity (`lq_idx` / `sq_idx`, G5 method-passing pattern) which Dispatch
puts on `IQDispatchReq` (P2). Call payload (all four call sites pass `dispatch_slot=view_idx`, ADR
0042 Design C): `seqnum, tid, pc, rob_idx (P1), alloc_no (P7), dispatch_slot (= view_idx, 0 =
oldest in the batch), mem_size, dest_phys_reg, sre_id (loads), is_lr/is_atomic/is_sc/is_acquire/
is_release, force_virt, amo_op, cbo_type/cache_maintenance` and — **OPEN (ADR 0043 §20 G-39, not
yet in CL):** the `{cluster_id, iq_local_id}` addressing pair for the W1 dispatch echo
(IQ §3.9).

Flow control: `lsq_insert_load.rdy()` / `lsq_insert_store.rdy()` checked **before** any insert
(check-before-insert atomicity, §3.1); on false the thread blocks. The LSQ accepts 1 load + 1
store per cycle per thread (LSQ §1.1); wider bursts serialize via the FIFO (known bandwidth bound
M1; widening the LSQ pending slots is a future LSQ change).

### 2.5 Fence / aq / rl anchors (ADR 0041)

- **FENCE family** (`op_class` `SYSTEM_FENCE*`): allocates ONE SQ placeholder
  (`is_fence_store=True`, `barrier=True`); no LQ entry. Commit-gated; younger loads hold on it via
  the barrier clause of the load→store dependency.
- **Plain acquire load** (no store half, e.g. `LR.aq`): allocates the SQ placeholder first and
  hands its `sq_idx` to the LQ entry.
- **Release store / aq AMO**: its real SQ entry is the anchor (`barrier=True` set on it); AMO's
  own SQ entry occupies its dispatch position — no extra placeholder.

### 2.6 Backward bus / IEW Control

| Signal | Dir | Description |
|---|---|---|
| `bc_iew_block[tid]` / `bc_iew_unblock[tid]` | → Rename | §2.2 flow control (W4 snapshot semantics: `unblock` fires on the full→non-full transition). |
| `bc_iew_squash[tid]` (+ `bc_rename_squash_pos`-style boundary: the squash carries the boundary's `alloc_no`/`rob_idx` — P7) | ← Commit | Squash: per-thread **FIFO drain** (§3.3). |
| `ic_squash` | ← IEW Control | Non-time-critical sub-block coordination; Dispatch's FIFO drain is driven by the squash signal + boundary position directly. |
| ~~`ic_drain`~~ | — | **Removed** (dead-interface sweep 2026-10-01; LSQ_Block_Spec §1.3 removal note). |
| `bc_dispatched*` / `bc_dispatched_to_lq/sq` | → Rename | **Shadow-counter mode only** (`CombinationalOccupancyReadback=false`, Rename §2.1): per-thread dispatched counts. **OPEN (low):** unpopulated in the CL baseline (occupancy readback is combinational). |

### 2.7 Dependency-setup rules (ADR 0033 §5–§7 + ADR 0027)

For each dispatched uop, after its IQ allocation returns:
1. `global_id = cluster_base + local_idx` (route per IQ §5.1; `SYSTEM_PRIV` → Branch, default Int).
2. For each source with `ready_src_idx[s] == 0`: resolve the producer — **intra-batch shadow**
   (this batch's earlier dests: `{phys_reg_flat → global_id}`, ADR 0033 §7) first, else
   `sb_get_producer(flat)`; `ready=True` on the scoreboard answer overrides the source to ready.
3. **Dedup distinct producers** (ADR 0033 §6 — counting source slots against
   `pending_src_count` deadlocks); fire `iq_set_dependency(producer_gid, my_gid, s_idx)` per source
   (ADR 0027 routes a store's RS2 to its paired STD; AMO/SC dual-register).
4. For the uop's dest — its single pdest, if it has one (dest-less uops skip): `sb_set_producer(dest_flat, my_gid)` + record in the shadow.

## 3. Functionalities

### 3.1 Dispatch loop (combinational `@update_once`, round-robin `state_rr_tid`)

Per thread (round-robin; SMT shares `dispatchWidth` in one loop):

**Per-uop reading (U-167, RULED 2026-11-22; §2.3 is the contract):** the loop's dispatch unit is the uop. `dispatched_count` counts uops sent, against the `dispatchWidth` budget; the head FIFO entry is consumed uop by uop in uopIdx order and is popped only when its last uop has been collected into a sent set; the cluster slot check applies per uop, against the target cluster's free slots counting pending inserts and this cycle's sent set; a `block(tid)` raised mid-entry leaves the entry at the head with its next-uop position kept, and the thread's younger entries are not considered this cycle (in-order). The LSQ check-before-insert pre-checks and inserts run on the dispatch cycle of the uop they belong to. The loop below is written in this per-uop form (IQ-entry-per-uop landing, 2026-11-22 — the per-instruction req form it replaced is superseded; seam S1 closed): each uop is its own req, checked against its own target cluster at a cost of one slot — a store's STA and STD are two uops (ADR 0027), so the pair takes two MemIQ slots across its two uop dispatches, never two slots for one req.

```
for tid in rr order, while dispatched_count < dispatchWidth:
    skip if FSM ∈ {Idle, Squashing}
    for view_idx in 0..fifo_view_count-1:                  # program order within thread
        entry = fifo_view[view_idx]                        # head instruction, consumed uop by uop
        for uop in entry.uops[entry.next_uop:]:            # uopIdx order; next_uop = held position (U-167)
            if dispatched_count == dispatchWidth: stop
            # flow-control pre-checks (check-before-insert), per uop:
            if uop is load and !lsq_insert_load.rdy():  → block(tid); stop
            if uop takes an SQ slot (STA, or fence/aq anchor) and !lsq_insert_store.rdy(): → block(tid); stop
            if this is the batch's first req and !iq_dispatch.rdy(): → block(tid); stop
            if target-cluster remaining slots < 1:  → block(tid); stop
                # slot cost is 1 per uop (per-uop entry form, IQ §4.1): a store's STA and
                # STD are two uops (ADR 0027), each its own req on its own dispatch cycle,
                # so the pair takes two MemIQ slots across two dispatches — never 2 for one
                # req; budget tracked per cluster across the batch (batch_cluster_slots)
            # LSQ inserts FIRST (needs identities for the IQ req), on the uop they belong to:
            if uop is STA:  sq_idx = insert_store(...)
            if uop is fence/aq anchor:  sq_idx = insert_store(barrier placeholder)
            if uop is load: lq_idx = insert_load(..., sq_idx=paired/anchor)
            collect IQDispatchReq(uop, lq_idx, sq_idx, sre_id, rob_idx, alloc_no) into batch
            entry.next_uop++; dispatched_count++
        if entry.next_uop < entry.uop_count: stop          # held tail blocks younger dispatch in order
        pop entry
```

`block(tid)` = set FSM `Blocked` (committed `@update_ff`); `bc_iew_block` is a level (§2.2). `stop` abandons this thread's dispatch for the cycle; the head entry keeps its next-uop position.

### 3.2 Batched IQ insert + dependency setup (Phase B, same cycle)

```
local_indices = iq_dispatch(reqs)          # one call per non-empty cluster
for each req i:
    if local_indices[i] < 0:               # ADR-0033 contract says this cannot happen
        un-pop FIFO entry; block(tid)      # CL safety net only — the divergence is CLOSED (U-167, §2.3): the sent set is probe-sized, so this arm is unreachable for a sent req
        continue
    gid = cluster_base + local_idx
    stamp the uop's iq_local_id / cluster_id (per-uop — each uop carries its own pair)
    resolve producers (shadow → sb_get_producer), dedup → per-source iq_set_dependency
    for the uop's single dest (pdest), if any: sb_set_producer(dest_flat, gid); shadow[dest_flat] = gid
```

NOPs follow the same path (normal IQ insert; the gem5 `recordProducer` bypass is **OPEN** — IQ §3.1).

### 3.3 Squash — per-thread FIFO drain (P7 D4)

On the squash signal with boundary position `boundary_pos` (P7): a **blanket per-thread drain** of
the FIFO. Every present FIFO entry is by definition not in the ROB and younger than the boundary —
wrong-path — EXCEPT entries at-or-older than the boundary's alloc position (`alloc_no ≤
boundary_pos`, kept; the boundary is always an in-ROB instruction). The keep-rule is by **allocation
position** (P7; the seqnum fallback was removed by directive — an entry without `alloc_no`, or a
drain without `boundary_pos`, is a hard error). Post-redirect refill entries are newer and
unaffected. FSM returns to `Running`. (No multi-cycle squash walk — there is no skid buffer.)

### 3.4 FSM (per thread, 4 states — Round-9 ruling)

| State | Entry | Actions | Exit |
|---|---|---|---|
| `Running` | reset / recovery | Dispatch from FIFO (§3.1) | downstream not-ready → `Blocked`; squash → `Squashing`; FIFO empty → `Idle` (then Running on arrival) |
| `Blocked` | IQ/LSQ not-ready, cluster full, or batch budget exhausted | New rename arrivals still land in FIFO (rdy() backpressure holds Rename) | checks pass → `Running` |
| `Squashing` | squash signal | FIFO drain (§3.3) | drain done → `Running` |
| `Idle` | FIFO empty | wait | entries arrive → `Running` |

## 4. Timing

Single-cycle combinational dispatch (`@update_once`) over committed FIFO/FSM state (`@update_ff`
commits pops, drain, FSM, `state_rr_tid`). Loop phases: (1) drain pending rename bundle into FIFOs;
(2) squash drain; (3) build per-thread views; (4) round-robin dispatch loop + LSQ inserts (§3.1);
(5) batched `iq_dispatch` + dependency setup (§3.2); (6) backward-bus contribution. Constraint
shape: every `M(interface) < U(up_process)` for consumed callees (rename, squash, iq_dispatch,
lsq inserts, scoreboard calls). Per-cycle throughput: `dispatchWidth` uops (U-167), ≤ 1 load + 1
store to the LSQ (M1), one batched call per target cluster.

## 5. Parameters

`MaxWidth`, `renameWidth`, `dispatchWidth` (≤ MaxWidth), `MaxThreads`, FIFO depth `2 × renameWidth`
(assert: ≥ `2 × renameWidth`), `MaxSrcRegs`, `MaxDestRegs`, `IQSize/LQSize/SQSize` (capacity
checks). `SquashWidth` (skid-walk pace) and `skidBufferMax` are **removed** (no skid); the former
`SMTDispatchBandwidthModel`/`SMTDispatchArbiterPolicy` knobs collapse to the single ruled model
(shared `dispatchWidth` with round-robin thread interleave).

## 6. CL modeling conventions

FIFO/FSM are `@update_ff` state (`pending_*` / `next_*` patterns); routing, inserts, and dependency
setup are `@update_once` combinational with CalleeIfcCL calls to IQ/LSQ/Scoreboard. Rename arrival
is a same-cycle consumed callee; squash drain uses the pending-drain pattern. Validation asserts:
FIFO depth ≥ `2 × renameWidth`; drain without `boundary_pos` raises; entry without `alloc_no`
raises (P7 fail-loud directives).

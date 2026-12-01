# IQ Block — Block Specification

> **Parent spec:** [IEW_Block_Spec.md](IEW_Block_Spec.md) · **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs (control plane):** [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (shared):** [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`, `src/cpu/o3/dep_graph.hh`
> **Normative ADRs (this spec states their combined live design):**
> [ADR 0007](../superpowers/o3_execute/adr/0007-iew-control-datapath-split.md) (control/datapath split) ·
> [ADR 0008](../superpowers/o3_execute/adr/0008-separated-iq-fu-clusters.md) (5 clusters as written — **the cluster count is superseded by the HWN-01 ruling (2026-11-25)**: six clusters, see §2.1; **the cross-queue age-arbiter clause is superseded** — see §2.2) ·
> [ADR 0020](../superpowers/o3_execute/adr/0020-lsq-owns-re-execution.md) (**narrowed** by ADR 0033 §9: release-at-first-issue applies to STA/STD only) ·
> [ADR 0027](../superpowers/o3_execute/adr/0027-sta-std-store-decomposition.md) (STA/STD decomposition) ·
> [ADR 0030](../superpowers/o3_execute/adr/0030-fupool-fires-effaddr-directly-to-lsq.md) ·
> [ADR 0033](../superpowers/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) + its **P3 round-4 drain-invariant amendment** (global IQ ID, consumer-mask wakeup, counter-based readiness, FU/LSQ-owned completion) ·
> [ADR 0034](../superpowers/o3_execute/adr/0034-squash-range-entry.md) + its **P7 amendment** (SRE lazy squash; position keys) ·
> [ADR 0040](../superpowers/o3_execute/adr/0040-csr-sfu-architecture.md)/[0031](../superpowers/o3_execute/adr/0031-branch-cluster-own-fu.md) (system-priv → Branch cluster) ·
> [ADR 0042](../superpowers/o3_execute/adr/0042-seqnum-age-keys-positions.md) (position keys, `dispatch_slot`) ·
> [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §20 G-5/G-39 (dispatch-echo write edge, returning `iq_dispatch`).
> **Normative plans:** `plans/2026-09-05-plan-set-seqnum-removal.md` (P1 rob_idx / P2 LSQ identity + `scheduleNonSpec(rob_idx)` / P7 squash positions), `plans/2026-09-25-plan-set-seqnum-p6-p8-feasibility.md` (P8 D7 checkpoint tags), `o3_execute/CONTEXT.md` IQ Round-8 grilling (2026-07-09).
> **Superseded / historical:** ADR 0009, ADR 0028, pyisa ADR 0002's `instList` shape — see Appendix A.

---

## 0. Revision note (2026-10-30)

This spec was rebuilt so that its **normative text states the live design** (the combined
ADR 0027/0033/0034/0042 rulings as implemented in `iq_cl.py` / `int_iq_cl.py` / `mem_iq_cl.py`).
The previous revision's normative body described the pre-0028 model (seqnum CAM, phys-reg
`dependGraph` chain-walk, MemDepUnit, `instList` + `fu_or_lsq_done_idx`, `wb_wake_seqnum`) with
supersession notes layered on top; that model is **superseded** and survives only as a summary in
**Appendix A**. Items that are ruled by an ADR but not yet implemented in the CL model are called
out in `OPEN:` notes (the review report `docs/reviews/review_2026-10-28-dispatch-rename-iq-consolidated.md`
tracks them).

---

## 1. Overview

The **IQ** is the scheduling engine of the O3 core: a control-plane child of IEW (ADR 0007),
between Dispatch and Execute (ReadOperand → FUPool/LSQ → WriteBack). Every renamed instruction
enters the IQ; the IQ tracks register-dependency readiness (counter-based, ADR 0033), selects the
oldest ready entries per cluster, and issues them to ReadOperand.

The IQ is **6 separated cluster IQs** (ADR 0008's five, plus the VecMem split of HWN-01, RULED 2026-11-25 — §2.1) — `IntIQ`, `FloatIQ`, `BranchIQ`, `VectorIQ`,
`MemIQ`, `VecMemIQ` — each with its own entries, N×N age matrix, ready state, and dedicated FUs. There is **no
global age comparison across clusters** (the cross-queue age arbiter is eliminated — §2.2).

This is a **cycle-accurate CL model** structured for hardware realization: the dependency relation
is a fixed-width bitvector (not a CAM or linked list), allocation is a free-slot scan (= free bitmap
+ priority encoder), squash is an O(1) per-thread range check, and wakeup is an `IQSize`-bit mask
broadcast. The model uses a **registered-select** timing split (§6).

---

## 2. Architectural Context

### 2.1 Six separated cluster IQs

| Cluster | OpClasses | Cluster IQ | Dedicated FUs | Global-ID base | Entries |
|---------|-----------|------------|---------------|----------------|---------|
| Int | IntAlu, IntMult, IntDiv, IprAccess, system (non-priv) | `IntIQ` | IntALU, IntMult, IntDiv | 0 | 24 |
| Mem | MemRead, MemWrite (address/data uops) | `MemIQ` | AddressCalcFU | 24 | 12 |
| Branch | branch, jump, return, call, trap, SYSTEM_PRIV (ADR 0040/0031) | `BranchIQ` | BranchFU, CSR SFU | 36 | 8 |
| Float | FloatAdd, FloatCmp, FloatMult, FloatDiv, FloatSqrt, FloatCvt | `FloatIQ` | FPMult, FPAdd, FPDiv | 44 | 12 |
| Vector | VecALU, VecMult, … | `VectorIQ` | VecALU, VecMult | 56 | 16 |
| VecMem | vector load/store uops | `VecMemIQ` | Vector-LDU / Vector-STA pipelines | 72 | 16 |

Entry counts are the CL baseline configuration (`params.py` `IQSize_*`); the global-ID partition
(§2.3) must track them. `IQSize` (§9) is the total — `IQSize = IQSize_Int + IQSize_Mem + IQSize_Branch + IQSize_Float + IQSize_Vector + VectorLsIqSize` (= 24 + 12 + 8 + 12 + 16 + 16 = 88 at the current configuration — the last term is the VecMem cluster's size, carried by the `VectorLsIqSize` parameter, §9). Scalar memory ops go to `MemIQ`; **vector load/store uops go to `VecMemIQ`** (HWN-01, RULED 2026-11-25: the split mirrors the already-separated execution side — scalar load pipes and STA/STD lanes versus the Vector-LDU and Vector-STA pipelines with their own port parameters — so the IQ is no longer the one place scalar and vector memory ops mix; a scalar memory dispatch contends only for `MemIQ`, a vector LS dispatch only for `VecMemIQ`). The `AddressCalcFU`
computes effective addresses (ADR 0008/0030) — the access itself is the LSQ's.

### 2.2 Per-cluster selection — cross-queue age arbiter ELIMINATED

**Ruling (o3_execute/CONTEXT.md, IQ Round-8 grilling, 2026-07-09):** *"Cross-queue age arbiter
(eliminated): Not needed. Each of the 5 per-cluster IQs has its own N×N age matrix and
independently selects the oldest ready instruction within its queue. No global cross-queue age
comparison."* (`_Avoid_: "cross-queue age arbiter", "5-way compare", "global listOrder"`.) This
supersedes ADR 0008's cross-queue arbiter concept and the former §2.2/§4.4 of this spec.

Each cluster issues up to its own `cfg_issue_width` instructions per cycle, oldest-first per its
N×N age matrix (§4.3). Global instruction-age ordering across clusters is **not** enforced at
issue (completion and commit order are the ROB's concern). The sixth cluster (`VecMemIQ`, HWN-01 — §2.1) follows the same form: its own N×N age matrix and independent oldest-first selection, with no cross-cluster age comparison.

### 2.3 Global IQ ID (ADR 0033 §1)

Every IQ entry has a unique **global ID** `global_id = cluster_base + local_index`, carried at width `IdxW(IQSize)` (7 bits at the current total of 88)
(Int 0–23, Mem 24–35, Branch 36–43, Float 44–55, Vector 56–71, VecMem 72–87). IDs are recycled at deallocation;
a recycled ID is protected against stale wakeups by the dealloc-time `consumer_mask` clear plus the
receiver-side `producer_mask`/seqnum filter (§4.1, §5.4). Global IDs are the addressing key for:
dependency registration (`iq_set_dependency`), wakeup broadcast masks, and the FU/LSQ completion
pair `{cluster_id, iq_local_id}` (the pair is also carried on the LSQ insert payloads for the
dispatch echo, §3.9). **Derived consequence of the Vector increase (2026-11-22):** the Vector cluster size of 16 (RULED 2026-11-20 — was 8) brings the cluster total to 72, past the 64-entry space the global ID's width and the 64-wide masks of §4.1 span; the size change is landed at its definitional sites (§2.1, §9) and the ID-width and mask-width reconciliation is resolved by the derivation landed 2026-11-22: the global-ID width is `IdxW(IQSize)` and the §4.1 masks are `IQSize`-wide, so both widths follow the cluster entry total rather than a fixed 64-entry space. At the current total (`IQSize = 88` — the HWN-01 VecMem split, RULED 2026-11-25, added the 16-entry VecMem cluster to the 72) the ID width evaluates to 7 bits and each mask to 88 bits; a future cluster-size change re-derives both from the same parameters and cannot silently overflow the ID space.

### 2.4 Wakeup engine (ADR 0033 + P3 round-4)

Dependency tracking is **counter-based**: each producer entry carries an `IQSize`-bit `consumer_mask`
("global ID k depends on me"); each consumer entry carries `pending_src_count` (number of distinct
producers it awaits). Producer completion broadcasts `consumer_mask & ~acked_mask` to all clusters;
each named consumer decrements once. No dependency CAM, no consumer lists, no seqnum lookups on
the wakeup path. The Scoreboard additionally tracks `{ready, producer_id}` per phys reg so Dispatch
can resolve producers (ADR 0033 §2). Speculative wakeup (early-ack / NACK) is §5.4.

### 2.5 Squash model (ADR 0034 + P7 amendment) — lazy SRE

Squash is **lazy and O(1)**: the ROB owns a per-thread list of **Squash Range Entries (SREs)** —
one speculation epoch each. The IQ holds a read-only shadow (`set_sre_shadow`) and detects
wrong-path entries **at issue time** (position-domain check, §5.6). No IQ walk, no entry clearing,
no dep-graph cleanup at squash. **The functional range key is the ROB allocation position
(`alloc_no`, ADR 0010/0042); seqnum payloads are diagnostic only** (P7 amendment to ADR 0034).

### 2.6 STA/STD decomposition (ADR 0027; MemIQ-internal split per Round-8 grilling)

A store's two uops — **STA** (address uop; RS1 dependency) and
**STD** (data uop; RS2 dependency) — two MemIQ entries sharing one seqnum/rob_idx, `uop_type`
`'STA'`/`'STD'`, cross-linked by `paired_idx`. **Per-uop form (2026-11-22):** the pair is dispatched as two uop reqs (U-167) and occupies two entries, one per uop (§4.1) — ADR 0027's decomposition, the pairing link and the dealloc-at-issue rule below are unchanged; what the per-uop form retires is the single-req formation at insert. `_Avoid_: "Rename pre-splits memory ops",
"MemIQ sees unified store"` (Round-8 grilling). STA/STD of a plain store have no phys-reg dest and no consumers
(`consumer_mask` statically 0); they deallocate at issue (ADR 0033 §9 narrowing of ADR 0020).
An SC's STA uop is the exception to that ground, not to the deallocation: it produces a phys
dest (`rd`) and registers consumers, and still deallocates at issue — its completion obligation
is carried by the LSQ-side state, never by the IQ entry (§5.8's SC lifetime rule, F12 fix).
Loads get one **LDA** entry (produces a phys reg). Each uop's `iq_dispatch` returns its own index; the STA uop's return is the STA index (the handle §3.3's dependency routing keys on); ADR 0027's dependency rule is realized by `iq_set_dependency` routing (§3.3).

**Paired-atomic slot ownership (ADR 0033 §9 addendum, plan-set 2026-09-07 Problem A):** when the LQ
(LDA) half and SQ (STA) half of one paired atomic share one mem-IQ identity, exactly one owner
fires `fu_real_complete` per slot per tick: **AMO → the LQ/LDA half owns; SC → the SQ side owns**
(discriminator = insert-time `is_sc`/`is_atomic`, mutually exclusive). For the SC the ownership
is an obligation on the SQ side, not a lifetime claim on the slot: the STA entry deallocates at
issue (§5.8), and the owed fire is carried by the VSQ entry and its `sc_verdict_pending` until
the verdict — nothing keys the fire on the IQ slot's survival (§5.8's SC lifetime rule).

---

## 3. Interfaces

All inter-block interfaces are method-based (`CalleeIfcCL` receives; `CallerIfcCL` calls). Method
bodies buffer into `pending_*` (Layer 1); `@update_ff` (Layer 5) commits `state_*`;
`@update_once` (Layers 2–4) selects/combines on committed state.

### 3.1 Dispatch → IQ (dispatch cycle)

| Method (CalleeIfcCL) | Args → Returns | Description |
|---|---|---|
| `iq_dispatch` | `reqs: List[IQDispatchReq]` → `List[int]` | **Batched, one call per non-empty cluster per cycle** (ADR 0033 §2; ADR 0043 §20 G-39). **Dispatch is per-uop (U-167, RULED 2026-11-22): decode splits an instruction into uops, and each uop is dispatched exactly like a single-uop instruction — one dispatch port, one slot in its target cluster. The batch is the cycle's sent set for the cluster: the uops Dispatch sends in program order (an instruction's uops in uopIdx order) up to the two limits — (1) the per-cycle dispatch width, the total uops dispatched across clusters (`dispatchWidth`, Dispatch §5), and (2) this cluster's free slots counting pending inserts. An instruction's uops may spread over several cycles: its resident head uops are issuable while its tail is still held at Dispatch, and the held tail blocks younger dispatch in order.** Groups by `op_class → cluster`; the cluster method scans free slots combinationally (index order) and returns one **local index** per req (STA index for stores); **no state mutation in the method body** — entries are marked valid in `@update_ff`, the returned indices paired with their reqs in `pending_inserts`. Dispatch computes `global_id = cluster_base + local_idx` in the same cycle. `iq_dispatch.rdy()` is true iff the cluster has **≥ `len(reqs)` free slots counting pending inserts**; `rdy()` is evaluated against the sent set, so it holds by formation and every sent req receives an index. All-or-nothing applies to the sent set only (ADR 0033 §2, as amended by U-167) — no whole-instruction atomicity, no whole-cycle-group atomicity. **CLOSED (U-167, RULED 2026-11-22):** the former OPEN CL-divergence note is closed — the CL's partial fulfillment is the ruled formation at uop granularity (the sent set is sized by the cluster's free count, pending inserts counted), and the per-instruction un-pop/retry unit it fell back to is superseded. |
| `iq_set_dependency` | `(producer_global_id, consumer_global_id, src_idx)` | Register one consumer edge (ADR 0033 §11 + ADR 0027): sets bit `consumer_global_id` on the producer's `consumer_mask` and increments the consumer's `pending_src_count` (once per **distinct** producer — dedup is Dispatch's duty, §5.2). `src_idx` routing: RS1 → the consumer entry; RS2 of a store-type → its paired **STD** entry (AMO/SC: dual-register, §3.3). |
| `recordProducer` | `inst` | **OPEN design item:** the gem5 NOP-with-dest bypass (`inst_queue.hh:306`) is **not part of the current model** — the CL inserts NOPs as ordinary entries (zero-work ops through the normal lifecycle). If a bypass is reinstated, the caller is **Dispatch** (the owner of the gem5 `iew.cc:1058` dispatch path per ADR 0007). |

`IQDispatchReq` carries ONE uop (per-uop entry form, §4.1): the uop's own fields — `seqnum`, `tid`, `op_class`, `rob_idx`,
`alloc_no` (P1/P7) of its instruction, the uop's own `uop_idx` and `last_uop` flag, `iq_local_id`/`cluster_id` stamped post-allocation), `num_src_regs`,
the uop's own `phys_src_reg[]`, a SINGLE `phys_dest_reg` (the uop's pdest; absent for dest-less uops), `ready_src_idx[]`, memory classification
(`is_load`/`is_store`/`is_atomic`/`is_sc`), `is_non_speculative`, and `sre_id` (ADR 0034 §4).

### 3.2 FU/LSQ → IQ (completion cycle) — ADR 0033 §9–§12

| Method (CalleeIfcCL) | Args | Description |
|---|---|---|
| `fu_real_complete` / `fu_real_complete_from_lsq` | FU form: `(cluster_id, iq_local_id)`; LSQ form: **`(mask[IQSize])`** | Real completion. **FU form:** broadcast `consumer_mask & ~acked_mask` (one wakeup event per valid pair — no ORing across producers), then **deallocate the entry** (single-fire per slot per tick — asserted; ADR 0033 round-5 G3). **LSQ form (U-043, RULED 2026-11-23):** the call carries an `IQSize`-wide bitmask of global entry IDs (bit = `cluster_base + iq_local_id`), assembled at the LSQ parent as the OR of all its producers' completions of the cycle; **every set bit settles in the call's cycle** — broadcast that entry's `consumer_mask & ~acked_mask` (the union over the mask's entries is the wakeup set the per-pair events would produce), then **deallocate the entry**; one bit is the entry's one fire, so single-fire per slot per tick holds by construction. The call is tid-less — occupancy is maintained from the entry's own tid at dealloc (§4.5). The `_from_lsq` twin exists only for `//=` one-to-one wiring (LSQ-owned LDA completions). |
| `fu_early_complete` / `fu_early_complete_from_lsq` | `(cluster_id, iq_local_id, producer_seqnum=None)` | Speculative ack (§5.4): snapshot `last_ack_mask`, set `acked_mask`, broadcast the snapshot. `producer_seqnum` is diagnostic payload (the receiver-side mismatch suppression was proven dead and removed — P3 round-5). |
| `fu_nack` | `(cluster_id, iq_local_id)` | Undo speculative ack (loads only): broadcast `last_ack_mask`, clear `acked_mask` (§5.4). |
| `replay_notify` | `(tid, vsq_id, instruction_ref)` | **LSQ replay notification (Parent W33 — REQUIRED FOR LSQ V2, ADR 0058; [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2b W33, §3.6):** fired by the PSQ/NSQ side **once per replay** — when the PSQ-full search selects a victim, or the issuing store self-replays — carrying the victim's/waiter's identity (`tid`, `vsq_id`) and the Instruction reference its surviving NSQ holder holds. On the notify the IQ accepts the carried Instruction for **re-issue into the scheduling queue on the promotion path**: the named store is marked for re-issue and re-enters selection as a promotion-form arrival, as a fresh dispatch enters (the re-issue itself rides the W2/W4 promotion form on the LSQ side — Parent §3.6 rule 2). The notification is an edge, not a completion: it deallocates nothing and wakes no resident entry, and the re-issue source is guaranteed by the NSQ holder — every dispatched store holds a surviving NSQ entry until the commit pointer passes it (Parent §3.6 rule 6) — never by an IQ entry's survival. This row is the IQ-side mirror the W33 row owed, carrying the W33 tuple exactly. This statement is the IQ-side statement of the requirement — it mirrors the LSQ-side edge and adds no semantics — landed 2026-11-25 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does. |

All three route by `cluster_id` to the producing cluster (the LSQ mask's bits route by their cluster ranges); `rdy()` is always true (bounded pending
buffers). Completion bundles (`FUCompleteBundle`, `LSQExecuteRespBundle`) carry
`{cluster_id, iq_local_id}` (ADR 0033 §10–§11).

### 3.3 Dependency-set routing rules (ADR 0027)

`iq_set_dependency(..., src_idx)` targets: `src_idx=0` (RS1) → the consumer's primary entry;
`src_idx=1` (RS2) of a store-type entry → the paired **STD** entry (plain store: redirect; AMO/SC:
dual-register on both STA and STD). NACKs propagate STA→STD via the `paired_idx` link (a NACKed
STA re-increments its STD's counter) so STA/STD issue independently without lost wakeups.

### 3.4 Commit → IQ

| Method | Args | Description |
|---|---|---|
| `scheduleNonSpec` | `(rob_idx)` | Release the non-speculative entry at ROB slot `rob_idx` (P2, plan-set 2026-09-05 — recycle-safe equality on a live entry; replaces the seqnum-keyed release). Clears `is_non_spec`; the entry joins the normal ready path. |

StoreSet training (`violation`) is the LSQ's `StoreSetCL` (ADR 0020/0024) — the IQ is not involved.
There is **no commit walk of the IQ**; Commit operates on the ROB.

### 3.5 IQ → ReadOperand (issue cycle)

`iq_issue(IQIssueReq)` — up to `cfg_issue_width` calls per cluster per cycle. `IQIssueReq` carries: the issuing uop (its micro-op bits and `uop_idx` — per-uop entry form, §4.1), `fu_idx` (**reserved — FU allocation is owned by FUPool at execute (ADR 0006 "FUPool owns
Phase B"; CL baseline sends `fu_idx=0`)**, `squashed`, `rob_idx`, `alloc_no`, `sre_id`; MemIQ adds
`uop_type` (`NONE`/`STA`/`STD`/`LDA`), `lq_idx`, `sq_idx`. `VecMemIQ`'s issue carries the vector LS uop to the Vector-LDU / Vector-STA pipelines at their existing port rates (the §3.9 echo pair rides the vector execute ports, §3.9) — the HWN-01 split changes which queue the uop waits in, not the execution side. ReadOperand consumes from a 1-cycle
registered bundle (§6).

### 3.6 IQ ↔ ROB (SRE shadow) — ADR 0034 §6 + ADR 0042

`rob_sre_query() -> per-thread SRE list` (combinational, always-ready): the IQ parent polls it each
cycle (`up_distribute_sre_shadow`) and pushes a read-only shadow `[{state, boundary_pos, boundary,
alloc_count, tail_ptr, max_entries}]` per `sre_id` to all clusters (`set_sre_shadow`). The same
query has a second consumer — **Commit's IEW-squash age guard** (ADR 0042 Design A′). SRE state
(IDLE/DISPATCHING/SQUASHING) and allocation live in the **ROB** (ADR 0034 §2).

### 3.7 IQ ↔ Scoreboard

At insert the IQ re-checks the Scoreboard for sources Rename reported not-ready (lost-wakeup guard;
CL reads the sibling's `state_reg_scoreboard` + `pending_unset` — a CL shortcut; RTL equivalent is
a scoreboard read or the dispatch-time `get_producer` result). On the select critical path the IQ
does **not** query the Scoreboard. ADR 0033 §2's `{ready, producer_id}` producer tracking
(`sb_set_producer`/`sb_get_producer`, callers: Dispatch) lives on the Scoreboard.

### 3.8 Backward bus → IQ

| Signal | Description |
|---|---|
| `bc_iew_squash[tid]` + SRE update | Squash processing is the ROB's SRE state machine (§2.5); the IQ's `ic_squash` callee is a no-op broadcast retained for wiring compatibility. |
| `bc_serialize_after_active[tid]` | **OPEN (known gap #10):** specified (Commit holds younger instructions of a `SerializeAfter`/SC in flight) but **never asserted in the current model**. The de-facto wrong-path-branch gate is `BranchIQ`'s local CondBranch serialization (§5.5). |
| `bc_free_iq_entries` / `bc_used_iq` / `iq_free_entries` | Occupancy: free/used count = Σ clusters (CL baseline aggregates to tid 0; per-thread `state_count`/`state_maxEntries` SMT policy remains spec'd in §4.5). |

### 3.9 Dispatch-echo write edge (ADR 0043 §20 G-5 / G-39) — spec'd contract, OPEN in CL

Three per-uop fields live in the IQ entry (the per-uop entry of §4.1 — one entry per uop under the IQ-entry ruling, RULED 2026-11-20, landed 2026-11-22; adopted for LSQv2, whose vector load/store uops are the fields' consumers), **written by the LSQ's dispatch echo (`iq_dispatch_echo`,
W1)** whose payload is `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}`, addressed by
the same `{cluster_id, iq_local_id}` pair that Dispatch computes from the `iq_dispatch` return and
puts on the LSQ insert payloads: `entry_id` (the uop's one LSQ-side queue id — `lq_idx`/`vsq_id`),
`mb_index` (MergeBuffer slot handle), `dest_vec_reg` (load-dest / store-src vector register). The
same pair rides both vector execute ports (G-5 (ii)) so the fields are reachable at vector issue.
`VectorLsIqSize` (§9) is the IQ-side bound the LSQ's vector admission gate reads; under the HWN-01 split (RULED 2026-11-25) it is the size of the `VecMemIQ` cluster (§2.1), the entries above are that cluster's, and its numeric default is set (§9) — the OPEN below is only the W1 family's absence from the CL model.
**OPEN:** none of the W1 family exists in the CL model yet — implement or re-rule before LSQv2
admission can size against it (the LSQ set carries no `LsInstEntries` depth — eliminated with the `ls_insts[]` record (SQ-Q19, 2026-10-22; Block §2, U-PT14); the IQ entry's residence is the admission bound (VectorLSQ §8)).

---

## 4. Internal Data Structures

All `state_*` are committed by `@update_ff`; `pending_*` are Layer-1/4 buffers. Structures are
per-cluster unless noted.

### 4.1 Per-entry state (`state_entries[c][local_idx]`)

**Entry form (RULED 2026-11-20; landed 2026-11-22): one entry holds ONE uop** — the XiangShan shape. Each entry carries its own `uop_idx` and `last_uop` flag, its own sources, and a SINGLE physical destination (`pdest`). An instruction with k uops occupies k entries, one per uop, linked only by their shared `rob_idx`; there is no per-instruction record in the IQ (the form this overturns housed the whole instruction in one entry) and none on the LSQ side either (ADR 0043's SQ-Q19 amendment, 2026-11-22) — each uop is tracked independently, and instruction completion is the ROB's job (its per-entry completion counter, U-168). **Adopted for LSQv2:** the vector load/store program is the driver — its instructions split into independently-tracked uops, and the per-uop dispatch→issue state the LSQ's echo writes (§3.9) rides the uop's own entry.

| Field | Width | Description |
|---|---|---|
| `valid` | 1 | Entry occupied. Set at insert commit; cleared at deallocation (§5.8). |
| `inst` | ref | This uop's own instruction-object reference — one object per uop under the per-uop entry form (see the lead above): `seqnum`, `tid`, `op_class`, this uop's phys regs and flags are read from it. RTL: the uop's micro-op bits in entry SRAM. |
| `tid`, `seqnum`, `rob_idx`, `alloc_no` | — | Thread, diagnostic seqnum, ROB slot (P1 identity key), allocation position (P7 range key). |
| `uop_idx`, `last_uop` | — | This uop's index within its instruction, and the final-uop flag (XS shape). Siblings share `rob_idx`; `uop_idx` distinguishes them. |
| `pdest` | — | The uop's SINGLE physical destination register, read from its `inst` object (absent for dest-less uops — STD, branches, stores' STA). No per-entry dest vector exists. |
| `src_ready[MaxSrcRegs]`, `all_srcs_ready` | — | Per-source readiness (Rename snapshot + insert-time scoreboard re-check) and the AND. |
| `is_non_spec` | 1 | Blocks select until `scheduleNonSpec(rob_idx)` (§3.4). |
| `consumer_mask` | `IQSize` | **Producer side (ADR 0033 §3):** bit k = global-ID-k entry depends on me. Cleared at dealloc. |
| `pending_src_count` | ⌈log2(MaxSrcRegs+1)⌉ | **Consumer side (ADR 0033 §4):** distinct producers still awaited. 0 ⇒ eligible. |
| `producer_mask` | `IQSize` | **Backstop (P3 round-4):** bit k = I depend on producer k — filters stale wakeups from recycled producer GIDs. |
| `producer_seqnums` | `IQSize`×SeqNum | **Backstop:** expected seqnum per producer GID; mismatch ⇒ drop wakeup + set `state_seqnum_mismatch_error` (diagnostic). HW note: the most expensive field — a cheaper encoding (per-slot generation bits) is a possible future ruling; the mechanism itself is ruled design (P3 round-4). |
| `acked_mask`, `last_ack_mask` | `IQSize` each | Speculative-wakeup bookkeeping (ADR 0033 §12): consumers already acked; snapshot used as the NACK mask. |
| `issued` | 1 | Issued to ReadOperand; excluded from selection; entry survives until `fu_real_complete` (ADR 0033 §9). |
| `sre_id`, `was_squashed` | 2, 1 | Speculation-epoch index (ADR 0034 §4) + sticky wrong-path flag (ADR 0034 §5 race fix: persists after SRE recycle). |
| `uop_type`, `paired_idx`, `lq_idx`, `sq_idx` | (MemIQ) | STA/STD/LDA type, pair link (§2.6), LSQ identities (P2), ride `IQIssueReq`. |
| `entry_id`, `mb_index`, `dest_vec_reg` | (echo) | W1 dispatch-echo fields (§3.9 — OPEN in CL). |

### 4.2 Producer tracking on the Scoreboard (ADR 0033 §2)

`state_producer_id[NumPhysRegs]` beside `state_reg_scoreboard[]`: `{ready, producer_id}`. Written
by Rename (`unsetReg`: ready=0, no id), Dispatch (`sb_set_producer` after allocation), FU/LSQ
(`sb_setReg`: ready=1, id cleared). `sb_get_producer(flat) -> (ready, producer_id)` returns the
pair with same-cycle bypass; `ready` guards `producer_id` (no sentinel — global ID 0 is valid).

### 4.3 Ready state + N×N age matrix

- `state_age_matrix[c][N][N]` — `age[i][j] = 1` means entry i older than j; set at insert (newest
  row younger than all). Feasible for `ClusterIQSize ≤ 64`; larger clusters use a comparator tree.
- Ready tracking: the ruled model enqueues to a per-op-class **ready queue** when
  `pending_src_count == 0 && !issued` (ADR 0033 §5.6/§13), and selection peeks queue heads
  oldest-first (the HW shape: priority encode over heads). **CL divergence (open, low):** the CL
  selects by scanning all valid entries with an `all_srcs_ready` test (functionally equivalent,
  unrepresentative of RTL select timing).

### 4.4 SRE shadow (parent → clusters)

`sre_shadow[tid][sre_id] = {state, boundary_pos, boundary(diag), alloc_count, tail_ptr, max_entries}`
— refreshed each cycle from `rob_sre_query` (§3.6). The position meta supports the P7
position-domain wrong-path predicate (§5.6).

### 4.5 Global / per-cluster counters

`state_freeEntries` (Σ clusters), `state_clusterFreeEntries[c]`, `state_count[c][tid]`,
`state_maxEntries[c][tid]` (SMT policy: Dynamic/Partitioned/Threshold), pending-buffer occupancy.
The superseded `wbOutstanding` / `instsToExecute` drain machinery is removed (Appendix A): with
dealloc-at-`fu_real_complete` + the P3 round-4 drain invariant (§5.8), **entry occupancy is the
complete drain measure** (§7.4).

---

## 5. Functionalities

### 5.1 Cluster routing

`route_to_cluster(inst)`: canonical `params.py O3Params.get_cluster_for_opclass()` mapping
(§2.1 table); `SYSTEM_PRIV` (SRET/MRET/MNRET) is re-marked to the **Branch** cluster's CSR SFU
(ADR 0040) before mapping; unmapped/`No_OpClass` defaults to **Int** (R26). The parent re-derives
the cluster from `op_class` inside `iq_dispatch` so parent and Dispatch always agree. Under the HWN-01 split (§2.1) the mapping sends vector load/store uops (the vector-form memory uops whose entries carry §3.9's echo fields) to `VecMemIQ` and scalar memory uops to `MemIQ`; each cluster's free-slot count gates its own dispatch, so a vector LS dispatch stalls only on `VecMemIQ` full and a scalar memory dispatch only on `MemIQ` full.

### 5.2 Dispatch insert (ADR 0033 §5) — combinational allocation, edge commit

Per batch (program order), for each req — **the batch is the cycle's sent set for the cluster (U-167, §3.1): the uops Dispatch selected under the dispatch-width and free-slot limits, in program order; it may carry a proper prefix of one instruction's uops, the rest following in later cycles' batches:**

1. **Allocate**: the batched `iq_dispatch` free-slot scan returns `local_index` (no state change);
   `global_id = cluster_base + local_index`; the entry is initialized in `@update_ff`
   (`valid=1`, masks 0, `issued=0`, `sre_id` from the req, age-matrix row = youngest).
2. **Resolve producers** for every source with `ready_src_idx[s] == 0`, in order:
   intra-batch shadow (`phys_reg → global_id` map of this batch's earlier producers, ADR 0033 §7)
   first, then `sb_get_producer(flat)` — the shadow is this batch's map only, so a producer dispatched in an earlier cycle (including an earlier uop of the same instruction, spread across cycles under U-167) resolves on this leg, its entry having committed at that cycle's edge, exactly as for a dependent instruction dispatched in a different cycle; `ready=True` on the scoreboard answer ⇒ override the
   source to ready (no producer to wait for) and skip. Result: the set of **distinct** producers.
3. **Dedup** distinct producers (correctness-critical, ADR 0033 §6): `pending_src_count` counts
   distinct producers, not source slots — counting slots when one producer feeds two sources
   deadlocks the counter.
4. **Register edges**: per distinct producer, `iq_set_dependency(producer_gid, my_global_id, src_idx)`
   (one call per source, routed per §3.3) ⇒ producer `consumer_mask` bit + consumer
   `pending_src_count`/`producer_mask`/`producer_seqnums`.
5. **setProducer**: for the uop's single dest reg (its pdest; dest-less uops skip), `sb_set_producer(dest_flat, my_global_id)` + record in the
   intra-batch shadow.
6. **Ready enqueue** if `pending_src_count == 0` (and not non-spec).

Non-spec inserts (`is_non_speculative`, e.g. atomics/SC/CSR/system per Decode) set `is_non_spec`
and skip the ready enqueue until §3.4's release. (The former per-method `insert`/`insertNonSpec`/
`insertBarrier` qualifiers are collapsed into req flags; barrier **ordering** is the LSQ's
SQ-barrier-placeholder mechanism — ADR 0041, stated in the Dispatch spec.)

### 5.3 Dependency edges (ADR 0033 §3/§4)

`add_consumer(producer_local_idx, consumer_gid)` (producer cluster): `consumer_mask |= 1 <<
consumer_gid`. `increment_src_count(consumer_local_idx, producer_gid, producer_seqnum)` (consumer
cluster): idempotent per producer (`producer_mask` guard) — `pending_src_count += 1`,
`producer_mask |= 1 << gid`, `producer_seqnums[gid] = seq`; a count > 0 clears eligibility.
Same-cycle dispatch/complete races are handled by including still-pending `add_consumer` bits in
the completing producer's wakeup mask (CL: scan `pending_add_consumers` at fire time).

### 5.4 Wakeup, speculative ack, NACK (ADR 0033 §9–§12)

**Real complete** (`fu_real_complete`): the producing cluster broadcasts `(producer_gid,
producer_seqnum, consumer_mask & ~acked_mask)` to all 6 clusters (parent fan-out; one broadcast per
valid pair on the FU form — **on the LSQ mask form (§3.2, U-043, RULED 2026-11-23) the parent decomposes the mask into its set bits and broadcasts each named entry in the same cycle; the union of those broadcasts is the per-pair wakeup set**). Each cluster decrements `pending_src_count` for entries whose own-GID bit is set,
**filtered by `producer_mask` and the `producer_seqnums` compare** (P3 round-4 backstop; mismatch ⇒
drop + `state_seqnum_mismatch_error`). On `count == 0 && !issued` the entry becomes ready. Then the
producer entry is **deallocated** (§5.8).

**Early-ack** (`fu_early_complete`): snapshot `last_ack_mask = consumer_mask` (plus same-cycle
pending edges), broadcast the snapshot, set `acked_mask |= snapshot`. Fire timing: fixed-latency FUs
at `max(issue, issue + op_latency − ISS_LAT)` (clamped; never NACK); loads at
`issue + L1_LAT − ISS_LAT` (L1 stage) / `T_tlb + L2_LAT − ISS_LAT` (L2 stage), enforced by
per-stage **shift registers** (payload `{cluster_id, iq_local_id, seqnum}`; cancellation classes:
squash, completion, stall, pending-push — ADR 0033 §12 Q15 + D4/F-B6.2/F-B3.1 amendments).

**NACK** (`fu_nack`, loads only): broadcast `last_ack_mask` (the ack snapshot — never the current
mask), `acked_mask` cleared; named consumers increment `pending_src_count` back. **Re-ack** (miss
resolved): broadcast the **current** `consumer_mask` (covers NACKed old + new consumers).
Ack and NACK are mutually exclusive per producer per cycle. **NACK-gated ReadOperand (ADR 0043
§20 G-61):** a NACKed consumer is dropped at ReadOperand (combinational `fu_nack` gate in its read
cycle), reset to not-issued, its `pending_src_count` restored, its `acked_mask` bit cleared, and
its entry **pinned** until re-ack/real-complete (ADR 0033 §14). Consumers only send their own
early-ack after passing ReadOperand (§12 chain rule).

### 5.5 Select + issue (per cluster, `@update_once`)

1. Candidates: ready (§4.3), `!is_non_spec`, not gated by `BranchIQ`'s CondBranch serialization
   (`cfg_serialize_branches`: a younger non-squashed CondBranch waits until an older non-squashed
   CondBranch fully deallocates — the model's wrong-path-redirect guard; **OPEN:** replaces the
   spec'd-but-unasserted `bc_serialize_after_active` hold, known gap #10).
2. **Lazy squash check** (§5.6) — squashed candidates still issue (as NOPs) but are marked
   `squashed=true`.
3. Select up to `cfg_issue_width` oldest-first (age matrix). FU allocation is **not** done here
   (FUPool owns Phase B — ADR 0006; `fu_idx` reserved).
4. `iq_issue(...)` to ReadOperand (§3.5); buffer `issued=True` for `@update_ff`. The entry is
   **not** freed at issue (survives for wakeup broadcast, ADR 0033 §9).

### 5.6 Lazy squash — SRE issue-time check (ADR 0034 §5 + P7)

At select: `wrong_path(entry) ⟺ shadow[sre_id].state == SQUASHING ∧
alloc_no(entry) > shadow[sre_id].boundary_pos` (position domain; the seqnum form
`inst.seqnum > sre.boundary` is the historical spelling, diagnostic only). A pre-pass marks
`was_squashed` on every matching valid entry each cycle (sticky — survives SRE recycle to IDLE;
closes the SRE-recycle race, ADR 0034 §5). Wrong-path entries issue as NOPs (`squashed=true`), go
through the fast completion path (§5.8), and drain in dependency order (they honor
`all_srcs_ready`; older squashed producers drain first and wake them).

### 5.7 Non-spec release

`scheduleNonSpec(rob_idx)` clears `is_non_spec` on the matching entry (§3.4); readiness is
re-evaluated and the entry joins the ready set. Release is keyed by `rob_idx` (P2), not seqnum.

### 5.8 Lifecycle & deallocation (ADR 0033 §9 + P3 round-4 drain invariant)

```
INSERTED (dispatch) → READY (count==0) → ISSUED (ReadOperand) → COMPLETED → FREED
```

- **Normal:** deallocate at `fu_real_complete` (FU/LSQ-fired, §3.2) — after the wakeup broadcast.
- **STA/STD:** deallocate **at issue** (no phys dest, `consumer_mask` ≡ 0 — ADR 0033 §9 narrowing
  of ADR 0020). LDA: deallocate when the **LSQ** fires `fu_real_complete` (LSQ owns LDA
  completion — §2.6 paired-atomic rule for shared slots).
- **SC lifetime rule (F12 fix, 2026-11-25 — REQUIRED FOR LSQ V2, Parent W23 / StoreUnit §3.4 #2):** an SC's STA entry deallocates at issue like any STA — the IQ entry's lifetime is issue-bounded for every store class — even though the bullet above's ground does not cover it (an SC has a phys dest `rd` and registered consumers). The `fu_real_complete` obligation for the SC is carried by the LSQ-side state — the VSQ entry and its `sc_verdict_pending`, which live until the verdict — and the SQ side fires it at resolution (StoreUnit §3.4 #2; §2.6's ownership rule). F3 lengthened the exposure this rule closes: an NC SC's completion fires **post-commit**, long after its IQ entry deallocated, so the obligation must not and does not ride the entry. **Nothing downstream may key a completion on the IQ entry's survival** — no fire, settle, or accounting step may require the SC's STA entry to be resident when the completion lands. This statement is the IQ-side statement of the requirement — it mirrors the LSQ-side contract and adds no semantics — landed 2026-11-25 under the neighbor-touch rule: a change in a non-LSQ spec is authorized when that spec itself specifies the change as required for LSQ v2, as the head of this note does.
- **Squashed:** fast path — FUPool skips `compute()` and fires `fu_real_complete` **immediately at
  issue** (Q12; Q13 narrowed by P3 round-4: un-issued squashed loads are freed by their own NOP
  issue, never eagerly at squash). `sb_setReg` is **suppressed** for squashed completions; the
  wakeup broadcast is **not** suppressed (dependents must drain).
- **Drain invariant (P3 round-4):** *an IQ slot frees only via a `fu_real_complete` for an entry
  that has ISSUED* — `free ⟹ issued ⟹ count reached 0 ⟹ every registered producer's wakeup was
  applied ⟹ no stale delivery to a recycled slot`. This restores ADR 0033 §1's mask-hygiene
  precondition (eager squash-time release violated it). Single-fire: at most one
  `fu_real_complete` per slot per tick (asserted).

---

## 6. Timing (registered-select)

| Stage | Block | Cycle | Function |
|---|---|---|---|
| W1 | `@update_ff` | edge N | Commit `pending_*`: inserts, dependency edges, wakeups/NACKs (counter updates), completions (dealloc), SRE shadow, non-spec release |
| S1 | `@update_once` | N+1 (comb) | Per-cluster select (age matrix + ready heads), lazy-squash check, `iq_issue` |
| E1 | ReadOperand | N+2 | Operand read from the 1-cycle registered issue bundle |

Insert→select-eligible: 1 cycle. Wakeup→select-eligible: 1 cycle (`fu_real_complete` in N ⇒
count committed at N's edge ⇒ select in N+1). **`ISS_LAT = 2`** is the merged signal-fire →
operand-read latency; **`WAKE_LEAD = ISS_LAT + 1 = 3`** (the `+1` is the NACK-guard cycle —
ADR 0043 §20 G-58/G-61). The NACK gates the consumer's ReadOperand **combinationally in its read
cycle** (§5.4). Select-deep path (age-matrix reduction + issue call) is the timing-critical round;
the former `IQ_FU_ALLOC_PIPELINED` escape is moot (no FU allocation at select, §5.5).

---

## 7. Major data flows

### 7.1 Normal chain
`Dispatch batched iq_dispatch → (edges via iq_set_dependency / sb_set_producer) → W1 commit →
select (S1) → iq_issue → ReadOperand → FUPool/LSQ → fu_real_complete + sb_setReg → mask broadcast
→ consumers' counts drop → next-generation select → …`

### 7.2 Load speculation chain
`LDA issue → L1 shift-register pop → fu_early_complete (snapshot) → consumer speculative issue →
miss: fu_nack (snapshot) → consumer dropped at ReadOperand, re-pinned → refill/re-ack (current
mask) → re-issue → LSQ fires fu_real_complete (dealloc + broadcast).`

### 7.3 Squash chain
`ROB marks SRE SQUASHING (boundary_pos) → shadow refresh (1 cycle) → wrong-path entries detected at
select (was_squashed pre-pass), issue as NOPs → fast fu_real_complete at issue → mask broadcasts
cascade in dependency order → IQ drains (issue-rate per dependency layer) → SRE recycles to IDLE at
ROB drain (committed position ≥ youngest_pos).`

### 7.4 Drain detection
IQ drained ⟺ every cluster's `state_entries` all-invalid **and** all pending buffers empty (and,
for the block-level drained check, the LSQ/FUPool idle conditions IEW Control queries).

---

## 8. Per-entry lifecycle FSM

| State | Encoding | Enter | Exit |
|---|---|---|---|
| INSERTED | `valid=1, issued=0, count>0 or is_non_spec` | insert commit | edges resolved / released |
| READY | `count==0, !is_non_spec` | wakeup / insert | selected |
| ISSUED | `issued=1` | `iq_issue` | `fu_real_complete` (STA/STD: already freed at issue) |
| FREED | `valid=0` | dealloc (§5.8) | — |

Squash does not transition entries eagerly (lazy SRE); a wrong-path entry flows
READY/INSERTED → ISSUED (`squashed=true`) → FREED via the fast path. NACK pins an ISSUED entry
back to a not-issued wait (§5.4).

---

## 9. Design parameters

| Parameter | Default | Description |
|---|---|---|
| `IQSize` | configurable | Total entries — `IQSize = IQSize_Int + IQSize_Mem + IQSize_Branch + IQSize_Float + IQSize_Vector + VectorLsIqSize` (Σ clusters = 88 at the current configuration — the last term is the VecMem cluster, §2.1); the global-ID width derived from this total is stated in §2.3 |
| `IQSize_{Int,Mem,Branch,Float,Vector,VecMem}` | 24/12/8/12/16/16 | Per-cluster entries = cluster_base partition (§2.1); the Vector value is 16 (RULED 2026-11-20 — was 8); the VecMem value is the `VectorLsIqSize` value (HWN-01, RULED 2026-11-25) |
| `VectorLsIqSize` | 16 | The `VecMemIQ` cluster size (HWN-01, RULED 2026-11-25 — §2.1): the count of VecMemIQ entries, each holding one vector load/store uop — **interface the LSQ requires** (ADR 0043 §20 G-5 family, §3.9); LSQv2 admission reads it — the `LsInstEntries` depth the former sizing formula named stands nowhere in the LSQ set (eliminated with the `ls_insts[]` record, SQ-Q19, 2026-10-22; the IQ entry's residence is the bound, VectorLSQ §8). One home: this table. **Derivation:** the widest vector LS instruction splits into 8 uops (the maximum per-instruction uop count of the LSQv2 derivation), and the cluster holds at least two full vector LS instructions ⇒ 2 × 8 = 16. The former OPEN (no numeric default until the W1 echo family lands) is closed as to the numeric default by the HWN-01 ruling; the W1 echo family's absence from the CL model is a separate seam (§3.9) and stays open there. |
| `MaxWidth`, `IssueWidth_{c}` | config | Dispatch width; per-cluster issue width (§2.2) |
| `MaxSrcRegs`, `MaxDestRegs` | arch | Source/dest fan-in |
| `ISS_LAT` | 2 | Merged signal-fire → operand-read latency (G-58); `WAKE_LEAD = 3` (G-61) |
| `cfg_num_sres` | 4 | Per-thread SRE count (ADR 0034 §1) |
| `SeqNumWidth` | 48 model / 16–32 HW | Diagnostic + `producer_seqnums` backstop width |
| `ClusterIdWidth` | 3 | 0=Int, 1=Float, 2=Branch, 3=Vector, 4=Mem, 5=VecMem (note: global-ID base order differs — §2.1) |
| *(removed)* | — | `IQ_WAKE_SELECT_CYCLES` (G-58 merge), `IQ_MAX_WAKEUP_FANOUT` (no fanout cap in bitvector design — ADR 0033 OQ4), `SquashWidth` (lazy squash), `MDU_WakeupWidth` (MDU removed), `IQ_MEMDEPS_ZERO_FAST_PATH` / `IQ_INSERT_ACK_PIPELINED` / `IQ_UPDATE_FF_STAGES` / `IQ_CAM_PARTITION` (superseded shapes) |

---

## Appendix A — Superseded model (historical summary)

Retained only so cross-readers of old revisions/ADRs can map terms. **None of this is normative.**

| Superseded mechanism | Where it lived | Superseded by |
|---|---|---|
| `wb_wake_seqnum` + shared seqnum CAM (ADR 0009) | §3.2/§4.8 | `fu_real_complete(cluster_id, iq_local_id)` — ADR 0033 §10 |
| phys-reg-indexed `dependGraph` + consumer-chain walk + `IQ_MAX_WAKEUP_FANOUT` deferral | §4.1/§5.3/§5.4 | `consumer_mask` + `pending_src_count` — ADR 0033 §3/§4 |
| `instList` + `fu_or_lsq_done_idx` release (pyisa ADR 0002 shape) | §3.7/§4.7/§5.9 | Combined IQ entry; dealloc at `fu_real_complete` — ADR 0028/0033 §9 |
| MemDepUnit child + `mdu_wakeup` + memory-replay lists | §3.3/§3.8/§4.10/§5.8 | ADR 0020 (LSQ owns re-execution) + ADR 0024 (StoreSetCL in LSQ) |
| `mem_deps_ready` bit | §4.6 | Always-1 post-ADR-0020; eliminated |
| `state_nonSpecInsts` dict + seqnum-keyed `scheduleNonSpec` | §4.5/§5.7 | `is_non_spec` + `scheduleNonSpec(rob_idx)` — P2 |
| `squash_boundary[tid]` single-threshold check / D2 max-seqnum / D3 sticky insert flag | §5.10 | SRE range entries — ADR 0034 (+ P7 positions) |
| `wbOutstanding` + `instsToExecute` drain tracking | §4.9/§5.4/§8.3 | Entry occupancy + drain invariant — ADR 0033 §9 + P3 round-4 |
| Cross-queue age arbiter / `listOrder` / per-cluster `regScoreboard` mirror | §2.2/§4.2/§4.4 | Per-cluster age matrix (Round-8 grilling); producer tracking (ADR 0033 §2) |
| Per-slot `insert`/`insertNonSpec`/`insertBarrier` + `insert_ack` partial accept | §3.1 | Batched `iq_dispatch` — ADR 0033 §2 (the CL's partial fulfillment was an OPEN divergence — CLOSED by U-167, RULED 2026-11-22: per-uop partial dispatch is the rule, §3.1) |

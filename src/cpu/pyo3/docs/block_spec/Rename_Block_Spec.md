# Rename Block — Detailed Block-Level Specification

> **Parent spec:** `HW_Friendly_O3_Architecture_Spec.md` (top-level architecture spec)
> **gem5 reference:** `src/cpu/o3/rename.hh`, `src/cpu/o3/rename.cc`

---

## 1. Block Overview

### 1.1 Role in the Pipeline

Rename sits between Decode and IEW (Issue/Execute/Writeback) in the O3 pipeline.
It receives decoded instructions from the Decode stage, performs register renaming,
checks structural hazards, and forwards renamed instructions to IEW.

**Primary responsibilities:**

1. **Register renaming** — Resolve architectural register identifiers to physical
   register identifiers. Source registers are looked up in the RenameMap; destination
   registers are allocated new physical registers from the FreeList.
2. **Structural hazard checking** — Verify that downstream structures (ROB, IQ,
   LQ, SQ) have sufficient free entries before issuing instructions. If any
   structure is full, Rename stalls and back-pressures Decode.
3. **Serialization handling** — Detect `SerializeBefore` and `SerializeAfter`
   instructions and manage the `SerializeStall` state machine.
4. **WAW hazard detection** — For non-serializing fixed-mapping registers (misc
   registers), detect Write-After-Write conflicts and force serialization when
   a prior write is still in-flight.
5. **Squash recovery** — On pipeline squash, restore the RenameMap to the correct
   pre-squash state via ROB walking and populate the `freeingInProgress` buffer
   with squashed physical registers.
6. **History management** — Track in-flight rename mappings for commit-time
   register reclamation and squash-time undo (via ROB entry fields in this spec,
   replacing gem5's `historyBuffer`).

> **Important — gem5's `historyBuffer` is NOT required in hardware:** The
> `historyBuffer[tid]` (`std::list<RenameHistory>` at
> [rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) is a
> gem5-specific data structure used for squash recovery and commit-time
> reclamation. This spec replaces it entirely: squash recovery uses the ROB
> walk interface (`rob_squash_walk_*`, Section 3.7), and commit-time
> reclamation uses `cmt_fl_free_req_*` signals driven by Commit reading ROB
> entries (Section 2.5). A hardware implementation must **not** implement the
> `historyBuffer` — the ROB entries carry the equivalent fields
> (`robii_flat_dest_reg`, `robii_phys_dest_reg`, `robii_prev_phys_reg`,
> `robii_seqnum`; see Section 2.5 for the mapping). See Section 7.2 for the
> full comparison.

### 1.2 Pipeline Position

```
  Fetch → Decode → [RENAME] → IEW → Commit
                      ↕          ↕
                   RenameMap   Scoreboard
                      ↕          ↕
                   FreeList      ROB
```

---

## 2. Detailed Functionality

### 2.1 Per-Cycle Processing (`tick()`)

The Rename stage processes one cycle of work in the following order:

1. **Sort incoming instructions** (`sortInsts`) — Distribute instructions from
   the `decode_to_rename` interface into per-thread `insts[tid]` queues.
2. **Check signals and update state** (`checkSignalsAndUpdate`) — For each
   active thread: read free-entry counts, read stall signals, handle squashes,
   evaluate state transitions.
3. **Rename instructions** (`rename`) — For each active thread: based on the
   thread's current state, attempt to rename instructions and forward them to
   IEW.
4. **Update global status** — If any thread's status changed, update the
   stage-level `Active`/`Inactive` status.
5. **Process commit notifications** — For each thread: if `doneSeqNum > 0` and
   no squash is in progress, reclaim old physical registers via
   `removeFromHistory()`. (**gem5 flow only** — in this spec's HW deviation,
   Commit owns register reclamation via `cmt_fl_free_req_*` signals and this
   step is eliminated. See Section 3.3.14.) Commit frees `prevPhysReg` in the
   same cycle as the commit event — the FreeList block spec (Section 2.4.1)
   clarifies that `cmt_fl_free_req_*` is combinational (0-cycle latency),
   matching gem5's `freeList->addReg()` which returns immediately.
6. **Update in-flight counters** — For each thread: decrement `instsInProgress`,
   `loadsInProgress`, `storesInProgress` by the number of instructions dispatched
   by IEW this cycle (reported via `bc_iq_dispatched`, `bc_dispatched_to_lq`,
   `bc_dispatched_to_sq`).

> **Loop iteration convention:** In gem5, steps 2–3 iterate over
> `*activeThreads` (the live-thread list), while step 6 iterates over
> `0..numThreads` (all hardware threads). This inconsistency is benign because
> inactive threads have zero in-flight counts. A hardware implementation should
> adopt a single convention: **iterate `*activeThreads` for all per-thread
> processing** (steps 2–3 and step 6), and iterate `0..numThreads` only for
> reset/initialization (Section 2.17). This avoids unnecessary iteration over
> idle threads during normal operation while ensuring complete state coverage
> during reset.

> **`readFreeEntries` conditional update:** Free-entry counts from the backward
> bus are only updated when the corresponding `bc_used_*` signal is asserted
> for that cycle. This gating protocol prevents stale zero-values from
> overwriting valid cached counts on cycles where the structure was not accessed:
> - `bc_used_iq[tid]` gates `bc_free_iq_entries[tid]` and LQ/SQ entries
>   (`bc_used_lsq[tid]` gates `bc_free_lq_entries` / `bc_free_sq_entries`)
> - `bc_used_rob[tid]` gates `bc_free_rob_entries[tid]` and `bc_rob_empty[tid]`
>
> A hardware implementation with combinational occupancy readback (see
> Section 2.6.5 for the optimization and its implications) can eliminate this
> gating by always providing valid counts.
>
> **Conditional update protocol diagram:**
>
> ```
>                    ┌──────────────────────────────────────────────────┐
>                    │          readFreeEntries(tid) Protocol            │
>                    └──────────────────────────────────────────────────┘
>
>   IEW → bc_used_iq[tid] ──┐
>                            ├── N: hold cached freeEntries.iqEntries
>   IEW → bc_free_iq_entries ┤
>                            └── Y: update freeEntries.iqEntries ← bc_free_iq_entries
>
>   IEW → bc_used_lsq[tid] ──┐
>                             ├── N: hold cached freeEntries.lqEntries, sqEntries
>   IEW → bc_free_lq/sq_entries ┤
>                             └── Y: update freeEntries.{lq,sq}Entries ← bc_free_{lq,sq}_entries
>
>   Commit → bc_used_rob[tid] ──┐
>                                ├── N: hold cached freeEntries.robEntries, emptyROB
>   Commit → bc_free_rob_entries ┤
>                                └── Y: update freeEntries.robEntries ← bc_free_rob_entries
>                                       update emptyROB ← bc_rob_empty
> ```
>
> **Rationale:** In gem5, the `usedIQ`/`usedLSQ`/`usedROB` signals indicate
> whether the corresponding structure was accessed this cycle. If not accessed,
> the free-entry count on the backward bus may be stale (e.g., zero from
> initialization). The gating prevents these stale values from overwriting
> valid cached counts. With combinational readback (Section 2.6.5), the counts
> are always valid and the gating is unnecessary.

### 2.2 RenameMap Lookup and Update

#### 2.2.1 Source Register Renaming (`renameSrcRegs`)

For each source register in the instruction:

1. **Flatten** the architectural register ID (resolve ISA-specific aliases such
   as R0-vs-Zero, vector-element sub-registers, etc.). The flattening step
   produces a canonical `RegId` that the RenameMap can look up directly.

   > **Flatten latency classification:** The `flatten()` operation is
   > ISA-specific and may be either combinational or require a lookup table:
   > - **Combinational (typical):** For simple alias resolution (e.g., R0 →
   >   Zero, condition-code mapping), `flatten()` is a few gate levels of
   >   muxing — well within the rename critical path. This is the common case
   >   for RISC ISAs (ARM, RISC-V).
   > - **ROM lookup (rare):** For complex sub-register encoding (e.g., vector
   >   element indices that require a table to resolve the canonical `RegId`),
   >   `flatten()` may require a small ROM lookup. This adds ~200–300 ps of
   >   latency and may require pipelining if it falls on the critical path.
   >   A hardware implementation should verify the ISA-specific `flatten()`
   >   complexity and budget accordingly. If ROM lookup is needed, the
   >   `flatten` step should be moved to the Decode stage (before the
   >   `decode_to_rename` pipeline register) to avoid impacting the rename
   >   critical path.
2. **Lookup** the current physical register mapping via
   `renameMap[tid]->lookup(flatReg)` → `rmap_lookup_req_valid` /
   `rmap_lookup_phys_reg`.
3. **Query the Scoreboard** for readiness via `sb_rename_query_valid` /
   `sb_rename_query_phys_reg` / `sb_rename_query_ready`. If ready, call
   `inst->markSrcRegReady(src_idx)`.
4. **Write** the physical source register into the instruction bundle
   (`ri_inst_phys_src_reg[src_idx]`).

> **MiscRegClass source lookup behavior:** For MiscRegClass source registers,
> the RenameMap lookup returns the same physical register as the architectural
> register (identity mapping — matching the destination behavior in Section
> 2.2.2). The Scoreboard query at step 3 then checks readiness. For
> `isAlwaysReady()` misc registers, the Scoreboard returns `true`
> unconditionally (see Scoreboard block spec Section 2.3). For non-serializing
> fixed-mapping misc registers, the Scoreboard returns the actual readiness
> state, which may be `false` if a prior write is still in-flight — this is
> the condition detected by the WAW hazard check (Section 2.9). The lookup and
> Scoreboard query are unconditional for all source register classes including
> MiscRegClass, matching gem5's `renameSrcRegs()` at
> [rename.cc:1061](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1061) which
> calls `map->lookup(flat_reg)` for every source register.

#### 2.2.2 Destination Register Renaming (`renameDestRegs`)

> **Ordering constraint:** For each instruction, source registers are renamed
> (`renameSrcRegs`) **before** destination registers (`renameDestRegs`). This
> ordering is critical for intra-bundle dependency handling (Section 2.10):
> if dests were renamed first, the source lookup would incorrectly see the new
> mapping produced by the same instruction's own destination rename. This
> matches gem5's ordering at [rename.cc:744-746](file:///home/cp/gem5/src/cpu/o3/rename.cc#L744-L746).

For each destination register in the instruction:

1. **Flatten** the architectural register ID and transfer the pinned-writes
   count from the original `RegId` to the flattened `RegId`
   (`flat_dest_regid.setNumPinnedWrites(dest_reg.getNumPinnedWrites())`).
2. **Rename** via `renameMap[tid]->rename(flatDestReg)` → `rmap_rename_req_valid` /
   `rmap_rename_arch_reg` → returns `{newPhysReg, prevPhysReg}`.
   - For renameable registers: the FreeList allocates a new physical register
     internally. The rename response carries both the new and previous physical
     registers.
   - For misc registers (non-renameable): returns `{physReg, physReg}` (same
     register for both — no allocation from FreeList).
3. **For non-serializing fixed-mapping registers** (misc regs where
   `newPhysReg == prevPhysReg`), increment the pinned-writes counter on the
   physical register. This tracks the number of in-flight writers so that
   the WAW hazard detection (Section 2.9) can correctly identify when all
   prior writes have completed.

> **Pinned-writes increment is internal to the RenameMap:** The
> `setNumPinnedWrites()` / `setNumPinnedWritesToComplete()` calls in gem5
> ([rename.cc:1133](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1133)) are
> handled internally by the RenameMap as part of the `rename()` operation.
> No separate interface signal is needed — the RenameMap updates the
> pinned-writes counter on the physical register when processing the rename
> request. The counter is used by the WAW hazard detection logic
> (Section 2.9) which reads it via the RenameMap lookup. See the top-level
> spec Section 3.3.1 note on `setNumPinnedWrites()` for the gem5 reference.
4. **Unset** the new physical register in the Scoreboard (`sb_unset_req_valid` /
   `sb_unset_phys_reg`) to mark it as not-ready.
5. **Write** the physical destination register and previous physical register into
   the instruction bundle (`ri_inst_phys_dest_reg[dest_idx]`,
   `ri_inst_prev_phys_reg[dest_idx]`).
6. **Write** the flattened architectural destination register ID into the
   instruction bundle (`ri_inst_flat_dest_reg[dest_idx]`).

> **Sequencing note:** The Scoreboard unset (step 4) must occur before the ROB
> entry is written (step 6, which is part of the ROB insertion in Section 2.5).
> This is because the ROB entry's `phys_dest_reg` field identifies the register
> that was unset, and the unset must be visible to subsequent Scoreboard queries
> before the instruction is visible in the ROB. In gem5, this ordering is
> implicit: `scoreboard->unsetReg()` at [rename.cc:1139](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1139)
> is called before the history buffer entry is created at
> [rename.cc:1149-1153](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1149-L1153).

### 2.3 FreeList Allocation

The FreeList is accessed implicitly through the RenameMap's `rename()` call. When
a renameable destination register is renamed, the RenameMap internally calls
`freeList->getReg(regClass)` to allocate a new physical register.

Rename does **not** directly drive `fl_alloc_req_valid` — the allocation is
encapsulated within the RenameMap request/response protocol. The RenameMap response
returns the newly allocated physical register. If the FreeList is empty for the
requested register class, the `fl_alloc_empty` flag propagates through the
RenameMap's `canRename()` check (see Section 2.8).

### 2.4 Scoreboard Operations

Rename interacts with the Scoreboard in three ways:

| Operation | When | Signal |
|-----------|------|--------|
| **Unset (mark busy)** | When allocating a new physical destination register | `sb_unset_req_valid`, `sb_unset_phys_reg` |
| **Query readiness** | For each source register at rename time | `sb_rename_query_valid`, `sb_rename_query_phys_reg` → `sb_rename_query_ready` |
| **Set ready (squash recovery)** | When undoing squashed destination mappings | `sq_sb_set_req_valid`, `sq_sb_set_phys_reg` |

The Scoreboard query is on the critical path — it must complete in the same
cycle as the rename operation. The IQ also queries the Scoreboard at dispatch
time (Section 3.3.6 of the parent spec); hardware may share read ports if
accesses are non-overlapping, or provide separate ports.

> **`sb_unset_req_valid` vs IQ's `addToProducers()`:** These are two separate
> state updates that serve different purposes:
>
> - **`sb_unset_req_valid`** (Rename → Scoreboard) marks the new destination
>   physical register as **not ready** in the **main Scoreboard**. This is the
>   authoritative readiness tracking used by the IQ's wakeup logic. Without
>   this unset, the IQ would incorrectly believe the destination register is
>   ready (it may have been ready from a previous producer that has since been
>   renamed away).
>
> - **IQ's `addToProducers()`** (IQ-internal) adds the instruction to the IQ's
>   internal dependency tracking (source-ready bitmap and producer CAM). This
>   is a separate **IQ-internal state store** that tracks which instructions
>   in the IQ are waiting for which producers. It does not replace the main
>   Scoreboard — both are needed because they track different state.
>
> Both updates are required for correct operation. The `sb_unset_req_valid`
> is the Rename block's responsibility; the IQ's internal update is the IQ's
> responsibility and is not visible on the Rename↔Scoreboard interface.

### 2.5 ROB Insertion (HW Deviation from gem5)

> **Deviation:** In gem5, `rob->insertInst()` is called by the **Commit** stage
> (`commit.cc:1314`), not by Rename. This spec consolidates insertion into the
> Rename stage, eliminating the `rename_to_commit` forward path and reducing
> pipeline latency.

Rename inserts each renamed instruction into the ROB via the `rob_insert_*`
interface. Each ROB entry carries:

- Sequence number, thread ID, PC
- Per-destination: `flat_dest_reg`, `phys_dest_reg`, `prev_phys_reg`
  (critical for squash recovery)
- Store flag, misc register destination indices

See Section 3.4.16 of the parent spec for the full `rob_insert_inst` field
breakdown. Section 3.8 of this spec provides the same fields from the Rename
insert perspective.

**ROB entry fields required for history buffer elimination:**

Since this spec eliminates gem5's `historyBuffer` (Section 7.2), the ROB entry
must carry the fields that the history buffer previously provided. The mapping
from `RenameHistory` fields ([rename.hh:301-320](file:///home/cp/gem5/src/cpu/o3/rename.hh#L301-L320))
to ROB entry fields is:

| `RenameHistory` field | ROB entry field | Purpose |
|-----------------------|-----------------|---------|
| `archReg` | `robii_flat_dest_reg[MaxDestRegs]` | Squash recovery: `rmap_set_req(archReg, prevPhysReg)` restores the old mapping |
| `newPhysReg` | `robii_phys_dest_reg[MaxDestRegs]` | Squash recovery: added to `freeingInProgress`; Commit: identifies committed mapping |
| `prevPhysReg` | `robii_prev_phys_reg[MaxDestRegs]` | Squash recovery: `rmap_set_req` target; Commit-time reclamation: `cmt_fl_free_req(prevPhysReg)` frees the old physical register |
| `instSeqNum` | `robii_seqnum` | Ordering: determines walk boundaries for squash and commit |

**Commit-time reclamation flow (replaces `removeFromHistory()`):**

In gem5, `removeFromHistory()` ([rename.cc:991-1043](file:///home/cp/gem5/src/cpu/o3/rename.cc#L991-L1043))
walks the `historyBuffer` from oldest to newest, freeing `prevPhysReg` for each
entry where `newPhysReg != prevPhysReg`. In this spec, Commit performs the
equivalent operation by reading ROB entries in program order (head → tail) and
driving `cmt_fl_free_req_*(prevPhysReg)` for each committed instruction's
destination registers where `phys_dest_reg != prev_phys_reg`. The ROB entry
fields `robii_prev_phys_reg` and `robii_phys_dest_reg` are therefore **essential**
for correct commit-time register reclamation — they must be present in every
ROB entry and must be readable by Commit at commit time.

> **Commit-time reclamation edge cases:** In gem5, `removeFromHistory()` has two
> defensive checks: (1) `historyBuffer[tid].empty()` at
> [rename.cc:1001](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1001) — early
> return if no entries to reclaim, and (2) `hb_it->instSeqNum > inst_seq_num`
> at [rename.cc:1004](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1004) —
> early return on old sequence number (can occur after a syscall squashed all
> younger entries). In this spec's ROB-based approach, these edge cases are
> handled implicitly: (1) an empty ROB has no entries to reclaim (the commit
> head equals the tail), and (2) the commit head always advances in program
> order, so a sequence-number discontinuity from a prior squash does not cause
> incorrect reclamation — the ROB entries after the squash point were already
> removed during squash recovery. A hardware implementation should ensure that
> the commit head advancement logic correctly handles the case where the ROB
> is empty (no reclamation needed) and where a squash has removed entries
> between the commit head and tail (the head advances to the squash point).

The `rob_insert_set_can_commit` flag is asserted for instructions that bypass
normal writeback and should be marked as commit-ready at insert time. This
includes: NOPs, store conditionals, barriers, non-speculative ops, and any
instruction where `inst->canCommit()` returns true at rename time. In gem5,
`canCommit` is set by Commit after reading from the `rename_to_commit` buffer;
this spec shifts that determination to Rename-time, eliminating the latency
of the Commit-mediated path (see Section 7.1).

**`rob_insert_set_can_commit` assertion logic (pseudocode):**

```
rob_insert_set_can_commit[i] =
    inst.isNop()
    || inst.isStoreConditional()
    || inst.isBarrier()
    || inst.isNonSpeculative()
    || inst.canCommit()     // ISA-specific: e.g., serializing writes
```

For NOPs, `rob_insert_set_can_commit` must be accompanied by
`rob_insert_set_executed` (NOPs bypass IQ insertion entirely — see
Section 3.7.1). In gem5, `setCanCommit()` is called by IEW after execution
completes (e.g., at [iew.cc:1002](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1002)
for AMOs, [iew.cc:1035](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1035) for
store conditionals) and by Commit at
[commit.cc:1342](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1342). This spec
consolidates the determination to rename time for instructions whose
commit-readiness is known statically (NOPs, barriers) or at rename-time
(non-speculative, store conditionals). Instructions whose commit-readiness
depends on execution results (e.g., AMOs that may fail) are handled by IEW
setting `canCommit` after writeback, as in gem5.

### 2.6 Structural Hazard Checking

Before renaming an instruction, Rename checks that downstream structures have
sufficient capacity. Free-entry counts are read from the backward bus signals
and adjusted for in-flight instructions (or using combinational read-back).

#### 2.6.1 ROB Capacity

```
free_rob = bc_free_rob_entries[tid]
           - (instsInProgress[tid] - bc_iq_dispatched[tid])
```

If `free_rob ≤ 0`, Rename blocks with `FullSource = ROB`.

#### 2.6.2 IQ Capacity

```
free_iq = bc_free_iq_entries[tid]
          - (instsInProgress[tid] - bc_iq_dispatched[tid])
```

If `free_iq ≤ 0`, Rename blocks with `FullSource = IQ`.

#### 2.6.3 LQ Capacity (per-instruction check)

Only checked for load instructions (`inst->isLoad()`):

```
free_lq = bc_free_lq_entries[tid]
          - (loadsInProgress[tid] - bc_dispatched_to_lq[tid])
```

If `free_lq ≤ 0`, Rename breaks the rename loop with `FullSource = LQ`.

#### 2.6.4 SQ Capacity (per-instruction check)

Only checked for store and atomic instructions (`inst->isStore() || inst->isAtomic()`):

```
free_sq = bc_free_sq_entries[tid]
          - (storesInProgress[tid] - bc_dispatched_to_sq[tid])
```

If `free_sq ≤ 0`, Rename breaks the rename loop with `FullSource = SQ`.

> **Formula pattern:** All four structural hazard checks follow the same pattern:
> `free_available = bc_free_X_entries[tid] - in_flight_adjustment`.
> The in-flight adjustment depends on which counter is decremented by the
> `bc_iq_dispatched`/`bc_dispatched_to_lq`/`bc_dispatched_to_sq` signals.
> See Section 2.15 for the counter definitions and the pseudocode in
> Section 8.3 for how these formulas are used in the rename loop.
> With combinational occupancy readback (see Section 2.6.5), all
> formulas simplify to direct `bc_free_*_entries[tid]` reads.

#### 2.6.5 Priority

The `min(free_rob, free_iq)` is computed first (ROB and IQ are checked for all
instructions). LQ and SQ are checked per-instruction inside the rename loop.
The blocking source is reported as the structure with the fewest free entries.

The `FullSource` enum (`ROB`, `IQ`, `LQ`, `SQ`, `NONE`) tracks which structure
caused a stall. It is used to increment the corresponding per-source stall
statistic (`incrFullStat`). It does not affect functional behavior beyond
statistics.

> **HW optimization:** If the backward bus provides combinational (same-cycle)
> occupancy readback (recommended — see parent spec Section 4 for the
> architectural definition), the `instsInProgress` / `loadsInProgress` /
> `storesInProgress` shadow counters are unnecessary and the formulas simplify
> to direct free-entry reads. This is the authoritative reference for the
> combinational readback optimization; other mentions in this spec
> (Sections 2.1, 2.6.4, 2.14) cross-reference this note.
>
> **Write-bypass requirement:** Combinational readback alone is insufficient
> to eliminate the shadow counters. The readback must include a **write-bypass
> path** — same-cycle writes (ROB insertions by Rename, IQ/LQ/SQ dispatches
> by IEW) must be reflected in the occupancy count returned to Rename in the
> same cycle. Without this bypass, a gap still exists: Rename inserts N
> instructions into the ROB in cycle C, but the ROB's occupancy count read
> by Rename in cycle C does not yet reflect those N insertions, requiring
> the shadow counter to track the delta. With the bypass, the ROB reports
> `free_entries = total - (current_occupancy + same_cycle_inserts)`, and
> Rename can use this value directly without adjustment.
>
> The bypass is implemented as follows:
> - **ROB:** `bc_free_rob_entries[tid]` = ROB free count **minus** same-cycle
>   `rob_insert_req_valid[]` assertions (combinational subtract).
> - **IQ:** `bc_free_iq_entries[tid]` = IQ free count **minus** same-cycle
>   `rename_to_iew` valid instructions (combinational subtract).
> - **LQ/SQ:** `bc_free_lq/sq_entries[tid]` = LQ/SQ free count **minus**
>   same-cycle load/store dispatches from `rename_to_iew`.
>
> This bypass eliminates the `instsInProgress` adjustment formula
> (`freeEntries - (inProgress - dispatched)`) entirely: the read value
> already accounts for both in-flight and same-cycle instructions.

### 2.7 Serialization Handling

#### 2.7.1 SerializeBefore

When an instruction with the `SerializeBefore` flag is encountered:

1. Rename enters the `SerializeStall` state for the thread.
2. The instruction is held in a per-thread register (`serializeInst[tid]`).
3. Rename signals `bc_rename_block[tid]` to Decode.
4. The stall persists until **both** `bc_rob_empty[tid]` is asserted **and**
   `instsInProgress[tid] == 0`. **HW deviation:** When `instsInProgress` is
   eliminated (Section 7.5), the exit condition simplifies to `bc_rob_empty[tid]`
   alone, since combinational readback with write-bypass eliminates the in-flight
   gap.

   > **Signal choice note:** The exit condition uses `bc_rob_empty` (the
   > backward bus signal from Commit), **not** `rob_is_empty` (the direct
   > structural ROB signal). These differ: `bc_rob_empty` is a four-way
   > conjunction that additionally requires all stores to have completed
   > writeback, while `rob_is_empty` is a simple head==tail check. Using
   > `rob_is_empty` instead of `bc_rob_empty` would incorrectly exit
   > `SerializeStall` while stores are still in flight. See Section 3.7.2 for
   > the full naming clarification table comparing `rob_is_empty`,
   > `bc_rob_empty`, and `emptyROB[tid]`.
5. When the stall resolves, the `SerializeBefore` flag is cleared
   (`inst->clearSerializeBefore()`), and the instruction is re-queued at the
   front of the rename input for re-processing. If the `skidBuffer[tid]` is
   non-empty, the instruction is pushed to the front of the skid buffer;
   otherwise it is pushed to the front of `insts[tid]`
   ([rename.cc:1435-1438](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1435-L1438)).

**Triggers for `SerializeBefore`:**
- Explicit serialization instructions (e.g., `mbar`, `sync`).
- WAW hazard on non-serializing fixed-mapping registers (see Section 2.9).

**`TempSerializeBefore` vs permanent `SerializeBefore`:** A `TempSerializeBefore`
is set by the WAW hazard detection (Section 2.9) and differs from a permanent
`SerializeBefore` in two ways:
- It does **not** set `SerializeHandled` on the instruction. This means that if
  the instruction is still at the front of the queue after the `SerializeStall`
  resolves, it will be re-evaluated: if the WAW hazard has cleared (the prior
  writer completed), the `TempSerializeBefore` flag will have been cleared and
  the instruction proceeds normally. If the hazard persists, it will be
  re-tagged and re-stalled.
- It increments the `tempSerializing` statistic rather than `serializing`.

A permanent `SerializeBefore` (from an explicit serialization instruction or
`SerializeAfter` propagation) sets `SerializeHandled`, preventing re-evaluation
on subsequent cycles.

#### 2.7.2 SerializeAfter

When a `SerializeAfter` instruction (e.g., store conditional) is encountered:

1. The instruction passes through Rename normally (it is **not** stalled).
2. The **next** instruction in the rename queue is tagged as `SerializeBefore`
   via `inst_list.front()->setSerializeBefore()` (gem5 approach) **or** the
   `bc_serialize_after_active` signal is asserted (spec's HW deviation — see
   Section 2.5 of the parent spec).

**gem5 edge case — `serializeOnNextInst`:** When a `SerializeAfter` instruction
is the last in the current rename batch, there is no "next instruction" to mark.
The per-thread flag `serializeOnNextInst[tid]` is set. On the next rename cycle:
- If `emptyROB[tid] && instsInProgress[tid] == 0`, the flag is cleared (no
  serialization needed).
- If new instructions are available, the first is tagged as `SerializeBefore`.
- Otherwise, the flag persists.

The flag is cleared during squash recovery.

> **HW deviation note — `serializeOnNextInst` is entirely eliminated:** The
> `bc_serialize_after_active` approach (Section 2.5 of the parent spec)
> eliminates the `serializeOnNextInst` flag and its associated edge case
> entirely. When this HW deviation is adopted, the `serializeOnNextInst[tid]`
> per-thread state variable (Section 2.13) is removed, the
> `serializeAfter()` function ([rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465))
> is not implemented, and the `serializeOnNextInst` handling block in the
> rename loop pseudocode (Section 8.3) is omitted. The IQ's
> `bc_serialize_after_active` signal handles the serialization constraint
> without requiring Rename to track any per-instruction state across cycles.
> This elimination is well-justified because the signal-based approach is
> strictly more general: it handles the "last-in-batch" case (where gem5
> needs `serializeOnNextInst`) and the "SerializeAfter followed by squash"
> case (where gem5 must clear the flag during squash recovery) uniformly
> through the signal's assertion/deassertion lifecycle.
>
> **`bc_serialize_after_active` interaction with squash:** If the
> `SerializeAfter` instruction itself is squashed (its `seqNum > squash_seq_num`),
> Commit deasserts `bc_serialize_after_active[tid]` as part of the squash
> processing — the instruction is no longer in-flight, so the serialization
> constraint is removed. This is handled automatically by the signal lifecycle:
> Commit asserts the signal when the `SerializeAfter` instruction enters the ROB
> and deasserts it when the instruction either commits or is squashed. No
> explicit Rename-side logic is needed to handle this case.

### 2.8 Physical Register Availability Check

Before processing each instruction, Rename checks
`renameMap[tid]->canRename(inst)` to verify sufficient free physical registers
exist for all destination registers. If the check fails:

1. `blockThisCycle = true`
2. The instruction is pushed back to the front of the rename queue.
3. Rename enters `Blocked` state.

**Authoritative definition of the register availability signaling chain:**

The availability check follows a single authoritative path from FreeList to
Rename's rename loop decision:

```
FreeList per-class FIFO
    │
    ├─→ fl_alloc_empty[NumRegClasses]     (per-class empty flag, always valid)
    │       │
    │       └─→ rmap_free_entries[NumRegClasses_renameable]  (per-class free count,
    │               │                                        derived from FreeList)
    │               │
    │               └─→ canRename(inst)     (per-instruction: checks each dest
    │                       │                reg class has free entries > 0)
    │                       │
    │                       └─→ canRenamePreCheck()  (pre-scan: checks the first
    │                               │              instruction in the bundle)
    │                               │
    │                               └─→ rename loop decision
    │                                   (blockThisCycle if false)
    │
    └─→ freeList.numFreeRegs(class)       (gem5: direct query via
                                           SimpleFreeList::numFreeRegs())
```

**Signal definitions (authoritative):**

| Signal | Source | Width | Description |
|--------|--------|-------|-------------|
| `fl_alloc_empty[C]` | FreeList | `NumRegClasses` | Per-class empty flag. Asserted when class `C` has zero free registers. Always valid — not gated by any request. |
| `rmap_free_entries[C]` | RenameMap | `log2(NumPhysRegs+1) × NumRegClasses_renameable` | Per-class free physical register count for renameable classes only. Derived from `fl_alloc_empty` (zero when empty, nonzero count otherwise). `NumRegClasses_renameable` (=7) is used instead of `NumRegClasses` (=8) because `MiscRegClass` has no FreeList. In gem5, this is `SimpleRenameMap::numFreeEntries()` → `SimpleFreeList::numFreeRegs()`. A hardware implementation using the full `NumRegClasses` width must hardwire `rmap_free_entries[MiscRegClass]` to a non-zero sentinel value. |
| `rmap_can_rename_result` | RenameMap | 1 | Aggregated result: true iff `rmap_free_entries[C] > 0` for every register class `C` used by the instruction's destinations. **Pre-computed by the RenameMap** from `fl_alloc_empty[]` per class — Rename does not need to read `rmap_free_entries[]` and perform the reduction itself. The RenameMap evaluates this as a NOR reduction of `fl_alloc_empty[C]` for each class `C` that the instruction's destinations require. Evaluated by `canRename()` before the rename loop. |

**canRename() implementation (per-instruction):**

For each destination register class `C` used by the instruction:

```
if rmap_free_entries[C] == 0:
    rmap_can_rename_result = false
```

This matches gem5's `UnifiedRenameMap::canRename()` at `rename_map.cc:120-129`,
which iterates over all register classes and checks `inst->numDestRegs(C) >
renameMaps[C].numFreeEntries()`.

> **Same-cycle allocation accounting:** When multiple instructions are renamed
> in the same cycle, the per-instruction `canRename()` check inside the rename
> loop must account for FreeList registers already consumed by earlier
> instructions in the same cycle. The **RenameMap bypass write buffer**
> (Section 2.10) handles this accounting: each same-cycle rename allocation
> decrements the effective `rmap_free_entries[C]` count, and the `canRename()`
> check for subsequent instructions reads the adjusted count. The bypass write
> buffer is already required for intra-bundle dependency handling (Section
> 2.10), so no separate FreeList per-cycle allocation counter is needed — the
> same mechanism serves both purposes. Without this accounting, a bundle of
> instructions could collectively request more FreeList registers than are
> available, causing the later instructions to fail at allocation time (after
> `canRename()` passed). The accounting ensures that `canRename()` returns
> false for an instruction whose register class has been exhausted by earlier
> same-cycle allocations.

> **MiscRegClass handling:** MiscRegClass does not consume FreeList entries
> (Section 2.2.2: identity mapping returns `{physReg, physReg}`). The
> `fl_alloc_empty[MiscRegClass]` flag is always deasserted (never empty),
> and `rmap_free_entries[MiscRegClass]` always reports a nonzero count.
> Therefore, `canRename()` effectively skips MiscRegClass — it never blocks
> on misc register availability. For most instructions, `numDestRegs(MiscRegClass)`
> is 0, so the class is not even checked. For instructions with misc register
> destinations, the check passes trivially because the FreeList is never empty
> for this class.

**canRenamePreCheck() (pre-scan before rename loop):**

Before entering the per-instruction rename loop, `canRenamePreCheck()` evaluates
`canRename()` for the first instruction in the bundle. If it returns false,
the entire rename loop is skipped and `blockThisCycle` is set. This avoids
wasting rename bandwidth on a cycle where no instructions can make progress.
See Section 4.1 Phase 2 step 1a for the timing.

> **Naming clarification:** `canRenamePreCheck()` (previously called
> `canRenamePreCheck()`) checks only the **first instruction** in the bundle,
> not the entire bundle. This matches gem5's behavior at
> [rename.cc:639-645](file:///home/cp/gem5/src/cpu/o3/rename.cc#L639-L645),
> where the pre-scan is a quick check before entering the rename loop. The
> name "PreCheck" reflects the actual behavior (a pre-scan of the first
> instruction), avoiding the implication that the entire bundle is checked.
>
> **Relationship to `canRenameBundle()` in other specs:** The RenameMap block
> spec (Section 2.7) and FreeList block spec (Section 2.2) describe
> `canRenameBundle()`, which sums per-class destination counts across **all**
> instructions in the bundle and checks against `rmap_free_entries[]`. This is
> a more conservative check that guarantees the entire bundle can be renamed
> before entering the loop. The two checks serve different purposes:
> `canRenamePreCheck()` is a lightweight early-exit optimization (avoids
> entering the rename loop when the first instruction is register-starved),
> while `canRenameBundle()` is a stronger guarantee (ensures no partial rename
> will occur). A hardware implementation may use either approach; the Rename
> block spec's `canRenamePreCheck()` is the default matching gem5's behavior,
> and `canRenameBundle()` is an optional stronger alternative.

> **Trade-off note:** `canRenamePreCheck()` only checks the first instruction.
> If the first instruction passes but a later instruction in the same bundle
> fails per-instruction `canRename()`, the rename loop will process the earlier
> instructions (which are committed to the pipeline — see "Partial rename
> handling" below) and then set `blockThisCycle` on the failing instruction.
> This means `blockThisCycle` can be set even when `canRenamePreCheck()` passed.
> The pre-scan optimization saves a full rename loop iteration when the first
> instruction is register-starved, at the cost of potentially processing one
> or more instructions before blocking. This trade-off is favorable because
> partial rename progress is still forward progress — the successfully renamed
> instructions advance through the pipeline.

**canRenamePreCheck failure behavior:**

When `canRenamePreCheck()` returns false for the first instruction:

- `blockThisCycle = true`
- `rmap_can_rename_result = false`
- The instruction remains at the front of the rename queue (not popped)
- `stats.fullRegistersEvents++` is incremented
- Rename enters `Blocked` state via `block(tid)`
- `bc_rename_block[tid]` is asserted to Decode
- No `ri_valid` slots are driven for this thread this cycle
- No `rob_insert_req_valid` slots are driven for this thread this cycle

**Hardware implementation note:** A hardware implementation may equivalently
check `fl_alloc_empty` per register class directly (bypassing
`rmap_free_entries`), or maintain a `rmap_free_entries[]` register array that
shadows the FreeList counts (updated on each allocation and free). The
`fl_alloc_empty` path is simpler (single-bit flags) but provides less
information for the `canRenamePreCheck()` pre-scan; the `rmap_free_entries`
path provides exact counts, enabling the pre-scan to determine how many
instructions can be renamed before blocking.

**Partial rename handling (per-instruction `canRename()` failure inside the
rename loop):** When `canRenamePreCheck()` passes for the first instruction but
a later instruction in the same cycle fails the per-instruction `canRename()`
check, the earlier instructions that were already renamed in this cycle **are
committed** — they have already been written to the `rename_to_iew` pipeline
register and inserted into the ROB. The failing instruction is pushed back to
the front of the rename queue, `blockThisCycle` is set, and Rename enters
`Blocked` state. This partial-commit behavior matches gem5's rename loop
([rename.cc:625-770](file:///home/cp/gem5/src/cpu/o3/rename.cc#L625-L770)):
the loop processes instructions sequentially, and each successfully renamed
instruction is immediately forwarded; there is no rollback mechanism for
partially-renamed bundles. Hardware implementations must ensure that the
`canRename()` check for each instruction accounts for FreeList registers
already consumed by earlier instructions in the same cycle (the RenameMap's
bypass write buffer and FreeList's per-cycle allocation counter handle this
internally).

### 2.9 WAW Hazard Detection for Fixed-Mapping Registers

`handleMiscRegWaW(inst, tid)` — For each misc register destination:

1. Look up the current physical register mapping: `map->lookup(flatReg)`.
2. If the physical register is:
   - `MiscRegClass` **AND**
   - `!isAlwaysReady()` (see Scoreboard block spec Section 2.3 for the
     `isAlwaysReady()` definition and its role in fixed-mapping register
     handling; also referenced in Section 2.11 squash recovery) **AND**
   - scoreboard indicates not-ready (`!scoreboard->getReg(physReg)`)
3. Then mark the instruction as `SerializeBefore` (`inst->setSerializeBefore()`).

This prevents two in-flight producers from writing the same fixed-mapping
physical register, which the IQ's dependency graph cannot distinguish.

> **Cross-reference to Scoreboard block spec:** The `isAlwaysReady()` check
> that determines whether a misc register is a serializing fixed-mapping
> register is defined in the Scoreboard block spec Section 2.3. The same
> check is used during squash recovery (Section 2.11) to determine whether
> `scoreboard->setReg()` has a meaningful effect. A hardware implementor
> should read the Scoreboard block spec Section 2.3 for the complete
> definition of `isAlwaysReady()` and its role in distinguishing renameable
> registers from fixed-mapping registers.

### 2.10 Intra-Bundle Dependency Handling

**Problem:** When multiple instructions are renamed in the same cycle, an
instruction I+1 may have a source register that depends on instruction I's
destination register (within the same rename bundle). In gem5, sequential
processing with in-place map updates handles this automatically. In hardware,
the RenameMap is implemented as SRAM with registered writes, so a same-cycle
write is not visible to subsequent reads without special handling.

**Solution:** A **bypass write buffer** (CAM) intercepts RenameMap lookups
and returns the most recent same-cycle write for matching architectural
registers. The Scoreboard also requires a same-cycle bypass for unset
operations. Together, these bypass mechanisms ensure that intra-bundle
dependencies are resolved correctly, matching gem5's sequential semantics.

---

When multiple instructions are renamed in the same cycle, an instruction
I+1 may have a source register that depends on instruction I's destination
register (within the same rename bundle). This intra-bundle dependency must
be handled correctly so that instruction I+1 sees the **new** physical
register mapping produced by instruction I, not the stale pre-rename mapping.

**gem5 approach:** In gem5, instructions are processed sequentially within the
rename loop ([rename.cc:625-770](file:///home/cp/gem5/src/cpu/o3/rename.cc#L625-L770)).
For each instruction, `renameSrcRegs()` is called first, then
`renameDestRegs()`. Since `renameDestRegs()` calls `map->rename()` which
updates the rename map in-place ([rename.cc:1135](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1135)),
instruction I+1's `renameSrcRegs()` automatically sees instruction I's updated
mapping. This sequential processing with in-place map updates provides correct
intra-bundle dependency resolution.

**Hardware implementation requirement — RenameMap bypass write buffer:**

In hardware, the RenameMap is typically implemented as a multi-port SRAM. A
direct SRAM read would return the value written at the **beginning** of the
cycle (before any same-cycle renames), which would cause instruction I+1 to
see the stale mapping. To match gem5's sequential semantics, the RenameMap
must implement a **bypass write buffer**:

1. When instruction I's destination is renamed (`rmap_rename_req_valid[i,d]`
   asserted), the new mapping `{archReg → newPhysReg}` is written to the
   RenameMap SRAM **and** recorded in a per-cycle bypass write buffer.

2. When instruction I+1's source is looked up (`rmap_lookup_req_valid[i+1,s]`
   asserted), the RenameMap first checks the bypass write buffer for a
   matching `archReg`. If found, the bypass value is returned instead of
   the SRAM read value. If not found, the SRAM read value is returned.

3. The bypass write buffer is flushed at the end of each cycle (entries
   are committed to the SRAM).

**Bypass write buffer structure:**

```
BypassWriteBuffer[MaxWidth × MaxDestRegs]:
    For each slot (i, d) where rmap_rename_req_valid[i,d] is asserted:
        - archReg   = rmap_rename_arch_reg[i,d]
        - newPhysReg = rmap_rename_new_phys_reg[i,d]

Lookup priority:
    rmap_lookup_phys_reg[i,s] =
        BypassWriteBuffer.hit(rmap_lookup_arch_reg[i,s]) ?
            BypassWriteBuffer.newPhysReg :
            SRAM.read(rmap_lookup_arch_reg[i,s])
```

**Bypass hit priority:** When multiple entries in the bypass write buffer
match the same `archReg` (e.g., instruction I and instruction I+2 both write
the same architectural register), the **most recent** entry (highest
instruction index within the bundle) takes priority. This matches gem5's
sequential processing order.

**Impact on Scoreboard queries:** Source register readiness queries
(`sb_rename_query_ready[i,s]`) must also account for same-cycle destination
renames. If instruction I+1's source matches instruction I's destination,
the source is **not ready** (instruction I has not yet produced the value).
The Scoreboard unset from instruction I's `renameDestRegs()` must be visible
to instruction I+1's readiness query. This requires the Scoreboard to also
implement a same-cycle bypass: if any `sb_unset_req_valid[j,d]` targets the
same physical register as `sb_rename_query_phys_reg[i,s]`, the query returns
**not ready** regardless of the SRAM state.

> **Scoreboard bypass on critical path:** The `sb_unset → sb_rename_query`
> forward path must complete within the rename loop's per-instruction iteration
> time. If the rename loop is pipelined (Section 9.1.3 recommendation for
> ≥2 GHz designs), the unset-query latency may span multiple pipeline stages,
> requiring the bypass to be forwarded across stage boundaries. A hardware
> implementation should ensure that the Scoreboard bypass path is included in
> the critical path analysis alongside the RenameMap lookup and Scoreboard
> query chain (Section 4.3).

**Impact on FreeList allocation:** The FreeList must allocate `MaxWidth ×
MaxDestRegs` physical registers per cycle (see Section 3.4.1). The allocation
width must match the rename width to avoid structural hazards within the
bundle — if the FreeList cannot provide enough registers for all instructions
in the bundle, `canRename()` (Section 2.8) blocks the entire bundle before
any renaming begins.

**Impact on checkpoint save:** The bypass write buffer holds same-cycle rename
map updates that have not yet been committed to the RenameMap SRAM. When a
rename map checkpoint is saved (see RenameMap block spec Section 2.9), the
bypass buffer must be empty — otherwise the checkpoint would miss in-flight
writes. In practice, checkpoints are saved at pipeline boundaries where no
rename is in progress (e.g., at the start of a `SerializeStall` when the ROB
has drained, or during the idle period between squash recovery and resume).
A hardware implementation must ensure that checkpoint save is initiated only
when the bypass buffer is empty, or must flush the bypass buffer into the
SRAM before saving the checkpoint.

**Bypass write buffer critical path analysis:** The bypass write buffer
requires a content-addressable memory (CAM) lookup for each source register
query: the `archReg` tag of the lookup is compared against all valid entries
in the buffer. With `MaxWidth × MaxDestRegs` entries (e.g., 16 entries for
8-wide with 2 dest regs), this CAM is on the critical path of the rename
loop — each source register lookup must complete the CAM comparison before
the physical register ID is available for the Scoreboard query.

For wide rename designs (MaxWidth ≥ 8), the 16-entry CAM may become a
timing bottleneck. Mitigation approaches include:

1. **Per-class CAM partitioning:** Split the bypass buffer by register class
   (e.g., separate CAMs for integer, FP, vector). Each CAM has fewer entries
   and a narrower tag, reducing comparison logic depth. This aligns with the
   per-class SRAM banking of the RenameMap (Section 3.3.1).

2. **Priority encoding optimization:** Since the most-recent entry wins
   (Section 2.10 bypass hit priority), the CAM can be evaluated from the
   highest-index entry downward with early termination — once a hit is found
   at a high index, lower-index comparisons are skipped. This reduces average
   comparison depth but does not improve worst-case timing.

3. **Age-ordered buffer:** Maintain the buffer in age order (most recent at
   index 0). The first hit terminates the search, reducing average latency.
   This requires insertion at the head (shift existing entries) but
   simplifies the priority encoder.

4. **Reduced rename width for critical-path stages:** If the CAM is
   insurmountable at the target frequency, reduce `MaxWidth` for the rename
   stage and process excess instructions across multiple cycles. This trades
   throughput for timing closure.

### 2.11 Squash Recovery via ROB Walk

When a squash signal arrives (`bc_rename_squash[tid]`):

1. **Mark squash sequence number** — `squash_seq_num` from
   `bc_rename_squash_seqnum[tid]`.
2. **Set thread status** to `Squashing`.
3. **Squash instructions from Decode** — Mark instructions in the
   `decode_to_rename` interface with `seqNum > squash_seq_num` **and**
   `threadNumber == tid` as squashed. The thread check is critical in SMT
   mode: only instructions belonging to the squashed thread are marked;
   instructions from other threads in the same `decode_to_rename` bundle
   must be preserved. This marking occurs in the same cycle as the squash
   signal, before the instructions are sorted into per-thread queues.
4. **Clear per-thread queues** — `insts[tid]` and `skidBuffer[tid]`.

> **Ordering constraint:** Steps 3–4 (squash marking and queue clearing) must
> complete before step 5 (ROB walk) begins. In gem5, this is implemented at
> [rename.cc:417-422](file:///home/cp/gem5/src/cpu/o3/rename.cc#L417-L422),
> where `insts[tid].clear()` and `skidBuffer[tid].clear()` are called before
> `doSquash()`. The queue clearing prevents stale instructions from being
> processed during the walk.

5. **Walk the ROB** (`doSquash`) — For each ROB entry with
   `seqNum > squash_seq_num`, walking from the tail toward the squash
   point (from younger to older entries). This walk direction matches
   gem5's `doSquash()` which iterates the `historyBuffer` from
   `begin()` (newest entry, pushed via `push_front` at
   [rename.cc:1153](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1153))
   toward `end()` (oldest):
   - For each destination register:
     - If `phys_dest_reg != prev_phys_reg`:
       - Restore the rename map: `renameMap[tid]->setEntry(archReg, prevPhysReg)`
         → `rmap_set_req_valid` / `rmap_set_arch_reg` / `rmap_set_phys_reg`.
         Note: `rmap_set_thread` (Section 3.3.1) must be asserted for the
         duration of the squash walk to select the correct per-thread rename
         map for `setEntry` operations.
       - Add `newPhysReg` to `freeingInProgress[tid]`.
     - Mark the squashed physical register as ready in the Scoreboard
       (`scoreboard->setReg(newPhysReg)` → `sq_sb_set_req_valid` /
       `sq_sb_set_phys_reg`). In gem5 this is **unconditional** — called
       for every squashed instruction's destination registers.

   > **HW requirement — filter renameable registers:** A hardware
   > implementation **must** filter `sq_sb_set_req_valid` to assert only
   > for **non-serializing fixed-mapping registers** (registers where
   > `!isAlwaysReady() && !isRenameable()`). Renameable registers do not
   > need squash recovery `setReg` — the physical register is unreachable
   > until recycled and will be marked busy on next allocation. For ISAs
   > where all misc registers are serializing (x86, RISC-V), this filter
   > eliminates all squash recovery Scoreboard writes. For ARM, only the
   > non-serializing subset of misc registers requires the write. The
   > filter must be applied at the producer (Rename side) by checking the
   > register class before asserting `sq_sb_set_req_valid`. See Scoreboard
   > block spec Section 3.4 for the full filtering specification and
   > savings estimate.
   >
   > **Note on gem5 behavior:** In gem5, the `scoreboard->setReg()` call
   > is made unconditionally for all squashed registers. The Scoreboard's
   > internal `isAlwaysReady()` check (see Scoreboard block spec
   > Section 2.3) short-circuits the write for serializing fixed-mapping
   > registers (e.g., most misc registers on x86/RISC-V). The call is
   > functionally meaningful only for:
   > - **Non-serializing fixed-mapping registers** (misc regs where
   >   `isAlwaysReady() == false`, e.g., ARM `ID_PFR0_EL1`). Without this
   >   call, a subsequent instruction reading the register after the
   >   squash would see a stale not-ready state.
   > - **Renameable registers** where the call is technically redundant
   >   (the physical register is unreachable until recycled and will be
   >   marked busy on next allocation), but harmless in gem5.

   > **Cross-reference — ROB-Scoreboard interaction during squash recovery (X-14):**
   > During squash recovery, the ROB walk produces `new_phys_reg` entries that
   > Rename uses to assert `sq_sb_set_req_valid`. The Scoreboard's `setReg()`
   > operation must complete before any new rename cycle begins, because a new
   > rename cycle may query the same physical register. The combinational
   > Scoreboard write (with same-cycle read-bypass) ensures this ordering.
   > If the Scoreboard uses registered writes, the `sq_sb_set` must be visible
   > to the next cycle's `sb_rename_query` via a write-bypass path (same
   > mechanism as Section 2.10's Scoreboard bypass for unset operations).
   > See also the Scoreboard block spec Section 4.2 for the RBW semantics.

   > **Walk direction rationale (tail → squash point):** The walk must
   > proceed from the tail (youngest entries) toward the squash point
   > (oldest squashed entries). This ensures that when the same
   > architectural register was renamed multiple times in the squashed
   > region, the **last** `setEntry` call for that arch register comes
   > from the entry closest to the squash point (the oldest squashed
   > rename), which carries the correct pre-squash `prev_phys_reg`. A
   > walk in the opposite direction (squash point → tail) would leave
   > the map pointing to an intermediate (incorrect) physical register.
   >
   > **Concrete example:** Suppose architectural register R5 was renamed
   > three times in the squashed region:
   >
   > | ROB Entry | seqNum | archReg | newPhysReg | prevPhysReg |
   > |-----------|--------|---------|------------|-------------|
   > | B (oldest squashed) | 200 | R5 | P20 | P10 |
   > | C | 300 | R5 | P30 | P20 |
   > | D (youngest, at tail) | 400 | R5 | P40 | P30 |
   >
   > The correct post-squash mapping is R5 → P10 (the mapping before
   > any squashed rename). Walking tail → squash point (D → C → B):
   >
   > 1. Entry D: `setEntry(R5, P30)` — intermediate, will be overwritten
   > 2. Entry C: `setEntry(R5, P20)` — intermediate, will be overwritten
   > 3. Entry B: `setEntry(R5, P10)` — **correct** pre-squash mapping
   >
   > The last write wins, producing R5 → P10 ✓. Walking in the opposite
   > direction (B → C → D) would leave R5 → P30 ✗.
   >
   > Alternatively, a checkpoint-based approach (Section 5.1 of the
   > parent spec) can restore the entire rename map in one step, making walk
   > direction irrelevant for map restoration.

   > **FreeList checkpoint correctness (cross-block issue):** The RenameMap
   > checkpoint mechanism (RenameMap block spec Section 2.9) saves the FreeList
   > head pointer per register class. However, the FreeList is a FIFO
   > (`std::queue<PhysRegIdPtr>` in gem5 — see `free_list.hh:L76`), and
   > restoring only the head pointer is insufficient for correct recovery. A
   > checkpoint must capture the full FIFO state: **head pointer, tail pointer,
   > and count** (or equivalently, head index, tail index, and occupancy count
   > for a circular-buffer implementation). On restore, all physical registers
   > that were allocated after the checkpoint (between the checkpoint's tail
   > and the current tail) are returned to the FreeList by restoring the tail
   > pointer and count to their checkpoint-time values. The hardware mechanism
   > is one of:
   >
   > - **Head/tail/count snapshot (mandatory for checkpoint-based recovery):**
   >   Each checkpoint stores `{head, tail, count}` per register class. Restore
   >   writes all three fields back. This is the simplest mechanism and matches
   >   the circular-buffer FIFO implementation used in hardware. Area overhead:
   >   `NumCheckpoints × NumRegClasses × 3 × log2(NumPhysRegs)` bits —
   >   typically negligible compared to the rename map snapshot itself.
   >   **This is the mandatory mechanism for any hardware implementation using
   >   checkpoint-based recovery** due to its simplicity, deterministic restore
   >   latency, and natural fit with circular-buffer FIFO implementations.
   >   Head-pointer-only checkpointing is **insufficient** — it cannot correctly
   >   determine how many entries to restore, leading to FreeList corruption.
   > - **Undo log:** Record each FreeList allocation as a log entry
   >   `{regClass, physRegId}`. On checkpoint restore, replay the log in
   >   reverse to push allocated registers back onto the FreeList. This avoids
   >   storing tail/count but requires log storage proportional to the number
   >   of renames between checkpoints and has variable restore latency.
   >
   > The RenameMap block spec (Section 2.9) and FreeList block spec (Section 2.11.1)
   > now correctly specify head/tail/count checkpointing. The earlier "head pointer
   > only" design has been corrected in both specs. A hardware implementation using
   > checkpoint-based squash recovery must ensure that the FreeList checkpoint
   > captures all three fields (head, tail, count) per register class, as specified
   > in the FreeList block spec Section 2.11.1.

> **ROB walk bandwidth:** The walk processes `SquashWidth` entries per cycle.
> Worst-case walk latency: `ceil(ROBSize / SquashWidth)` cycles. With
> `ROBSize = 256`, `SquashWidth = 8`: 32 cycles. Rename is stalled for the
> entire walk duration.
>
> **Checkpoint-based recovery cycle counts** (for designs using rename map
> checkpointing — see Section 5.1 of the parent spec and RenameMap block spec
> Section 2.9):
> - Checkpoint restore: `ceil(NumRegClasses_renameable × NumArchRegs / CkptRestoreWidth)` cycles. With 7 classes × 64 arch regs / 16 entries per cycle = 28 cycles. Rename is stalled during restore.
> - Gap walk (checkpoint to squash point): `ceil(SquashCheckpointInterval / SquashWidth)` cycles. With interval = 32, `SquashWidth = 8`: 4 cycles.
> - Total checkpoint recovery: ~32 cycles (vs. 256+ cycles for full ROB walk).
> - Checkpoint save (background): `ceil(NumRegClasses_renameable × NumArchRegs / CkptSaveWidth)` cycles. Rename is **not** stalled during save.

> **Checkpoint SRAM area estimate:** With `NumCheckpoints = ROBSize / SquashCheckpointInterval`
> (e.g., 256/32 = 8), `NumRegClasses_renameable = 7`, `NumArchRegs = 64` per class,
> and `log2(NumPhysRegs) = 9` bits per physical register ID:
>
> - Per-checkpoint rename map: `7 × 64 × 9 = 4,032` bits
> - Per-checkpoint FreeList state: `7 × 3 × 9 = 189` bits (head, tail, count per class)
> - Total per checkpoint: ~4,221 bits (~528 bytes)
> - Total for 8 checkpoints: ~33,768 bits (~4.2 KB)
>
> This is modest compared to the RenameMap SRAM itself (`7 × 64 × 9 = 4,032` bits
> for the main map) and the ROB SRAM. The checkpoint SRAM can be implemented as a
> separate single-port SRAM bank, avoiding port contention with the main map.

> **Checkpoint save/restore timing diagram:**
>
> ```
>                    Checkpoint Save (background, no stall)
>                    ─────────────────────────────────────
> Cycle:    C0       C1       C2       C3       C4
>           │        │        │        │        │
> Rename:   [rename  [rename  [rename  [rename  [rename
>            loop]    loop]    loop]    loop]    loop]
>                    │                 │
> CkptSave: ────────┤ save classes    ├────────────────
>                    ▼ 0..15           ▼
>                    [writing map      [writing map
>                     entries 0-15]    entries 16-31]
>
> Prerequisite: Bypass write buffer is flushed to SRAM before save begins
>               (see Section 2.10 "Impact on checkpoint save").
>
>
>                    Checkpoint Restore (Rename stalled)
>                    ───────────────────────────────────
> Cycle:    C0       C1       C2       C3       C4       C5
>           │        │        │        │        │        │
> Rename:   [stall]  [stall]  [stall]  [stall]  [gap     [resume
>            squash   restore  restore  restore   walk]   rename]
>            detected 0-15     16-31    done
>                    │        │        │
> CkptRestore: ─────┤ write   ├───────┤ done
>                    ▼ map     ▼       ▼
>                    [SRAM    [SRAM    [map
>                     write]  write]  restored]
>                                                              │
> GapWalk: ───────────────────────────────────────────────────┤
>           (walk from checkpoint to squash point,             ▼
>            SquashWidth entries/cycle)                    [setEntry
>                                                                for
>                                                                gap]
> ```

> **Checkpoint save trigger conditions:** A checkpoint is saved at specific
> points during rename execution to enable fast squash recovery. The trigger
> conditions are:
>
> | Trigger | When | Rationale | Skip Policy Effect |
> |---------|------|-----------|-------------------|
> | Every branch instruction | When Rename processes a branch (or any instruction that may cause a misprediction) | Most common trigger; captures pre-branch rename map state | `SkipUnconditional` skips unconditional branches; `SkipLowConfidence` also skips low-confidence predictions |
> | `SquashCheckpointInterval` boundaries | Every N instructions (for designs with limited checkpoint slots) | Bounds worst-case gap walk distance to `SquashCheckpointInterval` entries | Not affected by skip policy |
> | Serialization points | When Rename enters `SerializeStall` | ROB will drain completely; checkpoint captures known-good state | Not affected by skip policy |
>
> The checkpoint captures the architectural state **before** the trigger instruction's
> destination registers are renamed (i.e., the checkpoint reflects the
> pre-trigger rename map). In practice, the checkpoint is saved at the start
> of the rename cycle before any instructions in the bundle are processed,
> or the trigger instruction's own destination renames are excluded from the checkpoint
> by saving before `renameDestRegs()` for the trigger instruction.
>
> **Checkpoint slot allocation policy:** Checkpoint slots are managed as a
> circular buffer. When all slots are occupied, the oldest checkpoint is
> evicted (its slot is reused for the new save). The number of checkpoint
> slots (`NumCheckpoints`) must be sufficient to cover the maximum number of
> in-flight branches between commit and rename. A typical value is
> `NumCheckpoints = ROBSize / SquashCheckpointInterval`. See the RenameMap
> block spec Section 2.9 for the checkpoint SRAM structure.
>
> **Interaction with the rename loop:** Checkpoint save is a background
> operation — Rename continues processing instructions while the save is in
> progress. The `rmap_ckpt_save_valid` signal is asserted for one cycle, and
> the RenameMap internally copies the speculative map to the checkpoint SRAM
> over multiple cycles. Rename must not request a second checkpoint save
> until `rmap_ckpt_save_done` is asserted. If a second save is needed before
> the first completes, Rename must stall until `rmap_ckpt_save_done` (this is
> a rare event — it only occurs when branches are denser than the checkpoint
> save bandwidth allows).

> **Checkpoint save stall risk:** When branches are denser than the checkpoint
> save bandwidth (`CkptSaveWidth` entries per cycle), Rename must stall until
> the previous save completes. The stall probability depends on the branch
> density and the save bandwidth:
>
> - **Typical case:** With `CkptSaveWidth = 16` entries per cycle and
>   `NumRegClasses_renameable × NumArchRegs = 448` entries per checkpoint,
>   each save takes `ceil(448/16) = 28` cycles. A branch density of 1 per
>   4 instructions at `MaxWidth = 8` yields ~2 branches per cycle, so a save
>   must complete every ~14 cycles. This exceeds the 28-cycle save latency,
>   causing stalls. Mitigation: increase `CkptSaveWidth` or skip checkpoints
>   for non-critical branches (e.g., unconditional branches, predicted-taken
>   branches with high confidence).
>
> - **Low-branch-density code:** With 1 branch per 8 instructions, saves are
>   needed every ~56 cycles, well within the 28-cycle save window. No stalls.
>
> A hardware implementation should monitor `rmap_ckpt_save_done` assertion
> frequency and provide a configurable policy for handling save contention
> (stall, skip, or queue). The recommended default policy is `SkipUnconditional`
> — skip checkpoint saves for unconditional branches (they cannot mispredict)
> and low-confidence conditional branches. This reduces the effective branch
> density by ~30–50% for typical code, bringing the save interval well within
> the 28-cycle save window. The policy is controlled by the `CkptSaveSkipPolicy`
> design parameter (Section 6).
>
> **SkipUnconditional is a practical necessity, not just a recommendation:**
> For typical code with ~20% branch density and `MaxWidth=8`, branches arrive
> at ~1.6 branches/cycle. With `CkptSaveWidth=16` and
> `NumRegClasses_renameable=7`, a save takes 28 cycles. The probability of a
> new branch arriving during a 28-cycle save is essentially 100%
> (`1 - (1-0.2)^(28*8) ≈ 1`). Without `SkipUnconditional`, the save bandwidth
> is always saturated and Rename stalls on nearly every save. The
> `SkipUnconditional` policy reduces effective branch density to ~0.8–1.1
> branches/cycle (by skipping unconditional branches), making the save interval
> ~25–35 cycles — within the 28-cycle save window.
>
> **Minimum recommended `CkptSaveWidth`:** Based on the analysis above, the
> minimum recommended `CkptSaveWidth` is `ceil(NumRegClasses_renameable ×
> NumArchRegs / (MaxWidth × branch_density × CkptSaveInterval_target))`.
> For `NumRegClasses_renameable=7`, `NumArchRegs=64`, `MaxWidth=8`,
> `branch_density=0.2` (with `SkipUnconditional`), and a target save interval
> of 30 cycles: `CkptSaveWidth ≥ ceil(448 / (8 × 0.2 × 30)) = ceil(448/48) ≈ 10`.
> The recommended value is `CkptSaveWidth = 16` (provides comfortable margin
> for bursty branch patterns). Values below 8 are not recommended — they
> cannot keep up with even low branch density at 8-wide rename.
>
> **Checkpoint restore interaction with squash:** When a squash signal arrives,
> Rename first determines whether a usable checkpoint exists (one whose
> sequence number is ≤ the squash sequence number). If so, it asserts
> `rmap_ckpt_restore_valid` with the checkpoint ID and stalls until
> `rmap_ckpt_restore_done`. After the restore completes, a gap walk is
> performed for any instructions between the checkpoint and the squash point
> (see the timing diagram above). If no usable checkpoint exists, a full ROB
> walk is performed (Section 2.11 main description).

### 2.12 freeingInProgress Population

The `freeingInProgress[tid]` buffer holds physical registers that were allocated
to squashed instructions but cannot yet be safely freed (they may still be read
by in-flight instructions in IEW).

**Population:** During ROB walk for squash recovery, each squashed instruction's
`newPhysReg` is added (only where `phys_dest_reg != prev_phys_reg`).

**Drain condition:** In this spec (where Commit owns FreeList reclamation),
`freeingInProgress` is drained by **Commit** when the squash is confirmed
complete. The drain trigger is a Commit-internal `squash_in_progress[tid]` flag
that tracks whether the ROB is still processing the squash walk. When
`squash_in_progress[tid]` transitions from true to false, Commit drains the
buffer via `cmt_fl_free_req_*` signals. This flag is Commit-internal — Rename
does not observe `bc_rename_rob_squashing` for drain purposes. This unifies the
drain mechanism to a single owner and avoids a circular dependency where Rename
both populates and drains the buffer. See the Commit block spec for the
definition of `squash_in_progress[tid]`.

> **Relationship between `bc_rename_rob_squashing` and `squash_in_progress`:**
> Both signals track the same underlying state — whether the ROB is still
> processing a squash — but serve different consumers and are sourced
> differently:
>
> | Aspect | `bc_rename_rob_squashing` | `squash_in_progress[tid]` |
> |--------|---------------------------|---------------------------|
> | Location | Backward bus signal (Commit → Rename/IEW) | Commit-internal flag |
> | Consumer | Rename (gates new instruction processing during squash walk), IEW (gates dispatch during squash) | Commit (triggers `freeingInProgress` drain) |
> | Source | Derived from ROB squash state, driven onto backward bus by Commit | Commit's internal copy of the same ROB squash state |
> | Lifetime | Asserted while `commitStatus[tid] == ROBSquashing` (see [commit.cc:615-625](file:///home/cp/gem5/src/cpu/o3/commit.cc#L615-L625)); deasserted when `rob->isDoneSquashing()` returns true | Same — mirrors `bc_rename_rob_squashing` but is read internally by Commit instead of being transmitted on the bus |
> | gem5 equivalent | `fromCommit->commitInfo[tid].robSquashing` at [rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366) | Not present in gem5 (gem5's Rename drains `freeingInProgress` directly using `!robSquashing`) |
>
> In gem5, Rename uses `!robSquashing` to both gate instruction processing AND
> drain `freeingInProgress`. This spec splits these two roles: the backward bus
> signal gates instruction processing (Rename's role), while the Commit-internal
> flag triggers drain (Commit's role). This separation eliminates the circular
> dependency where Rename would need to both populate and drain the buffer.

**Drain cycle count:** The drain proceeds at up to `MaxWidth × MaxDestRegs`
entries per cycle (the full vectorized reclamation interface bandwidth), minus
any slots consumed by commit-time frees in the same cycle (commit-time frees
have priority — see FreeList block spec Section 2.10). Worst-case drain
latency: `ceil(ROBSize × 2 / (MaxWidth × MaxDestRegs))` cycles. With
`ROBSize = 256`, `MaxWidth = 8`, `MaxDestRegs = 2`: `ceil(512 / 16) = 32`
cycles. The drain occurs in the background — Rename is not stalled during
drain (it resumes as soon as the ROB walk completes).

> **Bandwidth-sharing verification:** The `freeingInProgress` drain and
> commit-time frees share the same FreeList port bandwidth (`cmt_fl_free_req_*`).
> Commit-time frees have priority, which means the drain is stalled on cycles
> where commit uses all available FreeList free slots. Under sustained commit
> throughput (every cycle commits `MaxWidth` instructions, each with up to
> `MaxDestRegs` destinations), the drain may be starved indefinitely. However,
> this scenario is self-limiting: once all in-flight instructions have committed,
> there are no more commit-time frees, and the drain can proceed. A hardware
> implementation should verify that the drain completes within a bounded number
> of cycles after the squash walk finishes, or provide a minimum drain bandwidth
> guarantee (e.g., reserve one FreeList free slot per cycle for the drain when
> the buffer is non-empty).

> **Minimum drain bandwidth guarantee (required):** To bound the worst-case
> drain latency, a hardware implementation **must** reserve at least `FreeInProgressDrainWidth`
> FreeList free slots per cycle for `freeingInProgress` drain when the buffer
> is non-empty (see Section 6 for the parameter definition). This can be
> implemented as a dedicated drain port on the FreeList (separate from the
> commit-time free port) or as an arbitration policy that grants the drain
> at least `FreeInProgressDrainWidth` slots per cycle when both commit-time
> frees and drain requests are pending. Without this guarantee, the drain
> latency is unbounded under sustained commit throughput, which is a
> correctness concern for hardware implementations (unlike gem5 where the
> `std::vector` drain is unbounded but completes in a single tick). With the guarantee,
> the worst-case drain latency is `ceil(FreeInProgressBufDepth / FreeInProgressDrainWidth)`
> cycles after the squash walk completes, regardless of commit activity.

**Buffer depth:** `ROBSize × MaxDestRegs` worst case; typically sized to
`ROBSize × 2`.

> **FIFO implementation recommendation:** The `freeingInProgress` buffer should
> be implemented as a **circular FIFO with head and tail pointers** (not a
> shift register). Rationale: (a) the buffer depth is typically 256–1024
> entries, making a shift-register design area-prohibitive; (b) a circular
> FIFO requires only two pointers (`head`, `tail`) plus a count register,
> which is area-efficient and supports O(1) push/pop; (c) the concurrent
> push (Rename during walk) and pop (Commit during drain) access pattern
> maps naturally to a dual-port circular buffer. The pointer arithmetic adds
> ~1 gate level of latency compared to a shift register, which is negligible
> relative to the ROB walk's multi-cycle duration.

> **Recommended depth for checkpoint-based recovery:** When checkpoint-based
> recovery is enabled (Section 2.11), the buffer only needs to hold the gap
> walk's squashed registers, bounded by `SquashCheckpointInterval × 2`. The
> recommended default is `FreeInProgressBufDepth = SquashCheckpointInterval × 2`
> when checkpoint-based recovery is enabled, with `ROBSize × 2` as the fallback
> for full-walk-only configurations. The streaming drain approach with
> back-pressure (small FIFO + walk stall) is the most area-efficient default —
> see "Buffer depth alternatives" below.

> **Buffer depth alternatives:** The worst-case depth of `ROBSize × 2` (e.g.,
> 1024 entries for a 512-entry ROB) is a substantial SRAM. A hardware
> implementation may reduce the buffer size using one of the following
> approaches:
>
> - **Circular FIFO with bounded depth:** Instead of a growable vector, use a
>   circular FIFO with depth `SquashWidth × MaxDestRegs × SquashCheckpointInterval`
>   (e.g., 8 × 2 × 32 = 512 entries). This is sufficient for the gap walk
>   between checkpoints. When using checkpoint-based recovery, the full ROB walk
>   is avoided and the buffer only needs to hold the gap walk's squashed registers.
>   The FIFO is drained concurrently by Commit, so it never accumulates beyond
>   one gap walk's worth of entries.
>
> - **Streaming drain with back-pressure (recommended default):** Implement the buffer as a small FIFO
>   (e.g., `2 × SquashWidth × MaxDestRegs` entries) with back-pressure to the
>   ROB walk. When the FIFO is full, the walk stalls until Commit drains entries.
>   This trades walk latency for buffer area. The worst-case stall occurs when
>   Commit is simultaneously draining commit-time frees, but the minimum drain
>   bandwidth guarantee (see below) bounds the stall duration. **This is the
>   recommended default** because it provides the smallest area footprint with
>   bounded latency (guaranteed by `FreeInProgressDrainWidth`), and the
>   back-pressure mechanism is simple to implement (walk stall on FIFO full).
>
> - **Per-class partitioning:** Partition the buffer by register class, with
>   each partition sized to the worst-case per-class allocation rate. This
>   enables parallel drain to multiple FreeList class ports.

> **Deviation from gem5 (explicit):** In gem5, Rename owns **both** population
> and drain of `freeingInProgress`. Population occurs in `doSquash()` at
> [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966)
> (`freeingInProgress[tid].push_back(hb_it->newPhysReg)`). Drain occurs in
> `checkSignalsAndUpdate()` at
> [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377),
> where Rename iterates the buffer and calls `freeList->addReg()` for each
> entry when `!fromCommit->commitInfo[tid].robSquashing`. This spec
> deliberately moves drain ownership to Commit to consolidate all FreeList
> reclamation in a single block and avoid a circular dependency where Rename
> both populates and drains the buffer. The deviation is functionally
> equivalent: in both cases, registers are freed after the squash is confirmed
> complete. See Section 7.3 for the full comparison table and Section 10.13
> for the review issue resolution.

### 2.13 Per-Thread State

Rename maintains the following per-thread state:

| State Variable | Type | Description |
|----------------|------|-------------|
| `renameStatus[tid]` | `ThreadStatus` | Current thread state (Running, Idle, Squashing, Blocked, Unblocking, SerializeStall) |
| `insts[tid]` | `InstQueue` | Instructions from Decode for this thread |
| `skidBuffer[tid]` | `InstQueue` | Skid buffer for blocked-thread instruction capture |
| `renameMap[tid]` | `UnifiedRenameMap*` | Per-thread rename map pointer |
| `instsInProgress[tid]` | `int` | In-flight instruction count (dispatched but not yet in ROB/IQ/LSQ counts) |
| `loadsInProgress[tid]` | `int` | In-flight load count |
| `storesInProgress[tid]` | `int` | In-flight store count |
| `freeEntries[tid]` | `FreeEntries` | Cached free-entry counts for ROB, IQ, LQ, SQ |
| `emptyROB[tid]` | `bool` | ROB is empty (from backward bus) |
| `stalls[tid].iew` | `bool` | IEW is blocking this thread |
| `stalls[tid].commit` | `bool` | **Dead code** — declared in gem5 ([rename.hh:421](file:///home/cp/gem5/src/cpu/o3/rename.hh#L421)) but never read by `checkStall()` or any other function. Appears to be a vestigial field from an earlier design where Commit could stall Rename (e.g., when the ROB was not yet allocated). In the current gem5 implementation, `readStallSignals()` at [rename.cc:1266-1276](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1266-L1276) never reads it, and `checkStall()` at [rename.cc:1279-1304](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1279-L1304) never checks it. Recommended for **omission in hardware**. |
| `serializeInst[tid]` | `DynInstPtr` | Instruction being stalled for `SerializeStall` |
| `serializeOnNextInst[tid]` | `bool` | Must serialize on next instruction (**gem5-only** — eliminated in HW deviation by `bc_serialize_after_active`; see Section 2.7.2 and Section 7.4) |
| `freeingInProgress[tid]` | `vector<PhysRegIdPtr>` | Physical registers awaiting safe-free after squash |
| `resumeSerialize[tid]` | `bool` | After squash completes, resume `SerializeStall` for the held serializing instruction. **HW deviation from gem5:** In gem5, `resumeSerialize` is a scalar `bool` ([rename.hh:457](file:///home/cp/gem5/src/cpu/o3/rename.hh#L457)), not per-thread. This creates an SMT correctness hazard: if two threads are squashed in the same cycle, one thread's flag overwrites the other's. This spec promotes it to a per-thread array `resumeSerialize[tid]` to eliminate the hazard. See Section 7.7. |
| `resumeUnblocking[tid]` | `bool` | After squash completes, resume `Unblocking` state (was unblocking before squash). **HW deviation from gem5:** Same scalar-to-per-thread promotion as `resumeSerialize` — gem5 uses scalar `bool` ([rename.hh:461](file:///home/cp/gem5/src/cpu/o3/rename.hh#L461)). See Section 7.7. |

### 2.14 Global State

The following state variables are shared across all threads within the Rename
block:

| State Variable | Type | Description |
|----------------|------|-------------|
| `wroteToTimeBuffer` | `bool` | Whether Rename wrote to any output buffer this cycle. Used to signal CPU activity (`cpu->activityThisCycle()`) so the CPU does not deschedule when Rename is productive. |
| `toIEWIndex` | `unsigned` | Current write index into the `rename_to_iew` output buffer. Reset to 0 each cycle; incremented per renamed instruction. Bounded by `renameWidth`. |
| `blockThisCycle` | `bool` | Whether any thread needs to block this cycle. Set by structural hazard checks, `canRename` failure, or `SerializeBefore` detection. Evaluated after the rename loop to call `block(tid)`. |

> **Hardware activity counter during squash recovery:** In gem5,
> `wroteToTimeBuffer` is set when squashing instructions from `fromDecode`
> ([rename.cc:408-410](file:///home/cp/gem5/src/cpu/o3/rename.cc#L408-L410)),
> but the squash recovery itself (ROB walk, `rmap_set_req`, `cmt_fip_write`)
> does not set `wroteToTimeBuffer`. The hardware activity counter should
> OR-in the squash recovery state — if Rename is actively processing a squash
> walk (reading ROB entries, updating the rename map, writing to the FIP buffer),
> the CPU must not deschedule the Rename stage. A hardware implementation should
> assert the activity signal whenever `renameStatus[tid] == Squashing` for any
> active thread.

### 2.15 instsInProgress Tracking

`instsInProgress[tid]` counts instructions that have been dispatched by Rename
to IEW (written into the `rename_to_iew` interface) but are **not yet reflected**
in the backward bus free-entry counts from ROB/IQ/LSQ.

**Increment:** By the number of instructions renamed this cycle.

**Decrement:** By `bc_iq_dispatched[tid]` (instructions dispatched from IQ to
execute, which triggers occupancy count updates).

> **Decrement timing:** In gem5's TimeBuffer model, the decrement at
> [rename.cc:468-475](file:///home/cp/gem5/src/cpu/o3/rename.cc#L468-L475)
> uses the value written by IEW `iewToRenameDelay` cycles ago (previous cycle's
> dispatched count). With combinational readback (Section 2.6.5), the decrement
> uses the **current cycle's** `bc_iq_dispatched` value — same-cycle dispatches
> are reflected immediately. A hardware implementation must clarify which timing
> model it uses, as this affects the `instsInProgress` value seen by the
> structural hazard check formulas (Section 2.6).

Similarly, `loadsInProgress[tid]` and `storesInProgress[tid]` track load/store
in-flight counts, decremented by `bc_dispatched_to_lq[tid]` and
`bc_dispatched_to_sq[tid]` respectively.

> **HW optimization:** With combinational occupancy readback (see Section 2.6.5),
> **all three** shadow counters — `instsInProgress[tid]`, `loadsInProgress[tid]`,
> and `storesInProgress[tid]` — are eliminated. The same write-bypass mechanism
> that eliminates `instsInProgress` also eliminates the load/store counters:
> `bc_free_lq_entries[tid]` and `bc_free_sq_entries[tid]` with write-bypass
> reflect same-cycle dispatches, making the `loadsInProgress` and
> `storesInProgress` adjustments in the LQ/SQ hazard formulas
> (Section 2.6.3, 2.6.4) unnecessary. The formulas simplify to direct
> `bc_free_lq/sq_entries[tid]` reads, just as the ROB/IQ formulas simplify
> to direct `bc_free_rob/iq_entries[tid]` reads.

> **Hardware underflow protection:** In gem5, the decrement loop at
> [rename.cc:468-475](file:///home/cp/gem5/src/cpu/o3/rename.cc#L468-L475)
> includes assertions (`loadsInProgress >= 0`, `storesInProgress >= 0`,
> `instsInProgress >= 0`) that verify the decrement never underflows. A
> hardware implementation cannot use assertions. Instead, it should either:
> (a) rely on the design guarantee that the decrement never exceeds the
> increment (the C++ assertions confirm this guarantee holds in simulation),
> or (b) use saturating counters that clamp at zero. Option (a) is
> recommended — the guarantee is structural: `instsInProgress` is incremented
> by the number of instructions renamed this cycle and decremented by the
> number dispatched from IQ to execution, and the dispatch count can never
> exceed the rename count because dispatch follows rename in the pipeline.
> If these counters are eliminated via combinational readback (Section 2.6.5),
> the underflow concern is moot.

### 2.16 SMT Deadlock Considerations

In SMT mode, multiple threads share the Rename stage and compete for the same
structural resources (ROB, IQ, LQ, SQ, FreeList). The following deadlock
scenarios must be considered:

1. **FreeList starvation across threads:** All register classes share a single
   FreeList per class across all threads. If one thread exhausts a register
   class (e.g., all integer physical registers allocated), other threads are
   also blocked at `canRename()`. This is not a deadlock per se — the blocked
   threads will unblock when the consuming thread's instructions commit and
   free registers — but it creates head-of-line blocking. A hardware
   implementation may add per-thread FreeList quotas to ensure fairness, but
   this spec does not mandate them (gem5 does not implement quotas).

2. **Structural hazard circular dependency:** Rename blocks on ROB/IQ/LSQ full.
   These structures drain when Commit commits instructions and IEW dispatches
   instructions. Commit and IEW are not blocked by Rename (they operate on
   different pipeline stages), so no circular dependency exists. The pipeline
   naturally drains: IEW dispatches → IQ/LSQ occupancy decreases → Rename
   unblocks.

3. **SerializeStall + squash interaction:** If thread A is in `SerializeStall`
   waiting for its ROB to drain, and thread B causes a squash (e.g., branch
   misprediction), thread A's squash recovery proceeds independently. The
   `resumeSerialize` flag ensures thread A resumes serialization after the
   squash walk completes. No deadlock: the squash walk drains the ROB for
   thread A, which is exactly the condition needed to exit `SerializeStall`.

4. **freeingInProgress buffer overflow:** In SMT mode, each thread has its own
   `freeingInProgress[tid]` buffer. A thread can only populate its own buffer
   during its own squash walk. The buffer depth (`ROBSize × 2`) is sized for
   the worst case of a single thread's squash. No cross-thread interference.

5. **Fairness in the rename loop:** The rename loop processes threads in
   `activeThreads` order (gem5 iterates `*activeThreads` — see
   `rename.cc:439`). A thread at the front of the list always gets priority
   for rename bandwidth. This can cause starvation of later-listed threads
   under sustained pressure. A round-robin or credit-based arbitration policy
   is recommended for hardware implementations but not mandated by this spec.

> **Round-robin arbitration interaction with `activeThreads`:** When
> `RenameArbPolicy = RoundRobin` (Section 6), the round-robin pointer
> **replaces** the `activeThreads` list ordering for thread selection in the
> rename loop. Each cycle, the pointer advances to the next active thread
> (skipping idle threads), ensuring fair bandwidth distribution. The
> `activeThreads` list is still used for non-arbitration purposes (e.g.,
> iterating all active threads for per-thread state updates in `tick()` step 6).
> With `RenameArbPolicy = PriorityOrder`, the `activeThreads` list order is
> used directly (gem5 behavior).

### 2.17 Reset and Initialization

On processor reset or thread context switch, Rename must initialize all
per-thread state to a clean starting condition. The reset protocol is triggered
by a global reset signal (`cpu_reset`) or a per-thread context-switch signal
(`thread_reset[tid]`).

**Per-thread reset sequence:**

```
reset(tid):
    renameStatus[tid] ← Idle
    insts[tid].clear()
    skidBuffer[tid].clear()
    instsInProgress[tid] ← 0
    loadsInProgress[tid] ← 0
    storesInProgress[tid] ← 0
    freeEntries[tid] ← {0, 0, 0, 0}
    emptyROB[tid] ← false
    stalls[tid].iew ← false
    // stalls[tid].commit is dead code — omitted in hardware (see Section 2.13)
    serializeInst[tid] ← null
    serializeOnNextInst[tid] ← false
    freeingInProgress[tid].clear()
    resumeSerialize[tid] ← false
    resumeUnblocking[tid] ← false
    blockThisCycle ← false
    toIEWIndex ← 0
```

**Context-switch flushing (`clearStates` equivalent):**

In addition to the per-thread state reset above, a context switch requires
flushing per-thread state from the forward pipeline registers and the
time-buffer wires. In gem5, `clearStates(tid)` at
[rename.cc:247-282](file:///home/cp/gem5/src/cpu/o3/rename.cc#L247-L282)
performs the following additional steps beyond `resetStage()`:

1. **Forward pipeline walk** — Walk the `renameQueue`'s past and future
   entries, removing any instructions for this thread via
   `removeCommThreadInsts(tid, rename_struct)`
   ([rename.cc:270-272](file:///home/cp/gem5/src/cpu/o3/rename.cc#L270-L272)).
   This ensures that in-flight instructions from the switched-out thread do
   not appear in the forward pipeline registers.
2. **Time-buffer wire clearing** — Walk the `timeBuffer`'s past and future
   entries, zeroing `time_struct.renameInfo[tid]`, `renameBlock[tid]`, and
   `renameUnblock[tid]`
   ([rename.cc:274-281](file:///home/cp/gem5/src/cpu/o3/rename.cc#L274-L281)).
   This ensures that stale block/unblock signals from the switched-out thread
   are not visible to other stages.

A hardware implementation that retains per-thread state in forward pipeline
registers across context switches must implement equivalent flushing logic.
If the forward pipeline registers are thread-tagged and can be selectively
invalidated (e.g., via a per-entry valid bit indexed by thread ID), the walk
can be replaced by a single-cycle bulk invalidation. If the pipeline registers
are not thread-tagged, a sequential walk is required — the same approach as
gem5's `removeCommThreadInsts`.

**Reset timing:** Reset may take multiple cycles if the `freeingInProgress`
buffer requires sequential clearing, or if the context-switch flushing requires
a pipeline walk. Rename is stalled (`renameStatus = Idle`) until reset
completes. Normal operation begins the cycle after `thread_reset[tid]`
is deasserted.

```cpp
// gem5 equivalent: Rename thread initialization at rename.cc:137-174
// (clearInsts, reset state, resumeSerialize/resumeUnblocking = false)
// gem5 equivalent: Context-switch flushing at rename.cc:247-282
// (clearStates: removeCommThreadInsts + timeBuffer clearing)
```

> **Cross-reference:** The RenameMap, FreeList, and Scoreboard each have
> independent reset/initialization protocols. See RenameMap block spec
> (Section 2.12), FreeList block spec (Section 2.8), Scoreboard block spec
> (Section 2.7). Rename does **not** reset these subordinate blocks — each
> block owns its own reset sequence.

> **Initialization ordering:** On processor reset, the subordinate blocks must
> be initialized in the following order before Rename can begin operation:
>
> 1. **PhysRegFile** — Physical register file initialized with all register IDs.
> 2. **FreeList** — Populated with all physical registers not assigned to
>    initial architectural mappings. Requires PhysRegFile to be initialized first.
> 3. **Scoreboard** — All registers marked as ready. No dependency on other
>    blocks (can initialize in parallel with FreeList).
> 4. **RenameMap** — Initial architectural-to-physical mappings established.
>    Requires FreeList to be populated (initial mappings consume FreeList
>    entries via `rename()` or direct assignment). The `UnifiedRenameMap::init()`
>    method (at `rename_map.cc:110-117`) associates each `SimpleRenameMap` with
>    its corresponding `SimpleFreeList`.
> 5. **Rename** — Per-thread state reset (Section 2.17 `reset(tid)`). Free-entry
>    counts are read directly from IEW and Commit stages
>    (`resetStage()` at `rename.cc:285-313`).
>
> Steps 2 and 3 can proceed in parallel. Step 4 depends on Step 2. Step 5
> depends on Steps 2–4. In gem5, this ordering is enforced by the CPU
> `startup()` sequence.

### 2.18 Known Edge Cases

The following edge cases have been identified and are documented in the
referenced sections. A hardware implementation must handle each case correctly.

| Edge Case | Section | Description | HW Path Impact |
|-----------|---------|-------------|----------------|
| `serializeOnNextInst` | 2.7.2, 7.4 | When a `SerializeAfter` instruction is the last in a rename batch, there is no "next instruction" to mark. gem5 uses a per-thread flag; the HW deviation (`bc_serialize_after_active`) eliminates this flag entirely. | Eliminated by `bc_serialize_after_active` |
| Partial rename commit | 2.8 | When `canRenamePreCheck()` passes but a later instruction fails per-instruction `canRename()`, earlier instructions are already committed to the pipeline. No rollback is performed. | Must handle — same as gem5 |
| SerializeStall + squash | 2.16, 5.3.6 | If a squash occurs while in `SerializeStall`, the `resumeSerialize` flag preserves the serialization intent. If the held serializing instruction itself is squashed, the flag is cleared. | Must handle — same as gem5 |
| SerializeStall + skid buffer | 5.3.4 | Skid buffer is typically empty during `SerializeStall` (Decode is blocked). Exception: instructions arriving during a squash walk may accumulate. | Must handle — same as gem5 |
| Squash walk + Decode | 3.7.5 | Instructions from Decode accumulate in the skid buffer during the squash walk. They are drained after the walk completes. | Must handle — same as gem5 |
| `stalls[tid].commit` dead code | 2.13 | Declared in gem5 but never read. Omit in hardware. | Omit |
| SMT FreeList starvation | 2.16 | One thread can exhaust a register class, blocking other threads. No per-thread quotas in gem5. | Consider per-thread quotas |
| SMT rename loop fairness | 2.16 | `activeThreads` list order determines priority. Later-listed threads may starve. | Consider round-robin arbitration |
| ROB insert RAW hazard | 3.7.1, 4.3 | When Rename inserts and Commit reads the ROB head in the same cycle, a RAW hazard arises (specific to this spec's deviation from gem5 where Commit owns insertion). Resolved via half-cycle boundary (required default) or registered insertion (opt-in exception). | Must resolve — half-cycle boundary (required default) or registered insertion (opt-in exception) |
| `Running → Idle` implicit transition | 5.1, 5.2 | When `renameInsts()` returns early because both `insts[tid]` and `skidBuffer[tid]` are empty, the thread effectively transitions to `Idle` without an explicit state change. The transition is not latched — the thread is considered `Idle` when no instructions are available and no stall condition is active. | Must handle — same as gem5 (implicit transition) |
| Checkpoint save bandwidth contention | 2.11, 5.3.1 | When a branch instruction requires a checkpoint save but the previous save has not yet completed (`rmap_ckpt_save_done` not asserted), Rename must stall. This is a structural hazard on the checkpoint save port. | Must handle — stall until save completes; use `SkipUnconditional` policy to reduce stall frequency |
| Consecutive `SerializeBefore` instructions | 2.7.1, 8.3 | If a `SerializeBefore` instruction is encountered while the thread is already in `SerializeStall`, the second instruction remains in the queue and is processed after the first `SerializeStall` resolves. The pseudocode handles this correctly (the `break` on `SerializeBefore` detection leaves the instruction at the front of the queue). | Must handle — same as gem5 |
| `bc_serialize_after_active` + squash | 2.7.2 | If the `SerializeAfter` instruction is squashed, Commit deasserts `bc_serialize_after_active[tid]` automatically (the instruction is no longer in-flight). No explicit Rename-side logic is needed. | Handled by signal lifecycle — no additional logic needed |
| Blocked/Unblocking → Squashing cleanup | 5.3.6 | When a squash arrives while the thread is Blocked or Unblocking, the block signal must be cleared (`bc_rename_unblock[tid]` asserted) and `resumeSerialize[tid]` set to false. | Must handle — same as gem5 |
| Commit-time reclamation with empty ROB | 2.5 | If the ROB is empty at commit time, no reclamation is needed (no entries to process). Handled implicitly by the ROB head == tail condition. | Handled implicitly — no special logic needed |

### 2.19 Physical Register Lifecycle

This section summarizes the complete lifecycle of a physical register from
allocation to reclamation, tying together the FreeList, RenameMap, Scoreboard,
ROB, and Commit interactions.

```
                    Physical Register Lifecycle
                    ════════════════════════════

 1. ALLOCATION (Rename → FreeList → RenameMap)
    ───────────────────────────────────────────
    Rename calls renameMap->rename(archReg)
      → FreeList.getReg(class) allocates a new PhysReg
      → RenameMap updates: archReg → newPhysReg
      → Scoreboard: unset(newPhysReg) — mark busy
      → ROB entry: record {archReg, newPhysReg, prevPhysReg}

 2. IN-FLIGHT (Rename → IEW → Execute → Writeback)
    ────────────────────────────────────────────────
    Rename forwards instruction to IEW via rename_to_iew
      → IQ dispatches when source regs ready
      → Execute produces result
      → Writeback: Scoreboard.setReg(newPhysReg) — mark ready
                   IQ wakes dependent instructions

 3a. COMMIT (normal path — Commit reclaims prevPhysReg)
    ─────────────────────────────────────────────────────
    Commit reads ROB head entry in program order
      → For each dest where phys_dest_reg != prev_phys_reg:
          cmt_fl_free_req(prevPhysReg) → FreeList.addReg(prevPhysReg)
      → ROB entry retired (head advances)
    Note: The NEW phys reg remains mapped in RenameMap (it is the
    current architectural mapping). Only the OLD (prev) phys reg
    is freed — it is no longer the mapping for any arch reg.

 3b. SQUASH (recovery path — Rename restores map, Commit frees squashed regs)
    ──────────────────────────────────────────────────────────────────────────
    Rename walks ROB from tail toward squash point:
      → For each dest where phys_dest_reg != prev_phys_reg:
          renameMap.setEntry(archReg, prevPhysReg) — restore old mapping
          freeingInProgress.append(newPhysReg) — buffer for delayed free
          Scoreboard.setReg(newPhysReg) — mark ready (for fixed-mapping regs)
    Commit drains freeingInProgress when squash completes:
      → cmt_fl_free_req(newPhysReg) → FreeList.addReg(newPhysReg)
    Note: The SQUASHED new phys reg is freed (it is no longer mapped).
    The restored prev phys reg remains in the RenameMap.
```

**Key insight:** The commit path frees `prevPhysReg` (the old mapping that is
no longer needed), while the squash path frees `newPhysReg` (the squashed
mapping that is being undone). These are opposite sides of the same rename
operation — one frees the register that was replaced, the other frees the
register that was incorrectly allocated.

---

## 3. Interfaces

### 3.1 Forward Pipeline Interfaces

#### 3.1.1 Decode → Rename: `decode_to_rename`

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `dr_valid[MaxWidth]` | MaxWidth | Decode → Rename | Registered | Per-instruction valid signals |
| `dr_insts[MaxWidth]` | DynInstWidth | Decode → Rename | Registered | Dynamic instruction data |
| `dr_size` | log2(MaxWidth+1) | Decode → Rename | Registered | Number of valid instructions (optional — derivable as `popcount(dr_valid[])`) |

**gem5 equivalent:** `TimeBuffer<DecodeStruct>` read at offset `-decodeToRenameDelay`.

> **Optionality note:** `dr_size` is derivable from `dr_valid[MaxWidth]` by
> counting asserted bits. A hardware implementation may omit `dr_size` and
> compute it combinationally from `dr_valid[]`, consistent with the
> `ri_size` optionality in Section 3.1.2.

#### 3.1.2 Rename → IEW: `rename_to_iew`

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `ri_valid[MaxWidth]` | MaxWidth | Rename → IEW | Registered | Per-instruction valid signals |
| `ri_insts[MaxWidth]` | DynInstWidth | Rename → IEW | Registered | Renamed instructions with physical regs resolved (see Section 3.4.3 of the parent spec for field breakdown) |
| `ri_size` | log2(MaxWidth+1) | Rename → IEW | Registered | Number of valid instructions |

**gem5 equivalent:** `TimeBuffer<RenameStruct>` written via `toIEW`.

> **Redundancy note:** `ri_size` is derivable from `ri_valid[MaxWidth]` by
> counting asserted bits. A hardware implementation may omit `ri_size` and
> compute it combinationally from `ri_valid[]`, or use `ri_size` as the
> authoritative count and derive `ri_valid[]` by comparing each index against
> `ri_size`. For hardware implementations, `ri_valid[]` is recommended as the
> authoritative signal — valid-bit vectors are more natural than count signals
> for pipeline registers, and `ri_size` can be derived via a population count
> when needed by downstream consumers.

**`ri_insts` key fields (set by Rename):**

| Field | Width | Description |
|-------|-------|-------------|
| `ri_inst_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Flattened architectural dest register IDs |
| `ri_inst_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Renamed physical destination registers |
| `ri_inst_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest |
| `ri_inst_phys_src_reg[MaxSrcRegs]` | PhysRegIdWidth | Renamed physical source registers |
| `ri_inst_src_ready[MaxSrcRegs]` | 1 each | Per-source register ready flag |

All other fields (`seqnum`, `tid`, `pc`, `static_opcode`, etc.) are carried
through from Decode unchanged.

#### 3.1.3 Rename → Commit: `rename_to_commit` — **SUPERSEDED / NOT USED**

Superseded by direct Rename → ROB insertion (Section 3.3.4 of the parent spec).
Not present in this hardware-friendly design.

> **Latency-critical deviation:** In gem5, the `rename_to_commit` path adds one
> cycle of latency between Rename and Commit's ROB insertion. This spec's
> deviation (Section 7.1) eliminates this latency by having Rename insert
> directly into the ROB. This is not just a simplification — it is a
> latency-critical optimization that reduces the branch misprediction penalty
> by one cycle. The trade-off is a RAW hazard between Rename's ROB insert and
> Commit's ROB head read, which must be resolved via half-cycle boundary
> (Section 3.7.1).
>
> **[RESOLVED] Top-level spec update needed:** The top-level spec Section 3.1.6
> now marks the `rename_to_commit` interface as `**SUPERSEDED / NOT USED**` with
> a detailed explanation that it is replaced by direct Rename→ROB insertion
> (Section 3.3.4). The signal table (`rc_valid`, `rc_insts`, `rc_size`) is
> retained for reference only.

### 3.2 Backward Control Bus Signals Consumed by Rename

All signals below are read by Rename from the backward control bus
(`backward_control`, Section 3.2.1 of the parent spec). Signal names use
the `bc_rename_` prefix for Rename-specific derived signals and `bc_free_` /
`bc_used_` / `bc_dispatched_` for structural hazard signals.

#### 3.2.1 From IEW

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_iew_block[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | IEW is blocking (internal resources full) | `TimeStruct.iewBlock` |
| `bc_iew_unblock[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | IEW unblocked (resources available) | `TimeStruct.iewUnblock` |
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | IEW → Rename | Combinational | Available IQ entries | `IewComm.freeIQEntries` |
| `bc_iq_dispatched[MaxThreads]` | log2(MaxWidth+1) | IEW → Rename | Combinational | Number dispatched from IQ this cycle | `IewComm.dispatched` |
| `bc_used_iq[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | IQ was used this cycle (re-read free entries) | `IewComm.usedIQ` |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | IEW → Rename | Combinational | Available LQ entries | `IewComm.freeLQEntries` |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | IEW → Rename | Combinational | Available SQ entries | `IewComm.freeSQEntries` |
| `bc_used_lsq[MaxThreads]` | MaxThreads | IEW → Rename | Combinational | LSQ was used this cycle (re-read free entries) | `IewComm.usedLSQ` |
| `bc_dispatched_to_lq[MaxThreads]` | log2(MaxWidth+1) | IEW → Rename | Combinational | Entries dispatched to LQ this cycle | `IewComm.dispatchedToLQ` |
| `bc_dispatched_to_sq[MaxThreads]` | log2(MaxWidth+1) | IEW → Rename | Combinational | Entries dispatched to SQ this cycle | `IewComm.dispatchedToSQ` |

> **`bc_iq_dispatched` semantics clarification:** This signal counts
> instructions dispatched **from IQ to execution units** (i.e., issued from
> the IQ for execution), **not** instructions dispatched from Rename to IQ.
> The distinction is critical: Rename dispatches instructions to IQ via the
> `rename_to_iew` interface, while `bc_iq_dispatched` reports how many of
> those instructions the IQ subsequently issued to the execution units. The
> `instsInProgress` shadow counter (Section 2.15) bridges the gap between
> these two events.

> **HW design note:** `bc_iew_block` / `bc_iew_unblock` are point-to-point
> signals from IEW to Rename. Use dedicated wires, not the shared backward bus.
>
> **Mutual exclusion constraint:** `bc_iew_unblock` must only be asserted when
> `bc_iew_block` was previously asserted for the same thread (i.e., IEW must
> have been in a blocking state before it can unblock). This matches gem5's
> assertion at [rename.cc:1273](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1273):
> `assert(stalls[tid].iew)`. A hardware implementation should enforce this
> constraint to prevent spurious unblock signals from clearing a valid stall.

#### 3.2.1b Cross-Referenced Signal (Commit → IQ, Not Consumed by Rename)

The following signal is listed in the Rename section of the backward control bus
(Section 3.2.1 of the parent spec) for historical organizational reasons — it
replaces a Rename-internal mechanism, `serializeAfter()` at
[rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465).
Its **actual direction is Commit → IQ**: it is **produced by Commit** (asserted
when a `SerializeAfter` instruction enters the ROB, deasserted when it commits)
and **consumed by IQ** (gates scheduling of younger instructions until
deasserted). Rename does **not** consume this signal. A hardware implementation
**must** route this signal directly from Commit to IQ without passing through
Rename. See Section 2.5 of the parent spec for the `SerializeAfter` HW deviation
and Section 7.4 of this spec for the gem5 comparison. See also Section 10.10 for
the review issue resolution.

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `bc_serialize_after_active[MaxThreads]` | MaxThreads | Commit → IQ | Combinational | Asserted when a `SerializeAfter` instruction is active in the ROB (has not yet committed). IQ must not schedule any younger instructions for this thread while asserted. Deasserted when the `SerializeAfter` instruction commits. |

#### 3.2.2 From Commit

| Signal | Width | Direction | Timing | Description | gem5 Source |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_rename_squash[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | Squash signal for rename | `CommitComm.squash` |
| `bc_rename_commit_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | Latest committed seqNum — used for `removeFromHistory()` register reclamation. Valid only when `bc_rename_squash` is **not** asserted. | `CommitComm.doneSeqNum` |
| `bc_rename_squash_seqnum[MaxThreads]` | SeqNumWidth | Commit → Rename | Combinational | Squash point seqNum — used for `squash()` rollback. Valid only when `bc_rename_squash` **is** asserted. | `CommitComm.doneSeqNum` |
| `bc_rename_rob_squashing[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is in squash mode. Produced by Commit (derived from the ROB's squash state). Rename consumes this to gate processing of new instructions during the squash walk. The `freeingInProgress` drain is triggered by a Commit-internal `squash_in_progress[tid]` flag, not by Rename observing this signal — see Section 2.12. | `CommitComm.robSquashing` |
| `bc_free_rob_entries[MaxThreads]` | log2(ROBSize+1) | Commit → Rename | Combinational | Available ROB entries (only valid when `bc_used_rob` is asserted) | `CommitComm.freeROBEntries` |
| `bc_rob_empty[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB is empty (four-way conjunction — see Section 2.7 of the parent spec). Used for `SerializeStall` exit. Only valid when `bc_used_rob` is asserted. **Four-way conjunction definition:** `checkEmptyROB AND rob->isEmpty AND !hasStoresToWB AND !committedStores` — this is stricter than the simple structural `rob_is_empty` (Section 3.7.2) because it also requires all stores to have completed writeback. A hardware implementer must understand this distinction: `rob_is_empty` is a direct structural query (ROB head == tail), while `bc_rob_empty` additionally gates on store-writeback completion. | `CommitComm.emptyROB` |
| `bc_used_rob[MaxThreads]` | MaxThreads | Commit → Rename | Combinational | ROB entries consumed this cycle — gates update of `bc_free_rob_entries` and `bc_rob_empty` | `CommitComm.usedROB` |

#### 3.2.3 Block/Unblock Signals Produced by Rename

| Signal | Width | Direction | Timing | Description | gem5 Target |
|--------|-------|-----------|--------|-------------|-------------|
| `bc_rename_block[MaxThreads]` | MaxThreads | Rename → Decode | Combinational | Rename is blocking Decode | `TimeStruct.renameBlock` |
| `bc_rename_unblock[MaxThreads]` | MaxThreads | Rename → Decode | Combinational | Rename unblocked Decode | `TimeStruct.renameUnblock` |
| `bc_rename_serialize_stall[MaxThreads]` | MaxThreads | Rename → Decode | Combinational | Rename is in `SerializeStall` for this thread (distinguishes serialization stall from structural hazard stall) | No gem5 equivalent — gem5 uses `renameBlock` for all stall types |

> **Mutual exclusion:** `bc_rename_block` and `bc_rename_unblock` must never be
> asserted simultaneously for the same thread. A single state signal with
> blocked/unblocked encoding is sufficient.
>
> **`bc_rename_serialize_stall` vs `bc_rename_block`:** In gem5, all Rename
> stalls (structural hazard, serialization, squash) are communicated to Decode
> via a single `renameBlock` signal. A hardware implementation may benefit from
> distinguishing the serialization stall from structural hazard stalls — for
> example, Decode may choose to continue fetching for other threads when the
> stall is serialization-specific, or a debugger may need to know the stall
> cause. When `bc_rename_serialize_stall[tid]` is asserted, `bc_rename_block[tid]`
> is also asserted. The `bc_rename_serialize_stall` signal is optional — a
> minimal implementation can use `bc_rename_block` alone.
>
> **[RESOLVED] Classification note:** The top-level spec (Section 2.5) previously
> presented `bc_rename_serialize_stall` as a required signal ("A hardware
> implementation must provide"), while this block spec classified it as optional.
> The top-level spec has been updated to mark the signal as **optional** — a
> minimal implementation can use `bc_rename_block` alone (see Section 2.5 of the
> top-level spec and Section 3.2.3 of this spec for the classification rationale).

### 3.3 Rename ↔ RenameMap Interface

> **Reference:** The authoritative RenameMap interface signal definitions are in
> the RenameMap block spec (Section 3.1). This section summarizes the interface
> from the Rename block perspective and maps to gem5 function calls. The parent
> spec (Section 3.3.1) also defines these signals. For signal widths and
> full vectorization, see the RenameMap block spec.

#### 3.3.1 Rename → RenameMap (request)

Rename must support up to `MaxWidth` instructions per cycle, each with up to
`MaxSrcRegs` source lookups and `MaxDestRegs` destination renames. The
RenameMap interface is vectorized accordingly:

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_rename_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Request a rename operation (dest regs). Slot `(i, d)` = `d`-th dest of `i`-th instruction. |
| `rmap_rename_arch_reg[MaxWidth × MaxDestRegs]` | `RegIdWidth × MaxWidth × MaxDestRegs` | Architectural register to rename |
| `rmap_lookup_req_valid[MaxWidth × MaxSrcRegs]` | `MaxWidth × MaxSrcRegs` | Request a lookup (src regs). Slot `(i, s)` = `s`-th source of `i`-th instruction. |
| `rmap_lookup_arch_reg[MaxWidth × MaxSrcRegs]` | `RegIdWidth × MaxWidth × MaxSrcRegs` | Architectural register to look up |
| `rmap_set_req_valid[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Set a mapping (squash recovery). Slot `(e, d)` = `d`-th dest of `e`-th ROB walk entry. **Width note:** The RenameMap block spec (Section 3.1.1) defines this signal with width `RmapSquashWidth × MaxDestRegs`, where `RmapSquashWidth` decouples the RenameMap's write port count from the ROB's walk width. When `RmapSquashWidth < SquashWidth`, Rename must buffer excess ROB walk entries in a skid buffer. The default is `RmapSquashWidth = SquashWidth`. See RenameMap block spec Section 6 for the parameter definition. |
| `rmap_set_arch_reg[SquashWidth × MaxDestRegs]` | `RegIdWidth × SquashWidth × MaxDestRegs` | Architectural register |
| `rmap_set_phys_reg[SquashWidth × MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Physical register to map to |
| `rmap_set_thread` | `log2(MaxThreads)` | Thread ID for the set operation (selects which per-thread rename map to update during squash recovery) |
| `rmap_ckpt_save_valid` | 1 | Request checkpoint save. Asserted for one cycle. The save begins in the same cycle and completes after `ceil(NumRegClasses_renameable × NumArchRegs / CkptSaveWidth)` cycles. Rename is **not** stalled during save. **Timing relative to rename loop:** `rmap_ckpt_save_valid` is asserted in the same cycle as the trigger instruction's `renameSrcRegs()` but **before** its `renameDestRegs()` — the checkpoint captures the architectural state before the trigger instruction's destination registers are renamed (see Section 2.11). |
| `rmap_ckpt_id` | `log2(NumCheckpoints)` | Checkpoint slot ID for save/restore. Must be stable while `rmap_ckpt_save_valid` or `rmap_ckpt_restore_valid` is asserted. |
| `rmap_ckpt_restore_valid` | 1 | Request checkpoint restore. Asserted for one cycle. Rename is stalled until `rmap_ckpt_restore_done` is asserted. The restore completes after `ceil(NumRegClasses_renameable × NumArchRegs / CkptRestoreWidth)` cycles. |
| `rmap_ckpt_restore_id` | `log2(NumCheckpoints)` | Checkpoint slot ID to restore from. Must be stable while `rmap_ckpt_restore_valid` is asserted. |

> **Multi-port SRAM requirement:** The RenameMap must support `MaxWidth × MaxSrcRegs`
> read ports (for source lookups) and `MaxWidth × MaxDestRegs` write ports (for
> destination renames) plus `SquashWidth × MaxDestRegs` write ports (for squash
> recovery `setEntry`). With `MaxWidth = 8`, `MaxSrcRegs = 4`, `MaxDestRegs = 2`,
> this is 32 read ports and 16 write ports per register class — exceeding typical
> SRAM port counts. Practical hardware implementations use one or more of:
> - **Banking** by register class (each class has independent SRAM with its own ports)
> - **Time-multiplexing** across half-cycles (rename in first phase, commit/squash writes in second)
> - **Register caching** to reduce map table port pressure
> - **Checkpoint-based squash recovery** (eliminates per-cycle `setEntry` ports during squash)
>
> **Worst-case port contention under banking:** With per-class banking, the
> effective per-class port count depends on the instruction mix. A worst-case
> bundle of all same-class instructions (e.g., 8 integer instructions with 4
> integer sources each) would require 32 read ports on the integer rename map,
> exceeding the banking estimate of ~8–12 effective ports per class (Section
> 9.1.2). A hardware implementation should either: (a) add a structural hazard
> detection that limits per-class rename width (e.g., max 4 integer renames per
> cycle, stalling excess instructions), or (b) time-multiplex rename map lookups
> across two cycles for the oversubscribed class. Option (a) is simpler and
> matches the `canRename()` blocking behavior; option (b) preserves throughput
> at the cost of additional pipeline latency.

#### 3.3.2 RenameMap → Rename (response)

| Signal | Width | Description |
|--------|-------|-------------|
| `rmap_rename_resp_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Rename result valid per slot |
| `rmap_rename_new_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | New physical register allocated |
| `rmap_rename_prev_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Previous physical register mapping |
| `rmap_lookup_resp_valid[MaxWidth × MaxSrcRegs]` | `MaxWidth × MaxSrcRegs` | Lookup result valid per slot |
| `rmap_lookup_phys_reg[MaxWidth × MaxSrcRegs]` | `PhysRegIdWidth × MaxWidth × MaxSrcRegs` | Current physical register mapping |
| `rmap_set_resp_done[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Set mapping acknowledged per slot. **Width note:** The RenameMap block spec (Section 3.1.2) defines this signal with width `RmapSquashWidth × MaxDestRegs`. See the width note on `rmap_set_req_valid` above for the `SquashWidth` vs `RmapSquashWidth` relationship. |
| `rmap_can_rename_result` | 1 | True if sufficient free physical registers exist for all dest register classes. Pre-computed by the RenameMap as a NOR reduction of `fl_alloc_empty[C]` for each required class. Evaluated by `canRenamePreCheck()` before the rename loop. |
| `rmap_free_entries[NumRegClasses_renameable]` | `log2(NumPhysRegs+1) × NumRegClasses_renameable` | Per-class free physical register count for renameable classes only (derived from FreeList `fl_alloc_empty` per class). `NumRegClasses_renameable` (=7) is used instead of `NumRegClasses` (=8) because `MiscRegClass` has no FreeList. A hardware implementation using the full `NumRegClasses` width must hardwire `rmap_free_entries[MiscRegClass]` to a non-zero sentinel value. Matches the RenameMap block spec (Section 3.1.2). |
| `rmap_ckpt_save_done` | 1 | Checkpoint save completed. Asserted for one cycle on the final cycle of the multi-cycle save operation. Rename may request a new checkpoint save in the next cycle after this signal is asserted. |
| `rmap_ckpt_restore_done` | 1 | Checkpoint restore completed. Asserted for one cycle on the final cycle of the multi-cycle restore operation. Rename uses this to begin the ROB gap walk. Rename remains stalled until the gap walk completes. |

**gem5 function call mapping:**
- `renameMap->rename(archReg)` → `{newPhys, prevPhys}` — allocates from FreeList
  internally for renameable registers; returns `{physReg, physReg}` for misc regs.
- `renameMap->lookup(archReg)` → `physReg`
- `renameMap->setEntry(archReg, physReg)` — used during squash recovery.
- `renameMap->canRename(inst)` — checks sufficient free physical registers for
  all destination register classes. Implemented by reading `rmap_free_entries[]`
  for each register class used by the instruction's destinations and verifying
  the count is > 0. Called before renameSrcRegs/renameDestRegs.
- `rmap_ckpt_save_valid` / `rmap_ckpt_id` → `rmap_ckpt_save_done` — checkpoint
  save. No gem5 equivalent (gem5 uses history buffer walk, not checkpoints).
  See RenameMap block spec Section 2.9 for the save protocol.
- `rmap_ckpt_restore_valid` / `rmap_ckpt_restore_id` → `rmap_ckpt_restore_done`
  — checkpoint restore. No gem5 equivalent. See RenameMap block spec Section 2.9
  for the restore protocol and Section 2.11 of this spec for the timing diagram.

#### 3.3.3 canRename Implementation Detail

The **authoritative** definition of the `canRename()` / `canRenamePreCheck()` check
and the `fl_alloc_empty` → `rmap_free_entries` → `rmap_can_rename_result`
signaling chain is in Section 2.8. The signal definitions in Section 3.3.2
(`rmap_can_rename_result`, `rmap_free_entries[]`) and Section 3.4.2
(`fl_alloc_empty[]`) are the interface-level counterparts of that definition.
If descriptions in this section or other block specs appear to conflict with
Section 2.8, Section 2.8 takes precedence.

### 3.4 Rename ↔ FreeList Interface

> **Reference:** The authoritative FreeList interface signal definitions are in
> the FreeList block spec (Section 3.1). The parent spec (Section 3.3.2) also
> defines these signals. This section summarizes the interface from the Rename
> block perspective.

#### 3.4.1 Rename → FreeList (allocation request)

Vectorized to `MaxWidth × MaxDestRegs` slots supporting simultaneous allocation
for all destination registers across all instructions renamed in a cycle:

| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Per-slot allocation request. Slot `(i, d)` = `d`-th dest of `i`-th instruction. |
| `fl_alloc_req_reg_class[MaxWidth × MaxDestRegs]` | `RegClassWidth × MaxWidth × MaxDestRegs` | Register class per slot |

> **Width matching requirement:** The FreeList allocation width (`MaxWidth ×
> MaxDestRegs` slots) must exactly match the RenameMap rename request width
> (`rmap_rename_req_valid[MaxWidth × MaxDestRegs]`, Section 3.3.1). This
> ensures that every destination register rename can be serviced in the same
> cycle without structural hazards within the bundle. If the FreeList cannot
> provide enough registers for all destinations, `canRename()` (Section 2.8)
> blocks the entire bundle before any renaming begins. The rename width
> (`MaxWidth`) therefore constrains both the FreeList allocation port count
> and the RenameMap write port count — these three widths must be equal.

> **Note:** In this spec, FreeList allocation is typically encapsulated within
> the RenameMap `rename()` call. The `fl_alloc_req_*` signals may be driven
> either by Rename directly or by the RenameMap as an internal interface.
> The `fl_free_req_valid` / `fl_free_phys_reg` signals (Rename → FreeList for
> register reclamation) present in the top-level spec (Section 3.3.2) are
> **superseded** — they are removed in this design. All reclamation flows
> through Commit via the `cmt_fl_free_req_*` interface (Section 3.3.14 of the
> parent spec). The top-level spec already notes this supersession. See the
> FreeList block spec (Section 7.5) for the full rationale.

#### 3.4.2 FreeList → Rename (allocation response)

| Signal | Width | Description |
|--------|-------|-------------|
| `fl_alloc_resp_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Per-slot allocation result valid. Deasserted if the class is empty. |
| `fl_alloc_resp_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Allocated physical register per slot |
| `fl_alloc_empty[NumRegClasses]` | `NumRegClasses` | Per-class empty flag. Always valid — not gated by any request. Used by `canRename()` / `canRenamePreCheck()`. |

> **FreeList allocation timing clarification:** The FreeList allocation is
> combinational (0-cycle latency): when `fl_alloc_req_valid[i,d]` is asserted,
> `fl_alloc_resp_phys_reg[i,d]` is valid in the **same cycle**. The FreeList
> FIFO head is popped and the result is available combinationally, enabling the
> RenameMap write (`rmap_rename_new_phys_reg`) to occur in the same cycle as
> the allocation request. This matches gem5's behavior where `SimpleFreeList::getReg()`
> returns the allocated register immediately within the same `rename()` call.
> A hardware implementation that requires a registered (1-cycle latency) FreeList
> pop for timing closure must adjust the forward-path pipeline latency accordingly
> and add a pipeline register between the allocation response and the RenameMap
> write. The default recommendation is combinational allocation for zero-latency
> rename map updates.

> **NumRegClasses vs. NumRegClasses_renameable:** The `fl_alloc_empty` array
> is indexed by `NumRegClasses` (8, including MiscRegClass). However,
> MiscRegClass does not have a FreeList — misc registers use identity mapping
> (Section 2.2.2: "For misc registers (non-renameable): returns `{physReg,
> physReg}`"). The `fl_alloc_empty[MiscRegClass]` flag is therefore always
> deasserted (never empty — misc regs don't consume FreeList entries). The
> `rmap_free_entries` signal (Sections 2.8, 3.3.2) uses `NumRegClasses_renameable`
> (7) as the default width, matching the RenameMap block spec (Section 3.1.2).
> A hardware implementation using the full `NumRegClasses` width for
> `fl_alloc_empty` must handle MiscRegClass as an implicit non-empty class in
> the `canRename()` logic and hardwire `rmap_free_entries[MiscRegClass]` to a
> non-zero sentinel value. Checkpoint SRAM sizing must use
> `NumRegClasses_renameable` — see Section 2.11 checkpoint timing and the
> RenameMap block spec (Section 2.9) for the correct count.

### 3.5 Rename ↔ Scoreboard Interface

> **Reference:** The authoritative Scoreboard interface signal definitions are in
> the Scoreboard block spec (Sections 3.1–3.4). The parent spec (Section 3.3.3)
> also defines these signals. This section summarizes the interface from the
> Rename block perspective.

#### 3.5.1 Rename → Scoreboard (set busy on dest rename)

Vectorized to `MaxWidth × MaxDestRegs` slots, one per instruction per dest reg:

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_unset_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Mark register as busy (not ready) per slot |
| `sb_unset_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | Physical register to unset per slot |

#### 3.5.2 Rename → Scoreboard (query source readiness)

Vectorized to `MaxWidth × MaxSrcRegs` slots, one per instruction per source reg:

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_rename_query_valid[MaxWidth × MaxSrcRegs]` | `MaxWidth × MaxSrcRegs` | Query register readiness per slot |
| `sb_rename_query_phys_reg[MaxWidth × MaxSrcRegs]` | `PhysRegIdWidth × MaxWidth × MaxSrcRegs` | Physical register to check per slot |

> **Scoreboard query consumption order:** The query follows a strict
> combinational chain within the same cycle:
>
> 1. `rmap_lookup_arch_reg[i,s]` is presented to the RenameMap
> 2. `rmap_lookup_phys_reg[i,s]` is returned combinationally
> 3. `sb_rename_query_phys_reg[i,s] = rmap_lookup_phys_reg[i,s]` is sent to the Scoreboard
> 4. `sb_rename_query_ready[i,s]` is returned combinationally
> 5. The readiness result is consumed for the source-ready flag in `ri_inst_src_ready[i,s]`
>
> Steps 1–5 must all complete within Phase 2 of the rename cycle (Section 4.1).
> The RenameMap lookup and Scoreboard query are on the critical path — the
> combined latency of both operations must fit within the cycle time.
>
> **Combinational depth estimate:** For a typical SRAM-based RenameMap and
> register-file-based Scoreboard, the chain is approximately 2–3 gate levels
> deep: (1) SRAM read (RenameMap lookup), (2) CAM comparison + mux (bypass
> write buffer hit check, if applicable), (3) register file read (Scoreboard
> query). This is the primary timing constraint for the rename stage. For
> wide designs (≥6-wide), the fanout from the RenameMap's `MaxWidth × MaxSrcRegs`
> read ports increases wire delay, potentially requiring pipelining — see
> Section 4.3 for the wide-design discussion.

#### 3.5.3 Scoreboard → Rename (readiness response)

| Signal | Width | Description |
|--------|-------|-------------|
| `sb_rename_query_ready[MaxWidth × MaxSrcRegs]` | `MaxWidth × MaxSrcRegs` | Per-query readiness result. Combinational (same-cycle as query). |

#### 3.5.4 Rename → Scoreboard (squash recovery set ready)

Vectorized to `SquashWidth × MaxDestRegs` slots, one per ROB walk entry per dest:

| Signal | Width | Description |
|--------|-------|-------------|
| `sq_sb_set_req_valid[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Mark register as ready (squash recovery) per slot |
| `sq_sb_set_phys_reg[SquashWidth × MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Physical register to set ready per slot |

### 3.6 Rename → Commit (freeingInProgress Write Interface)

During the ROB squash walk, Rename writes squashed physical register IDs into
Commit's `freeingInProgress` buffer. This interface is defined in the
RenameMap block spec (Section 3.2.3) and FreeList block spec (Section 3.2):

| Signal | Width | Description |
|--------|-------|-------------|
| `cmt_fip_write_valid[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Per-slot valid for writing a phys reg into `freeingInProgress`. Only asserted for entries where `new_phys_reg != prev_phys_reg`. |
| `cmt_fip_write_phys_reg[SquashWidth × MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Physical register ID to push per slot |
| `cmt_fip_write_thread` | `ThreadIdWidth` | Thread ID identifying which thread's buffer receives this batch |
| `cmt_fip_full` | 1 | FIP buffer is full — back-pressure signal from Commit. When asserted, the ROB walk must stall until Commit drains entries. |

**Drain ownership:** Commit drains the buffer when `squash_in_progress[tid]`
transitions from true to false. Rename populates the buffer during the squash
walk but does **not** drain it. See the FreeList block spec (Section 2.5) for
the three-phase protocol and Section 7.3 of this spec for the gem5 deviation.

**Back-pressure during ROB walk:** If the FIP buffer is full (`cmt_fip_full`
asserted), the ROB walk must stall until Commit drains entries. The walk logic
must check `cmt_fip_full` before asserting `cmt_fip_write_valid` — if full,
the current walk cycle's entries are held in a staging buffer and the walk does
not advance to the next ROB entry. This back-pressure is implicit in the
streaming drain design: the FIP buffer depth bounds the maximum number of
squashed physical registers that can be buffered before the walk must pause.
With the minimum drain bandwidth guarantee (`FreeInProgressDrainWidth`, Section
6), the stall duration is bounded to
`ceil(FreeInProgressBufDepth / FreeInProgressDrainWidth)` cycles after the
buffer becomes full.

> **Cross-reference — signal name mapping to FreeList and Commit specs:**
> The `cmt_fip_write_*` signals defined here correspond to signals in other
> block specs as follows:
>
> | This Spec Signal | FreeList Block Spec | Commit Block Spec | Description |
> |------------------|---------------------|-------------------|-------------|
> | `cmt_fip_write_valid` | `cmt_fip_write_valid` (Section 3.2) | `cmt_fip_write_valid` (Section 3.4.2) | Valid for pushing into FIP buffer |
> | `cmt_fip_write_phys_reg` | `cmt_fip_write_phys_reg` (Section 3.2) | `cmt_fip_write_phys_reg` (Section 3.4.2) | Physical register being pushed |
> | `cmt_fip_write_thread` | `cmt_fip_write_thread` (Section 3.2) | `cmt_fip_write_thread` (Section 3.4.2) | Thread ID |
>
> The drain side uses `cmt_fl_free_req_*` signals (Commit → FreeList) to free
> registers from the FIP buffer. See FreeList block spec Section 2.5 for the
> three-phase FIP protocol (populate → settle → drain) and Section 3.2 for
> the `cmt_fip_write_*` signal definitions. See Commit block spec Section 2.9 for
> the FIP drain protocol and Section 3.4.2 for the `cmt_fip_write_*` signal
> definitions (Rename → Commit FIP write interface) and Section 3.4.1 for the
> `cmt_fl_free_req_*` signal definitions (Commit → FreeList reclamation
> interface).
>
> **Naming convention note:** The Rename spec, FreeList spec, and Commit spec
> all use `cmt_fip_write_*` for the Rename→Commit FIP write interface. The
> Commit→FreeList drain side uses `cmt_fl_free_req_*` signals. A hardware
> implementation should adopt a single canonical naming convention to reduce
> cognitive load. Recommended: `fip_write_*` for the Rename→FIP write side,
> `cmt_fl_free_*` for the Commit→FreeList drain side.

### 3.7 Rename ↔ ROB Interface (Insertion + Structural Hazard Check)

> **Reference:** The authoritative ROB interface signal definitions are in the
> ROB block spec (Sections 3.1–3.4). The parent spec (Sections 3.3.4, 3.4.16)
> also defines these signals. This section summarizes the interface from the
> Rename block perspective.

#### 3.7.1 Rename → ROB (insert request)

Vectorized to `InsertWidth` slots (= `min(MaxWidth, RenameWidth)`):

> **Width constraint:** In practice, `RenameWidth = MaxWidth` — the rename
> stage processes up to `MaxWidth` instructions per cycle, and the ROB must
> accept all of them. If `RenameWidth < MaxWidth`, the ROB receives fewer
> insertion requests than the `rename_to_iew` pipeline has valid slots, and
> the IEW consumer must handle the discrepancy (only `RenameWidth` of the
> `MaxWidth` `ri_valid[]` slots are driven). A hardware implementation should
> set `RenameWidth = MaxWidth` unless there is a specific reason to limit
> rename throughput (e.g., RenameMap port contention per Section 3.3.1).

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `rob_insert_req_valid[InsertWidth]` | `InsertWidth` | Combinational | Per-instruction request to insert |
| `rob_insert_thread` | `ThreadIdWidth` | Combinational | Thread ID |
| `rob_insert_inst[InsertWidth]` | `DynInstWidth × InsertWidth` | Combinational | Instructions to insert (see ROB block spec Section 4.2 for field breakdown) |
| `rob_insert_set_can_commit[InsertWidth]` | `InsertWidth` | Combinational | Mark instruction as commit-ready at insert time. Asserted when `inst->canCommit()` is true at rename time. For NOPs, must be accompanied by `rob_insert_set_executed`. See ROB block spec Section 2.2. |
| `rob_insert_set_executed[InsertWidth]` | `InsertWidth` | Combinational | Mark instruction as already executed at insert time. Only NOPs — bypasses IQ entirely. See ROB block spec Section 2.2. |

> **RAW hazard resolution (MANDATED):** Because this spec deviates from gem5
> by having Rename (not Commit) insert into the ROB (Section 7.1), a
> read-after-write hazard arises when Rename inserts at the ROB tail and Commit
> reads the ROB head in the same cycle. This hazard does not exist in gem5
> because Commit owns both insertion and reading. A hardware implementation
> **must** adopt one of the following resolution approaches:
>
> 1. **Half-cycle boundary (required default):** Rename writes in the first
>    half-cycle (Phase 2 of the rename pipeline), Commit reads in the second
>    half-cycle. The ROB SRAM uses a two-phase clock: write on the rising edge,
>    read on the falling edge (or vice versa). This provides zero additional
>    latency and is the required default approach for this spec. The
>    half-cycle boundary aligns with the formal two-phase split in Section 4.1:
>    Rename's Phase 2 writes complete before Commit's read phase begins.
>
> 2. **Registered insertion (opt-in exception):** Rename's insert request is
>    registered at the cycle boundary and takes effect at the beginning of the
>    next cycle. Commit reads the ROB head in the same cycle as Rename's
>    request, seeing the pre-insertion state. This adds one cycle of latency to
>    ROB insertion visibility but simplifies timing closure. This approach
>    requires explicit justification in the implementation's design notes
>    documenting why the half-cycle boundary is infeasible. When this approach
>    is used, the `instsInProgress` shadow counter (or combinational readback
>    with write-bypass per Section 2.6.5) must account for the registered
>    insertion delay.
>
> A hardware implementation **must not** leave this hazard unresolved. The
> chosen approach must be documented in the implementation's design notes.

> **ROB read consumers (RAW hazard scope):** The half-cycle boundary must be
> verified against all ROB read consumers, not just Commit's head read. Known
> ROB read consumers include:
> - **Commit** — reads the ROB head for commit processing (primary consumer;
>   half-cycle boundary analysis above applies).
> - **Rename** — reads ROB entries during the squash walk (`rob_squash_walk_*`).
>   This is not a RAW concern because the squash walk reads from the tail
>   (where Rename just inserted), and the walk occurs while Rename is stalled
>   (no new insertions during the walk).
> - **IEW** — may read the ROB for dispatch wakeup or result writeback. If IEW
>   reads the ROB in the same cycle as Rename writes, the same RAW hazard
>   applies. However, IEW typically reads the ROB for committed store data
>   (after Commit has already read the entry), not for newly inserted entries.
>   A hardware implementation should verify that IEW's ROB access pattern does
>   not conflict with Rename's insertion half-cycle.
> - **Debug/performance counters** — read-only, non-functional. No RAW concern.

> **Data duplication note:** The `rob_insert_inst[InsertWidth]` signal (Rename →
> ROB) and the `ri_insts[MaxWidth]` signal (Rename → IQ via `rename_to_iew`)
> carry the same renamed instruction data. In some implementations, the ROB
> and IQ may be the same physical block (e.g., a unified dispatch buffer), in
> which case a single write port suffices. In implementations with separate
> ROB and IQ structures, the data is duplicated on the interconnect but the
> source is the same — both are driven by the Rename stage's output in the
> same cycle. A hardware implementation may optimize the wire duplication by
> using a shared bus with separate valid signals for each consumer.

#### 3.7.2 ROB → Rename (insert response)

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `rob_insert_ack[InsertWidth]` | `InsertWidth` | Combinational | Per-instruction insertion acknowledged. Deasserted when the ROB has no free entry for that slot. In this case, Rename must treat the deassertion as a structural hazard: the instruction remains at the front of the rename queue, `blockThisCycle` is set, and Rename enters `Blocked` state. This ensures the ROB insert interface is treated consistently with other structural hazards (ROB/IQ/LQ/SQ capacity checks in Section 2.6). |
| `rob_free_entries` | `log2(ROBSize+1)` | Combinational | Number of free ROB entries |
| `rob_is_full` | 1 | Combinational | ROB is full |
| `rob_is_empty` | 1 | Combinational | ROB is empty (direct structural check from the ROB instance) |

> **Signal naming clarification — `rob_is_empty` vs `bc_rob_empty` vs
> `emptyROB`:** These three names refer to the same underlying ROB-empty
> condition but through different paths:
>
> | Name | Source | Path | Usage |
> |------|--------|------|-------|
> | `rob_is_empty` | ROB direct interface | Combinational readback from ROB SRAM | Section 3.7.2 — Rename's direct ROB interface (available when using combinational readback per Section 2.6.5) |
> | `bc_rob_empty` | Backward bus (Commit → Rename) | `CommitComm.emptyROB` via TimeStruct | Section 3.2.2 — backward bus signal, gated by `bc_used_rob` |
> | `emptyROB[tid]` | Rename-internal cache | Updated from `bc_rob_empty` when `bc_used_rob` is asserted | Section 2.13 — cached copy used by `checkStall()` and `SerializeStall` exit |
>
> With combinational readback (Section 2.6.5), `rob_is_empty` and
> `bc_rob_empty` convey the same value in the same cycle, and
> `emptyROB[tid]` can be replaced by the direct signal. Without
> combinational readback (gem5-style TimeBuffer), only `bc_rob_empty`
> (delayed by `commitToRenameDelay` cycles) is available, and
> `emptyROB[tid]` caches its value.

#### 3.7.3 Rename → ROB (squash recovery walk request)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Request ROB walk for squash recovery |
| `rob_squash_walk_thread` | `ThreadIdWidth` | Thread to walk |
| `rob_squash_walk_start_seqnum` | `SeqNumWidth` | Starting sequence number (squash point) |

#### 3.7.4 ROB → Rename (squash recovery walk response — `SquashWidth` entries/cycle)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | `SquashWidth` | Walk entry is valid per slot |
| `rob_squash_walk_seqnum[SquashWidth]` | `SeqNumWidth × SquashWidth` | Sequence number of current entry |
| `rob_squash_walk_num_dests[SquashWidth]` | `log2(MaxDestRegs+1) × SquashWidth` | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | `RegIdWidth × SquashWidth × MaxDestRegs` | Architectural register for rename map restore |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Previous physical register (for `rmap_set_req`) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Allocated physical register (for `freeingInProgress`) |
| `rob_squash_walk_done` | 1 | Walk complete |

#### 3.7.5 Squash Walk Handshake Protocol

The ROB squash walk uses a request/streaming-response protocol:

1. **Request:** Rename asserts `rob_squash_walk_req` with `rob_squash_walk_thread`
   and `rob_squash_walk_start_seqnum`. This is a single-cycle pulse.

2. **Streaming response:** The ROB asserts `rob_squash_walk_valid[s]` for up to
   `SquashWidth` entries per cycle. Each cycle, Rename reads the valid entries
   and issues `rmap_set_req` and `cmt_fip_write` for each destination register
   where `new_phys_reg != prev_phys_reg`.

3. **Completion:** The ROB asserts `rob_squash_walk_done` when all entries from
   the tail to the first entry after the squash point have been read (walk
   direction: tail → squash point, youngest to oldest — see Section 2.11 for
   the rationale). After `rob_squash_walk_done`, Rename transitions to
   `Running` (or `SerializeStall` / `Unblocking` if resume flags are set).

4. **Stall guarantee:** Rename is stalled during the entire walk. The
   `bc_rename_rob_squashing` signal gates Rename from processing new
   instructions. The walk must complete before Rename resumes normal operation.

5. **Decode interaction during walk:** While Rename is stalled for the squash
   walk, Decode continues to send instructions into the `decode_to_rename`
   pipeline register. These instructions are captured into `skidBuffer[tid]`
   (via `skidInsert()`, which runs when Rename blocks). On the first cycle of
   the squash, `insts[tid]` and `skidBuffer[tid]` are cleared (Section 2.11
   step 4), but instructions arriving from Decode in subsequent walk cycles
   accumulate in the skid buffer. After the walk completes, if
   `resumeUnblocking[tid]` is set, Rename drains the skid buffer before
   resuming normal operation. If neither resume flag is set, Rename transitions
   to `Running` and processes the skid buffer contents normally.

> **Timing constraint:** The recovery walk (Rename reading ROB entries from
> tail toward squash point, youngest to oldest) and the squash invalidation
> walk (ROB invalidating entries from tail toward head) proceed in the
> **same direction** (both youngest → oldest). The recovery walk reads
> entries before the invalidation overwrites them because the recovery
> walk starts from the tail and the invalidation also starts from the
> tail but lags behind. Both use the same `SquashWidth` bandwidth.
> See the ROB block spec (Section 2.7.4) for the ordering protocol.
>
> **Port arbitration:** Since both the recovery walk (Rename-driven) and
> the invalidation walk (ROB-internal) read the ROB in the same direction
> during squash, they may contend for the same ROB read port. A hardware
> implementation must provide one of:
> - **Dual read ports:** One port for the recovery walk, one for the
>   invalidation walk. This allows both walks to proceed at full
>   `SquashWidth` bandwidth in parallel.
> - **Time-multiplexed single port:** The recovery walk and invalidation
>   walk share a single read port, alternating access each cycle or
>   within the same cycle using the half-cycle boundary. This halves
>   the effective per-walk bandwidth but reduces port count.
> - **Sequential walks:** The recovery walk completes first (Rename is
>   stalled anyway), then the invalidation walk proceeds. This is the
>   simplest approach but increases squash latency.

> **Squash-walk-abort rollback mechanism:** When a new squash supersedes
> an in-flight ROB walk (e.g., a second misprediction is detected while
> the first squash recovery is still in progress), the in-flight walk's
> partial rename map updates must be rolled back. The recommended mechanism
> is:
>
> 1. **Speculative write buffer:** During the walk, `rmap_set_req` writes
>    are directed to a speculative buffer (not the main RenameMap SRAM).
>    The buffer holds up to `SquashWidth × MaxDestRegs` entries per cycle.
>
> 2. **Commit on walk completion:** When `rob_squash_walk_done` is asserted
>    without interruption, the speculative buffer is committed to the main
>    RenameMap SRAM in a single cycle (bulk write). This is the normal path.
>
> 3. **Discard on abort:** When a new squash signal arrives during an
>    in-flight walk, the speculative buffer is discarded (entries are
>    invalidated without being written to the SRAM). The new squash then
>    initiates a fresh walk from the new squash point. Since the main
>    RenameMap SRAM was never updated by the aborted walk, no rollback of
>    the SRAM is needed.
>
> 4. **Checkpoint shortcut:** If a usable checkpoint exists for the new
>    squash point, the abort is even simpler: discard the speculative
>    buffer, restore the checkpoint, and perform a gap walk for the new
>    squash point.
>
> **Alternative (simpler but higher latency):** If the speculative buffer
> is not implemented, the walk writes directly to the RenameMap SRAM. On
> abort, a second walk from the new squash point is required, which will
> overwrite the partial updates from the first walk. This is correct
> because the second walk processes a superset of the first walk's entries
> (the new squash point is older than or equal to the first), so all
> partial updates are eventually overwritten. The cost is additional
> walk cycles for the redundant portion.
>
> **Abort handshake protocol:** When a new squash signal arrives during an
> in-flight ROB walk, the following sequence must occur:
>
> 1. **New squash detection:** Rename receives `bc_rename_squash[tid]` with
>    a new `bc_rename_squash_seqnum[tid]` while `rob_squash_walk_done` has
>    not yet been asserted for the current walk.
>
> 2. **Walk termination:** Rename signals the ROB to stop streaming entries
>    for the old walk. The ROB stops asserting `rob_squash_walk_valid[]`
>    for the old walk and prepares for the new walk. In practice, this is
>    a single-cycle transition: the ROB simply begins streaming from the
>    new squash point on the next cycle.
>
> 3. **Speculative buffer discard:** Rename discards all entries in the
>    speculative write buffer (the buffer accumulated during the aborted
>    walk). Since the main RenameMap SRAM was never updated by the aborted
>    walk (writes were buffered speculatively), no SRAM rollback is needed.
>
> 4. **New walk initiation:** Rename asserts `rob_squash_walk_req` with the
>    new `rob_squash_walk_start_seqnum`. If a usable checkpoint exists for
>    the new squash point, Rename initiates checkpoint restore instead
>    (which is faster than a full walk).
>
> 5. **`freeingInProgress` buffer handling:** Physical registers accumulated
>    in `freeingInProgress[tid]` during the aborted walk are **cleared** —
>    the buffer is reset to empty before the new walk begins. This matches
>    the FreeList block spec (Section 2.5, "Superseding Squash Behavior"),
>    which mandates clearing the FIP buffer on a superseding squash. The
>    new walk will re-identify all registers that need to be freed,
>    including those from the aborted walk's region (which is a subset of
>    the new squash region).
>
>    **Cross-block consistency note:** An alternative "retain" approach was
>    previously considered: keeping FIP entries from the aborted walk because
>    the new squash is a superset, avoiding re-walking the same entries.
>    However, the FreeList block spec mandates "clear" to guarantee the
>    invariant that the FIP buffer is always empty before a new walk begins,
>    preventing potential double-counting. A hardware implementation must
>    follow the FreeList block spec's "clear" approach for cross-block
>    consistency.
>
> This handshake ensures that the RenameMap is never corrupted by a partial
> walk and that the transition between walks is atomic from the RenameMap's
> perspective. The speculative buffer approach adds one cycle of latency
> for the discard + re-initiation, but avoids the much higher latency of
> a corrective second walk.

### 3.8 `rob_insert_inst` Field Breakdown

> **Reference:** The authoritative ROB entry field definitions are in the ROB
> block spec (Section 4.2). This section summarizes the fields from the Rename
> insert perspective.

| Signal | Width | Description |
|--------|-------|-------------|
| `robii_seqnum` | `SeqNumWidth` | Sequence number |
| `robii_tid` | `ThreadIdWidth` | Thread ID |
| `robii_pc` | `AddrWidth` | Instruction PC |
| `robii_num_dests` | `log2(MaxDestRegs+1)` | Number of destination registers |
| `robii_flat_dest_reg[MaxDestRegs]` | `RegIdWidth` | Architectural dest register IDs (register class + index) |
| `robii_phys_dest_reg[MaxDestRegs]` | `PhysRegIdWidth` | Physical destination registers |
| `robii_prev_phys_reg[MaxDestRegs]` | `PhysRegIdWidth` | Previous physical register for each dest (critical for squash recovery) |
| `robii_is_store` | 1 | Instruction is a store |
| `robii_num_misc_dests` | `log2(MaxMiscRegs+1)` | Number of dest misc registers |
| `robii_dest_misc_reg_idx[MaxMiscRegs]` | `MiscRegIdxWidth` | Dest misc register indices |

---

## 4. Timing

### 4.1 Per-Cycle Behavior (Formal Two-Phase Split)

The Rename stage operates on a formal two-phase per-cycle schedule. This split
is required because structural hazard checks (Phase 1) must complete before the
rename loop (Phase 2) can determine which instructions to process. The split is
not pipelined across cycles — both phases complete within a single clock cycle.

```
Cycle N:  Decode writes dr_insts[MaxWidth] to decode_to_rename pipeline register

Cycle N+1: Rename reads fromDecode, processes in tick():

  ╔═══ Phase 1 (first half-cycle) ═══════════════════════════════════════╗
  ║ Input:  decode_to_rename pipeline register contents                  ║
  ║ Output: Per-thread instruction queues, updated hazard state          ║
  ║                                                                      ║
  ║  1. sortInsts(): Distribute instructions into insts[tid] queues      ║
  ║  2. Read backward bus signals:                                       ║
  ║     - Free-entry counts (bc_free_*_entries[tid])                     ║
  ║     - Stall signals (bc_iew_block[tid])                              ║
  ║     - Squash signals (bc_rename_squash[tid])                         ║
  ║     - SerializeStall conditions (bc_rob_empty[tid])                  ║
  ║  3. checkSignalsAndUpdate(tid):                                      ║
  ║     - Handle squashes (mark instructions, initiate ROB walk)         ║
  ║     - Evaluate state transitions (Running↔Blocked↔Squashing, etc.)  ║
  ║     - Update cached free-entry counts (gated by bc_used_* signals)   ║
  ║  4. Phase 2 prerequisites must be satisfied:                         ║
  ║     - RenameMap read ports available (no conflict with commit)       ║
  ║     - Scoreboard read ports available                                ║
  ║     - ROB insert port available                                      ║
  ╚══════════════════════════════════════════════════════════════════════╝
  │
  │ State handoff: renameStatus[tid], free-entry caches, insts[tid] queues
  │
  ╔═══ Phase 2 (second half-cycle) ═════════════════════════════════════╗
  ║ Input:  Per-thread instruction queues, hazard state from Phase 1    ║
  ║ Output: Written entries in rename_to_iew pipeline register,         ║
  ║         ROB insertions, Scoreboard/RenameMap updates                ║
  ║                                                                      ║
  ║  1. rename(tid) for each active thread:                              ║
  ║     a. canRenamePreCheck() check (pre-scan capacity)                   ║
  ║     b. Structural hazard check using Phase 1 counts                  ║
  ║     c. Per-instruction rename loop:                                  ║
  ║        - renameSrcRegs(): RenameMap lookup + Scoreboard query        ║
  ║        - renameDestRegs(): RenameMap rename + Scoreboard unset       ║
  ║        - WAW hazard detection (handleMiscRegWaW)                     ║
  ║        - SerializeBefore/After handling                              ║
  ║        - LQ/SQ per-instruction checks                                ║
  ║        - ROB insert (rob_insert_req_valid)                           ║
  ║     d. Write renamed insts to rename_to_iew pipeline register        ║
  ║  2. Update instsInProgress[tid] counters                             ║
  ║  3. Evaluate blockThisCycle and call block(tid) if needed            ║
  ╚══════════════════════════════════════════════════════════════════════╝

Cycle N+2: IEW reads ri_insts[MaxWidth] from rename_to_iew
```

**Phase boundary constraints:**
- All backward bus signals read in Phase 1 must be stable for the entire cycle.
- Phase 2 results (Scoreboard unset, RenameMap write, ROB insert) take effect at
  the cycle boundary (registered writes).
- Source register Scoreboard queries in Phase 2 must return values from the
  beginning of the cycle (before any Phase 2 writes). This matches the RBW
  (read-before-write) semantics of the Scoreboard (see Scoreboard block spec
  Section 4.2).
- If Phase 1 detects a squash, Phase 2 is skipped and the ROB walk begins
  immediately (still within the same cycle). The walk may span multiple cycles.

### 4.2 Signal Timing Classification

| Interface | Signal Group | Timing | Rationale |
|-----------|-------------|--------|-----------|
| `decode_to_rename` (forward) | `dr_valid`, `dr_insts`, `dr_size` | **Registered** | Pipeline register between stages |
| `rename_to_iew` (forward) | `ri_valid`, `ri_insts`, `ri_size` | **Registered** | Pipeline register between stages |
| `rename → Decode` (block/unblock) | `bc_rename_block`, `bc_rename_unblock` | **Combinational** | Stalls must take effect immediately |
| IEW → Rename (occupancy) | `bc_free_iq/lq/sq/rob_entries`, `bc_used_iq/lsq/rob`, `bc_iq_dispatched`, `bc_dispatched_to_lq/sq` | **Combinational**† | Real-time occupancy eliminates shadow counters |
| IEW → Rename (block/unblock) | `bc_iew_block`, `bc_iew_unblock` | **Combinational** | Point-to-point dedicated wire |
| Commit → Rename (squash) | `bc_rename_squash`, `bc_rename_squash_seqnum`, `bc_rename_rob_squashing` | **Combinational** | Squash must propagate immediately |
| Commit → Rename (commit) | `bc_rename_commit_seqnum`, `bc_free_rob_entries`, `bc_rob_empty`, `bc_used_rob` | **Combinational**† | Real-time occupancy for hazard checks and `SerializeStall` exit |
| Rename ↔ RenameMap | All `rmap_*` signals | **Combinational** | Same-cycle lookup/rename/set |
| Rename ↔ FreeList | All `fl_*` signals | **Combinational** | Same-cycle allocation (via RenameMap) |
| Rename ↔ Scoreboard | All `sb_*` signals | **Combinational** | Same-cycle query/unset/set |
| Rename → ROB insert | `rob_insert_*`, `rob_free_entries_req` | **Combinational** (half-cycle boundary per Section 3.7.1) | Must take effect in same cycle; half-cycle boundary resolves RAW hazard with Commit's ROB head read |
| ROB → Rename (walk response) | `rob_squash_walk_*` | **Combinational** | Squash recovery walk data |

> **† Combinational occupancy prerequisite:** The "Combinational" timing
> classification for IEW → Rename and Commit → Rename occupancy signals
> (`bc_free_*_entries`, `bc_used_*`, `bc_iq_dispatched`, `bc_dispatched_to_*`,
> `bc_rob_empty`) requires **same-cycle occupancy readback with write-bypass**
> (Section 2.6.5). This means the occupancy counts returned to Rename must
> reflect same-cycle writes (ROB insertions by Rename, IQ/LQ/SQ dispatches by
> IEW) combinationally. Without this prerequisite, these signals would be
> **Registered** (1-cycle delayed via TimeBuffer, as in gem5), and the
> `instsInProgress` / `loadsInProgress` / `storesInProgress` shadow counters
> (Section 2.15) would be **required** to bridge the latency gap. The
> combinational classification and shadow counter elimination are therefore
> **coupled**: one cannot be adopted without the other. See Section 2.6.5 for
> the write-bypass implementation and Section 7.5 for the full deviation
> analysis.

### 4.3 Critical Paths

1. **Rename → Scoreboard query → renameSrcRegs completion** — Scoreboard
   readiness must be available in the same cycle for the source register
   ready flags.
2. **Rename → ROB insert** — RAW hazard when Rename inserts and Commit reads
   the ROB head in the same cycle. Resolved via half-cycle boundary (required
   default) or registered insertion (opt-in exception) — see Section 3.7.1.
3. **Structural hazard check** — Free-entry reads from backward bus +
   shadow counter subtraction + comparison must complete before the rename
   loop decision.

> **Wide-design timing closure (≥6-wide):** For designs with `MaxWidth ≥ 6`,
> the Phase 2 combinational chain involves `MaxWidth × MaxSrcRegs` source
> lookups, `MaxWidth × MaxSrcRegs` Scoreboard queries, `MaxWidth × MaxDestRegs`
> destination renames, `MaxWidth × MaxDestRegs` Scoreboard unsets, and
> `MaxWidth` ROB insertions — all within a single cycle. At 8-wide, this is
> 32 source lookups + 32 Scoreboard queries + 16 dest renames + 16 unsets +
> 8 ROB insertions. This chain may not close timing at ≥2 GHz for wide
> configurations. A hardware implementation should consider **multi-cycle
> rename pipelining**: the first cycle performs RenameMap lookup, the second
> cycle performs Scoreboard query and forwards to `ri_inst_src_ready`. The
> bypass write buffer (Section 2.10) mitigates intra-bundle dependencies
> across pipeline stages. See Section 9.1.3 for the pipeline depth
> recommendation.

### 4.4 Skid Buffer Protocol

When Rename blocks:

1. **Block assertion cycle:** `bc_rename_block[tid]` is asserted. Instructions
   already in the `decode_to_rename` pipeline register (written by Decode in
   the previous cycle) are captured into `skidBuffer[tid]` via `skidInsert()`.
2. **Blocked cycles:** Rename does not process new instructions. Decode holds
   its output.
3. **Unblock transition:** When stall conditions clear, Rename enters
   `Unblocking` state. On each cycle, it drains instructions from
   `skidBuffer[tid]` first, then from `insts[tid]`.
4. **Unblock completion:** When `skidBuffer[tid]` is empty, Rename asserts
   `bc_rename_unblock[tid]` and transitions to `Running`.

**Skid buffer depth:** `(decodeToRenameDelay + 1) × decodeWidth`

> **Queue hardware implementation:** The `insts[tid]` and `skidBuffer[tid]`
> queues are `InstQueue` (typedef for `std::deque<DynInstPtr>` in gem5). In
> hardware, these are implemented as circular buffers with head/tail pointers.
> The `push_front` operation (used for `serializeInst` re-queuing at
> [rename.cc:1435-1438](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1435-L1438))
> requires a decrementing head pointer with wrap-around. The skid buffer needs
> only `push_back` and `pop_front` (standard FIFO), while `insts[tid]` also
> needs `push_front` for the serialization re-queue case. A hardware
> implementation may use separate FIFO structures for the two queues, with the
> `insts[tid]` queue supporting a one-entry "priority insert" at the head for
> the serialization case.

---

## 5. State Machines

### 5.1 Per-Thread State Machine (`renameStatus[tid]`)

```
                    ┌──────────────────────────────────────────────┐
                    │                                              │
                    ▼                                              │
    ┌───────┐  insts  ┌─────────┐  stall   ┌──────────┐          │
    │ Idle  │ ──────→ │ Running │ ───────→ │ Blocked  │ ─┐       │
    └───────┘         └─────────┘          └──────────┘  │       │
        ▲            ▲      │                      │       │       │
        │            │      │ stall cleared        │ skid  │       │
        │            │      │                      │ empty │       │
        │            │      ▼                      ▼       │       │
        │            │  ┌──────────────────────┐  ┌────────────┐   │
        │            │  │   SerializeStall     │  │ Unblocking │   │
        │  no insts  │  │  (ROB drain wait)    │  └────────────┘   │
        │ ───────────│  └──────────────────────┘        ▲    ▲    │
        │            │           │                      │    │    │
        │            │           │ squash               │    │    │
        │            │           ▼                      │    │    │
        │            │  ┌──────────┐  squash done       │    │    │
        │            │  │Squashing │ ───────────────────┘    │    │
        │            │  └──────────┘  (Running; or →         │    │
        │            │       │        SerializeStall          │    │
        │            │       │        if resumeSerialize)     │    │
        │            │       │ squash done (resumeUnblocking) │    │
        │            │       └──────────────────────────────┘    │
        │            │       squash done (no resume)              │
        │            │       └────────────────────────────────────┘
        │            │
        │            └── (Squashing → Running → Idle on empty queue)

    Note: Running → Idle is implicit — when renameInsts() returns early
    because both insts[tid] and skidBuffer[tid] are empty, the thread
    effectively transitions to Idle without an explicit state change.
    The transition is not latched; the thread is considered Idle when
    no instructions are available and no stall condition is active.
```

### 5.2 State Descriptions

| State | Description | Entry Condition | Exit Condition |
|-------|-------------|-----------------|----------------|
| **Running** | Actively renaming instructions from `insts[tid]` | Default after squash recovery; transition from Idle when instructions arrive | Stall detected → Blocked; `SerializeBefore` → SerializeStall; `canRenamePreCheck()` failure → Blocked (immediate, without entering rename loop — see Section 2.8); **no instructions available → Idle** (implicit — `renameInsts()` returns early when both `insts[tid]` and `skidBuffer[tid]` are empty; not a latched state change) |
| **Idle** | No instructions to rename (both `insts[tid]` and `skidBuffer[tid]` are empty). Distinct from the stage-level `Inactive` status: a thread in `Idle` is ready to process instructions but has none available; the stage is `Inactive` only when **all** threads are idle and none are unblocking. | No instructions in `insts[tid]` or `skidBuffer[tid]` | Instructions arrive from Decode |
| **Blocked** | Structural hazard — waiting for downstream resources | `checkStall()` returns true (IEW blocked, ROB/IQ/LQ/SQ full) | Stall conditions clear → Unblocking |
| **Unblocking** | Draining skid buffer after block resolved | Transition from Blocked when stall clears | Skid buffer empty → Running |
| **SerializeStall** | Waiting for ROB to drain (serializing instruction) | `SerializeBefore` instruction encountered | `bc_rob_empty[tid] && instsInProgress[tid] == 0` → Unblocking. **HW deviation:** When `instsInProgress` is eliminated (Section 7.5), the exit condition simplifies to `bc_rob_empty[tid]` alone, since combinational readback with write-bypass eliminates the in-flight gap. |
| **Squashing** | ROB walk in progress — undoing rename mappings | `bc_rename_squash[tid]` asserted | ROB walk complete → Running (or SerializeStall / Unblocking if `resumeSerialize` / `resumeUnblocking` set) |

> **Omitted state:** The gem5 `ThreadStatus` enum includes `StartSquash`, but
> this state is never assigned in the gem5 implementation (its stat definition
> reads "Not Used"). It is intentionally omitted from this spec. The squash
> transition goes directly to `Squashing` without an intermediate state.

> **Effective single-cycle path `SerializeStall → Running`:** The
> `SerializeStall → Unblocking → Running` path often collapses to
> `SerializeStall → Running` in a single cycle when the skid buffer is empty
> (the common case during `SerializeStall` since Decode is blocked and no new
> instructions arrive). When the ROB drains and `bc_rob_empty[tid]` is asserted,
> `unblock(tid)` is called immediately; if the skid buffer is empty,
> `bc_rename_unblock[tid]` is asserted in the same cycle and the thread
> transitions directly to `Running`. The `Unblocking` intermediate state is
> only sustained if the skid buffer is non-empty (e.g., after a squash that
> occurred during `SerializeStall`). See Section 5.3.5 for details.

> **Per-stage `Active`/`Inactive` semantics:** The stage-level status
> (`updateStatus()`, [rename.cc:847-878](file:///home/cp/gem5/src/cpu/o3/rename.cc#L847-L878))
> is `Active` iff any thread is in the `Unblocking` state. A thread in
> `Running` does **not** keep the stage `Active`. This is a gem5-specific
> detail about how `cpu->activateStage` / `cpu->deactivateStage` interact
> with the broader CPU scheduler: `Running` threads signal activity via
> `cpu->activityThisCycle()` (driven by `wroteToTimeBuffer`), not via the
> stage status. A hardware implementation should treat `Active`/`Inactive`
> as a coarse-grained "stage participates in clock gating" indicator, not
> as a precise "stage is doing work" flag.

> **`bc_rename_serialize_stall` and the state machine:** The optional
> `bc_rename_serialize_stall[tid]` signal (Section 3.2.3) is asserted whenever
> the thread is in the `SerializeStall` state. It is a derived signal — a
> combinational function of `renameStatus[tid] == SerializeStall` — and does
> not drive any state transitions. It is provided for Decode's consumption
> (to distinguish serialization stalls from structural hazard stalls) and is
> not shown in the state machine diagram because it does not affect the
> transition logic.

### 5.3 State Transition Details

#### 5.3.1 Running → Blocked

Triggered by `checkStall(tid)`:
- `stalls[tid].iew` (IEW blocking signal)
- `calcFreeROBEntries(tid) ≤ 0`
- `calcFreeIQEntries(tid) ≤ 0`
- `calcFreeLQEntries(tid) ≤ 0 && calcFreeSQEntries(tid) ≤ 0`

Additional blocking conditions outside `checkStall()`:
- `canRename()` / `canRenamePreCheck()` failure (no free physical registers — see Section 2.8)
- `SerializeBefore` instruction encountered (enters `SerializeStall` — see Section 5.3.4)
- Checkpoint save bandwidth contention: when a branch instruction requires a checkpoint save but the previous save has not yet completed (`rmap_ckpt_save_done` not asserted), Rename must stall until the save completes. This is a structural hazard on the checkpoint save port (see Section 2.11 "Checkpoint save stall risk"). With the recommended `SkipUnconditional` policy, this stall is rare but not eliminated.

On transition: `skidInsert(tid)` captures remaining instructions; `bc_rename_block[tid]` asserted.

> **Note on LQ/SQ AND logic:** `checkStall()` blocks only when **both** LQ and
> SQ are full (AND, not OR). This is because a load-only instruction needs only
> LQ capacity, and a store-only instruction needs only SQ capacity; blocking on
> either one alone would unnecessarily stall instructions of the other type.
> Per-instruction LQ/SQ checks inside the rename loop (Section 2.6.3/2.6.4)
> handle the case where only one queue is full by breaking out of the loop for
> the specific instruction type that cannot proceed.

> **Note:** `checkStall()` also evaluates
> `renameStatus[tid] == SerializeStall && (!emptyROB[tid] || instsInProgress[tid])`,
> but this condition does **not** cause a transition to `Blocked`. When the
> thread is already in `SerializeStall`, `block()` preserves the
> `SerializeStall` state (it does not overwrite it with `Blocked` — see
> [rename.cc:903](file:///home/cp/gem5/src/cpu/o3/rename.cc#L903)). This
> condition simply keeps the stall active until the ROB drains.

> **`block()` early-return and `blockThisCycle` accumulation:** The `block(tid)`
> function can be called multiple times for the same thread in a single cycle
> (e.g., once from `checkStall()` and once from the rename loop on
> `blockThisCycle`). This is safe because `block()` early-returns when the
> thread is already `Blocked` or `SerializeStall`
> ([rename.cc:891-908](file:///home/cp/gem5/src/cpu/o3/rename.cc#L891-L908)).
> In hardware, this pattern can be implemented as a single combinational
> "thread should be blocked" OR-reduction across all blocking conditions
> (IEW stall, structural hazard, canRename failure, SerializeBefore detection),
> latched into the `Blocked` state only on a state transition. The
> `blockThisCycle` flag accumulates these conditions within the rename loop
> and is evaluated once after the loop completes
> ([rename.cc:783-788](file:///home/cp/gem5/src/cpu/o3/rename.cc#L783-L788)).

#### 5.3.2 Blocked → Unblocking

Triggered when `checkStall(tid)` returns false. Rename signals
`bc_rename_unblock[tid]` if skid buffer is empty (immediate transition to
Running) or continues draining the skid buffer.

#### 5.3.3 Unblocking → Running

Triggered when `skidBuffer[tid]` is empty and `renameStatus[tid] != SerializeStall`.
`bc_rename_unblock[tid]` asserted.

#### 5.3.4 Running → SerializeStall

Triggered when a `SerializeBefore` instruction is encountered. The instruction
is held in `serializeInst[tid]`. `bc_rename_block[tid]` asserted.

> **Skid buffer state during SerializeStall:** While in `SerializeStall`,
> `bc_rename_block[tid]` is asserted, causing Decode to hold its output. No new
> instructions arrive from Decode, so `skidBuffer[tid]` remains empty throughout
> the `SerializeStall` duration (any instructions that were in the skid buffer
> at the time of entering `SerializeStall` were already processed or cleared).
> This means the `SerializeStall` → `Unblocking` transition almost always
> proceeds directly to `Running` (skid buffer empty → `unblock()` succeeds
> immediately). The only exception is if a squash occurs during
> `SerializeStall` and new instructions arrive from Decode during the squash
> walk — these accumulate in the skid buffer and must be drained after the
> squash completes (via `resumeUnblocking`).

#### 5.3.5 SerializeStall → Unblocking

Triggered when `bc_rob_empty[tid]` is asserted AND `instsInProgress[tid] == 0`.
The `SerializeBefore` flag is cleared on the held instruction, which is
re-queued at the front of the rename input.

> **HW deviation:** When `instsInProgress` is eliminated (Section 7.5), the
> exit condition simplifies to `bc_rob_empty[tid]` alone. The
> `instsInProgress[tid] == 0` conjunct is unnecessary because combinational
> readback with write-bypass (Section 2.6.5) ensures the ROB's empty signal
> already accounts for same-cycle insertions — there is no in-flight gap.

> **Note:** In gem5's implementation
> ([rename.cc:1418-1446](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1418-L1446)),
> the transition is `SerializeStall` → `Unblocking`, followed by an immediate
> call to `unblock(tid)`. If the skid buffer is empty (the common case during
> `SerializeStall` since no new instructions arrive), `unblock()` immediately
> transitions to `Running` and asserts `bc_rename_unblock[tid]`. The effective
> single-cycle path is therefore `SerializeStall` → `Running`. The
> `Unblocking` intermediate state is only sustained if the skid buffer is
> non-empty.

#### 5.3.6 Any → Squashing

Triggered by `bc_rename_squash[tid]`. Previous state is saved in
`resumeSerialize` / `resumeUnblocking` flags to determine post-squash state.

**Blocked/Unblocking → Squashing cleanup:** When the thread was in `Blocked` or
`Unblocking` at the time of squash, the `squash()` function clears the block
signal by asserting `bc_rename_unblock[tid]` (matching gem5's
`toDecode->renameUnblock[tid] = 1` at [rename.cc:383](file:///home/cp/gem5/src/cpu/o3/rename.cc#L383))
and clears `resumeSerialize[tid]` to `false`. The `serializeInst[tid]` is also
nulled. This cleanup ensures that the block signal does not persist across the
squash — after the squash completes, the thread resumes from a clean state
(determined by the resume flags) rather than remaining blocked.

**`resumeSerialize` logic:** Set when the thread was in `SerializeStall` at the
time of squash **and** the held serializing instruction survives the squash
(`serializeInst[tid]->seqNum <= squash_seq_num`). If the serializing
instruction itself is being squashed (`seqNum > squash_seq_num`), the flag is
cleared and `serializeInst[tid]` is nulled — the serialization is no longer
needed.

**`resumeUnblocking` logic:** Set when the thread was in `Blocked` or
`Unblocking` at the time of squash. After the squash completes, the thread
resumes `Unblocking` to drain any remaining skid buffer entries. If the thread
was in `Blocked`, `bc_rename_unblock[tid]` is asserted during squash processing
to clear the block signal, then re-assert `bc_rename_block[tid]` when
transitioning back to `Unblocking`.

#### 5.3.7 Squashing → Running / SerializeStall / Unblocking

After ROB walk completes:
- If `resumeSerialize[tid]` set → SerializeStall
- If `resumeUnblocking[tid]` set → Unblocking
- Otherwise → Running

---

## 6. Design Parameters

| Parameter | Type | Description | Typical Value | Where Used |
|-----------|------|-------------|---------------|------------|
| `MaxWidth` | int | Maximum rename width (instructions per cycle) | 4–8 | `renameWidth`, `toIEWIndex` bound, `dr_insts[]`, `ri_insts[]` |
| `decodeWidth` | int | Decode stage throughput (instructions per cycle). Typically equal to `MaxWidth`, but may be smaller in designs where Decode throughput is intentionally limited. The skid buffer depth scales with `decodeWidth`, not `MaxWidth` (see `skidBufferMax`). | `MaxWidth` | `skidBufferMax` computation |
| `MaxThreads` | int | Number of hardware threads | 1–4 | Per-thread state arrays |
| `MaxSrcRegs` | int | Maximum source registers per instruction | 4–8 | `ri_inst_phys_src_reg[]`, `ri_inst_src_ready[]` |
| `MaxDestRegs` | int | Maximum destination registers per instruction | 2–4 | `ri_inst_phys_dest_reg[]`, `ri_inst_prev_phys_reg[]`, `rob_insert_inst` arrays |
| `MaxMiscRegs` | int | Maximum misc register destinations per instruction | 1–2 | `robii_dest_misc_reg_idx[]` |
| `ROBSize` | int | ROB entries per thread | 128–512 | Structural hazard check, `freeingInProgress` depth |
| `IQSize` | int | IQ entries per thread | 32–128 | Structural hazard check |
| `LQSize` | int | Load Queue entries per thread | 32–64 | Per-instruction load structural hazard |
| `SQSize` | int | Store Queue entries per thread | 32–64 | Per-instruction store structural hazard |
| `SeqNumWidth` | int | Sequence number bit width | 48–64 | `rob_insert_inst`, squash signals |
| `NumPhysRegs` | int | Total physical registers per class | 256–512 | RenameMap capacity |
| `NumArchRegs` | int | Architectural registers per class | 32–64 | RenameMap checkpoint size |
| `NumRegClasses` | int | Number of register classes (including MiscRegClass) | 4–8 | FreeList, RenameMap partitioning |
| `NumRegClasses_renameable` | int | Number of renameable register classes (excluding MiscRegClass, which uses identity mapping) | 7 | Checkpoint SRAM sizing, FreeList array optimization |
| `SquashWidth` | int | ROB entries processed per cycle during squash walk | 4–8 | `rob_squash_walk_*` bandwidth |
| `RegIdWidth` | int | Width of architectural register ID (class + index) | — | `rmap_*_arch_reg`, `rob_insert_inst` fields |
| `PhysRegIdWidth` | int | Width of physical register ID | — | All phys reg signals |
| `RegClassWidth` | int | Width of register class encoding | — | `fl_alloc_reg_class` |
| `ThreadIdWidth` | int | Width of thread ID encoding | — | `rob_insert_thread` |
| `decodeToRenameDelay` | int | Pipeline register latency (cycles) from Decode to Rename | 1 | `fromDecode` wire offset |
| `iewToRenameDelay` | int | Pipeline register latency (cycles) from IEW to Rename backward bus | 1 | `fromIEW` wire offset |
| `commitToRenameDelay` | int | Pipeline register latency (cycles) from Commit to Rename backward bus | 1 | `fromCommit` wire offset |
| `skidBufferMax` | int | Maximum skid buffer size per thread | `(decodeToRenameDelay + 1) × decodeWidth` | Overflow detection |
| `FreeInProgressBufDepth` | int | `freeingInProgress` buffer depth per thread | `ROBSize × 2` | Squash recovery |
| `FreeInProgressDrainWidth` | int | Minimum number of FreeList free slots reserved per cycle for `freeingInProgress` drain when the buffer is non-empty. Defaults to `max(1, MaxWidth × MaxDestRegs / 4)`. A value of 1 is the minimum guarantee; larger values reduce worst-case drain latency for large ROBs (512+ entries) where a full drain could take thousands of cycles at 1 slot/cycle. | `max(1, MaxWidth × MaxDestRegs / 4)` | `freeingInProgress` drain bandwidth (Section 2.12) |
| `CkptSaveSkipPolicy` | enum | Policy for skipping checkpoint saves to avoid save-bandwidth stalls | `SkipUnconditional` | Checkpoint save trigger (Section 2.11) |
| `MaxSquashRecoveryBuf` | int | Squash recovery speculative write buffer depth (for walk-abort rollback) | `SquashWidth × MaxDestRegs` | Squash walk abort (Section 3.7.5) |
| `RenameArbPolicy` | enum | Thread arbitration policy for the rename loop | `RoundRobin` | Rename loop thread selection |

> **`RenameArbPolicy` values:**
> - `PriorityOrder` — Threads are processed in `activeThreads` list order (gem5 behavior; later-listed threads may starve under sustained pressure).
> - `RoundRobin` — Thread selection rotates each cycle, ensuring fair bandwidth distribution (recommended for hardware implementations).
> - `CreditBased` — Each thread is allocated a per-cycle rename credit; excess bandwidth is redistributed. Most complex but provides the strongest fairness guarantees.

> **`CkptSaveSkipPolicy` values:**
> - `SaveAll` — Save a checkpoint for every branch instruction. Simplest policy but may stall under high branch density (see Section 2.11 checkpoint save stall risk analysis).
> - `SkipUnconditional` — Skip checkpoint saves for unconditional branches (they cannot mispredict). Recommended default — reduces effective branch density by ~30–50% for typical code.
> - `SkipLowConfidence` — Skip checkpoint saves for unconditional branches and low-confidence conditional branches (prediction confidence below a threshold). Most aggressive skipping — minimizes save bandwidth but risks longer gap walks for mispredicted low-confidence branches.

> **Spec additions with no gem5 equivalent:** The following design parameters
> are hardware-specific additions not present in gem5's O3 implementation:
> - `RenameArbPolicy` — gem5 uses `activeThreads` list order with no configurable policy.
> - `CkptSaveSkipPolicy` — gem5 does not implement checkpoint-based recovery; no save bandwidth management needed.
> - `FreeInProgressDrainWidth` — gem5 uses `std::vector` with unbounded drain; hardware requires a configurable bandwidth guarantee.
> - `MaxSquashRecoveryBuf` — gem5 does not implement speculative write buffers for walk-abort rollback.
> - `FreeInProgressBufDepth` — gem5 uses `std::vector` (unbounded growth); hardware requires a fixed-depth FIFO.

> **Parameter constraint:** `SquashWidth ≥ MaxWidth` is recommended to ensure
> squash recovery bandwidth is not a bottleneck relative to rename throughput.
> If `SquashWidth < MaxWidth`, a sustained sequence of squash events can cause
> rename to stall for longer than necessary, as the ROB walk cannot keep up
> with the rate at which instructions are being renamed. For typical
> configurations, `SquashWidth = MaxWidth` provides balanced performance.

---

## 7. gem5 Deviations

### 7.1 Direct ROB Insertion

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| ROB insertion caller | **Commit** (`commit.cc:1314`, `rob->insertInst()`) | **Rename** (via `rob_insert_*` interface) |
| Forward path | `rename_to_commit` (TimeBuffer read by Commit) | Superseded — `rename_to_iew` is the sole forward path |
| ROB entry allocation timing | After Commit reads from Rename's output buffer | At rename time (same cycle) |
| `canCommit` flag timing | Set by Commit after reading from `rename_to_commit` | Set by Rename at insert time via `rob_insert_set_can_commit` |
| Rationale | Historical: Commit owns ROB lifecycle | Eliminates one cycle of pipeline latency; reduces window where structural hazards are not yet visible |

**Impact:** Each ROB entry must carry `prev_phys_reg` per destination register
for squash recovery (replacing the history buffer). The full field mapping from
`RenameHistory` to ROB entry fields is defined in Section 2.5. Commit-time
reclamation uses `robii_prev_phys_reg` (freed via `cmt_fl_free_req_*`) and
`robii_phys_dest_reg` (compared with `robii_prev_phys_reg` to determine if
the register was actually renamed). These fields must be readable by Commit
at commit time — see Section 2.5 for the complete reclamation flow.

### 7.2 History Buffer Removal

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Squash recovery data source | `historyBuffer[tid]` (`std::list<RenameHistory>`) in Rename | ROB walk via `rob_squash_walk_*` interface |
| History buffer population | `historyBuffer[tid].push_front()` at rename time | Removed — ROB entry carries equivalent fields |
| History buffer walk direction | Newest → oldest (push_front, begin() is newest) | Tail → squash point (youngest → oldest squashed) — see Section 2.11 for direction rationale and concrete example |
| Commit reclamation | `removeFromHistory()` walks history buffer, calls `freeList->addReg()` | Commit directly frees via `cmt_fl_free_req_*` signals |
| History buffer deallocation | `historyBuffer[tid].erase(hb_it)` during commit walk | Not applicable — ROB entries are freed when the instruction is removed from the ROB |

**Impact:** Squash recovery latency depends on `SquashWidth` and ROB size.
Rename map checkpointing (Section 5.1 of the parent spec) is recommended for
ROBs larger than 64 entries.

### 7.3 freeingInProgress Ownership

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Buffer location | Rename (`rename.hh:367`) | Rename (population) / Commit (drain) |
| Population | Rename's `doSquash()` (`rename.cc:966`) | Rename during ROB walk (same as gem5) |
| Drain | Rename's `checkSignalsAndUpdate()` when `!robSquashing` (`rename.cc:1366-1377`) | Commit when `squash_in_progress[tid]` transitions false (Commit-internal flag; see Section 2.12) |
| Drain trigger | `!fromCommit->commitInfo[tid].robSquashing` (Rename observes signal directly) | Commit-internal `squash_in_progress[tid]` flag (Commit owns drain; Rename does not observe `bc_rename_rob_squashing` for this purpose; see Section 2.12) |
| FreeList call | `freeList->addReg()` called by Rename | `cmt_fl_free_req_*` driven by Commit |

**Impact:** Rename no longer needs to drive FreeList return signals. All
FreeList reclamation is consolidated in Commit.

### 7.4 SerializeAfter Handling

| Aspect | gem5 | This Spec (HW Deviation) |
|--------|------|--------------------------|
| Mechanism | Rename marks next instruction as `SerializeBefore` via `serializeAfter()` | Commit asserts `bc_serialize_after_active` signal; IQ holds younger instructions |
| Edge case (`serializeOnNextInst`) | Required — handles last-in-batch `SerializeAfter` | Not required — IQ gating eliminates the need |
| Pipeline impact | Entire pipeline stalls in Rename until ROB drains | Only younger instructions held in IQ; Rename continues |

> A hardware implementation may choose either approach. The gem5 approach
> (SerializeBefore conversion) is simpler but less performant. The
> `bc_serialize_after_active` approach requires IQ modification but avoids
> full-pipeline stalls.

### 7.5 in-flight Counter Elimination

| Aspect | gem5 | This Spec (HW Recommendation) |
|--------|------|-------------------------------|
| Counters | `instsInProgress[tid]`, `loadsInProgress[tid]`, `storesInProgress[tid]` in Rename | **All three eliminated** |
| Free-entry formula (ROB/IQ) | `freeEntries - (instsInProgress - dispatched)` | Direct read of `bc_free_rob/iq_entries` |
| Free-entry formula (LQ) | `freeEntries - (loadsInProgress - dispatchedToLQ)` | Direct read of `bc_free_lq_entries` |
| Free-entry formula (SQ) | `freeEntries - (storesInProgress - dispatchedToSQ)` | Direct read of `bc_free_sq_entries` |
| Prerequisite | TimeBuffer pipeline latency creates in-flight gap | Combinational (same-cycle) occupancy readback from IQ/ROB/LSQ **with write-bypass** (same-cycle writes reflected in reads — see Section 2.6.5) |
| SerializeStall condition | `!emptyROB[tid] || instsInProgress[tid]` | `!bc_rob_empty[tid]` (sufficient since no in-flight gap) |

> **Critical prerequisite:** The write-bypass is essential, not optional. Without
> it, combinational readback alone leaves a same-cycle gap (Rename inserts N
> instructions but the readback doesn't reflect them until the next cycle),
> requiring the shadow counters to be retained. See Section 2.6.5 for the
> full bypass implementation details. The same write-bypass mechanism eliminates
> all three counters: `instsInProgress` (ROB/IQ bypass), `loadsInProgress`
> (LQ bypass), and `storesInProgress` (SQ bypass).

### 7.6 Rename → Commit Forward Path

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Forward interface | `rename_to_commit` (TimeBuffer<RenameStruct> read by Commit) | Superseded — not present |
| Rationale | Commit reads instructions from Rename to insert into ROB | Rename inserts directly; Commit reads from ROB via `Commit↔ROB` interface |

### 7.7 Resume Flags: Scalar to Per-Thread Promotion

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| `resumeSerialize` | Scalar `bool` ([rename.hh:457](file:///home/cp/gem5/src/cpu/o3/rename.hh#L457)) | Per-thread `resumeSerialize[tid]` |
| `resumeUnblocking` | Scalar `bool` ([rename.hh:461](file:///home/cp/gem5/src/cpu/o3/rename.hh#L461)) | Per-thread `resumeUnblocking[tid]` |
| SMT correctness | **Bug:** If two threads are squashed in the same `tick()` iteration, the second thread's squash overwrites the first thread's flag. For example, if thread 0 sets `resumeSerialize = true` and thread 1 then sets `resumeSerialize = false`, thread 0's serialization intent is lost. | **Correct:** Each thread's flag is independent. No cross-thread interference. |
| Reset | `resetStage()` sets both to `false` once | Per-thread reset in `reset(tid)` (Section 2.17) |

**Rationale:** The scalar approach in gem5 is a latent SMT bug. The per-thread promotion has zero area cost (2 bits per thread) and eliminates the hazard entirely. This is a correctness-driven deviation, not a performance optimization.

---

## 8. Behavioral Summary (Pseudocode)

> **Design note on prose-pseudocode duality:** Several sections of this spec
> describe the same functionality in both prose (Sections 2.x) and pseudocode
> (Sections 8.x). This is intentional: the prose sections provide rationale,
> edge cases, and interface interactions; the pseudocode sections provide the
> step-by-step operational procedure. The pseudocode is the authoritative
> reference for implementation; the prose is the authoritative reference for
> understanding why. Where the two appear to conflict, the pseudocode takes
> precedence for implementation and the prose takes precedence for semantics.

> **gem5-specific constructs:** The pseudocode below follows the gem5
> implementation flow. Annotations mark constructs that differ in this spec's
> HW deviation. Sections marked **[gem5-only]** are eliminated when the
> corresponding HW deviation is applied.

### 8.1 tick()

```
procedure tick():
    wroteToTimeBuffer = false
    blockThisCycle = false
    toIEWIndex = 0

    sortInsts()                          // distribute decode output to per-thread queues

    for each active thread tid:
        checkSignalsAndUpdate(tid)       // read backward bus, handle squash/stall
        rename(tid)                      // attempt to rename and forward

    if status_change:
        updateStatus()                   // update global Active/Inactive

    if wroteToTimeBuffer:                // [gem5-only] HW: use activity counter
        cpu->activityThisCycle()

    for each active thread tid:
        if doneSeqNum > 0 and not squashing:
            removeFromHistory(doneSeqNum, tid)   // [gem5-only] HW deviation: Commit owns reclamation

    for each thread tid:
        instsInProgress[tid] -= bc_iq_dispatched[tid]
        loadsInProgress[tid] -= bc_dispatched_to_lq[tid]
        storesInProgress[tid] -= bc_dispatched_to_sq[tid]
```

### 8.2 rename(status_change, tid)

```
procedure rename(status_change, tid):
    // Pre-rename state handling: process post-squash resume flags
    if renameStatus[tid] == Blocked:
        stats.status[Blocked]++
    else if renameStatus[tid] == Squashing:
        stats.status[Squashing]++
    else if renameStatus[tid] == SerializeStall:
        stats.status[SerializeStall]++
        if resumeSerialize[tid]:
            // Resuming serialization after squash — block earlier stages
            resumeSerialize[tid] = false
            block(tid)
            bc_rename_unblock[tid] = false
    else if renameStatus[tid] == Unblocking:
        if resumeUnblocking[tid]:
            // Resuming unblocking after squash — block earlier stages
            block(tid)
            resumeUnblocking[tid] = false
            bc_rename_unblock[tid] = false

    // Attempt rename based on current state
    if renameStatus[tid] == Running or renameStatus[tid] == Idle:
        renameInsts(tid)
    else if renameStatus[tid] == Unblocking:
        renameInsts(tid)

        if validInsts() > 0:             // check if decode sent new instructions
            skidInsert(tid)              // capture new insts while unblocking

        status_change = unblock(tid) or status_change or blockThisCycle
```

**Helper — `validInsts()`:** Returns the count of non-squashed instructions
in the `decode_to_rename` interface (`fromDecode`). Used only during
`Unblocking` to decide whether new instructions from Decode must be captured
into the skid buffer. In hardware, this is a simple population count of
`dr_valid[]` with squashed instructions masked out.

### 8.3 renameInsts(tid)

```
procedure checkStall(tid):
    // Returns true if Rename must block for this thread.
    // See Section 5.3.1 for the prose description.
    if stalls[tid].iew:
        return true
    else if calcFreeROBEntries(tid) <= 0:
        return true
    else if calcFreeIQEntries(tid) <= 0:
        return true
    else if calcFreeLQEntries(tid) <= 0 and calcFreeSQEntries(tid) <= 0:
        return true
    else if renameStatus[tid] == SerializeStall
            and (!emptyROB[tid] or instsInProgress[tid]):
        // [HW deviation: When instsInProgress is eliminated (Section 7.5),
        //  the condition simplifies to: !bc_rob_empty[tid]
        //  Combinational readback with write-bypass eliminates the in-flight
        //  gap, so instsInProgress[tid] is always 0 effectively.]
        return true
    return false

procedure renameInsts(tid):
    insts_available = count of instructions to process (from skidBuffer if Unblocking, else insts)
    if insts_available == 0: return

    // canRenamePreCheck() pre-scan: check first instruction's register availability
    // before entering the rename loop. If the first instruction cannot be renamed,
    // skip the entire loop and block immediately (see Section 2.8).
    if insts_available > 0 and !rmap_can_rename_result:
        blockThisCycle = true
        stats.fullRegistersEvents++
        block(tid); return

    // Structural hazard check (ROB + IQ)
    free_rob = calcFreeROBEntries(tid)
    free_iq  = calcFreeIQEntries(tid)
    min_free = min(free_rob, free_iq)

    if min_free <= 0:
        block(tid); return

    if min_free < insts_available:
        insts_available = min_free
        blockThisCycle = true

    // SerializeOnNextInst handling (gem5 path)
    if serializeOnNextInst[tid]:          // [gem5-only] HW deviation: bc_serialize_after_active eliminates this
        if emptyROB[tid] and instsInProgress[tid] == 0:
            // [HW deviation: When instsInProgress is eliminated (Section 7.5),
            //  the condition simplifies to: if bc_rob_empty[tid]: ...]
            serializeOnNextInst[tid] = false
        else if queue not empty:
            queue.front().setSerializeBefore()
    // [HW deviation: When bc_serialize_after_active is adopted, the above block
    //  is omitted entirely. Commit asserts bc_serialize_after_active when a
    //  SerializeAfter instruction enters the ROB; IQ gates younger instructions.
    //  No per-cycle check or per-instruction state is needed in Rename.]

    renamed_count = 0

    while insts_available > 0 and toIEWIndex < renameWidth:
        inst = queue.front()

        // Per-instruction LQ/SQ check (before pop — if check fails,
        // inst stays at front of queue for next cycle)
        if inst.isLoad() and calcFreeLQEntries(tid) <= 0: break
        if (inst.isStore() or inst.isAtomic()) and calcFreeSQEntries(tid) <= 0: break

        queue.pop_front()

        if inst.isSquashed(): continue

        // Physical register availability
        if !renameMap[tid].canRename(inst):
            queue.push_front(inst); break

        // WAW hazard detection for misc regs
        if !inst.isSerializeAfter() and inst.numDestRegs(MiscRegClass) > 0:
            handleMiscRegWaW(inst, tid)

        // SerializeBefore handling
        if inst.isSerializeBefore() and !inst.isSerializeHandled():
            if !inst.isTempSerializeBefore():
                inst.setSerializeHandled()    // permanent: won't re-trigger
            renameStatus[tid] = SerializeStall
            serializeInst[tid] = inst
            blockThisCycle = true; break

        // SerializeAfter handling
        if (inst.isStoreConditional() or inst.isSerializeAfter()) and !inst.isSerializeHandled():
            inst.setSerializeHandled()
            serializeAfter(queue, tid)

        // Rename source and destination registers
        renameSrcRegs(inst, tid)
        renameDestRegs(inst, tid)

        // Update in-flight counters
        if inst.isStore() or inst.isAtomic(): storesInProgress[tid]++
        elif inst.isLoad(): loadsInProgress[tid]++
        renamed_count++

        // Forward to IEW and insert into ROB
        toIEW->insts[toIEWIndex] = inst
        toIEW->size++
        rob_insert(inst, tid)
        toIEWIndex++

        // Checkpoint save trigger (if using checkpoint-based recovery)
        // Save checkpoint at every branch instruction before its dest regs
        // are renamed. Only request if previous save is complete.
        if inst.isBranch() and rmap_ckpt_save_done:
            rmap_ckpt_save_valid = true
            rmap_ckpt_id = allocate_ckpt_slot()

        insts_available--

    instsInProgress[tid] += renamed_count

    // Post-loop: if instructions remain unprocessed, block next cycle
    if insts_available > 0:
        blockThisCycle = true

    if blockThisCycle:
        block(tid)
```

### 8.4 doSquash(squash_seq_num, tid)

```
procedure doSquash(squash_seq_num, tid):
    // Walk ROB from tail toward squash point (youngest → oldest squashed)
    // See Section 2.11 for walk direction rationale and concrete example
    for each ROB entry with seqNum > squash_seq_num (walk at SquashWidth/cycle,
            from tail toward squash point):
        for each dest register d in entry:
            if phys_dest_reg[d] != prev_phys_reg[d]:
                // Restore rename map
                renameMap[tid].setEntry(archReg[d], prev_phys_reg[d])
                // Buffer for delayed free
                freeingInProgress[tid].append(new_phys_reg[d])
            // Mark squashed register as ready in the scoreboard.
            // Called for every dest reg; Scoreboard's isAlwaysReady() check
            // short-circuits writes for serializing fixed-mapping registers.
            // Only meaningful for non-serializing fixed-mapping regs (e.g.,
            // ARM ID_PFR0_EL1). Harmless for renameable registers.
            scoreboard.setReg(new_phys_reg[d])
```

> **Redundancy note:** The squash recovery logic described here in pseudocode
> is the operational counterpart to the prose description in Section 2.11.
> Section 2.11 provides the rationale for unconditional scoreboard set and
> walk direction; this section provides the step-by-step procedure.

> **Squash walk abort:** If a new squash signal (`bc_rename_squash[tid]`)
> arrives while this walk is in progress (before `rob_squash_walk_done`), the
> current walk is aborted. The abort protocol is:
> 1. Discard any speculative write buffer entries accumulated during the
>    aborted walk (if using the speculative buffer approach — see Section 3.7.5).
> 2. Retain `freeingInProgress[tid]` entries from the aborted walk (they are
>    correct because the new squash is a superset of the aborted one).
> 3. Initiate a new walk from the new squash point (or checkpoint restore if
>    a usable checkpoint exists).
> See Section 3.7.5 for the full abort handshake protocol and the alternative
> (direct SRAM write + second walk) approach.

---

## 9. Statistics

The following performance counters are maintained per-thread:

| Stat | Type | Description |
|------|------|-------------|
| `status[ThreadStatus]` | Vector | Cycles spent in each rename state |
| `renamedInsts` | Scalar | Total instructions renamed |
| `squashedInsts` | Scalar | Squashed instructions skipped by rename |
| `ROBFullEvents` | Scalar | Stall events due to ROB full |
| `IQFullEvents` | Scalar | Stall events due to IQ full |
| `LQFullEvents` | Scalar | Stall events due to LQ full |
| `SQFullEvents` | Scalar | Stall events due to SQ full |
| `fullRegistersEvents` | Scalar | Stall events due to no free physical registers |
| `renamedOperands` | Scalar | Total destination operands renamed |
| `lookups` | Scalar | Total source register rename lookups |
| `intLookups` / `fpLookups` / `vecLookups` / `vecPredLookups` / `matLookups` | Scalar | Per-class source register lookups |
| `committedMaps` | Scalar | Rename history entries committed |
| `undoneMaps` | Scalar | Rename history entries undone by squash |
| `serializing` | Scalar | Serializing instructions handled |
| `tempSerializing` | Scalar | Temporarily serializing instructions handled |
| `skidInsts` | Scalar | Instructions inserted into skid buffers |
| `intReturned` / `fpReturned` | Scalar | Registers returned to integer/FP free lists |

---

## 9.1 Hardware Resource Usage Guidance

This section provides hardware resource estimates for the Rename block and its
subordinate structures (RenameMap, FreeList, Scoreboard). Estimates assume
`MaxWidth=8`, `MaxSrcRegs=4`, `MaxDestRegs=2`, `MaxThreads=4`, `ROBSize=256`,
`NumPhysRegs=256` per class, `NumArchRegs=64` per class, `NumRegClasses=8`.

### 9.1.1 Storage Resources

| Resource | Size | Width (bits) | Total (bits) | Notes |
|----------|------|-------------|-------------|-------|
| `renameStatus[MaxThreads]` | 4 | 3 | 12 | Per-thread status (6 states) |
| `insts[tid]` queue | 4 × 8 | 32+ | ~1 K | Per-thread input queue, ~8 entries typical |
| `skidBuffer[tid]` | 4 | 32+ | ~1 K | Per-thread skid, `skidBufferMax` entries |
| `serializeInst[tid]` | 4 | ~64 | 256 | Per-thread held instruction pointer |
| `freeingInProgress[tid]` | 4 × ~512 | 9 | 18 K | FIP FIFO, `ROBSize × 2` depth |
| `freeEntries[tid]` | 4 × 4 (ROB/IQ/LQ/SQ) | ~10 | 160 | Cached free counts (eliminated with combinational readback) |
| `emptyROB[tid]`, `stalls[tid]`, `resumeSerialize[tid]`, `resumeUnblocking[tid]` | 4 × 4 | 1 | 16 | Per-thread flags |
| **Total Rename-internal** | — | — | **~20 K** | ≈ 2.5 KB |
| ROB squash walk speculative buffer | 1 (shared) | 256 × 27 | ~7 K | Walk-abort rollback (`SquashWidth × MaxDestRegs` entries) |
| RenameMap (per-class) | 7 × 64 | 9 | 4 K | Main map (renameable classes only) |
| RenameMap checkpoint SRAM | 8 × 7 × 64 | 9 | 32 K | Per checkpoint |
| FreeList per-class FIFO | 7 × 256 | 9 | 16 K | Allocation pool (renameable classes) |
| FreeList checkpoint | 8 × 7 | 27 | 1.5 K | Per-checkpoint head/tail/count |
| Bypass write buffer (per class) | 7 × (8 × 2) | 18 | 2 K | `MaxWidth × MaxDestRegs` entries × `{archReg(9) + newPhysReg(9)}` per class. Total: 7 × 16 × 18 = 2,016 bits ≈ 252 bytes. Modest area but active every cycle. |

**Total memory across Rename + RenameMap + FreeList + Scoreboard (rough):** ~70–80 KB.

### 9.1.2 Combinational Logic Resources

| Logic Block | Estimated Gate Count | Notes |
|-------------|---------------------|-------|
| `checkSignalsAndUpdate` priority chain | 200–400 | 7-way if/else-if per thread × MaxThreads |
| `renameSrcRegs` chain (per src reg) | 200–400 | `flatten → lookup → scoreboard → ready flag` |
| `renameDestRegs` chain (per dest reg) | 300–500 | `flatten → rename → unset` |
| `canRenamePreCheck` pre-scan | 100–200 | NOR reduction of `fl_alloc_empty[]` |
| `handleMiscRegWaW` | 50–100 | Per-dest misc check |
| Bypass write buffer CAM (HW deviation) | N × `MaxWidth × MaxDestRegs` × 100 | N per-class partitions |
| Scoreboard unset/query bypass | 100–200 | Same-cycle visibility for intra-bundle deps |
| **Total Rename-internal combinational** | **~5,000–7,000** | Dominated by per-instruction logic |

> **Scoreboard read port quantification:** With `MaxWidth = 8` and
> `MaxSrcRegs = 4`, the Scoreboard requires `8 × 4 = 32` read ports for
> source readiness queries per register class — exceeding typical SRAM port
> counts (4–8 ports). However, with class-based banking (7 renameable classes),
> the effective per-class port count is significantly lower. A typical
> instruction mix has ~2.5 source registers distributed across 1–2 register
> classes (e.g., integer ALU uses 2 integer sources; FP multiply uses 2 FP
> sources). This yields ~8–12 effective read ports per class per cycle — within
> multi-port SRAM limits. The `MaxWidth × MaxSrcRegs` vectorization is the
> worst-case upper bound; actual per-class port usage is determined by the
> instruction mix at runtime. A hardware implementation may further reduce
> port count by time-multiplexing Scoreboard queries across half-cycles or
> using a register caching structure for frequently accessed readiness bits.
>
> **Scoreboard write port quantification:** With `MaxWidth = 8` and
> `MaxDestRegs = 2`, the Scoreboard requires `8 × 2 = 16` write ports for
> unset operations per register class (marking newly allocated physical
> registers as not-ready). Combined with the 32 read ports for queries, the
> total port count is 48 per class — exceeding even aggressive multi-port SRAM
> limits. The same banking and time-multiplexing strategies that reduce read
> port pressure apply to write ports: per-class banking reduces effective
> per-class write ports to ~4–8 (2 destinations per instruction, ~2–4
> instructions per class per cycle), and the unset operations can be
> time-multiplexed into the second half-cycle (after the rename loop completes
> in the first half). A hardware implementation should apply the same port
> reduction strategy to both read and write ports.

### 9.1.3 Critical Path Estimates

For a 32 nm / 7 nm process at 2 GHz target:

| Path | Estimated Delay | Notes |
|------|-----------------|-------|
| `arch_reg → rmap lookup → scoreboard → ready` | ~600–800 ps | Dominant path; must fit in half-cycle if combinational |
| `rmap_rename → fl_alloc → rmap_write` | ~400–600 ps | Allocation + write |
| ROB insert (with half-cycle boundary) | ~300–500 ps | First half-cycle |
| Bypass CAM (per source) | ~200–400 ps | If intra-bundle dep is on critical path |

> **Pipeline depth recommendation:** For ≥2 GHz operation, the rename loop
> critical path likely requires **two-cycle pipelining** of the
> source-lookup + scoreboard-query chain. The first cycle does RenameMap
> lookup; the second cycle does Scoreboard query and forwards to
> `ri_inst_src_ready`. The bypass write buffer mitigates intra-bundle
> dependencies.

### 9.1.4 Bandwidth Requirements

| Bus | Width | Frequency | Notes |
|-----|-------|-----------|-------|
| `decode_to_rename` | `MaxWidth × DynInstWidth` | 1× clk | 8 × ~256 bits = 2 Kb/cycle |
| `rename_to_iew` | `MaxWidth × DynInstWidth` | 1× clk | Same as above |
| `rob_insert_inst` | `InsertWidth × DynInstWidth` | 1× clk | Includes `robii_prev_phys_reg` |
| `rob_squash_walk_*` | `SquashWidth × ~100 bits` | 1× clk | 8 × ~100 bits = 800 b/cycle |
| Backward bus (bc_*) | MaxThreads × signal widths | 1× clk | Sub-Kb/cycle |
| `rmap_*` per port | `MaxWidth × MaxSrcRegs` × 9 bits | 1× clk | 32 × 9 = 288 bits/port |
| `fl_alloc_*` | `MaxWidth × MaxDestRegs` × 9 bits | 1× clk | 16 × 9 = 144 bits |

### 9.1.5 Squash Recovery Latency

| Recovery Mode | Latency | Stall Impact |
|---------------|---------|--------------|
| Full ROB walk | `ceil(ROBSize / SquashWidth)` cycles | Rename fully stalled |
| Checkpoint restore + gap walk | `ceil(NumRegClasses_renameable × NumArchRegs / CkptRestoreWidth) + ceil(SquashCheckpointInterval / SquashWidth)` cycles | Rename fully stalled during restore; partial stall during gap walk |
| Checkpoint save | `ceil(NumRegClasses_renameable × NumArchRegs / CkptSaveWidth)` cycles | Background — Rename not stalled |

With `ROBSize=256`, `SquashWidth=8`: full walk = 32 cycles. With checkpoint
interval 32, restore width 16, gap walk 4 cycles: total ~32 cycles.
**Checkpoint-based recovery is recommended for ROBs larger than 64 entries**
(see Section 2.11 impact statement).

### 9.1.6 Recommended Configuration

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| `MaxWidth` | 4 | Single-cycle feasibility for source-lookup + scoreboard-query critical path at 2 GHz; can be widened to 6–8 with two-cycle pipelining |
| `MaxSrcRegs` | 4 | Covers RISC-V/RV64 + ARM + most x86 instructions |
| `MaxDestRegs` | 2 | Covers integer + FP; rare instructions with 3+ dests are serialized |
| `SquashWidth` | 8 | Walk bandwidth = `MaxWidth` × 2 for two-pass recovery |
| `ROBSize` | 256 | Standard high-performance O3 |
| `IQSize` | 64–128 | Per-thread |
| `LQSize` / `SQSize` | 32–64 | Per-thread |
| `NumPhysRegs` per class | 128–192 | Renameable classes; 2–3× arch reg count |
| `SquashCheckpointInterval` | 32 | Gap-walk latency = 4 cycles at `SquashWidth=8` |
| `NumCheckpoints` | 8 | `256 / 32` |

---

## 10. Review Issue Resolutions

This section documents the review issues raised against this spec, their
validation against the C++ O3 source code, and the changes made.

### 10.1 CRITICAL RENAME-C1: History Buffer Elimination Impact on Commit-Time Reclamation

**Issue:** Spec eliminates gem5's `historyBuffer` and stores rename history in
ROB entries. But ROB entry format is not defined in any spec. Commit-time
reclamation requires `prevPhysReg` and `newPhysReg` fields. Must define ROB
entry format or cross-reference ROB spec.

**Validation against C++:** Partially valid. The ROB entry format IS defined
in this spec (Section 3.8) and the parent spec (Section 3.4.16), including
`robii_prev_phys_reg` and `robii_phys_dest_reg`. However, the explicit
mapping from `RenameHistory` fields (`archReg`, `newPhysReg`, `prevPhysReg`,
`instSeqNum` at [rename.hh:301-320](file:///home/cp/gem5/src/cpu/o3/rename.hh#L301-L320))
to ROB entry fields was missing, and the commit-time reclamation flow that
replaces `removeFromHistory()` ([rename.cc:991-1043](file:///home/cp/gem5/src/cpu/o3/rename.cc#L991-L1043))
was not explicitly described.

**Changes made:**
- Added **ROB entry fields required for history buffer elimination** table in
  Section 2.5, mapping each `RenameHistory` field to its ROB entry counterpart
  with purpose descriptions.
- Added **Commit-time reclamation flow** description in Section 2.5, explaining
  how Commit reads ROB entries and drives `cmt_fl_free_req_*` to replace
  `removeFromHistory()`.
- Updated Section 7.1 Impact statement to cross-reference Section 2.5 for the
  complete field mapping and reclamation flow.
- Updated Section 7.2 Impact statement with the same cross-reference.

### 10.2 SIGNIFICANT RENAME-S1: instsInProgress Elimination Under-Justified

**Issue:** These counters track instructions in the pipeline latency gap between
Rename dispatch and ROB/IQ/LSQ occupancy reflection. Even with combinational
readback, a gap exists unless readback includes same-cycle writes (bypass path).
Must prove bypass makes counters unnecessary or retain them.

**Validation against C++:** Valid. In gem5, `calcFreeROBEntries()` at
[rename.cc:1206-1213](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1206-L1213)
uses the formula `freeEntries - (instsInProgress - dispatched)`. The gap exists
because the TimeBuffer introduces 1-cycle latency. In hardware, combinational
readback alone is insufficient — it must include a **write-bypass path** that
reflects same-cycle writes (Rename's ROB insertions, IQ dispatches) in the
occupancy count returned to Rename in the same cycle. Without this bypass,
Rename inserts N instructions in cycle C but the readback doesn't reflect them,
requiring the shadow counter.

**Changes made:**
- Added **Write-bypass requirement** subsection in Section 2.6.5, explaining
  why combinational readback alone is insufficient and specifying the bypass
  implementation for ROB, IQ, and LQ/SQ.
- Updated Section 7.5 prerequisite from "Combinational occupancy readback" to
  "Combinational occupancy readback **with write-bypass**", with a critical
  prerequisite note.

### 10.3 SIGNIFICANT RENAME-S2: Intra-Bundle Dependency Handling Not Specified

**Issue:** How are intra-bundle dependencies (instruction I+1's source depends
on instruction I's destination) handled? RenameMap bypass write buffer partially
addresses this but full data flow must be analyzed.

**Validation against C++:** Valid. In gem5, instructions are processed
sequentially in the rename loop
([rename.cc:625-770](file:///home/cp/gem5/src/cpu/o3/rename.cc#L625-L770)).
`renameDestRegs()` calls `map->rename()` which updates the rename map in-place
([rename.cc:1135](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1135)), so
instruction I+1's `renameSrcRegs()` automatically sees I's updated mapping.
In hardware, this requires a RenameMap bypass write buffer.

**Changes made:**
- Added new Section 2.10 **Intra-Bundle Dependency Handling** with:
  - gem5 approach explanation (sequential processing with in-place map updates)
  - Hardware implementation requirement (RenameMap bypass write buffer)
  - Bypass write buffer structure with pseudocode
  - Bypass hit priority rule (most recent entry wins)
  - Impact on Scoreboard queries (same-cycle unset must be visible)
  - Impact on FreeList allocation (width matching requirement)
- Renumbered subsequent sections (2.10→2.11 through 2.17→2.18)

### 10.4 SIGNIFICANT RENAME-S3: bc_serialize_after_active Signal Routing Inconsistency

**Issue:** Top-level spec groups this with Commit→Rename signals but signal is
produced by Commit and consumed by IQ. Should be listed under Commit→IEW/IQ
signals.

**Validation against C++:** Valid. In gem5, `serializeAfter()` at
[rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)
is a Rename-internal mechanism. The `bc_serialize_after_active` signal replaces
this mechanism but is a Commit→IQ signal. Its placement in the Rename section
of the backward bus is an organizational artifact.

**Changes made:**
- Expanded the note in Section 3.2.1 to explicitly state:
  - The signal should logically be listed under the IEW/IQ section
  - It is placed in the Rename section for historical organizational reasons
  - A hardware implementation should route this signal directly from Commit to
    IQ without passing through Rename

### 10.5 MINOR RENAME-M1: serializeOnNextInst Edge Case Elimination

**Issue:** `serializeOnNextInst` edge case from gem5 is documented but
`bc_serialize_after_active` deviation makes it irrelevant. Should explicitly
state this edge case is eliminated.

**Validation against C++:** Partially valid. The spec already documents the
elimination in Section 2.13 (state variable marked "gem5-only"), Section 2.18
(Known Edge Cases table), and Section 7.4 (comparison table). However, the
edge case description in Section 2.7.2 could be more explicit about the
complete elimination.

**Changes made:**
- Replaced the brief "HW deviation note" in Section 2.7.2 with an expanded
  **HW deviation note — `serializeOnNextInst` is entirely eliminated** that:
  - Explicitly states the flag and edge case are entirely eliminated
  - Lists the specific components removed (state variable, `serializeAfter()`
    function, pseudocode block)
  - Provides justification for why the signal-based approach is strictly more
    general

### 10.6 MINOR RENAME-M2: Rename→ROB Direct Insertion Interface Not Defined

**Issue:** Rename→ROB direct insertion interface referenced but not defined in
top-level spec's interface signal bundle section.

**Validation against C++:** Not valid. The interface IS defined in the
top-level spec Section 3.3.4 ("Rename ↔ ROB Interface (Insertion + Structural
Hazard Check)") with full signal definitions, and in this spec Section 3.7.
The parent spec Section 3.4.16 also defines the `rob_insert_inst` DynInst
field breakdown. No change needed.

**Changes made:** None.

### 10.7 MINOR RENAME-M3: readFreeEntries Conditional Update Diagram

**Issue:** `readFreeEntries` conditional update protocol gating mechanism could
be simplified with a diagram.

**Validation against C++:** Valid. The `readFreeEntries()` function at
[rename.cc:1307-1341](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1307-L1341)
implements conditional updates gated by `usedIQ`, `usedLSQ`, and `usedROB`
signals. A diagram makes the gating protocol clearer than text alone.

**Changes made:**
- Added **Conditional update protocol diagram** in Section 2.1 showing the
  gating logic for IQ, LSQ, and ROB free-entry updates.
- Added **Rationale** paragraph explaining why the gating exists and when it
  can be eliminated (with combinational readback).

### 10.8 Kimi: Rename Width vs FreeList Allocation Width Matching

**Issue:** Rename width vs FreeList allocation width matching should be explicit.

**Validation against C++:** Valid. The FreeList allocation is vectorized to
`MaxWidth × MaxDestRegs` slots (matching the rename width), but this matching
requirement is not explicitly stated. If the widths don't match, structural
hazards within the bundle could occur.

**Changes made:**
- Added **Width matching requirement** note in Section 3.4.1 stating that the
  FreeList allocation width must exactly match the RenameMap rename request
  width, and that `MaxWidth` constrains both the FreeList allocation port count
  and the RenameMap write port count.

### 10.9 MEDIUM RENAME-M4: resumeSerialize/resumeUnblocking Scalar vs. Per-Thread

**Issue:** The spec uses `resumeSerialize[tid]` and `resumeUnblocking[tid]`
per-thread indexing, but C++ uses scalar `bool`. Verify whether the per-thread
promotion is a deliberate improvement.

**Validation against C++:** Valid. In gem5, both variables are scalar `bool`:
- `resumeSerialize` at [rename.hh:457](file:///home/cp/gem5/src/cpu/o3/rename.hh#L457)
- `resumeUnblocking` at [rename.hh:461](file:///home/cp/gem5/src/cpu/o3/rename.hh#L461)

Neither is indexed by `tid`. The scalar approach creates an SMT correctness
hazard: in `squash()` at [rename.cc:373-423](file:///home/cp/gem5/src/cpu/o3/rename.cc#L373-L423),
if two threads are squashed in the same `tick()` iteration, the second thread's
squash overwrites the first thread's flag (e.g., thread 0 sets
`resumeSerialize = true` at line 392, then thread 1 sets `resumeSerialize = false`
at line 395, losing thread 0's serialization intent). The spec's per-thread
promotion is a deliberate correctness improvement.

**Changes made:** The spec already documented this deviation in Section 2.13
(per-thread state table with "HW deviation from gem5" notes) and Section 7.7
(full comparison table with SMT correctness analysis). No additional changes
needed — this review issue confirms the existing documentation is accurate and
complete.

### 10.10 MEDIUM RENAME-M5: bc_serialize_after_active Misplacement in Backward Bus

**Issue:** The `bc_serialize_after_active` signal is produced by Commit and
consumed by IQ, but the spec places it in the Rename section of the backward
bus. Verify the producer/consumer and move or annotate accordingly.

**Validation against C++:** Valid. In gem5, `serializeAfter()` at
[rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)
is a Rename-internal mechanism — Rename marks the next instruction as
`SerializeBefore`. The `bc_serialize_after_active` signal replaces this
mechanism but is a Commit→IQ signal: Commit asserts it when a `SerializeAfter`
instruction enters the ROB, and IQ consumes it to gate scheduling of younger
instructions. Rename does not produce or consume this signal. Its placement in
the Rename section of the backward bus is an organizational artifact from the
signal replacing a Rename-internal mechanism.

**Changes made:**
- Replaced the "Note on `bc_serialize_after_active`" in Section 3.2.1 with a
  more prominent "⚠ MISPLACED SIGNAL" indicator.
- Changed "should route" to "**must** route" for the hardware routing
  requirement.
- Added explicit C++ source reference (`serializeAfter()` at rename.cc:1454-1465)
  explaining the historical reason for the misplacement.
- Added cross-reference to this review issue resolution (Section 10.10).
- **Follow-up change:** Moved `bc_serialize_after_active` from the "From IEW"
  section (3.2.1) into its own subsection "3.2.1b Cross-Referenced Signal
  (Commit → IQ, Not Consumed by Rename)", eliminating the MISPLACED SIGNAL
  warning. The signal definition is now in a semantically correct location
  that makes clear it is not consumed by Rename.

### 10.11 MEDIUM RENAME-M6: Backward Bus Combinational Timing Prerequisite Qualification

**Issue:** The "Combinational" timing classification for backward bus signals
depends on same-cycle occupancy readback (which eliminates instsInProgress
shadow counters). This prerequisite must be explicitly qualified.

**Validation against C++:** Valid. In gem5, `instsInProgress[tid]` is a shadow
counter used in `calcFreeROBEntries()` at
[rename.cc:1206-1213](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1206-L1213)
and `calcFreeIQEntries()` at
[rename.cc:1217-1224](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1217-L1224),
with the formula `freeEntries - (instsInProgress - dispatched)`. This counter
exists because the TimeBuffer introduces 1-cycle latency between Rename's
dispatch and the occupancy count becoming visible. Combinational readback alone
is insufficient — it must include a write-bypass path (Section 2.6.5) that
reflects same-cycle writes in the occupancy count returned to Rename. Without
this bypass, the signals would be Registered (1-cycle delayed) and the shadow
counters would be required.

**Changes made:** The spec already documented this prerequisite with the
"† Combinational occupancy prerequisite" footnote in Section 4.2 (Signal
Timing Classification table), which explicitly states that the Combinational
classification and shadow counter elimination are coupled: "one cannot be
adopted without the other." The write-bypass requirement is also documented in
Section 2.6.5 and Section 7.5. No additional changes needed — this review
issue confirms the existing qualification is accurate and complete.

### 10.12 MEDIUM RENAME-M7: ROB Insert RAW Hazard Resolution Approach Not Mandated

**Issue:** When Rename inserts and Commit reads the ROB head in the same cycle,
a RAW hazard arises (specific to this spec's deviation where Rename inserts
into the ROB, unlike gem5 where Commit owns insertion). The spec should mandate
a resolution approach.

**Validation against C++:** Valid. In gem5, Commit inserts into the ROB
(`commit.cc:1314`, `rob->insertInst()`), so no RAW hazard exists between
Rename and Commit for ROB access. This spec's deviation (Section 7.1) moves
insertion to Rename, creating a new RAW hazard that gem5 does not have. The
previous spec text mentioned the hazard as a possibility but did not mandate
a resolution approach.

**Changes made:**
- Replaced the "Timing note" in Section 3.7.1 with a "RAW hazard resolution
  (MANDATED)" block that:
  - Explains why the hazard exists (deviation from gem5's Commit-owned insertion)
  - Mandates two resolution approaches: half-cycle boundary (recommended) and
    registered insertion (alternative)
  - Specifies the implications of each approach (zero latency vs. one cycle
    additional latency)
  - Requires the chosen approach to be documented in implementation design notes
  - Notes that registered insertion requires instsInProgress or write-bypass
    to account for the delay
- Updated Section 4.3 critical path 2 to cross-reference the mandated
  resolution in Section 3.7.1 instead of merely suggesting options.

### 10.13 MEDIUM RENAME-M8: freeingInProgress Buffer Ownership Model Deviation

**Issue:** The `freeingInProgress` buffer ownership model (Rename populates,
Commit drains) should be explicitly documented as a deviation from gem5 where
Rename owns both operations.

**Validation against C++:** Valid. In gem5, Rename owns both population and
drain:
- Population: `doSquash()` at [rename.cc:966](file:///home/cp/gem5/src/cpu/o3/rename.cc#L966)
  — `freeingInProgress[tid].push_back(hb_it->newPhysReg)`
- Drain: `checkSignalsAndUpdate()` at
  [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377)
  — Rename iterates the buffer and calls `freeList->addReg()` for each entry
  when `!fromCommit->commitInfo[tid].robSquashing`

This spec moves drain ownership to Commit, which is a deliberate design choice
to consolidate all FreeList reclamation in a single block and avoid a circular
dependency where Rename both populates and drains the buffer.

**Changes made:**
- Replaced the brief "Deviation from gem5" note in Section 2.12 with an
  explicit "Deviation from gem5 (explicit)" block that:
  - Specifies both C++ source locations (population at rename.cc:966, drain at
    rename.cc:1366-1377)
  - Quotes the actual C++ operations (`push_back`, `addReg`, `clear`)
  - Explains the rationale for the deviation (consolidate FreeList reclamation,
    avoid circular dependency)
  - Notes functional equivalence (registers freed after squash confirmed in both)
  - Cross-references Section 7.3 (comparison table) and this resolution
- Section 7.3 already contained a full comparison table; no changes needed there.

### 10.14 CRITICAL GLM-C1: FreeList Checkpoint Correctness — Head Pointer Only Is Insufficient

**Issue:** The RenameMap checkpoint mechanism saves only the FreeList head
pointer per register class. Since the FreeList is a FIFO (`std::queue<PhysRegIdPtr>`
in gem5 — see `free_list.hh:L76`), restoring only the head pointer is
insufficient for correct recovery. A checkpoint must capture the full FIFO
state: head pointer, tail pointer, and count.

**Validation against C++:** Valid. The gem5 `SimpleFreeList` at
[free_list.hh:71-108](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L71-L108)
uses `std::queue<PhysRegIdPtr>` which is a FIFO adapter over `std::deque`.
The queue's state is defined by its front (head), back (tail), and size
(count). Saving only the head pointer loses the tail position and occupancy
information, making it impossible to correctly determine which registers were
allocated after the checkpoint point. gem5 itself does not implement
checkpoint-based recovery (it uses the history buffer walk), so this issue
only affects hardware implementations that adopt the checkpoint optimization.

**Changes made:** The spec already documented this issue in Section 2.11
under the "FreeList checkpoint correctness (cross-block issue)" note, which
identifies the problem, proposes two solutions (head/tail/count snapshot and
undo log), and flags the current "head pointer only" design as a correctness
bug. No additional changes needed — this review issue confirms the existing
documentation is accurate and complete.

### 10.15 CRITICAL GLM-S3: ROB Walk Direction for setEntry Correctness

**Issue:** The spec stated the ROB squash walk proceeds "from the squash point
toward the tail (younger entries)." This direction is incorrect for `setEntry`
correctness when the same architectural register was renamed multiple times in
the squashed region. A concrete example was also requested.

**Validation against C++:** Valid — the spec's walk direction was wrong. In
gem5, `doSquash()` at [rename.cc:934-988](file:///home/cp/gem5/src/cpu/o3/rename.cc#L934-L988)
iterates the `historyBuffer` from `begin()` (newest entry, pushed via
`push_front` at [rename.cc:1153](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1153))
toward `end()` (oldest). This corresponds to walking from the ROB tail
(youngest) toward the squash point (oldest squashed). The walk direction is
critical: when the same arch register was renamed multiple times, the last
`setEntry` call must come from the oldest squashed entry (which carries the
pre-squash `prev_phys_reg`). Walking from tail → squash point ensures this;
walking from squash point → tail would leave an intermediate (incorrect)
mapping.

**Changes made:**
- Fixed walk direction in Section 2.11 from "squash point toward the tail" to
  "tail toward the squash point (from younger to older entries)" with C++
  source references.
- Added concrete example in Section 2.11 showing a 3-entry walk (R5 renamed
  to P20, P30, P40) demonstrating that tail→squash-point produces R5→P10
  (correct) while the opposite direction would produce R5→P30 (incorrect).
- Fixed walk direction in Section 3.7.5 (Squash Walk Handshake Protocol)
  completion condition.
- Fixed walk direction in Section 7.2 (History Buffer Removal comparison
  table).
- Fixed walk direction in Section 8.4 (doSquash pseudocode).
- Fixed timing constraint note in Section 3.7.5 — the recovery walk and
  invalidation walk proceed in the **same direction** (both youngest→oldest),
  not opposite directions as previously stated.

### 10.16 SIGNIFICANT GLM-S1 / DS3: SerializeStall Exit Condition Not Updated for HW Deviation

**Issue:** The state machine table (Section 5.2) and transition description
(Section 5.3.5) show the SerializeStall exit condition as
`bc_rob_empty[tid] && instsInProgress[tid] == 0`, but Section 7.5 states
that when `instsInProgress` is eliminated, the condition simplifies to
`bc_rob_empty[tid]` alone. The state machine table was not updated to reflect
this HW deviation.

**Validation against C++:** Valid. In gem5, the SerializeStall persistence
condition at [rename.cc:1295-1296](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1295-L1296)
is `!emptyROB[tid] || instsInProgress[tid]`, requiring both conditions to be
satisfied for exit. When `instsInProgress` is eliminated (Section 7.5), the
`instsInProgress[tid] == 0` conjunct becomes unnecessary because
combinational readback with write-bypass ensures `bc_rob_empty` already
accounts for same-cycle insertions.

**Changes made:**
- Updated Section 5.2 (State Descriptions table) SerializeStall exit condition
  to note the HW deviation: "When `instsInProgress` is eliminated (Section
  7.5), the exit condition simplifies to `bc_rob_empty[tid]` alone."
- Added HW deviation note to Section 5.3.5 (SerializeStall → Unblocking)
  explaining why the `instsInProgress[tid] == 0` conjunct is unnecessary
  with combinational readback.

### 10.17 SIGNIFICANT GLM-S2: freeingInProgress Drain Trigger Semantics — bc_rename_rob_squashing vs squash_in_progress

**Issue:** The relationship between `bc_rename_rob_squashing` (backward bus
signal consumed by Rename) and Commit's internal `squash_in_progress[tid]`
flag (used to trigger `freeingInProgress` drain) is underspecified. It is
unclear whether these are the same signal, how they relate, and why Rename
consumes one but not the other for drain purposes.

**Validation against C++:** Valid. In gem5, `robSquashing` at
[comm.hh:208](file:///home/cp/gem5/src/cpu/o3/comm.hh#L208) is a single
signal used by both Rename (for drain at [rename.cc:1366](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366))
and IEW (for gating at [iew.cc:706](file:///home/cp/gem5/src/cpu/o3/iew.cc#L706)).
Commit sets it to true when initiating a squash
([commit.cc:529](file:///home/cp/gem5/src/cpu/o3/commit.cc#L529)) and
keeps it true while `commitStatus[tid] == ROBSquashing`
([commit.cc:623](file:///home/cp/gem5/src/cpu/o3/commit.cc#L623)). This
spec splits the single gem5 signal into two: the backward bus signal
(`bc_rename_rob_squashing`) for inter-stage communication, and the
Commit-internal flag (`squash_in_progress`) for drain timing. Both track the
same underlying ROB squash state but serve different consumers.

**Changes made:**
- Added comparison table in Section 2.12 clarifying the relationship between
  `bc_rename_rob_squashing` and `squash_in_progress`, covering location,
  consumer, source, lifetime, and gem5 equivalent for each.
- Added explanation of why the split exists (eliminates circular dependency
  where Rename both populates and drains the buffer).

### 10.18 MINOR GLM-L3: emptyROB vs rob_is_empty Naming Confusion

**Issue:** The spec uses `emptyROB[tid]` (Rename-internal cache),
`bc_rob_empty` (backward bus signal), and `rob_is_empty` (direct ROB
interface signal) to refer to the same ROB-empty condition through different
paths. The relationship between these names is unclear.

**Validation against C++:** Valid. In gem5, `emptyROB[tid]` is set from
`fromCommit->commitInfo[tid].emptyROB` at
[rename.cc:1320](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1320), gated
by `usedROB`. The direct ROB interface signal (`rob_is_empty`) is a spec
addition for combinational readback. The backward bus signal (`bc_rob_empty`)
corresponds to gem5's `CommitComm.emptyROB`. All three convey the same
information but through different paths.

**Changes made:**
- Replaced the brief "simple structural check — not bc_rob_empty" description
  of `rob_is_empty` in Section 3.7.2 with a detailed naming clarification
  table comparing `rob_is_empty`, `bc_rob_empty`, and `emptyROB[tid]`.
- Added explanation of when each variant is used and how they relate
  (with/without combinational readback).

### 10.19 MINOR DS1: Checkpoint Save Bypass Buffer Interaction

**Issue:** The spec describes the RenameMap bypass write buffer (Section 2.10)
for intra-bundle dependency handling but does not address how checkpoint save
interacts with the bypass buffer. If the bypass buffer contains uncommitted
writes when a checkpoint is saved, the checkpoint would be incomplete.

**Validation against C++:** Valid. gem5 does not implement checkpoint-based
recovery, so this interaction does not arise in the C++ code. However, for
hardware implementations using checkpoints, the bypass buffer must be empty
(or flushed) before a checkpoint is saved. In practice, checkpoints are saved
at pipeline boundaries where no rename is in progress, so the bypass buffer
is naturally empty.

**Changes made:**
- Added "Impact on checkpoint save" subsection in Section 2.10 explaining
  that the bypass buffer must be empty before checkpoint save, and specifying
  the practical conditions under which this holds (pipeline boundaries) and
  the implementation requirement (flush before save if needed).

### 10.20 MINOR GLM-L1: Prose-Pseudocode Redundancy

**Issue:** Some sections describe the same functionality in both prose
(Sections 2.x) and pseudocode (Sections 8.x), creating redundancy.

**Validation against C++:** Valid as a style observation. The redundancy is
intentional: the prose provides rationale and edge cases while the pseudocode
provides the operational procedure. This dual presentation matches the spec
guidelines (guideline 1: document detailed functionality; guideline 2: document
interaction with interfaces). Removing either would reduce clarity.

**Changes made:**
- Added "Design note on prose-pseudocode duality" at the top of Section 8
  explaining the intentional redundancy and specifying precedence rules
  (pseudocode for implementation, prose for semantics).

### 10.21 MINOR GLM-L2: ri_size Redundancy

**Issue:** `ri_size` in the `rename_to_iew` interface is derivable from
`ri_valid[MaxWidth]` by counting asserted bits, making it redundant.

**Validation against C++:** Valid. In gem5, `RenameStruct.size` is the
authoritative count, and there are no per-instruction valid signals. This
spec adds `ri_valid[]` as a HW deviation, making `ri_size` derivable.

**Changes made:** The spec already documented this redundancy in Section 3.1.2
with a "Redundancy note" explaining that `ri_size` is derivable from
`ri_valid[]` and that a hardware implementation may omit either. No additional
changes needed.

### 10.22 MINOR Kimi: Checkpoint Interface Timing and Signal Timing Explicitness

**Issue:** Checkpoint interface timing could use more explicit diagrams. Signal
timing descriptions could be more explicit.

**Validation against C++:** Valid. The spec described checkpoint cycle counts
but did not provide timing diagrams showing the relationship between rename
stall, checkpoint save/restore, and gap walk phases.

**Changes made:**
- Added checkpoint save/restore timing diagram in Section 2.11 showing the
  cycle-by-cycle relationship between Rename stall, checkpoint save (background),
  checkpoint restore, and gap walk phases.
- Added register lifecycle summary (Section 2.19) showing the complete flow
  from allocation through in-flight to commit/squash reclamation, clarifying
  the memory management integration across FreeList, RenameMap, Scoreboard,
  ROB, and Commit.

### 10.23 SIGNIFICANT GLM-S4: rmap_ckpt_* Checkpoint Signals Missing from Rename Block Spec Interface Tables

**Issue:** The `rmap_ckpt_*` checkpoint save/restore signals are defined in the
RenameMap block spec (Section 3.1.1/3.1.2) and the top-level spec (Section
3.3.22b), but the Rename block spec's Section 3.3.1/3.3.2 interface tables do
not include them. Since Rename is the producer of checkpoint save/restore
requests (it asserts `rmap_ckpt_save_valid` and `rmap_ckpt_restore_valid`),
these signals must be listed in the Rename block spec's interface tables for
completeness.

**Validation against C++:** Valid. gem5 does not implement checkpoint-based
recovery (it uses the `historyBuffer` walk), so there are no C++ equivalents
for these signals. However, the RenameMap block spec defines a complete
checkpoint interface (`rmap_ckpt_save_valid`, `rmap_ckpt_id`,
`rmap_ckpt_restore_valid`, `rmap_ckpt_restore_id`, `rmap_ckpt_save_done`,
`rmap_ckpt_restore_done`), and the FreeList block spec defines corresponding
`fl_ckpt_*` signals. The Rename block must drive these signals during squash
recovery and at checkpoint trigger points. Their absence from the Rename block
spec's interface tables was an oversight.

**Changes made:**
- Added `rmap_ckpt_save_valid`, `rmap_ckpt_id`, `rmap_ckpt_restore_valid`,
  `rmap_ckpt_restore_id` to Section 3.3.1 (Rename → RenameMap request signals).
- Added `rmap_ckpt_save_done`, `rmap_ckpt_restore_done` to Section 3.3.2
  (RenameMap → Rename response signals).
- Added checkpoint save/restore operations to the gem5 function call mapping
  in Section 3.3.2 with "No gem5 equivalent" annotations and cross-references
  to the RenameMap block spec.

### 10.24 SIGNIFICANT MM-S1: Per-Branch Checkpoint Save Logic Not Elaborated

**Issue:** The spec mentions checkpoint save timing in Section 2.11 but does
not describe when checkpoints are triggered (at every branch? at specific
intervals?), the checkpoint allocation/management policy, or how the save
interacts with the rename loop. This information is essential for hardware
implementation.

**Validation against C++:** Valid. gem5 does not implement checkpoint-based
recovery, so there are no C++ trigger conditions to reference. The checkpoint
mechanism is a hardware optimization defined by this spec. The trigger
conditions and allocation policy must be specified for the hardware
implementation to be complete.

**Changes made:**
- Added "Checkpoint save trigger conditions" note in Section 2.11 describing
  three trigger conditions: (1) at every branch instruction, (2) at
  `SquashCheckpointInterval` boundaries, (3) at serialization points.
- Added "Checkpoint slot allocation policy" describing the circular buffer
  management and typical slot count.
- Added "Interaction with the rename loop" explaining that save is a
  background operation and the back-pressure mechanism when a second save
  is needed before the first completes.
- Added "Checkpoint restore interaction with squash" describing the
  checkpoint selection logic and the gap walk after restore.

### 10.25 MEDIUM DS1: Bypass Buffer CAM Critical Path Not Analyzed

**Issue:** The bypass write buffer (Section 2.10) requires a CAM lookup for
each source register query. With `MaxWidth × MaxDestRegs` entries (16 for
8-wide with 2 dest regs), this CAM is on the critical path of the rename
loop. The spec should analyze this critical path and propose mitigation
approaches for wide designs.

**Validation against C++:** Valid. In gem5, instructions are processed
sequentially in the rename loop
([rename.cc:625-770](file:///home/cp/gem5/src/cpu/o3/rename.cc#L625-L770)),
so there is no CAM — each instruction's `renameDestRegs()` updates the map
in-place, and the next instruction's `renameSrcRegs()` reads the updated
value. The CAM is a hardware-specific concern arising from the SRAM-based
RenameMap implementation. For wide rename designs, the CAM depth grows
linearly with `MaxWidth × MaxDestRegs`, making it a potential timing
bottleneck.

**Changes made:**
- Added "Bypass write buffer critical path analysis" subsection in Section
  2.10 quantifying the CAM size (16 entries for 8-wide) and identifying it
  as a critical path concern.
- Added four mitigation approaches: (1) per-class CAM partitioning, (2)
  priority encoding optimization, (3) age-ordered buffer, (4) reduced
  rename width for critical-path stages.

### 10.26 MEDIUM GLM-S5: NumRegClasses vs. NumRegClasses_renameable in Signal Definitions

**Issue:** The `fl_alloc_empty[NumRegClasses]` and
`rmap_free_entries[NumRegClasses]` signal definitions use `NumRegClasses` (8,
including MiscRegClass), but MiscRegClass does not have a FreeList. The
distinction between `NumRegClasses` and `NumRegClasses_renameable` (7) should
be clarified, especially for checkpoint SRAM sizing.

**Validation against C++:** Valid. In gem5, `RegClassType` has 8 values
including MiscRegClass. The `canRename()` check at
`rename_map.cc:120-129` iterates over all register classes, but MiscRegClass
is handled as an identity mapping — `UnifiedRenameMap::rename()` for misc
regs returns `{physReg, physReg}` without FreeList allocation
(rename_map.cc:96-98). The `fl_alloc_empty[MiscRegClass]` flag is therefore
always deasserted (misc regs never consume FreeList entries). The signal
definition using `NumRegClasses` is not incorrect — it simply includes a
slot that is always non-empty — but the distinction should be documented for
hardware implementors who may optimize by using `NumRegClasses_renameable`.

**Changes made:**
- Added "NumRegClasses vs. NumRegClasses_renameable" note in Section 3.4.2
  explaining that `fl_alloc_empty[MiscRegClass]` is always deasserted, that
  hardware implementations may optionally use `NumRegClasses_renameable` (7),
  and that checkpoint SRAM sizing must use `NumRegClasses_renameable`.
- **Follow-up change:** Updated `rmap_free_entries` signal definitions in
  Sections 2.8 and 3.3.2 to use `NumRegClasses_renameable` (7) as the default
  width, matching the RenameMap block spec (Section 3.1.2). The ASCII diagram
  in Section 2.8 was also updated. The Section 3.4.2 note was revised to
  reflect that `rmap_free_entries` now defaults to `NumRegClasses_renameable`
  rather than treating it as an optional optimization.

### 10.27 MEDIUM MM-S2: cmt_fip_write_* and cmt_fl_free_req_* Cross-References Should Be Explicit

**Issue:** The `cmt_fip_write_*` and `cmt_fl_free_req_*` interfaces should be
cross-referenced with the FreeList spec and Commit spec with explicit signal
name mappings, not just section references.

**Validation against C++:** Valid. In gem5, `freeingInProgress` is managed
entirely within Rename (`rename.hh:367`, `rename.cc:966`, `rename.cc:1366-1377`).
This spec's deviation moves the drain to Commit, creating cross-block signal
interfaces that must be explicitly mapped. The existing cross-references
(Section 3.6 references "FreeList block spec Section 2.5") are insufficient
for hardware implementation — signal names must be mapped across specs.

**Changes made:**
- Added "Cross-reference — signal name mapping to FreeList and Commit specs"
  table in Section 3.6 mapping each `cmt_fip_write_*` signal to its
  counterpart in the FreeList block spec (`fl_fip_push_*`) and Commit block
  spec (`fip_drain_*`).
- Added explicit reference to the `cmt_fl_free_req_*` drain-side signals
  with cross-references to the FreeList and Commit block specs.

### 10.28 MEDIUM GLM-S6: clearStates Context-Switch Flushing Not Documented

**Issue:** The spec's Section 2.17 documents the per-thread `reset(tid)`
sequence but does not mention the `removeCommThreadInsts(tid, rename_struct)`
walk and the `timeBuffer` clearing that `clearStates` performs in C++
([rename.cc:247-282](file:///home/cp/gem5/src/cpu/o3/rename.cc#L247-L282)).
A hardware implementation that retains per-thread state in forward pipeline
registers across context switches may need equivalent flushing logic.

**Validation against C++:** Valid. `clearStates(tid)` at
[rename.cc:247-282](file:///home/cp/gem5/src/cpu/o3/rename.cc#L247-L282)
performs two additional steps beyond `resetStage()`:
1. Walks the `renameQueue`'s past and future entries, removing instructions
   for the switched-out thread via `removeCommThreadInsts(tid, rename_struct)`
   ([rename.cc:270-272](file:///home/cp/gem5/src/cpu/o3/rename.cc#L270-L272)).
2. Walks the `timeBuffer`'s past and future entries, zeroing per-thread
   fields ([rename.cc:274-281](file:///home/cp/gem5/src/cpu/o3/rename.cc#L274-L281)).
Both steps are necessary to prevent stale instructions and signals from the
switched-out thread from appearing in the pipeline after the context switch.

**Changes made:**
- Added "Context-switch flushing (`clearStates` equivalent)" subsection in
  Section 2.17 documenting the forward pipeline walk and time-buffer wire
  clearing steps.
- Added hardware implementation guidance: thread-tagged pipeline registers
  can use single-cycle bulk invalidation; non-tagged registers require a
  sequential walk.
- Updated reset timing note to account for multi-cycle context-switch flushing.

### 10.29 MEDIUM GLM-S7: block() Early-Return and blockThisCycle Accumulation Pattern

**Issue:** The spec does not explicitly document that `block(tid)` can be
called multiple times for the same thread per cycle with early-return semantics,
or that `blockThisCycle` accumulates blocking conditions within the rename loop.
This pattern is important for hardware implementations that need to translate
the software sequential-call pattern into combinational logic.

**Validation against C++:** Valid. `block()` at
[rename.cc:891-908](file:///home/cp/gem5/src/cpu/o3/rename.cc#L891-L908)
early-returns when the thread is already `Blocked` or `SerializeStall`.
`blockThisCycle` is set at multiple points in the rename loop
([rename.cc:577, 594, 691, 730, 783](file:///home/cp/gem5/src/cpu/o3/rename.cc#L577))
and evaluated once after the loop
([rename.cc:786-788](file:///home/cp/gem5/src/cpu/o3/rename.cc#L786-L788)).

**Changes made:**
- Added "`block()` early-return and `blockThisCycle` accumulation" note in
  Section 5.3.1 explaining the multiple-call pattern and the hardware
  implementation approach (single combinational OR-reduction latched on state
  transition).

### 10.30 MINOR GLM-L4: 0..numThreads vs *activeThreads Loop Iteration Inconsistency

**Issue:** The gem5 `tick()` function uses two different iteration sets:
`*activeThreads` for `checkSignalsAndUpdate`, `rename`, and the
`removeFromHistory` loop, and `0..numThreads` for the `instsInProgress`
decrement loop. This inconsistency is benign but should be documented with a
recommended convention for hardware implementations.

**Validation against C++:** Valid. The inconsistency is at
[rename.cc:439, 456, 468](file:///home/cp/gem5/src/cpu/o3/rename.cc#L439).
It is benign because inactive threads have zero in-flight counts.

**Changes made:**
- Added "Loop iteration convention" note in Section 2.1 recommending
  `*activeThreads` for all per-thread processing and `0..numThreads` only
  for reset/initialization.

### 10.31 MINOR GLM-L5: Per-Stage Active/Inactive Semantics

**Issue:** The spec mentions the stage-level `Active`/`Inactive` status but
does not clarify that the stage is `Active` only when any thread is
`Unblocking` — a thread in `Running` does not keep the stage `Active`. This
gem5-specific detail is important for hardware implementations that use the
stage status for clock gating.

**Validation against C++:** Valid. `updateStatus()` at
[rename.cc:847-878](file:///home/cp/gem5/src/cpu/o3/rename.cc#L847-L878)
sets `Active` iff any thread is `Unblocking`. `Running` threads signal
activity via `cpu->activityThisCycle()` (driven by `wroteToTimeBuffer`), not
via the stage status.

**Changes made:**
- Added "Per-stage `Active`/`Inactive` semantics" note in Section 5.2
  explaining that `Active` is driven only by `Unblocking` threads and that
  hardware should treat it as a coarse-grained clock-gating indicator.

### 10.32 MINOR MM-L1: NumRegClasses_renameable Missing from Design Parameters

**Issue:** The spec uses `NumRegClasses_renameable` in checkpoint timing
calculations (Section 2.11) and signal definitions (Section 3.4.2) but does
not list it as a design parameter in Section 6. This omission makes it
difficult for hardware implementors to discover the parameter and its
relationship to `NumRegClasses`.

**Validation against C++:** Valid. gem5 does not explicitly define
`NumRegClasses_renameable` — the distinction is implicit in the code
(MiscRegClass is handled as an identity mapping in `rename_map.cc:96-98`).
The hardware parameter is a useful explicit distinction.

**Changes made:**
- Added `NumRegClasses_renameable` to the design parameters table in
  Section 6 with description "Number of renameable register classes
  (excluding MiscRegClass, which uses identity mapping)" and typical value 7.

### 10.33 MEDIUM MM-S3: Hardware Resource Usage Guidance Missing

**Issue:** The spec does not provide hardware resource estimates (storage,
combinational logic, critical paths, bandwidth) or recommended configuration
values. This information is essential for hardware implementors to assess
feasibility and make design trade-offs.

**Validation against C++:** Valid. gem5 does not provide hardware resource
estimates — it is a functional simulator. The estimates are a hardware-specific
addition.

**Changes made:**
- Added Section 9.1 "Hardware Resource Usage Guidance" with subsections:
  - 9.1.1 Storage Resources — per-resource bit counts and totals
  - 9.1.2 Combinational Logic Resources — per-block gate count estimates
  - 9.1.3 Critical Path Estimates — per-path delay estimates with pipeline
    depth recommendation
  - 9.1.4 Bandwidth Requirements — per-bus width and frequency
  - 9.1.5 Squash Recovery Latency — per-mode latency table
  - 9.1.6 Recommended Configuration — per-parameter value and rationale

### 10.34 MEDIUM DS-C2 / GLM-C2: ROB Walk Abort Handshake Underspecified

**Issue:** The spec's Section 3.7.5 describes a speculative write buffer for
walk-abort rollback, but the interaction when a new squash arrives mid-walk
is underspecified. Does the ROB acknowledge the new squash mid-walk? How does
the speculative buffer discard interact with the new walk initiation?

**Validation against C++:** Valid. In gem5, `doSquash()` at
[rename.cc:934-988](file:///home/cp/gem5/src/cpu/o3/rename.cc#L934-L988)
walks the `historyBuffer` atomically within a single function call — there is
no possibility of a mid-walk abort in gem5 because the walk completes within
one `tick()` invocation. The abort scenario is unique to hardware
implementations where the walk spans multiple cycles and a new squash can
arrive mid-walk.

**Changes made:**
- Added "Abort handshake protocol" subsection in Section 3.7.5 describing
  the five-step sequence: (1) new squash detection, (2) walk termination,
  (3) speculative buffer discard, (4) new walk initiation, (5) `freeingInProgress`
  buffer handling.
- Specified that the `freeingInProgress` entries from the aborted walk are
  retained (they are correct because the new squash is a superset).
- Noted that the speculative buffer approach adds one cycle of latency for
  the discard + re-initiation, but avoids the higher latency of a corrective
  second walk.

### 10.35 MEDIUM DS-S1 / GLM-S1: Checkpoint Save Bandwidth Stall Risk Needs Default Policy

**Issue:** The spec identifies a potential stall scenario when branch density
exceeds checkpoint save bandwidth (28-cycle save vs. 14-cycle inter-branch
interval at 2 branches/cycle, 8-wide), but does not specify a default policy.
A hardware implementation must commit to one of these policies or face
unbounded stalls in branch-heavy code.

**Validation against C++:** Valid. gem5 does not implement checkpoint-based
recovery, so this issue does not arise in the C++ code. The checkpoint
mechanism is a hardware optimization defined by this spec, and the trigger
conditions and save bandwidth management must be specified for completeness.

**Changes made:**
- Added `CkptSaveSkipPolicy` design parameter in Section 6 with three values:
  `SaveAll`, `SkipUnconditional` (recommended default), `SkipLowConfidence`.
- Added `CkptSaveSkipPolicy` values documentation explaining each policy and
  its trade-offs.
- Updated the checkpoint save stall risk note in Section 2.11 to recommend
  `SkipUnconditional` as the default policy, with quantitative justification
  (~30–50% reduction in effective branch density).
- Updated the "Spec additions with no gem5 equivalent" note to include
  `CkptSaveSkipPolicy`.

### 10.36 LOW DS-S2 / GLM-S2: serializeOnNextInst Pseudocode Shows gem5 Path Only

**Issue:** The block spec pseudocode Section 8.3 includes the
`serializeOnNextInst` handling block with a `[gem5-only]` annotation, but
does not show the alternative `bc_serialize_after_active` path. Since the
spec's primary recommendation is the `bc_serialize_after_active` deviation,
the pseudocode should show the HW path as the default with the gem5 path as
a secondary option.

**Validation against C++:** Valid. In gem5, `serializeOnNextInst[tid]` is
checked at [rename.cc:614-621](file:///home/cp/gem5/src/cpu/o3/rename.cc#L614-L621)
and `serializeAfter()` at
[rename.cc:1454-1465](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1454-L1465)
sets the flag when the rename queue is empty. The `bc_serialize_after_active`
HW deviation eliminates this entirely — IQ gates younger instructions while
the signal is asserted, with no Rename-side state tracking needed.

**Changes made:**
- Added inline annotation in Section 8.3 pseudocode after the
  `serializeOnNextInst` block showing the HW deviation path: when
  `bc_serialize_after_active` is adopted, the entire block is omitted and
  Commit asserts the signal; IQ gates younger instructions with no per-cycle
  check or per-instruction state needed in Rename.

### 10.37 LOW DS-M1 / GLM-M1: instsInProgress Decrement Underflow Protection

**Issue:** The `instsInProgress` decrement loop in gem5 includes assertions
(`loadsInProgress >= 0`, etc.) at
[rename.cc:472-474](file:///home/cp/gem5/src/cpu/o3/rename.cc#L472-L474)
that a hardware implementation cannot perform. The spec should recommend
how to handle this in hardware.

**Validation against C++:** Valid. The assertions at
[rename.cc:472-474](file:///home/cp/gem5/src/cpu/o3/rename.cc#L472-L474)
enforce the invariant that the decrement never exceeds the increment. The
guarantee is structural: dispatch follows rename in the pipeline, so the
dispatch count can never exceed the rename count.

**Changes made:**
- Added "Hardware underflow protection" note in Section 2.15 recommending
  option (a): rely on the design guarantee that the decrement never exceeds
  the increment. Documented the structural reason (dispatch follows rename)
  and noted that if counters are eliminated via combinational readback
  (Section 2.6.5), the underflow concern is moot.

### 10.38 LOW DS-M2 / GLM-M2: Scoreboard Query Port Count Not Quantified

**Issue:** The spec notes that Rename needs `MaxWidth × MaxSrcRegs` read
ports for source readiness queries (Section 3.5.2). With `MaxWidth = 8,
MaxSrcRegs = 4`, this is 32 read ports per register class — exceeding typical
SRAM port counts. The spec mentions banking by register class as a mitigation
but does not quantify the effective per-class port reduction.

**Validation against C++:** Valid. In gem5, the Scoreboard is a simple
`std::vector<bool>` with direct indexing — no port constraints exist in
software. The port count concern is hardware-specific.

**Changes made:**
- Added "Scoreboard read port quantification" note in Section 9.1.2
  quantifying the effective per-class port count: with class-based banking
  and typical instruction mix (~2.5 sources across 1–2 classes), effective
  ports per class are ~8–12, within multi-port SRAM limits.

### 10.39 LOW DS-M3 / GLM-M3: ROB Insert Timing Classification Inconsistency

**Issue:** The block spec Section 3.7.1 mandates the half-cycle boundary as
the required default for RAW hazard resolution, but Section 4.2 lists the
ROB insert interface as "Combinational" (not "Half-cycle"). These two
descriptions are compatible (combinational within half-cycle, registered at
cycle boundary) but the timing classification table should note the
half-cycle boundary explicitly.

**Validation against C++:** Valid. In gem5, Commit inserts into the ROB
(`commit.cc:1314`), so no RAW hazard exists between Rename and Commit. The
half-cycle boundary is a hardware-specific requirement arising from this
spec's deviation (Section 7.1) where Rename inserts instead of Commit.

**Changes made:**
- Updated the ROB insert timing classification in Section 4.2 from
  "Combinational" to "Combinational (half-cycle boundary per Section 3.7.1)"
  with an expanded rationale note explaining the RAW hazard resolution.

### 10.40 LOW DS-M5 / GLM-M5: Drain Bandwidth Reserve Should Be Configurable

**Issue:** The spec recommends reserving 1 slot/cycle for `freeingInProgress`
drain, but this may be overly conservative for large ROBs (512+ entries)
where a full drain could take thousands of cycles. A configurable parameter
would allow implementations to tune the drain bandwidth.

**Validation against C++:** Valid. In gem5, `freeingInProgress` drain occurs
in `checkSignalsAndUpdate()` at
[rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377)
with no bandwidth limit — the entire buffer is drained in one cycle. Hardware
requires a fixed bandwidth, and the optimal value depends on the ROB size and
commit throughput.

**Changes made:**
- Added `FreeInProgressDrainWidth` design parameter in Section 6 with
  default value `max(1, MaxWidth × MaxDestRegs / 4)` and description of
  the trade-off between drain latency and FreeList port bandwidth.
- Updated the minimum drain bandwidth guarantee note in Section 2.12 to
  reference `FreeInProgressDrainWidth` instead of the hardcoded "1 slot/cycle"
  value.
- Updated the "Spec additions with no gem5 equivalent" note to include
  `FreeInProgressDrainWidth`.

### 10.41 HIGH DS-C1 / GLM-C1: FreeList Checkpoint Cross-Block Consistency Gap

**Issue:** The block spec Section 2.11 (FreeList checkpoint correctness note)
states "The RenameMap block spec (Section 2.9) and FreeList block spec must
be updated to reflect this requirement [head/tail/count snapshot vs.
head-only]." If the FreeList block spec still specifies head-pointer-only
checkpointing, this is a correctness bug for any implementation using
checkpoint-based squash recovery.

**Validation against C++:** Valid. The gem5 `SimpleFreeList` at
[free_list.hh:71-108](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L71-L108)
uses `std::queue<PhysRegIdPtr>` — a FIFO whose state is defined by head,
tail, and count. Saving only the head pointer loses the tail position and
occupancy information, making correct recovery impossible. gem5 itself does
not implement checkpoint-based recovery (it uses the history buffer walk),
so this issue only affects hardware implementations that adopt the checkpoint
optimization.

**Changes made:**
- Strengthened the cross-block note in Section 2.11 with a mandatory
  implementation requirement: "A hardware implementation must verify that
  the FreeList block spec specifies head/tail/count or undo-log based
  checkpointing before adopting checkpoint-based recovery. If the FreeList
  block spec still specifies head-pointer-only checkpointing, checkpoint-based
  recovery must not be used — fall back to full ROB walk instead."
- This change makes the safety requirement explicit and actionable, preventing
  a silent correctness bug if the dependent block spec has not been updated.

### 10.42 MINOR GLM-K1: Running → Idle Transition Not Shown in State Machine

**Issue:** The `Running → Idle` transition is implicit (when `renameInsts()`
returns early due to empty queue) but not shown in the state machine diagram
(Section 5.1) or explicitly listed in the state descriptions table (Section 5.2).
This is a minor gap — the behavior is correctly described in the pseudocode.

**Validation against C++:** Valid. In gem5, the `Running → Idle` transition
occurs implicitly when `renameInsts()` returns without processing any
instructions. There is no explicit state change — the thread is simply
considered Idle when no work is available. The gem5 `rename()` function at
[rename.cc:439](file:///home/cp/gem5/src/cpu/o3/rename.cc#L439) checks
`renameStatus[tid] == Running || renameStatus[tid] == Idle` together,
treating them as functionally equivalent for the rename attempt.

**Changes made:**
- Added `Running → Idle` transition arrow and note to the state machine
  diagram in Section 5.1.
- Added `no instructions available → Idle` to the Running state's exit
  conditions in Section 5.2.
- Added `Running → Idle` implicit transition to the Known Edge Cases table
  in Section 2.18.

### 10.43 MEDIUM K2: rob_insert_set_can_commit Assertion Logic Not Shown in Pseudocode

**Issue:** The `rob_insert_set_can_commit` signal is listed in the interface
table (Section 3.7.1) and described in prose (Section 2.5), but the exact
conditions under which it is asserted are not provided as pseudocode. A
hardware implementor needs to know precisely when to assert this signal.

**Validation against C++:** Valid. In gem5, `setCanCommit()` is called by
IEW after execution completes (e.g., at [iew.cc:1002](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1002)
for AMOs, [iew.cc:1035](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1035) for
store conditionals) and by Commit at
[commit.cc:1342](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1342). This
spec's deviation moves the determination to rename time for instructions
whose commit-readiness is known statically or at rename-time. The conditions
are: NOPs, store conditionals, barriers, non-speculative ops, and
ISA-specific `canCommit()` instructions. A pseudocode fragment makes these
conditions unambiguous.

**Changes made:**
- Added `rob_insert_set_can_commit` assertion logic pseudocode in Section 2.5
  showing the exact conditions.
- Added C++ source references for `setCanCommit()` calls in IEW and Commit.
- Clarified that instructions whose commit-readiness depends on execution
  results (e.g., AMOs that may fail) are still handled by IEW setting
  `canCommit` after writeback, as in gem5.

### 10.44 MEDIUM K3: Checkpoint Save Stall Not Classified as Structural Hazard

**Issue:** When a branch instruction requires a checkpoint save but the
previous save has not yet completed, Rename must stall. This is a structural
hazard on the checkpoint save port/bandwidth, but it is not listed in the
state machine (Section 5.2) or the stall conditions (Section 5.3.1). The
spec mentions it in Section 2.11 but does not classify it as a structural
hazard.

**Validation against C++:** Valid. gem5 does not implement checkpoint-based
recovery, so this hazard does not exist in the C++ code. It is a
hardware-specific structural hazard arising from the checkpoint optimization.
With the recommended `SkipUnconditional` policy, the stall is rare but not
eliminated. Classifying it as a structural hazard ensures hardware
implementors account for it in their stall logic.

**Changes made:**
- Added checkpoint save bandwidth contention as an additional blocking
  condition in Section 5.3.1 (Running → Blocked transition).
- Added checkpoint save bandwidth contention to the Known Edge Cases table
  in Section 2.18.

### 10.45 MINOR K4: freeingInProgress Buffer Depth Should Recommend a Single Default

**Issue:** The spec presents three buffer depth alternatives in Section 2.12
(circular FIFO, streaming drain with back-pressure, per-class partitioning)
but does not recommend a single default. For hardware implementors, a
concrete recommended default is helpful.

**Validation against C++:** Valid. In gem5, `freeingInProgress` is a
`std::vector<PhysRegIdPtr>` with unbounded growth — no depth choice is
needed. Hardware requires a fixed-depth FIFO, and the choice affects area
and latency. The streaming drain with back-pressure provides the smallest
area with bounded latency (guaranteed by `FreeInProgressDrainWidth`).

**Changes made:**
- Marked "Streaming drain with back-pressure" as the **recommended default**
  in Section 2.12 buffer depth alternatives, with rationale (smallest area,
  bounded latency, simple back-pressure mechanism).

### 10.46 MINOR GLM-K2: emptyROB Four-Way Conjunction Not Inline in Block Spec

**Issue:** The `bc_rob_empty` signal is a four-way conjunction defined in the
top-level spec Section 2.7. The block spec references this definition but
does not repeat it. A hardware implementer reading only the block spec may
miss this important semantic detail (the signal is stricter than a simple
ROB head == tail check because it also requires store-writeback completion).

**Validation against C++:** Valid. In gem5, `emptyROB` at
[rename.cc:1320](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1320) is read
from `fromCommit->commitInfo[tid].emptyROB`, which is computed by Commit's
`checkEmptyROB()` function. The four-way conjunction includes store-writeback
guards that are not present in the simple `rob->isEmpty()` check. A hardware
implementer who uses `rob_is_empty` (structural) instead of `bc_rob_empty`
(four-way conjunction) for `SerializeStall` exit would incorrectly exit
serialization while stores are still being written back.

**Changes made:**
- Added inline four-way conjunction definition in Section 3.2.2
  (`bc_rob_empty` signal description), including the full formula and a
  clarification of the distinction from `rob_is_empty`.

### 10.47 MINOR GLM-K3: SerializeStall → Running Effective Single-Cycle Path Not Prominent

**Issue:** The spec notes that `SerializeStall → Unblocking → Running` often
collapses to `SerializeStall → Running` in a single cycle when the skid
buffer is empty. This is described in a note in Section 5.3.5 but could be
shown more prominently in the state machine diagram or state descriptions.

**Validation against C++:** Valid. In gem5, `unblock()` at
[rename.cc:910-940](file:///home/cp/gem5/src/cpu/o3/rename.cc#L910-L940)
immediately transitions to `Running` when the skid buffer is empty, making
the effective path `SerializeStall → Running` in a single cycle. This is
the common case since Decode is blocked during `SerializeStall`.

**Changes made:**
- Added "Effective single-cycle path `SerializeStall → Running`" note in
  Section 5.2 after the omitted state note, explaining when the
  `Unblocking` intermediate state is skipped.

### 10.48 MINOR GLM-K4: Checkpoint Save Trigger Conditions Could Use Summary Table

**Issue:** The checkpoint save trigger conditions in Section 2.11 are
described in a lengthy numbered list. A summary table would improve
scannability for hardware implementors.

**Validation against C++:** Valid. gem5 does not implement checkpoint-based
recovery, so there are no C++ trigger conditions. The table format makes
the three triggers and their interaction with the skip policy more accessible.

**Changes made:**
- Replaced the numbered list of checkpoint save trigger conditions in
  Section 2.11 with a summary table showing trigger, when, rationale, and
  skip policy effect columns.

### 10.49 MINOR GLM-K5: freeingInProgress Drain Bandwidth Guarantee Should Be Required, Not Recommended

**Issue:** The minimum drain bandwidth guarantee in Section 2.12 is
classified as "recommended" but should be "required" for hardware
correctness. Without it, the drain latency is unbounded under sustained
commit throughput, which is a correctness concern (unlike gem5 where the
`std::vector` drain completes in a single tick).

**Validation against C++:** Valid. In gem5, the `freeingInProgress` drain
at [rename.cc:1366-1377](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1366-L1377)
iterates the entire buffer and calls `freeList->addReg()` for each entry in
a single function call — there is no bandwidth limit. Hardware requires a
fixed bandwidth, and without a minimum guarantee, the drain can be starved
indefinitely by commit-time frees.

**Changes made:**
- Changed "recommended" to "required" in the drain bandwidth guarantee note
  in Section 2.12.
- Changed "should reserve" to "**must** reserve" in the requirement text.
- Added rationale for why this is a correctness concern (unbounded latency
  under sustained commit throughput).

### 10.50 MINOR K5: Consecutive SerializeBefore Instructions Edge Case Not Documented

**Issue:** The spec does not explicitly address what happens if a
`SerializeBefore` instruction is encountered while the thread is already in
`SerializeStall` (e.g., two consecutive SerializeBefore instructions). The
pseudocode handles this correctly (the `break` on SerializeBefore detection
leaves the instruction at the front of the queue), but an explicit note
would improve clarity.

**Validation against C++:** Valid. In gem5, when a `SerializeBefore`
instruction is encountered in the rename loop at
[rename.cc:691-730](file:///home/cp/gem5/src/cpu/o3/rename.cc#L691-L730),
the loop breaks and `blockThisCycle` is set. If the thread is already in
`SerializeStall`, `block()` at [rename.cc:891-908](file:///home/cp/gem5/src/cpu/o3/rename.cc#L891-L908)
preserves the `SerializeStall` state. The second `SerializeBefore`
instruction remains at the front of the queue and is processed after the
first `SerializeStall` resolves.

**Changes made:**
- Added "Consecutive `SerializeBefore` instructions" to the Known Edge
  Cases table in Section 2.18.

### 10.51 CROSS-CHECK XCC-1: FreeList Checkpoint Correctness Warning Outdated

**Issue:** Section 2.11 contained a conditional warning that "A hardware implementation must verify that the FreeList block spec specifies head/tail/count or undo-log based checkpointing before adopting checkpoint-based recovery. If the FreeList block spec still specifies head-pointer-only checkpointing, checkpoint-based recovery must not be used." The FreeList block spec (Section 2.11.1) now correctly specifies head/tail/count checkpointing, making this conditional warning outdated.

**Validation:** **Validated.** The FreeList block spec Section 2.11.1 explicitly states: "A checkpoint must capture the full FIFO state of each per-class free list, not just the head pointer." The RenameMap block spec (Section 2.9) also correctly saves head/tail/count. The warning has been updated to reflect the corrected state.

**Changes made:**
- Replaced the conditional warning in Section 2.11 with a positive statement that both specs now correctly specify head/tail/count checkpointing.

### 10.52 CROSS-CHECK XCC-2: FIP Signal Cross-Reference Table Incorrect

**Issue:** Section 3.6 cross-reference table listed the FreeList block spec's FIP signals as `fl_fip_push_*`, but the FreeList block spec actually uses `cmt_fip_write_*` (matching the Rename spec's naming). The incorrect naming created a false impression of naming inconsistency across specs.

**Validation:** **Validated.** The FreeList block spec Section 3.2 defines `cmt_fip_write_valid`, `cmt_fip_write_phys_reg`, and `cmt_fip_write_thread` — the same names used in this spec. The `fl_fip_push_*` naming never existed in the FreeList spec.

**Changes made:**
- Corrected the cross-reference table in Section 3.6 to use `cmt_fip_write_*` for the FreeList block spec column.
- Updated the naming convention note to reflect that the Rename and FreeList specs use the same naming.

### 10.53 CROSS-CHECK XCC-3: FIP Buffer Handling on Superseding Squash — "Retain" vs "Clear"

**Issue:** Section 3.7.5 (squash-walk-abort rollback) described the FIP buffer handling as "retain" (keep entries from the aborted walk), while the FreeList block spec (Section 2.5, "Superseding Squash Behavior") mandates "clear" (reset buffer to empty before new walk). Per cross-block priority rules, the FreeList block spec takes precedence.

**Validation:** **Validated.** The FreeList block spec's "clear" approach guarantees the invariant that the FIP buffer is always empty before a new walk begins, preventing potential double-counting. The "retain" approach was considered as an optimization but creates cross-block inconsistency.

**Changes made:**
- Changed Section 3.7.5 step 5 from "retained" to "cleared," matching the FreeList block spec.
- Added cross-block consistency note explaining the rationale for the "clear" approach and the previously considered "retain" alternative.

### 10.54 CROSS-CHECK XCC-4: canRenamePreCheck vs canRenameBundle Relationship Clarified

**Issue:** Section 2.8 stated that the Rename block spec's `canRenamePreCheck()` is the "authoritative definition for Rename's behavior" when compared to the RenameMap/FreeList specs' `canRenameBundle()`, but did not clearly explain the relationship between the two checks or how an implementor should choose.

**Validation:** **Validated.** The two checks serve different purposes: `canRenamePreCheck()` is a lightweight early-exit (first instruction only, matches gem5), while `canRenameBundle()` is a stronger guarantee (full bundle, avoids partial rename). Both are valid approaches.

**Changes made:**
- Replaced the "authoritative definition" claim with a clear explanation of the relationship between the two checks.
- Noted that `canRenamePreCheck()` is the default (matching gem5) and `canRenameBundle()` is an optional stronger alternative.

### 10.55 CROSS-CHECK XCC-5: rmap_free_entries NumRegClasses Clarification

**Issue:** Section 3.3.2 defined `rmap_free_entries[NumRegClasses]` with width `NumRegClasses` (8), while the RenameMap block spec uses `NumRegClasses_renameable` (7). The MiscRegClass entry is always non-zero, making it a wasted signal.

**Validation:** **Validated.** The RenameMap block spec (Section 3.1.2) correctly uses `NumRegClasses_renameable`. The Rename spec's use of `NumRegClasses` is not incorrect (the MiscRegClass slot is always non-zero) but should note the optimization opportunity.

**Changes made:**
- Added a note to the `rmap_free_entries` signal definition in Section 3.3.2 explaining that the MiscRegClass entry is always non-zero and that hardware implementations may optimize to `NumRegClasses_renameable` (7) entries.

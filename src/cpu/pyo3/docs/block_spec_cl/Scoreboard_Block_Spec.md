# Scoreboard Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs:** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [IEW_Block_Spec.md](IEW_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/scoreboard.hh`, `src/cpu/o3/scoreboard.cc`; gem5 block spec `block_spec_gem5/Scoreboard_Block_Spec.md`

The Scoreboard is a centralized readiness tracker for all physical registers. It is a **callee-only** CL block: callers (Rename, Writeback/IEW, CPU control) invoke its `CalleeIfcCL` methods. It holds one ready-bit per physical register and exposes three operations — `setReg`, `unsetReg`, `getReg` — plus a reset. The IQ maintains its own internal shadow copy (out of scope here; see IQ block spec); the Scoreboard is the authoritative source **queried by Rename** to initialize the IQ's per-source readiness bits (`iqii_src_ready[]`), which the IQ carries into its dispatch-time dependency initialization. The IQ does not query the Scoreboard directly (see IQ spec §2.10).

---

## 1. Interfaces and Signals

All interfaces are **`CalleeIfcCL` methods** (method-based, not valid/ready wires). Write methods buffer a request into a `pending_*` slot (Layer 1) and commit to the state register at the clock edge (Layer 5, `@update_ff`) — visible to reads the **next** cycle. The read method is pure combinational and responds the **same** cycle. Bandwidths are vectorized per pipeline width; each slot is one method call.

### 1.1 Write Interfaces — mark busy / ready (CalleeIfcCL, registered commit)

| Method | Caller | Argument | Bandwidth (slots/cycle) | Same-cycle bypass to `getReg` | Description |
|--------|--------|----------|-------------------------|-------------------------------|-------------|
| `unsetReg(phys_reg)` | Rename (allocation) | `phys_reg: PhysRegIdWidth` | `MaxRenameWidth × MaxDestRegs` | Yes (intra-group RAW) | Mark a freshly allocated destination physical register busy. Asserted only for writing instructions (zero-dest insts never call). |
| `setReg(phys_reg)` | Writeback / IEW | `phys_reg: PhysRegIdWidth` | `wbWidth × MaxDestRegs` | No | Mark a destination register ready when its producer's result is written back. Gated by pinned-writes + writeback preconditions at the caller (non-squashed, executed, no-fault); the Scoreboard only sees the gated valid. |
| `setRegSquash(phys_reg)` | Rename (squash recovery) | `phys_reg: PhysRegIdWidth` | `SquashWidth × MaxDestRegs` | **Yes** | Restore readiness for a rolled-back speculative mapping. `phys_reg` is the squashed instruction's `newPhysReg` (the mapping being undone). Caller **MUST** filter out renameable registers (the `setRegSquash` is redundant for them — Rename's `unsetReg` already marked the new dest busy, and the rolled-back `prev_dest` will be freed by the FreeList at commit). The caller **MUST** assert `setRegSquash` only for non-serializing fixed-mapping registers (where `unsetReg` was a no-op due to `isAlwaysReady`). Scoreboard behavior is **undefined** if this requirement is violated. |

> **Update (ADR o3_execute 0033, 2026-07-23):** Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §10 + §15 (Draft, all questions resolved), the caller of `setReg` (a.k.a. `sb_setReg` — the Scoreboard ready-bit write) is **MOVED from WriteBack to FU/LSQ**. FU/LSQ fires `sb_setReg` directly at the completion cycle N (not through WriteBack at N+1). **CRITICAL: only `sb_setReg` moves — `rf_write` (the PhysRegFile value write) STAYS with WriteBack** (ADR 0033 §10: "WriteBack's role is narrowed to: PhysRegFile write (`rf_write`) ... committed at cycle N+1"). The Scoreboard's `setReg` `CalleeIfcCL` interface itself is **unchanged** — only the caller changes. The `Writeback / IEW` caller label in the `setReg` row above is therefore stale for the ready-bit write; the producer is now FU/LSQ. (Because `sb_setReg` now fires at N while `rf_write` commits at N+1, a value-bypass hazard arises — resolved by a WriteBack→ReadOperand `bypass_query` interface; see PhysRegFile_Block_Spec.md and WriteBack_Block_Spec.md.)

> All three write methods short-circuit (no-op) when `isAlwaysReady(phys_reg)` is true (Section 2.3) — no `pending_*` entry is created.

### 1.2 Read Interface — query readiness (CalleeIfcCL, combinational)

| Method | Caller | Argument / Return | Bandwidth (slots/cycle) | Description |
|--------|--------|-------------------|-------------------------|-------------|
| `getReg(phys_reg)` | Rename (source readiness + WAW hazard) | `phys_reg: PhysRegIdWidth` → `ready: 1` | `MaxRenameWidth × MaxSrcRegs` | Returns `1` if the register is ready, `0` if busy. Pure combinational read of the state register, ORed with the same-cycle squash bypass and AND-NOTed with the intra-group RAW bypass (Section 4.4). Used by Rename to populate `readySrcIdx[]` (propagated to the IQ as `iqii_src_ready[]` at dispatch) and to detect WAW hazards on non-serializing misc regs (see note below). |

> **WAW hazard (Rename-only caller):** For non-serializing misc dest regs, Rename calls `getReg(prev_dest)` and, if busy, marks the instruction `serializeBefore` (`rename.cc:1195-1201`). **+ WAW hazard reads:** `MaxRenameWidth × MaxDestRegs` **additional** read ports, only for ISAs with non-serializing misc regs (see §7, `NumRenameReadPorts` — these ports are **added**, not multiplied, into the total). The WAW reads are separate from source-readiness reads — they query `prev_dest`, not sources. The Scoreboard itself performs no WAW logic.

### 1.3 Reset Interface

| Method / Signal | Caller | Width | Description |
|------------------|--------|-------|-------------|
| `reset()` / `sb_reset_valid` | CPU control | 1 | Pulse. On assertion, all state entries are set to `1` (ready) at the next clock edge. The pipeline must be fully drained first; queries/writes are ignored during the reset cycle. |

> `s.reset` in `@update_ff` (§3.5) is the implicit PyMTL3 power-on reset signal — a framework built-in, not declared in the interface table. The `sb_reset_valid` pulse is the explicit Scoreboard-level reset from CPU control. Both trigger the same all-`1` reset behavior.

### 1.4 Internal `isAlwaysReady` Bypass (not an interface)

A static per-register LUT `is_always_ready[NumPhysRegs]` (fused ROM at synthesis, indexed by `flatIndex()`) short-circuits all three operations for serializing registers (default: all misc regs). Consumers only observe the final `ready`/`not-ready` result — the bypass is entirely internal.

---

## 2. Internal Data Structures

### 2.1 Flat Bit-Vector State Register

| Variable | Type | Description |
|----------|------|-------------|
| `state_regScoreBoard[NumPhysRegs]` | `Bits1` array | Persistent ready-bit vector, indexed by `flatIndex()`. `1` = ready, `0` = busy. Written **only** in `@update_ff` (Layer 5). Reset value: all `1`. |

Per-class flat layout (contiguous ranges, same as `PhysRegId::flatIndex()`):

```
[IntRegs][FloatRegs][VecRegs][VecElemRegs][VecPredRegs][MatRegs][CCRegs][MiscRegs]
 0..N_int-1  ...                                                  ...N_misc-1
```

```
NumPhysRegs    = Σ NumPhysRegs_class  for class ∈ {Int, Float, Vec, VecElem, VecPred, Mat, CC, Misc}
PhysRegIdWidth = ceil(log2(NumPhysRegs))
```

Free (unallocated) registers are always `1`: the vector initializes to all-`1` and only `unsetReg` (at Rename allocation) can clear a bit. A hardware implementation **must** initialize to all-`1` (not all-`0`) to preserve this invariant.

**SMT:** The Scoreboard is a thread-agnostic shared structure. It carries no per-thread state and accepts no `tid` parameter — verified by `scoreboard.hh:75` (single flat `std::vector<bool>`) and the absence of `ThreadID` on any `Scoreboard` method. All `tid` muxing happens at the producer side: Rename and IEW issue per-thread `unsetReg`/`setReg`/`setRegSquash` calls, and the resulting `PhysRegIdPtr` is thread-agnostic. Thread isolation is provided by disjoint physical-register assignments across per-thread RenameMaps/FreeLists, not by scoreboard partitioning. Cross-thread conflicts (two threads writing the same phys_reg) are prevented by the FreeList's exclusive-allocation invariant, not by the Scoreboard.

### 2.2 Pending Write Inputs (Layer 1 → Layer 5)

Fixed-size per-slot buffers, populated by the write `CalleeIfcCL` methods and consumed by `@update_ff`. One slot per write method call per cycle.

> The term "pending" reflects the CL method-call buffering (Layer 1 write → Layer 5 commit handoff), not a hardware storage buffer or FIFO. In RTL, these are simply the combinational write-port input wires from the caller.

| Variable | Type | Written by | Read by | Description |
|----------|------|-----------|---------|-------------|
| `pending_unset[MaxRenameWidth × MaxDestRegs]` | combinational wire — `{valid: 1, idx: PhysRegIdWidth}` | `unsetReg` (Layer 1) | `@update_ff` (Layer 5) + arbitration **and** `getReg` bypass (Layer 1) | Rename allocation writes; `idx` is the flat index of the unset destination. Also sampled combinationally by `getReg` for same-cycle intra-group RAW forwarding (§4.4). |
| `pending_wb_set[wbWidth × MaxDestRegs]` | combinational wire — `{valid: 1, idx: PhysRegIdWidth}` | `setReg` (Layer 1) | `@update_ff` (Layer 5) + arbitration | Writeback writes; `idx` is the flat index. |
| `pending_sq_set[SquashWidth × MaxDestRegs]` | combinational wire — `{valid: 1, idx: PhysRegIdWidth}` | `setRegSquash` (Layer 1) | `@update_ff` (Layer 5) + arbitration **and** `getReg` bypass (Layer 1) | Squash-recovery writes; `idx` is the flat index. Also sampled combinationally by `getReg` for same-cycle forwarding. |

The last consumer clears each slot: `@update_ff` clears all three after committing; `getReg` only reads `pending_sq_set` and `pending_unset` (does not clear them).

> **Slot allocation is positional, not dynamic.** The gem5 C++ `setReg`/`unsetReg` take a single `PhysRegIdPtr` and write the vector directly — there is no slot concept. The `pending_*` buffers are a CL/RTL construct for registered commit; their slot indexing must be deterministic. Each `pending_*` slot is statically indexed by the method-call argument position: for an `unsetReg` call from Rename instruction `i` (`0..MaxRenameWidth-1`) destination `d` (`0..MaxDestRegs-1`), the slot index is `i * MaxDestRegs + d`. Same for `pending_wb_set` (`wb_slot * MaxDestRegs + d`), `pending_sq_set` (`sq_slot * MaxDestRegs + d`). There is no runtime free-list; the caller-to-slot mapping is a fixed wiring.

### 2.3 `isAlwaysReady` LUT (internal, static)

| Variable | Type | Description |
|----------|------|-------------|
| `is_always_ready[NumPhysRegs]` | `Bits1` ROM | `1` for serializing registers (default: all misc regs; ISA overrides may clear specific misc regs). Short-circuits `setReg`/`unsetReg`/`setRegSquash` (no-op) and forces `getReg` to return `1`. |

> **ISA-specific note:** For RISC-V (the primary target), all misc regs are serializing (`isAlwaysReady = true`), so the LUT is uniform per-class and synthesis optimizes it to a per-class check. Only ARM (with non-serializable misc regs) exercises the per-register granularity. The per-register ROM approach is retained for ISA-generality.

### 2.4 Per-Class Production-Peak Acceptance (ADR 0057, landed 2026-11-26)

The ready bit-vector itself (§2.1) stays flat — per-register bits are not the shared resource. The pending/request machinery (§2.2) for update requests **is per register class**: the `pending_wb_set` slots are partitioned by the class of the register being set, and each class's acceptance width equals its **production peak**, stated as a formula over existing parameters:

| Class | Acceptance width (= production peak) |
|-------|--------------------------------------|
| Int | 9 int-writing FUs (Int cluster 6 + BranchFU 2 + CsrSFU 1) + `DcacheReadPorts` (= 12) |
| Float | `NumFUs_Float + DcacheReadPorts` (= 7) |
| Vec | `NumFUs_Vector + VLoadPorts` (= 4) |
| FFlags | `NumFUs_Float + 1` (the CsrSFU) (= 5) |
| Small classes (VecElem/VecPred/Mat) | their peaks from the vector FU count |

The Scoreboard **takes all** update requests per class: with acceptance ≥ peak by construction, overflow is impossible by derivation. A residual overflow is therefore an invariant failure that **raises** — no request is silently dropped or allowed to fall through on overflow. (The per-entry priority suppression in §3.5 is arbitration between write sources targeting the same entry, not overflow handling, and is unchanged.)

---

## 3. Functionalities

### 3.1 `unsetReg(phys_reg)` — Mark Busy (Rename allocation)

```
# Layer 1 — CalleeIfcCL method (buffers request; no state mutation)
def unsetReg(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return                          # short-circuit: serializing register
    slot = i * MaxDestRegs + d   # positional (§2.2): i = Rename inst index, d = dest index
    pending_unset[slot] = {valid: 1, idx: phys_reg.flatIndex()}
```

### 3.2 `setReg(phys_reg)` — Mark Ready (Writeback)

> **Update (ADR o3_execute 0033, 2026-07-23):** The "Mark Ready (Writeback)" title and the caller below are stale for the ready-bit write. Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §10 + §15, `sb_setReg` is now fired by **FU/LSQ** at completion cycle N (not WriteBack at N+1). The `setReg` `CalleeIfcCL` body is unchanged — only the caller changes. `rf_write` (PhysRegFile value) stays with WriteBack. See the §1.1 notice for the full ownership split.

```
# Layer 1 — CalleeIfcCL method
def setReg(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return
    slot = wb_slot * MaxDestRegs + d   # positional (§2.2): wb_slot = Writeback slot, d = dest index
    pending_wb_set[slot] = {valid: 1, idx: phys_reg.flatIndex()}
```

### 3.3 `setRegSquash(phys_reg)` — Mark Ready (Squash Recovery)

```
# Layer 1 — CalleeIfcCL method (also visible to same-cycle getReg via bypass)
def setRegSquash(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return
    slot = sq_slot * MaxDestRegs + d   # positional (§2.2): sq_slot = Squash slot, d = dest index
    pending_sq_set[slot] = {valid: 1, idx: phys_reg.flatIndex()}
```

### 3.4 `getReg(phys_reg)` → `ready` — Query (combinational)

```
# Layer 1 — pure combinational CalleeIfcCL method (reads state_* + squash + unset bypass)
def getReg(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return 1                        # short-circuit
    idx = phys_reg.flatIndex()
    # Same-cycle squash-recovery forwarding (Section 4.4)
    sq_bypass = OR_j( pending_sq_set[j].valid
                      && (pending_sq_set[j].idx == idx) )
    # Same-cycle intra-group RAW forwarding: if any earlier instruction
    # in this rename group unset phys_reg, it is busy THIS cycle
    unset_bypass = OR_j( pending_unset[j].valid
                         && (pending_unset[j].idx == idx) )
    return (state_regScoreBoard[idx] | sq_bypass) & ~unset_bypass
```

`getReg` does **not** consult `pending_wb_set` — writeback takes effect next cycle (read-before-write for cross-stage accesses). `getReg` **does** consult `pending_unset` and `pending_sq_set` via same-cycle bypass (Section 4.4) for intra-group RAW and squash-recovery forwarding, respectively.

### 3.5 Write-Port Arbitration and Commit (`@update_ff`, Layer 5)

Per-entry priority mux; the winning value is latched at the clock edge. Suppressed (lower-priority) writes are never applied to storage.

```
# Layer 5 — @update_ff (runs before @update_once in a sim_tick)
def up_commit():
    if s.reset or sb_reset_valid:
        for e in 0..NumPhysRegs-1:
            state_regScoreBoard[e] <<= 1           # all ready
        # clear all pending_* slots
        return
    for e in 0..NumPhysRegs-1:
        sq_hit   = any pending_sq_set[j] targeting e
        unset_hit = any pending_unset[j] targeting e
        wb_hit   = any pending_wb_set[j] targeting e
        if sq_hit:                state_regScoreBoard[e] <<= 1   # priority 1
        elif unset_hit:           state_regScoreBoard[e] <<= 0   # priority 2 (suppressed if sq also hits)
        elif wb_hit:              state_regScoreBoard[e] <<= 1   # priority 3
        # else: retain current value
    # clear all consumed pending_* slots
```

**Priority rationale:** squash recovery restores correct architectural state and must override a concurrent stale writeback (from a squashed instruction) or a concurrent allocation that is being rolled back. Rename allocation (`unset`) overrides writeback (`set`) because the new producer's result is not yet available. Same-source multi-write invariant: all same-source writes to one entry in one cycle must agree on the value.

### 3.6 Reset

On `s.reset` or `sb_reset_valid` pulse, `@update_ff` sets every `state_regScoreBoard[e]` to `1` at the next clock edge and **clears all `pending_*` slots to their initial (invalid) values** — this ensures any stray method calls arriving during the reset cycle (which should not happen per the drain precondition, but are defensively handled) do not persist into the post-reset cycle. The all-`1` reset state is consistent with PhysRegFile: architectural registers mapped at reset have valid data (written by the thread-init sequence before any issue), and free registers are not referenced until Rename allocates them.

---

## 4. Timing

### 4.1 CL Layer Mapping

| Layer | Responsibility | Variable access |
|-------|----------------|-----------------|
| Layer 1 (`CalleeIfcCL` methods) | `unsetReg`/`setReg`/`setRegSquash` buffer into `pending_*`; `getReg` reads `state_*` + `pending_sq_set`/`pending_unset` bypass | Write `pending_*`; read `state_*`, `pending_sq_set`, `pending_unset`, `is_always_ready` |
| Layer 5 (`@update_ff`) | Commit `pending_*` → `state_*` via priority arbitration; handle reset | Write `state_*` (`<<=`); clear `pending_*` |

No `@update_once` block is required. Per the PyMTL3 CL checker conventions (`cl_checker/CONTEXT.md`), `pending_*` variables are **combinational wires** written by `CalleeIfcCL` methods (Layer 1) with `=` and **cleared by `@update_ff`** (Layer 5) to their construct-time initial values after the commit pass — not state registers and not defaulted by `@update_once`. The clearing happens in the same `@update_ff` block that commits to `state_*` (see §3.5, "clear all consumed pending_* slots"). `@update_once` is only required for `next_*` wires (Layer 4 → Layer 3 commit), which the Scoreboard does not use. The Scoreboard is purely a callee/storage block — it makes no external `CallerIfcCL` calls.

**Per `sim_tick()` order (CL mode):** `@update_ff` runs first (commits previous cycle's `pending_*` into `state_*`), then flip, then Layer 1 methods are callable. Thus a write buffered in cycle N is visible to `getReg` in cycle N+1 via `state_*`.

### 4.2 Read Path — Combinational (0-cycle)

`getReg` responds in the same cycle as the query. Critical path: `is_always_ready` ROM → storage read → squash-bypass OR → output.

### 4.3 Write Path — Registered (1-cycle)

A write asserted in cycle N is latched into `state_*` at the clock edge and becomes visible to **cross-stage** reads in cycle N+1 (read-before-write semantics for same-cycle cross-stage access).

### 4.4 Same-Cycle Squash-Recovery and Intra-Group RAW Bypass

`getReg` issued by Rename in cycle N **must** see `setRegSquash` writes asserted in the same cycle N (Rename's `doSquash` precedes `renameSrcRegs` in the same tick). This is implemented by ORing `pending_sq_set` hits into `getReg` (Section 3.4). `getReg` **must also** see same-cycle `unsetReg` writes for intra-group RAW dependencies (a later instruction's source reading an earlier instruction's freshly-allocated destination in the same rename group) — implemented by AND-NOTing `pending_unset` hits into `getReg`. `pending_wb_set` is **not** bypassed, so Rename reads in cycle N observe the pre-cycle `state_*` value for writeback sources (correct read-before-write behavior).

**Constraint:** `s.add_constraints( M(setRegSquash) < M(getReg) )` — the squash-recovery method stores into `pending_sq_set` before `getReg` reads it for the bypass.

**Constraint:** `s.add_constraints( M(unsetReg) < M(getReg) )` — within a rename group, all `unsetReg` calls (Layer 1) must be evaluated before any `getReg` call so that intra-group RAW dependencies (a later instruction's source reading an earlier instruction's freshly-allocated destination) are visible to `getReg`. This mirrors gem5's sequential `renameSrcRegs → renameDestRegs` per-instruction loop (`rename.cc:744–746`), where C++ `unsetReg` writes the vector immediately (`scoreboard.hh:147`).

**Intra-group RAW visibility:** When Rename processes a rename group sequentially (matching gem5's per-instruction `renameSrcRegs → renameDestRegs` loop), a later instruction's source lookup resolves to an earlier instruction's freshly-allocated destination via the RenameMap. The `pending_unset` bypass ensures `getReg` for that source returns `0` (busy), so `readySrcIdx` is cleared and the IQ registers the dependency. Without this bypass, the IQ would skip dependency registration (`inst_queue.cc:1466`) and the consumer could issue before the producer writes back — a correctness violation.

### 4.5 Write-Port Arbitration Priority

Per entry, per cycle: **squash-set (1) > unset (2) > wb-set (3)**. The winning value is selected combinationally from the `pending_*` slots and latched in `@update_ff`. Suppressed writes are eliminated at the priority mux input (no redundant toggle).

### 4.6 End-to-End Lifecycle Example

> **Update (ADR o3_execute 0033, 2026-07-23):** The example below shows `Writeback calls setReg(p12)` at cycle N+4. Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §10 + §15, the `sb_setReg` ready-bit write is now fired by **FU/LSQ** at the completion cycle (N, not N+4-via-WriteBack). `rf_write` (PhysRegFile value) still commits at N+1 via WriteBack — so the ready-bit (Scoreboard) now leads the value (PhysRegFile) by one cycle, which is why the WriteBack→ReadOperand `bypass_query` interface was introduced (see PhysRegFile_Block_Spec.md). The cycle diagram and bullets below are retained as the pre-0033 model.

```
Cycle:   N        N         N+1       N+2       N+4       N+5
         │        │         │         │         │         │
Rename   │producer│consumer │         │         │         │
         │alloc   │getReg   │         │         │         │
         │dest→p12│(p12)=0  │         │         │         │
         │unsetReg│(busy,   │         │         │         │
         │(pending│ pending │         │         │         │
         │ unset) │ _unset  │         │         │         │
         │        │ bypass) │         │         │         │
SB state │p12=1   │p12=1    │p12=0    │p12=0    │p12=0    │p12=1
         │(ready) │(old,    │(commit  │(busy)   │(busy,wb │(wb setReg
         │        │ RBW for │ visible)│         │ buffered)│ committed)
         │        │ state;  │         │         │         │
         │        │ 0 via   │         │         │         │
         │        │ bypass) │         │         │         │
getReg   │        │consumer │IQ reads │         │         │IQ wakeup
(p12)    │        │src→0    │iqii_src │         │         │p12→1
         │        │(busy,   │_ready[] │         │         │(IQ shadow,
         │        │ dep)    │=0 → dep │         │         │ via
         │        │         │ reg'd   │         │         │ wb_wake_seqnum)
```

- Cycle N: Producer's `unsetReg(p12)` → `pending_unset`. Consumer (later in same rename group) calls `getReg(p12)` → returns 0 (busy) via `pending_unset` bypass (§3.4, §4.4). `readySrcIdx`=0 → dependency will be registered. Rename's `getReg` for the consumer's OTHER sources (not p12) proceeds normally.
- Cycle N+1: `@update_ff` commits `pending_unset` → `state_regScoreBoard[p12] = 0`. IQ dispatches the consumer; reads `iqii_src_ready[]=0` for p12 → IQ registers the dependency in its dependency graph (`inst_queue.cc:1466,1481`). The IQ's own `regScoreboard` shadow is also marked busy for p12 via `addToProducers` (`inst_queue.cc:1501,1531`). (The IQ does NOT call `getReg` on the main Scoreboard.)
- Cycle N+4: Writeback calls `setReg(p12)` → `pending_wb_set`; `state_*` is still `0` during N+4. WriteBack simultaneously signals IQ via `wb_wake_seqnum` (ADR 0009) — IQ's `wakeDependents` fires same cycle, walking the dependency graph and marking the consumer's source ready.
- Cycle N+5: `@update_ff` commits → main Scoreboard `state_*[p12] = 1` (for future Rename `getReg` queries). The consumer was already woken in N+4 via the IQ-internal path.

---

## 5. Major Data Flows

### 5.1 Readiness Lifecycle (Free → Busy → Ready → Free)

```
Free (ready=1)
   │  Rename allocates dest → unsetReg(phys_reg)  [committed next edge]
   ▼
Busy (ready=0)   ← instruction dispatched to IQ; consumers wait on dependency graph
   │  Producer completes writeback → setReg(phys_reg)  [committed next edge]
   ▼
Ready (ready=1)  ← consumers woken and eligible to issue
   │  Register re-allocated by a later Rename → unsetReg  (cycle restarts)
   ▼
Free (ready=1)   ← old mapping freed at commit; returns to FreeList
```

**Note:** "Ready" and "Free" are indistinguishable from the Scoreboard's perspective (both have `state_*=1`). The distinction is a FreeList/ROB concept — "Free" means the register is on the FreeList and available for reallocation; "Ready" means the register is allocated and holds valid data for its current mapping. The per-entry FSM (§6) has only two states (`ready`/`busy`); the lifecycle above is the pipeline-level view.

**Squash-recovery reversal:** a `Busy` entry rolled back by squash returns directly to `Ready` via `setRegSquash` (the allocation is undone; the register's prior data is still valid). This is the only `Busy → Ready` transition not caused by a writeback.

### 5.2 Normal Rename → Writeback Flow

> **Update (ADR o3_execute 0033, 2026-07-23):** The `Writeback.setReg(dest)` step in the flow below is stale for the ready-bit write. Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §10 + §15, `sb_setReg` is now fired by **FU/LSQ** at completion cycle N (not WriteBack at N+5). `rf_write` (PhysRegFile value) stays with WriteBack (commits at N+1). See the §1.1 notice for the full ownership split. The flow diagram below is retained as the pre-0033 model.

```
Rename.unsetReg(dest)  ──pending_unset──► @update_ff ──state=0 (N+1)──►
IQ dispatch (reads iqii_src_ready[] + regScoreboard shadow, not main SB) → src busy → dependency registered ─────────────►
Producer executes ─────────────────────────────────────────────────────►
Writeback.setReg(dest) ──pending_wb_set──► @update_ff ──state=1 (N+5)──►
(IEW simultaneously calls IQ wakeDependents — separate interface, not via Scoreboard)
```

### 5.3 Squash Recovery Flow (with same-cycle bypass)

```
Commit broadcasts squash → Rename.doSquash()
Rename.setRegSquash(newPhysReg) ──pending_sq_set──► (same cycle)
                                          │
   Rename.renameSrcRegs() getReg(src) ◄───┘  bypass hit → returns 1 (ready)
                                          │
   @update_ff ──state=1 (N+1)──► (committed for cross-stage consumers in N+1)
```

The Scoreboard does **not** directly wake the IQ on squash — the IQ shadow converges without an explicit correction pass (squashed entries are removed; re-allocation re-clears; new writeback re-sets). See IQ block spec.

---

## 6. Control FSM States

**None.** The Scoreboard has no global FSM. Each entry is an independent 2-state machine (`ready`/`busy`) driven solely by `setReg`/`unsetReg`/`setRegSquash` on that entry. The only block-level control is the reset pulse (Section 3.6).

Per-entry state machine:

```
              unsetReg(p)
                 │
                 ▼
   ┌────────────────────────────────────────┐
   │  ready (1)                       busy (0) │
   │      ▲                              │     │
   │      │                              │     │
   │   setReg(p) ◄───────────────────────┘     │
   │      ▲                              │     │
   │      │                              │     │
   │   setRegSquash(p) ◄─────────────────┘     │
   │      (squash recovery:                   │
   │       busy → ready reversal)              │
   │                                            │
   │  getReg→1                  getReg→0       │
   └────────────────────────────────────────┘
```

`setReg(p)` and `setRegSquash(p)` both originate at `busy(0)` and terminate at `ready(1)` (both are busy→ready transitions); `unsetReg(p)` is the only ready→busy transition. `setRegSquash` differs from `setReg` only in that it carries the same-cycle squash-recovery bypass (Section 4.4).

---

## 7. Design Parameters

| Parameter | Default / Typical | Description |
|-----------|-------------------|-------------|
| `NumPhysRegs` | 256–512 (renameable) + ISA-dependent misc | Total physical register entries (all classes). `= Σ NumPhysRegs_class`. |
| `NumRegClasses` | 8 | Int, Float, Vec, VecElem, VecPred, Mat, CC, Misc. |
| `PhysRegIdWidth` | `ceil(log2(NumPhysRegs))` (8–10) | Bit width of the flat physical register index. |
| `MaxRenameWidth` | 4–8 | Instructions renamed per cycle. |
| `wbWidth` | 4–8 | Writeback slots per cycle. |
| `SquashWidth` | 1–8 | Instructions squashed per cycle. |
| `MaxSrcRegs` | 3–4 (ISA-dependent) | Max source registers per instruction. |
| `MaxDestRegs` | 2–4 (ISA-dependent; includes pinned dests) | Max destination registers per instruction. |
| `NumRenameReadPorts` | `MaxRenameWidth × MaxSrcRegs + (MaxRenameWidth × MaxDestRegs if ISA has non-serializing misc regs else 0)` | Combinational read ports for Rename. Source-readiness reads (`MaxRenameWidth × MaxSrcRegs`) plus WAW-hazard reads (`MaxRenameWidth × MaxDestRegs`, **added** — not multiplied — only for ISAs with non-serializing misc regs; see §1.2). |
| `NumIQReadPorts` | `0` (IQ uses Rename-propagated `iqii_src_ready[]`; see IQ spec §2.10). The `MaxDispatchWidth × MaxSrcRegs` term is **not** instantiated. | Combinational read ports for IQ dispatch. |
| `NumWritePorts` | 3 input ports (per-entry priority mux → 1 committed write) | Per-entry priority mux across 3 write sources (squash/unset/wb). Physically implemented as 3 write ports with a per-entry priority encoder; only the highest-priority write updates the bit. Total write-port budget: up to `SquashWidth×MaxDestRegs + MaxRenameWidth×MaxDestRegs + wbWidth×MaxDestRegs` concurrent writes to different entries, with same-entry conflicts resolved by priority (§3.5, §4.5). |

**Storage size:** `NumPhysRegs` bits (≈ 32–84 bytes for typical configs). The Scoreboard is one of the smallest structures in the O3 pipeline. For `NumPhysRegs > 256`, a multi-ported register-file implementation is preferred over a flat flip-flop array; for ≤ 256, a flip-flop array with per-entry write-enable is adequate. For wide configurations, **banking** by register class (or by flat-index ranges) is the preferred strategy to reduce per-bank write-port fanout — see gem5 spec §2.6.1 for the banking tradeoff analysis.

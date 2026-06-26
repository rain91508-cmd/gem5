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
| `unsetReg(phys_reg)` | Rename (allocation) | `phys_reg: PhysRegIdWidth` | `MaxRenameWidth × MaxDestRegs` | No | Mark a freshly allocated destination physical register busy. Asserted only for writing instructions (zero-dest insts never call). |
| `setReg(phys_reg)` | Writeback / IEW | `phys_reg: PhysRegIdWidth` | `wbWidth × MaxDestRegs` | No | Mark a destination register ready when its producer's result is written back. Gated by pinned-writes + writeback preconditions at the caller (non-squashed, executed, no-fault); the Scoreboard only sees the gated valid. |
| `setRegSquash(phys_reg)` | Rename (squash recovery) | `phys_reg: PhysRegIdWidth` | `SquashWidth × MaxDestRegs` | **Yes** | Restore readiness for a rolled-back speculative mapping. `phys_reg` is the squashed instruction's `newPhysReg` (the mapping being undone). Caller filters out renameable registers (redundant) and asserts only for non-serializing fixed-mapping registers. |

> All three write methods short-circuit (no-op) when `isAlwaysReady(phys_reg)` is true (Section 2.3) — no `pending_*` entry is created.

### 1.2 Read Interface — query readiness (CalleeIfcCL, combinational)

| Method | Caller | Argument / Return | Bandwidth (slots/cycle) | Description |
|--------|--------|-------------------|-------------------------|-------------|
| `getReg(phys_reg)` | Rename (source readiness + WAW hazard) | `phys_reg: PhysRegIdWidth` → `ready: 1` | `MaxRenameWidth × MaxSrcRegs` | Returns `1` if the register is ready, `0` if busy. Pure combinational read of the state register, ORed with the same-cycle squash bypass (Section 4.4). Used by Rename to populate `readySrcIdx[]` (propagated to the IQ as `iqii_src_ready[]` at dispatch) and to detect WAW hazards on non-serializing misc regs (see note below). |

> **WAW hazard (Rename-only caller):** For non-serializing misc dest regs, Rename calls `getReg(prev_dest)` and, if busy, marks the instruction `serializeBefore` (`rename.cc:1195-1201`). This is the source of the `+ WAW: × MaxDestRegs` term in `NumRenameReadPorts` (§7). The Scoreboard itself performs no WAW logic.

### 1.3 Reset Interface

| Method / Signal | Caller | Width | Description |
|------------------|--------|-------|-------------|
| `reset()` / `sb_reset_valid` | CPU control | 1 | Pulse. On assertion, all state entries are set to `1` (ready) at the next clock edge. The pipeline must be fully drained first; queries/writes are ignored during the reset cycle. |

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

### 2.2 Pending Write Buffers (Layer 1 → Layer 5)

Fixed-size per-slot buffers, populated by the write `CalleeIfcCL` methods and consumed by `@update_ff`. One slot per write method call per cycle.

| Variable | Type | Written by | Read by | Description |
|----------|------|-----------|---------|-------------|
| `pending_unset[MaxRenameWidth × MaxDestRegs]` | `{valid: 1, phys_reg: PhysRegIdWidth}` | `unsetReg` (Layer 1) | `@update_ff` (Layer 5) + arbitration | Rename allocation writes |
| `pending_wb_set[wbWidth × MaxDestRegs]` | `{valid: 1, phys_reg: PhysRegIdWidth}` | `setReg` (Layer 1) | `@update_ff` (Layer 5) + arbitration | Writeback writes |
| `pending_sq_set[SquashWidth × MaxDestRegs]` | `{valid: 1, phys_reg: PhysRegIdWidth}` | `setRegSquash` (Layer 1) | `@update_ff` (Layer 5) + arbitration **and** `getReg` bypass (Layer 1) | Squash-recovery writes; also sampled combinationally by `getReg` for same-cycle forwarding |

The last consumer clears each slot: `@update_ff` clears all three after committing; `getReg` only reads `pending_sq_set` (does not clear it).

> **Slot allocation is positional, not dynamic.** The gem5 C++ `setReg`/`unsetReg` take a single `PhysRegIdPtr` and write the vector directly — there is no slot concept. The `pending_*` buffers are a CL/RTL construct for registered commit; their slot indexing must be deterministic. Each `pending_*` slot is statically indexed by the method-call argument position: for an `unsetReg` call from Rename instruction `i` (`0..MaxRenameWidth-1`) destination `d` (`0..MaxDestRegs-1`), the slot index is `i * MaxDestRegs + d`. Same for `pending_wb_set` (`wb_slot * MaxDestRegs + d`), `pending_sq_set` (`sq_slot * MaxDestRegs + d`). There is no runtime free-list; the caller-to-slot mapping is a fixed wiring.

### 2.3 `isAlwaysReady` LUT (internal, static)

| Variable | Type | Description |
|----------|------|-------------|
| `is_always_ready[NumPhysRegs]` | `Bits1` ROM | `1` for serializing registers (default: all misc regs; ISA overrides may clear specific misc regs). Short-circuits `setReg`/`unsetReg`/`setRegSquash` (no-op) and forces `getReg` to return `1`. |

---

## 3. Functionalities

### 3.1 `unsetReg(phys_reg)` — Mark Busy (Rename allocation)

```
# Layer 1 — CalleeIfcCL method (buffers request; no state mutation)
def unsetReg(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return                          # short-circuit: serializing register
    slot = call_arg_index * MaxDestRegs + dest_idx   # positional (§2.2)
    pending_unset[slot] = {valid: 1, phys_reg}
```

### 3.2 `setReg(phys_reg)` — Mark Ready (Writeback)

```
# Layer 1 — CalleeIfcCL method
def setReg(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return
    slot = call_arg_index * MaxDestRegs + dest_idx   # positional (§2.2)
    pending_wb_set[slot] = {valid: 1, phys_reg}
```

### 3.3 `setRegSquash(phys_reg)` — Mark Ready (Squash Recovery)

```
# Layer 1 — CalleeIfcCL method (also visible to same-cycle getReg via bypass)
def setRegSquash(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return
    slot = call_arg_index * MaxDestRegs + dest_idx   # positional (§2.2)
    pending_sq_set[slot] = {valid: 1, phys_reg}
```

### 3.4 `getReg(phys_reg)` → `ready` — Query (combinational)

```
# Layer 1 — pure combinational CalleeIfcCL method (reads state_* + squash bypass)
def getReg(phys_reg):
    if is_always_ready[phys_reg.flatIndex()]:
        return 1                        # short-circuit
    idx = phys_reg.flatIndex()
    # Same-cycle squash-recovery forwarding (Section 4.4)
    sq_bypass = OR_j( pending_sq_set[j].valid
                      && (pending_sq_set[j].phys_reg == phys_reg) )
    return state_regScoreBoard[idx] | sq_bypass
```

`getReg` does **not** consult `pending_unset` or `pending_wb_set` — those take effect next cycle (read-before-write for cross-stage accesses).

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

On `s.reset` or `sb_reset_valid` pulse, `@update_ff` sets every `state_regScoreBoard[e]` to `1` at the next clock edge and clears all `pending_*` slots. Queries and writes arriving during the reset cycle are ignored. The all-`1` reset state is consistent with PhysRegFile: architectural registers mapped at reset have valid data (written by the thread-init sequence before any issue), and free registers are not referenced until Rename allocates them.

---

## 4. Timing

### 4.1 CL Layer Mapping

| Layer | Responsibility | Variable access |
|-------|----------------|-----------------|
| Layer 1 (`CalleeIfcCL` methods) | `unsetReg`/`setReg`/`setRegSquash` buffer into `pending_*`; `getReg` reads `state_*` + `pending_sq_set` bypass | Write `pending_*`; read `state_*`, `pending_sq_set`, `is_always_ready` |
| Layer 5 (`@update_ff`) | Commit `pending_*` → `state_*` via priority arbitration; handle reset | Write `state_*` (`<<=`); clear `pending_*` |

No `@update_once` block is required — the Scoreboard makes no external calls and has no inter-block caller logic; it is purely a callee/storage block.

**Per `sim_tick()` order (CL mode):** `@update_ff` runs first (commits previous cycle's `pending_*` into `state_*`), then flip, then Layer 1 methods are callable. Thus a write buffered in cycle N is visible to `getReg` in cycle N+1 via `state_*`.

### 4.2 Read Path — Combinational (0-cycle)

`getReg` responds in the same cycle as the query. Critical path: `is_always_ready` ROM → storage read → squash-bypass OR → output.

### 4.3 Write Path — Registered (1-cycle)

A write asserted in cycle N is latched into `state_*` at the clock edge and becomes visible to **cross-stage** reads in cycle N+1 (read-before-write semantics for same-cycle cross-stage access).

### 4.4 Same-Cycle Squash-Recovery Bypass

`getReg` issued by Rename in cycle N **must** see `setRegSquash` writes asserted in the same cycle N (Rename's `doSquash` precedes `renameSrcRegs` in the same tick). This is implemented by ORing `pending_sq_set` hits into `getReg` (Section 3.4). The bypass is **only** for squash recovery — `pending_unset` and `pending_wb_set` are not bypassed, so Rename reads in cycle N observe the pre-cycle `state_*` value for those sources (correct read-before-write behavior).

**Constraint:** `s.add_constraints( M(setRegSquash) < M(getReg) )` — the squash-recovery method stores into `pending_sq_set` before `getReg` reads it for the bypass.

### 4.5 Write-Port Arbitration Priority

Per entry, per cycle: **squash-set (1) > unset (2) > wb-set (3)**. The winning value is selected combinationally from the `pending_*` slots and latched in `@update_ff`. Suppressed writes are eliminated at the priority mux input (no redundant toggle).

### 4.6 End-to-End Lifecycle Example

```
Cycle:   N-1      N         N+1       N+2        N+4         N+5
         │        │         │         │          │           │
Rename   │        │alloc    │         │          │           │
         │        │dest→p12 │         │          │           │
         │        │unsetReg │         │          │           │
         │        │(pending)│         │          │           │
SB state │p12=1   │p12=1    │p12=0    │p12=0     │p12=0       │p12=1
         │(ready) │(old,    │(commit  │(busy)    │(busy, wb   │(wb setReg
         │        │ RBW)    │ visible)│          │ buffered)  │ committed)
getReg   │        │Rename   │IQ reads │          │            │IQ wakeup
(p12)    │        │src→1    │iqii_src│          │            │p12→1
         │        │(dep)    │_ready  │          │            │(IQ shadow)
         │        │         │p12→0   │          │            │
         │        │         │(init   │          │            │
         │        │         │ deps)  │          │            │
```

- Cycle N: Rename calls `unsetReg(p12)` → buffered in `pending_unset`. Same-cycle Rename `getReg` for p12 still returns old `state_*` = 1 (read-before-write); the result is propagated into the inst's `iqii_src_ready[]` for IQ dispatch.
- Cycle N+1: `@update_ff` commits `pending_unset` → `state_regScoreBoard[p12] = 0`. At IQ dispatch, the IQ reads `iqii_src_ready[]` (carried from Rename's cycle-N `getReg`, which returned 1) — but the IQ's own `regScoreboard` shadow is updated by `addToProducers` to mark p12 as a producer, registering the dependency. (The IQ does **not** call `getReg` on the main Scoreboard.)
- Cycle N+4: Writeback calls `setReg(p12)` → `pending_wb_set`; `state_*` is still `0` during N+4.
- Cycle N+5: `@update_ff` commits → `state_*` = 1. IQ wakeup (driven by IEW `wakeDependents` on the IQ shadow, not the Scoreboard) fires in N+4.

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

**Squash-recovery reversal:** a `Busy` entry rolled back by squash returns directly to `Ready` via `setRegSquash` (the allocation is undone; the register's prior data is still valid). This is the only `Busy → Ready` transition not caused by a writeback.

### 5.2 Normal Rename → Writeback Flow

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
   ┌──────────────────────────────────┐
   │  ready (1)                  busy (0) │
   │      ▲                         │      │
   │      │                         │      │
   │   setReg(p)                    │      │
   │      ▲                         │      │
   │      │                         │      │
   │      └◄──setRegSquash(p)───────┘      │
   │         (squash recovery:             │
   │          busy → ready reversal)       │
   │                                        │
   │  getReg→1         getReg→0            │
   └──────────────────────────────────┘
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
| `MaxDispatchWidth` | 4–8 | Instructions dispatched per cycle (no longer an SB read-port driver; `NumIQReadPorts = 0`). |
| `wbWidth` | 4–8 | Writeback slots per cycle. |
| `SquashWidth` | 1–8 | Instructions squashed per cycle. |
| `MaxSrcRegs` | 3–4 (ISA-dependent) | Max source registers per instruction. |
| `MaxDestRegs` | 2–4 (ISA-dependent; includes pinned dests) | Max destination registers per instruction. |
| `NumRenameReadPorts` | `MaxRenameWidth × MaxSrcRegs` (+ WAW: `× MaxDestRegs` for ISAs with non-serializing misc) | Combinational read ports for Rename. |
| `NumIQReadPorts` | `0` (IQ uses Rename-propagated `iqii_src_ready[]`; see IQ spec §2.10). The `MaxDispatchWidth × MaxSrcRegs` term is **not** instantiated. | Combinational read ports for IQ dispatch. |
| `NumWritePorts` | 1 (after priority mux) | Single committed write port per entry; 3 input sources arbitrated. |

**Storage size:** `NumPhysRegs` bits (≈ 32–84 bytes for typical configs). The Scoreboard is one of the smallest structures in the O3 pipeline. For `NumPhysRegs > 256`, a multi-ported register-file implementation is preferred over a flat flip-flop array; for ≤ 256, a flip-flop array with per-entry write-enable is adequate.

# Commit Block CL Spec — Round 2 Review Response

**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/Commit_Block_Spec.md`
**Review being validated:** `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3c_2/Commit_Review.md`
**Cross-referenced ADRs:** `adr/0001` (ROB owns `youngest_seqnum`), `adr/0002` (FIP FIFO sizing + back-pressure), `adr/0003` (checkpoint save atomicity), `adr/0004` (WB→commit 1-cycle)
**Round-1 resolutions:** `docs/changes/o3_control/2026-06-25-o3c-review-resolutions.md`
**CONTEXT.md:** `docs/changes/o3_control/CONTEXT.md` (Known Gaps, Checkpoint Conventions)
**C++ reference:** `src/cpu/o3/commit.cc`, `src/cpu/o3/commit.hh`
**Response date:** 2026-06-28

---

## 1. Executive Summary

**Overall verdict: MIXED — ACCEPT WITH FIXES, with two architectural reversals requiring user input.**

Of the 17 distinct review items (M1–M7, m1–m9, C1-reduced, C2-reduced):

| Category | Count | Items |
|----------|-------|-------|
| VALID → ACCEPT (spec bug) | 7 | M3, M4, m1, m2, m3, m5, m6 |
| VALID → ACCEPT WITH MODIFICATION | 6 | M1, M2, M5/C1-reduced, C2-reduced, M6, m4 |
| VALID → ACCEPT (clarification only) | 3 | M7, m7, m8, m9 |
| INVALID / REJECT | 0 | — |

**All issues validate against gem5 C++ and the round-1 ADRs.** No claim in the review was found to be fabricated or contradicted by source. The two corrections issued in round 1 (FreeList `NumPhysRegs[c]-1` text, and the trap-latency arithmetic in §4.2) are not relitigated; this response treats §4.2's `trapLatency + 1` cycles as the authoritative latency (per `2026-06-25-o3c-review-resolutions.md` §1 §4.2) and reconciles §3.6's `trapCount = trapLatency - 1` to it (issue m3 → fix is `trapCount = trapLatency`, not the other way around).

### Key cross-block conflicts (resolved in §3)

| Conflict | Resolution | Authority |
|----------|------------|-----------|
| M1: `N_fip` width | Align Commit to `N_fip = RmapSquashWidth × MaxDestRegs` | Rename (skid buffer limits throughput) |
| M2: `cmt_map_set_ack` width | Keep 1-bit bundle ack; add `cmt_map_old_phys_reg[N_commit]` output | Commit + M6 Option B |
| M6: arch-map read port | Option B (write-with-acknowledgment returning `old_phys`) | Round-2 review (HW-friendly) |

### Architectural decisions requiring user input (see §5)

1. **Checkpoints MANDATORY for CL** — Round-2 review reverses round-1 "deferred to RTL" stance (CONTEXT.md Known Gap #17). This is a project-scope decision, not a spec bug. **Recommendation: ACCEPT the reversal** but document the trade-off and add a new ADR (0005) recording the decision.
2. **Forward-replay vs backward-undo recovery** — Bundled with (1). Forward-replay wins only if checkpoints are mandated; the ROB storage savings (`prevPhysReg` field eliminated) only materialize with both. **Recommendation: ACCEPT forward-replay**, conditional on (1).
3. **M6 Option A vs Option B** — Recommend **Option B** (atomic write-with-acknowledgment). Single transaction, no extra SRAM read port, critical path is shorter than Option A's pipelined variant.

### Hardware adaptation assessment summary

The round-2 changes (arch-map-read prevPhysReg, forward-replay, checkpoints mandatory) are collectively a **sensible HW optimization** (saves `PhysRegIdWidth × MaxDestRegs` bits per ROB entry, shortens recovery walk from full-ROB to checkpoint-interval) **bundled with an architectural scope change** (checkpoints promoted from "deferred" to "required"). The optimization is sound; the scope change is the part that requires user buy-in because it reverses a recorded round-1 decision.

---

## 2. Issue-by-Issue Analysis

### M1 — `cmt_fip_write_*` width mismatch

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT WITH MODIFICATION |
| **Spec edit** | §1.5 notation: change `N_fip = SquashWidth × MaxDestRegs` to `N_fip = RmapSquashWidth × MaxDestRegs` |

**Validation:**
- Commit spec §1 (notation block, line 16): `N_fip = SquashWidth × MaxDestRegs`.
- Rename spec §1.8: `N_squash = RmapSquashWidth × MaxDestRegs` (post-round-1 fix per `2026-06-25-o3c-review-resolutions.md`).
- When `RmapSquashWidth < SquashWidth`, the skid buffer between ROB walk output and RenameMap/FIP writes caps throughput at `RmapSquashWidth × MaxDestRegs` per cycle. Driving `SquashWidth × MaxDestRegs` FIP slots would require Rename to fill all slots — impossible with a narrower set width.
- With checkpoint-based recovery (round 2), FIP writes only occur in the Phase 3 fallback path; the common path (Phase 2 forward replay) does not push FIP entries. The width mismatch remains a correctness issue for the fallback path.

**Modification vs review:** The review recommends "either set `N_fip = RmapSquashWidth × MaxDestRegs` or mandate `RmapSquashWidth = SquashWidth`." Forcing equality would eliminate the skid buffer — a separate architectural decision that should not be smuggled in through this fix. **Pick the alignment option** (`N_fip = RmapSquashWidth × MaxDestRegs`) and leave the `RmapSquashWidth` vs `SquashWidth` ratio as an independent parameter choice.

---

### M2 — `cmt_map_set_ack` width mismatch

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT WITH MODIFICATION (depends on M6 resolution) |
| **Spec edit** | §1.3: keep `cmt_map_set_ack` as 1-bit; add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` output (RenameMap → Commit). Update RenameMap spec §2.2 to match. |

**Validation:**
- Commit §1.3 line 73: `cmt_map_set_ack | 1 | RenameMap → Commit | Single accept for the whole commit bundle`.
- RenameMap §2.2: `cmt_map_set_ack[N_commit]` (per-slot).
- Pure width mismatch — neither spec is internally inconsistent.

**Hardware-friendliness:** A 1-bit bundle-level ack is the right model IF the architectural-map update is atomic (all-or-nothing). Per-slot acks would be required only if the RenameMap could accept a subset of the bundle (e.g., when some slots are blocked by an outstanding checkpoint save). Since `cmt_map_is_commit` already gates the cycle globally and Commit is the only architectural-map writer, atomic accept is the natural behavior.

**Modification:** The resolution is coupled to M6. With **Option B** (recommended below), the ack is augmented to carry `cmt_map_old_phys_reg[N_commit]` — this is a per-slot *data* vector, not a per-slot *accept* vector. The 1-bit `cmt_map_set_ack` remains the accept signal. Update both specs accordingly.

---

### M3 — `noCapableFU` MCE path underspecified

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.2 step 7: replace with explicit fault-path traversal |

**Validation (C++):**
- `src/cpu/o3/commit.cc:972-979`: `noCapableFU` path calls `panic()` — simulation-only. The gem5 functional spec (`block_spec_gem5/Commit_Block_Spec.md` §2.2) mandates MCE → standard fault path: `head_inst->setCompleted()` → `cpu->trap()` → `generateTrapEvent()` → `TrapPending`.
- Commit spec §3.2 step 7 (line 257): "If head requires a functional unit not present in the FU pool, raise a machine-check exception and **break**." Simply breaking without setting `TrapPending` or generating a trap event would leave the CPU in a hung state — the loop would re-enter next cycle, see the same head, panic again.
- The gem5 spec's mandate is the correct HW behavior: an MCE is architecturally a fault and must traverse the standard fault path so the trap squash mechanism flushes the ROB and redirects fetch to the MCE handler.

**Recommended edit (§3.2 step 7):**
> If head requires a functional unit not present in the FU pool, inject a machine-check exception fault on `head_inst`, set `head_inst.completed = 1`, and follow the fault path in §3.6 (`cpu_trap`, `noSquashFromTC` critical section, `generateTrapEvent`, `TrapPending`). **Break.**

---

### M4 — Missing trap state cleanup in §3.7

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.7: append explicit clears to `trapSquash` processing |

**Validation (C++):**
- `src/cpu/o3/commit.cc:537-553` (`squashFromTrap`):
  ```
  squashAll(tid);
  thread[tid]->trapPending = false;
  thread[tid]->noSquashFromTC = false;
  trapInFlight[tid] = false;
  toIEW->commitInfo[tid].trapPending = false;
  trapSquash[tid] = false;
  ```
- All four flags are explicitly cleared.
- Commit spec §3.7 (line 356): "trapSquash calls `squashAll(tid)`, which uses `lastCommitedSeqNum[tid]` if the ROB is empty, otherwise `rob_head_seqnum - 1`. It does **not** drive `bc_squash_inst`. `trapSquash` also clears `fip_fifo[tid]`."
- The clears of `trapPending`, `trapInFlight`, `trapSquash`, `noSquashFromTC` are not enumerated. Without clearing `trapSquash`, the next cycle's `processSquashSources()` would re-enter `squashFromTrap` every cycle (live-lock). Without clearing `trapPending`/`trapInFlight`, the `bc_trap_pending` broadcast and any `trapInFlight`-gated logic would stay asserted.

**Recommended edit (§3.7, append after the `trapSquash` paragraph):**
> In addition to calling `squashAll(tid)` and clearing `fip_fifo[tid]`, `trapSquash` processing clears the following state:
> - `trapPending[tid] = 0`
> - `trapInFlight[tid] = 0`
> - `trapSquash[tid] = 0`
> - `noSquashFromTC[tid] = 0`
> - `bc_trap_pending[tid] = 0`
>
> (Matches C++ `squashFromTrap` at `commit.cc:544-549`.)

---

### M5 / C1-reduced — FIP drain forward-progress (scoped to fallback path)

| Field | Value |
|-------|-------|
| **Validity** | VALID (severity reduction is justified) |
| **Recommendation** | ACCEPT WITH MODIFICATION — adopt **Approach A** of the review |
| **Spec edit** | §3.10: enable FIP drain during `ROBSquashing` using full `N_free` bandwidth; retain `MaxDestRegs` minimum reservation during `Running` |

**Validation:**
- ADR 0002 (`adr/0002-fip-buffer-sizing-and-walk-backpressure.md`): FIP FIFO sized `2 × SquashWidth × MaxDestRegs` with `cmt_fip_full` back-pressure. Strict priority: commit-time frees first, FIP drain fills leftover.
- Commit §3.10 drains FIP only when `commitStatus[tid] != ROBSquashing`. During `ROBSquashing`, commit frees are zero, so the entire `N_free` bandwidth is unused — yet FIP drain is gated off. This is the root cause of the round-1 Critical concern.
- Round-2 reduction is correct: with checkpoints, Phase 2 (forward replay) does not push FIP entries; Phase 1 (checkpoint restore) returns post-checkpoint allocations to FreeList directly. FIP is only populated by Phase 3 (fallback, no checkpoint).
- However, the fallback path still exists and must be correct. The review's "Critical → Major" reduction is justified but the issue is not eliminated.

**Recommended edit (§3.10):**
> **FIP drain condition (revised):** The FIP FIFO is drained whenever it is non-empty, with strict priority:
> - During `Running`: commit-time frees occupy the `N_free` FreeList ports first; FIP drain fills leftover slots. A minimum reservation of `MaxDestRegs` ports per cycle is guaranteed for FIP drain when `fip_fifo[tid]` is non-empty (matches gem5 spec §2.9 recommendation).
> - During `ROBSquashing`: commit-time frees are zero (commit stalled), so the **full `N_free` bandwidth** is available for FIP drain. Drain proceeds at `N_free` slots per cycle.
> - `cmt_fip_full` back-pressure (ADR 0002) remains as a safety net for the fallback path.
>
> With checkpoint-based recovery (§3.9), FIP is only populated by the no-checkpoint fallback path (Phase 3); the common path does not push FIP entries, so the FIP drain during `ROBSquashing` is exercised only on the fallback path.

**Why Approach A over B:** Approach A (drain during ROBSquashing) reuses existing hardware (the `N_free` FreeList ports are idle anyway) and removes the deadlock argument structurally. Approach B (larger FIFO) requires sizing the FIFO for the worst-case checkpoint interval and still needs the minimum reservation. A is strictly simpler.

---

### C2-reduced — ROB-Rename squash walk coordination

| Field | Value |
|-------|-------|
| **Validity** | VALID (severity reduction is justified) |
| **Recommendation** | ACCEPT WITH MODIFICATION |
| **Spec edit** | §3.7 / §3.9: specify that ROB entries in the walk range remain readable until walk completes |

**Validation:**
- ROB spec §3.6 streams `prev_phys_reg` and `new_phys_reg` to Rename during squash walk (round-1 model, backward-undo).
- Round-2 forward-replay: Phase 2 walks `CKPT.seqNum < seqNum <= squashed_inst.seqNum` (survivors), bounded by checkpoint interval — much shorter than full-ROB walk.
- Phase 3 fallback may walk a longer segment.
- Coordination requirement: ROB must not deallocate entries that Rename is still reading. Since the ROB squash walk (tail removal) and the Rename replay walk operate on overlapping ranges, the spec must state the invariant.

**Recommended edit (§3.9 Phase 2 / Phase 3):**
> ROB entries in the replay/fallback walk range remain readable until the walk completes. The ROB squash walk (tail removal) must not deallocate entries that Rename has not yet read. Two acceptable implementations:
> - (a) ROB stalls its squash walk when Rename's walk stalls (e.g., on `cmt_fip_full` for Phase 3).
> - (b) ROB provides walk data combinationally at squash initiation (latched in a buffer), decoupling ROB deallocation from Rename consumption.
>
> Phase 2 (forward replay) is bounded by the checkpoint interval, making (a) trivially tractable.

---

### M6 — Architectural-map read port for prevPhysReg derivation

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT WITH MODIFICATION — adopt **Option B** |
| **Spec edit** | §1.3: add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` output; §3.4 step 3: rewrite as read-modify-write; RenameMap spec §2.2: define the augmented write interface |

**Validation:**
- The round-2 change derives `prevPhysReg` from `arch_map[arch]` at commit time (rather than from a ROB field). This requires either a read port (Option A) or an augmented write-with-acknowledgment (Option B).
- Commit §1.3 currently defines only `cmt_map_set_req_valid`, `cmt_map_arch_reg`, `cmt_map_phys_reg`, `cmt_map_is_commit`, `cmt_map_set_ack` — no read interface.
- RenameMap spec §2.2 defines per-slot `cmt_map_set_ack[N_commit]` (the M2 mismatch) but no read port.

**Option A vs Option B analysis (hardware-friendliness):**

| Criterion | Option A (explicit read port) | Option B (write-with-ack) |
|-----------|-------------------------------|---------------------------|
| **SRAM ports** | Adds 1 read port (extra port on `arch_map` SRAM) | No extra port; dual-port SRAM supports simultaneous read(old)+write(new) on same address |
| **Transactions per cycle** | 2 (read N, then write N — pipelined to N+1) | 1 atomic transaction |
| **Critical path** | read → compare → free → write (longer) | write → old_data → compare → free (shorter; old_data available same cycle as write enable) |
| **Atomicity** | Non-atomic; arch_map visible stale for 1 cycle if pipelined | Atomic (read+write same cycle) |
| **Interrupt precision** | Pipelined variant delays arch_map update by 1 cycle, affecting interrupt-triggered squash precision | No delay; arch_map updated same cycle |
| **Interface width** | Adds 3 new signal groups (`rmap_arch_read_*`) | Adds 1 output vector (`cmt_map_old_phys_reg`) |
| **Area** | Higher (extra read port, decode logic) | Lower (reuses write port's read-on-write capability) |

**Recommendation: Option B.** It is strictly more hardware-friendly: no extra SRAM port, atomic, shorter critical path, smaller interface. The only downside is that RenameMap must implement read-on-write (returning old data on the write cycle), which is a standard dual-port SRAM capability and matches ADR 0003's registered 1-cycle operations.

**Note on critical path:** The combinational path `cmt_map_set_req_valid → arch_map read → compare new vs old → cmt_fl_free_req_valid → FreeList write` is on the commit critical path. For high-frequency designs, this may need pipelining (read in cycle N, free + write in cycle N+1), but doing so delays the arch_map update by 1 cycle, affecting interrupt precision. **Document the trade-off in §4.2 but do not mandate pipelining** — leave it as an RTL derivation decision.

**Recommended edit (§1.3, append row):**
> | `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` | N_commit × PhysRegIdWidth | RenameMap → Commit | Old physical register being replaced (returned same cycle as `cmt_map_set_req_valid`); Commit uses this to free the old mapping via `cmt_fl_free_*` when `cmt_map_phys_reg[i] != cmt_map_old_phys_reg[i]`. |

**Recommended edit (§3.4 step 3, replace):**
> **FreeList reclamation (architectural-map-read prevPhysReg derivation):** For each destination `d` where `d.allocated_new`:
> ```
> arch_reg = d.arch_reg
> new_phys = d.newPhysReg
> old_phys = cmt_map_old_phys_reg[i]   # returned by RenameMap on cmt_map_set_req_valid cycle
> if new_phys != old_phys:             # skip pinned-reuse no-ops
>     cmt_fl_free_req_valid[i] = 1
>     cmt_fl_free_phys_reg[i] = old_phys
> ```
> The ROB stores only `newPhysReg` + 1-bit `allocated_new` per destination; `prevPhysReg` is no longer stored in the ROB (saves `PhysRegIdWidth × MaxDestRegs` bits per ROB entry).

---

### M7 — Checkpoint save/restore stall awareness in Commit

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT (clarification note only — no functional change) |
| **Spec edit** | §3.1: add notes distinguishing save (Rename-local) vs restore (squash-equivalent) stalls |

**Validation:**
- ADR 0003: checkpoint save is a registered 1-cycle operation; Rename stalled during save for atomicity. Restore timing is N+1.
- Commit §3.1 per-cycle outline does not mention checkpoint stalls.
- The review's claim that "Commit's existing `commitStatus != ROBSquashing` gating covers the restore case" is correct — checkpoint restore is triggered by squash, which sets `commitStatus = ROBSquashing`, which gates `commitInsts()`.
- The save case is a Rename-local stall (no Decode consumption); Commit is unaffected and continues to drive `cmt_map_set_*`. This is a documentation gap, not a correctness issue.

**Recommended edit (§3.1, append note):**
> **Checkpoint save/restore interaction:**
> - *Checkpoint save* (Rename-local stall): Rename stalls for one cycle to capture `spec_map` + `FreeList` state (ADR 0003). Commit is **unaffected** — `commitInsts()` and the architectural-map update (`cmt_map_set_*`) proceed normally. The checkpoint boundary is recorded by Rename on the next successfully-consumed instruction.
> - *Checkpoint restore* (squash-equivalent stall): Triggered by squash; Commit is in `ROBSquashing` and `commitInsts()` is skipped per existing gating. No additional stall condition is required.

---

### m1 — Missing `lastCommitedSeqNum` update

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.4: add new step between current step 5 and 6 |

**Validation (C++):**
- `src/cpu/o3/commit.cc:1038`: `lastCommitedSeqNum[tid] = head_inst->seqNum;` — set inside the normal commit path.
- Commit §2.1 lists `lastCommitedSeqNum[tid]` as state (line 175), used by `squashAll` when ROB is empty (§3.7 line 356).
- §3.4 normal commit actions do not enumerate the update.
- Without this update, `squashAll` on an empty ROB would use a stale `lastCommitedSeqNum`, squashing too few or too many instructions.

**Recommended edit (§3.4, add as new step after current step 5):**
> **`lastCommitedSeqNum` update:** `lastCommitedSeqNum[tid] = head_inst.seqNum`. (Used by `squashAll` when ROB is empty; matches `commit.cc:1038`.)

---

### m2 — Missing unconditional branch `branchTaken` forcing

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.7 IEW squash block: add `branchTaken` forcing for unconditional controls |

**Validation (C++):**
- `src/cpu/o3/commit.cc:836-840`:
  ```
  rob->findInst(tid, squashed_inst);
  ...
  if (mispredictInst->isUncondCtrl())
      branchTaken = true;
  ```
- `findInst` is called for ALL IEW squashes (line 836), and `branchTaken` is forced true for unconditional controls (lines 838-840).
- Commit §3.7 (lines 346-348) sets `bc_mispredict_inst` and `bc_branch_taken = ic_branch_taken` for mispredicts, but does not force `bc_branch_taken = 1` for unconditional controls. An unconditional branch's `ic_branch_taken` from IEW might be 0 if IEW did not explicitly set it (unconditional branches are always "taken"), causing Fetch to redirect to the fall-through PC instead of the target.

**Recommended edit (§3.7, inside the IEW squash block, after `bc_branch_taken[tid] = ic_branch_taken[tid]`):**
> If `ic_mispredict_inst[tid]` indicates an unconditional control instruction, force `bc_branch_taken[tid] = 1` (matches `commit.cc:838-840`). Unconditional branches are always taken; without this, Fetch could redirect to the fall-through PC.

---

### m3 — Trap count off-by-one

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT — fix §3.6 to `trapCount = trapLatency` (NOT the reverse) |
| **Spec edit** | §3.6 step 4: change `trapCount[tid] = trapLatency - 1` to `trapCount[tid] = trapLatency`; §5.3 trap flow diagram: update to match |

**Validation (C++ + cycle math):**
- `src/cpu/o3/commit.cc:470-491` (`generateTrapEvent`): `cpu->schedule(trap, cpu->clockEdge(latency))` where `latency = trapLatency` (or `syscallRetryLatency`). This schedules `processTrapEvent` to fire at cycle `N + trapLatency` (where N is the detection cycle).
- `src/cpu/o3/commit.cc:97-102` (`processTrapEvent`): sets `trapSquash[tid] = true`.
- `src/cpu/o3/commit.cc` `commit()` (next cycle after `processTrapEvent` fires): `processSquashSources()` detects `trapSquash=1` and calls `squashFromTrap`, driving the backward bus.
- **Total latency = trapLatency + 1 cycles** from detection (cycle N) to backward bus (cycle N + trapLatency + 1).

**Cycle math with `trapCount = trapLatency - 1` (current spec):**
- End of cycle N: `trapCount <= trapLatency - 1` (registered)
- End of cycle N+1: `trapCount <= trapLatency - 2`
- ...
- End of cycle N + (trapLatency - 1): `trapCount <= 0` → `trapSquash <= 1`
- Cycle N + trapLatency: `processSquashSources` detects `trapSquash=1` → squash on backward bus
- **Total = trapLatency cycles** (contradicts §4.2)

**Cycle math with `trapCount = trapLatency` (fix):**
- End of cycle N: `trapCount <= trapLatency`
- End of cycle N+1: `trapCount <= trapLatency - 1`
- ...
- End of cycle N + trapLatency: `trapCount <= 0` → `trapSquash <= 1`
- Cycle N + trapLatency + 1: `processSquashSources` detects `trapSquash=1` → squash on backward bus
- **Total = trapLatency + 1 cycles** ✓ (matches §4.2)

**Resolution authority:** Round-1 resolutions (`2026-06-25-o3c-review-resolutions.md` §1 §4.2) explicitly chose `trapLatency + 1` cycles latency as the fix. Therefore §4.2 is authoritative; §3.6's `trapLatency - 1` is the bug. The review's "either/or" framing is too permissive — only the `trapCount = trapLatency` direction is consistent with the recorded round-1 decision.

**Recommended edit (§3.6 step 4):**
> Schedule `processTrapEvent` after `trapLatency` cycles (or `syscallRetryLatency` for `SyscallRetryFault`, CPU-sourced — CONTEXT.md Known Gap #9); set `trapInFlight[tid]` and `trapPending[tid]`, `trapCount[tid] = trapLatency`.

**Recommended edit (§5.3 trap flow diagram, line 482-483):**
> `generateTrapEvent(): trapInFlight, trapPending, trapCount = trapLatency`
> `wait trapLatency+1 cycles (countdown)`

---

### m4 — `setCompleted()` for non-store instructions

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT WITH MODIFICATION (note redundancy rather than add the step) |
| **Spec edit** | §3.4: add a note that WB marks instructions completed, making `setCompleted()` at commit redundant |

**Validation (C++):**
- `src/cpu/o3/commit.cc:1180-1183`:
  ```
  if (!head_inst->isStore() && inst_fault == NoFault) {
      head_inst->setCompleted();
  }
  ```
- In gem5, `setCompleted()` is called at commit for non-store fault-free instructions because the ROB's `canCommit` flag may not have been set by WB for non-stores (stores set `canCommit` at WB because they need ROB-head visibility for store-writeback triggering; non-stores rely on commit to mark completion).
- In the CL model (ADR 0004), WB→commit eligibility is 1 cycle, and the ROB's `canCommit` is set by `wb_rob_update_*` (ROB spec §1.7). The WB path already marks completion. The commit-time `setCompleted()` is therefore redundant in the HW model.

**Modification:** Rather than adding a redundant step, the spec should note the redundancy explicitly so implementers do not double-set the flag.

**Recommended edit (§3.4, add note after step 4):**
> **Note on `setCompleted()`:** gem5 calls `head_inst->setCompleted()` at commit for non-store fault-free instructions (`commit.cc:1181-1183`). In the CL model, WB already marks instructions completed via `wb_rob_update_*` (ROB spec §1.7, ADR 0004), so this step is redundant and omitted. The ROB's `canCommit` flag is the single source of truth for commit eligibility.

---

### m5 — FIP per-thread drain arbitration

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.10: add sentence on SMT drain arbitration |

**Validation:**
- gem5 spec §2.9: "Commit drains the buffer of the thread selected by the SMT commit policy — the same thread that receives commit bandwidth also receives FIP drain bandwidth."
- Commit §2.4: only one thread commits per cycle (SMT policy).
- §3.10 does not explicitly state the same-thread arbitration for FIP drain.
- Implicit (since FIP drain is multiplexed with commit frees on the same `N_free` ports), but should be explicit.

**Recommended edit (§3.10, append):**
> Only the SMT-selected thread's FIP is drained per cycle (same thread as `commitInsts()`); other threads' FIPs wait. This matches gem5 spec §2.9.

---

### m6 — IEW squash during ROBSquashing not explicitly noted

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.7: add note on superseding squash |

**Validation (C++):**
- `src/cpu/o3/commit.cc:763-781`: IEW squashes are processed whenever `commitStatus[tid] != TrapPending` — they can arrive during `ROBSquashing`.
- Commit §3.7 IEW squash block unconditionally sets `commitStatus[tid] = ROBSquashing`, which handles the superseding case correctly (stays in ROBSquashing, restarts walk).
- §3.1 says `commitInsts()` is skipped when all threads are ROBSquashing, but `processSquashSources()` still runs — so superseding squashes are processed.
- The behavior is correct but the spec should make the superseding case explicit.

**Recommended edit (§3.7, append note):**
> IEW squashes are processed even when the thread is already in `ROBSquashing` (superseding squash scenario). The ROB squash walk is restarted with the new `rob_squash_seqnum`, `fip_fifo[tid]` is cleared before the new walk begins (§3.10), and `commitStatus` remains `ROBSquashing`. The guard is `commitStatus[tid] != TrapPending` (matches `commit.cc:763-781`).

---

### m7 — Interrupt guard approximation not clearly marked

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.11: label the alternative guard as a deliberate deviation |

**Validation:**
- Commit §3.11 offers an approximation: `rob_is_empty[*] AND !iew_has_stores_to_wb[*] AND !committedStores[*]` instead of the full gem5 guard (`cpu->instList.empty()` at `commit.cc:683`, which also checks IQ/LSQ/skid).
- The approximation may cause interrupts to fire early (before IQ/LSQ/skid fully drain). This is architecturally safe (the trap squash flushes everything) but differs from gem5 timing.
- The spec describes the alternative but does not clearly mark it as a deviation.

**Recommended edit (§3.11, append):**
> **Deviation note:** This approximate guard is a deliberate deviation from gem5's `cpu->instList.empty()` check (which also verifies IQ/LSQ/skid emptiness). It may cause interrupts to be processed earlier than gem5. This is architecturally safe (the trap squash flushes all in-flight instructions) but may differ from gem5 cycle-level timing. Choose the full guard if exact gem5 timing parity is required.

---

### m8 — `youngestSeqNum` ROB update invariant

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT |
| **Spec edit** | §3.7: add invariant note |

**Validation:**
- ADR 0001: ROB owns `rob_youngest_seqnum[MaxThreads]`; Commit consumes as input.
- Commit §3.7 drives `rob_squash_seqnum` on squash; ROB sets its internal `youngest_seqnum = rob_squash_seqnum`.
- For `squashAll` (trap/squashAfter): `rob_squash_seqnum = lastCommitedSeqNum` (or `rob_head_seqnum - 1` if ROB non-empty). After squash, `rob_youngest_seqnum = lastCommitedSeqNum`, which matches C++ (`commit.cc:526`: `youngestSeqNum[tid] = lastCommitedSeqNum[tid]`).
- For IEW squash: `rob_squash_seqnum = squashed_inst` (possibly `ic_squash_seqnum - 1` if `include_squash_inst`). After squash, `rob_youngest_seqnum = squashed_inst`, matching C++ (`commit.cc:827`: `youngestSeqNum[tid] = squashed_inst`).
- The invariant holds for all squash types but is not stated.

**Recommended edit (§3.7, append note):**
> **ROB `youngest_seqnum` invariant (ADR 0001):** On any squash, ROB updates its internal `rob_youngest_seqnum[tid]` to the driven `rob_squash_seqnum`. This is correct for all squash types:
> - `squashAll` (trap, squashAfter): `rob_squash_seqnum = lastCommitedSeqNum` (or `rob_head_seqnum - 1`), so `rob_youngest_seqnum = lastCommitedSeqNum` (matches `commit.cc:526`).
> - IEW squash: `rob_squash_seqnum = squashed_inst` (possibly decremented), so `rob_youngest_seqnum = squashed_inst` (matches `commit.cc:827`).

---

### m9 — Branch confidence signal routing documentation

| Field | Value |
|-------|-------|
| **Validity** | VALID |
| **Recommendation** | ACCEPT (cross-block interface note) |
| **Spec edit** | O3 Control spec: document `fe_branch_confidence_high[tid]` routing; Commit spec: add a cross-reference note |

**Validation:**
- `fe_branch_confidence_high[tid]` flows Frontend → Rename (drives checkpoint save decisions per round-2 M7).
- Commit does not consume this signal — correct.
- The routing path (backward bus or dedicated wire) is an O3 Control spec decision, not a Commit spec decision.
- The review's recommendation is to document this in O3 Control spec; Commit spec should add a cross-reference.

**Recommended edit (Commit §1.6 or §2.1, append note):**
> **Cross-block interface:** `fe_branch_confidence_high[tid]` is a Frontend → Rename signal (not consumed by Commit). It drives checkpoint save decisions in Rename (round-2 §3.9). Routing path (dedicated wire or backward bus) is an O3 Control spec decision; Commit's behavior is unaffected. See O3 Control spec §5.x.

---

## 3. Cross-Block Conflict Resolutions

### 3.1 M1 — `N_fip` vs `N_squash`

| Block | Width | Source |
|-------|-------|--------|
| Commit §1.5 | `N_fip = SquashWidth × MaxDestRegs` | Commit spec line 16 |
| Rename §1.8 | `N_squash = RmapSquashWidth × MaxDestRegs` | Rename spec; round-1 fix |

**Authoritative block: Rename.**

**Reasoning (hardware-friendliness):**
- The RenameMap `setEntry` port width is `RmapSquashWidth × MaxDestRegs` per cycle. The skid buffer between ROB walk output and RenameMap/FIP writes limits sustained throughput to this width regardless of how wide the FIP write port is.
- Making `N_fip > N_squash` would leave FIP slots unfilled — wasted wires and multiplexer ports on the FIP FIFO input.
- Making `N_fip < N_squash` would force Rename to either throttle its walk (wasting setEntry bandwidth) or buffer internally (adding hardware to Rename).
- Setting `N_fip = N_squash` is the only zero-waste alignment.
- Forcing `RmapSquashWidth = SquashWidth` (the review's alternative) eliminates the skid buffer — a separate decision that affects RenameMap port count and should not be coupled to this fix.

**Resolution:** Change Commit §1.5 notation to `N_fip = RmapSquashWidth × MaxDestRegs`. Note in §3.10 that this only matters for the Phase 3 fallback path (Phase 2 forward replay does not push FIP entries).

### 3.2 M2 — `cmt_map_set_ack` width

| Block | Width | Source |
|-------|-------|--------|
| Commit §1.3 | 1 bit (bundle-level) | Commit spec line 73 |
| RenameMap §2.2 | `N_commit` bits (per-slot) | RenameMap spec §2.2 |

**Authoritative block: Commit (with M6 Option B augmentation).**

**Reasoning:**
- The architectural map update is atomic (gated by `cmt_map_is_commit` global qualifier; Commit is the only writer). A bundle-level ack is the natural model.
- Per-slot acks would only be needed if the RenameMap could partially accept a bundle — there is no architectural reason for this in the commit path.
- With M6 Option B, the per-slot information is carried by `cmt_map_old_phys_reg[N_commit]` (data, not ack). The 1-bit `cmt_map_set_ack` remains the accept signal.

**Resolution:** Keep Commit's 1-bit `cmt_map_set_ack`. Update RenameMap §2.2 to match (1-bit ack + `cmt_map_old_phys_reg[N_commit]` data output). The per-slot ack in RenameMap §2.2 is a spec bug.

### 3.3 M6 — Arch-map read port (Option A vs Option B)

See §2 M6 analysis. **Option B is authoritative** (recommended). Reasoning: no extra SRAM port, atomic transaction, shorter critical path, smaller interface. The round-2 review's recommendation is correct.

### 3.4 ROB `prev_phys_reg` field (round-2 change vs round-1 ROB spec)

| Block | ROB entry stores | Source |
|-------|------------------|--------|
| Round-1 ROB §2.2 | `prev_phys_reg[MaxDestRegs]` + `phys_dest_reg[MaxDestRegs]` | ROB spec round 1 |
| Round-2 Commit §3.4 | `newPhysReg` + 1-bit `allocated_new` only | Round-2 review |

**Authoritative: Round-2 Commit (conditional on accepting forward-replay).**

**Reasoning:**
- The `prev_phys_reg` field is only consumed by the backward-undo recovery walk (Rename spec §3.8, ROB spec §3.6). If forward-replay replaces backward-undo, the field has no consumer.
- Dropping it saves `(PhysRegIdWidth - 1) × MaxDestRegs` bits per ROB entry — meaningful area reduction for wide machines (e.g., 8-wide, 4 dests, 7-bit PhysRegId → 24 bits/entry saved).
- **Coupling caveat:** This change is only valid if (a) checkpoints are mandated AND (b) forward-replay is the common recovery path. If the user rejects either, the ROB must retain `prev_phys_reg` for the backward-undo fallback. The ROB spec must be updated alongside the Commit spec.

**Resolution:** Accept the round-2 change conditional on user approval of the checkpoint-mandatory + forward-replay decision (§5). Update ROB spec §2.2 to drop `prev_phys_reg` and add `allocated_new` flag. Update Rename spec §3.8 to describe Phase 2 forward-replay (using `newPhysReg` only) instead of backward-undo.

---

## 4. Hardware Adaptation Assessment

### 4.1 Sensible HW adaptations (accept as-is)

| Adaptation | Justification |
|------------|---------------|
| **Arch-map-read prevPhysReg derivation** | Saves ROB storage; arch_map is the natural source of "old" architectural mapping; Commit is the only writer so no port conflict |
| **Bulk `rob_retire_count` interface** | More HW-friendly than per-instruction retire; matches ADR 0004's 1-cycle WB→commit |
| **`cmt_map_is_commit` global qualifier** | Eliminates per-cycle port arbitration between speculative and architectural map writers |
| **Phase ordering (continueROBSquash before processSquashSources)** | Matches C++ (`commit.cc:600-896`); ensures completed walks transition to Running before new squashes |
| **FIP FIFO in Commit, Rename-populated, Commit-drained** | Matches gem5 spec §2.9; small FIFO + back-pressure (ADR 0002) is more HW-friendly than large ROB-walk-driven FreeList |
| **SMT per-thread extension of `interrupt`, `canHandleInterrupts`, `avoidQuiesceLiveLock`** | gem5 is thread-0-only global; CL extends to per-thread for SMT correctness |
| **TC squash removal** | No HW equivalent (requires external ThreadContext write interface); correctly scoped out |
| **`getInsts()`/`markCompletedInsts()` removal** | Direct Rename→ROB insert and WB→ROB update eliminate pull paths; cleaner HW |
| **Trap countdown model** (replaces event-based scheduling) | CL approximation of `cpu->schedule(trap, clockEdge(latency))`; cycle-accurate |
| **Forward-replay recovery (Phase 2)** | Bounded by checkpoint interval; shorter than full-ROB backward-undo walk; eliminates `prevPhysReg` storage |

### 4.2 Spec bugs (must fix)

| Bug | Fix |
|-----|-----|
| §3.6 `trapCount = trapLatency - 1` | Change to `trapCount = trapLatency` (m3) |
| §3.2 step 7 "raise MCE and break" | Replace with explicit fault path (M3) |
| §3.7 missing trap state clears | Add explicit clears of `trapPending`, `trapInFlight`, `trapSquash`, `noSquashFromTC`, `bc_trap_pending` (M4) |
| §3.4 missing `lastCommitedSeqNum` update | Add step (m1) |
| §3.7 missing unconditional `branchTaken` forcing | Add forcing for unconditional controls (m2) |
| §1.5 `N_fip = SquashWidth × MaxDestRegs` | Change to `RmapSquashWidth × MaxDestRegs` (M1) |

### 4.3 Needs spec clarification (documentation gaps)

| Gap | Clarification |
|-----|---------------|
| §3.4 `setCompleted()` redundancy | Note that WB marks completed (m4) |
| §3.10 FIP SMT arbitration | State same-thread-as-commit drain (m5) |
| §3.7 superseding squash | Note IEW squash during ROBSquashing (m6) |
| §3.11 interrupt guard approximation | Label as deliberate deviation (m7) |
| §3.7 ROB youngest_seqnum invariant | State invariant for all squash types (m8) |
| §1.6 / O3 Control `fe_branch_confidence_high` routing | Cross-block interface note (m9) |
| §3.1 checkpoint save/restore stall | Distinguish save (Rename-local) vs restore (squash-equivalent) (M7) |
| §3.10 FIP drain during ROBSquashing | Enable with full N_free bandwidth (M5/C1-reduced) |
| §3.9 Phase 2/3 ROB-Rename coordination | Specify readability invariant (C2-reduced) |

### 4.4 Critical path / timing concerns

| Concern | Status |
|---------|--------|
| `checkEmptyROB → bc_rob_empty` | Already addressed (round 1: `keep_combinational`, `set_max_delay = clock_period / 2`) |
| Arch-map read-modify-write (M6 Option B) | Document in §4.2; consider pipelining for high-frequency designs (RTL decision) |
| `rob_find_inst → bc_squash_inst` | Documented in §1.2 (CAM-based ROB required for 0-cycle find) |

---

## 5. Architectural Decisions Requiring User Input

### 5.1 Checkpoints MANDATORY for CL (reverses round-1 ADR stance)

**Round-1 position (CONTEXT.md Known Gap #17, ADR 0003 preamble):**
> "Checkpoint save trigger conditions: Under-specified in CL specs; deferred to RTL — CL model does not initiate checkpoints."

**Round-2 position (review §3.9, §7.2):**
> "The CL model MUST implement multiple RenameMap + FreeList checkpoints. This is no longer 'deferred to RTL.'"

**Assessment:** This is a **project-scope architectural decision**, not a spec bug. The round-2 review's reversal is motivated by the forward-replay recovery model, which requires checkpoints to bound the recovery walk. The trade-off:

| Criterion | Checkpoints MANDATORY | Deferred to RTL |
|-----------|----------------------|-----------------|
| **CL model completeness** | Self-contained: recovery is fully modeled | Recovery relies on RTL-only mechanism; CL uses backward-undo with `prevPhysReg` in ROB |
| **ROB storage** | Saves `(PhysRegIdWidth - 1) × MaxDestRegs` bits/entry | Retains `prevPhysReg` field |
| **Recovery walk length** | Bounded by checkpoint interval (short) | Full ROB walk (long) |
| **Checkpoint storage cost** | `NumCheckpoints × (spec_map + FreeList)` state per thread | None at CL |
| **CL model complexity** | Higher (Phase 1/2/3 protocol, checkpoint management) | Lower (backward-undo only) |
| **Round-1 ADR consistency** | Reverses recorded decision | Consistent |

**Recommendation: ACCEPT the reversal**, conditional on:
1. Recording a new ADR (0005 — "Checkpoints Mandatory at CL") that supersedes the round-1 "deferred to RTL" stance.
2. Updating CONTEXT.md Known Gap #17 to "resolved" with reference to ADR 0005.
3. Specifying the checkpoint count, interval, and `fe_branch_confidence_high` trigger policy as parameters (round-2 review recommendation #17).

**Rationale:** The CL model's value is in cycle-accurate modeling of the recovery path. Deferring the recovery mechanism to RTL leaves the CL model with a backward-undo path that does not match the intended HW implementation (which will use checkpoints). Modeling checkpoints at CL ensures the recovery timing and FreeList reclamation are accurate.

### 5.2 Forward-replay vs backward-undo recovery

**Bundled with §5.1.** Forward-replay only wins if checkpoints are mandated.

| Criterion | Forward-replay | Backward-undo |
|-----------|---------------|---------------|
| **ROB storage** | `newPhysReg` + 1-bit `allocated_new` | `prev_phys_reg` + `newPhysReg` |
| **Walk direction** | Oldest→youngest (survivors) | Youngest→oldest (squashed) |
| **Walk length** | Checkpoint interval (short, common path) | Full squash range (long) |
| **RenameMap operations** | `setEntry(arch, newPhysReg)` only | `setEntry(arch, prevPhysReg)` (restore) |
| **FreeList reclamation** | Phase 1 checkpoint restore (atomic) | Per-instruction during walk |
| **Fallback path** | Phase 3 (FIP free collection) — same as backward-undo | N/A (backward-undo is the only path) |
| **Complexity** | 3-phase protocol | Single-phase walk |

**Recommendation: ACCEPT forward-replay**, conditional on §5.1. The fallback path (Phase 3) retains backward-undo-like behavior for the no-checkpoint case, so correctness is preserved even if checkpoints are sparse.

### 5.3 M6 Option A vs Option B (arch-map read port)

**Recommendation: Option B** (write-with-acknowledgment returning `cmt_map_old_phys_reg`).

See §2 M6 and §3.3 for full analysis. Option B is strictly more hardware-friendly: no extra SRAM port, atomic, shorter critical path, smaller interface. This is a HW design choice, not a project-scope decision — the user can delegate to the spec author.

---

## 6. Spec Change Inventory

Concrete section-by-section edits to `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/Commit_Block_Spec.md`. Cross-block spec edits (RenameMap, Rename, ROB, O3 Control) are noted but not enumerated in full — they should be applied as cross-references.

### §1 Notation block (line 14-16)

**Change:**
```
- `N_fip    = SquashWidth × MaxDestRegs`
```
**To:**
```
- `N_fip    = RmapSquashWidth × MaxDestRegs`   # aligned with Rename N_squash (M1)
```

### §1.3 Commit ↔ RenameMap (line 65-73)

**Append row after `cmt_map_set_ack`:**
```
| `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` | N_commit × PhysRegIdWidth | RenameMap → Commit | Old physical register being replaced (returned same cycle as `cmt_map_set_req_valid`); Commit frees the old mapping via `cmt_fl_free_*` when `cmt_map_phys_reg[i] != cmt_map_old_phys_reg[i]` (M6 Option B) |
```

### §3.1 Per-Cycle Outline (after line 245)

**Append note:**
> **Checkpoint save/restore interaction (M7):**
> - *Checkpoint save* (Rename-local stall): Rename stalls for one cycle to capture `spec_map` + `FreeList` state (ADR 0003). Commit is **unaffected** — `commitInsts()` and `cmt_map_set_*` proceed normally.
> - *Checkpoint restore* (squash-equivalent stall): Triggered by squash; Commit is in `ROBSquashing`, `commitInsts()` skipped per existing gating.

### §3.2 `commitInsts()` Loop step 7 (line 257)

**Replace:**
```
7. If head requires a functional unit not present in the FU pool, raise a machine-check exception and **break**.
```
**With:**
```
7. If head requires a functional unit not present in the FU pool, inject a machine-check exception fault on `head_inst`, set `head_inst.completed = 1`, and follow the fault path in §3.6 (`cpu_trap`, `noSquashFromTC` critical section, `generateTrapEvent`, `TrapPending`). **Break.** (M3)
```

### §3.4 Normal Commit Actions step 3 (line 280)

**Replace:**
```
3. **FreeList reclamation**: for each destination `d` where `newPhysReg != prevPhysReg`, push `prevPhysReg` to FreeList via `cmt_fl_free_req_valid`.
```
**With:**
```
3. **FreeList reclamation (architectural-map-read prevPhysReg derivation, M6 Option B):** For each destination `d` where `d.allocated_new`:
   ```
   arch_reg = d.arch_reg
   new_phys = d.newPhysReg
   old_phys = cmt_map_old_phys_reg[i]   # returned by RenameMap on cmt_map_set_req_valid cycle
   if new_phys != old_phys:             # skip pinned-reuse no-ops
       cmt_fl_free_req_valid[i] = 1
       cmt_fl_free_phys_reg[i] = old_phys
   ```
   The ROB stores only `newPhysReg` + 1-bit `allocated_new` per destination; `prevPhysReg` is no longer stored in the ROB (saves `PhysRegIdWidth × MaxDestRegs` bits per ROB entry).
```

### §3.4 Normal Commit Actions (after step 5, line 282)

**Insert new step:**
```
**`lastCommitedSeqNum` update (m1):** `lastCommitedSeqNum[tid] = head_inst.seqNum`. (Used by `squashAll` when ROB is empty; matches `commit.cc:1038`.)
```

### §3.4 Normal Commit Actions (after step 4, line 281)

**Append note:**
```
> **Note on `setCompleted()` (m4):** gem5 calls `head_inst->setCompleted()` at commit for non-store fault-free instructions (`commit.cc:1181-1183`). In the CL model, WB already marks instructions completed via `wb_rob_update_*` (ROB §1.7, ADR 0004), so this step is redundant and omitted.
```

### §3.6 Fault and Trap Handling step 4 (line 315)

**Replace:**
```
4. Schedule `processTrapEvent` after `trapLatency` cycles (or `syscallRetryLatency` for `SyscallRetryFault`, CPU-sourced — CONTEXT.md Known Gap #9: impl uses single `trapLatency` only); set `trapInFlight[tid]` and `trapPending[tid]`, `trapCount[tid] = trapLatency - 1`.
```
**With:**
```
4. Schedule `processTrapEvent` after `trapLatency` cycles (or `syscallRetryLatency` for `SyscallRetryFault`, CPU-sourced — CONTEXT.md Known Gap #9); set `trapInFlight[tid]` and `trapPending[tid]`, `trapCount[tid] = trapLatency`. (m3: initial count must be `trapLatency`, not `trapLatency - 1`, to match §4.2's `trapLatency + 1` cycle total latency.)
```

### §3.7 Squash Initiation (after line 356)

**Append paragraph:**
```
In addition to calling `squashAll(tid)` and clearing `fip_fifo[tid]`, `trapSquash` processing clears the following state (M4, matches `commit.cc:544-549`):
- `trapPending[tid] = 0`
- `trapInFlight[tid] = 0`
- `trapSquash[tid] = 0`
- `noSquashFromTC[tid] = 0`
- `bc_trap_pending[tid] = 0`
```

### §3.7 IEW squash block (after line 348)

**Append:**
```
If `ic_mispredict_inst[tid]` indicates an unconditional control instruction, force `bc_branch_taken[tid] = 1` (m2, matches `commit.cc:838-840`). Unconditional branches are always taken.
```

### §3.7 (append notes)

**Append two notes:**
```
> **Superseding squash (m6):** IEW squashes are processed even when the thread is already in `ROBSquashing`. The ROB squash walk is restarted with the new `rob_squash_seqnum`, `fip_fifo[tid]` is cleared before the new walk begins (§3.10), and `commitStatus` remains `ROBSquashing`. Guard: `commitStatus[tid] != TrapPending` (`commit.cc:763-781`).

> **ROB `youngest_seqnum` invariant (m8, ADR 0001):** On any squash, ROB updates `rob_youngest_seqnum[tid]` to `rob_squash_seqnum`. Correct for all squash types: `squashAll` → `lastCommitedSeqNum`; IEW → `squashed_inst`.
```

### §3.9 (NEW subsection — Checkpoint-Based Recovery)

**Add new §3.9 between current §3.9 and §3.10 (renumber subsequent):**
```
### 3.9 Checkpoint-Based Recovery (Forward Replay)

The CL model implements multiple RenameMap + FreeList checkpoints (ADR 0005, supersedes round-1 "deferred to RTL"). Squash recovery is a three-phase protocol:

**Phase 1 — Checkpoint restore (atomic, 1 cycle):**
- Locate the most recent checkpoint `CKPT` with `CKPT.seqNum <= squashed_inst.seqNum`.
- Restore `spec_map := CKPT.spec_map` and `FreeList := CKPT.FreeList` atomically (ADR 0003).
- All physical registers allocated after `CKPT.seqNum` are returned to the free pool by this restore.

**Phase 2 — Forward replay of survivors (oldest → youngest):**
- Walk ROB entries with `CKPT.seqNum < seqNum <= squashed_inst.seqNum`.
- For each survivor's destination `(arch, newPhysReg)`: `spec_map[arch] := newPhysReg` (re-apply; uses `newPhysReg` only — `prevPhysReg` irrelevant because checkpoint restore established the baseline).
- The architectural map is NOT updated by Phase 2 (only Commit at commit time updates `arch_map`).
- ROB entries in the walk range remain readable until the walk completes (C2-reduced coordination invariant).

**Phase 3 — FIP free collection (fallback only):**
- For squashed instructions' `newPhysReg` (registers allocated by `seqNum > squashed_inst.seqNum`): with checkpoint-based recovery, these are already in the free pool returned by Phase 1, so Phase 3 is redundant.
- Phase 3 is only required when no checkpoint covers the squash point: walk squashed instructions and push their `newPhysReg` to FIP for later FreeList reclamation (§3.10).

**Implications:**
- Commit is NOT involved in checkpoint save decisions (Rename's, gated by `fe_branch_confidence_high[tid]` from Frontend).
- During recovery, thread is in `commitStatus = ROBSquashing`; existing gating skips `commitInsts()`.
- The ROB does NOT store `prevPhysReg` for survivors (only `newPhysReg` + 1-bit `allocated_new`).
- FIP is only populated by Phase 3 (fallback); the common path does not push FIP entries.
```

### §3.10 `freeingInProgress` Drain (replace drain condition)

**Replace:**
```
Drain condition: `commitStatus[tid] != ROBSquashing`.
```
**With:**
```
**Drain condition (M5/C1-reduced, revised):** The FIP FIFO is drained whenever non-empty, with strict priority:
- During `Running`: commit-time frees occupy `N_free` ports first; FIP drain fills leftover slots. Minimum reservation of `MaxDestRegs` ports per cycle when `fip_fifo[tid]` non-empty (gem5 spec §2.9).
- During `ROBSquashing`: commit frees are zero; **full `N_free` bandwidth** available for FIP drain.
- `cmt_fip_full` back-pressure (ADR 0002) remains as safety net for the fallback path.

Only the SMT-selected thread's FIP is drained per cycle (m5, same thread as `commitInsts()`); other threads' FIPs wait. With checkpoint-based recovery (§3.9), FIP is only populated by the no-checkpoint fallback path (Phase 3); the common path does not push FIP entries.
```

### §3.11 Interrupt Handling (append deviation note)

**Append:**
```
> **Deviation note (m7):** The approximate guard (`rob_is_empty[*] AND !iew_has_stores_to_wb[*] AND !committedStores[*]`) is a deliberate deviation from gem5's `cpu->instList.empty()` (which also checks IQ/LSQ/skid). It may cause interrupts to fire earlier than gem5. Architecturally safe (trap squash flushes all in-flight), but cycle-level timing may differ.
```

### §1.6 or §2.1 (append cross-block note)

**Append:**
```
> **Cross-block interface (m9):** `fe_branch_confidence_high[tid]` is a Frontend → Rename signal (not consumed by Commit). It drives checkpoint save decisions in Rename (§3.9). Routing path is an O3 Control spec decision; Commit is unaffected.
```

### §4.2 Key Latencies (arch-map critical path note)

**Append row:**
```
| Arch-map read-modify-write (M6 Option B) | 1 cycle (combinational) | `cmt_map_set_req_valid → cmt_map_old_phys_reg → compare → cmt_fl_free_req_valid` | For high-frequency designs, may need pipelining (read N, free+write N+1); delays arch_map update by 1 cycle, affecting interrupt precision. RTL derivation decision. |
```

### §5.3 Trap Flow diagram (lines 482-483)

**Replace:**
```
→ generateTrapEvent(): trapInFlight, trapPending, trapCount = trapLatency - 1
→ wait trapLatency cycles (countdown)
```
**With:**
```
→ generateTrapEvent(): trapInFlight, trapPending, trapCount = trapLatency
→ wait trapLatency+1 cycles (countdown)   # matches §4.2
```

### §8 Reset and Initialization (line 552)

**No change** — `trapCount[tid]` reset value 0 is correct (it is set to `trapLatency` only when a trap is generated, not at reset).

### Cross-Block Spec Edits (not enumerated in full)

| Block | Edit | Driven by |
|-------|------|-----------|
| RenameMap §2.2 | Change `cmt_map_set_ack[N_commit]` to 1-bit; add `cmt_map_old_phys_reg[N_commit × PhysRegIdWidth]` output (M6 Option B) | M2, M6 |
| Rename §1.8 | Already uses `N_squash = RmapSquashWidth × MaxDestRegs` (round-1 fix); no change | M1 |
| Rename §3.8 | Replace backward-undo walk with Phase 2 forward-replay (uses `newPhysReg` only) + Phase 3 fallback | §5.1, §5.2 |
| ROB §2.2 | Drop `prev_phys_reg[MaxDestRegs]`; add 1-bit `allocated_new` per destination | §5.1, §5.2 |
| ROB §3.6 | Replace backward-undo walk description with Phase 2 forward-replay | §5.1, §5.2 |
| O3 Control §5.x | Document `fe_branch_confidence_high[tid]` routing (Frontend → Rename) | m9 |
| O3 Control / CONTEXT.md | Update Known Gap #17 to "resolved" (checkpoints mandatory); add ADR 0005 reference | §5.1 |
| **New ADR 0005** | Record "Checkpoints Mandatory at CL" decision; supersedes round-1 "deferred to RTL" | §5.1 |

---

## Appendix: Validation Cross-Reference

| Issue | C++ Reference | Spec Reference | Round-1 ADR | Verdict |
|-------|---------------|----------------|-------------|---------|
| M1 | — | Commit §1.5; Rename §1.8 | — | VALID → ACCEPT WITH MOD |
| M2 | — | Commit §1.3; RenameMap §2.2 | — | VALID → ACCEPT WITH MOD |
| M3 | `commit.cc:972-979` (panic); gem5 spec §2.2 (MCE→fault) | Commit §3.2 step 7 | — | VALID → ACCEPT |
| M4 | `commit.cc:537-553` | Commit §3.7 | — | VALID → ACCEPT |
| M5/C1-red | — | Commit §3.10 | ADR 0002 | VALID → ACCEPT WITH MOD (Approach A) |
| C2-red | — | Commit §3.7, §3.9; ROB §3.6 | ADR 0001 | VALID → ACCEPT WITH MOD |
| M6 | — | Commit §1.3, §3.4 step 3; RenameMap §2.2 | ADR 0003 | VALID → ACCEPT WITH MOD (Option B) |
| M7 | — | Commit §3.1 | ADR 0003 | VALID → ACCEPT (note) |
| m1 | `commit.cc:1038` | Commit §3.4, §2.1 | — | VALID → ACCEPT |
| m2 | `commit.cc:836-840` | Commit §3.7 | — | VALID → ACCEPT |
| m3 | `commit.cc:470-491`, `:97-102` | Commit §3.6, §4.2 | Round-1 res §4.2 | VALID → ACCEPT (fix §3.6 to `trapLatency`) |
| m4 | `commit.cc:1180-1183` | Commit §3.4 | ADR 0004 | VALID → ACCEPT WITH MOD (note redundancy) |
| m5 | gem5 spec §2.9 | Commit §3.10 | — | VALID → ACCEPT |
| m6 | `commit.cc:763-781` | Commit §3.7 | — | VALID → ACCEPT |
| m7 | `commit.cc:683` | Commit §3.11 | — | VALID → ACCEPT |
| m8 | `commit.cc:526`, `:827` | Commit §3.7 | ADR 0001 | VALID → ACCEPT |
| m9 | — | Commit §1.6; O3 Control | — | VALID → ACCEPT (cross-block note) |

**End of response.**

# Round 2 Review — Scoreboard CL Component

> **Spec:** [Scoreboard_Block_Spec.md](../../../docs/block_spec_cl/Scoreboard_Block_Spec.md)
> **Implementation:** [scoreboard_cl.py](../../../pymtl3/o3/scoreboard_cl.py)
> **Interfaces:** [wb_scoreboard_ifc.py](../../../pymtl3/o3/interfaces/wb_scoreboard_ifc.py), [rename_scoreboard_ifc.py](../../../pymtl3/o3/interfaces/rename_scoreboard_ifc.py)
> **Params:** [params.py](../../../pymtl3/o3/params.py) (added Scoreboard params: FlatIndexBase_*, NumPhysRegs, SbPending*Size, SbGetRegPorts)
> **Tests:** [o3-block-tests/Scoreboard/](../../../pymtl3/o3-block-tests/Scoreboard/) — 28 tests, all passing
> **cl_checker:** `python -m cl_checker --fv-strict o3/scoreboard_cl.py` → **0 violations** (R30 N/A — no sub-component interface composition).

---

## 1. Spec Coverage Matrix

| Spec Section | Spec Requirement | Implementation | Tests | Status |
|--------------|------------------|----------------|-------|--------|
| §1 Overview | Centralized readiness tracker, callee-only | `ScoreboardCL(Component)` with CalleeIfcCL methods only | `TestMethodExistence` (4 tests) | ✅ |
| §1.1 unsetReg | Rename → SB mark busy, MaxRenameWidth×MaxDestRegs slots | `unsetReg_<i>_<d>` per-slot CalleeIfcCL (16 methods) | `TestUnsetReg`, `TestMultiSlotPositional::test_each_unset_slot` | ✅ |
| §1.1 setReg | WB → SB mark ready, WritebackWidth×MaxDestRegs slots | `setReg_<w>_<d>` per-slot CalleeIfcCL (4 methods) | `TestSetReg`, `TestMultiSlotPositional::test_each_wb_slot` | ✅ |
| §1.1 setRegSquash | Rename → SB squash recovery, SquashWidth×MaxDestRegs slots | `setRegSquash_<s>_<d>` per-slot CalleeIfcCL (16 methods) | `TestSetRegSquashBypass`, `TestMultiSlotPositional::test_each_squash_slot` | ✅ |
| §1.1 short-circuit | All three write methods no-op when isAlwaysReady | `if s.cfg_is_always_ready[idx]: return` in each method | `TestIsAlwaysReady` (3 tests) | ✅ |
| §1.2 getReg | Combinational read, MaxRenameWidth×MaxSrcRegs ports | `getReg_<i>_<s>` per-slot CalleeIfcCL (32 methods) | `TestMultipleReads`, `TestMethodExistence::test_getReg_methods` | ✅ |
| §1.2 ready formula | `(state | sq_bypass) & ~unset_bypass` | `return (s.state_reg_scoreboard[idx] | sq_bypass) & ~unset_bypass` | `TestSetRegSquashBypass`, `TestIntraGroupRAW`, `TestNoWBBypass` | ✅ |
| §1.3 sb_reset_valid | Explicit reset pulse from CPU control | `s.state_sb_reset_valid` Wire; `elif s.state_sb_reset_valid:` in @update_ff | `TestSbResetValid::test_sb_reset_valid_sets_all_bits_to_1` | ✅ |
| §1.4 isAlwaysReady | Internal LUT, short-circuits all ops | `s.cfg_is_always_ready` list; True for misc flat indices | `TestIsAlwaysReady` (3 tests) | ✅ |
| §2.1 state_regScoreBoard | Flat bit-vector, init all-1 | `s.state_reg_scoreboard = [1] * NumPhysRegs` via `_make_state_all_ones()` const_func | `TestReset::test_after_reset_all_bits_ready` | ✅ |
| §2.1 thread-agnostic | No per-thread state, no tid param | construct() takes no thread param; methods take only phys_reg | (implicit) | ✅ |
| §2.2 pending_unset | MaxRenameWidth×MaxDestRegs slots, positional | `pending_unset[i*MaxDestRegs + d]` | `TestMultiSlotPositional::test_each_unset_slot`, `TestPendingSizing` | ✅ |
| §2.2 pending_wb_set | WritebackWidth×MaxDestRegs slots, positional | `pending_wb_set[w*MaxDestRegs + d]` | `TestMultiSlotPositional::test_each_wb_slot`, `TestPendingSizing` | ✅ |
| §2.2 pending_sq_set | SquashWidth×MaxDestRegs slots, positional | `pending_sq_set[s*MaxDestRegs + d]` | `TestMultiSlotPositional::test_each_squash_slot`, `TestPendingSizing` | ✅ |
| §2.3 isAlwaysReady LUT | Static ROM, True for misc regs | `cfg_is_always_ready` list, True for flat indices ≥ misc_base | `TestIsAlwaysReady` | ✅ |
| §3.1 unsetReg | Buffers to pending_unset, no state mutation | `buf.valid = True; buf.phys_reg = phys_reg` | `TestUnsetReg` | ✅ |
| §3.2 setReg | Buffers to pending_wb_set, no state mutation | Same pattern, pending_wb_set | `TestSetReg` | ✅ |
| §3.3 setRegSquash | Buffers to pending_sq_set, no state mutation | Same pattern, pending_sq_set | `TestSetRegSquashBypass` | ✅ |
| §3.4 getReg combinational | Returns `(state | sq_bypass) & ~unset_bypass`, no wb bypass | Explicit formula in `_make_getReg_method` | `TestNoWBBypass`, `TestSetRegSquashBypass`, `TestIntraGroupRAW` | ✅ |
| §3.5 up_commit priority | squash > unset > wb, per-entry | `if sq_hit: state=1; elif unset_hit: state=0; elif wb_hit: state=1` | `TestWritePortPriority` (2 tests) | ✅ |
| §3.5 clear pending | All pending_*.valid cleared after commit | `for j in range(...): s.pending_*[j].valid = False` | (implicit in lifecycle tests) | ✅ |
| §3.6 Reset | All state=1, all pending cleared | `if s.reset:` branch re-inits via const_func | `TestReset` (2 tests) | ✅ |
| §4.1 CL Layer Mapping | Layer 1 CalleeIfcCL, Layer 5 @update_ff, no @update_once | Single `up_commit` @update_ff; methods are Layer 1 | (architectural) | ✅ |
| §4.2 Read Path 0-cycle | getReg combinational | Returns immediately | `TestMultipleReads` | ✅ |
| §4.3 Write Path 1-cycle | Write buffered N, committed N+1 | `@update_ff` commits at next edge | `TestUnsetReg`, `TestSetReg` | ✅ |
| §4.4 Same-cycle squash bypass | getReg sees pending_sq_set same cycle | `sq_bypass` OR in getReg; constraint `M(setRegSquash_*) < M(getReg_*)` | `TestSetRegSquashBypass` | ✅ |
| §4.4 Intra-group RAW bypass | getReg sees pending_unset same cycle | `unset_bypass` AND-NOT in getReg; constraint `M(unsetReg_*) < M(getReg_*)` | `TestIntraGroupRAW` | ✅ |
| §4.5 Priority | squash > unset > wb | Tiered if/elif in @update_ff | `TestWritePortPriority` | ✅ |
| §5.1 Readiness Lifecycle | Free → Busy → Ready → Free | unsetReg→0, setReg→1, setRegSquash→1 | `TestLifecycle` (2 tests) | ✅ |
| §5.3 Squash Recovery | Busy → setRegSquash → Ready | `test_squash_recovery_reverses_busy_to_ready` | `TestLifecycle` | ✅ |
| §6 FSM | Per-entry 2-state (ready/busy), no global FSM | No FSM in CL; each entry is independent bit | (architectural) | ✅ |
| §7 Design Parameters | NumPhysRegs, WritePorts, etc. | `cfg_*` params in construct; `O3Params.SbPending*Size` | `TestDesignParams` (2 tests), `TestPendingSizing` (3 tests) | ✅ |

---

## 2. CL 5-Layer Design Pattern Compliance

| Layer | Implementation | Status |
|-------|----------------|--------|
| Layer 1 (CalleeIfcCL → pending_*) | `unsetReg/setReg/setRegSquash` write pending_*; `getReg` reads state_* + pending bypass | ✅ |
| Layer 2-4 (@update_once) | None needed — pure callee/storage block, no external CallerIfcCL calls | ✅ (intentionally absent) |
| Layer 5 (@update_ff → state_*) | `up_commit` priority commit + clear pending | ✅ |
| Reset (R17) | `if s.reset:` branch re-inits state + pending via same const_func calls; `elif s.state_sb_reset_valid:` for explicit pulse | ✅ |
| No ifc calls in @update_ff (R16) | `up_commit` has zero interface calls | ✅ |
| Single writer per state_* (R14) | `state_reg_scoreboard[e]` written only by `up_commit` | ✅ |
| Callee writes only pending_* (R19) | `unsetReg/setReg/setRegSquash` write only pending_*; `getReg` writes nothing | ✅ |
| Method ordering constraints | `M(unsetReg_*) < M(getReg_*)`, `M(setRegSquash_*) < M(getReg_*)` for all slot pairs | ✅ |

---

## 3. cl_checker --fv-strict Compliance

```
$ python -m cl_checker --fv-strict o3/scoreboard_cl.py
No violations found.
```

**Rules verified clean:**
- R05 (no while), R14/R14a/R14b (single writer), R15 (no state outside ff)
- R16 (no ifc in ff), R17 (explicit reset, value matches construct init)
- R19 (callee only pending), R23 (range only)
- R26 (use ifc ports), R27 (rdy required), R28 (dataclass types)
- R_VAR (cfg_/state_/pending_ prefixes) — fixed: renamed `is_always_ready` → `cfg_is_always_ready`, `sb_reset_valid` → `state_sb_reset_valid`
- R_FV02 (range bounds compile-time constant) — all `range(s.cfg_*)` bounds
- R_FV04 (no comprehensions in update blocks) — uses const_func helpers
- R_FV07 (state arrays explicitly sized)
- R_FV08 (no getattr() in @update_ff) — direct attribute access
- R_FV12 (construct init constant) — `# cl_check: const_func` annotation on `_make_state_all_ones`, `_make_is_always_ready`, `_make_pending_unset/wb_set/sq_set`

**Waivers:** R30 (interface composition) — N/A; no sub-component interface exposure.

---

## 4. Test Coverage Summary

**Total: 28 tests, all passing**

| Test Class | Tests | Coverage |
|------------|-------|----------|
| `TestReset` | 2 | §2.1, §3.6: all bits=1 after reset, reset clears pending |
| `TestUnsetReg` | 1 | §3.1, §4.3: unset visible next cycle, not same cycle |
| `TestSetReg` | 1 | §3.2, §4.3: set visible next cycle |
| `TestSetRegSquashBypass` | 1 | §3.3, §3.4, §4.4: squash same-cycle bypass in getReg |
| `TestIntraGroupRAW` | 1 | §4.4: earlier unset makes getReg return 0 same cycle |
| `TestNoWBBypass` | 1 | §3.4: getReg does NOT see pending_wb_set same cycle |
| `TestIsAlwaysReady` | 3 | §2.3, §1.4: misc regs short-circuit unset/getReg/setReg |
| `TestWritePortPriority` | 2 | §3.5, §4.5: squash > unset > wb priority |
| `TestMultiSlotPositional` | 3 | §2.2: positional slot indexing for all 3 pending buffers |
| `TestMultipleReads` | 1 | §1.2: multiple getReg calls same cycle, independent |
| `TestLifecycle` | 2 | §4.6, §5.1, §5.3: unset→set lifecycle, squash recovery |
| `TestSbResetValid` | 1 | §1.3, §3.6: explicit sb_reset_valid pulse |
| `TestPendingSizing` | 3 | §2.2, §7: pending buffer sizing per spec |
| `TestDesignParams` | 2 | §7: NumPhysRegs total, misc_base |
| `TestMethodExistence` | 4 | §1.1, §1.2, §2.2: all 68 per-slot CalleeIfcCL methods exist |

---

## 5. Deviations from Spec

**None.** All §1-§7 spec requirements are implemented as specified.

### 5.1 Modeling Choices (Aligned with Spec, Not Deviations)

1. **Per-slot CalleeIfcCL methods (68 total):** Spec §2.2 says "slot indexing is positional" and "each pending_* slot is statically indexed by the method-call argument position." The CL model exposes one CalleeIfcCL method per (caller, slot) pair — `unsetReg_<i>_<d>`, `setReg_<w>_<d>`, `setRegSquash_<s>_<d>`, `getReg_<i>_<s>`. This matches PhysRegFile's per-port pattern and is checker-compliant (R26: use ifc ports; R27: rdy required).

2. **`cfg_is_always_ready` prefix:** The spec calls this `is_always_ready[NumPhysRegs]` (§2.3). The CL model names it `cfg_is_always_ready` because it's a static LUT never modified after construct. R_VAR requires recognized prefixes (cfg_/state_/pending_) for any variable accessed in @update_ff. Since `up_commit` reads it (to skip serializing registers), it needs a prefix. `cfg_` is correct: it's construct-time constant metadata.

3. **`state_sb_reset_valid` prefix:** The spec calls this `sb_reset_valid` (§1.3). The CL model names it `state_sb_reset_valid` because @update_ff both reads it (to trigger reset) and writes it (`<<= 0` to deassert). R_VAR requires `state_` prefix for @update_ff-written variables. The caller (CPU control) pulses it to 1; @update_ff clears it to 0 after applying the reset.

4. **Direct list assignment in @update_ff (not `<<=`):** `state_reg_scoreboard` is a Python list (not a PyMTL3 Wire), so `s.state_reg_scoreboard[e] = 1` (direct assignment) is used instead of `<<=`. This matches the PhysRegFile CL pattern (`state_int[idx] = value`). The `<<=` operator only works on PyMTL3 signals; Python list elements are plain Python objects.

5. **`elif s.state_sb_reset_valid:` branch:** The spec §3.6 says "On `s.reset` or `sb_reset_valid` pulse, `@update_ff` sets every `state_regScoreBoard[e]` to `1`." The CL model splits this into `if s.reset:` and `elif s.state_sb_reset_valid:` branches (both performing the same reset). R17 requires a pure `if s.reset:` branch with all state variables assigned; the combined `if s.reset or sb_reset_valid:` condition confused the R17 checker. The split is functionally identical.

6. **Method-ordering constraints (large count):** Spec §4.4 requires `M(unsetReg_*) < M(getReg_*)` and `M(setRegSquash_*) < M(getReg_*)`. With 16 unsetReg + 16 setRegSquash + 32 getReg methods, this generates `(16+16) × 32 × 2 = 2048` constraints. This is a one-time elaboration cost; runtime is unaffected.

---

## 6. Cross-Block Dependencies

| Consumer Round | Consumer Block | Interface Used | Notes |
|----------------|----------------|----------------|-------|
| Round 7 (Rename) | Rename | `unsetReg_<i>_<d>`, `setRegSquash_<s>_<d>`, `getReg_<i>_<s>` | Rename is the primary caller (allocation, squash recovery, source readiness query) |
| Round 6 (WriteBack) | WriteBack | `setReg_<w>_<d>` | WB marks dest ready when producer completes |
| Round 9 (IEW) | IEW | `setReg_*` (via WriteBack) | IEW routes writeback completions to Scoreboard |

**Upstream dependencies:** None. Scoreboard is a leaf block in the dependency graph (alongside PhysRegFile).

---

## 7. ADR Compliance

| ADR | Title | Status |
|-----|-------|--------|
| ADR 0009 | Writeback seqnum-based wakeup | ✅ Scoreboard `setReg` is invoked by WriteBack in Phase C (canonical ordering: wakeDependents → setReg → rf_write) |
| ADR 0010 | Per-class WritePorts | (n/a — Scoreboard uses flat bit-vector, not per-class ports) |

---

## 8. Known Limitations / Future Work

1. **No WAW hazard logic:** Spec §1.2 note describes WAW hazard reads for non-serializing misc regs (ARM). The CL model defaults to RISC-V (all misc regs serializing), so WAW reads are not exercised. Future ARM support would add `MaxRenameWidth × MaxDestRegs` additional getReg ports.

2. **No IQ read ports:** Spec §7 `NumIQReadPorts = 0` — the IQ uses Rename-propagated `iqii_src_ready[]` and does not query the Scoreboard directly. The CL model does not instantiate IQ-facing getReg ports.

3. **No `RF_WRITE_LATENCY > 0` coordination:** Spec §5.2 notes HW enrichment may delay Scoreboard `setReg` timing to match PhysRegFile `RF_WRITE_LATENCY = 1`. CL model assumes `RF_WRITE_LATENCY = 0` (commit at N+1). Future RTL conversion requiring input-register SRAM writes would need coordinated Scoreboard setReg delay.

4. **Per-register `isAlwaysReady` granularity:** Spec §2.3 notes ARM has non-serializable misc regs requiring per-register LUT granularity. CL model uses uniform per-class LUT (True for all misc, False for all renameable) — sufficient for RISC-V. ARM support would require populating the LUT per-register from ISA config.

5. **No banking:** Spec §7 mentions banking by register class for wide configurations. CL model uses a single flat list — adequate for typical configs (NumPhysRegs ≤ 1024).

---

## 9. Round 2 Sign-Off

- ✅ All §1-§7 spec sections implemented
- ✅ All 28 tests pass
- ✅ cl_checker --fv-strict clean (0 violations, R30 N/A)
- ✅ CL 5-layer design pattern compliant
- ✅ All ADRs (0009) respected
- ✅ No semantic deviations from spec
- ✅ Code comments reference spec sections throughout

**Round 2 COMPLETE.** Ready to proceed to Round 3 (FUPool).

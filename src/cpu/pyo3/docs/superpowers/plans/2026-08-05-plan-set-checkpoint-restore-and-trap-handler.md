# Plan-Set: Checkpoint-Restore + Trap Handler Fixes

> **Date:** 2026-08-05
> **Phase:** Phase 2 - Fix A APPROVED, Fix B re-analysis in progress
> **Grill gate:** Fix A approved (move checkpoint_save after dispatch + phys reg leak handling + invariant assertion). Fix B re-analysis dispatched (IQ lazy squash mechanism investigation). Merge order: PARALLEL.
> **Analyzers:** analyzer-ckpt-restore-v2, analyzer-trap-handler-v2

---

## Cross-Fix Conflict Analysis

Both fixes touch `rename_cl.py` but in **different functions**:

| Fix | File | Function/Region | Lines |
|-----|------|-----------------|-------|
| Fix A (checkpoint-restore) | `rename_cl.py` | `up_rename()` - checkpoint_save call | ~1757-1793 |
| Fix A (checkpoint-restore) | `rename_map_cl.py` | (no change needed if mechanism is move-save) | - |
| Fix B (trap-handler) | `rename_cl.py` | squash recovery Phase 3 - sb_set filter | ~903-918 |
| Fix B secondary | `mem_iq_cl.py` | @update_ff section ordering 3c/3d | TBD |

**Conflict:** `rename_cl.py` is touched by both, but in different functions (no overlap).
**Merge order:** Fix A first (more targeted, lower risk), then Fix B (depends on a hard
decision - see below). Fix B's secondary `mem_iq_cl.py` change is independent.

---

## Fix A: Checkpoint-Restore Bug (sb/sh/sw/sd FAIL)

### Root Cause
`checkpoint_save` in `rename_cl.py:1772` is called BEFORE the `rename_to_iew.rdy()`
dispatch check at line 1919. When dispatch fails (IQ/IEW not ready), the checkpoint is
saved but the instruction is not dispatched. On retry, the instruction is re-renamed with
a new phys reg, and a SECOND checkpoint with the same seqnum but a stale spec_map is saved.
The CAM lookup (`>` comparison) finds the FIRST (stale) checkpoint, restoring wrong reg
mappings. The `bne` reads a stale `a4` value and takes the wrong path.

### Evidence
- JAL at 0x800001e4 (seqnum=491) renamed 3 times, creating 2 checkpoints (slot 32 with
  a4=P202, slot 33 with a4=P203)
- CAM restore found slot 32 (stale a4=P202) instead of slot 33 (correct a4=P203)
- `bne` at 0x800001f4 read stale a4(P202) -> taken to failure path
- Current result: FAIL exit=7 @ 582c (NOT timeout - code has been updated since handover)

### Proposed Mechanism
Move the `checkpoint_save` call to AFTER the `rename_to_iew.rdy()` dispatch check. If
dispatch fails, the checkpoint must NOT be saved. The checkpoint should only be saved when
the trigger instruction is successfully dispatched.

**Invariant restored:** "For each (tid, seqnum), there is at most one valid checkpoint, and
it corresponds to a successfully dispatched trigger instruction."

### STATUS: APPROVED BY USER
Mechanism: Move checkpoint_save after dispatch check. Also:
1. Verify and handle phys reg leak when dispatch fails after rename (allocated regs may be leaked if not tracked as prev_phys in subsequent successful rename).
2. Add assertion: freelist physical regs + renamed physical regs in current rename map should cover all available physical regs. Env-gated (BGE_DEBUG) or permanent invariant check.

### Spec Gap (FLAGGED)
ADR 0005 §3.9 specifies checkpoint_save should be after `rename_bundle` succeeds, but does
NOT specify it should be after dispatch succeeds. The spec doesn't address what happens
when dispatch fails after rename_bundle succeeds and checkpoint_save is called.

### Validation Tests
- rv64ui-p-sh, sb, sw, sd (all have same store-load-bne-check pattern)
- rv64ui-p-add, jal (regression)
- Block tests: Rename, ROB

---

## Fix B: Trap Handler Hang on CSR Illegal-Instruction Traps

### Root Cause
The trap itself fires correctly (mtvec redirect works, fetch resumes at the right PC). The
HANG is caused by a **lost-wakeup deadlock**: after the trap squash, the store's STD uop in
mem IQ has `pending_src_count=2` for two producers that have already committed, but the
wakeups never arrive. The scoreboard entries for the squashed instructions' destination
registers are never cleared because `setRegSquash` (sb_set) is only called for MISC
registers, not for renameable (integer/float) registers.

### Evidence
- `csrwi mnstatus, 8` at 0x800000e0 traps correctly (fault_code=2, redirect to mtvec=0x800000e4)
- Store at 0x800001a8 (seq=378) stuck at ROB head forever - STD uop has pending_src_count=2
- Both producers (seq=374, 375) already committed, but scoreboard never cleared their "in flight" bit
- `rename_cl.py:916`: `if arch_reg.reg_class == REG_CLASS_MISC:` - only MISC regs get sb_set
- Code comments at lines 908-915 acknowledge: "WORKAROUND REMOVED 2026-07-29... Spec-compliant
  misc-only filter causes rv64ui-p-and deadlock - root cause under investigation"

### STATUS: RE-ANALYSIS IN PROGRESS
User direction: Do NOT sb_set for squashed renameable regs. The IQ lazy squash mechanism should wake dependent instructions. New instructions entering IQ from frontend should be squashed by frontend. Analyze why existing mechanism is not working.

### Previous Proposal (REJECTED by user)
The squash recovery Phase 3 in `rename_cl.py` must call `setRegSquash` (sb_set) for ALL
destination physical registers of squashed instructions, not just MISC registers. Remove
the `if arch_reg.reg_class == REG_CLASS_MISC:` guard at line 916.

**Invariant restored:** "After any squash, every physical register allocated by a squashed
instruction must have its scoreboard entry cleared (marked 'ready')."

### Proposed Mechanism (SECONDARY - independent)
The `@update_ff` section ordering in `mem_iq_cl.py` should be changed so that `wb_wakeup`
processing (section 3d) runs BEFORE `fu_real_complete` deallocation (section 3c). This
ensures STA->STD propagation happens before the STA is deallocated. Alternatively, the
`fu_real_complete` deallocation should also propagate to the paired STD.

### HARD DECISION (needs user direction)
The code comments explicitly state that calling `sb_set` for ALL regs was previously a
workaround that **caused rv64ui-p-and deadlock**. It was removed on 2026-07-29 as
"spec-compliant." Re-enabling it may reintroduce the and deadlock.

**Options:**
1. **Re-enable sb_set for ALL regs** and accept potential rv64ui-p-and regression (investigate
   the "deeper bug" separately). The and deadlock may have been fixed by other changes since
   2026-07-29 (SRE->ROB migration, WriteBack prescan fix, etc.).
2. **Fix the "deeper bug" first** (rename map restore, FreeList recycling timing, or scoreboard
   same-cycle bypass), then re-enable sb_set for ALL regs.
3. **Use only the secondary fix** (mem_iq_cl.py section ordering) - more targeted, may avoid
   the sb_set issue entirely, but may not fully fix the lost-wakeup deadlock.
4. **Both primary + secondary** - fix sb_set AND mem_iq ordering for defense-in-depth.

### Spec Gap (FLAGGED)
The spec says "setRegSquash is redundant for renameable regs - FreeList handles readiness."
This is **incorrect** for the CL model: the FreeList handles physical register reclamation
but does NOT clear the scoreboard. The scoreboard's "in flight" bit is only cleared by
`sb_setReg` (at completion) or `setRegSquash` (during squash recovery).

### Validation Tests
- rv64ui-p-sh (with mnstatus trapped) - should no longer TIMEOUT
- rv64ui-p-add (regression - the test that deadlocked when sb_set was for all regs)
- rv64ui-p-bge, bne (branch/squash tests)
- Full rv64ui-p-* smoke suite
- Block tests: Rename, IQ, LSQ

---

## Dependency Graph

```
Fix A (checkpoint-restore) ──> sh/sb/sw/sd PASS (with mnstatus ALLOWED)
                                    │
Fix B (trap-handler) ────────> can trap mnstatus (no hang)
                                    │
Both fixes ──────────────────> sh/sb/sw/sd PASS + mnstatus trapped (matches Spike)
                                    │
                                    ├──> fence_i unblocked (Issue #2)
                                    └──> mnstatus trapping matches Spike gold trace
```

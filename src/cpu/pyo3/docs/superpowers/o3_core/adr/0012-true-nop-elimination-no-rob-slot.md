# ADR 0012: True-NOP elimination — no rename/ROB/IQ slot

**Status: Accepted (2026-08-14)**

**Context:** A "true NOP" — an instruction that writes no architectural register
(dest is x0), cannot fault, has no serialize-after, and is not control flow — is
architecturally invisible. The documented pipeline gives every decoded
instruction a slot: Decode pushes the record with `dr_valid=True`
(Decode_Block_Spec §3.2), Rename allocates a phys reg / ROB entry, and the ROB
entry is committed with `rob_insert_set_can_commit`/`rob_insert_set_executed`
(ROB_Block_Spec §1.1/§3.1 — "NOPs only; no WB update will arrive"). Until
2026-08-13 this cost a rename/ROB/IQ slot per NOP for no architectural effect.

**Decision:** Decode detects true NOPs and drops the record — it is still pushed
to the decode→rename buffer but with `dr_valid=False` (`decode_cl.py:1978-2015`),
so Rename skips the slot: the instruction is never renamed, never ROB-inserted,
never dispatched. The predicate:

```
is_true_nop =
    op_class ∈ {IntAlu, IntMult, IntDiv}   # NOT No_OpClass (illegal encodings)
    AND num_dests == 0                      # x0 dest already dropped upstream
    AND fault == 0                          # fd_inst_fault is int-typed: 0 = no fault
    AND not serialize_after
    AND not is_branch
    AND not is_return                       # MRET/SRET excluded: control flow
```

**Why (rationale):** a true NOP consumes issue bandwidth and a rename/ROB/IQ
slot while doing nothing; dropping it is free and matches real OoO cores
(NOP-elimination at decode). The predicate is deliberately narrow — every
exclusion is load-bearing: illegal encodings are `No_OpClass` (outside the
whitelist), so they still trap; `jal x0` / `csrrw x0` / `beq x0,x0` /
loads-into-x0 are excluded by their opClasses (DirectBranch / IprAccess /
CondBranch / MemRead); D9 fflags-dest FP ops keep `num_dests >= 1`; MRET/SRET
redirect PC to mepc/sepc — dropping them would make a trap handler unable to
return.

**Consequences / trade-offs:**
- **Seqnum gaps are safe by design:** ROB lookups are linear seqnum scans;
  commit PC advances from the next head entry's own `pc + inst_size` (not by
  summing sizes); `bc_done_seqnum` uses "≤ N" semantics; the squash walk is
  gap-tolerant. A dropped NOP leaves a seqnum gap that no consumer requires to
  be contiguous.
- **Committed-NOP semantics:** `nop` with a non-x0 dest is NOT dropped (it has
  a renameable dest and a WB update) — only the `num_dests == 0` case drops.
  The classic `addi x0, x0, 0` (`nop`) is `IntAlu ∧ num_dests==0 ∧ fault==0 ∧
  ¬serialize_after ∧ ¬branch ∧ ¬return` → dropped.
- **RTL conversion:** the elimination is a decode-stage predicate and a valid
  bit on the decode→rename record — synthesizable, no ROB-side change.
- Tracked: plan-set `2026-08-13` Part C Option B ("no ROB slot") recorded the
  intent; this ADR makes it a documented decision (it was previously "specified
  nowhere, forbidden nowhere").

**Alternative considered (rejected):** keep NOPs in the pipeline and let them
flow through the documented NOP path (ROB-insert `set_can_commit`/`set_executed`,
commit as usual). Rejected: wastes a rename/ROB/IQ slot and issue bandwidth on
every NOP for no architectural effect; the predicate cost is trivial.

# ADR 0031: Branch Cluster Own FU (pyisa Decoder opClass Change)

## Status

Accepted (grilling session 2026-07-12)

## Context

The IEW parent block's Branch cluster has **0 FUs** by default
([params.py#L376-L378](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/params.py#L376-L378)):

```python
FU_Branch = [
    ("BranchFU", [OpClass_IntAlu], 1, True, 0),  # 0 FUs (branches use Int cluster)
]
```

The comment says "branches use Int cluster" - this is because the pyisa
decoder assigns `opClass = "IntAluOp"` to branches (BEQ/BNE) and jumps
(JAL/JALR), shared with Int ALU
([params.py#L288](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/params.py#L288)):

```python
OpClass_IntAlu = "IntAluOp"  # Int ALU + branches + jumps (decoder)
```

Since both Int and Branch clusters support `OpClass_IntAlu`, and Int has
4 FUs while Branch has 0, branches always land on the Int cluster. The
Branch cluster wiring in IEWCL (`ro_branch`, `iq_issue_branch`,
`fu_operand_branch`, etc.) is dead code - it exists for spec completeness
but is never exercised.

The pyisa decoder DOES have a separate **`category = "BRANCH"`** field
(not opClass) used by `extract_results()` to dispatch to `_extract_branch`
([phase_executor.py#L1179](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/phase_executor.py#L1179)),
which correctly extracts `branch_taken` and `actual_target`. So the FUPool
**does correctly extract branch results** even though branches execute on
Int cluster FUs.

## Decision

**Give branches their own FU in the Branch cluster by changing the pyisa
decoder to assign a separate opClass for branches.**

### pyisa decoder changes

- BEQ/BNE: `opClass = "CondBranchOp"` (was `"IntAluOp"`)
- JAL/JALR: `opClass = "DirectBranchOp"` (was `"IntAluOp"`)
- Other Int ALU instructions (ADD, SUB, etc.): `opClass = "IntAluOp"`
  (unchanged)

### Branch cluster FU config changes

```python
FU_Branch = [
    ("BranchFU", [OpClass_CondBranch, OpClass_DirectBranch],
     1, True, 2),  # 2 BranchFUs (was 0)
]
```

### category field unchanged

The `category = "BRANCH"` field on the Instruction object is unchanged.
`extract_results()` still dispatches to `_extract_branch` based on
`category`, not `opClass`. The opClass is only used for FU allocation
(`getUnit`), not for result extraction.

### Cluster routing (op_class -> cluster) unchanged

The IQ cluster routing
([CONTEXT.md "Cluster routing"](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/CONTEXT.md))
already routes `BRANCH/JAL/JALR/SYSTEM_PRIV` to BranchIQ. This routing
uses `category`, not `opClass`. So no IQ routing change is needed.

## Consequences

- Branch cluster wiring in IEWCL (`ro_branch`, `iq_issue_branch`,
  `fu_operand_branch`, etc.) becomes LIVE (was dead code).
- Branch cluster FUPool (`fu_operand_branch`, `getUnit_branch`,
  `state_pipeline_branch`, etc.) becomes exercised.
- The Branch cluster has its own dedicated FUs, decoupling branch
  execution from Int ALU contention.
- pyisa decoder change affects ALL consumers of `inst.op_class` - must
  verify that `OpClass_CondBranch` and `OpClass_DirectBranch` are handled
  everywhere `OpClass_IntAlu` was handled for branches.
- The 3 mispredict E2E tests (BEQ/BNE/JAL) will exercise the Branch
  cluster instead of the Int cluster.

## Rationale

1. **Architectural correctness**: The Branch cluster exists in the spec
   for a reason - branches and jumps are semantically distinct from Int
   ALU operations. Giving them dedicated FUs matches the spec intent.
2. **Dead code elimination**: The Branch cluster wiring in IEWCL is
   currently dead code. Making it live ensures the wiring is tested and
   maintained.
3. **Testability**: The 3 mispredict E2E tests need a working Branch
   cluster to exercise the `branch_mispredict` -> `iew_to_commit` path
   through the intended datapath (Branch cluster FUPool -> WriteBack ->
   IEWControl), not through the Int cluster.
4. **opClass vs category separation**: The pyisa decoder already has a
   separate `category` field for result extraction. Using `opClass` for
   FU allocation and `category` for result extraction is the correct
   separation of concerns.
5. **Alternative rejected (keep branches on Int cluster)**: This would
   leave the Branch cluster as dead code and make the mispredict E2E
   tests exercise the Int cluster instead of the intended Branch cluster.
   The user explicitly wanted branches to have their own FU.

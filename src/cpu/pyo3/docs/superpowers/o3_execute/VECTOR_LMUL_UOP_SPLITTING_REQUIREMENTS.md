# Vector LMUL uop Splitting — Requirements (Deferred)

> **Status:** Deferred (not implemented in Round 3 FUPool CL)
> **Date:** 2026-07-05
> **Related:** [CONTEXT.md — Single VecBits per dest (no LMUL>1)](../CONTEXT.md), [FUPool_Block_Spec.md §6 Vector cluster](../../../block_spec_cl/FUPool_Block_Spec.md)

## Problem Statement

The current pyisa `compute()` returns a single `vec_result: VecBits` (VLEN-wide) per vector instruction. Phase C writes it to `get_dest_reg_idx(0)` only. This works for LMUL=1 (one architectural vector register → one physical vector register).

For LMUL > 1 (e.g., LMUL=2 → v0:v1 group), an architectural vector register group spans multiple physical vector registers. The current model cannot represent this — a single `VecBits` is VLEN-wide, but an LMUL=2 group is 2×VLEN-wide.

## Current Limitation

The Round 3 FUPool CL model treats each vector instruction as producing a single VLEN-wide `VecBits` written to a single physical vector register (`dest_vals[0] = vec_result.value`). LMUL > 1 is NOT supported. This is sufficient for the default VLEN=128 config where most ops are LMUL=1, but incorrect for workloads using LMUL=2/4/8.

## Proposed Approaches (Future Round)

### Option A: Decoder-level uop splitting

The decoder splits an LMUL>1 vector instruction into multiple LMUL=1 micro-ops (uops), each producing a single VecBits for one physical register of the group. The IQ issues each uop independently. FUPool processes each uop as a separate compute() call.

**Pros:**
- No change to pyisa `compute()` signature (still returns single VecBits).
- Matches gem5's micro-op approach for some complex instructions.
- Each uop is a simple single-dest instruction — FUPool handles it uniformly.

**Cons:**
- Increases instruction count (LMUL=8 → 8 uops per vector inst).
- IQ must track uop groups (for fault/commit semantics — all uops of one inst commit together).
- Rename must allocate consecutive physical registers for the group.

### Option B: List-of-VecBits Result type

Extend `VecAluVVResult` (and all VEC_* result dataclasses) to carry `vec_results: List[VecBits]` (one per physical register in the LMUL group). The extractor populates `dest_vals[0..LMUL-1]`.

**Pros:**
- Single instruction, single compute() call — no uop splitting.
- FUPool handles multi-dest naturally (arrayed `result_data[MaxDestRegs]`).

**Cons:**
- Requires changing all VEC_* Result dataclasses.
- Requires changing pyisa `compute()` to produce the list (significant parser/codegen change).
- `MaxDestRegs` must be ≥ max LMUL (LMUL=8 → 8 dest regs — exceeds current MaxDestRegs=2).

### Option C: Pack LMUL group into one wide dest

Pack the LMUL group into a single `MaxDataWidth`-wide `dest_vals[0]` (concatenate the VecBits values). FUPool→WriteBack carries one wide dest; WriteBack unpacks into multiple PhysRegFile writes.

**Pros:**
- No change to Result dataclasses.
- Single dest on the interface.

**Cons:**
- Requires `MaxDataWidth ≥ LMUL × VLEN` (LMUL=8, VLEN=128 → 1024 bits — very wide bus).
- WriteBack must understand LMUL to unpack — couples WriteBack to vector semantics.
- PhysRegFile `state_vec` array element width is VLEN, not LMUL×VLEN — WriteBack must split the wide write into multiple VLEN-wide writes.

## Recommendation

**Option A (decoder-level uop splitting)** is the most HW-friendly and matches the O3 pipeline's existing micro-op handling. It avoids changing pyisa `compute()` and keeps the FUPool interface uniform (single-dest per uop). The cost is increased instruction count, which is acceptable for a CL model (not a performance model).

## Deferred Items

- LMUL>1 vector instruction support
- VEC_LSU_* multi-element eff_addrs handling (per-element address list for vector load/store)
- Fault propagation for partial vector faults (e.g., element 3 of 8 faults)
- Vector mask register (v0) handling for masked operations

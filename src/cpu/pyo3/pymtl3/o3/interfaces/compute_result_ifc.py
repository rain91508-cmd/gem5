"""ComputeResult — the flat compute-result contract (seam S-B).

The execute seam's result contract. pyisa compute returns one
per-category Result dataclass (~40 shapes); the static bridge
returns the abi "results" fields for the class's category. Both
producers are normalized into this ONE flat dataclass — the union
of the abi result fields across all 30 abi categories (minus the
bridge-internal self_csr_* mirrors, which the bridge applies to
the snapshot itself) plus the vector-result fields the pyisa
extractors read (vec_result value, eff_addrs, vec store data).
Every field is defaulted; a producer sets only its category's
fields, exactly as the per-category Results do.

ExtractedResult is the model-side mirror of pyisa's
phase_dataclasses.ExtractedResult (same 10 fields, same
defaults), and extract_results() below is the dialect port of
pyisa's phase_executor extractors (the 36 per-category functions,
dispatched by category if/elif chain). pyisa keeps its own copy
for execute_phased (pyisa-internal); this port is the one the CL
model consumes, so FUPool reads declared fields instead of
probing an untyped namespace with getattr/hasattr. One
deliberate divergence from pyisa's shape (V-1 link 8, R2):
ExtractedResult carries an eleventh field, vec_dest_val -
pyisa's vec extractors place the vector result in
dest_vals[0], but dest_vals is the i64 scalar channel in
compiled land and cannot hold a VecValue there, so the five
vec extractors place the value in vec_dest_val instead and
dest_vals keeps only its scalar placeholder (see the field
note below).

Field notes:
  - dest_vals on ExtractedResult keeps pyisa's lengths: the
    extractors construct 1- or 2-element lists per category; the
    dataclass default is the fixed-2 [0, 0] (the WBInfo
    precedent in fu_complete_ifc.py). For the five vector
    categories the 1 element is a scalar placeholder (0): the
    vector value itself rides vec_dest_val, and FUPool's
    vec-dest copy arm consumes it from there.
  - vec_dest_val is the vector destination value (a VecValue,
    Int[VLEN] in compiled land), populated by the five vec
    extractors (VEC_ALU_VV / VEC_ALU_VX / VEC_MASK /
    VEC_WHOLE_REG_MOVE / VEC_SCALAR_MOVE) - the S-B split
    applied to the extraction, exactly as ComputeResult split
    vec_result out of the scalar result slots.
  - vec_result carries VecBits.value as a plain int (the
    extractors only ever read .value).
  - store_data is the scalar store datum; a vector store's
    datum list rides vec_store_data (the two pyisa Result
    shapes share the name with different types, so the flat
    contract splits them).
"""

from dataclasses import dataclass, field
from typing import List

# The flat contract's name for a full vector value (V-0):
# a plain int in Python land (VecBits.value - see the
# module docstring's field notes); the translator widens
# fields annotated with this alias to Int[VLEN] in
# compiled land, so a vector result wider than 64 bits
# is never truncated into an i64 field.
VecValue = int


@dataclass
class ComputeResult:
    """Flat union of every compute result field (see module doc)."""

    result_0: int = 0
    result_1: int = 0
    eff_addr: int = 0
    store_data: int = 0
    new_npc: int = 0
    branch_taken: bool = False
    new_csr_val: int = 0
    csr_num: int = 0
    flags: int = 0
    trap_detect: bool = False
    trap_type: int = 0
    trap_cause: int = 0
    fault_detect: bool = False
    fault_type: int = 0
    # SYSTEM_VSETVL
    new_vl: int = 0
    new_vtype: int = 0
    # ZCMP_STACK (pyisa-served; the static ABI flags the category
    # list_results and refuses it at covers()).
    stack_op: int = 0
    num_regs: int = 0
    mem_base: int = 0
    reg_list: List[int] = field(default_factory=list)
    reg_values: List[int] = field(default_factory=list)
    # Vector categories (VEC_ALU_VV served since V-0;
    # the remaining categories land with the (V) stages).
    vec_result: VecValue = 0
    eff_addrs: List[int] = field(default_factory=list)
    vec_store_data: List[int] = field(default_factory=list)
    # Per-element sizes for the vec-LSU categories (V-3a):
    # pyisa's Result carries elem_sizes beside eff_addrs;
    # declared here so the generated arms' assignment is a
    # field write, and FUPool's vec fire can read the
    # (uniform) element size from the ComputeResult.
    elem_sizes: List[int] = field(default_factory=list)


@dataclass
class ExtractedResult:
    """Flat, arrayed format consumed by FUPool/fu_complete.

    Mirror of pyisa's phase_dataclasses.ExtractedResult: each
    category's extractor populates the relevant fields; unused
    fields remain at their defaults. The one added field is
    vec_dest_val (V-1 link 8, R2): the vector destination
    value, split out of dest_vals because the scalar dest
    channel is i64 in compiled land (see the module
    docstring's field notes).
    """

    dest_vals: List[int] = field(default_factory=lambda: [0, 0])
    # The vector destination value (the five vec extractors);
    # dest_vals[0] is only its scalar placeholder there.
    vec_dest_val: VecValue = 0
    # The vsetvl state update (V-2.6): the SYSTEM_VSETVL
    # extractor copies ComputeResult.new_vl/new_vtype here;
    # FUPool turns them into the bundle's trap_updates pair.
    # (pyisa's own ExtractedResult does NOT carry these -- its
    # Phase C writer reads the Result directly; same divergence
    # pattern as vec_dest_val above.)
    new_vl: int = 0
    new_vtype: int = 0
    eff_addr: int = 0
    store_data: int = 0
    branch_taken: bool = False
    branch_mispredict: bool = False
    actual_target: int = 0
    fault_detect: bool = False
    fault_type: int = 0
    new_csr_val: int = 0
    # IEEE-754 FPU exception flags (NV/DZ/OF/UF/NX) raised by the
    # FPU compute; FUPool copies it to the completion bundle and
    # WriteBack OR-accrues it into fcsr.fflags.
    flags: int = 0


# ================================================================
# Result extractors — dialect port of pyisa phase_executor's
# per-category extractors, reading the flat ComputeResult.
# ================================================================


def _extract_int_alu_rr(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_int_alu_ri(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lui_auipc(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_int_alu_cm_mv(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_load(result):
    return ExtractedResult(
        eff_addr=result.eff_addr,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_store(result):
    return ExtractedResult(
        eff_addr=result.eff_addr,
        store_data=result.store_data,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_atomic(result):
    # rv64ua: the Phase-B result is eff_addr only — the RMW old
    # value is produced by the LSQ at LQ completion; result_0 is
    # present only on the Phase-B2/C result. On the flat contract
    # both producers default result_0 to 0, so the read is direct
    # (pyisa's extractor guards with getattr for the same reason).
    return ExtractedResult(
        dest_vals=[result.result_0],
        eff_addr=result.eff_addr,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_lsu_lr_sc(result):
    # rv64ua: same eff_addr/result_0 note as _extract_lsu_atomic.
    return ExtractedResult(
        dest_vals=[result.result_0],
        eff_addr=result.eff_addr,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_rr(result):
    # Forward IEEE-754 exception flags (NV/DZ/OF/UF/NX) from the
    # FPU result to ExtractedResult so FUPool can stamp the
    # completion bundle and WriteBack can OR-accrue into
    # fcsr.fflags.
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=result.flags,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_ri(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=result.flags,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_fma(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=result.flags,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_compare(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=result.flags,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_float_to_int(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=result.flags,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_int_to_float(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=result.flags,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_fpu_fli(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        flags=result.flags,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_branch(result):
    return ExtractedResult(
        branch_taken=result.branch_taken,
        actual_target=result.new_npc,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_jal(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        actual_target=result.new_npc,
        branch_taken=True,  # JAL is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_jalr(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        actual_target=result.new_npc,
        branch_taken=True,  # JALR is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_cj(result):
    return ExtractedResult(
        actual_target=result.new_npc,
        branch_taken=True,  # C_J is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_jump_cjr(result):
    return ExtractedResult(
        actual_target=result.new_npc,
        branch_taken=True,  # C_JR is unconditional - always taken
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_csr(result):
    # new_csr_val is the value to write to the CSR (rs1 for CSRRW,
    # computed for CSRRS/CSRRC). result_0 is the OLD CSR value for
    # rd. WriteBack must fire wb_csr_write(csr_num, new_csr_val),
    # NOT use result_data[0] (which is the old CSR value for the
    # rd register write).
    #
    # CSR legality (unimplemented CSRs like mnstatus 0x744 /
    # Smrnmi, privilege violations) is checked in the FUPool
    # dispatch via RiscvISA.validate_csr_access_for_prv — see
    # fu_pool_cl.py and FUPool_Block_Spec.md §2.4. The fault flags
    # are set on the result before this extractor runs; we just
    # propagate them.
    return ExtractedResult(
        dest_vals=[result.result_0],
        new_csr_val=result.new_csr_val,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_system_priv(result):
    """Extract SYSTEM_PRIV result.

    Two categories of SYSTEM_PRIV instructions:
    1. Real traps (ECALL/EBREAK/WFI): fault_detect=True, redirect
       to mtvec via Commit's trap path.
    2. Return-from-trap (MRET/SRET/MNRET): compute() sets
       new_npc=mepc/sepc (pre-read by ReadOperandBaseCL) and
       trap_detect=True (deprecated but signals
       return-from-trap). Propagate fault_detect=True with
       fault_type=0 so Commit's trap path calls cpu_trap for
       privilege switching (PRV = MPP, mstatus update).
       actual_target=new_npc so Commit's trap handler redirects
       the frontend to mepc/sepc.
    A return-from-trap is a TRAP ONLY (plan-set NEW PROBLEM 7,
    GRILL DECISION 5 Option A): no branch_taken — the frontend
    redirect happens at commit-time trap squash, like ECALL.
    Setting branch_taken=True here caused an IEW mispredict
    redirect AND a Commit trap on the same instruction → two
    same-SQ squash walks → ROB squash_seq double-free (FreeList
    DOUBLE-FREE DETECTED). Matches gem5 + pyisa ADR 0002 (MRET =
    unconditional trap via fault_detect only).
    Operand-dependent faults (illegal SRET from U-mode) are also
    forwarded.
    """
    # Return-from-trap: new_npc set by compute(), no
    # operand-dependent fault. fault_detect=True so Commit calls
    # cpu_trap (privilege switch). fault_type=0 signals
    # "return-from-trap" to Commit (redirect to mepc, not mtvec).
    # NO branch_taken — trap-only (frontend redirect at commit).
    if (not result.fault_detect) and result.new_npc != 0:
        return ExtractedResult(
            actual_target=result.new_npc,
            fault_detect=True,
            fault_type=0,
        )
    # Real trap or fault: propagate via fault_detect
    return ExtractedResult(
        actual_target=result.new_npc,
        fault_detect=result.fault_detect or result.trap_detect,
        fault_type=(
            result.fault_type
            if result.fault_detect
            else result.trap_cause if result.trap_detect else 0
        ),
    )


def _extract_system_fence(result):
    return ExtractedResult(
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_pseudo_op(result):
    return ExtractedResult()


def _extract_zcmp_stack(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        actual_target=result.new_npc,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_zcmp_mv(result):
    return ExtractedResult(
        dest_vals=[result.result_0, result.result_1],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_system_vsetvl(result):
    return ExtractedResult(
        dest_vals=[result.result_0],
        new_vl=result.new_vl,
        new_vtype=result.new_vtype,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_alu_vv(result):
    """Extract VEC_ALU_VV result: vec_result → vec_dest_val
    (dest_vals[0] is its scalar placeholder - V-1 link 8)."""
    return ExtractedResult(
        dest_vals=[0],
        vec_dest_val=result.vec_result,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_alu_vx(result):
    """Extract VEC_ALU_VX result: vec_result → vec_dest_val
    (dest_vals[0] is its scalar placeholder - V-1 link 8)."""
    return ExtractedResult(
        dest_vals=[0],
        vec_dest_val=result.vec_result,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_mask(result):
    """Extract VEC_MASK result: vec_result → vec_dest_val
    (dest_vals[0] is its scalar placeholder - V-1 link 8).

    VecMaskResult also carries an int_result (scalar mask
    reduction result) in pyisa, but the primary dest is the
    vector mask register (vec_result).
    """
    return ExtractedResult(
        dest_vals=[0],
        vec_dest_val=result.vec_result,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_whole_reg_move(result):
    """Extract VEC_WHOLE_REG_MOVE result: vec_result →
    vec_dest_val (dest_vals[0] is its scalar placeholder -
    V-1 link 8)."""
    return ExtractedResult(
        dest_vals=[0],
        vec_dest_val=result.vec_result,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_scalar_move(result):
    """Extract VEC_SCALAR_MOVE result: vec_result →
    vec_dest_val (dest_vals[0] is its scalar placeholder -
    V-1 link 8)."""
    return ExtractedResult(
        dest_vals=[0],
        vec_dest_val=result.vec_result,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_extract_to_scalar(result):
    """Extract VEC_EXTRACT_TO_SCALAR result: result_0 → dest_vals[0].

    This category writes to an integer register (result_0), not a
    vector register.
    """
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_lsu_unit_stride_load(result):
    """Extract VEC_LSU_UNIT_STRIDE_LOAD result.

    Vector loads produce a list of eff_addrs (one per element).
    The primary eff_addr for the LSQ is the first element's
    address (base + 0). The full eff_addrs list is carried on the
    pyisa Result dataclass (the LSQ reads it via the Instruction
    object reference for multi-element memory access); on the
    flat contract it rides ComputeResult.eff_addrs.
    """
    eff_addr = result.eff_addrs[0] if len(result.eff_addrs) > 0 else 0
    return ExtractedResult(
        eff_addr=eff_addr,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_lsu_unit_stride_store(result):
    """Extract VEC_LSU_UNIT_STRIDE_STORE result.

    Vector stores produce eff_addrs + store-data lists. The
    primary eff_addr is the first element's address;
    vec_store_data[0] is the first element's store data.
    """
    eff_addr = result.eff_addrs[0] if len(result.eff_addrs) > 0 else 0
    store_data = (
        result.vec_store_data[0] if len(result.vec_store_data) > 0 else 0
    )
    return ExtractedResult(
        eff_addr=eff_addr,
        store_data=store_data,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_vec_lsu_stub(result):
    """Extract VEC_LSU_STUB result: no dest data, just fault flags."""
    return ExtractedResult(
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def _extract_unknown(result):
    """Extract UNKNOWN result: the decoder-unknown class's
    whole execution semantics is its illegal-instruction
    fault, so the extraction carries the fault flags and
    nothing else (the vec-stub shape).  Without this arm the
    dispatch's all-default return would drop the fault the
    seam's contract arm produced."""
    return ExtractedResult(
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )


def extract_results(category, result):
    """Extract fu_complete fields from a flat ComputeResult.

    Args:
        category: Category string (e.g., 'INT_ALU_RR')
        result: ComputeResult

    Returns:
        ExtractedResult with populated fields. A category with no
        extractor yields the all-default ExtractedResult (pyisa's
        dispatch does the same).
    """
    if category == "INT_ALU_RR":
        return _extract_int_alu_rr(result)
    elif category == "INT_ALU_RI":
        return _extract_int_alu_ri(result)
    elif category == "INT_ALU_CM_MV":
        return _extract_int_alu_cm_mv(result)
    elif category == "LUI_AUIPC":
        return _extract_lui_auipc(result)
    elif category == "LSU_INT_LOAD":
        return _extract_lsu_load(result)
    elif category == "LSU_INT_STORE":
        return _extract_lsu_store(result)
    elif category == "LSU_FLOAT_LOAD":
        return _extract_lsu_load(result)
    elif category == "LSU_FLOAT_STORE":
        return _extract_lsu_store(result)
    elif category == "LSU_ATOMIC":
        return _extract_lsu_atomic(result)
    elif category == "LSU_LR_SC":
        return _extract_lsu_lr_sc(result)
    elif category == "FPU_RR":
        return _extract_fpu_rr(result)
    elif category == "FPU_RI":
        return _extract_fpu_ri(result)
    elif category == "FPU_FMA":
        return _extract_fpu_fma(result)
    elif category == "FPU_COMPARE":
        return _extract_fpu_compare(result)
    elif category == "FPU_FLOAT_TO_INT":
        return _extract_fpu_float_to_int(result)
    elif category == "FPU_INT_TO_FLOAT":
        return _extract_fpu_int_to_float(result)
    elif category == "FPU_FLI":
        return _extract_fpu_fli(result)
    elif category == "BRANCH":
        return _extract_branch(result)
    elif category == "JUMP_JAL":
        return _extract_jump_jal(result)
    elif category == "JUMP_JALR":
        return _extract_jump_jalr(result)
    elif category == "JUMP_CJ":
        return _extract_jump_cj(result)
    elif category == "JUMP_CJR":
        return _extract_jump_cjr(result)
    elif category == "CSR":
        return _extract_csr(result)
    elif category == "SYSTEM_PRIV":
        return _extract_system_priv(result)
    elif category == "SYSTEM_FENCE":
        return _extract_system_fence(result)
    elif category == "SYSTEM_FENCE_I":
        return _extract_system_fence(result)
    elif category == "SYSTEM_VSETVL":
        return _extract_system_vsetvl(result)
    elif category == "PSEUDO_OP":
        return _extract_pseudo_op(result)
    elif category == "ZCMP_STACK":
        return _extract_zcmp_stack(result)
    elif category == "ZCMP_MV":
        return _extract_zcmp_mv(result)
    elif category == "VEC_ALU_VV":
        return _extract_vec_alu_vv(result)
    elif category == "VEC_ALU_VX":
        return _extract_vec_alu_vx(result)
    elif category == "VEC_MASK":
        return _extract_vec_mask(result)
    elif category == "VEC_WHOLE_REG_MOVE":
        return _extract_vec_whole_reg_move(result)
    elif category == "VEC_SCALAR_MOVE":
        return _extract_vec_scalar_move(result)
    elif category == "VEC_EXTRACT_TO_SCALAR":
        return _extract_vec_extract_to_scalar(result)
    elif category == "VEC_LSU_UNIT_STRIDE_LOAD":
        return _extract_vec_lsu_unit_stride_load(result)
    elif category == "VEC_LSU_UNIT_STRIDE_STORE":
        return _extract_vec_lsu_unit_stride_store(result)
    elif category == "VEC_LSU_STUB":
        return _extract_vec_lsu_stub(result)
    elif category == "UNKNOWN":
        return _extract_unknown(result)
    return ExtractedResult()

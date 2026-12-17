"""cosim_aux - the compiled-core cosim auxiliary observer module.

Auxiliary code in the sense of the compiled-cosim architectural
rulings (2026-12-16): this module is compiled WITH the core by
the translator's generic auxiliary-observer hook arm (see
cosim_aux_manifest.json), but it is NOT part of the HW model -
no model code imports it, no PyMTL3 interface carries it, and
the model tree is untouched. The translator knows nothing in
this file; the manifest declares the hook sites and this
module's functions, and the arm inserts the calls.

What the module does: it is the compiled core's commit-record
producer. Hook sites at the model's own commit/writeback
points append fixed-shape records to a pending queue in the
module state; the host drains the queue through the arm's
word-stream protocol (cosim_aux_flatten / cosim_aux_word) and
the cosim driver's CompiledReadout assembles CLCommitRecords
from the stream, reusing cosim_cl_readout's assembly half.

Record kinds (the stream contract, shared with
tools/cosim/cosim_compiled.py):

  1 RETIRE (34 words): one per instruction Commit's retire
    walk retires (batch loop + the three single paths).
    seqnum, tid, prv (committed priv read in-tick at the
    retire point - probe P-1 of compiled_cosim_pricing.md),
    pc, inst_size, num_dests, per-dest (flat cls, flat idx,
    phys cls, phys idx, phys flat) x2, fault_valid,
    fault_code, fault_addr, fault_addr2, fault_inst,
    is_store, is_load, is_lr, is_sc, is_atomic, has_fflags,
    dest_fflags_val, trap_prv present + trap_prv,
    trap_mstatus, trap_vl present + trap_vl, trap_vtype.
  2 ENTRY (18 words): one per entry the ROB retire loop
    drops. seqnum, inst_word, trap present mask (14 bits over
    TRAP_WRITE_KEYS), trap values x14, squashed_only. Joined
    to RETIRE by seqnum driver-side; squashed_only payloads
    are discarded by the readout, as in the Python path.
  3 RFWRITE (3 words): WriteBack rf_write fire.
    owner seqnum, phys flat, value.
  4 FFLAGSWRITE (3 words): WriteBack fflags_write fire.
    owner seqnum, phys flat, value.
  5 WBWRITE (6 words): a CSRFile write-method call (the
    resolved pair) merged with the WriteBack wb_csr_write
    callsite stash (owner + raw pair). owner, tid, raw num,
    raw value, resolved num, resolved value. An emit with no
    stash carries owner -1 and is a driver-side invariant
    failure (WriteBack is the write port's only caller).
  6 TRAPWRITE (16 words): a CSRFile trap_write call's
    legalized slot. tid, present mask, values x14. Owner is
    assigned driver-side: the first record retired in the
    fire tick (the model's trap_write call sites are exactly
    the head-time trap paths and the batch-end vsetvl call).
  7 FPDIRTY (2 words): a CSRFile fp_dirty call's resolved
    (0x300, value). tid, value. Owner assigned driver-side:
    the youngest FLOAT/FFLAGS-dest member of the fire tick's
    retire batch (fallback: batch tail), replicating the
    Python readout's attribution rule.

The stream is a faithful transcript: every hook fire appends
exactly one record, in fire order, and flattening is the only
consumer. Nothing is filtered, merged, or dropped here - all
attribution and all C4 accounting live in the readout.
"""

from dataclasses import dataclass, field
from typing import List

from o3.interfaces.commit_rob_ifc import ROBHeadInst
from o3.interfaces.types import REG_CLASS_FFLAGS
from o3.rob_cl import ROBEntry

KIND_RETIRE = 1
KIND_ENTRY = 2
KIND_RFWRITE = 3
KIND_FFLAGSWRITE = 4
KIND_WBWRITE = 5
KIND_TRAPWRITE = 6
KIND_FPDIRTY = 7

RETIRE_WORDS = 34
ENTRY_WORDS = 18
WRITE_WORDS = 3
WB_WORDS = 6
TRAP_WORDS = 16
FPD_WORDS = 2


@dataclass
class CosimAuxState:
    kinds: List[int] = field(default_factory=list)
    retire: List[int] = field(default_factory=list)
    entry: List[int] = field(default_factory=list)
    writes: List[int] = field(default_factory=list)
    wb: List[int] = field(default_factory=list)
    trap: List[int] = field(default_factory=list)
    fpd: List[int] = field(default_factory=list)
    scratch: List[int] = field(default_factory=list)
    stash_valid: bool = False
    stash_owner: int = 0
    stash_tid: int = 0
    stash_raw_num: int = 0
    stash_raw_val: int = 0


def cosim_aux_new() -> CosimAuxState:
    return CosimAuxState()


COSIM_AUX: CosimAuxState = cosim_aux_new()


def cosim_aux_h1_retire(head: ROBHeadInst, tid: int, prv: int) -> None:
    st = COSIM_AUX
    st.kinds.append(KIND_RETIRE)
    h = st.retire
    h.append(head.robhi_seqnum)
    h.append(tid)
    h.append(prv)
    h.append(head.robhi_pc)
    h.append(head.robhi_inst_size)
    h.append(head.robhi_num_dests)
    for d in range(2):
        if d < head.robhi_num_dests:
            fr = head.robhi_flat_dest_reg[d]
            pr = head.robhi_phys_dest_reg[d]
            h.append(fr.reg_class)
            h.append(fr.index)
            h.append(pr.reg_class)
            h.append(pr.index)
            h.append(pr.flat_index)
        else:
            h.append(0)
            h.append(0)
            h.append(0)
            h.append(0)
            h.append(0)
    f = head.robhi_fault
    h.append(1 if f.fault_valid else 0)
    h.append(f.fault_code)
    h.append(f.fault_addr)
    h.append(f.fault_addr2)
    h.append(f.fault_inst)
    h.append(1 if head.robhi_is_store else 0)
    h.append(1 if head.robhi_is_load else 0)
    h.append(1 if head.robhi_is_lr else 0)
    h.append(1 if head.robhi_is_store_conditional else 0)
    h.append(1 if head.robhi_is_atomic else 0)
    has_ff = 0
    for d in range(2):
        if d < head.robhi_num_dests:
            if head.robhi_flat_dest_reg[d].reg_class == REG_CLASS_FFLAGS:
                has_ff = 1
    h.append(has_ff)
    h.append(head.robhi_dest_fflags_val)
    if head.robhi_trap_prv is not None:
        h.append(1)
        h.append(head.robhi_trap_prv)
    else:
        h.append(0)
        h.append(0)
    if head.robhi_trap_mstatus is not None:
        h.append(head.robhi_trap_mstatus)
    else:
        h.append(0)
    if head.robhi_trap_vl is not None:
        h.append(1)
        h.append(head.robhi_trap_vl)
    else:
        h.append(0)
        h.append(0)
    if head.robhi_trap_vtype is not None:
        h.append(head.robhi_trap_vtype)
    else:
        h.append(0)


def cosim_aux_h1b_entry(entry: ROBEntry, squashed_only: bool) -> None:
    st = COSIM_AUX
    st.kinds.append(KIND_ENTRY)
    h = st.entry
    h.append(entry.seqnum)
    h.append(entry.inst_word)
    tu = entry.trap_updates
    mask = 0
    if tu is not None:
        for i in range(14):
            if tu.present[i]:
                mask |= 1 << i
    h.append(mask)
    for i in range(14):
        if tu is not None:
            h.append(tu.values[i])
        else:
            h.append(0)
    h.append(1 if squashed_only else 0)


def cosim_aux_h2_write(kind: int, owner: int, phys_flat: int,
                       value: int) -> None:
    st = COSIM_AUX
    st.kinds.append(kind)
    st.writes.append(owner)
    st.writes.append(phys_flat)
    st.writes.append(value)


def cosim_aux_h3_stash(owner: int, tid: int, raw_num: int,
                       raw_val: int) -> None:
    st = COSIM_AUX
    st.stash_valid = True
    st.stash_owner = owner
    st.stash_tid = tid
    st.stash_raw_num = raw_num
    st.stash_raw_val = raw_val


def cosim_aux_h3_emit(tid: int, resolved_num: int,
                      resolved_val: int) -> None:
    st = COSIM_AUX
    st.kinds.append(KIND_WBWRITE)
    if st.stash_valid:
        st.wb.append(st.stash_owner)
        st.wb.append(st.stash_tid)
        st.wb.append(st.stash_raw_num)
        st.wb.append(st.stash_raw_val)
    else:
        st.wb.append(-1)
        st.wb.append(tid)
        st.wb.append(0)
        st.wb.append(0)
    st.stash_valid = False
    st.wb.append(resolved_num)
    st.wb.append(resolved_val)


def cosim_aux_h4_trap(tid: int, values: List[int],
                      present: List[bool]) -> None:
    st = COSIM_AUX
    st.kinds.append(KIND_TRAPWRITE)
    h = st.trap
    h.append(tid)
    mask = 0
    for i in range(14):
        if present[i]:
            mask |= 1 << i
    h.append(mask)
    for i in range(14):
        h.append(values[i])


def cosim_aux_h5_fpdirty(tid: int, value: int) -> None:
    st = COSIM_AUX
    st.kinds.append(KIND_FPDIRTY)
    st.fpd.append(tid)
    st.fpd.append(value)


def cosim_aux_flatten() -> int:
    st = COSIM_AUX
    out: List[int] = []
    out.append(0)
    nrec = 0
    c_ret = 0
    c_ent = 0
    c_wr = 0
    c_wb = 0
    c_tr = 0
    c_fp = 0
    for kind in st.kinds:
        if kind == KIND_RETIRE:
            out.append(KIND_RETIRE)
            out.append(RETIRE_WORDS)
            for j in range(RETIRE_WORDS):
                out.append(st.retire[c_ret + j])
            c_ret += RETIRE_WORDS
        elif kind == KIND_ENTRY:
            out.append(KIND_ENTRY)
            out.append(ENTRY_WORDS)
            for j in range(ENTRY_WORDS):
                out.append(st.entry[c_ent + j])
            c_ent += ENTRY_WORDS
        elif kind == KIND_RFWRITE or kind == KIND_FFLAGSWRITE:
            out.append(kind)
            out.append(WRITE_WORDS)
            for j in range(WRITE_WORDS):
                out.append(st.writes[c_wr + j])
            c_wr += WRITE_WORDS
        elif kind == KIND_WBWRITE:
            out.append(KIND_WBWRITE)
            out.append(WB_WORDS)
            for j in range(WB_WORDS):
                out.append(st.wb[c_wb + j])
            c_wb += WB_WORDS
        elif kind == KIND_TRAPWRITE:
            out.append(KIND_TRAPWRITE)
            out.append(TRAP_WORDS)
            for j in range(TRAP_WORDS):
                out.append(st.trap[c_tr + j])
            c_tr += TRAP_WORDS
        else:
            out.append(KIND_FPDIRTY)
            out.append(FPD_WORDS)
            for j in range(FPD_WORDS):
                out.append(st.fpd[c_fp + j])
            c_fp += FPD_WORDS
        nrec += 1
    out[0] = nrec
    st.scratch = out
    st.kinds = []
    st.retire = []
    st.entry = []
    st.writes = []
    st.wb = []
    st.trap = []
    st.fpd = []
    return len(out)


def cosim_aux_word(i: int) -> int:
    return COSIM_AUX.scratch[i]

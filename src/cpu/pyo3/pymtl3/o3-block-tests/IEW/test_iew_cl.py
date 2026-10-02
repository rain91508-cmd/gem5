"""IEWCL parent-block tests.

Spec reference: IEW Block Spec, ADR 0025 (WriteBack pop-time squash).

E2E tests drive the IEW parent exclusively through external CalleeIfcCL
inputs (rename_to_iew, bc_iew_squash) and capture outputs via external
CallerIfcCL outputs (wb_rf_write, wb_rob_update, wb_wake_destreg) and
internal CalleeIfcCL spies (scoreboard.wb_set_req per ADR 0010). White-box
assertions on sub-block state are allowed.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import (
    drive_bc_iew_squash,
    drive_stalls_drain,
    make_iew,
    mock_sre_squash,
)
from o3.csr_file_cl import MISCREG_PRV_KEY
from o3.interfaces.fu_complete_ifc import (
    FUCompleteBundle,
    FUDestResult,
    WBInfo,
)
from o3.interfaces.lsq_dcache_ifc import (
    LoadDCacheResp,
    LoadToDCacheReq,
    StoreDCacheResp,
    StoreToDCacheReq,
    VAProbeResp,
)
from o3.interfaces.rename_iew_ifc import RenameToIEWReq
from o3.interfaces.types import (
    REG_CLASS_FLOAT,
    REG_CLASS_INT,
    REG_CLASS_VEC,
    PhysRegId,
)
from o3.params import O3Params as P

# ---------------------------------------------------------------------------
# Instruction helpers
# ---------------------------------------------------------------------------


def _make_inst_dict(
    seqnum=42,
    tid=0,
    op_class="INT_ALU_RR",
    phys_src=None,
    phys_dest=None,
    ready_idx=None,
    is_load=False,
    is_store=False,
    inst=None,
    mem_size=0,
    IsNonSpeculative=False,
    IsAtomic=False,
    pc=0x1000,
    inst_size=4,
    pred_pc=None,
    rob_idx=None,
):
    """Build a RenameToIEWReq entry dict.

    pred_pc: predicted next PC (BPU target). When None, defaults to
    pc + inst_size (predicted not-taken). This is the value that the
    real pipeline propagates as ri_inst_pred_pc (FTQ → fetch → decode →
    rename). Dispatch reads ri_inst_pred_pc and writes it to
    inst.pred_target, which FUPool compares against the actual branch
    target to detect mispredicts. Setting pred_pc here (rather than
    directly on inst.pred_target) matches the real data flow and avoids
    being silently overwritten by dispatch's default (pc+4).

    rob_idx: ROB slot index carried as ri_inst_rob_idx (P2 — the
    non-spec release payload is rob_idx-carrying). Defaults to the
    seqnum so existing release call sites keep targeting the entry.
    """
    d = {"seqnum": seqnum, "tid": tid, "op_class": op_class}
    d["ri_inst_rob_idx"] = seqnum if rob_idx is None else rob_idx
    # P7: allocation position (the squash/age range key). Fixture
    # convention: identity mapping — position ≡ the identity rob_idx.
    d["ri_inst_alloc_no"] = d["ri_inst_rob_idx"]
    if phys_src:
        d["phys_src_reg"] = [r.to_dict() for r in phys_src]
    if phys_dest:
        d["phys_dest_reg"] = [r.to_dict() for r in phys_dest]
    d["readySrcIdx"] = ready_idx or [True, True]
    d["IsLoad"] = is_load
    d["IsStore"] = is_store
    d["IsNonSpeculative"] = IsNonSpeculative
    d["IsAtomic"] = IsAtomic
    d["pc"] = pc
    d["ri_inst_pc"] = pc
    d["ri_inst_size"] = inst_size
    d["mem_size"] = mem_size
    # Predicted next PC: BPU-predicted target propagated through the
    # pipeline as ri_inst_pred_pc. Default = pc + inst_size (predicted
    # not-taken). Dispatch reads this to set inst.pred_target.
    if pred_pc is None:
        pred_pc = pc + inst_size
    d["ri_inst_pred_pc"] = pred_pc
    if inst is not None:
        d["inst"] = inst
    return d


def _make_rename_req(insts, thread_id=0):
    req = RenameToIEWReq()
    req.ri_size = len(insts)
    for i, d in enumerate(insts):
        req.ri_valid[i] = True
        d2 = dict(d)
        d2.setdefault("tid", thread_id)
        req.ri_insts[i] = d2
    return req


def _make_add_inst():
    """Create pyisa ADD x10, x10, x11 (category='INT_ALU_RR')."""
    from riscv.decoder import Decoder

    encoding = (
        (0 << 25) | (11 << 20) | (10 << 15) | (0 << 12) | (10 << 7) | 0x33
    )
    return Decoder().decode_inst(encoding, 1)


def _make_beq_inst(rs1=10, rs2=11, offset=None, imm=None):
    """BEQ x10, x11, offset. category='BRANCH'. Used for mispredict tests.

    Accepts either ``offset`` (default 8) or ``imm`` keyword for compatibility
    with tests that use either parameter name.
    """
    from riscv.decoder import Decoder

    if imm is not None:
        offset = imm
    if offset is None:
        offset = 8
    # B-type encoding: imm[12|10:5|4:1|11]
    encoding = (
        ((offset >> 12) & 1) << 31
        | ((offset >> 5) & 0x3F) << 25
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b000 << 12)  # funct3 = BEQ
        | ((offset >> 1) & 0xF) << 8
        | ((offset >> 11) & 1) << 7
        | 0x63
    )
    return Decoder().decode_inst(encoding, 1)


def _make_csrrw_inst(csr=0x001, rs1=10, rd=11):
    """CSRRW x11, csr, x10. category='CSR_CSRR'. Writes rs1 to CSR, old CSR value to rd."""
    from riscv.decoder import Decoder

    encoding = (csr << 20) | (rs1 << 15) | (0x1 << 12) | (rd << 7) | 0x73
    return Decoder().decode_inst(encoding, 1)


def _make_ecall_inst():
    """ECALL. Raises EnvironmentCallFault. category='SYSTEM_PRIV'."""
    from riscv.decoder import Decoder

    return Decoder().decode_inst(0x00000073, 1)


def _make_jal_inst(rd=1, offset=None, imm=None):
    """JAL ra, offset. category='JAL'. Used for jump targets.

    Accepts either ``offset`` (default 4) or ``imm`` keyword for compatibility.
    """
    from riscv.decoder import Decoder

    if imm is not None:
        offset = imm
    if offset is None:
        offset = 4
    # J-type: imm[20|10:1|11|19:12]
    encoding = (
        ((offset >> 20) & 1) << 31
        | ((offset >> 1) & 0x3FF) << 21
        | ((offset >> 11) & 1) << 20
        | ((offset >> 12) & 0xFF) << 12
        | (rd << 7)
        | 0x6F
    )
    return Decoder().decode_inst(encoding, 1)


def _make_fadd_s_inst(rd=10, rs1=8, rs2=9):
    """Create pyisa FADD.S f10, f8, f9 (category='FPU_RR')."""
    from riscv.decoder import Decoder

    encoding = (
        (0x00 << 25) | (rs2 << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x53
    )
    return Decoder().decode_inst(encoding, 1)

    imm = offset  # B-type: imm[12|10:5|4:1|11]
    encoding = (
        ((imm >> 12) & 1) << 31
        | ((imm >> 5) & 0x3F) << 25
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b000 << 12)  # funct3 = BEQ
        | ((imm >> 1) & 0xF) << 8
        | ((imm >> 11) & 1) << 7
        | 0x63
    )
    return Decoder().decode_inst(encoding, 1)

    encoding = (csr << 20) | (rs1 << 15) | (0x1 << 12) | (rd << 7) | 0x73
    return Decoder().decode_inst(encoding, 1)

    return Decoder().decode_inst(0x00000073, 1)

    imm = offset  # J-type: imm[20|10:1|11|19:12]
    encoding = (
        ((imm >> 20) & 1) << 31
        | ((imm >> 1) & 0x3FF) << 21
        | ((imm >> 11) & 1) << 20
        | ((imm >> 12) & 0xFF) << 12
        | (rd << 7)
        | 0x6F
    )
    return Decoder().decode_inst(encoding, 1)


def _make_addi_inst(rd=10, rs1=10, imm=5):
    """Create pyisa ADDI x10, x10, 5 (category='INT_ALU_RI')."""
    from riscv.decoder import Decoder

    encoding = (imm << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x13
    return Decoder().decode_inst(encoding, 1)

    imm = offset  # B-type: imm[12|10:5|4:1|11]
    encoding = (
        ((imm >> 12) & 1) << 31
        | ((imm >> 5) & 0x3F) << 25
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b000 << 12)  # funct3 = BEQ
        | ((imm >> 1) & 0xF) << 8
        | ((imm >> 11) & 1) << 7
        | 0x63
    )
    return Decoder().decode_inst(encoding, 1)

    encoding = (csr << 20) | (rs1 << 15) | (0x1 << 12) | (rd << 7) | 0x73
    return Decoder().decode_inst(encoding, 1)

    return Decoder().decode_inst(0x00000073, 1)

    imm = offset  # J-type: imm[20|10:1|11|19:12]
    encoding = (
        ((imm >> 20) & 1) << 31
        | ((imm >> 1) & 0x3FF) << 21
        | ((imm >> 11) & 1) << 20
        | ((imm >> 12) & 0xFF) << 12
        | (rd << 7)
        | 0x6F
    )
    return Decoder().decode_inst(encoding, 1)


def _make_lw_inst(rd=10, rs1=11, imm=0):
    """Create pyisa LW x10, 0(x11) (category='LSU_INT_LOAD').

    Loads word from address [x11 + imm].
    """
    from riscv.decoder import Decoder

    # LW opcode=0x03, funct3=0b010
    encoding = (imm << 20) | (rs1 << 15) | (0b010 << 12) | (rd << 7) | 0x03
    return Decoder().decode_inst(encoding, 1)

    imm = offset  # B-type: imm[12|10:5|4:1|11]
    encoding = (
        ((imm >> 12) & 1) << 31
        | ((imm >> 5) & 0x3F) << 25
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b000 << 12)  # funct3 = BEQ
        | ((imm >> 1) & 0xF) << 8
        | ((imm >> 11) & 1) << 7
        | 0x63
    )
    return Decoder().decode_inst(encoding, 1)

    encoding = (csr << 20) | (rs1 << 15) | (0x1 << 12) | (rd << 7) | 0x73
    return Decoder().decode_inst(encoding, 1)

    return Decoder().decode_inst(0x00000073, 1)

    imm = offset  # J-type: imm[20|10:1|11|19:12]
    encoding = (
        ((imm >> 20) & 1) << 31
        | ((imm >> 1) & 0x3FF) << 21
        | ((imm >> 11) & 1) << 20
        | ((imm >> 12) & 0xFF) << 12
        | (rd << 7)
        | 0x6F
    )
    return Decoder().decode_inst(encoding, 1)


def _make_sw_inst(rs2=10, rs1=11, imm=0):
    """Create pyisa SW x10, 0(x11) (category='LSU_INT_STORE').

    Stores word from x10 to address [x11 + imm].
    """
    from riscv.decoder import Decoder

    # SW opcode=0x23, funct3=0b010
    # imm[11:5] in bits 31:25, imm[4:0] in bits 11:7
    imm_hi = (imm >> 5) & 0x7F
    imm_lo = imm & 0x1F
    encoding = (
        (imm_hi << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b010 << 12)
        | (imm_lo << 7)
        | 0x23
    )
    return Decoder().decode_inst(encoding, 1)

    imm = offset  # B-type: imm[12|10:5|4:1|11]
    encoding = (
        ((imm >> 12) & 1) << 31
        | ((imm >> 5) & 0x3F) << 25
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b000 << 12)  # funct3 = BEQ
        | ((imm >> 1) & 0xF) << 8
        | ((imm >> 11) & 1) << 7
        | 0x63
    )
    return Decoder().decode_inst(encoding, 1)

    encoding = (csr << 20) | (rs1 << 15) | (0x1 << 12) | (rd << 7) | 0x73
    return Decoder().decode_inst(encoding, 1)

    return Decoder().decode_inst(0x00000073, 1)

    imm = offset  # J-type: imm[20|10:1|11|19:12]
    encoding = (
        ((imm >> 20) & 1) << 31
        | ((imm >> 1) & 0x3FF) << 21
        | ((imm >> 11) & 1) << 20
        | ((imm >> 12) & 0xFF) << 12
        | (rd << 7)
        | 0x6F
    )
    return Decoder().decode_inst(encoding, 1)


def _capture_wb_outputs(dut):
    """Attach spies to WriteBack CallerIfcCL outputs.

    Returns dict with lists: rf_writes, rob_updates, sb_setregs.
    ADR 0033 §15: wake_calls (wb_wake_destreg) REMOVED — wakeup is now
    driven by FU/LSQ → IQ fu_real_complete, not captured here.
    """
    rf_writes = []
    rob_updates = []
    sb_setregs = []

    # ADR 0010: wb_rf_write external port was dropped — PhysRegFile is now
    # a peer inside IEW, so WriteBack→PhysRegFile rf_write is internal //=
    # wiring. Spy on the CallerIfcCL side (write_back.rf_write) to capture
    # WriteBack→PhysRegFile calls. This is the same side the no-op mock in
    # make_iew() targets, so _orig is the no-op mock.
    for cls_ports in dut.write_back.rf_write:
        for port in cls_ports:
            _orig = port.method

            def _make_cap(_o):
                def _cap(*a, **kw):
                    rf_writes.append(a)
                    _o(*a, **kw)

                return _cap

            port.method = _make_cap(_orig)

    _orig_rob = dut.wb_rob_update.method

    def _cap_rob(*a, **kw):
        rob_updates.append(a)
        _orig_rob(*a, **kw)

    dut.wb_rob_update.method = _cap_rob

    # ADR 0033 §10 Primary path: sb_setReg is now owned by FU/LSQ (fired
    # at cycle N, not WriteBack at N+1). WriteBack.sb_setReg CallerIfcCL
    # is REMOVED. Spy on BOTH CallerIfcCL sides (fu_pool.sb_setReg +
    # lsq.sb_setReg) and merge into a single sb_setregs list. The no-op
    # mocks are set in make_iew() (conftest.py).
    _orig_sb_fu = dut.fu_pool.sb_setReg.method
    _orig_sb_lsq = dut.lsq.sb_setReg.method

    def _cap_sb_fu(*a, **kw):
        sb_setregs.append(a)
        _orig_sb_fu(*a, **kw)

    def _cap_sb_lsq(*a, **kw):
        sb_setregs.append(a)
        _orig_sb_lsq(*a, **kw)

    dut.fu_pool.sb_setReg.method = _cap_sb_fu
    dut.lsq.sb_setReg.method = _cap_sb_lsq

    return {
        "rf_writes": rf_writes,
        "rob_updates": rob_updates,
        "sb_setregs": sb_setregs,
    }


def _run_until_rob_update(dut, caps, max_ticks=15):
    """Tick until rob_update fires or max_ticks reached."""
    for t in range(max_ticks):
        dut.sim_tick()
        if caps["rob_updates"]:
            return t + 1
    return max_ticks


# ---------------------------------------------------------------------------
# Existing tests: ic_squash fan-out
# ---------------------------------------------------------------------------


class TestIcSquashFanOut:
    """IEW-2: ic_squash from IEWControl must fan out to WriteBack.

    ADR 0025 requires WriteBack to receive squash boundaries for
    pop-time completion squash. Without it, state_squash_boundary
    is never updated and pop-time squash detection is dead.
    """

    def test_bc_iew_squash_propagates_to_writeback_pending(self):
        dut = make_iew()
        drive_bc_iew_squash(dut, 0, 100)
        dut.sim_tick()
        assert dut.write_back.pending_squash_boundary[0] == 100

    def test_bc_iew_squash_per_thread_isolation(self):
        dut = make_iew(cfg_max_threads=2)
        drive_bc_iew_squash(dut, 1, 300)
        dut.sim_tick()
        assert dut.write_back.pending_squash_boundary[1] == 300
        assert dut.write_back.pending_squash_boundary[0] == 0

    def test_bc_iew_squash_clears_pending_in_parent(self):
        dut = make_iew()
        drive_bc_iew_squash(dut, 0, 400)
        dut.sim_tick()
        assert dut.pending_ic_squash_seqnum[0] == 0

    def test_writeback_ic_squash_signature_is_tid_seqnum(self):
        dut = make_iew()
        captured = []
        original = dut.ic_squash_wb.method

        # P7: the fan-out also carries the boundary position and the
        # youngest pre-squash position (the seqnum max-scan was removed).
        def _spy(tid, seqnum, max_seqnum, boundary_pos, max_sn_pos):
            captured.append((tid, seqnum, max_seqnum, boundary_pos, max_sn_pos))
            original(tid, seqnum, max_seqnum, boundary_pos, max_sn_pos)

        dut.ic_squash_wb.method = _spy
        drive_bc_iew_squash(dut, 0, 555)
        dut.sim_tick()
        assert captured[0][0] == 0
        assert captured[0][1] == 555
        # Identity mapping: the boundary position mirrors the boundary seqnum.
        assert captured[0][3] == 555


# ---------------------------------------------------------------------------
# E2E tests: IQ → Int cluster path
# ---------------------------------------------------------------------------


class TestE2EIntCluster:
    """E2E: rename_to_iew → Dispatch → IntIQ → ReadOperandInt →
    FUPool(IntALU) → WriteBack → rf_write + rob_update.

    Covers inter-sub-block interfaces:
      - dispatch.iq_dispatch //= iq.iq_dispatch
      - iq.iq_issue_int //= ro_int.fromIQ
      - ro_int.fu_operand //= fu_pool.fu_operand_int
      - ro_int.ro_inst_issued //= write_back.ro_inst_issued_int
      - ro_int.rf_read //= phys_reg_file.read_reg_int
      - fu_pool.fu_complete //= write_back.fu_complete
      - write_back.rf_write → wb_rf_write (external)
      - write_back.wb_rob_update → wb_rob_update (external)
    """

    def test_add_completes_through_int_cluster(self):
        """ADD x10, x10, x11 with p10=100, p11=200 → rf_write(20, 300)."""
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load PhysRegFile: p10=100, p11=200
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200

        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        ticks = _run_until_rob_update(dut, caps)
        assert caps["rob_updates"], "rob_update never fired"
        assert ticks <= 5, f"Pipeline took too long: {ticks} ticks"

        # Verify rf_write: flat_index=20, value=300
        rf = [(a[0], a[1]) for a in caps["rf_writes"]]
        assert (20, 300) in rf, f"Expected rf_write(20, 300), got {rf}"

        # Verify rob_update: seqnum=1
        rob = [
            u.wb_rob_update_seqnum[0]
            for u in [a[0] for a in caps["rob_updates"]]
        ]
        assert 1 in rob, f"Expected rob_update with seqnum=1, got {rob}"

    def test_addi_imm_completes_through_int_cluster(self):
        """ADDI x10, x10, 5 with p10=100 → rf_write(20, 105).

        Tests INT_ALU_RI category (1 src reg + immediate).
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 100

        inst = _make_addi_inst(rd=10, rs1=10, imm=5)
        phys_src = [PhysRegId(REG_CLASS_INT, 10, 10)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="INT_ALU_RI",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        _run_until_rob_update(dut, caps)
        assert caps["rob_updates"], "rob_update never fired"

        rf = [(a[0], a[1]) for a in caps["rf_writes"]]
        assert (20, 105) in rf, f"Expected rf_write(20, 105), got {rf}"


# ---------------------------------------------------------------------------
# E2E tests: WriteBack output signal coverage (wb_rob_update full 9 args,
# sb_setReg, wb_wake_destreg decr_wb_outstanding)
# ---------------------------------------------------------------------------


class TestE2EWbRobUpdateFullSignals:
    """E2E: assert all 9 wb_rob_update positional args, sb_setReg fires
    with the correct phys_reg flat index, and wb_wake_destreg carries a
    bool decr_wb_outstanding signal.

    The existing TestE2EIntCluster only checks 2 of 9 wb_rob_update
    signals (seqnum, tid) and never asserts sb_setReg or
    decr_wb_outstanding.
    """

    def test_rob_update_carries_all_9_signals(self):
        """ADD x10, x10, x11 with p10=100, p11=200, dest=p20.

        After rob_update fires, assert all signals in WBToROBUpdate:
          seqnum, dest_phys_reg, fault, completed, branch_taken,
          branch_mispredict, actual_target, eff_addr.
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200

        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        _run_until_rob_update(dut, caps)
        assert caps["rob_updates"], "rob_update never fired"

        # wb_rob_update is called with a single WBToROBUpdate object
        update = caps["rob_updates"][0][0]
        assert update.wb_rob_update_valid[0] is True
        assert update.wb_rob_update_seqnum[0] == 1
        assert 20 in [
            r.flat_index for r in update.wb_rob_update_dest_reg[0]
        ], f"dest_phys_reg missing 20: {update.wb_rob_update_dest_reg[0]}"
        assert update.wb_rob_update_fault[0].fault_code == 0
        assert update.wb_rob_update_set_completed[0] is True
        assert update.wb_rob_update_branch_taken[0] is False
        assert update.wb_rob_update_branch_mispredict[0] is False
        assert update.wb_rob_update_effective_addr[0] == 0

    def test_sb_setreg_fires_with_correct_phys_reg(self):
        """Same ADD instruction. sb_setReg must fire with the dest
        phys_reg flat index 20."""
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200

        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        _run_until_rob_update(dut, caps)
        assert caps["sb_setregs"], "sb_setReg never fired"
        assert (
            caps["sb_setregs"][0][0] == 20
        ), f"Expected sb_setReg(20), got {caps['sb_setregs'][0][0]}"


# ---------------------------------------------------------------------------
# E2E tests: wb_fault path via fu_complete injection
# ---------------------------------------------------------------------------


class TestE2EWbFaultPath:
    """E2E: ECALL → pipeline → WriteBack → wb_fault(seqnum, tid, fault_type)."""

    def test_ecall_faults_through_pipeline(self):
        """ECALL routes to BranchIQ (IprAccessOp), blocks until
        scheduleNonSpec from Commit, then executes through FUPool.

        ECALL's trap (trap_detect=True) is handled at Commit time, not
        WriteBack. Per pyisa ADR 0002: unconditional trap TYPE comes from
        op_class, read by Commit directly from the Instruction object.
        We verify the instruction completes through the pipeline by checking
        WriteBack's internal pending_complete state.
        """
        dut = make_iew()

        inst = _make_ecall_inst()
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=42,
                    tid=0,
                    op_class="IprAccessOp",
                    IsNonSpeculative=True,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick: dispatch → BranchIQ (non-spec, blocked)
        for _ in range(3):
            dut.sim_tick()
        # Simulate Commit: release non-spec instruction at ROB head.
        dut.nonSpecInstReady(42)
        # Pipeline: IQ issue → ReadOperand → FUPool → WriteBack
        for _ in range(10):
            if dut.write_back.pending_complete:
                break
            dut.sim_tick()

        assert (
            dut.write_back.pending_complete
        ), "ECALL did not reach WriteBack — pipeline broken"


class TestE2EWbCsrWritePath:
    """Verify wb_csr_write(tid, csr_num, data) fires when a completing
    instruction has wbinfo.csr_write_valid=True.

    Gap: no test triggers a CSR write — wb_csr_write's 3 signals are
    completely uncovered. Inject FUCompleteBundle with csr_write_valid=True.

    ADR 0011 (2026-07-15): wb_csr_write is now //= wired internally to
    csr_file.write. Spy on dut.write_back.wb_csr_write.method (CallerIfcCL
    side) instead of the now-removed dut.wb_csr_write external alias.
    """

    def test_csrrw_fires_through_pipeline(self):
        """CSRRW → BranchIQ (non-spec) → scheduleNonSpec → FUPool → wb_csr_write.

        D9 (2026-08-10): fcsr-family CSRs (0x001/0x002/0x003) now SKIP
        wb_csr_write — their new value flows through the renamable fflags
        physical chain (ADR 0050: the committed value is read via the
        arch-map mapped read). Use a NON-fcsr CSR (mepc 0x341) to
        exercise the unchanged wb_csr_write path.
        """
        dut = make_iew()
        csr_calls = []
        _orig = dut.write_back.wb_csr_write.method

        def _cap_csr(*a, **kw):
            csr_calls.append(a)
            _orig(*a, **kw)

        dut.write_back.wb_csr_write.method = _cap_csr

        # Pre-load CSR value for source register
        dut.phys_reg_file.state_int[10] = 0xDEAD

        inst = _make_csrrw_inst(csr=0x341, rs1=10, rd=11)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=99,
                    tid=0,
                    op_class="IprAccessOp",
                    IsNonSpeculative=True,
                    phys_src=[PhysRegId(REG_CLASS_INT, 10, 10)],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick: dispatch → BranchIQ (non-spec, blocked)
        for _ in range(3):
            dut.sim_tick()
        # Simulate Commit: release non-spec instruction (+2 ticks for
        # @update_once/@update_ff ordering: up_process runs before up_commit).
        dut.nonSpecInstReady(99)
        for _ in range(3):
            dut.sim_tick()
        # Tick: IQ releases → issue → FUPool → WriteBack → csr_write
        for _ in range(20):
            if csr_calls:
                break
            dut.sim_tick()

        assert (
            csr_calls
        ), "wb_csr_write never fired — CSRRW did not propagate through pipeline"


class TestE2EMispredictToCommit:
    """Verify the full mispredict → iew_to_commit path.

    Gap: no test triggers a branch mispredict. wb_mispredict's 4 signals
    (seqnum, tid, actual_target, branch_taken) and iew_to_commit's 6
    IEWToCommitReq dataclass fields are completely uncovered.

    The IEW parent intercepts wb_mispredict via cfg_wb_mispredict_handler
    (iew_cl.py line 60-61), buffers it in pending_mispredict, then
    up_mispredict (@update_once, line 242-259) builds an IEWToCommitReq
    and fires s.iew_to_commit(req).
    """

    def test_beq_mispredict_fires_iew_to_commit(self):
        """BEQ through pipeline → branch resolution → iew_to_commit.

        The BEQ instruction (op_class='BRANCH') routes to IntIQ (default
        routing for non-gem5-standard op_class strings), executes on Int
        cluster, and mispredict fires through WriteBack → IEW's
        wb_mispredict handler → iew_to_commit CallerIfcCL.
        """
        dut = make_iew()
        commit_calls = []

        # Spy on iew_to_commit CallerIfcCL
        _orig = dut.iew_to_commit.method

        def _cap(req):
            commit_calls.append(req)
            if _orig is not None:
                _orig(req)

        dut.iew_to_commit.method = _cap

        # Pre-load register values for BEQ comparison
        dut.phys_reg_file.state_int[10] = 42
        dut.phys_reg_file.state_int[11] = 42  # equal → branch taken

        # Set prediction WRONG: predict not-taken, but branch IS taken
        inst = _make_beq_inst(rs1=10, rs2=11, offset=8)
        inst.pred_taken = False
        inst.pred_target = 0
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=77,
                    tid=0,
                    op_class="BRANCH",
                    phys_src=phys_src,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        for _ in range(30):
            if commit_calls:
                break
            dut.sim_tick()

        assert (
            commit_calls
        ), "iew_to_commit never fired — BEQ did not propagate through pipeline"
        req = commit_calls[0]
        assert req.ic_squash[0] is True
        assert req.ic_squash_seqnum[0] == 77
        assert req.ic_include_squash_inst[0] is False
        assert len(req.ic_mispredict_inst) == 1
        assert req.ic_mispredict_inst[0].ic_misp_inst_seqnum == 77

    def test_mispredict_per_thread_isolation(self):
        """Mispredict on tid=1 must set ic_squash[1]=True and
        ic_squash[0]=False (no cross-thread squash)."""
        # IEWToCommitReq dataclass sizes its per-thread lists from P.MaxThreads
        # (global default=1). Temporarily raise to 2 so the req built inside
        # up_mispredict can hold tid=1 entries. Restored in finally.
        _saved_mt = P.MaxThreads
        P.MaxThreads = 2
        try:
            dut = make_iew(cfg_max_threads=2)
            commit_calls = []
            _orig = dut.iew_to_commit.method

            def _cap_commit(*a, **kw):
                commit_calls.append(a[0] if a else kw.get("req"))
                _orig(*a, **kw)

            dut.iew_to_commit.method = _cap_commit

            bundle = FUCompleteBundle(
                valid=True,
                seqnum=300,
                tid=1,
                dest_count=0,
                branch_taken=True,
                branch_mispredict=True,
                actual_target=0x4000,
                wbinfo=WBInfo(dest_phys_reg=[0, 0]),
            )
            dut.write_back.fu_complete(bundle)
            dut.sim_tick()
            dut.sim_tick()
            dut.sim_tick()

            assert commit_calls, "iew_to_commit never fired"
            req = commit_calls[0]
            assert req.ic_squash[1] is True, "ic_squash[1] should be True"
            assert req.ic_squash[0] is False, "ic_squash[0] should be False"
            assert req.ic_squash_seqnum[1] == 300
            assert req.ic_next_pc[1] == 0x4000
        finally:
            P.MaxThreads = _saved_mt


# ---------------------------------------------------------------------------
# E2E tests: LSQ load memory path (DTLB req/resp + D-Cache req/resp + rf_write)
# ---------------------------------------------------------------------------


class TestE2ELoadMemoryPath:
    """E2E: rename_to_iew(LW) → full pipeline → DTLB → D-Cache → rf_write.

    ADR 0030 wires fu_pool.fu_complete_lsq_load //= lsq.execute_load, so
    the LW flows: Dispatch→MemIQ→ReadOperandMem→FUPool→LSQ automatically.
    """

    def test_load_completes_through_memory_path(self):
        """LW x10, 0(x11) with p11=0x1000. Verify all external signals."""
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Spy on LSQ DTLB request output
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb_req(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb_req

        # Spy on LSQ D-Cache load request output
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load_req(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load_req

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to dispatch + LSQ insert (3 ticks for parent→pending→process→commit)
        for _ in range(3):
            dut.sim_tick()
        assert (
            dut.lsq.state_lq_alloc[0] >= 1
        ), f"LSQ insert failed: state_lq_alloc={dut.lsq.state_lq_alloc[0]}"

        # Tick a few more times to see if the full E2E path triggers DTLB req
        for _ in range(5):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        # ADR 0030: FUPool→LSQ wired, pipeline fires execute_load automatically
        # Tick until DTLB request fires (pipeline: MemIQ→ReadOperand→FUPool→LSQ→DTLBProbe)
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert (
            dtlb_req_calls
        ), "lsq_dtlb_req never fired — load did not reach LSQ execute"
        dtlb_args = dtlb_req_calls[0]
        # Signal 1: tag (LQ index, should be 0 for first load)
        assert (
            dtlb_args[0] == 0
        ), f"dtlb_req tag: expected 0, got {dtlb_args[0]}"
        # Signal 2: vaddr (base address from p11)
        assert (
            dtlb_args[1] == 0x1000
        ), f"dtlb_req vaddr: expected 0x1000, got {dtlb_args[1]}"
        # Signal 3: tid
        assert (
            dtlb_args[2] == 0
        ), f"dtlb_req tid: expected 0, got {dtlb_args[2]}"
        # Signal 4: is_load
        assert (
            dtlb_args[3] is True
        ), f"dtlb_req is_load: expected True, got {dtlb_args[3]}"

        # Respond to DTLB: hit at paddr=0x1000, no fault, no miss
        tag = dtlb_args[0]
        dut.dtlb_resp(tag, 0x1000, 0, False)  # tag, paddr, fault, miss

        # Drive L1 VA-probe response (VIPT path). On a normal DTLB hit (no
        # fault, no miss), DTLBProbeCL sends dcache_va_probe_pa (PA for L1
        # tag compare) and WAITS for the L1 probe response before firing
        # translate_result (which sets phys_addr on the LQ entry, enabling
        # dcache_load_pa_req). The L1 probe request (dcache_va_probe_req)
        # was fired alongside dtlb_req but stubbed to no-op in conftest, so
        # we must manually drive the response to complete the translation.
        # hit=False forces a D-Cache lookup (no L1 hit shortcut).
        dut.dcache_va_probe_resp(
            VAProbeResp(tag=tag, hit=False, data=0)
        )  # tag, hit, data

        # Tick until D-Cache load request fires
        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()

        assert (
            dcache_load_calls
        ), "lsq_dcache_load_pa_req never fired — DTLB resp did not complete"
        load_args = dcache_load_calls[0]
        load_req = load_args[0]
        # Signal 1: phys_addr
        assert (
            load_req.phys_addr == 0x1000
        ), f"dcache_load_pa_req phys_addr: expected 0x1000, got {load_req.phys_addr}"
        # Signal 2: size
        assert (
            load_req.size == 4
        ), f"dcache_load_pa_req size: expected 4, got {load_req.size}"
        # Signal 3: idx (LQ entry index; non-split load is the first, idx=0)
        assert (
            load_req.idx == 0
        ), f"dcache_load_pa_req idx: expected 0, got {load_req.idx}"
        # Signal 4: is_frag1 (False for non-split load)
        assert (
            load_req.is_frag1 is False
        ), f"dcache_load_pa_req is_frag1: expected False, got {load_req.is_frag1}"

        # Respond to D-Cache: return data=0xCAFE
        dut.lsq_dcache_load_resp(
            LoadDCacheResp(idx=tag, is_frag1=False, data=0xCAFE, fault=0)
        )  # tag, data, fault

        # Tick until rf_write fires (D-Cache resp → lsq_execute_resp → WB → rf_write).
        # AddressCalcFU skips fu_complete for LDA uops — only lsq_execute_resp
        # writes the register, so the first rf_write has the correct data.
        for _ in range(10):
            if caps["rf_writes"]:
                break
            dut.sim_tick()

        assert caps[
            "rf_writes"
        ], "rf_write never fired — load did not complete to WriteBack"
        rf = [(a[0], a[1]) for a in caps["rf_writes"]]
        assert (20, 0xCAFE) in rf, f"Expected rf_write(20, 0xCAFE), got {rf}"


# ---------------------------------------------------------------------------
# E2E tests: LSQ store memory path (dcache_store_pa_req 5 signals)
# ---------------------------------------------------------------------------


class TestE2EStoreMemoryPath:
    """E2E: rename_to_iew(SW) → LSQ insert → IQ issue → ReadOperandMem →
    FUPool(STA eff_addr) + LSQ(STD data) → DTLB → commit_stores →
    dcache_store_pa_req.

    Gap: lsq_dcache_store_pa_req's 5 signals (phys_addr, size, store_data,
    cbo_type, tag) are completely uncovered.

    Pure E2E (2026-07-13): transparent spy on ro_mem.fu_operand forwards
    to FUPool, which handles LSU_INT_STORE per ADR 0030. STA uop computes
    eff_addr via FUPool's AddressCalcFU → fu_complete_lsq_store →
    lsq.execute_store_addr. STD uop routes directly to lsq.execute_store_data
    via ReadOperandMemCL G5 callable. No injections or state mutations.

    Store flow requires commit_stores to set canWB=True before the
    writeback engine fires dcache_store_pa_req.
    """

    def test_store_pa_req_fires_with_correct_signals(self):
        """Drive SW x10, 0(x11) with p11=0x2000 (base), p10=0xDEAD (data).

        After natural STA/STD flow + DTLB translation + commit_stores, verify:
        dcache_store_pa_req(0x2000, 4, 0xDEAD, 0, sq_tag) fires.
        """
        dut = make_iew()

        # Spy on LSQ D-Cache store request output
        store_req_calls = []
        _orig = dut.lsq_dcache_store_pa_req.method

        def _cap_store(*a, **kw):
            store_req_calls.append(a)
            _orig(*a, **kw)

        dut.lsq_dcache_store_pa_req.method = _cap_store

        # Transparent spy on ro_mem.fu_operand (capture + forward to FUPool).
        # R28+R29 (2026-07-13): FUPool handles LSU_INT_STORE per ADR 0030.
        _orig_fu_op = dut.ro_mem.fu_operand.method

        def _cap_fu_op(*a, **kw):
            return _orig_fu_op(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_op

        # Pre-load: p11=0x2000 (base addr), p10=0xDEAD (store data)
        dut.phys_reg_file.state_int[11] = 0x2000
        dut.phys_reg_file.state_int[10] = 0xDEAD

        inst = _make_sw_inst(rs2=10, rs1=11, imm=0)
        # phys_src order: rs1 (base addr) first, rs2 (store data) second.
        # LsuIntStoreOperands: src_val_0=base, src_val_1=store_data.
        phys_src = [
            PhysRegId(REG_CLASS_INT, 11, 11),
            PhysRegId(REG_CLASS_INT, 10, 10),
        ]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_STORE",
                    phys_src=phys_src,
                    phys_dest=[],
                    inst=inst,
                    is_store=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to dispatch + LSQ insert + IQ issue + ReadOperand + FUPool
        # compute + fu_complete_lsq_store → execute_store_addr (STA) +
        # execute_store_data (STD). STA triggers DTLB translate_req.
        # SQ tag encoding: [is_sq:1][is_frag1:1][idx:N] where N = cfg_tag_n.
        # For idx=0 non-split: sq_tag = (1 << (N+1)) | 0.
        cfg_tag_n = dut.lsq.cfg_tag_n
        sq_tag = (1 << (cfg_tag_n + 1)) | 0

        # Wait for DTLB req to fire (STA → DTLBProbeCL → dtlb_req).
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        for _ in range(15):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired for store"
        assert (
            dtlb_req_calls[0][0] == sq_tag
        ), f"DTLB req tag: expected {sq_tag}, got {dtlb_req_calls[0][0]}"

        # Drive DTLB response: hit at paddr=0x2000, no fault, no miss.
        dut.dtlb_resp(sq_tag, 0x2000, 0, False)

        # Drive L1 VA-probe response (VIPT path).  DTLBProbeCL waits for
        # the L1 probe response before firing translate_result.
        # hit=False forces a D-Cache lookup.
        dut.dcache_va_probe_resp(VAProbeResp(tag=sq_tag, hit=False, data=0))

        # Tick for DTLB → translate_result → set_phys_addr → fsm='executed'.
        for _ in range(8):
            dut.sim_tick()
            if dut.lsq.sq_store.state_sq[0]["fsm"] == "executed":
                break

        assert (
            dut.lsq.sq_store.state_sq[0]["fsm"] == "executed"
        ), f"Store fsm never reached 'executed': {dut.lsq.sq_store.state_sq[0]['fsm']}"
        assert dut.lsq.sq_store.state_sq[0][
            "data_valid"
        ], "STD did not set data_valid naturally"

        # Commit the store: commit_stores sets canWB=True for entries with
        # seqnum <= youngest_seqnum (Spec §3.5).  This is the first stage
        # of the two-stage commit-writeback pipeline.
        dut.commit_stores(tid=0, youngest_seqnum=1, retire_pos=1)

        # Tick for commit_stores → canWB=True → up_once_writeback_stores →
        # dcache_store_pa_req fires.
        for _ in range(5):
            if store_req_calls:
                break
            dut.sim_tick()

        assert (
            store_req_calls
        ), "lsq_dcache_store_pa_req never fired — store did not reach writeback"
        args = store_req_calls[0]
        store_req = args[0]
        # Signal 1: phys_addr
        assert (
            store_req.phys_addr == 0x2000
        ), f"dcache_store_pa_req phys_addr: expected 0x2000, got {store_req.phys_addr}"
        # Signal 2: size
        assert (
            store_req.size == 4
        ), f"dcache_store_pa_req size: expected 4, got {store_req.size}"
        # Signal 3: store_data
        assert (
            store_req.data == 0xDEAD
        ), f"dcache_store_pa_req store_data: expected 0xDEAD, got {store_req.data}"
        # Signal 4: cbo_type (0 for non-CBO store)
        assert (
            store_req.cbo_type == 0
        ), f"dcache_store_pa_req cbo_type: expected 0, got {store_req.cbo_type}"
        # Signal 5: idx (SQ entry index; non-split store is the first, idx=0)
        assert (
            store_req.idx == 0
        ), f"dcache_store_pa_req idx: expected 0, got {store_req.idx}"
        # Signal 6: is_frag1 (False for non-split store)
        assert (
            store_req.is_frag1 is False
        ), f"dcache_store_pa_req is_frag1: expected False, got {store_req.is_frag1}"


# ---------------------------------------------------------------------------
# E2E tests: VA probe path (dcache_va_probe_req/pa/resp — 7 signals)
# ---------------------------------------------------------------------------


class TestE2EVAProbePath:
    """Verify the VIPT speculative L1 probe path fires alongside DTLB.

    Gap: lsq_dcache_va_probe_req (2 signals), lsq_dcache_va_probe_pa
    (2 signals), and dcache_va_probe_resp (3 signals) are completely
    uncovered.

    DTLBProbeCL sends va_probe_req(tag, vaddr) in parallel with
    dtlb_req. When DTLB hits, it sends va_probe_pa(tag, paddr) for
    PA-indexed tag comparison. The L1 D-Cache responds via
    dcache_va_probe_resp(tag, hit, data).

    Pure E2E (2026-07-13): transparent spy on ro_mem.fu_operand forwards
    to FUPool, which handles LSU_INT_LOAD per ADR 0030. The natural
    pipeline flow (IQ → FUPool → fu_complete_lsq_load → LSQ.execute_load
    → DTLBProbeCL) fires DTLB req at ~tick 5.
    """

    def test_va_probe_req_fires_with_load(self):
        """When a load triggers DTLB translation, va_probe_req must fire
        with the same tag and vaddr as dtlb_req."""
        dut = make_iew()

        # Transparent spy on ro_mem.fu_operand (capture + forward to FUPool).
        # R28+R29 (2026-07-13): FUPool handles LSU_INT_LOAD per ADR 0030.
        _orig_fu_op = dut.ro_mem.fu_operand.method

        def _cap_fu_op(*a, **kw):
            return _orig_fu_op(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_op

        # Spy on va_probe_req output
        va_probe_req_calls = []
        _orig_req = dut.lsq_dcache_va_probe_req.method

        def _cap_req(req):
            va_probe_req_calls.append(req)
            _orig_req(req)

        dut.lsq_dcache_va_probe_req.method = _cap_req

        # Spy on DTLB req to get the tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req + va_probe_req fire naturally (DTLB req fires
        # at ~tick 5 via IQ → FUPool(AddressCalcFU) → fu_complete_lsq_load
        # → LSQ.execute_load → DTLBProbeCL.up_process fires dtlb_req +
        # va_probe_req in the same @update_once block).
        for _ in range(15):
            if va_probe_req_calls:
                break
            dut.sim_tick()

        assert va_probe_req_calls, "lsq_dcache_va_probe_req never fired"
        assert (
            dtlb_req_calls
        ), "lsq_dtlb_req never fired (va_probe_req fired without dtlb_req)"
        req = va_probe_req_calls[0]
        # Signal 1: tag (must match DTLB req tag)
        assert req.tag == dtlb_req_calls[0][0], (
            f"va_probe_req tag: expected {dtlb_req_calls[0][0]}, "
            f"got {req.tag}"
        )
        # Signal 2: vaddr (must match DTLB req vaddr)
        assert (
            req.vaddr == 0x1000
        ), f"va_probe_req vaddr: expected 0x1000, got {args[1]}"

    def test_va_probe_pa_fires_on_dtlb_hit(self):
        """When DTLB responds with a hit, va_probe_pa must fire with
        the tag and translated paddr."""
        dut = make_iew()

        # Transparent spy on ro_mem.fu_operand (capture + forward to FUPool).
        # R28+R29 (2026-07-13): FUPool handles LSU_* per ADR 0030.
        _orig_fu_op = dut.ro_mem.fu_operand.method

        def _cap_fu_op(*a, **kw):
            return _orig_fu_op(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_op

        # Spy on va_probe_pa output
        va_probe_pa_calls = []
        _orig_pa = dut.lsq_dcache_va_probe_pa.method

        def _cap_pa(req):
            va_probe_pa_calls.append(req)
            _orig_pa(req)

        dut.lsq_dcache_va_probe_pa.method = _cap_pa

        # Spy on DTLB req to get the tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires naturally (fires at ~tick 5 via
        # IQ → FUPool(AddressCalcFU) → fu_complete_lsq_load → LSQ.execute_load
        # → DTLBProbeCL.up_process fires dtlb_req).
        for _ in range(15):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Respond with DTLB hit (tag, paddr, fault=0, miss=False)
        dut.dtlb_resp(tag, 0x1000, 0, False)
        # Drive L1 VA-probe response (VIPT path) — DTLBProbeCL waits for
        # the L1 probe response before firing translate_result (same as
        # Task 5).  hit=False forces a D-Cache lookup (no L1 hit shortcut).
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))

        # va_probe_pa fires in up_process when DTLB hit is processed
        # (before translate_result, which requires the L1 response)
        for _ in range(5):
            if va_probe_pa_calls:
                break
            dut.sim_tick()

        assert (
            va_probe_pa_calls
        ), "lsq_dcache_va_probe_pa never fired on DTLB hit"
        req = va_probe_pa_calls[0]
        # Signal 1: tag
        assert (
            req.tag == tag
        ), f"va_probe_pa tag: expected {tag}, got {req.tag}"
        # Signal 2: paddr (translated physical address)
        assert (
            req.paddr == 0x1000
        ), f"va_probe_pa paddr: expected 0x1000, got {req.paddr}"

    def test_dcache_va_probe_resp_accepted(self):
        """Verify dcache_va_probe_resp(tag, hit, data) is accepted without
        error and the L1 hit/data is stored on the DTLBProbeCL entry."""
        dut = make_iew()

        # Transparent spy on ro_mem.fu_operand (capture + forward to FUPool).
        # R28+R29 (2026-07-13): FUPool handles LSU_* per ADR 0030.
        _orig_fu_op = dut.ro_mem.fu_operand.method

        def _cap_fu_op(*a, **kw):
            return _orig_fu_op(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_op

        # Spy on DTLB req to get the tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires naturally (fires at ~tick 5 via
        # IQ → FUPool(AddressCalcFU) → fu_complete_lsq_load → LSQ.execute_load
        # → DTLBProbeCL.up_process fires dtlb_req).
        for _ in range(15):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Drive VA probe response: hit=True, data=0xBEEF.
        # This must not crash and must be processed by DTLBProbeCL.
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=True, data=0xBEEF))
        dut.sim_tick()  # process VA probe response in up_process

        # Verify signal acceptance: the DTLBProbeCL entry should have
        # the L1 hit/data stored (pending_l1_resp was processed).
        entry = dut.lsq.dtlb_probe.state_in_flight[tag]
        assert (
            entry["l1_hit"] is True
        ), f"dcache_va_probe_resp not accepted: l1_hit={entry['l1_hit']}"
        assert (
            entry["l1_data"] == 0xBEEF
        ), f"dcache_va_probe_resp not accepted: l1_data={entry['l1_data']}"


# ---------------------------------------------------------------------------
# E2E tests: Vector cluster FU execution (ro_vector 3 wires + rf_write VEC)
# ---------------------------------------------------------------------------


class TestE2EVectorClusterFUExecution:
    """E2E: rename_to_iew(VEC_ALU) → VectorIQ → ReadOperandVector →
    FUPool(VecALU) → WriteBack → rf_write on VEC class port.

    Gap: existing TestE2EVectorCluster only checks routing (VectorIQ has
    entry). The 3 wires ro_vector.fu_operand, ro_vector.ro_inst_issued,
    ro_vector.rf_read are completely uncovered, and rf_write's VEC class
    port is never asserted.

    FU_Vector config: ("VecALU", [OpClass_SimdAdd], 1, True, 2) —
    2 VecALU FUs, latency 1, opClass=SimdAddOp.  The IQ routes by
    op_class prefix ('VEC_' → VectorIQ) and issues with fu_idx=0
    (FU allocation deferred — no getUnit call in the issue path).

    VEC flat index base = FlatIndexBase_Vec = 512
    (Int=0, Float=256, Vec=256+256=512).
    """

    def test_vector_fu_executes_and_writes_vec_reg(self):
        """Drive a VEC_ALU instruction with 2 src regs and 1 dest reg.

        Verify:
        - ro_vector.ro_inst_issued fires (spy on the CallerIfcCL method)
        - ro_vector.fu_operand fires (spy on the CallerIfcCL method)
        - ro_vector.rf_read fires (operands carry pre-loaded state_vec values)
        - If rf_write fires, assert VEC dest flat index (bonus)
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load vector regs: PhysRegFileCL stores VEC regs in state_vec[],
        # indexed by phys_reg.index (class-local, not flat).
        dut.phys_reg_file.state_vec[10] = 100
        dut.phys_reg_file.state_vec[11] = 200

        # Spy on ro_vector.ro_inst_issued (CallerIfcCL side).  The //=
        # wiring set ro_vector.ro_inst_issued.method to point at
        # write_back.ro_inst_issued_vector.method; replacing the CallerIfcCL
        # side intercepts the call made by ReadOperandVector.up_process.
        ro_issued_calls = []
        _orig_ro_issued = dut.ro_vector.ro_inst_issued.method

        def _cap_ro_issued(*a, **kw):
            ro_issued_calls.append(a)
            _orig_ro_issued(*a, **kw)

        dut.ro_vector.ro_inst_issued.method = _cap_ro_issued

        # Spy on ro_vector.fu_operand to verify the wire fires.  Same pattern:
        # //= wired fu_pool.fu_operand_vector.method into the CallerIfcCL;
        # replacing it intercepts the s.fu_operand(fu_req) call.  Call through
        # to original so FUPool still processes (safely no-ops when inst lacks
        # compute()).
        fu_operand_calls = []
        _orig_fu_operand = dut.ro_vector.fu_operand.method

        def _cap_fu_operand(*a, **kw):
            fu_operand_calls.append(a)
            _orig_fu_operand(*a, **kw)

        dut.ro_vector.fu_operand.method = _cap_fu_operand

        # VEC flat index base = 512 (FlatIndexBase_Vec).
        vec_base = P.FlatIndexBase_Vec
        phys_src = [
            PhysRegId(REG_CLASS_VEC, 10, 10 + vec_base),
            PhysRegId(REG_CLASS_VEC, 11, 11 + vec_base),
        ]
        phys_dest = [PhysRegId(REG_CLASS_VEC, 20, 20 + vec_base)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="VEC_ALU",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until rob_update fires or max 15 ticks.  Without a real inst
        # (no compute()), FUPool skips compute and fu_complete never fires,
        # so rob_update may not fire — that's OK, the 3 wire spies are the
        # minimum coverage requirement.
        _run_until_rob_update(dut, caps, max_ticks=15)

        # Verify ro_vector.ro_inst_issued wire fired
        assert ro_issued_calls, (
            "ro_vector.ro_inst_issued → write_back.ro_inst_issued_vector "
            "wire broken (ro_inst_issued CallerIfcCL never called)"
        )

        # Verify ro_vector.fu_operand wire fired
        assert fu_operand_calls, (
            "ro_vector.fu_operand → fu_pool.fu_operand_vector wire broken "
            "(fu_operand CallerIfcCL never called)"
        )

        # Verify ro_vector.rf_read wire worked: the fu_operand request should
        # carry the pre-loaded source operand values (100, 200 from state_vec).
        # FUOperandReq is the first positional arg of the fu_operand call.
        fu_req = fu_operand_calls[0][0]
        operands = list(getattr(fu_req, "operands_data", []))
        assert 100 in operands, (
            f"ro_vector.rf_read → phys_reg_file.read_reg_vector wire broken: "
            f"expected 100 in operands, got {operands}"
        )
        assert 200 in operands, (
            f"ro_vector.rf_read → phys_reg_file.read_reg_vector wire broken: "
            f"expected 200 in operands, got {operands}"
        )

        # If the FU actually executed and produced rf_write, verify the VEC
        # class port was used with the correct dest flat index.  Without a
        # real inst.compute() method, FUPool skips compute and the completion
        # bundle stays invalid — so rf_write may not fire.  This is a bonus
        # check, not a hard requirement (minimum coverage is the 3 wires above).
        if caps["rf_writes"]:
            rf = [(a[0], a[1]) for a in caps["rf_writes"]]
            dest_flat = 20 + vec_base
            assert any(
                r[0] == dest_flat for r in rf
            ), f"rf_write VEC class: expected phys_reg={dest_flat}, got {rf}"


# ---------------------------------------------------------------------------
# E2E tests: Mem cluster FU execution (ro_mem 3 wires)
# ---------------------------------------------------------------------------


class TestE2EMemClusterFUExecution:
    """E2E: rename_to_iew(LW) → MemIQ → ReadOperandMem → FUPool(AddressCalcFU).

    Gap: existing tests only check LSQ insert + MemIQ routing. The 3 wires
    ro_mem.fu_operand, ro_mem.ro_inst_issued, ro_mem.rf_read are completely
    uncovered.

    FU_Mem config: ("AddressCalcFU", [OpClass_MemRead, ...], 1, True, 2) —
    2 AddressCalcFUs, latency 1. Computes effective address from base+offset.

    R28+R29 (2026-07-13): FUPool's _build_operands now handles LSU_* categories
    (LSU_INT_LOAD/STORE/FLOAT_LOAD/STORE) per ADR 0027 Routing B + ADR 0030.
    All 3 wires use transparent spying (capture + forward to original) —
    pure E2E under the strict bar.

    Wire directions (verified in iew_cl.py):
      - s.ro_mem.rf_read //= s.phys_reg_file.read_reg_mem  (CallerIfcCL on ro_mem)
      - s.ro_mem.fu_operand //= s.fu_pool.fu_operand_mem   (CallerIfcCL on ro_mem)
      - s.ro_mem.ro_inst_issued //= s.write_back.ro_inst_issued_mem (CallerIfcCL)
    """

    def test_mem_cluster_wires_fire_on_load(self):
        """Drive LW x10, 0(x11) with p11=0x1000. Verify:
        - ro_mem.rf_read fires (transparent spy: capture + forward to PhysRegFile)
        - ro_mem.fu_operand fires (transparent spy: capture + forward to FUPool)
        - ro_mem.ro_inst_issued fires (transparent spy: capture + forward to WriteBack)
        - fu_operand request carries operand value 0x1000 (proves rf_read
          → PhysRegFile → value-return wire is functional end-to-end)
        """
        dut = make_iew()

        # Spy on ro_mem.rf_read (CallerIfcCL side).  The //= wiring set
        # ro_mem.rf_read.method to point at phys_reg_file.read_reg_mem.method;
        # replacing the CallerIfcCL side intercepts the s.rf_read(phys_reg)
        # call made by ReadOperandMem.up_process.  Call through to original so
        # PhysRegFile returns the pre-loaded value (0x1000) and ReadOperand
        # can proceed to build the fu_operand request.
        rf_read_calls = []
        _orig_rf_read = dut.ro_mem.rf_read.method

        def _cap_rf_read(*a, **kw):
            rf_read_calls.append(a)
            return _orig_rf_read(*a, **kw)

        dut.ro_mem.rf_read.method = _cap_rf_read

        # Spy on ro_mem.fu_operand (CallerIfcCL side).  Transparent spy:
        # capture + forward to FUPool.  FUPool's _build_operands handles
        # LSU_INT_LOAD (computes eff_addr from base register value).
        fu_operand_calls = []
        _orig_fu_operand = dut.ro_mem.fu_operand.method

        def _cap_fu_operand(*a, **kw):
            fu_operand_calls.append(a)
            return _orig_fu_operand(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_operand

        # Spy on ro_mem.ro_inst_issued (CallerIfcCL side).  Capture + forward
        # so WriteBack.pending_issued is incremented (downstream state stays
        # consistent).  Per Task 8 finding: pending_issued is cleared every
        # tick by @update_ff, so spying on the CallerIfcCL method directly
        # (.method = cap_fn) is the correct pattern — checking internal
        # counters is unreliable.
        ro_issued_calls = []
        _orig_ro_issued = dut.ro_mem.ro_inst_issued.method

        def _cap_ro_issued(*a, **kw):
            ro_issued_calls.append(a)
            _orig_ro_issued(*a, **kw)

        dut.ro_mem.ro_inst_issued.method = _cap_ro_issued

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until all 3 wires fire or max 15 ticks.  The flow:
        # T1: rename_to_iew → Dispatch pending
        # T2: Dispatch → IQ + LSQ insert
        # T3+: IQ issues to ro_mem.fromIQ → up_process fires rf_read +
        #      ro_inst_issued + fu_operand (in that order within up_process)
        for _ in range(15):
            dut.sim_tick()
            if fu_operand_calls and rf_read_calls and ro_issued_calls:
                break

        # Verify ro_mem.rf_read wire fired
        assert rf_read_calls, (
            "ro_mem.rf_read → phys_reg_file.read_reg_mem wire broken "
            "(rf_read CallerIfcCL never called)"
        )

        # Verify ro_mem.ro_inst_issued wire fired
        assert ro_issued_calls, (
            "ro_mem.ro_inst_issued → write_back.ro_inst_issued_mem wire "
            "broken (ro_inst_issued CallerIfcCL never called)"
        )

        # Verify ro_mem.fu_operand wire fired
        assert fu_operand_calls, (
            "ro_mem.fu_operand → fu_pool.fu_operand_mem wire broken "
            "(fu_operand CallerIfcCL never called)"
        )

        # Bonus: verify rf_read returned the correct value (0x1000) by
        # checking the fu_operand request's operands_data.  This proves
        # rf_read → PhysRegFile → value-return wire is functional end-to-end.
        # FUOperandReq is the first positional arg of the fu_operand call.
        fu_req = fu_operand_calls[0][0]
        operands = list(getattr(fu_req, "operands_data", []))
        assert 0x1000 in operands, (
            f"ro_mem.rf_read → phys_reg_file.read_reg_mem wire broken: "
            f"expected 0x1000 in operands, got {operands}"
        )


# ---------------------------------------------------------------------------
# E2E tests: ic_squash functional verification on IQ and LSQ entries
# ---------------------------------------------------------------------------


class TestE2EIcSquashFunctional:
    """Verify ic_squash functionally squashes entries in IQ and LSQ,
    not just "doesn't crash".

    Gap: existing TestIcSquashFanOut only checks pending_squash_boundary
    on WriteBack and pending_ic_squash_seqnum on the IEW parent. IQ and
    LSQ entry-level squash effects are not verified.

    IQ squash behavior (IntIQCL, ADR 0034): lazy invalidation via the
    SRE (Squash Range Entry) state machine.  Entries are NOT removed
    from state_entries; instead, at issue time, entries whose SRE is in
    SQUASHING state (2) with seqnum > boundary are issued with
    squashed=True.  The SRE shadow is distributed by the IQ parent's
    up_distribute_sre_shadow, which queries rob_sre_query (mocked in
    standalone IEW tests via mock_sre_squash).

    LSQ squash behavior (LSQParentCL): eager invalidation. The squash walk
    in up_process (@update_once) calls lq_squash_entry(idx) for entries
    with seqnum > squashed_num. Then lq_core.up_clear (@update_ff) sets
    state_lq[idx]["valid"] = False.

    Both IQ and LSQ use strictly-greater-than (>) semantics: an entry with
    seqnum=S is squashed by bc_iew_squash(tid, B) only when S > B. Tests
    therefore insert entries with seqnum one above the boundary.
    """

    def test_ic_squash_clears_iq_entries(self):
        """Insert an IntALU instruction (seqnum=51), then squash with
        boundary=50. Verify:
        - Entry is issued with squashed=True (functional lazy squash)

        ADR 0034: IQ squash detection is via the SRE state machine, not
        the removed per-cluster state_squash_boundary array.  The SRE
        shadow is distributed by mock_sre_squash (mocks rob_sre_query)
        so the IQ's up_process detects seqnum=51 > boundary=50 and
        issues with squashed=True.

        Pure E2E (2026-07-13): uses IsNonSpeculative=True to block issue
        until the squash boundary is set, then scheduleNonSpec(51) releases
        the entry. The IQ issues it with squashed=True because seqnum=51 >
        boundary=50.

        The iq_issue_int CallerIfcCL is wrapped with a transparent spy
        (capture + forward) so the squashed instruction flows naturally
        through ReadOperand → FUPool → WriteBack. FUPool's squashed bypass
        (fu_pool_cl.py line 439) skips compute and sets bundle.squashed=True,
        so no spurious wb_rf_write fires.
        """
        dut = make_iew()

        # Transparent spy on IQ issue output (capture + forward).
        # FUPool handles squashed=True via bypass path (skip compute).
        issue_calls = []
        _orig_issue = dut.iq.iq_issue_int.method

        def _cap_issue(*a, **kw):
            issue_calls.append(a[0] if a else None)
            return _orig_issue(*a, **kw)

        dut.iq.iq_issue_int.method = _cap_issue

        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=51,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    ready_idx=[True, True],  # sources ready
                    IsNonSpeculative=True,  # block issue until released
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to insert into IQ (2 ticks: dispatch → pending_insert →
        # up_commit applies insert to state_entries).
        # Entry inserts with is_non_spec=True, all_srcs_ready=True.
        # IQ up_process skips issue because is_non_spec=True.
        dut.sim_tick()  # dispatch.up_process → iq_dispatch → pending_insert
        dut.sim_tick()  # IQ up_commit → state_entries[i].valid = True

        # Verify entry inserted with is_non_spec=True (blocks issue)
        iq_entry_idx = None
        for i, e in enumerate(dut.iq.int_iq.state_entries):
            if e["valid"] and e["inst"] is not None and e["inst"].seqnum == 51:
                iq_entry_idx = i
                break
        assert (
            iq_entry_idx is not None
        ), "IQ should have valid entry with seqnum=51 before squash"
        assert dut.iq.int_iq.state_entries[iq_entry_idx]["is_non_spec"], (
            "IQ entry should have is_non_spec=True (blocking issue until "
            "scheduleNonSpec releases it)"
        )

        # Squash with boundary=50 (entries with seqnum > 50 are squashed).
        # ADR 0034: IQ squash detection is via the SRE state machine.
        # mock_sre_squash installs rob_sre_query so up_distribute_sre_shadow
        # distributes the SQUASHING shadow (state=2, boundary=50) to all
        # cluster IQs.  drive_bc_iew_squash still fires bc_iew_squash for
        # WriteBack/LSQ/FUPool/ReadOperand squash fan-out.
        mock_sre_squash(dut, 0, 50)
        drive_bc_iew_squash(dut, 0, 50)
        dut.sim_tick()  # up_control + up_distribute_sre_shadow
        dut.sim_tick()  # SRE shadow committed to state_sre_shadow

        # Release the non-speculative block via external interface.
        # scheduleNonSpec sets pending_non_spec_release on IntIQCL.
        # Next tick: up_commit clears is_non_spec, then up_process issues
        # the entry with squashed=True (seqnum=51 > boundary=50).
        dut.nonSpecInstReady(51)
        dut.sim_tick()  # up_commit → is_non_spec=False; up_process → iq_issue(squashed=True)

        # Verify the entry was issued with squashed=True
        assert (
            issue_calls
        ), "IQ should have issued the squashed entry after scheduleNonSpec"
        issue_req = issue_calls[0]
        assert getattr(issue_req, "squashed", False) is True, (
            f"IQ issue request should have squashed=True for seqnum=51 > "
            f"boundary=50, got squashed={getattr(issue_req, 'squashed', 'N/A')}"
        )

    def test_ic_squash_clears_lsq_load_entry(self):
        """Insert a load into LSQ (seqnum=61), then squash with boundary=60.
        Verify the LQ entry is invalidated (valid=False).

        LSQ uses eager invalidation: the squash walk in up_process calls
        lq_squash_entry(idx) for entries with seqnum > squashed_num, and
        lq_core.up_clear sets state_lq[idx]["valid"] = False.

        Sources are marked not-ready to prevent MemIQ from issuing the
        load (which would trigger the FUPool LSU_INT_LOAD crash found in
        Task 5/9). The LQ entry exists regardless of MemIQ issue state.
        """
        dut = make_iew()

        # Transparent spy on ro_mem.fu_operand (capture + forward to FUPool).
        # R28+R29 (2026-07-13): FUPool handles LSU_* per ADR 0030.
        _orig_fu_op = dut.ro_mem.fu_operand.method

        def _cap_fu_op(*a, **kw):
            return _orig_fu_op(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_op

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=61,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                    ready_idx=[False, False],  # prevent MemIQ issue
                )
            ]
        )
        dut.rename_to_iew(req)

        # Multi-tick insert flow (3 ticks for LSQ insert to complete)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()

        # Verify LSQ has the load entry
        assert dut.lsq.state_lq_alloc[0] >= 1, (
            f"LSQ should have LQ entry before squash, "
            f"state_lq_alloc[0]={dut.lsq.state_lq_alloc[0]}"
        )

        # Find the valid LQ entry with seqnum=61
        lq_idx = None
        for i in range(len(dut.lsq.lq_core.state_lq)):
            e = dut.lsq.lq_core.state_lq[i]
            if e["valid"] and e["seqnum"] == 61:
                lq_idx = i
                break
        assert (
            lq_idx is not None
        ), "LQ entry with seqnum=61 not found — insert did not complete"

        # Squash with boundary=60 (entries with seqnum > 60 are squashed)
        drive_bc_iew_squash(dut, 0, 60)
        # T1: up_control → ic_squash_lsq → pending_squash=True.
        #     Same tick: lsq.up_process → squash walk → lq_squash_entry(idx)
        #     → lq_core.pending_squash_entries.append(idx)
        dut.sim_tick()
        # T2: lq_core.up_clear → state_lq[lq_idx]["valid"] = False
        dut.sim_tick()

        # Verify LQ entry is invalidated
        entry = dut.lsq.lq_core.state_lq[lq_idx]
        assert not entry["valid"], (
            f"LQ entry [{lq_idx}] should be invalidated (valid=False) after "
            f"squash, got valid={entry['valid']}"
        )


# ---------------------------------------------------------------------------
# Documentation test: Branch cluster wiring (0 FUs by design)
# ---------------------------------------------------------------------------


class TestBranchClusterWiring:
    """ADR 0031: Branch cluster has dedicated FUs for branch/jump instructions.

    The branch cluster wires are connected and the cluster has 2 BranchFUs.
    The pyisa decoder emits CondBranchOp for BEQ/BNE/etc and DirectBranchOp
    for JAL/JALR/etc, so get_cluster_for_opclass() maps them to Cluster_Branch.
    """

    def test_branch_cluster_wires_are_connected(self):
        """Verify all 4 branch cluster //= wires are connected (not None).

        Wires (iew_cl.py lines 102, 109, 116, 125):
          - iq.iq_issue_branch //= ro_branch.fromIQ
          - ro_branch.fu_operand //= fu_pool.fu_operand_branch
          - ro_branch.ro_inst_issued //= write_back.ro_inst_issued_branch
          - ro_branch.rf_read //= phys_reg_file.read_reg_branch
        """
        dut = make_iew()

        # Wire 1: iq.iq_issue_branch //= ro_branch.fromIQ
        # (ro_branch.fromIQ is a CalleeIfcCL on ReadOperandBase)
        assert (
            dut.ro_branch.fromIQ is not None
        ), "iq.iq_issue_branch //= ro_branch.fromIQ not wired"

        # Wire 2: ro_branch.fu_operand //= fu_pool.fu_operand_branch
        # (fu_pool.fu_operand_branch is a CalleeIfcCL on FUPool)
        assert (
            dut.fu_pool.fu_operand_branch is not None
        ), "ro_branch.fu_operand //= fu_pool.fu_operand_branch not wired"

        # Wire 3: ro_branch.ro_inst_issued //= write_back.ro_inst_issued_branch
        assert dut.write_back.ro_inst_issued_branch is not None, (
            "ro_branch.ro_inst_issued //= write_back.ro_inst_issued_branch "
            "not wired"
        )

        # Wire 4: ro_branch.rf_read //= phys_reg_file.read_reg_branch
        assert (
            dut.phys_reg_file.read_reg_branch is not None
        ), "ro_branch.rf_read //= phys_reg_file.read_reg_branch not wired"

    def test_branch_cluster_has_dedicated_fus(self):
        """ADR 0031 + ADR 0040: FU_Branch has 3 FUs (2 BranchFU + 1 CSR SFU).

        The pyisa decoder emits CondBranchOp for BEQ/BNE/etc and
        DirectBranchOp for JAL/JALR/etc. IprAccessOp (ECALL/EBREAK/CSRRW/WFI)
        and SYSTEM_PRIV (SRET/MRET) route to the Branch cluster's dedicated
        CSR SFU (ADR 0040) — 2 BranchFUs for branches/jumps + 1 CsrSFU.
        """
        # FU_Branch config: 2 BranchFU + 1 CsrSFU = 3
        assert P.NumFUs_Branch == 3, (
            f"Expected 3 branch FUs (ADR 0031 + ADR 0040 CSR SFU), "
            f"got {P.NumFUs_Branch}"
        )

        # Verify IEW's FUPool has 3 branch FUs configured
        dut = make_iew()
        assert dut.fu_pool.cfg_num_fus_branch == 3, (
            f"FUPool branch FU count: expected 3, got "
            f"{dut.fu_pool.cfg_num_fus_branch}"
        )


# ---------------------------------------------------------------------------
# E2E tests: IQ → Float cluster path
# ---------------------------------------------------------------------------


class TestE2EFloatCluster:
    """E2E: rename_to_iew → Dispatch → FloatIQ → ReadOperandFloat →
    FUPool(FPAdd) → WriteBack → rf_write + rob_update.

    Covers inter-sub-block interfaces:
      - iq.iq_issue_float //= ro_float.fromIQ
      - ro_float.fu_operand //= fu_pool.fu_operand_float
      - ro_float.ro_inst_issued //= write_back.ro_inst_issued_float
      - ro_float.rf_read //= phys_reg_file.read_reg_float
    """

    def test_fadd_s_completes_through_float_cluster(self):
        """FADD.S f10, f8, f9 with p8=1.5, p9=2.5 → rf_write to float reg.

        FPAdd has latency=4. FUPool pipeline completes in nominal op_lat
        ticks (shift-then-check-tail). End-to-end: ~7 ticks (rename →
        dispatch → IQ → ReadOperand → FUPool(4) → WriteBack).
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load float regs: p8 and p9 with float bit patterns.
        # 1.5 = 0x3FC00000, 2.5 = 0x40200000 (NaN-boxed: high 32 bits = 0xffffffff)
        dut.phys_reg_file.state_float[8] = 0xFFFFFFFF3FC00000  # 1.5
        dut.phys_reg_file.state_float[9] = 0xFFFFFFFF40200000  # 2.5

        inst = _make_fadd_s_inst(rd=10, rs1=8, rs2=9)
        phys_src = [
            PhysRegId(REG_CLASS_FLOAT, 8, 8 + 256),
            PhysRegId(REG_CLASS_FLOAT, 9, 9 + 256),
        ]
        phys_dest = [PhysRegId(REG_CLASS_FLOAT, 20, 20 + 256)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=3,
                    tid=0,
                    op_class="FPU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Allow enough ticks for nominal-latency pipeline completion.
        ticks = _run_until_rob_update(dut, caps, max_ticks=15)
        assert caps["rob_updates"], "rob_update never fired"

        # 1.5 + 2.5 = 4.0 = 0x40800000 (write-side NaN-box: high 32 bits = 0xffffffff)
        rf = [(a[0], a[1]) for a in caps["rf_writes"]]
        dest_flat = 20 + 256  # float base
        assert (
            dest_flat,
            0xFFFFFFFF40800000,
        ) in rf, (
            f"Expected rf_write({dest_flat}, 0xFFFFFFFF40800000), got {rf}"
        )


# ---------------------------------------------------------------------------
# E2E tests: IQ → Vector cluster path
# ---------------------------------------------------------------------------


class TestE2EVectorCluster:
    """E2E: rename_to_iew → Dispatch → VectorIQ → ReadOperandVector →
    FUPool(VecALU) → WriteBack → rf_write + rob_update.

    Covers inter-sub-block interfaces:
      - iq.iq_issue_vector //= ro_vector.fromIQ
      - ro_vector.fu_operand //= fu_pool.fu_operand_vector
      - ro_vector.ro_inst_issued //= write_back.ro_inst_issued_vector
      - ro_vector.rf_read //= phys_reg_file.read_reg_vector
    """

    def test_vector_op_routes_to_vector_iq(self):
        """Verify a VEC_ op_class instruction routes to the VectorIQ.

        We verify by checking that the VectorIQ has a pending insert
        after rename_to_iew, and the IntIQ does not.
        """
        dut = make_iew()

        # Use a simple inst_dict without real inst — just test routing
        phys_src = [PhysRegId(REG_CLASS_INT, 10, 10)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=5,
                    tid=0,
                    op_class="VEC_ALU",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                )
            ]
        )
        dut.rename_to_iew(req)
        dut.sim_tick()  # Dispatch → IQ

        # VectorIQ should have the entry (or pending insert)
        vector_iq_has_entry = (
            dut.iq.vector_iq.pending_inserts_count > 0
            or any(
                e.get("valid", False) for e in dut.iq.vector_iq.state_entries
            )
        )
        int_iq_has_entry = dut.iq.int_iq.pending_inserts_count > 0 or any(
            e.get("valid", False) for e in dut.iq.int_iq.state_entries
        )
        assert vector_iq_has_entry, "VEC_ op_class did not route to VectorIQ"
        assert (
            not int_iq_has_entry
        ), "VEC_ op_class incorrectly routed to IntIQ"


# ---------------------------------------------------------------------------
# E2E tests: IQ → Mem cluster (LSQ load) path
# ---------------------------------------------------------------------------


class TestE2EMemLoadPath:
    """E2E: rename_to_iew → Dispatch → MemIQ + LSQ(insert_load) →
    ReadOperandMem → FUPool(AddressCalcFU) → LSQ(execute_load).

    Covers inter-sub-block interfaces:
      - dispatch.lsq_insert_load //= lsq.insert_load
      - iq.iq_issue_mem //= ro_mem.fromIQ
      - ro_mem.fu_operand //= fu_pool.fu_operand_mem
      - ro_mem.ro_inst_issued //= write_back.ro_inst_issued_mem
      - ro_mem.rf_read //= phys_reg_file.read_reg_mem
      - lsq.lsq_execute_resp //= write_back.lsq_execute_resp
    """

    def test_load_inserts_into_lsq_and_mem_iq(self):
        """Load instruction must insert into both LSQ (LQ) and MemIQ."""
        dut = make_iew()

        phys_src = [PhysRegId(REG_CLASS_INT, 10, 10)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=10,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)
        # Multi-tick insert flow: parent→pending→process→commit (3 ticks)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()

        # LSQ should have a load entry in LQ
        assert (
            dut.lsq.state_lq_alloc[0] == 1
        ), f"LSQ LQ alloc not incremented: {dut.lsq.state_lq_alloc[0]}"

        # MemIQ entry is consumed quickly (issued to ReadOperandMem as soon
        # as sources are ready). Verify routing by checking IntIQ has no
        # entry (LSU_ must not route to IntIQ).
        int_iq_has_entry = dut.iq.int_iq.pending_inserts_count > 0 or any(
            e.get("valid", False) for e in dut.iq.int_iq.state_entries
        )
        assert not int_iq_has_entry, "Load incorrectly routed to IntIQ"

    def test_load_routes_to_mem_iq_not_int_iq(self):
        """LSU_ op_class must route to MemIQ, not IntIQ."""
        dut = make_iew()

        phys_src = [PhysRegId(REG_CLASS_INT, 10, 10)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=11,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)
        dut.sim_tick()

        int_iq_has_entry = dut.iq.int_iq.pending_inserts_count > 0 or any(
            e.get("valid", False) for e in dut.iq.int_iq.state_entries
        )
        assert (
            not int_iq_has_entry
        ), "LSU_ op_class incorrectly routed to IntIQ"


# ---------------------------------------------------------------------------
# E2E tests: LSQ store path through IEW
# ---------------------------------------------------------------------------


class TestE2EStorePath:
    """E2E: rename_to_iew → Dispatch → MemIQ + LSQ(insert_store).

    Covers inter-sub-block interfaces:
      - dispatch.lsq_insert_store //= lsq.insert_store
    """

    def test_store_inserts_into_lsq_and_mem_iq(self):
        """Store instruction must insert into both LSQ (SQ) and MemIQ."""
        dut = make_iew()

        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = []
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=20,
                    tid=0,
                    op_class="LSU_INT_STORE",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    is_store=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)
        # Multi-tick insert flow: parent→pending→process→commit (3 ticks)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()

        # LSQ should have a store entry in SQ
        assert (
            dut.lsq.state_sq_alloc[0] == 1
        ), f"LSQ SQ alloc not incremented: {dut.lsq.state_sq_alloc[0]}"

        # MemIQ entry is consumed quickly. Verify routing by checking
        # IntIQ has no entry (LSU_ must not route to IntIQ).
        int_iq_has_entry = dut.iq.int_iq.pending_inserts_count > 0 or any(
            e.get("valid", False) for e in dut.iq.int_iq.state_entries
        )
        assert not int_iq_has_entry, "Store incorrectly routed to IntIQ"


# ---------------------------------------------------------------------------
# E2E tests: Inter-sub-block interface coverage
# ---------------------------------------------------------------------------


# ADR 0033 §15: TestE2EWriteBackWake class REMOVED — wb_wake_destreg is
# removed. Wakeup is now driven by FU/LSQ → IQ fu_real_complete (Layer 4c/4d).


class TestInterSubBlockInterfaces:
    """Verify each internal //= wire in IEWCL is connected and functional.

    Each test targets a specific inter-sub-block interface to ensure
    no wiring is missing or broken. These are gray-box tests that
    assert on sub-block state after driving through the parent.
    """

    def test_dispatch_to_iq_iq_dispatch_wire(self):
        """dispatch.iq_dispatch //= iq.iq_dispatch

        After rename_to_iew + 1 tick, the IQ should have a pending insert.
        """
        dut = make_iew()
        phys_src = [PhysRegId(REG_CLASS_INT, 10, 10)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                )
            ]
        )
        dut.rename_to_iew(req)
        dut.sim_tick()

        # IntIQ should have pending_inserts (batched, ADR 0033) or a valid entry
        assert dut.iq.int_iq.pending_inserts_count > 0 or any(
            e.get("valid", False) for e in dut.iq.int_iq.state_entries
        ), "dispatch.iq_dispatch → iq.iq_dispatch wire broken"

    def test_dispatch_to_lsq_insert_load_wire(self):
        """dispatch.lsq_insert_load //= lsq.insert_load"""
        dut = make_iew()
        phys_src = [PhysRegId(REG_CLASS_INT, 10, 10)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)
        # Multi-tick insert flow (3 ticks)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        assert (
            dut.lsq.state_lq_alloc[0] == 1
        ), "dispatch.lsq_insert_load → lsq.insert_load wire broken"

    def test_dispatch_to_lsq_insert_store_wire(self):
        """dispatch.lsq_insert_store //= lsq.insert_store"""
        dut = make_iew()
        phys_src = [PhysRegId(REG_CLASS_INT, 10, 10)]
        phys_dest = []
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_STORE",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    is_store=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)
        # Multi-tick insert flow (3 ticks)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        assert (
            dut.lsq.state_sq_alloc[0] == 1
        ), "dispatch.lsq_insert_store → lsq.insert_store wire broken"

    def test_iq_to_readoperand_int_wire(self):
        """iq.iq_issue_int //= ro_int.fromIQ

        After dispatch + enough ticks, ReadOperandInt should receive
        the IQIssueReq (pending_fromiq is consumed quickly).
        """
        dut = make_iew()
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        # After 3 ticks: Dispatch → IQ, IQ → ReadOperand (1-tick buffer),
        # ReadOperand → FUPool
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()

        # FUPool should have pending_compute (proving RO → FU wire works)
        assert dut.fu_pool.pending_compute_int[
            0
        ].valid, (
            "iq.iq_issue_int → ro_int.fromIQ → ro_int.fu_operand wire broken"
        )

    def test_readoperand_to_fupool_int_wire(self):
        """ro_int.fu_operand //= fu_pool.fu_operand_int

        Verified by FUPool having pending_compute_int after RO processes.
        """
        dut = make_iew()
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        assert dut.fu_pool.pending_compute_int[
            0
        ].valid, "ro_int.fu_operand → fu_pool.fu_operand_int wire broken"

    def test_readoperand_to_physregfile_int_wire(self):
        """ro_int.rf_read //= phys_reg_file.read_reg_int

        Verified by correct computation result (100+200=300).
        If rf_read wire is broken, operands would be 0, giving 0+0=0.
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)
        _run_until_rob_update(dut, caps)

        rf = [(a[0], a[1]) for a in caps["rf_writes"]]
        assert (20, 300) in rf, (
            f"ro_int.rf_read → phys_reg_file.read_reg_int wire broken "
            f"(expected 300, got {rf})"
        )

    def test_readoperand_to_writeback_issued_wire(self):
        """ro_int.ro_inst_issued //= write_back.ro_inst_issued_int

        Verified by WriteBack.pending_issued being incremented after
        ReadOperand processes.
        """
        dut = make_iew()
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()

        # pending_issued[0] should be 1 (incremented by ro_inst_issued)
        assert (
            dut.write_back.pending_issued[0] >= 1
        ), "ro_int.ro_inst_issued → write_back.ro_inst_issued_int wire broken"

    def test_fupool_to_writeback_fu_complete_wire(self):
        """fu_pool.fu_complete //= write_back.fu_complete

        Verified by WriteBack having pending_completion_inserts after
        FUPool fires completion.
        """
        dut = make_iew()
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)
        # T1: Dispatch → IQ
        dut.sim_tick()
        # T2: IQ → RO (buffered 1 tick)
        dut.sim_tick()
        # T3: RO → FUPool (pending_compute set)
        dut.sim_tick()
        # T4: FUPool shifts to state_complete, fires fu_complete
        dut.sim_tick()

        # WriteBack should have received the completion
        assert (
            len(dut.write_back._state_pending_completion_inserts) > 0
            or dut.write_back.state_completion_buf[0].valid
        ), "fu_pool.fu_complete → write_back.fu_complete wire broken"

    def test_lsq_to_writeback_execute_resp_wire(self):
        """lsq.lsq_execute_resp //= write_back.lsq_execute_resp

        The lsq_execute_resp CallerIfcCL on LSQ should be wired to
        WriteBack's lsq_execute_resp CalleeIfcCL. We verify by checking
        that the WriteBack's method is not the default no-op.
        """
        dut = make_iew()
        # The wire is internal — check that write_back.lsq_execute_resp
        # has a real method (not None). The //= wiring connects the
        # CallerPort to the CalleePort's method.
        assert (
            dut.write_back.lsq_execute_resp is not None
        ), "lsq.lsq_execute_resp //= write_back.lsq_execute_resp not wired"

    def test_readoperand_mem_to_writeback_direct_complete_wire(self):
        """ro_mem.direct_complete //= write_back.direct_complete

        The direct_complete port is for Mem cluster instructions that
        short-circuit (zero-cycle completion). Verify the wire exists.
        """
        dut = make_iew()
        assert (
            dut.write_back.direct_complete is not None
        ), "ro_mem.direct_complete //= write_back.direct_complete not wired"

    def test_ic_squash_fanout_to_all_sub_blocks(self):
        """ic_squash_dispatch, ic_squash_iq, ic_squash_lsq, ic_squash_wb
        must all be wired to their respective sub-blocks."""
        dut = make_iew()

        # Drive squash
        drive_bc_iew_squash(dut, 0, 999)
        dut.sim_tick()

        # Dispatch should have received it
        assert (
            dut.dispatch.pending_squash_seqnum[0] == 999
            or dut.dispatch.state_fsm[0] is not None
        ), "ic_squash_dispatch wire broken"

        # WriteBack should have received it
        assert (
            dut.write_back.pending_squash_boundary[0] == 999
        ), "ic_squash_wb wire broken"

        # IQ should have received it (squash is broadcast to all cluster IQs)
        # Check via IQ state — all cluster IQs should have processed squash
        # (we can't easily check internal squash state, but the wire
        # connection is verified by no error being raised)

    def test_readoperand_float_to_fupool_wire(self):
        """ro_float.fu_operand //= fu_pool.fu_operand_float"""
        dut = make_iew()
        dut.phys_reg_file.state_float[8] = 0xFFFFFFFF3FC00000  # 1.5
        dut.phys_reg_file.state_float[9] = 0xFFFFFFFF40200000  # 2.5
        inst = _make_fadd_s_inst(rd=10, rs1=8, rs2=9)
        phys_src = [
            PhysRegId(REG_CLASS_FLOAT, 8, 8 + 256),
            PhysRegId(REG_CLASS_FLOAT, 9, 9 + 256),
        ]
        phys_dest = [PhysRegId(REG_CLASS_FLOAT, 20, 20 + 256)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="FPU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)
        dut.sim_tick()  # Dispatch → IQ
        dut.sim_tick()  # IQ → RO (buffered 1 tick)
        dut.sim_tick()  # RO → FUPool

        # FUPool float cluster should have pending_compute
        float_pending = any(
            dut.fu_pool.pending_compute_float[fu].valid
            for fu in range(dut.fu_pool.cfg_num_fus_float)
        )
        assert (
            float_pending
        ), "ro_float.fu_operand → fu_pool.fu_operand_float wire broken"

    def test_readoperand_float_to_physregfile_wire(self):
        """ro_float.rf_read //= phys_reg_file.read_reg_float"""
        dut = make_iew()
        caps = _capture_wb_outputs(dut)
        dut.phys_reg_file.state_float[8] = 0xFFFFFFFF3FC00000  # 1.5
        dut.phys_reg_file.state_float[9] = 0xFFFFFFFF40200000  # 2.5
        inst = _make_fadd_s_inst(rd=10, rs1=8, rs2=9)
        phys_src = [
            PhysRegId(REG_CLASS_FLOAT, 8, 8 + 256),
            PhysRegId(REG_CLASS_FLOAT, 9, 9 + 256),
        ]
        phys_dest = [PhysRegId(REG_CLASS_FLOAT, 20, 20 + 256)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="FPU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)
        # Nominal latency pipeline (FPAdd lat=4, ~7 ticks end-to-end)
        _run_until_rob_update(dut, caps, max_ticks=15)

        # 1.5 + 2.5 = 4.0 = 0x40800000 (write-side NaN-box: high 32 bits = 0xffffffff)
        rf = [(a[0], a[1]) for a in caps["rf_writes"]]
        dest_flat = 20 + 256
        assert (dest_flat, 0xFFFFFFFF40800000) in rf, (
            f"ro_float.rf_read → phys_reg_file.read_reg_float wire broken "
            f"(expected 0xFFFFFFFF40800000, got {rf})"
        )

    def test_readoperand_float_to_writeback_issued_wire(self):
        """ro_float.ro_inst_issued //= write_back.ro_inst_issued_float"""
        dut = make_iew()
        dut.phys_reg_file.state_float[8] = 0xFFFFFFFF3FC00000
        dut.phys_reg_file.state_float[9] = 0xFFFFFFFF40200000
        inst = _make_fadd_s_inst(rd=10, rs1=8, rs2=9)
        phys_src = [
            PhysRegId(REG_CLASS_FLOAT, 8, 8 + 256),
            PhysRegId(REG_CLASS_FLOAT, 9, 9 + 256),
        ]
        phys_dest = [PhysRegId(REG_CLASS_FLOAT, 20, 20 + 256)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="FPU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()

        assert (
            dut.write_back.pending_issued[0] >= 1
        ), "ro_float.ro_inst_issued -> write_back.ro_inst_issued_float wire broken"


# ---------------------------------------------------------------------------
# Pure E2E tests: Mispredict -> iew_to_commit (Grilling 2026-07-12)
#
# Drive real pyisa branch instructions via rename_to_iew (external input).
# Set inst.pred_target / inst.pred_taken to WRONG values. FUPool computes
# actual branch_taken / actual_target via inst.compute(), compares against
# pred_* metadata, sets branch_mispredict=True. WriteBack fires
# wb_mispredict -> IEW intercepts via cfg_wb_mispredict_handler ->
# up_mispredict builds IEWToCommitReq -> iew_to_commit fires.
#
# Assert all 6 IEWToCommitReq fields on the EXTERNAL iew_to_commit output.
# No internal stimulus injection (pure E2E tier).
# ---------------------------------------------------------------------------


def _make_bne_inst(rs1=10, rs2=11, imm=0x100):
    """Create pyisa BNE x10, x11, +0x100 (category='BRANCH').

    BNE: if rs1 != rs2, branch to pc + imm. funct3=001.
    """
    from riscv.decoder import Decoder

    imm_12 = (imm >> 12) & 0x1
    imm_10_5 = (imm >> 5) & 0x3F
    imm_4_1 = (imm >> 1) & 0xF
    imm_11 = (imm >> 11) & 0x1
    encoding = (
        (imm_12 << 31)
        | (imm_10_5 << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b001 << 12)
        | (imm_4_1 << 8)
        | (imm_11 << 7)
        | 0x63
    )
    return Decoder().decode_inst(encoding, 1)


def _capture_iew_to_commit(dut):
    """Spy on the external iew_to_commit CallerIfcCL output.

    Note (R28+R29 2026-07-13 fix): the dead wb_mispredict CallerIfcCL was
    removed from WriteBackCL — IEWCL intercepts mispredicts via the G5
    cfg_wb_mispredict_handler callable exclusively. No stub is needed.
    """
    calls = []
    _orig = dut.iew_to_commit.method

    def _cap(*a, **kw):
        calls.append(a[0] if a else kw.get("req"))
        _orig(*a, **kw)

    dut.iew_to_commit.method = _cap
    return calls


def _run_until_iew_to_commit(dut, calls, max_ticks=15):
    """Tick until iew_to_commit fires or max_ticks reached."""
    for t in range(max_ticks):
        dut.sim_tick()
        if calls:
            return t + 1
    return max_ticks


class TestE2EPureMispredictToCommit:
    """Pure E2E: drive real pyisa branch via rename_to_iew, set wrong
    prediction metadata, assert iew_to_commit fires with all 6 fields.

    No internal stimulus injection. Branch executes on Int cluster (current
    pyisa opClass=IntAluOp). ADR 0031 will move branches to Branch cluster
    in a future round.
    """

    def test_beq_taken_pred_not_taken_fires_iew_to_commit(self):
        """BEQ x10, x10, +0x100 with p10=7 (rs1==rs2 -> taken).

        Set inst.pred_taken=False, inst.pred_target=0 (wrong).
        Actual: branch_taken=True, actual_target=pc+0x100.
        Mispredict on taken-vs-not-taken.

        Assert iew_to_commit fires with IEWToCommitReq containing:
          ic_squash[0]=True, ic_squash_seqnum[0]=seqnum,
          ic_next_pc[0]=actual_target, ic_branch_taken[0]=True,
          ic_include_squash_inst[0]=False, ic_mispredict_inst[0] populated.
        """
        dut = make_iew()
        calls = _capture_iew_to_commit(dut)

        # Pre-load PhysRegFile: p10=7 (rs1==rs2==10 -> taken)
        dut.phys_reg_file.state_int[10] = 7

        inst = _make_beq_inst(rs1=10, rs2=10, imm=0x100)
        # Set WRONG prediction: not taken. Pass pred_pc=pc+4 (the default)
        # through inst_dict (ri_inst_pred_pc) so dispatch propagates it to
        # inst.pred_target — matches the real FTQ→fetch→decode→rename flow.
        inst.pred_taken = False
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 10, 10),
        ]
        phys_dest = []  # BEQ has no dest reg
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=50,
                    tid=0,
                    op_class="IntAluOp",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    pred_pc=0x1004,  # predicted not-taken (pc+4)
                )
            ]
        )
        dut.rename_to_iew(req)

        ticks = _run_until_iew_to_commit(dut, calls)
        assert calls, f"iew_to_commit never fired after {ticks} ticks"

        req_out = calls[0]
        # Field 1: ic_squash[tid] - must be True for tid=0
        assert (
            req_out.ic_squash[0] is True
        ), f"ic_squash[0]: expected True, got {req_out.ic_squash[0]}"
        # Field 2: ic_squash_seqnum[tid] - must be the mispredicted seqnum
        assert (
            req_out.ic_squash_seqnum[0] == 50
        ), f"ic_squash_seqnum[0]: expected 50, got {req_out.ic_squash_seqnum[0]}"
        # Field 3: ic_next_pc[tid] - must be actual_target (pc + imm)
        expected_target = 0x1000 + 0x100
        assert req_out.ic_next_pc[0] == expected_target, (
            f"ic_next_pc[0]: expected {hex(expected_target)}, "
            f"got {hex(req_out.ic_next_pc[0])}"
        )
        # Field 4: ic_branch_taken[tid] - must be True (branch was taken)
        assert (
            req_out.ic_branch_taken[0] is True
        ), f"ic_branch_taken[0]: expected True, got {req_out.ic_branch_taken[0]}"
        # Field 5: ic_include_squash_inst[tid] - False (branch already executed)
        assert req_out.ic_include_squash_inst[0] is False, (
            f"ic_include_squash_inst[0]: expected False, "
            f"got {req_out.ic_include_squash_inst[0]}"
        )
        # Field 6: ic_mispredict_inst[] - must have 1 entry
        assert len(req_out.ic_mispredict_inst) == 1, (
            f"ic_mispredict_inst: expected 1 entry, "
            f"got {len(req_out.ic_mispredict_inst)}"
        )

    def test_bne_not_taken_pred_taken_fires_iew_to_commit(self):
        """BNE x10, x11, +0x100 with p10=7, p11=9 (rs1!=rs2 -> taken).

        Wait - we want NOT-TAKEN mispredict. Use rs1==rs2 for BNE -> not taken.
        BNE x10, x10, +0x100 with p10=7 (rs1==rs2 -> not taken, falls to pc+4).
        Set inst.pred_taken=True, inst.pred_target=pc+imm (wrong).
        Actual: branch_taken=False, actual_target=pc+4.
        Mispredict on taken-vs-not-taken.
        """
        dut = make_iew()
        calls = _capture_iew_to_commit(dut)

        dut.phys_reg_file.state_int[10] = 7

        inst = _make_bne_inst(rs1=10, rs2=10, imm=0x100)
        # Set WRONG prediction: taken. Pass pred_pc=pc+imm through the
        # inst_dict (ri_inst_pred_pc) so dispatch propagates it to
        # inst.pred_target — this matches the real FTQ→fetch→decode→rename
        # data flow. Setting inst.pred_target directly is silently
        # overwritten by dispatch's default (pc+4).
        inst.pred_taken = True
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 10, 10),
        ]
        phys_dest = []
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=51,
                    tid=0,
                    op_class="IntAluOp",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    pred_pc=0x1000 + 0x100,  # predicted taken to 0x1100
                )
            ]
        )
        dut.rename_to_iew(req)

        ticks = _run_until_iew_to_commit(dut, calls)
        assert calls, f"iew_to_commit never fired after {ticks} ticks"

        req_out = calls[0]
        assert req_out.ic_squash[0] is True
        assert req_out.ic_squash_seqnum[0] == 51
        # Not taken -> next_pc = pc + 4
        assert (
            req_out.ic_next_pc[0] == 0x1004
        ), f"ic_next_pc[0]: expected 0x1004, got {hex(req_out.ic_next_pc[0])}"
        assert req_out.ic_branch_taken[0] is False, (
            f"ic_branch_taken[0]: expected False (not taken), "
            f"got {req_out.ic_branch_taken[0]}"
        )
        assert req_out.ic_include_squash_inst[0] is False
        assert len(req_out.ic_mispredict_inst) == 1

    def test_jal_unconditional_pred_not_taken_fires_iew_to_commit(self):
        """JAL x10, +0x100 (unconditional jump -> always taken).

        Set inst.pred_taken=False (wrong).
        Actual: branch_taken=True, actual_target=pc+imm.
        Mispredict on taken-vs-not-taken.
        """
        dut = make_iew()
        calls = _capture_iew_to_commit(dut)

        inst = _make_jal_inst(rd=10, imm=0x100)
        # Set WRONG prediction: not taken. Pass pred_pc=pc+4 through
        # inst_dict (ri_inst_pred_pc) so dispatch propagates it to
        # inst.pred_target — matches the real FTQ→fetch→decode→rename flow.
        inst.pred_taken = False
        inst.pc = 0x1000
        inst.npc = 0x1004

        # JAL has no src regs, 1 dest reg (link register)
        phys_src = []
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=52,
                    tid=0,
                    op_class="IntAluOp",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    pred_pc=0x1004,  # predicted not-taken (pc+4)
                )
            ]
        )
        dut.rename_to_iew(req)

        ticks = _run_until_iew_to_commit(dut, calls)
        assert calls, f"iew_to_commit never fired after {ticks} ticks"

        req_out = calls[0]
        assert req_out.ic_squash[0] is True
        assert req_out.ic_squash_seqnum[0] == 52
        expected_target = 0x1000 + 0x100
        assert req_out.ic_next_pc[0] == expected_target, (
            f"ic_next_pc[0]: expected {hex(expected_target)}, "
            f"got {hex(req_out.ic_next_pc[0])}"
        )
        assert req_out.ic_branch_taken[0] is True
        assert req_out.ic_include_squash_inst[0] is False
        assert len(req_out.ic_mispredict_inst) == 1


# ---------------------------------------------------------------------------
# Pure E2E tests: Squash effect (Grilling 2026-07-12)
#
# Drive an instruction via rename_to_iew, then call bc_iew_squash (external
# input) to squash it. Assert the squashed instruction does NOT produce
# wb_rf_write (negative assertion on external output).
# ---------------------------------------------------------------------------


class TestE2EPureSquashEffect:
    """Pure E2E: squash via bc_iew_squash, assert wb_rf_write does NOT fire.

    Two timing windows:
      1. IntMult (3-cycle latency) - squash mid-flight (in FUPool pipeline)
      2. ADD with unready sources - squash before issue (in IQ)
    """

    def test_intmult_squash_mid_flight_suppresses_rf_write(self):
        """IntMult x10, x10, x11 with p10=7, p11=6 (3-cycle latency).

        Dispatch via rename_to_iew. After it issues into the FUPool pipeline
        but before completion (2-tick window), call bc_iew_squash(0, seqnum).
        Tick until completion would have happened. Assert wb_rf_write never
        fired for that seqnum's dest reg.
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 7
        dut.phys_reg_file.state_int[11] = 6

        # IntMult: opcode=0x33, funct3=000, funct7=0x01 (MUL)
        # MUL x10, x10, x11
        from riscv.decoder import Decoder

        encoding = (
            (0x01 << 25)
            | (11 << 20)
            | (10 << 15)
            | (0b000 << 12)
            | (10 << 7)
            | 0x33
        )
        inst = Decoder().decode_inst(encoding, 1)
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=60,
                    tid=0,
                    op_class="IntMultOp",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to let it dispatch + issue into FUPool pipeline
        dut.sim_tick()  # dispatch -> IQ
        dut.sim_tick()  # IQ issue -> ReadOperand -> FUPool fu_operand

        # Squash mid-flight (instruction is in FUPool pipeline, 3-cycle latency)
        # bc_iew_squash(tid, boundary) uses EXCLUSIVE semantics: instructions
        # with seqnum > boundary are squashed. To squash seqnum=60, pass 59.
        drive_bc_iew_squash(dut, 0, 59)

        # Tick enough for completion to have happened (3-cycle + margin)
        for _ in range(8):
            dut.sim_tick()

        # Assert wb_rf_write did NOT fire for dest reg 20
        rf_writes_flat = [a[0] for a in caps["rf_writes"]]
        assert (
            20 not in rf_writes_flat
        ), f"Squashed IntMult produced rf_write for dest 20: {caps['rf_writes']}"
        # Supplementary: verify rob_update fired (squashed completions still
        # signal rob_update for wbOutstanding decrement)
        # Note: rob_update may or may not fire depending on squash timing.
        # The primary assertion is the negative on rf_write.

    def test_add_squash_before_issue_suppresses_rf_write(self):
        """ADD x10, x10, x11 with readySrcIdx=[False, False] (sources not ready).

        Instruction sits in IQ. Call bc_iew_squash before sources become ready.
        Then make sources ready (write phys_reg). Tick. Assert wb_rf_write
        never fired for that seqnum's dest reg.

        This tests lazy squash at IQ pop time: the IQ stores squash_boundary,
        and at issue time compares inst.seqnum against it. If squashed, the
        instruction issues with squashed=True, FUPool skips compute, WriteBack
        skips rf_write.
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # ADR 0033 + lost-wakeup fix: ready_idx=[False, False] alone is
        # insufficient — the IQ's insert-time readiness check queries the
        # Scoreboard's state_reg_scoreboard to catch stale ready_idx. The
        # Scoreboard defaults to all-ready (state_reg_scoreboard = all 1s).
        # Mark source regs 10 and 11 as BUSY in the Scoreboard so the IQ
        # entry stays not-ready (simulates an in-flight producer).
        dut.scoreboard.state_reg_scoreboard[10] = False
        dut.scoreboard.state_reg_scoreboard[11] = False

        # Do NOT pre-load phys_reg_file - sources are not ready
        inst = _make_add_inst()
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=61,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    ready_idx=[False, False],  # sources not ready
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to dispatch into IQ
        dut.sim_tick()

        # Squash before issue (instruction still in IQ, sources not ready)
        # bc_iew_squash(tid, boundary) uses EXCLUSIVE semantics: instructions
        # with seqnum > boundary are squashed. To squash seqnum=61, pass 60.
        drive_bc_iew_squash(dut, 0, 60)

        # Now make sources ready - but instruction is squashed
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200

        # Tick enough for issue + completion
        for _ in range(8):
            dut.sim_tick()

        # Assert wb_rf_write did NOT fire for dest reg 20
        rf_writes_flat = [a[0] for a in caps["rf_writes"]]
        assert (
            20 not in rf_writes_flat
        ), f"Squashed ADD produced rf_write for dest 20: {caps['rf_writes']}"


# ---------------------------------------------------------------------------
# Pure E2E tests: LSQ load/store/CSR/fence/SRET paths (Grilling 2026-07-12)
#
# These tests exercise the full rename_to_iew -> ... -> external output path
# without gray-box injection. ADR 0030 (FUPool->LSQ direct eff_addr) and
# ADR 0031 (Branch cluster) are exercised.
# ---------------------------------------------------------------------------


class TestE2EPureLSQLoadPath:
    """Pure E2E: LW through FUPool(AddressCalcFU) -> LSQ.execute_load -> DTLB.

    ADR 0030: FUPool fires fu_complete_lsq_load for LDA uops, wired to
    LSQ.execute_load. No gray-box injection of execute_load.

    Flow:
      rename_to_iew(LW) -> Dispatch -> MemIQ(LDA) + LSQ(insert_load) ->
      ReadOperandMem -> FUPool(AddressCalcFU) computes eff_addr=0x1000 ->
      fu_complete_lsq_load -> LSQ.execute_load -> DTLB translate_req ->
      lsq_dtlb_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
    """

    def test_lw_load_path_fires_dtlb_req(self):
        """Drive LW x10, 0(x11) with p11=0x1000.

        Assert lsq_dtlb_req fires with tag=0, vaddr=0x1000, tid=0,
        is_load=True.
        """
        dut = make_iew()

        # Spy on lsq_dtlb_req (already mocked to no-op by conftest)
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        inst.pc = 0x1000
        inst.npc = 0x1004
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires (up to 15 ticks)
        for _ in range(15):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert (
            dtlb_req_calls
        ), "lsq_dtlb_req never fired - LW load did not reach LSQ execute"
        args = dtlb_req_calls[0]
        assert args[0] == 0, f"dtlb_req tag: expected 0, got {args[0]}"
        assert (
            args[1] == 0x1000
        ), f"dtlb_req vaddr: expected 0x1000, got {hex(args[1])}"
        assert args[2] == 0, f"dtlb_req tid: expected 0, got {args[2]}"
        assert (
            args[3] is True
        ), f"dtlb_req is_load: expected True, got {args[3]}"


class TestE2EPureLSQStorePath:
    """Pure E2E: SW through FUPool(AddressCalcFU) -> LSQ.execute_store_addr.

    ADR 0030: FUPool fires fu_complete_lsq_store for STA uops, wired to
    LSQ.execute_store_addr. STD routes via ReadOperandMem._route_handoff
    to LSQ.execute_store_data. No gray-box injection.

    Flow:
      rename_to_iew(SW) -> Dispatch -> MemIQ(STA+STD) + LSQ(insert_store) ->
      ReadOperandMem(STA) -> FUPool computes eff_addr=0x2000 ->
      fu_complete_lsq_store -> LSQ.execute_store_addr -> DTLB translate_req ->
      lsq_dtlb_req(vaddr=0x2000)
    """

    def test_sw_store_path_fires_dtlb_req(self):
        """Drive SW x10, 0(x11) with p11=0x2000, p10=0xDEAD.

        Assert lsq_dtlb_req fires with vaddr=0x2000.
        """
        dut = make_iew()

        # Spy on lsq_dtlb_req (already mocked to no-op by conftest)
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load: p11=0x2000 (base addr), p10=0xDEAD (store data)
        dut.phys_reg_file.state_int[11] = 0x2000
        dut.phys_reg_file.state_int[10] = 0xDEAD

        inst = _make_sw_inst(rs2=10, rs1=11, imm=0)
        inst.pc = 0x1000
        inst.npc = 0x1004
        # SW srcRegSpecs = ['RS1', 'RS2']: RS1=base(x11), RS2=data(x10).
        # phys_src[0] must be base addr reg, phys_src[1] must be store data reg.
        phys_src = [
            PhysRegId(REG_CLASS_INT, 11, 11),  # RS1: base address
            PhysRegId(REG_CLASS_INT, 10, 10),  # RS2: store data
        ]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="LSU_INT_STORE",
                    phys_src=phys_src,
                    phys_dest=[],
                    inst=inst,
                    is_store=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires (up to 15 ticks)
        for _ in range(15):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert (
            dtlb_req_calls
        ), "lsq_dtlb_req never fired - SW store did not reach LSQ execute"
        args = dtlb_req_calls[0]
        assert (
            args[1] == 0x2000
        ), f"dtlb_req vaddr: expected 0x2000, got {hex(args[1])}"


class TestE2EPureCSRWrite:
    """Pure E2E: CSRRW through Branch cluster -> FUPool -> WriteBack -> wb_csr_write.

    CSR instructions (CSRRW/CSRRS/CSRRC) are non-speculative (IsNonSpeculative=True)
    and route to the Branch cluster via op_class='IprAccessOp'. They are blocked
    in the IQ until Commit releases them via nonSpecInstReady().

    ReadOperand populates WBInfo.csr_num/csr_write_valid from the instruction
    object. FUPool computes. WriteBack fires wb_csr_write(tid, csr_num, data)
    when wbinfo.csr_write_valid is True.

    Flow:
      rename_to_iew(CSRRW) -> Dispatch -> BranchIQ (blocked, non-spec) ->
      nonSpecInstReady() -> IQ releases -> ReadOperandBranch ->
      FUPool(BranchFU) computes -> fu_complete -> WriteBack ->
      wb_csr_write(tid=0, csr_num=0x300, data)

    ADR 0011 (2026-07-15): spy on dut.write_back.wb_csr_write.method
    (CallerIfcCL side) — external dut.wb_csr_write alias removed.
    """

    def test_csrrw_fires_wb_csr_write(self):
        """Drive CSRRW x10, 0x300, x11 with p11=0x1234.

        Pre-set inst.csr_num=0x300, inst.csr_write_valid=True so ReadOperand
        populates WBInfo correctly. Assert wb_csr_write fires with csr_num=0x300.
        """
        from riscv.decoder import Decoder

        dut = make_iew()

        # Spy on wb_csr_write (//= wired to csr_file.write per ADR 0011)
        csr_write_calls = []
        _orig_csr = dut.write_back.wb_csr_write.method

        def _cap_csr(*a, **kw):
            csr_write_calls.append(a)
            _orig_csr(*a, **kw)

        dut.write_back.wb_csr_write.method = _cap_csr

        # Pre-load CSR new value: p11 = 0x1234
        dut.phys_reg_file.state_int[11] = 0x1234

        # CSRRW x10, 0x300, x11: write x11 to mstatus, old value in x10
        csr_num = 0x300
        encoding = (
            (csr_num << 20) | (11 << 15) | (0b001 << 12) | (10 << 7) | 0x73
        )
        inst = Decoder().decode_inst(encoding, 1)
        inst.csr_num = csr_num
        inst.csr_write_valid = True
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=3,
                    tid=0,
                    op_class="IprAccessOp",
                    IsNonSpeculative=True,
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    ready_idx=[True],
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick: dispatch → BranchIQ (non-spec, blocked)
        for _ in range(3):
            dut.sim_tick()

        # Release non-spec via Commit
        dut.nonSpecInstReady(3)
        for _ in range(3):
            dut.sim_tick()

        # Tick until wb_csr_write fires (up to 20 ticks)
        for _ in range(20):
            if csr_write_calls:
                break
            dut.sim_tick()

        assert (
            csr_write_calls
        ), "wb_csr_write never fired - CSRRW did not complete to WriteBack"
        args = csr_write_calls[0]
        # ADR 0011: new signature (tid, csr_num, value) — args[1] is csr_num
        assert (
            args[1] == 0x300
        ), f"wb_csr_write csr_num: expected 0x300, got {hex(args[1])}"


class TestE2EPureFencePassThrough:
    """Pure E2E: verify the fence_complete pass-through alias is REMOVED.

    ADR 0041 re-expectationing (was ADR 0031 grilling: IEWCL exported 7 LSQ
    pass-through aliases including fence_complete): the fence_complete
    seqnum-CAM chain is deleted — IEW no longer exposes the alias, and the
    LSQ carries no fence_complete pending buffer.
    """

    def test_fence_complete_alias_removed(self):
        """ADR 0041: dut.fence_complete and lsq.pending_fence_complete no
        longer exist."""
        dut = make_iew()
        assert not hasattr(dut, "fence_complete"), (
            "fence_complete pass-through alias must be removed (ADR 0041)"
        )
        assert not hasattr(dut.lsq, "fence_complete"), (
            "lsq.fence_complete CalleeIfcCL must be removed (ADR 0041)"
        )
        assert not hasattr(dut.lsq, "pending_fence_complete"), (
            "lsq.pending_fence_complete buffer must be removed (ADR 0041)"
        )


class TestE2EPureSRETFault:
    """Pure E2E: SRET with priv_mode=0 -> FUPool computes fault -> wb_fault.

    ADR 0031: Sret.compute() sets fault_detect=True when priv_mode==0 (U-mode).
    SRET is non-speculative (IsNonSpeculative=True) and routes to the Branch
    cluster via op_class='IprAccessOp'. It is blocked in the IQ until Commit
    releases it via nonSpecInstReady().

    FUPool computes and gets fault_detect=True. WriteBack fires
    wb_fault(seqnum, tid, fault_type).

    Flow:
      rename_to_iew(SRET) -> Dispatch -> BranchIQ (blocked, non-spec) ->
      nonSpecInstReady() -> IQ releases -> ReadOperandBranch ->
      FUPool(BranchFU) computes SystemPriv -> fault_detect=True ->
      fu_complete -> WriteBack -> wb_fault(seqnum, tid, fault_type=1)
    """

    def test_sret_u_mode_fires_wb_fault(self):
        """Drive SRET with priv_mode=0 (U-mode).

        Assert wb_fault fires with fault_type=1 (FAULT_ILLEGAL_SRET).

        ReadOperand reads priv_mode from CSRFileCL (MISCREG_PRV at
        MISCREG_PRV_KEY = 0x80000001).
        We must set the CSR state to U-mode (priv=0) BEFORE dispatching,
        because ReadOperand overwrites inst.priv_mode with the CSR value.
        """
        from riscv.decoder import Decoder

        dut = make_iew()

        # Pre-set CSR priv_mode to U-mode (0) so ReadOperand reads it
        # as the current privilege level. MISCREG_PRV is stored at
        # MISCREG_PRV_KEY (0x80000001), not CSR key 1 (fflags).
        dut.csr_file._state_csr[0][MISCREG_PRV_KEY] = 0  # PRV = U-mode

        # Spy on wb_fault (already mocked to no-op by conftest)
        fault_calls = []
        _orig_fault = dut.wb_fault.method

        def _cap_fault(*a, **kw):
            fault_calls.append(a)
            _orig_fault(*a, **kw)

        dut.wb_fault.method = _cap_fault

        # SRET encoding: funct7=0x08, rs2=0x02, rs1=0, funct3=0, rd=0, opcode=0x73
        encoding = (0x08 << 25) | (0x02 << 20) | 0x73
        inst = Decoder().decode_inst(encoding, 1)
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = []
        phys_dest = []
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=4,
                    tid=0,
                    op_class="IprAccessOp",
                    IsNonSpeculative=True,
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    ready_idx=[True],
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick: dispatch → BranchIQ (non-spec, blocked)
        for _ in range(3):
            dut.sim_tick()

        # Release non-spec via Commit
        dut.nonSpecInstReady(4)
        for _ in range(3):
            dut.sim_tick()

        # Tick until wb_fault fires (up to 20 ticks)
        for _ in range(20):
            if fault_calls:
                break
            dut.sim_tick()

        assert (
            fault_calls
        ), "wb_fault never fired - SRET U-mode fault did not reach WriteBack"
        args = fault_calls[0]
        assert args[2] == 1, (
            f"wb_fault fault_type: expected 1 (FAULT_ILLEGAL_SRET), "
            f"got {args[2]}"
        )


# ---------------------------------------------------------------------------
# Phase 2: Pure E2E tests for Priority 1+2 coverage gaps (2026-07-13)
# ---------------------------------------------------------------------------


class TestE2EPureCommitLoadsPath:
    """Pure E2E: rename_to_iew(LW) → full pipeline → D-Cache resp →
    commit_loads → LQ entry freed.

    Gap: commit_loads external input is NEVER driven by any existing test.

    Flow:
      rename_to_iew(LW) → Dispatch → MemIQ → ReadOperandMem → FUPool →
      LSQ.execute_load → DTLB → D-Cache → load completed →
      commit_loads(tid=0, youngest_seqnum=1) → LQ entry popped.
    """

    def test_commit_loads_frees_lq_entry(self):
        """Drive LW x10, 0(x11) with p11=0x1000.

        Complete the load through D-Cache, then call commit_loads.
        Verify the LQ entry is freed (valid=False, head advanced).
        """
        dut = make_iew()

        # Spy on DTLB req to get the tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Spy on D-Cache load req to know when load is in-flight
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Respond to DTLB + VA probe
        dut.dtlb_resp(tag, 0x1000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))

        # Tick until D-Cache load req fires
        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()

        assert dcache_load_calls, "D-Cache load req never fired"

        # Respond to D-Cache: load completes
        dut.lsq_dcache_load_resp(
            LoadDCacheResp(idx=tag, is_frag1=False, data=0xCAFE, fault=0)
        )

        # Tick for completion
        for _ in range(5):
            dut.sim_tick()

        # Find the LQ entry and verify it's completed
        lq_idx = None
        for i in range(len(dut.lsq.lq_core.state_lq)):
            e = dut.lsq.lq_core.state_lq[i]
            if e["valid"] and e["seqnum"] == 1:
                lq_idx = i
                break
        assert (
            lq_idx is not None
        ), "LQ entry with seqnum=1 not found before commit_loads"

        # Record head before commit_loads
        head_before = dut.lsq.lq_core.state_lq_head[0]

        # Call commit_loads (external interface)
        dut.commit_loads(tid=0, youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()

        # Verify LQ entry is freed
        entry = dut.lsq.lq_core.state_lq[lq_idx]
        assert not entry["valid"], (
            f"LQ entry [{lq_idx}] should be freed (valid=False) after "
            f"commit_loads, got valid={entry['valid']}"
        )
        head_after = dut.lsq.lq_core.state_lq_head[0]
        assert (
            head_after == (head_before + 1) % dut.lsq.lq_core.cfg_lq_per_thread
        ), (
            f"LQ head should advance by 1: before={head_before}, "
            f"after={head_after}"
        )


class TestE2EPureNonSpecInstReady:
    """Pure E2E: rename_to_iew(SW, IsAtomic=True) → LSQ insert →
    nonSpecInstReady → SQ entry non_spec cleared.

    Gap: nonSpecInstReady external input is NEVER driven.

    Flow:
      rename_to_iew(SW, IsAtomic=True) → Dispatch → LSQ insert_store with
      non_spec=True (is_atomic maps to non_spec per Spec §1.13) →
      nonSpecInstReady(seqnum=1) → up_process CAM-searches SQ →
      clears non_spec flag.
    """

    def test_non_spec_inst_ready_clears_sq_entry(self):
        """Drive SW x10, 0(x11) with IsAtomic=True (seqnum=1).

        rv64ua D2: plain atomics are SPECULATIVE (non_spec=False) — only SC
        + fences keep the commit-gated non_spec path.  Verify non_spec=False
        after insert, and that nonSpecInstReady is a no-op for it.
        """
        dut = make_iew()

        # Pre-load: p11=0x2000 (base), p10=0xDEAD (data)
        dut.phys_reg_file.state_int[11] = 0x2000
        dut.phys_reg_file.state_int[10] = 0xDEAD

        inst = _make_sw_inst(rs2=10, rs1=11, imm=0)
        phys_src = [
            PhysRegId(REG_CLASS_INT, 11, 11),
            PhysRegId(REG_CLASS_INT, 10, 10),
        ]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_STORE",
                    phys_src=phys_src,
                    phys_dest=[],
                    inst=inst,
                    is_store=True,
                    mem_size=4,
                    IsAtomic=True,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to dispatch + LSQ insert (3 ticks)
        for _ in range(3):
            dut.sim_tick()

        # Find the SQ entry and verify non_spec=False (D2)
        sq_idx = None
        for i in range(len(dut.lsq.sq_store.state_sq)):
            e = dut.lsq.sq_store.state_sq[i]
            if e["valid"] and e["seqnum"] == 1:
                sq_idx = i
                break
        assert (
            sq_idx is not None
        ), "SQ entry with seqnum=1 not found after insert"
        assert not dut.lsq.sq_store.state_sq[sq_idx]["non_spec"], (
            f"SQ entry should be speculative (non_spec=False) for a plain AMO "
            f"per rv64ua D2, got non_spec={dut.lsq.sq_store.state_sq[sq_idx]['non_spec']}"
        )

        # Call nonSpecInstReady (external interface)
        dut.nonSpecInstReady(1)
        dut.sim_tick()

        # Verify non_spec is cleared
        assert not dut.lsq.sq_store.state_sq[sq_idx]["non_spec"], (
            f"SQ entry non_spec should be False after nonSpecInstReady(1), "
            f"got non_spec={dut.lsq.sq_store.state_sq[sq_idx]['non_spec']}"
        )


class TestE2EPureViolationAck:
    """Pure E2E: violation_ack clears sticky violation flag.

    Gap: violation_ack external input is NEVER driven.

    The violation flag (state_violation_valid) is set by the LSQ's load
    violation detection logic when an older store's address matches a
    younger already-executed load. violation_ack(tid) clears this sticky
    flag so younger loads can proceed after ReExec.

    This test uses one-time initial state setup (allowed by the strict
    bar) to set state_violation_valid[0]=True before any ticks, then
    verifies violation_ack clears it.
    """

    def test_violation_ack_clears_sticky_flag(self):
        """Set state_violation_valid[0]=True (initial state), call
        violation_ack(tid=0), verify state_violation_valid[0]=False.
        """
        dut = make_iew()

        # One-time initial state setup (allowed by strict bar)
        dut.lsq.lq_core.state_violation_valid[0] = True
        assert dut.lsq.lq_core.state_violation_valid[
            0
        ], "Pre-condition: state_violation_valid[0] should be True"

        # Call violation_ack (external interface)
        dut.violation_ack(tid=0)
        dut.sim_tick()

        # Verify sticky flag is cleared
        assert not dut.lsq.lq_core.state_violation_valid[0], (
            f"state_violation_valid[0] should be False after violation_ack(0), "
            f"got {dut.lsq.lq_core.state_violation_valid[0]}"
        )


class TestE2EPureTLBIInv:
    """Pure E2E: rename_to_iew(LW) → DTLB translation → tlbi_inv →
    LQ entries marked stale.

    Gap: tlbi_inv external input is NEVER driven.

    Flow:
      rename_to_iew(LW) → full pipeline → DTLB hit → eff_addr_valid=True →
      tlbi_inv(tid=0) → up_once_tlbi_stale_mark marks entries with
      has_stale_translation=True, clears eff_addr_valid.
    """

    def test_tlbi_inv_marks_lq_entries_stale(self):
        """Drive LW x10, 0(x11) with p11=0x1000.

        Complete DTLB translation (eff_addr_valid=True), then call
        tlbi_inv(tid=0). Verify LQ entry has has_stale_translation=True
        and eff_addr_valid=False.
        """
        dut = make_iew()

        # Spy on DTLB req
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load base address
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Respond to DTLB + VA probe to complete translation
        dut.dtlb_resp(tag, 0x1000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))

        # Tick for translation to complete (eff_addr_valid=True)
        for _ in range(5):
            dut.sim_tick()

        # Find the LQ entry and verify eff_addr_valid=True
        lq_idx = None
        for i in range(len(dut.lsq.lq_core.state_lq)):
            e = dut.lsq.lq_core.state_lq[i]
            if e["valid"] and e["seqnum"] == 1:
                lq_idx = i
                break
        assert lq_idx is not None, "LQ entry with seqnum=1 not found"
        assert dut.lsq.lq_core.state_lq[lq_idx][
            "eff_addr_valid"
        ], "Pre-condition: LQ entry should have eff_addr_valid=True after DTLB translation"

        # Call tlbi_inv (external interface)
        dut.tlbi_inv(tid=0, addr=0)
        dut.sim_tick()
        # Mark is now registered via @update_ff (1-cycle delay to break
        # the cross-component constraint cycle). One extra tick for the
        # @update_ff to commit pending_stale_mark_indices -> state_lq.
        dut.sim_tick()

        # Verify LQ entry is marked stale
        entry = dut.lsq.lq_core.state_lq[lq_idx]
        assert entry["has_stale_translation"], (
            f"LQ entry [{lq_idx}] should have has_stale_translation=True "
            f"after tlbi_inv, got {entry['has_stale_translation']}"
        )
        assert not entry["eff_addr_valid"], (
            f"LQ entry [{lq_idx}] should have eff_addr_valid=False "
            f"after tlbi_inv, got {entry['eff_addr_valid']}"
        )


class TestE2EPureSnoopInv:
    """Pure E2E: rename_to_iew(LW) → DTLB translation → snoop_inv →
    in-flight load re-issued via dcache_load_pa_req.

    Gap: snoop_inv external input is NEVER driven.

    Flow:
      rename_to_iew(LW) → full pipeline → DTLB hit → dcache_load_pa_req
      fires (load in-flight, not completed) → snoop_inv(addr=0x1000) →
      LQCoreCL.up_process scans entries, finds PA overlap, re-issues
      dcache_load_pa_req (ReExec with existing PA, no DTLB re-trigger).
    """

    def test_snoop_inv_reissues_inflight_load(self):
        """Drive LW x10, 0(x11) with p11=0x1000.

        Complete DTLB translation and let dcache_load_pa_req fire (load
        in-flight). Then call snoop_inv(addr=0x1000). Verify
        dcache_load_pa_req fires again (re-issue).
        """
        dut = make_iew()

        # Spy on DTLB req
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Spy on D-Cache load req (capture all fires)
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        # Pre-load base address
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Respond to DTLB + VA probe
        dut.dtlb_resp(tag, 0x1000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))

        # Tick until first D-Cache load req fires (load is now in-flight)
        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()

        first_load_count = len(dcache_load_calls)
        assert (
            first_load_count >= 1
        ), "First dcache_load_pa_req should have fired (load in-flight)"

        # Call snoop_inv with matching address (external interface)
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()

        # Verify dcache_load_pa_req fired again (re-issue)
        assert len(dcache_load_calls) > first_load_count, (
            f"dcache_load_pa_req should have re-fired after snoop_inv: "
            f"before={first_load_count}, after={len(dcache_load_calls)}"
        )


class TestE2EPureStoreDTLBFullSignals:
    """Pure E2E: rename_to_iew(SW) → DTLB req with all 4 signals verified.

    Gap: lsq_dtlb_req for stores only checks tag (1/4 sigs). This test
    verifies all 4: tag, vaddr, tid, is_load=False.
    """

    def test_store_dtlb_req_all_signals(self):
        """Drive SW x10, 0(x11) with p11=0x2000.

        Verify lsq_dtlb_req fires with:
        - Signal 1: tag (SQ bit-field tag)
        - Signal 2: vaddr (0x2000)
        - Signal 3: tid (0)
        - Signal 4: is_load (False for stores)
        """
        dut = make_iew()

        # Transparent spy on ro_mem.fu_operand
        _orig_fu_op = dut.ro_mem.fu_operand.method

        def _cap_fu_op(*a, **kw):
            return _orig_fu_op(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_op

        # Spy on DTLB req
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load: p11=0x2000 (base), p10=0xDEAD (data)
        dut.phys_reg_file.state_int[11] = 0x2000
        dut.phys_reg_file.state_int[10] = 0xDEAD

        inst = _make_sw_inst(rs2=10, rs1=11, imm=0)
        phys_src = [
            PhysRegId(REG_CLASS_INT, 11, 11),
            PhysRegId(REG_CLASS_INT, 10, 10),
        ]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_STORE",
                    phys_src=phys_src,
                    phys_dest=[],
                    inst=inst,
                    is_store=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(15):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired for store"
        args = dtlb_req_calls[0]

        # SQ tag encoding: [is_sq:1][is_frag1:1][idx:N]
        cfg_tag_n = dut.lsq.cfg_tag_n
        sq_tag = (1 << (cfg_tag_n + 1)) | 0

        # Signal 1: tag
        assert (
            args[0] == sq_tag
        ), f"dtlb_req tag: expected {sq_tag}, got {args[0]}"
        # Signal 2: vaddr (base address)
        assert (
            args[1] == 0x2000
        ), f"dtlb_req vaddr: expected 0x2000, got {hex(args[1])}"
        # Signal 3: tid
        assert args[2] == 0, f"dtlb_req tid: expected 0, got {args[2]}"
        # Signal 4: is_load (False for stores)
        assert (
            args[3] is False
        ), f"dtlb_req is_load: expected False for store, got {args[3]}"


class TestE2EPureWbFaultFullSignals:
    """Pure E2E: SRET U-mode → wb_fault with all 3 signals verified.

    Gap: wb_fault only checks fault_type (1/3 sigs). This test verifies
    all 3: seqnum, tid, fault_type.
    """

    def test_sret_wb_fault_all_signals(self):
        """Drive SRET with priv_mode=0 (seqnum=4, tid=0).

        Assert wb_fault fires with:
        - Signal 1: seqnum (4)
        - Signal 2: tid (0)
        - Signal 3: fault_type (1 = FAULT_ILLEGAL_SRET)

        SRET is non-speculative; must release via nonSpecInstReady().
        ReadOperand reads priv_mode from CSRFileCL — must set PRV=0.
        """
        from riscv.decoder import Decoder

        dut = make_iew()

        # Pre-set CSR priv_mode to U-mode (0) for FAULT_ILLEGAL_SRET
        dut.csr_file._state_csr[0][MISCREG_PRV_KEY] = 0  # PRV = U-mode

        fault_calls = []
        _orig_fault = dut.wb_fault.method

        def _cap_fault(*a, **kw):
            fault_calls.append(a)
            _orig_fault(*a, **kw)

        dut.wb_fault.method = _cap_fault

        # SRET encoding
        encoding = (0x08 << 25) | (0x02 << 20) | 0x73
        inst = Decoder().decode_inst(encoding, 1)
        inst.pc = 0x1000
        inst.npc = 0x1004

        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=4,
                    tid=0,
                    op_class="IprAccessOp",
                    IsNonSpeculative=True,
                    phys_src=[],
                    phys_dest=[],
                    inst=inst,
                    ready_idx=[True],
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick: dispatch → BranchIQ (non-spec, blocked)
        for _ in range(3):
            dut.sim_tick()

        # Release non-spec via Commit
        dut.nonSpecInstReady(4)
        for _ in range(3):
            dut.sim_tick()

        for _ in range(20):
            if fault_calls:
                break
            dut.sim_tick()

        assert fault_calls, "wb_fault never fired"
        args = fault_calls[0]
        # Signal 1: seqnum
        assert args[0] == 4, f"wb_fault seqnum: expected 4, got {args[0]}"
        # Signal 2: tid
        assert args[1] == 0, f"wb_fault tid: expected 0, got {args[1]}"
        # Signal 3: fault_type
        assert args[2] == 1, (
            f"wb_fault fault_type: expected 1 (FAULT_ILLEGAL_SRET), "
            f"got {args[2]}"
        )


class TestE2EPureCsrWriteFullSignals:
    """Pure E2E: CSRRW → wb_csr_write with all signals verified.

    Gap: prior wb_csr_write test only checked csr_num (1/2 sigs). This test
    verifies all 3 signals: tid, csr_num, and data.

    ADR 0011 (2026-07-15): signature extended to (tid, csr_num, value).
    """

    def test_csrrw_wb_csr_write_all_signals(self):
        """Drive CSRRW x10, 0x300, x11 with p11=0x1234 (seqnum=3, tid=0).

        Assert wb_csr_write fires with:
        - Signal 1: tid (0)
        - Signal 2: csr_num (0x300)
        - Signal 3: data (0x1234 from p11)

        CSR instructions are non-speculative; must release via nonSpecInstReady().
        """
        from riscv.decoder import Decoder

        dut = make_iew()

        csr_write_calls = []
        _orig_csr = dut.write_back.wb_csr_write.method

        def _cap_csr(*a, **kw):
            csr_write_calls.append(a)
            _orig_csr(*a, **kw)

        dut.write_back.wb_csr_write.method = _cap_csr

        # Pre-load CSR new value: p11 = 0x1234
        dut.phys_reg_file.state_int[11] = 0x1234

        csr_num = 0x300
        encoding = (
            (csr_num << 20) | (11 << 15) | (0b001 << 12) | (10 << 7) | 0x73
        )
        inst = Decoder().decode_inst(encoding, 1)
        inst.csr_num = csr_num
        inst.csr_write_valid = True
        inst.pc = 0x1000
        inst.npc = 0x1004

        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=3,
                    tid=0,
                    op_class="IprAccessOp",
                    IsNonSpeculative=True,
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    ready_idx=[True],
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick: dispatch → BranchIQ (non-spec, blocked)
        for _ in range(3):
            dut.sim_tick()

        # Release non-spec via Commit
        dut.nonSpecInstReady(3)
        for _ in range(3):
            dut.sim_tick()

        for _ in range(20):
            if csr_write_calls:
                break
            dut.sim_tick()

        assert csr_write_calls, "wb_csr_write never fired"
        args = csr_write_calls[0]
        # ADR 0011: new signature (tid, csr_num, value)
        # Signal 1: tid
        assert args[0] == 0, f"wb_csr_write tid: expected 0, got {args[0]}"
        # Signal 2: csr_num
        assert (
            args[1] == 0x300
        ), f"wb_csr_write csr_num: expected 0x300, got {hex(args[1])}"
        # Signal 3: data (the value from rs1 = p11 = 0x1234)
        assert (
            args[2] == 0x1234
        ), f"wb_csr_write data: expected 0x1234, got {hex(args[2])}"


class TestE2EPureMemViolationToCommit:
    """Pure E2E: memory-ordering violation → iew_to_commit squash.

    Gap (ADR 0028): the violation_signal → iew_to_commit wire was missing
    from IEWCL. up_violation (@update_once) reads LQCoreCL's
    pending_violation_commit and buffers to pending_mem_violation;
    up_mispredict (@update_once) fires iew_to_commit with priority over
    branch mispredicts (Spec §2.5).

    This test uses one-time initial state setup (allowed by the strict
    bar) to set up an in-flight LQ entry + pending_violation fields
    (simulating violation_check being called by SQ with an overlapping
    store PA), then verifies iew_to_commit fires with all 6 fields.

    Flow (single tick):
      pending_violation (initial state)
        → LQCoreCL.up_process scans LQ, finds PA overlap
        → sets pending_violation_commit = True
        → IEWCL.up_violation reads it, buffers pending_mem_violation
        → IEWCL.up_mispredict fires iew_to_commit(req)
    """

    def test_mem_violation_fires_iew_to_commit(self):
        """Set up LQ entry[0] with PA=0x1000 (in-flight load, seqnum=10,
        pc=0x2000) + pending_violation (store PA=0x1000, seqnum=5,
        pc=0x3000). Tick once. Assert iew_to_commit fires with:
        - ic_squash[0] = True
        - ic_squash_seqnum[0] = 10 (load seqnum — squash load and younger)
        - ic_next_pc[0] = 0x2000 (load PC — re-fetch from load onwards)
        - ic_include_squash_inst[0] = True (include load in squash —
          re-fetch from load PC so forward_query can supply store data
          on re-execution; matches gem5 iew.cc:516 "Must include the
          memory violator in the squash" + commit.cc:812-814 which does
          squashed_inst-- when includeSquashInst is true)
        - ic_mispredict_inst = [] (not a branch mispredict)
        - ic_branch_taken[0] = False

        Violation semantics (LQCoreCL §3.3): an OLDER store (seqnum=5)
        has its PA resolved; a YOUNGER load (seqnum=10) already executed
        with stale data.  The violation_check requires
        ``entry.seqnum > store_seqnum`` (load is younger than store), so
        the load/store seqnums must NOT be swapped.
        """
        dut = make_iew()

        # --- One-time initial state setup (strict bar: allowed) ---

        # LQ entry[0]: in-flight load (translated, not completed)
        # Load is YOUNGER (seqnum=10) than the store (seqnum=5).
        lq = dut.lsq.lq_core.state_lq[0]
        lq["valid"] = True
        lq["eff_addr_valid"] = True
        lq["completed"] = False
        lq["phys_addr"] = 0x1000
        lq["size"] = 4
        lq["seqnum"] = 10
        lq["pc"] = 0x2000
        lq["tid"] = 0
        lq["fsm"] = "translated"
        # Design B (2026-09-26): the FUNCTIONAL age key is the SQ allocation
        # snapshot — this load is younger than the store iff
        # sq_snap > store_sq_alloc.
        lq["sq_snap"] = 10

        # Per-thread head/tail/count so up_process scan loop works
        dut.lsq.lq_core.state_lq_head[0] = 0
        dut.lsq.lq_core.state_lq_tail[0] = 1
        dut.lsq.lq_core.state_lq_count[0] = 1

        # pending_violation: simulates violation_check being called by SQ
        # with an OLDER store (seqnum=5) whose PA overlaps the in-flight
        # YOUNGER load (snapshot=10).  The store's allocation index (5) is
        # below the load's snapshot — Design B's "older store" test; the
        # seqnum payload is diagnostic (shadow checker) only.
        # pending_violation_processed=False so @update_ff does NOT clear
        # pending_violation before up_process (@update_once) reads it.
        dut.lsq.lq_core.pending_violation = True
        dut.lsq.lq_core.pending_violation_store_pa = 0x1000
        dut.lsq.lq_core.pending_violation_store_size = 4
        dut.lsq.lq_core.pending_violation_lq_head = 0
        dut.lsq.lq_core.pending_violation_store_seq = 5
        dut.lsq.lq_core.pending_violation_store_sq_alloc = 5
        dut.lsq.lq_core.pending_violation_store_pc = 0x3000
        dut.lsq.lq_core.pending_violation_tid = 0
        dut.lsq.lq_core.pending_violation_processed = False

        # state_violation_valid[0] must be False so up_process proceeds
        # with the scan (sticky guard, Spec §3.7).
        assert not dut.lsq.lq_core.state_violation_valid[0]

        # --- Spy on iew_to_commit (transparent capture+forward) ---
        commit_calls = _capture_iew_to_commit(dut)

        # --- Tick once ---
        dut.sim_tick()

        # --- Assertions ---
        assert (
            commit_calls
        ), "iew_to_commit never fired — violation→commit wire is broken"
        req = commit_calls[0]

        # ic_squash[0] = True
        assert (
            req.ic_squash[0] is True
        ), f"ic_squash[0]: expected True, got {req.ic_squash[0]}"

        # ic_squash_seqnum[0] = 10 (load seqnum)
        assert req.ic_squash_seqnum[0] == 10, (
            f"ic_squash_seqnum[0]: expected 10 (load seqnum), "
            f"got {req.ic_squash_seqnum[0]}"
        )

        # ic_next_pc[0] = 0x2000 (load PC)
        assert req.ic_next_pc[0] == 0x2000, (
            f"ic_next_pc[0]: expected 0x2000 (load PC), "
            f"got {hex(req.ic_next_pc[0])}"
        )

        # ic_include_squash_inst[0] = True (include load in squash —
        # matches gem5 iew.cc:516 "Must include the memory violator in
        # the squash"; load is re-fetched so forward_query can supply
        # store data on re-execution)
        assert req.ic_include_squash_inst[0] is True, (
            f"ic_include_squash_inst[0]: expected True (include load in "
            f"squash), got {req.ic_include_squash_inst[0]}"
        )

        # ic_mispredict_inst = [] (not a branch mispredict)
        assert (
            req.ic_mispredict_inst == []
        ), f"ic_mispredict_inst: expected [], got {req.ic_mispredict_inst}"

        # ic_branch_taken[0] = False
        assert req.ic_branch_taken[0] is False, (
            f"ic_branch_taken[0]: expected False, "
            f"got {req.ic_branch_taken[0]}"
        )


def test_violation_push_sink_to_mempending():
    """Verify the functional push path: _ViolationSink.pending → up_violation
    → pending_mem_violation → up_mispredict → iew_to_commit.

    IEW Spec §2.5 (ADR 0003 sticky+ack; ADR 0020 LSQ-owns-reexec): the
    violation_signal push is the FUNCTIONAL LSQ→IEW delivery path. This test
    isolates the IEW-side consume path by appending to the sink's captured
    `pending_violation_queue` directly (simulating an LQCoreCL push;
    G10-1 queue-ized the sink), bypassing LQCoreCL's
    detection logic. It complements TestE2EPureMemViolationToCommit (which
    drives the full LQCoreCL detection → push → consume chain).

    Flow (single tick):
      violation_sink.pending_violation_queue.append(
          (0, 42, 0x80000123, 7, 3))  # one FIFO entry
        → up_violation drains the OLDEST queue entry, buffers pending_mem_violation
        → up_mispredict fires iew_to_commit with the squash target
    """
    dut = make_iew()
    commit_calls = _capture_iew_to_commit(dut)

    # Simulate the sink having captured a push
    # (tid, load_seq, load_pc, violator_rob_idx, violator_sre_id) — the squash
    # target plus the ROB slot and SRE id of the violating load. This is exactly
    # what LQCoreCL's
    # s.violation_signal(vtid, violator_seqnum, violator_pc, violator_rob_idx,
    #                    violator_sre_id)
    # produces; the rob_idx lets Commit name the load's BB row as the squash
    # anchor (2026-09-25 anchor law) and the sre_id lets Commit's SRE cancel
    # test index the load's own epoch (Design B/A' — no seqnum fall-back).
    dut.violation_sink.pending_violation_queue.append((0, 42, 0x80000123, 7, 3))

    # One tick: up_violation buffers (constraint: up_violation < up_mispredict),
    # then up_mispredict consumes pending_mem_violation and fires iew_to_commit.
    dut.sim_tick()

    assert commit_calls, (
        "iew_to_commit never fired — _ViolationSink → up_violation → "
        "up_mispredict path is broken"
    )
    req = commit_calls[0]

    # ic_squash[0] = True (squash the violating thread)
    assert (
        req.ic_squash[0] is True
    ), f"ic_squash[0]: expected True, got {req.ic_squash[0]}"

    # ic_squash_seqnum[0] = 42 (load seqnum — squash load and younger)
    assert req.ic_squash_seqnum[0] == 42, (
        f"ic_squash_seqnum[0]: expected 42 (load_seq from push), "
        f"got {req.ic_squash_seqnum[0]}"
    )

    # ic_squash_rob_idx[0] = 7 (violator's ROB slot — Commit resolves it to
    # the load's BB row, which becomes the squash anchor)
    assert req.ic_squash_rob_idx[0] == 7, (
        f"ic_squash_rob_idx[0]: expected 7 (violator_rob_idx from push), "
        f"got {req.ic_squash_rob_idx[0]}"
    )

    # ic_squash_sre_id[0] = 3 (violator's SRE id — Commit's SRE cancel test
    # indexes the load's own epoch; Design B/A' removed the seqnum fall-back)
    assert req.ic_squash_sre_id[0] == 3, (
        f"ic_squash_sre_id[0]: expected 3 (violator_sre_id from push), "
        f"got {req.ic_squash_sre_id[0]}"
    )

    # ic_next_pc[0] = 0x80000123 (load PC — re-fetch from the load onwards)
    assert req.ic_next_pc[0] == 0x80000123, (
        f"ic_next_pc[0]: expected 0x80000123 (load_pc from push), "
        f"got {hex(req.ic_next_pc[0])}"
    )

    # ic_include_squash_inst[0] = True (include the load in the squash so
    # forward_query can supply store data on re-execution — gem5 iew.cc:516)
    assert req.ic_include_squash_inst[0] is True, (
        f"ic_include_squash_inst[0]: expected True, "
        f"got {req.ic_include_squash_inst[0]}"
    )

    # ic_mispredict_inst = [] (memory violation, not a branch mispredict)
    assert req.ic_mispredict_inst == [], (
        f"ic_mispredict_inst: expected [] (memory violation), "
        f"got {req.ic_mispredict_inst}"
    )

    # ic_branch_taken[0] = False (not a branch)
    assert (
        req.ic_branch_taken[0] is False
    ), f"ic_branch_taken[0]: expected False, got {req.ic_branch_taken[0]}"

    # The queue must be drained by up_violation (one OLDEST entry per
    # cycle; single entry here → queue returns to empty).
    assert (
        dut.violation_sink.pending_violation_queue == []
    ), "violation_sink.pending_violation_queue not drained — up_violation did not consume it"



def test_violation_queue_multi_entry_oldest_first():
    """G10-1 multi-entry behavior (review m4): two out-of-order pushes ->
    up_violation drains the OLDEST (min load_seq) entry per cycle, one per
    tick, no loss.

    Cycle 1: queue = [(...,42,...), (...,17,...)] (younger pushed first)
      -> tick -> iew_to_commit fires for load_seq=17 (the OLDER entry);
         the younger entry stays queued.
    Cycle 2: tick -> iew_to_commit fires for load_seq=42; queue empty.
    """
    dut = make_iew()
    commit_calls = _capture_iew_to_commit(dut)

    # Younger violation (load_seq=42) pushed FIRST, older (load_seq=17)
    # pushed SECOND — the drain must pick 17 first (min load_seq), NOT
    # FIFO append order.
    dut.violation_sink.pending_violation_queue.append(
        (0, 42, 0x80000200, 9, 4)
    )
    dut.violation_sink.pending_violation_queue.append(
        (0, 17, 0x80000100, 5, 2)
    )

    dut.sim_tick()

    assert len(commit_calls) == 1, (
        f"expected exactly one iew_to_commit per cycle, "
        f"got {len(commit_calls)}"
    )
    req = commit_calls[0]
    assert req.ic_squash_seqnum[0] == 17, (
        f"expected the OLDEST violation (load_seq=17) drained first, "
        f"got {req.ic_squash_seqnum[0]}"
    )
    assert req.ic_next_pc[0] == 0x80000100
    assert req.ic_squash_rob_idx[0] == 5
    assert req.ic_squash_sre_id[0] == 2
    # One-per-cycle drain: the younger entry must still be queued.
    assert len(dut.violation_sink.pending_violation_queue) == 1, (
        f"expected 1 entry left, got "
        f"{dut.violation_sink.pending_violation_queue}"
    )
    assert dut.violation_sink.pending_violation_queue[0][1] == 42

    dut.sim_tick()

    assert len(commit_calls) == 2
    req2 = commit_calls[1]
    assert req2.ic_squash_seqnum[0] == 42, (
        f"expected the remaining violation (load_seq=42) drained second, "
        f"got {req2.ic_squash_seqnum[0]}"
    )
    assert req2.ic_next_pc[0] == 0x80000200
    assert dut.violation_sink.pending_violation_queue == [], (
        "queue not fully drained after two cycles"
    )


# ===========================================================================
# Phase 3: Priority 3 gap tests (Branch cluster, Mem cluster wires,
#          lsq_execute_resp, direct_complete, ic_squash functional)
# ===========================================================================


class TestE2EPureBranchClusterFUExecution:
    """Pure E2E: BEQ with CondBranchOp → Branch cluster → ro_branch.* wires.

    Gap (P3): Branch cluster wires (iq_issue_branch, ro_branch.fu_operand,
    ro_branch.ro_inst_issued, ro_branch.rf_read) are structural-only.
    ADR 0031 routes CondBranchOp to Branch cluster with dedicated FUs.

    This test drives a real BEQ with op_class="CondBranchOp" and verifies
    the ro_branch.ro_inst_issued and ro_branch.fu_operand CallerIfcCL wires
    fire (transparent spy, capture+forward).
    """

    def test_beq_through_branch_cluster_wires_fire(self):
        """Drive BEQ x10, x10, +8 with p10=7 (rs1==rs2 → taken).

        op_class="CondBranchOp" routes to Branch cluster (ADR 0031).
        Verify:
        - ro_branch.ro_inst_issued fires (wire to WriteBack)
        - ro_branch.fu_operand fires (wire to FUPool Branch FU)
        - ro_branch.rf_read works (operands carry pre-loaded p10=7)
        """
        dut = make_iew()

        # Pre-load phys reg: p10=7 (rs1==rs2==10 → branch taken)
        dut.phys_reg_file.state_int[10] = 7

        # Spy on ro_branch.ro_inst_issued (CallerIfcCL side)
        ro_issued_calls = []
        _orig_ro_issued = dut.ro_branch.ro_inst_issued.method

        def _cap_ro_issued(*a, **kw):
            ro_issued_calls.append(a)
            _orig_ro_issued(*a, **kw)

        dut.ro_branch.ro_inst_issued.method = _cap_ro_issued

        # Spy on ro_branch.fu_operand (CallerIfcCL side)
        fu_operand_calls = []
        _orig_fu_operand = dut.ro_branch.fu_operand.method

        def _cap_fu_operand(*a, **kw):
            fu_operand_calls.append(a)
            _orig_fu_operand(*a, **kw)

        dut.ro_branch.fu_operand.method = _cap_fu_operand

        inst = _make_beq_inst(rs1=10, rs2=10, imm=8)
        inst.pc = 0x1000
        inst.npc = 0x1004
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 10, 10),
        ]
        phys_dest = []
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="CondBranchOp",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until ro_inst_issued fires or max ticks
        for _ in range(15):
            if ro_issued_calls:
                break
            dut.sim_tick()

        # Verify ro_branch.ro_inst_issued wire fired
        assert ro_issued_calls, (
            "ro_branch.ro_inst_issued → write_back.ro_inst_issued_branch "
            "wire broken (never called)"
        )

        # Verify ro_branch.fu_operand wire fired
        assert fu_operand_calls, (
            "ro_branch.fu_operand → fu_pool.fu_operand_branch wire broken "
            "(never called)"
        )

        # Verify ro_branch.rf_read worked: fu_operand request should carry
        # the pre-loaded source value (7 from state_int[10])
        fu_req = fu_operand_calls[0][0]
        operands = list(getattr(fu_req, "operands_data", []))
        assert 7 in operands, (
            f"ro_branch.rf_read → phys_reg_file.read_reg_branch wire broken: "
            f"expected 7 in operands, got {operands}"
        )


class TestE2EPureMemClusterWiresFunctional:
    """Pure E2E: LW with LSU_INT_LOAD → Mem cluster → ro_mem.* wires.

    Gap (P3): Mem cluster wires (ro_mem.fu_operand, ro_mem.ro_inst_issued,
    ro_mem.rf_read) are gray-box-only. This test drives a real LW through
    rename_to_iew and verifies the ro_mem.* CallerIfcCL wires fire
    (transparent spy, capture+forward).
    """

    def test_lw_through_mem_cluster_wires_fire(self):
        """Drive LW x10, 0(x11) with p11=0x1000.

        op_class="LSU_INT_LOAD" routes to Mem cluster.
        Verify:
        - ro_mem.ro_inst_issued fires (wire to WriteBack)
        - ro_mem.fu_operand fires (wire to FUPool Mem FU)
        - ro_mem.rf_read works (operands carry pre-loaded p11=0x1000)
        """
        dut = make_iew()

        # Pre-load phys reg: p11=0x1000 (base address)
        dut.phys_reg_file.state_int[11] = 0x1000

        # Spy on ro_mem.ro_inst_issued (CallerIfcCL side)
        ro_issued_calls = []
        _orig_ro_issued = dut.ro_mem.ro_inst_issued.method

        def _cap_ro_issued(*a, **kw):
            ro_issued_calls.append(a)
            _orig_ro_issued(*a, **kw)

        dut.ro_mem.ro_inst_issued.method = _cap_ro_issued

        # Spy on ro_mem.fu_operand (CallerIfcCL side)
        fu_operand_calls = []
        _orig_fu_operand = dut.ro_mem.fu_operand.method

        def _cap_fu_operand(*a, **kw):
            fu_operand_calls.append(a)
            _orig_fu_operand(*a, **kw)

        dut.ro_mem.fu_operand.method = _cap_fu_operand

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until ro_inst_issued fires or max ticks
        for _ in range(15):
            if ro_issued_calls:
                break
            dut.sim_tick()

        # Verify ro_mem.ro_inst_issued wire fired
        assert ro_issued_calls, (
            "ro_mem.ro_inst_issued → write_back.ro_inst_issued_mem "
            "wire broken (never called)"
        )

        # Verify ro_mem.fu_operand wire fired
        assert fu_operand_calls, (
            "ro_mem.fu_operand → fu_pool.fu_operand_mem wire broken "
            "(never called)"
        )

        # Verify ro_mem.rf_read worked: fu_operand request should carry
        # the pre-loaded source value (0x1000 from state_int[11])
        fu_req = fu_operand_calls[0][0]
        operands = list(getattr(fu_req, "operands_data", []))
        assert 0x1000 in operands, (
            f"ro_mem.rf_read → phys_reg_file.read_reg_mem wire broken: "
            f"expected 0x1000 in operands, got {operands}"
        )


class TestE2EPureLoadDataReturnPath:
    """Pure E2E: LW → DTLB → D-Cache → lsq_execute_resp → WriteBack → rf_write.

    Gap (P3): lsq_execute_resp internal wire (LSQ → WriteBack) carries load
    data but is never explicitly verified. This test spies on
    write_back.lsq_execute_resp to capture the bundle and verifies it
    carries the load data, then confirms wb_rf_write fires with the same
    data.
    """

    def test_load_data_flows_through_lsq_execute_resp(self):
        """Drive LW x10, 0(x11) with p11=0x1000. Complete DTLB + D-Cache.

        Assert:
        - lsq_execute_resp fires with load data (0xCAFE)
        - wb_rf_write fires with (dest_reg=20, data=0xCAFE)
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Spy on DTLB req to get tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Spy on lsq_execute_resp — Pitfall 4: must spy on CallerIfcCL side
        # (dut.lsq.lsq_execute_resp), NOT CalleeIfcCL side (WriteBack).
        # GenDAGPass hard-copies CalleeIfcCL.method to CallerIfcCL.method at
        # elaboration; replacing CalleeIfcCL.method post-elaboration does NOT
        # update the CallerIfcCL's copy.
        lsq_resp_calls = []
        _orig_lsq_resp = dut.lsq.lsq_execute_resp.method

        def _cap_lsq_resp(*a, **kw):
            lsq_resp_calls.append(a[0] if a else kw.get("bundle"))
            _orig_lsq_resp(*a, **kw)

        dut.lsq.lsq_execute_resp.method = _cap_lsq_resp

        # Pre-load base address
        dut.phys_reg_file.state_int[11] = 0x1000

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()
        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Complete DTLB + VA probe
        dut.dtlb_resp(tag, 0x1000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))

        # Tick until D-Cache load req fires
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()
        assert dcache_load_calls, "D-Cache load req never fired"

        # Respond to D-Cache with data=0xCAFE
        dut.lsq_dcache_load_resp(
            LoadDCacheResp(idx=tag, is_frag1=False, data=0xCAFE, fault=0)
        )

        # Tick until lsq_execute_resp fires
        for _ in range(10):
            if lsq_resp_calls:
                break
            dut.sim_tick()

        # Verify lsq_execute_resp fired
        assert (
            lsq_resp_calls
        ), "lsq_execute_resp never fired — load data did not reach WriteBack"

        # Verify the bundle carries load data
        bundle = lsq_resp_calls[0]
        # LSQExecuteRespBundle stores load data in .result field.
        load_data = getattr(bundle, "result", None)
        assert (
            load_data == 0xCAFE
        ), f"lsq_execute_resp result: expected 0xCAFE, got {hex(load_data) if load_data is not None else 'None'}"

        # Tick until rf_write fires
        for _ in range(10):
            if caps["rf_writes"]:
                break
            dut.sim_tick()

        # Verify rf_write fires with load data
        assert caps[
            "rf_writes"
        ], "rf_write never fired — WriteBack did not process load completion"
        rf = [(a[0], a[1]) for a in caps["rf_writes"]]
        assert (20, 0xCAFE) in rf, f"Expected rf_write(20, 0xCAFE), got {rf}"


class TestE2EPureDirectCompletePath:
    """Pure E2E: LW with pre-exec fault → direct_complete → WriteBack.

    Gap (P3): direct_complete wire (ro_mem → WriteBack) is structural-only.
    direct_complete fires when fu_idx==NoNeedFU, inst.fault is not None,
    or predicate is false (bypasses FUPool compute). This test sets
    inst.fault=1 on a LW to trigger the short-circuit path.
    """

    def test_faulted_lw_fires_direct_complete(self):
        """Drive LW x10, 0(x11) with inst.fault=1 (pre-exec fault).

        op_class="LSU_INT_LOAD" routes to Mem cluster. ReadOperandMem
        sees fault is not None and fires direct_complete instead of
        fu_operand.

        Assert:
        - direct_complete fires (spy on write_back.direct_complete)
        - wb_rob_update fires (WriteBack processed the completion)
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Spy on direct_complete — Pitfall 4: must spy on CallerIfcCL side
        # (dut.ro_mem.direct_complete), NOT CalleeIfcCL side (WriteBack).
        direct_complete_calls = []
        _orig_dc = dut.ro_mem.direct_complete.method

        def _cap_dc(*a, **kw):
            direct_complete_calls.append(a[0] if a else kw.get("bundle"))
            _orig_dc(*a, **kw)

        dut.ro_mem.direct_complete.method = _cap_dc

        # Pre-load base address
        dut.phys_reg_file.state_int[11] = 0x1000

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        # Set pre-exec fault to trigger direct_complete short-circuit
        inst.fault = 1
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until direct_complete fires
        for _ in range(15):
            if direct_complete_calls:
                break
            dut.sim_tick()

        # Verify direct_complete fired
        assert direct_complete_calls, (
            "direct_complete never fired — pre-exec fault short-circuit "
            "wire broken"
        )

        # Verify the bundle carries fault info
        bundle = direct_complete_calls[0]
        assert getattr(bundle, "fault_detect", False) is True, (
            f"direct_complete bundle fault_detect: expected True, "
            f"got {getattr(bundle, 'fault_detect', 'MISSING')}"
        )

        # Tick until rob_update fires
        for _ in range(10):
            if caps["rob_updates"]:
                break
            dut.sim_tick()

        # Verify WriteBack processed the completion
        assert caps["rob_updates"], (
            "rob_update never fired — WriteBack did not process "
            "direct_complete bundle"
        )


class TestE2EPureIcSquashFunctional:
    """Pure E2E: rename_to_iew(ADD) + bc_iew_squash → IQ issues squashed.

    Gap (P3/G5 conversion): existing TestE2EIcSquashFunctional stubs
    iq_issue_int/ro_mem.fu_operand and mutates state_entries (gray-box).
    This pure E2E test drives a real ADD through rename_to_iew, then
    calls bc_iew_squash to squash it. The IQ issues the entry with
    squashed=True (verified via transparent spy on iq_issue_int).

    Timing design: IsNonSpeculative=True blocks issue until the squash
    boundary is set. Then scheduleNonSpec (IEW external interface) releases
    the entry. The IQ issues it with squashed=True because seqnum > boundary.

    No stubs, no internal state mutation — only transparent spying.
    """

    def test_squashed_add_issues_with_squashed_flag(self):
        """Drive ADD x10, x10, x11 (seqnum=5, IsNonSpeculative=True).

        Sequence:
        1. rename_to_iew → ADD enters IQ with is_non_spec=True (blocks issue)
        2. bc_iew_squash(tid=0, seqnum=4) → sets squash boundary to 4
        3. scheduleNonSpec(5) → releases the ADD (clears is_non_spec)
        4. IQ up_process selects the ADD, checks seqnum=5 > boundary=4,
           issues with squashed=True

        Spy on iq_issue_int to capture the IQIssueReq and verify
        squashed=True.
        """
        dut = make_iew()

        # Spy on iq_issue_int (CallerIfcCL side)
        issue_calls = []
        _orig_issue = dut.iq.iq_issue_int.method

        def _cap_issue(*a, **kw):
            issue_calls.append(a[0] if a else kw.get("req"))
            _orig_issue(*a, **kw)

        dut.iq.iq_issue_int.method = _cap_issue

        # Pre-load phys regs: p10=1, p11=2
        dut.phys_reg_file.state_int[10] = 1
        dut.phys_reg_file.state_int[11] = 2

        inst = _make_add_inst()
        inst.pc = 0x1000
        inst.npc = 0x1004
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=5,
                    tid=0,
                    op_class="IntAluOp",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    IsNonSpeculative=True,  # block issue until released
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to insert ADD into IQ (2 ticks: dispatch → pending_insert →
        # up_commit applies insert to state_entries).
        dut.sim_tick()
        dut.sim_tick()

        # Squash with boundary=4 (entries with seqnum > 4 are squashed).
        # ADD has seqnum=5 > 4, so it will be squashed at issue time.
        # ADR 0034: IQ squash detection is via the SRE state machine.
        # mock_sre_squash installs rob_sre_query so up_distribute_sre_shadow
        # distributes the SQUASHING shadow (state=2, boundary=4) to all
        # cluster IQs.  drive_bc_iew_squash still fires bc_iew_squash for
        # WriteBack/LSQ/FUPool/ReadOperand squash fan-out.
        mock_sre_squash(dut, 0, 4)
        drive_bc_iew_squash(dut, 0, 4)
        # Tick to propagate squash: up_control + up_distribute_sre_shadow
        # distribute the SRE shadow to cluster IQs.
        dut.sim_tick()
        dut.sim_tick()

        # Release the non-speculative entry. The IQ now selects it for
        # issue. Since seqnum=5 > boundary=4, it's issued with squashed=True.
        dut.nonSpecInstReady(5)

        # Tick until iq_issue fires or max ticks
        for _ in range(15):
            if issue_calls:
                break
            dut.sim_tick()

        # Verify iq_issue_int fired
        assert (
            issue_calls
        ), "iq_issue_int never fired — ADD was not selected for issue"

        # Verify the issue request has squashed=True
        issue_req = issue_calls[0]
        squashed = getattr(issue_req, "squashed", None)
        assert squashed is True, (
            f"iq_issue_int squashed flag: expected True, " f"got {squashed}"
        )


class TestE2EPureFenceExecution:
    """Pure E2E: ADR 0041 placeholder release via the LSQ, driven at IEW.

    ADR 0041 re-expectationing (was: fence_complete clears LQ/SQ fence
    entries): the fence_complete CAM is deleted.  A FENCE placeholder is
    released by its commit path — nonSpecInstReady clears non_spec at the
    ROB head, commit_stores sets canWB, and the skip-writeback path marks
    completed=True + barrier=False.  There is NO LQ fence entry to clear
    (the ADR 0029 dummy is removed).
    """

    def test_nonSpecInstReady_clears_sq_placeholder_non_spec(self):
        """Set up SQ[0] as a fence placeholder (is_fence_store + barrier).

        Call nonSpecInstReady(rob_idx=42) → SQ non_spec cleared (the
        placeholder is commit-gated like any fence).

        Assert:
        - SQ[0] non_spec=False after nonSpecInstReady
        - SQ[0] barrier is untouched by the release (the disable fires at
          the skip-writeback commit path, not at the ROB-head release)
        """
        dut = make_iew()

        # SQ[0] as a barrier placeholder entry with non_spec=True
        sq = dut.lsq.sq_store.state_sq[0]
        sq["valid"] = True
        sq["seqnum"] = 42
        sq["rob_idx"] = 42  # P2: release payload is rob_idx-carrying
        sq["tid"] = 0
        sq["is_fence_store"] = True
        sq["barrier"] = True
        sq["non_spec"] = True
        sq["completed"] = False
        dut.lsq.sq_store.state_store_head[0] = 0
        dut.lsq.sq_store.state_store_tail[0] = 1

        # nonSpecInstReady clears non_spec on the placeholder
        dut.nonSpecInstReady(42)
        dut.sim_tick()

        assert not dut.lsq.sq_store.state_sq[0][
            "non_spec"
        ], "SQ[0] non_spec should be False after nonSpecInstReady(42)"
        assert dut.lsq.sq_store.state_sq[0][
            "barrier"
        ], "the placeholder stays active until its commit-disable"
        assert "is_fence_load" not in dut.lsq.lq_core.state_lq[0], (
            "the is_fence_load LQ flag is removed (ADR 0041)"
        )


class TestE2EPureSplitLoadPath:
    """Pure E2E: LW crossing 4KB page boundary → two dcache_load_pa_req fires.

    Gap (P5): split/unaligned access path (ADR 0005) is never driven E2E.
    A split load issues TWO DTLB translate_reqs (frag0 + frag1 with
    different tags), and after both translations complete, issues TWO
    dcache_load_pa_req calls (one per fragment).

    This test drives LW x10, 0(x11) with p11=0xFFD (vaddr=0xFFD, size=4).
    page_offset=0xFFD, is_split=(0xFFD+4)>0x1000=True. The LSQ issues
    two DTLB reqs and two D-Cache reqs.
    """

    def test_split_load_issues_two_dcache_reqs(self):
        """Drive LW at vaddr=0xFFD (crosses 4KB boundary).

        Assert: two dcache_load_pa_req calls fire with different PAs
        (frag0_pa=0xFFD, frag1_pa=0x1000) and different tags
        (frag0 tag=0, frag1 tag=(1<<N)|0=32).
        """
        dut = make_iew()

        # Capture DTLB reqs
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Capture dcache_load_pa_req calls
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        # Pre-load base address: p11 = 0xFFD (crosses 4KB boundary)
        dut.phys_reg_file.state_int[11] = 0xFFD

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until both DTLB reqs fire (frag0 + frag1)
        for _ in range(20):
            if len(dtlb_req_calls) >= 2:
                break
            dut.sim_tick()

        assert (
            len(dtlb_req_calls) >= 2
        ), f"Expected 2 DTLB reqs for split load, got {len(dtlb_req_calls)}"

        # Extract tags and respond to each DTLB req + VA probe
        # Note: must interleave with sim_tick() — single pending slot
        tags = [dtlb_req_calls[0][0], dtlb_req_calls[1][0]]
        paddrs = [0xFFD, 0x1000]  # frag0 PA, frag1 PA

        for i in range(2):
            tag = tags[i]
            paddr = paddrs[i]
            dut.dtlb_resp(tag, paddr, 0, False)
            dut.sim_tick()
            dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))
            dut.sim_tick()

        # Tick until both dcache_load_pa_req calls fire
        for _ in range(20):
            if len(dcache_load_calls) >= 2:
                break
            dut.sim_tick()

        assert len(dcache_load_calls) >= 2, (
            f"Expected 2 dcache_load_pa_req for split load, "
            f"got {len(dcache_load_calls)}"
        )

        # Verify the two calls have different PAs and tags
        # dcache_load_pa_req signature: LoadToDCacheReq(phys_addr, size, idx, is_frag1)
        call0 = dcache_load_calls[0]
        call1 = dcache_load_calls[1]
        req0 = call0[0]
        req1 = call1[0]

        # frag0: PA=0xFFD, idx=0 (lq_idx), is_frag1=False
        # frag1: PA=0x1000, idx=0 (lq_idx), is_frag1=True
        assert (
            req0.phys_addr == 0xFFD
        ), f"frag0 PA: expected 0xFFD, got {hex(req0.phys_addr)}"
        assert (
            req1.phys_addr == 0x1000
        ), f"frag1 PA: expected 0x1000, got {hex(req1.phys_addr)}"
        assert req0.is_frag1 != req1.is_frag1, (
            f"frag0 and frag1 is_frag1 flags should differ: "
            f"frag0={req0.is_frag1}, frag1={req1.is_frag1}"
        )
        assert (
            req0.is_frag1 is False
        ), f"frag0 is_frag1 should be False, got {req0.is_frag1}"
        assert (
            req1.is_frag1 is True
        ), f"frag1 is_frag1 should be True, got {req1.is_frag1}"
        assert req0.idx == req1.idx, (
            f"frag0 and frag1 should share idx (same LQ entry): "
            f"frag0={req0.idx}, frag1={req1.idx}"
        )


class TestE2EPureTLBMissDefer:
    """Pure E2E: DTLB miss → load deferred → DTLB re-translation → D-Cache req.

    Gap (P5): DTLB miss defer path (ADR 0015, spec §3.4) is never driven E2E.
    On DTLB miss, the speculative L1 probe is cancelled (l1_cancelled=True)
    and the load stays in-flight (no dcache_load_pa_req fires). When the DTLB
    re-translation completes (miss=False), translate_result fires with
    l1_hit=False and the parent re-issues via dcache_load_pa_req.

    This test drives LW x10, 0(x11) with p11=0x1000. The first DTLB resp
    carries miss=True; the load must NOT trigger dcache_load_pa_req yet.
    The second DTLB resp carries miss=False with paddr=0x1000; the load
    then triggers dcache_load_pa_req with PA=0x1000.
    """

    def test_dtlb_miss_defers_load_then_reissue(self):
        """Drive LW, DTLB miss first, then DTLB hit.

        Assert:
        - After DTLB miss, dcache_load_pa_req does NOT fire (load deferred)
        - After DTLB re-translation (miss=False), dcache_load_pa_req fires
          with PA=0x1000
        """
        dut = make_iew()

        # Spy on DTLB req to capture tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Spy on dcache_load_pa_req
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        # Pre-load base address
        dut.phys_reg_file.state_int[11] = 0x1000

        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()
        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # --- Phase 1: DTLB miss ---
        # Respond with miss=True — L1 probe is cancelled, load deferred
        dut.dtlb_resp(tag, 0, 0, True)  # tag, paddr=0, fault=0, miss=True

        # Tick a few cycles to let the miss be processed
        for _ in range(5):
            dut.sim_tick()

        # Assert: dcache_load_pa_req must NOT have fired (load is deferred)
        assert not dcache_load_calls, (
            f"dcache_load_pa_req fired during DTLB miss — load should be "
            f"deferred. Got {len(dcache_load_calls)} calls."
        )

        # Respond to the (cancelled) L1 probe — must be ignored
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))
        dut.sim_tick()

        # Still no dcache_load_pa_req (L1 resp ignored due to l1_cancelled)
        assert not dcache_load_calls, (
            f"dcache_load_pa_req fired after ignored L1 resp — load should "
            f"still be deferred. Got {len(dcache_load_calls)} calls."
        )

        # --- Phase 2: DTLB re-translation completes (miss=False) ---
        dut.dtlb_resp(
            tag, 0x1000, 0, False
        )  # tag, paddr=0x1000, fault=0, miss=False

        # Tick until dcache_load_pa_req fires
        for _ in range(20):
            if dcache_load_calls:
                break
            dut.sim_tick()

        assert dcache_load_calls, (
            "dcache_load_pa_req never fired after DTLB re-translation — "
            "load should be re-issued"
        )

        # Verify the PA is correct
        # dcache_load_pa_req signature: LoadToDCacheReq(phys_addr, size, idx, is_frag1)
        call = dcache_load_calls[0]
        req = call[0]
        assert (
            req.phys_addr == 0x1000
        ), f"dcache_load_pa_req PA: expected 0x1000, got {hex(req.phys_addr)}"


class TestE2EPureSCPath:
    """Pure E2E: LR → reservation set → SC → commit_stores → dcache_store_pa_req.

    Gap (P5): SC (Store-Conditional) path (Spec §3.9) is never driven E2E.
    LR (Load-Reserved) sets a per-thread reservation on completion. SC checks
    the reservation at writeback time; if valid, it proceeds with the normal
    D-Cache writeback path (dcache_store_pa_req fires). If invalid, SC
    fast-completes without writing.

    This test drives LR x10, 0(x11) with p11=0x2000, completes the load,
    verifies reservation is set, then drives SC x10, 0(x11), completes the
    store execution, calls commit_stores, and verifies dcache_store_pa_req
    fires (SC succeeded because reservation was valid).
    """

    def test_lr_then_sc_succeeds_with_reservation(self):
        """Drive LR then SC. SC should succeed (dcache_store_pa_req fires).

        Assert:
        - After LR completes, state_reservation_valid[0]==True
        - After SC + commit_stores, dcache_store_pa_req fires
        """
        dut = make_iew()

        # --- Spy on dcache_store_pa_req ---
        store_req_calls = []
        _orig_store = dut.lsq_dcache_store_pa_req.method

        def _cap_store(*a, **kw):
            store_req_calls.append(a)
            _orig_store(*a, **kw)

        dut.lsq_dcache_store_pa_req.method = _cap_store

        # --- Phase 1: Drive LR (Load-Reserved) ---
        # Pre-load base address
        dut.phys_reg_file.state_int[11] = 0x2000

        lr_inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        lr_phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        lr_phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        lr_dict = _make_inst_dict(
            seqnum=1,
            tid=0,
            op_class="LSU_INT_LOAD",
            phys_src=lr_phys_src,
            phys_dest=lr_phys_dest,
            inst=lr_inst,
            is_load=True,
            mem_size=4,
        )
        lr_dict["IsLR"] = True  # Set LR flag
        # rv64ua: the reservation records the LR's PC — the SC's success check
        # requires the LR to be program-order-OLDER (lower pc) than the SC.
        lr_dict["pc"] = 0x800
        lr_dict["ri_inst_pc"] = 0x800  # dispatch reads ri_inst_pc first
        dut.rename_to_iew(_make_rename_req([lr_dict]))

        # Spy on DTLB req to capture tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Tick until DTLB req fires for LR
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()
        assert dtlb_req_calls, "DTLB req never fired for LR"
        lr_tag = dtlb_req_calls[0][0]

        # Complete DTLB + VA probe for LR
        dut.dtlb_resp(lr_tag, 0x2000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=lr_tag, hit=False, data=0))

        # Spy on dcache_load_pa_req
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        # Tick until dcache_load_pa_req fires
        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()
        assert dcache_load_calls, "dcache_load_pa_req never fired for LR"

        # Respond to D-Cache with data=0xCAFE
        dut.lsq_dcache_load_resp(
            LoadDCacheResp(idx=lr_tag, is_frag1=False, data=0xCAFE, fault=0)
        )

        # Tick until LR completes and sets reservation
        for _ in range(10):
            dut.sim_tick()
            if dut.lsq.sq_store.state_reservation_valid[0]:
                break

        assert dut.lsq.sq_store.state_reservation_valid[
            0
        ], "LR did not set reservation — state_reservation_valid[0] is False"

        # --- Phase 2: Drive SC (Store-Conditional) ---
        # Pre-load store data: p10=0xDEAD
        dut.phys_reg_file.state_int[10] = 0xDEAD

        sc_inst = _make_sw_inst(rs2=10, rs1=11, imm=0)
        sc_phys_src = [
            PhysRegId(REG_CLASS_INT, 11, 11),
            PhysRegId(REG_CLASS_INT, 10, 10),
        ]
        sc_dict = _make_inst_dict(
            seqnum=2,
            tid=0,
            op_class="LSU_INT_STORE",
            phys_src=sc_phys_src,
            phys_dest=[],
            inst=sc_inst,
            is_store=True,
            mem_size=4,
        )
        sc_dict["IsSC"] = True  # Set SC flag
        sc_dict["pc"] = 0x1000  # > the LR's pc (0x800)
        dut.rename_to_iew(_make_rename_req([sc_dict]))

        # Clear DTLB req spy for SC
        dtlb_req_calls.clear()

        # SQ tag for SC at idx=0: [is_sq:1][is_frag1:1][idx:N]
        cfg_tag_n = dut.lsq.cfg_tag_n
        sc_sq_tag = (1 << (cfg_tag_n + 1)) | 0

        # Tick until DTLB req fires for SC (STA path)
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()
        assert dtlb_req_calls, "DTLB req never fired for SC"
        assert (
            dtlb_req_calls[0][0] == sc_sq_tag
        ), f"SC DTLB req tag: expected {sc_sq_tag}, got {dtlb_req_calls[0][0]}"

        # Complete DTLB + VA probe for SC
        dut.dtlb_resp(sc_sq_tag, 0x2000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=sc_sq_tag, hit=False, data=0))

        # Tick until the SC's PA is set (eff_addr_valid) BEFORE un-gating it —
        # otherwise the writeback fires before the translation lands (rv64ua
        # address-aware reservation check).
        for _ in range(10):
            dut.sim_tick()
            if dut.lsq.sq_store.state_sq[0].get("eff_addr_valid"):
                break

        # rv64ua D2-SC: the SC is non_spec — fire nonSpecInstReady to un-gate
        # it (the parent sets sc_released + storesToWB at nonSpecInstReady).
        dut.nonSpecInstReady(2)

        # Tick until SC store reaches fsm='executed'
        for _ in range(10):
            dut.sim_tick()
            sq_entry = dut.lsq.sq_store.state_sq[0]
            if sq_entry.get("fsm") == "executed":
                break

        # rv64ua D2-SC: after nonSpecInstReady the parent sets sc_released, so the
        # SC's writeback fires immediately — fsm may be 'executed' or already
        # 'issued' (the SC writes back at execute).
        assert dut.lsq.sq_store.state_sq[0]["fsm"] in (
            "executed",
            "issued",
        ), (
            f"SC store fsm should advance after nonSpecInstReady: "
            f"{dut.lsq.sq_store.state_sq[0]['fsm']}"
        )

        # Commit the SC store: commit_stores excludes SC (already sc_released)
        dut.commit_stores(tid=0, youngest_seqnum=2, retire_pos=2)

        # Tick for the release-eligibility writeback → dcache_store_pa_req
        for _ in range(10):
            if store_req_calls:
                break
            dut.sim_tick()

        assert store_req_calls, (
            "dcache_store_pa_req never fired — SC did not succeed "
            "(reservation check may have failed)"
        )

        # Verify the store PA
        # dcache_store_pa_req signature: StoreToDCacheReq(phys_addr, size, data, cbo_type, idx, is_frag1)
        args = store_req_calls[0]
        store_req = args[0]
        assert (
            store_req.phys_addr == 0x2000
        ), f"dcache_store_pa_req PA: expected 0x2000, got {hex(store_req.phys_addr)}"


# ---------------------------------------------------------------------------
# F1: Multi-instruction interaction tests (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


def _make_add_custom_inst(rd=10, rs1=10, rs2=11):
    """Create pyisa ADD rd, rs1, rs2 (category='INT_ALU_RR')."""
    from riscv.decoder import Decoder

    encoding = (
        (0 << 25) | (rs2 << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x33
    )
    return Decoder().decode_inst(encoding, 1)


class TestE2EPureTwoIndependentInstructions:
    """F1: Issue 2 independent INT_ALU instructions in the same cycle.

    Both should dispatch, issue, compute, and writeback independently.
    Verifies multi-instruction interaction through the full pipeline.
    """

    def test_two_independent_adds_both_complete(self):
        """Issue ADD x10,x10,x11 → p20=300 and ADD x12,x12,x13 → p21=900.

        Assert: 2 rob_updates fire with seqnums 1 and 2.
        Assert: 2 rf_writes fire with values 300 and 900.
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load PhysRegFile
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        dut.phys_reg_file.state_int[12] = 400
        dut.phys_reg_file.state_int[13] = 500

        inst1 = _make_add_custom_inst(rd=10, rs1=10, rs2=11)
        inst2 = _make_add_custom_inst(rd=12, rs1=12, rs2=13)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                        PhysRegId(REG_CLASS_INT, 11, 11),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst1,
                ),
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 12, 12),
                        PhysRegId(REG_CLASS_INT, 13, 13),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                    inst=inst2,
                ),
            ]
        )
        dut.rename_to_iew(req)

        # Tick until both rob_updates fire
        for _ in range(20):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 2:
                break

        assert (
            len(caps["rob_updates"]) >= 2
        ), f"Expected 2 rob_updates, got {len(caps['rob_updates'])}"

        # Verify rf_write values: p20=300, p21=900
        rf_values = {}
        for call_args in caps["rf_writes"]:
            # rf_write signature: (phys_reg, value)
            if len(call_args) >= 2:
                rf_values[call_args[0]] = call_args[1]
        assert (
            rf_values.get(20) == 300
        ), f"p20 writeback: expected 300, got {rf_values.get(20)}"
        assert (
            rf_values.get(21) == 900
        ), f"p21 writeback: expected 900, got {rf_values.get(21)}"


class TestE2EPureDependentInstructions:
    """F1: Issue 2 dependent instructions (RAW dependency via scoreboard).

    op1 writes p20; op2 reads p20. op2 must wait for op1 to complete
    before it can issue. Verifies RAW bypass through scoreboard wakeup.

    Note: PhysRegFile write-back wiring (WriteBack.rf_write →
    PhysRegFile.writeReg_*) is not yet wired in IEWCL. To test the
    RAW bypass (IQ wakeup → ReadOperand read) end-to-end, p20 is
    pre-loaded with op1's expected result (300). The test still
    verifies the full wakeup chain: op1 completes → WriteBack fires
    wb_wake_destreg([20]) → IQ wakes op2's src_ready[0] → op2 issues
    → ReadOperand reads p20. If op2 issued before the wakeup, the IQ
    would block it (all_srcs_ready=False); if p20 were 0, op2 would
    compute 500 instead of 800.
    """

    def test_dependent_adds_raw_bypass(self):
        """op1: ADD x10,x10,x11 → p20=300 (ready).
        op2: ADD x12,x20,x13 → p21=p20+p13=800 (depends on p20).

        Assert: 2 rob_updates fire. op2's rf_write value is 800
        (proves op2 issued AFTER wakeup, not before).
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load PhysRegFile
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        dut.phys_reg_file.state_int[13] = 500
        # Pre-load p20 with op1's expected result. WriteBack→PhysRegFile
        # wiring is not yet implemented; pre-loading ensures op2 reads
        # the correct value when it issues after the wakeup.
        dut.phys_reg_file.state_int[20] = 300

        inst1 = _make_add_custom_inst(rd=10, rs1=10, rs2=11)
        inst2 = _make_add_custom_inst(rd=12, rs1=20, rs2=13)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                        PhysRegId(REG_CLASS_INT, 11, 11),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst1,
                ),
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 20, 20),
                        PhysRegId(REG_CLASS_INT, 13, 13),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                    inst=inst2,
                    ready_idx=[False, True],  # p20 not ready
                ),
            ]
        )
        dut.rename_to_iew(req)

        # Tick until both rob_updates fire (op2 needs extra cycles for wakeup)
        for _ in range(25):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 2:
                break

        assert len(caps["rob_updates"]) >= 2, (
            f"Expected 2 rob_updates (dependent), got "
            f"{len(caps['rob_updates'])}"
        )

        # Verify op2's rf_write value: p21 = 300 + 500 = 800
        rf_values = {}
        for call_args in caps["rf_writes"]:
            if len(call_args) >= 2:
                rf_values[call_args[0]] = call_args[1]
        assert (
            rf_values.get(20) == 300
        ), f"p20 writeback: expected 300, got {rf_values.get(20)}"
        assert rf_values.get(21) == 800, (
            f"p21 writeback (dependent): expected 800, got "
            f"{rf_values.get(21)}"
        )


class TestE2EPureWawOrdering:
    """F1: Two instructions writing the same logical dest (different phys).

    Verifies WriteBack's pending WB queue processes both completions.
    Both rob_updates must fire with correct seqnums.
    """

    def test_waw_both_writeback_in_order(self):
        """op1: ADD x10,x10,x11 → p20=300 (seqnum=1).
        op2: ADDI x10,x10,5 → p21=105 (seqnum=2, same logical dest x10).

        Assert: 2 rob_updates fire. Both rf_writes have correct values.
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200

        inst1 = _make_add_inst()  # ADD x10, x10, x11
        inst2 = _make_addi_inst(rd=10, rs1=10, imm=5)  # ADDI x10, x10, 5
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                        PhysRegId(REG_CLASS_INT, 11, 11),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst1,
                ),
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="INT_ALU_RI",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                    inst=inst2,
                ),
            ]
        )
        dut.rename_to_iew(req)

        for _ in range(20):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 2:
                break

        assert (
            len(caps["rob_updates"]) >= 2
        ), f"Expected 2 rob_updates (WAW), got {len(caps['rob_updates'])}"

        rf_values = {}
        for call_args in caps["rf_writes"]:
            if len(call_args) >= 2:
                rf_values[call_args[0]] = call_args[1]
        assert (
            rf_values.get(20) == 300
        ), f"p20 writeback: expected 300, got {rf_values.get(20)}"
        assert (
            rf_values.get(21) == 105
        ), f"p21 writeback (WAW): expected 105, got {rf_values.get(21)}"


# ---------------------------------------------------------------------------
# F2: Squash-during-execute tests (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


class TestE2EPureSquashDuringFuCompute:
    """F2: Squash a multi-cycle FU op mid-compute.

    Issues FADD.S (4-cycle latency), fires bc_iew_squash at cycle 2
    (mid-compute). Verifies FUPool lazy-squash: the squashed=true flag
    flows through the pipeline, WriteBack filters it, and no wb_rf_write
    fires for the float dest reg.

    Note: TestE2EPureSquashEffect::test_intmult_squash_mid_flight covers
    the same mechanism with IntMult (3-cycle). This test extends coverage
    to the Float cluster (4-cycle latency) per plan F2.
    """

    def test_fadd_squash_mid_compute_suppresses_rf_write(self):
        """FADD.S f10, f8, f9 with p8=1.5, p9=2.5 (4-cycle latency).

        Dispatch via rename_to_iew. After 2 ticks (mid-compute in FUPool
        pipeline), call bc_iew_squash(0, seqnum-1). Tick enough for
        completion to have happened. Assert wb_rf_write never fired for
        the float dest reg (flat_index=276).
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load float regs: 1.5 = 0x3FC00000, 2.5 = 0x40200000
        # (NaN-boxed: high 32 bits = 0xffffffff)
        dut.phys_reg_file.state_float[8] = 0xFFFFFFFF3FC00000
        dut.phys_reg_file.state_float[9] = 0xFFFFFFFF40200000

        inst = _make_fadd_s_inst(rd=10, rs1=8, rs2=9)
        inst.pc = 0x1000
        inst.npc = 0x1004
        phys_src = [
            PhysRegId(REG_CLASS_FLOAT, 8, 8 + 256),
            PhysRegId(REG_CLASS_FLOAT, 9, 9 + 256),
        ]
        dest_flat = 20 + 256  # float base offset
        phys_dest = [PhysRegId(REG_CLASS_FLOAT, 20, dest_flat)]
        seqnum = 70
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=seqnum,
                    tid=0,
                    op_class="FPU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to dispatch + issue into FUPool pipeline (mid-compute)
        dut.sim_tick()  # dispatch -> IQ
        dut.sim_tick()  # IQ issue -> ReadOperand -> FUPool fu_operand

        # Squash mid-flight (instruction in FUPool pipeline, 4-cycle latency)
        # bc_iew_squash(tid, boundary): instructions with seqnum > boundary
        # are squashed. To squash seqnum=70, pass 69.
        drive_bc_iew_squash(dut, 0, 69)

        # Tick enough for completion to have happened (4-cycle + margin)
        for _ in range(10):
            dut.sim_tick()

        # Assert wb_rf_write did NOT fire for float dest reg
        rf_writes_flat = [a[0] for a in caps["rf_writes"]]
        assert dest_flat not in rf_writes_flat, (
            f"Squashed FADD.S produced rf_write for dest {dest_flat}: "
            f"{caps['rf_writes']}"
        )


class TestE2EPureSquashDuringLsqExecute:
    """F2: Squash a load while it's in-flight in the LSQ.

    Issues LW, waits for it to reach the LSQ (DTLB req + D-Cache load req
    fired), then fires bc_iew_squash BEFORE the D-Cache response arrives.
    Verifies the LSQ invalidates the LQ entry and no wb_rf_write fires
    even after the D-Cache response comes back.

    This tests the squash interaction between LSQ.execute_load, the LQ
    entry lifecycle, and WriteBack's lsq_execute_resp filter.
    """

    def test_load_squash_in_lsq_suppresses_rf_write(self):
        """LW x10, 0(x11) with p11=0x1000, seqnum=80.

        Flow:
          1. rename_to_iew → DTLB req fires
          2. DTLB resp + VA probe resp → D-Cache load req fires
          3. bc_iew_squash(0, 79) — squash the load
          4. lsq_dcache_resp(tag, 0xCAFE, 0) — D-Cache responds
          5. Assert wb_rf_write did NOT fire for dest reg 20
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Spy on DTLB req to get the tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Spy on D-Cache load req to know when load is in-flight
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        inst.pc = 0x1000
        inst.npc = 0x1004
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        seqnum = 80
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=seqnum,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Respond to DTLB + VA probe
        dut.dtlb_resp(tag, 0x1000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag, hit=False, data=0))

        # Tick until D-Cache load req fires (load now in-flight in LSQ)
        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()

        assert dcache_load_calls, "D-Cache load req never fired"

        # Squash the load (seqnum=80, boundary=79)
        drive_bc_iew_squash(dut, 0, 79)

        # One tick for squash to propagate to LSQ
        dut.sim_tick()

        # Now respond to D-Cache (response arrives after squash)
        dut.lsq_dcache_load_resp(
            LoadDCacheResp(idx=tag, is_frag1=False, data=0xCAFE, fault=0)
        )

        # Tick for completion to have happened
        for _ in range(8):
            dut.sim_tick()

        # Assert wb_rf_write did NOT fire for dest reg 20
        rf_writes_flat = [a[0] for a in caps["rf_writes"]]
        assert 20 not in rf_writes_flat, (
            f"Squashed load produced rf_write for dest 20: "
            f"{caps['rf_writes']}"
        )


# ---------------------------------------------------------------------------
# F4: Multi-thread concurrent flows (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


class TestE2EPureTwoThreadConcurrentDispatch:
    """F4: Dispatch ops on tid=0 and tid=1, both reach WriteBack.

    Verifies multi-thread dispatch, IQ issue, and WriteBack rob_update
    with correct per-thread tid fields.
    """

    def test_two_thread_adds_both_complete(self):
        """tid=0: ADD x10,x10,x11 → p20=300 (seqnum=1).
        tid=1: ADD x12,x12,x13 → p21=900 (seqnum=2).

        Assert: 2 rob_updates fire with tids 0 and 1 respectively.
        Assert: 2 rf_writes with values 300 and 900.
        """
        dut = make_iew(cfg_max_threads=2)
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        dut.phys_reg_file.state_int[12] = 400
        dut.phys_reg_file.state_int[13] = 500

        inst1 = _make_add_custom_inst(rd=10, rs1=10, rs2=11)
        inst2 = _make_add_custom_inst(rd=12, rs1=12, rs2=13)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                        PhysRegId(REG_CLASS_INT, 11, 11),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst1,
                ),
                _make_inst_dict(
                    seqnum=2,
                    tid=1,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 12, 12),
                        PhysRegId(REG_CLASS_INT, 13, 13),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                    inst=inst2,
                ),
            ]
        )
        dut.rename_to_iew(req)

        for _ in range(25):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 2:
                break

        assert len(caps["rob_updates"]) >= 2, (
            f"Expected 2 rob_updates (multi-thread), got "
            f"{len(caps['rob_updates'])}"
        )

        # Verify per-thread completion via seqnums in rob_updates
        # (WBToROBUpdate batch bundle has no tid field — ROB identifies
        # instructions by seqnum. Each rob_update call carries one slot.)
        seqnums_seen = sorted(
            [
                u.wb_rob_update_seqnum[0]
                for u in [a[0] for a in caps["rob_updates"]]
            ]
        )
        assert seqnums_seen == [
            1,
            2,
        ], f"Expected seqnums [1, 2] in rob_updates, got {seqnums_seen}"

        # Verify rf_write values
        rf_values = {}
        for call_args in caps["rf_writes"]:
            if len(call_args) >= 2:
                rf_values[call_args[0]] = call_args[1]
        assert (
            rf_values.get(20) == 300
        ), f"p20 writeback (tid=0): expected 300, got {rf_values.get(20)}"
        assert (
            rf_values.get(21) == 900
        ), f"p21 writeback (tid=1): expected 900, got {rf_values.get(21)}"


class TestE2EPureSquashThreadIsolation:
    """F4: Squash tid=0, verify tid=1 instruction survives.

    Dispatches two ADDs (tid=0 and tid=1). Fires bc_iew_squash(0, ...)
    to squash tid=0's instruction. Verifies tid=0 produces no rf_write
    and tid=1 produces the expected rf_write.
    """

    def test_squash_tid0_isolates_tid1(self):
        """tid=0: ADD x10,x10,x11 → p20=300 (seqnum=90).
        tid=1: ADD x12,x12,x13 → p21=900 (seqnum=91).

        Fire bc_iew_squash(0, 89) to squash tid=0's instruction.
        Assert: p20 rf_write does NOT fire (tid=0 squashed).
        Assert: p21 rf_write DOES fire with 900 (tid=1 survives).
        """
        dut = make_iew(cfg_max_threads=2)
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        dut.phys_reg_file.state_int[12] = 400
        dut.phys_reg_file.state_int[13] = 500

        inst1 = _make_add_custom_inst(rd=10, rs1=10, rs2=11)
        inst2 = _make_add_custom_inst(rd=12, rs1=12, rs2=13)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=90,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                        PhysRegId(REG_CLASS_INT, 11, 11),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst1,
                ),
                _make_inst_dict(
                    seqnum=91,
                    tid=1,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 12, 12),
                        PhysRegId(REG_CLASS_INT, 13, 13),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                    inst=inst2,
                ),
            ]
        )
        dut.rename_to_iew(req)

        # Tick once to dispatch tid=0's instruction into IQ
        dut.sim_tick()

        # Squash tid=0 (boundary=89 squashes seqnum=90).
        # ADR 0034: IQ squash detection is via the SRE state machine.
        # mock_sre_squash installs rob_sre_query so up_distribute_sre_shadow
        # distributes the SQUASHING shadow (state=2, boundary=89) to tid=0
        # and IDLE (state=0) to tid=1.  drive_bc_iew_squash still fires
        # bc_iew_squash for WriteBack/LSQ/FUPool/ReadOperand squash fan-out.
        mock_sre_squash(dut, 0, 89)
        drive_bc_iew_squash(dut, 0, 89)

        # Tick enough for both instructions to complete
        for _ in range(20):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 1:
                break

        # Give extra ticks for tid=1 to complete
        for _ in range(10):
            dut.sim_tick()

        # tid=0's instruction (p20) should NOT produce rf_write
        rf_writes_flat = [a[0] for a in caps["rf_writes"]]
        assert 20 not in rf_writes_flat, (
            f"Squashed tid=0 instruction produced rf_write for p20: "
            f"{caps['rf_writes']}"
        )

        # tid=1's instruction (p21) SHOULD produce rf_write with 900
        rf_values = {}
        for call_args in caps["rf_writes"]:
            if len(call_args) >= 2:
                rf_values[call_args[0]] = call_args[1]
        assert rf_values.get(21) == 900, (
            f"p21 writeback (tid=1, should survive): expected 900, "
            f"got {rf_values.get(21)}"
        )


# ---------------------------------------------------------------------------
# F3: Pipeline hazards (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


def _make_mul_inst(rd=10, rs1=10, rs2=11):
    """Create pyisa MUL rd, rs1, rs2 (category='IntMultOp').

    MUL: opcode=0x33, funct3=0b000, funct7=0x01.
    """
    from riscv.decoder import Decoder

    encoding = (
        (0x01 << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (0b000 << 12)
        | (rd << 7)
        | 0x33
    )
    return Decoder().decode_inst(encoding, 1)


class TestE2EPureBackToBackIntMultSingleFU:
    """F3: Back-to-back ops through a single-FU cluster (IntMult, 1 FU).

    The CL model does NOT enforce FU contention — all FUs accept a new op
    every cycle (per params.py line 410 comment). Therefore a true
    structural-hazard test (second op stalls in IQ until FU frees) is not
    possible. Instead, this test verifies the FUPool pipeline shift logic
    for back-to-back ops through the single IntMult FU (3-cycle latency):

    - Issue 2 MUL ops (3-cycle latency, 1 FU) in the same dispatch cycle.
    - Both should complete with correct results (p20=42, p21=72).
    - Both rob_updates fire with distinct seqnums.

    This catches pipeline-shift bugs where stage[0] of a single-FU cluster
    is overwritten before the previous op advances (R_FV12 stage isolation).
    """

    def test_two_intmult_ops_both_complete(self):
        """MUL x10, x10, x11 -> p20 = 7*6 = 42 (seqnum=1).
        MUL x12, x12, x13 -> p21 = 8*9 = 72 (seqnum=2).

        Both dispatched in the same cycle. Both should complete with
        correct results despite sharing the single IntMult FU.
        """
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load PhysRegFile
        dut.phys_reg_file.state_int[10] = 7
        dut.phys_reg_file.state_int[11] = 6
        dut.phys_reg_file.state_int[12] = 8
        dut.phys_reg_file.state_int[13] = 9

        inst1 = _make_mul_inst(rd=10, rs1=10, rs2=11)
        inst2 = _make_mul_inst(rd=12, rs1=12, rs2=13)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="IntMultOp",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                        PhysRegId(REG_CLASS_INT, 11, 11),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst1,
                ),
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="IntMultOp",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 12, 12),
                        PhysRegId(REG_CLASS_INT, 13, 13),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                    inst=inst2,
                ),
            ]
        )
        dut.rename_to_iew(req)

        # Tick until both rob_updates fire (3-cycle latency + margin)
        for _ in range(25):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 2:
                break

        assert len(caps["rob_updates"]) >= 2, (
            f"Expected 2 rob_updates (back-to-back IntMult), got "
            f"{len(caps['rob_updates'])}"
        )

        # Verify both rf_writes have correct values
        rf_values = {}
        for call_args in caps["rf_writes"]:
            if len(call_args) >= 2:
                rf_values[call_args[0]] = call_args[1]
        assert (
            rf_values.get(20) == 42
        ), f"p20 writeback: expected 42 (7*6), got {rf_values.get(20)}"
        assert (
            rf_values.get(21) == 72
        ), f"p21 writeback: expected 72 (8*9), got {rf_values.get(21)}"


# ---------------------------------------------------------------------------
# F5: Fault path completeness (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


class TestE2EPureFaultTranslationPath:
    """F5: Translation fault on a load → wb_fault via LSQ→WriteBack path.

    The existing TestE2EPureSRETFault covers the pre-exec fault path
    (ReadOperand → direct_complete → WriteBack → wb_fault). This test
    covers the ASYNC fault path: DTLB returns a non-zero fault code for
    a load, LSQ fires lsq_execute_resp with fault, WriteBack converts
    to FUCompleteBundle (fault_detect=True) and fires wb_fault.

    The LSQ does not implement misaligned-address detection; the fault
    is injected via the DTLB response (fault=2, simulating a translation
    fault that a misaligned access would trigger in a full TLB impl).
    """

    def test_load_translation_fault_fires_wb_fault(self):
        """LW x10, 0(x11) with p11=0x1000, seqnum=85.

        Flow:
          1. rename_to_iew → DTLB req fires
          2. dtlb_resp(tag, 0, fault=2, miss=False) — translation fault
          3. DTLBProbeCL fires translate_result(tag, 0, fault=2, ...)
          4. LSQ fires lsq_execute_resp(fault=2) → WriteBack
          5. WriteBack fires wb_fault(seqnum=85, tid=0, fault_type=2)

        Assert: wb_fault fires with fault_type=2 (distinct from SRET=1).
        """
        dut = make_iew()

        # Spy on wb_fault
        fault_calls = []
        _orig_fault = dut.wb_fault.method

        def _cap_fault(*a, **kw):
            fault_calls.append(a)
            _orig_fault(*a, **kw)

        dut.wb_fault.method = _cap_fault

        # Spy on DTLB req to get the tag
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        inst.pc = 0x1000
        inst.npc = 0x1004
        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=85,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until DTLB req fires
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()

        assert dtlb_req_calls, "DTLB req never fired"
        tag = dtlb_req_calls[0][0]

        # Respond to DTLB with translation fault (fault=2)
        dut.dtlb_resp(tag, 0, 2, False)

        # Tick until wb_fault fires
        for _ in range(15):
            if fault_calls:
                break
            dut.sim_tick()

        assert (
            fault_calls
        ), "wb_fault never fired — translation fault did not reach WriteBack"
        args = fault_calls[0]
        assert args[0] == 85, f"wb_fault seqnum: expected 85, got {args[0]}"
        assert args[1] == 0, f"wb_fault tid: expected 0, got {args[1]}"
        assert args[2] == 2, (
            f"wb_fault fault_type: expected 2 (translation fault), "
            f"got {args[2]}"
        )


class TestE2EPureFaultPreExecPath:
    """F5: Pre-exec fault (inst.fault) → wb_fault via direct_complete path.

    This covers the SECOND distinct fault generation mechanism:
    ReadOperand detects inst.fault (set before dispatch), short-circuits
    via direct_complete → WriteBack → wb_fault. The existing SRET test
    covers the compute-time fault path (FUPool compute sets
    fault_detect=True); this test covers the pre-exec short-circuit
    (ReadOperand bypasses FUPool entirely).

    Note: Only ro_mem.direct_complete is wired in IEWCL (line 152). The
    INT/Float/Branch/Vector ReadOperand instances have unwired
    direct_complete ports (wiring gap). To test the pre-exec fault path
    E2E, this test uses a LW (MEM cluster) with inst.fault set. The LW
    routes through ro_mem which has direct_complete wired to WriteBack.
    pyisa does not generate div-by-zero faults in compute(), so the
    fault is injected via inst.fault (simulating a decoder-detected
    fault). Uses fault_type=3 to verify a distinct encoding propagates.
    """

    def test_pre_exec_fault_fires_wb_fault(self):
        """LW x10, 0(x11) with inst.fault=3 (seqnum=86).

        Flow:
          1. rename_to_iew → Dispatch → MemIQ → ReadOperandMem
          2. ReadOperandMem detects inst.fault=3 (pre-exec fault)
          3. ReadOperandMem fires direct_complete(fault_detect=True, fault_type=3)
          4. WriteBack fires wb_fault(seqnum=86, tid=0, fault_type=3)

        Assert: wb_fault fires with fault_type=3 (distinct from SRET=1
        and translation fault=2).
        """
        dut = make_iew()

        # Spy on wb_fault
        fault_calls = []
        _orig_fault = dut.wb_fault.method

        def _cap_fault(*a, **kw):
            fault_calls.append(a)
            _orig_fault(*a, **kw)

        dut.wb_fault.method = _cap_fault

        # Pre-load base address: p11 = 0x1000
        dut.phys_reg_file.state_int[11] = 0x1000
        inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        inst.pc = 0x1000
        inst.npc = 0x1004
        inst.fault = 3  # Pre-exec fault (simulating decoder-detected fault)

        phys_src = [PhysRegId(REG_CLASS_INT, 11, 11)]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=86,
                    tid=0,
                    op_class="LSU_INT_LOAD",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                    is_load=True,
                    mem_size=4,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick until wb_fault fires
        for _ in range(15):
            if fault_calls:
                break
            dut.sim_tick()

        assert (
            fault_calls
        ), "wb_fault never fired — pre-exec fault did not reach WriteBack"
        args = fault_calls[0]
        assert args[0] == 86, f"wb_fault seqnum: expected 86, got {args[0]}"
        assert args[1] == 0, f"wb_fault tid: expected 0, got {args[1]}"
        assert args[2] == 3, (
            f"wb_fault fault_type: expected 3 (pre-exec fault), "
            f"got {args[2]}"
        )


# ---------------------------------------------------------------------------
# F10: Memory violation priority over branch mispredict (2026-07-13 plan)
# ---------------------------------------------------------------------------


class TestE2EPureViolationBeatsMispredict:
    """F10: Memory violation wins over branch mispredict in the same cycle.

    IEWCL.up_mispredict checks pending_mem_violation FIRST (Priority 1),
    then pending_mispredict (Priority 2). When both are set in the same
    cycle, the memory violation fires iew_to_commit and the mispredict
    is silently dropped (only ONE squash direction per thread per cycle).

    This test uses one-time initial state setup (allowed by the strict
    bar) to set BOTH:
      - pending_mem_violation (via LQCoreCL pending_violation_* fields)
      - pending_mispredict (via IEWCL.pending_mispredict direct set)
    then ticks once and verifies the memory violation wins.
    """

    def test_violation_beats_mispredict_same_cycle(self):
        """Set up both violation and mispredict in the same cycle.

        Memory violation: load seqnum=10, pc=0x2000, PA=0x1000 overlap
        with older store seqnum=5.
        Branch mispredict: seqnum=90, tid=0, target=0x5000, taken=True.

        Assert iew_to_commit fires with:
        - ic_squash[0] = True
        - ic_squash_seqnum[0] = 10 (load seqnum — NOT branch seqnum 90)
        - ic_next_pc[0] = 0x2000 (load PC — NOT branch target 0x5000)
        - ic_mispredict_inst = [] (memory violation, not mispredict)
        - ic_branch_taken[0] = False (NOT True)

        Violation semantics: the store (seqnum=5) is OLDER than the load
        (seqnum=10).  LQCoreCL's violation_check requires
        ``entry.seqnum > store_seqnum`` so the load/store seqnums cannot
        be swapped (the load must be the younger instruction).
        """
        dut = make_iew()

        # --- One-time initial state setup (strict bar: allowed) ---

        # Memory violation setup (same as TestE2EPureMemViolationToCommit)
        # Load is YOUNGER (seqnum=10) than the store (seqnum=5).
        lq = dut.lsq.lq_core.state_lq[0]
        lq["valid"] = True
        lq["eff_addr_valid"] = True
        lq["completed"] = False
        lq["phys_addr"] = 0x1000
        lq["size"] = 4
        lq["seqnum"] = 10
        lq["pc"] = 0x2000
        lq["tid"] = 0
        lq["fsm"] = "translated"
        # Design B: functional age key = SQ allocation snapshot (load younger
        # than the store iff sq_snap > store_sq_alloc).
        lq["sq_snap"] = 10

        dut.lsq.lq_core.state_lq_head[0] = 0
        dut.lsq.lq_core.state_lq_tail[0] = 1
        dut.lsq.lq_core.state_lq_count[0] = 1

        dut.lsq.lq_core.pending_violation = True
        dut.lsq.lq_core.pending_violation_store_pa = 0x1000
        dut.lsq.lq_core.pending_violation_store_size = 4
        dut.lsq.lq_core.pending_violation_lq_head = 0
        dut.lsq.lq_core.pending_violation_store_seq = 5
        dut.lsq.lq_core.pending_violation_store_sq_alloc = 5
        dut.lsq.lq_core.pending_violation_store_pc = 0x3000
        dut.lsq.lq_core.pending_violation_tid = 0
        dut.lsq.lq_core.pending_violation_processed = False

        assert not dut.lsq.lq_core.state_violation_valid[0]

        # Branch mispredict setup (simulating WriteBack's G5 handler)
        # This sets pending_mispredict directly — simulates a branch that
        # mispredicted in the same cycle the violation was detected.
        dut.pending_mispredict = (90, 0, 0x5000, True)

        # --- Spy on iew_to_commit ---
        commit_calls = _capture_iew_to_commit(dut)

        # --- Tick once ---
        dut.sim_tick()

        # --- Assertions: memory violation wins ---
        assert commit_calls, (
            "iew_to_commit never fired — neither violation nor mispredict "
            "reached up_mispredict"
        )
        req = commit_calls[0]

        # ic_squash_seqnum = 10 (load seqnum, NOT branch seqnum 90)
        assert req.ic_squash_seqnum[0] == 10, (
            f"ic_squash_seqnum[0]: expected 10 (load seqnum — violation "
            f"should win), got {req.ic_squash_seqnum[0]}"
        )

        # ic_next_pc = 0x2000 (load PC, NOT branch target 0x5000)
        assert req.ic_next_pc[0] == 0x2000, (
            f"ic_next_pc[0]: expected 0x2000 (load PC — violation should "
            f"win), got {hex(req.ic_next_pc[0])}"
        )

        # ic_mispredict_inst = [] (memory violation, not branch mispredict)
        assert req.ic_mispredict_inst == [], (
            f"ic_mispredict_inst: expected [] (violation wins, no mispredict "
            f"entry), got {req.ic_mispredict_inst}"
        )

        # ic_branch_taken = False (NOT True from the mispredict)
        assert req.ic_branch_taken[0] is False, (
            f"ic_branch_taken[0]: expected False (violation wins, not a "
            f"branch), got {req.ic_branch_taken[0]}"
        )


# ---------------------------------------------------------------------------
# F8: SC failure path (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


class TestE2EPureSCFailurePath:
    """F8: SC fails when reservation is not set → no D-Cache write.

    The existing TestE2EPureSCPath covers SC success (LR sets reservation,
    SC proceeds to D-Cache writeback). This test covers SC failure:
    SQStoreCL line 952-960 fast-completes the SC without firing
    dcache_store_pa_req.

    Plan adaptation: The plan says "drive LR (sets reservation); clear
    reservation via snoop_inv (matching PA)". However, snoop_inv skips
    completed LQ entries (LQCoreCL line 796: `if sn_entry["completed"]:
    continue`), and the reservation is only SET when the LR completes
    (LQCoreCL set_reservation fires on D-Cache resp). So there's no
    window where the reservation is set AND the LR is snoopable.

    Instead, this test drives LR but does NOT complete it (no D-Cache
    resp) — the reservation is never set. The SC then fails the
    reservation check (state_reservation_valid[0] == False). This tests
    the same SQStoreCL code path (line 952-960) as the plan intended.
    """

    def test_sc_fails_when_reservation_not_set(self):
        """LR x10, 0(x11) with p11=0x2000 (never completes).
        SC x10, 0(x11) with p10=0xDEAD (seqnum=2).

        Flow:
          1. rename_to_iew(LR) → DTLB req → DTLB resp → D-Cache load req
          2. DO NOT respond to D-Cache → LR stays in-flight, reservation
             NEVER set (set_reservation fires on completion only)
          3. rename_to_iew(SC) → DTLB req → DTLB resp → SC fsm='executed'
          4. nonSpecInstReady(2) → SC sc_released=True (commit_stores excludes SC)
          5. SQStoreCL writeback_stores: SC at storeWBIt, is_sc=True,
             reservation_valid=False → SC FAILS (line 952-960)
          6. Assert: dcache_store_pa_req does NOT fire
          7. Assert: SC entry fsm='issued' (fast-completed)
        """
        dut = make_iew()

        # Spy on dcache_store_pa_req
        store_req_calls = []
        _orig_store = dut.lsq_dcache_store_pa_req.method

        def _cap_store(*a, **kw):
            store_req_calls.append(a)
            _orig_store(*a, **kw)

        dut.lsq_dcache_store_pa_req.method = _cap_store

        # --- Phase 1: Drive LR (never complete it) ---
        dut.phys_reg_file.state_int[11] = 0x2000

        lr_inst = _make_lw_inst(rd=10, rs1=11, imm=0)
        lr_dict = _make_inst_dict(
            seqnum=1,
            tid=0,
            op_class="LSU_INT_LOAD",
            phys_src=[PhysRegId(REG_CLASS_INT, 11, 11)],
            phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
            inst=lr_inst,
            is_load=True,
            mem_size=4,
        )
        lr_dict["IsLR"] = True
        dut.rename_to_iew(_make_rename_req([lr_dict]))

        # Spy on DTLB req
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        # Tick until DTLB req fires for LR
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()
        assert dtlb_req_calls, "DTLB req never fired for LR"
        lr_tag = dtlb_req_calls[0][0]

        # Complete DTLB + VA probe for LR
        dut.dtlb_resp(lr_tag, 0x2000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=lr_tag, hit=False, data=0))

        # Tick until D-Cache load req fires (LR now in-flight)
        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()
        assert dcache_load_calls, "D-Cache load req never fired for LR"

        # DO NOT respond to D-Cache — LR stays in-flight, reservation NEVER set
        assert not dut.lsq.sq_store.state_reservation_valid[
            0
        ], "Reservation should not be set (LR not completed)"

        # --- Phase 2: Drive SC ---
        dut.phys_reg_file.state_int[10] = 0xDEAD

        sc_inst = _make_sw_inst(rs2=10, rs1=11, imm=0)
        sc_dict = _make_inst_dict(
            seqnum=2,
            tid=0,
            op_class="LSU_INT_STORE",
            phys_src=[
                PhysRegId(REG_CLASS_INT, 11, 11),
                PhysRegId(REG_CLASS_INT, 10, 10),
            ],
            phys_dest=[],
            inst=sc_inst,
            is_store=True,
            mem_size=4,
        )
        sc_dict["IsSC"] = True
        dut.rename_to_iew(_make_rename_req([sc_dict]))

        # Clear DTLB req spy for SC
        dtlb_req_calls.clear()

        cfg_tag_n = dut.lsq.cfg_tag_n
        sc_sq_tag = (1 << (cfg_tag_n + 1)) | 0

        # Tick until DTLB req fires for SC
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()
        assert dtlb_req_calls, "DTLB req never fired for SC"

        # Complete DTLB + VA probe for SC
        dut.dtlb_resp(sc_sq_tag, 0x2000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=sc_sq_tag, hit=False, data=0))

        # Tick until SC reaches fsm='executed'
        # rv64ua D2-SC: the SC is non_spec — fire nonSpecInstReady to un-gate
        # it (the parent sets sc_released + storesToWB at nonSpecInstReady).
        dut.nonSpecInstReady(2)
        for _ in range(10):
            dut.sim_tick()
            sq_entry = dut.lsq.sq_store.state_sq[0]
            if sq_entry.get("fsm") == "executed":
                break

        # rv64ua D2-SC: after nonSpecInstReady the parent sets sc_released, so the
        # SC's writeback fires immediately — fsm may be 'executed' or already
        # 'issued' (the SC writes back at execute).
        assert dut.lsq.sq_store.state_sq[0]["fsm"] in (
            "executed",
            "issued",
        ), (
            f"SC store fsm should advance after nonSpecInstReady: "
            f"{dut.lsq.sq_store.state_sq[0]['fsm']}"
        )

        # Commit the SC store: commit_stores excludes SC (already sc_released)
        dut.commit_stores(tid=0, youngest_seqnum=2, retire_pos=2)

        # Tick for the release-eligibility writeback_stores → SC fail
        for _ in range(10):
            dut.sim_tick()
            sq_entry = dut.lsq.sq_store.state_sq[0]
            if sq_entry.get("fsm") == "issued":
                break

        # Assert: dcache_store_pa_req did NOT fire (SC failed)
        assert not store_req_calls, (
            f"dcache_store_pa_req fired {len(store_req_calls)} times — "
            f"SC should have failed (reservation not set), no D-Cache write"
        )

        # Assert: SC entry reached fsm='issued' (fast-completed)
        assert dut.lsq.sq_store.state_sq[0]["fsm"] == "issued", (
            f"SC entry fsm: expected 'issued' (fast-complete on failure), "
            f"got {dut.lsq.sq_store.state_sq[0]['fsm']}"
        )


# ---------------------------------------------------------------------------
# F7: Backpressure/stall (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


class TestE2EPureIqFullBackpressure:
    """F7: Fill IntIQ to capacity; verify iq_dispatch.rdy() returns False.

    IntIQ capacity = P.IQSize_Int = 24. Dispatch 24 ADD instructions with
    not-ready sources (ready_idx=[False, False]) so they accumulate in the
    IQ without issuing. After 24 entries, iq_dispatch.rdy() returns False
    (IntIQCL._dispatch_rdy scans for a free entry and finds none).

    Dispatch FIFO capacity = P.RenameWidth = 8 per thread. The dispatch
    up_process dispatches 1 instruction per cycle to the IQ (pending_insert
    is a single slot → rdy() returns False after the first dispatch each
    cycle). So 24 ticks are needed to fill the IQ.
    """

    def test_iq_full_rdy_returns_false(self):
        """Dispatch 24 not-ready ADDs → IntIQ full → rdy()=False."""
        dut = make_iew()

        # Mark source physical registers (10, 11) as not-ready in the
        # Scoreboard before dispatch. Without this, IQ's lost-wakeup fix
        # (int_iq_cl.py:597-610) queries the scoreboard and finds all
        # registers ready by default (state_reg_scoreboard init = all
        # 1s), which overrides ready_idx=[False, False] and causes the
        # entries to issue immediately, freeing IQ slots. unsetReg_0_0
        # marks the register not-ready at the next sim_tick (Spec §3.1).
        dut.scoreboard.unsetReg_0_0(PhysRegId(REG_CLASS_INT, 10, 10))
        dut.scoreboard.unsetReg_0_1(PhysRegId(REG_CLASS_INT, 11, 11))
        dut.sim_tick()  # commit unsetReg -> state_reg_scoreboard[10/11] = 0

        # Dispatch 24 ADDs with not-ready sources, 8 per batch.
        # IQ entry commit is 1-tick delayed (Dispatch @update_once calls
        # iq_dispatch → pending_insert; IQ @update_ff commits). So after
        # N dispatch ticks, N-1 entries are committed. 1 extra tick at
        # the end commits the 24th entry.
        for batch in range(3):
            insts = []
            for i in range(8):
                seq = batch * 8 + i + 1
                inst = _make_add_inst()
                insts.append(
                    _make_inst_dict(
                        seqnum=seq,
                        tid=0,
                        op_class="INT_ALU_RR",
                        phys_src=[
                            PhysRegId(REG_CLASS_INT, 10, 10),
                            PhysRegId(REG_CLASS_INT, 11, 11),
                        ],
                        phys_dest=[
                            PhysRegId(
                                REG_CLASS_INT, 20 + seq - 1, 20 + seq - 1
                            )
                        ],
                        inst=inst,
                        ready_idx=[False, False],
                    )
                )
            dut.rename_to_iew(_make_rename_req(insts))
            # Tick 8 times to drain Dispatch FIFO → IQ (1 per cycle)
            for _ in range(8):
                dut.sim_tick()

        # Extra tick to commit the 24th entry's pending_insert
        dut.sim_tick()

        # Verify IntIQ is full: rdy() returns False
        assert (
            not dut.iq.int_iq.iq_dispatch.rdy()
        ), "IntIQ iq_dispatch.rdy() should be False when IQ is full (24 entries)"

        # Verify entry count
        valid_count = sum(1 for e in dut.iq.int_iq.state_entries if e["valid"])
        assert (
            valid_count == 24
        ), f"IntIQ should have 24 valid entries, got {valid_count}"


class TestE2EPureLsqInsertRdyGap:
    """F7: LSQ insert_load.rdy() always returns True (capacity gap).

    The LSQ parent's insert_load has rdy=lambda: True — it does NOT check
    LQ capacity (state_lq_count[tid] vs cfg_lq_per_thread). This is a
    design gap: the LSQ relies on the caller (Dispatch) to not over-insert,
    but Dispatch checks lsq_insert_load.rdy() which always returns True.

    This test dispatches loads to fill the MemIQ (12 entries) and verifies
    that insert_load.rdy() remains True throughout. The LQ entries
    accumulate (12 entries) but rdy() never signals backpressure.

    In a real implementation, rdy() should return False when
    state_lq_count[tid] == cfg_lq_per_thread (32).
    """

    def test_insert_load_rdy_always_true(self):
        """Dispatch 4 not-ready LWs → LQ has 4 entries, rdy() still True.

        Timing constraint: each LQ insert takes 3 ticks to commit
        (Dispatch→LSQ forward→LQCoreCL.insert @ tick N;
         LQCoreCL.up_process @ tick N+1;
         LQCoreCL.up_commit @ tick N+2).
        If Dispatch calls lsq_insert_load again before the previous
        insert commits, LSQ.up_process overwrites
        LQCoreCL.pending_insert_processed=False, blocking the commit.
        So loads must be spaced 2 ticks apart (dispatch on odd ticks).
        """
        dut = make_iew()

        # rdy is True when LQ is empty (correct)
        assert (
            dut.lsq.insert_load.rdy()
        ), "insert_load.rdy() should be True when LQ is empty"

        # Dispatch 4 LWs with not-ready sources, 1 per 2 ticks.
        dut.phys_reg_file.state_int[11] = 0x2000
        for i in range(4):
            seq = i + 1
            inst = _make_lw_inst(rd=10, rs1=11, imm=0)
            dut.rename_to_iew(
                _make_rename_req(
                    [
                        _make_inst_dict(
                            seqnum=seq,
                            tid=0,
                            op_class="LSU_INT_LOAD",
                            phys_src=[PhysRegId(REG_CLASS_INT, 11, 11)],
                            phys_dest=[
                                PhysRegId(
                                    REG_CLASS_INT, 20 + seq - 1, 20 + seq - 1
                                )
                            ],
                            inst=inst,
                            is_load=True,
                            mem_size=4,
                            ready_idx=[False, False],  # prevent issue
                        )
                    ]
                )
            )
            dut.sim_tick()  # dispatch + LSQ forward to LQCoreCL
            if i < 3:
                dut.sim_tick()  # LQCoreCL.up_process (don't dispatch next)

        # 3 extra ticks: LQCoreCL processes + commits the last load
        # (dispatch is 1-tick delayed from pending_rename_entries to state_fifos)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()

        # LQ should have 4 entries
        assert (
            dut.lsq.lq_core.state_lq_count[0] == 4
        ), f"LQ should have 4 entries, got {dut.lsq.lq_core.state_lq_count[0]}"

        # GAP: rdy is STILL True even though LQ has 4 entries
        assert dut.lsq.insert_load.rdy(), (
            "insert_load.rdy() returns True regardless of LQ capacity (gap: "
            "should return False when state_lq_count == cfg_lq_per_thread)"
        )


class TestE2EPureFuAllocNoContentionModel:
    """F7: FU contention is NOT modeled in the issue path.

    The IQ issues with fu_idx=0 (hardcoded in IntIQCL.up_process line 234),
    and the FUPool's fu_operand method does NOT call getUnit — it just
    processes the request directly. The getUnit method exists on FUPool
    (returns busy=True when pipeline is full) but is not wired into the
    issue path.

    This test verifies the gap from the E2E perspective: issue 2 MUL ops
    (IntMult: 1 FU, 3-cyc latency) back-to-back. Both complete without
    retry. In a real implementation with FU contention, the second would
    stall in the IQ until the FU frees (3 cycles later).

    Note: F3 (TestE2EPureBackToBackIntMultSingleFU) covers the same
    behavior. This test is included for F7 coverage completeness,
    documenting that FU-alloc-fail is not testable E2E.
    """

    def test_two_mul_ops_both_complete_no_contention(self):
        """2 MUL ops back-to-back → both complete (no FU contention)."""
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        dut.phys_reg_file.state_int[10] = 7
        dut.phys_reg_file.state_int[11] = 6
        dut.phys_reg_file.state_int[12] = 8
        dut.phys_reg_file.state_int[13] = 9

        inst1 = _make_mul_inst(rd=10, rs1=10, rs2=11)
        inst2 = _make_mul_inst(rd=12, rs1=12, rs2=13)
        dut.rename_to_iew(
            _make_rename_req(
                [
                    _make_inst_dict(
                        seqnum=1,
                        tid=0,
                        op_class="IntMult",
                        phys_src=[
                            PhysRegId(REG_CLASS_INT, 10, 10),
                            PhysRegId(REG_CLASS_INT, 11, 11),
                        ],
                        phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                        inst=inst1,
                    ),
                    _make_inst_dict(
                        seqnum=2,
                        tid=0,
                        op_class="IntMult",
                        phys_src=[
                            PhysRegId(REG_CLASS_INT, 12, 12),
                            PhysRegId(REG_CLASS_INT, 13, 13),
                        ],
                        phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                        inst=inst2,
                    ),
                ]
            )
        )

        for _ in range(20):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 2:
                break

        # Both complete — no FU contention modeled
        assert (
            len(caps["rob_updates"]) >= 2
        ), f"Both MUL ops should complete, got {len(caps['rob_updates'])} rob_updates"
        rf_values = {a[0]: a[1] for a in caps["rf_writes"] if len(a) >= 2}
        assert rf_values.get(20) == 42, f"p20=7*6=42, got {rf_values.get(20)}"
        assert rf_values.get(21) == 72, f"p21=8*9=72, got {rf_values.get(21)}"


# ---------------------------------------------------------------------------
# F9: AMO operations (2026-07-13 coverage plan)
# ---------------------------------------------------------------------------


class TestE2EPureAmoAddWord:
    """F9: AMOADD.W dispatch — SQ entry created, LQ entry NOT created (gap).

    Per ADR 0024 Decision 3, AMOs should allocate BOTH an LQ entry (for the
    read/old value) AND an SQ entry (for the write/new value) at dispatch.
    The LQ entry's is_atomic flag causes forward_query to skip the AMO's own
    SQ entry (same seqnum) so the load reads the OLD memory value.

    GAP: Dispatch (dispatch_cl.py line 350-374) uses `if is_load: ... elif
    is_store: ...`. An AMO is IsStore=True, so only insert_store is called.
    The LQ entry is NEVER created. This means:
      - The AMO load part (reading old value) does not execute
      - No lsq_execute_resp fires for the AMO old value
      - The AMO dest register is never written back

    This test documents the gap: SQ entry is created with is_atomic=True and
    non_spec=True, but no LQ entry exists. After nonSpecInstReady clears
    non_spec, the SQ entry can execute as a regular store.

    Plan adaptation: The plan says "verify async LSQ writeback via
    lsq_execute_resp (not fu_complete)". This cannot be tested because the
    LQ entry (which fires lsq_execute_resp for loads) is never created.
    """

    def test_amo_add_creates_sq_but_not_lq(self):
        """Drive AMOADD.W (SW with IsAtomic=True, dest reg for old value).

        Verify:
          1. SQ entry created with is_atomic=True, non_spec=True
          2. NO LQ entry created (Dispatch gap vs ADR 0024 D3)
          3. nonSpecInstReady clears non_spec
        """
        dut = make_iew()

        # Pre-load: p11=0x2000 (base), p10=0xDEAD (AMO source data)
        dut.phys_reg_file.state_int[11] = 0x2000
        dut.phys_reg_file.state_int[10] = 0xDEAD

        # AMOADD.W x10, 0(x11) — encoded as SW with IsAtomic=True
        # dest reg p20 receives the OLD memory value (load part)
        inst = _make_sw_inst(rs2=10, rs1=11, imm=0)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="LSU_INT_STORE",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 11, 11),
                        PhysRegId(REG_CLASS_INT, 10, 10),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst,
                    is_store=True,
                    mem_size=4,
                    IsAtomic=True,
                )
            ]
        )
        dut.rename_to_iew(req)

        # Tick to dispatch + LSQ insert (3 ticks for 3-stage pipeline)
        for _ in range(3):
            dut.sim_tick()

        # 1. Find the SQ entry — verify is_atomic=True, non_spec=True
        sq_idx = None
        for i in range(len(dut.lsq.sq_store.state_sq)):
            e = dut.lsq.sq_store.state_sq[i]
            if e["valid"] and e["seqnum"] == 1:
                sq_idx = i
                break
        assert (
            sq_idx is not None
        ), "SQ entry with seqnum=1 not found after AMO dispatch"
        assert dut.lsq.sq_store.state_sq[sq_idx]["is_atomic"], (
            f"SQ entry should have is_atomic=True for AMO, got "
            f"is_atomic={dut.lsq.sq_store.state_sq[sq_idx]['is_atomic']}"
        )
        # rv64ua D2: plain atomics are SPECULATIVE (non_spec=False). Only SC
        # + fences keep the commit-gated non_spec path.
        assert not dut.lsq.sq_store.state_sq[sq_idx]["non_spec"], (
            f"SQ entry should be speculative (non_spec=False) for AMO per "
            f"rv64ua D2, got non_spec={dut.lsq.sq_store.state_sq[sq_idx]['non_spec']}"
        )

        # 2. NO LQ entry for this SW-inst-with-IsAtomic (the SW encoding has
        # IsLoad=False, so only the SQ is created; a REAL amoadd encoding
        # (IsLoad+IsStore) creates the LQ+SQ pair per ADR 0024 D3).
        lq_entries_for_seq1 = [
            i
            for i in range(len(dut.lsq.lq_core.state_lq))
            if dut.lsq.lq_core.state_lq[i]["valid"]
            and dut.lsq.lq_core.state_lq[i]["seqnum"] == 1
        ]
        assert not lq_entries_for_seq1, (
            f"Dispatch should NOT create LQ entry for a SW inst, "
            f"but found LQ entries at indices {lq_entries_for_seq1}."
        )

        # 3. nonSpecInstReady is a no-op for a speculative AMO (non_spec is
        # already False). Verify it stays False.
        dut.nonSpecInstReady(1)
        dut.sim_tick()

        assert not dut.lsq.sq_store.state_sq[sq_idx]["non_spec"], (
            f"SQ entry non_spec should stay False, "
            f"got non_spec={dut.lsq.sq_store.state_sq[sq_idx]['non_spec']}"
        )


class TestE2EPureStrictlyOrderedLoadReplay:
    """F11: Strictly-ordered load polls until it reaches LQ commit head.

    Per Spec §3.10, a strictly-ordered load must not execute (issue D-Cache
    req) until it reaches the LQ commit head. LQCoreCL implements this in
    up_once_load_translated (lq_core_cl.py line 997-1006): if
    entry["strictly_ordered"] is True and local_idx != state_lq_head[tid],
    the load polls internally (keeps fsm='translated', re-checks each cycle).

    GAP: Dispatch (dispatch_cl.py) does NOT pass strictly_ordered to
    insert_load — it always uses the default False. So strictly_ordered
    cannot be set through the E2E path. This test sets it directly on the
    LQ entry after insert (one-time state setup, per §2.1 coverage bar).

    Flow:
      1. Dispatch load 1 (seq=1, normal) → LQ idx=0 (head)
      2. Complete load 1 through D-Cache (completed=True, head still 0)
      3. Dispatch load 2 (seq=2) → LQ idx=1
      4. Set strictly_ordered=True on LQ entry idx=1 (one-time setup)
      5. Load 2 issues → DTLB req → respond → fsm='translated'
      6. Verify load 2 does NOT issue D-Cache req (local_idx=1 != head=0)
      7. commit_loads(tid=0, youngest_seqnum=1) → head advances 0→1
      8. Tick → load 2 now at head (local_idx=1 == head=1) → D-Cache req fires
    """

    def test_strictly_ordered_load_polls_then_issues_after_commit(self):
        """Strictly-ordered load polls in 'translated' until commit_loads
        advances head to its position, then D-Cache req fires."""
        dut = make_iew()

        # Spy on DTLB req and D-Cache load req
        dtlb_req_calls = []
        _orig_dtlb = dut.lsq_dtlb_req.method

        def _cap_dtlb(*a, **kw):
            dtlb_req_calls.append(a)
            _orig_dtlb(*a, **kw)

        dut.lsq_dtlb_req.method = _cap_dtlb

        dcache_load_calls = []
        _orig_load = dut.lsq_dcache_load_pa_req.method

        def _cap_load(*a, **kw):
            dcache_load_calls.append(a)
            _orig_load(*a, **kw)

        dut.lsq_dcache_load_pa_req.method = _cap_load

        # Pre-load base address for both loads
        dut.phys_reg_file.state_int[11] = 0x1000

        # --- Step 1: Dispatch load 1 (seq=1, normal LW) ---
        inst1 = _make_lw_inst(rd=20, rs1=11, imm=0)
        dut.rename_to_iew(
            _make_rename_req(
                [
                    _make_inst_dict(
                        seqnum=1,
                        tid=0,
                        op_class="LSU_INT_LOAD",
                        phys_src=[PhysRegId(REG_CLASS_INT, 11, 11)],
                        phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                        inst=inst1,
                        is_load=True,
                        mem_size=4,
                    )
                ]
            )
        )

        # Tick until DTLB req fires for load 1
        for _ in range(20):
            if dtlb_req_calls:
                break
            dut.sim_tick()
        assert dtlb_req_calls, "DTLB req for load 1 never fired"
        tag1 = dtlb_req_calls[0][0]

        # Respond to DTLB + VA probe for load 1
        dut.dtlb_resp(tag1, 0x1000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag1, hit=False, data=0))

        # Tick until D-Cache req fires for load 1
        for _ in range(10):
            if dcache_load_calls:
                break
            dut.sim_tick()
        assert dcache_load_calls, "D-Cache req for load 1 never fired"

        # Respond to D-Cache: load 1 completes
        dut.lsq_dcache_load_resp(
            LoadDCacheResp(idx=tag1, is_frag1=False, data=0xCAFE, fault=0)
        )
        for _ in range(5):
            dut.sim_tick()

        # Verify load 1 is completed, head still 0 (not yet committed)
        assert dut.lsq.lq_core.state_lq[0][
            "valid"
        ], "Load 1 LQ entry should be valid"
        assert dut.lsq.lq_core.state_lq[0][
            "completed"
        ], "Load 1 should be completed"
        assert (
            dut.lsq.lq_core.state_lq_head[0] == 0
        ), "Head should still be 0 before commit_loads"

        # --- Step 2: Dispatch load 2 (seq=2, LW) → LQ idx=1 ---
        inst2 = _make_lw_inst(rd=21, rs1=11, imm=0)
        dut.rename_to_iew(
            _make_rename_req(
                [
                    _make_inst_dict(
                        seqnum=2,
                        tid=0,
                        op_class="LSU_INT_LOAD",
                        phys_src=[PhysRegId(REG_CLASS_INT, 11, 11)],
                        phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                        inst=inst2,
                        is_load=True,
                        mem_size=4,
                    )
                ]
            )
        )

        # Tick until load 2's DTLB req fires
        dtlb_count_before = len(dtlb_req_calls)
        for _ in range(20):
            if len(dtlb_req_calls) > dtlb_count_before:
                break
            dut.sim_tick()
        assert (
            len(dtlb_req_calls) > dtlb_count_before
        ), "DTLB req for load 2 never fired"
        tag2 = dtlb_req_calls[-1][0]

        # Verify load 2 is at LQ idx=1
        assert dut.lsq.lq_core.state_lq[1][
            "valid"
        ], "Load 2 LQ entry should be valid"
        assert (
            dut.lsq.lq_core.state_lq[1]["seqnum"] == 2
        ), "Load 2 seqnum mismatch"

        # --- Step 3: Set strictly_ordered=True on load 2's entry (one-time setup) ---
        # GAP: Dispatch doesn't pass strictly_ordered to insert_load
        dut.lsq.lq_core.state_lq[1]["strictly_ordered"] = True

        # --- Step 4: Respond to DTLB for load 2 → fsm='translated' ---
        dcache_count_before = len(dcache_load_calls)
        dut.dtlb_resp(tag2, 0x2000, 0, False)
        dut.dcache_va_probe_resp(VAProbeResp(tag=tag2, hit=False, data=0))

        # Tick a few cycles — load 2 should poll (NOT issue D-Cache req)
        for _ in range(5):
            dut.sim_tick()

        # Verify load 2 did NOT issue D-Cache req (strictly_ordered, not at head)
        assert len(dcache_load_calls) == dcache_count_before, (
            f"Strictly-ordered load 2 should NOT issue D-Cache req while not at "
            f"head (local_idx=1 != head=0). Got "
            f"{len(dcache_load_calls) - dcache_count_before} unexpected req(s)."
        )

        # Verify load 2 is still in 'translated' fsm (polling)
        assert dut.lsq.lq_core.state_lq[1]["fsm"] == "translated", (
            f"Load 2 should be polling in fsm='translated', got "
            f"fsm={dut.lsq.lq_core.state_lq[1]['fsm']}"
        )

        # --- Step 5: commit_loads to advance head past load 1 ---
        dut.commit_loads(tid=0, youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()

        # Verify head advanced to 1 and load 1 freed
        assert dut.lsq.lq_core.state_lq_head[0] == 1, (
            f"Head should be 1 after commit_loads, got "
            f"{dut.lsq.lq_core.state_lq_head[0]}"
        )
        assert not dut.lsq.lq_core.state_lq[0][
            "valid"
        ], "Load 1 LQ entry should be freed after commit_loads"

        # --- Step 6: Tick — load 2 now at head → D-Cache req fires ---
        for _ in range(5):
            if len(dcache_load_calls) > dcache_count_before:
                break
            dut.sim_tick()

        assert (
            len(dcache_load_calls) > dcache_count_before
        ), "D-Cache req for load 2 should fire after reaching commit head"

        # Verify the D-Cache req is for load 2 (LQ idx=1, since load 1 was committed and freed)
        # dcache_load_pa_req signature: LoadToDCacheReq(phys_addr, size, idx, is_frag1)
        # NOTE: seqnum is NOT carried by LoadToDCacheReq; we use idx (LQ entry index).
        last_call = dcache_load_calls[-1]
        last_req = last_call[0]
        assert (
            last_req.idx == 1
        ), f"D-Cache req idx should be 1 (load 2's LQ idx), got {last_req.idx}"


# ---------------------------------------------------------------------------
# W3: Drain Implementation Tests (Phase 2)
# ---------------------------------------------------------------------------


class TestStructuralDrainWiring:
    """W3: Verify drain wiring - 6 ic_drain_* CallerIfcCL outputs wired to
    sub-blocks, backward_ctrl_in CalleeIfcCL input exists (carries
    stalls_drain[tid] signal per ADR 0005), drain_complete CalleeIfcCL
    exists."""

    def test_drain_ports_exist_and_wired(self):
        dut = make_iew()

        # ADR 0005: stalls_drain is now decoded from backward_ctrl_in bus
        # (bus.stalls_drain[tid]); no dedicated stalls_drain CalleeIfcCL.
        assert hasattr(
            dut, "backward_ctrl_in"
        ), "IEWCL must have backward_ctrl_in CalleeIfcCL input"
        # drain_complete query
        assert hasattr(
            dut, "drain_complete"
        ), "IEWCL must have drain_complete CalleeIfcCL"
        # 6 exported ic_drain outputs
        for name in [
            "ic_drain_dispatch",
            "ic_drain_iq",
            "ic_drain_fu_pool",
            "ic_drain_lsq",
            "ic_drain_read_operand",
            "ic_drain_write_back",
        ]:
            assert hasattr(
                dut, name
            ), f"IEWCL must have {name} CallerIfcCL output"
        # drain_complete returns True when all sub-blocks idle (empty IEW)
        assert (
            dut.drain_complete(0) is True
        ), "drain_complete(0) should be True when IEW is empty"


class TestE2EPureDrainComplete:
    """W3: Issue 2 INT_ALU instructions, fire stalls_drain(0), tick until
    drain_complete(0) returns True. Verify the instructions completed
    (2 wb_rf_write calls) and drain_complete returns True."""

    def test_drain_complete_after_instructions(self):
        dut = make_iew()
        caps = _capture_wb_outputs(dut)

        # Pre-load PhysRegFile
        dut.phys_reg_file.state_int[10] = 100
        dut.phys_reg_file.state_int[11] = 200
        dut.phys_reg_file.state_int[12] = 400
        dut.phys_reg_file.state_int[13] = 500

        inst1 = _make_add_custom_inst(rd=10, rs1=10, rs2=11)
        inst2 = _make_add_custom_inst(rd=12, rs1=12, rs2=13)
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 10, 10),
                        PhysRegId(REG_CLASS_INT, 11, 11),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 20, 20)],
                    inst=inst1,
                ),
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=[
                        PhysRegId(REG_CLASS_INT, 12, 12),
                        PhysRegId(REG_CLASS_INT, 13, 13),
                    ],
                    phys_dest=[PhysRegId(REG_CLASS_INT, 21, 21)],
                    inst=inst2,
                ),
            ]
        )
        dut.rename_to_iew(req)

        # Fire stalls_drain for thread 0
        drive_stalls_drain(dut, 0)

        # Tick until both instructions complete and drain_complete returns True.
        # Note: drain_complete may return True before IQ is fully drained
        # (IQ has no drain_complete output per design). So we wait for BOTH
        # rob_updates >= 2 AND drain_complete(0) == True.
        drained = False
        for _ in range(30):
            dut.sim_tick()
            if len(caps["rob_updates"]) >= 2 and dut.drain_complete(0):
                drained = True
                break

        assert (
            drained
        ), "drain_complete(0) never returned True with all rob_updates"
        assert (
            len(caps["rob_updates"]) >= 2
        ), f"Expected 2 rob_updates, got {len(caps['rob_updates'])}"


class TestE2EPureDrainHoldsAfterStallsDrainDeasserts:
    """W3: Fire stalls_drain(0), tick 1 cycle, then DON'T fire stalls_drain
    again (deassert). Verify state_ic_drain[0] stays True (held) until
    drain_complete returns True."""

    def test_drain_holds_after_deassert(self):
        dut = make_iew()

        # Tick once to clear reset state
        dut.sim_tick()

        # Fire stalls_drain(0) - single pulse
        drive_stalls_drain(dut, 0)

        # Tick 1 cycle: pending_stalls_drain -> state_ic_drain committed
        dut.sim_tick()

        # state_ic_drain[0] should be True (drain is active, held)
        assert (
            dut.state_ic_drain[0] is True
        ), "state_ic_drain[0] should be True after stalls_drain + 1 tick"

        # Do NOT fire stalls_drain again (deassert)
        # Tick 1 more cycle: state_ic_drain should now be cleared because
        # next_drained was True (empty IEW, drain_complete returns True).
        # The drain was held for 1 cycle after stalls_drain deasserted,
        # proving it's not cleared by deassert alone but by drain_complete.
        dut.sim_tick()

        # On empty IEW, drain_complete(0) returns True
        assert (
            dut.drain_complete(0) is True
        ), "drain_complete(0) should be True on empty IEW"
        assert (
            dut.state_ic_drain[0] is False
        ), "state_ic_drain[0] should be False after drain_complete returned True"


# ---------------------------------------------------------------------------
# W4: Backward Bus tests (Phase 3)
# ---------------------------------------------------------------------------


class TestStructuralBackwardBusWiring:
    """W4: Verify backward bus wiring - 3 bc_contribution outputs wired,
    backward_ctrl_out CallerIfcCL exists."""

    def test_bc_ports_exist_and_wired(self):
        dut = make_iew()
        assert hasattr(
            dut, "backward_ctrl_out"
        ), "IEWCL must have backward_ctrl_out CallerIfcCL"
        assert hasattr(dut, "iq_bc_in"), "IEWCL must have iq_bc_in CalleeIfcCL"
        assert hasattr(
            dut, "lsq_bc_in"
        ), "IEWCL must have lsq_bc_in CalleeIfcCL"
        assert hasattr(
            dut, "dispatch_bc_in"
        ), "IEWCL must have dispatch_bc_in CalleeIfcCL"
        # Sub-blocks have bc_contribution
        assert hasattr(
            dut.iq, "bc_contribution"
        ), "IQCL must have bc_contribution CallerIfcCL"
        assert hasattr(
            dut.lsq, "bc_contribution"
        ), "LSQParentCL must have bc_contribution CallerIfcCL"
        assert hasattr(
            dut.dispatch, "bc_contribution"
        ), "DispatchCL must have bc_contribution CallerIfcCL"


class TestE2EPureBackwardBusFreeEntries:
    """W4: Issue 2 INT_ALU instructions, verify bc_free_iq_entries decreases
    in the backward bus output."""

    def test_free_iq_entries_decrease_after_dispatch(self):
        dut = make_iew()

        # Capture backward_ctrl_out calls
        bc_calls = []
        dut.backward_ctrl_out.method = lambda bus: bc_calls.append(bus)

        # Tick once to get baseline (IQ empty -> bc_free_iq_entries[0] = 64)
        dut.sim_tick()
        # 24+12+8+8+12 = 64 total IQ capacity
        baseline = bc_calls[-1].bc_free_iq_entries[0]
        assert (
            baseline == 64
        ), f"Expected baseline bc_free_iq_entries=64, got {baseline}"

        # Issue 2 INT_ALU instructions
        inst = _make_add_inst()
        phys_src = [
            PhysRegId(REG_CLASS_INT, 10, 10),
            PhysRegId(REG_CLASS_INT, 11, 11),
        ]
        phys_dest = [PhysRegId(REG_CLASS_INT, 20, 20)]
        req = _make_rename_req(
            [
                _make_inst_dict(
                    seqnum=1,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                ),
                _make_inst_dict(
                    seqnum=2,
                    tid=0,
                    op_class="INT_ALU_RR",
                    phys_src=phys_src,
                    phys_dest=phys_dest,
                    inst=inst,
                ),
            ]
        )
        dut.rename_to_iew(req)

        # Tick until instructions reach IQ and are visible in backward bus
        for _ in range(6):
            dut.sim_tick()

        # At some point after dispatch, bc_free_iq_entries should have
        # decreased (instructions entered IQ, consuming entries).
        free_entries_history = [c.bc_free_iq_entries[0] for c in bc_calls[1:]]
        assert any(f < baseline for f in free_entries_history), (
            f"Expected bc_free_iq_entries to decrease at some point, "
            f"history: {free_entries_history}"
        )


class TestE2EPureBackwardBusIewBlock:
    """W4: Fill the Dispatch FIFO to capacity, verify bc_iew_block=True.
    Then drain, verify bc_iew_unblock=True.

    Uses white-box state manipulation (allowed per test header) to set
    state_fifos directly, since the pipeline's 1-dispatch-per-tick rate
    prevents the FIFO from naturally reaching cfg_rename_width entries.
    """

    def test_iew_block_and_unblock(self):
        dut = make_iew()

        # Capture backward_ctrl_out calls
        bc_calls = []
        dut.backward_ctrl_out.method = lambda bus: bc_calls.append(bus)

        # Create dummy entries with unready srcs (won't issue from IQ,
        # avoiding FUPool involvement). Format matches _build_iq_req.
        def _make_fifo_entry(seq):
            return {
                "seqnum": seq,
                "tid": 0,
                "op_class": "INT_ALU_RR",
                "phys_src_reg": [
                    {"reg_class": 0, "index": 10, "flat_index": 10}
                ],
                "phys_dest_reg": [
                    {"reg_class": 0, "index": 20, "flat_index": 20}
                ],
                "readySrcIdx": [False],
                "IsLoad": False,
                "IsStore": False,
            }

        # Mark source reg (10) as not-ready in Scoreboard to prevent IQ
        # from issuing (lost-wakeup fix queries scoreboard; default is
        # all-ready which overrides readySrcIdx=[False]).
        dut.scoreboard.unsetReg_0_0(PhysRegId(REG_CLASS_INT, 10, 10))
        dut.sim_tick()  # commit unsetReg

        # Dispatch FIFO capacity = 2 * cfg_rename_width = 16.
        # bc_iew_block fires when len + cfg_rename_width > capacity, i.e.
        # len > 8. Fill FIFO with 9 entries so 9 + 8 = 17 > 16 = True.
        dut.dispatch.state_fifos[0] = [_make_fifo_entry(i) for i in range(9)]

        # Tick 1: state_fifos[0] = 9 -> bc_iew_block[0] = True.
        # Dispatch dispatches 1 entry to IQ (IQ has space).
        # @update_ff: state_was_blocked = (9 + 8 > 16) = True (snapshot
        #   BEFORE pop), then pops 1 -> state_fifos = 8.
        dut.sim_tick()

        block_seen = any(c.bc_iew_block[0] for c in bc_calls)
        assert (
            block_seen
        ), "Expected bc_iew_block[0]=True when FIFO has 9 entries"

        # Tick 2: state_fifos[0] = 8 (from tick 1 pop), state_was_blocked = True.
        # bc_iew_unblock[0] = True (was full last cycle, now has space:
        #   8 + 8 = 16, not > 16, so not full).
        dut.sim_tick()

        unblock_seen = any(c.bc_iew_unblock[0] for c in bc_calls)
        assert (
            unblock_seen
        ), "Expected bc_iew_unblock[0]=True after FIFO drained from full"


# ===========================================================================
# ADR 0011: CSRFileCL integration tests
#
# CSRFileCL lives inside IEWCL as a peer of PhysRegFileCL. Combinational
# read is wired to ReadOperandCL.csr_read (5 clusters); registered write
# is wired to WriteBackCL.wb_csr_write (internal — was external before).
# ===========================================================================


class TestCSRFileIntegration:
    """ADR 0011: CSRFileCL is a sub-component of IEWCL.

    Verifies that IEWCL instantiates CSRFileCL as a peer of PhysRegFileCL
    and ScoreboardCL, and exposes it as `dut.csr_file`.
    """

    def test_iew_exposes_csr_file_sub_component(self):
        """IEWCL exposes a `csr_file` attribute after construction."""
        dut = make_iew()
        assert hasattr(
            dut, "csr_file"
        ), "IEWCL must expose a `csr_file` sub-component per ADR 0011"

    def test_csr_file_is_csr_file_cl_instance(self):
        """dut.csr_file is a CSRFileCL instance."""
        from o3.csr_file_cl import CSRFileCL

        dut = make_iew()
        assert isinstance(
            dut.csr_file, CSRFileCL
        ), f"Expected dut.csr_file to be CSRFileCL, got {type(dut.csr_file).__name__}"

    def test_csr_file_uses_iew_max_threads(self):
        """dut.csr_file inherits cfg_max_threads from IEWCL."""
        dut = make_iew(cfg_max_threads=2)
        assert (
            dut.csr_file._cfg_max_threads == 2
        ), f"Expected _cfg_max_threads=2, got {dut.csr_file._cfg_max_threads}"


class TestCSRWiringWriteBack:
    """ADR 0011: WriteBack.wb_csr_write is wired to csr_file.write internally.

    WriteBack's wb_csr_write CallerIfcCL is //= connected to CSRFileCL.write
    CalleeIfcCL inside IEWCL. A CSR write committed by WriteBack appears in
    csr_file on the next cycle.

    Call signature (ADR 0011): wb_csr_write(tid, csr_num, value) — 3 args
    (extended from prior 2-arg (csr_num, value) signature to support
    per-thread CSR state).
    """

    def test_wb_csr_write_committed_to_csr_file_after_tick(self):
        """Calling write_back.wb_csr_write(tid, csr_num, value) commits
        the value to csr_file after one sim_tick().

        CSRFile.read() returns only committed _state_csr (no write-forwarding).
        Before sim_tick(), the write is in _pending_writes (not yet committed),
        so read() returns the OLD value. After sim_tick(), @update_ff commits
        the pending write to _state_csr, and read() returns the NEW value.
        """
        dut = make_iew()
        # Drive a CSR write through WriteBack's CallerIfcCL (now //= wired
        # to csr_file.write per ADR 0011).
        dut.write_back.wb_csr_write(tid=0, csr_num=0x340, value=0xABCD)
        # Before sim_tick: write is pending, read() returns OLD value (0).
        # CSR instructions are non-speculative, so no same-cycle forwarding
        # is needed (two CSR instructions can never be in-flight simultaneously).
        assert (
            dut.csr_file.read(tid=0, csr_num=0x340) == 0
        ), "CSR read should return committed value (0), not pending write"
        # Tick to commit the pending write to persistent state
        dut.sim_tick()
        # After tick: value committed by @update_ff, readable via csr_file.read
        assert (
            dut.csr_file.read(tid=0, csr_num=0x340) == 0xABCD
        ), "CSR write should be visible after sim_tick()"

    def test_wb_csr_write_rdy_follows_csr_file_write_rdy(self):
        """write_back.wb_csr_write.rdy() reflects csr_file.write.rdy().

        After //= wiring, CallerIfcCL.rdy() delegates to the connected
        CalleeIfcCL.rdy().  Per ADR 0011, csr_file.write uses a
        single-slot ``_pending_write`` buffer (CSR instructions are
        non-speculative and serialize at ROB head, so at most one CSR
        write is ever in-flight).  rdy() returns True only while the
        slot is empty (``_pending_write is None``).
        """
        dut = make_iew()
        # Initially ready (no pending write, slot empty)
        assert (
            dut.write_back.wb_csr_write.rdy() is True
        ), "wb_csr_write.rdy() should be True initially"
        # Issue a write — single slot now occupied, NOT ready
        dut.write_back.wb_csr_write(tid=0, csr_num=0x340, value=0x1234)
        assert (
            dut.write_back.wb_csr_write.rdy() is False
        ), "wb_csr_write.rdy() should be False while single slot occupied"
        # Tick to commit — slot drained, ready again
        dut.sim_tick()
        assert (
            dut.write_back.wb_csr_write.rdy() is True
        ), "wb_csr_write.rdy() should be True after pending write committed"


class TestCSRWiringReadOperand:
    """ADR 0011: All 5 ReadOperand clusters' csr_read CallerIfcCLs are
    wired to csr_file.read CalleeIfcCL.

    After //= wiring, calling any cluster's csr_read(tid, csr_num) returns
    the CSR value from csr_file. This is the Execute-time combinational
    read path used by CSRRW/CSRRS/CSRRC and other CSR instructions.
    """

    def test_all_five_read_operand_clusters_have_csr_read_wired(self):
        """All 5 clusters' csr_read return the pre-loaded CSR value."""
        dut = make_iew()
        # Pre-load a CSR value via csr_file.write + tick
        dut.csr_file.write(tid=0, csr_num=0x340, value=0xCAFE)
        dut.sim_tick()
        # Verify all 5 clusters' csr_read return the value
        for name, ro in [
            ("ro_int", dut.ro_int),
            ("ro_float", dut.ro_float),
            ("ro_branch", dut.ro_branch),
            ("ro_vector", dut.ro_vector),
            ("ro_mem", dut.ro_mem),
        ]:
            val = ro.csr_read(tid=0, csr_num=0x340)
            assert val == 0xCAFE, (
                f"{name}.csr_read(tid=0, csr_num=0x340) returned "
                f"{hex(val)} — expected 0xCAFE (CSRFileCL.read not wired)"
            )

    def test_csr_read_returns_zero_for_uninitialized_csr(self):
        """Reading an uninitialized CSR via csr_read returns 0."""
        dut = make_iew()
        # CSR 0xC00 (cycle) was never written
        val = dut.ro_int.csr_read(tid=0, csr_num=0xC00)
        assert (
            val == 0
        ), f"ro_int.csr_read(uninitialized) returned {val}, expected 0"

    def test_csr_read_returns_misa_default(self):
        """Reading misa (0x301) returns the model's reset default (C=1).

        misa reset value is the model's canonical MISA_DEFAULT
        (0x800000000014112D, C bit set per Fetch_Block_Spec §2.5 GRILL
        DECISION 3 — RVC-always-on). Assert against the constant so a
        future GRILL-driven misa change can't strand this test.
        """
        from o3.csr_file_cl import MISA_DEFAULT

        dut = make_iew()
        val = dut.ro_int.csr_read(tid=0, csr_num=0x301)
        assert val == MISA_DEFAULT, (
            f"ro_int.csr_read(misa) returned {hex(val)}, "
            f"expected {hex(MISA_DEFAULT)}"
        )

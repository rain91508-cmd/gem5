"""CSRFileCL component tests.

Spec reference: ADR 0011 (CSRFileCL inside IEW)

Tests the CSR file component in isolation before wiring into IEWCL.
Covers: construction, read, write, defaults, rdy guards, reset.
Also covers the trigger module (plan-set Problem 1, GRILL DECISION 1:
full MCONTROL hardware breakpoints): tselect/tdata1/tdata2/tdata3 WARL
semantics, tinfo read-only, read_triggers snapshot.
"""

import os
import sys

from pymtl3 import CalleeIfcCL

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_csr_file
from o3.csr_file_cl import csr_state_read, csr_state_write
from o3.params import O3Params as P


class TestConstruction:
    """CSRFileCL constructs and exposes the expected ports."""

    def test_constructs_with_default_params(self):
        """CSRFileCL constructs with no arguments."""
        dut = make_csr_file()
        assert dut is not None

    def test_exposes_read_callee_ifc(self):
        """CSRFileCL exposes a 'read' CalleeIfcCL port."""
        dut = make_csr_file()
        assert hasattr(dut, "read")
        assert isinstance(dut.read, CalleeIfcCL)

    def test_exposes_write_callee_ifc(self):
        """CSRFileCL exposes a 'write' CalleeIfcCL port."""
        dut = make_csr_file()
        assert hasattr(dut, "write")
        assert isinstance(dut.write, CalleeIfcCL)

    def test_read_rdy_is_true_after_reset(self):
        """read.rdy() returns True after reset (always readable)."""
        dut = make_csr_file()
        assert dut.read.rdy() is True


class TestRead:
    """CSRFileCL.read() returns CSR values."""

    def test_read_uninitialized_csr_returns_zero(self):
        """Reading a CSR that was never written returns 0."""
        dut = make_csr_file()
        # CSR 0xC00 (cycle) was never written — should return 0
        val = dut.read(tid=0, csr_num=0xC00)
        assert val == 0

    def test_read_misa_returns_default_after_reset(self):
        """Reading misa (0x301) after reset returns the RV64 gold default."""
        dut = make_csr_file()
        val = dut.read(tid=0, csr_num=0x301)
        assert val == 0x800000000014112F


class TestWrite:
    """CSRFileCL.write() stores values readable on the next cycle."""

    def test_write_then_read_returns_value_after_tick(self):
        """Writing a CSR then ticking makes the value readable."""
        dut = make_csr_file()
        # Write CSR 0x340 (mscratch) = 0xDEADBEEF
        dut.write(tid=0, csr_num=0x340, value=0xDEADBEEF)
        # Before tick: not yet committed
        assert dut.read(tid=0, csr_num=0x340) == 0
        # Tick to commit the write
        dut.sim_tick()
        # After tick: value is readable
        assert dut.read(tid=0, csr_num=0x340) == 0xDEADBEEF

    def test_write_rdy_false_when_pending(self):
        """write.rdy() is False when a write is pending (not yet committed)."""
        dut = make_csr_file()
        assert dut.write.rdy() is True
        dut.write(tid=0, csr_num=0x340, value=42)
        assert dut.write.rdy() is False
        dut.sim_tick()
        assert dut.write.rdy() is True


class TestMultiThread:
    """CSRFileCL isolates CSR state per thread."""

    def test_write_tid0_does_not_affect_tid1(self):
        """Writing a CSR on tid=0 doesn't affect tid=1's view."""
        dut = make_csr_file(cfg_max_threads=2)
        dut.write(tid=0, csr_num=0x340, value=0xAAAA)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x340) == 0xAAAA
        assert dut.read(tid=1, csr_num=0x340) == 0


class TestOverwriteAndReset:
    """CSRFileCL handles overwrite and reset correctly."""

    def test_overwrite_csr_returns_latest_value(self):
        """Writing the same CSR twice returns the latest value."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x340, value=0x1111)
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x340, value=0x2222)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x340) == 0x2222

    def test_reset_restores_misa_default(self):
        """After sim_reset(), misa is restored to default."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x301, value=0x1234)
        dut.sim_tick()
        # P16: the write is WARL-legalized into storage (writable letters
        # C/F/M from 0x1234; I/S/U/MXL preserved from the old value).
        assert dut.read(tid=0, csr_num=0x301) == 0x8000000000141124
        dut.sim_reset()
        assert dut.read(tid=0, csr_num=0x301) == 0x800000000014112F


class TestMappedFflagsRead:
    """ADR 0050 (D9 revision): the architectural-copy commit write chain
    (cmt_write / _pending_cmt_write) is RETIRED. The committed fflags value
    is read through the arch map (fflags_arch_read → rename_map's committed
    phys fflags reg) out of the physical fflags SRAM (_state_fflags).

    Standalone (unwired fflags_arch_read) the mapped read falls back to the
    reset arch mapping — phys 0 of the fflags class — so writing the
    physical fflags reg 0 via the fflags_write port and reading the FP-CSR
    views exercises the same mapped-read path the wired core uses.
    """

    def test_fflags_write_then_fp_view_reads(self):
        """fflags_write (phys 0) + tick → read(0x003/0x001/0x002) views."""
        dut = make_csr_file()
        _flat0 = P.FlatIndexBase_FFlags + 0
        # Write the 8-bit composite 0xAB (= frm 0b101 | fflags 0b01011) to
        # the committed phys fflags reg 0 (the reset arch mapping).
        dut.fflags_write[0](_flat0, 0xAB)
        dut.sim_tick()
        # Mapped read: fcsr composite view.
        assert dut.read(tid=0, csr_num=0x003) == 0xAB
        # fflags view (low 5 bits).
        assert dut.read(tid=0, csr_num=0x001) == (0xAB & 0x1F)
        # frm view (bits 7:5).
        assert dut.read(tid=0, csr_num=0x002) == ((0xAB >> 5) & 0x7)

    def test_mapped_read_tracks_arch_map_pointed_phys(self):
        """With fflags_arch_read wired, the read uses the pointed phys reg,
        NOT a fixed slot."""
        dut = make_csr_file()
        # Inject a rename-map-style source: arch map points at phys 1
        # (flat index base + 1). Write a DIFFERENT value to each phys so a
        # fixed-slot read would return the wrong value.
        dut.fflags_arch_read.method.method = (
            lambda tid=0: P.FlatIndexBase_FFlags + 1
        )
        dut.fflags_write[0](P.FlatIndexBase_FFlags + 0, 0x11)
        dut.fflags_write[1](P.FlatIndexBase_FFlags + 1, 0x22)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x003) == 0x22

    def test_wb_csr_write_and_fflags_write_same_cycle_both_land(self):
        """Same-cycle WB CSR completion (non-fcsr) + fflags phys write both
        land (successor of the retired two-writer-slot test)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x340, value=0xDEADBEEF)
        dut.fflags_write[0](P.FlatIndexBase_FFlags, 0xAB)
        # The WB pending slot is occupied → its rdy deasserts; the fflags
        # write port is a separate registered slot (2W per D9-1).
        assert dut.write.rdy() is False
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x340) == 0xDEADBEEF
        assert dut.read(tid=0, csr_num=0x003) == 0xAB

    def test_fflags_views_default_to_zero_after_reset(self):
        """After reset, the mapped read of the reset arch mapping (phys 0,
        value 0) returns 0 for all three FP-CSR views."""
        dut = make_csr_file()
        assert dut.read(tid=0, csr_num=0x003) == 0
        assert dut.read(tid=0, csr_num=0x001) == 0
        assert dut.read(tid=0, csr_num=0x002) == 0


class TestSStatusAlias:
    """Problem 4 (si-csr): sstatus (0x100) aliases mstatus (0x300).

    RISC-V privileged spec §4.1.1: sstatus is the S-mode view of mstatus.
    Reads derive the RV64 sstatus fields (SD|UXL|MXR|SUM|XS|FS|SPP|SPIE|SIE)
    from mstatus; writes fold into mstatus with the RW mask 0x3000DE122
    (the RO SD bit 63 excluded) then the mstatus UXL/SXL WARL preservation.
    No 0x100 key is ever created. Without this, `csrr a0, sstatus` reads
    absent key -> 0 instead of UXL=2 (rv64si-p-csr test_18).

    mstatus reset value is 0xA00000000 (UXL=2, SXL=2, MPP=U); its sstatus
    view keeps only UXL bit 33 = 0x200000000 (MPP/SXL are not sstatus
    fields, SD is 0).
    """

    def test_read_sstatus_returns_mstatus_view_after_reset(self):
        """read(0x100) after reset = mstatus & RV64 sstatus mask = UXL=2."""
        dut = make_csr_file()
        val = dut.read(tid=0, csr_num=0x100)
        assert val == 0x200000000

    def test_write_sstatus_sie_folds_into_mstatus(self):
        """write(0x100, SIE) sets mstatus.SIE and shows in the sstatus view."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x100, value=0x2)  # SIE (bit 1)
        dut.sim_tick()
        # mstatus now has SIE set, UXL/SXL preserved.
        assert (dut.read(tid=0, csr_num=0x300) & 0x2) == 0x2
        assert (dut.read(tid=0, csr_num=0x300) & 0xA00000000) == 0xA00000000
        # sstatus view reflects both the fold and the UXL view.
        sst = dut.read(tid=0, csr_num=0x100)
        assert (sst & 0x2) == 0x2
        assert (sst & 0x200000000) == 0x200000000

    def test_write_sstatus_zero_preserves_uxl_sxl(self):
        """write(0x100, 0) cannot wipe the mstatus UXL/SXL WARL fields."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x100, value=0)
        dut.sim_tick()
        mst = dut.read(tid=0, csr_num=0x300)
        # UXL[33:32]=2, SXL[35:34]=2 preserved (same as reset high bits).
        assert (mst & 0xA00000000) == 0xA00000000
        # MPP stays at its reset value (PRV_U=0, grill G1 / Spike parity);
        # the 0x100 write must not perturb it.
        assert (mst & 0x1800) == 0x0000


class TestTriggerCSRs:
    """plan-set Problem 1 (GRILL DECISION 1): trigger module CSRs.

    tselect (0x7a0) selects the active trigger slot; tdata1/2/3
    (0x7a1-0x7a3) access the selected slot; tinfo (0x7a4) is read-only.
    tdata1 is WARL-legalized (type 2/6 = MCONTROL, 15 = disabled).
    """

    def test_tselect_defaults_to_zero(self):
        """tselect reads 0 after reset."""
        dut = make_csr_file()
        assert dut.read(tid=0, csr_num=0x7A0) == 0

    def test_tselect_write_and_read(self):
        """Writing tselect=1 then reading returns 1 (after tick)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x7A0, value=1)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A0) == 1

    def test_tselect_out_of_range_ignored(self):
        """tselect WARL: an index >= TRIGGER_COUNT is silently ignored."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x7A0, value=2)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A0) == 2
        dut.write(tid=0, csr_num=0x7A0, value=99)
        dut.sim_tick()
        # Stays at the previous valid index (Spike tselect_csr_t).
        assert dut.read(tid=0, csr_num=0x7A0) == 2

    def test_tdata1_type2_round_trip(self):
        """tdata1 type=2 MCONTROL value reads back exactly (riscv-tests)."""
        dut = make_csr_file()
        # Execute trigger: type=2<<60 | m(1<<6) | execute(1<<2).
        val = 0x2000000000000000 | (1 << 6) | (1 << 2)
        dut.write(tid=0, csr_num=0x7A1, value=val)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A1) == val

    def test_tdata1_load_and_store_triggers_round_trip(self):
        """tdata1 load(0x...41) / store(0x...42) values read back exactly."""
        dut = make_csr_file()
        load_val = 0x2000000000000000 | (1 << 6) | (1 << 0)
        store_val = 0x2000000000000000 | (1 << 6) | (1 << 1)
        dut.write(tid=0, csr_num=0x7A1, value=load_val)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A1) == load_val
        dut.write(tid=0, csr_num=0x7A1, value=store_val)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A1) == store_val

    def test_tdata1_unsupported_type_disabled(self):
        """tdata1 unsupported type legalizes to DISABLED (type 15)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x7A1, value=0x8000000000000044)  # type 8
        dut.sim_tick()
        # Read-back: type=15 (disabled), m/execute fields dropped.
        assert dut.read(tid=0, csr_num=0x7A1) == (0xF << 60)

    def test_tdata2_write_and_read(self):
        """tdata2 holds the compare address for the selected slot."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x7A2, value=0x80002000)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A2) == 0x80002000

    def test_tdata_indirection_across_slots(self):
        """tdata1/2 access the slot selected by tselect (per-slot state)."""
        dut = make_csr_file()
        # Slot 0: load trigger at 0x80002000.
        dut.write(tid=0, csr_num=0x7A0, value=0)
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x7A2, value=0x80002000)
        dut.sim_tick()
        dut.write(
            tid=0,
            csr_num=0x7A1,
            value=0x2000000000000000 | (1 << 6) | (1 << 0),
        )
        dut.sim_tick()
        # Switch to slot 1: fresh disabled trigger, independent tdata2.
        dut.write(tid=0, csr_num=0x7A0, value=1)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A1) == (0xF << 60)  # disabled
        assert dut.read(tid=0, csr_num=0x7A2) == 0
        dut.write(tid=0, csr_num=0x7A2, value=0x80002004)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A2) == 0x80002004
        # Back to slot 0: armed trigger still there.
        dut.write(tid=0, csr_num=0x7A0, value=0)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A2) == 0x80002000
        assert dut.read(tid=0, csr_num=0x7A1) == (
            0x2000000000000000 | (1 << 6) | (1 << 0)
        )

    def test_tdata3_write_and_read(self):
        """tdata3 (textra) stores the written value for the selected slot."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x7A3, value=0x1234)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x7A3) == 0x1234

    def test_tinfo_readonly_value(self):
        """tinfo (0x7a4) reads the supported-types mask."""
        dut = make_csr_file()
        val = dut.read(tid=0, csr_num=0x7A4)
        # type 2 (MCONTROL) must be advertised.
        assert (val >> 2) & 1 == 1

    def test_read_triggers_snapshot(self):
        """read_triggers returns the per-slot tdata1/tdata2/tdata3 snapshot."""
        dut = make_csr_file()
        # Arm slot 0 as a store trigger.
        dut.write(tid=0, csr_num=0x7A0, value=0)
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x7A2, value=0x80002000)
        dut.sim_tick()
        store_val = 0x2000000000000000 | (1 << 6) | (1 << 1)
        dut.write(tid=0, csr_num=0x7A1, value=store_val)
        dut.sim_tick()
        snap = dut.read_triggers(tid=0)
        assert len(snap) == 4
        assert snap[0].tdata1 == store_val
        assert snap[0].tdata2 == 0x80002000
        # Slot 1 remains disabled.
        assert snap[1].tdata1 == (0xF << 60)

    def test_reset_disables_all_triggers(self):
        """sim_reset() clears tselect and disables every slot."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x7A0, value=1)
        dut.write(tid=0, csr_num=0x7A1, value=0x2000000000000044)
        dut.write(tid=0, csr_num=0x7A2, value=0x80002000)
        dut.sim_tick()
        dut.sim_reset()
        assert dut.read(tid=0, csr_num=0x7A0) == 0
        assert dut.read(tid=0, csr_num=0x7A1) == (0xF << 60)
        assert dut.read(tid=0, csr_num=0x7A2) == 0
        snap = dut.read_triggers(tid=0)
        for slot in snap:
            assert slot.tdata1 == (0xF << 60)


class TestFpDirtySideEffect:
    """F3 (plan-set 2026-11-18 P4, grill Q4): mstatus.FS→Dirty application.

    fp_dirty(tid) buffers a request in the per-thread pending slot (which
    carries the resolved (tid, 0x300, value) tuple for the cosim port spy);
    up_csr_write applies legalize_mstatus_storage(cur, cur | 0x6000) at the
    next edge — FS→DIRTY(3), SD derive-at-write — to RAW storage, preserving
    the other WARL fields and bumping the translation-CSR generation.
    """

    def test_fp_dirty_sets_fs_dirty_and_sd_raw_storage(self):
        dut = make_csr_file()
        dut.fp_dirty(tid=0)
        dut.sim_tick()
        raw = csr_state_read(dut._state_csr[0], 0x300)
        assert (raw >> 13) & 0x3 == 3  # FS = Dirty
        assert (raw >> 63) & 1 == 1  # SD derived at write (raw storage!)
        # Exact Spike-parity value: UXL=2/SXL=2 + FS=Dirty + SD.
        assert raw == 0x8000000A00006000

    def test_fp_dirty_preserves_other_fields(self):
        dut = make_csr_file()
        # UXL=2/SXL=2, MPP=M(3), MPIE=1, MIE=1, FS=INITIAL(1).
        seed = 0xA00000000 | (3 << 11) | (1 << 7) | (1 << 3) | (1 << 13)
        csr_state_write(dut._state_csr[0], 0x300, seed)
        dut.fp_dirty(tid=0)
        dut.sim_tick()
        raw = csr_state_read(dut._state_csr[0], 0x300)
        # Only FS (14:13) and SD (63) move; every other field is preserved.
        assert raw == seed | 0x6000 | (1 << 63)

    def test_fp_dirty_bumps_tcsr_gen(self):
        dut = make_csr_file()
        gen0 = dut._state_tcsr_gen[0]
        dut.fp_dirty(tid=0)
        dut.sim_tick()
        assert dut._state_tcsr_gen[0] == gen0 + 1

    def test_fp_dirty_idempotent(self):
        dut = make_csr_file()
        dut.fp_dirty(tid=0)
        dut.sim_tick()
        raw1 = csr_state_read(dut._state_csr[0], 0x300)
        dut.fp_dirty(tid=0)
        dut.sim_tick()
        raw2 = csr_state_read(dut._state_csr[0], 0x300)
        assert raw2 == raw1  # already Dirty — the RMW is idempotent

    def test_fp_dirty_pending_slot_carries_resolved_value(self):
        # Observer contract (cosim_cl_readout fp_dirty spy): the per-thread
        # pending slot is a (tid, 0x300, resolved_value) 3-tuple computed at
        # request time — exactly the value up_csr_write will apply.
        dut = make_csr_file()
        dut.fp_dirty(tid=0)
        assert dut._pending_fp_dirty[0] == (0, 0x300, 0x8000000A00006000)
        dut.sim_tick()
        assert dut._pending_fp_dirty[0] is None  # consumed at the edge


class TestP16P17CsrWarlLegalization:
    """P16+P17 (plan-set 2026-11-24 I1): storage-resident write-time WARL
    legalization for medeleg/misa/pmpaddr/mip — one pure legalizer per CSR
    (csr_file_cl module level, the legalize_mstatus_storage pattern) applied
    at every write site; Spike analogs are the *_csr_t::unlogged_write
    implementations (riscv-isa-sim csrs.cc). The cosim compares RAW storage,
    so the legalized value must be exactly what lands in _state_csr.
    """

    def test_medeleg_bit0_dropped_when_misa_c_set(self):
        """csrw medeleg,0xb109 with misa.C set stores 0xb108 — bit 0
        (misaligned fetch) is not delegable while ZCA/C is enabled
        (rv64si-p-* boot rows @c71)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x302, value=0xB109)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x302) == 0xB108

    def test_medeleg_bit0_writable_when_misa_c_clear(self):
        """With misa.C cleared (live committed misa), bit 0 sticks."""
        dut = make_csr_file()
        # Clear misa.C (the write-mask merge keeps I/S/U/MXL).
        dut.write(tid=0, csr_num=0x301, value=0x800000000014112B)
        dut.sim_tick()
        assert (dut.read(tid=0, csr_num=0x301) & 0x4) == 0
        dut.write(tid=0, csr_num=0x302, value=0xB109)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x302) == 0xB109

    def test_medeleg_masks_to_delegable_set(self):
        """Non-delegable bits are dropped (gold mask 0xF8B3FE with C set)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x302, value=0xFFFFFFFFFFFFFFFF)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x302) == 0xF8B3FE

    def test_misa_write_preserves_unwritable_letters(self):
        """I/E/S/U/MXL come from the old value; writable letters MABFDQCHV
        ∩ max_isa come from the write (Spike misa_csr_t write mask)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x301, value=0)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x301) == 0x8000000000140100

    def test_misa_dependency_clears_d_without_f(self):
        """D->F dependency: a write with D=1, F=0 legalizes D away."""
        dut = make_csr_file()
        # C+D written (0xC), F clear -> D must be dropped, C sticks.
        dut.write(tid=0, csr_num=0x301, value=0x800000000000000C)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x301) == 0x8000000000140104

    def test_misa_c_clear_whole_write_ignored_at_2mod4_npc(self):
        """Spike misa_csr_t: a write clearing C while old has C and the
        writing insn's npc is 2-mod-4 is WHOLE-write-ignored (the FUPool
        guard passes inst.npc into the shared legalizer)."""
        from o3.csr_file_cl import legalize_misa_storage

        cur = 0x800000000014112F
        # 2-mod-4 npc: the whole write is dropped — NO other bit may move
        # (0x2 would set B if the write were merely C-guarded).
        assert legalize_misa_storage(cur, 0x2, insn_npc=2) == cur
        assert legalize_misa_storage(cur, 0, insn_npc=6) == cur
        # 4-aligned npc: the write proceeds (mask + dependency apply).
        out = legalize_misa_storage(cur, 0x800000000014112B, insn_npc=4)
        assert (out & 0x4) == 0

    def test_pmpaddr_write_masked_to_54_bits(self):
        """csrw pmpaddr0,-1 stores 0x3fff... (paddr[55:2]; the
        rv64mi-p-pmpaddr row @c79)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x3B0, value=0xFFFFFFFFFFFFFFFF)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x3B0) == 0x3FFFFFFFFFFFFF

    def test_pmpaddr_locked_entry_write_ignored(self):
        """pmpcfg.L set on the entry -> its pmpaddr writes are ignored
        (Spike pmpaddr_csr_t::unlogged_write lock rule)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x3B0, value=0x1234)
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x3A0, value=0x80)  # entry 0: L=1
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x3B0, value=0x5678)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x3B0) == 0x1234

    def test_pmpaddr_next_locked_tor_write_ignored(self):
        """Entry 1 locked + A=TOR -> pmpaddr0 writes are ignored
        (Spike next_locked_and_tor)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x3B0, value=0x1234)
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x3A0, value=0x88 << 8)  # entry 1: L|TOR
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x3B0, value=0x5678)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x3B0) == 0x1234

    def test_pmpaddr_rlb_bypasses_lock(self):
        """mseccfg.RLB set -> locked-entry writes land (lock bypass).

        Dict elimination F1 (Route D) re-bases the component-level
        half of this test: mseccfg (0x747) is not a CSR of this
        model — it is absent from _CSR_INFO (FUPool's legality
        table traps guest accesses to it in the full core) and
        Form B expanded gives it no storage slot, so the raw port
        write that used to raise RLB through the dict form's
        absorb-and-store is now DROPPED and the lock holds.  The
        bypass itself is a pure function of the legalizer's rlb
        input and is verified directly below.
        """
        from o3.csr_file_cl import legalize_pmpaddr_storage

        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x3A0, value=0x80)  # entry 0: L=1
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x747, value=0x4)  # mseccfg.RLB: dropped
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x3B0, value=0x5678)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x3B0) == 0  # lock held
        # The legalizer's RLB bypass, as a function of its input:
        assert (
            legalize_pmpaddr_storage(0, 0x5678, 0x80, 0, True, True)
            == 0x5678
        )
        assert (
            legalize_pmpaddr_storage(0, 0x5678, 0x80, 0, True, False)
            == 0
        )

    def test_mip_write_mask_0x222(self):
        """csrwi mip,2 stores 0x2 (SSIP writable; the mi-p-illegal @c111
        0x82 shape is Spike's CLINT-driven MTIP — the gold-platform layer
        outside this fold)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x344, value=0x2)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x344) == 0x2

    def test_mip_preserves_device_bits_on_write(self):
        """Non-writable mip bits (e.g. MTIP 0x80) are preserved from
        committed storage (Spike mip_csr_t write mask 0x222)."""
        dut = make_csr_file()
        csr_state_write(dut._state_csr[0], 0x344, 0x82)  # MTIP set
        dut.write(tid=0, csr_num=0x344, value=0xFFFFFFFFFFFFFFFF)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x344) == 0x2A2  # 0x222 | 0x80


class TestP21SipSieMidelegGate:
    """P21 (plan-set 2026-11-24): sip/sie READ views are mideleg-gated.

    Spike generic_int_accessor_t::ip_read/ie_read = mip/mie & mideleg &
    read_mask (csrs.cc; RISC-V priv §3.1.9 — non-delegated interrupt
    pending/enable bits are hardwired to zero in the S views). The
    0x144/0x104 WRITES keep folding into mip/mie unchanged.
    """

    def test_sip_read_zero_while_mideleg_zero(self):
        """mip.SSIP set with mideleg=0 -> sip reads 0 (mip intact)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x344, value=0x2)  # mip.SSIP
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x344) == 0x2  # composite untouched
        assert dut.read(tid=0, csr_num=0x144) == 0  # gated by mideleg=0

    def test_sip_read_follows_mideleg(self):
        """sip shows only the mideleg-delegated subset of mip."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x303, value=0x2)  # mideleg: SSIP only
        dut.sim_tick()
        dut.write(tid=0, csr_num=0x344, value=0x222)  # SSIP|STIP|SEIP
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x144) == 0x2  # only SSIP delegated

    def test_sie_read_gated_by_mideleg(self):
        """sie reads mie & 0x222 & mideleg (0 until mideleg delegates)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x304, value=0x222)  # mie S bits
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x104) == 0  # mideleg=0
        dut.write(tid=0, csr_num=0x303, value=0x222)  # delegate all three
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x104) == 0x222

    def test_sip_write_folds_into_mip_unchanged(self):
        """The sip WRITE still folds into mip (0x222 mask) even when
        mideleg=0 — only the read/view projection is gated (P21)."""
        dut = make_csr_file()
        dut.write(tid=0, csr_num=0x144, value=0x2)  # csrs sip, SIP_SSIP
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x344) == 0x2  # fold landed in mip
        assert dut.read(tid=0, csr_num=0x144) == 0  # view gated by mideleg


class TestP24IdRegisterSeeds:
    """P24 (plan-set 2026-11-24): ID registers seeded to Spike's gold
    reset values (csr_init.cc:342-345, const_csr_t)."""

    def test_marchid_reads_spike_gold(self):
        """marchid (0xF12) reads 5 after reset (Spike const_csr_t value)."""
        dut = make_csr_file()
        assert dut.read(tid=0, csr_num=0xF12) == 5

    def test_vendor_imp_hart_ids_match_spike_gold(self):
        """mvendorid/mimpid/mhartid read 0 — Spike's gold reset values
        (already the absent-key default; seeded none)."""
        dut = make_csr_file()
        assert dut.read(tid=0, csr_num=0xF11) == 0
        assert dut.read(tid=0, csr_num=0xF13) == 0
        assert dut.read(tid=0, csr_num=0xF14) == 0


class TestWS2MisaEConfiguration:
    """RV64E WS-2 (2026-11-27): the misa seed is configuration-dependent.

    The E configuration is selected through the SAME cfg channel the
    model uses: CSRFileCL's cfg_num_arch_int_regs (fed by
    O3CoreCL -> IEWCL from WS-1's resolved count); 16 == RV64E.
    The E seed 0x800000000014103F was read from the vendored Spike
    (--isa=rv64emafdc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_
    zicntr_zicboz, csrr misa probe under --log-commits), not computed.
    """

    def test_read_misa_returns_e_default_after_reset(self):
        """Under E, reset misa = Spike E value: E set, I clear, the
        rest of the gold letter set unchanged."""
        dut = make_csr_file(cfg_num_arch_int_regs=16)
        val = dut.read(tid=0, csr_num=0x301)
        assert val == 0x800000000014103F
        assert (val >> 4) & 0x1 == 1  # E
        assert (val >> 8) & 0x1 == 0  # I

    def test_medeleg_legalization_under_e(self):
        """medeleg legalization under E reads the LIVE E misa: its C
        bit is set, so bit 0 is dropped exactly as under gold, and the
        all-ones mask is the same delegable set (Spike: csrw medeleg,-1
        stores the same mask under the E ISA as under gold)."""
        dut = make_csr_file(cfg_num_arch_int_regs=16)
        dut.write(tid=0, csr_num=0x302, value=0xB109)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x302) == 0xB108
        dut.write(tid=0, csr_num=0x302, value=0xFFFFFFFFFFFFFFFF)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x302) == 0xF8B3FE

    def test_misa_write_under_e(self):
        """misa writes under E mirror gold with E in I's place: E is
        preserved from the old value (never writable), I can never be
        set, and writable letters come from the write (mask = E seed
        & writable letters = 0x102F, same as gold)."""
        dut = make_csr_file(cfg_num_arch_int_regs=16)
        # Write 0: writable letters clear; E/S/U/MXL preserved.
        dut.write(tid=0, csr_num=0x301, value=0)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x301) == 0x8000000000140010
        # Write all-ones (incl. the I bit): I must NOT appear; the
        # result is the E seed, the legalizer's fixed point -- the
        # vendored Spike reads back its E seed for csrw misa,-1 too.
        dut.write(tid=0, csr_num=0x301, value=0xFFFFFFFFFFFFFFFF)
        dut.sim_tick()
        assert dut.read(tid=0, csr_num=0x301) == 0x800000000014103F

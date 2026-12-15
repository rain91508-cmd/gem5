"""O3CoreCL — Top-level O3 CPU core (CL implementation).

ADR 0001 (o3_core): Composes 3 sub-components (ADR 0010 moved Scoreboard
inside IEW):
  - FrontendV2  (BAC v2 + BPU v2 + FTQ + Fetch + Decode)
  - O3ControlCL (Rename + Commit + ROB)
  - IEWCL       (Dispatch + IQ + FUPool + LSQ + WriteBack + PhysRegFile
                 + ScoreboardCL per ADR 0010)

O3CoreCL is stateless beyond what sub-components own. It is pure wiring +
aliases. External interfaces exposed:
  - I-Cache: icache_req (alias from Frontend), icache_resp (CalleeIfcCL)
  - D-TLB: lsq_dtlb_req (alias from IEW), dtlb_resp (CalleeIfcCL)
  - D-Cache VA probe: lsq_dcache_va_probe_req, lsq_dcache_va_probe_pa,
    lsq_dcache_va_probe_cancel, dcache_va_probe_resp
  - D-Cache PA: lsq_dcache_load_pa_req, lsq_dcache_store_pa_req,
    lsq_dcache_load_resp, lsq_dcache_store_resp
  - Invalidation: tlbi_inv, snoop_inv (CalleeIfcCL inputs, aliased from IEW)
  - Trap/fault: cpu_trap (alias from O3Control→Commit), wb_fault
    (alias from IEW→WriteBack); wb_csr_write is now internal to IEW
    (ADR 0011 — //= wired to csr_file.write inside IEW)
  - get_pc(tid) method (aliased from O3Control→Commit)

Integration into pyo3_cpu_cl.py (wrapping with PyO3MMUCL and PyO3PL2CacheCL)
is left for future work.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    Bits1,
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    InPort,
    M,
    U,
)

from dataclasses import dataclass
from typing import Optional, Tuple

from .frontend_cl import FrontendV2, FrontendV2Cfg
from .iew_cl import IEWCL, IEWCfg
from .o3_control_cl import O3ControlCL, O3ControlCfg
from .params import O3Params as P


@dataclass(frozen=True)
class CoreCfg:
    max_threads: int = P.MaxThreads
    fetch_width: int = P.MaxWidth
    decode_width: int = P.MaxWidth
    rename_width: int = P.RenameWidth
    commit_width: int = P.commitWidth
    rob_size: int = P.ROBSize
    dispatch_width: int = P.MaxWidth
    ftq_entries: int = P.FTQEntries
    fetch_queue_size: int = P.FetchQueueDepth
    fetch_buffer_size: int = 16
    cache_blk_size: int = P.CacheBlkSize
    preload_buf_size: int = 16
    decode_rename_buf_size: int = 16
    num_phys_regs_per_class: Tuple[int, int, int, int, int, int, int, int] = (P.NumPhysIntRegs, P.NumPhysFloatRegs, P.NumPhysVecRegs, P.NumPhysVecElemRegs, P.NumPhysVecPredRegs, P.NumPhysMatRegs, P.NumPhysCCRegs, P.NumPhysFFlagsRegs)
    num_arch_regs_per_class: Tuple[int, int, int, int, int, int, int, int] = tuple(P.arch_regs_per_class())
    num_arch_int_regs: int = -1
    lrsc_reservation_set_size_exp: int = P.LRSCReservationSetSizeExp
    initial_pc: int = 0
    l2_enable: bool = False
    predict_latency: int = 2
    cpred_l2_type: str = "gshare"
    l1_shift_depth_override: int = -1
    l2_shift_depth_override: int = -1


class O3CoreCL(Component):
    """Top-level O3 CPU core — composes Frontend + O3Control + IEW.

    Stateless beyond sub-components. Exposes cache, TLB/MMU, and interrupt
    interfaces for external wiring in pyo3_cpu_cl.py. ScoreboardCL lives
    inside IEW (ADR 0010) — Rename queries IEW's scoreboard service via
    sb_unset/sb_set/sb_query bundle ports.
    """

    def construct(s, cfg: CoreCfg = CoreCfg()):
        # ------------------------------------------------------------------
        # RV64E WS-1: resolve the effective arch-reg configuration ONCE.
        # The per-class list handed to rename and the int count handed
        # to decode both derive here from the same resolved value.
        # ------------------------------------------------------------------
        _arch_regs_per_class = list(cfg.num_arch_regs_per_class)
        if cfg.num_arch_int_regs >= 0:
            _num_arch_int_regs = cfg.num_arch_int_regs
            _arch_regs_per_class[0] = _num_arch_int_regs
        else:
            _num_arch_int_regs = _arch_regs_per_class[0]
        s._cfg_num_arch_int_regs = _num_arch_int_regs
        _lrsc_reservation_set_size_exp = cfg.lrsc_reservation_set_size_exp
        # Enforces the ruling's bound (granule <= 64B) at resolution.
        P.lrsc_reservation_granule(_lrsc_reservation_set_size_exp)
        s._cfg_lrsc_reservation_set_size_exp = (
            _lrsc_reservation_set_size_exp
        )
        s._cfg_num_arch_regs_per_class = list(_arch_regs_per_class)

        # ------------------------------------------------------------------
        # Sub-components (ADR 0001)
        # ------------------------------------------------------------------

        # cl_check: allow=R30
        s.frontend = FrontendV2(
            cfg=FrontendV2Cfg(
                max_threads=cfg.max_threads,
                fetch_width=cfg.fetch_width,
                decode_width=cfg.decode_width,
                rename_width=cfg.rename_width,
                ftq_entries=cfg.ftq_entries,
                fetch_queue_size=cfg.fetch_queue_size,
                fetch_buffer_size=cfg.fetch_buffer_size,
                cache_blk_size=cfg.cache_blk_size,
                preload_buf_size=cfg.preload_buf_size,
                decode_rename_buf_size=cfg.decode_rename_buf_size,
                initial_pc=cfg.initial_pc,
                cpred_type="gshare",
                l2_enable=cfg.l2_enable,
                predict_latency=cfg.predict_latency,
                cpred_l2_type=cfg.cpred_l2_type,
                num_arch_int_regs=_num_arch_int_regs,
            )
        )

        # RV64E WS-1: the production path ALWAYS hands rename
        # the resolved per-class list (derived above), instead
        # of relying on RenameCL/RenameMapCL literal defaults.
        s.control = O3ControlCL(
            cfg=O3ControlCfg(
                max_threads=cfg.max_threads,
                rob_size=cfg.rob_size,
                rename_width=cfg.rename_width,
                commit_width=cfg.commit_width,
                num_phys_regs_per_class=cfg.num_phys_regs_per_class,
                num_arch_regs_per_class=(
                    _arch_regs_per_class[0],
                    _arch_regs_per_class[1],
                    _arch_regs_per_class[2],
                    _arch_regs_per_class[3],
                    _arch_regs_per_class[4],
                    _arch_regs_per_class[5],
                    _arch_regs_per_class[6],
                    _arch_regs_per_class[7],
                ),
                initial_pc=cfg.initial_pc,
            )
        )

        # cl_check: allow=R30
        s.iew = IEWCL(
            cfg=IEWCfg(
                max_threads=cfg.max_threads,
                dispatch_width=cfg.dispatch_width,
                iq_size_int=P.IQSize_Int,
                iq_size_float=P.IQSize_Float,
                iq_size_branch=P.IQSize_Branch,
                iq_size_vector=P.IQSize_Vector,
                iq_size_mem=P.IQSize_Mem,
                l1_shift_depth_override=cfg.l1_shift_depth_override,
                l2_shift_depth_override=cfg.l2_shift_depth_override,
                num_arch_int_regs=_num_arch_int_regs,
                lrsc_reservation_set_size_exp=(
                    _lrsc_reservation_set_size_exp
                ),
            )
        )

        # ADR 0010: ScoreboardCL lives inside IEWCL (peer of PhysRegFile).
        # No top-level ScoreboardCL instantiation.

        # ------------------------------------------------------------------
        # Pipeline wiring: Frontend → O3Control → IEW → O3Control
        # ------------------------------------------------------------------

        # Frontend.decode_to_rename → Rename.decode_from
        s.frontend.decode_to_rename //= s.control.decode_from

        # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: feed misa.C
        # (IALIGN) from the CSRFile to the Fetch frontend. FetchCL.csr_read
        # is a CallerIfcCL; IEW's CSRFile.read is a pure combinational
        # CalleeIfcCL (reads committed _state_csr). Fan-in: the same read
        # port already serves WriteBack + the 5 ReadOperand clusters.
        s.frontend.fetch.csr_read //= s.iew.csr_file.read
        # DECISION 1 (2026-08-13): fetch reads the VM context at I-Cache
        # request-emit time for the TB's Sv39 fetch walker.
        s.frontend.fetch.csr_vm_read //= s.iew.csr_file.read_vm_context

        # Rename.rename_to_iew → IEW.rename_to_iew
        # O3ControlCL exposes call_rename_to_iew (CallerIfcCL) that fires
        # when its rename_to_iew CalleeIfcCL is invoked by Rename.
        s.control.call_rename_to_iew //= s.iew.rename_to_iew

        # IEW.iew_to_commit → Commit.iew_from
        s.iew.iew_to_commit //= s.control.iew_from

        # IEW.backward_ctrl_out → O3Control.backward_ctrl_in
        # (IEW's aggregated BC bus feeds into O3Control's merge)
        s.iew.backward_ctrl_out //= s.control.backward_ctrl_in

        # O3Control.backward_ctrl_out → Frontend.backward_ctrl
        # (merged BC bus → Frontend)
        s.control.backward_ctrl_out //= s.frontend.backward_ctrl

        # O3Control.iew_backward_ctrl → IEW.backward_ctrl_in
        # (merged BC bus → IEW, ADR 0005)
        s.control.iew_backward_ctrl //= s.iew.backward_ctrl_in

        # ------------------------------------------------------------------
        # Scoreboard wiring (ADR 0007 bundle ports + ADR 0010 IEW ownership)
        # ------------------------------------------------------------------

        # Rename.sb_unset → IEW.sb_unset (aliased to Scoreboard.unset_req)
        s.control.rename.sb_unset //= s.iew.sb_unset

        # Rename.sb_set → IEW.sb_set (aliased to Scoreboard.set_req)
        s.control.rename.sb_set //= s.iew.sb_set

        # Rename.sb_query → IEW.sb_query (aliased to Scoreboard.query_req)
        s.control.rename.sb_query //= s.iew.sb_query

        # WriteBack.sb_setReg → Scoreboard.wb_set_req is now internal IEW
        # wiring (per ADR 0010); no top-level //= needed.

        # ------------------------------------------------------------------
        # ROB wiring (IEW → ROB)
        # ------------------------------------------------------------------

        # WriteBack.wb_rob_update → ROB.rob_wb_update (via O3Control alias)
        s.iew.wb_rob_update //= s.control.rob_wb_update

        # ADR 0034 §6: IQ parent (inside IEW) queries ROB's SRE list each
        # cycle (always-ready combinational read). The IQ's rob_sre_query
        # CallerIfcCL is exposed at IEW boundary; the ROB's rob_sre_query
        # CalleeIfcCL is exposed at O3Control boundary. Caller→Callee //=.
        s.iew.rob_sre_query //= s.control.rob_sre_query

        # ------------------------------------------------------------------
        # Commit → LSQ pass-through ports (ADR 0008)
        # ------------------------------------------------------------------

        s.control.commit_stores //= s.iew.commit_stores
        s.control.commit_loads //= s.iew.commit_loads
        s.control.nonSpecInstReady //= s.iew.nonSpecInstReady
        # P5 trap-carrier LSQ release (option A, 2026-11-19): Commit's
        # fault-retire arm → LSQ parent trap_release(tid, rob_idx).
        s.control.trap_release //= s.iew.trap_release
        # ADR 0041: the control.fence_complete //= iew.fence_complete wiring
        # is DELETED with the fence_complete chain.
        s.control.violation_ack //= s.iew.violation_ack
        # ADR 0050 (D9 revision): CSRFile's mapped fflags read — the FP-CSR
        # view read pulls the committed phys fflags index from the ARCH map.
        s.iew.csr_file.fflags_arch_read //= (
            s.control.rename.rename_map.fflags_arch_read
        )
        # CL-5 (2026-11-28): CSRFile's mapped retired-count read for
        # minstret/instret -> Commit's cumulative retirement counter
        # (ADR-0050 mapped-read precedent, same shape as fflags above).
        s.iew.csr_file.instret_count_read //= (
            s.control.commit.instret_count_read
        )
        # ADR 0040 FINAL DESIGN (2026-08-21): Commit applies the ROB-head
        # trap/return update dict via CSRFile.trap_write — routed through
        # IEW (which owns the CSRFile instance).
        s.control.trap_write //= s.iew.trap_write
        # F3 (plan-set 2026-11-18 P4, grill Q4): Commit's fp_dirty
        # (mstatus.FS→Dirty side-effect at FP-state-write retire) routed
        # through IEW to the CSRFile's fp_dirty CalleeIfcCL.
        s.control.fp_dirty //= s.iew.fp_dirty
        # Plan-set 2026-08-24 (head-time trap generator): Commit's
        # csr_read CallerIfcCL (ROB-head committed-CSR read) routed through
        # IEW to the CSRFile's combinational read CalleeIfcCL.
        s.control.csr_read //= s.iew.csr_read

        # ------------------------------------------------------------------
        # External interfaces — I-Cache (ADR 0003: skip I-Cache, alias Fetch)
        # ------------------------------------------------------------------

        # Frontend's icache_req/icache_resp are aliased from Fetch
        # (CallerIfcCL/CalleeIfcCL respectively). Expose at top level.
        s.icache_req = s.frontend.icache_req
        s.icache_resp = s.frontend.icache_resp
        # Plan-set Q12 (ICache_Block_Spec Section 3.8): I-Cache flush request.
        # Expose at top level; the real ICacheV2CL wires its flush_req here,
        # the bare-metal testbench leaves it unwired (fetch guards the call).
        s.icache_flush = s.frontend.icache_flush

        # ------------------------------------------------------------------
        # External interfaces — D-TLB (aliased from IEW.LSQ)
        # ------------------------------------------------------------------

        s.lsq_dtlb_req = s.iew.lsq_dtlb_req
        s.dtlb_resp = s.iew.dtlb_resp

        # ------------------------------------------------------------------
        # External interfaces — D-Cache VA probe (VIPT speculative L1 load)
        # ------------------------------------------------------------------

        s.lsq_dcache_va_probe_req = s.iew.lsq_dcache_va_probe_req
        s.lsq_dcache_va_probe_pa = s.iew.lsq_dcache_va_probe_pa
        s.lsq_dcache_va_probe_cancel = s.iew.lsq_dcache_va_probe_cancel
        s.dcache_va_probe_resp = s.iew.dcache_va_probe_resp

        # ------------------------------------------------------------------
        # External interfaces — D-Cache PA load/store
        # ------------------------------------------------------------------

        s.lsq_dcache_load_pa_req = s.iew.lsq_dcache_load_pa_req
        s.lsq_dcache_store_pa_req = s.iew.lsq_dcache_store_pa_req
        s.lsq_dcache_load_resp = s.iew.lsq_dcache_load_resp
        s.lsq_dcache_store_resp = s.iew.lsq_dcache_store_resp

        # ------------------------------------------------------------------
        # External interfaces — ADR 0045 fence-gate term (L1D §1.17
        # sbuf_empty status, PSQ §3.5 amendment).  Real InPort + parent->
        # child connection to IEW.LSQ (same idiom as IEW: a Python alias of
        # the child signal breaks check_top_level_inports for top-of-test
        # instantiations).  Tie-off 0 = nothing buffered: an unwired input
        # leaves the default/bare-metal has_stores_to_wb aggregation
        # unchanged.
        # ------------------------------------------------------------------

        s.stores_pending_ext = InPort(Bits1)
        s.iew.stores_pending_ext //= s.stores_pending_ext

        # ------------------------------------------------------------------
        # External interfaces — Invalidation (CalleeIfcCL inputs, aliased
        # from IEW.LSQ)
        # ------------------------------------------------------------------

        s.tlbi_inv = s.iew.tlbi_inv
        s.snoop_inv = s.iew.snoop_inv

        # ------------------------------------------------------------------
        # External interfaces — Trap/fault (CallerIfcCL outputs, aliased)
        # ------------------------------------------------------------------

        # cpu_trap aliased from O3Control → Commit
        s.cpu_trap = s.control.cpu_trap

        # P3: mmu_fence producer aliased from O3Control → Commit.  Exposed
        # at the core boundary so the TB can wire it to MMUCL.mmu_fence.
        s.mmu_fence = s.control.mmu_fence

        # interrupt_in aliased from O3Control → Commit (plan-set 2026-08-14,
        # Decision 1): external interrupt controller (testbench) → Commit.
        s.interrupt_in = s.control.interrupt_in

        # wb_fault aliased from IEW → WriteBack
        # ADR 0011 (2026-07-15): wb_csr_write no longer aliased at O3Core level.
        # WriteBack.wb_csr_write is //= wired internally to csr_file.write
        # inside IEW (CSRFileCL now lives there as a peer of PhysRegFile).
        s.wb_fault = s.iew.wb_fault

        # ------------------------------------------------------------------
        # Architectural state queries (ADR 0009: method, not port)
        # ------------------------------------------------------------------

        # get_pc(tid) from O3Control → Commit (R-5: a construct-local
        # forwarding def — the translator cannot type a cross-component
        # attribute alias; Commit's own get_pc has this same shape).
        def _get_pc(tid):
            return s.control.commit.get_pc(tid)

        s.get_pc = _get_pc

        # ------------------------------------------------------------------
        # Forward-progress detector queries (plan-set 2026-09-24 §P2, grill
        # 2026-09-25 ruling 6).
        #
        # The detector lives in the BPU (it owns the arena, the refusal and the
        # release walk) but two of its four conjuncts are control-side facts:
        # the ROB is empty and no squash is outstanding.  This is the only
        # component that owns both subtrees, so the BPU's two query ports are
        # wired here; the callee methods read SETTLED `_state_*` (the BPU
        # never writes through them).  No bus field carries these facts:
        # routing an "ROB empty" flag down the backward bus would be a spec
        # change to `BackwardCtrlBus` / `BACBackwardCtrlBus` for the benefit
        # of an assertion.
        # ------------------------------------------------------------------
        s.frontend.bac.bpu.rob_inflight_query //= \
            s.control.rob.get_inflight_count
        s.frontend.bac.bpu.bac_squash_query //= \
            s.frontend.bac.get_pending_squash

        # ------------------------------------------------------------------
        # Scheduling constraints (root-cause fix, bisection sweep 2026-07-30)
        #
        # fetch::up_dispatch and lsq.dtlb_probe::up_fire_result must run AFTER
        # the IQ functional-unit completion blocks (up_fu_complete /
        # up_fu_early_complete). Those markers are themselves ordered after the
        # real fu_complete / fu_early_complete writes via M()<U() constraints in
        # the IQs.  up_dispatch / up_fire_result read IQ state that the
        # completion blocks update within the same cycle; if they run first they
        # observe stale IQ state and the model deadlocks. This hang is
        # schedule-order dependent and was reproduced on perm seeds 3, 6, 7.
        # Enforcing the IQ-completion-before-dispatch ordering removes it.
        # ------------------------------------------------------------------
        s.add_constraints(
            U(s.iew.iq.int_iq.up_fu_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.int_iq.up_fu_early_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.int_iq.up_fu_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.int_iq.up_fu_early_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.mem_iq.up_fu_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.mem_iq.up_fu_early_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.mem_iq.up_fu_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.mem_iq.up_fu_early_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.float_iq.up_fu_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.float_iq.up_fu_early_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.float_iq.up_fu_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.float_iq.up_fu_early_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.branch_iq.up_fu_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.branch_iq.up_fu_early_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.branch_iq.up_fu_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.branch_iq.up_fu_early_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.vector_iq.up_fu_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.vector_iq.up_fu_early_complete)
            < U(s.frontend.fetch.up_dispatch),
            U(s.iew.iq.vector_iq.up_fu_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
            U(s.iew.iq.vector_iq.up_fu_early_complete)
            < U(s.iew.lsq.dtlb_probe.up_fire_result),
        )

        # ------------------------------------------------------------------
        # Scheduling constraints (root-cause fix, bisection sweep 2026-07-30,
        # perm seed 1 hang after ADR 0034 R_VAR refactor)
        #
        # bpu::up_process consumes squash/update requests buffered same-cycle
        # by the branch-resolution path.  That path is anchored to the IQ
        # up_fu_nack markers via M(fu_nack) < U(up_fu_nack) constraints inside
        # the IQs.  If up_process runs before the nack chain completes, it
        # misses a buffered squash and the BPU update-walk FSM stalls the
        # frontend forever (hang reproduced on perm seed 1).  Enforce
        # nack-before-BPU-comb for all IQs (symmetric instances).
        # ------------------------------------------------------------------
        # The same-cycle BPU block the nack chain must precede.  v1's
        # `BPredUnitCL` exposed `up_bpu_comb`; the v2 `BPredUnitV2CL` exposes
        # `up_process` (its only `@update_once`).  The dynamic `getattr`
        # fallback was removed 2026-09-22 with v1 (v1-removal step 2) -- there
        # is one frontend now, so this is a plain reference.
        _u_bpu = s.frontend.bac.bpu.up_process
        s.add_constraints(
            U(s.iew.iq.int_iq.up_fu_nack) < U(_u_bpu),
            U(s.iew.iq.mem_iq.up_fu_nack) < U(_u_bpu),
            U(s.iew.iq.float_iq.up_fu_nack) < U(_u_bpu),
            U(s.iew.iq.branch_iq.up_fu_nack) < U(_u_bpu),
            U(s.iew.iq.vector_iq.up_fu_nack) < U(_u_bpu),
        )

        # ------------------------------------------------------------------
        # Scheduling constraints (Problem 7 fix, 2026-08-06)
        #
        # up_icache_resp (testbench) calls s.core.icache_resp (CalleeIfcCL)
        # which forwards to Frontend's icache handler. The handler writes
        # _pending_* buffers consumed by bpu.up_process, fetch.up_dispatch,
        # and decode.up_dispatch in the same cycle. The scheduler infers
        # U(up_icache_resp) < M(icache_resp) but cannot trace through the
        # CalleeIfcCL body to the consumers. Explicit M<U constraints
        # complete the chain.
        #
        # sw fix: M(icache_resp) < U(bpu.up_process) [bisection-verified]
        #
        # NOTE (review 2026-08-09): These are scheduler-cycle-break
        # constraints, NOT same-cycle data dependencies. The data path
        # from icache_resp to up_dispatch crosses a register boundary
        # (CalleeIfcCL writes pending_* -> @update_ff commits to state_*
        # -> up_dispatch reads state_* next cycle). The BPU constraint
        # has no data dependency at all (BPU works on PC, not icache
        # data). They are functionally necessary to break PyMTL3
        # scheduler constraint-graph cycles but should not be interpreted
        # as combinational data-flow requirements for RTL.
        # ------------------------------------------------------------------
        s.add_constraints(
            # scheduler-cycle-break: BPU has no data dep on icache data
            M(s.icache_resp) < U(_u_bpu),
            # scheduler-cycle-break: data crosses register boundary
            M(s.icache_resp) < U(s.frontend.fetch.up_dispatch),
            # scheduler-cycle-break: data crosses register boundary
            M(s.icache_resp) < U(s.frontend.decode.up_dispatch),
            # ------------------------------------------------------------------
            # Decode -> Rename same-cycle RAW (2026-09-05, bisection-verified):
            # decode::up_dispatch invokes CallerIfcCL decode_to_rename ->
            # rename::decode_from which WRITES _pending_decode_req; rename::
            # up_rename READS that field in the SAME cycle. The existing
            # M(decode_from) < U(up_rename) pins only the callee method node,
            # not the enclosing @update_once blocks, so their relative order
            # fell to a scheduler tie-break -> schedule-bimodality in the
            # branch predictor (ziccid-v PERM_SEED {0,5} -> 124300 stale-read
            # vs {1,2,3,4} -> 135926). The correct data-flow order is
            # dispatch < rename (rename consumes THIS cycle's decode output);
            # the reverse lets rename read a stale/None buffer (a 1-cycle
            # bubble). Enforce the natural order for determinism.
            # ------------------------------------------------------------------
            U(s.frontend.decode.up_dispatch) < U(s.control.rename.up_rename),
        )

        # ------------------------------------------------------------------
        # Same-cycle dataflow: the IQ completion markers (up_fu_early_complete)
        # sit between the real _fu_early_complete method and lsq's backward-bus
        # contribution block.  lsq::up_bc_contribute reads the has-stores
        # level that sq_store::up_once_publish_status computed from its own
        # completion state (storesToWB / storesInFlight / pending_store_complete
        # / pending_commit_stores) within the same cycle to build
        # bc_iew_has_stores_to_wb.  When
        # up_bc_contribute runs BEFORE the IQ completion marker it reads the
        # stale flag, stalling the fence/BC handshake and the frontend deadlocks
        # (schedule-order dependent: rv64uzbs-v-bclri hangs at perm 711016624).
        # Enforce early-complete-before-bc-contribute for every IQ cluster whose
        # up_fu_early_complete can contribute to the BC bus (symmetric
        # instances, mirroring the 2026-07-30 dispatch pattern).
        # ------------------------------------------------------------------
        s.add_constraints(
            U(s.iew.iq.int_iq.up_fu_early_complete)
            < U(s.iew.lsq.up_bc_contribute),
            U(s.iew.iq.mem_iq.up_fu_early_complete)
            < U(s.iew.lsq.up_bc_contribute),
            U(s.iew.iq.float_iq.up_fu_early_complete)
            < U(s.iew.lsq.up_bc_contribute),
            U(s.iew.iq.branch_iq.up_fu_early_complete)
            < U(s.iew.lsq.up_bc_contribute),
            U(s.iew.iq.vector_iq.up_fu_early_complete)
            < U(s.iew.lsq.up_bc_contribute),
        )

        # === cpred ckpt-pool liveness (v-lb-timeout, RAW-true edges, 2026-09-15, ADR-0044 Part 1) ===
        # bac::up_tick's predict gate (bpu_predict_req -> cpred_lookup_req.rdy() =
        # not chkpt.is_full(), bac_cl.py:904) reads the checkpoint SMs' _next_*
        # (storage_manager_cl.py _find_free). Order each SM's _compute_next before
        # the gate consumer so the commit-walk release is visible same-cycle;
        # without it, perm 832989866 drains the ckpt pool (orphan ratchet 1->47)
        # -> BAC spec-stall -> FTQ starvation (rv64ui-v-lb TIMEOUT@60K).
        s.add_constraints(
            U(s.frontend.bac.bpu.cpred.chkpt.up_process)
            < U(s.frontend.bac.up_tick),
            U(s.frontend.bac.bpu.hist_buf.up_process)
            < U(s.frontend.bac.up_tick),
            U(s.frontend.bac.bpu.ras.ckpt_sram.up_process)
            < U(s.frontend.bac.up_tick),
            U(s.frontend.bac.bpu.ipred.ckpt_sram.up_process)
            < U(s.frontend.bac.up_tick),
        )

    def line_trace(s):
        # ADR 0010: SB segment moved into IEW's line_trace (Scoreboard is
        # now an IEW sub-component, not an O3Core sub-component).
        def _lt(comp):
            return getattr(comp, "line_trace", lambda: "")()

        return (
            f"O3Core[FE:{_lt(s.frontend)} "
            f"CTL:{_lt(s.control)} "
            f"IEW:{_lt(s.iew)}]"
        )

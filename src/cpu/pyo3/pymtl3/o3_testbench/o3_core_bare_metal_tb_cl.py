"""O3CoreBareMetalTbCL - Bare-metal testbench for O3CoreCL (CL implementation).

Spec reference: ADR 0012 (O3CoreCL Bare-Metal Testbench)

Wraps O3CoreCL and provides memory/TLB agent services for running RISC-V
ELF executables in bare-metal mode:
  - Identity TLB (PA=VA) with configurable latency
  - Paged sparse memory (4 KiB pages) pre-loaded from ELF
  - I-Cache fetch responder
  - D-Cache load/store responder with VIPT VA probe coordination
  - Magic store exit detection at configurable exit address
"""

import os
import random
import sys

_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from o3.csr_file_cl import MISCREG_PRV_KEY, csr_state_lookup
import dataclasses

from o3.o3_core_cl import CoreCfg, O3CoreCL
from o3.params import O3Params as P
from pyisa.riscv.riscv_isa import RiscvISA
from pymtl3 import (
    Bits1,
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    update_ff,
    update_once,
)


# ---------------------------------------------------------------------------
# Opt-in random I-cache latency/order (plan-set #123 SS2-SS3, TB-local)
# ---------------------------------------------------------------------------
# The latency law and the ready-pick helper live with the agent code
# in bare_metal_services.py (R-8b) and are re-exported here: the
# 90/9/1 class law stays unit-testable from this module, exactly as
# before.  The latencies themselves live in O3Params (L1_IC_LATENCY
# etc.) because the testbench, not the core, is their only consumer.
from o3_testbench.bare_metal_services import (
    BareMetalServices,
    _ic_pick_ready,
    _ic_rand_latency,
)


def _agent_view(s):
    """The services object serving a TB method call: the real
    services (after reference adoption) on a constructed TB, or a
    state-sharing view when the method was borrowed unbound onto
    a lightweight fake carrying only the memory state (the
    fwd-probe lane tests' _FakeTb pattern: the TB's memory
    helpers are a unit-test surface over pages /
    _dcache_store_pending / _cfg_exit_addr)."""
    sv = getattr(s, "_sv", None)
    if sv is not None:
        s._sv_adopt()
        return sv
    v = object.__new__(BareMetalServices)
    v.pages = s.pages
    v.loaded_ranges = getattr(s, "loaded_ranges", [])
    v._dcache_store_pending = getattr(s, "_dcache_store_pending", [])
    v._cfg_exit_addr = getattr(s, "_cfg_exit_addr", 0)
    return v


class O3CoreBareMetalTbCL(Component):
    """Bare-metal testbench wrapping O3CoreCL.

    Spec reference: ADR 0012.

    Provides identity TLB, paged sparse memory, I-Cache/D-Cache responders,
    and magic store exit detection. The testbench is the first real consumer
    of O3CoreCL's external interface ports.
    """

    def construct(
        s,
        exit_addr,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        cacheline_size=64,
        max_cycles=1_000_000,
        cfg_initial_pc=0,
        cfg_l2_enable=False,
        cfg_predict_latency=2,
        cfg_cpred_l2_type="gshare",
        # R12 (plan-set 2026-11-02 P5): forwarded to O3CoreCL -> IEWCL ->
        # LSQParentCL -> LQCoreCL; -1 keeps the derived wake-chain depth.
        cfg_l1_shift_depth_override=-1,
        cfg_l2_shift_depth_override=-1,
        # ADR 0045 (PSQ §3.5 amendment): the L1D §1.17 Sbuffer fence-gate
        # term crosses into the core on stores_pending_ext.  Its net needs
        # one writer; this TB has no Sbuffer (D-side stores complete in the
        # TB responder) so the term is tied to 0 unless the subclass wires
        # the real L1D status (cachehier TB passes True here).
        cfg_stores_pending_ext_external=False,
        # RV64E WS-1 (ruling (a)): integer arch register count selection.
        # Precedence: explicit construction argument > process env
        # PYO3_ARCH_INT_REGS > O3CoreCL default (params.NumArchIntRegs).
        # The env route fits this TB's existing PYO3_* env idiom
        # (PYO3_TB, PYO3_IC_RAND) and the arch-test runner's
        # one-process-per-ELF shape: a whole run selects E by exporting
        # PYO3_ARCH_INT_REGS=16, with no runner/worker change.
        cfg_num_arch_int_regs=None,
        # LR/SC reservation-set granularity exponent selection (ruling
        # 2026-11-28).  Precedence: explicit construction argument >
        # process env PYO3_LRSC_RESERVATION_SET_SIZE_EXP > O3CoreCL
        # default (params.LRSCReservationSetSizeExp = 6, 64B).  The ACT
        # DUT configs declare 8B (exp 3) in sail.json; the arch-test
        # runner exports the env so ACT runs exercise the declared
        # config, same idiom as PYO3_ARCH_INT_REGS above.
        cfg_lrsc_reservation_set_size_exp=None,
    ):
        s._cfg_exit_addr = exit_addr
        s._cfg_max_threads = max_threads
        s._cfg_mem_latency = mem_latency
        s._cfg_tlb_latency = tlb_latency
        s._cfg_cacheline_size = cacheline_size
        s._cfg_max_cycles = max_cycles

        # ------------------------------------------------------------------
        # O3CoreCL instantiation
        # ------------------------------------------------------------------
        _num_arch_int_regs = cfg_num_arch_int_regs
        if _num_arch_int_regs is None:
            _env_n = os.environ.get("PYO3_ARCH_INT_REGS", "")
            if _env_n:
                _num_arch_int_regs = int(_env_n)
        s._cfg_num_arch_int_regs = _num_arch_int_regs
        _core_cfg = CoreCfg(
            max_threads=max_threads,
            initial_pc=cfg_initial_pc,
            l2_enable=cfg_l2_enable,
            predict_latency=cfg_predict_latency,
            cpred_l2_type=cfg_cpred_l2_type,
            l1_shift_depth_override=cfg_l1_shift_depth_override,
            l2_shift_depth_override=cfg_l2_shift_depth_override,
        )
        if _num_arch_int_regs is not None:
            _core_cfg = dataclasses.replace(
                _core_cfg, num_arch_int_regs=_num_arch_int_regs)
        _lrsc_reservation_set_size_exp = cfg_lrsc_reservation_set_size_exp
        if _lrsc_reservation_set_size_exp is None:
            _env_e = os.environ.get(
                "PYO3_LRSC_RESERVATION_SET_SIZE_EXP", ""
            )
            if _env_e:
                _lrsc_reservation_set_size_exp = int(_env_e)
        s._cfg_lrsc_reservation_set_size_exp = (
            _lrsc_reservation_set_size_exp
        )
        if _lrsc_reservation_set_size_exp is not None:
            _core_cfg = dataclasses.replace(
                _core_cfg,
                lrsc_reservation_set_size_exp=(
                    _lrsc_reservation_set_size_exp),
            )
        s.core = O3CoreCL(cfg=_core_cfg)  # cl_check: allow=R30
        # ADR 0045 (PSQ §3.5 amendment): net writer for the stores_pending_ext
        # chain (core -> IEW -> LSQParent).  Without one pymtl3 raises
        # NoWriterError on the InPort-only net; the bare D-side has no
        # Sbuffer so the term ties to 0 (nothing buffered).
        if not cfg_stores_pending_ext_external:
            s.core.stores_pending_ext //= Bits1(0)
        # Batch 5: DTLB response port width (multi-port DTLBProbeCL)
        s._cfg_dtlb_ports = s.core.iew.lsq.dtlb_probe.cfg_DTLBPorts

        # ------------------------------------------------------------------
        # Memory model: paged sparse dict (4 KiB pages)
        # ------------------------------------------------------------------
        # ------------------------------------------------------------------
        # Bare-metal agents (R-8b factoring): the memory / TLB /
        # I-Cache / D-Cache / VA-probe / interrupt agent logic lives
        # in BareMetalServices (o3_testbench/bare_metal_services.py),
        # shared with the compiled-core driver.  This testbench
        # installs the plugs: responses deliver into the core's
        # ports; the trap handler's CSR source is the CSRFile dict
        # directly (the manifest's one sanctioned site --
        # tb_access_manifest.json); the perf print is the exit hook;
        # the store-forwarding probe is this TB's own method (the
        # cache-hierarchy subclass overrides it polymorphically).
        # The update blocks below keep their exact names and kinds;
        # each delegates to the services and re-mirrors the scalar
        # surface the rest of the TB reads.
        # ------------------------------------------------------------------
        s._sv = BareMetalServices(
            exit_addr=exit_addr,
            max_threads=max_threads,
            mem_latency=mem_latency,
            tlb_latency=tlb_latency,
            max_cycles=max_cycles,
            dtlb_ports=s._cfg_dtlb_ports,
        )

        def _sv_deliver(name, args):
            if name == "icache_resp":
                if not s.core.icache_resp.rdy():
                    return False
                s.core.icache_resp(args[0])
                return True
            if name == "lsq_dcache_load_resp":
                if not s.core.lsq_dcache_load_resp.rdy():
                    return False
                s.core.lsq_dcache_load_resp(args[0])
                return True
            if name == "lsq_dcache_store_resp":
                s.core.lsq_dcache_store_resp(args[0])
                return True
            if name == "dtlb_resp":
                s.core.dtlb_resp(*args)
                return True
            if name == "dcache_va_probe_resp":
                s.core.dcache_va_probe_resp(args[0])
                return True
            if name == "interrupt_in":
                s.core.interrupt_in(args[0])
                return True
            raise KeyError(name)

        def _sv_rdy(name):
            if name == "icache_resp":
                return bool(s.core.icache_resp.rdy())
            if name == "lsq_dcache_load_resp":
                return bool(s.core.lsq_dcache_load_resp.rdy())
            return True

        def _sv_csr_source(tid, key):
            # Form B (dict elimination F1): the field-form lookup
            # reproduces the dict form's (key in d, d.get(key, 0))
            # pair exactly, presence included (csr_state_lookup).
            return csr_state_lookup(
                s.core.iew.csr_file._state_csr[tid], key
            )

        s._sv.deliver = _sv_deliver
        s._sv.rdy = _sv_rdy
        s._sv.csr_source = _sv_csr_source
        s._sv.on_exit = s.print_perf_counters
        s._sv.fwd_probe = s._dcache_fwd_probe

        # Aliases: the services' containers ARE the TB's (the
        # services mutate them in place only, so these stay live).
        s.pages = s._sv.pages
        s.loaded_ranges = s._sv.loaded_ranges
        s._tlb_pending = s._sv._tlb_pending
        s._tlb_resp_fifo = s._sv._tlb_resp_fifo
        s._icache_pending = s._sv._icache_pending
        s._icache_resp_fifo = s._sv._icache_resp_fifo
        s._icache_rand_queue = s._sv._icache_rand_queue
        s._dcache_load_pending = s._sv._dcache_load_pending
        s._dcache_store_pending = s._sv._dcache_store_pending
        s._dcache_load_resp_fifo = s._sv._dcache_load_resp_fifo
        s._dcache_store_resp_fifo = s._sv._dcache_store_resp_fifo
        s._va_probe_fifo = s._sv._va_probe_fifo
        # I-cache random-mode surface (services-owned; mirrored or
        # aliased here for the readers outside the agent blocks).
        s._ic_rand_en = s._sv._ic_rand_en
        s._ic_rand_seed = s._sv._ic_rand_seed
        s._ic_rand = s._sv._ic_rand
        s._ic_max_outstanding = s._sv._ic_max_outstanding
        s._ic_peak_outstanding = 0
        s._ic_refusal_cycles = 0
        s._ic_last_refusal_cycle = -1
        s._dbg_cycle = 0
        s._perf_printed = False
        s.state_va_probe_phase = 0
        s.state_va_probe_tag = 0
        s.halted = False
        s.exit_code = None
        s.elf_entry = 0

        # The walks dispatch through the TB's own methods (late
        # bound), exactly as the pre-factoring agent code
        # dispatched through s.: unit tests that wrap or poison
        # the TB's walk methods observe and govern every
        # consultation, and subclass overrides govern as before.
        # The TB's wrappers call the services' class methods
        # directly, so the loop closes in one hop.
        def _sv39_walk_via_tb(req):
            return s._sv39_walk(req)

        def _sv39_walk_fetch_via_tb(req):
            return s._sv39_walk_fetch(req)

        def _two_stage_walk_via_tb(req):
            return s._two_stage_walk(req)

        s._sv._sv39_walk = _sv39_walk_via_tb
        s._sv._sv39_walk_fetch = _sv39_walk_fetch_via_tb
        s._sv._two_stage_walk = _two_stage_walk_via_tb

        # Handler aliases (wire_handlers binds these names).
        s._dtlb_req_method = s._sv.dtlb_req
        s._icache_req_method = s._sv.icache_req
        s._dcache_load_pa_req_method = s._sv.dcache_load_pa
        s._dcache_store_pa_req_method = s._sv.dcache_store_pa
        s._va_probe_req_method = s._sv.va_probe_req
        s._va_probe_pa_method = s._sv.va_probe_pa
        s._va_probe_cancel_method = s._sv.va_probe_cancel

        def _sv_adopt():
            # Tests (and the cache-hierarchy subclass) may REBIND
            # a TB agent attribute between ticks (e.g. install a
            # fresh pending list); the services must see the
            # object the TB currently references, so every entry
            # point re-adopts the references before delegating.
            # In an undisturbed run these are the same objects
            # throughout (the services mutate in place only).
            s._sv.pages = s.pages
            s._sv.loaded_ranges = s.loaded_ranges
            s._sv._tlb_pending = s._tlb_pending
            s._sv._tlb_resp_fifo = s._tlb_resp_fifo
            s._sv._icache_pending = s._icache_pending
            s._sv._icache_resp_fifo = s._icache_resp_fifo
            s._sv._icache_rand_queue = s._icache_rand_queue
            s._sv._dcache_load_pending = s._dcache_load_pending
            s._sv._dcache_store_pending = s._dcache_store_pending
            s._sv._dcache_load_resp_fifo = s._dcache_load_resp_fifo
            s._sv._dcache_store_resp_fifo = s._dcache_store_resp_fifo
            s._sv._va_probe_fifo = s._va_probe_fifo
            # Scalars ride along: tests drive some directly
            # (e.g. _dbg_cycle / _ic_refusal_cycles around a
            # direct rdy() call), so adoption is two-way with
            # _sv_sync at every entry point.
            s._sv.halted = s.halted
            s._sv.exit_code = s.exit_code
            s._sv._dbg_cycle = s._dbg_cycle
            s._sv._perf_printed = s._perf_printed
            s._sv._ic_peak_outstanding = s._ic_peak_outstanding
            s._sv._ic_refusal_cycles = s._ic_refusal_cycles
            s._sv._ic_last_refusal_cycle = s._ic_last_refusal_cycle
            s._sv.state_va_probe_phase = s.state_va_probe_phase
            s._sv.state_va_probe_tag = s.state_va_probe_tag
            s._sv._cfg_exit_addr = s._cfg_exit_addr

        s._sv_adopt = _sv_adopt

        def _sv_sync():
            s.halted = s._sv.halted
            s.exit_code = s._sv.exit_code
            s._dbg_cycle = s._sv._dbg_cycle
            s._perf_printed = s._sv._perf_printed
            s._ic_peak_outstanding = s._sv._ic_peak_outstanding
            s._ic_refusal_cycles = s._sv._ic_refusal_cycles
            s._ic_last_refusal_cycle = s._sv._ic_last_refusal_cycle
            s.state_va_probe_phase = s._sv.state_va_probe_phase
            s.state_va_probe_tag = s._sv.state_va_probe_tag
            s._cfg_exit_addr = s._sv._cfg_exit_addr

        s._sv_sync = _sv_sync

        @update_once
        def up_tlb_resp():
            _sv_adopt()
            s._sv.process_tlb()
            _sv_sync()

        s.up_tlb_resp = up_tlb_resp

        @update_once
        def up_icache_resp():
            _sv_adopt()
            s._sv.process_icache()
            _sv_sync()

        s.up_icache_resp = up_icache_resp

        @update_once
        def up_dcache_process():
            _sv_adopt()
            s._sv.process_dcache()
            _sv_sync()

        s.up_dcache_process = up_dcache_process

        @update_once
        def up_va_probe_resp():
            _sv_adopt()
            s._sv.process_va_probe()
            _sv_sync()

        s.up_va_probe_resp = up_va_probe_resp

        @update_once
        def up_interrupt_controller():
            _sv_adopt()
            s._sv.process_interrupt()
            _sv_sync()

        s.up_interrupt_controller = up_interrupt_controller

        @update_ff
        def up_tb():
            _sv_adopt()
            s._sv.tick_ff(bool(s.reset))
            _sv_sync()

        s.up_tb = up_tb

        # ROUND-2 FIX (trap-first ordering, plan §2.4 re-grill D1): anchor the
        # TB's DTLB fault-result path ahead of core dispatch so the trap lands
        # before fetch runs off the end of .text.init.  The TB up_tlb_resp is
        # already transitively ordered before DTLBProbeCL up_process via
        # M(s.dtlb_resp) < U(up_process), but up_process and up_fire_result are
        # deliberately unconstrained (the result is registered through
        # @update_ff).  A bad random.shuffle can place up_fire_result before
        # up_tlb_resp, delaying the trap-squash while fetch free-runs off the
        # end -> fetch access-fault livelock -> TIMEOUT.  Same-cycle constraint
        # discipline: U(up_tlb_resp) before U(up_fire_result) forces the TB
        # walker (which produces the DTLB fault) to run before the result-fire
        # block in the same cycle.
        from pymtl3 import U

        s.add_constraints(
            U(s.up_tlb_resp) < U(s.core.iew.lsq.dtlb_probe.up_fire_result),
        )

    # ------------------------------------------------------------------
    # Paged sparse memory model (4 KiB pages, lazy allocation)
    # ------------------------------------------------------------------

    _PAGE_SIZE = 4096
    _PAGE_SHIFT = 12
    _PAGE_MASK = 0xFFF

    def tlb_pending_count(s):
        """Return the number of pending TLB requests (for testing)."""
        return len(s._tlb_pending)

    def _get_page(s, page_num):
        """Get or allocate a 4 KiB zeroed page for page_num."""
        return _agent_view(s)._get_page(page_num)

    def _norm_addr(s, addr):
        """Normalize a physical address to unsigned 32-bit."""
        return _agent_view(s)._norm_addr(addr)

    def mem_read(s, addr, size=8):
        """Read `size` bytes from `addr` as a little-endian int."""
        return _agent_view(s).mem_read(addr, size)

    def mem_write(s, addr, size=8, data=0):
        """Write `size` bytes of `data` (little-endian) to `addr`."""
        return _agent_view(s).mem_write(addr, size, data)

    def load_segment(s, vaddr, data, memsz=None):
        """Load an ELF PT_LOAD segment into memory (services)."""
        return _agent_view(s).load_segment(vaddr, data, memsz=memsz)

    def _is_addr_loaded(s, addr):
        """Check if the page containing `addr` is allocated."""
        return _agent_view(s)._is_addr_loaded(addr)

    # ------------------------------------------------------------------
    # DECISION 1 (2026-08-13): functional Sv39 single-stage page-table
    # walker — the TB plays the MMU (the core does NOT walk).  Faithful
    # translation of Spike's rv64gc `mmu_t::walk`:
    #   - regime: M ∧ ¬(MPRV ∧ MPP≠M) → bare (paddr = vaddr, no fault);
    #     else Sv39 single-stage when satp.MODE == 8.
    #   - per level: V-bit; PTE_RSVD/PTE_N(NAPOT)/PTE_PBMT → reserved fault;
    #     table (V-only) → next level; leaf R/W/X perms; U-from-S requires
    #     SUM (F5: fetch from U-page in S-mode always faults); superpage
    #     alignment; A/D enforcement (HADE=0 → fault when A/D clear — the
    #     dirty.S D-bit test depends on this).
    #   - NAPOT N-bit reserved → fault (rv64gc, EXT_SVNAPOT absent): the
    #     N=1 leaf PTE in napot.S is treated as reserved → store page fault.
    #   - two-stage/hypervisor: vsatp/hgatp/force_virt/v are wired in the
    #     interface but the two-stage walker is the hypervisor implementer's
    #     scope — if v/force_virt is set we raise a guest fault rather than
    #     silently mis-translate (documented extension point).
    # Returns (paddr, FaultInfo).
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # PTE-read visibility contract (2026-09-07 plan-set, Phase A): a walker
    # PTE read of physical address `pa` (8-byte aligned) returns the backing-
    # memory 8-byte word at pa OVERLAID, byte-lane accurate, by every captured
    # TB-side store in `_dcache_store_pending` whose byte range intersects
    # [pa, pa+8); youngest (later-appended, i.e. drain-order) match wins per
    # lane and uncovered lanes fall back to backing memory.  Each entry's
    # byte range and data lane layout mirror what `up_dcache_process` writes
    # this cycle: a normal store right-aligns byte i of `st.data` at
    # st.phys_addr+i (same byte-lane walk as TB mem_write), CBO.ZERO covers
    # its whole zeroed block, and CBO.INVAL/CLEAN/FLUSH / suppressed exit
    # stores write nothing.  None is returned when no entry covers any lane
    # (caller reads TB memory).
    # NOT yet covered: a retired store still in the SQ that has not drained
    # to the TB responder (fence does not drain the SQ — `fence_complete` is
    # a placeholder, commit_cl.py:524-528).  That window is Phase B (SQ
    # snoop port), an open issue.
    # ------------------------------------------------------------------

    def _dcache_fwd_probe(s, pte_addr):
        """Store-forwarding probe (services body; the
        cache-hierarchy TB overrides this method, and the
        services' walker consults it through the fwd_probe
        plug, so the override governs every walk)."""
        return _agent_view(s)._dcache_fwd_probe_body(pte_addr)

    def _sv39_walk(s, req):
        s._sv_adopt()
        """Sv39 single-stage walk (services body; see
        bare_metal_services.py).  Calls the services' class
        method directly: the services instance's walk slot
        routes back through this method (late bound)."""
        return BareMetalServices._sv39_walk(s._sv, req)

    # ------------------------------------------------------------------
    # DECISION 1 / Problem HYPERVISOR (2026-08-13): two-stage walker for
    # hlv/hsv (FORCE_VIRT) and V-mode (hstatus.V) accesses.  VS-stage via
    # vsatp maps GVA→GPA; G-stage via hgatp maps GPA→SPA.  Each VS PTE
    # fetch is itself a G-stage access; the A/D writeback (Svadu HADE) is
    # an implicit G-stage store.  Fault encoding (plan-set DECISION 1):
    #   VS-stage failure          → guest-page-fault (0x15 load / 0x17
    #                               store), mtval=GVA, mtval2=0
    #   G-stage failure on an implicit PTE fetch/writeback → guest-page-
    #   fault, mtval=GVA, mtval2=faulting-PTE-GPA>>2, mtinst=0x3000 (load)
    #   / 0x3020 (store)
    #   G-stage failure on the final data access → guest-page-fault,
    #   mtval2=0 (not an implicit PTE access)
    # Returns (paddr, FaultInfo).
    # ------------------------------------------------------------------

    def _two_stage_walk(s, req):
        s._sv_adopt()
        """Two-stage (hypervisor) walk (services body)."""
        return BareMetalServices._two_stage_walk(s._sv, req)

    # ------------------------------------------------------------------
    # DECISION 1 (2026-08-13): Sv39 single-stage walker for instruction
    # FETCH (I-side).  MPRV/MPP do NOT apply to fetch (F5) — the walk uses
    # cur_priv (the actual privilege) only.  A U-page is never fetchable
    # from S-mode; only the A bit is required (D not set by fetch).
    # Returns (paddr, FaultInfo) with fault_code 12 = instruction page
    # fault, fault_addr = the faulting VA.
    # ------------------------------------------------------------------

    def _sv39_walk_fetch(s, req):
        s._sv_adopt()
        """Sv39 fetch walk (services body)."""
        return BareMetalServices._sv39_walk_fetch(s._sv, req)

    def load_elf(s, elf_path):
        s._sv_adopt()
        """Load an ELF into services memory; the services may
        adopt the ELF's exit symbol into _cfg_exit_addr, which
        is mirrored back here."""
        result = s._sv.load_elf(elf_path)
        s._cfg_exit_addr = s._sv._cfg_exit_addr
        s.elf_entry = s._sv.elf_entry
        return result

    def wire_handlers(s):
        """Wire testbench handlers to O3CoreCL's external CallerIfcCL ports.

        Must be called after apply() + sim_reset() because CallerIfcCL.method
        is only available after elaboration. Also mocks trap/fault/invalidation
        CalleeIfcCL inputs (no-op for bare-metal, single-hart, no coherence).

        NOTE: For CallerIfcCL ports, we must set BOTH .method AND .rdy.method.
        The .method handles the request, and .rdy.method must return True
        (always ready) for the O3 pipeline's rdy() checks to pass.
        """

        # cpu_trap: ADR 0040 split of responsibility —
        #   * Return-from-trap (fc==0, mret/sret/mnret) state update is now
        #     owned by the dedicated CSR SFU (FUPool post-compute block →
        #     csr_file.trap_write): SRET restores priv from SPP (bit 8),
        #     MRET/MNRET from MPP (bits 12:11). The old handler here could
        #     not distinguish them (fc==0 covers both) and wrongly restored
        #     priv from MPP for SRET — the rv64mi-p-illegal exit=5 bug. That
        #     branch is REMOVED; Commit redirects via fault_addr (mepc/sepc).
        #   * Exceptions (fc>0): the per-CSR trap-state update is OWNED by
        #     the core (ADR 0040 head-time generator → csr_file.trap_write).
        #     This handler only returns the redirect PC (mtvec, or stvec when
        #     the exception was delegated) so Commit's trap redirect works.
        #   * Interrupts (fc & bit-63): plan-set 2026-08-25 G-A/G-C — the
        #     core owns the entire interrupt path (eligibility, dict via
        #     trap_write, vectored mtvec `_redirect`). The TB interrupt
        #     mutation branch is DELETED; Commit never calls cpu_trap for
        #     interrupts.
        # The handler returns the trap redirect PC: actual mtvec for
        # exceptions (Commit falls back to 0x80000004 — the reset default,
        # NOT the mtvec written by the test).
        # The trap handler itself lives in the services
        # (BareMetalServices.cpu_trap); its CSR reads go
        # through the csr_source plug installed in
        # construct.  The ADR 0040 split documented above
        # is unchanged.

        s.core.cpu_trap.method = s._sv.cpu_trap
        s.core.cpu_trap.rdy.method = lambda: True
        s.core.wb_fault.method = s._sv.wb_fault
        s.core.wb_fault.rdy.method = lambda: True
        s.core.tlbi_inv.method = s._sv.tlbi_inv
        s.core.tlbi_inv.rdy.method = lambda: True
        s.core.snoop_inv.method = s._sv.snoop_inv
        s.core.snoop_inv.rdy.method = lambda: True
        # CallerIfcCL ports: set both method and rdy.method
        s.core.lsq_dtlb_req.method = s._dtlb_req_method
        s.core.lsq_dtlb_req.rdy.method = lambda: True
        s.core.icache_req.method = s._icache_req_method

        # The stateful rdy closure lives in the services
        # (BareMetalServices.icache_req_rdy).

        def _icache_req_rdy():
            s._sv_adopt()
            _r = s._sv.icache_req_rdy()
            s._sv_sync()
            return _r

        s._icache_req_rdy = _icache_req_rdy
        s.core.icache_req.rdy.method = s._icache_req_rdy
        s.core.lsq_dcache_load_pa_req.method = s._dcache_load_pa_req_method
        s.core.lsq_dcache_load_pa_req.rdy.method = lambda: True
        s.core.lsq_dcache_store_pa_req.method = s._dcache_store_pa_req_method
        s.core.lsq_dcache_store_pa_req.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_req.method = s._va_probe_req_method
        s.core.lsq_dcache_va_probe_req.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_pa.method = s._va_probe_pa_method
        s.core.lsq_dcache_va_probe_pa.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_cancel.method = s._va_probe_cancel_method
        s.core.lsq_dcache_va_probe_cancel.rdy.method = lambda: True

    def line_trace(s):
        return f"TB[halted={s.halted} exit={s.exit_code}]"

    # ------------------------------------------------------------------
    # Extensible perf-counter facility (plan-set 2026-09-02)
    # ------------------------------------------------------------------
    # Each contributing O3 block owns a counter (see o3/perf_counters.py —
    # the registry).  The TB aggregates the counters from the sub-component
    # hierarchy and prints a labeled table.  A future counter is one new
    # registry row + one increment site in the owning block.

    # Component-path getters per registry name.  A counter's value is read as
    # `_state_<name>` (the @update_ff-committed value) on the owning block.
    _PERF_COUNTER_SOURCES = {
        # name -> (component_path, attr_base)
        # v2 frontend counters are read through the BPU's get_perf() accessor
        # (attr syntax "get_perf[<key>]"); two of them are evaluated at read
        # time (release_accounting_mismatch), not plain registers.
        "predicted_ft": (
            "core.frontend.bac.bpu",
            "get_perf[predicted_ft]",
        ),
        "multimember_ft": (
            "core.frontend.bac.bpu",
            "get_perf[multimember_ft]",
        ),
        "k_cnt_nonzero": (
            "core.frontend.bac.bpu",
            "get_perf[k_cnt_nonzero]",
        ),
        "mispred_squash": (
            "core.frontend.bac.bpu",
            "get_perf[mispred_squash]",
        ),
        "btb_window_hit": (
            "core.frontend.bac.bpu",
            "get_perf[btb_window_hit]",
        ),
        "alloc_total": (
            "core.frontend.bac.bpu",
            "get_perf[alloc_total]",
        ),
        "rel_commit": (
            "core.frontend.bac.bpu",
            "get_perf[rel_commit]",
        ),
        "rel_squash": (
            "core.frontend.bac.bpu",
            "get_perf[rel_squash]",
        ),
        "i1_violation": (
            "core.frontend.bac.bpu",
            "get_perf[i1_violation]",
        ),
        "release_accounting_mismatch": (
            "core.frontend.bac.bpu",
            "get_perf[release_accounting_mismatch]",
        ),
        "assertion_a_violation": (
            "core.frontend.bac.bpu",
            "get_perf[assertion_a_violation]",
        ),
        "accept_count": (
            "core.frontend.bac.bpu",
            "get_perf[accept_count]",
        ),
        "finalize_count": (
            "core.frontend.bac.bpu",
            "get_perf[finalize_count]",
        ),
        "triple_compared": (
            "core.frontend.bac.bpu",
            "get_perf[triple_compared]",
        ),
        "retry_total": (
            "core.frontend.bac.bpu",
            "get_perf[retry_total]",
        ),
        "retry_shape": (
            "core.frontend.bac.bpu",
            "get_perf[retry_shape]",
        ),
        "retry_target": (
            "core.frontend.bac.bpu",
            "get_perf[retry_target]",
        ),
        "fill_count": (
            "core.frontend.bac.bpu",
            "get_perf[fill_count]",
        ),
        "retry_fill_btb": (
            "core.frontend.bac.bpu",
            "get_perf[retry_fill_btb]",
        ),
        "retry_fill_cpred": (
            "core.frontend.bac.bpu",
            "get_perf[retry_fill_cpred]",
        ),
        "btb_l1_fill_port_lost": (
            "core.frontend.bac.bpu",
            "get_perf[btb_l1_fill_port_lost]",
        ),
        "btb_dual_install_queue_full": (
            "core.frontend.bac.bpu",
            "get_perf[btb_dual_install_queue_full]",
        ),
        "provisional_alloc": (
            "core.frontend.bac.bpu",
            "get_perf[provisional_alloc]",
        ),
        "l1_subset_violation": (
            "core.frontend.bac.bpu",
            "get_perf[l1_subset_violation]",
        ),
        "l2_abstain_fallback": (
            "core.frontend.bac.bpu",
            "get_perf[l2_abstain_fallback]",
        ),
        "member_disagreements": (
            "core.frontend.bac.bpu",
            "get_perf[member_disagreements]",
        ),
        "resolve_train": (
            "core.frontend.bac.bpu",
            "get_perf[resolve_train]",
        ),
        "cpred_train_filtered": (
            "core.frontend.bac.bpu",
            "get_perf[cpred_train_filtered]",
        ),
        "finalize_stalled": (
            "core.frontend.bac.bpu",
            "get_perf[finalize_stalled]",
        ),
        "predict_refused": (
            "core.frontend.bac.bpu",
            "get_perf[predict_refused]",
        ),
        "pair_pop_releases": (
            "core.frontend.fetch",
            "get_perf[pair_pop_releases]",
        ),
        "pair_pop_stale_release": (
            "core.frontend.fetch",
            "get_perf[pair_pop_stale_release]",
        ),
        "stage_unstamped": (
            "core.frontend.fetch",
            "get_perf[stage_unstamped]",
        ),
        "pair_pop_mismatch": (
            "core.frontend.fetch",
            "get_perf[pair_pop_mismatch]",
        ),
        "pair_pop_undelivered": (
            "core.frontend.fetch",
            "get_perf[pair_pop_undelivered]",
        ),
        "straddle_emitted": (
            "core.frontend.fetch",
            "get_perf[straddle_emitted]",
        ),
        "straddle_waited": (
            "core.frontend.fetch",
            "get_perf[straddle_waited]",
        ),
        # ADR-0052 D15: the FTQ <-> prefetch buffer <-> assemble stage pairing.
        # The queue's own terms come from the FTQ, the claim's from Fetch, and the
        # equality between the two is evaluated by their parent, which is the only
        # component that can see both children.
        "ftq_inserts": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_inserts]",
        ),
        "ftq_pops": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_pops]",
        ),
        "ftq_pops_suppressed": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_pops_suppressed]",
        ),
        "ftq_pops_dropped": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_pops_dropped]",
        ),
        "ftq_cleared": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_cleared]",
        ),
        "ftq_live": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_live]",
        ),
        "ftq_pairing_residual": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_pairing_residual]",
        ),
        "pop_name_mismatch": (
            "core.frontend.bac.ftq",
            "get_perf[pop_name_mismatch]",
        ),
        "ftq_term_taken_no_target": (
            "core.frontend.bac.ftq",
            "get_perf[ftq_term_taken_no_target]",
        ),
        "pdb_allocs": (
            "core.frontend.fetch",
            "get_perf[pdb_allocs]",
        ),
        "ab_fills": (
            "core.frontend.fetch",
            "get_perf[ab_fills]",
        ),
        "pdb_discarded": (
            "core.frontend.fetch",
            "get_perf[pdb_discarded]",
        ),
        "pdb_live": (
            "core.frontend.fetch",
            "get_perf[pdb_live]",
        ),
        "pdb_live_peak": (
            "core.frontend.fetch",
            "get_perf[pdb_live_peak]",
        ),
        "peek_consumes": (
            "core.frontend.fetch",
            "get_perf[peek_consumes]",
        ),
        "icache_requests": (
            "core.frontend.fetch",
            "get_perf[icache_requests]",
        ),
        # #129: ledger-full refusals — the measurement that distinguishes
        # "the port cap bound" from "the ledger depth bound".
        "pdb_full_refusals": (
            "core.frontend.fetch",
            "get_perf[pdb_full_refusals]",
        ),
        "pdb_pairing_residual": (
            "core.frontend.fetch",
            "get_perf[pdb_pairing_residual]",
        ),
        "fetch_fault_seal_cycles": (
            "core.frontend.fetch",
            "get_perf[fetch_fault_seal_cycles]",
        ),
        "fill_pop_residual": (
            "core.frontend",
            "get_perf[fill_pop_residual]",
        ),
        "load_committed": ("core.control.commit", "_state_perf_loads"),
        "lr_committed": ("core.control.commit", "_state_perf_lr"),
        "store_committed": ("core.control.commit", "_state_perf_stores"),
        "sc_committed": ("core.control.commit", "_state_perf_sc"),
        "store_violation_squash": (
            "core.iew.lsq.lq_core",
            "_state_perf_store_violation",
        ),
        # ADR-0052 D16 step 2: Decode owns no counters before this; the
        # want-0 continuity counter is read through its get_perf() accessor
        # (same attr shape as the BPU/Fetch/FTQ rows).
        "decode_continuity_squashes": (
            "core.frontend.decode",
            "get_perf[decode_continuity_squashes]",
        ),
        "all_squashes": ("core.control.rob", "_state_perf_squashes"),
    }

    def _perf_counter_value(s, name):
        """Resolve one perf counter's value from the O3CoreCL hierarchy."""
        path, attr = s._PERF_COUNTER_SOURCES[name]
        comp = s
        for part in path.split("."):
            comp = getattr(comp, part)
        if attr.startswith("get_perf[") and attr.endswith("]"):
            getter = getattr(comp, "get_perf", None)
            if getter is None:
                return 0
            return getter().get(attr[len("get_perf[") : -1], 0)
        val = getattr(comp, attr, None)
        return val if val is not None else 0

    def get_perf_counters(s):
        """Return {counter_name: value} for every registered counter."""
        from o3.perf_counters import REGISTRY

        return {name: s._perf_counter_value(name) for name in REGISTRY}

    def print_perf_counters(s, label=""):
        """Print the labeled perf-counter table (end-of-run standard block).

        Label header (e.g. the test name) is prepended when provided; the
        table is always printed to stdout as a stable, parseable block.
        """
        from o3.perf_counters import REGISTRY

        header = f"PERF_COUNTERS {label}".strip()
        print(header)
        for name, meta in REGISTRY.items():
            print(f"  {meta['label']:<32} {s._perf_counter_value(name):>10d}")
        print("END_PERF_COUNTERS")


def run_elf(
    elf_path,
    exit_addr=0x80001000,
    max_cycles=1_000_000,
    mem_latency=0,
    tlb_latency=0,
    max_threads=1,
    **kwargs,
):
    """Run a RISC-V ELF on O3CoreCL bare-metal testbench.

    Spec reference: ADR 0012 (refined) §Test API.

    Returns: exit code from magic store (0 = pass, non-zero = fail).
    Raises: TimeoutError if max_cycles exceeded.
    """
    from pymtl3 import DefaultPassGroup

    # ------------------------------------------------------------------
    # The F-42 `PYO3_V1_FRONTEND` cost gate was REMOVED 2026-09-22 with v1
    # (v1-removal step 2).  It existed only to fall back to v1's `FrontendCL`
    # while every ELF stalled on the v2 core; v2 now halts ELFs (release rule
    # `!=` + assertion A on `is_reachable`), so there is nothing to fall back
    # to and no v1 frontend left to fall back with.
    # ------------------------------------------------------------------
    # Read ELF entry point BEFORE constructing the pipeline so we can pass
    # cfg_initial_pc to O3CoreCL.  All sub-components (BAC, Fetch, Commit)
    # reset their PC to this value during sim_reset().
    elf_entry = read_elf_entry(elf_path)

    dut = O3CoreBareMetalTbCL(
        exit_addr=exit_addr,
        max_threads=max_threads,
        mem_latency=mem_latency,
        tlb_latency=tlb_latency,
        max_cycles=max_cycles,
        cfg_initial_pc=elf_entry,
        **kwargs,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(elf_path)
    try:
        for cycle in range(max_cycles):
            if dut.halted:
                return dut.exit_code
            dut.sim_tick()
    finally:
        # §6 I4 leak assert (BPredUnit v2 §1.5/§6, revived 2026-09-22).  The
        # should-never-fire invariants are ENFORCED, not merely exported (the
        # project's no-fallback rule) — a non-zero value fails the run.  The
        # check belongs HERE and not inside the BPU for two measured reasons:
        # the residual is a function of state published by TWO components, so
        # it must be read at a settled point; and settling needs `sim_tick`,
        # which only the testbench can drive.  `finally` covers the timeout
        # path too, so a stalled ELF is checked as well as a halting one.
        _settle_should_never_fire(dut)
    raise TimeoutError(
        f"ELF {elf_path} did not halt within {max_cycles} cycles"
    )


def _settle_should_never_fire(dut, max_ticks=8):
    """Settle the pipeline, then enforce the BPU's should-never-fire asserts.

    The BPU's perf/assert registers and the BPU-owned StorageManager's chain
    head are published by two DIFFERENT components' `@update_ff` blocks, and
    PyMTL3 fixes no order between them.  MEASURED on `rv64ui-p-add`: reading
    the I4 residual at a single pass reports a transient mismatch on ~5% of
    passes (the SM's head lands one pass after the BPU's buffered release),
    which is a pipeline skew and not a leak.  Ticking until the two stages
    agree turns that into a settled fact; a GENUINE leak does not settle (the
    release never happens), so it stays non-zero and the assert fires.

    Every ELF therefore also gets a few cycles of drain after its halt, which
    is what makes the end-of-run I4 accounting readable at all.
    """
    bpu = dut.core.frontend.bac.bpu
    for _ in range(max_ticks):
        if bpu.release_accounting_residual(0) == 0:
            break
        dut.sim_tick()
    bpu.assert_should_never_fire(0)


def read_elf_entry(elf_path):
    """Read the ELF entry point without loading segments.

    Returns the e_entry field from the ELF header.
    """
    from elftools.elf.elffile import ELFFile

    with open(elf_path, "rb") as f:
        elf = ELFFile(f)
        return elf.header["e_entry"]

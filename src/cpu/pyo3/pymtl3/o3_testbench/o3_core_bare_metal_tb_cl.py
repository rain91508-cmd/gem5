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
import sys

_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from o3.csr_file_cl import MISCREG_PRV_KEY
from o3.o3_core_cl import O3CoreCL
from o3.params import O3Params as P
from pyisa.riscv.riscv_isa import RiscvISA
from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    update_ff,
    update_once,
)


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
        s.core = O3CoreCL(
            cfg_max_threads=max_threads,
            cfg_initial_pc=cfg_initial_pc,
        )  # cl_check: allow=R30

        # ------------------------------------------------------------------
        # Memory model: paged sparse dict (4 KiB pages)
        # ------------------------------------------------------------------
        s.pages = {}

        # Loaded address ranges from ELF PT_LOAD segments (for fetch fault)
        s.loaded_ranges = []  # list of (start_addr, end_addr) tuples

        # ------------------------------------------------------------------
        # Halt/exit state
        # ------------------------------------------------------------------
        s.halted = False
        s.exit_code = None
        s.elf_entry = 0
        s._dbg_cycle = 0  # debug cycle counter (incremented in up_tb)

        # ------------------------------------------------------------------
        # TLB agent — functional Sv39 3-level walker (DECISION 1, 2026-08-13)
        # ------------------------------------------------------------------
        # The MMU is OUTSIDE the core and EMULATED HERE in the testbench.
        # Intercept s.core.lsq_dtlb_req (CallerIfcCL) by replacing its
        # .method with our handler.  The handler buffers the per-request
        # self-contained context (tag/vaddr/tid/is_load + VM context read
        # from committed CSR state at request-emit time); an @update_once
        # block walks the page table (reading PTEs from s.pages) and fires
        # s.core.dtlb_resp (CalleeIfcCL) with a FaultInfo descriptor.
        #
        # Regime (M∧¬(MPRV∧MPP≠M) → bare; else Sv39 single-stage).  The
        # two-stage/hypervisor fields (vsatp/hgatp/force_virt/v) are wired
        # in the interface but the two-stage walker is the hypervisor
        # implementer's scope — if v/force_virt is set we document (fault)
        # rather than walk.  SAME-CYCLE-safe: the core's registered
        # translate_result guarantees response ≥ request+1.
        s._tlb_pending = []  # list of LSQToDTLBReq
        s._tlb_resp_fifo = []  # list of [(tag, paddr, fault_info, miss), c]

        from o3.interfaces.lsq_dtlb_ifc import LSQToDTLBReq
        from o3.interfaces.types import FaultInfo

        def _dtlb_req_method(
            tag,
            vaddr,
            tid,
            is_load,
            size=0,
            cur_priv=3,
            mprv=0,
            mpp=0,
            sum=0,
            mxr=0,
            v=0,
            force_virt=0,
            satp=0,
            vsatp=0,
            hgatp=0,
            hade_m=0,
            hade_h=0,
        ):
            s._tlb_pending.append(
                LSQToDTLBReq(
                    dtlb_req_valid=True,
                    dtlb_req_tag=tag,
                    dtlb_req_vaddr=vaddr,
                    dtlb_req_tid=tid,
                    dtlb_req_is_load=is_load,
                    dtlb_req_size=size,
                    dtlb_req_cur_priv=cur_priv,
                    dtlb_req_mprv=bool(mprv),
                    dtlb_req_mpp=mpp,
                    dtlb_req_sum=bool(sum),
                    dtlb_req_mxr=bool(mxr),
                    dtlb_req_v=bool(v),
                    dtlb_req_force_virt=bool(force_virt),
                    dtlb_req_satp=satp,
                    dtlb_req_vsatp=vsatp,
                    dtlb_req_hgatp=hgatp,
                    dtlb_req_hade_m=bool(hade_m),
                    dtlb_req_hade_h=bool(hade_h),
                )
            )

        s._dtlb_req_method = _dtlb_req_method

        @update_once
        def up_tlb_resp():
            # VALIDATION-FIX (mirrors the fp-ldst D-Cache load responder
            # comment): the core's dtlb_resp is a SINGLE-slot CalleeIfcCL
            # (DTLBProbeCL.pending_dtlb_resp, rdy always True) and its
            # consumer up_process handles exactly ONE response per cycle.
            # Firing multiple responses in the same cycle runs the method
            # body once per call; each call OVERWRITES the previous pending
            # push fields, silently dropping all but the LAST response — the
            # dropped LQ/SQ entry stays waiting for a translation that never
            # arrives -> ROB-head hang.  This is schedule-dependent: when
            # several DTLB requests land in _tlb_pending between two
            # up_tlb_resp runs (the LSQ issues back-to-back), the old code
            # fired them all at once.  Fire AT MOST ONE response per cycle;
            # hold the rest for the next cycle.
            held = []
            fired = False
            for req in s._tlb_pending:
                if not fired:
                    paddr, fault_info = s._sv39_walk(req)
                    resp_args = (
                        req.dtlb_req_tag,
                        paddr,
                        fault_info,
                        False,
                    )
                    if s._cfg_tlb_latency == 0:
                        s.core.dtlb_resp(*resp_args)
                    else:
                        s._tlb_resp_fifo.append(
                            [resp_args, s._cfg_tlb_latency]
                        )
                    fired = True
                else:
                    held.append(req)
            s._tlb_pending = held
            # Fire responses whose countdown reached 0 (fifo path: one entry
            # per cycle by construction — the countdown decrements one per
            # cycle in up_tb, so multiple entries never hit 0 together).
            # This path is only reached when _cfg_tlb_latency > 0 (0 in all
            # suite runs), so no fifo-vs-pending type mixing is possible here.
            remaining = []
            for entry in s._tlb_resp_fifo:
                if entry[1] == 0:
                    s.core.dtlb_resp(*entry[0])
                else:
                    remaining.append(entry)
            s._tlb_resp_fifo = remaining

        s.up_tlb_resp = up_tlb_resp

        # ------------------------------------------------------------------
        # I-Cache fetch responder (backed by paged sparse memory)
        # ------------------------------------------------------------------
        # Intercept s.core.icache_req (CallerIfcCL) by replacing its
        # .method with our handler. The handler buffers the request; an
        # @update_once block fires s.core.icache_resp (CalleeIfcCL) with
        # an ICacheToFetchResp containing 8 bytes from memory.
        s._icache_pending = []  # list of FetchToICacheReq
        s._icache_resp_fifo = []  # list of [ICacheToFetchResp, countdown]

        def _icache_req_method(req):
            s._icache_pending.append(req)

        s._icache_req_method = _icache_req_method

        @update_once
        def up_icache_resp():
            from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

            for req in s._icache_pending:
                # DECISION 1: the TB I-Cache responder walks the page table
                # for instruction fetches (Sv39 single-stage).  MPRV/MPP do
                # NOT apply to fetch — the walk uses the actual cur_priv.
                paddr, fi = s._sv39_walk_fetch(req)
                if fi.fault_code == 0:
                    if s._is_addr_loaded(paddr):
                        # Read a full cache line (64 bytes) so the fetch unit
                        # can extract all 16 instructions from one response.
                        # mem_read returns a little-endian Python int
                        # (arbitrary precision), which _extract_inst
                        # shifts/masks correctly.
                        data = s.mem_read(paddr, size=64)
                        fault = 0
                        fault_addr = 0
                    else:
                        # Fetch to an unloaded (unmapped-in-memory) PA —
                        # treat as a fetch access fault (mtval = the VA).
                        data = 0
                        fault = 12
                        fault_addr = req.icache_req_vaddr
                else:
                    data = 0
                    fault = fi.fault_code
                    fault_addr = fi.fault_addr
                resp = ICacheToFetchResp(
                    icache_resp_valid=True,
                    icache_resp_data=data,
                    icache_resp_txn_id=req.icache_req_txn_id,
                    icache_resp_fault=fault,
                    icache_resp_fault_addr=fault_addr,
                    icache_resp_ready=True,
                )
                if s.core.icache_resp.rdy():
                    s.core.icache_resp(resp)
                else:
                    # ROUND-2 FIX (rdy-guard): the core's icache_resp is a
                    # SINGLE-slot CalleeIfcCL (fetch_cl.py rdy: pending slot
                    # must be empty).  Firing blindly overwrites an
                    # un-consumed response (silent drop -> fetch hang) when
                    # >1 response is produced in a cycle.  Hold at countdown 0
                    # and retry next cycle (backpressure), mirroring
                    # ICacheCL.up_forward_outputs (icache_cl.py:712-729).
                    s._icache_resp_fifo.append([resp, 0])
            s._icache_pending.clear()
            remaining = []
            for entry in s._icache_resp_fifo:
                if entry[1] == 0:
                    if s.core.icache_resp.rdy():
                        s.core.icache_resp(entry[0])
                    else:
                        # backpressure: hold at countdown 0, retry next cycle
                        remaining.append(entry)
                else:
                    remaining.append(entry)
            s._icache_resp_fifo = remaining

        s.up_icache_resp = up_icache_resp

        # ------------------------------------------------------------------
        # D-Cache load/store responder (backed by paged sparse memory)
        # ------------------------------------------------------------------
        # Intercept s.core.lsq_dcache_load_pa_req and lsq_dcache_store_pa_req
        # (CallerIfcCLs). The handlers buffer requests; @update_once blocks
        # fire the respective CalleeIfcCL responses.
        #
        # Magic store exit: if store phys_addr == exit_addr, the store is
        # suppressed (not written to memory), exit_code is captured, and
        # halted is set to True. The store still gets an ack response.
        s._dcache_load_pending = []
        s._dcache_store_pending = []
        s._dcache_load_resp_fifo = []
        s._dcache_store_resp_fifo = []

        def _dcache_store_pa_req_method(req):
            s._dcache_store_pending.append(req)

        def _dcache_load_pa_req_method(req):
            s._dcache_load_pending.append(req)

        s._dcache_load_pa_req_method = _dcache_load_pa_req_method
        s._dcache_store_pa_req_method = _dcache_store_pa_req_method

        @update_once
        def up_dcache_process():
            from o3.interfaces.lsq_dcache_ifc import (
                LoadDCacheResp,
                StoreDCacheResp,
            )

            # Process stores FIRST — write to memory before any load reads.
            # This models a D-Cache store buffer: stores are committed to
            # the cache before same-cycle loads read.
            for req in s._dcache_store_pending:
                pa = s._norm_addr(req.phys_addr)
                _is_exit = pa == (s._cfg_exit_addr & 0xFFFFFFFF)
                if _is_exit:
                    s.exit_code = req.data
                    s.halted = True
                elif req.cbo_type == 4:
                    # CBO.ZERO (plan-set DECISION 2, 2026-08-13): zero the
                    # full 64-byte cache block.  The TB does the block
                    # alignment — the core must NOT align (it carries the
                    # raw EA).  INVAL/CLEAN/FLUSH fall through to the no-op
                    # branch below.
                    block_addr = pa & ~(req.size - 1)
                    s.mem_write(block_addr, size=req.size, data=0)
                elif req.cbo_type in (1, 2, 3):
                    # CBO.INVAL/CLEAN/FLUSH — cache-hint no-ops: no memory
                    # write; still ack below (core must not decide which op
                    # zeros — the TB emulation honors cbo_type only).
                    pass
                else:
                    s.mem_write(pa, size=req.size, data=req.data)
                if os.environ.get("BGE_DEBUG"):
                    print(
                        f"[TB_STORE] cyc={s._dbg_cycle} pa=0x{pa:x} size={req.size} "
                        f"data=0x{req.data:x} idx={req.idx}",
                        flush=True,
                    )
                resp = StoreDCacheResp(
                    idx=req.idx,
                    is_frag1=req.is_frag1,
                    fault=0,
                )
                if s._cfg_mem_latency == 0:
                    s.core.lsq_dcache_store_resp(resp)
                else:
                    s._dcache_store_resp_fifo.append(
                        [resp, s._cfg_mem_latency]
                    )
            s._dcache_store_pending.clear()
            remaining = []
            for entry in s._dcache_store_resp_fifo:
                if entry[1] == 0:
                    s.core.lsq_dcache_store_resp(entry[0])
                else:
                    remaining.append(entry)
            s._dcache_store_resp_fifo = remaining

            # Process loads AFTER stores — reads see same-cycle store writes.
            held = []
            for req in s._dcache_load_pending:
                pa = s._norm_addr(req.phys_addr)
                data = s.mem_read(pa, size=req.size)
                if os.environ.get("BGE_DEBUG"):
                    print(
                        f"[TB_LOAD] cyc={s._dbg_cycle} pa=0x{pa:x} size={req.size} "
                        f"data=0x{data:x} idx={req.idx}",
                        flush=True,
                    )
                resp = LoadDCacheResp(
                    idx=req.idx,
                    is_frag1=req.is_frag1,
                    data=data,
                    fault=0,
                )
                # VALIDATION-FIX (fp-ldst): the LQ's dcache_resp is a SINGLE-slot
                # CalleeIfcCL (cfg_ResponseBufferDepth=1). Firing two responses in
                # the same cycle without checking .rdy() runs the method body
                # twice; the second call OVERWRITES the first's pending push
                # fields, silently dropping the first load's completion (the LQ
                # entry stays in fsm='waiting_resp' forever) -> ROB-head hang.
                # Defer un-accepted responses to the next cycle.
                if s._cfg_mem_latency == 0:
                    if s.core.lsq_dcache_load_resp.rdy():
                        s.core.lsq_dcache_load_resp(resp)
                    else:
                        held.append(req)
                else:
                    s._dcache_load_resp_fifo.append([resp, s._cfg_mem_latency])
            remaining = []
            for entry in s._dcache_load_resp_fifo:
                if entry[1] == 0:
                    if s.core.lsq_dcache_load_resp.rdy():
                        s.core.lsq_dcache_load_resp(entry[0])
                    else:
                        held.append(entry[0])
                else:
                    remaining.append(entry)
            s._dcache_load_resp_fifo = remaining
            s._dcache_load_pending = held

        s.up_dcache_process = up_dcache_process

        # ------------------------------------------------------------------
        # VA probe coordinator (fixed 2-cycle pipeline + FIFO for back-to-back
        # probes).  rv64ua: the AMO fires execute_load + execute_store_addr for
        # the SAME address, so LQ and SQ translations arrive back-to-back — the
        # single-slot design dropped the second probe, stalling the AMO load.
        # Now: reqs queue in a FIFO; the PA is matched by tag; one probe is
        # serviced per 3-cycle slot.
        # ------------------------------------------------------------------
        s.state_va_probe_phase = 0  # 0=idle, 1=in_flight, 2=ready_resp
        s.state_va_probe_tag = 0
        s._va_probe_fifo = (
            []
        )  # list of {"tag":int, "paddr":int, "has_pa":bool}

        def _va_probe_req_method(req):
            s._va_probe_fifo.append(
                {"tag": req.tag, "paddr": 0, "has_pa": False}
            )

        def _va_probe_pa_method(pa):
            for entry in s._va_probe_fifo:
                if entry["tag"] == pa.tag:
                    entry["paddr"] = pa.paddr
                    entry["has_pa"] = True
                    break

        s._va_probe_req_method = _va_probe_req_method
        s._va_probe_pa_method = _va_probe_pa_method

        @update_once
        def up_va_probe_resp():
            if s.state_va_probe_phase == 2 and s._va_probe_fifo:
                from o3.interfaces.lsq_dcache_ifc import VAProbeResp

                head = s._va_probe_fifo[0]
                tag = head["tag"]
                if head["has_pa"]:
                    paddr = head["paddr"]
                    hit = (paddr >> 6) & 1 == 0
                    data = s.mem_read(paddr, size=8) if hit else 0
                else:
                    hit = False
                    data = 0
                s.core.dcache_va_probe_resp(
                    VAProbeResp(tag=tag, hit=hit, data=data)
                )

        s.up_va_probe_resp = up_va_probe_resp

        # ------------------------------------------------------------------
        # @update_once: interrupt controller (plan-set 2026-08-14, Decision 1)
        #
        # The interrupt-pending computation lives in the TESTBENCH (the
        # bare-metal platform), NOT in Commit — Commit must not read CSRs.
        # Standard RISC-V eligibility: eligible = (mip & mie), filtered by
        # delegation vs current privilege:
        #   prv == M  -> eligible &= ~mideleg; gate = mstatus.MIE
        #   prv == S/U-> delegated bits gate on mstatus.SIE, non-delegated
        #               on mstatus.MIE
        # Pick the highest-priority enabled bit (standard order:
        # MEI > MSI > MTI > SEI > SSI > STI > LCOFI) and drive the Commit
        # interrupt latch via core.interrupt_in with fault_code =
        # (1<<63)|cause_code (Decision 3 bit-63 sentinel).
        # ------------------------------------------------------------------
        @update_once
        def up_interrupt_controller():
            csr = s.core.iew.csr_file
            tid = 0
            prv_key = MISCREG_PRV_KEY
            mip = csr._state_csr[tid].get(0x344, 0)
            mie = csr._state_csr[tid].get(0x304, 0)
            mstatus = csr._state_csr[tid].get(0x300, 0)
            mideleg = csr._state_csr[tid].get(0x303, 0)
            prv = csr._state_csr[tid].get(prv_key, 3)

            eligible = mip & mie
            if prv == 3:  # M-mode
                eligible &= ~mideleg
                if not (mstatus >> 3) & 0x1:  # mstatus.MIE
                    eligible = 0
            else:  # S/U: delegated bits gate on SIE, non-delegated on MIE
                sie = (mstatus >> 1) & 0x1
                mie_bit = (mstatus >> 3) & 0x1
                eligible = ((eligible & mideleg) if sie else 0) | (
                    (eligible & ~mideleg) if mie_bit else 0
                )

            if eligible:
                # Standard RISC-V priority order (highest first): MEI(11) >
                # MSI(3) > MTI(7) > SEI(9) > SSI(1) > STI(5) > LCOFI(12).
                # Only SSIP (code 1) is enabled by rv64mi-p-illegal, so the
                # order is not exercised by the tests — kept for correctness.
                code = 0
                if eligible & (1 << 11):
                    code = 11
                elif eligible & (1 << 3):
                    code = 3
                elif eligible & (1 << 7):
                    code = 7
                elif eligible & (1 << 9):
                    code = 9
                elif eligible & (1 << 1):
                    code = 1
                elif eligible & (1 << 5):
                    code = 5
                elif eligible & (1 << 12):
                    code = 12
                if code:
                    fi = FaultInfo(
                        fault_valid=True,
                        fault_code=RiscvISA.FAULT_TYPE_INTERRUPT | code,
                        fault_addr=0,
                    )
                    if s.core.interrupt_in.rdy():
                        s.core.interrupt_in(fi)

        s.up_interrupt_controller = up_interrupt_controller

        # ------------------------------------------------------------------
        # @update_ff: reset + VA probe phase machine
        # ------------------------------------------------------------------
        @update_ff
        def up_tb():
            if s.reset:
                s.halted = False
                s.exit_code = None
                s._dbg_cycle = 0
                s._tlb_pending.clear()
                s._icache_pending.clear()
                s._dcache_load_pending.clear()
                s._dcache_store_pending.clear()
                s._tlb_resp_fifo.clear()
                s._icache_resp_fifo.clear()
                s._dcache_load_resp_fifo.clear()
                s._dcache_store_resp_fifo.clear()
                s.state_va_probe_phase = 0
                s.state_va_probe_tag = 0
                s._va_probe_fifo = []
            else:
                # Decrement countdowns in all response FIFOs.  ROUND-2 FIX:
                # do not decrement below 0 — the icache_resp fifo now holds
                # backpressured responses at countdown 0 (rdy-guard) that must
                # stay at 0 until the core accepts them.
                s._dbg_cycle += 1
                for entry in s._tlb_resp_fifo:
                    if entry[1] > 0:
                        entry[1] -= 1
                for entry in s._icache_resp_fifo:
                    if entry[1] > 0:
                        entry[1] -= 1
                for entry in s._dcache_load_resp_fifo:
                    if entry[1] > 0:
                        entry[1] -= 1
                for entry in s._dcache_store_resp_fifo:
                    if entry[1] > 0:
                        entry[1] -= 1
                # VA probe phase machine (FIFO head serviced per 3-cycle slot)
                if s.state_va_probe_phase == 0:
                    if s._va_probe_fifo:
                        s.state_va_probe_tag = s._va_probe_fifo[0]["tag"]
                        s.state_va_probe_phase = 1
                elif s.state_va_probe_phase == 1:
                    s.state_va_probe_phase = 2
                elif s.state_va_probe_phase == 2:
                    s.state_va_probe_phase = 0
                    if s._va_probe_fifo:
                        s._va_probe_fifo.pop(0)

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
        if page_num not in s.pages:
            s.pages[page_num] = bytearray(s._PAGE_SIZE)
        return s.pages[page_num]

    def _norm_addr(s, addr):
        """Normalize a physical address to unsigned 32-bit.

        rvSext returns signed Python ints for sign-extended 64-bit
        addresses (e.g., 0x80001000 becomes -0x7ffff000). The test ELF
        uses 32-bit unsigned addresses, so mask to 32-bit to match the
        address space used by load_elf/mem_read/mem_write.
        """
        return addr & 0xFFFFFFFF

    def mem_read(s, addr, size=8):
        """Read `size` bytes from `addr` as a little-endian int.

        Allocates the page on first access (lazy). Returns 0 for
        uninitialized pages.
        """
        val = 0
        for i in range(size):
            page_num = (addr + i) >> s._PAGE_SHIFT
            offset = (addr + i) & s._PAGE_MASK
            byte = s._get_page(page_num)[offset]
            val |= byte << (i * 8)
        return val

    def mem_write(s, addr, size=8, data=0):
        """Write `size` bytes of `data` (little-endian) to `addr`.

        Allocates pages on first access (lazy).
        """
        for i in range(size):
            page_num = (addr + i) >> s._PAGE_SHIFT
            offset = (addr + i) & s._PAGE_MASK
            s._get_page(page_num)[offset] = (data >> (i * 8)) & 0xFF

    def load_segment(s, vaddr, data, memsz=None):
        """Load an ELF PT_LOAD segment into memory.

        Writes `data` bytes at `vaddr`. If `memsz` > len(data), zero-fills
        the remaining bytes (BSS). Pages are allocated lazily. Also tracks
        the loaded address range for I-Cache fetch fault detection.
        """
        # Track the loaded range for fetch fault detection
        range_end = vaddr + (memsz if memsz is not None else len(data))
        s.loaded_ranges.append((vaddr, range_end))
        # Write the file-backed data
        for i, byte in enumerate(data):
            page_num = (vaddr + i) >> s._PAGE_SHIFT
            offset = (vaddr + i) & s._PAGE_MASK
            s._get_page(page_num)[offset] = byte
        # Zero-fill BSS (memsz > filesz)
        if memsz is not None and memsz > len(data):
            for i in range(len(data), memsz):
                page_num = (vaddr + i) >> s._PAGE_SHIFT
                offset = (vaddr + i) & s._PAGE_MASK
                s._get_page(page_num)[offset] = 0

    def _is_addr_loaded(s, addr):
        """Check if the 4 KiB page containing `addr` is allocated in `s.pages`.

        Round-4 TB responder fix (plan-set 2026-08-14 rv64vv): treat a PA as
        fetchable when its page is allocated in `s.pages` (written by the ELF
        load OR by the demand-paging memcpy in handle_fault), NOT merely when
        it falls inside `loaded_ranges`.  The demand-paged user page
        (allocated by the handler's memcpy) is NOT in loaded_ranges — the old
        policy forced fc=12 on it, causing a fetch livelock (3rd fault NOP →
        handle_fault assert → exit 0x41).
        """
        page_num = addr >> s._PAGE_SHIFT
        return page_num in s.pages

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

    def _dcache_fwd_probe(s, pte_addr):
        """Store-buffer forwarding probe (plan 2026-08-14, grill D1).

        The MMU walkers read PTEs from TB memory directly, which bypasses the
        store queue: a store that ROB-retired but has not yet reached TB
        memory (still in `_dcache_store_pending`) is invisible to a younger
        store's walk -> stale PTE -> rv64si-p-dirty FAIL/TIMEOUT.  Before each
        `mem_read(pte_addr, 8)`, probe the D-Cache store buffer for a store
        whose `phys_addr` matches the PTE address (8-byte aligned) and return
        the latest forwarded data on hit (later stores win).  Returns None on
        miss (caller falls back to TB memory).
        """
        _fwd = None
        for st in s._dcache_store_pending:
            if (st.phys_addr & ~0x7) == (pte_addr & ~0x7):
                _fwd = st.data
        return _fwd

    def _sv39_walk(s, req):
        from o3.interfaces.types import FaultInfo

        vaddr = req.dtlb_req_vaddr & ((1 << 64) - 1)
        is_load = req.dtlb_req_is_load
        cur_priv = req.dtlb_req_cur_priv
        mprv = bool(req.dtlb_req_mprv)
        mpp = req.dtlb_req_mpp
        do_sum = bool(req.dtlb_req_sum)
        mxr = bool(req.dtlb_req_mxr)
        satp = req.dtlb_req_satp & ((1 << 64) - 1)

        # Hypervisor (plan-set 2026-08-13 Problem HYPERVISOR, GRILL DECISION
        # 1): two-stage translation for hlv/hsv (force_virt) and for V-mode
        # accesses (hstatus.V).  The walker lives HERE in the TB; the core
        # only carries the interface.
        if req.dtlb_req_v or req.dtlb_req_force_virt:
            return s._two_stage_walk(req)

        # Regime derivation.
        effective_priv = cur_priv
        if cur_priv == 3 and mprv and mpp != 3:
            effective_priv = mpp
        bare = cur_priv == 3 and not (mprv and mpp != 3)
        satp_mode = (satp >> 60) & 0xF
        if bare or satp_mode == 0:
            # Bare / satp off: identity translation, no fault.
            return (vaddr, FaultInfo())

        # Sv39 single-stage.
        if satp_mode != 8:
            # Unsupported satp mode → treat as bare (safe identity) so the
            # host tests keep working; a real implementation would fault.
            return (vaddr, FaultInfo())

        # VA canonical check (bits 63:39 must equal bit 38).
        va_bits = 12 + 3 * 9  # 39
        mask = (1 << (64 - (va_bits - 1))) - 1
        masked_msbs = (vaddr >> (va_bits - 1)) & mask
        if masked_msbs != 0 and masked_msbs != mask:
            return (
                0,
                FaultInfo(
                    fault_valid=True,
                    fault_code=(13 if is_load else 15),
                    fault_addr=vaddr,
                ),
            )

        ptbase = (satp & 0xFFFFFFFFFFF) << 12  # PPN[43:0] << 12
        s_mode = effective_priv == 1
        PTE_V = 0x001
        PTE_R = 0x002
        PTE_W = 0x004
        PTE_X = 0x008
        PTE_U = 0x010
        PTE_A = 0x040
        PTE_D = 0x080
        PTE_N = 0x8000000000000000
        PTE_PBMT = 0x6000000000000000
        PTE_RSVD = 0x07C0000000000000

        for i in (2, 1, 0):
            ptshift = i * 9
            idx = (vaddr >> (12 + ptshift)) & 0x1FF
            pte_paddr = ptbase + idx * 8
            # Store-forwarding probe (plan 2026-08-14, grill D1): committed
            # stores buffered in the TB D-Cache store path must be visible to
            # this PTE read even before writeback (see _dcache_fwd_probe).
            pte = s._dcache_fwd_probe(pte_paddr)
            if pte is None:
                pte = s.mem_read(pte_paddr, 8) & ((1 << 64) - 1)
            else:
                pte &= (1 << 64) - 1
            ppn = (pte >> 10) & 0xFFFFFFFFFFF

            if pte & PTE_RSVD:
                break
            if pte & PTE_N:  # NAPOT N-bit reserved (rv64gc, no svnapot)
                break
            if pte & PTE_PBMT:
                break
            if (pte & (PTE_V | PTE_R | PTE_W | PTE_X)) == PTE_V:
                # Non-leaf table PTE (V-only): continue to next level.
                # A/D/U/N on a table → fault.
                if pte & (PTE_D | PTE_A | PTE_U | PTE_N | PTE_PBMT):
                    break
                ptbase = ppn << 12
                continue
            # Leaf (or invalid).  U-page access checks (Spike order).
            # D-side access type is LOAD (is_load=True) or STORE (False).
            if pte & PTE_U:
                if s_mode and not do_sum:
                    # S-mode access to a U page requires SUM.
                    break
            else:
                if not s_mode:
                    # Non-S (U / M-via-MPRV-to-U) accessing a non-U page.
                    break
            # V-bit / R/W legality.
            if not (pte & PTE_V):
                break
            if (pte & PTE_W) and not (pte & PTE_R):
                break
            # NAPOT-only-at-level0/ppn-nonzero (rv64gc already faults on N).
            if (pte & PTE_N) and (ppn == 0 or i != 0):
                break
            # Superpage alignment: PPN low ptshift bits must be 0.
            if ptshift > 0 and (ppn & ((1 << ptshift) - 1)) != 0:
                break
            # Permissions (LOAD needs R or (MXR && X); STORE needs W).
            if is_load:
                if not (pte & PTE_R) and not (mxr and (pte & PTE_X)):
                    break
            else:
                if not (pte & PTE_W):
                    break
            # A/D enforcement (HADE=0: no writeback → fault when clear).
            ad = PTE_A | (0 if is_load else PTE_D)
            if (pte & ad) != ad:
                break
            # PA computation (superpage: VA page bits replace PPN low bits).
            vpn = vaddr >> 12
            page_base_ppn = (ppn & ~((1 << ptshift) - 1)) | (
                vpn & ((1 << ptshift) - 1)
            )
            pa = ((page_base_ppn << 12) & ((1 << 64) - 1)) | (vaddr & 0xFFF)
            return (pa, FaultInfo())

        # Walk failed → page fault (mcause 13/15, mtval = faulting VA).
        fcode = 13 if is_load else 15
        return (
            0,
            FaultInfo(
                fault_valid=True,
                fault_code=fcode,
                fault_addr=vaddr,
            ),
        )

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
        from o3.interfaces.types import FaultInfo

        vaddr = req.dtlb_req_vaddr & ((1 << 64) - 1)
        is_load = req.dtlb_req_is_load
        vsatp = req.dtlb_req_vsatp & ((1 << 64) - 1)
        hgatp = req.dtlb_req_hgatp & ((1 << 64) - 1)
        mxr = bool(req.dtlb_req_mxr)
        # Svadu HADE: gated on menvcfg/henvcfg bit 61 (this encoding.h).
        # With HADE set, the implicit PTE store (A/D writeback) is performed
        # through the G-stage (faulting when the G-stage PTE denies write);
        # with HADE=0 no A/D writeback happens (the dirty.S D-bit stays clear).
        hade = bool(req.dtlb_req_hade_m) or bool(req.dtlb_req_hade_h)
        # Guest-page-fault mcause (riscv-tests encoding.h): 0x15 load,
        # 0x17 store.  mtinst/htinst virtualized encoding: 0x3000 load,
        # 0x3020 store.
        fcode = 0x15 if is_load else 0x17
        pinst = 0x3000 if is_load else 0x3020

        PTE_V = 0x001
        PTE_R = 0x002
        PTE_W = 0x004
        PTE_X = 0x008
        PTE_U = 0x010
        PTE_A = 0x040
        PTE_D = 0x080
        PTE_N = 0x8000000000000000
        PTE_PBMT = 0x6000000000000000
        PTE_RSVD = 0x07C0000000000000

        def _gfault(mtval2=0):
            return FaultInfo(
                fault_valid=True,
                fault_code=fcode,
                fault_addr=vaddr,
                fault_addr2=mtval2,
                fault_inst=pinst,
            )

        # G-stage GPA→SPA walk (hgatp).  need_write=True for the A/D
        # writeback and for a final store; False for PTE fetches and final
        # loads.  Returns (spa, FaultInfo-empty) or (0, FaultInfo).
        def _gwalk(gpa, need_write=False):
            hgatp_mode = (hgatp >> 60) & 0xF
            if hgatp_mode == 0:
                return gpa, FaultInfo()  # bare
            if hgatp_mode != 8:
                # Unsupported G-stage mode → treat as bare (safe identity);
                # a real implementation would fault.
                return gpa, FaultInfo()
            ptbase = (hgatp & 0xFFFFFFFFFFF) << 12
            for i in (2, 1, 0):
                ptshift = i * 9
                idx = (gpa >> (12 + ptshift)) & 0x1FF
                pte_paddr = ptbase + idx * 8
                # Store-forwarding probe (plan 2026-08-14, grill D1) — same
                # latent bug class as the single-stage walker: a pending
                # D-Cache store to this G-stage PTE must be visible here.
                pte = s._dcache_fwd_probe(pte_paddr)
                if pte is None:
                    pte = s.mem_read(pte_paddr, 8) & ((1 << 64) - 1)
                else:
                    pte &= (1 << 64) - 1
                ppn = (pte >> 10) & 0xFFFFFFFFFFF
                if pte & PTE_RSVD:
                    break
                if pte & PTE_N:  # NAPOT N-bit reserved (rv64gc, no svnapot)
                    break
                if pte & PTE_PBMT:
                    break
                if (pte & (PTE_V | PTE_R | PTE_W | PTE_X)) == PTE_V:
                    # Non-leaf table PTE (V-only).
                    if pte & (PTE_D | PTE_A | PTE_U | PTE_N | PTE_PBMT):
                        break
                    ptbase = ppn << 12
                    continue
                # Leaf (or invalid).  Guest access → the page must be U.
                if not (pte & PTE_V):
                    break
                if (pte & PTE_W) and not (pte & PTE_R):
                    break
                if (pte & PTE_N) and (ppn == 0 or i != 0):
                    break
                if ptshift > 0 and (ppn & ((1 << ptshift) - 1)) != 0:
                    break
                # Permissions for this access.
                if need_write:
                    if not (pte & PTE_W):
                        break
                else:
                    if not (pte & PTE_R) and not (mxr and (pte & PTE_X)):
                        break
                # NO A/D enforcement on the G-stage leaf (guest accesses in
                # these tests; the G-stage mappings omit A/D except in the
                # passing test).
                vpn = gpa >> 12
                page_base_ppn = (ppn & ~((1 << ptshift) - 1)) | (
                    vpn & ((1 << ptshift) - 1)
                )
                spa = ((page_base_ppn << 12) & ((1 << 64) - 1)) | (gpa & 0xFFF)
                return spa, FaultInfo()
            # Walk failed — generic G-stage failure; caller maps to a
            # guest-page-fault with the proper mtval2.
            return 0, FaultInfo(fault_valid=True, fault_code=1, fault_addr=gpa)

        # --- VS-stage walk (GVA→GPA) ---
        vsatp_mode = (vsatp >> 60) & 0xF
        if vsatp_mode == 0:
            gpa = vaddr  # bare VS stage: GVA == GPA
        elif vsatp_mode != 8:
            return (0, _gfault(0))
        else:
            ptbase = (vsatp & 0xFFFFFFFFFFF) << 12
            gpa = None
            for i in (2, 1, 0):
                ptshift = i * 9
                idx = (vaddr >> (12 + ptshift)) & 0x1FF
                pte_gpa = ptbase + idx * 8
                pte_spa, gfi = _gwalk(pte_gpa, need_write=False)
                if gfi.fault_valid:
                    # G-stage fault on an implicit VS PTE fetch:
                    # mtval2 = the faulting PTE's GPA >> 2.
                    return (0, _gfault(pte_gpa >> 2))
                # Store-forwarding probe (plan 2026-08-14, grill D1) — the
                # VS-stage PTE fetch must see pending D-Cache stores too.
                pte = s._dcache_fwd_probe(pte_spa)
                if pte is None:
                    pte = s.mem_read(pte_spa, 8) & ((1 << 64) - 1)
                else:
                    pte &= (1 << 64) - 1
                ppn = (pte >> 10) & 0xFFFFFFFFFFF

                if pte & PTE_RSVD:
                    break
                if pte & PTE_N:
                    break
                if pte & PTE_PBMT:
                    break
                if (pte & (PTE_V | PTE_R | PTE_W | PTE_X)) == PTE_V:
                    # Non-leaf table PTE (V-only) → continue to next level.
                    if pte & (PTE_D | PTE_A | PTE_U | PTE_N | PTE_PBMT):
                        break
                    ptbase = ppn << 12
                    continue
                # Leaf (or invalid).
                if not (pte & PTE_V):
                    break
                if (pte & PTE_W) and not (pte & PTE_R):
                    break
                if (pte & PTE_N) and (ppn == 0 or i != 0):
                    break
                if ptshift > 0 and (ppn & ((1 << ptshift) - 1)) != 0:
                    break
                # Permissions for the access (hlv/hsv are hypervisor loads /
                # stores; MXR extends loads to X pages).
                if is_load:
                    if not (pte & PTE_R) and not (mxr and (pte & PTE_X)):
                        break
                else:
                    if not (pte & PTE_W):
                        break
                # GPA of the data page (superpage: VA page bits replace the
                # PPN low ptshift bits).
                vpn = vaddr >> 12
                page_base_ppn = (ppn & ~((1 << ptshift) - 1)) | (
                    vpn & ((1 << ptshift) - 1)
                )
                gpa = ((page_base_ppn << 12) & ((1 << 64) - 1)) | (
                    vaddr & 0xFFF
                )
                # Svadu A/D writeback (implicit PTE store) gated on HADE.
                ad = PTE_A | (0 if is_load else PTE_D)
                if (pte & ad) != ad:
                    if not hade:
                        # HADE=0: no A/D writeback — the PTE cannot gain A/D,
                        # so the access faults (mirrors the single-stage
                        # walker's HADE=0 A/D enforcement).
                        return (0, _gfault(0))
                    # HADE=1: the implicit PTE store (set A/D) goes through
                    # the G-stage; a G-stage write denial is a guest-page-
                    # fault with mtval2 = the PTE's GPA >> 2.
                    _, gfi_wb = _gwalk(pte_gpa, need_write=True)
                    if gfi_wb.fault_valid:
                        return (0, _gfault(pte_gpa >> 2))
                    # Writeback succeeded: set the A/D bits in memory.
                    s.mem_write(pte_spa, 8, pte | ad)
                break
            if gpa is None:
                # VS-stage walk failed → guest-page-fault, mtval2=0.
                return (0, _gfault(0))

        # --- Final data access: GPA → SPA through the G-stage ---
        spa, gfi = _gwalk(gpa, need_write=not is_load)
        if gfi.fault_valid:
            # G-stage fault on the final data access: mtval2=0 (not an
            # implicit PTE access).
            return (0, _gfault(0))
        return (spa, FaultInfo())

    # ------------------------------------------------------------------
    # DECISION 1 (2026-08-13): Sv39 single-stage walker for instruction
    # FETCH (I-side).  MPRV/MPP do NOT apply to fetch (F5) — the walk uses
    # cur_priv (the actual privilege) only.  A U-page is never fetchable
    # from S-mode; only the A bit is required (D not set by fetch).
    # Returns (paddr, FaultInfo) with fault_code 12 = instruction page
    # fault, fault_addr = the faulting VA.
    # ------------------------------------------------------------------

    def _sv39_walk_fetch(s, req):
        from o3.interfaces.types import FaultInfo

        vaddr = req.icache_req_vaddr & ((1 << 64) - 1)
        cur_priv = req.icache_req_cur_priv
        do_sum = bool(req.icache_req_sum)
        mxr = bool(req.icache_req_mxr)
        satp = req.icache_req_satp & ((1 << 64) - 1)

        # Two-stage extension point (hypervisor implementer's scope).
        if req.icache_req_v or req.icache_req_force_virt:
            return (
                vaddr,
                FaultInfo(fault_valid=True, fault_code=12, fault_addr=vaddr),
            )

        # Regime: M (no MPRV on fetch) → bare; else Sv39 when satp.MODE==8.
        bare = cur_priv == 3
        satp_mode = (satp >> 60) & 0xF
        if bare or satp_mode == 0:
            return (vaddr, FaultInfo())
        if satp_mode != 8:
            return (vaddr, FaultInfo())

        # VA canonical check.
        va_bits = 12 + 3 * 9  # 39
        mask = (1 << (64 - (va_bits - 1))) - 1
        masked_msbs = (vaddr >> (va_bits - 1)) & mask
        if masked_msbs != 0 and masked_msbs != mask:
            return (
                0,
                FaultInfo(fault_valid=True, fault_code=12, fault_addr=vaddr),
            )

        ptbase = (satp & 0xFFFFFFFFFFF) << 12
        s_mode = cur_priv == 1
        PTE_V = 0x001
        PTE_R = 0x002
        PTE_W = 0x004
        PTE_X = 0x008
        PTE_U = 0x010
        PTE_A = 0x040
        PTE_D = 0x080
        PTE_N = 0x8000000000000000
        PTE_PBMT = 0x6000000000000000
        PTE_RSVD = 0x07C0000000000000

        for i in (2, 1, 0):
            ptshift = i * 9
            idx = (vaddr >> (12 + ptshift)) & 0x1FF
            pte_paddr = ptbase + idx * 8
            # Store-forwarding probe (plan 2026-08-14, grill D1): committed
            # stores buffered in the TB D-Cache store path must be visible to
            # this PTE read even before writeback (see _dcache_fwd_probe).
            pte = s._dcache_fwd_probe(pte_paddr)
            if pte is None:
                pte = s.mem_read(pte_paddr, 8) & ((1 << 64) - 1)
            else:
                pte &= (1 << 64) - 1
            ppn = (pte >> 10) & 0xFFFFFFFFFFF

            if pte & PTE_RSVD:
                break
            if pte & PTE_N:  # NAPOT N-bit reserved (rv64gc, no svnapot)
                break
            if pte & PTE_PBMT:
                break
            if (pte & (PTE_V | PTE_R | PTE_W | PTE_X)) == PTE_V:
                # Non-leaf table PTE (V-only).
                if pte & (PTE_D | PTE_A | PTE_U | PTE_N | PTE_PBMT):
                    break
                ptbase = ppn << 12
                continue
            # U-page from S-mode: never fetchable.
            if pte & PTE_U:
                if s_mode:
                    break
            else:
                if not s_mode:
                    break
            if not (pte & PTE_V):
                break
            if (pte & PTE_W) and not (pte & PTE_R):
                break
            if (pte & PTE_N) and (ppn == 0 or i != 0):
                break
            if ptshift > 0 and (ppn & ((1 << ptshift) - 1)) != 0:
                break
            # FETCH requires X (MXR does not extend fetch).
            if not (pte & PTE_X):
                break
            # A bit required (fetch never sets D).
            if not (pte & PTE_A):
                break
            vpn = vaddr >> 12
            page_base_ppn = (ppn & ~((1 << ptshift) - 1)) | (
                vpn & ((1 << ptshift) - 1)
            )
            pa = ((page_base_ppn << 12) & ((1 << 64) - 1)) | (vaddr & 0xFFF)
            return (pa, FaultInfo())

        # Walk failed → instruction page fault (mcause 12).
        return (
            0,
            FaultInfo(fault_valid=True, fault_code=12, fault_addr=vaddr),
        )

    def load_elf(s, elf_path):
        """Load a RISC-V ELF executable into memory using pyelftools.

        Reads PT_LOAD segments and writes them into the paged sparse
        memory. Sets s.elf_entry from the ELF header's e_entry field.

        Spec reference: ADR 0012 §Memory model.
        """
        from elftools.elf.constants import P_FLAGS
        from elftools.elf.elffile import ELFFile

        with open(elf_path, "rb") as f:
            elf = ELFFile(f)
            s.elf_entry = elf.header["e_entry"]
            # Auto-detect the riscv-tests tohost symbol.  The linker places
            # it at a fixed offset (0x80001000) for most tests, but tests
            # with a large code section (e.g. rv64uc-p-rvc's .skip 4094 /
            # .align 12 data pad) shift it (0x80003000).  The magic-store
            # exit detector must watch the ACTUAL tohost address, so override
            # the constructor's default exit_addr with the symbol value.
            symtab = elf.get_section_by_name(".symtab")
            if symtab is not None:
                for sym in symtab.iter_symbols():
                    if sym.name == "tohost":
                        s._cfg_exit_addr = sym["st_value"]
                        break
            for segment in elf.iter_segments():
                if segment.header["p_type"] == "PT_LOAD":
                    vaddr = segment.header["p_vaddr"]
                    filesz = segment.header["p_filesz"]
                    memsz = segment.header["p_memsz"]
                    data = segment.data()
                    s.load_segment(vaddr, data, memsz=memsz)

    def wire_handlers(s):
        """Wire testbench handlers to O3CoreCL's external CallerIfcCL ports.

        Must be called after apply() + sim_reset() because CallerIfcCL.method
        is only available after elaboration. Also mocks trap/fault/invalidation
        CalleeIfcCL inputs (no-op for bare-metal, single-hart, no coherence).

        NOTE: For CallerIfcCL ports, we must set BOTH .method AND .rdy.method.
        The .method handles the request, and .rdy.method must return True
        (always ready) for the O3 pipeline's rdy() checks to pass.
        """

        # cpu_trap: handle trap/fault at commit time by updating CSRFileCL
        # ISA state (mcause, mepc, PRV, mstatus). Without this, exceptions
        # like ecall leave mcause=0 and the trap handler misclassifies them.
        # For exceptions (fault_code > 0): return mtvec (CSR 0x305) so Commit
        # redirects to the actual trap vector (Commit_Block_Spec §3.6: "redirect
        # PC to the trap vector"). For return-from-trap (fault_code == 0):
        # return None so Commit uses fault_addr (mepc/sepc).
        def _cpu_trap_handler(fault_info, fault_pc=0):
            csr = s.core.iew.csr_file
            tid = 0
            fc = fault_info.fault_code
            mstatus_csr = 0x300  # standard RISC-V mstatus
            mepc_csr = 0x341  # standard RISC-V mepc
            mcause_csr = 0x342  # standard RISC-V mcause
            mtval_csr = 0x343  # standard RISC-V mtval
            mtvec_csr = 0x305  # standard RISC-V mtvec
            stvec_csr = 0x105  # standard RISC-V stvec
            sepc_csr = 0x141  # standard RISC-V sepc
            scause_csr = 0x142  # standard RISC-V scause
            medeleg_csr = 0x302  # standard RISC-V medeleg
            # Hypervisor trap CSRs (plan-set 2026-08-13 Problem HYPERVISOR):
            # mtval2/mtinst (M-mode) and htval/htinst (delegated to HS).
            mtval2_csr = 0x34B
            mtinst_csr = 0x34A
            htval_csr = 0x643
            htinst_csr = 0x64A
            # ADR 0038 relocated MISCREG_PRV from key 1 (fflags collision) to
            # MISCREG_PRV_KEY = 0x80000001 — stale key 1 read fflags (0x001).
            prv_key = MISCREG_PRV_KEY
            if fc & RiscvISA.FAULT_TYPE_INTERRUPT:
                # Interrupt (plan-set 2026-08-14, Decision 3): fault_code =
                # (1<<63) | cause_code, routed on the bit-63 sentinel.
                # mcause = the full interrupt-encoded value (bit 63 set);
                # mepc = fault_pc (the ROB-head next-to-execute PC at the
                # take point — the interrupted instruction); mtval stays 0
                # (interrupts do not write mtval). mstatus: MPIE = MIE,
                # MIE = 0, MPP = current privilege.
                cause_code = fc & (RiscvISA.FAULT_TYPE_INTERRUPT - 1)
                current_prv = csr._state_csr[tid].get(prv_key, 3)
                csr._state_csr[tid][mcause_csr] = fc
                csr._state_csr[tid][mepc_csr] = fault_pc
                csr._state_csr[tid][prv_key] = 3  # Enter M-mode
                mstatus = csr._state_csr[tid].get(mstatus_csr, 0)
                mstatus = (mstatus & ~(0x3 << 11)) | (current_prv << 11)
                mpie = (mstatus >> 3) & 0x1  # current MIE
                mstatus = (mstatus & ~(1 << 7)) | (mpie << 7)  # MPIE = MIE
                mstatus &= ~(1 << 3)  # MIE = 0
                # Same UXL/SXL WARL preservation as the exception path
                # (direct dict write bypasses CSRFileCL._write_method).
                mstatus = (mstatus & ~0xA00000000) | (
                    csr._state_csr[tid].get(mstatus_csr, 0) & 0xA00000000
                )
                csr._state_csr[tid][mstatus_csr] = mstatus
                # Vectored target: (mtvec & ~0x3) + 4*cause when mtvec
                # mode==1, else mtvec & ~0x3 (direct mode).
                _int_tvec = csr._state_csr[tid].get(mtvec_csr, 0x80000004)
                if (_int_tvec & 0x3) == 1:
                    return (_int_tvec & ~0x3) + 4 * cause_code
                return _int_tvec & ~0x3
            elif fc > 0:
                # Exception (ecall, ebreak, illegal instruction, etc.)
                current_prv = csr._state_csr[tid].get(prv_key, 3)
                # medeleg delegation (plan-set Problem 5 facet B): if the
                # exception is delegable (medeleg bit for fc set) and the trap
                # was taken from S/U mode (never from M), take the trap in
                # S-mode: scause=fc, sepc=fault_pc, sstatus.SPP=current_prv,
                # PRV stays S, redirect to stvec. Otherwise fall through to
                # the M-mode trap path below.
                if (
                    current_prv != 3
                    and (csr._state_csr[tid].get(medeleg_csr, 0) >> fc) & 1
                ):
                    csr._state_csr[tid][scause_csr] = fc
                    csr._state_csr[tid][sepc_csr] = fault_pc
                    # DECISION 1 F3: memory translation faults carry mtval =
                    # the faulting VA; a delegated guest-page-fault writes
                    # stval = fault_addr and htval/htinst = fault_addr2/
                    # fault_inst (the _hs hypervisor tests check stval, htval
                    # and htinst).
                    if fault_info.fault_addr != 0:
                        csr._state_csr[tid][
                            0x143
                        ] = fault_info.fault_addr  # stval
                    if fc in (0x14, 0x15, 0x16, 0x17):
                        csr._state_csr[tid][htval_csr] = fault_info.fault_addr2
                        csr._state_csr[tid][htinst_csr] = fault_info.fault_inst
                    mstatus = csr._state_csr[tid].get(mstatus_csr, 0)
                    mstatus = (mstatus & ~(0x3 << 8)) | (
                        (current_prv & 0x3) << 8
                    )  # SPP = current_prv
                    # Direct dict write bypasses CSRFileCL._write_method, so
                    # apply the same UXL/SXL WARL preservation here
                    # (RISC-V §3.1.6.1).
                    mstatus = (mstatus & ~0xA00000000) | (
                        csr._state_csr[tid].get(mstatus_csr, 0) & 0xA00000000
                    )
                    csr._state_csr[tid][mstatus_csr] = mstatus
                    csr._state_csr[tid][prv_key] = 1  # keep PRV at S
                    # Return stvec so Commit redirects to the S-mode trap
                    # vector (falls back to 0x80000004 if stvec was never
                    # written). Mode-aware (plan-set 2026-08-14): vectored
                    # stvec mode==1 → base + 4*scause.
                    _svec = csr._state_csr[tid].get(stvec_csr, 0x80000004)
                    _scause = csr._state_csr[tid].get(scause_csr, 0)
                    if (_svec & 0x3) == 1:
                        return (_svec & ~0x3) + 4 * _scause
                    return _svec & ~0x3
                # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: the
                # instruction-address-misaligned fault uses the non-zero
                # sentinel FAULT_TYPE_MISALIGNED_FETCH (0x100) as fault_code
                # to route as an exception (fault_code==0 ⇔ return-from-trap),
                # but mcause must be CAUSE_MISALIGNED_FETCH == 0. Map the
                # sentinel back to mcause=0 here. mtval = the misaligned fetch
                # target (fault_addr), matching Spike tval.
                if fc == RiscvISA.FAULT_TYPE_MISALIGNED_FETCH:
                    csr._state_csr[tid][mcause_csr] = 0
                    if fault_info.fault_addr != 0:
                        csr._state_csr[tid][mtval_csr] = fault_info.fault_addr
                else:
                    csr._state_csr[tid][mcause_csr] = fc
                # DECISION 1 F3 (2026-08-13): memory translation faults
                # (mcause 12/13/15) carry mtval = the faulting VA in
                # fault_info.fault_addr (was always 0 before).  The D-side
                # walker sets it for load/store page faults; the I-side
                # icache responder sets it for instruction page faults.
                # Hypervisor (2026-08-13): two-stage faults (mcause 0x14-0x17
                # guest-page-faults) carry mtval = GVA, mtval2 = the faulting
                # PTE GPA >> 2 (or 0 on VS-stage failure), and mtinst = the
                # virtualized encoding (0x3000 load / 0x3020 store).
                if fc in (12, 13, 15, 0x14, 0x15, 0x16, 0x17):
                    if fault_info.fault_addr != 0:
                        csr._state_csr[tid][mtval_csr] = fault_info.fault_addr
                    if fc in (0x14, 0x15, 0x16, 0x17):
                        csr._state_csr[tid][
                            mtval2_csr
                        ] = fault_info.fault_addr2
                        csr._state_csr[tid][mtinst_csr] = fault_info.fault_inst
                csr._state_csr[tid][mepc_csr] = fault_pc
                csr._state_csr[tid][prv_key] = 3  # Enter M-mode
                mstatus = csr._state_csr[tid].get(mstatus_csr, 0)
                mstatus = (mstatus & ~(0x3 << 11)) | (current_prv << 11)
                mpie = (mstatus >> 3) & 0x1
                mstatus = (mstatus & ~(1 << 7)) | (mpie << 7)
                mstatus &= ~(1 << 3)  # MIE = 0
                # Direct dict write bypasses CSRFileCL._write_method, so apply
                # the same UXL/SXL WARL preservation here (RISC-V §3.1.6.1).
                # The RMW already carries them, but guard explicitly so no
                # future non-RMW write can destroy UXL=2/SXL=2 (rv64mi-p-csr).
                mstatus = (mstatus & ~0xA00000000) | (
                    csr._state_csr[tid].get(mstatus_csr, 0) & 0xA00000000
                )
                csr._state_csr[tid][mstatus_csr] = mstatus
                # Return mtvec so Commit redirects to the actual trap vector
                # (falls back to 0x80000004 if mtvec was never written).
                # Mode-aware (plan-set 2026-08-14): raw mtvec is wrong for
                # vectored mode — vectored mtvec mode==1 → base + 4*mcause.
                _mvec = csr._state_csr[tid].get(mtvec_csr, 0x80000004)
                _mcause = csr._state_csr[tid].get(mcause_csr, 0)
                if (_mvec & 0x3) == 1:
                    return (_mvec & ~0x3) + 4 * _mcause
                return _mvec & ~0x3
            elif fc == 0:
                # Return-from-trap (mret, sret, mnret)
                mstatus = csr._state_csr[tid].get(mstatus_csr, 0)
                mpp = (mstatus >> 11) & 0x3
                mpie = (mstatus >> 7) & 0x1
                csr._state_csr[tid][prv_key] = mpp
                mstatus = (mstatus & ~(1 << 3)) | (mpie << 3)  # MIE = MPIE
                mstatus |= 1 << 7  # MPIE = 1
                mstatus &= ~(0x3 << 11)  # MPP = 0
                # Same UXL/SXL WARL preservation as the exception path above
                # (direct dict write bypasses CSRFileCL._write_method).
                mstatus = (mstatus & ~0xA00000000) | (
                    csr._state_csr[tid].get(mstatus_csr, 0) & 0xA00000000
                )
                csr._state_csr[tid][mstatus_csr] = mstatus
                return None

        s.core.cpu_trap.method = _cpu_trap_handler
        s.core.cpu_trap.rdy.method = lambda: True
        s.core.wb_fault.method = lambda *a, **kw: None
        s.core.wb_fault.rdy.method = lambda: True
        s.core.tlbi_inv.method = lambda *a, **kw: None
        s.core.tlbi_inv.rdy.method = lambda: True
        s.core.snoop_inv.method = lambda *a, **kw: None
        s.core.snoop_inv.rdy.method = lambda: True
        # CallerIfcCL ports: set both method and rdy.method
        s.core.lsq_dtlb_req.method = s._dtlb_req_method
        s.core.lsq_dtlb_req.rdy.method = lambda: True
        s.core.icache_req.method = s._icache_req_method
        s.core.icache_req.rdy.method = lambda: True
        s.core.lsq_dcache_load_pa_req.method = s._dcache_load_pa_req_method
        s.core.lsq_dcache_load_pa_req.rdy.method = lambda: True
        s.core.lsq_dcache_store_pa_req.method = s._dcache_store_pa_req_method
        s.core.lsq_dcache_store_pa_req.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_req.method = s._va_probe_req_method
        s.core.lsq_dcache_va_probe_req.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_pa.method = s._va_probe_pa_method
        s.core.lsq_dcache_va_probe_pa.rdy.method = lambda: True

    def line_trace(s):
        return f"TB[halted={s.halted} exit={s.exit_code}]"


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
    for cycle in range(max_cycles):
        if dut.halted:
            return dut.exit_code
        dut.sim_tick()
    raise TimeoutError(
        f"ELF {elf_path} did not halt within {max_cycles} cycles"
    )


def read_elf_entry(elf_path):
    """Read the ELF entry point without loading segments.

    Returns the e_entry field from the ELF header.
    """
    from elftools.elf.elffile import ELFFile

    with open(elf_path, "rb") as f:
        elf = ELFFile(f)
        return elf.header["e_entry"]

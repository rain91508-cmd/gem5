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

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    update_ff,
    update_once,
)

from o3.o3_core_cl import O3CoreCL
from o3.params import O3Params as P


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
        mem_latency=1,
        tlb_latency=1,
        cacheline_size=64,
        max_cycles=1_000_000,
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
        s.core = O3CoreCL(cfg_max_threads=max_threads)  # cl_check: allow=R30

        # ------------------------------------------------------------------
        # Memory model: paged sparse dict (4 KiB pages)
        # ------------------------------------------------------------------
        s.pages = {}

        # ------------------------------------------------------------------
        # Halt/exit state
        # ------------------------------------------------------------------
        s.halted = False
        s.exit_code = None
        s.elf_entry = 0

        # ------------------------------------------------------------------
        # Identity TLB agent (PA=VA, 1-cycle latency)
        # ------------------------------------------------------------------
        # Intercept s.core.lsq_dtlb_req (CallerIfcCL) by replacing its
        # .method with our handler. The handler buffers the request; an
        # @update_once block fires s.core.dtlb_resp (CalleeIfcCL) with
        # paddr=vaddr, fault=0, miss=False.
        s._tlb_pending = []  # list of (tag, vaddr, tid, is_load)

        def _dtlb_req_method(tag, vaddr, tid, is_load):
            s._tlb_pending.append((tag, vaddr, tid, is_load))

        # Wire: replace CallerIfcCL method (set after apply in conftest).
        # Store the method here for conftest to pick up, OR set directly
        # (O3Core's lsq_dtlb_req is aliased from IEW -> LSQ, which is a
        # CallerIfcCL with method=None until we set it).
        s._dtlb_req_method = _dtlb_req_method

        @update_once
        def up_tlb_resp():
            # Fire dtlb_resp for each pending request (identity: paddr=vaddr)
            for tag, vaddr, tid, is_load in s._tlb_pending:
                s.core.dtlb_resp(tag, vaddr, 0, False)  # paddr=vaddr, fault=0, miss=False
            s._tlb_pending.clear()

        s.up_tlb_resp = up_tlb_resp

        # ------------------------------------------------------------------
        # I-Cache fetch responder (backed by paged sparse memory)
        # ------------------------------------------------------------------
        # Intercept s.core.icache_req (CallerIfcCL) by replacing its
        # .method with our handler. The handler buffers the request; an
        # @update_once block fires s.core.icache_resp (CalleeIfcCL) with
        # an ICacheToFetchResp containing 8 bytes from memory.
        s._icache_pending = []  # list of FetchToICacheReq

        def _icache_req_method(req):
            s._icache_pending.append(req)

        s._icache_req_method = _icache_req_method

        @update_once
        def up_icache_resp():
            from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp
            for req in s._icache_pending:
                data = s.mem_read(req.icache_req_vaddr, size=8)
                resp = ICacheToFetchResp(
                    icache_resp_valid=True,
                    icache_resp_data=data,
                    icache_resp_txn_id=req.icache_req_txn_id,
                    icache_resp_fault=0,
                    icache_resp_ready=True,
                )
                s.core.icache_resp(resp)
            s._icache_pending.clear()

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

        def _dcache_load_pa_req_method(req):
            s._dcache_load_pending.append(req)

        def _dcache_store_pa_req_method(req):
            s._dcache_store_pending.append(req)

        s._dcache_load_pa_req_method = _dcache_load_pa_req_method
        s._dcache_store_pa_req_method = _dcache_store_pa_req_method

        @update_once
        def up_dcache_load_resp():
            from o3.interfaces.lsq_dcache_ifc import LoadDCacheResp
            for req in s._dcache_load_pending:
                data = s.mem_read(req.phys_addr, size=req.size)
                resp = LoadDCacheResp(
                    idx=req.idx,
                    is_frag1=req.is_frag1,
                    data=data,
                    fault=0,
                )
                s.core.lsq_dcache_load_resp(resp)
            s._dcache_load_pending.clear()

        s.up_dcache_load_resp = up_dcache_load_resp

        @update_once
        def up_dcache_store_resp():
            from o3.interfaces.lsq_dcache_ifc import StoreDCacheResp
            for req in s._dcache_store_pending:
                # Magic store exit detection
                if req.phys_addr == s._cfg_exit_addr:
                    s.exit_code = req.data
                    s.halted = True
                    # Suppress the store (don't write to memory)
                else:
                    # Normal store: write to memory
                    s.mem_write(req.phys_addr, size=req.size, data=req.data)
                # Ack the store (even for exit - the SQ needs the ack)
                resp = StoreDCacheResp(
                    idx=req.idx,
                    is_frag1=req.is_frag1,
                    fault=0,
                )
                s.core.lsq_dcache_store_resp(resp)
            s._dcache_store_pending.clear()

        s.up_dcache_store_resp = up_dcache_store_resp

        # ------------------------------------------------------------------
        # @update_ff: reset state
        # ------------------------------------------------------------------
        @update_ff
        def up_tb():
            if s.reset:
                s.halted = False
                s.exit_code = None
                s._tlb_pending.clear()
                s._icache_pending.clear()
                s._dcache_load_pending.clear()
                s._dcache_store_pending.clear()

        s.up_tb = up_tb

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
        the remaining bytes (BSS). Pages are allocated lazily.
        """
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
                # Page is already allocated by _get_page above (or zeroed
                # by default), so BSS bytes are already 0. But explicitly
                # set to be safe across page boundaries.
                s._get_page(page_num)[offset] = 0

    def load_elf(s, elf_path):
        """Load a RISC-V ELF executable into memory using pyelftools.

        Reads PT_LOAD segments and writes them into the paged sparse
        memory. Sets s.elf_entry from the ELF header's e_entry field.

        Spec reference: ADR 0012 §Memory model.
        """
        from elftools.elf.elffile import ELFFile
        from elftools.elf.constants import P_FLAGS

        with open(elf_path, "rb") as f:
            elf = ELFFile(f)
            s.elf_entry = elf.header["e_entry"]
            for segment in elf.iter_segments():
                if segment.header["p_type"] == "PT_LOAD":
                    vaddr = segment.header["p_vaddr"]
                    filesz = segment.header["p_filesz"]
                    memsz = segment.header["p_memsz"]
                    data = segment.data()
                    s.load_segment(vaddr, data, memsz=memsz)

    def init_pc(s):
        """Initialize PC to elf_entry via white-box hack.

        Spec reference: ADR 0012 §Initial PC (white-box hack).

        After sim_reset(), set commit._state_pc[0], commit._next_pc[0],
        and BAC._next_bacPC[0] to elf_entry. This couples the testbench
        to O3Core's internal structure - future O3 refactors may break this.
        """
        s.core.control.commit._state_pc[0] = s.elf_entry
        s.core.control.commit._next_pc[0] = s.elf_entry
        s.core.frontend.bac._next_bacPC[0] = s.elf_entry

    def line_trace(s):
        return f"TB[halted={s.halted} exit={s.exit_code}]"

"""Bare-metal agent services for O3CoreCL (R-8b factoring).

The memory/TLB/ICache/DCache/VA-probe/interrupt agent logic of
O3CoreBareMetalTbCL, factored out of the PyMTL3 testbench so the
SAME agent code serves two hosts:

  - the Python testbench (plugs deliver into the Python core's
    ports; the CSR source is the CSRFile dict directly), and
  - the compiled-core driver (plugs deliver through the
    generated engine exports; the CSR source is the manifest
    backdoor's has/get pair).

This module is plain Python -- no PyMTL3 constructs.  The agent
bodies were moved from the testbench mechanically (R-8b); the
only seams are the plugs: deliver/rdy (response ports),
csr_source (the trap handler's CSR reads), on_exit (the perf
print), fwd_probe (the store-forwarding probe, which the
cache-hierarchy testbench overrides polymorphically).

Trace (R-8b/4e): when trace_sink is a list, every request in
and every accepted response out is appended as a canonical
record (see trace_records.py).  Off by default (None).
"""

import os
import random

from o3.params import O3Params as P
from o3.csr_file_cl import MISCREG_PRV_KEY
from o3.interfaces.lsq_dtlb_ifc import (
    DTLBToLSQResp,
    LSQToDTLBReq,
)
from o3.interfaces.types import FaultInfo

from o3_testbench.trace_records import record


_IC_RAND_PCT_L1 = 90
_IC_RAND_PCT_L2 = 9


def _ic_rand_latency(rng):
    """Draw one I-cache emulation latency (i.i.d. per accepted request).

    Rolls 0..99: 0-89 -> L1_IC_LATENCY, 90-98 -> L2_IC_LATENCY, 99 ->
    MEM_IC_LATENCY. Module-level so the 90/9/1 law is unit-testable without
    constructing a testbench.
    """
    roll = rng.randrange(100)
    if roll < _IC_RAND_PCT_L1:
        return P.L1_IC_LATENCY
    if roll < _IC_RAND_PCT_L1 + _IC_RAND_PCT_L2:
        return P.L2_IC_LATENCY
    return P.MEM_IC_LATENCY


def _ic_pick_ready(queue, now, rng):
    """Pick the queue index of a uniformly chosen ready response, or None.

    `queue` entries are [resp, ready_cycle]; an entry is eligible once
    `ready_cycle <= now`. The draw is over the ELIGIBLE indices only, so a
    later-inserted response that is not yet due can never be returned and an
    in-flight response never blocks a ready one behind it. No eligible
    entry -> return None WITHOUT drawing from `rng` (a stalled cycle must
    not advance the run's randomness).
    """
    eligible = [i for i, entry in enumerate(queue) if entry[1] <= now]
    if not eligible:
        return None
    return eligible[rng.randrange(len(eligible))]


class BareMetalServices:
    """The bare-metal agents, host-pluggable (see module doc)."""

    _PAGE_SIZE = 4096
    _PAGE_SHIFT = 12
    _PAGE_MASK = 0xFFF

    def __init__(
        self,
        *,
        exit_addr,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        max_cycles=1_000_000,
        dtlb_ports,
    ):
        self._cfg_exit_addr = exit_addr
        self._cfg_max_threads = max_threads
        self._cfg_mem_latency = mem_latency
        self._cfg_tlb_latency = tlb_latency
        self._cfg_max_cycles = max_cycles
        # DTLB response ports per cycle: the TB reads it from
        # the core (dtlb_probe.cfg_DTLBPorts, TB construct) and
        # passes it in; the driver passes the model's default.
        self._cfg_dtlb_ports = dtlb_ports

        # Host plugs (installed by the TB or the driver).
        self.deliver = None  # (name, args) -> bool accepted
        self.rdy = None  # (name) -> bool, gated ports only
        self.csr_source = None  # (tid, key) -> (present, value)
        self.on_exit = None  # () -> None, perf print hook
        self.fwd_probe = None  # (addr) -> Optional[int]

        # Trace sink (4e): None = off.
        self.trace_sink = None
        self.trace_cycle = 0

        # Agent state (moved from the TB construct verbatim).
        self.halted = False
        self.exit_code = None
        self._dbg_cycle = 0
        self._perf_printed = False
        self.pages = {}
        self.loaded_ranges = []
        self._tlb_pending = []
        self._tlb_resp_fifo = []
        self._icache_pending = []
        self._icache_resp_fifo = []
        self._ic_rand_en = os.environ.get("PYO3_IC_RAND", "0") == "1"
        self._ic_rand_seed = int(
            os.environ.get("PYO3_IC_RAND_SEED", "1") or 1)
        self._ic_rand = random.Random(self._ic_rand_seed)
        self._ic_max_outstanding = max(
            0, int(os.environ.get("PYO3_IC_MAX_OUTSTANDING", "0") or 0)
        )
        self._ic_peak_outstanding = 0
        self._ic_refusal_cycles = 0
        self._ic_last_refusal_cycle = -1
        self._icache_rand_queue = []
        if self._ic_rand_en:
            print(
                f"[TB] ic_rand=on seed={self._ic_rand_seed} "
                f"lat=({P.L1_IC_LATENCY},{P.L2_IC_LATENCY},"
                f"{P.MEM_IC_LATENCY}) p=(90,9,1) "
                f"max_os={self._ic_max_outstanding}",
                flush=True,
            )
        self._dcache_load_pending = []
        self._dcache_store_pending = []
        # Deferred Svadu A/D writebacks (freshness gate; see
        # _pte_wb_overlay): pte_spa -> {"value", "keys", "data_page"}.
        self._pte_wb_pending = {}
        # ((tid, pagefold), cgen) of the walk process_tlb is
        # currently serving, else None.
        self._walk_capture = None
        self._dcache_load_resp_fifo = []
        self._dcache_store_resp_fifo = []
        self.state_va_probe_phase = 0
        self.state_va_probe_tag = 0
        self._va_probe_fifo = []

    # -- plugs ---------------------------------------------------
    def _fire(self, name, *args):
        """Deliver a response through the host plug; record it
        in the trace sink when accepted."""
        if self.deliver is None:
            raise RuntimeError("services: no deliver plug")
        ok = bool(self.deliver(name, args))
        if ok and self.trace_sink is not None:
            self.trace_sink.append(
                record(self.trace_cycle, name, args))
        return ok

    def _rdy(self, name):
        if self.rdy is None:
            return True
        return bool(self.rdy(name))

    def _csr_get(self, tid, key, default):
        """The trap handler's CSR read, through the plug: the
        (present, value) pair reproduces dict.get(key, default)
        exactly, absence included."""
        if self.csr_source is None:
            raise RuntimeError("services: no csr_source plug")
        present, value = self.csr_source(tid, key)
        return value if present else default

    def _fwd_probe(self, addr):
        """Store-forwarding probe: the host hook when installed
        (the cache-hierarchy TB overrides it polymorphically),
        else this class's own body."""
        if self.fwd_probe is not None:
            return self.fwd_probe(addr)
        return self._dcache_fwd_probe_body(addr)

    def _exit_hook(self):
        if self.on_exit is not None:
            self.on_exit()

    def _trace_req(self, name, args):
        if self.trace_sink is not None:
            self.trace_sink.append(
                record(self.trace_cycle, name, args))

    def _get_page(self, page_num):
        """Get or allocate a 4 KiB zeroed page for page_num."""
        if page_num not in self.pages:
            self.pages[page_num] = bytearray(self._PAGE_SIZE)
        return self.pages[page_num]

    def _norm_addr(self, addr):
        """Normalize a physical address to unsigned 32-bit.

        rvSext returns signed Python ints for sign-extended 64-bit
        addresses (e.g., 0x80001000 becomes -0x7ffff000). The test ELF
        uses 32-bit unsigned addresses, so mask to 32-bit to match the
        address space used by load_elf/mem_read/mem_write.
        """
        return addr & 0xFFFFFFFF

    def mem_read(self, addr, size=8):
        """Read `size` bytes from `addr` as a little-endian int.

        Allocates the page on first access (lazy). Returns 0 for
        uninitialized pages.
        """
        val = 0
        for i in range(size):
            page_num = (addr + i) >> self._PAGE_SHIFT
            offset = (addr + i) & self._PAGE_MASK
            byte = self._get_page(page_num)[offset]
            val |= byte << (i * 8)
        return val

    def mem_write(self, addr, size=8, data=0):
        """Write `size` bytes of `data` (little-endian) to `addr`.

        Allocates pages on first access (lazy).
        """
        for i in range(size):
            page_num = (addr + i) >> self._PAGE_SHIFT
            offset = (addr + i) & self._PAGE_MASK
            self._get_page(page_num)[offset] = (data >> (i * 8)) & 0xFF

    def load_segment(self, vaddr, data, memsz=None):
        """Load an ELF PT_LOAD segment into memory.

        Writes `data` bytes at `vaddr`. If `memsz` > len(data), zero-fills
        the remaining bytes (BSS). Pages are allocated lazily. Also tracks
        the loaded address range for I-Cache fetch fault detection.
        """
        # Track the loaded range for fetch fault detection
        range_end = vaddr + (memsz if memsz is not None else len(data))
        self.loaded_ranges.append((vaddr, range_end))
        # Write the file-backed data
        for i, byte in enumerate(data):
            page_num = (vaddr + i) >> self._PAGE_SHIFT
            offset = (vaddr + i) & self._PAGE_MASK
            self._get_page(page_num)[offset] = byte
        # Zero-fill BSS (memsz > filesz)
        if memsz is not None and memsz > len(data):
            for i in range(len(data), memsz):
                page_num = (vaddr + i) >> self._PAGE_SHIFT
                offset = (vaddr + i) & self._PAGE_MASK
                self._get_page(page_num)[offset] = 0

    def _is_addr_loaded(self, addr):
        """Check if the 4 KiB page containing `addr` is allocated in `self.pages`.

        Round-4 TB responder fix (plan-set 2026-08-14 rv64vv): treat a PA as
        fetchable when its page is allocated in `self.pages` (written by the ELF
        load OR by the demand-paging memcpy in handle_fault), NOT merely when
        it falls inside `loaded_ranges`.  The demand-paged user page
        (allocated by the handler's memcpy) is NOT in loaded_ranges — the old
        policy forced fc=12 on it, causing a fetch livelock (3rd fault NOP →
        handle_fault assert → exit 0x41).
        """
        page_num = addr >> self._PAGE_SHIFT
        return page_num in self.pages

    def _dcache_fwd_probe_body(self, pte_addr):
        """Store-forwarding probe (plan 2026-08-14 grill D1; Phase A
        byte-lane-accurate overlay 2026-09-07 — see contract above)."""
        word_lo = pte_addr & ~0x7
        word_hi = word_lo + 8
        overlay = 0  # forwarded byte values, lane 0 = byte at word_lo
        covered = 0  # bit i set → lane i (byte word_lo+i) store-driven
        _exit_pa = self._cfg_exit_addr & 0xFFFFFFFF
        for st in self._dcache_store_pending:  # oldest → youngest, youngest wins
            pa = self._norm_addr(st.phys_addr)  # same normalization as writeback
            if pa == _exit_pa:
                continue  # exit store suppressed at writeback: writes nothing
            if st.cbo_type in (1, 2, 3):
                continue  # CBO.INVAL/CLEAN/FLUSH hint: no memory write
            if st.cbo_type == 4:
                lo = pa & ~(st.size - 1)  # CBO.ZERO: zero the full block
                data = 0
            else:
                lo = pa
                data = st.data
            hi = lo + st.size
            for b in range(max(lo, word_lo), min(hi, word_hi)):
                shift = (b - word_lo) * 8
                byte = (data >> ((b - lo) * 8)) & 0xFF
                overlay = (overlay & ~(0xFF << shift)) | (byte << shift)
                covered |= 1 << (b - word_lo)
        if not covered:
            return None  # no coverage → caller falls back to TB memory
        result = self.mem_read(word_lo, 8) & ((1 << 64) - 1)
        for lane in range(8):
            if (covered >> lane) & 1:
                shift = lane * 8
                result = (result & ~(0xFF << shift)) | (
                    ((overlay >> shift) & 0xFF) << shift
                )
        return result & ((1 << 64) - 1)

    def dtlb_req(self, 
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
        token=0,
        era=0,
    ):
        self._trace_req("lsq_dtlb_req", (tag, vaddr, tid, is_load, size, cur_priv, mprv, mpp, sum, mxr, v, force_virt, satp, vsatp, hgatp, hade_m, hade_h, token, era,))
        # Gap 1/Gap 2: token (the capture tie) and era (the translation
        # epoch) ride the request and are echoed unchanged on the
        # response (the D-side consumer gates on them).
        self._tlb_pending.append(
            (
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
                ),
                token,
                era,
            )
        )

    def icache_req(self, req):
        self._trace_req("icache_req", (req,))
        self._icache_pending.append(req)

    def dcache_load_pa(self, req):
        self._trace_req("lsq_dcache_load_pa_req", (req,))
        self._flush_pte_wb_for_access(req.paddr, req.size, True)
        self._dcache_load_pending.append(req)

    def dcache_store_pa(self, req):
        self._trace_req("lsq_dcache_store_pa_req", (req,))
        self._flush_pte_wb_for_access(req.phys_addr, req.size, False)
        self._dcache_store_pending.append(req)

    def va_probe_req(self, req):
        self._trace_req("dcache_va_probe_req", (req,))
        self._va_probe_fifo.append(
            {"tag": req.tag, "paddr": 0, "has_pa": False}
        )

    def va_probe_pa(self, pa):
        self._trace_req("dcache_va_probe_pa", (pa,))
        for entry in self._va_probe_fifo:
            if entry["tag"] == pa.tag:
                entry["paddr"] = pa.paddr
                entry["has_pa"] = True
                break

    def va_probe_cancel(self, cancel):
        self._trace_req("dcache_va_probe_cancel", (cancel,))
        # ADR 0059 cancel leg: informational in this TB model.  The
        # coordinator already self-completes a PA-less probe with the
        # hit=False abort at its 3-cycle slot (see
        # test_va_probe_miss_when_no_pa_arrives), which is exactly the
        # synthesized-abort semantics the real L1D gets from the cancel
        # — so the pair completes once without any action here.
        pass

    @staticmethod
    def _capture_key_of(req, token):
        """The capture identity + generation a DTLB request carries,
        decoded from its tlb_hint token (see dtlb_probe_cl: token =
        ((cgen+1)<<44) | (pagefold<<12) | (ident+1), pagefold =
        vaddr>>12): returns ((tid, pagefold), cgen), or None for an
        unstamped request (token 0 -- the legacy no-capture
        sentinel), whose walks keep the legacy immediate-writeback
        behavior.  The token's ident field is per-capture unique
        (the re-issued hsv.w request in the svadu timeline carries
        ident 62 -> 96), so it cannot identify a re-issued capture;
        the identity is the translation target (tid, pagefold) and
        cgen -- the capture's translation-CSR generation, the same
        axis the D-side consumer's capture-stale check uses -- is
        the freshness order."""
        if not token:
            return None
        cgen = (token >> 44) - 1
        pagefold = (token >> 12) & 0xFFFFFFFF
        return ((req.dtlb_req_tid, pagefold), cgen)

    def process_tlb(self):
        # Batch 5 (multi-port DTLB): the core's dtlb_resp is a dict
        # queue now (DTLBProbeCL.pending_dtlb_resps) and up_process
        # serves up to cfg_DTLBPorts responses per cycle.  Fire up to
        # the port width each cycle.  (Historical note: the old core
        # side was a SINGLE-slot CalleeIfcCL whose consumer handled
        # exactly ONE response per cycle -- firing multiple responses
        # in one cycle silently dropped all but the last, so this
        # block held the rest back.  That throttle is gone.)
        fired = 0
        held = []
        for _pend in self._tlb_pending:
            # Gap 1/Gap 2: pending entries are (req, token, era) triples
            # — the capture tie is echoed unchanged on the response.
            req, _token, _era = _pend
            if fired < self._cfg_dtlb_ports:
                cap = self._capture_key_of(req, _token)
                if cap is not None:
                    self._drop_superseded_pte_wb(cap[0], cap[1])
                self._walk_capture = cap
                try:
                    paddr, fault_info = self._sv39_walk(req)
                finally:
                    self._walk_capture = None
                # G10-5 wave-2: build the response through the
                # DTLBToLSQResp dataclass (payload-shape carrier,
                # mirroring LSQToDTLBReq on the request side);
                # the physical call stays positional.
                resp = DTLBToLSQResp(
                    dtlb_resp_valid=True,
                    dtlb_resp_tag=req.dtlb_req_tag,
                    dtlb_resp_paddr=paddr,
                    dtlb_resp_fault=fault_info,
                    dtlb_resp_miss=False,
                )
                if self._cfg_tlb_latency == 0:
                    self._fire("dtlb_resp", 
                        resp.dtlb_resp_tag,
                        resp.dtlb_resp_paddr,
                        resp.dtlb_resp_fault,
                        resp.dtlb_resp_miss,
                        _era,
                        _token,
                    )
                else:
                    self._tlb_resp_fifo.append(
                        [resp, self._cfg_tlb_latency, _token, _era]
                    )
                fired += 1
            else:
                held.append(_pend)
        self._tlb_pending[:] = held
        # Fire responses whose countdown reached 0 (fifo path).  Batch
        # 5: multiple requests can be injected in the same cycle now,
        # so several entries may reach zero together -- fire up to the
        # remaining port budget and hold the rest (countdown stays 0,
        # up_tb does not decrement below 0).
        budget = self._cfg_dtlb_ports - fired
        remaining = []
        held_fifo = []
        for entry in self._tlb_resp_fifo:
            if entry[1] == 0:
                if budget > 0:
                    r = entry[0]
                    self._fire("dtlb_resp", 
                        r.dtlb_resp_tag,
                        r.dtlb_resp_paddr,
                        r.dtlb_resp_fault,
                        r.dtlb_resp_miss,
                        entry[3],
                        entry[2],
                    )
                    budget -= 1
                else:
                    held_fifo.append(entry)
            else:
                remaining.append(entry)
        self._tlb_resp_fifo[:] = held_fifo + remaining

    def process_icache(self):
        from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp

        for req in self._icache_pending:
            # DECISION 1: the TB I-Cache responder walks the page table
            # for instruction fetches (Sv39 single-stage).  MPRV/MPP do
            # NOT apply to fetch — the walk uses the actual cur_priv.
            paddr, fi = self._sv39_walk_fetch(req)
            if fi.fault_code == 0:
                if self._is_addr_loaded(paddr):
                    # ADR-0052 D2: the responder honors the requested WIDTH.
                    # It reads the bytes AT `paddr`, so a window-sized
                    # request returns that window -- which matches
                    # ICacheCL._extract_window, because both are driven by
                    # the same aligned request address. The default is the
                    # whole line, so every current caller is unaffected; the
                    # front end asks for FT_SIZE once the assemble stages
                    # exist to consume it.
                    data = self.mem_read(paddr, size=req.icache_req_size)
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
            if self._ic_rand_en:
                # Opt-in random timing/order: the response is built
                # exactly as in default mode (data already read above);
                # only its DELIVERY is deferred to now + a fresh class
                # draw. It is queued whether or not the port is rdy.
                latency = _ic_rand_latency(self._ic_rand)
                self._icache_rand_queue.append(
                    [resp, self._dbg_cycle + latency]
                )
            elif self._rdy("icache_resp"):
                self._fire("icache_resp", resp)
            else:
                # ROUND-2 FIX (rdy-guard): the core's icache_resp is a
                # SINGLE-slot CalleeIfcCL (fetch_cl.py rdy: pending slot
                # must be empty).  Firing blindly overwrites an
                # un-consumed response (silent drop -> fetch hang) when
                # >1 response is produced in a cycle.  Hold at countdown 0
                # and retry next cycle (backpressure), mirroring
                # ICacheCL.up_forward_outputs (icache_cl.py:712-729).
                self._icache_resp_fifo.append([resp, 0])
        self._icache_pending.clear()
        if self._ic_rand_en:
            # Random among ready: deliver at most ONE response per cycle
            # (single-slot port), chosen uniformly from the entries whose
            # ready_cycle has arrived. If the port is not rdy, or nothing
            # is eligible, deliver nothing and leave the queue unchanged
            # (and draw no RNG -- a stalled cycle is not a decision).
            if self._rdy("icache_resp"):
                pick = _ic_pick_ready(
                    self._icache_rand_queue, self._dbg_cycle, self._ic_rand
                )
                if pick is not None:
                    resp, _ready_cycle = self._icache_rand_queue.pop(pick)
                    self._fire("icache_resp", resp)
            return
        remaining = []
        for entry in self._icache_resp_fifo:
            if entry[1] == 0:
                if self._rdy("icache_resp"):
                    self._fire("icache_resp", entry[0])
                else:
                    # backpressure: hold at countdown 0, retry next cycle
                    remaining.append(entry)
            else:
                remaining.append(entry)
        self._icache_resp_fifo[:] = remaining

    def process_dcache(self):
        from o3.interfaces.lsq_dcache_ifc import (
            LoadDCacheResp,
            StoreDCacheResp,
        )

        # Process stores FIRST — write to memory before any load reads.
        # This models a D-Cache store buffer: stores are committed to
        # the cache before same-cycle loads read.
        for req in self._dcache_store_pending:
            pa = self._norm_addr(req.phys_addr)
            _is_exit = pa == (self._cfg_exit_addr & 0xFFFFFFFF)
            if _is_exit:
                self.exit_code = req.data
                self.halted = True
                # Perf-counter standard block: print once right after the
                # simulation finishes (before the worker's RESULT line).
                if not self._perf_printed:
                    self._perf_printed = True
                    self._exit_hook()
                    # #129: the outstanding-cap report line, only when the
                    # randomness/cap machinery is enabled.  `runner/tests`
                    # read the same two values as attributes.
                    if self._ic_rand_en:
                        print(
                            f"[TB] ic_cap max_os={self._ic_max_outstanding} "
                            f"peak_os={self._ic_peak_outstanding} "
                            f"refusal_cycles={self._ic_refusal_cycles}",
                            flush=True,
                        )
            elif req.cbo_type == 4:
                # CBO.ZERO (plan-set DECISION 2, 2026-08-13): zero the
                # full 64-byte cache block.  The TB does the block
                # alignment — the core must NOT align (it carries the
                # raw EA).  INVAL/CLEAN/FLUSH fall through to the no-op
                # branch below.
                block_addr = pa & ~(req.size - 1)
                self.mem_write(block_addr, size=req.size, data=0)
            elif req.cbo_type in (1, 2, 3):
                # CBO.INVAL/CLEAN/FLUSH — cache-hint no-ops: no memory
                # write; still ack below (core must not decide which op
                # zeros — the TB emulation honors cbo_type only).
                pass
            else:
                self.mem_write(pa, size=req.size, data=req.data)
            resp = StoreDCacheResp(
                idx=req.idx,
                is_frag1=req.is_frag1,
                fault=0,
            )
            if self._cfg_mem_latency == 0:
                self._fire("lsq_dcache_store_resp", resp)
            else:
                self._dcache_store_resp_fifo.append(
                    [resp, self._cfg_mem_latency]
                )
        self._dcache_store_pending.clear()
        remaining = []
        for entry in self._dcache_store_resp_fifo:
            if entry[1] == 0:
                self._fire("lsq_dcache_store_resp", entry[0])
            else:
                remaining.append(entry)
        self._dcache_store_resp_fifo[:] = remaining

        # Process loads AFTER stores — reads see same-cycle store writes.
        held = []
        for req in self._dcache_load_pending:
            pa = self._norm_addr(req.paddr)
            data = self.mem_read(pa, size=req.size)
            resp = LoadDCacheResp(
                idx=req.idx,
                is_frag1=req.is_frag1,
                data=data,
                fault=0,
                cflow_hint=req.cflow_hint,
            )
            # VALIDATION-FIX (fp-ldst) / Batch 6: the LQ's dcache_resp
            # is a FIFO channel gated by rdy() (occupancy vs
            # cfg_ResponseBufferDepth). Firing without checking .rdy()
            # would overflow the FIFO ring and silently drop a load's
            # completion (the LQ entry stays in fsm='waiting_resp'
            # forever) -> ROB-head hang. Defer un-accepted responses to
            # the next cycle.
            if self._cfg_mem_latency == 0:
                if self._rdy("lsq_dcache_load_resp"):
                    self._fire("lsq_dcache_load_resp", resp)
                else:
                    held.append(req)
            else:
                self._dcache_load_resp_fifo.append([resp, self._cfg_mem_latency])
        remaining = []
        for entry in self._dcache_load_resp_fifo:
            if entry[1] == 0:
                if self._rdy("lsq_dcache_load_resp"):
                    self._fire("lsq_dcache_load_resp", entry[0])
                else:
                    held.append(entry[0])
            else:
                remaining.append(entry)
        self._dcache_load_resp_fifo[:] = remaining
        self._dcache_load_pending[:] = held

    def process_va_probe(self):
        if self.state_va_probe_phase == 2 and self._va_probe_fifo:
            from o3.interfaces.lsq_dcache_ifc import VAProbeResp

            head = self._va_probe_fifo[0]
            tag = head["tag"]
            if head["has_pa"]:
                paddr = head["paddr"]
                hit = (paddr >> 6) & 1 == 0
                data = self.mem_read(paddr, size=8) if hit else 0
            else:
                hit = False
                data = 0
            self._fire("dcache_va_probe_resp", 
                VAProbeResp(tag=tag, hit=hit, data=data)
            )

    def process_interrupt(self):
        self._fire("interrupt_in", [False] * self._cfg_max_threads)

    def tick_ff(self, reset):
        if reset:
            self.halted = False
            self.exit_code = None
            self._dbg_cycle = 0
            self._perf_printed = False
            self._tlb_pending.clear()
            self._icache_pending.clear()
            self._dcache_load_pending.clear()
            self._dcache_store_pending.clear()
            self._tlb_resp_fifo.clear()
            self._icache_resp_fifo.clear()
            # Reset is the TB's only simulation start: re-seed the random
            # I-cache responder here so a run's latency/order sequence is
            # a pure function of PYO3_IC_RAND_SEED.
            self._ic_rand.seed(self._ic_rand_seed)
            self._icache_rand_queue.clear()
            # #129 report records: a run's count is reset with its queue.
            self._ic_peak_outstanding = 0
            self._ic_refusal_cycles = 0
            self._ic_last_refusal_cycle = -1
            self._dcache_load_resp_fifo.clear()
            self._dcache_store_resp_fifo.clear()
            self.state_va_probe_phase = 0
            self.state_va_probe_tag = 0
            self._va_probe_fifo.clear()
            self._pte_wb_pending.clear()
            self._walk_capture = None
        else:
            # Decrement countdowns in all response FIFOs.  ROUND-2 FIX:
            # do not decrement below 0 — the icache_resp fifo now holds
            # backpressured responses at countdown 0 (rdy-guard) that must
            # stay at 0 until the core accepts them.
            self._dbg_cycle += 1
            # #129: sample peak accepted-outstanding once per edge.  A
            # request accepted during this cycle's update phase is already
            # in `_icache_pending`, so this captures the real peak.
            if self._ic_rand_en:
                _out = len(self._icache_pending) + len(
                    self._icache_rand_queue
                )
                if _out > self._ic_peak_outstanding:
                    self._ic_peak_outstanding = _out
            for entry in self._tlb_resp_fifo:
                if entry[1] > 0:
                    entry[1] -= 1
            for entry in self._icache_resp_fifo:
                if entry[1] > 0:
                    entry[1] -= 1
            for entry in self._dcache_load_resp_fifo:
                if entry[1] > 0:
                    entry[1] -= 1
            for entry in self._dcache_store_resp_fifo:
                if entry[1] > 0:
                    entry[1] -= 1
            # VA probe phase machine (FIFO head serviced per 3-cycle slot)
            if self.state_va_probe_phase == 0:
                if self._va_probe_fifo:
                    self.state_va_probe_tag = self._va_probe_fifo[0]["tag"]
                    self.state_va_probe_phase = 1
            elif self.state_va_probe_phase == 1:
                self.state_va_probe_phase = 2
            elif self.state_va_probe_phase == 2:
                self.state_va_probe_phase = 0
                if self._va_probe_fifo:
                    self._va_probe_fifo.pop(0)

    # --- deferred Svadu A/D writeback (freshness gate) ----------
    #
    # A two-stage walk's Svadu A/D writeback is an architecturally
    # visible memory side effect: once it lands, every later reader
    # sees the updated PTE.  The capture a request carries can be
    # STALE -- the model re-issues the translation under a fresh
    # capture and discards the stale request's result, but a
    # writeback already performed under the stale capture cannot be
    # discarded the same way.  (Hypervisor svadu tests: the first
    # hsv.w translation request was captured with hgatp=0; the
    # walker performed the writeback under that bare capture, the
    # A/D bits landed, and the re-issued request's walk then saw
    # them set and faulted on the data access instead of on the
    # G-stage write denial -- wrong fault, mtval2 = 0.)
    #
    # So a writeback produced by a process_tlb-served walk is not
    # written to memory at walk time.  It is registered here as a
    # pending implicit update, keyed by the PTE's SPA and vouched
    # for by the capture key(s) that produced or consumed it:
    #
    #   * PTE reads in every walker consult the pending table
    #     (overlay), so the update is visible to translations
    #     exactly as if it had landed -- and a walk that reads
    #     through the overlay adopts (vouches for) the entry under
    #     its own capture.
    #   * A fresher request for the same capture identity
    #     SUPERSEDES: serving it first drops the older generation's
    #     vouch from every pending entry, and an entry left with no
    #     vouching capture is dropped -- its writeback never lands.
    #     That is what retires the stale hsv.w writeback: the
    #     re-issued request is served before any data access
    #     consumes the entry, and the fresh walk then faults on the
    #     G-stage write denial before any writeback of its own.
    #   * The entry lands in memory (flush) when the data access it
    #     belongs to is actually issued on the D-cache PA path --
    #     the implicit store is architecturally prior to the access
    #     that needed the translation -- or when a load reads the
    #     PTE itself.  An explicit store overlapping the PTE drops
    #     the entry instead: the store's data replaces the PTE.
    #
    # Walks invoked directly (not served by process_tlb) carry no
    # capture context: their writeback lands immediately, exactly
    # as before.
    def _pte_wb_overlay(self, addr):
        """Pending Svadu writeback value for addr, or None."""
        ent = self._pte_wb_pending.get(addr)
        if ent is None:
            return None
        if self._walk_capture is not None:
            key, cgen = self._walk_capture
            ent["keys"][key] = cgen
        return ent["value"]

    def _register_pte_wb(self, pte_spa, value, data_page):
        key, cgen = self._walk_capture
        ent = self._pte_wb_pending.get(pte_spa)
        if ent is None:
            ent = {"value": value, "keys": {}, "data_page": None}
            self._pte_wb_pending[pte_spa] = ent
        ent["value"] = value
        ent["keys"][key] = cgen
        if data_page is not None:
            ent["data_page"] = data_page

    def _drop_superseded_pte_wb(self, key, cgen):
        """Drop vouches held by older generations of capture `key`:
        a request under (key, cgen) supersedes them, so a pending
        writeback vouched for only by those generations is stale
        and must never land."""
        for pte_spa in list(self._pte_wb_pending):
            ent = self._pte_wb_pending[pte_spa]
            old = ent["keys"].get(key)
            if old is not None and old < cgen:
                del ent["keys"][key]
                if not ent["keys"]:
                    del self._pte_wb_pending[pte_spa]

    def _flush_pte_wb_for_access(self, paddr, size, is_load):
        """Land the pending Svadu writebacks a real access consumes:
        entries whose translation this access uses (same data page)
        flush before it; a load of the PTE itself flushes its
        entry; an explicit store overlapping the PTE drops the
        entry (the store's data supersedes the implicit update)."""
        if not self._pte_wb_pending:
            return
        lo = self._norm_addr(paddr)
        page = lo >> 12
        hi = lo + max(size, 1)
        for pte_spa in list(self._pte_wb_pending):
            ent = self._pte_wb_pending[pte_spa]
            if ent["data_page"] is not None and ent["data_page"] == page:
                self.mem_write(pte_spa, 8, ent["value"])
                del self._pte_wb_pending[pte_spa]
            elif lo < pte_spa + 8 and pte_spa < hi:
                if is_load:
                    self.mem_write(pte_spa, 8, ent["value"])
                del self._pte_wb_pending[pte_spa]

    def _sv39_walk(self, req):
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
            return self._two_stage_walk(req)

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
            pte = self._fwd_probe(pte_paddr)
            if pte is None:
                pte = self._pte_wb_overlay(pte_paddr)
            if pte is None:
                pte = self.mem_read(pte_paddr, 8) & ((1 << 64) - 1)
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

    def _two_stage_walk(self, req):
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
        # Svadu writebacks produced by this walk, deferred under a
        # capture (freshness gate); registered at the walk's exits.
        wb_stash = []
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
                pte = self._fwd_probe(pte_paddr)
                if pte is None:
                    pte = self._pte_wb_overlay(pte_paddr)
                if pte is None:
                    pte = self.mem_read(pte_paddr, 8) & ((1 << 64) - 1)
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
                pte = self._fwd_probe(pte_spa)
                if pte is None:
                    pte = self._pte_wb_overlay(pte_spa)
                if pte is None:
                    pte = self.mem_read(pte_spa, 8) & ((1 << 64) - 1)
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
                    # Writeback succeeded: set the A/D bits.  Under
                    # a capture the update is deferred (freshness
                    # gate -- see _pte_wb_overlay); a direct walk
                    # writes it to memory immediately, as before.
                    if self._walk_capture is None:
                        self.mem_write(pte_spa, 8, pte | ad)
                    else:
                        wb_stash.append((pte_spa, pte | ad))
                break
            if gpa is None:
                # VS-stage walk failed → guest-page-fault, mtval2=0.
                return (0, _gfault(0))

        # --- Final data access: GPA → SPA through the G-stage ---
        spa, gfi = _gwalk(gpa, need_write=not is_load)
        if gfi.fault_valid:
            for pte_spa_wb, wb_val in wb_stash:
                self._register_pte_wb(pte_spa_wb, wb_val, None)
            # G-stage fault on the final data access: mtval2=0 (not an
            # implicit PTE access).
            return (0, _gfault(0))
        for pte_spa_wb, wb_val in wb_stash:
            self._register_pte_wb(pte_spa_wb, wb_val,
                                  self._norm_addr(spa) >> 12)
        return (spa, FaultInfo())

    def _sv39_walk_fetch(self, req):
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
            pte = self._fwd_probe(pte_paddr)
            if pte is None:
                pte = self._pte_wb_overlay(pte_paddr)
            if pte is None:
                pte = self.mem_read(pte_paddr, 8) & ((1 << 64) - 1)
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

    def load_elf(self, elf_path):
        """Load a RISC-V ELF executable into memory using pyelftools.

        Reads PT_LOAD segments and writes them into the paged sparse
        memory. Sets self.elf_entry from the ELF header's e_entry field.

        Spec reference: ADR 0012 §Memory model.
        """
        from elftools.elf.constants import P_FLAGS
        from elftools.elf.elffile import ELFFile

        with open(elf_path, "rb") as f:
            elf = ELFFile(f)
            self.elf_entry = elf.header["e_entry"]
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
                        self._cfg_exit_addr = sym["st_value"]
                        break
            for segment in elf.iter_segments():
                if segment.header["p_type"] == "PT_LOAD":
                    vaddr = segment.header["p_vaddr"]
                    filesz = segment.header["p_filesz"]
                    memsz = segment.header["p_memsz"]
                    data = segment.data()
                    self.load_segment(vaddr, data, memsz=memsz)

    def _cpu_trap_impl(self, fault_info, fault_pc=0):
        tid = 0
        fc = fault_info.fault_code
        mstatus_csr = 0x300  # standard RISC-V mstatus
        mtvec_csr = 0x305  # standard RISC-V mtvec
        stvec_csr = 0x105  # standard RISC-V stvec
        sepc_csr = 0x141  # standard RISC-V sepc
        scause_csr = 0x142  # standard RISC-V scause
        medeleg_csr = 0x302  # standard RISC-V medeleg
        # ADR 0038 relocated MISCREG_PRV from key 1 (fflags collision) to
        # MISCREG_PRV_KEY = 0x80000001 — stale key 1 read fflags (0x001).
        prv_key = MISCREG_PRV_KEY
        if fc == 0:
            # Return-from-trap (mret/sret/mnret): the CSR SFU owns the
            # priv/mstatus update via trap_write (SRET uses SPP, MRET/
            # MNRET use MPP). No state mutation here; Commit redirects
            # to fault_addr (mepc/sepc).
            return None
        # Exception (ecall, ebreak, illegal instruction, fetch fault,
        # translation fault, etc.) — ADR 0040: the head-time generator
        # (commit_cl._build_head_trap_dict → csr_file.trap_write) OWNS
        # the mcause/mepc/mtval/priv/mstatus update for ALL exceptions.
        # This TB handler no longer mutates ISA state — it only returns
        # the redirect PC (mtvec, or stvec when the exception was
        # delegated) so Commit's trap redirect works.
        # Delegation check (READ-only): when the fault was taken from
        # S/U mode and medeleg bit fc is set, the trap goes to stvec
        # (the head dict already wrote scause/sepc/SPP + kept PRV=S).
        _cur_prv_r = self._csr_get(tid, prv_key, 3)
        _medeleg_r = self._csr_get(tid, medeleg_csr, 0)
        if _cur_prv_r != 3 and (_medeleg_r >> fc) & 1:
            _svec = self._csr_get(tid, stvec_csr, 0x80000004)
            _scause_r = self._csr_get(tid, scause_csr, fc)
            if (_svec & 0x3) == 1:
                return (_svec & ~0x3) + 4 * _scause_r
            return _svec & ~0x3
        _mvec = self._csr_get(tid, mtvec_csr, 0x80000004)
        _mcause_v = self._csr_get(tid, 0x342, fc)
        if (_mvec & 0x3) == 1:
            return (_mvec & ~0x3) + 4 * _mcause_v
        return _mvec & ~0x3

    def cpu_trap(self, fault_info, fault_pc=0):
        result = self._cpu_trap_impl(fault_info, fault_pc)
        self._trace_req("cpu_trap", (fault_info, fault_pc, result))
        return result

    def wb_fault(self, *args):
        self._trace_req("wb_fault", args)
        return None

    def tlbi_inv(self, *args):
        self._trace_req("tlbi_inv", args)
        return None

    def snoop_inv(self, *args):
        self._trace_req("snoop_inv", args)
        return None

    def icache_req_rdy(self):
        """I-cache request accept: false at the outstanding cap (#129).

        Active only in random mode with a non-zero cap.  `outstanding` counts
        requests the TB has ACCEPTED and not delivered -- the same two lists
        `up_icache_resp` moves between -- so capacity is freed by delivery,
        not by acceptance.  Cap 0 / random off are always true, leaving the
        default path byte-identical.
        """
        if not self._ic_rand_en or self._ic_max_outstanding == 0:
            return True
        outstanding = len(self._icache_pending) + len(
            self._icache_rand_queue
        )
        if outstanding >= self._ic_max_outstanding:
            if self._ic_last_refusal_cycle != self._dbg_cycle:
                self._ic_last_refusal_cycle = self._dbg_cycle
                self._ic_refusal_cycles += 1
            return False
        return True


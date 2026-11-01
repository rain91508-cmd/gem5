"""O3CoreCachehierTbCL - cache-hierarchy testbench for O3CoreCL.

Spec reference: docs/superpowers/plans/2026-10-31-plan-set-icache-vipt.md
section 5 (TB work, ruled Q8/Q10) and docs/block_spec_cl/ICache_Block_Spec.md
(the VIPT restate).

Composition (the ruled mechanism):
  - The core's ``icache_req``/``icache_resp`` fetch ports are served by a real
    ``ICacheV2CL`` (VIPT) -- NO live-memory fetch interception.  The inherited
    bare-metal I-responder is disconnected: its handler is never registered on
    the core's ``icache_req`` port and its buffers stay empty, so the real cache
    is the only thing that answers fetches.
  - ``ICacheV2CL``'s ``itlb_req``/``itlb_resp`` wire (``//=``) to a real
    ``ITLBCL`` (16-entry FA + true LRU, Sv39 walker inside).  The walker's PTE
    reads go through the injected ``mem_read`` callback backed by the TB's
    paged sparse memory (with the D-cache store-forward overlay, the same
    visibility contract the bare-metal fetch walker used).
  - ``ICacheV2CL``'s ``mem_req``/``mem_resp`` are backed by the TB memory with
    configurable fill latency (env ``PYO3_IC_MEM_LAT``, default
    ``O3Params.L2_IC_LATENCY``, minimum 1 -- a response must cross a register
    edge or the fetch<->cache chain becomes a same-cycle combinational loop).
  - The core's ``icache_flush`` (the Q12 Commit flush driver, fire-and-forget)
    wires to ``ICacheV2CL``'s ``flush_req``; ``flush_ack`` is simply consumed
    (the model side never waits on it).  Q16 (Spec Section 1.7 as updated): a
    type-0 flush additionally pulses ``ITLBCL.itlb_invalidate`` (cache lines
    AND all ITLB entries); types 1/2 flush cache lines only.
  - Everything D-side (loads/stores, DTLB walks, VA probe, magic exit store)
    is the bare-metal TB's, reused byte-identically via subclassing.

Selection: env ``PYO3_TB=cachehier`` picks this TB in the runner entry points;
unset/anything else keeps ``O3CoreBareMetalTbCL`` (the default, untouched).

CL scheduling note (why the fetch<->cache loop is bridged by method
monkey-patching and not ``//=``): the core carries the scheduler-cycle-break
constraints ``M(icache_resp) < U(fetch.up_dispatch / decode.up_dispatch /
bpu.up_process)`` and fetch's ``up_dispatch`` both calls ``icache_req`` and
consumes ``icache_resp``; a resolved method net would close the loop
``up_dispatch < cache.up_process < up_issue < up_forward < up_dispatch`` into a
constraint cycle.  The bare-metal TB has always sat outside the scheduler via
post-apply method wiring; this TB keeps exactly that proven pattern for the
core<->cache loop (the cache's responses cross fetch's ``@update_ff`` pending
buffer, so no same-cycle data dependency is lost) and uses plain ``//=`` for
the cache<->ITLB pair, whose constraint graph is acyclic.
"""

import os
import sys

_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from o3.icache_v2_cl import ICacheV2CL
from o3.interfaces.icache_flush_ifc import FLUSH_INVALIDATE_ALL
from o3.interfaces.icache_mem_ifc import ICacheMemResp
from o3.itlb_cl import ITLBCL
from o3.params import O3Params as P
from o3_testbench.o3_core_bare_metal_tb_cl import (
    O3CoreBareMetalTbCL,
    _settle_should_never_fire,
    read_elf_entry,
)
from pymtl3 import (
    update_ff,
    update_once,
)


# VIPT geometry default (plan-set section 5.4): 16 KB, 4-way, 64 B lines ->
# 64 sets x 64 B = 4 KB index span -- exactly at the Q3 limit
# (IndexWidth + BlockOffsetWidth = 12 <= PageOffsetWidth).
IC_CACHE_SIZE = 16 * 1024
IC_ASSOC = 4
IC_LINE_SIZE = P.CacheBlkSize  # 64
ITLB_SIZE = 16  # ITLBCL default (spec 2.2)


def _ic_mem_latency_from_env():
    """Fill latency for ICacheV2CL line fetches (env PYO3_IC_MEM_LAT).

    Default P.L2_IC_LATENCY; minimum 1 (the response must cross a register
    edge -- see the module docstring).
    """
    raw = os.environ.get("PYO3_IC_MEM_LAT", "")
    try:
        lat = int(raw) if raw else P.L2_IC_LATENCY
    except ValueError:
        lat = P.L2_IC_LATENCY
    return max(1, lat)


class O3CoreCachehierTbCL(O3CoreBareMetalTbCL):
    """Bare-metal testbench with the real VIPT I-cache in the fetch path.

    Reuses O3CoreBareMetalTbCL wholesale (memory model, D-side responders,
    DTLB walker plumbing, trap handler, perf counters) and replaces only the
    I-side: fetches are served by ICacheV2CL + ITLBCL instead of the TB's
    live-memory responder.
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
    ):
        super().construct(
            exit_addr,
            max_threads=max_threads,
            mem_latency=mem_latency,
            tlb_latency=tlb_latency,
            cacheline_size=cacheline_size,
            max_cycles=max_cycles,
            cfg_initial_pc=cfg_initial_pc,
            cfg_l2_enable=cfg_l2_enable,
            cfg_predict_latency=cfg_predict_latency,
            cfg_cpred_l2_type=cfg_cpred_l2_type,
        )

        # ------------------------------------------------------------------
        # Real I-cache + ITLB siblings (plan-set Q8/Q9/Q10)
        # ------------------------------------------------------------------
        s._cfg_ic_mem_latency = _ic_mem_latency_from_env()

        s.icache = ICacheV2CL(
            cfg_cache_size=IC_CACHE_SIZE,
            cfg_assoc=IC_ASSOC,
            cfg_cache_line_width=IC_LINE_SIZE,
            cfg_max_threads=max_threads,
            cfg_thread_id_width=P.ThreadIdWidth,
        )
        s.itlb = ITLBCL(
            mem_read=s._itlb_walk_mem_read,
            cfg_itlb_size=ITLB_SIZE,
            cfg_max_threads=max_threads,
            cfg_thread_id_width=P.ThreadIdWidth,
        )

        # cache <-> ITLB: resolved method nets (acyclic constraint graph).
        s.icache.itlb_req //= s.itlb.itlb_req
        s.icache.itlb_resp //= s.itlb.itlb_resp

        # ------------------------------------------------------------------
        # I-side line-fill memory responder (ICacheMemReq -> TB memory ->
        # ICacheMemResp with PYO3_IC_MEM_LAT countdown latency)
        # ------------------------------------------------------------------
        # Same shape as the bare-metal D-side responders: the CallerIfcCL
        # handler buffers the request; an @update_once block reads TB memory
        # and queues the response at now + latency; @update_ff decrements the
        # countdown (never below 0); delivery is gated on cache.mem_resp.rdy().
        s._ic_mem_pending = []  # list of ICacheMemReq
        s._ic_mem_resp_fifo = []  # list of [ICacheMemResp, countdown]

        def _ic_mem_req_method(req):
            s._ic_mem_pending.append(req)

        s._ic_mem_req_method = _ic_mem_req_method

        @update_once
        def up_ic_mem():
            for req in s._ic_mem_pending:
                paddr = s._norm_addr(req.mem_req_paddr)
                data = s._ic_fill_read(paddr, req.mem_req_size)
                # An unloaded page is an uncorrectable memory error: the cache
                # answers instruction access fault (mcause 1) to every waiter,
                # mirroring the bare-metal responder's fetch-fault policy for
                # pages no ELF segment or handler ever populated.
                error = not s._is_addr_loaded(paddr)
                resp = ICacheMemResp(
                    mem_resp_valid=True,
                    mem_resp_data=data,
                    mem_resp_mshr_id=req.mem_req_mshr_id,
                    mem_resp_error=error,
                )
                s._ic_mem_resp_fifo.append([resp, s._cfg_ic_mem_latency])
            s._ic_mem_pending.clear()
            remaining = []
            for entry in s._ic_mem_resp_fifo:
                if entry[1] <= 0:
                    if s.icache.mem_resp.rdy():
                        s.icache.mem_resp(entry[0])
                    else:
                        # backpressure: hold at countdown 0, retry next cycle
                        remaining.append(entry)
                else:
                    remaining.append(entry)
            s._ic_mem_resp_fifo = remaining

        s.up_ic_mem = up_ic_mem

        @update_ff
        def up_ic_mem_tick():
            if s.reset:
                s._ic_mem_pending.clear()
                s._ic_mem_resp_fifo.clear()
            else:
                for entry in s._ic_mem_resp_fifo:
                    if entry[1] > 0:
                        entry[1] -= 1

        s.up_ic_mem_tick = up_ic_mem_tick

        # Run header: a row must name the TB and cache config it ran against
        # (project convention).  Printed last so it cannot perturb model
        # object allocation order (ADR-0053).
        print(
            f"[TB] tb=cachehier "
            f"ic={IC_CACHE_SIZE >> 10}KB:{IC_ASSOC}way:{IC_LINE_SIZE}B:"
            f"{IC_CACHE_SIZE // (IC_ASSOC * IC_LINE_SIZE)}sets "
            f"itlb={ITLB_SIZE}fa mem_lat={s._cfg_ic_mem_latency} "
            f"threads={max_threads}",
            flush=True,
        )

    # ------------------------------------------------------------------
    # ITLB walk PTE reads: TB memory with the D-cache store-forward overlay
    # (same visibility contract as the bare-metal fetch walker's PTE reads --
    # `_sv39_walk_fetch` in the parent class).
    # ------------------------------------------------------------------

    def _itlb_walk_mem_read(s, paddr):
        paddr = s._norm_addr(paddr)
        pte = s._dcache_fwd_probe(paddr)
        if pte is None:
            pte = s.mem_read(paddr, 8)
        return pte & ((1 << 64) - 1)

    def _ic_fill_read(s, paddr, size):
        """Read a `size`-byte line fill, overlaying captured same-cycle stores.

        Byte-lane accurate word-wise application of `_dcache_fwd_probe`, so a
        store draining this cycle is visible to a fill read this cycle
        regardless of intra-cycle block order.
        """
        val = 0
        for off in range(0, size, 8):
            word = s._dcache_fwd_probe(paddr + off)
            if word is None:
                word = s.mem_read(paddr + off, 8)
            val |= (word & ((1 << 64) - 1)) << (off * 8)
        return val

    # ------------------------------------------------------------------
    # I-side method bridges (registered post-apply in wire_handlers)
    # ------------------------------------------------------------------

    def _ic_req_to_cache(s, req):
        s.icache.icache_from_fetch(req)

    def _ic_req_rdy(s):
        return s.icache.icache_from_fetch.rdy()

    def _ic_resp_to_fetch(s, resp):
        s.core.icache_resp(resp)

    def _ic_resp_rdy(s):
        return s.core.icache_resp.rdy()

    def _ic_flush_to_cache(s, req):
        s.icache.flush_req(req)
        # Q16 (Spec Section 1.7 as updated): a type-0 flush invalidates cache
        # lines AND all ITLB entries (sfence.vma must invalidate address-
        # translation caches).  Types 1/2 stay cache-lines-only.
        if req.flush_req_type == FLUSH_INVALIDATE_ALL:
            s.itlb.itlb_invalidate()

    def _ic_flush_rdy(s):
        return s.icache.flush_req.rdy()

    def _ic_flush_ack_sink(s, ack):
        # Fire-and-forget (Q12): the model side never waits on flush_ack.
        return None

    # ------------------------------------------------------------------
    # wire_handlers: everything the bare-metal TB wires, then re-point the
    # I-side at the real cache.  The inherited live-memory I-responder handler
    # registered by super().wire_handlers() is replaced here and never sees a
    # request.
    # ------------------------------------------------------------------

    def wire_handlers(s):
        super().wire_handlers()

        # Fetch request -> ICacheV2CL (accept gated on the cache's TWB/MSHR/
        # flush state, so Fetch holds refused requests).
        s.core.icache_req.method = s._ic_req_to_cache
        s.core.icache_req.rdy.method = s._ic_req_rdy

        # ICacheV2CL response -> Fetch (single pending slot on the core side).
        s.icache.icache_to_fetch.method = s._ic_resp_to_fetch
        s.icache.icache_to_fetch.rdy.method = s._ic_resp_rdy

        # Q12 Commit flush driver -> cache flush port; ack consumed.
        s.core.icache_flush.method = s._ic_flush_to_cache
        s.core.icache_flush.rdy.method = s._ic_flush_rdy
        s.icache.flush_ack.method = s._ic_flush_ack_sink
        s.icache.flush_ack.rdy.method = lambda: True

        # Line fills -> TB memory responder.
        s.icache.mem_req.method = s._ic_mem_req_method
        s.icache.mem_req.rdy.method = lambda: True


def run_elf(
    elf_path,
    exit_addr=0x80001000,
    max_cycles=1_000_000,
    mem_latency=0,
    tlb_latency=0,
    max_threads=1,
    **kwargs,
):
    """Run a RISC-V ELF on the cache-hierarchy testbench.

    Same contract as o3_core_bare_metal_tb_cl.run_elf: returns the magic-store
    exit code, raises TimeoutError when max_cycles is exceeded.
    """
    from pymtl3 import DefaultPassGroup

    elf_entry = read_elf_entry(elf_path)
    dut = O3CoreCachehierTbCL(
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
        _settle_should_never_fire(dut)
    raise TimeoutError(f"ELF {elf_path} did not halt within {max_cycles} cycles")

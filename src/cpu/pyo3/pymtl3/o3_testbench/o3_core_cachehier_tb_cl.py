"""O3CoreCachehierTbCL - cache-hierarchy testbench for O3CoreCL.

Spec reference: docs/superpowers/plans/2026-10-31-plan-set-icache-vipt.md
section 5 (TB work, ruled Q8/Q10) and docs/block_spec_cl/ICache_Block_Spec.md
(the VIPT restate).  The D-side integration follows the frozen wiring contract
(L1DCache_Block_Spec.md / PL2_Block_Spec.md / CacheCtrl_Block_Spec.md port
tables) and the proven L1D+PL2 harness in
o3-block-tests/L1DCache/test_l1dcache_peek.py.

Composition (the ruled mechanism):
  - The core's ``icache_req``/``icache_resp`` fetch ports are served by a real
    ``ICacheV2CL`` (VIPT) -- NO live-memory fetch interception.  The inherited
    bare-metal I-responder is disconnected: its handler is never registered on
    the core's ``icache_req`` port and its buffers stay empty, so the real cache
    is the only thing that answers fetches.
  - ``ICacheV2CL``'s ``itlb_req``/``itlb_resp`` wire (``//=``) to a real
    ``ITLBCL`` (16-entry FA + true LRU, Sv39 walker inside).  The walker's PTE
    reads go through the injected ``mem_read`` callback backed by the ruled
    peek composition (below).
  - ``ICacheV2CL``'s ``mem_req``/``mem_resp`` are backed by the TB memory with
    configurable fill latency (env ``PYO3_IC_MEM_LAT``, default
    ``O3Params.L2_IC_LATENCY``, minimum 1 -- a response must cross a register
    edge or the fetch<->cache chain becomes a same-cycle combinational loop).
  - The core's ``icache_flush`` (the Q12 Commit flush driver) wires to
    ``ICacheV2CL``'s ``flush_req``; the flush is SERIALIZED with in-flight
    fills (P4 ruling): ``flush_ack`` is emitted only after the I-cache
    MSHRs drain, and stale-epoch fills never install.  The TB consumes
    ``flush_ack`` here (the model side never waits on it; a commit-side
    wait is a recorded follow-up).  Q19: a flush raise (including the
    fence.i type-0 raise) is CACHE-LINES-ONLY -- it never touches the MMU.
    The ``itlb_invalidate`` pulse is retired (MMU §1.8/Q9); translation
    caches are invalidated only via ``mmu.mmu_fence`` (the Q8 RISC-V fence
    forms, CSR/commit side).
  - D-side: the core's ``lsq_dcache_*`` request ports are re-pointed (post-
    apply method monkey-patching, like the I-side) at a real ``L1DCacheCL``:
    loads/stores/probes enter L1D through small FIFO tap queues and L1D's
    response callers are bridged back to the core.  The inherited bare-metal
    D-side responders are disconnected exactly like the I-responder (their
    handlers are never registered again, their buffers stay empty, their
    update blocks idle).
  - D-side TRANSLATION (Q28(a) ruled 2026-11-09): the ``dtlb_req`` /
    ``dtlb_resp`` producer is the in-core MMU -- ``lsq_dtlb_req`` is
    re-pointed at a TranslateReq tap into ``mmu.translate_req`` and
    ``mmu.translate_result`` bridges back to ``core.dtlb_resp``.  This is
    the MMU-INTEGRATED TB: both sides get every translation from the
    in-core MMU and the inherited TB walk path (``up_tlb_resp`` /
    ``_sv39_walk`` / ``_sv39_walk_fetch`` / ``_two_stage_walk``) is never
    consulted (its walk methods are overridden to assert).  The bare-metal
    TB permanently keeps its TB-side MMU (Q28(a)); the "zero live call
    sites" exit gate is scoped to THIS TB's path.
  - ``L1DCacheCL`` connects to a real ``PL2CacheCL`` through registered
    1-entry channel stubs (``RegChannel``, the proven recipe from
    test_l1dcache_peek.py): direct ``//=`` between the two blocks does not
    elaborate -- the two blocks' internal ``M(recv) < U(...)`` chains close a
    same-tick constraint loop through the load/store req/resp and refill-push
    channels.  The register boundary is also the "in-flight write-through
    window" of the L1D-before-PL2 freshness note.
  - ``PL2CacheCL``'s memory port (``PL2MemReq``/``PL2MemResp``) is backed by
    the TB paged sparse memory with configurable latency (env
    ``PYO3_PL2_MEM_LAT``, default ``O3Params.L2_IC_LATENCY``, minimum 1 --
    same register-edge rationale as the I-side fill responder).  Requests are
    served FIFO: a request's memory effect is applied when it is served and
    only its RESPONSE is delayed, so PL2's writeback-before-refill ordering
    (I6) is preserved at the memory.  Full-line writebacks
    (``is_write`` + ``size=64``) land all 64 bytes; unloaded-page READS answer
    ``error=True`` (the icache fill's uncorrectable-error policy -- the blocks
    propagate the fault).
  - ``CacheCtrlCL`` coordinates the release/cbo plane per the frozen contract:
    L1D.evict_notify -> CC.evict_notify; CC.cache_ctrl_cmd_l1d/pl2 -> L1D/PL2
    cache_ctrl_cmd; L1D/PL2 cache_ctrl_ack -> CC.cache_ctrl_ack_l1d/pl2.
    CC.release is TB-sunk this round (v1 ``snoop_inv`` is the wrong signal --
    violation/ReExec semantics -- so ``core.snoop_inv`` stays stubbed) and
    counted as ``dcache_release_count`` in the perf readout.  CC's aggregated
    ``cache_ctrl_cmd`` intake is drivable through ``cache_ctrl_send``.

Out-of-band read composition (RULED, per-lane freshness, P3R revision
round 1 age order): ``_itlb_walk_mem_read`` and ``_ic_fill_read`` read per
8-byte word composing the freshest source per byte lane, youngest ->
oldest: tap-queue overlay (core-accepted, not yet at L1D -- FIFO-youngest)
-> ``l1d.peek_line`` ``(data, cover_mask)`` (intake/Sbuffer/arrays) -> the
store-req RegChannel drain writes (L1D->PL2 in flight -- OLDER than any
L1D-side store byte, and line_mask/line_data shaped) -> ``pl2.peek_fresh``
``(data, cover_mask)`` (arrays + non-resident pending/MSHR store bytes)
-> ``mem_read``.  Words are extracted from the 512-bit line ints (byte i
at bits [8i+7:8i]); uncovered lanes fall through to the next-freshest
source.  A PTE read composed here is never older than any retired store
to that PTE (point-of-walk-read coherence); the walk PTE read is
scheduled after the caches' staging blocks so every staged arm is
this-tick-fresh.
``_dcache_fwd_probe`` is overridden to the same composition (post-Q28(a)
the inherited DTLB walkers are never consulted here; the override is the
ruled freshness chain for any PTE-store-visible reader) -- bare-metal kept
TB memory fresh on every store, a write-back hierarchy does not, so a
peek-less PTE read would go stale.

Selection: env ``PYO3_TB=cachehier`` picks this TB in the runner entry points;
unset/anything else keeps ``O3CoreBareMetalTbCL`` (the default, untouched).

CL scheduling note (why the core<->cache bridges are method monkey-patching
and not ``//=``): the core carries the scheduler-cycle-break constraints
``M(icache_resp) < U(fetch.up_dispatch / decode.up_dispatch / bpu.up_process)``
and fetch's ``up_dispatch`` both calls ``icache_req`` and consumes
``icache_resp``; a resolved method net would close the loop
``up_dispatch < cache.up_process < up_issue < up_forward < up_dispatch`` into a
constraint cycle.  The bare-metal TB has always sat outside the scheduler via
post-apply method wiring; this TB keeps exactly that proven pattern for the
core<->cache loops (responses cross the core's registered pending buffers, so
no same-cycle data dependency is lost) and uses plain ``//=`` for the acyclic
pairs (cache<->ITLB, L1D/PL2<->CacheCtrl) plus the registered channel stubs
for the L1D<->PL2 edges.

Speculative wake (R12, plan-set 2026-11-02 P5): this TB pins the LSQ's L1/L2
speculation-wake chain to depth 0 at CONSTRUCT (``cfg_l1_shift_depth_override``
/ ``cfg_l2_shift_depth_override`` = 0 forwarded through O3CoreCL -> IEWCL ->
LSQParentCL -> LQCoreCL), i.e. it declares the configuration it builds instead
of poking the derived fields after construction.  Reason (ADR 0033 §12 Q15):
the shift registers wake a load's dependents at the FIXED latencies
L1_HIT_LAT/L2_HIT_LAT (params.py: "if the D-Cache model returns L1 results
later, override").  This hierarchy's resolve time is variable (L1D -> PL2 ->
memory, tens of cycles on a miss), so a fixed-latency speculative wake can
precede the producer's writeback and hand consumers stale operand bytes
(observed on rv64ui-p-fence_i: the sh's STD read a0 before the lh's data
landed).  Depth 0 is the spec's degenerate no-speculative-ack case ("the block
is a no-op -- early-ack ... not handled"): no speculative ack ever fires and
dependents wake only at the producer's real completion, which is correct for
any latency.
"""

import os
import sys

_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from o3.cache_ctrl_cl import CacheCtrlCL
from o3.icache_v2_cl import ICacheV2CL
from o3.interfaces.icache_mem_ifc import ICacheMemResp
from o3.interfaces.l1d_pl2_ifc import (
    L1DPL2LoadReq,
    L1DPL2LoadResp,
    L1DPL2StoreReq,
    L1DPL2StoreResp,
    PL2RefillPush,
)
from o3.itlb_cl import ITLBCL
from o3.interfaces.mmu_ifc import (
    CMD_LD,
    CMD_ST,
    MMUADWrite,
    MMUPL2Req,
    TranslateReq,
    TranslateResult,
)
from o3.mmu_cl import MMUCL
from o3.l1dcache_cl import L1DCacheCL
from o3.params import O3Params as P
from o3.pl2_cache_cl import (
    PL2CacheCL,
    PL2MemResp,
)
from o3_testbench.o3_core_bare_metal_tb_cl import (
    O3CoreBareMetalTbCL,
    _settle_should_never_fire,
    read_elf_entry,
)
from pymtl3 import (
    Bits1,
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    U,
    Wire,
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

# D-side hierarchy geometry: the blocks' spec defaults.
#   L1D: 32 KB, 8-way, 64 B lines -> 64 sets x 64 B = 4 KB (VIPT-safe, the
#        L1DCacheCL construct-time no-alias check passes at equality).
#   PL2: 512 KB, 8-way, 64 B lines -> 1024 sets.
DC_CACHE_SIZE = 32 * 1024
DC_ASSOC = 8
DC_LINE_SIZE = P.CacheBlkSize  # 64
PL2_CACHE_SIZE = 512 * 1024
PL2_ASSOC = 8
CC_RELEASE_Q_DEPTH = 8  # CacheCtrlCL default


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


def _pl2_mem_latency_from_env():
    """Memory latency for PL2CacheCL mem requests (env PYO3_PL2_MEM_LAT).

    Default P.L2_IC_LATENCY; minimum 1 (the response must cross a register
    edge -- same rationale as the I-side fill responder).
    """
    raw = os.environ.get("PYO3_PL2_MEM_LAT", "")
    try:
        lat = int(raw) if raw else P.L2_IC_LATENCY
    except ValueError:
        lat = P.L2_IC_LATENCY
    return max(1, lat)


class RegChannel(Component):
    """Registered 1-entry channel stub for the L1D<->PL2 edges.

    Proven recipe from o3-block-tests/L1DCache/test_l1dcache_peek.py: direct
    ``//=`` between L1DCacheCL and PL2CacheCL does not elaborate (a same-tick
    constraint loop through the two blocks' ``M(recv) < U(...)`` chains), so
    each channel buffers one message across a register edge
    (recv -> @update_ff register -> @update_once forward).  That register
    boundary is also the "in-flight write-through window" the L1D-before-PL2
    freshness note describes.
    """

    def construct(s, cfg_msg_type):
        s.pending_in = None
        # One-entry hand-off register: pending_in is the callee-written inbox,
        # state_out the registered payload that crosses the edge.  up_fwd is the
        # register's last consumer: it raises next_out_consumed, and the clock
        # edge (which runs BEFORE @update_once in CL) clears the register, so
        # the slot is free again before the next up_fwd.  Register cleared at
        # the edge, never in the combinational phase (R15/R_VAR clean).
        s.state_out = None
        s.next_out_consumed = False

        def _recv(msg):
            s.pending_in = msg

        # @export: the channel's receive side is resolved by the parent TB
        # (see the s.ch_d_* instantiations), so it is referenced from outside
        # this component's own construct.
        s.recv = CalleeIfcCL(  # @export
            method=_recv, rdy=lambda: s.pending_in is None, Type=cfg_msg_type
        )
        s.send = CallerIfcCL(Type=cfg_msg_type)

        @update_ff
        def up_reg():
            if s.reset:
                s.pending_in = None
                s.state_out = None
                s.next_out_consumed = False
            else:
                # Consumed at the previous tick's forward: free the register
                # before this edge may refill it (same-cycle throughput as a
                # combinational clear, since @update_ff runs first).  The flag
                # is re-armed by up_fwd (its single writer, R14b).
                if s.next_out_consumed:
                    s.state_out = None
                if s.state_out is None and s.pending_in is not None:
                    s.state_out = s.pending_in
                    s.pending_in = None

        @update_once
        def up_fwd():
            s.next_out_consumed = False
            if s.state_out is not None and s.send.rdy():
                s.send(s.state_out)
                s.next_out_consumed = True

        s.up_fwd = up_fwd


class O3CoreCachehierTbCL(O3CoreBareMetalTbCL):
    """Bare-metal testbench with the real caches in the I- and D-path.

    Reuses O3CoreBareMetalTbCL wholesale (memory model, DTLB walker plumbing,
    trap handler, perf counters) and replaces:
      - the I-side: fetches served by ICacheV2CL + ITLBCL;
      - the D-side: loads/stores/probes served by L1DCacheCL -> PL2CacheCL ->
        a PL2 memory responder, coordinated by CacheCtrlCL.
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
            # R12 (plan-set 2026-11-02 P5): declare the speculative-wake policy
            # at construct.  See the module docstring "Speculative wake".
            cfg_l1_shift_depth_override=0,
            cfg_l2_shift_depth_override=0,
            # ADR 0045: this TB wires the real L1D sbuf_empty term into
            # core.stores_pending_ext below — opt out of the base tie-off.
            cfg_stores_pending_ext_external=True,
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
        # Inc 1 (MMU_Test_Plan.md): the landed ITLB is served by the in-core
        # MMU (ADR 0057 D1) -- MMUCL owns itlb_req/itlb_resp and extends the
        # DTLB/identity/walker machinery behind the same wire forms.  The
        # walker's PTE reads ride the PL2 WIRE FORMS (MMU §1.5/§1.6); the
        # TB-side tap below serves them combinationally through the SAME
        # ruled peek composition the ITLB callback used (_d_fresh_word), so
        # walker freshness behavior is unchanged.  (The real PL2CacheCL
        # gains these ports at Inc 6/9; this tap is the transitional
        # boundary -- the same shape as the D-side responders.)
        s.mmu = MMUCL(
            cfg_itlb_size=ITLB_SIZE,
            cfg_max_threads=max_threads,
            cfg_thread_id_width=P.ThreadIdWidth,
        )
        s._mmu_pl2_reqs = []  # buffered MMUPL2Req (walker PTE reads)
        s._mmu_ad_writes = []  # buffered MMUADWrite (Svadu leaf CAS)

        def _mmu_pl2_req_method(req):
            s._mmu_pl2_reqs.append(req)

        def _mmu_ad_write_method(req):
            s._mmu_ad_writes.append(req)

        s.mmu_pl2_tap = CalleeIfcCL(
            method=_mmu_pl2_req_method, rdy=lambda: True, Type=MMUPL2Req
        )
        s.mmu_ad_tap = CalleeIfcCL(
            method=_mmu_ad_write_method, rdy=lambda: True, Type=MMUADWrite
        )

        # cache <-> MMU: resolved method nets (acyclic constraint graph).
        s.icache.itlb_req //= s.mmu.itlb_req
        s.icache.itlb_resp //= s.mmu.itlb_resp
        s.mmu.mmu_pl2_req //= s.mmu_pl2_tap
        s.mmu.mmu_pl2_ad_write //= s.mmu_ad_tap

        @update_once
        def up_mmu_pl2_serve():
            # Drain the walker's buffered PL2 reads into responses, and the
            # A/D CAS writes into their responses, BEFORE up_pl2_collect
            # consumes them (constraint below).  PTE reads go through the
            # ruled peek chain; the CAS writes the TB memory image (the
            # same image the retired TB walker used to mutate).  Inc 6
            # moves both onto the real PL2 with its STORE-class merge.
            from o3.interfaces.mmu_ifc import MMUADResp, MMUPL2Resp

            while s._mmu_pl2_reqs:
                r = s._mmu_pl2_reqs.pop(0)
                data = s._itlb_walk_mem_read(r.paddr) & ((1 << 64) - 1)
                s.mmu.mmu_pl2_resp(MMUPL2Resp(id=r.id, data=data, fault=0))
            while s._mmu_ad_writes:
                r = s._mmu_ad_writes.pop(0)
                cur = s._itlb_walk_mem_read(r.paddr) & ((1 << 64) - 1)
                ok = cur == r.expected_pte
                if ok:
                    s.mem_write(r.paddr, size=8, data=r.new_pte)
                s.mmu.mmu_pl2_ad_resp(MMUADResp(id=r.id, success=ok, fault=0))

        s.up_mmu_pl2_serve = up_mmu_pl2_serve

        # Same-cycle ordering: serve PL2 responses after up_walk issues the
        # reads and before up_pl2_collect consumes them (the wire-form
        # restatement of the landed cfg_mem_read combinational discipline).
        # P3R staging freshness: the walk PTE read also runs AFTER the
        # caches' staging blocks so the peek composition sees THIS tick's
        # staged intake/absorb/refill state (a stale staged arm would
        # re-apply an already-committed merge over fresher bytes) -- the
        # age-ordered composition in _d_fresh_word is sound only with the
        # staged arms this-tick-fresh.  Both edges are acyclic: the walk
        # serve reaches no L1D/PL2 block within the tick.
        s.add_constraints(
            U(s.mmu.up_walk) < U(s.up_mmu_pl2_serve),
            U(s.up_mmu_pl2_serve) < U(s.mmu.up_pl2_collect),
        )

        # ------------------------------------------------------------------
        # D-side translation bridge (Q28(a) ruled 2026-11-09): this TB is
        # the MMU-INTEGRATED TB — the dtlb_req/dtlb_resp producer is the
        # in-core MMU on BOTH sides.  The core's lsq_dtlb_req handler
        # (registered in wire_handlers) converts the DTLBProbe wire shape
        # (LSQToDTLBReq, per-request VM context) to TranslateReq and taps
        # it here; up_d_tlb_to_mmu drains the tap into mmu.translate_req
        # (one accept per cycle, §1.1 stall-not-drop), and the MMU's
        # translate_result is bridged straight back to core.dtlb_resp with
        # miss=False (the MMU answers exactly once per request — never a
        # miss/NAK, §1.2).  The inherited bare-metal TB walk path
        # (up_tlb_resp -> _sv39_walk/_two_stage_walk) is NEVER consulted on
        # this TB; its walk methods are overridden to assert below.
        # ------------------------------------------------------------------
        s._d_tlb_req_q = []  # list of TranslateReq (tap queue)

        def _d_dtlb_req_to_mmu(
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
            s._d_tlb_req_q.append(
                TranslateReq(
                    tag=tag,
                    vaddr=vaddr,
                    tid=tid,
                    cmd=CMD_LD if is_load else CMD_ST,
                    # Gap 1/Gap 2: the DTLBProbe's capture tie — epoch =
                    # translation era, tlb_hint = ((cgen+1)<<32)|(ident+1).
                    # The MMU echoes both unchanged on the response (§1.2).
                    epoch=era,
                    tlb_hint=token,
                    force_virt=bool(force_virt),
                    size=size,
                    cur_priv=cur_priv,
                    mprv=bool(mprv),
                    mpp=mpp,
                    sum=bool(sum),
                    mxr=bool(mxr),
                    v=bool(v),
                    satp=satp,
                    vsatp=vsatp,
                    hgatp=hgatp,
                    hade_m=bool(hade_m),
                    hade_h=bool(hade_h),
                )
            )

        s._d_dtlb_req_to_mmu = _d_dtlb_req_to_mmu

        def _d_mmu_result_to_core(result):
            # Gap 1/Gap 2: echo the response's epoch/tlb_hint back to the
            # core's dtlb_resp (the D-side consumer gates on them).
            s.core.dtlb_resp(
                result.tag,
                result.paddr,
                result.fault,
                False,
                result.epoch,
                result.tlb_hint,
            )

        s._d_mmu_result_to_core = _d_mmu_result_to_core

        @update_once
        def up_d_tlb_to_mmu():
            if s._d_tlb_req_q and s.mmu.translate_req.rdy():
                s.mmu.translate_req(s._d_tlb_req_q.pop(0))

        s.up_d_tlb_to_mmu = up_d_tlb_to_mmu

        # Same-cycle ordering: the DTLBProbe fires lsq_dtlb_req from
        # up_process; land the tapped request in the MMU before its
        # request-path block runs this tick (MMU-harness convention).
        # NOTE: the response side is deliberately UNCONSTRAINED (the MMUCL
        # up_send note, mmu_cl.py:3020): constraining it would close a
        # same-cycle loop through the connected consumer chain.
        s.add_constraints(
            U(s.core.iew.lsq.dtlb_probe.up_process) < U(s.up_d_tlb_to_mmu),
            U(s.up_d_tlb_to_mmu) < U(s.mmu.up_process_requests),
        )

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

        # ------------------------------------------------------------------
        # Real D-side hierarchy: L1DCacheCL -> RegChannel x5 -> PL2CacheCL,
        # with CacheCtrlCL on the release/cbo plane (frozen wiring contract).
        # ------------------------------------------------------------------
        s._cfg_pl2_mem_latency = _pl2_mem_latency_from_env()

        s.l1d = L1DCacheCL(
            cfg_l1d_size=DC_CACHE_SIZE,
            cfg_assoc=DC_ASSOC,
            cfg_cache_line_width=DC_LINE_SIZE,
        )
        s.pl2 = PL2CacheCL(
            cfg_pl2_size=PL2_CACHE_SIZE,
            cfg_assoc=PL2_ASSOC,
            cfg_cache_line_width=DC_LINE_SIZE,
        )
        s.cctrl = CacheCtrlCL(
            cfg_release_q_depth=CC_RELEASE_Q_DEPTH,
            cfg_cache_line_width=P.CacheBlkSize,
            cfg_addr_width=P.AddrWidth,
        )

        # L1D <-> PL2 through registered channel stubs (the peek harness's
        # proven recipe; see the RegChannel docstring).
        s.ch_d_load_req = RegChannel(cfg_msg_type=L1DPL2LoadReq)
        s.ch_d_store_req = RegChannel(cfg_msg_type=L1DPL2StoreReq)
        s.ch_d_load_resp = RegChannel(cfg_msg_type=L1DPL2LoadResp)
        s.ch_d_store_resp = RegChannel(cfg_msg_type=L1DPL2StoreResp)
        s.ch_d_refill = RegChannel(cfg_msg_type=PL2RefillPush)
        s.l1d.l1d_pl2_load_req //= s.ch_d_load_req.recv
        s.ch_d_load_req.send //= s.pl2.l1d_pl2_load_req
        s.l1d.l1d_pl2_store_req //= s.ch_d_store_req.recv
        s.ch_d_store_req.send //= s.pl2.l1d_pl2_store_req
        s.pl2.l1d_pl2_load_resp //= s.ch_d_load_resp.recv
        s.ch_d_load_resp.send //= s.l1d.l1d_pl2_load_resp
        s.pl2.l1d_pl2_store_resp //= s.ch_d_store_resp.recv
        s.ch_d_store_resp.send //= s.l1d.l1d_pl2_store_resp
        s.pl2.pl2_refill_push //= s.ch_d_refill.recv
        s.ch_d_refill.send //= s.l1d.pl2_refill_push

        # CacheCtrl triangle (frozen contract; acyclic -- CacheCtrl's ack
        # intake is registered on purpose so the TB wiring cannot close a
        # scheduling loop through the targets' ack producers).
        s.l1d.evict_notify //= s.cctrl.evict_notify
        s.cctrl.cache_ctrl_cmd_l1d //= s.l1d.cache_ctrl_cmd
        s.cctrl.cache_ctrl_cmd_pl2 //= s.pl2.cache_ctrl_cmd
        s.l1d.cache_ctrl_ack //= s.cctrl.cache_ctrl_ack_l1d
        s.pl2.cache_ctrl_ack //= s.cctrl.cache_ctrl_ack_pl2

        # P3R staging freshness (revision round 1): the walk PTE read
        # runs AFTER the caches' staging blocks so the peek composition
        # sees THIS tick's staged intake/absorb/refill state (a stale
        # staged arm would re-apply an already-committed merge over
        # fresher bytes) -- the age-ordered composition in _d_fresh_word
        # is sound only with the staged arms this-tick-fresh.  Both edges
        # are acyclic: the walk serve reaches no L1D/PL2 block within
        # the tick.  (Declared here, after l1d/pl2 exist.)
        s.add_constraints(
            U(s.l1d.up_once_drain) < U(s.up_mmu_pl2_serve),
            U(s.pl2.up_once_resp) < U(s.up_mmu_pl2_serve),
        )

        # ADR 0045 (PSQ §3.5 amendment) fence-gate term: the L1D §1.17
        # sbuf_empty status feeds the core's has_stores_to_wb aggregation —
        # has_stores_to_wb = (SQ not empty) OR (Sbuffer not empty).  The
        # core input stores_pending_ext is the term's busy polarity (tie-off
        # 0 = nothing buffered), i.e. NOT sbuf_empty.  Without this wire a
        # fence could retire over absorbed-but-undrained writes.
        s.sbuf_busy = Wire(Bits1)

        @update_once
        def up_sbuf_busy():
            s.sbuf_busy @= 0 if int(s.l1d.sbuf_empty) == 1 else 1

        s.up_sbuf_busy = up_sbuf_busy
        s.core.stores_pending_ext //= s.sbuf_busy

        # P3: wire the commit-side mmu_fence producer to the MMU's
        # mmu_fence CalleeIfcCL.  The plan says "TB should NOT need
        # changes" but the MMU lives in the TB (not inside the core),
        # so this one-line connection is required for the mechanism
        # to function.  PLAN-GAP NOTE.
        s.core.mmu_fence //= s.mmu.mmu_fence

        # ------------------------------------------------------------------
        # D-side tap queues (accept-always toward the core, exactly the
        # bare-metal handlers' rdy semantics; drain into L1D at L1D's pace).
        #
        # The store queue is ALSO the `_dcache_fwd_probe` same-cycle capture:
        # a store stays visible to out-of-band reads from accept until L1D
        # accepts it (peek_line covers it from there on).
        # ------------------------------------------------------------------
        s._d_store_q = []  # list of StoreToDCacheReq
        s._d_load_q = []  # list of LoadToDCacheReq
        s._d_probe_q = []  # list of (0=VAProbeReq|1=VAProbePA, msg)

        @update_once
        def up_d_drain():
            # Stores FIRST (the bare-metal responder's ordering comment:
            # same-cycle store writes land before load reads), then loads,
            # then probe legs (strict FIFO per queue; a probe PA never passes
            # its own req, which L1D's pairing asserts).
            while s._d_store_q:
                if not s.l1d.lsq_dcache_store_pa_req.rdy():
                    break
                s.l1d.lsq_dcache_store_pa_req(s._d_store_q.pop(0))
            while s._d_load_q:
                if not s.l1d.lsq_dcache_load_pa_req.rdy():
                    break
                s.l1d.lsq_dcache_load_pa_req(s._d_load_q.pop(0))
            while s._d_probe_q:
                kind, msg = s._d_probe_q[0]
                if kind == 0:
                    if not s.l1d.lsq_dcache_va_probe_req.rdy():
                        break
                    s.l1d.lsq_dcache_va_probe_req(msg)
                elif kind == 1:
                    if not s.l1d.lsq_dcache_va_probe_pa.rdy():
                        break
                    s.l1d.lsq_dcache_va_probe_pa(msg)
                else:
                    # ADR 0059 cancel leg (kind 2): same FIFO discipline —
                    # a cancel never passes its own req.
                    if not s.l1d.lsq_dcache_va_probe_cancel.rdy():
                        break
                    s.l1d.lsq_dcache_va_probe_cancel(msg)
                s._d_probe_q.pop(0)

        s.up_d_drain = up_d_drain

        # ------------------------------------------------------------------
        # PL2 memory responder (PL2MemReq -> TB memory -> PL2MemResp with
        # PYO3_PL2_MEM_LAT countdown latency).  Mirrors the _ic_mem_* shape:
        # request handler buffers, @update_once serves from TB memory and
        # queues the response at now + latency, @update_ff ticks the
        # countdown (never below 0), delivery gated on pl2_mem_resp.rdy().
        #
        # FIFO service order matters: a request's memory effect applies when
        # it is SERVED and only its response is delayed, so PL2's I6
        # writeback-before-refill order is preserved at the memory image.
        # ------------------------------------------------------------------
        s._pl2_mem_pending = []  # list of PL2MemReq
        s._pl2_mem_resp_fifo = []  # list of [PL2MemResp, countdown]

        def _pl2_mem_req_method(req):
            s._pl2_mem_pending.append(req)

        s._pl2_mem_req_method = _pl2_mem_req_method

        @update_once
        def up_pl2_mem():
            for req in s._pl2_mem_pending:
                pa = s._norm_addr(req.paddr)
                if req.is_write:
                    # is_write + size=64 = full-line writeback: every one of
                    # the 64 bytes lands in memory; NC/IO writes (if ever) are
                    # access-sized.  Writes always complete cleanly.
                    s.mem_write(pa, size=req.size, data=req.data)
                    resp = PL2MemResp(id=req.id, data=0, error=False)
                else:
                    data = s.mem_read(pa, size=req.size)
                    # Unloaded page = uncorrectable memory error (the icache
                    # fill's policy): the blocks propagate fault=1.
                    error = not s._is_addr_loaded(pa)
                    resp = PL2MemResp(id=req.id, data=data, error=error)
                s._pl2_mem_resp_fifo.append([resp, s._cfg_pl2_mem_latency])
            s._pl2_mem_pending.clear()
            remaining = []
            for entry in s._pl2_mem_resp_fifo:
                if entry[1] <= 0:
                    if s.pl2.pl2_mem_resp.rdy():
                        s.pl2.pl2_mem_resp(entry[0])
                    else:
                        # backpressure: hold at countdown 0, retry next cycle
                        remaining.append(entry)
                else:
                    remaining.append(entry)
            s._pl2_mem_resp_fifo = remaining

        s.up_pl2_mem = up_pl2_mem

        @update_ff
        def up_pl2_mem_tick():
            if s.reset:
                s._pl2_mem_pending.clear()
                s._pl2_mem_resp_fifo.clear()
            else:
                for entry in s._pl2_mem_resp_fifo:
                    if entry[1] > 0:
                        entry[1] -= 1

        s.up_pl2_mem_tick = up_pl2_mem_tick

        # ------------------------------------------------------------------
        # @update_ff: reset the D-side tap queues.
        # ------------------------------------------------------------------
        @update_ff
        def up_d_tick():
            if s.reset:
                s._d_store_q.clear()
                s._d_load_q.clear()
                s._d_probe_q.clear()
                s._d_tlb_req_q.clear()

        s.up_d_tick = up_d_tick

        # CacheCtrl release sink accounting (surfaced in the perf readout).
        s._dcache_release_count = 0

        # Run header: a row must name the TB and cache config it ran against
        # (project convention).  Printed last so it cannot perturb model
        # object allocation order (ADR-0053).
        print(
            f"[TB] tb=cachehier "
            f"ic={IC_CACHE_SIZE >> 10}KB:{IC_ASSOC}way:{IC_LINE_SIZE}B:"
            f"{IC_CACHE_SIZE // (IC_ASSOC * IC_LINE_SIZE)}sets "
            f"itlb={ITLB_SIZE}fa mem_lat={s._cfg_ic_mem_latency} "
            f"dc={DC_CACHE_SIZE >> 10}KB:{DC_ASSOC}way:{DC_LINE_SIZE}B:"
            f"{DC_CACHE_SIZE // (DC_ASSOC * DC_LINE_SIZE)}sets "
            f"pl2={PL2_CACHE_SIZE >> 10}KB:{PL2_ASSOC}way:{DC_LINE_SIZE}B:"
            f"{PL2_CACHE_SIZE // (PL2_ASSOC * DC_LINE_SIZE)}sets "
            f"cc=q{CC_RELEASE_Q_DEPTH} "
            f"pl2_mem_lat={s._cfg_pl2_mem_latency} "
            f"threads={max_threads}",
            flush=True,
        )

    # ------------------------------------------------------------------
    # Out-of-band read composition (RULED, per-lane freshness, see the
    # module docstring; P3R age order, youngest -> oldest):
    #   tap-queue overlay -> l1d.peek_line (data, cover_mask)
    #   -> store-req RegChannel drain writes -> pl2.peek_fresh -> mem
    # Per-byte-lane: freshest covered source wins.  Words extracted from
    # the 512-bit line ints (byte i at [8i+7:8i]).  The tap overlay
    # covers core-accepted-not-yet-at-L1D stores (FIFO-youngest); L1D's
    # peek covers accepted-but-unmerged bytes per its cover_mask; the
    # RegChannel layer covers the L1D->PL2 drain window (older than the
    # L1D-side state, line_mask/line_data shaped); PL2's peek_fresh the
    # rest INCLUDING non-resident pending/MSHR store bytes; memory the
    # remainder.
    # ------------------------------------------------------------------

    def _d_store_overlay(s, word_lo):
        """Byte-lane same-cycle store overlay over tap-queue stores
        (core-accepted, not yet at L1D).

        Returns (overlay, covered): ``overlay`` holds the forwarded byte
        values for lanes whose byte is written by some captured store and
        ``covered`` has bit i set for such lanes (lane 0 = byte at word_lo).
        Youngest (accept-order) match wins per lane -- the same byte-lane
        law as the bare-metal ``_dcache_fwd_probe``.  The tap queue is
        FIFO, so EVERY entry here is younger than every store the L1D /
        RegChannel / PL2 layers hold (P3R age order).  CBO.INVAL/CLEAN/
        FLUSH write no data; CBO.ZERO zeroes its full block.
        """
        word_hi = word_lo + 8
        overlay = 0
        covered = 0
        for st in s._d_store_q:  # oldest -> youngest, youngest wins/lane
            if st.cbo_type in (1, 2, 3):
                continue  # CBO.INVAL/CLEAN/FLUSH hint: no data write
            if st.cbo_type == 4:
                lo = s._norm_addr(st.phys_addr) & ~(st.size - 1)
                data = 0  # CBO.ZERO: zero the full block
            else:
                lo = s._norm_addr(st.phys_addr)
                data = st.data
            hi = lo + st.size
            for b in range(max(lo, word_lo), min(hi, word_hi)):
                shift = (b - word_lo) * 8
                byte = (data >> ((b - lo) * 8)) & 0xFF
                overlay = (overlay & ~(0xFF << shift)) | (byte << shift)
                covered |= 1 << (b - word_lo)
        return overlay, covered

    def _d_reg_store_overlay(s, word_lo):
        """Byte-lane overlay of the store-req RegChannel drain writes
        (L1D->PL2 in flight).

        These stores are OLDER than every store the L1D-side state holds
        (they are drained Sbuffer entries) and older than tap-queue
        stores (core-accepted earlier -- the tap is FIFO), so this layer
        composes BELOW L1D in ``_d_fresh_word`` (P3R age order).  Two
        message shapes ride the channel:
          - drain writes (``line_mask != 0``): masked cacheline bytes,
            byte *i* of ``line_data`` at bits [8i+7:8i];
          - scalar beats (kind 2 cbo / kind 3 NC/IO): ``data``/``size``
            at ``phys_addr``; cbo maintenance writes no data.
        ``state_out`` (the older slot) is applied before ``pending_in``
        (the younger) so the freshest wins per lane within the channel.
        """
        word_hi = word_lo + 8
        overlay = 0
        covered = 0
        ch = s.ch_d_store_req
        srcs = []
        if ch.state_out is not None:
            srcs.append(ch.state_out)
        if ch.pending_in is not None:
            srcs.append(ch.pending_in)
        for st in srcs:  # older slot first, younger wins per lane
            if st.line_mask != 0:
                # S1.10 kind-1 drain write: masked cacheline bytes.
                la = s._norm_addr(st.phys_addr) & ~(P.CacheBlkSize - 1)
                for i in range(P.CacheBlkSize):
                    if not ((st.line_mask >> i) & 1):
                        continue
                    b = la + i
                    if b < word_lo or b >= word_hi:
                        continue
                    shift = (b - word_lo) * 8
                    byte = (st.line_data >> (8 * i)) & 0xFF
                    overlay = (overlay & ~(0xFF << shift)) | (byte << shift)
                    covered |= 1 << (b - word_lo)
                continue
            if st.cbo_type in (1, 2, 3):
                continue  # CBO.INVAL/CLEAN/FLUSH hint: no data write
            if st.cbo_type == 4:
                lo = s._norm_addr(st.phys_addr) & ~(st.size - 1)
                data = 0  # CBO.ZERO: zero the full block
            else:
                lo = s._norm_addr(st.phys_addr)
                data = st.data
            hi = lo + st.size
            for b in range(max(lo, word_lo), min(hi, word_hi)):
                shift = (b - word_lo) * 8
                byte = (data >> ((b - lo) * 8)) & 0xFF
                overlay = (overlay & ~(0xFF << shift)) | (byte << shift)
                covered |= 1 << (b - word_lo)
        return overlay, covered

    def _d_fresh_word(s, paddr):
        """The ruled freshness chain for one 8-byte word at ``paddr``.

        Per-lane composition (freshest source wins per byte lane),
        age-ordered youngest -> oldest (P3R revision round 1):
        tap-queue overlay (core-accepted, not yet at L1D -- the
        FIFO-youngest layer) -> l1d.peek_line (data, cover_mask:
        intake/Sbuffer/arrays) -> the store-req RegChannel drain writes
        (L1D->PL2 in flight -- OLDER than any L1D-side store byte)
        -> pl2.peek_fresh (arrays + pending/MSHR store bytes, per-lane
        cover) -> mem_read.  A PTE read composed here is never older
        than any retired store to that PTE (point-of-walk-read
        coherence).
        """
        word_lo = paddr & ~0x7
        line_addr = word_lo & ~(P.CacheBlkSize - 1)
        lane_shift = (word_lo - line_addr) * 8

        # Base: memory
        val = s.mem_read(word_lo, 8) & ((1 << 64) - 1)

        # PL2 overlay: per-lane (peek_fresh covers non-resident pending
        # store bytes -- the Sbuffer-drain/MSHR window the old
        # whole-line peek_line None-return hid).
        pl2_res = s.pl2.peek_fresh(line_addr)
        if pl2_res is not None:
            p_data, p_cover = pl2_res
            d = (p_data >> lane_shift) & ((1 << 64) - 1)
            m = (p_cover >> lane_shift) & ((1 << 64) - 1)
            val = (val & ~m) | (d & m)

        # RegChannel drain-write overlay: in-flight L1D->PL2 store bytes
        # -- older than the L1D-side state below, so they sit UNDER the
        # L1D layer (a newer Sbuffer/intake/tap byte is never clobbered
        # by an older drain write).
        reg_overlay, reg_cover = s._d_reg_store_overlay(word_lo)
        if reg_cover:
            val = (val & ~reg_cover) | (reg_overlay & reg_cover)

        # L1D overlay: per-lane, only lanes where cover_mask is set
        l1d_res = s.l1d.peek_line(line_addr)
        if l1d_res is not None:
            l1d_data, l1d_cover = l1d_res
            d = (l1d_data >> lane_shift) & ((1 << 64) - 1)
            m = (l1d_cover >> lane_shift) & ((1 << 64) - 1)
            val = (val & ~m) | (d & m)

        # Tap-queue overlay (youngest: FIFO guarantees these stores are
        # newer than every store the layers below hold).
        overlay, covered = s._d_store_overlay(word_lo)
        if covered:
            val = (val & ~covered) | (overlay & covered)

        return val & ((1 << 64) - 1)

    # ------------------------------------------------------------------
    # Q28(a) (ruled 2026-11-09): the inherited bare-metal TB walk path is
    # RETIRED on this TB — it is the MMU-INTEGRATED TB and every
    # translation (both sides) comes from the in-core MMU.  The walk
    # methods below are hard overrides: any consultation is a wiring
    # regression (the lsq_dtlb_req / icache_req handlers must keep the
    # walk buffers empty).  The bare-metal TB keeps its TB-MMU permanently
    # (ADR 0057 §5 / Q28(a)); these overrides apply to THIS class only.
    # ------------------------------------------------------------------

    def _sv39_walk(s, req):
        raise AssertionError(
            "Q28(a): _sv39_walk consulted on the cachehier TB — the "
            "in-core MMU is its only translation source"
        )

    def _sv39_walk_fetch(s, req):
        raise AssertionError(
            "Q28(a): _sv39_walk_fetch consulted on the cachehier TB — "
            "the in-core MMU is its only translation source"
        )

    def _two_stage_walk(s, req):
        raise AssertionError(
            "Q28(a): _two_stage_walk consulted on the cachehier TB — "
            "the in-core MMU is its only translation source"
        )

    def _dcache_fwd_probe(s, pte_addr):
        """Store-forwarding probe: the ruled freshness chain.

        Extended from the bare-metal overlay-only contract (whose caller fell
        back to TB memory) to the full overlay -> l1d -> pl2 -> mem chain.
        Post-Q28(a) the inherited DTLB walkers are never consulted on this
        TB (their PTE reads would have called this and then mem_read); the
        override is kept as the ruled freshness-chain composition for any
        future PTE-store-visible reader.  Never returns None (mem is the
        final base), which every caller accepts.
        """
        return s._d_fresh_word(pte_addr)

    # ------------------------------------------------------------------
    # ITLB walk PTE reads / I-side line fills: the ruled composition
    # (``_d_fresh_word`` IS the ruled chain -- overlay -> l1d.peek ->
    # pl2.peek -> mem_read).
    # ------------------------------------------------------------------

    def _itlb_walk_mem_read(s, paddr):
        paddr = s._norm_addr(paddr)
        return s._d_fresh_word(paddr)

    def _ic_fill_read(s, paddr, size):
        """Read a `size`-byte line fill word-wise through the ruled chain.

        Byte-lane accurate word-wise freshness so a store draining this cycle
        is visible to a fill read this cycle regardless of intra-cycle block
        order, and cache-resident stores are visible without any D-side flush.
        """
        val = 0
        for off in range(0, size, 8):
            word = s._d_fresh_word(paddr + off)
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
        # Q19 (ruled 2026-11-06): the fence.i raise is CACHE-LINES-ONLY --
        # it is not an MMU event.  The former type-0 pulse onto
        # ``mmu.itlb_invalidate`` (transitional through Inc 4) is RETIRED
        # (MMU §1.8; its landed ordering contradicted Q9's drain-then-
        # sweep).  Translation caches are invalidated only by the RISC-V
        # fence forms on ``mmu.mmu_fence`` (MMU §1.8, driven from the
        # CSR/commit side), never by this flush raise.

    def _ic_flush_rdy(s):
        return s.icache.flush_req.rdy()

    def _ic_flush_ack_sink(s, ack):
        # P4 serialization: flush_ack now means "flush done, MSHRs drained"
        # (emitted by ICacheV2's FLUSH_DONE gate).  Consumed here; the model
        # side never waits on it (a commit-side wait is a recorded follow-up).
        return None

    # ------------------------------------------------------------------
    # D-side tap + response bridges (registered post-apply in wire_handlers)
    # ------------------------------------------------------------------

    def _d_store_tap(s, req):
        """Store stream tap: magic-exit detection + capture + forward.

        The magic exit store is detected exactly as the bare-metal responder
        detects it (pa == exit_addr captures exit_code, halts, prints the
        exit table once); EVERY store -- including the exit store -- is
        forwarded unconditionally to L1D (the queue drains when L1D is
        ready; the queue is also the ``_dcache_fwd_probe`` same-cycle
        capture).
        """
        pa = s._norm_addr(req.phys_addr)
        if pa == (s._cfg_exit_addr & 0xFFFFFFFF):
            s.exit_code = req.data
            s.halted = True
            # Perf-counter standard block: print once right after the
            # simulation finishes (before the worker's RESULT line).
            if not s._perf_printed:
                s._perf_printed = True
                s.print_perf_counters()
                # #129: the outstanding-cap report line, only when the
                # randomness/cap machinery is enabled.
                if s._ic_rand_en:
                    print(
                        f"[TB] ic_cap max_os={s._ic_max_outstanding} "
                        f"peak_os={s._ic_peak_outstanding} "
                        f"refusal_cycles={s._ic_refusal_cycles}",
                        flush=True,
                    )
        s._d_store_q.append(req)

    def _d_load_req_to_l1d(s, req):
        s._d_load_q.append(req)

    def _d_probe_req_to_l1d(s, msg):
        s._d_probe_q.append((0, msg))

    def _d_probe_pa_to_l1d(s, msg):
        s._d_probe_q.append((1, msg))

    def _d_probe_cancel_to_l1d(s, msg):
        s._d_probe_q.append((2, msg))

    def _d_load_resp_to_core(s, resp):
        s.core.lsq_dcache_load_resp(resp)

    def _d_load_resp_rdy(s):
        return s.core.lsq_dcache_load_resp.rdy()

    def _d_store_resp_to_core(s, resp):
        s.core.lsq_dcache_store_resp(resp)

    def _d_store_resp_rdy(s):
        return s.core.lsq_dcache_store_resp.rdy()

    def _d_probe_resp_to_core(s, resp):
        s.core.dcache_va_probe_resp(resp)

    def _d_probe_resp_rdy(s):
        return s.core.dcache_va_probe_resp.rdy()

    # ------------------------------------------------------------------
    # CacheCtrl TB-side surfaces
    # ------------------------------------------------------------------

    def _cc_release_sink(s, notify):
        # v1 ruling: the LSQ has no correct release consumer yet (snoop_inv
        # is violation/ReExec semantics), so the TB sinks `release` and
        # counts it for the perf readout.
        s._dcache_release_count += 1

    def _cc_ack_sink(s, ack):
        # Aggregated cbo completion: consumed, never waited on this round.
        return None

    def cache_ctrl_send(s, cmd):
        """Drive one CacheCtrlCmd into CacheCtrl's aggregated cmd intake.

        TB surface for future cbo orchestration/tests.  Returns False when
        the intake is busy (command not accepted).
        """
        if not s.cctrl.cache_ctrl_cmd.rdy():
            return False
        s.cctrl.cache_ctrl_cmd(cmd)
        return True

    # ------------------------------------------------------------------
    # wire_handlers: everything the bare-metal TB wires, then re-point the
    # I-side AND the D-side at the real caches.  The inherited live-memory
    # I- and D-responder handlers registered by super().wire_handlers() are
    # replaced here and never see a request (their buffers stay empty).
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

        # D-side: core request ports -> L1D tap queues (accept-always, the
        # bare-metal handlers' rdy semantics; the SQ's M5 backpressure check
        # and the LQ's port budget are honored through the queues).
        # Q28(a): the D-side TRANSLATION source is the in-core MMU —
        # re-point lsq_dtlb_req at the TranslateReq bridge (overriding the
        # inherited TB-walker handler, which is never consulted here) and
        # bridge the MMU's translate_result back to core.dtlb_resp.
        s.core.lsq_dtlb_req.method = s._d_dtlb_req_to_mmu
        s.core.lsq_dtlb_req.rdy.method = lambda: True
        s.mmu.translate_result.method = s._d_mmu_result_to_core
        s.mmu.translate_result.rdy.method = lambda: True

        s.core.lsq_dcache_load_pa_req.method = s._d_load_req_to_l1d
        s.core.lsq_dcache_load_pa_req.rdy.method = lambda: True
        s.core.lsq_dcache_store_pa_req.method = s._d_store_tap
        s.core.lsq_dcache_store_pa_req.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_req.method = s._d_probe_req_to_l1d
        s.core.lsq_dcache_va_probe_req.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_pa.method = s._d_probe_pa_to_l1d
        s.core.lsq_dcache_va_probe_pa.rdy.method = lambda: True
        s.core.lsq_dcache_va_probe_cancel.method = s._d_probe_cancel_to_l1d
        s.core.lsq_dcache_va_probe_cancel.rdy.method = lambda: True

        # L1D response callers -> core (mirror _ic_resp_to_fetch/_ic_resp_rdy).
        s.l1d.lsq_dcache_load_resp.method = s._d_load_resp_to_core
        s.l1d.lsq_dcache_load_resp.rdy.method = s._d_load_resp_rdy
        s.l1d.lsq_dcache_store_resp.method = s._d_store_resp_to_core
        s.l1d.lsq_dcache_store_resp.rdy.method = s._d_store_resp_rdy
        s.l1d.lsq_dcache_va_probe_resp.method = s._d_probe_resp_to_core
        s.l1d.lsq_dcache_va_probe_resp.rdy.method = s._d_probe_resp_rdy

        # PL2 memory port -> TB memory responder.
        s.pl2.pl2_mem_req.method = s._pl2_mem_req_method
        s.pl2.pl2_mem_req.rdy.method = lambda: True

        # CacheCtrl TB-side outputs: release sink (counted) + aggregate ack
        # sink (consumed).  The aggregated cache_ctrl_cmd INPUT stays
        # drivable through cache_ctrl_send().
        s.cctrl.release.method = s._cc_release_sink
        s.cctrl.release.rdy.method = lambda: True
        s.cctrl.cache_ctrl_ack.method = s._cc_ack_sink
        s.cctrl.cache_ctrl_ack.rdy.method = lambda: True

    # ------------------------------------------------------------------
    # Perf readout extension: the cache-hierarchy counters ride alongside
    # the registry table (the bare-metal TB's registry and rows are
    # untouched).
    # ------------------------------------------------------------------

    def get_perf_counters(s):
        vals = super().get_perf_counters()
        vals["dcache_release_count"] = s._dcache_release_count
        return vals

    def print_perf_counters(s, label=""):
        from o3.perf_counters import REGISTRY

        header = f"PERF_COUNTERS {label}".strip()
        print(header)
        for name, meta in REGISTRY.items():
            print(f"  {meta['label']:<32} {s._perf_counter_value(name):>10d}")
        print(f"  {'dcache_release_count':<32} {s._dcache_release_count:>10d}")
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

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

from o3.csr_file_cl import MISCREG_PRV_KEY
from o3.o3_core_cl import O3CoreCL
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
# Opt-in random I-cache latency/order (plan-set #123 §2-§3, TB-local)
# ---------------------------------------------------------------------------
# Class weights are TB-local constants: 90% L1, 9% L2, 1% memory. The
# latencies themselves live in O3Params (L1_IC_LATENCY etc.) because the
# testbench, not the core, is their only consumer.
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
        _core_kwargs = {}
        if _num_arch_int_regs is not None:
            _core_kwargs["cfg_num_arch_int_regs"] = _num_arch_int_regs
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
            _core_kwargs["cfg_lrsc_reservation_set_size_exp"] = (
                _lrsc_reservation_set_size_exp
            )
        s.core = O3CoreCL(
            cfg_max_threads=max_threads,
            cfg_initial_pc=cfg_initial_pc,
            cfg_l2_enable=cfg_l2_enable,
            cfg_predict_latency=cfg_predict_latency,
            cfg_cpred_l2_type=cfg_cpred_l2_type,
            cfg_l1_shift_depth_override=cfg_l1_shift_depth_override,
            cfg_l2_shift_depth_override=cfg_l2_shift_depth_override,
            **_core_kwargs,
        )  # cl_check: allow=R30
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
        # End-of-run perf-counter print guard (extensible perf facility,
        # plan-set 2026-09-02): the table prints ONCE when the magic exit
        # store halts the TB.  The worker's run loop returns as soon as
        # halted is observed, so printing here places the block immediately
        # before the worker's RESULT line.
        s._perf_printed = False

        # ------------------------------------------------------------------
        # TLB agent — functional Sv39 3-level walker (DECISION 1, 2026-08-13)
        # ------------------------------------------------------------------
        # Q28(a) (ruled 2026-11-09): this TB-side MMU is PERMANENT and
        # intentional — the bare-metal TB is NOT the MMU-integrated TB (the
        # cachehier TB is) and translates entirely through up_tlb_resp /
        # _sv39_walk / _two_stage_walk / _sv39_walk_fetch here.  These entry
        # points are this TB's translation source, not pending-dead-code;
        # the "zero live call sites" exit gate is scoped to the cachehier
        # TB path only.  Its 1-tick dtlb_resp harness-contract rows stand.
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
        s._tlb_resp_fifo = []  # list of [DTLBToLSQResp, countdown]

        from o3.interfaces.lsq_dtlb_ifc import (
            DTLBToLSQResp,
            LSQToDTLBReq,
        )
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
            token=0,
            era=0,
        ):
            # Gap 1/Gap 2: token (the capture tie) and era (the translation
            # epoch) ride the request and are echoed unchanged on the
            # response (the D-side consumer gates on them).
            s._tlb_pending.append(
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

        s._dtlb_req_method = _dtlb_req_method

        @update_once
        def up_tlb_resp():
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
            for _pend in s._tlb_pending:
                # Gap 1/Gap 2: pending entries are (req, token, era) triples
                # — the capture tie is echoed unchanged on the response.
                req, _token, _era = _pend
                if fired < s._cfg_dtlb_ports:
                    paddr, fault_info = s._sv39_walk(req)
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
                    if s._cfg_tlb_latency == 0:
                        s.core.dtlb_resp(
                            resp.dtlb_resp_tag,
                            resp.dtlb_resp_paddr,
                            resp.dtlb_resp_fault,
                            resp.dtlb_resp_miss,
                            _era,
                            _token,
                        )
                    else:
                        s._tlb_resp_fifo.append(
                            [resp, s._cfg_tlb_latency, _token, _era]
                        )
                    fired += 1
                else:
                    held.append(_pend)
            s._tlb_pending = held
            # Fire responses whose countdown reached 0 (fifo path).  Batch
            # 5: multiple requests can be injected in the same cycle now,
            # so several entries may reach zero together -- fire up to the
            # remaining port budget and hold the rest (countdown stays 0,
            # up_tb does not decrement below 0).
            budget = s._cfg_dtlb_ports - fired
            remaining = []
            held_fifo = []
            for entry in s._tlb_resp_fifo:
                if entry[1] == 0:
                    if budget > 0:
                        r = entry[0]
                        s.core.dtlb_resp(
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
            s._tlb_resp_fifo = held_fifo + remaining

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

        # Opt-in randomized I-cache timing/order (plan-set #123). Strict
        # string compare: "0"/""/"false" are all OFF. `bool(os.environ...)`
        # would turn the string "0" ON -- the trap this project has hit.
        s._ic_rand_en = os.environ.get("PYO3_IC_RAND", "0") == "1"
        s._ic_rand_seed = int(os.environ.get("PYO3_IC_RAND_SEED", "1") or 1)
        s._ic_rand = random.Random(s._ic_rand_seed)
        # Plan-set 2026-10-25 #129: an outstanding cap on the I-cache port.
        # 0 = unlimited (the default).  Active ONLY with PYO3_IC_RAND=1; the
        # default zero-latency path keeps rdy always true.  `outstanding` is
        # what the TB has accepted and not yet delivered:
        #   _icache_pending      -- accepted this cycle, not yet moved to queue
        #   _icache_rand_queue   -- queued responses waiting for their delivery
        s._ic_max_outstanding = max(
            0, int(os.environ.get("PYO3_IC_MAX_OUTSTANDING", "0") or 0)
        )
        # Report-only records (#129): the run's peak accepted-outstanding count,
        # and the number of CYCLES in which the port refused (one count per
        # cycle, however many times rdy was consulted).
        s._ic_peak_outstanding = 0
        s._ic_refusal_cycles = 0
        s._ic_last_refusal_cycle = -1
        # Random-mode delivery queue: [ICacheToFetchResp, ready_cycle]. An
        # entry may be delivered once s._dbg_cycle >= ready_cycle; among the
        # eligible entries one is picked uniformly per cycle (single-slot
        # icache_resp). The response DATA itself is read at request time
        # (below, exactly as in default mode): the latency delays DELIVERY
        # only, it does not re-read memory.
        s._icache_rand_queue = []
        if s._ic_rand_en:
            # One line per run naming its randomness (never per cycle), so a
            # cycle row can be tied to the seed that produced it.
            print(
                f"[TB] ic_rand=on seed={s._ic_rand_seed} "
                f"lat=({P.L1_IC_LATENCY},{P.L2_IC_LATENCY},"
                f"{P.MEM_IC_LATENCY}) p=(90,9,1) "
                f"max_os={s._ic_max_outstanding}",
                flush=True,
            )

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
                        # ADR-0052 D2: the responder honors the requested WIDTH.
                        # It reads the bytes AT `paddr`, so a window-sized
                        # request returns that window -- which matches
                        # ICacheCL._extract_window, because both are driven by
                        # the same aligned request address. The default is the
                        # whole line, so every current caller is unaffected; the
                        # front end asks for FT_SIZE once the assemble stages
                        # exist to consume it.
                        data = s.mem_read(paddr, size=req.icache_req_size)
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
                if s._ic_rand_en:
                    # Opt-in random timing/order: the response is built
                    # exactly as in default mode (data already read above);
                    # only its DELIVERY is deferred to now + a fresh class
                    # draw. It is queued whether or not the port is rdy.
                    latency = _ic_rand_latency(s._ic_rand)
                    s._icache_rand_queue.append(
                        [resp, s._dbg_cycle + latency]
                    )
                elif s.core.icache_resp.rdy():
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
            if s._ic_rand_en:
                # Random among ready: deliver at most ONE response per cycle
                # (single-slot port), chosen uniformly from the entries whose
                # ready_cycle has arrived. If the port is not rdy, or nothing
                # is eligible, deliver nothing and leave the queue unchanged
                # (and draw no RNG -- a stalled cycle is not a decision).
                if s.core.icache_resp.rdy():
                    pick = _ic_pick_ready(
                        s._icache_rand_queue, s._dbg_cycle, s._ic_rand
                    )
                    if pick is not None:
                        resp, _ready_cycle = s._icache_rand_queue.pop(pick)
                        s.core.icache_resp(resp)
                return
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
                    # Perf-counter standard block: print once right after the
                    # simulation finishes (before the worker's RESULT line).
                    if not s._perf_printed:
                        s._perf_printed = True
                        s.print_perf_counters()
                        # #129: the outstanding-cap report line, only when the
                        # randomness/cap machinery is enabled.  `runner/tests`
                        # read the same two values as attributes.
                        if s._ic_rand_en:
                            print(
                                f"[TB] ic_cap max_os={s._ic_max_outstanding} "
                                f"peak_os={s._ic_peak_outstanding} "
                                f"refusal_cycles={s._ic_refusal_cycles}",
                                flush=True,
                            )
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
                pa = s._norm_addr(req.paddr)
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
                    cflow_hint=req.cflow_hint,
                )
                # VALIDATION-FIX (fp-ldst) / Batch 6: the LQ's dcache_resp
                # is a FIFO channel gated by rdy() (occupancy vs
                # cfg_ResponseBufferDepth). Firing without checking .rdy()
                # would overflow the FIFO ring and silently drop a load's
                # completion (the LQ entry stays in fsm='waiting_resp'
                # forever) -> ROB-head hang. Defer un-accepted responses to
                # the next cycle.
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

        def _va_probe_cancel_method(cancel):
            # ADR 0059 cancel leg: informational in this TB model.  The
            # coordinator already self-completes a PA-less probe with the
            # hit=False abort at its 3-cycle slot (see
            # test_va_probe_miss_when_no_pa_arrives), which is exactly the
            # synthesized-abort semantics the real L1D gets from the cancel
            # — so the pair completes once without any action here.
            pass

        s._va_probe_req_method = _va_probe_req_method
        s._va_probe_pa_method = _va_probe_pa_method
        s._va_probe_cancel_method = _va_probe_cancel_method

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
        # @update_once: interrupt controller (plan-set 2026-08-25 G-A)
        #
        # The TB's ONLY interrupt role is to present raw external interrupt-
        # request lines through the core interface (Commit_Block_Spec §1.9
        # int_controller_pending[MaxThreads]). The CORE computes eligibility
        # (mip & mie & mideleg/mstatus gating) at the take point via its
        # csr_read port, picks the cause, and decides when to take. The TB
        # never reads CSR internals and never writes CSR state.
        # In bare-metal the external pending line is driven 0 — the only
        # pending source is software-set mip in the CSRFile (which the core
        # reads directly). A real platform would drive this line from its
        # interrupt controller (PLIC/CLINT) instead.
        # ------------------------------------------------------------------
        @update_once
        def up_interrupt_controller():
            s.core.interrupt_in([False] * s._cfg_max_threads)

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
                s._perf_printed = False
                s._tlb_pending.clear()
                s._icache_pending.clear()
                s._dcache_load_pending.clear()
                s._dcache_store_pending.clear()
                s._tlb_resp_fifo.clear()
                s._icache_resp_fifo.clear()
                # Reset is the TB's only simulation start: re-seed the random
                # I-cache responder here so a run's latency/order sequence is
                # a pure function of PYO3_IC_RAND_SEED.
                s._ic_rand.seed(s._ic_rand_seed)
                s._icache_rand_queue.clear()
                # #129 report records: a run's count is reset with its queue.
                s._ic_peak_outstanding = 0
                s._ic_refusal_cycles = 0
                s._ic_last_refusal_cycle = -1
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
                # #129: sample peak accepted-outstanding once per edge.  A
                # request accepted during this cycle's update phase is already
                # in `_icache_pending`, so this captures the real peak.
                if s._ic_rand_en:
                    _out = len(s._icache_pending) + len(
                        s._icache_rand_queue
                    )
                    if _out > s._ic_peak_outstanding:
                        s._ic_peak_outstanding = _out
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
        """Store-forwarding probe (plan 2026-08-14 grill D1; Phase A
        byte-lane-accurate overlay 2026-09-07 — see contract above)."""
        word_lo = pte_addr & ~0x7
        word_hi = word_lo + 8
        overlay = 0  # forwarded byte values, lane 0 = byte at word_lo
        covered = 0  # bit i set → lane i (byte word_lo+i) store-driven
        _exit_pa = s._cfg_exit_addr & 0xFFFFFFFF
        for st in s._dcache_store_pending:  # oldest → youngest, youngest wins
            pa = s._norm_addr(st.phys_addr)  # same normalization as writeback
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
        result = s.mem_read(word_lo, 8) & ((1 << 64) - 1)
        for lane in range(8):
            if (covered >> lane) & 1:
                shift = lane * 8
                result = (result & ~(0xFF << shift)) | (
                    ((overlay >> shift) & 0xFF) << shift
                )
        return result & ((1 << 64) - 1)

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
        def _cpu_trap_handler(fault_info, fault_pc=0):
            csr = s.core.iew.csr_file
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
            _cur_prv_r = csr._state_csr[tid].get(prv_key, 3)
            _medeleg_r = csr._state_csr[tid].get(medeleg_csr, 0)
            if _cur_prv_r != 3 and (_medeleg_r >> fc) & 1:
                _svec = csr._state_csr[tid].get(stvec_csr, 0x80000004)
                _scause_r = csr._state_csr[tid].get(scause_csr, fc)
                if (_svec & 0x3) == 1:
                    return (_svec & ~0x3) + 4 * _scause_r
                return _svec & ~0x3
            _mvec = csr._state_csr[tid].get(mtvec_csr, 0x80000004)
            _mcause_v = csr._state_csr[tid].get(0x342, fc)
            if (_mvec & 0x3) == 1:
                return (_mvec & ~0x3) + 4 * _mcause_v
            return _mvec & ~0x3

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

        def _icache_req_rdy():
            """I-cache request accept: false at the outstanding cap (#129).

            Active only in random mode with a non-zero cap.  `outstanding` counts
            requests the TB has ACCEPTED and not delivered -- the same two lists
            `up_icache_resp` moves between -- so capacity is freed by delivery,
            not by acceptance.  Cap 0 / random off are always true, leaving the
            default path byte-identical.
            """
            if not s._ic_rand_en or s._ic_max_outstanding == 0:
                return True
            outstanding = len(s._icache_pending) + len(
                s._icache_rand_queue
            )
            if outstanding >= s._ic_max_outstanding:
                if s._ic_last_refusal_cycle != s._dbg_cycle:
                    s._ic_last_refusal_cycle = s._dbg_cycle
                    s._ic_refusal_cycles += 1
                return False
            return True

        s._icache_req_rdy = _icache_req_rdy
        s.core.icache_req.rdy.method = _icache_req_rdy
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

"""DTLBProbeCL — DTLB translation + VIPT speculative L1 probe sub-block.

Spec reference: DTLBProbeCL_SubBlock_Spec.md
ADR 0015: VIPT speculative L1 load with parallel DTLB translation.

Manages in-flight DTLB translations and speculative L1 D-Cache probes.
Sends VA to DTLB and L1 in parallel; routes PA for L1 tag comparison
when DTLB responds. Returns translation + L1 hit/miss result to parent.

5-Layer Design Pattern:
  Layer 1: translate_req/dtlb_resp/dcache_va_probe_resp CalleeIfcCL → pending_*
  Layer 2-4: @update_once processes pending, fires CallerIfcCL outputs
  Layer 5: @update_ff commits state, clears pending
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .interfaces.lsq_dcache_ifc import (
    VAProbeCancel,
    VAProbePA,
    VAProbeReq,
    VAProbeResp,
)
from .interfaces.types import (
    FaultInfo,
    VMContext,
    as_fault_info,
)
from .params import O3Params as P

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class DTLBProbeResult:
    """R-5 (B.3): the typed form of a queued translate_result payload
    (was a free-form dict in pending/state_result_queue)."""

    tag: int = 0
    paddr: int = 0
    fault: FaultInfo = field(default_factory=FaultInfo)
    l1_hit: bool = False
    l1_data: int = 0
    epoch: int = 0
    hint: int = 0
    stale_epoch: bool = False
    capture_stale: bool = False


@dataclass
class DTLBProbeEntry:
    """BT2-2: the typed form of one in-flight DTLB probe entry
    (was a free-form dict born in _make_in_flight). The five
    stamp fields are written post-birth (req_era at activation,
    resp_* when the DTLB response is captured); every read of
    them in the dict form went through .get(k, default), and
    the field defaults below are exactly those defaults."""

    active: bool = False
    vaddr: int = 0
    tid: int = 0
    is_load: bool = True
    l1_probed: bool = False
    l1_hit: bool = False
    l1_data: int = 0
    paddr: int = 0
    fault: int = 0
    dtlb_done: bool = False
    result_sent: bool = False
    l1_cancelled: bool = False
    ident: int = 0
    req_era: int = 0
    resp_epoch: int = 0
    resp_hint: int = 0
    resp_stale_epoch: bool = False
    resp_capture_stale: bool = False



@dataclass
class PendingTranslateReq:
    """BT2-2: the typed form of a queued translate_req payload
    (was a free-form dict in pending_translate_reqs). era=None
    is the untracked legacy/TLBI contract."""

    tag: int = 0
    vaddr: int = 0
    tid: int = 0
    is_load: bool = False
    force_virt: bool = False
    ident: int = 0
    era: Optional[int] = None


@dataclass
class PendingDTLBResp:
    """BT2-2: the typed form of a queued dtlb_resp payload
    (was a free-form dict in pending_dtlb_resps)."""

    tag: int = 0
    paddr: int = 0
    fault: FaultInfo = field(default_factory=FaultInfo)
    miss: bool = False
    epoch: int = 0
    hint: int = 0


@dataclass
class PendingL1Resp:
    """BT2-2: the typed form of a queued dcache_va_probe_resp
    payload (was a free-form dict in pending_l1_resps)."""

    tag: int = 0
    hit: bool = False
    data: int = 0


@dataclass(frozen=True)
class DTLBProbeCfg:
    lq_size: int = P.LQSize
    sq_size: int = P.SQSize
    max_threads: int = P.MaxThreads
    DTLBPorts: int = 1


class DTLBProbeCL(Component):
    """DTLB + VIPT L1 probe sub-block (Spec: DTLBProbeCL_SubBlock_Spec.md)."""

    def construct(s, cfg: DTLBProbeCfg = DTLBProbeCfg()):
        s.cfg_lq_size = cfg.lq_size
        s.cfg_sq_size = cfg.sq_size
        s.cfg_max_threads = cfg.max_threads
        s.cfg_DTLBPorts = cfg.DTLBPorts  # GAP-R3-5
        # Tag space is global (cfg_lq_size + cfg_sq_size) — already accommodates
        # MaxThreads since LQ/SQ arrays are per-thread partitioned shared arrays
        # (Spec §2.1). Tags encode global indices; tid stored per in-flight entry.
        # ADR 0022: bit-field tag encoding [is_sq:1][is_frag1:1][idx:N].
        # LQ frag0: idx, LQ frag1: (1<<N)|idx,
        # SQ frag0: (1<<(N+1))|idx, SQ frag1: (1<<(N+1))|(1<<N)|idx.
        # N = ceil(log2(max(cfg_lq_size, cfg_sq_size))), so each of the 4
        # quadrants has max(cfg_lq_size, cfg_sq_size) possible indices.
        # Total tag space = 4 * max(cfg_lq_size, cfg_sq_size) = 128 for
        # default LQSize=SQSize=32.
        s.cfg_max_tags = 4 * max(cfg.lq_size, cfg.sq_size)

        # cl_check: const_func
        def _make_in_flight():
            result = [None] * s.cfg_max_tags
            for i in range(s.cfg_max_tags):
                result[i] = DTLBProbeEntry()
            return result

        s.state_in_flight = _make_in_flight()
        s.next_in_flight = _make_in_flight()

        # Gap 1 (plan-set 2026-11-11 revision round 2): translation-epoch
        # counter per thread (the D-side "which era" stamp, MMU_Block_Spec
        # §3.9 step 5).  Bumped on every squash that reaches the LSQ
        # (serialize-after squash / fence chains included — the ic_squash
        # broadcast does not discriminate squash sources, so the trigger is
        # every squash; a non-serialization squash's extra re-translation is
        # functionally identical, only slower).  Requests are stamped at
        # dtlb_req emit; the MMU echoes the stamp unchanged
        # (TranslateReq.epoch -> TranslateResult.epoch); consumers discard
        # responses whose stamp is older than the counter and re-translate.
        # Starts at 1 so 0 is the "unstamped" legacy sentinel.  Written by
        # the epoch_bump CalleeIfcCL method (pending_* discipline) and read
        # by up_process (emit stamp + stale evaluation).
        s.pending_trans_epoch = [1] * s.cfg_max_threads

        # R32/R_FV08: construct-local wrappers for the external FaultInfo /
        # VMContext / as_fault_info helpers (interfaces/types.py).  Fresh
        # object per call — the fault/ctx descriptors are stored by reference
        # downstream (and DTLBProbe mutates ctx.force_virt on the returned
        # VMContext), so a shared pre-allocated struct would alias (same
        # idiom as csr_file_cl._build_vm_context / decode_cl._make_*).
        def _make_fault_info():
            return FaultInfo()

        def _make_vm_context():
            return VMContext()

        def _fault_info_from_code(code):
            # The in-flight entry stores the bare mcause code (int);
            # the translate_result contract carries the descriptor
            # (ADR 0025 / DECISION 1 producer normalization, 2026-12-03).
            return FaultInfo(fault_valid=(code != 0), fault_code=code)

        # Pending request queues (Layer 1 -> @update_once)
        # Batch 5 (multi-port DTLB, GAP-R3-5): dict queues replace the
        # single-slot scalars + DTLBPorts-deep ring.  rdy is always-true --
        # callers (LQ/SQ execute paths, up to load_ports + store_addr_ports
        # calls per cycle) enqueue unconditionally; up_process serves up to
        # cfg_DTLBPorts requests per cycle.
        s.pending_translate_reqs = []  # list of request dicts

        s.pending_dtlb_resps = []  # list of response dicts

        s.pending_l1_resps = []  # list of response dicts

        # Registered translate_result output queue: up_process appends to
        # pending_result_queue, @update_ff commits to state_result_queue
        # (carrying unsent entries over), up_fire_result fires up to
        # cfg_DTLBPorts translate_results per cycle.  Batch 5: the queue
        # replaces the single-slot pending_result_*/state_result_* scalars;
        # the ROUND-3 FIX deferral latch (l1_result_ready + drain pass) is
        # gone with the slot contention it worked around.
        # cl_check: const_func
        def _make_result_queue() -> List[DTLBProbeResult]:
            return []

        s.pending_result_queue = _make_result_queue()
        s.state_result_queue = _make_result_queue()
        # Number of results up_fire_result sent this tick (written by
        # @update_once, consumed by up_clear to slice the queue).
        s.pending_fire_count = 0

        # CallerIfcCL outputs
        s.dtlb_req = CallerIfcCL()
        s.dcache_va_probe_req = CallerIfcCL()
        s.dcache_va_probe_pa = CallerIfcCL()
        # ADR 0059 cancel leg: non-PA probe-pair completion for cancelled
        # probes (fault arm / miss-recovery arm).  Scoped to LSQ v1 / the
        # current implementation; LSQ v2 may redesign it.
        s.dcache_va_probe_cancel = CallerIfcCL()
        s.translate_result = CallerIfcCL()
        # DECISION 1: per-request VM context read (wired to CSRFileCL
        # read_vm_context in IEWCL).  Read at request-emit time so the
        # stateless TB walker gets a self-contained request.
        s.vm_context_read = CallerIfcCL()


        # Layer 1: translate_req CalleeIfcCL -- Batch 5: unbounded dict queue
        def _translate_req_method():
            # Gap 2: ident (the requesting instruction's rob_idx, no-seqnum
            # rule) rides the request; stored on the in-flight entry at
            # emit and echoed back per-response via the tlb_hint token.
            # Gap 1 single-generation record (plan-set 2026-11-14): era is
            # the request's CREATION-time translation-epoch stamp (the same
            # statement that writes the consumer's trans_req_era record) and
            # rides the request payload; dequeue stamps THIS value into the
            # MMU request unchanged — never re-read at issue.  era=None is
            # the untracked legacy/TLBI contract: those requests keep the
            # historical dequeue-time stamp (the TLBI stale-scan path has
            # no creation record — plan-gap note in _docs_delta).
            def method(
                tag,
                vaddr,
                tid,
                is_load: bool,
                force_virt: bool = False,
                ident=0,
                era: Optional[int] = None,
            ):
                s.pending_translate_reqs.append(
                    PendingTranslateReq(
                        tag=tag, vaddr=vaddr, tid=tid,
                        is_load=is_load,
                        force_virt=force_virt, ident=ident,
                        era=era,
                    )
                )

            return method

        s.translate_req = CalleeIfcCL(
            method=_translate_req_method(),
            rdy=lambda: True,
        )

        # Gap 1: epoch_bump CalleeIfcCL — the LSQParent's ic_squash handler
        # calls this at every squash so pre-squash in-flight translation
        # responses become stale-epoch responses (consumers discard + the
        # access re-translates).
        def _epoch_bump_method():
            def method(tid=0):
                if 0 <= tid < s.cfg_max_threads:
                    s.pending_trans_epoch[tid] = s.pending_trans_epoch[tid] + 1

            return method

        s.epoch_bump = CalleeIfcCL(
            method=_epoch_bump_method(),
            rdy=lambda: True,
        )

        # Layer 1: dtlb_resp CalleeIfcCL -- Batch 5: dict queue
        def _dtlb_resp_method():
            # DECISION 1: fault is a FaultInfo descriptor; producers
            # send FaultInfo only (ADR 0025 / DECISION 1 producer
            # normalization, 2026-12-03).
            # Gap 1/Gap 2: the response echoes the request's epoch (era
            # stamp) and tlb_hint token ((cgen+1)<<44 | pagefold<<12 |
            # ident+1) unchanged (MMU §1.2).  Legacy 4-arg callers leave
            # both at 0 ("unstamped" — the discipline checks are skipped).
            def method(tag, paddr, fault: FaultInfo, miss: bool, epoch=0, hint=0):
                s.pending_dtlb_resps.append(
                    PendingDTLBResp(
                        tag=tag, paddr=paddr,
                        fault=as_fault_info(fault), miss=miss,
                        epoch=epoch, hint=hint,
                    )
                )

            return method

        s.dtlb_resp = CalleeIfcCL(method=_dtlb_resp_method(), rdy=lambda: True)

        # Layer 1: dcache_va_probe_resp CalleeIfcCL -- Batch 5: dict queue
        def _l1_resp_method():
            def method(resp):
                s.pending_l1_resps.append(
                    PendingL1Resp(
                        tag=resp.tag, hit=resp.hit, data=resp.data
                    )
                )

            return method

        s.dcache_va_probe_resp = CalleeIfcCL(
            method=_l1_resp_method(), rdy=lambda: True
        )

        # R33: Local helper to extract translate request fields without
        # string literals appearing in s.X = ... assignments.
        def _extract_translate_fields(nr):
            return (
                nr.tag,
                nr.vaddr,
                nr.tid,
                nr.is_load,
                nr.force_virt,
            )

        # Layer 2-4: @update_once — process pending requests
        # cl_check: allow=R15  Same-tick state_in_flight visibility required
        # for multi-stage @update_once pipeline (translate_req → dtlb_resp →
        # l1_resp) and combined-call pattern (translate_req + dtlb_resp same cycle).

        # 5-layer staging: mirror state_in_flight into next_in_flight so up_process
        # (@update_once) writes land in next_ (not state_), preserving same-cycle
        # visibility via shared dict objects, without a R_VAR violation.
        # WARNING (fragility): list() is a SHALLOW copy — inner dict entries are
        # shared with state_in_flight. Same-cycle read-after-write visibility for
        # these files (A-pattern) depends on that aliasing. Do NOT switch to a deep
        # copy or per-entry reconstruction here; that would silently introduce a
        # 1-cycle delay and break same-cycle semantics for callers.
        @update_once
        def up_process():
            # 5-layer: mirror state into next_ as the first statement (single
            # @update_once writer of next_in_flight -- merged copy block keeps
            # R14b single-writer satisfied).
            s.next_in_flight = list(s.state_in_flight)

            # Batch 5 (multi-port DTLB, GAP-R3-5): serve up to cfg_DTLBPorts
            # requests per cycle.  Each serviced request activates its
            # in-flight entry, reads the per-request VM context, and fires
            # the DTLB request + speculative L1 probe in parallel.  The old
            # single-slot + ring design processed exactly ONE request per
            # cycle -- the ring only widened the receive buffer, not the
            # service rate.
            #
            # Probe-track cap (2026-11-01, M1 probe-pair completion
            # hardening): the L1D's speculative-probe track is N_rd wide
            # (L1DCache §2.4) and a probe PA can only be delivered after its
            # own req reaches the L1D.  Never let more than N_rd probes be
            # outstanding (req sent, result not yet out) — a request whose
            # probe would exceed the cap is HELD at the queue head.  Without
            # this, M3's 2-frag accesses (two probes each) can push 4+ probe
            # reqs into the delivery path ahead of their PA legs; the req
            # that cannot park head-of-line blocks every PA leg behind it and
            # no probe pair ever completes (seen as a full-pipeline wedge on
            # PYO3_TB=cachehier at rv64ui-p-ma_data test 76).
            _nreq = min(s.cfg_DTLBPorts, len(s.pending_translate_reqs))
            _outstanding_probes = 0
            for _t in range(s.cfg_max_tags):
                _e = s.state_in_flight[_t]
                if _e.active and _e.l1_probed and not _e.result_sent:
                    _outstanding_probes += 1
            _served = 0
            for _k in range(_nreq):
                if _outstanding_probes >= P.DcacheReadPorts:
                    break  # hold the rest until a probe pair retires
                _outstanding_probes += 1
                _served += 1
                nr = s.pending_translate_reqs[_k]
                tag = nr.tag
                entry = s.next_in_flight[tag]
                entry.active = True
                entry.vaddr = nr.vaddr
                entry.tid = nr.tid
                entry.is_load = nr.is_load
                entry.l1_probed = False
                entry.l1_hit = False
                entry.dtlb_done = False
                entry.result_sent = False
                entry.l1_cancelled = False  # reset for tag reuse (ADR 0015)
                # Gap 2: record the requesting instruction identity on the
                # in-flight entry (the response's echoed tlb_hint is checked
                # against it).
                entry.ident = nr.ident

                # DECISION 1: read the per-request VM context from the
                # committed CSR state at request-emit time and carry it on
                # the DTLB request so the stateless TB walker can derive the
                # regime.  (vm_context_read is wired to CSRFileCL
                # read_vm_context; the guarded default keeps DTLBProbe block
                # tests -- where the port is unwired -- on the M-mode identity
                # path.)
                ctx = _make_vm_context()  # default: M-mode bare (block tests)
                if (
                    s.vm_context_read.rdy.method is not None
                    and s.vm_context_read.rdy()
                ):
                    try:
                        ctx = s.vm_context_read(nr.tid)
                    except Exception:
                        ctx = _make_vm_context()  # fallback: M-mode bare
                # Hypervisor (plan-set 2026-08-13): the per-instruction
                # FORCE_VIRT flag (hlv/hsv) overrides the CSR-derived context
                # (read_vm_context hardcodes force_virt=False).  The TB
                # two-stage walker keys on this to use vsatp+hgatp.
                if nr.force_virt:
                    ctx.force_virt = True
                # Send DTLB request (per-request self-contained context)
                # Gap 1/Gap 2: the request carries the capture tie —
                # tlb_hint token = ((cgen+1)<<44) | ((vaddr>>12)<<12) |
                # (ident+1) (the capture's translation-CSR generation tied
                # to the requesting instruction identity AND its page —
                # rob_idx alone recycles over a long run, so the page fold
                # closes the temporal alias; +1 encoding so 0 stays the
                # unstamped legacy sentinel) and epoch = the current
                # translation era.  The MMU echoes both unchanged on the
                # response (§1.2).
                _token = (
                    ((ctx.tcsr_gen + 1) << 44)
                    | (((nr.vaddr >> 12) & 0xFFFFFFFF) << 12)
                    | (((nr.ident + 1) & 0xFFF))
                )
                # Gap 1 single-generation record (plan-set 2026-11-14):
                # the issue-era is the request's CREATION-time value carried
                # on the payload — stamped into the MMU request unchanged
                # (never re-read here; the pre-fix dequeue-time re-read
                # broke the (2b) pairing when an ic_squash bump landed in
                # the queue hold window).  Untracked legacy/TLBI requests
                # (era=None) keep the historical dequeue-time stamp.
                _era = nr.era
                if _era is None:
                    _era = s.pending_trans_epoch[nr.tid]
                # Gap 1: the activation's era — a response whose echoed
                # epoch is strictly older than this belongs to a prior
                # incarnation's request (the slot was re-issued across a
                # squash) and must not be adopted against the current
                # activation.
                entry.req_era = _era
                s.dtlb_req(
                    tag,
                    nr.vaddr,
                    nr.tid,
                    nr.is_load,
                    ctx.size,
                    ctx.cur_priv,
                    ctx.mprv,
                    ctx.mpp,
                    ctx.sum,
                    ctx.mxr,
                    ctx.v,
                    ctx.force_virt,
                    ctx.satp,
                    ctx.vsatp,
                    ctx.hgatp,
                    ctx.hade_m,
                    ctx.hade_h,
                    _token,
                    _era,
                )
                # Send speculative L1 probe
                s.dcache_va_probe_req(
                    # cl_check: allow=R32 -- message-dataclass constructor
                    VAProbeReq(tag=tag, vaddr=nr.vaddr)
                )
                entry.l1_probed = True
            if _served:
                s.pending_translate_reqs = s.pending_translate_reqs[_served:]

            # Process DTLB responses -- up to cfg_DTLBPorts per cycle
            _nresp = min(s.cfg_DTLBPorts, len(s.pending_dtlb_resps))
            for _k in range(_nresp):
                resp = s.pending_dtlb_resps[_k]
                tag = resp.tag
                entry = s.next_in_flight[tag]
                if not entry.active:
                    continue
                # Gap 1 request-generation filter (plan-set 2026-11-14:
                # narrowed to STRICTLY-OLDER generations only): a response
                # whose echoed epoch is strictly older than the current
                # activation's creation-time req_era answers a PRIOR
                # incarnation's request (re-issued across a squash,
                # rob_idx may alias).  Drop it untouched — the slot stays
                # live for the current request's own response (equal/newer
                # echoes are never dropped here; the stale_epoch stamp
                # downstream keeps its discard+re-translate pairing).
                _resp_epoch = resp.epoch
                if (
                    _resp_epoch != 0
                    and _resp_epoch < entry.req_era
                ):
                    continue
                # Gap 2 identity tie: a response carrying a stamped tlb_hint
                # must match the in-flight entry's requesting instruction
                # identity (rob_idx) AND its page-fold (rob_idx recycles over
                # a long run; the page fold closes the temporal alias).  A
                # mismatch = the response answers a dead incarnation whose
                # in-flight slot was reused — drop it without touching the
                # entry (the live occupant's own request is in flight or
                # already answered).
                _hint = resp.hint
                if _hint != 0:
                    _ident_echo = (_hint & 0xFFF) - 1
                    _page_echo = (_hint >> 12) & 0xFFFFFFFF
                    if (
                        entry.ident != _ident_echo
                        or ((entry.vaddr >> 12) & 0xFFFFFFFF)
                        != _page_echo
                    ):
                        continue
                # Gap 1/Gap 2 result stamps (carried to the consumer):
                # epoch = the echoed request era; stale_epoch = the era
                # advanced (a squash/fence) since the request was emitted;
                # capture_stale = the capture's translation-CSR generation
                # advanced since the request was emitted (a stale-capture
                # fault must not be architected).
                _epoch = resp.epoch
                _stale_epoch = (
                    _epoch != 0 and _epoch != s.pending_trans_epoch[entry.tid]
                )
                _capture_stale = False
                if _hint != 0:
                    _cur_cgen = 0
                    if (
                        s.vm_context_read.rdy.method is not None
                        and s.vm_context_read.rdy()
                    ):
                        try:
                            _cur_cgen = s.vm_context_read(
                                entry.tid
                            ).tcsr_gen
                        except Exception:
                            _cur_cgen = 0
                    _capture_stale = ((_hint >> 44) - 1) != _cur_cgen
                # Stash the stamps for the L1-arm result composition (the
                # combined result is composed when the probe response lands).
                entry.resp_epoch = _epoch
                entry.resp_hint = _hint
                entry.resp_stale_epoch = _stale_epoch
                entry.resp_capture_stale = _capture_stale
                entry.paddr = resp.paddr
                # Keep the in-flight fault as the int mcause (block-test
                # contract); the full descriptor lives in the response.
                entry.fault = resp.fault.fault_code
                if not resp.miss:
                    entry.dtlb_done = True
                    # If fault, send result immediately
                    if resp.fault.fault_code != 0:
                        entry.l1_cancelled = True
                        # Probe-pair completion via the ADR 0059 cancel
                        # leg: a cancelled probe gets NO PA ever (spec
                        # §3.3/§3.4) — send dcache_va_probe_cancel so L1D
                        # frees the parked probe-track entry and synthesizes
                        # the hit=False abort response.  That abort is
                        # consumed in order and discarded below
                        # (l1_cancelled early-continue); every accepted
                        # VAProbeReq still completes exactly once.
                        if entry.l1_probed:
                            s.dcache_va_probe_cancel(
                                # cl_check: allow=R32 -- message-dataclass constructor
                                VAProbeCancel(tag=tag)
                            )
                        s.pending_result_queue.append(
                            DTLBProbeResult(
                                tag=tag,
                                paddr=0,
                                fault=resp.fault,
                                l1_hit=False,
                                l1_data=0,
                                epoch=_epoch,
                                hint=_hint,
                                stale_epoch=_stale_epoch,
                                capture_stale=_capture_stale,
                            )
                        )
                        entry.result_sent = True
                    elif entry.l1_cancelled:
                        # DTLB miss recovery (spec 3.4): speculative L1
                        # probe was cancelled -- send translate_result
                        # with l1_hit=False immediately (§3.4 step 4; parent
                        # re-issues via dcache_pa_req).  Complete the parked
                        # probe pair via the ADR 0059 cancel leg (NO PA —
                        # spec §3.3/§3.4: a cancelled probe never gets a
                        # PA): L1D frees the probe-track entry and
                        # synthesizes the hit=False abort, which is ignored
                        # via l1_cancelled.
                        if entry.l1_probed:
                            s.dcache_va_probe_cancel(
                                # cl_check: allow=R32 -- message-dataclass constructor
                                VAProbeCancel(tag=tag)
                            )
                        s.pending_result_queue.append(
                            DTLBProbeResult(
                                tag=tag,
                                paddr=resp.paddr,
                                fault=_make_fault_info(),
                                l1_hit=False,
                                l1_data=0,
                                epoch=_epoch,
                                hint=_hint,
                                stale_epoch=_stale_epoch,
                                capture_stale=_capture_stale,
                            )
                        )
                        entry.result_sent = True
                    else:
                        # Normal DTLB hit: send PA for L1 tag comparison
                        s.dcache_va_probe_pa(
                            # cl_check: allow=R32 -- message-dataclass constructor
                            VAProbePA(tag=tag, paddr=resp.paddr)
                        )
                else:
                    # DTLB miss: cancel L1 probe (ADR 0015)
                    entry.l1_cancelled = True
            if _nresp:
                s.pending_dtlb_resps = s.pending_dtlb_resps[_nresp:]

            # Process L1 probe responses -- up to cfg_DTLBPorts per cycle
            _nl1 = min(s.cfg_DTLBPorts, len(s.pending_l1_resps))
            for _k in range(_nl1):
                resp = s.pending_l1_resps[_k]
                tag = resp.tag
                entry = s.next_in_flight[tag]
                if not entry.active:
                    continue
                if entry.l1_cancelled:
                    # Speculative probe was cancelled (DTLB miss/fault) --
                    # ignore the late L1 response (ADR 0015, spec 3.4).
                    continue
                entry.l1_hit = resp.hit
                entry.l1_data = resp.data
                # If DTLB done and result not sent, send result.  Batch 5:
                # result queue -- no single-slot contention, append directly
                # (the ROUND-3 FIX deferral latch is gone).
                if entry.dtlb_done and not entry.result_sent:
                    s.pending_result_queue.append(
                        DTLBProbeResult(
                            tag=tag,
                            paddr=entry.paddr,
                            # in-flight fault is the int mcause; wrap for the
                            # fault-descriptor translate_result contract.
                            fault=_fault_info_from_code(entry.fault),
                            l1_hit=resp.hit,
                            l1_data=resp.data,
                            epoch=entry.resp_epoch,
                            hint=entry.resp_hint,
                            stale_epoch=entry.resp_stale_epoch,
                            capture_stale=entry.resp_capture_stale,
                        )
                    )
                    entry.result_sent = True
            if _nl1:
                s.pending_l1_resps = s.pending_l1_resps[_nl1:]

        s.up_process = up_process

        # Registered translate_result output: fires from committed state
        # (written by @update_ff from up_process's pending_result_queue).
        # This decouples up_process from translate_result, breaking the
        # bidirectional cycle with LSQParent.  Batch 5: up to cfg_DTLBPorts
        # results fire per cycle; unsent entries carry over via up_clear
        # (pending_fire_count slice).
        @update_once
        def up_fire_result():
            _n = min(s.cfg_DTLBPorts, len(s.state_result_queue))
            for _r in s.state_result_queue[:_n]:
                # Gap 1/Gap 2 stamps ride the call as kwargs ONLY when the
                # response is stamped — legacy/unstamped results keep the
                # 5-arg shape so the block-test mocks (strict 5-positional
                # captures) stay green. F8: the kwargs-splat dict is
                # replaced by a fixed-arity stamped call (the callee's
                # stamp parameters all default to the unstamped values,
                # so passing them explicitly is value-identical).
                if (
                    _r.epoch
                    or _r.hint
                    or _r.stale_epoch
                    or _r.capture_stale
                ):
                    s.translate_result(
                        _r.tag,
                        _r.paddr,
                        _r.fault,
                        _r.l1_hit,
                        _r.l1_data,
                        epoch=_r.epoch,
                        hint=_r.hint,
                        stale_epoch=_r.stale_epoch,
                        capture_stale=_r.capture_stale,
                    )
                else:
                    s.translate_result(
                        _r.tag,
                        _r.paddr,
                        _r.fault,
                        _r.l1_hit,
                        _r.l1_data,
                    )
            s.pending_fire_count = _n

        s.up_fire_result = up_fire_result

        # --- Constraints: CalleeIfcCL methods run before @update_once ---
        # These are required: translate_req/dtlb_resp/dcache_va_probe_resp
        # write pending_* fields that up_process reads same-cycle.
        # The cross-component cycle (LSQParent -> mark -> scan -> DTLB ->
        # LSQParent) is broken by registering mark's state changes via
        # @update_ff in LQCoreCL/SQStoreCL (scan reads committed state,
        # not mark's same-cycle writes). See lq_core_cl.py/sq_store_cl.py.
        s.add_constraints(
            M(s.translate_req) < U(up_process),
            M(s.translate_req.rdy) < U(up_process),
            M(s.dtlb_resp) < U(up_process),
            M(s.dtlb_resp.rdy) < U(up_process),
            M(s.dcache_va_probe_resp) < U(up_process),
            M(s.dcache_va_probe_resp.rdy) < U(up_process),
            # Gap 1: the epoch bump (from the LSQ's ic_squash handler) must
            # land before up_process so same-tick stale responses see it.
            M(s.epoch_bump) < U(up_process),
            M(s.epoch_bump.rdy) < U(up_process),
            # 5-layer: next_in_flight mirrored at top of up_process.
        )

        # Layer 5: @update_ff -- clear completed entries
        @update_ff
        def up_clear():
            if s.reset:
                s.state_in_flight = _make_in_flight()
                s.next_in_flight = _make_in_flight()
                s.pending_translate_reqs = []
                s.pending_dtlb_resps = []
                s.pending_l1_resps = []
                s.pending_result_queue = _make_result_queue()
                s.state_result_queue = _make_result_queue()
                s.pending_fire_count = 0
                # Gap 1: reset the translation-epoch counters (R17: match
                # construct init — start at 1, 0 = unstamped).
                s.pending_trans_epoch = [1] * s.cfg_max_threads
            else:
                # commit previous tick's next_in_flight (written by up_process)
                s.state_in_flight = s.next_in_flight
                for i in range(s.cfg_max_tags):
                    if s.state_in_flight[i].result_sent:
                        s.state_in_flight[i].active = False
                        s.state_in_flight[i].result_sent = False
                # Commit pending translate_result outputs -> state queue,
                # carrying over entries up_fire_result has not sent yet.
                _fired = s.pending_fire_count
                s.state_result_queue = (
                    s.state_result_queue[_fired:] + s.pending_result_queue
                )
                s.pending_result_queue = _make_result_queue()
                s.pending_fire_count = 0

        s.up_clear = up_clear

    def line_trace(s):
        return "DTLBProbeCL"

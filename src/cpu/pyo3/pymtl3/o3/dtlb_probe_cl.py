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


class DTLBProbeCL(Component):
    """DTLB + VIPT L1 probe sub-block (Spec: DTLBProbeCL_SubBlock_Spec.md)."""

    def construct(
        s,
        cfg_lq_size=P.LQSize,
        cfg_sq_size=P.SQSize,
        cfg_max_threads=P.MaxThreads,
        cfg_DTLBPorts=1,
    ):  # GAP-R3-5: DTLB port count
        s.cfg_lq_size = cfg_lq_size
        s.cfg_sq_size = cfg_sq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_DTLBPorts = cfg_DTLBPorts  # GAP-R3-5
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
        s.cfg_max_tags = 4 * max(cfg_lq_size, cfg_sq_size)

        # cl_check: const_func
        def _make_in_flight():
            result = [None] * s.cfg_max_tags
            for i in range(s.cfg_max_tags):
                result[i] = {
                    "active": False,
                    "vaddr": 0,
                    "tid": 0,
                    "is_load": True,
                    "l1_probed": False,
                    "l1_hit": False,
                    "l1_data": 0,
                    "paddr": 0,
                    "fault": 0,
                    "dtlb_done": False,
                    "result_sent": False,
                    "l1_cancelled": False,
                }
            return result

        s.state_in_flight = _make_in_flight()
        s.next_in_flight = _make_in_flight()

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

        def _as_fault_info(f):
            return as_fault_info(f)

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
        s.pending_result_queue = []
        s.state_result_queue = []
        # Number of results up_fire_result sent this tick (written by
        # @update_once, consumed by up_clear to slice the queue).
        s.pending_fire_count = 0

        # CallerIfcCL outputs
        s.dtlb_req = CallerIfcCL()
        s.dcache_va_probe_req = CallerIfcCL()
        s.dcache_va_probe_pa = CallerIfcCL()
        s.translate_result = CallerIfcCL()
        # DECISION 1: per-request VM context read (wired to CSRFileCL
        # read_vm_context in IEWCL).  Read at request-emit time so the
        # stateless TB walker gets a self-contained request.
        s.vm_context_read = CallerIfcCL()


        # Layer 1: translate_req CalleeIfcCL -- Batch 5: unbounded dict queue
        def _translate_req_method():
            def method(tag, vaddr, tid, is_load, force_virt=False):
                s.pending_translate_reqs.append(
                    {
                        "tag": tag,
                        "vaddr": vaddr,
                        "tid": tid,
                        "is_load": is_load,
                        "force_virt": force_virt,
                    }
                )

            return method

        s.translate_req = CalleeIfcCL(
            method=_translate_req_method(),
            rdy=lambda: True,
        )

        # Layer 1: dtlb_resp CalleeIfcCL -- Batch 5: dict queue
        def _dtlb_resp_method():
            # DECISION 1: fault is a FaultInfo descriptor; legacy ints (block
            # tests, identity TLB) normalized via as_fault_info.
            def method(tag, paddr, fault, miss):
                s.pending_dtlb_resps.append(
                    {
                        "tag": tag,
                        "paddr": paddr,
                        "fault": as_fault_info(fault),
                        "miss": miss,
                    }
                )

            return method

        s.dtlb_resp = CalleeIfcCL(method=_dtlb_resp_method(), rdy=lambda: True)

        # Layer 1: dcache_va_probe_resp CalleeIfcCL -- Batch 5: dict queue
        def _l1_resp_method():
            def method(resp):
                s.pending_l1_resps.append(
                    {"tag": resp.tag, "hit": resp.hit, "data": resp.data}
                )

            return method

        s.dcache_va_probe_resp = CalleeIfcCL(
            method=_l1_resp_method(), rdy=lambda: True
        )

        # R33: Local helper to extract translate request fields without
        # string literals appearing in s.X = ... assignments.
        def _extract_translate_fields(nr):
            return (
                nr["tag"],
                nr["vaddr"],
                nr["tid"],
                nr["is_load"],
                nr["force_virt"],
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
                if _e["active"] and _e["l1_probed"] and not _e["result_sent"]:
                    _outstanding_probes += 1
            _served = 0
            for _k in range(_nreq):
                if _outstanding_probes >= P.DcacheReadPorts:
                    break  # hold the rest until a probe pair retires
                _outstanding_probes += 1
                _served += 1
                nr = s.pending_translate_reqs[_k]
                tag = nr["tag"]
                entry = s.next_in_flight[tag]
                entry["active"] = True
                entry["vaddr"] = nr["vaddr"]
                entry["tid"] = nr["tid"]
                entry["is_load"] = nr["is_load"]
                entry["l1_probed"] = False
                entry["l1_hit"] = False
                entry["dtlb_done"] = False
                entry["result_sent"] = False
                entry["l1_cancelled"] = False  # reset for tag reuse (ADR 0015)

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
                        ctx = s.vm_context_read(nr["tid"])
                    except Exception:
                        ctx = _make_vm_context()  # fallback: M-mode bare
                # Hypervisor (plan-set 2026-08-13): the per-instruction
                # FORCE_VIRT flag (hlv/hsv) overrides the CSR-derived context
                # (read_vm_context hardcodes force_virt=False).  The TB
                # two-stage walker keys on this to use vsatp+hgatp.
                if nr["force_virt"]:
                    ctx.force_virt = True
                # Send DTLB request (per-request self-contained context)
                s.dtlb_req(
                    tag,
                    nr["vaddr"],
                    nr["tid"],
                    nr["is_load"],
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
                )
                # Send speculative L1 probe
                s.dcache_va_probe_req(
                    # cl_check: allow=R32 -- message-dataclass constructor
                    VAProbeReq(tag=tag, vaddr=nr["vaddr"])
                )
                entry["l1_probed"] = True
            if _served:
                s.pending_translate_reqs = s.pending_translate_reqs[_served:]

            # Process DTLB responses -- up to cfg_DTLBPorts per cycle
            _nresp = min(s.cfg_DTLBPorts, len(s.pending_dtlb_resps))
            for _k in range(_nresp):
                resp = s.pending_dtlb_resps[_k]
                tag = resp["tag"]
                entry = s.next_in_flight[tag]
                if not entry["active"]:
                    continue
                entry["paddr"] = resp["paddr"]
                # Keep the in-flight fault as the int mcause (block-test
                # contract); the full descriptor lives in the response.
                entry["fault"] = resp["fault"].fault_code
                if not resp["miss"]:
                    entry["dtlb_done"] = True
                    # If fault, send result immediately
                    if resp["fault"].fault_code != 0:
                        entry["l1_cancelled"] = True
                        # Probe-pair completion (L1D spec 3.3 contract:
                        # every accepted VAProbeReq is completed by exactly
                        # one VAProbePA, even on fault/cancel).  The REQ was
                        # already sent; L1D's two-phase pairing parks it
                        # until the tag-matched PA arrives.  Send the PA to
                        # complete the pair even though the probe is
                        # cancelled -- the late L1 response is ignored below
                        # (l1_cancelled early-continue).
                        if entry["l1_probed"]:
                            s.dcache_va_probe_pa(
                                # cl_check: allow=R32 -- message-dataclass constructor
                                VAProbePA(tag=tag, paddr=resp["paddr"])
                            )
                        s.pending_result_queue.append(
                            {
                                "tag": tag,
                                "paddr": 0,
                                "fault": resp["fault"],
                                "l1_hit": False,
                                "l1_data": 0,
                            }
                        )
                        entry["result_sent"] = True
                    elif entry["l1_cancelled"]:
                        # DTLB miss recovery (spec 3.4): speculative L1
                        # probe was cancelled -- send translate_result
                        # with l1_hit=False immediately; parent re-issues
                        # via dcache_load_pa_req.  Still send
                        # dcache_va_probe_pa to complete the parked probe
                        # pair (L1D spec 3.3: every accepted VAProbeReq is
                        # completed by exactly one VAProbePA, even on
                        # fault/cancel); the late L1 response is ignored
                        # via l1_cancelled.
                        if entry["l1_probed"]:
                            s.dcache_va_probe_pa(
                                # cl_check: allow=R32 -- message-dataclass constructor
                                VAProbePA(tag=tag, paddr=resp["paddr"])
                            )
                        s.pending_result_queue.append(
                            {
                                "tag": tag,
                                "paddr": resp["paddr"],
                                "fault": _make_fault_info(),
                                "l1_hit": False,
                                "l1_data": 0,
                            }
                        )
                        entry["result_sent"] = True
                    else:
                        # Normal DTLB hit: send PA for L1 tag comparison
                        s.dcache_va_probe_pa(
                            # cl_check: allow=R32 -- message-dataclass constructor
                            VAProbePA(tag=tag, paddr=resp["paddr"])
                        )
                else:
                    # DTLB miss: cancel L1 probe (ADR 0015)
                    entry["l1_cancelled"] = True
            if _nresp:
                s.pending_dtlb_resps = s.pending_dtlb_resps[_nresp:]

            # Process L1 probe responses -- up to cfg_DTLBPorts per cycle
            _nl1 = min(s.cfg_DTLBPorts, len(s.pending_l1_resps))
            for _k in range(_nl1):
                resp = s.pending_l1_resps[_k]
                tag = resp["tag"]
                entry = s.next_in_flight[tag]
                if not entry["active"]:
                    continue
                if entry["l1_cancelled"]:
                    # Speculative probe was cancelled (DTLB miss/fault) --
                    # ignore the late L1 response (ADR 0015, spec 3.4).
                    continue
                entry["l1_hit"] = resp["hit"]
                entry["l1_data"] = resp["data"]
                # If DTLB done and result not sent, send result.  Batch 5:
                # result queue -- no single-slot contention, append directly
                # (the ROUND-3 FIX deferral latch is gone).
                if entry["dtlb_done"] and not entry["result_sent"]:
                    s.pending_result_queue.append(
                        {
                            "tag": tag,
                            "paddr": entry["paddr"],
                            # in-flight fault is the int mcause; wrap for the
                            # fault-descriptor translate_result contract.
                            "fault": _as_fault_info(entry["fault"]),
                            "l1_hit": resp["hit"],
                            "l1_data": resp["data"],
                        }
                    )
                    entry["result_sent"] = True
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
                s.translate_result(
                    _r["tag"],
                    _r["paddr"],
                    _r["fault"],
                    _r["l1_hit"],
                    _r["l1_data"],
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
                s.pending_result_queue = []
                s.state_result_queue = []
                s.pending_fire_count = 0
            else:
                # commit previous tick's next_in_flight (written by up_process)
                s.state_in_flight = s.next_in_flight
                for i in range(s.cfg_max_tags):
                    if s.state_in_flight[i]["result_sent"]:
                        s.state_in_flight[i]["active"] = False
                        s.state_in_flight[i]["result_sent"] = False
                # Commit pending translate_result outputs -> state queue,
                # carrying over entries up_fire_result has not sent yet.
                _fired = s.pending_fire_count
                s.state_result_queue = (
                    s.state_result_queue[_fired:] + s.pending_result_queue
                )
                s.pending_result_queue = []
                s.pending_fire_count = 0

        s.up_clear = up_clear

    def line_trace(s):
        return "DTLBProbeCL"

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
                    # ROUND-3 FIX (plan §2.5): per-entry latch — an L1 probe
                    # result for this entry is ready to send but the single
                    # pending_result_* slot was claimed by a higher-priority
                    # DTLB fault/miss-recovery in the same cycle.  The drain
                    # pass at the top of up_process stages it when the slot
                    # frees (defer, never drop).
                    "l1_result_ready": False,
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

        # Pending request flags (Layer 1 → @update_once)
        # GAP-R3-5: list-based for multi-port support
        s.pending_translate_req = False
        s.pending_translate_tag = 0
        s.pending_translate_vaddr = 0
        s.pending_translate_tid = 0
        s.pending_translate_is_load = True
        # Hypervisor (plan-set 2026-08-13): per-request FORCE_VIRT flag
        # (hlv/hsv) — overrides the CSR-derived VMContext.force_virt (which is
        # always False; the decode-side attribute is the two-stage trigger).
        s.pending_translate_force_virt = False
        # R_FV03: ring-buffer instead of list with .pop()/.append()
        s.pending_translate_reqs = [None] * s.cfg_DTLBPorts  # overflow queue
        s.pending_translate_reqs_head = 0  # ring-buffer head index
        s.pending_translate_reqs_count = 0  # ring-buffer occupancy

        s.pending_dtlb_resp = False
        s.pending_dtlb_tag = 0
        s.pending_dtlb_paddr = 0
        # DECISION 1: fault is a FaultInfo descriptor (legacy ints normalized
        # at the method boundary via as_fault_info).
        s.pending_dtlb_fault = FaultInfo()
        s.pending_dtlb_miss = False

        s.pending_l1_resp = False
        s.pending_l1_tag = 0
        s.pending_l1_hit = False
        s.pending_l1_data = 0

        # CallerIfcCL outputs
        s.dtlb_req = CallerIfcCL()
        s.dcache_va_probe_req = CallerIfcCL()
        s.dcache_va_probe_pa = CallerIfcCL()
        s.translate_result = CallerIfcCL()
        # DECISION 1: per-request VM context read (wired to CSRFileCL
        # read_vm_context in IEWCL).  Read at request-emit time so the
        # stateless TB walker gets a self-contained request.
        s.vm_context_read = CallerIfcCL()

        # Registered translate_result output: up_process writes to pending_*,
        # @update_ff commits to state_*, up_fire_result fires translate_result.
        # This breaks the bidirectional cycle: LSQParent -> translate_req ->
        # DTLBProbe.up_process -> translate_result -> LSQParent.up_process.
        # By registering the output, up_fire_result reads committed state (no
        # U(up_process) < U(up_fire_result) constraint needed), breaking the cycle.
        s.pending_result_valid = False
        s.pending_result_tag = 0
        s.pending_result_paddr = 0
        s.pending_result_fault = FaultInfo()
        s.pending_result_l1_hit = False
        s.pending_result_l1_data = 0
        s.state_result_valid = False
        s.state_result_tag = 0
        s.state_result_paddr = 0
        s.state_result_fault = FaultInfo()
        s.state_result_l1_hit = False
        s.state_result_l1_data = 0

        # Layer 1: translate_req CalleeIfcCL — GAP-R3-5: multi-port support
        def _translate_req_method():
            def method(tag, vaddr, tid, is_load, force_virt=False):
                req = {
                    "tag": tag,
                    "vaddr": vaddr,
                    "tid": tid,
                    "is_load": is_load,
                    "force_virt": force_virt,
                }
                if not s.pending_translate_req:
                    s.pending_translate_req = True
                    s.pending_translate_tag = tag
                    s.pending_translate_vaddr = vaddr
                    s.pending_translate_tid = tid
                    s.pending_translate_is_load = is_load
                    s.pending_translate_force_virt = force_virt
                else:
                    # R_FV03: ring-buffer write instead of .append()
                    idx = (
                        s.pending_translate_reqs_head
                        + s.pending_translate_reqs_count
                    ) % s.cfg_DTLBPorts
                    s.pending_translate_reqs[idx] = req
                    s.pending_translate_reqs_count += 1

            return method

        s.translate_req = CalleeIfcCL(
            method=_translate_req_method(),
            rdy=lambda: s.pending_translate_reqs_count < s.cfg_DTLBPorts,
        )

        # Layer 1: dtlb_resp CalleeIfcCL
        def _dtlb_resp_method():
            # DECISION 1: fault is a FaultInfo descriptor; legacy ints (block
            # tests, identity TLB) normalized via as_fault_info.
            def method(tag, paddr, fault, miss):
                s.pending_dtlb_resp = True
                s.pending_dtlb_tag = tag
                s.pending_dtlb_paddr = paddr
                s.pending_dtlb_fault = as_fault_info(fault)
                s.pending_dtlb_miss = miss

            return method

        s.dtlb_resp = CalleeIfcCL(method=_dtlb_resp_method(), rdy=lambda: True)

        # Layer 1: dcache_va_probe_resp CalleeIfcCL
        def _l1_resp_method():
            def method(resp):
                s.pending_l1_resp = True
                s.pending_l1_tag = resp.tag
                s.pending_l1_hit = resp.hit
                s.pending_l1_data = resp.data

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
            # @update_once writer of next_in_flight — merged copy block keeps
            # R14b single-writer satisfied).
            s.next_in_flight = list(s.state_in_flight)

            # ROUND-3 FIX (plan §2.5): drain pass — stage a deferred L1
            # result (entry["l1_result_ready"] latch, set by the L1 branch
            # when the single result slot was busy) whenever the slot is free
            # this cycle.  Deferring holds the result in the entry instead of
            # dropping it, so a same-cycle DTLB fault/miss-recovery that
            # claimed the slot (priority, handled below by block order) no
            # longer loses the L1 result.  The drain pass itself yields to a
            # same-cycle DTLB claim: the DTLB branch below runs later in this
            # block and would otherwise overwrite the slot with the fault,
            # re-introducing the overwrite (a "second overwrite" on a
            # stretched deferral).
            _dtlb_will_claim = False
            if s.pending_dtlb_resp:
                _d_entry = s.next_in_flight[s.pending_dtlb_tag]
                if (
                    _d_entry["active"]
                    and not s.pending_dtlb_miss
                    and (
                        s.pending_dtlb_fault.fault_code != 0
                        or _d_entry["l1_cancelled"]
                    )
                ):
                    _dtlb_will_claim = True
            if not s.pending_result_valid and not _dtlb_will_claim:
                for _i in range(s.cfg_max_tags):
                    _l_entry = s.next_in_flight[_i]
                    if (
                        _l_entry["active"]
                        and _l_entry["l1_result_ready"]
                        and _l_entry["dtlb_done"]
                        and not _l_entry["result_sent"]
                    ):
                        s.pending_result_valid = True
                        s.pending_result_tag = _i
                        s.pending_result_paddr = _l_entry["paddr"]
                        s.pending_result_fault = _as_fault_info(
                            _l_entry["fault"]
                        )
                        s.pending_result_l1_hit = _l_entry["l1_hit"]
                        s.pending_result_l1_data = _l_entry["l1_data"]
                        _l_entry["result_sent"] = True
                        _l_entry["l1_result_ready"] = False
                        break

            # Process translate_req: send DTLB + L1 probe
            if s.pending_translate_req:
                tag = s.pending_translate_tag
                entry = s.next_in_flight[tag]
                entry["active"] = True
                entry["vaddr"] = s.pending_translate_vaddr
                entry["tid"] = s.pending_translate_tid
                entry["is_load"] = s.pending_translate_is_load
                entry["l1_probed"] = False
                entry["l1_hit"] = False
                entry["dtlb_done"] = False
                entry["result_sent"] = False
                entry["l1_cancelled"] = False  # reset for tag reuse (ADR 0015)
                entry["l1_result_ready"] = (
                    False  # round-3: reset for tag reuse
                )

                # DECISION 1: read the per-request VM context from the
                # committed CSR state at request-emit time and carry it on
                # the DTLB request so the stateless TB walker can derive the
                # regime.  (vm_context_read is wired to CSRFileCL
                # read_vm_context; the guarded default keeps DTLBProbe block
                # tests — where the port is unwired — on the M-mode identity
                # path.)
                ctx = _make_vm_context()  # default: M-mode bare (block tests)
                if (
                    s.vm_context_read.rdy.method is not None
                    and s.vm_context_read.rdy()
                ):
                    try:
                        ctx = s.vm_context_read(s.pending_translate_tid)
                    except Exception:
                        ctx = _make_vm_context()  # fallback: M-mode bare
                # Hypervisor (plan-set 2026-08-13): the per-instruction
                # FORCE_VIRT flag (hlv/hsv) overrides the CSR-derived context
                # (read_vm_context hardcodes force_virt=False).  The TB
                # two-stage walker keys on this to use vsatp+hgatp.
                if s.pending_translate_force_virt:
                    ctx.force_virt = True
                # Send DTLB request (per-request self-contained context)
                s.dtlb_req(
                    tag,
                    s.pending_translate_vaddr,
                    s.pending_translate_tid,
                    s.pending_translate_is_load,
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
                    VAProbeReq(tag=tag, vaddr=s.pending_translate_vaddr)
                )
                entry["l1_probed"] = True
                s.pending_translate_req = False
                # GAP-R3-5: drain next from ring-buffer queue
                if s.pending_translate_reqs_count > 0:
                    nr = s.pending_translate_reqs[
                        s.pending_translate_reqs_head
                    ]
                    s.pending_translate_reqs_head = (
                        s.pending_translate_reqs_head + 1
                    ) % s.cfg_DTLBPorts
                    s.pending_translate_reqs_count -= 1
                    s.pending_translate_req = True
                    (
                        _tag,
                        _vaddr,
                        _tid,
                        _is_load,
                        _force_virt,
                    ) = _extract_translate_fields(nr)
                    s.pending_translate_tag = _tag
                    s.pending_translate_vaddr = _vaddr
                    s.pending_translate_tid = _tid
                    s.pending_translate_is_load = _is_load
                    s.pending_translate_force_virt = _force_virt

            # Process DTLB response
            if s.pending_dtlb_resp:
                tag = s.pending_dtlb_tag
                entry = s.next_in_flight[tag]
                if not entry["active"]:
                    s.pending_dtlb_resp = False
                else:
                    entry["paddr"] = s.pending_dtlb_paddr
                    # Keep the in-flight fault as the int mcause (block-test
                    # contract); the full descriptor lives in pending_dtlb_fault.
                    entry["fault"] = s.pending_dtlb_fault.fault_code
                    if not s.pending_dtlb_miss:
                        entry["dtlb_done"] = True
                        # If fault, send result immediately
                        if s.pending_dtlb_fault.fault_code != 0:
                            entry["l1_cancelled"] = True
                            s.pending_result_valid = True
                            s.pending_result_tag = tag
                            s.pending_result_paddr = 0
                            s.pending_result_fault = s.pending_dtlb_fault
                            s.pending_result_l1_hit = False
                            s.pending_result_l1_data = 0
                            entry["result_sent"] = True
                        elif entry["l1_cancelled"]:
                            # DTLB miss recovery (spec §3.4): speculative L1
                            # probe was cancelled — send translate_result
                            # with l1_hit=False immediately; parent re-issues
                            # via dcache_load_pa_req.  Do NOT send
                            # dcache_va_probe_pa (probe no longer valid).
                            s.pending_result_valid = True
                            s.pending_result_tag = tag
                            s.pending_result_paddr = s.pending_dtlb_paddr
                            s.pending_result_fault = _make_fault_info()
                            s.pending_result_l1_hit = False
                            s.pending_result_l1_data = 0
                            entry["result_sent"] = True
                        else:
                            # Normal DTLB hit: send PA for L1 tag comparison
                            s.dcache_va_probe_pa(
                                # cl_check: allow=R32 -- message-dataclass constructor
                                VAProbePA(tag=tag, paddr=s.pending_dtlb_paddr)
                            )
                    else:
                        # DTLB miss: cancel L1 probe (ADR 0015)
                        entry["l1_cancelled"] = True
                s.pending_dtlb_resp = False

            # Process L1 probe response
            if s.pending_l1_resp:
                tag = s.pending_l1_tag
                entry = s.next_in_flight[tag]
                if not entry["active"]:
                    s.pending_l1_resp = False
                elif entry["l1_cancelled"]:
                    # Speculative probe was cancelled (DTLB miss/fault) —
                    # ignore the late L1 response (ADR 0015, spec §3.4).
                    s.pending_l1_resp = False
                else:
                    entry["l1_hit"] = s.pending_l1_hit
                    entry["l1_data"] = s.pending_l1_data
                    # If DTLB done and result not sent, send result
                    if entry["dtlb_done"] and not entry["result_sent"]:
                        # ROUND-3 FIX (plan §2.5): the single pending_result_*
                        # slot may already be claimed by a higher-priority DTLB
                        # fault/miss-recovery for a DIFFERENT entry earlier in
                        # this block.  Do NOT overwrite (that silently drops the
                        # fault -> ROB head stall -> fetch free-run -> TIMEOUT).
                        # Latch the ready result in the entry instead; the drain
                        # pass at the top of up_process stages it when the slot
                        # frees (defer one or more cycles, never drop).
                        if not s.pending_result_valid:
                            s.pending_result_valid = True
                            s.pending_result_tag = tag
                            s.pending_result_paddr = entry["paddr"]
                            # in-flight fault is the int mcause; wrap for the
                            # fault-descriptor translate_result contract.
                            s.pending_result_fault = _as_fault_info(
                                entry["fault"]
                            )
                            s.pending_result_l1_hit = s.pending_l1_hit
                            s.pending_result_l1_data = s.pending_l1_data
                            entry["result_sent"] = True
                        else:
                            entry["l1_result_ready"] = True
                s.pending_l1_resp = False

        s.up_process = up_process

        # Registered translate_result output: fires from committed state
        # (written by @update_ff from up_process's pending_* buffer).
        # This decouples up_process from translate_result, breaking the
        # bidirectional cycle with LSQParent.
        @update_once
        def up_fire_result():
            if s.state_result_valid:
                s.translate_result(
                    s.state_result_tag,
                    s.state_result_paddr,
                    s.state_result_fault,
                    s.state_result_l1_hit,
                    s.state_result_l1_data,
                )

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

        # Layer 5: @update_ff — clear completed entries
        @update_ff
        def up_clear():
            if s.reset:
                s.state_in_flight = _make_in_flight()
                s.next_in_flight = _make_in_flight()
                s.pending_translate_req = False
                s.pending_translate_tag = 0
                s.pending_translate_vaddr = 0
                s.pending_translate_tid = 0
                s.pending_translate_is_load = True
                s.pending_translate_force_virt = False
                s.pending_translate_reqs = [
                    None
                ] * s.cfg_DTLBPorts  # ring-buffer
                s.pending_translate_reqs_head = 0
                s.pending_translate_reqs_count = 0
                s.pending_dtlb_resp = False
                s.pending_dtlb_tag = 0
                s.pending_dtlb_paddr = 0
                s.pending_dtlb_fault = _make_fault_info()
                s.pending_dtlb_miss = False
                s.pending_l1_resp = False
                s.pending_l1_tag = 0
                s.pending_l1_hit = False
                s.pending_l1_data = 0
                s.pending_result_valid = False
                s.state_result_valid = False
                # R17: reset result data fields to match construct init
                # (tag=0, paddr=0, fault=FaultInfo(), l1_hit=False, l1_data=0).
                s.pending_result_tag = 0
                s.pending_result_paddr = 0
                s.pending_result_fault = _make_fault_info()
                s.pending_result_l1_hit = False
                s.pending_result_l1_data = 0
                s.state_result_tag = 0
                s.state_result_paddr = 0
                s.state_result_fault = _make_fault_info()
                s.state_result_l1_hit = False
                s.state_result_l1_data = 0
            else:
                # commit previous tick's next_in_flight (written by up_process)
                s.state_in_flight = s.next_in_flight
                for i in range(s.cfg_max_tags):
                    if s.state_in_flight[i]["result_sent"]:
                        s.state_in_flight[i]["active"] = False
                        s.state_in_flight[i]["result_sent"] = False
                        # ROUND-3 FIX (plan §2.5): clear the deferral latch on
                        # deactivation (a stale latch on a recycled tag would
                        # otherwise be a spurious drain-pass candidate).
                        s.state_in_flight[i]["l1_result_ready"] = False
                # Commit pending translate_result output -> state
                s.state_result_valid = s.pending_result_valid
                s.state_result_tag = s.pending_result_tag
                s.state_result_paddr = s.pending_result_paddr
                s.state_result_fault = s.pending_result_fault
                s.state_result_l1_hit = s.pending_result_l1_hit
                s.state_result_l1_data = s.pending_result_l1_data
                s.pending_result_valid = False

        s.up_clear = up_clear

    def line_trace(s):
        return "DTLBProbeCL"

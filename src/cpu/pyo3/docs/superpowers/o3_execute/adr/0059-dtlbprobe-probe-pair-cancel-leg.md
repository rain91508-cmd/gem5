# ADR 0059: DTLBProbe probe-pair completion via an explicit cancel leg

> **Status:** Accepted (ruled 2026-11-11, plan-set 2026-11-11 P1, ruling Q2-B;
> grill gate passed — this ADR records the ruled decision).
> **Date:** 2026-11-11
> **Scope:** LSQ v1 / the current implementation. **This cancel-leg design is
> scoped to LSQ v1 / the current implementation; LSQ v2 may redesign it.**
> **Resolves:** the conflict between `DTLBProbeCL_SubBlock_Spec.md` §3.3/§3.4
> and `L1DCache_Block_Spec.md` §3.3(6) (2026-11-01 amendment) on how a
> cancelled speculative L1 probe completes its probe pair.
> **Related:** [ADR 0015 (VIPT speculative L1 load)](0015-vipt-speculative-l1-load.md),
> [ADR 0044 (dcache request census)](0044-adopt-lsqv2-31-dcache-request-census.md),
> commit `24f5e28378`, `pymtl3/o3/dtlb_probe_cl.py`, `pymtl3/o3/l1dcache_cl.py`,
> `pymtl3/o3/interfaces/lsq_dcache_ifc.py`.

## Status: Accepted (grill-ruled 2026-11-11)

Accepted (ruled 2026-11-11, plan-set 2026-11-11 P1, ruling Q2-B; grill gate
passed — this ADR records the ruled decision).

## Context

The two-phase VIPT probe (L1D §3.3) parks a probe-track entry on `VAProbeReq`
(Phase A) until the tag-matched `VAProbePA` (Phase B) completes the pair
(req+PA matched by tag, both clear together — L1D §2.4, I10). Two authorities
disagreed on what completes the pair when the probe is **cancelled** (the DTLB
translation faults, or a DTLB miss is recovered by the page walk and the
speculative probe is dead):

- **DTLBProbe spec §3.3/§3.4:** a cancelled probe gets **NO PA ever**; its
  completion is the synthetic `hit=False` **abort** response — consumed in
  order and discarded (no `translate_result` is emitted for it). The unit test
  `TestVIPTCancellation::test_dtlb_miss_recovery_does_not_send_va_probe_pa`
  pins this: **0 `dcache_va_probe_pa` calls after miss recovery**.
- **L1D spec §3.3(6) (amended 2026-11-01):** "every accepted `VAProbeReq` is
  completed by exactly one `VAProbePA`, **even on fault/cancel**" — the
  producer must send the PA leg to complete the pair even for a cancelled
  probe, and the late response is ignored on the producer's cancel path.

Commit `24f5e28378` implemented L1D §3.3(6) (PA-on-cancel in the fault arm and
miss-recovery arm of `up_process`). That fixed the wedge the amendment targeted
(a parked track entry never completed → `rv64ui-p-ma_data` hang under
`PYO3_TB=cachehier`) but violated DTLBProbe §3.3/§3.4 and the unit test: a
cancelled probe received a real PA, ran a real tag comparison, and produced a
real response that had to be discarded.

## Decision

**B — explicit cancel/kill leg (this ADR).** A cancelled probe is completed by
a **new non-PA leg**, never by a PA:

1. **`dcache_va_probe_cancel(tag)`** (`VAProbeCancel(tag)`) — DTLBProbe → L1D,
   sent from the **fault arm** and the **miss-recovery arm** of `up_process`
   where `24f5e28378` sent the completing PA. The live arm (translation
   complete) is unchanged: it still sends `dcache_va_probe_pa`.
2. **L1D handles the cancel:** frees the parked `pending_probe` track entry
   for that tag and **synthesizes the `hit=False` abort response**
   (`VAProbeResp(tag, hit=False, data=0)`) through the response FIFO — the
   §3.3 abort semantics: in-order per probe, **exactly one response per
   accepted probe**. The existing producer-side `l1_cancelled` late-response
   drop path is unchanged and consumes/discards the abort.
3. **Completion invariant restored:** every accepted `VAProbeReq` completes
   **exactly once** — via `VAProbePA` when the translation lands and the probe
   is live, via `dcache_va_probe_cancel` when the probe is cancelled. The
   `24f5e28378` wedge stays fixed: the cancel leg is what completes the pair
   now.
4. DTLBProbe §3.4 step 4's synthetic `translate_result(l1_hit=False)` recovery
   path (parent re-issues via `dcache_pa_req`) is **unchanged**.

### Scoping

**This cancel-leg design is scoped to LSQ v1 / the current implementation;
LSQ v2 may redesign it** (e.g. a kill/credit scheme on the probe channel, or
producer-side suppression of the probe for known-dead translations).

## Alternatives considered (rejected)

- **A — keep PA-on-cancel and flip the DTLBProbe spec** (make "a cancelled
  probe is completed by a PA" normative): rejected. It bakes a real tag
  comparison into a control completion (the response must then be discarded),
  contradicts the cancelled-probe "NO PA ever arrives" semantics that the
  §3.3 exception and the miss-recovery unit test are built on, and would
  require flipping a test assertion (`test_dtlb_miss_recovery_does_not_send_
  va_probe_pa`) that the ruling pins as UNCHANGED.
- **C — sentinel on the PA leg** (a reserved paddr/memory_type marking the PA
  as a kill): rejected. It conflates data and control on one leg (sentinel
  values alias legal NC/IO encodings — `MemoryType` is fully populated), needs
  spec text for an out-of-band sentinel, and every PA consumer must grow a
  sentinel check; the explicit leg is self-describing.

## Consequences

1. `lsq_dcache_ifc.py`: new `VAProbeCancel(tag)` dataclass beside
   `VAProbeReq`/`VAProbePA`.
2. New caller leg `dcache_va_probe_cancel` on DTLBProbe, aliased through
   LSQParent / IEW / O3Core to the new L1D callee `lsq_dcache_va_probe_cancel`
   (plumbing only; the two mechanism sites are `dtlb_probe_cl.py` and
   `l1dcache_cl.py`).
3. Port census delta: the ADR 0044 dcache-request census gains the
   `dcache_va_probe_cancel` row (see
   [ADR 0044](0044-adopt-lsqv2-31-dcache-request-census.md) for the census); the W0 frozen-port table gains the row at merge time
   (W0 is a spec-text test and is unaffected until the canonical §3.1 is
   edited).
4. Spec deltas: `DTLBProbeCL_SubBlock_Spec` §1.4/§3.2/§3.4 and
   `L1DCache_Block_Spec` §1.2a/§3.3(6)/§6.1 are reconciled to the invariant
   (see `DTLBProbeCL_SubBlock_Spec.md` §1.4/§3.2/§3.4 and
   `L1DCache_Block_Spec.md` §1.2a/§3.3(6)/§6.1).
5. Tests: the miss-recovery no-PA test passes UNCHANGED (0 PA calls — now via
   the cancel); new tests cover cancel-on-miss-recovery, cancel-on-fault, the
   L1D track release + synthesized abort, and the late-real-response drop.

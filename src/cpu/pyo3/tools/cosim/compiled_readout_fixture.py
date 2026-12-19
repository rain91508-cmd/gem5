#!/usr/bin/env python3
"""compiled_readout_fixture.py - scripted-ingest fixture for
the compiled cosim readout's batch publication protocol
(F3 of the compiled-cosim-v fix, 2026-12-17;
compiled_cosimv_diagnosis.md).

The -v- preamble's first demand-page fault produced the
first retire pattern the publication protocol could lose:
a fault batch whose ROB-drop (ENTRY) join lags across an
update drain with zero retirements, the drop itself
carrying the trap-flush squash flavor. The pre-fix readout
lost the record twice over - ingest assigned the pending
batch on every update drain, so the empty trap-redirect
drain silently replaced it with [], and _try_complete's
dropped-set equality would have rejected the survivor
anyway, because the trap-flush drop marks the committing
head entry squashed_only=1. D11's absorption check caught
the loss in CI (cosim-compiled-v 0/172 at commit 1053);
this fixture pins the protocol itself, in both directions,
without an engine:

  A  the diagnosed conjunction: fault RETIRE + TRAPWRITE,
     an empty ff drain, THE empty update drain, then the
     squash-flavored ENTRY - the trap record must publish,
     intact, and count as committed, never as squashed.
  B  facet 2 alone: a member whose ENTRY is squash-
     flavored completes (the pre-fix equality raised).
  C  ordinary accounting unchanged: a genuinely squashed
     non-member in range is counted squashed; the member
     publishes.
  D  soundness kept: a non-squashed drop in range that is
     NOT a batch member still raises - the subset reading
     is not a free pass.
  E  soundness kept: a non-empty batch arriving while one
     is still pending still raises (the collision guard).
  F  the finish reconciliation trips: a batch left pending
     at finish raises, and a batch discarded behind the
     accounting's back (the pre-fix loss, simulated) breaks
     the published/ingested balance and raises, naming the
     counts.
  G  facet 2 generalized: a two-member batch whose second
     member's ENTRY is squash-flavored completes whole.
  H  S1 (fp_dirty_diagnosis.md): the completion snapshot
     travels with its window. Batch B completes with
     snapshot S_B and is published; batch B+1 then completes
     - during what is, in the driver, the processing tick
     for B's window - with the same CSRs at different
     values. The oracle field the driver reads must still
     answer S_B until B+1's own window is published, then
     follow S_B+1. (Pre-S1 the latest-wins slot answered
     S_B+1 for B's records: the demand-page trap batch
     completing in the gap settled the FP record against
     the post-trap mstatus.)

Payloads are built to the aux module's own layouts
(tools/codon_cl/aux/cosim_aux.py): RETIRE 34 words, ENTRY
18 (squashed_only at index 17), TRAPWRITE 16. Exit 0 and
prints COMPILED READOUT FIXTURE GREEN on success; failures
print FIXTURE FAIL lines and exit 1.
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import cosim  # noqa: E402

# cosim defers its pymtl3 path setup to _import_pymtl3();
# the readout factory needs the same inserts up front.
for _p in (cosim.PYMTL3_DIR,
           os.path.join(cosim.PYMTL3_DIR, "pyisa"),
           os.path.join(cosim.PYMTL3_DIR, "pyisa", "out")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cosim_compiled  # noqa: E402
from o3_testbench.cosim_cl_readout import (  # noqa: E402
    CosimReadoutInvariant,
)

K_RETIRE = cosim_compiled.K_RETIRE
K_ENTRY = cosim_compiled.K_ENTRY
K_TRAPWRITE = cosim_compiled.K_TRAPWRITE

_FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print(f"FIXTURE PASS {name}")
    else:
        print(f"FIXTURE FAIL {name} {detail}")
        _FAILURES.append(name)


class _StubHost:
    """The readout touches host.facade (stored, unused on
    these paths), host.cycle (event stamps) and
    host.committed_csr_dict (the completion snapshot)."""

    def __init__(self):
        self.facade = None
        self.cycle = 0

    def committed_csr_dict(self, readout):
        return {}


def _readout():
    cls = cosim_compiled._make_readout_class()
    return cls(_StubHost(), tid=0)


class _ScriptedHost(_StubHost):
    """Serves one scripted committed-CSR dict per batch
    completion, in order - the stub form of the backdoor
    census the real host reads at each completion edge."""

    def __init__(self, dicts):
        super().__init__()
        self._dicts = list(dicts)

    def committed_csr_dict(self, readout):
        return self._dicts.pop(0)


def _readout_with(dicts):
    cls = cosim_compiled._make_readout_class()
    return cls(_ScriptedHost(dicts), tid=0)


def _retire(sn, pc=0x80000000, fault_code=None, trap=False):
    p = [0] * 34
    p[0] = sn
    p[2] = 3
    p[3] = pc
    p[4] = 4
    if fault_code is not None:
        p[2] = 0
        p[16] = 1
        p[17] = fault_code
        p[18] = pc
    if trap:
        p[28] = 1
        p[29] = 1
        p[30] = 0x8000000000001800
    return p


def _entry(sn, squashed_only):
    p = [0] * 18
    p[0] = sn
    p[1] = 0x00000013
    p[17] = 1 if squashed_only else 0
    return p


def _trapwrite():
    p = [0] * 16
    p[1] = 0x5
    p[2] = 0x2A00
    p[4] = 12
    return p


def _drain(*recs):
    words = [len(recs)]
    for kind, payload in recs:
        words += [kind, len(payload)] + list(payload)
    return words


EMPTY = [0]


def scenario_a():
    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(4136, pc=0x2A00,
                                        fault_code=12,
                                        trap=True)),
                     (K_TRAPWRITE, _trapwrite())), "update")
    ro.ingest(EMPTY, "ff")
    ro.ingest(EMPTY, "update")  # the trap-redirect drain
    ro.ingest(_drain((K_ENTRY, _entry(4136, True))), "ff")
    window = ro.capture_retire_window()
    snap = window.get(4136)
    check("A publishes the trap record", snap is not None,
          f"window={sorted(window)}")
    if snap is not None:
        check("A record carries the fault",
              snap.fault_valid and snap.fault_code == 12
              and snap.pc == 0x2A00 and snap.trap_updates,
              f"fault={snap.fault_valid}/{snap.fault_code} "
              f"pc={snap.pc:#x}")
    a = ro.accounting
    check("A accounting: committed, not squashed",
          a["retire_records"] == 1
          and a["published_records"] == 1
          and a["squashed_entries"] == 0
          and a["trap_events"] == 1,
          f"{a}")
    try:
        ro.reconcile_finish()
        check("A finish reconciliation holds", True)
    except CosimReadoutInvariant as e:
        check("A finish reconciliation holds", False, str(e))


def scenario_b():
    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(30))), "update")
    try:
        ro.ingest(_drain((K_ENTRY, _entry(30, True))), "ff")
        raised = None
    except CosimReadoutInvariant as e:
        raised = e
    check("B squash-flavored member completes", raised is None,
          f"raised: {raised}")
    window = ro.capture_retire_window()
    check("B window holds the member", 30 in window,
          f"window={sorted(window)}")
    check("B member not counted squashed",
          ro.accounting["squashed_entries"] == 0,
          f"{ro.accounting}")


def scenario_c():
    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(41))), "update")
    ro.ingest(_drain((K_ENTRY, _entry(40, True)),
                     (K_ENTRY, _entry(41, False))), "ff")
    window = ro.capture_retire_window()
    check("C window holds only the member",
          sorted(window) == [41], f"window={sorted(window)}")
    check("C genuine squash still counted",
          ro.accounting["squashed_entries"] == 1,
          f"{ro.accounting}")


def scenario_d():
    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(70))), "update")
    try:
        ro.ingest(_drain((K_ENTRY, _entry(69, False)),
                         (K_ENTRY, _entry(70, True))), "ff")
        raised = None
    except CosimReadoutInvariant as e:
        raised = e
    check("D non-member non-squash drop still raises",
          raised is not None, "no invariant raised")


def scenario_e():
    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(50))), "update")
    try:
        ro.ingest(_drain((K_RETIRE, _retire(51))), "update")
        raised = None
    except CosimReadoutInvariant as e:
        raised = e
    check("E batch collision still raises", raised is not None,
          "no invariant raised")


def scenario_f():
    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(60))), "update")
    try:
        ro.reconcile_finish()
        raised = None
    except CosimReadoutInvariant as e:
        raised = e
    check("F pending batch at finish raises",
          raised is not None, "no invariant raised")

    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(61))), "update")
    ro._h1_pending = []  # the pre-fix silent discard, simulated
    ro.ingest(_drain((K_ENTRY, _entry(61, True))), "ff")
    try:
        ro.reconcile_finish()
        raised = None
    except CosimReadoutInvariant as e:
        raised = e
    check("F discarded batch breaks the balance loudly",
          raised is not None and "ingested 1" in str(raised)
          and "published 0" in str(raised),
          f"raised: {raised}")


def scenario_g():
    ro = _readout()
    ro.ingest(_drain((K_RETIRE, _retire(80)),
                     (K_RETIRE, _retire(81, pc=0x2A00,
                                        fault_code=12,
                                        trap=True))), "update")
    try:
        ro.ingest(_drain((K_ENTRY, _entry(80, False)),
                         (K_ENTRY, _entry(81, True))), "ff")
        raised = None
    except CosimReadoutInvariant as e:
        raised = e
    check("G two-member batch completes whole",
          raised is None, f"raised: {raised}")
    window = ro.capture_retire_window()
    check("G window holds both members",
          sorted(window) == [80, 81],
          f"window={sorted(window)}")
    check("G neither member counted squashed",
          ro.accounting["squashed_entries"] == 0,
          f"{ro.accounting}")


def scenario_h():
    a = {0x300: 0x8000000A00006020, 0x303: 0x2}
    b = {0x300: 0x8000000A00006000, 0x303: 0x0}
    ro = _readout_with([a, b])
    ro.ingest(_drain((K_RETIRE, _retire(100))), "update")
    ro.ingest(_drain((K_ENTRY, _entry(100, False))), "ff")
    window = ro.capture_retire_window()
    check("H first window publishes", sorted(window) == [100],
          f"window={sorted(window)}")
    check("H oracle answers the published window's snapshot",
          ro._csr_snapshot.get(0x300) == a[0x300]
          and ro._csr_snapshot.get(0x303) == a[0x303],
          f"snapshot={ro._csr_snapshot}")
    ro.ingest(_drain((K_RETIRE, _retire(101))), "update")
    ro.ingest(_drain((K_ENTRY, _entry(101, False))), "ff")
    check("H younger completion cannot move the oracle",
          ro._csr_snapshot.get(0x300) == a[0x300]
          and ro._csr_snapshot.get(0x303) == a[0x303],
          f"snapshot={ro._csr_snapshot}")
    window = ro.capture_retire_window()
    check("H second window publishes", sorted(window) == [101],
          f"window={sorted(window)}")
    check("H oracle follows the newly published window",
          ro._csr_snapshot.get(0x300) == b[0x300]
          and ro._csr_snapshot.get(0x303) == b[0x303],
          f"snapshot={ro._csr_snapshot}")


def main():
    for fn in (scenario_a, scenario_b, scenario_c, scenario_d,
               scenario_e, scenario_f, scenario_g, scenario_h):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - report, don't die
            check(fn.__name__, False,
                  f"unexpected {type(e).__name__}: {e}")
    if _FAILURES:
        print(f"COMPILED READOUT FIXTURE: {len(_FAILURES)} "
              f"FAILURES")
        return 1
    print("COMPILED READOUT FIXTURE GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())

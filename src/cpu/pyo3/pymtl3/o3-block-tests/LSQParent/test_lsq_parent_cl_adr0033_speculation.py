"""ADR 0033 §12 Speculation: LSQ producer-side tests (RED → GREEN).

Verifies that LSQParentCL exposes `fu_early_complete` and `fu_nack`
CallerIfcCLs and that they are callable with (cluster_id, iq_local_id).

ADR 0033 §12 Speculative Wakeup (LSQ side):
  - LSQ fires `fu_early_complete` for LDA at L1 hit (when load data returns).
  - LSQ fires `fu_nack` for LDA at L1 miss (load needs re-issue after refill).
  - Both fire at the cycle when hit/miss is resolved, BEFORE fu_real_complete
    (which fires at LDA completion with the actual load data).

The early-ack allows consumers to speculatively issue 1 cycle before the
load data is actually written back. The NACK undoes the speculative wakeup
if the load misses (consumer must re-issue after refill).

pymtl3 //= is 1-to-1, so IQ exposes a SECOND `fu_early_complete_from_lsq`
CalleeIfcCL for LSQ (mirrors `fu_real_complete` + `fu_real_complete_from_lsq`
pattern). `fu_nack` is only fired by LSQ, so IQ exposes a single port.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent


# ---------------------------------------------------------------------------
# ADR 0033 §12: fu_early_complete + fu_nack CallerIfcCL interface
# ---------------------------------------------------------------------------


class TestSpeculationInterface:
    """Verify LSQParentCL exposes fu_early_complete and fu_nack CallerIfcCLs.

    Signature: fu_early_complete(cluster_id, iq_local_id) -> None
    Signature: fu_nack(cluster_id, iq_local_id) -> None
    Type: None (positional int args, not a bundle).

    LSQParent uses C8 alias pattern (s.fu_X = s.lq_core.fu_X) so the
    parent and sub-block share the same CallerIfcCL object.
    """

    def test_fu_early_complete_port_exists(self):
        """LSQParentCL must have fu_early_complete CallerIfcCL."""
        dut = make_lsq_parent()
        assert hasattr(dut, "fu_early_complete"), (
            "LSQParentCL must expose fu_early_complete CallerIfcCL "
            "(ADR 0033 §12 Speculative Wakeup producer-side for LDA)"
        )

    def test_fu_nack_port_exists(self):
        """LSQParentCL must have fu_nack CallerIfcCL."""
        dut = make_lsq_parent()
        assert hasattr(dut, "fu_nack"), (
            "LSQParentCL must expose fu_nack CallerIfcCL "
            "(ADR 0033 §12 Speculative Wakeup producer-side for L1 miss)"
        )

    def test_fu_early_complete_is_callable(self):
        """fu_early_complete must be callable with (cluster_id, iq_local_id)."""
        dut = make_lsq_parent()
        calls = []
        dut.fu_early_complete.method = lambda *args: calls.append(args)
        dut.fu_early_complete(4, 7)  # Mem cluster, local_id=7
        assert len(calls) == 1, "fu_early_complete(4, 7) must fire exactly once"
        assert calls[0] == (4, 7), (
            f"fu_early_complete must receive (4, 7); got {calls[0]}"
        )

    def test_fu_nack_is_callable(self):
        """fu_nack must be callable with (cluster_id, iq_local_id)."""
        dut = make_lsq_parent()
        calls = []
        dut.fu_nack.method = lambda *args: calls.append(args)
        dut.fu_nack(4, 7)
        assert len(calls) == 1, "fu_nack(4, 7) must fire exactly once"
        assert calls[0] == (4, 7), (
            f"fu_nack must receive (4, 7); got {calls[0]}"
        )

    def test_fu_early_complete_alias_shares_lq_core_object(self):
        """C8 alias: s.fu_early_complete IS s.lq_core.fu_early_complete."""
        dut = make_lsq_parent()
        assert dut.fu_early_complete is dut.lq_core.fu_early_complete, (
            "LSQParent.fu_early_complete must alias lq_core.fu_early_complete "
            "(C8 pattern — same CallerIfcCL object, mirrors fu_real_complete)"
        )

    def test_fu_nack_alias_shares_lq_core_object(self):
        """C8 alias: s.fu_nack IS s.lq_core.fu_nack."""
        dut = make_lsq_parent()
        assert dut.fu_nack is dut.lq_core.fu_nack, (
            "LSQParent.fu_nack must alias lq_core.fu_nack (C8 pattern)"
        )

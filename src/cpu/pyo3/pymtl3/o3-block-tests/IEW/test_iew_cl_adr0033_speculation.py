"""ADR 0033 §12 Speculation: IEWCL rewiring tests (RED → GREEN).

Verifies that IEWCL has been rewired to connect FUPool/LSQ fu_early_complete
and LSQ fu_nack CallerIfcCLs to the IQ's CalleeIfcCL ports.

ADR 0033 §12 Speculative Wakeup (producer-side rewiring):
  - FUPool.fu_early_complete  → IQ.fu_early_complete          (non-LDA uops)
  - LSQ.fu_early_complete      → IQ.fu_early_complete_from_lsq (LDA uops)
  - LSQ.fu_nack                → IQ.fu_nack                     (L1 miss)

pymtl3 //= is 1-to-1, so IQ exposes TWO fu_early_complete CalleeIfcCLs
(fu_early_complete + fu_early_complete_from_lsq) — mirrors the existing
fu_real_complete + fu_real_complete_from_lsq pattern. fu_nack is LSQ-only,
so IQ exposes a single port.

Wiring verification approach:
  pymtl3 //= sets CallerIfcCL.method = CalleeIfcCL.method at elaboration
  time. If //= did NOT happen, CallerIfcCL.method is None and calling it
  raises TypeError. So we verify //= by calling the Caller and checking
  it doesn't raise (//= is wired) vs raises (//= is missing).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_iew


# ---------------------------------------------------------------------------
# ADR 0033 §12: fu_early_complete + fu_nack wiring (FUPool/LSQ → IQ)
# ---------------------------------------------------------------------------


class TestSpeculationWiringADR0033:
    """Verify fu_early_complete and fu_nack are wired from FUPool/LSQ to IQ.

    Legacy path had no speculation wiring (no fu_early_complete/fu_nack
    ports existed). ADR 0033 §12 adds producer-side speculation support.
    """

    def test_iq_has_fu_early_complete_from_lsq_port(self):
        """IQ parent must expose fu_early_complete_from_lsq CalleeIfcCL.

        pymtl3 //= is 1-to-1, so IQ needs a SECOND CalleeIfcCL for LSQ
        (mirrors fu_real_complete_from_lsq pattern). FUPool wires to
        fu_early_complete, LSQ wires to fu_early_complete_from_lsq.
        """
        dut = make_iew()
        assert hasattr(dut.iq, "fu_early_complete_from_lsq"), (
            "IQ parent must expose fu_early_complete_from_lsq CalleeIfcCL "
            "for LSQ.fu_early_complete //= connection (pymtl3 //= is 1-to-1, "
            "mirrors fu_real_complete_from_lsq pattern)"
        )

    def test_fu_pool_fu_early_complete_wired_to_iq(self):
        """FUPool.fu_early_complete must be //= wired to IQ.fu_early_complete.

        After //=, calling FUPool.fu_early_complete dispatches to
        IQ.fu_early_complete.method → routes to producing cluster's
        fu_early_complete. If //= is missing, Caller.method is None and
        the call raises TypeError.
        """
        dut = make_iew()
        try:
            # cluster 0 (Int), local_id 5. Entry not set up so nothing
            # observable happens, but //= wiring must not raise.
            dut.fu_pool.fu_early_complete(0, 5)
        except TypeError as e:
            raise AssertionError(
                f"FUPool.fu_early_complete is not //= wired to "
                f"IQ.fu_early_complete (Caller.method is None): {e}"
            )
        except Exception as e:
            # Any other exception means //= is wired but the IQ's method
            # raised. Acceptable for now — //= is verified.
            pass

    def test_lsq_fu_early_complete_wired_to_iq_from_lsq(self):
        """LSQ.fu_early_complete must be //= wired to IQ.fu_early_complete_from_lsq.

        After //=, calling LSQ.fu_early_complete dispatches to
        IQ.fu_early_complete_from_lsq.method → routes to producing
        cluster's fu_early_complete. If //= is missing, raises TypeError.
        """
        dut = make_iew()
        try:
            dut.lsq.fu_early_complete(4, 7)  # Mem cluster, local_id 7
        except TypeError as e:
            raise AssertionError(
                f"LSQ.fu_early_complete is not //= wired to "
                f"IQ.fu_early_complete_from_lsq (Caller.method is None): {e}"
            )
        except Exception as e:
            pass

    def test_lsq_fu_nack_wired_to_iq(self):
        """LSQ.fu_nack must be //= wired to IQ.fu_nack.

        After //=, calling LSQ.fu_nack dispatches to IQ.fu_nack.method →
        routes to producing cluster's fu_nack. If //= is missing,
        raises TypeError.
        """
        dut = make_iew()
        try:
            dut.lsq.fu_nack(4, 9)  # Mem cluster, local_id 9
        except TypeError as e:
            raise AssertionError(
                f"LSQ.fu_nack is not //= wired to IQ.fu_nack "
                f"(Caller.method is None): {e}"
            )
        except Exception as e:
            pass

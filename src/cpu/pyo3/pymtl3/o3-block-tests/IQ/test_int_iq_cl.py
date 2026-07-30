"""IntIQCL component tests — non-legacy subset (ADR 0033).

Legacy tests (dependGraph, wb_wake_destreg, eager squash, single-request
iq_dispatch, deallocate-at-issue) have been REMOVED per ADR 0033 §15.
The full ADR 0033 behavior is covered in test_int_iq_cl_adr0033.py.

This file retains only tests that:
- Do NOT reference removed interfaces
- Test behavior that is unchanged by ADR 0033 (reset state)

ADR 0034: state_squash_boundary and state_squash_max_seqnum have been
REMOVED from cluster IQs. Squash detection is now via SRE dynamic check
using the SRE shadow distributed by the IQ parent. SRE-related tests
are in test_int_iq_cl_adr0033.py.
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_int_iq


class TestReset:
    def test_after_reset_no_entries(self):
        dut = make_int_iq()
        for i in range(dut.cfg_iq_size):
            assert dut.state_entries[i]["valid"] is False

"""C-04 — the commit-update port is `rdy`-checked and single-thread scoped.

The review found BAC calling `update_req` without checking `rdy`, saved only by
an invariant ("at most one update per tick, drained per tick") that neither
side stated.  The consumer is depth-1 per tid and `_update_rdy` is an any-tid
reduction; the validated scope is `MaxThreads = 1`.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from test_bac_v2_cl import (  # noqa: E402
    FTP_RUNNING,
    cycle,
    make_bac_v2,
    make_stubs,
    make_tick_req,
)


def test_a_backpressured_commit_update_raises():
    bpu, ftq = make_stubs()
    dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
    dut.set_status(0, FTP_RUNNING)
    dut.update_req.rdy.method = lambda: False

    with pytest.raises(AssertionError, match="update_req"):
        cycle(dut, make_tick_req(bc_commit_bb_idx=[5]))

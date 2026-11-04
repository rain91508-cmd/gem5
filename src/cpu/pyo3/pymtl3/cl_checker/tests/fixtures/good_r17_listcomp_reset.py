"""R17 good case: identical ListComp initializer and reset assignment.

The ITLB declares `[_ITLBEntry() for _ in range(cfg_itlb_size)]` in construct
and resets it with the same comprehension.  Two structurally identical
expressions are the same value, so R17 must not report a value mismatch.

The comprehension itself is still reported by R_FV12 (construct initializer
must be a constant expression) and R_FV04 (no comprehensions in update
blocks) — exactly the ITLB findings the const_func factories remove in P2.
This fixture pins only R17's comparison, so those two stay expected.
"""

from pymtl3 import *


class R17ListCompReset(Component):
    def construct(s, cfg_entries=4):
        s._state_entries = [0 for _ in range(cfg_entries)]

        @update_ff
        def up_commit():
            if s.reset:
                s._state_entries = [0 for _ in range(cfg_entries)]
            else:
                s._state_entries[0] = 1

        s.up_commit = up_commit

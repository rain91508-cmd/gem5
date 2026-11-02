"""R_FV08 good case: a `# cl_check: const_func` factory is pure by contract.

`_make_entries` is declared a constant factory (the marker sits on the line
above its `def`, same contract R_FV12 verifies: no s.* writes, no interface
calls, returns a value).  Calling it from `@update_ff` is therefore pure, even
though the factory body builds a comprehension.  This is the ICacheV2 shape
(`_make_tag_array()` etc. reset-assigned in `up_commit`).
"""

from pymtl3 import *


class FV08ConstFunc(Component):
    def construct(s, cfg_entries=4):
        # cl_check: const_func
        def _make_entries():
            return [i + 1 for i in range(cfg_entries)]

        s._state_entries = _make_entries()
        s._state_hits = [0] * cfg_entries

        @update_ff
        def up_ff():
            if s.reset:
                s._state_entries = _make_entries()
                s._state_hits = [0] * cfg_entries
            else:
                s._state_hits[0] = s._state_hits[0] + 1

        s.up_ff = up_ff

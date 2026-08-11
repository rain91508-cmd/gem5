"""Item 7 (cfg registration recursion) regression: a cfg_ variable assigned
inside an if/else body must register as a cfg_ variable.

`s.cfg_per_thread` is assigned in both branches of `if cfg_max_threads > 0`.
_extract_statement must recurse into the if/else bodies so the var lands in
comp.variables with prefix 'cfg' — otherwise R_FV02 flags
`range(s.cfg_per_thread)` as a non-constant bound (lq_core_cl.py
cfg_lq_per_thread / sq_store_cl.py cfg_sq_per_thread false positives).
"""

from pymtl3 import *


class CfgRecursion(Component):
    def construct(s, cfg_max_threads=2, cfg_size=8):
        if cfg_max_threads > 0:
            s.cfg_per_thread = cfg_size // cfg_max_threads
        else:
            s.cfg_per_thread = cfg_size
        s._state_val = 0

        @update_ff
        def up_ff():
            if s.reset:
                s._state_val = 0
            else:
                for i in range(s.cfg_per_thread):
                    s._state_val = i

        s.up_ff = up_ff

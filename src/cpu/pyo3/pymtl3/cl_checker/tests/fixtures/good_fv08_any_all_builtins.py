"""Item 4 (R_FV08 _BUILTINS) regression: any() and all() are pure builtins.

R_FV08 must not flag any()/all() calls in @update_ff (the model is still
FV-pure — these are pure reduction functions over a fixed list).
"""

from pymtl3 import *


class FV08Builtins(Component):
    def construct(s):
        s._state_flags = [False, False]
        s._pending_req = None

        @update_ff
        def up_ff():
            if s.reset:
                s._state_flags = [False, False]
                s._pending_req = None
            else:
                if any(s._state_flags):
                    s._pending_req = None
                if all(s._state_flags):
                    s._pending_req = None

        s.up_ff = up_ff

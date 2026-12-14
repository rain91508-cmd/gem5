"""R_VAR placeholder-None waiver (SM checker arm): a member
whose construct assignments are only a None placeholder (one
config branch) and a component construction (the other
branch) is a conditionally-instantiated component slot, not
a state variable. With '# cl_check: allow=R_VAR' on the
placeholder line, R_VAR must NOT fire. (The gshare_v2_cl
chkpt shape.)
"""

from pymtl3 import *


class _Slot(Component):
    def construct(s):
        s._state_val = 0

        @update_ff
        def up_ff():
            if s.reset:
                s._state_val = 0


class PlaceholderNoneGood(Component):
    def construct(s, cfg_shared=False):
        if cfg_shared:
            s.chkpt = None  # cl_check: allow=R_VAR
        if not cfg_shared:
            s.chkpt = _Slot()
        s._state_val = 0

        @update_ff
        def up_ff():
            if s.reset:
                s._state_val = 0

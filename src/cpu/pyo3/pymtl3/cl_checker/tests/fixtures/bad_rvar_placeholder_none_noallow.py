"""R_VAR placeholder-None shape WITHOUT the waiver comment:
the placeholder-None arm must NOT suppress on its own - the
'# cl_check: allow=R_VAR' comment is what arms the waiver.
R_VAR must fire on s.chkpt.
"""

from pymtl3 import *


class _Slot(Component):
    def construct(s):
        s._state_val = 0

        @update_ff
        def up_ff():
            if s.reset:
                s._state_val = 0


class PlaceholderNoneNoAllow(Component):
    def construct(s, cfg_shared=False):
        if cfg_shared:
            s.chkpt = None
        if not cfg_shared:
            s.chkpt = _Slot()
        s._state_val = 0

        @update_ff
        def up_ff():
            if s.reset:
                s._state_val = 0

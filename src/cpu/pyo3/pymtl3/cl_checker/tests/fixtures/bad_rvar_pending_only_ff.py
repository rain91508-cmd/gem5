"""R_VAR violation: pending_ prefix but ONLY written in @update_ff (not callee)."""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class BadRVarPendingOnlyFF(Component):
    def construct(s):
        s._pending_flag = False

        @update_ff
        def up():
            if s.reset:
                s._pending_flag = False
            else:
                s._pending_flag = True  # pending_ written only in @update_ff -> should be state_

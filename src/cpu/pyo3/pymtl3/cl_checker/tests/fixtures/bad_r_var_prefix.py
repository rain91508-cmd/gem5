"""R_VAR violation: variable lacks pending_/next_/state_ prefix."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadRVarComponent(Component):
    def construct(s):
        # R_VAR VIOLATIONS: variables without proper prefix
        s.counter = 0        # R_VAR: no prefix
        s.temp_val = 1      # R_VAR: no prefix
        s._internal = 2      # R_VAR: no recognized prefix

        s._pending_req = None
        s._state_val = 0   # state_ prefix
        s._next_val = 0

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0

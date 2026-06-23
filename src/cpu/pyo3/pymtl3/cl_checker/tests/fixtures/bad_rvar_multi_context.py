"""R_VAR violation: multi-context (state_ written in callee + @update_ff else)."""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class BadRVarMultiContext(Component):
    def construct(s):
        s._state_val = 0

        def recv(msg):
            s._state_val = msg  # writes state_ in callee -> multi-context

        def recv_rdy():
            return True

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._state_val + 1  # writes state_ in update_ff else
